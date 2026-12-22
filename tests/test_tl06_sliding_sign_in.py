"""TL-06: sliding sign-in. A used cookie with under 15 days left is renewed,
never past 180 days from the first sign-in."""

from __future__ import annotations

import hashlib
import hmac
import re
import time

from fastapi.testclient import TestClient

from baton import auth
from baton.auth import COOKIE_NAME

DAY = 24 * 3600
KEY = "secret-1"


def _app(tmp_path, monkeypatch, access_key: str = KEY):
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


def _token_with_days_left(days_left: float, *, generation: int = 0, issued_days_ago: float | None = None) -> str:
    """A token signed as if it were made SESSION_MAX_AGE ago minus `days_left`."""
    now = time.time()
    made = now - (30 - days_left) * DAY
    issued = None if issued_days_ago is None else int(now - issued_days_ago * DAY)
    return auth.make_session_token(KEY, generation=generation, now=made, issued=issued)


def _set(client: TestClient, token: str) -> None:
    """Put token in the jar exactly where the server's own cookie goes, replacing it."""
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, token, domain="testserver.local", path="/")


def _client_with(app, token: str) -> TestClient:
    client = TestClient(app)
    _set(client, token)
    return client


def _session_cookies(response) -> list[str]:
    return [c for c in response.headers.get_list("set-cookie") if c.startswith(f"{COOKIE_NAME}=")]


# ------------------------------------------------------------------ the token


def test_token_carries_its_first_sign_in_and_is_capped_at_180_days():
    tok = auth.make_session_token(KEY, generation=2, now=1000)
    assert tok.startswith("v4.2.1000.")
    session = auth.read_session_token(tok, KEY, generation=2, now=1001)
    assert session == auth.Session(generation=2, issued=1000, expires=1000 + auth.SESSION_MAX_AGE, device=session.device)
    # A token made 170 days after the first sign-in ends at day 180, not day 200.
    late = auth.make_session_token(KEY, now=1000 + 170 * DAY, issued=1000)
    assert auth.read_session_token(late, KEY, now=1000 + 171 * DAY).expires == 1000 + 180 * DAY
    # The first sign-in is signed: moving it breaks the signature.
    parts = tok.split(".")
    forged = ".".join([parts[0], parts[1], str(int(parts[2]) + 90 * DAY), *parts[3:]])
    assert auth.read_session_token(forged, KEY, generation=2, now=1001) is None


def test_v2_tokens_still_work_and_date_their_first_sign_in_from_the_end():
    payload = f"v2.0.{1000 + auth.SESSION_MAX_AGE}.nonce"
    key = hmac.new(KEY.encode(), b"baton-session-v1", hashlib.sha256).digest()
    old = f"{payload}.{hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()}"
    session = auth.read_session_token(old, KEY, now=2000)
    assert session == auth.Session(generation=0, issued=1000, expires=1000 + auth.SESSION_MAX_AGE, device=session.device)


def test_twenty_days_left_is_not_renewed():
    session = auth.Session(generation=0, issued=1000, expires=1000 + 30 * DAY)
    assert auth.renew_session_token(session, KEY, now=1000 + 10 * DAY) is None


def test_ten_days_left_gets_a_new_token_that_verifies():
    now = 1000 + 20 * DAY
    session = auth.Session(generation=3, issued=1000, expires=1000 + 30 * DAY, device="abc")
    token, max_age = auth.renew_session_token(session, KEY, now=now)
    assert max_age == 30 * DAY
    renewed = auth.read_session_token(token, KEY, generation=3, now=now)
    assert renewed == auth.Session(generation=3, issued=1000, expires=now + 30 * DAY, device=session.device)


