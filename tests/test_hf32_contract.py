"""HF-32. Signed-in tabs may change one synthetic helper at a time."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from threading import Barrier
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import agent_chat, aide_looks, aides, shift_left, web
from baton.runner import Runner
from hf22_server import rehearsal
import hf32_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/helpers"
READ = {"action": "read", "helper": "reviewer"}
WRITER = {"helper": "writer"}
WRITE = {"helper": "reviewer", "revision": 0}
ALERTS = WRITE | {"action": "alerts", "enabled": True}
SKILL = WRITE | {"action": "skill", "id": "focus", "enabled": True}
NOTE = WRITE | {"action": "note", "text": "Check contrast"}
REMOVE = WRITE | {"action": "remove", "id": "reviewer-1"}
RESTORE = REMOVE | {"action": "restore"}
DECIDE = WRITE | {"action": "decide", "kind": "suggestion", "value": "kept"}
WRITES = (ALERTS, SKILL, NOTE, REMOVE, RESTORE, DECIDE)
INITIAL = {"helper": "reviewer", "revision": 0, "alerts": False, "skills": [],
           "notes": [], "suggestion": "pending", "shift": "pending"}
FIRST = {"id": "reviewer-1", "text": NOTE["text"], "removed": False}
NOTED = INITIAL | {"revision": 1, "notes": [FIRST]}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The helper rehearsal reached a host service, real store or worker")

    for owner, method in ((web.SelfUpdate, "git"), (web.project_secrets, "windows"), (aides, "every"),
                          (aides, "save"), (aide_looks, "decide"), (shift_left, "apply"),
                          (agent_chat.AgentChats, "create"), (Runner, "submit")):
        monkeypatch.setattr(owner, method, forbidden)
    app, preview = rehearsal(tmp_path, helpers=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    for method in ("read", "append", "save"):
        monkeypatch.setattr(ctx.notes, method, forbidden)
    monkeypatch.setattr(ctx.shift_left, "decide", forbidden)
    # Do not start the application's background workers.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, signed_in(client, preview, bundle), preview


@pytest.fixture
def call(site):
    client, headers, _ = site

    def send(body=READ, status=200):
        response = client.post(API, headers=headers, json=body)
        assert response.status_code == status, (body, response.text)
        return response.json()

    return send


def test_helpers_require_explicit_opt_in(tmp_path, bundle, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web.SelfUpdate, "git", lambda *_: "")
    monkeypatch.setattr(web.project_secrets, "windows", lambda: None)
    app, preview = rehearsal(tmp_path)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        headers = signed_in(client, preview, bundle)
        assert "huo-helpers" not in client.get("/pilot/").text
        assert client.get(API, headers=headers).status_code == 404
        assert client.post(API, headers=headers, json=NOTE).status_code == 405


def test_rehearsals_share_neither_helpers_nor_sessions(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _ = site
    assert call(NOTE) == NOTED
    app, preview = rehearsal(tmp_path, helpers=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == INITIAL
    assert call() == NOTED


def test_reads_and_writes_require_session_pins_origin_and_csrf(site, monkeypatch):
    client, headers, preview = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-helpers" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    for body in (READ, NOTE):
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
    for body, expected in ((READ, INITIAL), (NOTE, NOTED)):
        response = client.post(API, headers={**headers, "Sec-Fetch-Site": "same-origin"}, json=body)
        assert response.status_code == 200 and response.json() == expected
        assert "no-store" in response.headers["cache-control"]
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
    assert [entry.args[1] for entry in guard.call_args_list] == [ctx.csrf_token] * 2
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    assert "huo-helpers" not in client.get("/pilot/").text
    for body in (READ, REMOVE | {"revision": 1}):
        assert client.post(API, headers=headers, json=body).status_code == 401
    login(client, ctx)
    preview.rollback()
    assert client.post(API, headers=headers, json=READ).status_code == 409


@pytest.mark.parametrize("event,status", [("rollback", 409), ("logout", 401)])
def test_access_lost_while_parsing_cannot_commit(event, status, site, call, bundle, monkeypatch):  # noqa: F811
    client, _, preview = site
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
        call(NOTE, status)
    assert preview.activate(*bundle)
    assert call() == INITIAL


def test_only_the_exact_pilot_post_is_available(site, call):
    client, headers, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/reviewer", "/api/aides", "/api/aides/reviewer/memory", "/notes/save",
                 "/api/chat-notes/append", "/api/shift-left/example/apply", "/pilot/api/tasks", "/pilot/api/inbox"):
        assert client.post(path, headers=headers, json=NOTE).status_code == 405
    for path in ("/helpers", "/notes", "/api/aides", "/api/chat-notes", "/api/shift-left/example"):
        assert client.get(path).status_code == 404
    assert client.post(API + "?helper=writer", headers=headers, json=NOTE).status_code == 422
    assert call() == INITIAL


def test_requires_one_bounded_json_object_with_unique_keys(site, call):
    client, headers, _ = site
    assert client.post(API, headers=headers, content=json.dumps(READ)).status_code == 415
    signed = {**headers, "Content-Type": "application/json"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    assert client.post(API, content=json.dumps(NOTE).ljust(8193), headers=signed).status_code == 413
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800, json.dumps(READ) * 2,
                '{"helper":"writer",' + json.dumps(NOTE)[1:], '{"revision":1,' + json.dumps(NOTE)[1:],
                '{"action":"read",' + json.dumps(NOTE)[1:], json.dumps(NOTE).replace('"text":', '"text":"x","text":')):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    assert call() == INITIAL


def test_exact_fields_and_types_only(call):
    for body in (READ, *WRITES):
        for key in body:
            call({k: v for k, v in body.items() if k != key}, 400)
        for key in ("scope", "command", "path", "agent", "target", "text", "revision", "id", "enabled", "kind", "value"):
            if key not in body:
                call(body | {key: NOTE.get(key, "override")}, 400)
    for bad in (None, {}, [], 1, "", "Read", "apply", "run"):
        call(READ | {"action": bad}, 400)
    for bad in (None, {}, [], 1, "", "Reviewer", "writer ", "global", "../reviewer"):
        for body in (READ, NOTE):
            call(body | {"helper": bad}, 400)
    for bad in (None, [], {}, True, False, -1, 0.0, "0", 2**53):
        call(NOTE | {"revision": bad}, 400)
    for bad in (None, [], {}, 0, 1, "true"):
        for body in (ALERTS, SKILL):
            call(body | {"enabled": bad}, 400)
    for bad in (None, [], {}, 1, "", "alerts", "Shift", "accept", "applied"):
        for key in ("kind", "value"):
            call(DECIDE | {key: bad}, 400)
    assert call() == INITIAL


def test_scoped_ids_distinguish_malformed_from_missing(call):
    for bad in (None, {}, [], 1, "", "Focus", "links", "headings", "reviewer-1"):
        call(SKILL | {"id": bad}, 400)
    for bad in ("focus", "contrast"):
        call(SKILL | WRITER | {"id": bad}, 400)
    for action in (REMOVE, RESTORE):
        for bad in (None, {}, [], 1, "", "writer-1", "reviewer-0", "reviewer-21", "reviewer-01",
                    "reviewer-١", "reviewer-1\n", "../reviewer-1"):
            call(action | {"id": bad}, 400)
        for key in ("reviewer-1", "reviewer-20"):
            call(action | {"id": key}, 409)
    assert call() == INITIAL
    assert call(READ | WRITER) == INITIAL | WRITER


def test_helpers_do_not_share_revisions_notes_decisions_or_preferences(call):
    assert call(NOTE) == NOTED
    assert call(READ | WRITER) == INITIAL | WRITER
    writer = INITIAL | WRITER | {"revision": 1, "notes": [FIRST | {"id": "writer-1"}]}
    assert call(NOTE | WRITER) == writer
    for action in (REMOVE, RESTORE):
        call(action | WRITER | {"revision": 1}, 400)
        call(action | {"revision": 1, "id": "writer-1"}, 400)
    reviewer = NOTED | {"revision": 2, "suggestion": "kept"}
    assert call(DECIDE | {"revision": 1}) == reviewer
    assert call(READ | WRITER) == writer
    writer |= {"revision": 2, "alerts": True}
    assert call(ALERTS | WRITER | {"revision": 1}) == writer
    writer |= {"revision": 3, "skills": ["links"]}
    assert call(SKILL | WRITER | {"revision": 2, "id": "links"}) == writer
    assert call() == reviewer
    assert call(REMOVE | {"revision": 2}) == reviewer | {"revision": 3, "notes": [FIRST | {"removed": True}]}
    assert call(READ | WRITER) == writer


@pytest.mark.parametrize("helper,first,second", [("reviewer", "contrast", "focus"), ("writer", "headings", "links")])
def test_alerts_and_skills_reject_no_ops_and_preserve_enable_order(call, helper, first, second):
    initial = INITIAL | {"helper": helper}
    alerts = ALERTS | {"helper": helper}
    skill = SKILL | {"helper": helper, "id": first}
    call(alerts | {"enabled": False}, 409)
    call(skill | {"enabled": False}, 409)
    assert call(alerts) == initial | {"revision": 1, "alerts": True}
    call(alerts | {"revision": 1}, 409)
    assert call(alerts | {"revision": 1, "enabled": False}) == initial | {"revision": 2}
    assert call(skill | {"revision": 2}) == initial | {"revision": 3, "skills": [first]}
    call(skill | {"revision": 3}, 409)
    assert call(skill | {"revision": 3, "id": second}) == initial | {"revision": 4, "skills": [first, second]}
    assert call(skill | {"revision": 4, "enabled": False}) == initial | {"revision": 5, "skills": [second]}
    assert call(skill | {"revision": 5}) == initial | {"revision": 6, "skills": [second, first]}


def test_note_requires_trimmed_plain_text_and_counts_unicode_code_points(site, call):
    client, headers, _ = site
    for bad in (None, [], {}, 1, "", " ", " untrimmed", "untrimmed ", "\ufeffa", "a\u00a0", "\u2028a", "a\u3000", "𐐀" * 401):
        call(NOTE | {"text": bad}, 400)
    signed = {**headers, "Content-Type": "application/json; charset=utf-8"}
    for code in (*range(32), 127, 0xd800, 0xdfff):
        raw = json.dumps(NOTE | {"text": "a" + chr(code) + "b"})
        assert client.post(API, headers=signed, content=raw).status_code == 400
    assert call() == INITIAL
    notes = []
    for index, text in enumerate(("𐐀" * 400, "A", "\u0085", "<note>  $HOME & 'quoted'"), 1):
        raw = json.dumps(NOTE | {"text": text, "revision": index - 1})
        response = client.post(API, headers=signed, content=raw)
        notes.append({"id": f"reviewer-{index}", "text": text, "removed": False})
        assert response.status_code == 200 and response.json() == INITIAL | {"revision": index, "notes": notes}


def test_removal_preserves_order_ids_and_case_sensitive_uniqueness(call):
    assert call(NOTE) == NOTED
    call(NOTE | {"revision": 1}, 409)
    call(RESTORE | {"revision": 1}, 409)
    deleted = FIRST | {"removed": True}
    assert call(REMOVE | {"revision": 1}) == INITIAL | {"revision": 2, "notes": [deleted]}
    call(REMOVE | {"revision": 2}, 409)
    call(NOTE | {"revision": 2}, 409)
    second = FIRST | {"id": "reviewer-2", "text": NOTE["text"].lower()}
    assert call(NOTE | {"revision": 2, "text": second["text"]}) == INITIAL | {"revision": 3, "notes": [deleted, second]}
    assert call(RESTORE | {"revision": 3}) == INITIAL | {"revision": 4, "notes": [FIRST, second]}
    call(RESTORE | {"revision": 4}, 409)


def test_removed_notes_still_count_toward_each_helpers_limit(call):
    notes = []
    for revision in range(20):
        text = f"Note {revision + 1}"
        notes.append({"id": f"reviewer-{revision + 1}", "text": text, "removed": False})
        assert call(NOTE | {"revision": revision, "text": text}) == INITIAL | {"revision": revision + 1, "notes": notes}
    call(NOTE | {"revision": 20}, 409)
    call(REMOVE | {"revision": 20, "id": "reviewer-20"})
    call(NOTE | {"revision": 21}, 409)
    assert call(NOTE | WRITER) == NOTED | WRITER | {"notes": [FIRST | {"id": "writer-1"}]}
    assert call(RESTORE | {"revision": 21, "id": "reviewer-20"}) == INITIAL | {"revision": 22, "notes": notes}


@pytest.mark.parametrize("kind,other", [("suggestion", "shift"), ("shift", "suggestion")])
def test_decisions_are_independent_and_require_undo_before_changing(call, kind, other):
    decision = DECIDE | {"kind": kind}
    call(decision | {"value": "pending"}, 409)
    assert call(decision) == INITIAL | {"revision": 1, kind: "kept"}
    both = INITIAL | {"revision": 2, kind: "kept", other: "dismissed"}
    assert call(DECIDE | {"revision": 1, "kind": other, "value": "dismissed"}) == both
    for key in (kind, other):
        for value in ("kept", "dismissed"):
            call(DECIDE | {"kind": key, "revision": 2, "value": value}, 409)
    assert call(decision | {"revision": 2, "value": "pending"}) == both | {"revision": 3, kind: "pending"}
    assert call(DECIDE | {"revision": 3, "kind": other, "value": "pending"}) == INITIAL | {"revision": 4}
    assert call(decision | {"revision": 4, "value": "dismissed"}) == INITIAL | {"revision": 5, kind: "dismissed"}
    assert call(READ | WRITER) == INITIAL | WRITER


def test_stale_and_future_writes_do_not_advance_the_revision(call):
    assert call(NOTE) == NOTED
    for body in WRITES:
        for revision in (0, 2, 2**53 - 1):
            call(body | {"revision": revision}, 409)
    assert call() == NOTED


@pytest.mark.parametrize("second", [ALERTS, ALERTS | WRITER])
def test_tabs_can_spend_a_revision_once_per_helper(site, call, second):
    client, headers, _ = site
    ready = Barrier(2, timeout=10)

    def send(body):
        ready.wait()
        return client.post(API, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, (NOTE, second)))
    alerted = INITIAL | {"revision": 1, "alerts": True}
    if second["helper"] == "writer":
        assert [response.status_code for response in responses] == [200, 200]
        assert [response.json() for response in responses] == [NOTED, alerted | WRITER]
        assert call() == NOTED and call(READ | WRITER) == alerted | WRITER
    else:
        assert sorted(response.status_code for response in responses) == [200, 409]
        winner = next(response.json() for response in responses if response.status_code == 200)
        assert winner in (NOTED, alerted) and call() == winner
