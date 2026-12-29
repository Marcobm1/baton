"""HF-33. Signed-in tabs may rehearse schedules but cannot start debates or tasks."""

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
import hf33_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/debate-schedules"
PLAN = {"name": "Review", "topic": "What should we ship?", "people": ["Astra", "Sonnet"],
        "moderator": 0, "hours": 1, "window": ""}
READ = {"action": "read"}
CREATE = {"action": "create", "revision": 0, "plan": PLAN}
RUN = {"action": "run", "revision": 1, "id": "sc-1"}
TOGGLE = RUN | {"action": "toggle"}
DELETE = RUN | {"action": "delete"}
INITIAL = {"revision": 0, "schedules": [], "runs": []}
FIRST = PLAN | {"id": "sc-1", "enabled": True}
CREATED = INITIAL | {"revision": 1, "schedules": [FIRST]}
SNAPSHOT = PLAN | {"id": "run-2", "schedule": "sc-1"}
RAN = CREATED | {"revision": 2, "runs": [SNAPSHOT]}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The schedule rehearsal reached a host service, planner, store or worker")

    monkeypatch.setattr(web.SelfUpdate, "git", forbidden)
    monkeypatch.setattr(web.project_secrets, "windows", forbidden)
    monkeypatch.setattr(agent_chat.AgentChats, "create", forbidden)
    for method in ("start_session", "tick_schedules", "trigger_schedule_now", "participant_adapters", "_launch"):
        monkeypatch.setattr(web.TownHallService, method, forbidden)
    for method in ("submit", "submit_batch", "dispatch", "edit_queue"):
        monkeypatch.setattr(Runner, method, forbidden)
    app, preview = rehearsal(tmp_path, schedules=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    for method in ("get_schedule", "list_schedules", "save_schedule", "set_schedule_enabled",
                   "delete_schedule", "mark_schedule_run", "save"):
        monkeypatch.setattr(ctx.townhall.store, method, forbidden)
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


def test_schedules_require_explicit_opt_in(tmp_path, bundle, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web.SelfUpdate, "git", lambda *_: "")
    monkeypatch.setattr(web.project_secrets, "windows", lambda: None)
    app, preview = rehearsal(tmp_path)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        headers = signed_in(client, preview, bundle)
        assert "huo-debate-schedules" not in client.get("/pilot/").text
        assert client.get(API, headers=headers).status_code == 404
        assert client.post(API, headers=headers, json=CREATE).status_code == 405


def test_separate_rehearsals_share_neither_sessions_nor_schedules(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _ = site
    assert call(CREATE) == CREATED
    assert call(RUN) == RAN
    app, preview = rehearsal(tmp_path, schedules=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == INITIAL
        assert other.post(API, headers=signed, json=CREATE).json() == CREATED
    assert call() == RAN


def test_reads_and_writes_require_session_pins_origin_and_csrf(site, monkeypatch):
    client, headers, preview = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-debate-schedules" content="{ctx.csrf_token}">' in client.get("/pilot/").text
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
    assert "huo-debate-schedules" not in client.get("/pilot/").text
    for body in (READ, RUN):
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


def test_only_the_exact_pilot_post_is_available(site, call):
    client, headers, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/sc-1", "/api/chat-debates", "/townhall/schedules",
                 "/townhall/schedules/sc-1/run", "/pilot/api/tasks", "/tasks/new", "/pilot/api/helpers"):
        assert client.post(path, headers=headers, json=CREATE).status_code == 405
    for path in ("/townhall", "/townhall/history", "/api/townhall", "/tasks"):
        assert client.get(path).status_code == 404
    assert client.post(API + "?id=sc-1", headers=headers, json=CREATE).status_code == 422
    assert call() == INITIAL


def test_requires_one_bounded_json_object_with_unique_keys(site, call):
    client, headers, _ = site
    assert client.post(API, headers=headers, content=json.dumps(READ)).status_code == 415
    signed = {**headers, "Content-Type": "application/json"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    assert client.post(API, content=json.dumps(CREATE).ljust(8193), headers=signed).status_code == 413
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800, json.dumps(READ) * 2,
                '{"action":"read",' + json.dumps(CREATE)[1:], '{"revision":1,' + json.dumps(CREATE)[1:],
                json.dumps(CREATE).replace('"topic":', '"topic":"x","topic":')):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    assert call() == INITIAL


def test_exact_fields_types_and_ids(call):
    for body in (READ, CREATE, TOGGLE, DELETE, RUN):
        for key in body:
            call({k: v for k, v in body.items() if k != key}, 400)
        for key in ("plan", "id", "revision", "enabled", "task", "command"):
            if key not in body:
                call(body | {key: "extra"}, 400)
    for bad in (None, {}, [], 1, "", "Read", "start", "apply"):
        call(READ | {"action": bad}, 400)
    for bad in (None, [], {}, True, False, -1, 0.0, "0", 2**53):
        call(CREATE | {"revision": bad}, 400)
    for body in (TOGGLE, DELETE, RUN):
        for bad in (None, {}, [], 1, "", "sc-0", "sc-01", "sc-9007199254740992", "sc-١", "sc-1\n", "../sc-1", "run-1"):
            call(body | {"id": bad}, 400)
        call(body | {"revision": 0}, 409)
    assert call() == INITIAL


def test_plan_requires_exact_models_moderator_interval_and_time_range(call):
    for key in PLAN:
        call(CREATE | {"plan": {k: v for k, v in PLAN.items() if k != key}}, 400)
    for bad in (None, [], 1, "", PLAN | {"enabled": True}, PLAN | {"task": "submit"}):
        call(CREATE | {"plan": bad}, 400)
    invalid = {
        "people": ["Astra", ["Astra"], ["Astra", "Astra"], ["astra", "Opus"], ["Flash ", "Neon"],
                   ["Opus", "local"], ["Astra", {}], ["Astra", "Sonnet", "Neon", "Flash", "Opus"]],
        "moderator": [0.0, "1", -1, 2],
        "hours": [1.0, "1", 0, -1, 8761],
        "window": [" ", "9:00-11:00", "09:00-9:00", "09:00-09:00", "00:00-24:00", "23:60-00:00",
                   "09:00-10:00\n", "00:00 - 01:00", "٠١:00-02:00", "01:00:00-02:00:00"],
    }
    for key, values in invalid.items():
        for bad in (None, [], {}, True, False, *values):
            call(CREATE | {"plan": PLAN | {key: bad}}, 400)
    assert call() == INITIAL


def test_trimmed_unicode_code_points_and_valid_boundaries(site, call):
    client, headers, _ = site
    signed = {**headers, "Content-Type": "application/json; charset=utf-8"}
    for key, limit in (("name", 60), ("topic", 300)):
        for bad in (None, [], {}, 1, "", " ", " x", "x ", "\ufeffa", "a\u00a0", "\u2028a", "a\u3000", "𐐀" * (limit + 1)):
            call(CREATE | {"plan": PLAN | {key: bad}}, 400)
        for code in (*range(32), 127, 0xd800, 0xdfff):
            raw = json.dumps(CREATE | {"plan": PLAN | {key: "a" + chr(code) + "b"}})
            assert client.post(API, headers=signed, content=raw).status_code == 400
    assert call() == INITIAL
    plan = {"name": "𐐀" * 60, "topic": "𐐀" * 300, "people": ["Flash", "Opus", "Neon", "Sonnet"],
            "moderator": 3, "hours": 8760, "window": "23:59-00:00"}
    response = client.post(API, headers=signed, content=json.dumps(CREATE | {"plan": plan}))
    assert response.status_code == 200 and response.json() == CREATED | {"schedules": [FIRST | plan]}


def test_runs_survive_toggles_and_deletion_without_launching_work(call):
    assert call() == INITIAL
    assert call(CREATE) == CREATED
    assert call(RUN) == RAN
    paused = RAN | {"revision": 3, "schedules": [FIRST | {"enabled": False}]}
    assert call(TOGGLE | {"revision": 2}) == paused
    call(RUN | {"revision": 3}, 409)
    assert call() == paused
    assert call(TOGGLE | {"revision": 3}) == RAN | {"revision": 4}
    plan = PLAN | {"name": "B", "topic": "<draft> & $HOME", "window": "00:00-23:59"}
    second = plan | {"id": "sc-5", "enabled": True}
    both = RAN | {"revision": 5, "schedules": [second, FIRST]}
    assert call(CREATE | {"plan": plan, "revision": 4}) == both
    runs = [plan | {"id": "run-6", "schedule": "sc-5"}, SNAPSHOT]
    assert call(RUN | {"id": "sc-5", "revision": 5}) == both | {"revision": 6, "runs": runs}
    remaining = {"revision": 7, "schedules": [second], "runs": runs}
    assert call(DELETE | {"revision": 6}) == remaining
    for body in (RUN, DELETE, TOGGLE):
        call(body | {"revision": 7}, 409)
    assert call() == remaining


def test_limits_reclaim_deleted_schedules_but_never_discard_runs(call):
    for revision in range(12):
        state = call(CREATE | {"revision": revision})
    assert state["schedules"] == [FIRST | {"id": f"sc-{n}"} for n in range(12, 0, -1)]
    call(CREATE | {"revision": 12}, 409)
    call(TOGGLE | {"revision": 12})
    call(CREATE | {"revision": 13}, 409)
    call(DELETE | {"revision": 13})
    schedules = call(CREATE | {"revision": 14})["schedules"]
    assert schedules == [FIRST | {"id": "sc-15"}, *state["schedules"][:-1]]
    for revision in range(15, 39):
        call(RUN | {"revision": revision, "id": "sc-15"})
    runs = [PLAN | {"id": f"run-{n}", "schedule": "sc-15"} for n in range(39, 15, -1)]
    call(RUN | {"revision": 39, "id": "sc-2"}, 409)
    assert call() == {"revision": 39, "schedules": schedules, "runs": runs}
    call(DELETE | {"revision": 39, "id": "sc-15"})
    call(RUN | {"revision": 40, "id": "sc-2"}, 409)
    assert call() == {"revision": 40, "schedules": schedules[1:], "runs": runs}


def test_stale_and_future_writes_do_not_advance_the_revision(call):
    assert call(CREATE) == CREATED
    for body in (CREATE, TOGGLE, DELETE, RUN):
        for revision in (0, 2, 2**53 - 1):
            call(body | {"revision": revision}, 409)
    assert call() == CREATED


def test_two_tabs_can_spend_a_global_revision_only_once(site, call):
    client, headers, _ = site
    assert call(CREATE) == CREATED
    ready = Barrier(2, timeout=10)

    def send(body):
        ready.wait()
        return client.post(API, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, (RUN, CREATE | {"revision": 1})))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    both = INITIAL | {"revision": 2, "schedules": [FIRST | {"id": "sc-2"}, FIRST]}
    assert winner in (RAN, both) and call() == winner
