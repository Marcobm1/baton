"""TL-17: recurring tasks, "only if", Run now and the weekly cap.

A template may name one check of the owner's `named-checks.json` as its condition:
the task is queued only when it passes, otherwise one `skipped` history line and no
agent. "Most per week" (default 7) stops the next run of a week; Run now ignores the
schedule (and the condition) but not the cap. Runs that ended with no changes fold
into one line per template on Tasks. Every test injects the clock and a fake check
runner: no check, container or agent really starts.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from baton import recurring as rc
from baton import web
from baton.config import Settings
from baton.github import Hub, Project
from baton.i18n import strings
from baton.named_checks import CheckRun, NamedCheck
from baton.runner import LocalRepos, Runner
from baton.status import parse
from baton.task_checks import TaskChecks
from baton.task_store import Task, TaskStore

ZONE = "Europe/Madrid"
TID = "a1b2c3d4"


def at(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(ZONE)).timestamp()


class FakeRepos:
    def get(self, repo):
        return "C:/clones/demo"


class FakeRunner:
    def __init__(self, store: TaskStore):
        self.store = store
        self.repos = FakeRepos()
        self.submitted: list[Task] = []

    def agents_available(self):
        return dict.fromkeys(("claude-code", "codex", "gemini", "opencode", "local"), "")

    def submit(self, task: Task) -> None:
        task.status = "queued"
        self.store.save(task)
        self.submitted.append(task)

    def finish(self, status: str = "done") -> None:
        for task in self.submitted:
            if task.status == "queued":
                task.status = status
                self.store.save(task)


class Clock:
    def __init__(self, now: float):
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeCondition:
    """Stands in for `TaskChecks.run_in_folder`: records each call, returns `outcome`."""

    def __init__(self, outcome: str = "pass", exit_code: int | None = 0, where: str = "host"):
        self.outcome, self.exit_code, self.where = outcome, exit_code, where
        self.calls: list[tuple[str, Path]] = []
        self.gate: threading.Event | None = None

    def __call__(self, check: NamedCheck, folder: Path):
        self.calls.append((check.name, folder))
        if self.gate is not None:
            assert self.gate.wait(5)
        return self.where, CheckRun(check.name, check.command, self.outcome, self.exit_code)


def write_checks(data_dir: Path, checks: dict | None = None) -> None:
    checks = {"has-work": {"command": ["python", "scripts/has_work.py"]}} if checks is None else checks
    (data_dir / "named-checks.json").write_text(
        json.dumps({"version": 1, "workspaces": {"u/demo": checks}}), encoding="utf-8")


def template(**kw) -> rc.Template:
    fields = dict(id=TID, title="Nightly triage", details="Triage new issues.", repo="u/demo", base="main",
                  agent="claude-code", weekdays=(0, 1, 2, 3, 4), at="09:00")
    return rc.Template(**(fields | kw))


def service(tmp_path, condition=None, background=False):
    clock = Clock(at("2026-12-20 18:00"))   # Sunday evening: Monday 09:00 is the first slot
    runner = FakeRunner(TaskStore(tmp_path))
    svc = rc.RecurringTasks(tmp_path, runner, zone=lambda: ZONE, clock=clock, condition=condition,
                            background=background)
    return svc, runner, clock


def tick(svc, clock, when: str) -> list[str]:
    clock.now = at(when)
    return svc.tick()


# ----------------------------------------------------------------- "only if"

def test_a_failing_condition_queues_nothing_and_spends_no_agent(tmp_path):
    write_checks(tmp_path)
    cond = FakeCondition("fail", 1)
    svc, runner, clock = service(tmp_path, cond)
    svc.save(template(only_if="has-work"))
    assert tick(svc, clock, "2026-12-21 09:00") == []
    assert runner.submitted == [] and cond.calls == [("has-work", Path("C:/clones/demo"))]
    tpl = svc.get(TID)
    assert tpl.note_kind == rc.SKIPPED and tpl.last_slot == at("2026-12-21 09:00")
    (line,) = svc.history(TID)
    assert (line.kind, line.reason, line.task_id) == (rc.SKIPPED, "has-work failed (exit 1, this computer)", "")
    assert tick(svc, clock, "2026-12-21 09:01") == [] and len(cond.calls) == 1   # once per slot
    assert svc.queued_this_week(TID) == 0                                       # a skip is not a run


def test_a_passing_condition_queues_the_task(tmp_path):
    write_checks(tmp_path)
    cond = FakeCondition("pass", 0, "sandbox")
    svc, runner, clock = service(tmp_path, cond)
    svc.save(template(only_if="has-work"))
    (task_id,) = tick(svc, clock, "2026-12-21 09:00")
    assert runner.submitted[0].id == task_id and runner.submitted[0].recurring == TID
    assert svc.get(TID).last_note == rc.QUEUED and svc.history(TID)[0].task_id == task_id


def test_a_check_that_cannot_run_or_is_not_listed_queues_nothing(tmp_path):
    cond = FakeCondition("error", None)
    svc, runner, clock = service(tmp_path, cond)
    svc.save(template(only_if="has-work"))
    tick(svc, clock, "2026-12-21 09:00")                                        # no named-checks.json
    assert cond.calls == [] and svc.get(TID).note_kind == rc.REFUSED
    assert "not listed" in svc.history(TID)[0].reason
    (tmp_path / "named-checks.json").write_text("{not json", encoding="utf-8")
    tick(svc, clock, "2026-12-22 09:00")
    assert cond.calls == [] and "cannot be used" in svc.history(TID)[0].reason
    write_checks(tmp_path)
    tick(svc, clock, "2026-12-23 09:00")
    assert len(cond.calls) == 1 and svc.get(TID).note_kind == rc.SKIPPED
    assert "could not run" in svc.history(TID)[0].reason
    assert runner.submitted == []

    def broken(check, folder):
        raise OSError("docker went away")

    svc.condition = broken
    tick(svc, clock, "2026-12-24 09:00")
    assert svc.get(TID).note_kind == rc.SKIPPED and runner.submitted == []


def test_the_condition_runs_beside_the_minute_tick(tmp_path):
    """A slow check never holds the tick; while it runs the template counts as busy."""
    write_checks(tmp_path)
    cond = FakeCondition()
    cond.gate = threading.Event()
    svc, runner, clock = service(tmp_path, cond, background=True)
    svc.save(template(only_if="has-work"))
    assert tick(svc, clock, "2026-12-21 09:00") == []                           # returned at once
    assert svc.checking(TID) and svc.get(TID).note_kind == rc.CHECKING
    with pytest.raises(rc.Refused):
        svc.run_now(TID)
    cond.gate.set()
    for thread in threading.enumerate():
        if thread.name == f"recurring-check-{TID}":
            thread.join(5)
    assert not svc.checking(TID) and len(runner.submitted) == 1
    assert svc.get(TID).last_note == rc.QUEUED


def test_templates_check_the_condition_name_and_the_cap():
    assert template().only_if == "" and template().weekly_cap == 7
    with pytest.raises(ValueError, match="rt_invalid_check"):
        template(only_if="rm -rf /")
    for bad in (0, 51, "7"):
        with pytest.raises(ValueError, match="rt_invalid_cap"):
            template(weekly_cap=bad)
    assert rc.parse_cap("") == 7 and rc.parse_cap(" 3 ") == 3
    for bad in ("0", "51", "x", "-1"):
        with pytest.raises(ValueError, match="rt_invalid_cap"):
            rc.parse_cap(bad)


# --------------------------------------------------------- the weekly cap

def test_the_cap_stops_the_eighth_run_of_a_week(tmp_path):
    svc, runner, clock = service(tmp_path)
    svc.save(template(weekdays=tuple(range(7))))                                # every day, cap 7
    clock.now = at("2026-12-21 07:00")                                          # Monday, before 09:00
    svc.run_now(TID)                                                            # run 1
    runner.finish()
    for day in ("21", "22", "23", "24", "25", "26"):                            # Mon to Sat: runs 2-7
        assert len(tick(svc, clock, f"2026-12-{day} 09:00")) == 1
        runner.finish()
    assert svc.queued_this_week(TID) == 7
    assert tick(svc, clock, "2026-12-27 09:00") == []                           # Sunday: the eighth
    tpl = svc.get(TID)
    assert tpl.note_kind == rc.CAPPED and tpl.note_reason == "7 of 7 this week"
    assert len(runner.submitted) == 7
    assert len(tick(svc, clock, "2026-12-28 09:00")) == 1                       # a new week


def test_a_capped_slot_runs_no_condition(tmp_path):
    write_checks(tmp_path)
    cond = FakeCondition()
    svc, runner, clock = service(tmp_path, cond)
    svc.save(template(only_if="has-work", weekly_cap=1))
    assert len(tick(svc, clock, "2026-12-21 09:00")) == 1
    runner.finish()
    assert tick(svc, clock, "2026-12-22 09:00") == [] and len(cond.calls) == 1
    assert svc.get(TID).note_kind == rc.CAPPED


# ------------------------------------------------------------------ Run now

def test_run_now_ignores_the_schedule_but_not_the_cap(tmp_path):
    write_checks(tmp_path)
    cond = FakeCondition("fail", 1)
    svc, runner, clock = service(tmp_path, cond)
    svc.save(template(weekdays=(5,), at="23:00", enabled=False, only_if="has-work", weekly_cap=2))
    clock.now = at("2026-12-21 10:00")                         # a Monday, switched off, failing condition
    first = svc.run_now(TID)
    assert first.recurring == TID and first.id.endswith("-now") and cond.calls == []
    with pytest.raises(rc.Refused, match="still queued"):
        svc.run_now(TID)                                       # one run at a time
    runner.finish()
    clock.now += 60
    second = svc.run_now(TID)
    assert second.id != first.id
    runner.finish()
    with pytest.raises(rc.Refused, match="2 of 2"):
        svc.run_now(TID)                                       # the weekly cap holds
    assert len(runner.submitted) == 2
    lines = svc.history(TID)
    assert [x.manual for x in lines] == [True, True] and all(x.slot is None for x in lines)
    assert svc.get(TID).last_slot is None                      # the schedule is untouched
    clock.now = at("2026-12-28 10:00")                         # next Monday: room again
    svc.run_now(TID)
    with pytest.raises(KeyError):
        svc.run_now("deadbeef")


def test_run_now_leaves_the_next_slot_to_the_schedule(tmp_path):
    svc, runner, clock = service(tmp_path)
    svc.save(template())
    clock.now = at("2026-12-21 08:30")
    svc.run_now(TID)
    runner.finish()
    assert len(tick(svc, clock, "2026-12-21 09:00")) == 1      # 09:00 still runs


# --------------------------------------------------------- history, storage

def test_the_history_keeps_recent_lines_and_goes_with_the_template(tmp_path):
    svc, runner, clock = service(tmp_path)
    svc.save(template())
    tick(svc, clock, "2026-12-21 09:00")
    tick(svc, clock, "2026-12-22 09:00")                       # busy: Monday's run still queued
    assert [x.kind for x in svc.history(TID)] == [rc.BUSY, rc.QUEUED]
    clock.now = at("2027-02-01 09:30")                         # weeks later, one more line
    runner.finish()
    tick(svc, clock, "2027-02-01 09:30")                       # missed by 30 minutes
    assert [x.kind for x in svc.history(TID)] == [rc.MISSED]   # older than 35 days dropped
    assert svc.delete(TID) and svc.history(TID) == []


def test_an_older_database_gains_the_new_columns(tmp_path):
    with sqlite3.connect(tmp_path / "baton.sqlite3") as conn:
        conn.execute("""CREATE TABLE recurring_templates (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, details TEXT NOT NULL, repo TEXT NOT NULL,
            base TEXT NOT NULL, agent TEXT NOT NULL, model TEXT NOT NULL, effort TEXT NOT NULL,
            weekdays TEXT NOT NULL, at TEXT NOT NULL, enabled INTEGER NOT NULL, created_at REAL NOT NULL,
            armed_at REAL NOT NULL, last_slot REAL, last_task TEXT NOT NULL DEFAULT '',
            last_note TEXT NOT NULL DEFAULT '')""")
        conn.execute("INSERT INTO recurring_templates VALUES (?, 'Old', '', 'u/demo', 'main', 'codex', '', '', "
                     "'01234', '09:00', 1, 1.0, 1.0, NULL, '', '')", (TID,))
    svc, _, _ = service(tmp_path)
    (tpl,) = svc.list()
    assert (tpl.title, tpl.only_if, tpl.weekly_cap) == ("Old", "", 7)
    svc.save(replace_cap(tpl, 3))
    assert svc.get(TID).weekly_cap == 3


def replace_cap(tpl: rc.Template, cap: int) -> rc.Template:
    from dataclasses import replace
    return replace(tpl, weekly_cap=cap)


# ----------------------------------------------- the condition's real runner

def test_run_in_folder_uses_the_sandbox_when_ready(tmp_path):
    calls = []

    def execute(check, cmd, **kw):
        calls.append(cmd)
        return CheckRun(check.name, check.command, "fail", 3)

    check = NamedCheck("has-work", ("python", "x.py"))
    built = lambda folder, cmd, **kw: ["docker", "run", str(folder), *cmd]   # noqa: E731
    ready = TaskChecks(tmp_path, sandbox_missing=lambda: [], execute=execute, command_builder=built)
    where, run = ready.run_in_folder(check, tmp_path)
    assert where == "sandbox" and run.exit_code == 3 and calls[-1][:2] == ["docker", "run"]
    host = TaskChecks(tmp_path, sandbox_missing=lambda: [{"step": "image"}], execute=execute)
    where, _ = host.run_in_folder(check, tmp_path)
    assert where == "host" and calls[-1] == ["python", "x.py"]

    def broken(*a, **kw):
        raise RuntimeError("boom")

    where, run = TaskChecks(tmp_path, sandbox_missing=lambda: [{"step": "image"}], execute=broken) \
        .run_in_folder(check, tmp_path)
    assert run.outcome == "error" and "RuntimeError" in run.note


# ---------------------------------------------------- no-change runs fold

def _task(i: int, status: str, recurring: str = TID) -> Task:
    return Task(id=f"t{i}", repo="u/demo", title="Nightly triage", details="", agent="claude-code",
                where="local", created_at=1000.0 - i, status=status, recurring=recurring)


def test_no_change_runs_fold_into_one_line_per_template():
    items = [_task(0, "no-changes"), _task(1, "done"), _task(2, "no-changes"), _task(3, "no-changes"),
             _task(4, "no-changes", recurring="0000beef"), _task(5, "no-changes", recurring="")]
    kept, folded = rc.fold_no_changes(items)
    assert [x.id for x in kept] == ["t0", "t1", "t4", "t5"]
    assert folded == {"t0": 2}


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
def test_the_page_offers_conditions_the_cap_and_run_now(tmp_path, monkeypatch, lang):
    t = strings(lang)
    write_checks(tmp_path)
    client, ctx = _app(tmp_path, monkeypatch, lang)
    page = client.get("/tasks/recurring").text
    assert '<option value="has-work"' in page and 'name="weekly_cap"' in page
    form = {"csrf": _csrf(page), "title": "Nightly triage", "repo": "u/demo", "agent": "claude-code",
            "days": ["0"], "at": "07:30", "enabled": "1", "only_if": "has-work", "weekly_cap": "3"}
    for bad in ({"only_if": "not-listed"}, {"weekly_cap": "0"}):
        r = client.post("/tasks/recurring", data=form | bad, follow_redirects=False)
        assert r.status_code == 303 and "error=" in r.headers["location"]
    assert ctx.recurring.list() == []
    assert client.post("/tasks/recurring", data=form, follow_redirects=False).status_code == 303
    (tpl,) = ctx.recurring.list()
    assert (tpl.only_if, tpl.weekly_cap) == ("has-work", 3)
    page = client.get("/tasks/recurring").text
    assert str(escape(t["rt_only_if_row"] % "has-work")) in page and str(escape(t["rt_week"] % (0, 3))) in page

    r = client.post(f"/tasks/recurring/{tpl.id}/run", data={"csrf": _csrf(page)}, follow_redirects=False)
    assert r.status_code == 303 and "ran=" in r.headers["location"]
    (task,) = [x for x in ctx.store.active_local() if x.recurring == tpl.id]
    page = client.get(r.headers["location"]).text
    assert f'href="/tasks/{task.id}"' in page and str(escape(t["rt_week"] % (1, 3))) in page
    r = client.post(f"/tasks/recurring/{tpl.id}/run", data={"csrf": _csrf(page)}, follow_redirects=False)
    assert "error=" in r.headers["location"]                          # its run is still queued
    assert client.post(f"/tasks/recurring/{tpl.id}/run", data={"csrf": "wrong"}).status_code == 403
    assert client.post("/tasks/recurring/deadbeef/run", data={"csrf": _csrf(page)}).status_code == 404


def test_tasks_shows_one_line_for_a_templates_no_change_runs(tmp_path, monkeypatch):
    t = strings("en")
    client, ctx = _app(tmp_path, monkeypatch)
    ctx.recurring.save(template())
    for i in range(3):
        task = _task(i, "no-changes")
        task.created_at = 1_800_000_000.0 - i
        ctx.store.save(task)
    page = client.get("/tasks").text
    assert page.count('href="/tasks/t0"') >= 1 and 'href="/tasks/t1"' not in page and 'href="/tasks/t2"' not in page
    assert str(escape(t["rt_fold"] % 2)) in page
