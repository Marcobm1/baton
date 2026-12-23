"""HX-91: the list in his hands: done, groups, order, only some projects, another project for one, what weighs on the computer."""

from __future__ import annotations

import asyncio
import json
import os
import time

import pytest

from baton import chat_handover, chat_list, db, diagnostics, own_settings, snooze, strain
from baton.chat_history import ChatHistory
from baton.pulls import Pulls
from baton.routes.chat_list import Ended
from test_agents_phase2 import _wait
from test_hx21_git_actions import his  # noqa: F401
from test_hx25_composer_menu import _start, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make
from test_hx68_projects import place, repo_of  # noqa: F401

LIST = "/api/chat-threads"


def titles(history, **how):
    return [t["title"] for t in history.list_threads(**how)]


def made_in(data, thread, branch):
    """A turn of it that left work in a branch."""
    with db.connect(data) as conn:
        conn.execute("INSERT INTO chat_turns (thread_id, started_at, made) VALUES (?, ?, ?)", (thread, time.time(), branch))


# ------------------------------------------------------------------ done

def test_done_leaves_the_list_and_comes_back_when_he_writes(tmp_path):
    history = ChatHistory(tmp_path)
    one, two = make(history, "Una"), make(history, "Dos")
    history.set_place(two, pinned=True)
    assert history.set_place(one, done=True, by="pull") and history.set_place(two, done=True)
    assert titles(history, done=False) == [] and titles(history, done=True) == ["Dos", "Una"]          # the last one first
    first, last = history.list_threads(done=True)
    assert (first["pinned"], first["done_by"], last["done_by"]) == (False, "", "pull")
    assert titles(history, query="una", done=False) == ["Una"]                                         # a search finds it
    assert history.count_threads() == {"kept": 0, "archived": 0, "done": 2}
    history.append_message(one, "assistant", "one more thing")
    assert titles(history, done=False) == []
    history.append_message(one, "user", "go on")
    assert titles(history, done=False) == ["Una"]
    history.set_place(two, archived=True)
    assert history.count_threads() == {"kept": 1, "archived": 1, "done": 0}


def test_the_routes_of_done(huo):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    one, _two = make(ctx.chat_history, "Una"), make(ctx.chat_history, "Dos")
    change = lambda tid, **body: client.patch(f"{LIST}/{tid}", headers=headers, json=body)  # noqa: E731
    assert client.patch(f"{LIST}/{one}", json={"done": True}).status_code == 403 and change(one, done="yes").status_code == 400
    assert change(one, done=True).json() == {"ok": True, "done": True} and change(one, stays=True).status_code == 200
    got = client.get(LIST).json()
    assert [t["title"] for t in got["threads"]] == ["Dos"] and (got["done"], got["done_n"], got["total"]) == ([], 1, 1)
    assert [t["title"] for t in client.get(LIST + "?done=20").json()["done"]] == ["Una"]
    assert [t["title"] for t in client.get(LIST + "?q=una").json()["threads"]] == ["Una"]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    ctx.chat_history.append_message(chat._thread_id, "user", "x")
    chat.busy = True
    refused = change(chat._thread_id, done=True)
    assert refused.status_code == 409 and "still working" in refused.json()["detail"]
    # One that works again by itself (an agent wrote in it, say) is in the list whatever he said.
    ctx.chat_history.set_place(chat._thread_id, done=True)
    got = client.get(LIST).json()
    assert got["done_n"] == 1 and [t["state"] for t in got["threads"] if t["id"] == chat._thread_id] == ["running"]
    chat.busy = False


def test_until_he_brings_it_back(huo):  # noqa: F811
    app, client, headers = huo
    one = make(app.state.ctx.chat_history, "Una")
    assert client.patch(f"{LIST}/{one}", headers=headers, json={"snoozed_until": snooze.FOREVER}).status_code == 200
    assert [t["title"] for t in client.get(LIST).json()["snoozed"]] == ["Una"]
    assert client.patch(f"{LIST}/{one}", headers=headers, json={"snoozed_until": snooze.FOREVER + 1}).status_code == 400


# ------------------------------------------------------------------ done, because its pull request ended

