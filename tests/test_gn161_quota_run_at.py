"""GN-161: quota left on New task, and "Run again at reset" for tasks that failed on quota."""

from __future__ import annotations

import re
import time

import pytest
from fastapi.testclient import TestClient

from baton import next_step, quotas, web
from baton.config import Settings
from baton.github import Hub, Project
from baton.i18n import strings
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status import parse


def window(provider, kind, left, resets_in=7200, age=300, now=None):
    now = now or time.time()
    return {"provider": provider, "kind": kind, "left": left, "used": 100 - left,
            "resets_at": now + resets_in, "resets_in_s": resets_in, "age_s": age,
            "verdict": "exhausted" if left <= 5 else "ok"}


# ------------------------------------------------------------------ the quota line

@pytest.mark.parametrize("lang", ["en", "es"])
def test_quota_line_says_left_reset_and_age(lang):
    t = strings(lang)
    lines = next_step.quota_lines({"claude-code": "", "codex": ""}, [window("claude", "5h", 62)], t)
    text = lines["claude-code"]["text"]
    assert t["quota_left"].format(pct="62 %") in text
    assert t["quota_resets_in"].format(time="2h 00m") in text
    assert t["quota_read_ago"].format(age="5m") in text
    assert lines["claude-code"]["state"] == "ok"
    assert "codex" not in lines          # no reading, no invented number


def test_the_time_is_that_of_the_window_the_figure_is_of():
    """HX-125: "39 % left · resets in 2h" joined the week with the 5-hour window."""
    t, day = strings("en"), 86400
    both = [window("claude", "5h", 62, resets_in=2 * 3600), window("claude", "week", 39, resets_in=3 * day + 9 * 3600)]
    text = next_step.quota_lines({"claude-code": ""}, both, t)["claude-code"]["text"]
    assert text.startswith(f"{t['quota_left'].format(pct='39 %')} · {t['quota_resets_in'].format(time='3d 9h')}")
    # One that has none left comes back when the last of the spent ones does, whichever has the least.
    spent = [window("claude", "5h", 0, resets_in=2 * 3600), window("claude", "week", 3, resets_in=3 * day)]
    assert t["quota_resets_in"].format(time="3d 0h") in next_step.quota_lines({"claude-code": ""}, spent, t)["claude-code"]["text"]


def test_exhausted_agent_warns_and_offers_the_best_other():
    t = strings("en")
    windows = [window("claude", "week", 0), window("codex", "5h", 40), window("gemini", "5h", 80)]
    lines = next_step.quota_lines({"claude-code": "", "codex": "", "gemini": ""}, windows, t)
    assert lines["claude-code"]["state"] == "exhausted"
    assert t["quota_exhausted"] in lines["claude-code"]["text"]
    assert lines["claude-code"]["switch"] == "gemini"
    assert lines["claude-code"]["switch_label"] == t["quota_switch"].format(agent="Gemini")
    assert lines["codex"]["switch"] == ""


def test_unavailable_agents_get_no_line():
    t = strings("en")
    assert next_step.quota_lines({"codex": "not installed"}, [window("codex", "5h", 50)], t) == {}


# ------------------------------------------------------------------ "Run again at"

def failed_task(**kw):
    fields = dict(id="t1", repo="u/demo", title="Export", details="x", agent="claude-code", where="local",
                  created_at=1.0, status="failed", base="main", branch="baton/t1")
    return Task(**(fields | kw))


def test_quota_failure_offers_run_again_at_the_reset():
    t = strings("en")
    now = time.time()
    step = next_step.decide(failed_task(), {"failure": "quota"}, None, t,
                            available={"claude-code": ""}, windows=[window("claude", "5h", 0, 3600, now=now)])
    link = next(o for o in step["others"] if o["label"].startswith("Run again at"))
    assert f"at={int(now + 3600 + next_step.RESET_MARGIN_S)}" in link["href"]
    assert "agent=claude-code" in link["href"] and "followup=t1" in link["href"]


def test_no_reading_no_run_again_at():
    t = strings("en")
    step = next_step.decide(failed_task(), {"failure": "quota"}, None, t, available={"claude-code": ""}, windows=[])
    assert not any("Run again at" in o["label"] for o in step["others"])


# ------------------------------------------------------- the queue: waits, never blocks

