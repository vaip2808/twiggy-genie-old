"""What changes when the app runs on a public host."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from app.models import Dish
from app.services import limits
from scripts.seed import seed_if_empty

MCP = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list",
    "params": {},
}
ACCEPT = {"Accept": "application/json, text/event-stream"}


@pytest.fixture
def setting(monkeypatch):
    def _set(name, value):
        monkeypatch.setenv(name, value)
        get_settings.cache_clear()

    yield _set
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture
def site(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>Twiggy Genie</title>")
    (tmp_path / "assets" / "app-1.js").write_text("run()")
    return TestClient(create_app(tmp_path))


def test_one_address_serves_the_site_and_the_api(site):
    page = site.get("/")
    assert page.status_code == 200 and "Twiggy Genie" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert page.headers["x-frame-options"] == "DENY"
    assert "immutable" in site.get("/assets/app-1.js").headers["cache-control"]
    assert site.get("/health").json() == {"status": "ok"}
    assert site.get("/api/profile").status_code == 401
    assert site.get("/api/nothing").status_code == 404
    assert site.get("/../backend/.env").status_code == 404


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_mcp_needs_a_token_beside_the_site(site, path):
    response = site.post(path, json=MCP, headers=ACCEPT, follow_redirects=False)
    assert response.status_code == 401


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_mcp_answers_on_the_public_hostname_only(server, token_for, setting, path):
    setting("RENDER_EXTERNAL_HOSTNAME", "twiggy.example.com")
    headers = {**ACCEPT, "Authorization": f"Bearer {token_for()}"}

    def status(host):
        # A new app each time: its MCP session manager can only start once.
        with TestClient(create_app(), base_url=f"https://{host}") as client:
            return client.post(
                path, json=MCP, headers=headers, follow_redirects=False
            ).status_code

    assert status("twiggy.example.com") == 200
    assert status("evil.example.com") == 421


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_database_addresses_from_any_host_work(scheme):
    url = Settings(database_url=f"{scheme}://u:p@h/db?sslmode=require").database_url
    assert url == "postgresql+psycopg://u:p@h/db?sslmode=require"


def test_visitors_behind_a_proxy_have_separate_limits(client, monkeypatch, setting):
    monkeypatch.setattr(limits, "EVAL_TOKENS_PER_ADDRESS", 1)
    body = {"diet": "veg", "allergens": [], "city": "Pune"}

    def status(address):
        headers = {"CF-Connecting-IP": address}
        return client.post("/api/eval/token", json=body, headers=headers).status_code

    # Not behind a proxy, a visitor can't dodge the limit by sending the header.
    assert [status("10.0.0.1"), status("10.0.0.2")] == [200, 429]
    setting("CLIENT_IP_HEADER", "cf-connecting-ip")
    assert [status("10.0.0.3"), status("10.0.0.3")] == [200, 429]
    assert status("10.0.0.4") == 200


def test_the_dataset_is_loaded_only_once(db):
    assert seed_if_empty(db) is False
    db.query(Dish).delete()
    assert seed_if_empty(db) is True
    assert db.query(Dish).count() == 3000