def test_it_is_done_once_for_each_pull_request_and_never_against_him(tmp_path):
    history = ChatHistory(tmp_path)
    now = time.time()
    ids = {name: make(history, name) for name in ("suya", "fijada", "nunca", "pospuesta", "sin rama")}
    for name in ("suya", "fijada", "nunca", "pospuesta"):
        made_in(tmp_path, ids[name], "claude/one")
    history.set_place(ids["fijada"], pinned=True)
    history.set_place(ids["nunca"], stays=True)
    history.set_place(ids["pospuesta"], snoozed_until=now + 600)
    waits = chat_list.waiting(tmp_path, now + 1)
    assert {(w["id"], w["branch"]) for w in waits} == {(ids[name], "claude/one") for name in ("suya", "fijada", "nunca", "pospuesta")}      # HX-95: their rows say it
    at = lambda moment: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(moment))  # noqa: E731
    said = waits[0]["said"]
    old, new = {"number": 3, "ended": at(now - 3600)}, {"number": 4, "ended": at(now + 60)}
    assert chat_list.ended(tmp_path, ids["suya"], "u/r", old, said) is False                # he has written since: it stays
    assert titles(history, done=True) == []
    assert chat_list.ended(tmp_path, ids["suya"], "u/r", new, said) is True
    history.append_message(ids["suya"], "user", "one more")                                  # and he goes on in it
    assert chat_list.ended(tmp_path, ids["suya"], "u/r", new, said) is False and "suya" in titles(history, done=False)
    for name in ("fijada", "nunca", "pospuesta"):
        assert chat_list.ended(tmp_path, ids[name], "u/r", new, 0.0) is False
    pulls = [{"number": 1, "state": "merged", "ended": at(now - 9)}, {"number": 2, "state": "closed", "ended": at(now)}]
    assert chat_list.which_ended(pulls)["number"] == 2 and chat_list.which_ended([]) is None
    assert chat_list.which_ended([*pulls, {"number": 5, "state": "open", "ended": ""}]) is None


def test_the_look_asks_little_and_only_for_branches_of_his_repositories(huo, monkeypatch):  # noqa: F811
    app, _client, _headers = huo
    ctx, asked = app.state.ctx, []
    history, data, now = ctx.chat_history, ctx.settings.data_dir, time.time()
    own_settings.put(data, "chat_done_pull", "off")                     # the look of the app itself, each minute: it would ask too
    rows = {name: make(history, name, folder=folder) for name, folder in (("a", "u/r"), ("copia", "u/r@0123abcd"), ("tronco", "u/r"), ("suelta", "_local/x"), ("trabaja", "u/otro"))}
    for name, branch in (("a", "one"), ("copia", "one"), ("tronco", "main"), ("suelta", "one"), ("trabaja", "two")):
        made_in(data, rows[name], branch)

    async def of_branch(repo, branch):
        asked.append((repo, branch))
        return [{"number": 7, "state": "merged", "ended": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 60))}]
    monkeypatch.setattr(ctx, "pulls", type("P", (), {"of_branch": staticmethod(of_branch)}))
    monkeypatch.setattr("baton.routes.chat_list._live_state", lambda _ctx, tid: "running" if tid == rows["trabaja"] else "")
    ended = Ended(ctx)
    asyncio.run(ended.look(ended.branches(now + 1)))
    assert sorted(asked) == [("u/otro", "two"), ("u/r", "one")] and sorted(titles(history, done=True)) == ["a", "copia"]
    # Off, it asks nothing; and the ones asked longest ago go first when there are too many.
    asked.clear()
    ended.tick()
    assert asked == []
    monkeypatch.setattr(chat_list, "MOST_BRANCHES", 1)
    make_new = make(history, "nueva", folder="u/nuevo")
    made_in(data, make_new, "three")
    assert list(ended.branches(now + 1)) == [("u/nuevo", "three")]
    # What is left of GitHub's hour is his.
    monkeypatch.setattr(ctx.hub.rate, "paused_until", lambda **_how: now + 99)
    asyncio.run(ended.look(ended.branches(now + 1)))
    assert asked == []


