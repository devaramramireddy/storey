"""Maps domain exceptions to HTTP responses without leaking internals."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from storey_api.auth import AuthError, IdpUnavailableError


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
