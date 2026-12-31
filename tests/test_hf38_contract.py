"""HF-38. Exercise machine consent without inspecting or changing the host."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import re
from threading import Barrier
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import web
from baton.auth import COOKIE_NAME, make_session_token
from hf22_server import rehearsal
import hf38_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/machines"
INITIAL = {"revision": 0, "worker": True, "tool": True, "mcp": False, "cache": True, "ticket": None}
STOPPED = INITIAL | {"revision": 1, "worker": False}
READ = {"action": "read"}
STOP = {"action": "prepare", "revision": 0, "operation": "stop"}
CLEAN = STOP | {"operation": "clean"}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The machines rehearsal reached a host service")

    monkeypatch.setattr(web.SelfUpdate, "git", forbidden)
    monkeypatch.setattr(web.project_secrets, "windows", forbidden)
    clock = Mock(return_value=100.0)
    app, preview = rehearsal(tmp_path, machines=True, machines_clock=clock)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    for target, methods in (
        (ctx.machines, ("refresh_local", "list_machines")),
        (ctx.runner, ("cancel",)),
        (ctx.cleaner, ("run",)),
        (ctx.user_tools, ("overview", "set_enabled", "run")),
        (ctx.mcp, ("all", "switch", "save", "give")),
        (ctx.updater, ("check", "request_manual", "restart_now")),
    ):
        for method in methods:
            monkeypatch.setattr(target, method, forbidden)
    # Keep lifespan off so no background workers start.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, signed_in(client, preview, bundle), preview, clock


@pytest.fixture
def call(site):
    client, headers, _, _ = site

    def send(body=READ, status=200, *, via=client):
        response = via.post(API, headers=headers, json=body)
        assert response.status_code == status
        assert "no-store" in response.headers["cache-control"]
        if status != 200:
            assert not response.content
            return
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
        return response.json()

    return send


def confirmation(call, body=STOP, **kwargs):
    prepared = call(body, **kwargs)
    assert re.fullmatch("[0-9a-f]{32}", prepared["ticket"])
    assert prepared == call(**kwargs) | {"ticket": prepared["ticket"]}
    return body | {"action": "confirm", "ticket": prepared["ticket"]}


def test_opt_in_and_isolation(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _, _ = site
    assert call() == INITIAL
    assert call(confirmation(call)) == STOPPED
    app, preview = rehearsal(tmp_path, usage=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        signed = signed_in(client, preview, bundle)
        assert "huo-machines" not in client.get("/pilot/").text
        assert client.get(API, headers=signed).status_code == 404
        assert client.post(API, headers=signed, json=READ).status_code == 405
    app, preview = rehearsal(tmp_path, machines=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == INITIAL
    assert call() == STOPPED


def test_only_the_exact_pilot_post_is_available(site, call):
    client, headers, _, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/stop", "/pilot/api/usage", "/machines/restart", "/tools/examples",
                 "/api/mcp-servers/switch", "/api/settings/cleaning/run", "/self-update"):
        assert client.post(path, headers=headers, json=STOP).status_code == 405
    for path in ("/machines", "/machines/inspection", "/api/machines", "/api/mcp-servers", "/tools"):
        assert client.get(path).status_code == 404
    assert client.post(API + "?operation=stop", headers=headers, json=STOP).status_code == 400
    assert call() == INITIAL


def test_pins_origin_and_csrf_on_every_action(site, call, monkeypatch):
    client, headers, _, _ = site
    ctx = client.app.state.ctx
    assert f'<meta name="huo-machines" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    confirm = confirmation(call)
    cancel = confirm | {"action": "cancel"}
    for body in (READ, STOP, confirm, cancel):
        for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
            without = {k: v for k, v in headers.items() if k != key}
            for bad in (without, {**headers, key: "wrong"}, [*headers.items(), (key, headers[key])]):
                response = client.post(API, headers=bad, json=body)
                assert response.status_code == status and not response.content
                assert "no-store" in response.headers["cache-control"]
    for bad in ({"Origin": BASE + ":8080"}, {"Origin": "https://127.0.0.1"}, {"Sec-Fetch-Site": "same-site"}):
        assert client.post(API, headers=headers | bad, json=confirm).status_code == 403
    for pair in (("Host", "127.0.0.1"), ("Sec-Fetch-Site", "same-origin")):
        assert client.post(API, headers=[*headers.items(), pair, pair], json=confirm).status_code == 403
    assert client.post(API, headers=headers | {"Host": "other.test"}, json=confirm).status_code == 400
    assert client.post(API, headers=headers | {"Authorization": "Bearer invalid"}, json=confirm).status_code == 401
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    headers["Sec-Fetch-Site"] = "same-origin"
    assert call(cancel) == INITIAL
    assert call(confirmation(call)) == STOPPED
    assert [entry.args[1] for entry in guard.call_args_list] == [ctx.csrf_token] * 4


def test_read_only_and_revoked_sessions_cannot_act(site, call):
    client, _, _, _ = site
    ctx = client.app.state.ctx
    confirm = confirmation(call)
    with closing(TestClient(client.app, base_url=BASE, follow_redirects=False)) as viewer:
        viewer.cookies.set(COOKIE_NAME, make_session_token(ctx.access_key, device="looksample"))
        entry = viewer.get("/pilot/")
        assert entry.status_code == 200 and "huo-machines" not in entry.text
        for body in (READ, STOP, confirm, confirm | {"action": "cancel"}):
            call(body, 403, via=viewer)
    cookie = client.cookies.get(COOKIE_NAME)
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    call(READ, 401)
    client.cookies.set(COOKIE_NAME, cookie)
    call(confirm, 401)
    client.cookies.clear()
    login(client, ctx)
    call(confirm, 409)
    assert call() == INITIAL


@pytest.mark.parametrize("event,status", [("rollback", 409), ("logout", 401), ("disabled", 401), ("read", 403)])
def test_recheck_access_after_parsing(event, status, site, call, bundle, monkeypatch):  # noqa: F811
    client, _, preview, _ = site
    ctx = client.app.state.ctx
    parse = fixture._body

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

    confirm = confirmation(call)
    for body in (READ, STOP, confirm, confirm | {"action": "cancel"}):
        with monkeypatch.context() as patch:
            patch.setattr(fixture, "_body", lose_access)
            call(body, status)
        assert preview.activate(*bundle)
        assert call() == INITIAL


def test_strict_json_and_exact_fields(site, call):
    client, headers, _, _ = site
    assert client.post(API, content=json.dumps(READ), headers=headers).status_code == 415
    signed = headers | {"Content-Type": "application/json; charset=utf-8"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800, json.dumps(READ) * 2,
                '{"action":"read",' + json.dumps(STOP)[1:], '{"oper\\u0061tion":"clean",' + json.dumps(STOP)[1:]):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    raw = json.dumps(READ).encode().ljust(32768)
    assert client.post(API, content=raw + b" ", headers=signed).status_code == 413
    assert client.post(API, content=raw, headers=signed).json() == INITIAL
    confirm = confirmation(call)
    for body in (READ, STOP, confirm, confirm | {"action": "cancel"}):
        for key in body:
            call({k: v for k, v in body.items() if k != key}, 400)
        for key in ("revision", "ticket", "operation", "worker", "path", "command", "id"):
            if key not in body:
                call(body | {key: "extra"}, 400)
    for bad in (None, {}, [], 1, "", "Read", "restart", "enableMCP", "stop\n"):
        call({"action": bad}, 400)
        call(STOP | {"operation": bad}, 400)
    for bad in (None, [], {}, True, False, -1, 0.0, "0", 2**53):
        call(STOP | {"revision": bad}, 400)
    for bad in (None, [], {}, True, 0, 0.0):
        call(confirm | {"ticket": bad}, 400)
    assert call() == INITIAL


def test_each_operation_changes_one_field_once(call):
    state = INITIAL
    call(STOP | {"operation": "enableTool"}, 409)
    call(STOP | {"operation": "disableMcp"}, 409)
    for operation, field in (("stop", "worker"), ("clean", "cache"), ("disableTool", "tool"),
                             ("enableTool", "tool"), ("enableMcp", "mcp"), ("disableMcp", "mcp")):
        body = STOP | {"operation": operation, "revision": state["revision"]}
        confirm = confirmation(call, body)
        assert call() == state
        state = state | {field: not state[field], "revision": state["revision"] + 1}
        assert call(confirm) == state
        call(confirm, 409)
        call(body | {"revision": state["revision"]}, 409)
        assert call() == state


def test_replace_bind_and_cancel_without_leaking_tickets(call, caplog):
    caplog.set_level("DEBUG")
    original = confirmation(call)
    current = confirmation(call)
    assert original != current
    call(original, 409)
    call(current | {"operation": "clean"}, 409)
    for ticket in ("", "0", "0" * 32, "A" * 32, "x" * 33, "\u2603"):
        call(current | {"ticket": ticket}, 409)
    cancel = current | {"action": "cancel"}
    assert call(cancel) == INITIAL
    call(cancel, 409)
    call(current, 409)
    assert call() == INITIAL
    assert original["ticket"] not in caplog.text and current["ticket"] not in caplog.text


def test_expiry_is_exclusive_and_reads_do_not_extend_it(site, call):
    _, _, _, clock = site
    old = confirmation(call)
    clock.return_value = 159.999
    assert call() == INITIAL
    clock.return_value = 160.0
    call(old, 409)
    call(old | {"action": "cancel"}, 409)
    fresh = confirmation(call)
    clock.return_value = 219.999
    assert call(fresh) == STOPPED


def test_other_sessions_cannot_use_or_replace_consent(site, call):
    client, _, _, _ = site
    with closing(TestClient(client.app, base_url=BASE, follow_redirects=False)) as other:
        login(other, client.app.state.ctx)
        first = confirmation(call)
        second = confirmation(call, CLEAN, via=other)
        for action in ("cancel", "confirm"):
            call(first | {"action": action}, 409, via=other)
            call(second | {"action": action}, 409)
        for revision in (1, 2**53 - 1):
            call(STOP | {"revision": revision}, 409)
            call(first | {"revision": revision}, 409)
        assert call(first) == STOPPED
        call(CLEAN, 409, via=other)
        call(second, 409, via=other)
        call(second | {"revision": 1}, 409, via=other)
        assert call(via=other) == STOPPED


def test_concurrent_confirmations_commit_once(site, call):
    client, headers, _, _ = site
    confirm = confirmation(call)
    ready = Barrier(2, timeout=10)

    def send():
        ready.wait()
        return client.post(API, headers=headers, json=confirm).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(send) for _ in range(2)]
        assert sorted(f.result() for f in futures) == [200, 409]
    assert call() == STOPPED