def build_runner(tmp_path):
    return Runner(TaskStore(tmp_path), LocalRepos("", "u/demo=" + str(tmp_path)), timeout=10, local_model="m",
                  local_provider="p", git_name="n", git_email="e@x", open_pr=lambda *a: "", max_parallel=3)


def test_a_waiting_task_does_not_block_the_queue_and_survives_a_restart(tmp_path, monkeypatch):
    started = []
    def fake_run(self, task):
        started.append(task.id)
        with self._lock:
            self._active.pop(task.id, None)      # what a finished run does

    monkeypatch.setattr(Runner, "_run", fake_run)
    runner = build_runner(tmp_path)
    later = Task(id="a-later", repo="u/demo", title="later", details="", agent="codex", where="local",
                 created_at=1.0, start_after=time.time() + 3600)
    other = Task(id="b-other", repo="u/demo", title="other", details="", agent="codex", where="local",
                 created_at=2.0)
    runner.submit_batch([later, other])
    for thread in list(runner._threads.values()):
        thread.join(5)
    assert started == ["b-other"]                     # the later one is first in line but waits
    assert runner.store.get("a-later").status == "queued"
    info = runner.queue_info()["a-later"]
    assert info["start_after"] == later.start_after and info["position"] == 0
    assert runner.dispatch_due() is False             # not due yet

    # A restart: the time is read back from SQLite and the task is still waiting.
    again = build_runner(tmp_path)
    again.recover()
    assert again.store.get("a-later").start_after == pytest.approx(later.start_after)
    assert again.store.get("a-later").status == "queued"

    # Once the time has passed, the minute tick starts it.
    stored = again.store.get("a-later")
    stored.start_after = time.time() - 1
    again.store.save(stored)
    assert again.dispatch_due() is True
    for thread in list(again._threads.values()):
        thread.join(5)
    assert "a-later" in started


# ------------------------------------------------------------------ page and route

def _app(tmp_path, monkeypatch, windows):
    project = Project("u/demo", "u/demo", "STATUS.md", "main", False, "", None, parse(""))

    async def load(self, force=False):
        return [project], []

    async def pull_state(self, repo, number):
        return None

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    monkeypatch.setattr(Runner, "agents_available", lambda self: {"claude-code": "", "codex": "", "gemini": "", "local": "", "opencode": "missing"})
    monkeypatch.setattr(Runner, "_run", lambda self, task: None)
    monkeypatch.setattr(LocalRepos, "get", lambda self, repo: tmp_path)
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: windows)
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang="en", github_token="test")))
    return client, TaskStore(tmp_path)


def test_new_task_shows_the_quota_line_and_a_switch(tmp_path, monkeypatch):
    client, _ = _app(tmp_path, monkeypatch, [window("claude", "week", 0), window("codex", "5h", 62)])
    page = client.get("/tasks/new").text
    assert re.search(r'data-quota-agent="codex">.*?62 % left', page, re.S)
    assert re.search(r'data-quota-agent="claude-code">.*?usage limit reached', page, re.S)
    assert 'data-switch-to="local:codex"' in page


def test_followup_with_a_time_is_queued_waiting_and_a_stale_time_is_ignored(tmp_path, monkeypatch):
    client, store = _app(tmp_path, monkeypatch, [])
    store.save(failed_task(id="orig", agent="local", model="m"))
    at = int(time.time() + 5400)
    page = client.get(f"/tasks/new?followup=orig&step=retry&at={at}").text
    assert f'name="start_after" value="{at}"' in page
    stale = client.get(f"/tasks/new?followup=orig&step=retry&at={int(time.time() - 60)}").text
    assert 'name="start_after"' not in stale
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    r = client.post("/tasks", data={"csrf": csrf, "repo": "u/demo", "where": "local:local", "title": "again",
                                    "followup": "orig", "start_after": str(at)}, follow_redirects=False)
    assert r.status_code == 303
    created = next(t for t in store.all() if t.title == "again")
    assert created.status == "queued" and created.start_after == pytest.approx(at)
    bad = client.post("/tasks", data={"csrf": csrf, "repo": "u/demo", "where": "local:local", "title": "nope",
                                      "start_after": "1"}, follow_redirects=False)
    assert next(t for t in store.all() if t.title == "nope").start_after is None
    assert bad.status_code == 303
