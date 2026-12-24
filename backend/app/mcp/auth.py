"""Bearer-token login for /mcp, using the same tokens as the REST API.

The SDK's own login support expects an OAuth server and advertises one to clients.
Twiggy doesn't have one, so this checks the token directly.
"""

from anyio import to_thread
from sqlalchemy.orm import Session
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app import clock, db
from app.errors import Unauthorized
from app.services import auth


def _user_id(token: str):
    with Session(db.get_engine()) as session:
        return auth.authenticate(session, token, clock.get_now()).id


class BearerAuth:
    """Refuses requests without a valid token, else records whose request it is."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        scheme, _, token = Headers(scope=scope).get("authorization", "").partition(" ")
        try:
            if scheme.lower() != "bearer" or not token.strip():
                raise Unauthorized("Missing bearer token.")
            user_id = await to_thread.run_sync(_user_id, token.strip())
        except Unauthorized as exc:
            response = JSONResponse(
                {"error": {"code": exc.code, "message": exc.message}},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        scope = {**scope, "state": {**scope.get("state", {}), "user_id": user_id}}
        await self.app(scope, receive, send)
