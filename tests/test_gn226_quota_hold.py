"""GN-226: a run stopped by its agent's usage limit holds that agent's queue.

Detection patterns (real lines from the owner's task logs where there are any), the
reset time in the right time zone, the hold, the resume at the reset time or when the
Quotas readings show room, other agents unaffected, the one-click retry, the pages and
the one Telegram line."""

from __future__ import annotations

import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from baton import quota_hold, quotas, usage_limits, web
from baton import runner as runner_mod
from baton.config import Settings
from baton.github import Hub, Project
from baton.notify import Notifier
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status import parse
from baton.task_report import is_quota_error, task_report

MADRID = ZoneInfo("Europe/Madrid")

# Real lines, copied from task logs on the owner's PC.
CLAUDE_5H = "You've hit your 5-hour limit · resets 9:10pm (Europe/Madrid)"          # 2026-12-13 20:40
CLAUDE_5H_AFTERNOON = "You've hit your 5-hour limit · resets 4:10pm (Europe/Madrid)"  # 2026-12-13 15:27
CODEX = ("ERROR: You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit "
         "https://chatgpt.com/settings/usage to purchase more credits or try again at 11:30 AM.")      # 2026-12-02


def at(text: str, zone=MADRID) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=zone).timestamp()


# ------------------------------------------------------------------ detection

@pytest.mark.parametrize("agent, output", [
    ("claude-code", CLAUDE_5H),
    ("claude-code", CLAUDE_5H_AFTERNOON),
    ("claude-code", "You've hit your weekly limit · resets Dec 18, 9am (Europe/Madrid)"),
    ("claude-code", "Claude AI usage limit reached|1765656000"),
    ("codex", "tokens used\n112.513\n" + CODEX),
    ("codex", "ERROR: Quota exceeded. Check your plan and billing details."),
    ("codex", "stream error: 429 Too Many Requests"),
    ("gemini", '{"type":"error","error":{"message":"[API Error: 429 RESOURCE_EXHAUSTED quota]"}}'),
    ("gemini", "You have exhausted your capacity on this model. Your quota will reset after 2h13m5s."),
    ("opencode", "AI_APICallError: Rate limit exceeded"),
    ("opencode", "Error: 429 Too Many Requests"),
])
def test_each_agents_limit_line_is_detected(agent, output):
    line = usage_limits.detect(agent, "some earlier output\n" + output + "\n")
    assert line and line == output.splitlines()[-1].strip()
    assert is_quota_error(line)                      # the chat card and the task page agree


@pytest.mark.parametrize("agent, output", [
    ("claude-code", "I fixed the rate limit handling and the usage limit card."),
    ("codex", "The rate limit test passes now."),             # the agent's answer, not a CLI error
    ("opencode", "Error: insufficient balance for OpenCode Go"),  # money, not a window: no hold
    ("gemini", "The quota exceeded branch is covered."),
    ("local", "ERROR: rate limit exceeded"),                   # local AI has no account
    ("claude-code", CLAUDE_5H + "\n" + "\n".join(f"line {i}" for i in range(20))),  # not among the last lines
])
def test_other_failures_are_not_a_limit(agent, output):
    assert usage_limits.detect(agent, output) == ""


def test_the_old_pattern_missed_claudes_5_hour_line_and_the_shared_one_does_not():
    # What happened on 2026-12-13: "hit your (session |weekly )?limit" did not match "5-hour".
    assert is_quota_error(CLAUDE_5H)
    assert usage_limits.window(CLAUDE_5H) == "5h"
    assert usage_limits.window("You've hit your weekly limit") == "week"


# ------------------------------------------------------------------ reset time

def test_claudes_reset_clock_in_the_zone_it_names():
    assert usage_limits.reset_at(CLAUDE_5H, at("2026-12-13 20:40"), "UTC") == at("2026-12-13 21:10")
    assert usage_limits.reset_at(CLAUDE_5H_AFTERNOON, at("2026-12-13 15:27"), "UTC") == at("2026-12-13 16:10")


def test_a_clock_already_past_today_is_tomorrow():
    assert usage_limits.reset_at(CLAUDE_5H, at("2026-12-13 23:00"), "UTC") == at("2026-12-14 21:10")


def test_codex_clock_is_read_in_the_owners_zone():
    now = at("2026-12-02 06:41")
    assert usage_limits.reset_at(CODEX, now, "Europe/Madrid") == at("2026-12-02 11:30")
    ny = ZoneInfo("America/New_York")
    assert usage_limits.reset_at(CODEX, now, "America/New_York") == at("2026-12-02 11:30", ny)


