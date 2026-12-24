"""HX-127: one inbox for what waits for him, what finished and what his helpers found (baton/inbox.py, baton/marks.py)."""

from __future__ import annotations

import time
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from baton import aide_looks, aides, db, inbox, marks, web
from baton.aide_looks import Proposal
from baton.config import Settings
from baton.i18n import strings
from baton.task_store import Task
from baton.townhall_bridge import LiveTownHallStore
from test_agents_chat import create, env, finished, pending_permission, say  # noqa: F401
from test_tc13_debate_browser import PEOPLE, SessionRecord

ES = strings("es")
HOUR = 3600


def began(data, ago: float) -> None:
    """He has had the inbox since then: what is older is not new."""
    with db.connect(data) as conn:
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (marks.SINCE, str(time.time() - ago)))


def talk(ctx, title: str, ago: float, *, agent: str = "claude-code", answer: str = "Hecho.", aide: str = "", **place) -> str:
    history = ctx.chat_history
    tid = history.create_thread(agent=agent, folder_key="scratch", folder_label="web", title=title, **({"aide_id": aide} if aide else {}))["id"]
    history.append_message(tid, "user", "Hazlo")
    if answer:
        history.append_message(tid, "assistant", answer)
    at = time.time() - ago
    with db.connect(ctx.settings.data_dir) as conn:
        conn.execute("UPDATE chat_messages SET created_at = ? WHERE thread_id = ?", (at, tid))
        conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (at, tid))
    if place:
        history.set_place(tid, **place)
    return tid


def task(tid: str, title: str, status: str, ago: float, **more) -> Task:
    at = time.time() - ago
    return Task(**{"id": tid, "repo": "marco/web", "title": title, "details": "x", "agent": "codex", "where": "local", "status": status, "created_at": at - 600, "started_at": at - 500, "finished_at": at} | more)


def fill(ctx) -> dict[str, str]:
    """One of each kind, and some that do not belong."""
    data = ctx.settings.data_dir
    began(data, 5 * 86400)
    aide = aides.save(data, {"name": "Vigía", "icon": "fox", "job": "Mira las pull requests", "agent": "claude-code", "folder_key": "scratch"})
    aide_looks.take(data, aide, [Proposal("Arreglar las dos comprobaciones que fallan", "Llevan en rojo desde esta mañana y nadie las ha mirado.", "Mira por qué fallan y arréglalo.")])
    ids = {"aide": aide, "answer": talk(ctx, "Arreglar el formulario de acceso", 20 * 60, answer="El formulario ya guarda la sesión. He añadido una prueba que lo comprueba y pasan todas."),
           "old": talk(ctx, "Nota de lanzamiento", 9 * 86400, agent="gemini"), "yesterday": talk(ctx, "Protocolo de medición del ruido", 26 * HOUR, agent="codex", answer="Listo: tres pasos y una tabla.")}
    ids["failed"] = talk(ctx, "Migrar la base de datos", 2 * HOUR, agent="codex", answer="")
    ctx.chat_history.set_failed(ids["failed"], True)
    with db.connect(data) as conn:
        conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (time.time() - 2 * HOUR, ids["failed"]))
    talk(ctx, "La que está terminada", 60, done=True)
    talk(ctx, "La que está archivada", 60, archived=True)
    talk(ctx, "La que está pospuesta", 60, snoozed_until=time.time() + HOUR)
    ctx.store.save_many([
        task("t-pull", "Añadir la página de acceso", "done", 3 * HOUR, pr_url="https://github.com/marco/web/pull/7", message="Done: review the pull request."),
        task("t-done", "Actualizar las dependencias", "done", 40 * 60, merged=True, pr_url="https://github.com/marco/web/pull/6", summary="Summary: Siete dependencias al día.\nChecks:\n- pytest"),
        task("t-late", "Importar hojas muy grandes", "failed", 5 * HOUR, message="The agent took longer than 60 minutes and was stopped."),
        task("t-run", "La que trabaja", "running", 0, finished_at=None), task("t-old", "La de hace un mes", "done", 30 * 86400, merged=True)])
    LiveTownHallStore(data / "townhall.sqlite3", lambda _s: None).save(SessionRecord(
        id="hall1", topic="¿Un índice o dos para buscar?", mode="council", status="completed", workspace="", language="es", participants=PEOPLE,
        started_at=time.time() - 30 * HOUR, finished_at=time.time() - 29 * HOUR, turns=[]))
    return ids


