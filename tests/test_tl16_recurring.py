"""TL-16: recurring tasks, templates and schedule.

The owner's templates (Tasks > Recurring) queue one normal local task per due slot
(weekday and time in his zone). A slot missed by more than 10 minutes, one whose
previous run is still queued or running, and a template switched off give none.
Every test injects the clock; no agent starts (the runner's submit is a fake, and the
page's tests stop the queue from dispatching).
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from baton import recurring as rc
from baton import web
from baton.config import Settings
from baton.github import Hub, Project
from baton.i18n import strings
from baton.runner import LocalRepos, Runner
from baton.status import parse
from baton.task_store import Task, TaskStore, UpdateInProgress

ZONE = "Europe/Madrid"


def at(text: str) -> float:
    """A wall-clock time in his zone ("2026-12-21 09:00") as unix seconds."""
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S" if text.count(":") == 2 else "%Y-%m-%d %H:%M") \
        .replace(tzinfo=ZoneInfo(ZONE)).timestamp()


class FakeRepos:
    def __init__(self, cloned=True):
        self.cloned = cloned

    def get(self, repo):
        return "C:/clones/demo" if self.cloned else None


class FakeRunner:
    """The part of `Runner` recurring.py uses. `submit` saves the task as queued."""

    def __init__(self, store: TaskStore, missing: dict | None = None):
        self.store = store
        self.repos = FakeRepos()
        self.missing = missing or {}
        self.updating = False
        self.submitted: list[Task] = []

    def agents_available(self):
        return {"claude-code": "", "codex": "", "gemini": "", "opencode": "", "local": "", **self.missing}

    def submit(self, task: Task) -> None:
        if self.updating:
            raise UpdateInProgress
        task.status = "queued"
        self.store.save(task)
        self.submitted.append(task)


class Clock:
    def __init__(self, now: float):
        self.now = now

    def __call__(self) -> float:
        return self.now


def template(**kw) -> rc.Template:
    fields = dict(id="a1b2c3d4", title="Weekly dependency check", details="Update pinned versions.",
                  repo="u/demo", base="main", agent="claude-code", model="opus", effort="high",
                  weekdays=(0, 1, 2, 3, 4), at="09:00")
    return rc.Template(**(fields | kw))


def service(tmp_path, saved_at="2026-12-20 18:00", **kw):
    """A service with one template saved on Sunday evening (so Monday 09:00 is its first slot)."""
    clock = Clock(at(saved_at))
    runner = FakeRunner(TaskStore(tmp_path), **kw)
    svc = rc.RecurringTasks(tmp_path, runner, zone=lambda: ZONE, clock=clock)
    return svc, runner, clock


# --------------------------------------------------------------- the schedule

def test_one_task_per_slot(tmp_path):
    svc, runner, clock = service(tmp_path)
    svc.save(template())
    assert svc.tick(at("2026-12-21 08:59")) == []                  # not yet
    first = svc.tick(at("2026-12-21 09:00:40"))
    assert len(first) == 1
    assert svc.tick(at("2026-12-21 09:01:40")) == []               # same slot, next minute
    assert svc.tick(at("2026-12-21 09:05")) == []
    task = runner.submitted[0]
    assert (task.title, task.details, task.repo, task.base, task.agent, task.model, task.effort) == (
        "Weekly dependency check", "Update pinned versions.", "u/demo", "main", "claude-code", "opus", "high")
    assert task.where == "local" and task.recurring == "a1b2c3d4" and task.branch == f"baton/{task.id}"
    assert not task.untrusted and task.status == "queued"
    tpl = svc.get("a1b2c3d4")
    assert tpl.last_slot == at("2026-12-21 09:00") and tpl.last_note == rc.QUEUED and tpl.last_task == task.id

    task.status = "done"                                           # Monday's run ended
    runner.store.save(task)
    assert len(svc.tick(at("2026-12-22 09:00:10"))) == 1           # Tuesday's slot
    assert len(runner.submitted) == 2 and runner.submitted[1].id != task.id


def test_a_slot_missed_by_more_than_ten_minutes_gives_none(tmp_path):
    svc2, runner2, _ = service(tmp_path)
    svc2.save(template())
    assert svc2.tick(at("2026-12-21 09:11")) == []                 # Huo was off until 09:11
    assert runner2.submitted == []
    tpl = svc2.get("a1b2c3d4")
    assert tpl.last_note == rc.MISSED and tpl.last_slot == at("2026-12-21 09:00")
    assert svc2.tick(at("2026-12-21 09:12")) == []                 # and it is not tried again
    # After a night off, only the newest slot counts; an old one never catches up.
    assert svc2.tick(at("2026-12-23 14:00")) == [] and runner2.submitted == []
    assert svc2.get("a1b2c3d4").last_slot == at("2026-12-23 09:00")


def test_ten_minutes_late_still_runs(tmp_path):
    svc, runner, _ = service(tmp_path)
    svc.save(template())
    assert len(svc.tick(at("2026-12-21 09:10"))) == 1


def test_a_still_running_predecessor_gives_none(tmp_path):
    svc, runner, _ = service(tmp_path)
    svc.save(template())
    svc.tick(at("2026-12-21 09:00"))
    monday = runner.submitted[0]
    for status in ("queued", "running"):
        monday.status = status
        runner.store.save(monday)
        day = "2026-12-22" if status == "queued" else "2026-12-23"
        assert svc.tick(at(f"{day} 09:00")) == []
        assert svc.get("a1b2c3d4").last_note == rc.BUSY
    assert len(runner.submitted) == 1
    monday.status = "failed"
    runner.store.save(monday)
    assert len(svc.tick(at("2026-12-24 09:00"))) == 1


def test_another_templates_run_does_not_block(tmp_path):
    svc, runner, _ = service(tmp_path)
    svc.save(template())
    svc.save(template(id="0000beef", title="Docs pass"))
    assert len(svc.tick(at("2026-12-21 09:00"))) == 2
    assert {t.recurring for t in runner.submitted} == {"a1b2c3d4", "0000beef"}
    assert len({t.id for t in runner.submitted}) == 2               # same second, distinct ids


def test_a_template_switched_off_gives_none(tmp_path):
    svc, runner, clock = service(tmp_path)
    svc.save(template(enabled=False))
    assert svc.tick(at("2026-12-21 09:00")) == []
    clock.now = at("2026-12-21 09:05")                             # switched on after the slot
    svc.set_enabled("a1b2c3d4", True)
    assert svc.tick(at("2026-12-21 09:06")) == []                  # counts from now
    assert len(svc.tick(at("2026-12-22 09:00"))) == 1
    clock.now = at("2026-12-22 12:00")
    svc.set_enabled("a1b2c3d4", False)
    runner.submitted[0].status = "done"
    runner.store.save(runner.submitted[0])
    assert svc.tick(at("2026-12-23 09:00")) == [] and len(runner.submitted) == 1


def test_a_template_saved_after_its_slot_waits_for_the_next(tmp_path):
    svc, runner, _ = service(tmp_path, saved_at="2026-12-21 09:03")
    svc.save(template())
    assert svc.tick(at("2026-12-21 09:04")) == []
    assert svc.get("a1b2c3d4").last_slot is None                   # nothing handled
    assert len(svc.tick(at("2026-12-22 09:00"))) == 1


def test_only_the_chosen_weekdays(tmp_path):
    svc, runner, _ = service(tmp_path)
    svc.save(template(weekdays=(5,), at="10:30"))                   # Saturdays at 10:30
    for day in ("2026-12-21", "2026-12-22", "2026-12-25"):
        assert svc.tick(at(f"{day} 10:30")) == []
    assert len(svc.tick(at("2026-12-26 10:30"))) == 1
    assert rc.next_slot(svc.get("a1b2c3d4"), at("2026-12-26 10:31"), ZONE) == at("2027-01-02 10:30")


def test_a_self_update_leaves_the_slot_for_the_next_tick(tmp_path):
    svc, runner, _ = service(tmp_path)
    svc.save(template())
    runner.updating = True
    assert svc.tick(at("2026-12-21 09:00")) == []
    assert svc.get("a1b2c3d4").last_slot is None
    runner.updating = False
    assert len(svc.tick(at("2026-12-21 09:01"))) == 1


def test_an_unavailable_agent_is_one_line_not_a_task(tmp_path):
    svc, runner, _ = service(tmp_path, missing={"claude-code": "Claude Code is not installed"})
    svc.save(template())
    assert svc.tick(at("2026-12-21 09:00")) == []
    tpl = svc.get("a1b2c3d4")
    assert tpl.note_kind == rc.REFUSED and tpl.note_reason == "Claude Code is not installed"
    assert svc.tick(at("2026-12-21 09:01")) == []                  # not retried every minute


def test_the_time_is_his_wall_clock_across_summer_time(tmp_path):
    tpl = template(weekdays=(0,))
    # Monday 29 March 2027 is the first Monday of summer time in Madrid: 09:00 is 07:00 UTC.
    assert rc.latest_slot(tpl, at("2027-03-29 09:00:30"), ZONE) == at("2027-03-29 09:00")
    assert datetime.fromtimestamp(at("2027-03-29 09:00"), ZoneInfo("UTC")).hour == 7
    assert datetime.fromtimestamp(at("2027-03-22 09:00"), ZoneInfo("UTC")).hour == 8


def test_templates_are_checked():
    with pytest.raises(ValueError, match="rt_invalid_days"):
        template(weekdays=())
    with pytest.raises(ValueError, match="rt_invalid_time"):
        template(at="25:00")
    with pytest.raises(ValueError, match="rt_invalid_title"):
        template(title="  ")
    with pytest.raises(ValueError, match="rt_invalid_days"):
        rc.parse_weekdays(["1", "7"])
    assert rc.parse_weekdays(["4", "0", "0"]) == (0, 4)


def test_an_edit_counts_from_now_and_keeps_the_history(tmp_path):
    svc, runner, clock = service(tmp_path)
    svc.save(template())
    svc.tick(at("2026-12-21 09:00"))
    runner.submitted[0].status = "done"
    runner.store.save(runner.submitted[0])
    clock.now = at("2026-12-21 11:05")
    svc.save(template(at="11:00", title="Renamed"))                  # 11:00 already passed today
    assert svc.tick(at("2026-12-21 11:06")) == []
    tpl = svc.get("a1b2c3d4")
    assert tpl.title == "Renamed" and tpl.last_note == rc.QUEUED and tpl.created_at == at("2026-12-20 18:00")
    assert svc.names() == {"a1b2c3d4": "Renamed"}
    assert svc.delete("a1b2c3d4") and svc.list() == [] and not svc.delete("a1b2c3d4")


# --------------------------------------------------------------- the page

def _app(tmp_path, monkeypatch, lang="en"):
    project = Project("u/demo", "u/demo", "STATUS.md", "main", False, "", None, parse(""))

    async def load(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Runner, "agents_available",
                        lambda self: dict.fromkeys(("claude-code", "codex", "gemini", "opencode", "local"), ""))
    monkeypatch.setattr(Runner, "dispatch", lambda self: None)       # nothing starts
    monkeypatch.setattr(LocalRepos, "get", lambda self, repo: tmp_path)
    app = web.create_app(Settings(data_dir=tmp_path, lang=lang, github_token="test"))
    app.state.ctx.catalog_fn = lambda agent: {"opus": {"efforts": ["low", "high"]}} if agent == "claude-code" else {}
    app.state.ctx.opencode_models_fn = lambda: []
    return TestClient(app), app.state.ctx


def _csrf(page: str) -> str:
    return re.search(r'name="huo-csrf" content="([^"]+)"', page)[1]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_recurring_page_saves_a_template_and_rows_name_it(tmp_path, monkeypatch, lang):
    t = strings(lang)
    client, ctx = _app(tmp_path, monkeypatch, lang)
    assert 'href="/tasks/recurring"' in client.get("/tasks").text
    page = client.get("/tasks/recurring").text
    assert str(escape(t["rt_title"])) in page and t["rt_none"] in page and "Europe/Madrid" in page
    form = {"csrf": _csrf(page), "title": "Nightly docs", "details": "Fix broken links.", "repo": "u/demo",
            "agent": "claude-code", "model": "opus", "effort": "high", "days": ["0", "2"], "at": "07:30",
            "enabled": "1"}
    r = client.post("/tasks/recurring", data=form, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/tasks/recurring?saved=1#tpl-")
    (tpl,) = ctx.recurring.list()
    assert (tpl.title, tpl.weekdays, tpl.at, tpl.base, tpl.model, tpl.effort, tpl.enabled) == (
        "Nightly docs", (0, 2), "07:30", "main", "opus", "high", True)
    page = client.get("/tasks/recurring").text
    assert f'id="tpl-{tpl.id}"' in page and str(escape(t["rt_saved"])) in client.get(r.headers["location"]).text

    queued = ctx.recurring.tick(rc.next_slot(tpl, tpl.armed_at, "Europe/Madrid") + 5)
    assert len(queued) == 1
    rows = client.get("/tasks").text
    assert str(escape(t["rt_row"] % "Nightly docs")) in rows
    assert str(escape(t["rt_row"] % "Nightly docs")) in client.get(f"/tasks/{queued[0]}").text

    r = client.post(f"/tasks/recurring/{tpl.id}/switch", data={"csrf": _csrf(page), "on": "0"},
                    follow_redirects=False)
    assert r.status_code == 303 and not ctx.recurring.get(tpl.id).enabled
    r = client.post(f"/tasks/recurring/{tpl.id}/delete", data={"csrf": _csrf(page)}, follow_redirects=False)
    assert r.status_code == 303 and ctx.recurring.list() == []
    assert str(escape(t["rt_row"] % t["rt_gone"])) in client.get("/tasks").text


def test_the_page_refuses_bad_input_and_a_missing_token(tmp_path, monkeypatch):
    client, ctx = _app(tmp_path, monkeypatch)
    page = client.get("/tasks/recurring").text
    base = {"csrf": _csrf(page), "title": "X", "repo": "u/demo", "agent": "claude-code", "days": ["1"], "at": "09:00"}
    assert client.post("/tasks/recurring", data=base | {"csrf": "wrong"}, follow_redirects=False).status_code == 403
    for bad, key in (({"days": []}, "rt_invalid_days"), ({"at": "9am"}, "rt_invalid_time"),
                     ({"repo": "u/other"}, "rt_unknown_repo"), ({"model": "nope"}, "invalid_model")):
        r = client.post("/tasks/recurring", data=base | bad, follow_redirects=False)
        assert r.status_code == 303 and "error=" in r.headers["location"], key
    assert ctx.recurring.list() == []
    assert client.post("/tasks/recurring/deadbeef/delete", data={"csrf": _csrf(page)}).status_code == 404


def test_the_minute_tick_runs_the_recurring_step(tmp_path, monkeypatch):
    client, ctx = _app(tmp_path, monkeypatch)
    calls = []
    ctx.recurring.tick = lambda: calls.append(1) or []
    client.app.state.quota_tick()
    assert calls == [1]
