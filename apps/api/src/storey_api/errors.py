"""Maps domain exceptions to HTTP responses without leaking internals."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from storey_api.auth import AuthError, IdpUnavailableError

log = logging.getLogger(__name__)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AuthError)
    async def auth_error(request: Request, exc: AuthError) -> JSONResponse:
        return JSONResponse(
            {"detail": "Not authenticated"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(IdpUnavailableError)
    async def idp_unavailable(request: Request, exc: IdpUnavailableError) -> JSONResponse:
        return JSONResponse({"detail": "Identity provider unavailable"}, status_code=503)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return JSONResponse({"detail": "Internal server error"}, status_code=500)
