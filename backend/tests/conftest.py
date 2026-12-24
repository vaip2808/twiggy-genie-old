import os
import socket
import threading
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
import uvicorn
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, make_url
from sqlalchemy.orm import Session

from alembic import command
from app import clock as app_clock
from app import db as app_db
from app.clock import get_now
from app.config import BACKEND_DIR
from app.db import get_db
from app.main import app, create_app
from app.models import User
from app.schemas import EvalProfileIn
from app.services import auth
from scripts.seed import seed

IST = ZoneInfo("Asia/Kolkata")


def ist(hour: int, minute: int = 0) -> datetime:
    """A moment in India, expressed in UTC like the real clock."""
    return datetime(2026, 1, 15, hour, minute, tzinfo=IST).astimezone(UTC)


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("TEST_DATABASE_URL") or dotenv_values(
        BACKEND_DIR / ".env"
    ).get("TEST_DATABASE_URL")
    assert url, "Set TEST_DATABASE_URL (see .env.example)"
    # The schema is dropped below, so never touch a non-test database.
    assert make_url(url).database.endswith("_test"), "Test database must end in _test"

    config = Config(BACKEND_DIR / "alembic.ini")
    config.attributes["database_url"] = url
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine(url)
    with Session(engine) as session, session.begin():
        seed(session)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    """Each test runs in a transaction that is rolled back, commits included."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


class Clock:
    now = ist(20)  # every restaurant with is_open=true is open at 20:00


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(db, clock):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_now] = lambda: clock.now
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def login_as(client):
    """Create an eval user and return their auth headers."""

    def _login(diet="nonveg", allergens=(), city="Bengaluru", **extra):
        body = {"diet": diet, "allergens": list(allergens), "city": city, **extra}
        response = client.post("/api/eval/token", json=body)
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['token']}"}

    return _login


# --- a real HTTP server, for MCP and Genie ----------------------------------


class Server:
    now = ist(20)
    url = ""


@pytest.fixture(scope="module")
def server(engine):
    state = Server()
    with pytest.MonkeyPatch.context() as patch, socket.socket() as sock:
        patch.setattr(app_db, "get_engine", lambda: engine)
        patch.setattr(app_clock, "get_now", lambda: state.now)
        sock.bind(("127.0.0.1", 0))
        state.url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
        web_app = create_app()
        web_app.dependency_overrides[get_now] = lambda: state.now
        runner = uvicorn.Server(uvicorn.Config(web_app, log_level="warning"))
        thread = threading.Thread(target=runner.run, args=([sock],))
        thread.start()
        deadline = time.monotonic() + 10
        while not runner.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert runner.started
        yield state
        runner.should_exit = True
        thread.join(timeout=10)


@pytest.fixture
def token_for(engine, server):
    """Create committed users, and delete them afterwards."""
    server.now = ist(20)
    created = []

    def _create(diet="nonveg", allergens=(), city="Bengaluru", budget=None):
        profile = EvalProfileIn(
            diet=diet, allergens=list(allergens), city=city, budget=budget
        )
        with Session(engine) as session:
            token = auth.create_eval_user(session, profile, server.now)
            created.append(auth.authenticate(session, token, server.now).id)
        return token

    yield _create
    with Session(engine) as session, session.begin():
        session.execute(delete(User).where(User.id.in_(created)))