def test_the_pull_requests_of_a_branch():
    pulls, seen = Pulls.__new__(Pulls), {}

    async def ask(_query, **words):
        seen.update(words)
        one = {"number": 1, "state": "MERGED", "isCrossRepository": False, "mergedAt": "2026-12-22T10:00:00Z", "closedAt": "2026-12-22T10:00:00Z"}
        return {"repository": {"pullRequests": {"nodes": [one, {**one, "number": 2, "isCrossRepository": True}, {**one, "number": 3, "state": "OPEN", "mergedAt": None, "closedAt": None}]}}}
    pulls.ask = ask
    assert asyncio.run(pulls.of_branch("u/r", "one")) == [{"number": 1, "state": "merged", "draft": False, "ended": "2026-12-22T10:00:00Z"}, {"number": 3, "state": "open", "draft": False, "ended": ""}]
    assert seen == {"owner": "u", "name": "r", "head": "one"}


# ------------------------------------------------------------------ groups and order

def test_groups_live_while_somebody_is_in_them(huo):  # noqa: F811
    app, client, headers = huo
    history = app.state.ctx.chat_history
    a, b, c = make(history, "A", folder="u/uno", days=9), make(history, "B", folder="u/dos"), make(history, "C")
    send = lambda **body: client.post("/api/chat-groups", headers=headers, json=body)  # noqa: E731
    assert client.post("/api/chat-groups", json={"do": "undo", "group": "x"}).status_code == 403
    for bad, status in (({"do": "what"}, 400), ({"do": "make", "name": " ", "threads": [a]}, 400), ({"do": "make", "name": "x", "threads": []}, 400), ({"do": "make", "name": "x", "icon": "nope", "threads": [a]}, 400),
                        ({"do": "make", "name": "x", "threads": ["nope"]}, 404), ({"do": "add", "group": "nope", "threads": [a]}, 404), ({"do": "change", "group": "nope", "name": "x"}, 404)):
        assert send(**bad).status_code == status, bad
    assert client.get(LIST).json()["groups"] == []
    first = send(do="make", name=" La  entrega ", icon="rocket", threads=[a, b]).json()
    assert [(g["name"], g["icon"], g["open"]) for g in first["groups"]] == [("La entrega", "rocket", 2)]
    assert send(do="make", name="la entrega", threads=[c]).json()["group"] == first["group"]              # the one there is
    second = send(do="make", name="Otra", threads=[c]).json()
    assert send(do="change", group=second["group"], name="LA ENTREGA").status_code == 409
    # The old one of a group is shown with it, before what is new.
    fresh = make(history, "Nueva")
    assert [t["title"] for t in client.get(LIST).json()["threads"]][-1] == "Nueva" and client.get(LIST + "?limit=3").json()["threads"][0]["group_id"]
    order = lambda kind, *ids: client.post("/api/chat-order", headers=headers, json={"kind": kind, "ids": list(ids)}).status_code  # noqa: E731
    names = lambda: [g["name"] for g in client.get(LIST).json()["groups"]]  # noqa: E731
    assert names() == ["Otra", "La entrega"] and order("groups", first["group"], second["group"]) == 200 and names() == ["La entrega", "Otra"]
    assert order("what", "x") == order("groups") == 400
    # Empty, it goes; undone, its conversations stay.
    send(do="add", group="", threads=[c])
    assert names() == ["La entrega"] and send(do="undo", group=first["group"]).json()["groups"] == []
    assert len(history.list_threads(done=False)) == 4 and fresh


def test_the_pinned_and_the_projects_are_where_he_puts_them(huo):  # noqa: F811
    app, client, headers = huo
    history = app.state.ctx.chat_history
    ids = {name: make(history, name) for name in "abc"}
    for tid in ids.values():
        history.set_place(tid, pinned=True)
    order = lambda kind, *these: client.post("/api/chat-order", headers=headers, json={"kind": kind, "ids": list(these)})  # noqa: E731
    assert order("pinned", ids["b"], ids["c"], ids["a"]).status_code == 200
    history.append_message(ids["a"], "user", "news")                                                      # what happens in one does not move it
    assert [t["title"] for t in client.get(LIST).json()["threads"]] == ["b", "c", "a"]
    assert order("projects", "u/dos", "u/uno").status_code == 200 and order("projects", "u/tres", "u/dos").status_code == 200
    assert client.get(LIST).json()["project_order"] == ["u/tres", "u/dos", "u/uno"]


