"""GN-209: GET /api/tasks for read-only tokens, and the `— Telegram` inbox signature."""

from __future__ import annotations

from fastapi.testclient import TestClient

from baton.api_tokens import READ_ONLY_PATHS
from baton.routes.api import FINISHED_SHOWN, TASK_FIELDS
from baton.task_inbox import sender, task_details
from baton.task_store import Task

from test_gn205_api_tokens import _app, _bearer

SECRET_DETAILS = "PROMPT-TEXT-never-shown"
SECRET_MESSAGE = "LOG-LINE-never-shown"


def _task(task_id: str, status: str, created: float, **kw) -> Task:
    return Task(
        id=task_id, repo="Marcobm1/demo", title=f"Title {task_id}", details=SECRET_DETAILS,
        agent="claude-code", where="local", created_at=created, status=status,
        branch="baton/secret-branch", worktree="C:/secret/worktree", message=SECRET_MESSAGE,
        review="review " + SECRET_MESSAGE, model="sonnet", **kw,
    )


def _seed(app) -> None:
    store = app.state.ctx.runner.store
    store.save(_task("run-1", "running", 100.0, started_at=110.0))
    store.save(_task("q-low", "queued", 200.0, priority="low"))
    store.save(_task("q-high", "queued", 300.0, priority="high"))
    for n in range(FINISHED_SHOWN + 2):
        store.save(_task(f"done-{n:02d}", "done", 10.0 + n, finished_at=1000.0 + n,
                         pr_url=f"https://github.com/Marcobm1/demo/pull/{n}"))


def test_api_tasks_is_a_read_only_path():
    assert "/api/tasks" in READ_ONLY_PATHS


def test_token_reads_tasks_with_allow_listed_fields_only(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    _seed(app)
    _, raw = app.state.ctx.api_tokens.create("Telegram assistant")
    client = TestClient(app)

    r = client.get("/api/tasks", headers=_bearer(raw))
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    data = r.json()
    assert set(data) == {"running", "queued", "finished"}

    assert [t["id"] for t in data["running"]] == ["run-1"]
    # Queued in start order: high priority first, with its place in the queue.
    assert [(t["id"], t["position"], t["repo_position"]) for t in data["queued"]] == [
        ("q-high", 1, 1), ("q-low", 2, 2)]
    # The last FINISHED_SHOWN finished tasks, newest first.
    finished = data["finished"]
    assert len(finished) == FINISHED_SHOWN
    assert finished[0]["id"] == f"done-{FINISHED_SHOWN + 1:02d}"
    assert finished[0]["pr_url"].endswith(f"/pull/{FINISHED_SHOWN + 1}")

    for row in data["running"] + data["finished"]:
        assert set(row) == set(TASK_FIELDS)
    for row in data["queued"]:
        assert set(row) == set(TASK_FIELDS) | {"position", "repo_position", "start_after"}
    # No prompt, logs, branches or paths anywhere in the answer.
    for leak in (SECRET_DETAILS, SECRET_MESSAGE, "secret-branch", "secret/worktree"):
        assert leak not in r.text, leak


def test_api_tasks_refuses_other_methods_and_sub_paths(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    _seed(app)
    _, raw = app.state.ctx.api_tokens.create("bot")
    client = TestClient(app)
    assert client.get("/api/tasks").status_code == 401                     # no token
    for method in ("POST", "PUT", "PATCH", "DELETE", "HEAD"):
        assert client.request(method, "/api/tasks", headers=_bearer(raw)).status_code == 401, method
    assert client.get("/api/tasks/run-1/events", headers=_bearer(raw)).status_code == 401
    assert client.get("/api/tasks/", headers=_bearer(raw)).status_code == 401


def test_telegram_signature_names_the_sender():
    assert sender("Add the CI badge.\n\n— Telegram") == "Telegram"
    assert sender("Add the CI badge.\n-- telegram\n") == "Telegram"
    assert sender("Add the CI badge.\n\n— Telegram bot") == ""          # extra words: just text
    details = task_details({"sender": "Telegram", "author": "Marcobm1", "ref": "Marcobm1/proyectos#7",
                            "url": "https://github.com/Marcobm1/proyectos/issues/7", "body": "x"})
    assert details.startswith("From: Telegram\n")
