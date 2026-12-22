"""HX-77: which devices are signed in, one more with a QR code, and the address they use."""

from __future__ import annotations

import hashlib
import json
import re

import pytest
from fastapi.testclient import TestClient

from baton import auth, db, devices, qr, reach, web
from baton.config import Settings
from test_chat import csrf_of

KEY = "k" * 24
PHONE = "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Mobile Safari/537.36"
URL = "https://pc.tail1234.ts.net"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(reach, "program", lambda: None)
    return web.create_app(Settings(data_dir=tmp_path, self_update=False, access_key=KEY, public_url=URL))


def _browser(app, agent="Mozilla/5.0 (Windows NT 10.0) Chrome/143.0 Safari/537.36 Edg/143.0"):
    return TestClient(app, headers={"user-agent": agent}, follow_redirects=False)


def _in(app):
    client = _browser(app)
    token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
    assert client.post("/login", data={"csrf": token, "key": KEY}).status_code == 303
    return client


def _head(client):
    return {"X-Baton-CSRF": csrf_of(client.get("/settings").text)}


def _pair(client, code):
    token = re.search(r'name="csrf" value="([^"]+)"', client.get("/pair").text)[1]
    return client.post("/pair", data={"csrf": token, "code": code})


# ------------------------------------------------------------------- the QR

def _hash(text):
    return hashlib.sha256("".join("1" if cell else "0" for row in qr.matrix(text) for cell in row).encode()).hexdigest()[:16]


def test_the_code_is_the_one_other_programs_draw():
    """Both were compared, module by module, with the `qrcode` library, and read with two readers."""
    assert (len(qr.matrix(URL + "/pair#" + "A" * 32)), _hash(URL + "/pair#" + "A" * 32)) == (37, "bbf04f3940258eb7")
    assert (len(qr.matrix("x" * 150)), _hash("x" * 150)) == (49, "1336208e16162851")
    with pytest.raises(ValueError):
        qr.matrix("x" * 214)
    drawn = qr.svg("hello", 'a "label" <b>')
    assert 'aria-label="a &quot;label&quot; &lt;b&gt;"' in drawn and "hello" not in drawn


# -------------------------------------------------------------- the devices

def test_a_phone_comes_in_with_the_code_once_and_is_signed_out_by_itself(app):
    pc, phone, other = _in(app), _browser(app, PHONE), _browser(app)
    got = pc.post("/api/devices/offer", headers=_head(pc)).json()
    base, _, code = got["url"].partition("#")
    assert base == URL + "/pair" and got["seconds"] == 300 and got["svg"].startswith("<svg") and code not in got["svg"]
    page = phone.get("/pair")
    assert page.status_code == 200 and code not in page.text and page.headers["referrer-policy"] == "same-origin"
    assert phone.get("/tasks").status_code == 303                       # opening the address is not enough
    assert _pair(phone, code).headers["location"] == "/" and phone.get("/tasks").status_code == 200
    assert _pair(other, code).status_code == 401 and other.get("/tasks").status_code == 303      # it was used
    listed = pc.get("/api/devices").json()["devices"]
    assert [(one["name"], one["mine"]) for one in listed] == [("Edge · Windows", True), ("Chrome · Android", False)]
    # By his name, from any of them.
    ident = listed[1]["id"]
    named = pc.post(f"/api/devices/{ident}/name", json={"name": "  My   phone "}, headers=_head(pc)).json()["devices"]
    assert named[1]["name"] == "My phone" and "My phone" in pc.get("/settings").text
    assert pc.delete(f"/api/devices/{listed[0]['id']}", headers=_head(pc)).status_code == 404     # not itself
    assert pc.delete(f"/api/devices/{ident}").status_code == 403
    assert [one["mine"] for one in pc.delete(f"/api/devices/{ident}", headers=_head(pc)).json()["devices"]] == [True]
    assert phone.get("/tasks").status_code == 303 and phone.get("/api/devices").status_code == 401 and pc.get("/tasks").status_code == 200


