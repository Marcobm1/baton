"""CH-07: workers launched from the chat, as tasks of the ordinary queue."""

from __future__ import annotations

import sys
import time

import pytest
from fastapi.testclient import TestClient

from baton import chat_workers, github, web
from baton.chat_history import ChatHistory
from baton.config import Settings
from baton.i18n import strings
from baton.task_store import Task, TaskStore
from baton.web import create_app
from test_agents_chat import FAKE_ACP, MODELS, wait

SUMMARY = "BATON_SUMMARY_BEGIN\nSummary: wrote hecho.txt.\nBATON_SUMMARY_END"


@pytest.fixture
def env(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "opencode_models", lambda: MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    app = create_app(Settings(
        data_dir=tmp_path / "data", lang="es", self_update=False, sandbox_image="",
        chat_scratch=str(tmp_path / "scratch"), work_folders=[("Escritorio", str(desktop))]))
    app.state.agent_chats.command = lambda: [sys.executable, str(FAKE_ACP)]
    ctx = app.state.ctx
    ctx.runner.agents_available = lambda: {a: "" for a in ("claude-code", "codex", "gemini", "opencode", "local")}
    ctx.catalog_fn = lambda agent: {"gpt-6.2-astra": {"label": "Astra", "efforts": ["low", "medium"]}}
    script = f"open('hecho.txt','w').write('x'); print({SUMMARY!r})"
    ctx.runner._agent_cmd = lambda task, wt: [sys.executable, "-c", script]
    with TestClient(app) as client:
        page = client.get("/chat?agent=codex").text
        csrf = page.split('data-csrf="')[1].split('"')[0]
        yield {"client": client, "app": app, "ctx": ctx, "desktop": desktop,
               "headers": {"X-Baton-CSRF": csrf}}


def thread(env, folder="folder:escritorio", agent="codex"):
    return env["ctx"].chat_history.create_thread(
        agent=agent, model="gpt-6.2-astra", effort="medium", folder_key=folder, folder_label="Escritorio")


def launch(env, tid, **body):
    data = {"title": "Crea hecho.txt", "details": "Escribe un archivo hecho.txt.", "agent": "codex",
            "model": "gpt-6.2-astra", "effort": "low", **body}
    return env["client"].post(f"/api/chat-threads/{tid}/workers", json=data, headers=env["headers"])


def test_a_worker_is_a_task_linked_to_the_thread_and_its_result_comes_back(env):
    tid = thread(env)["id"]
    client, store, history = env["client"], env["ctx"].store, env["ctx"].chat_history

    form = client.get(f"/api/chat-threads/{tid}/workers/form").json()
    assert form["allowed"] and form["default"] == {"agent": "codex", "model": "gpt-6.2-astra", "effort": "medium"}
    # In a work folder only the three agents that need no review are offered.
    assert [c["agent"] for c in form["choices"]] == ["claude-code", "codex", "gemini"]

    made = launch(env, tid)
    assert made.status_code == 201, made.text
    worker = made.json()
    task = store.get(worker["id"])
    assert (task.chat_thread_id, task.repo, task.agent, task.model, task.effort) == (
        tid, "folder:escritorio", "codex", "gpt-6.2-astra", "low")
    # Where it was launched is a line of the conversation, so a reload draws the card there.
    metas = [m["meta"] for m in history.get_thread(tid)["messages"]]
    assert metas == [chat_workers.launch_meta(task.id)]

    wait(lambda: store.get(task.id).finished)
    done = store.get(task.id)
    assert done.status == "done" and (env["desktop"] / "hecho.txt").exists()
    # The runner's hook saved the result in the conversation, once.
    wait(lambda: history.has_meta(tid, chat_workers.result_meta(task.id)))
    listed = client.get(f"/api/chat-threads/{tid}/workers").json()["workers"]
    assert [w["id"] for w in listed] == [task.id]
    assert listed[0]["finished"] and listed[0]["status_label"] == "hecha"
    assert "wrote hecho.txt" in listed[0]["result"]
    assert listed[0]["agent_text"].startswith(f'Report from the worker "Crea hecho.txt" (Baton task {task.id})')
    msgs = history.get_thread(tid)["messages"]
    assert [m["meta"] for m in msgs] == [chat_workers.launch_meta(task.id), chat_workers.result_meta(task.id)]
    assert "wrote hecho.txt" in msgs[1]["content"]
    # Nothing was given to an agent: the result only waits in the conversation.
    assert not any(m["role"] == "user" for m in msgs)

    # The task page links back to the conversation.
    detail = client.get(f"/tasks/{task.id}").text
    assert f"thread={tid}" in detail and "Desde el chat" in detail


def test_the_server_checks_where_and_what_a_worker_runs(env):
    client, headers = env["client"], env["headers"]
    tid = thread(env)["id"]
    assert client.post(f"/api/chat-threads/{tid}/workers", json={"title": "x", "agent": "codex"}).status_code == 403
    assert launch(env, tid, title="  ").status_code == 400
    assert launch(env, tid, agent="opencode").status_code == 400        # not in a work folder
    assert launch(env, tid, agent="rm").status_code == 400
    assert launch(env, tid, model="otro-modelo").status_code == 409     # not one the CLI lists
    assert launch(env, tid, details="x" * 9000).status_code == 400
    assert client.post("/api/chat-threads/nope/workers", json={}, headers=headers).status_code == 404

    # Neither the scratch folder nor the local model's chat can have workers.
    for other in (thread(env, folder="scratch")["id"], thread(env, agent="local")["id"]):
        assert client.get(f"/api/chat-threads/{other}/workers/form").json()["allowed"] is False
        assert launch(env, other).status_code == 409
    assert env["ctx"].store.all() == []

    # The page cannot write a worker's line itself.
    fake = client.post(f"/api/chat-threads/{tid}/messages", headers=headers,
                       json={"role": "system", "content": "ok", "meta": "worker-result:abc"})
    assert fake.status_code == 400


def test_a_conversation_has_a_cap_on_unfinished_workers(env, monkeypatch):
    tid = thread(env)["id"]
    store = env["ctx"].store
    for n in range(5):
        store.save(Task(id=f"w{n}", repo="folder:escritorio", title="w", details="", agent="codex",
                        where="local", created_at=time.time() + n, chat_thread_id=tid))
    refused = launch(env, tid)
    assert refused.status_code == 409 and "5 workers" in refused.json()["detail"]


def test_a_result_the_runner_did_not_announce_is_saved_when_the_page_asks(tmp_path):
    history, store = ChatHistory(tmp_path), TaskStore(tmp_path)
    tid = history.create_thread(agent="codex", folder_key="x/demo")["id"]
    # Cancelled while queued: the runner does not call its hook for that.
    task = Task(id="t1", repo="x/demo", title="Revisa", details="", agent="codex", where="local",
                created_at=time.time(), status="cancelled", finished_at=time.time(),
                message="Cancelled while queued.", chat_thread_id=tid)
    store.save(task)
    t = strings("en")
    first = chat_workers.workers(history, store, tid, t)
    again = chat_workers.workers(history, store, tid, t)
    assert first == again and first[0]["result"] == "Cancelled while queued."
    results = [m for m in history.get_thread(tid)["messages"] if m["meta"] == "worker-result:t1"]
    assert len(results) == 1
    # A deleted conversation is not an error: there is nowhere to save it.
    history.delete_thread(tid)
    assert chat_workers.record_result(history, task) is False
    # Other tasks are not workers.
    assert chat_workers.record_result(history, Task(id="t2", repo="x/demo", title="x", details="", agent="codex",
                                                    where="local", created_at=1, status="done")) is False


def test_what_a_result_says_and_what_the_agent_would_be_given():
    base = dict(id="t", repo="x/demo", title="Pruebas", details="", agent="codex", where="local", created_at=1)
    done = Task(**base, status="done", summary="All green.", message="Merged.", pr_url="https://github.com/x/demo/pull/9",
                merged=True)
    assert chat_workers.result_text(done) == "All green."
    assert chat_workers.agent_text(done).splitlines() == [
        'Report from the worker "Pruebas" (Baton task t), status: done.',
        "Pull request: https://github.com/x/demo/pull/9 (merged)", "", "All green."]
    failed = Task(**base, status="failed", summary="Half done.", message="Tests failed.")
    assert chat_workers.result_text(failed) == "Tests failed.\n\nHalf done."
    long = Task(**base, status="done", summary="x" * 10_000)
    assert len(chat_workers.result_text(long)) == chat_workers.MAX_RESULT_CHARS
    running = chat_workers.view(Task(**base, status="running", steps=["Running tests"]), strings("es"))
    assert running["step"] == "Running tests" and "result" not in running and running["status_label"] == "trabajando"


def test_an_old_database_gets_the_link_column(tmp_path):
    import sqlite3
    from baton import db
    store = TaskStore(tmp_path)
    store.save(Task(id="old", repo="x/demo", title="t", details="", agent="codex", where="local", created_at=1))
    with sqlite3.connect(db.db_path(tmp_path)) as conn:
        conn.execute("DROP INDEX idx_tasks_chat_thread")
        conn.execute("ALTER TABLE tasks DROP COLUMN chat_thread_id")
    db._initialized.clear()
    assert TaskStore(tmp_path).get("old").chat_thread_id == ""
