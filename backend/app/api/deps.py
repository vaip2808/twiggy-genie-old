from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.clock import get_now
from app.config import get_settings
from app.db import get_db
from app.errors import Unauthorized
from app.models import User
from app.services import auth

Db = Annotated[Session, Depends(get_db)]
Now = Annotated[datetime, Depends(get_now)]


def get_token(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> str:
    if credentials is None:
        raise Unauthorized("Missing bearer token.")
    return credentials.credentials


Token = Annotated[str, Depends(get_token)]


def get_current_user(db: Db, token: Token, now: Now) -> User:
    return auth.authenticate(db, token, now)


CurrentUser = Annotated[User, Depends(get_current_user)]


def client_address(request: Request) -> str:
    header = get_settings().client_ip_header
    return (header and request.headers.get(header)) or request.client.host


ClientAddress = Annotated[str, Depends(client_address)]