@pytest.fixture
def huo(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, chat_scratch=str(tmp_path / "s")))
    with TestClient(app) as client:
        yield app.state.ctx, client


def rows(client, show: str = "") -> dict[str, bool]:
    """The keys on the page, in order, and whether each one is new."""
    page = client.get("/inbox" + (f"?show={show}" if show else "")).text
    return {part.split('data-ib-key="')[1].split('"')[0]: "is-new" in part.split('"')[0] for part in page.split('<li class="ib-row ')[1:]}


def say_seen(ctx, client, *keys: str, action: str = "seen") -> None:
    sent = client.post("/api/workspace/marks", json=[{"key": k, "action": action} for k in keys], headers={"X-CSRF-Token": ctx.csrf_token})
    assert sent.status_code == 200


def test_it_gathers_what_waits_what_ended_and_what_was_found(huo):
    ctx, client = huo
    ids = fill(ctx)
    proposal = f"look:{aide_looks.waiting(ctx.settings.data_dir)[0]['id']}"
    now = ["t-pull:pr", proposal, f"chat:{ids['answer']}", "t-done:done", f"chat:{ids['failed']}", "t-late:failed", f"chat:{ids['yesterday']}", "hall:hall1"]
    assert rows(client) == dict.fromkeys(now, True)
    # Older than his inbox: there, and not new. What works, what he put away and what is older than two weeks is not.
    assert rows(client, "all") == dict.fromkeys(now, True) | {f"chat:{ids['old']}": False}
    page = client.get("/inbox").text
    for said in (ES["ib_waits"], ES["ib_pull"], ES["fail_timeout"], "Siete dependencias al día.", "El formulario ya guarda la sesión.", "/static/faces/fox.webp", f'href="/helpers?id={ids["aide"]}"', 'href="/tasks/t-pull"', 'data-mark="Cx"'):
        assert said in page, said
    assert "La que" not in page.split('id="inbox-live"')[1]


def test_what_he_read_is_not_new_on_any_device_and_what_waits_stays(huo):
    ctx, client = huo
    ids = fill(ctx)
    before = client.get("/api/needs").json()["inbox"]
    assert before == len(rows(client)) == 8
    say_seen(ctx, client, "t-pull:pr", "t-done:done", f"chat:{ids['answer']}")
    assert client.get("/api/needs").json()["inbox"] == 5
    found = rows(client)
    assert found["t-pull:pr"] is False and "t-done:done" not in found and f"chat:{ids['answer']}" not in found
    assert rows(client, "all")["t-done:done"] is False
    # The list of conversations says the same, whoever asks for it.
    listed = {x["id"]: x for x in client.get("/api/chat-threads").json()["threads"]}
    assert listed[ids["answer"]]["seen"] >= listed[ids["answer"]]["answered_at"] and listed[ids["yesterday"]]["seen"] < listed[ids["yesterday"]]["answered_at"]
    # Back to not read, by hand.
    say_seen(ctx, client, "t-done:done", f"chat:{ids['answer']}", action="unseen")
    assert rows(client)["t-done:done"] and rows(client)[f"chat:{ids['answer']}"]
    # And one that he read and answered again since is new.
    say_seen(ctx, client, f"chat:{ids['yesterday']}")
    assert f"chat:{ids['yesterday']}" not in rows(client)
    ctx.chat_history.append_message(ids["yesterday"], "assistant", "Una cosa más.")
    with db.connect(ctx.settings.data_dir) as conn:
        conn.execute("UPDATE chat_messages SET created_at = ? WHERE thread_id = ? AND content = 'Una cosa más.'", (time.time() + 1, ids["yesterday"]))
    assert rows(client)[f"chat:{ids['yesterday']}"] is True


