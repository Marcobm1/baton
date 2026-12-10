"""GN-205: read-only API tokens may only GET the status endpoints (READ_ONLY_PATHS)."""

from __future__ import annotations

import re
import sqlite3

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from baton import api_tokens
from baton.api_tokens import READ_ONLY_PATHS, ApiTokenStore
from baton.auth import COOKIE_NAME
from baton.routes import ROUTERS


def _app(tmp_path, monkeypatch, access_key: str = "secret-1"):
    from baton import github, web
    from baton.config import Settings

    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    return web.create_app(Settings(
        data_dir=tmp_path / "data", codex_home=tmp_path, self_update=False, access_key=access_key,
    ))


def _csrf(html: str) -> str:
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    assert m, "csrf input not found"
    return m.group(1)


def _signed_in(app) -> TestClient:
    client = TestClient(app)
    login_csrf = _csrf(client.get("/login").text)
    r = client.post("/login", data={"key": "secret-1", "csrf": login_csrf, "next": "/"}, follow_redirects=False)
    assert r.status_code == 303 and COOKIE_NAME in client.cookies
    return client


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _concrete(path: str) -> str:
    """A real URL for a route path: every `{param}` (or `{param:path}`) becomes `x`."""
    return re.sub(r"\{[^}]+\}", "x", path)


def test_store_keeps_only_the_hash_and_revokes(tmp_path):
    store = ApiTokenStore(tmp_path)
    info, raw = store.create("  Telegram   assistant ")
    assert raw.startswith(api_tokens.TOKEN_PREFIX) and info["name"] == "Telegram assistant"
    assert store.verify(raw)["id"] == info["id"]

    con = sqlite3.connect(tmp_path / "baton.sqlite3")
    dump = "\n".join(con.iterdump())
    con.close()
    assert raw not in dump and api_tokens.hash_token(raw) in dump
    assert "token_hash" not in store.list()[0]

    assert store.verify(raw + "x") is None
    assert store.verify(raw[len(api_tokens.TOKEN_PREFIX):]) is None   # without the prefix
    assert store.verify("") is None and store.verify("baton_ro_" + "a" * 300) is None
    assert store.revoke(info["id"]) and store.verify(raw) is None
    assert not store.revoke(info["id"])


def test_create_needs_a_name(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        ApiTokenStore(tmp_path).create("   ")


def test_last_used_is_written_at_most_once_a_minute(tmp_path):
    store = ApiTokenStore(tmp_path)
    _, raw = store.create("bot")
    store.verify(raw, now=1000.0)
    store.verify(raw, now=1030.0)
    assert store.list()[0]["last_used"] == 1000.0
    store.verify(raw, now=1061.0)
    assert store.list()[0]["last_used"] == 1061.0


def test_token_reads_only_the_status_endpoints(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    _, raw = app.state.ctx.api_tokens.create("Telegram assistant")
    client = TestClient(app)
    for path in sorted(READ_ONLY_PATHS):
        r = client.get(path, headers=_bearer(raw))
        assert r.status_code == 200, path
        assert r.headers["content-type"].startswith("application/json"), path
        assert client.get(path).status_code == 401, path              # no token
        assert client.get(path, headers=_bearer("baton_ro_wrong")).status_code == 401, path
        assert client.head(path, headers=_bearer(raw)).status_code == 401, path


def test_every_other_route_and_any_post_answer_401(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    _, raw = app.state.ctx.api_tokens.create("Telegram assistant")
    client = TestClient(app)
    checked = 0
    # Walk every router Huo registers (FastAPI wraps included routers in app.routes).
    for route in [r for router in ROUTERS for r in router.routes]:
        if not isinstance(route, APIRoute):
            continue
        url = _concrete(route.path)
        for method in sorted(route.methods):
            if method == "GET" and route.path in READ_ONLY_PATHS:
                continue
            r = client.request(method, url, headers=_bearer(raw), follow_redirects=False)
            assert r.status_code == 401, (method, route.path, r.status_code)
            checked += 1
        # POST, PUT, PATCH and DELETE on the read-only paths are refused too.
        if route.path in READ_ONLY_PATHS:
            for method in ("POST", "PUT", "PATCH", "DELETE"):
                assert client.request(method, url, headers=_bearer(raw)).status_code == 401
    assert checked > 50    # the walk really covered Huo's routes
    # Paths that are not routes at all are refused as well (not redirected to /login).
    assert client.get("/api/projects/../models", headers=_bearer(raw)).status_code == 401
    assert client.get("/api/models", headers=_bearer(raw)).status_code == 401
    assert client.get("/", headers=_bearer(raw), follow_redirects=False).status_code == 401
    # Even public paths: a Bearer token is judged on its own, never ignored.
    for path in ("/healthz", "/login", "/static/style.css"):
        assert client.get(path, headers=_bearer(raw)).status_code == 401, path
    assert client.get("/healthz").status_code == 200


def test_machine_tokens_and_access_key_are_not_read_tokens(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    client = TestClient(app)
    _, machine_token = app.state.ctx.machines.create_machine("server")
    assert client.get("/api/projects", headers=_bearer(machine_token)).status_code == 401
    assert client.get("/api/projects", headers=_bearer("secret-1")).status_code == 401
    # ...and a read token cannot send a machine heartbeat.
    _, raw = app.state.ctx.api_tokens.create("bot")
    assert client.post("/api/machines/heartbeat", headers=_bearer(raw), json={}).status_code == 401


def test_create_list_and_revoke_from_huo(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    owner = _signed_in(app)
    page = owner.get("/machines").text
    assert 'id="api-tokens"' in page and 'action="/machines/api-tokens/add"' in page
    csrf = _csrf(page)

    assert owner.post("/machines/api-tokens/add", data={"name": "bot", "csrf": "bad"}).status_code == 403
    assert owner.post("/machines/api-tokens/add", data={"name": " ", "csrf": csrf}).status_code == 400

    r = owner.post("/machines/api-tokens/add", data={"name": "Telegram assistant", "csrf": csrf})
    assert r.status_code == 200
    m = re.search(r"<code>(baton_ro_[A-Za-z0-9_-]+)</code>", r.text)
    assert m, "the new token is shown once"
    raw = m.group(1)
    assert TestClient(app).get("/api/alerts", headers=_bearer(raw)).status_code == 200

    listing = owner.get("/machines").text
    assert "Telegram assistant" in listing and raw not in listing       # listed, never shown again
    token_id = app.state.ctx.api_tokens.list()[0]["id"]
    assert f'action="/machines/api-tokens/{token_id}/revoke"' in listing

    # Only a signed-in owner can create or revoke: never the token itself.
    stranger = TestClient(app)
    assert stranger.post("/machines/api-tokens/add", data={"name": "x", "csrf": csrf},
                         headers=_bearer(raw)).status_code == 401
    assert stranger.post(f"/machines/api-tokens/{token_id}/revoke", data={"csrf": csrf},
                         headers=_bearer(raw)).status_code == 401

    r = owner.post(f"/machines/api-tokens/{token_id}/revoke", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/machines?token=revoked#api-tokens"
    assert TestClient(app).get("/api/alerts", headers=_bearer(raw)).status_code == 401
    assert app.state.ctx.api_tokens.list() == []


def test_sign_out_all_leaves_read_tokens_alone(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    _, raw = app.state.ctx.api_tokens.create("bot")
    app.state.ctx.sessions.bump()
    assert TestClient(app).get("/api/quotas", headers=_bearer(raw)).status_code == 200
