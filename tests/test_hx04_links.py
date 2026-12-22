"""HX-04: a conversation and the work that came out of it, whichever store that work lives in."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from baton import chat_work, chat_workers, db, fix_round, github, restart_continue, web
from baton.config import Settings
from baton.i18n import strings
from baton.status import parse
from baton.task_store import Task

T = strings("es")


@pytest.fixture
def env(tmp_path, monkeypatch):
    project = github.Project("u/lector", "u/lector", "STATUS.md", "main", False, "https://github.com/u/lector", None,
                             parse("---\nname: Lector\nstatus: active\npriority: high\nupdated: 2026-12-01\n---\n"))

    async def load(self, force=False):
        return [project], []
    monkeypatch.setattr(github.Hub, "load", load)
    clone = tmp_path / "lector"
    (clone / ".git").mkdir(parents=True)
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, sandbox_image=""))
    ctx = app.state.ctx
    ctx.runner.repos.all = lambda: {"u/lector": clone}
    ctx.runner.repos.get = lambda key: clone if key == "u/lector" else None
    ctx.runner.agents_available = lambda: {a: "" for a in ("claude-code", "codex", "gemini", "opencode", "local")}
    ctx.catalog_fn = lambda agent: {"astra": {"label": "Astra", "efforts": ["low", "high"]}}
    ctx.runner.dispatch = lambda *a, **k: None          # what is queued stays queued
    thread = ctx.chat_history.create_thread(agent="codex", model="astra", effort="high", folder_key="u/lector",
                                            folder_label="lector", title="Avisos duplicados")
    ctx.chat_history.append_message(thread["id"], "user", "Salen dos avisos por tarea.")
    ctx.chat_history.append_message(thread["id"], "assistant", "El segundo sale al reiniciar.")
    ctx.chat_history.append_message(thread["id"], "user", "Arréglalo sin tocar Telegram.")
    with TestClient(app, follow_redirects=False) as client:
        csrf = re.search(r'name="csrf" value="([^"]+)"', client.get("/tasks/new").text)[1]
        yield client, ctx, thread["id"], csrf


def work(client, tid):
    res = client.get(f"/api/chat-threads/{tid}/work")
    assert res.status_code == 200, res.text
    return res.json()["work"]


def send(client, csrf, tid="", **form):
    data = {"csrf": csrf, "repo": "u/lector", "where": "local:codex", "title": "Un aviso por tarea", "model": "astra",
            "effort": "high", "from_thread": tid, **form}
    return client.post("/tasks", data=data)


def test_opening_the_three_forms_says_what_would_be_sent_and_starts_nothing(env):
    client, ctx, tid, _csrf = env
    for url, scope in ((f"/tasks/new?from_thread={tid}", "cw_scope_task"),
                       (f"/townhall?from_thread={tid}", "cw_scope_debate"), (f"/townhall?from_thread={tid}", "cw_scope_objective")):
        page = client.get(url).text
        assert T[scope] in page and f'name="from_thread" value="{tid}"' in page
        assert "Avisos duplicados" in page and f"thread={tid}" in page
    debate = client.get(f"/townhall?from_thread={tid}").text
    assert re.search(r'name="topic"[^>]*>Avisos duplicados', debate) and "Salen dos avisos por tarea." in debate
    assert re.search(r'name="goal"[^>]*>Avisos duplicados\s+Arréglalo sin tocar Telegram\.', debate)
    assert debate.count('value="u/lector" selected') >= 1
    # Reading, however often, left no trace anywhere.
    assert work(client, tid) == [] and ctx.store.recent(10) == []
    assert len(ctx.chat_history.get_thread(tid)["messages"]) == 3
    assert client.get("/townhall?from_thread=nope").status_code == 404
    assert client.get("/api/chat-threads/nope/work").status_code == 404
    assert 'name="from_thread"' not in client.get("/townhall").text


def test_a_task_from_the_chat_shows_there_and_its_follow_up_stays(env):
    client, ctx, tid, csrf = env
    made = send(client, csrf, tid)
    assert made.status_code == 303, made.text
    task = ctx.store.for_thread(tid)[0]
    assert made.headers["location"] == f"/tasks/{task.id}" and task.chat_thread_id == tid
    last = ctx.chat_history.get_thread(tid)["messages"][-1]
    assert (last["role"], last["meta"], last["content"]) == ("system", chat_workers.launch_meta(task.id), task.title)
    assert [(w["kind"], w["id"], w["url"]) for w in work(client, tid)] == [("task", task.id, f"/tasks/{task.id}")]
    # The task's page goes back to the place of the conversation where it started.
    assert f'thread={tid}#work-{task.id}"' in client.get(f"/tasks/{task.id}").text

    task.status, task.message, task.finished_at = "failed", "exit 1", task.created_at + 5
    ctx.store.save(task)
    assert send(client, csrf, followup=task.id, title="Otra vez").status_code == 303
    first, second = (ctx.store.get(w["id"]) for w in reversed(work(client, tid)))
    assert second.chat_thread_id == tid and second.id != task.id
    # What the first run left is still there.
    assert (first.id, first.status, first.message) == (task.id, "failed", "exit 1")


def test_automatic_rounds_stay_in_the_conversation():
    task = Task("t-1", "u/lector", "Un aviso", "", "codex", "local", 1.0, status="failed", branch="baton/t-1", chat_thread_id="abc")
    assert fix_round.fix_task(task, [], []).chat_thread_id == "abc"
    assert restart_continue.build(task, "", T, 2.0, None).chat_thread_id == "abc"
    retry = Task("t-2", "u/lector", "Un aviso", "", "codex", "local", 2.0, chat_thread_id="abc")
    task.limit_stop = {"retry": "t-2"}
    fix = Task("t-3", "u/lector", "Arregla", "", "codex", "local", 3.0, fix_of="t-2")
    again = Task("t-4", "u/lector", "Sigue", "", "codex", "local", 4.0, start_from="interrupted:t-3")
    lost = Task("t-5", "u/lector", "Sigue", "", "codex", "local", 5.0, fix_of="elsewhere")
    assert chat_work._continues([task, retry, fix, again, lost]) == {"t-2": "t-1", "t-3": "t-2", "t-4": "t-3"}


def test_a_debate_and_an_objective_come_back_to_the_chat(env):
    client, ctx, tid, csrf = env
    debate = client.post("/townhall", data={"csrf": csrf, "topic": "¿SQLite o un archivo?", "demo_mode": "1", "from_thread": tid})
    assert debate.status_code == 303, debate.text
    page = client.get(f"/townhall?from_thread={tid}").text
    space = re.search(r'<select id="or-ws".*?<option value="([^"]+)"', page, re.S)[1]
    refused = client.post("/townhall/orchestrations", data={
        "csrf": csrf, "goal": "Un aviso por tarea", "criteria": "", "workspace": space, "from_thread": tid})
    assert refused.status_code == 400
    assert f'name="from_thread" value="{tid}"' in refused.text and re.search(r'name="goal"[^>]*>Un aviso por tarea<', refused.text)
    made = client.post("/townhall/orchestrations", data={
        "csrf": csrf, "goal": "Un aviso por tarea", "criteria": "Las pruebas pasan", "workspace": space, "from_thread": tid})
    assert made.status_code == 303, made.text
    items = {w["kind"]: w for w in work(client, tid)}
    assert items["debate"]["url"] == debate.headers["location"] and items["debate"]["title"] == "¿SQLite o un archivo?"
    assert made.headers["location"].endswith(items["objective"]["url"]) and items["objective"]["title"] == "Un aviso por tarea"
    assert items["objective"]["status_label"] == T["or_st_" + items["objective"]["status"]]
    for item in items.values():
        assert f"thread={tid}" in client.get(item["url"]).text

    # Deleting the conversation forgets the links and leaves the work.
    assert client.delete(f"/api/chat-threads/{tid}", headers={"X-Baton-CSRF": csrf}).status_code == 200
    assert chat_work.linked(ctx.store.dir, tid) == {"debate": [], "objective": []}
    for item in items.values():
        res = client.get(item["url"])
        assert res.status_code == 200 and "data-chat-origin" not in res.text


def test_a_link_never_stops_the_work(env):
    client, ctx, tid, csrf = env
    # Deleted while the form was open: the task goes on without the link.
    assert send(client, csrf, "gone").status_code == 303
    assert ctx.store.recent(1)[0].chat_thread_id == ""
    assert chat_work.link(ctx.store.dir, "gone", chat_work.DEBATE, "d-1") is False
    assert chat_work.link(ctx.store.dir, tid, "worker", "d-1") is False
    # A conversation a Town Hall objective manages keeps to that objective's own work.
    with db.connect(ctx.store.dir) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(host_managed_threads)")]
        conn.execute(f"INSERT INTO host_managed_threads ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     [tid if c == "thread_id" else "obj-1" if c == "objective_id" else 1 for c in cols])
    assert send(client, csrf, tid, title="Otra").status_code == 303
    assert work(client, tid) == [] and client.get(f"/api/chat-threads/{tid}/work").json()["managed"] == "obj-1"
