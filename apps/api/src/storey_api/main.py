from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from storey_api.chat import router as chat_router
from storey_api.config import get_settings
from storey_api.context import RequestContextMiddleware
from storey_api.dashboards import router as dashboards_router
from storey_api.datasets import router as datasets_router
from storey_api.errors import install_error_handlers
from storey_api.publishing import router as publishing_router
from storey_api.semantic import router as semantic_router
from storey_api.uploads import router as uploads_router
from storey_api.viewer import router as viewer_router
from storey_api.workspaces import router as workspaces_router

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Storey API", version="0.0.0")
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "If-None-Match"],
        expose_headers=["X-Request-ID", "ETag"],
    )

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    app.add_middleware(RequestContextMiddleware)
    app.include_router(workspaces_router)
    app.include_router(uploads_router)
    app.include_router(datasets_router)
    app.include_router(semantic_router)
    app.include_router(dashboards_router)
    app.include_router(publishing_router)
    app.include_router(viewer_router)
    app.include_router(chat_router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
