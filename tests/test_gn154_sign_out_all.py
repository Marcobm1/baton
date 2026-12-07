"""GN-154: "Sign out every other device" on /machines."""

from __future__ import annotations

import hashlib
import hmac
import re

from fastapi.testclient import TestClient

from baton import auth
from baton.auth import COOKIE_NAME, SessionGeneration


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


def _signed_in(app, key: str = "secret-1") -> TestClient:
    client = TestClient(app)
    login_csrf = _csrf(client.get("/login").text)
    r = client.post("/login", data={"key": key, "csrf": login_csrf, "next": "/"}, follow_redirects=False)
    assert r.status_code == 303 and COOKIE_NAME in client.cookies
    return client


def test_token_carries_its_generation():
    tok = auth.make_session_token("k", generation=3, now=1000, max_age=60)
    assert tok.startswith("v2.3.")
    assert auth.verify_session_token(tok, "k", generation=3, now=1030)
    assert not auth.verify_session_token(tok, "k", generation=4, now=1030)
    assert not auth.verify_session_token(tok, "k", generation=0, now=1030)
    # The generation is signed: editing it breaks the signature.
    parts = tok.split(".")
    forged = ".".join([parts[0], "4", *parts[2:]])
    assert not auth.verify_session_token(forged, "k", generation=4, now=1030)


def test_tokens_from_before_gn154_count_as_generation_zero():
    payload = "v1.2000.nonce"
    key = hmac.new(b"k", b"baton-session-v1", hashlib.sha256).digest()
    old = f"{payload}.{hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()}"
    assert auth.verify_session_token(old, "k", generation=0, now=1000)
    assert not auth.verify_session_token(old, "k", generation=1, now=1000)


def test_generation_is_saved_and_survives_a_restart(tmp_path):
    first = SessionGeneration(tmp_path)
    assert first.value == 0
    assert first.bump() == 1 and first.value == 1
    assert SessionGeneration(tmp_path).value == 1


def test_unreadable_generation_fails_closed(tmp_path, monkeypatch, caplog):
    from baton import db

    def broken(*a, **k):
        raise OSError("disk")

    monkeypatch.setattr(db, "meta_value", broken)
    gen = SessionGeneration(tmp_path)
    assert gen.value >= 1_000_000        # no cookie signed so far carries it
    assert "OSError" in caplog.text


def test_button_signs_out_other_devices_and_keeps_this_one(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    phone = _signed_in(app)
    desk = _signed_in(app)
    assert phone.get("/", follow_redirects=False).status_code == 200

    page = desk.get("/machines").text
    assert 'action="/machines/sign-out-all"' in page
    r = desk.post("/machines/sign-out-all", data={"csrf": _csrf(page)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/machines?signedout=1#sessions"
    set_cookie = r.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie and "samesite=strict" in set_cookie

    # This device stays in with its fresh cookie; the other one is sent to /login.
    done = desk.get("/machines?signedout=1")
    assert done.status_code == 200 and "Every other device is signed out." in done.text
    assert phone.get("/", follow_redirects=False).status_code == 303
    assert phone.get("/api/projects").status_code == 401

    # The same access key still signs the phone back in, and it stays in after a restart.
    phone_again = _signed_in(app)
    saved = phone_again.cookies[COOKIE_NAME]
    restarted = TestClient(_app(tmp_path, monkeypatch))
    restarted.cookies.set(COOKIE_NAME, saved)
    assert restarted.get("/", follow_redirects=False).status_code == 200


def test_sign_out_all_needs_csrf_and_a_session(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    desk = _signed_in(app)
    assert desk.post("/machines/sign-out-all", data={"csrf": "bad"}).status_code == 403
    # Without a cookie the middleware refuses before the route runs.
    real = _csrf(desk.get("/machines").text)
    assert TestClient(app).post("/machines/sign-out-all", data={"csrf": real}).status_code == 401
    # Nothing was bumped: the desk is still signed in.
    assert desk.get("/", follow_redirects=False).status_code == 200


def test_without_an_access_key_the_card_says_so(tmp_path, monkeypatch):
    from baton import github, web
    from baton.config import Settings

    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    app = web.create_app(Settings(data_dir=tmp_path / "data", codex_home=tmp_path, self_update=False))
    client = TestClient(app)
    page = client.get("/machines").text
    assert "Sign-in is off" in page
    assert 'action="/machines/sign-out-all"' not in page
    assert client.post("/machines/sign-out-all", data={"csrf": _csrf(page)}).status_code == 404
