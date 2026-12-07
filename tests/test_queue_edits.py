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

    move("a", "after", "d")
    assert [t.id for t in runner.queued()] == list("bdace")
    info = runner.queue_info()
    assert info["c"]["position"] == 4 and info["c"]["waiting_for"].id == "a"
    assert TaskStore(runner.store.dir).get("e").queue_rank == 4
    with pytest.raises(ValueError, match="predecessors"):
        move("c", "before", "b")
    move("a", "before", "b")
    assert [t.id for t in runner.queued()] == list("acebd")
    move("a", "after", "d")
    assert [t.id for t in runner.queued()] == list("bdace")
    runner.store.save(_task("new"))
    assert runner.queued()[-1].id == "new"


def test_drag_edits_check_snapshot_csrf_and_origin(waiting):
    client, runner = waiting
    html = client.get("/tasks").text
    fields = dict(csrf=re.search(r'data-csrf="([^"]+)', html)[1],
                  version=re.search(r'data-version="([^"]+)', html)[1],
                  ids=["d"], action="before", target="a")

    def post(**kwargs):
        return client.post("/tasks/queue", data=fields, **kwargs)

    assert post(headers={"origin": "https://other.invalid"}).status_code == 403
    assert client.post("/tasks/queue", data={**fields, "csrf": ""}).status_code == 403
    assert post().status_code == 200
    assert [t.id for t in runner.queued()] == list("dabce")
    assert post().status_code == 409  # the page's version is now stale
    fields.update(version=queue_version(runner.queued()))
    # GN-143: the bulk actions and several ids at once are gone.
    for action in ("priority", "cancel", "top", "bottom", "up", "down"):
        assert client.post("/tasks/queue", data={**fields, "action": action}).status_code == 400, action
    assert client.post("/tasks/queue", data={**fields, "ids": ["b", "d"]}).status_code == 400
    assert [t.id for t in runner.queued()] == list("dabce")
    assert all(runner.store.get(i).status == "queued" for i in "abcde")


def test_start_between_render_and_drag_is_atomic(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    gates = tmp_path / "gates"
    client = _web(tmp_path, monkeypatch, work, gates)
    runner = client.app.state.ctx.runner
    runner.store.save_many([_task("first", created=0), _task("second", created=1)])
    page = client.get("/tasks").text
    runner.dispatch()
    try:
        assert runner.store.get("first").status == "running"
        response = client.post("/tasks/queue", data={
            "version": re.search(r'data-version="([^"]+)', page)[1],
            "csrf": re.search(r'data-csrf="([^"]+)', page)[1],
            "ids": ["second"], "action": "before", "target": "first",
        })
        assert response.status_code == 409
        assert runner.store.get("first").status == "running"
        assert runner.store.get("second").queue_rank is None
        assert runner.store.get("second").status == "queued"
    finally:
        _open(gates)
        _wait_done(runner.store, "second")


def test_drop_takes_the_priority_of_its_neighbour(waiting):
    _, runner = waiting
    runner.set_priority("a", "high")
    runner.edit_queue(queue_version(runner.queued()), ["d"], "before", "a")
    assert [t.id for t in runner.queued()] == list("dabce")
    assert runner.store.get("d").priority == "high"
    runner.edit_queue(queue_version(runner.queued()), ["d"], "after", "e")
    assert [t.id for t in runner.queued()] == list("abced")
    assert runner.store.get("d").priority == "normal"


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
        runner.edit_queue(queue_version(runner.queued()), ["second"], "before", "first")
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
