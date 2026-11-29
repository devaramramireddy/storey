FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_FROZEN=1
COPY pyproject.toml uv.lock ./
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY packages packages
RUN uv sync --no-dev --package storey-api
RUN useradd --system --uid 10001 storey
USER storey
WORKDIR /app/apps/api
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "storey_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