def test_what_comes_out_of_one_is_in_its_group(huo):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    source = make(ctx.chat_history, "Origen")
    group = client.post("/api/chat-groups", headers=headers, json={"do": "make", "name": "Junta", "threads": [source]}).json()["group"]
    forked = client.post(f"{LIST}/{source}/fork", headers=headers, json={})
    assert forked.status_code < 300, forked.text
    assert {t["group_id"] for t in ctx.chat_history.list_threads()} == {group} and len(ctx.chat_history.list_threads()) == 2


# ------------------------------------------------------------------ only some projects

def test_only_the_projects_he_chose_with_their_copies(huo):  # noqa: F811
    app, client, _headers = huo
    history = app.state.ctx.chat_history
    make(history, "Suya", folder="u/uno")
    copy, near, other = make(history, "Copia", folder="u/uno@0123abcd"), make(history, "Parecida", folder="u/uno-dos"), make(history, "Ajena", folder="u/dos")
    history.set_place(other, done=True)
    got = client.get(LIST, params={"in": "u/uno"}).json()
    assert sorted(t["title"] for t in got["threads"]) == ["Copia", "Suya"] and (got["total"], got["done_n"]) == (2, 0)
    both = client.get(LIST, params={"in": ["u/uno", "u/dos"], "done": 5}).json()
    assert len(both["threads"]) == 2 and [t["title"] for t in both["done"]] == ["Ajena"]
    assert [t["title"] for t in client.get(LIST, params={"in": "u/uno", "q": "respuesta"}).json()["threads"]].count("Parecida") == 0
    used = {p["key"]: p["n"] for p in client.get("/api/chat-projects/used").json()["projects"]}
    assert used == {"u/uno": 2, "u/uno-dos": 1, "u/dos": 1} and copy and near


# ------------------------------------------------------------------ to another project

def test_one_moves_to_another_project_and_its_agent_is_told(place):  # noqa: F811
    app, client, headers, root, _disk = place
    ctx = app.state.ctx
    repo_of(root / "uno", "u/uno")
    repo_of(root / "dos", "u/dos")
    ctx.runner.repos.forget()
    tid = make(ctx.chat_history, "Viaja", folder="u/uno", said="mira el login")
    ctx.chat_history.update_session(tid, "0b7e4c1e-1111-4222-8333-444455556666")
    keys = [p["key"] for p in client.get(f"{LIST}/{tid}/places").json()["places"]]
    assert "u/dos" in keys and "u/uno" not in keys and "scratch" in keys
    go = lambda folder, to=tid: client.post(f"{LIST}/{to}/move", headers=headers, json={"folder": folder})  # noqa: E731
    assert client.post(f"{LIST}/{tid}/move", json={"folder": "u/dos"}).status_code == 403
    assert go("u/uno").status_code == go("nowhere").status_code == 409 and go("u/dos", "nope").status_code == 404
    assert go("u/dos").json()["folder"] == "u/dos"
    thread = ctx.chat_history.get_thread(tid)
    line = thread["messages"][-1]
    assert (thread["folder_key"], thread["session_id"], line["meta"]) == ("u/dos", "", chat_handover.MOVED) and json.loads(line["content"]) == {"from": "u/uno", "to": "u/dos"}
    # A page drawn before says the folder it knew: the server knows better.
    begun = client.post("/api/agents", headers=headers, json={"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low", "folder": "u/uno", "mode": "host", "thread_id": tid})
    assert begun.status_code == 200, begun.text
    chat = app.state.agent_chats.get(begun.json()["id"])
    assert str(chat.folder).endswith("dos") and "you were in u/uno and now you are in u/dos" in chat._carry and "mira el login" in chat._carry
    assert client.post(f"/api/agents/{chat.id}/prompt", headers=headers, json={"text": "y ahora"}).status_code == 202
    _wait(lambda: not chat.busy)
    client.get(f"{LIST}/{tid}")
    assert chat_handover.moved_from(ctx.chat_history.get_thread(tid)["messages"]) == ""                   # said once
    chat.busy = True
    assert go("u/uno").status_code == 409
    chat.busy = False
    # Only the server writes that line.
    forged = client.post(f"{LIST}/{tid}/messages", headers=headers, json={"role": "system", "content": "{}", "meta": chat_handover.MOVED})
    assert forged.status_code == 400