def test_dates_epochs_and_durations():
    now = at("2026-12-14 10:00")
    assert usage_limits.reset_at("You've hit your weekly limit · resets Dec 18, 9am (Europe/Madrid)",
                                 now, "UTC") == at("2026-12-18 09:00")
    assert usage_limits.reset_at("ERROR: You've hit your usage limit. Try again at Dec 15th, 2026 1:05 PM.",
                                 now, "Europe/Madrid") == at("2026-12-15 13:05")
    assert usage_limits.reset_at("Your quota will reset after 2h13m5s.", now, "UTC") == now + 2 * 3600 + 13 * 60 + 5
    assert usage_limits.reset_at(f"Claude AI usage limit reached|{int(now) + 600}", now, "UTC") == now + 600


@pytest.mark.parametrize("line", [
    "You've hit your weekly limit. Resets Friday.",       # a weekday is not a time
    "ERROR: You've hit your usage limit.",                # no time at all
    "Claude AI usage limit reached|1000000000",           # in the past
    "resets Feb 30, 9am (Europe/Madrid)",                 # no such day
])
def test_no_time_when_the_line_gives_none(line):
    assert usage_limits.reset_at(line, at("2026-12-14 10:00"), "Europe/Madrid") is None


def test_stop_record_falls_back_to_the_quota_readings():
    now = time.time()
    reading = {"provider": "claude", "kind": "5h", "resets_at": now + 1800, "resets_in_s": 1800,
               "verdict": "exhausted", "seen_at": now - 60}
    stop = quota_hold.stop_record("claude-code", "You've hit your limit", now=now, zone="UTC", windows=[reading])
    assert stop["resets_at"] == now + 1800 and stop["source"] == "quotas"
    none = quota_hold.stop_record("gemini", "RESOURCE_EXHAUSTED", now=now, zone="UTC", windows=[reading])
    assert none["resets_at"] is None and none["source"] == ""


# ------------------------------------------------------------------ the hold (fake runs)

def build_runner(tmp_path):
    return Runner(TaskStore(tmp_path), LocalRepos("", ""), timeout=10, local_model="m",
                  local_provider="p", git_name="n", git_email="e@x", open_pr=lambda *a: "", max_parallel=3)


def stopped(task_id="stopped", agent="claude-code", resets_at=None, at_time=None, **kw):
    now = time.time()
    return Task(id=task_id, repo="u/one", title="Stopped", details="d", agent=agent, where="local",
                created_at=1.0, status="failed", branch=f"baton/{task_id}", base="main", finished_at=now,
                limit_stop={"agent": agent, "line": CLAUDE_5H, "at": now - 120 if at_time is None else at_time,
                            "resets_at": resets_at, "source": "cli" if resets_at else ""}, **kw)


def queued(task_id, agent, repo, created=2.0):
    return Task(id=task_id, repo=repo, title=task_id, details="", agent=agent, where="local", created_at=created)


@pytest.fixture
def fake_runs(monkeypatch):
    started: list[str] = []

    def fake_run(self, task):
        started.append(task.id)
        with self._lock:
            self._active.pop(task.id, None)
            self._threads.pop(task.id, None)

    monkeypatch.setattr(Runner, "_run", fake_run)
    return started


def join(runner):
    for thread in list(runner._threads.values()):
        thread.join(5)


def test_the_hold_keeps_that_agents_tasks_and_others_run(tmp_path, fake_runs):
    runner = build_runner(tmp_path)
    runner.store.save(stopped(resets_at=time.time() + 3600))
    runner.submit_batch([queued("claude-a", "claude-code", "u/a"), queued("claude-b", "claude-code", "u/b", 3.0),
                         queued("codex-c", "codex", "u/c", 4.0), queued("gemini-d", "gemini", "u/d", 5.0)])
    join(runner)
    assert sorted(fake_runs) == ["codex-c", "gemini-d"]              # other agents unaffected
    assert runner.store.get("claude-a").status == "queued"
    assert runner.store.get("claude-a").agent == "claude-code"       # never moved to another agent
    hold = runner.holds()["claude-code"]
    assert hold["waiting"] == 2 and hold["to_retry"] == ["stopped"] and hold["resume_text"]
    info = runner.queue_info()["claude-a"]
    assert info["held"]["label"] == "Claude Code" and info["position"] == 0
    assert runner.dispatch_due() is False                            # not due yet


