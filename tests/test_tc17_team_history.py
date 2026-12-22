"""TC-17: the debates and the objectives, searched together, and the tasks that came out of a debate."""

from __future__ import annotations

import html
import re
import sqlite3
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from townhall import SessionRecord
from townhall.models import Conclusion, Participant, TurnResult

from baton import db, team_history
from baton.chat_history import around, text_pattern
from baton.team_history import Filters
from test_hx04_links import env, send  # noqa: F401
from test_orchestration import REPO, create, make_app
from test_townhall import _make_app

DAY = 86400
NOW = datetime(2026, 12, 20, 12).timestamp()
SEATS = {"claude-code": "opus", "codex": "gpt-6.2-sol", "gemini": "gemini-4", "opencode": "deepseek-v4"}


def seat(agent):
    return Participant(agent, agent, agent, SEATS[agent])


def save(store, sid, topic, *, agents=("claude-code", "codex"), status="completed", workspace="", days=0, end="", said=""):
    raw = [("vote_guest", '{"primary": "x", "reason": "por hondo"}'), ("synthesis", '{"summary": "a", "conclusion": "b"}')]
    turns = [TurnResult(agents[0], agents[0], "m", phase, 1, text, 1.0, "", created_at=NOW)
             for phase, text in [*raw, *([("independent", said)] if said else [])]]
    store.save(SessionRecord(id=sid, topic=topic, mode="council", status=status, workspace=workspace, language="es",
                             participants=[seat(a) for a in agents], started_at=NOW - days * DAY, finished_at=NOW, turns=turns,
                             conclusion=Conclusion("a", "A", end, end, [], [], ["Medir los índices"]) if end else None))


def f(**q):
    return Filters.read({k: str(v) for k, v in q.items()})