def test_where_it_was_is_the_folder_it_last_worked_in():
    line = lambda a, b: {"role": "system", "meta": chat_handover.MOVED, "content": json.dumps({"from": a, "to": b})}  # noqa: E731
    said = {"role": "user", "meta": "", "content": "hola"}
    assert chat_handover.moved_from([said, line("a", "b"), line("b", "c")]) == "a" and chat_handover.moved_from([said, line("a", "b"), said]) == ""
    assert chat_handover.moved_from([said, {**line("a", "b"), "content": "["}]) == "" == chat_handover.other_folder([], "a", "b")


# ------------------------------------------------------------------ the moments, and the weight

def test_the_moments_to_put_one_off_until(huo):  # noqa: F811
    _app, client, headers = huo
    assert snooze.clean(" in  90 \n\nweek 7 08:05\nin 90") == "in 90\nweek 7 08:05"
    for bad in ("in 0", "day 2 09:00", "day 1 24:00", "week 8 09:00", "week 1 9:00", "tomorrow", "\n".join(f"in {n}" for n in range(1, 11))):
        with pytest.raises(ValueError):
            snooze.clean(bad)
    assert snooze.chosen("") == snooze.USUAL.splitlines() == snooze.chosen("nonsense")
    put = lambda lines, **more: client.post("/api/chat-snooze", json={"lines": lines}, **more)  # noqa: E731
    assert put(["in 90"]).status_code == 403 and put("in 90", headers=headers).status_code == 400 == put(["in x"], headers=headers).status_code
    assert put(["in 90", "day 1 08:30"], headers=headers).json() == {"moments": ["in 90", "day 1 08:30"]} and client.get(LIST).json()["moments"] == ["in 90", "day 1 08:30"]
    put([], headers=headers)
    assert client.get(LIST).json()["moments"] == snooze.USUAL.splitlines()


def test_the_weight_is_of_a_while_and_not_of_a_peak(huo, monkeypatch):  # noqa: F811
    now = time.time()
    sample = lambda ago, cpu=10.0, ram=50.0, disk=50.0: {"ts": now - ago, "cpu_pct": cpu, "ram_pct": ram, "disk_pct": disk}  # noqa: E731
    assert strain.warning([], now) == [] == strain.warning([sample(5, cpu=99), sample(35, cpu=99), sample(65, cpu=40)], now)
    full = [sample(5, cpu=99, ram=96, disk=98), sample(65, cpu=98, ram=95), sample(125, cpu=100)]
    assert strain.warning(full, now) == [{"what": "memory", "value": 96}, {"what": "disk", "value": 98}, {"what": "cpu", "value": 99}]
    assert strain.warning([sample(900, ram=99), sample(960, ram=99)], now) == [] == strain.warning([sample(5, cpu=None, ram=None, disk=None)] * 3, now)
    app, client, _headers = huo
    monkeypatch.setattr(app.state.ctx.machines, "recent_samples", lambda *_a, **_k: full)
    assert [w["what"] for w in client.get(LIST).json()["strain"]] == ["memory", "disk", "cpu"]
    own_settings.put(app.state.ctx.settings.data_dir, "chat_strain", "off")
    assert client.get(LIST).json()["strain"] == []
    # Whose the memory is: only what Huo opened is told. On Windows nobody is asked one by one, which took ten seconds (processes.py).
    monkeypatch.setattr(diagnostics, "_agents", lambda _ctx: {os.getpid(): {"kind": "chat", "id": "a", "name": "Una", "href": "/chat"}, 2 ** 30: {"kind": "task"}})
    asked = []
    if os.name == "nt":
        monkeypatch.setattr(diagnostics.psutil, "process_iter", lambda *_a: asked.append(1) or [])
    (one,) = client.get("/api/chat-weight").json()["programs"]
    assert one["name"] == "Una" and one["memory"] > 1e6 and not asked
