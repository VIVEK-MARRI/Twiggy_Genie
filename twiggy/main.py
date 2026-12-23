"""One process: commerce REST API, MCP server at /mcp, Genie chat and the built web app."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from twiggy import service
from twiggy.api import auth, chat, commerce, groups
from twiggy.config import ROOT, get_settings
from twiggy.db import create_schema, engine
from twiggy.domain.errors import DomainError
from twiggy.mcp_server import build_mcp_app, mcp
from twiggy.seed import seed_catalogue, seed_test_logins

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)
WEB_DIST = ROOT / "web" / "dist"


async def run_simulator() -> None:
    while True:
        await service.orders_active.wait()
        service.orders_active.clear()  # before looking, so an order placed meanwhile sets it again
        try:
            if await service.tick():
                service.orders_active.set()
        except Exception:
            logger.exception("simulator tick failed, retrying")
            service.orders_active.set()
        await asyncio.sleep(get_settings().sim_tick_seconds)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await create_schema()
    await seed_catalogue()
    if get_settings().test_logins_enabled:
        await seed_test_logins()
    simulator = asyncio.create_task(run_simulator())
    async with mcp.session_manager.run():  # a wrapped app's own lifespan would never run
        yield
    simulator.cancel()
    await engine.dispose()


class McpRouter:
    """Send /mcp and /mcp/ straight to the MCP app, with no redirect for clients to trip over."""

    def __init__(self, app: ASGIApp, mcp_app: ASGIApp) -> None:
        self.app = app
        self.mcp_app = mcp_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].rstrip("/") == "/mcp":
            await self.mcp_app({**scope, "path": "/mcp", "raw_path": b"/mcp"}, receive, send)
        else:
            await self.app(scope, receive, send)


MAX_BODY_BYTES = 256 * 1024


class BodyLimit:
    """Refuse large uploads before anything parses them. The longest honest request is a few kilobytes."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if not length.isdigit() or int(length) > MAX_BODY_BYTES:
            error = DomainError("TOO_LARGE", "The request is too large.", status=413)
            await JSONResponse(error.as_dict(), status_code=413)(scope, receive, send)
            return
        seen = 0

        async def limited() -> Message:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            # A chunked upload states no length, so it is cut off instead.
            return {"type": "http.disconnect"} if seen > MAX_BODY_BYTES else message

        await self.app(scope, limited, send)


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
}
# The app loads nothing from other sites. Dish and restaurant text can never become a script.
CONTENT_POLICY = (
    "default-src 'self'; img-src 'self' data:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)


class SecurityHeaders:
    """Plain ASGI, because Starlette's BaseHTTPMiddleware would hold up streamed replies."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.headers = dict(SECURITY_HEADERS)
        if get_settings().public_url.startswith("https://"):
            self.headers["Strict-Transport-Security"] = "max-age=31536000"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(self.headers)
                if scope["path"] != "/api/docs":  # Swagger loads its own scripts from a CDN
                    headers["Content-Security-Policy"] = CONTENT_POLICY
            await send(message)

        await self.app(scope, receive, with_headers if scope["type"] == "http" else send)


app = FastAPI(
    title="Twiggy",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
# The last one added runs first.
app.add_middleware(GZipMiddleware, minimum_size=1000)  # leaves event streams alone
app.add_middleware(McpRouter, mcp_app=build_mcp_app())
app.add_middleware(BodyLimit)
app.add_middleware(SecurityHeaders)
app.include_router(auth.router)
app.include_router(commerce.router)
app.include_router(chat.router)
app.include_router(groups.router)


@app.exception_handler(DomainError)
async def domain_error(_: Request, error: DomainError) -> JSONResponse:
    return JSONResponse(error.as_dict(), status_code=error.status)


@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def web_app(path: str) -> FileResponse:
    """Serve the built single-page app. Unknown paths get index.html so its links work on reload."""
    if path.startswith("api/"):
        raise DomainError("NOT_FOUND", "No such endpoint", status=404)
    target = (WEB_DIST / path).resolve()
    if path and target.is_file() and target.is_relative_to(WEB_DIST):
        # Vite puts a content hash in these names, so a new build never needs an old copy.
        hashed = path.startswith("assets/")
        cache = "public, max-age=31536000, immutable" if hashed else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})
    index = WEB_DIST / "index.html"
    if not index.is_file():
        raise DomainError("WEB_NOT_BUILT", "Run `npm run build` in web/ first.", status=404)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