def test_the_queue_resumes_at_the_reset_time_and_survives_a_restart(tmp_path, fake_runs):
    runner = build_runner(tmp_path)
    runner.store.save(stopped(resets_at=time.time() + 3600))
    runner.submit_batch([queued("claude-a", "claude-code", "u/a")])
    join(runner)
    assert fake_runs == []

    again = build_runner(tmp_path)                                   # a restart reads the hold back
    again.recover()
    again.dispatch()
    join(again)
    assert fake_runs == [] and "claude-code" in again.holds()

    stop = again.store.get("stopped")
    stop.limit_stop["resets_at"] = time.time() - quota_hold.MARGIN_S - 1
    again.store.save(stop)
    assert again.dispatch_due() is True
    join(again)
    assert fake_runs == ["claude-a"]
    released = again.store.get("stopped").limit_stop
    assert released["released_by"] == "time" and again.holds() == {}


def test_without_a_time_it_resumes_when_quotas_show_room(tmp_path, fake_runs):
    runner = build_runner(tmp_path)
    since = time.time() - 600
    runner.store.save(stopped(at_time=since))
    runner.submit_batch([queued("claude-a", "claude-code", "u/a")])
    join(runner)
    now = time.time()
    used_up = {"provider": "claude", "kind": "5h", "seen_at": now - 30, "verdict": "exhausted",
               "resets_at": now + 900, "left": 0}
    runner.quota_windows = lambda: [used_up]
    assert runner.dispatch_due() is False and fake_runs == []        # read after the stop: still used up
    old = {"provider": "claude", "kind": "5h", "seen_at": since - 3000, "verdict": "ok", "resets_at": None, "left": 40}
    runner.quota_windows = lambda: [old]
    assert runner.dispatch_due() is False                            # nothing read since the stop proves room
    room = {"provider": "claude", "kind": "5h", "seen_at": now - 30, "verdict": "ok", "resets_at": now + 9000,
            "left": 70}
    runner.quota_windows = lambda: [room]
    assert runner.dispatch_due() is True
    join(runner)
    assert fake_runs == ["claude-a"]
    assert runner.store.get("stopped").limit_stop["released_by"] == "quotas"


def test_has_room_rules():
    since, now = 1000.0, 5000.0
    reset_since = {"provider": "codex", "seen_at": 900, "verdict": "reset", "resets_at": 3000}
    week_used = {"provider": "codex", "seen_at": 900, "verdict": "exhausted", "resets_at": 90000}
    assert quota_hold.has_room("codex", since, [reset_since], now)
    assert not quota_hold.has_room("codex", since, [reset_since, week_used], now)   # the week still blocks
    assert not quota_hold.has_room("codex", since, [], now)
    assert not quota_hold.has_room("gemini", since, [reset_since], now)              # another provider's reading


def test_after_a_hold_one_task_goes_first(tmp_path, monkeypatch):
    started: list[str] = []
    monkeypatch.setattr(Runner, "_run", lambda self, task: started.append(task.id))   # keeps running
    runner = build_runner(tmp_path)
    runner.store.save(stopped(resets_at=time.time() + 3600))
    runner.submit_batch([queued("claude-a", "claude-code", "u/a"), queued("claude-b", "claude-code", "u/b", 3.0)])
    assert runner.resume("claude-code") is True
    assert runner.store.get("stopped").limit_stop["released_by"] == "owner"
    join(runner)
    assert started == ["claude-a"]                                   # the probe; b waits for two minutes
    runner._probes["claude-code"] = ("claude-a", time.time() - quota_hold.PROBE_S - 1)
    assert runner.dispatch_due() is True
    join(runner)
    assert started == ["claude-a", "claude-b"]
    assert runner.resume("claude-code") is False                     # no hold left


def test_retry_queues_the_same_task_in_its_place_and_repoints_its_chain(tmp_path, fake_runs):
    runner = build_runner(tmp_path)
    runner.store.save(stopped(resets_at=time.time() + 3600, priority="high", untrusted=True, model="opus"))
    later = queued("claude-a", "claude-code", "u/a")
    later.priority = "high"
    child = queued("child", "codex", "u/one", 9.0)
    child.predecessor_runs = ["stopped"]
    runner.store.save_many([later, child])
    new = runner.retry_limit_stop("stopped")
    assert new is not None and new.status == "queued"
    assert (new.agent, new.model, new.title, new.repo, new.untrusted) == ("claude-code", "opus", "Stopped", "u/one", True)
    assert new.start_from == "interrupted:stopped" and "usage limit" in new.details
    assert [t.id for t in runner.queued()][:2] == [new.id, "claude-a"]   # its old place, before the others
    assert runner.store.get("child").predecessor_runs == [new.id]
    assert runner.store.get("stopped").limit_stop["retry"] == new.id
    assert runner.retry_limit_stop("stopped") is None                   # once
    assert runner.holds()["claude-code"]["to_retry"] == []
    join(runner)
    assert new.id not in fake_runs                                       # it waits for the hold too


