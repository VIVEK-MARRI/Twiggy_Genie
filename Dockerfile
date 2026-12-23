# Build the web app, then run everything from one Python process on one port.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.14-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_NO_DEV=1 PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked
# --chmod: files checked out with mode 600 would be unreadable by the non-root user.
COPY --chmod=a+rX data ./data
COPY --chmod=a+rX twiggy ./twiggy
COPY --from=web /web/dist ./web/dist
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV DATABASE_URL=sqlite+aiosqlite:////data/twiggy.db PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD ["python", "-c", "import os,urllib.request as r; r.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health', timeout=4)"]
# One worker: live updates and the order simulator live in this process. See ARCHITECTURE.md.
CMD ["sh", "-c", "exec uvicorn twiggy.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'"]
