"""HF-34. Only the signed-in rehearsal can change its clock and simulated run feed."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from threading import Barrier
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import agent_chat, web
from baton.notify import Notifier
from baton.recurring import RecurringTasks
from baton.runner import Runner
from hf22_server import rehearsal
import hf34_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/automations"
NOW = "2026-03-28T08:00Z"
DAILY = {"zone": "Europe/Madrid", "local": "2026-03-28T10:00", "cadence": "daily",
         "state": "active", "next": "2026-03-28T09:00Z"}
SCHEDULES = [
    DAILY | {"id": "s1", "kind": "task", "title": "Atlas", "detail": "Check dependencies", "target": "Astra"},
    DAILY | {"id": "s2", "kind": "reminder", "title": "Demo", "detail": "Review changes", "target": "chat"},
    DAILY | {"id": "s3", "kind": "workflow", "title": "Release", "detail": "Review checks", "target": "review"},
]
FAILED = {"id": "r1", "schedule": "s3", "at": "2026-03-28T07:45Z",
          "status": "failed", "source": "webhook", "retryOf": None}
INITIAL = {"revision": 0, "now": NOW, "schedules": SCHEDULES, "runs": [FAILED]}
PLAN = {"kind": "task", "title": "Build", "detail": "Prepare report", "zone": "UTC",
        "local": "2026-03-28T08:50", "cadence": "once", "target": "model_A.2-b"}
READ = {"action": "read"}
CREATE = {"action": "create", "revision": 0, "plan": PLAN}
RUN = {"action": "run", "revision": 0, "id": "s1"}
CANCEL = RUN | {"action": "cancel"}
RETRY = {"action": "retry", "revision": 0, "id": "r1"}
ADVANCE = {"action": "advance", "revision": 0, "hours": 1}
CREATED = INITIAL | {"revision": 1, "schedules": [
    *SCHEDULES, PLAN | {"id": "s4", "state": "active", "next": "2026-03-28T08:50Z"},
]}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The rehearsal reached a host service, worker, scheduler or notification channel")

    monkeypatch.setattr(web.SelfUpdate, "git", forbidden)
    monkeypatch.setattr(web.project_secrets, "windows", forbidden)
    monkeypatch.setattr(agent_chat.AgentChats, "create", forbidden)
    monkeypatch.setattr(Notifier, "_send_webhook", forbidden)
    for method in ("tick", "run_now"):
        monkeypatch.setattr(RecurringTasks, method, forbidden)
    for method in ("submit", "submit_batch", "dispatch", "edit_queue"):
        monkeypatch.setattr(Runner, method, forbidden)
    app, preview = rehearsal(tmp_path, automations=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    for method in ("get", "save", "save_many", "save_in_transaction"):
        monkeypatch.setattr(ctx.store, method, forbidden)
    # Entering TestClient itself would start background workers.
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


def test_opt_in_and_isolation(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _ = site
    assert call(CREATE) == CREATED
    app, preview = rehearsal(tmp_path, schedules=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        signed = signed_in(client, preview, bundle)
        assert "huo-automations" not in client.get("/pilot/").text
        assert client.get(API, headers=signed).status_code == 404
        assert client.post(API, headers=signed, json=CREATE).status_code == 405
    app, preview = rehearsal(tmp_path, automations=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == INITIAL
    assert call() == CREATED


def test_session_pins_origin_and_csrf_on_reads_and_writes(site, monkeypatch):
    client, headers, preview = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-automations" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    for body in (READ, CREATE):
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
    for body, expected in ((READ, INITIAL), (CREATE, CREATED)):
        response = client.post(API, headers={**headers, "Sec-Fetch-Site": "same-origin"}, json=body)
        assert response.status_code == 200 and response.json() == expected
        assert "no-store" in response.headers["cache-control"]
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
    assert [entry.args[1] for entry in guard.call_args_list] == [ctx.csrf_token] * 2
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    assert "huo-automations" not in client.get("/pilot/").text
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
    for path in (API + "/", API + "/s1", "/pilot/api/tasks", "/pilot/api/debate-schedules",
                 "/hooks/review", "/tasks/new", "/recurring", "/workflows"):
        assert client.post(path, headers=headers, json=CREATE).status_code == 405
    assert client.post(API + "?id=s1", headers=headers, json=CREATE).status_code == 422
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
                json.dumps(CREATE).replace('"title":', '"title":"x","title":')):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    assert call() == INITIAL


def test_exact_fields_types_unknown_ids_and_revision(call):
    for body in (READ, CREATE, RUN, RETRY, CANCEL, ADVANCE):
        for key in body:
            call({k: v for k, v in body.items() if k != key}, 400)
        for key in ("plan", "id", "revision", "hours", "command"):
            if key not in body:
                call(body | {key: "extra"}, 400)
    for bad in (None, {}, [], 1, "", "Read", "webhook", "delete"):
        call(READ | {"action": bad}, 400)
    for bad in (None, [], {}, True, False, -1, 0.0, "0", 2**53):
        call(CREATE | {"revision": bad}, 400)
    for bad in (None, [], True, 1.0, "24", 0, -1, 2, 25):
        call(ADVANCE | {"hours": bad}, 400)
    for body in (RUN, CANCEL, RETRY):
        for bad in (None, {}, [], 1, False, "s0", "r00", "x1", "s9007199254740992",
                    "s1" if body == RETRY else "r1"):
            call(body | {"id": bad}, 400)
        call(body | {"id": "r99" if body == RETRY else "s99"}, 404)
    assert call() == INITIAL
    assert call(CREATE) == CREATED
    for body in (CREATE, RUN, CANCEL, RETRY, ADVANCE):
        for revision in (0, 2, 2**53 - 1):
            call(body | {"revision": revision}, 409)
    assert call() == CREATED


def test_exact_plan_targets_calendar_and_horizon(call):
    for key in PLAN:
        call(CREATE | {"plan": {k: v for k, v in PLAN.items() if k != key}}, 400)
        for bad in (None, {}, [], 1, True, ""):
            call(CREATE | {"plan": PLAN | {key: bad}}, 400)
    for bad in (None, [], 1, "", PLAN | {"next": NOW}, PLAN | {"command": "submit"}):
        call(CREATE | {"plan": bad}, 400)
    for invalid in ({"kind": "webhook"}, {"kind": "reminder"}, {"kind": "workflow"},
                    {"kind": "reminder", "target": "other"}, {"kind": "workflow", "target": "shell"},
                    {"target": "a/../b"}, {"target": "á"}, {"target": "x\n"}, {"target": "A" * 121},
                    {"cadence": "hourly"}, {"zone": "Europe/London"}, {"zone": "../UTC"},
                    {"zone": "Europe/Madrid", "local": "2026-03-29T02:30"},
                    {"zone": "Europe/Madrid", "local": "2026-10-25T02:30"},
                    {"zone": "America/New_York", "local": "2026-11-01T01:30"},
                    {"zone": "America/New_York", "local": "2027-03-14T02:30"},
                    {"zone": "America/New_York", "local": "9999-12-31T23:59"}):
        call(CREATE | {"plan": PLAN | invalid}, 400)
    for local in ("2026-03-28T07:59", "2026-03-28T08:00", "2027-03-28T08:01", "2027-02-29T12:00",
                  "2026-04-31T09:00", "2026-03-28T24:00", "2026-03-28T10:60", "2026-03-28 09:00",
                  "2026-03-28T9:00", "2026-03-28T09:00Z", "2026-03-28T09:00:00", "2026-03-28T09:00\n"):
        call(CREATE | {"plan": PLAN | {"local": local}}, 400)
    assert call() == INITIAL
    plan = PLAN | {"local": "2027-03-28T04:00", "zone": "America/New_York", "target": "A" * 120}
    state = call(CREATE | {"plan": plan})
    assert state["schedules"][-1] == plan | {"id": "s4", "state": "active", "next": "2027-03-28T08:00Z"}


def test_trimmed_unicode_code_points_and_valid_boundaries(site, call):
    client, headers, _ = site
    signed = {**headers, "Content-Type": "application/json; charset=utf-8"}
    for key, limit in (("title", 60), ("detail", 240)):
        for bad in (" ", " x", "x ", "\ufeffa", "a\u00a0", "\u2028a", "a\u3000", "\U00010400" * (limit + 1)):
            call(CREATE | {"plan": PLAN | {key: bad}}, 400)
        for code in (*range(32), 127, 0xd800, 0xdfff):
            raw = json.dumps(CREATE | {"plan": PLAN | {key: "a" + chr(code) + "b"}})
            assert client.post(API, headers=signed, content=raw).status_code == 400
    assert call() == INITIAL
    plan = PLAN | {"title": "\U00010400" * 60, "detail": "\U00010400" * 240, "local": "2026-03-28T08:01"}
    response = client.post(API, headers=signed, content=json.dumps(CREATE | {"plan": plan}))
    assert response.status_code == 200
    assert response.json()["schedules"][-1] == plan | {"id": "s4", "state": "active", "next": "2026-03-28T08:01Z"}


def test_manual_run_keeps_timer_and_cancel_is_terminal(call):
    manual = {"id": "r2", "schedule": "s1", "at": NOW, "status": "done", "source": "manual", "retryOf": None}
    assert call(RUN) == INITIAL | {"revision": 1, "runs": [FAILED, manual]}
    cancelled = manual | {"id": "r3", "status": "cancelled"}
    schedules = [SCHEDULES[0] | {"state": "cancelled", "next": None}, *SCHEDULES[1:]]
    expected = INITIAL | {"revision": 2, "schedules": schedules, "runs": [FAILED, manual, cancelled]}
    assert call(CANCEL | {"revision": 1}) == expected
    for body in (CANCEL, RUN, RETRY | {"id": "r2"}, RETRY | {"id": "r3"}):
        call(body | {"revision": 2}, 409)
    assert call() == expected
    advanced = call(ADVANCE | {"revision": 2})
    assert advanced["schedules"][0] == schedules[0]
    assert [run["schedule"] for run in advanced["runs"][3:]] == ["s2", "s3"]


def test_retry_references_only_one_failed_run_while_active(call):
    call(RETRY | {"id": "s3"}, 400)
    retried = {"id": "r2", "schedule": "s3", "at": NOW, "status": "done", "source": "retry", "retryOf": "r1"}
    expected = INITIAL | {"revision": 1, "runs": [FAILED, retried]}
    assert call(RETRY) == expected
    for key in ("r1", "r2"):
        call(RETRY | {"id": key, "revision": 1}, 409)
    assert call() == expected


def test_cancellation_blocks_retry_of_unretried_webhook(call):
    cancelled = call(CANCEL | {"id": "s3"})
    call(RETRY | {"revision": 1}, 409)
    assert call() == cancelled


def test_short_day_uses_latest_due_slot_once_in_schedule_order(call):
    # Both Saturday 09:00 UTC and Sunday 08:00 UTC have become due at 10:00 in Madrid.
    now = "2026-03-29T08:00Z"
    expected = {
        "revision": 1, "now": now,
        "schedules": [item | {"next": "2026-03-30T08:00Z"} for item in SCHEDULES],
        "runs": [FAILED, *[
            {"id": f"r{n + 1}", "schedule": f"s{n}", "at": now,
             "source": "timer", "status": "done", "retryOf": None} for n in range(1, 4)
        ]],
    }
    assert call(ADVANCE | {"hours": 24}) == expected
    assert call(ADVANCE | {"revision": 1}) == expected | {"revision": 2, "now": "2026-03-29T09:00Z"}


def test_late_slots_at_ten_and_eleven_minutes_and_once_reminder_exception(call):
    earlier = PLAN | {"local": "2026-03-28T08:49"}
    reminder = earlier | {"kind": "reminder", "target": "chat", "local": "2026-03-28T08:01"}
    weekly = earlier | {"kind": "workflow", "target": "checks", "cadence": "weekly",
                        "local": "2026-03-28T09:49", "zone": "Europe/Madrid"}
    for revision, plan in enumerate((PLAN, earlier, reminder, reminder | {"cadence": "daily"}, weekly)):
        call(CREATE | {"revision": revision, "plan": plan})
    state = call(ADVANCE | {"revision": 5})
    assert state["revision"] == 6 and state["now"] == DAILY["next"]
    for item in state["schedules"][3:6]:
        assert item["state"] == "done" and item["next"] is None
    assert state["schedules"][6]["next"] == "2026-03-29T08:01Z"
    assert state["schedules"][7]["next"] == "2026-04-04T07:49Z"
    assert [(run["schedule"], run["at"], run["status"]) for run in state["runs"][4:]] == [
        ("s4", "2026-03-28T08:50Z", "done"), ("s5", "2026-03-28T08:49Z", "missed"),
        ("s6", "2026-03-28T08:01Z", "done"), ("s7", "2026-03-28T08:01Z", "missed"),
        ("s8", "2026-03-28T08:49Z", "missed"),
    ]
    for body in (CANCEL | {"id": "s5"}, RUN | {"id": "s4"}, RETRY | {"id": "r6"}):
        call(body | {"revision": 6}, 409)
    later = call(ADVANCE | {"revision": 6, "hours": 24})
    assert [run["schedule"] for run in later["runs"][9:]] == ["s1", "s2", "s3", "s7"]


def test_almost_a_day_late_only_once_reminder_still_fires(call):
    reminder = PLAN | {"kind": "reminder", "target": "chat", "local": "2026-03-28T08:01"}
    call(CREATE | {"plan": reminder})
    call(CREATE | {"plan": PLAN, "revision": 1})
    state = call(ADVANCE | {"hours": 24, "revision": 2})
    assert [item["status"] for item in state["runs"][-2:]] == ["done", "missed"]
    assert all(item["state"] == "done" and item["next"] is None for item in state["schedules"][-2:])


@pytest.mark.parametrize("zone,cadence,now,local,expected", [
    ("Europe/Madrid", "daily", "2026-03-28T00:30Z", "2026-03-28T02:30", "2026-03-30T00:30Z"),
    ("Europe/Madrid", "weekly", "2026-10-17T23:30Z", "2026-10-18T02:30", "2026-11-01T01:30Z"),
    ("America/New_York", "daily", "2026-10-31T04:30Z", "2026-10-31T01:30", "2026-11-02T06:30Z"),
    ("America/New_York", "weekly", "2027-03-07T06:30Z", "2027-03-07T02:30", "2027-03-21T06:30Z"),
])
def test_repeat_skips_missing_or_repeated_wall_time(zone, cadence, now, local, expected):
    # Exercise distant transitions without creating hundreds of intervening timer rows.
    before = {"revision": 0, "now": now, "schedules": [], "runs": []}
    plan = PLAN | {"zone": zone, "cadence": cadence, "local": local}
    created = fixture._change(before, CREATE | {"plan": plan})
    after = fixture._change(created, ADVANCE | {"revision": 1})
    assert after["schedules"][0]["next"] == expected
    assert len(after["runs"]) == 1 and after["runs"][0]["at"] == after["now"]


def test_capacity_is_atomic_including_clock_and_cancelled_entries(call):
    for revision in range(13):
        state = call(CREATE | {"revision": revision})
    assert [item["id"] for item in state["schedules"]] == [f"s{n}" for n in range(1, 17)]
    state = call(CANCEL | {"revision": 13, "id": "s16"})
    call(CREATE | {"revision": 14}, 422)
    assert call() == state
    for revision in range(14, 139):
        state = call(RUN | {"revision": revision})
    assert len(state["runs"]) == 127
    call(ADVANCE | {"revision": 139}, 422)
    assert call() == state
    full = call(RUN | {"revision": 139})
    assert [item["id"] for item in full["runs"]] == [f"r{n}" for n in range(1, 129)]
    for body in (RUN, CANCEL, RETRY, ADVANCE):
        call(body | {"revision": 140}, 422)
    assert call() == full


def test_two_tabs_can_spend_a_revision_only_once(site, call):
    client, headers, _ = site
    ready = Barrier(2, timeout=10)

    def send(body):
        ready.wait()
        return client.post(API, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, (RETRY, CREATE)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    assert winner["revision"] == 1 and call() == winner
