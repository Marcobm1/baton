"""HF-31. Signed-in tabs may edit only their rehearsal's synthetic queue."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from threading import Barrier
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import agent_chat, web
from baton.runner import Runner
from hf22_server import rehearsal
import hf31_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/tasks"
ORDER = ["pilot-notes", *(f"q-{n}" for n in range(1, 13))]
INITIAL = {"revision": 0, "order": ORDER, "created": [], "retries": []}
DRAFT = {"project": "Atlas", "title": "Check the index", "description": "Open the map.\nReview labels.",
         "model": "Astra", "effort": "xhigh", "fast": True}
READ = {"action": "read"}
CREATE = {"action": "create", "revision": 0, "draft": DRAFT}
RETRY = {"action": "retry", "revision": 0, "id": "h-1"}
MOVE = {"action": "move", "revision": 0, "id": "q-12", "index": 0}
CREATED = INITIAL | {"revision": 1, "order": [*ORDER, "new-1"], "created": [DRAFT]}
RETRIED = INITIAL | {"revision": 1, "order": [*ORDER, "retry-1"], "retries": ["h-1"]}
MOVED = INITIAL | {"revision": 1, "order": ["q-12", *ORDER[:-1]]}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The task rehearsal reached a host service, task store or worker")

    monkeypatch.setattr(web.SelfUpdate, "git", forbidden)
    monkeypatch.setattr(web.project_secrets, "windows", forbidden)
    monkeypatch.setattr(agent_chat.AgentChats, "create", forbidden)
    for method in ("submit", "submit_batch", "dispatch", "edit_queue", "retry_limit_stop"):
        monkeypatch.setattr(Runner, method, forbidden)
    app, preview = rehearsal(tmp_path, tasks=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    for method in ("get", "save", "save_many", "save_in_transaction"):
        monkeypatch.setattr(ctx.store, method, forbidden)
    # Entering TestClient as a context manager would start background workers.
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


def test_tasks_require_explicit_opt_in(tmp_path, bundle, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web.SelfUpdate, "git", lambda *_: "")
    monkeypatch.setattr(web.project_secrets, "windows", lambda: None)
    app, preview = rehearsal(tmp_path)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        headers = signed_in(client, preview, bundle)
        assert "huo-tasks" not in client.get("/pilot/").text
        assert client.get(API, headers=headers).status_code == 404
        assert client.post(API, headers=headers, json=CREATE).status_code == 405


def test_rehearsals_share_neither_queue_nor_session(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _ = site
    assert call(CREATE) == CREATED
    app, preview = rehearsal(tmp_path, tasks=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == INITIAL
        assert other.post(API, headers=signed, json=RETRY).json() == RETRIED
    assert call() == CREATED


def test_reads_and_writes_require_pins_origin_session_and_csrf(site, monkeypatch):
    client, headers, preview = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-tasks" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    for body in (READ, CREATE):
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
    for body, expected in ((READ, INITIAL), (CREATE, CREATED)):
        response = client.post(API, headers={**headers, "Sec-Fetch-Site": "same-origin"}, json=body)
        assert response.status_code == 200 and response.json() == expected
        assert "no-store" in response.headers["cache-control"]
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
    assert [entry.args[1] for entry in guard.call_args_list] == [ctx.csrf_token] * 2
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    assert "huo-tasks" not in client.get("/pilot/").text
    for body in (READ, RETRY | {"revision": 1}):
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
        call(CREATE, status)
    assert preview.activate(*bundle)
    assert call() == INITIAL


def test_only_pilot_post_and_no_production_task_routes(site, call):
    client, headers, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/h-1", "/tasks", "/tasks/queue", "/tasks/h-1/retry",
                 "/tasks/pilot-notes/cancel", "/api/tasks", "/pilot/api/inbox", "/pilot/api/projects"):
        assert client.post(path, headers=headers, json=CREATE).status_code == 405
    for path in ("/tasks", "/tasks/new", "/tasks/pilot-notes", "/api/tasks/pilot-notes/events"):
        assert client.get(path).status_code == 404
    assert client.post(API + "?id=h-1", headers=headers, json=RETRY).status_code == 422
    assert call() == INITIAL


def test_only_one_bounded_json_object_with_unique_keys(site, call):
    client, headers, _ = site
    assert client.post(API, headers=headers, content=json.dumps(READ)).status_code == 415
    signed = {**headers, "Content-Type": "application/json"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    assert client.post(API, content=json.dumps(READ).ljust(16385), headers=signed).status_code == 413
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800, '{"action":"read",' + json.dumps(CREATE)[1:],
                '{"revision":1,' + json.dumps(RETRY)[1:], json.dumps(CREATE).replace('"title":', '"title":"x","title":')):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    assert call() == INITIAL


def test_rejects_missing_extra_and_privileged_fields(call):
    for body in (READ, CREATE, RETRY, MOVE):
        for key in body:
            call({k: v for k, v in body.items() if k != key}, 400)
        for key in ("url", "agent", "command", "authority", "order", "retries", "created"):
            call(body | {key: "override"}, 400)
    call(READ | {"revision": 0}, 400)
    call(RETRY | {"index": 1}, 400)
    call(MOVE | {"draft": DRAFT}, 400)
    call(CREATE | {"id": "new-1"}, 400)
    for key in DRAFT:
        call(CREATE | {"draft": {k: v for k, v in DRAFT.items() if k != key}}, 400)
    for key in ("provider", "agent", "url", "where", "repo", "folder", "permissions", "id"):
        call(CREATE | {"draft": DRAFT | {key: "override"}}, 400)
    for action in ("", "Read", "retry ", "run", "cancel", "launch", None, [], {}):
        call(RETRY | {"action": action}, 400)
    for revision in (None, False, True, 0.0, -1, 2**53, "0", {}):
        call(CREATE | {"revision": revision}, 400)
    assert call() == INITIAL


def test_ids_and_indexes_are_exact_and_bounded(call):
    for key in ("", None, [], {}, 1, "q-1", "pilot-notes", "h-0", "h-01", "h-381", "h-١", "h-1\n", "../h-1"):
        call(RETRY | {"id": key}, 400)
    for key in (None, [], {}, "q-0", "q-01", "q-13", "new-0", "new-41", "retry-01", "retry-381", "h-1", "pilot-access"):
        call(MOVE | {"id": key}, 400)
    for index in (None, False, True, 0.0, -1, 53, "0", []):
        call(MOVE | {"index": index}, 400)
    assert call() == INITIAL


def test_invalid_draft_types_models_and_options(call):
    for draft in (None, False, [], "title"):
        call(CREATE | {"draft": draft}, 400)
    invalid = {
        "project": ("atlas", "Other", "sample/atlas", []),
        "title": (None, 42, "", " ", " untrimmed", "untrimmed ", "\ufeff", "\u00a0", "a\nb", "𐐀" * 121),
        "description": (None, {}, "𐐀" * 1201),
        "model": ("", "astra", "Astra-preview", "codex/Astra", []),
        "effort": ("max", "High", "default", []),
        "fast": (None, 1, 0, "true", []),
    }
    for key, values in invalid.items():
        for value in values:
            call(CREATE | {"draft": DRAFT | {key: value}}, 400)
    for model in ("Astra-mini", "Sonnet", "Neon", "Flash", "ollama/local", "opencode-go/orbit", "ember:7b"):
        call(CREATE | {"draft": DRAFT | {"model": model, "effort": ""}}, 400)
    for model, effort in (("Opus", "xhigh"), ("Sonnet", "max"), ("Neon", "max"), ("Astra-mini", "low"),
                          ("Flash", "high"), ("ollama/local", "high"), ("opencode-go/orbit", "low"), ("ember:7b", "medium")):
        call(CREATE | {"draft": DRAFT | {"model": model, "effort": effort, "fast": False}}, 400)
    assert call() == INITIAL


def test_rejects_controls_and_lone_surrogates_even_when_json_escaped(site, call):
    client, headers, _ = site
    for field in ("title", "description"):
        for code in (*range(32), 127, 0xd800, 0xdfff):
            if field == "description" and code == 10:
                continue
            draft = DRAFT | {field: "a" + chr(code) + "b"}
            raw = json.dumps(CREATE | {"draft": draft})
            response = client.post(API, headers={**headers, "Content-Type": "application/json"}, content=raw)
            assert response.status_code == 400
    assert call() == INITIAL


def test_codepoint_limits_and_literal_multiline_description(site, call):
    client, headers, _ = site
    draft = DRAFT | {"title": "𐐀" * 120, "description": "𐐀" * 1200}
    raw = json.dumps(CREATE | {"draft": draft})
    expected = CREATED | {"created": [draft]}
    response = client.post(API, headers={**headers, "Content-Type": "application/json; charset=utf-8"}, content=raw)
    assert response.status_code == 200 and response.json() == expected
    second = DRAFT | {"title": "A", "description": "  <task>\n\n  Check  "}
    assert call(CREATE | {"revision": 1, "draft": second}) == expected | {
        "revision": 2, "order": [*ORDER, "new-1", "new-2"], "created": [draft, second]}


@pytest.mark.parametrize("model,extra", [
    ("Astra", ("low", "medium", "high", "xhigh")), ("Opus", ("low", "medium", "high", "max")),
    ("Sonnet", ("low", "medium", "high")), ("Neon", ("low", "medium", "high")),
    ("Astra-mini", ()), ("Flash", ()), ("ollama/local", ()), ("opencode-go/orbit", ()), ("ember:7b", ()),
])
def test_create_preserves_each_supported_model_and_effort(call, model, extra):
    drafts = []
    for revision, effort in enumerate(("", *extra)):
        draft = DRAFT | {"project": "Beacon", "description": "", "model": model, "effort": effort,
                         "fast": model in ("Astra", "Opus") and bool(effort)}
        drafts.append(draft)
        assert call(CREATE | {"revision": revision, "draft": draft}) == {
            "revision": revision + 1, "order": [*ORDER, *(f"new-{i}" for i in range(1, revision + 2))],
            "created": drafts, "retries": [],
        }


def test_retry_only_failed_history_once_and_keep_original_ids(call):
    for number in (2, 3, 4, 5, 380):
        call(RETRY | {"id": f"h-{number}"}, 409)
    assert call(RETRY) == RETRIED
    call(RETRY | {"revision": 1}, 409)
    last = RETRY | {"id": "h-376", "revision": 1}
    expected = RETRIED | {"revision": 2, "order": [*ORDER, "retry-1", "retry-376"], "retries": ["h-1", "h-376"]}
    assert call(last) == expected
    call(last | {"revision": 2}, 409)
    assert call() == expected


def test_move_uses_final_index_and_keeps_drafts_and_history_in_creation_order(call):
    assert call(MOVE) == MOVED
    assert call(MOVE | {"revision": 1, "index": 12}) == INITIAL | {"revision": 2}
    assert call(CREATE | {"revision": 2}) == CREATED | {"revision": 3}
    call(RETRY | {"revision": 3})
    expected = {"revision": 5, "created": [DRAFT], "retries": ["h-1"],
                "order": ["new-1", *ORDER, "retry-1"]}
    assert call(MOVE | {"revision": 4, "id": "new-1"}) == expected
    expected = expected | {"revision": 6, "order": ["new-1", "retry-1", *ORDER]}
    assert call(MOVE | {"revision": 5, "id": "retry-1", "index": 1}) == expected
    call(RETRY | {"revision": 6}, 409)
    assert call() == expected


def test_no_op_or_unavailable_position_and_missing_rows_are_conflicts(call):
    for change in ({"index": 12}, {"index": 13}, {"index": 52}, {"id": "new-1"}, {"id": "retry-6"}):
        call(MOVE | change, 409)
    assert call() == INITIAL


def test_full_queue_blocks_create_and_retry_but_still_allows_moves(call):
    call(RETRY)
    for revision in range(1, 40):
        call(CREATE | {"revision": revision})
    expected = {"revision": 40, "order": [*ORDER, "retry-1", *(f"new-{i}" for i in range(1, 40))],
                "created": [DRAFT] * 39, "retries": ["h-1"]}
    call(CREATE | {"revision": 40}, 409)
    call(RETRY | {"revision": 40, "id": "h-6"}, 409)
    assert call() == expected
    assert call(MOVE | {"revision": 40, "id": "pilot-notes", "index": 52}) == expected | {
        "revision": 41, "order": [*expected["order"][1:], "pilot-notes"]}


def test_stale_duplicate_and_future_actions_leave_the_snapshot_unchanged(call):
    assert call(CREATE) == CREATED
    for body in (CREATE, RETRY, MOVE):
        for revision in (0, 2, 2**53 - 1):
            call(body | {"revision": revision}, 409)
    assert call() == CREATED


@pytest.mark.parametrize("first,second,winners", [
    (CREATE, CREATE, [CREATED]), (RETRY, RETRY, [RETRIED]), (MOVE, MOVE, [MOVED]),
    (CREATE, RETRY, [CREATED, RETRIED]), (RETRY, MOVE, [RETRIED, MOVED]),
])
def test_only_one_tab_can_spend_a_revision(site, call, first, second, winners):
    client, headers, _ = site
    ready = Barrier(2, timeout=10)

    def send(body):
        ready.wait()
        return client.post(API, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, (first, second)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    assert winner in winners
    assert call() == winner