def test_the_code_ends_by_time_by_another_and_when_he_closes_it(app):
    pc, phone, clock = _in(app), _browser(app, PHONE), [1000.0]
    app.state.ctx.devices.clock = lambda: clock[0]
    ask = lambda: pc.post("/api/devices/offer", headers=_head(pc)).json()["url"].partition("#")[2]      # noqa: E731
    first, second = ask(), ask()
    assert _pair(phone, first).status_code == 401
    clock[0] += 301
    assert _pair(phone, second).status_code == 401
    third = ask()
    assert pc.delete("/api/devices/offer", headers=_head(pc)).json() == {"ok": True}
    assert _pair(phone, third).status_code == 401
    assert _browser(app).post("/pair", data={"code": ask(), "csrf": "x"}).status_code == 403
    assert _browser(app).post("/api/devices/offer").status_code == 401


def test_guessing_codes_has_a_limit(app):
    pc, phone = _in(app), _browser(app, PHONE)
    code = pc.post("/api/devices/offer", headers=_head(pc)).json()["url"].partition("#")[2]
    said = [_pair(phone, "x" * 32).status_code for _ in range(auth.LOGIN_MAX_FAILURES)]
    assert set(said) == {401} and _pair(phone, code).status_code == 429 and phone.get("/tasks").status_code == 303


def test_who_was_in_before_stays_in_and_has_a_name(app, tmp_path):
    """A cookie from before this (v3) has no device in it: it is told by its nonce, always the same."""
    import secrets
    import time

    now = int(time.time())
    payload = f"v3.0.{now - 1000}.{now + 9000}.{secrets.token_urlsafe(16)}"
    old = _browser(app, PHONE)
    old.cookies.set(auth.COOKIE_NAME, f"{payload}.{auth._sign(KEY, payload)}")
    assert old.get("/tasks").status_code == 200 and old.get("/").status_code == 200
    (mine,) = old.get("/api/devices").json()["devices"]
    assert mine["mine"] and mine["made"] == now - 1000
    pc = _in(app)
    pc.delete(f"/api/devices/{mine['id']}", headers=_head(pc))
    assert old.get("/tasks").status_code == 303
    # After a restart too.
    again = web.create_app(Settings(data_dir=tmp_path, self_update=False, access_key=KEY))
    late = _browser(again, PHONE)
    late.cookies.set(auth.COOKIE_NAME, f"{payload}.{auth._sign(KEY, payload)}")
    assert late.get("/tasks").status_code == 303


def test_a_renewed_cookie_is_of_the_same_device_and_leaving_ends_it(app):
    session = auth.read_session_token(auth.make_session_token(KEY, device="abc123"), KEY)
    assert session.device == "abc123"
    soon = auth.Session(0, session.issued, session.issued + 3600, "abc123")
    token, _ = auth.renew_session_token(soon, KEY)
    assert auth.read_session_token(token, KEY).device == "abc123"
    with pytest.raises(ValueError):
        auth.make_session_token(KEY, device="a.b")
    pc = _in(app)
    stolen = pc.cookies.get(auth.COOKIE_NAME)
    assert pc.post("/logout", data={"csrf": _head(pc)["X-Baton-CSRF"]}).status_code == 303
    thief = _browser(app)
    thief.cookies.set(auth.COOKIE_NAME, stolen)
    assert thief.get("/tasks").status_code == 303


def test_sign_out_all_empties_the_list_and_notices_end_with_their_device(app, tmp_path):
    pc, one = _in(app), _in(app)
    ident = next(d["id"] for d in pc.get("/api/devices").json()["devices"] if not d["mine"])
    with db.connect(tmp_path) as conn:
        for name, session in (("a", ident), ("b", "")):
            conn.execute("INSERT INTO push_devices (id, endpoint, public, secret, name, seal, added_at, seen_at, session) VALUES (?, 'x', 'x', 'x', 'x', ?, 9e9, 9e9, ?)",
                         (name, app.state.ctx.notifier.push.seal(), session))
    app.state.ctx.devices.end(ident)
    with db.connect(tmp_path) as conn:
        assert [row[0] for row in conn.execute("SELECT id FROM push_devices")] == ["b"]
    assert one.get("/tasks").status_code == 303
    other = _in(app)
    assert pc.post("/machines/sign-out-all", data={"csrf": _head(pc)["X-Baton-CSRF"]}).headers["location"] == "/settings?signedout=1#sessions"
    assert other.get("/tasks").status_code == 303 and [d["mine"] for d in pc.get("/api/devices").json()["devices"]] == [True]