def test_a_plain_failure_cannot_be_retried_this_way(tmp_path):
    runner = build_runner(tmp_path)
    runner.store.save(Task(id="f", repo="u/one", title="F", details="", agent="codex", where="local",
                           created_at=1.0, status="failed"))
    assert runner.retry_limit_stop("f") is None


# ------------------------------------------------------------------ a real run

def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def make_repo(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    work = tmp_path / "root" / "demo"
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "T")
    git(work, "config", "commit.gpgsign", "false")
    (work / "README.md").write_text("hi\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "init")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "-q", "-u", "origin", "main")
    return work


def wait(store, task_id):
    for _ in range(300):
        t = store.get(task_id)
        if t and t.status not in ("queued", "running"):
            return t
        time.sleep(0.05)
    raise AssertionError("task did not finish")


def test_a_run_cut_by_claudes_limit_is_stopped_by_quota_and_retried(tmp_path, monkeypatch):
    work = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    opened = []
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost",
               open_pr=lambda *a: opened.append(a) or "https://github.com/x/demo/pull/1")
    r.repos.overrides["x/demo"] = work
    r._prompt = lambda task: ""
    r.user_zone = lambda: "Europe/Madrid"
    # The real CLIs write UTF-8; a Python child on Windows would use the console's code page.
    limit = ("import sys; sys.stdout.reconfigure(encoding='utf-8'); open('partial.txt','w').write('half'); "
             f"print({CLAUDE_5H!r}); raise SystemExit(1)")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", limit]
    r.submit(Task("cut", "x/demo", "Cut", "", "claude-code", "local", 0, branch="baton/cut", base="main"))
    cut = wait(store, "cut")
    assert cut.status == "failed" and cut.limit_stop["line"] == CLAUDE_5H
    assert cut.limit_stop["source"] == "cli" and cut.limit_stop["first"] is True
    reset = cut.limit_stop["resets_at"]
    assert datetime.fromtimestamp(reset, MADRID).strftime("%H:%M") == "21:10"
    assert "Stopped by Claude Code's usage limit" in cut.message
    assert (Path(cut.worktree) / "partial.txt").read_text() == "half"     # worktree kept
    report = task_report(cut, store.read_log("cut"))
    assert report["failure"] == "quota" and report["reason"] == CLAUDE_5H

    # The next Claude task waits; a Codex task in the same repository runs.
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", "pass"]
    r.submit(Task("next", "x/demo", "Next", "", "claude-code", "local", 1, branch="baton/next", base="main"))
    r.submit(Task("codex", "x/demo", "Other agent", "", "codex", "local", 2, branch="baton/codex", base="main"))
    assert wait(store, "codex").status == "no-changes"
    assert store.get("next").status == "queued"

    # One click: the retry waits for the hold, then continues from the kept work.
    retry = r.retry_limit_stop("cut")
    assert store.get(retry.id).status == "queued"
    r._agent_cmd = lambda task, wt: [sys.executable, "-c",
                                     "import pathlib; assert pathlib.Path('partial.txt').read_text() == 'half';"
                                     "open('done.txt','w').write('ok')"]
    stop = store.get("cut")
    stop.limit_stop["resets_at"] = time.time() - quota_hold.MARGIN_S - 1
    store.save(stop)
    assert r.dispatch_due() is True
    done = wait(store, retry.id)
    assert done.status == "done" and done.pr_url and done.agent == "claude-code"
    assert "Continuing from baton/cut" in store.read_log(retry.id)


def test_a_codex_limit_with_no_queue_left_after_it(tmp_path, monkeypatch):
    work = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "")
    r.repos.overrides["x/demo"] = work
    r._prompt = lambda task: ""
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", "import sys; sys.stdout.reconfigure(encoding='utf-8'); "
                                     f"print({CODEX!r}); raise SystemExit(1)"]
    r.submit(Task("cx", "x/demo", "Cx", "", "codex", "local", 0, branch="baton/cx", base="main"))
    cx = wait(store, "cx")
    assert cx.limit_stop["agent"] == "codex" and cx.limit_stop["resets_at"]
    # A plain error exit is still a plain failure.
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", "print('ERROR: tests failed'); raise SystemExit(2)"]
    r.submit(Task("plain", "x/demo", "Plain", "", "gemini", "local", 1, branch="baton/plain", base="main"))
    plain = wait(store, "plain")
    assert plain.status == "failed" and not plain.limit_stop


