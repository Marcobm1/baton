"""GN-153: keep the PC awake while tasks run; "Interrupted" after a restart."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from baton import next_step, runner as runner_mod
from baton.agents import build_prompt, review_start_note
from baton.config import Settings
from baton.i18n import strings
from baton.keep_awake import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, KeepAwake
from baton.notify import Notifier
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.task_card import failure_kind
from baton.task_store import INTERRUPTED_MESSAGE
from baton.web import create_app
from baton.worktree import task_worktree_path

T = strings("en", "Huo")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _awake(tmp_path, busy):
    calls: list[int] = []
    clock = Clock()

    def set_state(flags):
        calls.append(flags)
        return 1

    ka = KeepAwake(tmp_path, lambda: busy[0], set_state=set_state, clock=clock, linger=60)
    return ka, calls, clock


def test_switch_off_never_touches_the_power_state(tmp_path):
    busy = [True]
    ka, calls, _ = _awake(tmp_path, busy)
    assert ka.enabled is False          # off until the owner turns it on
    ka.tick()
    assert calls == [] and ka.holding is False


def test_holds_while_a_task_runs_and_lets_go_60_s_after_the_last(tmp_path):
    busy = [False]
    ka, calls, clock = _awake(tmp_path, busy)
    ka.set_enabled(True)
    ka.tick()
    assert calls == []                  # nothing running: nothing held
    busy[0] = True
    ka.tick()
    ka.tick()                           # asked once, not on every poll
    assert calls == [ES_CONTINUOUS | ES_SYSTEM_REQUIRED] and ka.holding
    busy[0] = False
    clock.now += 59
    ka.tick()
    assert ka.holding                   # a short gap between two queued tasks keeps it
    clock.now += 2
    ka.tick()
    assert calls[-1] == ES_CONTINUOUS and not ka.holding
    assert ka.state() == {"enabled": True, "holding": False, "supported": True}


def test_turning_the_switch_off_releases_at_once(tmp_path):
    busy = [True]
    ka, calls, _ = _awake(tmp_path, busy)
    ka.set_enabled(True)
    ka.tick()
    ka.set_enabled(False)
    ka.tick()
    assert calls == [ES_CONTINUOUS | ES_SYSTEM_REQUIRED, ES_CONTINUOUS]


def test_the_holding_thread_releases_when_it_stops(tmp_path):
    busy = [True]
    ka, calls, _ = _awake(tmp_path, busy)
    ka.poll = 0.01
    ka.set_enabled(True)
    ka.start()
    for _ in range(6000):
        if ka.holding:
            break
        time.sleep(0.01)
    ka.stop()
    assert calls[0] == ES_CONTINUOUS | ES_SYSTEM_REQUIRED and calls[-1] == ES_CONTINUOUS


def test_without_windows_it_says_so(tmp_path):
    ka = KeepAwake(tmp_path, lambda: True, set_state=None)
    ka._set_state = None
    ka.set_enabled(True)
    ka.tick()
    assert ka.state()["supported"] is False and not ka.holding


def test_machines_switch(tmp_path, monkeypatch):
    app = create_app(Settings(data_dir=tmp_path / "data", self_update=False))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.machines, "list_machines", lambda: [])
    monkeypatch.setattr(ctx.keep_awake, "_set_state", lambda flags: 1)   # as on Windows, on any PC
    client = TestClient(app)        # no lifespan: no holding thread in this test
    page = client.get("/settings").text
    assert 'id="keep-awake"' in page and T["ka_off"] in page
    assert client.post("/machines/keep-awake", data={"enabled": "true"}).status_code == 403
    response = client.post("/machines/keep-awake", data={"csrf": ctx.csrf_token, "enabled": "true"})
    assert T["ka_saved"] in response.text and T["ka_idle"] in response.text
    assert ctx.keep_awake.enabled
    client.post("/machines/keep-awake", data={"csrf": ctx.csrf_token})
    assert not ctx.keep_awake.enabled


# ------------------------------------------------------------ interrupted

def _task(**kw) -> Task:
    base = dict(id="first", repo="x/demo", title="Fix it", details="", agent="codex", where="local",
                created_at=1.0, branch="baton/first", base="main")
    base.update(kw)
    return Task(**base)


def test_recover_returns_the_interrupted_tasks(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_task(status="running"))
    store.save(_task(id="waiting", branch="baton/waiting", status="queued"))
    r = Runner(store, LocalRepos("", ""), timeout=60, local_model="", local_provider="ollama",
               git_name="B", git_email="b@localhost", open_pr=lambda *a: "")
    cut = r.recover()
    assert [t.id for t in cut] == ["first"]
    assert store.get("first").message == INTERRUPTED_MESSAGE and failure_kind(INTERRUPTED_MESSAGE) == "interrupted"
    assert store.get("waiting").status == "queued"


def test_one_telegram_line_for_all_interrupted_tasks():
    sent = []
    n = Notifier(telegram_bot_token="t", telegram_chat_id="c", app_name="Huo", public_url="https://huo.example")
    n.send_async = lambda title, body, **kw: sent.append((title, body, kw))
    n.notify_interrupted([])
    assert sent == []
    n.notify_interrupted([_task(), _task(id="b", title="Other")])
    assert len(sent) == 1
    title, body, kw = sent[0]
    assert "Interrupted" in title and kw["severity"] == "bad"
    assert "2 tasks were cut" in body and "«Fix it», «Other»" in body
    assert body.endswith("https://huo.example/tasks?status=failed")
    one = n.format_interrupted([_task()])[1]
    assert one.endswith("https://huo.example/tasks/first")


def test_next_step_is_continue_from_the_branch():
    failed = _task(status="failed", message=INTERRUPTED_MESSAGE, finished_at=2.0)
    step = next_step.decide(failed, {}, None, T)
    assert step["kind"] == "continue" and step["label"] == "Continue from the branch"
    assert step["href"] == "/tasks/new?followup=first&step=continue"
    # A work-folder task has no branch to continue from: plain retry.
    folder = _task(repo="folder:notes", branch="", status="failed", message=INTERRUPTED_MESSAGE)
    assert next_step.decide(folder, {}, None, T)["kind"] == "retry"
    prefix, reply = next_step.followup_text("continue", failed, T)
    assert prefix == "Continue" and "git status" in reply


def test_prompts_name_the_carried_work():
    task = _task(id="second", branch="baton/second", start_from="interrupted:first")
    assert "carry on from there" in build_prompt(task)
    assert review_start_note(task) == ""


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


SCRIPT = ("import os, sys; sys.stdin.read(); "
          "open('SEEN.md', 'w').write('yes' if os.path.exists('NEW.md') else 'no')")


def test_continue_starts_from_the_branch_and_the_files_the_run_left(tmp_path, monkeypatch):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    work = tmp_path / "root" / "demo"
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "T")
    git(work, "config", "commit.gpgsign", "false")
    (work / "README.md").write_text("hi\n")
    (work / "OLD.md").write_text("to delete\n")
    (work / ".gitignore").write_text(".env\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "init")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "-q", "-u", "origin", "main")
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")

    store = TaskStore(tmp_path / "data")
    first = _task(status="failed", message=INTERRUPTED_MESSAGE, finished_at=time.time())
    old = task_worktree_path(store.dir, first)
    old.parent.mkdir(parents=True)
    git(work, "worktree", "add", "-q", "-b", "baton/first", str(old), "origin/main")
    # What the interrupted run left: one commit of its own, then uncommitted files.
    (old / "STEP1.md").write_text("committed by the agent\n")
    git(old, "add", "-A")
    git(old, "commit", "-qm", "step 1")
    step1 = git(old, "rev-parse", "HEAD")
    (old / "README.md").write_text("half done\n")
    (old / "NEW.md").write_text("new file\n")
    (old / "OLD.md").unlink()
    (old / ".env").write_text("SECRET=1\n")      # ignored: never carried
    first.worktree = str(old)
    store.save(first)

    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost",
               open_pr=lambda *a: "https://github.com/x/demo/pull/2")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", SCRIPT]
    r.submit(_task(id="second", branch="baton/second", start_from="interrupted:first",
                   created_at=time.time()))
    for _ in range(1200):
        done = store.get("second")
        if done.status not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert done.status == "done", done.message
    assert any("Carried over" in s for s in done.steps)
    assert git(origin, "show", "baton/second:SEEN.md") == "yes"
    assert git(origin, "show", "baton/second:README.md") == "half done"
    assert git(origin, "show", "baton/second:STEP1.md") == "committed by the agent"
    assert "OLD.md" not in git(origin, "ls-tree", "--name-only", "baton/second")
    assert ".env" not in git(origin, "ls-tree", "--name-only", "baton/second")
    assert git(origin, "merge-base", "baton/second", step1) == step1


def test_continue_falls_back_to_the_base_when_the_worktree_is_gone(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_task(status="failed", message=INTERRUPTED_MESSAGE))
    r = Runner(store, LocalRepos("", ""), timeout=60, local_model="", local_provider="ollama",
               git_name="B", git_email="b@localhost", open_pr=lambda *a: "")
    task = _task(id="second", branch="baton/second", start_from="interrupted:first")
    store.save(task)
    assert r._interrupted_start(task, Path(tmp_path)) == ("origin/main", "")
    assert task.start_from == ""