def test_its_last_use_is_kept_now_and_then(tmp_path):
    clock = [1_000_000.0]
    some = devices.Devices(tmp_path, clock=lambda: clock[0])
    kept = lambda: devices.Devices(tmp_path, clock=lambda: clock[0]).list()[0]["seen"]      # noqa: E731
    assert some.allows("one", PHONE) and kept() == 1_000_000
    clock[0] += 60
    assert some.allows("one") and some.list()[0]["seen"] == 1_000_060 and kept() == 1_000_000
    clock[0] += devices.SEEN_EVERY
    assert some.allows("one") and kept() == clock[0]
    clock[0] += auth.SESSION_MAX_AGE + 1
    assert some.list() == []                                           # its cookie is over


# --------------------------------------------------------------- the address

SERVE = {"TCP": {"443": {"HTTPS": True}}, "Web": {"pc.tail1234.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8787"}}}}}


@pytest.mark.parametrize(("config", "url"), [
    (SERVE, URL), ({"Web": {"pc.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://localhost:8787"}}}}}, "https://pc.ts.net:8443"),
    ({"Web": {"pc.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}}, ""), ({"Web": {"pc.ts.net:443": {"Handlers": {"/x": {"Proxy": "http://127.0.0.1:8787"}}}}}, ""),
    ({}, ""), (None, ""), ({"Web": []}, ""), ({"Web": {"a:443": None}}, ""),
])
def test_what_tailscale_serves(config, url):
    assert reach.served(config, 8787) == url


def test_the_address_and_turning_it_on(monkeypatch):
    asked, on = [], [False]

    def run(*args):
        asked.append(args[1:])
        if args[1] == "status":
            return json.dumps({"BackendState": "Running"})
        if args[1:3] == ("serve", "--bg"):
            on[0] = True
            return ""
        return json.dumps(SERVE if on[0] else {})

    monkeypatch.setattr(reach, "program", lambda: "tailscale")
    monkeypatch.setattr(reach, "_run", run)
    one = reach.Reach("", 8787)
    assert one.look() == {"state": "idle", "url": ""} and one.base("http://127.0.0.1:8787") == "" and one.base("https://other.ts.net") == "https://other.ts.net"
    assert len(asked) == 2                                             # it is not asked every time
    assert one.serve() == {"state": "on", "url": URL} and ("serve", "--bg", "8787") in asked and one.base("http://localhost:1") == URL
    assert reach.Reach("https://mine.example/", 1).base() == "https://mine.example"
    monkeypatch.setattr(reach, "_run", lambda *a: (_ for _ in ()).throw(OSError("no")))
    assert one.look(True)["state"] == "off"
    monkeypatch.setattr(reach, "program", lambda: None)
    assert one.look(True)["state"] == "missing"


def test_with_no_address_or_no_key(tmp_path, monkeypatch):
    monkeypatch.setattr(reach, "program", lambda: None)
    alone = TestClient(web.create_app(Settings(data_dir=tmp_path / "a", self_update=False)), base_url="http://127.0.0.1:8787")
    said = alone.post("/api/devices/offer", headers=_head(alone))
    assert said.status_code == 409 and "address" in said.json()["detail"]
    assert alone.get("/api/devices/reach").json() == {"url": "", "tailscale": "missing", "port": 8787, "own": False}
    # With an address and no key there is nothing to give: the code is the address.
    free = TestClient(web.create_app(Settings(data_dir=tmp_path / "b", self_update=False, public_url=URL)))
    assert free.post("/api/devices/offer", headers=_head(free)).json()["url"] == URL + "/"
    assert free.get("/pair", follow_redirects=False).headers["location"] == "/"
