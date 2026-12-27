"""TL-09: after a restart, a task caught waiting on its pull request finishes the work
(checks, review, merge) instead of being marked interrupted, and the dependents of a run
a restart did interrupt wait for it instead of being cancelled."""

from __future__ import annotations

import threading

import pytest

from baton import runner as runner_mod
from baton.runner import RESUMED_STEP, LocalRepos, Runner, Task, TaskStore
from baton.stored_text import localize
from baton.task_store import INTERRUPTED_MESSAGE
from baton.worktree import task_worktree_path

PR_URL = "https://github.com/u/demo/pull/7"


class FakeGitHub:
    def __init__(self, merged=False):
        self.merged = merged
        self.source = "## Next\n### Demo (AP)\n- [ ] [AP-01] First\n- [ ] [AP-02] Second\n"

    def pr_merged(self, repo, number):
        return self.merged

    def map_source(self, pid):
        return self.source


@pytest.fixture
def calls(monkeypatch):
    """A fake runner: `finish_pr` records its call and merges, no agent ever starts,
    and no git command runs (the worktree is an empty folder)."""
    record = {"finish": [], "agents": [], "gate": threading.Event()}
    record["gate"].set()

    def fake_finish(self, task, repo_dir, wt, ident, step):
        record["finish"].append(task.id)
        assert record["gate"].wait(5)
        step(f"Merged into {task.base}")
        task.merged = True
        task.message = f"Done: merged into {task.base}."

    def fake_run(self, task):
        record["agents"].append(task.id)
        with self._lock:
            self._active.pop(task.id, None)
            self._threads.pop(task.id, None)

    monkeypatch.setattr(Runner, "_finish_pr", fake_finish)
    monkeypatch.setattr(Runner, "_run", fake_run)
    monkeypatch.setattr(Runner, "_launch_agent", lambda *a, **k: record["agents"].append("launch"))
    monkeypatch.setattr(Runner, "_git", lambda self, cwd, *args, check=True: "owner@example.test")
    monkeypatch.setattr(Runner, "_cleanup_worktree", lambda self, task, repo_dir, wt: None)
    return record


def build(tmp_path, github=None, auto_merge=True) -> Runner:
    clone = tmp_path / "clone"
    clone.mkdir(exist_ok=True)
    return Runner(TaskStore(tmp_path / "data"), LocalRepos("", f"u/demo={clone}"), timeout=10,
                  local_model="m", local_provider="p", git_name="n", git_email="e@x",
                  open_pr=lambda *a: "", github=github or FakeGitHub(), auto_merge=auto_merge)


def caught(runner: Runner, task_id="t1", worktree=True, **kw) -> Task:
    """A task a restart caught after it opened its pull request."""
    fields = dict(id=task_id, repo="u/demo", title="Export", details="d", agent="claude-code",
                  where="local", created_at=1.0, status="running", branch=f"baton/{task_id}",
                  base="main", pr_url=PR_URL, started_at=2.0,
                  steps=["10:00:00 Branch pushed to GitHub", f"10:00:01 Pull request: {PR_URL}",
                         "10:00:02 Waiting for the tests"])
    task = Task(**(fields | kw))
    if worktree:
        task_worktree_path(runner.store.dir, task).mkdir(parents=True)
    runner.store.save(task)
    return task


def join(runner: Runner) -> None:
    for thread in list(runner._threads.values()):
        thread.join(5)


# ------------------------------------------------------------------ resuming the PR

def test_recover_finishes_the_pr_without_an_agent(tmp_path, calls):
    runner = build(tmp_path)
    caught(runner)
    finished = []
    notified = threading.Event()

    def on_finished(task):
        finished.append(task)
        notified.set()

    runner.on_finished = on_finished
    assert runner.recover() == []                     # nothing to report as interrupted
    assert calls["finish"] == []                      # building the app starts no work
    runner.dispatch()                                 # the server's start-up does
    # The worker leaves _threads before calling on_finished, so joining a snapshot can miss it.
    assert notified.wait(5), "The resumed PR did not deliver its completion notice"
    task = runner.store.get("t1")
    assert calls["finish"] == ["t1"] and calls["agents"] == []
    assert task.status == "done" and task.merged and task.message == "Done: merged into main."
    assert any(s.endswith(RESUMED_STEP) for s in task.steps)
    assert [t.id for t in finished] == ["t1"]         # the usual phone notice of a finished task
    assert runner.running_count() == 0


def test_a_second_recover_does_not_start_it_twice(tmp_path, calls):
    runner = build(tmp_path)
    caught(runner)
    calls["gate"].clear()                             # finish_pr is still waiting for the checks
    runner.recover()
    runner.dispatch()
    assert runner.store.get("t1").status == "running"
    assert runner.recover() == []                     # called again in the same process
    assert runner.running_count() == 1 and runner.can_cancel("t1")
    calls["gate"].set()
    join(runner)
    assert calls["finish"] == ["t1"] and calls["agents"] == []
    assert runner.store.get("t1").status == "done"


def test_its_repository_stays_busy_while_it_waits(tmp_path, calls):
    runner = build(tmp_path)
    caught(runner)
    calls["gate"].clear()
    runner.recover()
    runner.dispatch()
    runner.submit(Task(id="next", repo="u/demo", title="Next", details="", agent="codex", where="local",
                       created_at=3.0))
    assert runner.store.get("next").status == "queued"   # one task at a time per repository
    calls["gate"].set()
    join(runner)
    join(runner)
    assert calls["agents"] == ["next"]                   # it starts once the PR is merged


