"""Runs the real app on a real port with a throwaway database, so tests see what a client sees."""

import asyncio
import json
import os
import socket
import tempfile
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

_TMP = Path(tempfile.mkdtemp(prefix="twiggy-test-"))
with socket.socket() as _probe:
    _probe.bind(("127.0.0.1", 0))
    PORT = _probe.getsockname()[1]
_DATABASE = os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{_TMP / 'test.db'}"
os.environ.update(
    DATABASE_URL=_DATABASE,
    PORT=str(PORT),
    PUBLIC_URL=f"http://127.0.0.1:{PORT}",
    LLM_BASE_URL="",
    LLM_MODEL="",
    LLM_FALLBACK_BASE_URL="",
    LLM_FALLBACK_MODEL="",
    MCP_URL="",
)

import httpx  # noqa: E402
import httpx2  # noqa: E402
import pytest  # noqa: E402
import uvicorn  # noqa: E402
from mcp import Client  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402

BASE = f"http://127.0.0.1:{PORT}"


class ToolFailed(Exception):
    def __init__(self, error: dict[str, Any]) -> None:
        super().__init__(error)
        self.error = error
        self.code = error.get("code")


class McpUser:
    """A logged-in MCP client. `call` returns structured output or raises the refusal."""

    def __init__(self, token: str) -> None:
        self.token = token

    @asynccontextmanager
    async def client(self) -> AsyncIterator[Client]:
        headers = {"Authorization": f"Bearer {self.token}"}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=30) as transport,
            Client(streamable_http_client(f"{BASE}/mcp", http_client=transport)) as client,
        ):
            yield client

    async def call(self, tool: str, **arguments: Any) -> dict[str, Any]:
        async with self.client() as client:
            result = await client.call_tool(tool, arguments)
        if not result.is_error:
            return result.structured_content
        text = result.content[0].text
        try:
            error = json.loads(text)["error"]
        except json.JSONDecodeError:
            error = {"code": "SCHEMA", "message": text}
        raise ToolFailed(error)

    async def refused(self, tool: str, **arguments: Any) -> dict[str, Any]:
        with pytest.raises(ToolFailed) as caught:
            await self.call(tool, **arguments)
        return caught.value.error


@pytest.fixture(autouse=True)
def _fresh_rate_limits() -> None:
    """Every test starts with empty sliding windows, so shared test clients never trip a limit."""
    from twiggy import mcp_server
    from twiggy.api import auth as auth_api
    from twiggy.api import commerce, groups

    for limiter in (
        auth_api._login_ip_limit,
        auth_api._account_limit,
        auth_api._login_all_limit,
        auth_api._signup_limit,
        auth_api._eval_limit,
        auth_api._all_accounts_limit,
        commerce._limit,
        groups._join_limit,
        mcp_server._mcp_limit,
    ):
        limiter._hits.clear()


@pytest.fixture(scope="session", autouse=True)
async def server() -> AsyncIterator[None]:
    from twiggy.main import app

    instance = uvicorn.Server(
        uvicorn.Config(
            app,
            port=PORT,
            log_level="warning",
            proxy_headers=True,
            forwarded_allow_ips="127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16",
        )
    )
    task = asyncio.create_task(instance.serve())
    while not instance.started:
        await asyncio.sleep(0.05)
        if task.done():
            task.result()
    yield
    instance.should_exit = True
    await task


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=BASE) as client:
        yield client


@pytest.fixture
def mcp_user(http: httpx.AsyncClient) -> Callable[..., Any]:
    async def make(**profile: Any) -> McpUser:
        body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru"} | profile
        response = await http.post("/api/eval/token", json=body)
        assert response.status_code == 200, response.text
        return McpUser(response.json()["token"])

    return make


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    from twiggy.config import get_settings

    def change(**values: Any) -> None:
        for name, value in values.items():
            monkeypatch.setattr(get_settings(), name, value)

    return change