@pytest.fixture
def app(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    store = app.state.ctx.townhall.store
    save(store, "notes", "¿Dónde van las notas?", workspace=str(tmp_path / "demo-repo"), end="Aparte, con el **párrafo** como ancla.")
    save(store, "offline", "Leer sin conexión", agents=("gemini", "opencode"), status="failed", days=3, said="Falta la sincronización.")
    save(store, "gone", "Una carpeta que ya no está", agents=("codex",), status="cancelled", workspace=r"C:\old\Lector", days=9)
    save(store, "live", "Sigue en marcha", status="running", days=1)
    return app


def ids(app, **q):
    ctx = app.state.ctx
    names = {str(ctx.runner.repos.all()["u/demo"]): "u/demo"}
    return [i["id"] for i in team_history.debates(ctx.townhall.store.db_path, f(**q), 50, names)]


def test_everything_newest_first(app):
    assert ids(app) == ["notes", "live", "offline", "gone"]


@pytest.mark.parametrize("q, found", [
    ({"q": "donde van"}, ["notes"]),                    # the question, without its accents
    ({"q": "parrafo como"}, ["notes"]),                 # the result, across its bold marks
    ({"q": "medir los indices"}, ["notes"]),            # a next step
    ({"q": "SINCRONIZACION"}, ["offline"]),             # what one of them said
    ({"q": "nada de esto"}, []),
    ({"q": "conclusion"}, []), ({"q": "reason"}, []),       # a key of what a vote or a synthesis is stored as
    ({"q": "va"}, ["notes", "live", "offline", "gone"]),    # two letters are not a search
    ({"agent": "gemini"}, ["offline"]),
    ({"agent": "codex"}, ["notes", "live", "gone"]),
    ({"project": "u/demo"}, ["notes"]),
    ({"project": "Lector"}, ["gone"]),                  # a folder Huo no longer has, by its own name
    ({"result": "done"}, ["notes"]),
    ({"result": "cut"}, ["offline", "gone"]),
    ({"result": "open"}, ["live"]),
    ({"since": "2026-12-17", "until": "2026-12-17"}, ["offline"]),      # both days are whole
    ({"since": "2026-12-18"}, ["notes", "live"]),
    ({"agent": "codex", "result": "cut", "q": "carpeta"}, ["gone"]),
])
def test_each_filter_and_together(app, q, found):
    assert ids(app, **q) == found


@pytest.mark.parametrize("q", [
    {"kind": "x"}, {"agent": "gpt"}, {"result": "won"}, {"since": "2026-13-40"}, {"until": "ayer"}, {"since": "0001-01-01"}, {"until": "3026-12-20"},
    {"page": "0"}, {"page": "-3"}, {"page": "²"}, {"page": "99999999"},
])
def test_a_value_it_does_not_know_is_no_filter(q):
    assert f(**q) == Filters()


def test_the_address_keeps_the_search_and_the_page():
    wanted = f(q="a & b", agent="codex", since="2026-12-01", page=2)
    assert wanted.address(3) == "?q=a+%26+b&agent=codex&since=2026-12-01&page=3"
    assert wanted.address(1) == "?q=a+%26+b&agent=codex&since=2026-12-01"
    assert not Filters(page=4).any and wanted.any


def test_a_row_it_cannot_read_does_not_break_the_list(app):
    path = app.state.ctx.townhall.store.db_path
    conn = sqlite3.connect(path)
    conn.execute("UPDATE sessions SET participants_json='{oops', action_items_json='7' WHERE id='notes'")
    conn.commit()
    conn.close()
    assert ids(app)[0] == "notes" and ids(app, q="ancla") == ["notes"] and ids(app, agent="codex") == ["live", "gone"]


class Objectives:
    """What `team_history` asks of the orchestration."""

    def __init__(self, count=0):
        self.rows = [{"id": f"ob{n}", "goal": f"Objective {n}\nCheck the borders", "state": "active" if n % 2 else "completed",
                      "workspace": "u/demo", "created_at": NOW - n * DAY - 60, "lead": "codex" if n % 3 else ""}
                     for n in range(count)]
        self.reads = 0

    def list_objectives(self, limit, offset=0):
        self.reads += 1
        # One the store could not read: a page comes short and is not the last.
        return [r for r in self.rows[offset:offset + limit] if r["id"] != "ob3"]

    def labels(self):
        return ["u/demo", "folder"]


def test_objectives_with_the_same_filters():
    orch = Objectives(120)
    def found(room=500, **q):
        return [i["id"] for i in team_history.objectives(orch, f(**q), room)]
    assert len(found()) == 119 and found(room=3) == ["ob0", "ob1", "ob2"]
    assert found(q="objective 7") == ["ob7", *[f"ob{n}" for n in range(70, 80)]]
    assert len(found(q="borders")) == 119 and found(project="other") == []
    assert found(result="open", since="2026-12-15") == ["ob1", "ob5"] and found(agent="gemini") == []
    assert found(until="2026-12-16", room=2, agent="codex") == ["ob4", "ob5"]
    orch.reads = 0
    team_history.objectives(Objectives(0), f(), 5)
    orch.rows = Objectives(2000).rows
    assert found(q="nothing like it") == [] and orch.reads == team_history.MAX_SCAN // 50      # it stops


def test_the_page_joins_both_and_pages(app, monkeypatch):
    ctx = app.state.ctx
    ctx.orchestration = Objectives(30)
    with TestClient(app) as client:
        first = client.get("/townhall/history").text
        assert first.count('<li class="th-item"') == team_history.PAGE
        assert 'role="img" title="Claude Code" aria-label="Claude Code"' in first        # not only a logo
        assert first.index("/townhall/notes") < first.index("/townhall/orchestrations/ob0") < first.index("/townhall/live")
        assert "?page=2" in first and "→" in first
        second = client.get("/townhall/history?page=2").text
        assert second.count('<li class="th-item"') == 33 - team_history.PAGE and "?page=3" not in second
        only = client.get("/townhall/history?kind=objective&q=borders").text
        assert "/townhall/notes" not in only and "kind=objective" in only and "Check the borders" in only
        empty = client.get("/townhall/history?q=nada+de+esto").text
        assert 'data-empty-state="team-history"' in empty and 'value="nada de esto"' in empty
        assert client.get("/townhall/history?page=400").status_code == 200


def test_what_he_wrote_is_shown_as_text(app):
    save(app.state.ctx.townhall.store, "x", "<img src=x onerror=alert(1)>", end="el <b>final</b> buscado")
    with TestClient(app) as client:
        page = client.get('/townhall/history?q=buscado').text
        assert "<img src=x" not in page and "&lt;img src=x" in page and "<b>final" not in page
        assert '"><script>' not in client.get('/townhall/history?q="><script>').text


def test_without_scripts_or_orchestration_the_page_still_works(app):
    app.state.ctx.orchestration = None
    with TestClient(app) as client:
        page = client.get("/townhall/history").text
        assert 'name="kind"' not in page and 'method="get"' in page and page.count('<li class="th-item"') == 4
        assert 'href="/townhall/history"' in client.get("/townhall").text


def test_the_form_sends_the_debate(env):  # noqa: F811
    client, ctx, _tid, csrf = env
    save(ctx.townhall.store, "notes", "¿Dónde van las notas?", end="Aparte.")
    for debate, title in (("notes", "Notas aparte"), ("no-such-debate", "Otra"), ("", "Suelta")):
        assert send(client, csrf, title=title, from_townhall=debate).status_code == 303
    made = {t.title: team_history.debate_of(ctx.store.dir, t.id) for t in ctx.store.all()}
    assert made == {"Notas aparte": "notes", "Otra": "", "Suelta": ""}


def test_a_long_debate_keeps_its_end_in_the_task(env):  # noqa: F811
    client, ctx, _tid, csrf = env
    save(ctx.townhall.store, "long", "Un tema largo", end="Una razón. " * 700)
    form = html.unescape(client.get("/tasks/new?from_townhall=long").text)
    details = re.search(r'<textarea name="details"[^>]*>(.*?)</textarea>', form, re.S)[1]
    assert len(details) > 7000 and "Medir los índices" in details[-600:]
    assert send(client, csrf, title="Larga", details=details, from_townhall="long").status_code == 303
    (task,) = ctx.store.all()
    assert task.details == details.strip().replace("\r\n", "\n")
    assert send(client, csrf, title="Otra", details="x" * 9000).status_code == 303
    assert max(len(t.details) for t in ctx.store.all() if t.title == "Otra") == 5000


def test_a_task_remembers_its_debate(app):
    ctx = app.state.ctx
    with TestClient(app) as client:
        form = client.get("/tasks/new?from_townhall=notes&repo=u/demo").text
        assert 'name="from_townhall" value="notes"' in form and "/townhall/notes" in form
        one = _task(ctx, "t1", "Guardar las notas aparte")
        team_history.link(ctx.store.dir, "notes", [one.id, "deleted-since"])
        history = client.get("/townhall/history?q=notas").text
        assert "/tasks/t1" in history and "deleted-since" not in history
        assert "data-came-out" in client.get("/townhall/notes").text and "data-came-out" not in client.get("/townhall/live").text
        assert 'data-debate-origin href="/townhall/notes"' in client.get("/tasks/t1").text
        with sqlite3.connect(ctx.townhall.store.db_path) as conn:
            conn.execute("DELETE FROM sessions WHERE id='notes'")
        conn.close()
        assert "data-debate-origin" not in client.get("/tasks/t1").text        # the debate went first


def _task(ctx, tid, title):
    from baton.task_store import Task
    task = Task(id=tid, repo="u/demo", title=title, details="", agent="codex", where="local", created_at=time.time(), status="done")
    ctx.store.save(task)
    return task


def test_a_real_objective_is_in_the_list(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    with TestClient(app, follow_redirects=False) as client:
        create(client, ctx, goal="Revisar la aplicación")
        page = client.get("/townhall/history?kind=objective&q=aplicacion").text
        assert page.count('<li class="th-item"') == 1 and "/townhall/orchestrations/" in page
        assert f'<option value="{REPO}"' in page
        assert client.get("/townhall/history?kind=objective&result=done").text.count('<li class="th-item"') == 0


def test_a_second_link_does_not_move_a_task(tmp_path):
    team_history.link(tmp_path, "a", ["t"])
    team_history.link(tmp_path, "b", ["t"])
    assert team_history.debate_of(tmp_path, "t") == "a" and team_history.debate_of(tmp_path, "other") == ""
    with db.connect(tmp_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM debate_tasks").fetchone()[0] == 1


def test_the_words_around_keep_their_spaces():
    for text, query, shown in (("# Title\n> the **sync** only moves `notes` here | there", "moves", "Title the sync only moves notes here there"),
                               ("Abre Ajustes > Equipos y mira", "ajustes", "Abre Ajustes Equipos y mira"),
                               ("la tarea #12 está hecha", "tarea", "la tarea 12 está hecha"),
                               ("ver #12 tarea", "tarea", "ver 12 tarea"), ("**Uno** y `dos`", "uno", "Uno y dos")):
        hit = text_pattern(query).search(text)
        assert around(text, hit.start(), hit.end())["text"] == shown