def test_a_pr_merged_by_hand_meanwhile_is_just_recorded(tmp_path, calls):
    runner = build(tmp_path, FakeGitHub(merged=True))
    caught(runner)
    runner.recover()
    runner.dispatch()
    join(runner)
    task = runner.store.get("t1")
    assert calls["finish"] == [] and task.merged and task.status == "done"


def test_a_failure_while_resuming_leaves_the_pr_open(tmp_path, calls, monkeypatch):
    def boom(self, task, repo_dir, wt, ident, step):
        raise RuntimeError("GitHub said no")

    monkeypatch.setattr(Runner, "_finish_pr", boom)
    runner = build(tmp_path)
    caught(runner)
    runner.recover()
    runner.dispatch()
    join(runner)
    task = runner.store.get("t1")
    assert task.status == "done" and not task.merged
    assert task.message == "Pull request left open for you: GitHub said no"


def test_cancel_while_resumed_keeps_the_pr(tmp_path, calls, monkeypatch):
    def wait_cancel(self, task, repo_dir, wt, ident, step):
        self._cancel_events[task.id].wait(5)
        self._check_cancelled(task)

    monkeypatch.setattr(Runner, "_finish_pr", wait_cancel)
    runner = build(tmp_path)
    caught(runner)
    runner.recover()
    runner.dispatch()
    assert runner.cancel("t1", wait=5)
    task = runner.store.get("t1")
    assert task.status == "cancelled" and "stays open on GitHub" in task.message


@pytest.mark.parametrize("why, kw, runner_kw", [
    ("no pull request step yet", {"steps": ["10:00:00 Agent finished (exit code 0)"]}, {}),
    ("no PR url", {"pr_url": ""}, {}),
    ("already merged", {"merged": True}, {}),
    ("closed on GitHub", {"pr_closed": True}, {}),
    ("from the task inbox", {"untrusted": True}, {}),
    ("a managed policy task", {"policy_key": "obj/task/1"}, {}),
    ("its worktree is gone", {"worktree": False}, {}),
    ("auto-merge is off", {}, {"auto_merge": False}),
    ("resumed twice already", {"steps": [f"10:00:01 Pull request: {PR_URL}", f"10:05:00 {RESUMED_STEP}",
                                         f"10:10:00 {RESUMED_STEP}"]}, {}),
])
def test_other_running_tasks_are_still_interrupted(tmp_path, calls, why, kw, runner_kw):
    runner = build(tmp_path, **runner_kw)
    caught(runner, **kw)
    interrupted = runner.recover()
    runner.dispatch()
    join(runner)
    assert [t.id for t in interrupted] == ["t1"], why
    task = runner.store.get("t1")
    assert task.status == "failed" and task.message == INTERRUPTED_MESSAGE, why
    assert calls["finish"] == [] and calls["agents"] == [], why


def test_a_fix_round_is_queued_when_the_resumed_checks_fail(tmp_path, calls, monkeypatch):
    planned = []

    def failing(self, task, repo_dir, wt, ident, step):
        raise runner_mod.ChecksFailed("pytest failed", sha="a" * 40, names=["pytest"])

    monkeypatch.setattr(Runner, "_finish_pr", failing)
    monkeypatch.setattr(Runner, "_plan_fix_round", lambda self, task, exc, step: "fix")
    monkeypatch.setattr(Runner, "_queue_fix_round", lambda self, task, fix: planned.append((task.id, fix)))
    runner = build(tmp_path)
    caught(runner)
    runner.recover()
    runner.dispatch()
    join(runner)
    assert planned == [("t1", "fix")]
    assert runner.store.get("t1").message == "Pull request left open for you: pytest failed"


# ------------------------------------------------------------------ the chain rule

def chain(runner: Runner, parent_status="failed", parent_message=INTERRUPTED_MESSAGE) -> Task:
    parent = Task(id="parent", repo="u/demo", title="First", details="", agent="claude-code", where="local",
                  created_at=1.0, status=parent_status, branch="baton/parent", base="main",
                  message=parent_message, finished_at=5.0, status_project_id="u/demo",
                  status_task_id="AP-01")
    child = Task(id="child", repo="u/demo", title="Second", details="", agent="claude-code", where="local",
                 created_at=2.0, status="queued", branch="baton/child", base="main",
                 status_project_id="u/demo", status_task_id="AP-02", predecessor_runs=["parent"])
    runner.store.save_many([parent, child])
    return child


def test_the_dependent_of_an_interrupted_run_stays_queued(tmp_path, calls):
    runner = build(tmp_path)
    chain(runner)
    runner.dispatch()
    child = runner.store.get("child")
    assert child.status == "queued" and calls["agents"] == []
    assert child.message == runner_mod.INTERRUPTED_PARENT_WAIT
    es = localize(child.message, "es")
    assert es != child.message and "reinicio" in es


def test_a_plain_failure_still_stops_the_chain(tmp_path, calls):
    runner = build(tmp_path)
    chain(runner, parent_message="The agent stopped with exit code 1; see the log.")
    runner.dispatch()
    child = runner.store.get("child")
    assert child.status == "cancelled" and child.message.startswith("Chain stopped because AP-01")


def test_continuing_the_interrupted_run_carries_its_dependents(tmp_path, calls):
    runner = build(tmp_path)
    chain(runner)
    runner.dispatch()
    follow = Task(id="parent-again", repo="u/demo", title="First", details="", agent="claude-code",
                  where="local", created_at=3.0, branch="baton/parent-again", base="main",
                  start_from="interrupted:parent")
    runner.submit(follow)
    join(runner)
    assert runner.store.get("child").predecessor_runs == ["parent-again"]
    assert calls["agents"] == ["parent-again"]                 # the continuation runs first
    assert runner.store.get("child").status == "queued"        # and the child waits for it