def test_no_renewal_past_180_days_from_the_first_sign_in():
    issued = 1000
    # At day 175 the cookie already ends at day 180: nothing more to give.
    at_limit = auth.Session(generation=0, issued=issued, expires=issued + 180 * DAY)
    assert auth.renew_session_token(at_limit, KEY, now=issued + 175 * DAY) is None
    # At day 160 with 5 days left it is renewed, but only up to day 180.
    near = auth.Session(generation=0, issued=issued, expires=issued + 165 * DAY)
    token, max_age = auth.renew_session_token(near, KEY, now=issued + 160 * DAY)
    assert max_age == 20 * DAY
    assert auth.read_session_token(token, KEY, now=issued + 160 * DAY).expires == issued + 180 * DAY


# ------------------------------------------------------------------ the middleware


def test_middleware_leaves_a_cookie_with_twenty_days_alone(tmp_path, monkeypatch):
    client = _client_with(_app(tmp_path, monkeypatch), _token_with_days_left(20))
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 200
    assert _session_cookies(r) == []


def test_middleware_renews_a_cookie_with_ten_days(tmp_path, monkeypatch):
    old = _token_with_days_left(10, issued_days_ago=50)
    first = auth.read_session_token(old, KEY)
    client = _client_with(_app(tmp_path, monkeypatch), old)
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 200
    [cookie] = _session_cookies(r)
    lowered = cookie.lower()
    assert "httponly" in lowered and "samesite=strict" in lowered and "path=/" in lowered
    assert "max-age=" in lowered
    new = client.cookies[COOKIE_NAME]
    assert new != old
    renewed = auth.read_session_token(new, KEY)
    assert renewed.generation == 0 and renewed.issued == first.issued
    assert renewed.expires > time.time() + 29 * DAY
    # The renewed cookie works, and is not renewed again on the next request.
    again = client.get("/", follow_redirects=False)
    assert again.status_code == 200 and _session_cookies(again) == []


def test_public_paths_and_api_tokens_never_renew(tmp_path, monkeypatch):
    client = _client_with(_app(tmp_path, monkeypatch), _token_with_days_left(10))
    health = client.get("/healthz")
    assert health.status_code == 200 and _session_cookies(health) == []
    static = client.get("/static/style.css")
    assert static.status_code == 200 and _session_cookies(static) == []
    bearer = client.get("/api/projects", headers={"Authorization": "Bearer nope"})
    assert bearer.status_code == 401 and _session_cookies(bearer) == []


def test_an_old_generation_is_not_renewed(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    app.state.ctx.sessions.bump()
    client = _client_with(app, _token_with_days_left(10, generation=0))
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert _session_cookies(r) == []


def test_past_180_days_the_middleware_does_not_renew(tmp_path, monkeypatch):
    now = time.time()
    # First sign-in 172 days ago, renewed at day 160: the cookie ends at day 180.
    token = auth.make_session_token(KEY, now=now - 12 * DAY, issued=int(now - 172 * DAY))
    client = _client_with(_app(tmp_path, monkeypatch), token)
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 200 and _session_cookies(r) == []


def test_logout_is_not_undone_by_a_renewal(tmp_path, monkeypatch):
    client = _client_with(_app(tmp_path, monkeypatch), _token_with_days_left(10))
    csrf = _csrf(client.get("/settings").text)   # this GET renews; take a fresh near-end cookie again
    _set(client, _token_with_days_left(10))
    r = client.post("/logout", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303
    [cookie] = _session_cookies(r)
    assert 'baton_session=""' in cookie or "max-age=0" in cookie.lower()
    assert client.get("/", follow_redirects=False).status_code == 303


def test_sign_out_all_keeps_this_device_and_its_first_sign_in(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    token = _token_with_days_left(10, issued_days_ago=100)
    first = auth.read_session_token(token, KEY)
    client = _client_with(app, token)
    csrf = _csrf(client.get("/settings").text)
    _set(client, token)
    r = client.post("/machines/sign-out-all", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303
    [_cookie] = _session_cookies(r)   # only the route's cookie, no stale renewal after it
    fresh = auth.read_session_token(client.cookies[COOKIE_NAME], KEY, generation=1)
    assert fresh is not None and fresh.issued == first.issued
    assert client.get("/", follow_redirects=False).status_code == 200
