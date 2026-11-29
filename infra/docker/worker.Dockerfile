FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_FROZEN=1
COPY pyproject.toml uv.lock ./
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY packages packages
RUN uv sync --no-dev --package storey-worker
RUN useradd --system --uid 10001 storey
USER storey
CMD ["/app/.venv/bin/arq", "storey_worker.main.WorkerSettings"]
