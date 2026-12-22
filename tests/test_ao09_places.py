"""AO-09: places per agent or model.

A fake runner with three queued tasks and one place runs one; another agent's task
goes ahead. Model patterns, no rows, the queue row's words and the /machines form."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from baton import places
from baton.config import Settings
from baton.i18n import strings
from baton.places import Pool
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.web import create_app

T = strings("en", "Huo")


def build_runner(tmp_path, max_parallel=5):
    return Runner(TaskStore(tmp_path), LocalRepos("", ""), timeout=10, local_model="qwen",
                  local_provider="p", git_name="n", git_email="e@x", open_pr=lambda *a: "",
                  max_parallel=max_parallel)


def queued(task_id, agent, repo, created=2.0, model=""):
    return Task(id=task_id, repo=repo, title=task_id, details="", agent=agent, where="local",
                created_at=created, model=model)


@pytest.fixture
def started(monkeypatch):
    runs: list[str] = []
    monkeypatch.setattr(Runner, "_run", lambda self, task: runs.append(task.id))   # keeps running
    return runs


def join(runner):
    for thread in list(runner._threads.values()):
        thread.join(5)


def test_one_place_runs_one_and_another_agent_goes_ahead(tmp_path, started):
    runner = build_runner(tmp_path)
    places.save(runner.store.dir, [Pool("codex", "gpt-6.2-astra", 1)])
    runner.submit_batch([queued("astra-a", "codex", "u/a", 2.0, "gpt-6.2-astra"),
                         queued("astra-b", "codex", "u/b", 3.0, "gpt-6.2-astra"),
                         queued("astra-c", "codex", "u/c", 4.0, "GPT-6.2-ASTRA"),
                         queued("claude-d", "claude-code", "u/d", 5.0, "opus")])
    join(runner)
    assert sorted(started) == ["astra-a", "claude-d"]
    info = runner.queue_info()
    assert info["astra-b"]["pool"] == {"label": "gpt-6.2-astra", "taken": 1, "places": 1}
    assert T["queue_places"] % (1, 1, "gpt-6.2-astra") == "Waiting: 1 of 1 places for gpt-6.2-astra taken"

    # The place frees up: the next one in the queue starts.
    with runner._lock:
        runner._active.pop("astra-a")
    done = runner.store.get("astra-a")
    done.status, done.finished_at = "done", time.time()
    runner.store.save(done)
    runner.dispatch()
    join(runner)
    assert started[-1] == "astra-b"


def test_other_models_of_the_same_agent_and_patterns(tmp_path, started):
    runner = build_runner(tmp_path)
    places.save(runner.store.dir, [Pool("codex", "gpt-6.*-astra", 1)])
    runner.submit_batch([queued("a", "codex", "u/a", 2.0, "gpt-6.2-astra"),
                         queued("b", "codex", "u/b", 3.0, "gpt-6.3-astra"),
                         queued("c", "codex", "u/c", 4.0, "gpt-6.2-sol"),
                         queued("d", "codex", "u/d", 5.0, "")])          # CLI default: no pattern matches
    join(runner)
    assert sorted(started) == ["a", "c", "d"]


def test_a_row_without_a_model_counts_every_model_of_the_agent(tmp_path, started):
    runner = build_runner(tmp_path)
    places.save(runner.store.dir, [Pool("local", "", 1)])
    runner.submit_batch([queued("l1", "local", "u/a", 2.0), queued("l2", "local", "u/b", 3.0, "other")])
    join(runner)
    assert started == ["l1"]
    assert runner.queue_info()["l2"]["pool"]["label"] == "IA local"


def test_no_rows_no_change(tmp_path, started):
    runner = build_runner(tmp_path, max_parallel=2)
    runner.submit_batch([queued(f"t{i}", "codex", f"u/{i}", 2.0 + i, "gpt-6.2-astra") for i in range(3)])
    join(runner)
    assert sorted(started) == ["t0", "t1"]                     # only the computer's limit
    assert runner.queue_info()["t2"]["pool"] is None


def test_orchestration_attempts_count_as_tasks(tmp_path, started):
    runner = build_runner(tmp_path)
    places.save(runner.store.dir, [Pool("codex", "", 1)])
    attempt = queued("attempt", "codex", "u/a", 2.0)
    attempt.policy_key = "policy:o1:t1:1"                      # what workflow_bridge queues
    runner.submit_batch([attempt, queued("plain", "codex", "u/b", 3.0)])
    join(runner)
    assert started == ["attempt"]


def test_parse_the_form():
    assert places.parse(["codex", "claude-code"], ["gpt-6.2-astra", ""], ["1", ""]) == [
        Pool("codex", "gpt-6.2-astra", 1)]                         # a row with no places is removed
    for agents, models, counts in ([["nobody"], [""], ["1"]], [["codex"], ["a b"], ["1"]],
                                   [["codex"], [""], ["0"]], [["codex"], [""], ["x"]],
                                   [["codex", "codex"], ["M", "m"], ["1", "2"]]):
        with pytest.raises(ValueError):
            places.parse(agents, models, counts)


def test_an_unreadable_value_is_no_rows(tmp_path):
    from baton import db
    db.set_meta_value(tmp_path, places.KEY, "not json")
    assert places.load(tmp_path) == []


def test_machines_form_and_task_page(tmp_path, monkeypatch):
    monkeypatch.setattr(Runner, "_run", lambda self, task: None)
    app = create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="en"))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.machines, "list_machines", lambda: [])
    client = TestClient(app)
    page = client.get("/settings").text
    assert 'id="places"' in page and T["pl_none"] in page
    assert client.post("/machines/places", data={"agent": "codex", "model": "x", "places": "1"}).status_code == 403
    r = client.post("/machines/places", data={"csrf": ctx.csrf_token, "agent": ["codex", "gemini"],
                                              "model": ["gpt-6.2-astra", ""], "places": ["1", ""]})
    assert T["pl_saved"] in r.text and 'value="gpt-6.2-astra"' in r.text
    assert places.load(ctx.store.dir) == [Pool("codex", "gpt-6.2-astra", 1)]
    r = client.post("/machines/places", data={"csrf": ctx.csrf_token, "agent": "codex", "model": "", "places": "99"})
    assert T["pl_invalid"] in r.text
    assert places.load(ctx.store.dir) == [Pool("codex", "gpt-6.2-astra", 1)]   # unchanged

    running = queued("run", "codex", "u/a", 1.0, "gpt-6.2-astra")
    running.status, running.started_at = "running", time.time()
    ctx.store.save(running)
    ctx.store.save(queued("wait", "codex", "u/b", 2.0, "gpt-6.2-astra"))
    detail = client.get("/tasks/wait").text
    assert "Waiting: 1 of 1 places for gpt-6.2-astra taken" in detail
