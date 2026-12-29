"""Exercise the application session without starting Baton's background workers."""

import json

import pytest
from starlette.testclient import TestClient

from baton.auth import COOKIE_NAME
from hf22_server import rehearsal
from test_hf22_package import WEB, build, bundle  # noqa: F401


@pytest.fixture
def site(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path)
    # Do not enter TestClient as a context manager. That starts the app's lifespan.
    client = TestClient(app, base_url="http://127.0.0.1", follow_redirects=False)
    try:
        yield client, app.state.ctx, preview, bundle
    finally:
        client.close()


def login(client, ctx):
    result = client.post("/login", data={"key": ctx.access_key, "csrf": ctx.login_csrf, "next": "/pilot/"})
    assert result.status_code == 303 and result.headers["location"] == "/pilot/"
    assert client.cookies.get(COOKIE_NAME)


def test_same_session_on_both_clients_and_real_logout(site):
    client, ctx, preview, (root, digest) = site
    assert preview.activate(root, digest)
    pin = {"X-Huo-Pilot": digest}
    asset = f"/pilot/{digest}/assets/client.js"
    assert client.get("/pilot/").headers["location"].startswith("/login?")
    assert client.get(asset).status_code == 303
    assert client.get("/api/chat-threads", headers=pin).status_code == 401
    assert client.get("/pilot/", headers={"host": "foreign.invalid"}).status_code == 400
    assert client.post("/login", data={"key": ctx.access_key}).status_code == 403
    login(client, ctx)
    legacy = client.get("/chat?thread=pilot-a")
    entry = client.get("/pilot/")
    assert legacy.status_code == entry.status_code == 200
    assert "chat-bootstrap" in legacy.text and 'href="/pilot/?thread=pilot-a"' in legacy.text
    assert "chat-bootstrap" not in entry.text and asset in entry.text
    assert "no-store" in entry.headers["cache-control"]
    assert '<a href="/chat">' in entry.text
    assert '<a href="/chat">' in client.get("/pilot/", params={"thread": "//external.invalid"}).text
    assert '<a href="/chat?thread=pilot-a">' in client.get("/pilot/?thread=pilot-a").text
    assert entry.headers["X-Huo-Build"] == legacy.headers["X-Huo-Build"] == preview.baseline["server"]
    script = client.get(asset)
    assert script.content == WEB["assets/client.js"]
    assert "private" in script.headers["cache-control"]
    assert "immutable" in script.headers["cache-control"]
    assert client.get("/pilot/old/assets/client.js").status_code == 404
    assert client.get(f"/pilot/{digest}/assets/NOTICES.txt").status_code == 404
    for url in ("/api/chat-threads", "/api/chat-threads/pilot-a", "/api/chat-threads/pilot-b/card",
                "/pilot/api/pilot-details/pilot-a", "/pilot/api/pilot-resources",
                "/pilot/api/agent-models?agent=codex&composer=1"):
        response = client.get(url, headers=pin)
        assert response.status_code == 200, url
        assert response.headers["X-Huo-Pilot"] == digest
        assert "no-store" in response.headers["cache-control"]
    assert client.post("/api/chat-threads", data={"csrf": ctx.csrf_token}).status_code == 405
    assert client.post("/logout").status_code == 403
    saved = client.cookies.get(COOKIE_NAME)
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    client.cookies.set(COOKIE_NAME, saved)
    assert client.get("/api/chat-threads", headers=pin).status_code == 401
    assert client.get("/pilot/").status_code == 303


def test_opt_in_and_rollback_preserve_the_original_session_and_data(site):
    client, ctx, preview, (root, digest) = site
    login(client, ctx)
    assert client.get("/pilot/").headers["location"] == "/chat"
    before = client.get("/api/chat-threads/pilot-a").json()
    assert preview.activate(root, digest)
    pin = {"X-Huo-Pilot": digest}
    assert client.get("/pilot/status", headers=pin).status_code == 204
    assert client.get("/pilot/status", headers={"X-Huo-Pilot": "other"}).status_code == 409
    assert client.get("/pilot/api/pilot-resources").status_code == 409
    assert client.get("/api/chat-threads/pilot-a", headers=pin).json() == before
    preview.rollback()
    assert client.get("/pilot/status", headers=pin).status_code == 409
    assert client.get("/api/chat-threads", headers=pin).status_code == 409
    assert client.get("/pilot/").headers["location"] == "/chat"
    fallback = client.get("/chat?thread=pilot-a")
    assert fallback.status_code == 200 and "/pilot/" not in fallback.text
    assert client.get("/api/chat-threads/pilot-a").json() == before
    assert preview.activate(root, digest)
    (root / "assets/client.js").write_bytes(b"edited")
    assert client.get(f"/pilot/{digest}/assets/client.js").content == WEB["assets/client.js"]
    assert not preview.activate(root, digest)
    assert client.get("/pilot/").headers["location"] == "/chat"
    assert client.get("/api/chat-threads/pilot-a").json() == before


def test_legacy_has_no_preview_entry_or_routes_by_default(tmp_path):
    from baton import web
    from baton.config import Settings

    app = web.create_app(Settings(data_dir=tmp_path / "ordinary", self_update=False))
    assert not any(getattr(route, "path", "").startswith("/pilot/") for route in app.routes)
    client = TestClient(app, base_url="http://127.0.0.1", follow_redirects=False)
    try:
        assert client.get("/pilot/").status_code == 404
    finally:
        client.close()


def test_incompatible_entry_and_untrusted_return_path(site, build):  # noqa: F811
    from hf22_package import CLIENT_REVISION, pack
    from test_hf22_package import sha, write_json

    client, ctx, preview, (root, digest) = site
    login(client, ctx)
    assert preview.activate(root, digest)
    dist, _, lock = build
    entry = b"<html>Unrecognised root</html>"
    (dist / "index.html").write_bytes(entry)
    manifest = json.loads((dist / "manifest.json").read_bytes())
    manifest["sha256"]["index.html"] = sha(entry)
    write_json(dist / "manifest.json", manifest)
    other = root.with_name("other")
    pin = pack(dist, other, revision=CLIENT_REVISION, lockfile=lock)
    assert not preview.activate(other, pin)
    response = client.get("/pilot/", params={"thread": "//external.invalid"})
    assert response.status_code == 303 and response.headers["location"] == "/chat"
    assert client.get("/pilot/?thread=pilot-b").headers["location"] == "/chat?thread=pilot-b"
    assert not preview.activate(root.with_name("missing"), digest)
    assert client.get("/pilot/").headers["location"] == "/chat"
