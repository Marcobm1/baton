import re

import pytest

from baton.task_queue import queue_version
from baton.task_store import TaskStore
from test_queue import _task, _web, _open, _wait_done
from test_runner import make_repo


@pytest.fixture
def waiting(tmp_path, monkeypatch):
    client = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates")
    runner = client.app.state.ctx.runner
    runner.set_overheated(True)  # hold dispatch without needing a repository or agent
    tasks = [_task(k, created=i) for i, k in enumerate("abcde")]
    tasks[2].predecessor_runs = ["a"]
    tasks[4].predecessor_runs = ["c"]
    runner.store.save_many(tasks)
    return client, runner


def test_move_chain_and_positions_survive_reload(waiting):
    _, runner = waiting

    def move(task, action, target=""):
        runner.edit_queue(queue_version(runner.queued()), [task], action, target=target)

    move("a", "bottom")
    assert [t.id for t in runner.queued()] == list("bdace")
    info = runner.queue_info()
    assert info["c"]["position"] == 4 and info["c"]["waiting_for"].id == "a"
    assert TaskStore(runner.store.dir).get("e").queue_rank == 4
    with pytest.raises(ValueError, match="predecessors"):
        move("c", "top")
    move("a", "up")
    assert [t.id for t in runner.queued()] == list("baced")
    move("a", "before", "b")
    assert [t.id for t in runner.queued()] == list("acebd")
    move("a", "down")
    assert [t.id for t in runner.queued()] == list("baced")
    runner.store.save(_task("new"))
    assert runner.queued()[-1].id == "new"


def test_bulk_edits_check_snapshot_csrf_and_origin(waiting):
    client, runner = waiting
    html = client.get("/tasks").text
    fields = dict(csrf=re.search(r'data-csrf="([^"]+)', html)[1],
                  version=re.search(r'data-version="([^"]+)', html)[1],
                  ids=["c", "d"], action="priority", priority="high")

    def post(**kwargs):
        return client.post("/tasks/queue", data=fields, **kwargs)

    assert post(headers={"origin": "https://other.invalid"}).status_code == 403
    assert client.post("/tasks/queue", data={**fields, "csrf": ""}).status_code == 403
    assert post().status_code == 200
    assert [t.id for t in runner.queued()] == list("dacbe")
    assert all(runner.store.get(i).priority == "high" for i in "cd")
    fields.update(action="cancel")
    assert post().status_code == 409
    fields.update(version=queue_version(runner.queued()))
    assert post().status_code == 200
    assert all(runner.store.get(i).status == "cancelled" for i in "cd")


def test_start_between_render_and_bulk_cancel_is_atomic(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    gates = tmp_path / "gates"
    client = _web(tmp_path, monkeypatch, work, gates)
    runner = client.app.state.ctx.runner
    runner.store.save_many([_task("first", created=0), _task("second", created=1)])
    page = client.get("/tasks").text
    runner.dispatch()
    try:
        assert runner.store.get("first").status == "running"
        for action in ("top", "cancel"):
            response = client.post("/tasks/queue", data={
                "version": re.search(r'data-version="([^"]+)', page)[1],
                "csrf": re.search(r'data-csrf="([^"]+)', page)[1],
                "ids": ["first", "second"], "action": action,
            })
            assert response.status_code == 409
        assert runner.store.get("first").status == "running"
        assert runner.store.get("second").queue_rank is None
        assert runner.store.get("second").status == "queued"
    finally:
        _open(gates)
        _wait_done(runner.store, "second")


def test_bulk_moves_cross_priority_and_keep_selection_order(waiting):
    _, runner = waiting
    runner.set_priority("a", "high")
    runner.edit_queue(queue_version(runner.queued()), ["d", "b"], "top")
    assert [t.id for t in runner.queued()] == list("bdace")
    assert all(runner.store.get(i).priority == "high" for i in "bd")
    runner.edit_queue(queue_version(runner.queued()), ["b", "d"], "bottom")
    assert [t.id for t in runner.queued()] == list("acebd")
    assert all(runner.store.get(i).priority == "normal" for i in "bd")


def test_dispatch_rereads_rank_after_fetching_checklist(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    gates = tmp_path / "gates"
    client = _web(tmp_path, monkeypatch, work, gates)
    runner = client.app.state.ctx.runner
    first, second = _task("first", created=0), _task("second", created=1)
    first.status_project_id, first.status_task_id = "x/demo", "AP-01"
    runner.store.save_many([first, second])
    dispatch = runner.dispatch
    # Hold the edit's own dispatch: the original pass must see the new order.
    monkeypatch.setattr(runner, "dispatch", lambda: None)

    def fetch_checklist(pid):
        runner.edit_queue(queue_version(runner.queued()), ["second"], "top")
        return "## Next\n### API (AP)\n- [ ] [AP-01] First\n"

    monkeypatch.setattr(runner.github, "map_source", fetch_checklist)
    dispatch()
    try:
        assert runner.store.get("second").status == "running"
        assert runner.store.get("first").status == "queued"
    finally:
        _open(gates)
        for task in (first, second):
            if runner.store.get(task.id).started_at is not None:
                _wait_done(runner.store, task.id)
