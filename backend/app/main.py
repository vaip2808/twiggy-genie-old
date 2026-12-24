from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.chat import router as chat_router
from app.api.routes import router
from app.config import BACKEND_DIR
from app.errors import DomainError
from app.mcp.server import build_mcp_app
from app.web import WebApp

WEB_DIR = BACKEND_DIR.parent / "frontend" / "dist"  # made by `npm run build`


def domain_error(_: Request, exc: DomainError) -> JSONResponse:
    headers = {}
    if exc.status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if "retry_after" in exc.details:
        headers["Retry-After"] = str(exc.details["retry_after"])
    error = {"code": exc.code, "message": exc.message}
    if exc.details:
        error["details"] = exc.details
    return JSONResponse({"error": error}, exc.status, headers)


def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default echoes the input back, which would include passwords.
    details = [{"field": list(e["loc"]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse(
        {
            "error": {
                "code": "invalid_input",
                "message": "The request is not valid.",
                "details": details,
            }
        },
        422,
    )


class _WithoutSlash:
    """Answer /mcp/ like /mcp. A redirect could lose the Authorization header."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.app({**scope, "path": "/mcp", "raw_path": b"/mcp"}, receive, send)


def create_app(web_dir: Path = WEB_DIR) -> FastAPI:
    mcp_app, run_mcp = build_mcp_app()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with run_mcp():
            yield

    app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
    app.include_router(router)
    app.include_router(chat_router)
    app.state.mcp_app = mcp_app  # Genie uses the same MCP server, in-process
    app.router.routes.append(Route("/mcp", endpoint=mcp_app))
    app.router.routes.append(Route("/mcp/", endpoint=_WithoutSlash(mcp_app)))

    @app.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        """Leaves the database alone, so that uptime checks don't keep it awake."""
        return {"status": "ok"}

    if web_dir.is_dir():
        app.mount("/", WebApp(directory=web_dir, html=True))  # last: matches anything
    app.add_exception_handler(DomainError, domain_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    return app


app = create_app()