# ------------------------------------------------------------------ pages and routes

def _app(tmp_path, monkeypatch):
    project = Project("u/one", "u/one", "STATUS.md", "main", False, "", None, parse(""))

    async def load(self, force=False):
        return [project], []

    async def pull_state(self, repo, number):
        return None

    async def open_pulls(self, repo):
        return []

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    monkeypatch.setattr(Hub, "open_pulls", open_pulls)
    monkeypatch.setattr(Runner, "agents_available", lambda self: {"claude-code": "", "codex": ""})
    monkeypatch.setattr(Runner, "_run", lambda self, task: None)
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: [])
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang="en", github_token="test")))
    return client, TaskStore(tmp_path)


def test_tasks_page_says_why_the_queue_waits_and_retry_and_resume_work(tmp_path, monkeypatch):
    client, store = _app(tmp_path, monkeypatch)
    store.save(stopped(resets_at=time.time() + 3600))
    store.save(queued("claude-a", "claude-code", "u/a"))
    page = client.get("/tasks").text
    assert 'data-quota-hold="claude-code"' in page
    assert "Claude Code hit its usage limit: its queue is waiting" in page
    assert re.search(r"resumes at (\w+ )?\d\d:\d\d \(in 1h", page)   # "Thu 00:50" in the last hour of the day
    assert "Claude Code is out of quota · resumes at" in page             # the queued row
    assert 'action="/tasks/stopped/retry"' in page

    detail = client.get("/tasks/stopped").text
    assert "Retry with Claude Code after the reset" in detail and "Stopped" in detail
    assert "its queue resumes at" in detail

    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    r = client.post("/tasks/stopped/retry", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303
    new_id = r.headers["location"].rsplit("/", 1)[1]
    assert store.get(new_id).agent == "claude-code" and store.get(new_id).status == "queued"
    assert client.post("/tasks/stopped/retry", data={"csrf": csrf}, follow_redirects=False).status_code == 409
    assert "Open the retry" in client.get("/tasks/stopped").text

    r = client.post("/tasks/queue/resume", data={"csrf": csrf, "agent": "claude-code"}, follow_redirects=False)
    assert r.status_code == 303
    assert store.get("stopped").limit_stop["released_by"] == "owner"
    assert 'data-quota-hold' not in client.get("/tasks").text
    assert client.post("/tasks/queue/resume", data={"csrf": csrf, "agent": "claude-code"},
                       follow_redirects=False).status_code == 409
    assert client.post("/tasks/queue/resume", data={"csrf": csrf, "agent": "nobody"},
                       follow_redirects=False).status_code == 400


def test_retry_needs_the_csrf_token(tmp_path, monkeypatch):
    client, store = _app(tmp_path, monkeypatch)
    store.save(stopped(resets_at=time.time() + 3600))
    assert client.post("/tasks/stopped/retry", data={"csrf": "bad"}, follow_redirects=False).status_code in (400, 403)
    assert not store.get("stopped").limit_stop.get("retry")


# ------------------------------------------------------------------ Telegram, once

@pytest.mark.parametrize("lang, words", [("en", "out of quota"), ("es", "sin cuota")])
def test_one_line_on_telegram_for_the_first_stop_only(tmp_path, lang, words):
    notifier = Notifier(telegram_bot_token="1:x", telegram_chat_id="2", data_dir=tmp_path, lang=lang)
    sent = []
    notifier.send_async = lambda title, body, **kw: sent.append((title, body, kw))
    first = stopped(resets_at=at("2026-12-13 21:10"))
    first.limit_stop.update(first=True, waiting=6)
    notifier.notify_task(first)
    assert len(sent) == 1 and words in sent[0][0]
    assert "6" in sent[0][1] and time.strftime("%H:%M", time.localtime(at("2026-12-13 21:10") + 30)) in sent[0][1]
    second = stopped("again", resets_at=at("2026-12-13 21:10"))
    second.limit_stop.update(first=False, waiting=5)
    notifier.notify_task(second)
    assert len(sent) == 1
