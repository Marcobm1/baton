"""HF-30. Exercise one shared synthetic inbox without answering real requests."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from threading import Barrier
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import agent_chat, aide_looks, chat_claude, marks, web
from hf22_server import rehearsal
import hf30_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/inbox"
NOW = 1_800_000_000_123
HOUR = 3_600_000
IDS = ("permission", "question", "proposal", "task", "reply", "debate")
READ = {"action": "read"}
ALLOW = {"action": "allow", "id": "permission", "revision": 0}
NOTIFY = {"action": "notify", "revision": 0}


def snapshot(revision=0, *, now=NOW, claimed=False, all_seen=False, **changes):
    keys = (*IDS, "arrival") if "arrival" in changes else IDS
    items = [{"id": key, "seen": all_seen or key == "debate", "until": 0, "result": ""}
             | changes.get(key, {}) for key in keys]
    return {"revision": revision, "now": now, "claimed": claimed, "items": items}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The inbox reached a real action or a host service")

    for owner, method in ((web.SelfUpdate, "git"), (web.project_secrets, "windows"), (marks, "save"),
                          (aide_looks, "decide"), (agent_chat.AgentChats, "create"), (agent_chat.AgentChat, "answer"),
                          (chat_claude.ClaudeChat, "answer"), (chat_claude.ClaudeChat, "reply")):
        monkeypatch.setattr(owner, method, forbidden)
    clock = Mock(return_value=NOW)
    app, preview = rehearsal(tmp_path, inbox=True, inbox_clock=clock)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    # Entering TestClient would start Baton's background workers.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, signed_in(client, preview, bundle), preview, clock


@pytest.fixture
def call(site):
    client, headers, _, _ = site

    def send(action="read", revision=None, key=None, *, status=200):
        body = {"action": action}
        if revision is not None:
            body["revision"] = revision
        if key is not None:
            body["id"] = key
        response = client.post(API, headers=headers, json=body)
        assert response.status_code == status, (body, response.text)
        return response.json()

    return send


def test_inbox_requires_explicit_opt_in(tmp_path, bundle, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web.SelfUpdate, "git", lambda *_: "")
    monkeypatch.setattr(web.project_secrets, "windows", lambda: None)
    app, preview = rehearsal(tmp_path)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        headers = signed_in(client, preview, bundle)
        assert "huo-inbox" not in client.get("/pilot/").text
        assert client.get(API, headers=headers).status_code == 404
        assert client.post(API, headers=headers, json=ALLOW).status_code == 405


def test_rehearsals_do_not_share_state_or_session(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _, _ = site
    assert call("notify", 0) == snapshot(1, arrival={})
    assert call("claim", 1) == snapshot(2, arrival={}, claimed=True)
    app, preview = rehearsal(tmp_path, inbox=True, inbox_clock=lambda: NOW + 1)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == snapshot(now=NOW + 1)
        assert other.post(API, headers=signed, json=ALLOW).json() == snapshot(
            1, now=NOW + 1, permission={"seen": True, "result": "allow"})
    assert call() == snapshot(2, arrival={}, claimed=True)


def test_pins_origin_session_and_csrf_on_reads_and_writes(site, monkeypatch):
    client, headers, preview, _ = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-inbox" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    for body in (READ, ALLOW):
        for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
            without = {k: v for k, v in headers.items() if k != key}
            for bad in (without, {**headers, key: "wrong"}, [*headers.items(), (key, headers[key])]):
                assert client.post(API, headers=bad, json=body).status_code == status
        for bad in ({**headers, "Origin": BASE + ":8080"}, {**headers, "Origin": "https://127.0.0.1"},
                    {**headers, "Origin": "http://other.test", "X-Forwarded-Host": "other.test"},
                    {**headers, "Sec-Fetch-Site": "same-site"}, {**headers, "Sec-Fetch-Site": "cross-site"},
                    [*headers.items(), ("Host", "127.0.0.1"), ("Host", "127.0.0.1")],
                    [*headers.items(), ("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "same-origin")]):
            assert client.post(API, headers=bad, json=body).status_code == 403
        assert client.post(API, headers={**headers, "Host": "other.test"}, json=body).status_code == 400
        assert client.post(API, headers={**headers, "Authorization": "Bearer invalid"}, json=body).status_code == 401
    guard.reset_mock()
    for body, expected in ((READ, snapshot()), (NOTIFY, snapshot(1, arrival={}))):
        response = client.post(API, headers={**headers, "Sec-Fetch-Site": "same-origin"}, json=body)
        assert response.status_code == 200 and response.json() == expected
        assert "no-store" in response.headers["cache-control"]
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
    assert [call.args[1] for call in guard.call_args_list] == [ctx.csrf_token] * 2
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    assert "huo-inbox" not in client.get("/pilot/").text
    for body in (READ, ALLOW | {"revision": 1}):
        assert client.post(API, headers=headers, json=body).status_code == 401
    login(client, ctx)
    preview.rollback()
    assert client.post(API, headers=headers, json=READ).status_code == 409


@pytest.mark.parametrize("event,status", [("rollback", 409), ("logout", 401)])
def test_access_lost_while_parsing_cannot_commit(event, status, site, call, bundle, monkeypatch):  # noqa: F811
    client, _, preview, _ = site
    parse = fixture._body

    async def lose_access(request):
        body = await parse(request)
        if event == "rollback":
            preview.rollback()
        else:
            patch.setattr(client.app.state.ctx, "read_session", lambda _: None)
        return body

    with monkeypatch.context() as patch:
        patch.setattr(fixture, "_body", lose_access)
        call("allow", 0, "permission", status=status)
    assert preview.activate(*bundle)
    assert call() == snapshot()


def test_only_post_and_one_bounded_json_object(site, call):
    client, headers, _, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/permission", "/api/workspace/marks", "/api/agents/pilot-a/permission",
                 "/api/agents/pilot-a/question", "/api/aides/helper/proposals/proposal", "/api/chat", "/pilot/api/projects"):
        assert client.post(path, headers=headers, json=ALLOW).status_code == 405
    assert client.post(API + "?id=task", headers=headers, json=ALLOW).status_code == 422
    assert client.post(API, headers=headers, content=json.dumps(READ)).status_code == 415
    signed = {**headers, "Content-Type": "application/json"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    assert client.post(API, content=json.dumps(READ).ljust(4097), headers=signed).status_code == 413
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800, '{"action":"deny",' + json.dumps(ALLOW)[1:],
                '{"id":"task",' + json.dumps(ALLOW)[1:], '{"revision":1,' + json.dumps(ALLOW)[1:]):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    assert call() == snapshot()


def test_schema_refuses_extra_missing_aliased_or_privileged_fields(site, call):
    client, headers, _, _ = site

    def reject(body):
        response = client.post(API, headers=headers, json=body)
        assert response.status_code == 400 and response.json() == {"detail": "Invalid inbox request"}

    for body in (READ, NOTIFY, {"action": "claim", "revision": 0}, {"action": "markAll", "revision": 0}, ALLOW):
        for key in body:
            reject({k: v for k, v in body.items() if k != key})
        for extra in ({"url": "https://other.test"}, {"text": "private"}, {"command": "run"}, {"until": NOW},
                      {"seen": True}, {"claimed": False}, {"result": "allow"}, {"now": NOW}):
            reject(body | extra)
    reject(READ | {"revision": 0})
    reject(NOTIFY | {"id": "arrival"})
    for revision in (None, False, True, 0.0, -1, 2**53, "0", {}):
        reject(ALLOW | {"revision": revision})
    for key in ("", "Permission", "permission ", "../task", "https://other.test", None, [], {}):
        reject(ALLOW | {"id": key})
    for action in ("", "allow ", "Allow", "run", "reply", "open", None, [], {}):
        reject(ALLOW | {"action": action})
    assert call() == snapshot()


def test_seen_unread_and_mark_all_are_independent_of_decisions(call):
    assert call("seen", 0, "task") == snapshot(1, task={"seen": True})
    assert call("seen", 1, "task") == snapshot(2, task={"seen": True})
    assert call("unread", 2, "task") == snapshot(3)
    assert call("unread", 3, "task") == snapshot(4)
    assert call("unread", 4, "debate") == snapshot(5, debate={"seen": False})
    call("snooze", 5, "question")
    call("notify", 6)
    sleeping = {"until": NOW + HOUR}
    assert call("markAll", 7) == snapshot(8, all_seen=True, question=sleeping, arrival={})
    assert call("markAll", 8) == snapshot(9, all_seen=True, question=sleeping, arrival={})
    assert call("unread", 9, "question") == snapshot(
        10, all_seen=True, question=sleeping | {"seen": False}, arrival={})


@pytest.mark.parametrize("key", ["question", "proposal"])
def test_snooze_uses_server_clock_and_keeps_expired_deadlines(site, call, key):
    clock = site[3]
    call("wake", 0, key, status=409)
    end = NOW + HOUR
    sleeping = {key: {"until": end}}
    assert call("snooze", 0, key) == snapshot(1, **sleeping)
    clock.return_value = end - 1
    call("snooze", 1, key, status=409)
    assert call() == snapshot(1, now=end - 1, **sleeping)
    clock.return_value = end
    assert call() == snapshot(1, now=end, **sleeping)
    assert call("snooze", 1, key) == snapshot(2, now=end, **{key: {"until": end + HOUR}})
    assert call("wake", 2, key) == snapshot(3, now=end)
    call("wake", 3, key, status=409)
    call("snooze", 3, key)
    clock.return_value = end + HOUR + 1
    assert call() == snapshot(4, now=clock.return_value, **{key: {"until": end + HOUR}})
    assert call("wake", 4, key) == snapshot(5, now=clock.return_value)


@pytest.mark.parametrize("key,action,other", [
    ("permission", "allow", "deny"), ("permission", "deny", "allow"),
    ("question", "compact", "wide"), ("question", "wide", "compact"),
    ("proposal", "accept", "dismiss"), ("proposal", "dismiss", "accept"),
])
def test_decision_is_final_even_when_marked_unread(call, key, action, other):
    revision = 0
    if key != "permission":
        call("snooze", revision, key)
        revision += 1
    resolved = {key: {"seen": True, "result": action}}
    assert call(action, revision, key) == snapshot(revision + 1, **resolved)
    assert call("unread", revision + 1, key) == snapshot(revision + 2, **{key: {"result": action}})
    for invalid in (action, other, "snooze", "wake"):
        call(invalid, revision + 2, key, status=409)
    if action != "dismiss":
        call("restore", revision + 2, key, status=409)
    assert call("seen", revision + 2, key) == snapshot(revision + 3, **resolved)


def test_restore_only_reopens_a_dismissed_proposal(call):
    call("restore", 0, "proposal", status=409)
    call("dismiss", 0, "proposal")
    assert call("restore", 1, "proposal") == snapshot(2)
    call("restore", 2, "proposal", status=409)
    assert call("accept", 2, "proposal") == snapshot(3, proposal={"result": "accept", "seen": True})
    call("restore", 3, "proposal", status=409)


def test_actions_cannot_target_another_kind_of_item(call):
    call("seen", 0, "arrival", status=409)
    call("notify", 0)
    for key in (*IDS, "arrival"):
        for target, actions in (("permission", ("allow", "deny")), ("question", ("compact", "wide")),
                                ("proposal", ("accept", "dismiss", "restore"))):
            if key != target:
                for action in actions:
                    call(action, 1, key, status=409)
        if key not in ("question", "proposal"):
            for action in ("snooze", "wake"):
                call(action, 1, key, status=409)
    assert call() == snapshot(1, arrival={})


def test_only_one_alert_and_only_for_an_unseen_arrival(call):
    call("claim", 0, status=409)
    assert call("notify", 0) == snapshot(1, arrival={})
    call("notify", 1, status=409)
    assert call("seen", 1, "arrival") == snapshot(2, arrival={"seen": True})
    call("claim", 2, status=409)
    assert call("unread", 2, "arrival") == snapshot(3, arrival={})
    assert call("claim", 3) == snapshot(4, claimed=True, arrival={})
    call("claim", 4, status=409)
    call("markAll", 4)
    assert call("unread", 5, "arrival") == snapshot(6, claimed=True, all_seen=True, arrival={"seen": False})
    call("claim", 6, status=409)
    call("notify", 6, status=409)


def test_stale_and_future_writes_cannot_change_another_row_or_claim_an_alert(call):
    call("notify", 0)
    for revision in (0, 2):
        for action in ("markAll", "claim"):
            call(action, revision, status=409)
        for key, action in (("permission", "allow"), ("question", "snooze"), ("task", "seen")):
            call(action, revision, key, status=409)
    assert call() == snapshot(1, arrival={})


def test_two_tabs_cannot_spend_the_same_revision_or_claim_twice(site, call):
    client, headers, _, _ = site

    def race(first, second):
        ready = Barrier(2, timeout=10)

        def send(body):
            ready.wait()
            return client.post(API, headers=headers, json=body)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(send, (first, second)))
        assert sorted(response.status_code for response in responses) == [200, 409]
        winner = next(response.json() for response in responses if response.status_code == 200)
        assert call() == winner
        return winner

    winner = race(ALLOW, ALLOW | {"action": "deny"})
    assert winner in [snapshot(1, permission={"seen": True, "result": result}) for result in ("allow", "deny")]
    assert race({"action": "seen", "id": "task", "revision": 1},
                {"action": "seen", "id": "reply", "revision": 1})["revision"] == 2
    arrival = call("notify", 2)
    claim = {"action": "claim", "revision": 3}
    assert race(claim, claim) == arrival | {"claimed": True, "revision": 4}
