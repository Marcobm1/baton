"""TL-13: a task cut by a restart goes on by itself, with a fake clock.

One interrupted run gives one "Continue from the branch" follow-up, queued (not
started) with the same agent, model and effort; a third interruption within 30
minutes gives none; the excluded kinds and the switch off give none."""

from __future__ import annotations

from fastapi.testclient import TestClient

from baton import next_step, restart_continue as rc
from baton.config import Settings
from baton.i18n import strings
from baton.notify import Notifier
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.task_store import INTERRUPTED_MESSAGE, INTERRUPTED_PREFIX
from baton.web import create_app
from baton.worktree import task_worktree_path

T = strings("en", "Huo")
NOW = 1_000_000.0


def build(tmp_path) -> Runner:
    clone = tmp_path / "clone"
    clone.mkdir(exist_ok=True)
    return Runner(TaskStore(tmp_path / "data"), LocalRepos("", f"u/demo={clone}"), timeout=10,
                  local_model="m", local_provider="p", git_name="n", git_email="e@x",
                  open_pr=lambda *a: "")


def running(runner: Runner, task_id="t1", worktree=True, **kw) -> Task:
    """A task whose agent was running when Huo stopped."""
    fields = dict(id=task_id, repo="u/demo", title="Export", details="Write the export.",
                  agent="codex", model="gpt-6.2-sol", effort="high", priority="high",
                  where="local", created_at=1.0, status="running", branch=f"baton/{task_id}",
                  base="main", started_at=2.0, steps=["10:00:00 Local clone: x"])
    task = Task(**(fields | kw))
    if worktree:
        task_worktree_path(runner.store.dir, task).mkdir(parents=True)
    runner.store.save(task)
    return task


def restart(runner: Runner, now: float) -> dict[str, Task]:
    """What web.py does at start-up: recover(), then queue the continuations."""
    return rc.queue(runner, runner.recover(), t=T, context=lambda task: "Context\n\n", now=now)


def test_one_interrupted_task_gives_one_queued_followup(tmp_path):
    runner = build(tmp_path)
    running(runner)
    continued = restart(runner, NOW)
    assert list(continued) == ["t1"]
    new = runner.store.get(continued["t1"].id)
    assert new.status == "queued" and runner.running_count() == 0     # building the app starts nothing
    assert (new.agent, new.model, new.effort, new.priority) == ("codex", "gpt-6.2-sol", "high", "high")
    assert new.start_from == INTERRUPTED_PREFIX + "t1" and new.branch == f"baton/{new.id}"
    assert new.title == "Continue: Export" and new.base == "main"
    assert "git status" in new.details and "Check first whether the step you were on already happened" in new.details
    assert rc.auto_queued(new) and new.created_at == NOW
    old = runner.store.get("t1")
    assert old.status == "failed" and old.message == INTERRUPTED_MESSAGE
    # The interrupted task's page points to the continuation instead of offering it again.
    step = next_step.decide(old, {}, None, T)
    assert step["kind"] == "continued" and step["href"] == f"/tasks/{new.id}"
    # A second start-up does not queue it twice.
    assert rc.queue(runner, [old], t=T, context=lambda task: "", now=NOW + 5) == {}


def test_the_followup_text_is_the_usual_one(tmp_path):
    runner = build(tmp_path)
    running(runner)
    new = rc.queue(runner, runner.recover(), t=T, now=NOW)["t1"]
    assert new.details.startswith(T["original_task"] + "\nExport\nWrite the export.")
    assert T["your_reply"] in new.details


def test_a_third_interruption_in_30_minutes_gives_none(tmp_path):
    runner = build(tmp_path)
    running(runner)
    first = restart(runner, NOW)["t1"]
    running(runner, first.id, **{k: getattr(first, k) for k in (
        "title", "details", "created_at", "start_from", "steps")})
    second = restart(runner, NOW + 60)[first.id]                     # the second interruption
    running(runner, second.id, **{k: getattr(second, k) for k in (
        "title", "details", "created_at", "start_from", "steps")})
    assert second.title == "Continue: Export"                       # not "Continue: Continue: ..."
    assert restart(runner, NOW + 120) == {}                          # the third: left for the owner
    third = runner.store.get(second.id)
    assert third.status == "failed" and next_step.decide(third, {}, None, T)["kind"] == "continue"


