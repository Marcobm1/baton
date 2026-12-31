"""HF-36. Exercise synthetic access changes without pairing or managing real devices."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
from threading import Barrier
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import agent_chat, own_settings, qr, web
from baton.auth import COOKIE_NAME, make_session_token
from hf22_server import rehearsal
import hf36_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/access"
DEVICES = [{"id": "d1", "mode": "full"}, {"id": "d2", "mode": "read"}, {"id": "d3", "mode": "full"}]
INITIAL = {"revision": 0, "serial": 3, "devices": DEVICES, "pending": None}
READ = {"action": "read"}
PAIR = {"action": "pair", "revision": 0, "mode": "read"}
ACCEPT = {"action": "accept", "revision": 1, "id": "d4"}
CANCEL = ACCEPT | {"action": "cancel"}
EXPIRE = ACCEPT | {"action": "expire"}
REVOKE = {"action": "revoke", "revision": 0, "id": "d2"}
PENDING = INITIAL | {"revision": 1, "serial": 4, "pending": {"id": "d4", "mode": "read"}}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The access rehearsal reached a host service or a real device action")

    monkeypatch.setattr(web.SelfUpdate, "git", forbidden)
    monkeypatch.setattr(web.project_secrets, "windows", forbidden)
    monkeypatch.setattr(agent_chat.AgentChats, "create", forbidden)
    monkeypatch.setattr(own_settings, "put", forbidden)
    monkeypatch.setattr(qr, "svg", forbidden)
    app, preview = rehearsal(tmp_path, access=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    for target, methods in (
        (ctx.devices, ("list", "rename", "end_others", "offer", "withdraw", "take")),
        (ctx.reach, ("base", "look", "serve")),
        (ctx.store, ("get", "save", "save_many", "save_in_transaction")),
    ):
        for method in methods:
            monkeypatch.setattr(target, method, forbidden)
    # Keep lifespan off so no background workers start.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, signed_in(client, preview, bundle), preview


@pytest.fixture
def call(site, monkeypatch):
    client, headers, _ = site
    ctx = client.app.state.ctx
    monkeypatch.setattr(ctx.devices, "end", Mock(side_effect=AssertionError("Unexpected device sign-out")))
    monkeypatch.setattr(ctx.sessions, "bump", Mock(side_effect=AssertionError("Unexpected session reset")))

    def send(body=READ, status=200):
        response = client.post(API, headers=headers, json=body)
        assert response.status_code == status, (body, response.text)
        if status != 200:
            assert not response.content
            return
        state = response.json()
        assert list(state) == ["revision", "serial", "devices", "pending"]
        for item in state["devices"] + ([state["pending"]] if state["pending"] else []):
            assert list(item) == ["id", "mode"]
        return state

    return send


def test_opt_in_and_isolation(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _ = site
    assert call() == INITIAL
    assert call(PAIR) == PENDING
    app, preview = rehearsal(tmp_path, learning=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        signed = signed_in(client, preview, bundle)
        assert "huo-access" not in client.get("/pilot/").text
        assert client.get(API, headers=signed).status_code == 404
        assert client.post(API, headers=signed, json=PAIR).status_code == 405
    app, preview = rehearsal(tmp_path, access=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == INITIAL
    assert call() == PENDING


def test_only_the_exact_pilot_post_is_available(site, call):
    client, headers, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/d2", "/pilot/api/learning", "/api/devices/reach", "/api/devices/offer",
                 "/api/devices/d2/name", "/settings", "/pair", "/tasks/new"):
        assert client.post(path, headers=headers, json=PAIR).status_code == 405
    for path in ("/api/devices", "/api/devices/reach", "/settings", "/pair"):
        assert client.get(path).status_code == 404
    assert client.delete("/api/devices/d2", headers=headers).status_code == 405
    assert client.post(API + "?mode=full", headers=headers, json=PAIR).status_code == 422
    assert call() == INITIAL


def test_session_pins_origin_and_csrf_on_reads_and_writes(site, monkeypatch):
    client, headers, preview = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-access" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    for body in (READ, PAIR):
        for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
            without = {k: v for k, v in headers.items() if k != key}
            for bad in (without, {**headers, key: "wrong"}, [*headers.items(), (key, headers[key])]):
                assert client.post(API, headers=bad, json=body).status_code == status
        for bad in ({**headers, "Origin": BASE + ":8080"}, {**headers, "Origin": "https://127.0.0.1"},
                    {**headers, "Sec-Fetch-Site": "same-site"}, {**headers, "Sec-Fetch-Site": "cross-site"},
                    [*headers.items(), ("Host", "127.0.0.1"), ("Host", "127.0.0.1")],
                    [*headers.items(), ("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "same-origin")]):
            assert client.post(API, headers=bad, json=body).status_code == 403
        assert client.post(API, headers={**headers, "Host": "other.test"}, json=body).status_code == 400
        assert client.post(API, headers={**headers, "Authorization": "Bearer invalid"}, json=body).status_code == 401
    guard.reset_mock()
    for body, expected in ((READ, INITIAL), (PAIR, PENDING)):
        response = client.post(API, headers={**headers, "Sec-Fetch-Site": "same-origin"}, json=body)
        assert response.status_code == 200 and response.json() == expected
        assert "no-store" in response.headers["cache-control"]
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
    assert [entry.args[1] for entry in guard.call_args_list] == [ctx.csrf_token] * 2
    cookie = client.cookies.get(COOKIE_NAME)
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    for body in (READ, ACCEPT):
        response = client.post(API, headers=headers, json=body)
        assert response.status_code == 401 and not response.content
    client.cookies.set(COOKIE_NAME, cookie)
    assert "huo-access" not in client.get("/pilot/").text
    assert client.post(API, headers=headers, json=ACCEPT).status_code == 401
    client.cookies.clear()
    login(client, ctx)
    assert client.post(API, headers=headers, json=READ).json() == PENDING
    preview.rollback()
    assert client.post(API, headers=headers, json=READ).status_code == 409


def test_read_only_session_cannot_see_or_change_access(site, call):
    client, headers, _ = site
    ctx = client.app.state.ctx
    with closing(TestClient(client.app, base_url=BASE, follow_redirects=False)) as viewer:
        viewer.cookies.set(COOKIE_NAME, make_session_token(ctx.access_key, device="looksample"))
        entry = viewer.get("/pilot/")
        assert entry.status_code == 200 and "huo-access" not in entry.text
        for body in (READ, PAIR, REVOKE):
            response = viewer.post(API, headers=headers, json=body)
            assert response.status_code == 403 and not response.content
    assert call() == INITIAL


@pytest.mark.parametrize("event,status", [("rollback", 409), ("logout", 401), ("disabled", 401), ("read", 403)])
def test_access_lost_while_parsing_cannot_commit(event, status, site, call, bundle, monkeypatch):  # noqa: F811
    client, _, preview = site
    ctx = client.app.state.ctx
    parse = fixture._body
    assert call(PAIR) == PENDING

    async def lose_access(request):
        body = await parse(request)
        if event == "rollback":
            preview.rollback()
        elif event == "disabled":
            patch.setattr(ctx, "auth_enabled", False)
        else:
            session = None if event == "logout" else replace(ctx.read_session(request), device="looksample")
            patch.setattr(ctx, "read_session", lambda _: session)
        return body

    with monkeypatch.context() as patch:
        patch.setattr(fixture, "_body", lose_access)
        call(ACCEPT, status)
    assert preview.activate(*bundle)
    assert call() == PENDING


def test_unique_json_fields_and_byte_limit(site, call):
    client, headers, _ = site
    assert client.post(API, content=json.dumps(READ), headers=headers).status_code == 415
    signed = {**headers, "Content-Type": "application/json; charset=utf-8"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800, json.dumps(READ) * 2,
                '{"action":"read",' + json.dumps(PAIR)[1:], '{"revision":1,' + json.dumps(PAIR)[1:],
                '{"mod\\u0065":"full",' + json.dumps(PAIR)[1:], '{"id":"d3",' + json.dumps(REVOKE)[1:],
                '{"action":"pair","revision":NaN,"mode":"read"}'):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    raw = json.dumps(PAIR).encode().ljust(32768)
    assert client.post(API, content=raw + b" ", headers=signed).status_code == 413
    assert call() == INITIAL
    assert client.post(API, content=raw, headers=signed).json() == PENDING


def test_exact_fields_types_and_ids(call):
    for body in (READ, PAIR, ACCEPT, CANCEL, EXPIRE, REVOKE):
        for key in body:
            call({k: v for k, v in body.items() if k != key}, 400)
        for key in ("revision", "id", "mode", "url", "name", "code", "serial"):
            if key not in body:
                call(body | {key: "extra"}, 400)
    for bad in (None, {}, [], 1, "", "Read", "offer", "delete"):
        call({"action": bad}, 400)
    for bad in (None, [], {}, True, False, -1, 0.0, "0", 2**53):
        call(PAIR | {"revision": bad}, 400)
    for bad in (None, [], {}, True, 1, "", "Full", "read\n", "write", "admin"):
        call(PAIR | {"mode": bad}, 400)
    for bad in (None, [], {}, 1, True, "", "d0", "d01", "d1\n", "d1١", "d1000", "D1", "../d1"):
        call(REVOKE | {"id": bad}, 400)
    assert call() == INITIAL


def test_conflicting_writes_leave_the_pending_request_intact(call):
    assert call(PAIR) == PENDING
    for body in (PAIR, ACCEPT, CANCEL, EXPIRE, REVOKE):
        for revision in (0, 2, 2**53 - 1):
            call(body | {"revision": revision}, 409)
    call(PAIR | {"revision": 1, "mode": "full"}, 409)
    for body in (ACCEPT, CANCEL, EXPIRE):
        for other in ("d2", "d5", "d999"):
            call(body | {"id": other}, 409)
    call(REVOKE | {"revision": 1, "id": "d4"}, 409)
    call(REVOKE | {"revision": 1, "id": "d1"}, 403)
    assert call() == PENDING


@pytest.mark.parametrize("mode", ["full", "read"])
def test_accept_preserves_mode_once_and_revoke_removes_only_the_target(mode, call):
    device = {"id": "d4", "mode": mode}
    assert call(PAIR | {"mode": mode}) == PENDING | {"pending": device}
    call(ACCEPT | {"mode": "full"}, 400)
    accepted = INITIAL | {"revision": 2, "serial": 4, "devices": [*DEVICES, device]}
    assert call(ACCEPT) == accepted
    for body in (ACCEPT, CANCEL, EXPIRE):
        call(body | {"revision": 2}, 409)
    assert call() == accepted
    remaining = accepted | {"revision": 3, "devices": [DEVICES[0], DEVICES[2], device]}
    assert call(REVOKE | {"revision": 2}) == remaining
    call(REVOKE | {"revision": 3}, 409)
    assert call() == remaining
    assert call(REVOKE | {"revision": 3, "id": "d4"}) == remaining | {
        "revision": 4, "devices": [DEVICES[0], DEVICES[2]],
    }


@pytest.mark.parametrize("discard", [CANCEL, EXPIRE])
def test_discard_spends_the_id_and_revoke_keeps_an_unrelated_pairing(discard, call):
    assert call(PAIR) == PENDING
    assert call(discard) == INITIAL | {"revision": 2, "serial": 4}
    for body in (ACCEPT, CANCEL, EXPIRE, REVOKE):
        call(body | {"revision": 2, "id": "d4"}, 409)
    device = {"id": "d5", "mode": "full"}
    pending = INITIAL | {"revision": 3, "serial": 5, "pending": device}
    assert call(PAIR | {"revision": 2, "mode": "full"}) == pending
    call(ACCEPT | {"revision": 3}, 409)
    assert call(REVOKE | {"revision": 3}) == pending | {"revision": 4, "devices": [DEVICES[0], DEVICES[2]]}
    assert call(ACCEPT | {"revision": 4, "id": "d5"}) == INITIAL | {
        "revision": 5, "serial": 5, "devices": [DEVICES[0], DEVICES[2], device],
    }


def test_eight_device_limit_counts_seeds_and_revoke_frees_a_slot(call):
    devices = DEVICES.copy()
    revision = 0
    for serial in range(4, 9):
        device = {"id": f"d{serial}", "mode": "read"}
        assert call(PAIR | {"revision": revision})["pending"] == device
        devices.append(device)
        expected = INITIAL | {"revision": revision + 2, "serial": serial, "devices": devices}
        assert call(ACCEPT | {"revision": revision + 1, "id": device["id"]}) == expected
        revision += 2
    call(PAIR | {"revision": 10}, 422)
    assert call() == expected
    assert call(REVOKE | {"revision": 10})["devices"] == [devices[0], *devices[2:]]
    assert call(PAIR | {"revision": 11})["pending"] == {"id": "d9", "mode": "read"}


def test_last_id_is_usable_but_never_recycled(monkeypatch, request):
    # Seed immediately below the boundary instead of issuing nearly 2,000 requests.
    monkeypatch.setattr(fixture, "_initial", lambda: INITIAL | {"revision": 1990, "serial": 998})
    call = request.getfixturevalue("call")
    assert call(PAIR | {"revision": 1990})["pending"] == {"id": "d999", "mode": "read"}
    spent = INITIAL | {"revision": 1992, "serial": 999}
    assert call(EXPIRE | {"revision": 1991, "id": "d999"}) == spent
    call(PAIR | {"revision": 1992}, 422)
    assert call() == spent


def test_two_tabs_can_spend_a_pairing_only_once(site, call):
    client, headers, _ = site
    assert call(PAIR) == PENDING
    ready = Barrier(2, timeout=10)

    def send(body):
        ready.wait()
        return client.post(API, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, (ACCEPT, EXPIRE)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    spent = INITIAL | {"revision": 2, "serial": 4}
    assert winner in (spent, spent | {"devices": [*DEVICES, PENDING["pending"]]})
    assert call() == winner
