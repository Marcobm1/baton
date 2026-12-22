"""GN-238: the same form sent twice makes one thing, and says so."""

from __future__ import annotations

import asyncio
import itertools
import re
import threading
import time

import httpx
import pytest
from starlette.datastructures import FormData

from baton import db
from baton.routes import once
from test_hx04_links import env, send  # noqa: F401
from test_orchestration import make_app

MARK = "a-mark-of-this-page-1"


def titles(ctx):
    return sorted(t.title for t in ctx.store.all())


def test_the_second_post_goes_to_the_first_task_and_says_so(env):  # noqa: F811
    client, ctx, _tid, csrf = env
    mark = re.search(r'name="once" value="([^"]+)"', client.get("/tasks/new").text)[1]
    assert mark != re.search(r'name="once" value="([^"]+)"', client.get("/tasks/new").text)[1] and len(mark) >= 16
    first = send(client, csrf, once=mark)
    again = send(client, csrf, once=mark)
    assert first.status_code == again.status_code == 303
    assert again.headers["location"] == first.headers["location"] + "?already=1"
    assert titles(ctx) == ["Un aviso por tarea"]
    from baton.i18n import strings
    page = client.get(again.headers["location"]).text
    assert strings("es")["once_already"] in page and strings("es")["once_already"] not in client.get(first.headers["location"]).text
    # A page left open for longer than its session has another token: it is still the same send.
    assert send(client, "", once=mark).headers["location"].endswith("already=1")


def test_what_is_not_the_same_send(env, monkeypatch):  # noqa: F811
    client, ctx, _tid, csrf = env
    count = itertools.count()
    monkeypatch.setattr("baton.routes.tasks.new_id", lambda title: f"t-{next(count)}")     # its own has only seconds
    for form in ({"once": MARK}, {"once": MARK, "title": "Otra"}, {"once": MARK, "details": "Con más"},
                 {"once": MARK + "2"}, {}, {}, {"once": "short"}, {"once": "short"}, {"once": "x" * 65}, {"once": "ñ" * 20}):
        assert "already" not in send(client, csrf, **form).headers["location"], form
    assert len(ctx.store.all()) == 10
    with db.connect(ctx.store.dir) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sent_forms").fetchone()[0] == 4


def test_a_refused_send_is_not_kept(env):  # noqa: F811
    client, ctx, _tid, csrf = env
    assert send(client, csrf, once=MARK, repo="u/none").status_code == 400
    assert send(client, "wrong", once=MARK).status_code == 403
    refused = [send(client, csrf, once=MARK, where="local:gemini", plan_first="1").headers["location"] for _ in range(2)]
    assert all(where.startswith("/tasks/new?") and "already" not in where for where in refused)
    assert ctx.store.all() == []
    assert "already" not in send(client, csrf, once=MARK).headers["location"] and len(ctx.store.all()) == 1


def test_two_at_once_make_one(env, monkeypatch):  # noqa: F811
    client, ctx, _tid, csrf = env
    submit = ctx.runner.submit_batch

    def slow(batch):
        time.sleep(0.3)
        return submit(batch)
    monkeypatch.setattr(ctx.runner, "submit_batch", slow)
    got = []
    threads = [threading.Thread(target=lambda: got.append(send(client, csrf, once=MARK).headers["location"])) for _ in range(4)]
    [t.start() for t in threads]
    [t.join(20) for t in threads]
    assert len(got) == 4 and sum("already" in where for where in got) == 3 and len(ctx.store.all()) == 1
    assert once._locks == {}


def test_an_objective_and_a_debate_too(tmp_path, monkeypatch):
    app, _lead = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    made = []
    monkeypatch.setattr(ctx.townhall, "start_session", lambda *a, **k: made.append(1) or f"debate{len(made)}")

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            page = (await client.get("/townhall")).text
            assert len(set(re.findall(r'name="once" value="([^"]+)"', page))) == 2
            for path, form in (("/townhall/orchestrations", {"goal": "Review", "criteria": "Done", "workspace": "u/demo"}),
                               ("/townhall", {"topic": "¿Uno o dos?", "demo_mode": "1"})):
                if path != "/townhall":
                    form["workspace"] = re.search(r'<select[^>]*name="workspace".*?<option value="([^"]+)"', page, re.S)[1]
                data = {"csrf": ctx.csrf_token, "once": MARK, **form}
                one, two = [await client.post(path, data=data) for _ in range(2)]
                assert one.status_code == 303, (path, one.text[:300])
                assert two.headers["location"] == one.headers["location"] + "?already=1"
    asyncio.run(go())
    assert len(made) == 1 and len(ctx.orchestration.list_objectives()) == 1


def test_the_key_and_the_address():
    a = FormData([("once", MARK), ("csrf", "1"), ("racer", "x"), ("racer", "y"), ("title", "T")])
    b = FormData([("title", "T"), ("racer", "y"), ("racer", "x"), ("csrf", "2"), ("once", MARK)])
    assert once.key_of("/tasks", a) == once.key_of("/tasks", b) != once.key_of("/townhall", a)
    assert once.key_of("/tasks", FormData([("title", "T")])) == ""
    assert once.said_already("/tasks/x?a=1&b=%26#c") == "/tasks/x?a=1&b=%26&already=1#c"


@pytest.mark.parametrize("age, still", [(once.KEEP - 60, True), (once.KEEP + 60, False)])
def test_it_is_kept_for_two_days(tmp_path, monkeypatch, age, still):
    once.keep(tmp_path, "k", "/tasks/a")
    now = time.time()
    monkeypatch.setattr(once.time, "time", lambda: now + age)
    once.keep(tmp_path, "other", "/tasks/b")
    assert bool(once.kept(tmp_path, "k")) is still