def test_after_30_minutes_the_count_starts_again(tmp_path):
    runner = build(tmp_path)
    running(runner)
    first = restart(runner, NOW)["t1"]
    running(runner, first.id, created_at=first.created_at, start_from=first.start_from, steps=first.steps)
    second = restart(runner, NOW + 60)[first.id]
    running(runner, second.id, created_at=second.created_at, start_from=second.start_from, steps=second.steps)
    assert list(restart(runner, NOW + 60 + rc.WINDOW_S)) == [second.id]


def test_excluded_kinds_give_none(tmp_path):
    runner = build(tmp_path)
    running(runner, "inbox", untrusted=True)
    running(runner, "policy", policy_key="attempt-1")
    running(runner, "folder", repo="folder:notes", branch="", worktree=False)
    running(runner, "cancelling", steps=[f"10:00:00 {rc.CANCEL_STEP}"])
    running(runner, "gone", worktree=False)
    running(runner, "other-repo", repo="u/elsewhere")                # no local clone any more
    running(runner, "held", agent="claude-code")
    # Claude Code's queue is held by a usage limit another run hit.
    runner.store.save(Task(id="stopped", repo="u/demo", title="s", details="", agent="claude-code",
                           where="local", created_at=1.0, status="failed", branch="baton/stopped",
                           limit_stop={"agent": "claude-code", "at": NOW - 10, "resets_at": None}))
    interrupted = runner.recover()
    assert len(interrupted) == 7
    assert rc.queue(runner, interrupted, t=T, context=lambda task: "", now=NOW) == {}
    assert not runner.queued()


def test_switch_off_gives_none_and_it_is_on_by_default(tmp_path):
    runner = build(tmp_path)
    assert rc.enabled(runner.store.dir)                              # Marco's default: on
    rc.set_enabled(runner.store.dir, False)
    running(runner)
    assert restart(runner, NOW) == {}
    assert not runner.queued()


def test_one_telegram_line_says_what_was_continued():
    n = Notifier(telegram_bot_token="t", telegram_chat_id="c", app_name="Huo", public_url="https://huo.example")
    sent = []
    n.send_async = lambda title, body, **kw: sent.append((title, body, kw))
    a = Task(id="a", repo="x/demo", title="Fix it", details="", agent="codex", where="local", created_at=1.0)
    b = Task(id="b", repo="x/demo", title="Other", details="", agent="codex", where="local", created_at=1.0)
    c = Task(id="c", repo="x/demo", title="Continue: Fix it", details="", agent="codex", where="local",
             created_at=2.0)
    n.notify_interrupted([a], {"a": c})
    title, body, kw = sent[-1]
    assert "Continuing" in title and kw["severity"] == "warn"
    assert "«Fix it»" in body and "continues it from its branch" in body
    assert body.endswith("https://huo.example/tasks/c")
    n.notify_interrupted([a, b], {"a": c})
    title, body, kw = sent[-1]
    assert len(sent) == 2 and "Interrupted" in title and kw["severity"] == "bad"
    assert "by itself: «Fix it»" in body and "Waiting for you" in body and body.rstrip().endswith("/tasks/b")


def test_start_up_queues_it_and_the_machines_switch(tmp_path, monkeypatch):
    data, clone = tmp_path / "data", tmp_path / "clone"
    clone.mkdir()
    store = TaskStore(data)
    task = Task(id="t1", repo="u/demo", title="Export", details="", agent="codex", where="local",
                created_at=1.0, status="running", branch="baton/t1", base="main")
    task_worktree_path(store.dir, task).mkdir(parents=True)
    store.save(task)
    app = create_app(Settings(data_dir=data, self_update=False, local_paths=f"u/demo={clone}"))
    ctx = app.state.ctx
    queued = [t for t in ctx.store.all() if t.status == "queued"]
    assert [t.start_from for t in queued] == ["interrupted:t1"]
    assert ctx.runner.running_count() == 0                           # started by the lifespan, not here
    monkeypatch.setattr(ctx.machines, "list_machines", lambda: [])
    client = TestClient(app)        # no lifespan: nothing starts in this test
    def section(page: str) -> str:
        return page.split('id="restart-continue"', 1)[1].split("</section>", 1)[0]

    assert 'value="true" checked' in section(client.get("/settings").text)
    assert client.post("/machines/restart-continue", data={}).status_code == 403
    response = client.post("/machines/restart-continue", data={"csrf": ctx.csrf_token})
    assert T["rc_saved"] in response.text and not rc.enabled(ctx.store.dir)
    assert 'value="true" checked' not in section(response.text)
    client.post("/machines/restart-continue", data={"csrf": ctx.csrf_token, "enabled": "true"})
    assert rc.enabled(ctx.store.dir)