def test_a_mark_needs_the_token(huo):
    _, client = huo
    assert client.post("/api/workspace/marks", json=[{"key": "chat:x", "action": "seen"}]).status_code == 403


def test_what_he_put_off_is_not_counted_until_it_is_back(huo):
    ctx, client = huo
    fill(ctx)
    marks.save(ctx.settings.data_dir, [("t-pull:pr", "hour", int((time.time() + HOUR) * 1000)), ("t-late:failed", "tomorrow", int((time.time() + 9 * HOUR) * 1000))])
    assert client.get("/api/needs").json()["inbox"] == 6
    marks.save(ctx.settings.data_dir, [("t-pull:pr", "wake", 0)])
    assert client.get("/api/needs").json()["inbox"] == 7
    seen = marks.seen(ctx.settings.data_dir, time.time() + 10 * HOUR)
    assert not seen.away("t-late:failed")


def test_every_page_says_with_a_dot_that_something_is_new(huo):
    ctx, client = huo
    dot = 'data-inbox-dot data-fmt="{}" data-label="{}"'.format(ES["ib_count"], ES["ib_title"])
    quiet = client.get("/tasks").text
    assert quiet.count(dot + " hidden>") == 2 == quiet.count(dot)          # the rail and the phone's bar
    fill(ctx)
    for path in ("/tasks", "/chat?agent=codex", "/inbox"):
        page = client.get(path).text
        assert dot in page and dot + " hidden>" not in page and ES["ib_count"] % 8 in page, path


def test_it_is_counted_again_only_when_something_changed(huo, monkeypatch):
    ctx, client = huo
    fill(ctx)
    from baton.routes import inbox as route
    times, real = [], route.gather
    monkeypatch.setattr(route, "gather", lambda *a: times.append(1) or real(*a))
    assert [route.fresh(ctx) for _ in range(4)] == [8] * 4 and len(times) == 1
    say_seen(ctx, client, "t-done:done")
    assert [route.fresh(ctx) for _ in range(4)] == [7] * 4 and len(times) == 2
    talk(ctx, "Otra", 1)
    assert route.fresh(ctx) == 8 and len(times) == 3
    # What has no sign of its own is looked at after a while.
    monkeypatch.setattr(route, "AGE", 0.0)
    assert route.fresh(ctx) == 8 and len(times) == 4


def test_a_page_is_drawn_without_its_dot_when_the_inbox_cannot_be_read(huo, monkeypatch, caplog):
    _, client = huo
    from baton.routes import inbox as route

    def broken(*_a):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(route, "gather", broken)
    assert client.get("/tasks").status_code == 200 and client.get("/api/needs").json()["inbox"] == 0
    assert "Inbox: could not count what is new (RuntimeError)" in caplog.text and "secret detail" not in caplog.text


def test_opening_a_task_that_ended_is_reading_it(huo):
    ctx, client = huo
    fill(ctx)
    assert 'data-needs-seen="t-late:failed"' in client.get("/tasks/t-late").text
    assert 'data-needs-seen="t-pull:pr"' in client.get("/tasks/t-pull").text
    assert "data-needs-seen" not in client.get("/tasks/t-old").text
    say_seen(ctx, client, "t-late:failed")
    assert "data-needs-seen" not in client.get("/tasks/t-late").text


def test_it_begins_with_the_last_day_and_an_old_mark_is_forgotten(tmp_path):
    now = time.time()
    first = marks.seen(tmp_path, now)
    assert not first.new("chat:a", now - 25 * HOUR) and first.new("chat:a", now - 23 * HOUR)
    marks.save(tmp_path, [("chat:a", "unseen", 0), ("chat:b", "seen", 0)], now)
    later = marks.seen(tmp_path, now + 60)
    assert later.first == pytest.approx(now - marks.BEFORE, abs=0.01) and later.new("chat:a", 1.0) and not later.new("chat:b", now - 1)
    marks.save(tmp_path, [("chat:c", "seen", 0)], now + marks.KEEP + 5)
    assert set(marks.every(tmp_path, now + marks.KEEP + 5)) == {"chat:c"}
    # A month away is not a month of news.
    assert marks.seen(tmp_path, now + 3 * marks.KEEP).first == pytest.approx(now + 2 * marks.KEEP, abs=0.01)


def test_a_page_keeps_only_the_marks_it_works_with(huo):
    ctx, client = huo
    marks.save(ctx.settings.data_dir, [("chat:a", "seen", 0), ("t:pr", "seen", 0), ("chat:b", "change", 0)])
    assert set(client.get("/api/workspace/marks").json()) == {"t:pr", "chat:b"}


def test_a_permission_is_answered_there_only_when_all_of_it_is_on_the_row(env):  # noqa: F811
    client = env["client"]
    chat = say(env, create(env).json()["id"], "write a.txt listed")
    perm = pending_permission(chat)
    from baton import chat_approvals
    [asked] = chat_approvals.pending(env["chats"].open_chats())
    assert perm.get("diffs") and asked["whole"] is False               # it changes a file: that is read in the conversation
    page = client.get("/inbox").text
    assert ES["needs_ask_approval"] in page and "data-ib-answer" not in page and f'href="/approvals/{chat.id}/{quote(perm["id"])}?' in page.replace("&amp;", "&")
    for change, whole in (({"diffs": [], "command": "npm test"}, True), ({"diffs": [], "command": "x" * 4000}, False), ({"diffs": [], "command": "", "input": ""}, False), ({"diffs": [], "command": "npm test", "can_allow": False}, False)):
        event = next(e for e in chat.events if e.get("id") == perm["id"])
        old = dict(event)
        event.update(change)
        assert chat_approvals.pending(env["chats"].open_chats())[0]["whole"] is whole, change
        if whole:
            page = client.get("/inbox").text
            assert "npm test" in page and page.count(f'data-chat="{chat.id}" data-id="{perm["id"]}"') == 2
        event.clear()
        event.update(old)
    assert client.post(f"/api/agents/{chat.id}/permission", json={"id": perm["id"], "allow": False}, headers=env["headers"]).status_code == 200
    finished(chat)
    assert "data-ib-key" not in client.get("/inbox").text or ES["needs_ask_approval"] not in client.get("/inbox").text


def test_its_order_and_its_days():
    def one(key, state, at, **more):
        return inbox.Item(key=key, state=state, word="", title=key, href="", at=at, **more)

    noon = time.mktime((2026, 12, 24, 12, 0, 0, 0, 0, -1))
    found = inbox.in_order([one("early", "done", noon - 3 * 86400), one("today", "failed", noon - 60), one("waits", "asks", noon - 5 * 86400), one("runs-out", "asks", noon - 6 * 86400, urgent=True), one("night", "idea", noon - 13 * HOUR)])
    assert [x.key for x in found] == ["runs-out", "waits", "today", "night", "early"]
    assert [(name, [x.key for x in kept]) for name, kept in inbox.by_day(found, noon)] == [("waits", ["runs-out", "waits"]), ("today", ["today"]), ("yesterday", ["night"]), ("earlier", ["early"])]
    many = [one(f"d{i}", "done", noon - i) for i in range(200)] + [one(f"a{i}", "asks", noon) for i in range(3)]
    assert len(inbox.in_order(many)) == inbox.MOST + 3
