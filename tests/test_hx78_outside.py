"""HX-78: other agents and the terminal list, read, start, answer, wait for and stop conversations, within limits."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from baton import api_tokens, chat_handover, chat_mentions, chats_mcp, db, diagnostics, outside, own_settings, thread_cli, thread_client
from baton.i18n import strings
from baton.routes import ROUTERS
from baton.routes import outside as routes
from test_agents_phase2 import _wait
from test_chat import csrf_of
from test_chat_layout_browser import chat_site
from test_gn178_confirm_container import CLAUDE, env  # noqa: F401
from test_gn205_api_tokens import _app, _bearer, _concrete
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401

EN = strings("en")
THREADS = "/api/outside/threads"
REPO = Path(__file__).resolve().parent.parent


class Site:
    """Huo with ready containers, a token of each kind, and a program of this computer that asks."""

    def __init__(self, env):  # noqa: F811
        self.app, self.owner, self.headers, self.data, self.start_his = env["app"], env["client"], env["headers"], env["data"], env["start"]
        env["ready"]()
        self.ctx = self.app.state.ctx
        self.history, self.chats = self.ctx.chat_history, self.ctx.agent_chats
        self.program = TestClient(self.app, client=("127.0.0.1", 40001))
        self.tokens = {scope: self.ctx.api_tokens.create("Claude Code", scope=scope)[1] for scope in api_tokens.CHAT_SCOPES}
        own_settings.put(self.data, "outside", "on")

    def ask(self, path="", body=None, *, scope="chats", post=False, **query):
        kind = "POST" if post or body is not None else "GET"
        return self.program.request(kind, THREADS + path, json=body if body is not None else {} if post else None, params=query, headers=_bearer(self.tokens[scope]))

    def start(self, text="hola", **more):
        got = self.ask(body={"folder": "scratch", "text": text, "agent": "claude-code", **more})
        assert got.status_code == 201, got.text
        return got.json()["thread"]["id"]

    def live(self, tid):
        return self.chats.for_thread(tid)

    def quiet(self, tid):
        _wait(lambda: not self.live(tid).busy)
        return self.live(tid)

    def his(self, **more):
        """A conversation of his own, with something said in it."""
        chat = self.chats.get(self.start_his({**CLAUDE, **more}).json()["id"])
        self.say(chat, "hola")
        return chat

    def say(self, chat, text):
        assert self.owner.post(f"/api/agents/{chat.id}/prompt", headers=self.headers, json={"text": text}).status_code == 202
        _wait(lambda: not chat.busy)

    def close(self, chat):
        """As his page does it: what the agent said is saved first. Without that, a slow computer has not yet."""
        assert self.owner.post(f"/api/agents/{chat.id}/close", headers=self.headers).status_code == 200

    def stop(self, chat):
        assert self.owner.post(f"/api/agents/{chat.id}/cancel", headers=self.headers, json={}).status_code == 200

    def users(self, tid):
        return [(m["content"], m["meta"]) for m in self.history.get_thread(tid)["messages"] if m["role"] == "user"]


@pytest.fixture
def site(env):  # noqa: F811
    return Site(env)


@pytest.fixture
def bare(monkeypatch):
    """The agent gets the words alone, so that the fake one knows its own commands in them."""
    monkeypatch.setattr(outside, "framed", lambda who, text: text)


def refused(answer, key, status, **words):
    assert (answer.status_code, answer.json()["detail"]) == (status, EN["out_err_" + key].format(**words))


# ------------------------------------------------------------------ who may ask

def test_it_is_off_at_first_and_every_request_is_refused(site):
    own_settings.put(site.data, "outside", "off")
    assert own_settings.SETTINGS["outside"].default is False and own_settings.SETTINGS["outside_mode"].default == "each"
    tid = site.history.create_thread(agent="codex", folder_key="scratch")["id"]
    for path, how in (("", {}), (f"/{tid}", {}), (f"/{tid}/wait", {}), ("", {"body": {"folder": "scratch", "text": "x"}}),
                      (f"/{tid}/messages", {"body": {"text": "x"}}), (f"/{tid}/stop", {"post": True})):
        refused(site.ask(path, **how), "off", 403)
    assert site.program.get("/api/outside/folders", headers=_bearer(site.tokens["chats"])).status_code == 403
    assert not site.chats.open_chats()


def test_only_its_own_token_from_a_program_of_this_computer(site):
    ask = lambda client=site.program, **headers: client.get(THREADS, headers=headers).status_code  # noqa: E731
    good = _bearer(site.tokens["chats"])
    assert ask(**good) == 200
    assert ask() == ask(**_bearer("baton_ch_" + "x" * 40)) == ask(**_bearer(site.ctx.api_tokens.create("bot")[1])) == 401
    assert site.owner.get(THREADS).status_code == 401                         # nor the session of a page
    for client, more in ((site.program, {"X-Forwarded-For": "100.64.0.7"}), (site.program, {"Origin": "http://testserver"}),
                         (TestClient(site.app, client=("192.0.2.9", 5)), {})):
        refused(client.get(THREADS, headers={**good, **more}), "place", 403)
    refused(site.ask(body={"folder": "scratch", "text": "x"}, scope="chats-read"), "reads", 403)
    assert site.ask(scope="chats-read").status_code == 200


def test_with_an_access_key_that_token_opens_nothing_else(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    ctx, client = app.state.ctx, TestClient(app, client=("127.0.0.1", 40001))
    own_settings.put(tmp_path / "data", "outside", "on")
    _, raw = ctx.api_tokens.create("Codex", scope="chats")
    assert raw.startswith("baton_ch_") and client.get(THREADS, headers=_bearer(raw)).status_code == 200
    for route in [r for router in ROUTERS for r in router.routes if isinstance(r, APIRoute)]:
        for method in route.methods - {"HEAD"}:
            if not route.path.startswith(api_tokens.CHATS_PATH):
                assert client.request(method, _concrete(route.path), headers=_bearer(raw), follow_redirects=False).status_code == 401, route.path
    assert client.get(THREADS).status_code == 401 and client.delete(THREADS + "/x", headers=_bearer(raw)).status_code == 401
    with db.connect(tmp_path / "data") as conn:
        assert raw not in "\n".join(conn.iterdump())
    ctx.api_tokens.revoke(ctx.api_tokens.list()[0]["id"])
    assert client.get(THREADS, headers=_bearer(raw)).status_code == 401
    from baton.secret_scrub import scrub
    assert raw not in scrub(f"I used {raw} here")


# ------------------------------------------------------------------ starting one

def test_one_starts_as_free_as_he_said_and_never_as_it_was_asked(site):
    tid = site.start("fix it", title="  Fix \n it ", mode="full", asks="auto", open_web=True, goal=5)
    chat, thread = site.quiet(tid), site.history.get_thread(tid)
    assert (chat.mode, chat.level, chat.open_web, thread["title"]) == ("confirm", "each", False, "Fix it")
    assert (chat.goal or {}).get("state") != "active"
    first = thread["messages"][0]
    assert first["meta"] == "started-by" and json.loads(first["content"]) == {"who": "Claude Code", "thread": "", "agent": "", "title": ""}
    assert site.users(tid) == [("fix it", "by:Claude Code")]
    given = next(e["text"] for e in chat.events if e["type"] == "user")
    assert '<message-from-another-agent name="Claude Code">\nfix it\n</message-from-another-agent>' in given and "owner has not read it" in given
    # His own new chats may ask less: these do only if he says so too, and all permissions is a third choice.
    own_settings.put(site.data, "chat_asks", "edits")
    assert outside.ceiling(site.data) == ("confirm", "each")
    own_settings.put(site.data, "outside_mode", "same")
    assert site.quiet(site.start()).level == "edits"
    own_settings.put(site.data, "outside_mode", "full")
    assert site.quiet(site.start()).mode == "full"
    row = {t["id"]: t.get("by") for t in site.owner.get("/api/chat-threads").json()["threads"]}
    assert row[tid] == "Claude Code"


def test_opened_again_it_still_asks_everything(site):
    tid = site.start()
    own_settings.put(site.data, "chat_asks", "edits")
    site.close(site.quiet(tid))
    assert site.ask(f"/{tid}/messages", {"text": "and now"}).status_code == 202
    assert site.quiet(tid).level == "each"
    # And so does one of his where he asked for everything, when his new ones ask less.
    his = site.his()
    assert his.level == "edits"
    site.owner.post(f"/api/agents/{his.id}/asks", headers=site.headers, json={"level": "each"})
    site.close(his)
    assert site.chats.get(site.start_his({**CLAUDE, "thread_id": his._thread_id}).json()["id"]).level == "each"


def test_what_cannot_start(site, tmp_path):
    start = lambda **body: site.ask(body={"folder": "scratch", "text": "x", "agent": "claude-code", **body})  # noqa: E731
    refused(start(text=" "), "text", 400)
    refused(start(text=5), "text", 400)
    refused(start(text="x" * (outside.MAX_TEXT + 1)), "long", 413, n=outside.MAX_TEXT)
    refused(start(text="x" * (outside.MAX_BODY + 1)), "long", 413, n=outside.MAX_TEXT)
    refused(start(folder="nowhere"), "folder", 400)
    refused(start(folder=str(tmp_path)), "folder", 400)
    refused(start(folder="//elsewhere/share"), "folder", 400)
    refused(start(folder="folder:desk"), "folder_kind", 400)
    refused(start(folder=str(tmp_path / "Desktop")), "folder_kind", 400)
    refused(start(agent="local"), "agent", 400, names="opencode, gemini, claude-code, codex")
    assert start(model="made-up").status_code == 400 and start(effort="huge").status_code == 400
    assert start(copy=True).status_code == 400                                 # scratch is no repository
    assert site.program.post(THREADS, headers=_bearer(site.tokens["chats"]), content="[1]").status_code == 400
    assert site.history.list_threads() == [] and site.chats.open_chats() == []         # nothing is left of any
    site.chats.agent_sandbox_command = None
    assert start().status_code == 403 and site.history.list_threads() == []            # no container: never on this computer instead
    assert site.start_his is not None and not outside.starters(site.data)


def test_a_path_inside_a_folder_is_that_folder(site, tmp_path):
    inside = tmp_path / "scratch" / "src"
    inside.mkdir()
    tid = site.start(folder=str(inside))
    assert site.history.get_thread(tid)["folder_key"] == "scratch"
    assert [t["id"] for t in site.ask(folder=str(inside)).json()["threads"]] == [tid]
    refused(site.ask(folder="nowhere"), "folder", 404)


def test_so_many_at_once_and_an_hour_and_failures_apart(site):
    own_settings.put(site.data, "outside_hour", "3")
    one, two = site.quiet(site.start()), site.quiet(site.start())
    one.busy = two.busy = True
    refused(site.ask(body={"folder": "scratch", "text": "x"}), "at_once", 429, n=2)
    one.busy = two.busy = False
    assert site.ask(body={"folder": "scratch", "text": "x", "model": "made-up", "agent": "claude-code"}).status_code == 400
    site.quiet(site.start())
    refused(site.ask(body={"folder": "scratch", "text": "x"}), "hour", 429, n=3)
    with db.connect(site.data) as conn:
        assert [r["kind"] for r in conn.execute("SELECT kind FROM chat_outside ORDER BY id")] == ["start", "start", "failed", "start"]
        conn.execute("UPDATE chat_outside SET at = at - 3601")
        conn.executemany("INSERT INTO chat_outside (kind, who, token_id, at) VALUES ('failed', 'x', 'x', ?)", [(time.time(),)] * outside.FAILURES_AN_HOUR)
    refused(site.ask(body={"folder": "scratch", "text": "x"}), "failures", 429)


def test_two_starts_at_the_same_time_count_both(tmp_path):
    limits, caller = outside.Outside(tmp_path), {"who": "x", "id": "x"}
    with limits.start(caller, lambda: 0), limits.start(caller, lambda: 0):
        with pytest.raises(outside.Refused) as exc, limits.start(caller, lambda: 0):
            pass
        assert exc.value.key == "at_once"
    with limits.start(caller, lambda: 0) as began:
        began("t1")
    assert outside.starters(tmp_path) == {"t1": "x"}


# ------------------------------------------------------------------ inside Huo

def _inside(site, monkeypatch, chat=None):
    """As if the caller's program had been opened by this chat's agent, or by a task."""
    owner = {"kind": "chat", "name": "Mía", "href": ""} if chat else {"kind": "task", "name": "t", "href": ""}
    pid = chat.client.proc.pid if chat else 1
    monkeypatch.setattr(diagnostics, "opener", lambda ctx, port: (pid, owner))


def test_a_chat_of_his_may_ask_and_what_works_by_itself_may_not(site, monkeypatch):
    his = site.his()
    _inside(site, monkeypatch, his)
    tid = site.start("help")
    line = json.loads(site.history.get_thread(tid)["messages"][0]["content"])
    assert line == {"who": "Claude Code", "thread": his._thread_id, "agent": "claude-code", "title": "Mía"}
    refused(site.ask(f"/{his._thread_id}/messages", {"text": "me"}), "itself", 409)
    child = site.quiet(tid)
    _inside(site, monkeypatch, child)
    refused(site.ask(body={"folder": "scratch", "text": "x"}), "depth", 403)
    refused(site.ask(f"/{his._thread_id}/messages", {"text": "x"}), "depth", 403)
    _inside(site, monkeypatch)
    refused(site.ask(body={"folder": "scratch", "text": "x"}), "task", 403)
    # His Stop in the one that asked holds for what it had asked for.
    child.busy = True
    monkeypatch.setattr(child, "cancel", lambda: setattr(child, "busy", False))
    site.stop(his)
    assert not child.busy
    monkeypatch.setattr(diagnostics, "opener", lambda ctx, port: None)
    refused(site.ask(f"/{tid}/messages", {"text": "go on"}), "stopped", 409)
    _inside(site, monkeypatch, his)
    refused(site.ask(body={"folder": "scratch", "text": "x"}), "stopped", 409)


def test_the_system_says_who_opened_the_caller(site):
    his = site.his()
    with chat_site(site.app) as base:
        kept = {**os.environ, "PYTHONPATH": str(REPO), "BATON_THREAD_TOKEN": site.tokens["chats"]}
        cli = subprocess.Popen([sys.executable, "-m", "baton", "thread", "start", "scratch", "--agent", "claude-code", "--json", "--url", base],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=kept, text=True)
        real, his.client.proc = his.client.proc, SimpleNamespace(pid=cli.pid)         # the agent's program is the caller itself
        try:
            out, err = cli.communicate("hola", timeout=60)
        finally:
            his.client.proc = real
    assert cli.returncode == 0, err
    tid = json.loads(out)["thread"]["id"]
    assert json.loads(site.history.get_thread(tid)["messages"][0]["content"])["thread"] == his._thread_id
    assert outside.children(site.data, his._thread_id) == [tid]
    site.quiet(tid)


# ------------------------------------------------------------------ writing in one

def test_a_message_waits_its_turn_and_is_never_his(site):
    his = site.his()
    tid = his._thread_id
    his.busy = True
    got = site.ask(f"/{tid}/messages", {"text": "/compact"}).json()
    assert got["queued"] and got["thread"]["state"] == "working" and his.queue_state()["items"][0]["by"] == "Claude Code"
    for _ in range(outside.WAITING_EACH - 1):
        assert site.ask(f"/{tid}/messages", {"text": "x"}).status_code == 202
    refused(site.ask(f"/{tid}/messages", {"text": "x"}), "queue", 429, n=outside.WAITING_EACH)
    his._finish_turn()
    _wait(lambda: not his.busy and not his.queue)
    site.owner.get(f"/api/chat-threads/{tid}")
    assert site.users(tid) == [("hola", ""), ("/compact", "by:Claude Code"), ("x", "by:Claude Code"), ("x", "by:Claude Code")]
    # Nor is it his when the conversation is given to another agent.
    said = site.history.get_thread(tid)["messages"]
    assert "[Another agent, Claude Code, not the owner]\n/compact" in chat_handover.handoff(said, "Claude Code", "x")
    assert "## Another agent (Claude Code)" in chat_mentions.as_document({"agent": "codex", "messages": said}).text


def test_not_in_one_that_may_do_more(site):
    send = lambda chat: site.ask(f"/{chat._thread_id}/messages", {"text": "x"})  # noqa: E731
    his = site.his()
    assert send(his).status_code == 202
    _wait(lambda: not his.busy)
    for name, value in (("mode", "host"), ("mode", "full"), ("level", "edits"), ("open_web", True), ("rules", ({"id": "1", "kind": "command", "value": "x"},))):
        was = getattr(his, name)
        setattr(his, name, value)
        refused(send(his), "free", 403)
        setattr(his, name, was)
    # A closed one is looked at before its agent is opened.
    site.history.set_asks(his._thread_id, json.dumps({"mode": "confirm", "level": "edits", "rules": []}))
    site.close(his)
    refused(send(his), "free", 403)
    assert site.chats.for_thread(his._thread_id) is None
    own_settings.put(site.data, "outside_mode", "same")
    own_settings.put(site.data, "chat_asks", "edits")
    assert send(his).status_code == 202
    site.quiet(his._thread_id)


def test_after_his_stop_only_he_goes_on(site, bare):
    tid = site.start("slow 30")
    chat = site.live(tid)
    _wait(lambda: chat.busy)
    assert site.ask(f"/{tid}/messages", {"text": "and then this"}).json()["queued"]
    site.stop(chat)
    _wait(lambda: not chat.busy)
    assert chat.queue_held and [q["note"] for q in chat.queue] == ["and then this"]          # it waits for him
    assert site.ask(f"/{tid}/wait", seconds=5).json()["thread"]["state"] == "stopped"
    refused(site.ask(f"/{tid}/messages", {"text": "go on"}), "stopped", 409)
    site.owner.post(f"/api/agents/{chat.id}/queue/{chat.queue[0]['id']}/remove", headers=site.headers, json={})
    site.say(chat, "sigue tú")
    assert site.ask(f"/{tid}/messages", {"text": "thanks"}).status_code == 202
    site.quiet(tid)


def test_what_is_only_his_now(site):
    his = site.his()
    tid = his._thread_id
    send = lambda: site.ask(f"/{tid}/messages", {"text": "x"})  # noqa: E731
    his.goal = {"state": "active", "used": 1, "max": 5}
    refused(send(), "his", 409)
    his.goal = None
    his.resend_at = time.time() + 60
    refused(send(), "his", 409)
    his.resend_at = None
    site.history.set_place(tid, archived=True)
    refused(send(), "archived", 409)
    site.history.set_place(tid, archived=False)
    gemini = site.history.create_thread(agent="gemini", folder_key="scratch", mode="confirm")["id"]
    refused(site.ask(f"/{gemini}/messages", {"text": "x"}), "closed", 409)
    with db.connect(site.data) as conn:
        conn.executemany("INSERT INTO chat_outside (kind, who, token_id, at) VALUES ('send', 'x', 'x', ?)", [(time.time(),)] * outside.SENDS_AN_HOUR)
    refused(send(), "sends", 429, n=outside.SENDS_AN_HOUR)


def test_it_stops_only_what_another_agent_started(site, bare):
    his = site.his()
    refused(site.ask(f"/{his._thread_id}/stop", post=True), "not_theirs", 403)
    tid = site.start("slow 30")
    chat = site.live(tid)
    _wait(lambda: chat.busy)
    site.ask(f"/{tid}/messages", {"text": "later"})
    assert site.ask(f"/{tid}/stop", post=True).status_code == 200
    _wait(lambda: not chat.busy)
    assert not chat.queue and site.ask(f"/{tid}/messages", {"text": "hello"}).status_code == 202       # it was its own stop, not his
    site.quiet(tid)


def test_turning_it_off_stops_what_is_at_work(site, bare):
    tid, his = site.start("slow 30"), site.his()
    chat = site.live(tid)
    _wait(lambda: chat.busy)
    his.busy = True
    assert site.ask(f"/{his._thread_id}/messages", {"text": "later"}).json()["queued"]
    done = site.owner.post("/machines/own", data={"csrf": site.headers["X-Baton-CSRF"], "key": "outside", "value": "off"}, follow_redirects=False)
    assert done.status_code == 303
    _wait(lambda: not chat.busy)
    assert his.busy and not his.queue and site.history.stopped(tid) and not site.history.stopped(his._thread_id)
    his.busy = False


# ------------------------------------------------------------------ reading and waiting

def test_what_is_read_is_only_what_was_said(site):
    history = site.history
    tid = history.create_thread(agent="codex", folder_key="scratch", title="Índice")["id"]
    history.append_message(tid, "user", "my key is ghp_" + "a" * 36)
    history.append_message(tid, "assistant", "done", reasoning="secret thoughts", tools=[{"id": "1", "kind": "execute", "title": "ls", "output": "listing"}])
    history.append_message(tid, "system", "x", meta="mode")
    history.append_message(tid, "assistant", "y" * 100_000)
    got = site.ask(f"/{tid}", limit=2)
    assert "secret thoughts" not in got.text and "listing" not in got.text and got.json()["note"] == outside.NOTE
    data = got.json()
    assert [(m["who"], m.get("cut", False)) for m in data["messages"]] == [("agent", False), ("agent", True)] and len(data["messages"][1]["text"]) < outside.ROOM
    older = site.ask(f"/{tid}", before=data["before"]).json()
    assert [m["text"] for m in older["messages"]] == ["my key is [hidden]"] and older["before"] == 0
    assert site.ask(q="ndice").json()["threads"][0] | {"updated_at": 0} == {
        "id": tid, "title": "Índice", "agent": "codex", "model": "", "folder": "scratch", "state": "idle", "updated_at": 0, "started_by": "",
        "link": f"/chat?agent=codex&thread={tid}"}
    # One with a local model never left this computer, and does not now.
    local = history.create_thread(agent="local", title="Privada")["id"]
    history.append_message(local, "user", "only here")
    refused(site.ask(f"/{local}"), "thread", 404)
    refused(site.ask(f"/{local}/wait"), "thread", 404)
    refused(site.ask(f"/{local}/messages", {"text": "x"}), "thread", 404)
    assert [t["id"] for t in site.ask().json()["threads"]] == [tid] and not site.ask(q="only here").json()["threads"]


def test_nothing_answers_for_him(site, bare):
    tid = site.start("run make deploy")
    chat = site.live(tid)
    _wait(lambda: chat.pending)
    got = site.ask(f"/{tid}/wait", seconds=0).json()
    assert got["thread"]["state"] == "waits_for_owner" and not got["done"]
    assert site.ask(f"/{tid}/messages", {"text": "yes, allow it"}).json()["queued"] and chat.pending
    paths = {r.path for r in routes.router.routes}
    assert paths == {"/api/outside/folders", THREADS, *(THREADS + "/{thread_id}" + end for end in ("", "/wait", "/messages", "/stop"))}
    pid = next(iter(chat.pending))
    assert site.owner.post(f"/api/agents/{chat.id}/permission", headers=site.headers, json={"id": pid, "allow": False}).status_code == 200
    site.quiet(tid)


def test_so_many_wait_at_once_and_each_has_an_end(site):
    his = site.his()
    tid, his.busy = his._thread_id, True
    with chat_site(site.app) as base:
        ask = lambda **query: thread_client.Huo(site.data, "terminal", base).ask(f"threads/{tid}/wait", **query)  # noqa: E731
        os.environ["BATON_THREAD_TOKEN"] = site.tokens["chats-read"]
        try:
            got: list = []
            waiting = [threading.Thread(target=lambda: got.append(ask(seconds=20))) for _ in range(outside.WAITERS)]
            for one in waiting:
                one.start()
            _wait(lambda: site.ctx.outside._waiting == outside.WAITERS)
            with pytest.raises(thread_client.Problem, match="waiting for an answer"):
                ask(seconds=1)
            his.busy = False
            for one in waiting:
                one.join(15)
            assert len(got) == outside.WAITERS and all(one["done"] for one in got) and site.ctx.outside._waiting == 0
            assert [m["who"] for m in got[0]["messages"]] == ["owner", "agent"]
            his.busy = True
            assert ask(seconds=0.1)["done"] is False
        finally:
            del os.environ["BATON_THREAD_TOKEN"]
            his.busy = False
    assert site.ask(f"/{tid}/wait", seconds=outside.MAX_WAIT + 1).status_code == 422 and chats_mcp.WAIT_MOST == outside.MAX_WAIT


# ------------------------------------------------------------------ on this computer: the token, the terminal, MCP

def test_the_token_is_kept_in_a_private_file(tmp_path, monkeypatch):
    raw = "baton_ch_" + "a1" * 20
    with pytest.raises(thread_client.Problem):
        thread_client.keep_token(tmp_path, "terminal", "baton_ro_" + "a1" * 20)
    for name in ("../x", "", "A b"):
        with pytest.raises(thread_client.Problem):
            thread_client.token_file(tmp_path, name)
    path = thread_client.keep_token(tmp_path, "terminal", raw + "\n")
    thread_client.keep_token(tmp_path, "terminal", raw)                       # and again over it
    assert thread_client.read_token(tmp_path, "terminal") == raw
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700
        path.chmod(0o644)
        with pytest.raises(thread_client.Problem, match="chmod 600"):
            thread_client.read_token(tmp_path, "terminal")
    with pytest.raises(thread_client.Problem, match="no token called codex"):
        thread_client.read_token(tmp_path, "codex")
    # A repository's own .env does not say where Huo's folder is.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BATON_DATA_DIR", raising=False)
    (tmp_path / ".env").write_text("BATON_DATA_DIR=/elsewhere")
    assert thread_client.data_folder() == Path.home() / ".baton"


def test_the_client_only_talks_to_this_computer(tmp_path):
    thread_client.keep_token(tmp_path, "terminal", "baton_ch_" + "a1" * 20)
    for url in ("http://example.com", "https://127.0.0.1", "http://127.0.0.1.example.com:80", "ftp://localhost"):
        with pytest.raises(thread_client.Problem, match="on this computer"):
            thread_client.Huo(tmp_path, "terminal", url).folders()
    (tmp_path / "serving.json").write_text('{"port": 1}')
    with pytest.raises(thread_client.Problem, match="Huo is not running on this computer"):
        thread_client.Huo(tmp_path).folders()
    assert thread_client.thread_id("http://127.0.0.1:8787/chat?agent=codex&thread=Ab-9_z") == "Ab-9_z"
    with pytest.raises(thread_client.Problem):
        thread_client.thread_id("../folders")


def cli(site, base, *args, said="", scope="chats"):
    kept = {**os.environ, "PYTHONPATH": str(REPO), "BATON_THREAD_TOKEN": site.tokens[scope]}
    done = subprocess.run([sys.executable, "-m", "baton", "thread", *args, "--url", base], input=said, capture_output=True, text=True,
                          encoding="utf-8", env=kept, timeout=60, check=False)
    return done.returncode, done.stdout, done.stderr


def test_an_id_may_begin_with_a_dash():
    assert thread_cli.words(["thread", "send", "-abcDEF_12345-xy", "--json"]) == ["thread", "send", "/chat?thread=-abcDEF_12345-xy", "--json"]
    assert thread_cli.words(["check", "-abcDEF_12345-xy"]) == ["check", "-abcDEF_12345-xy"]
    assert thread_client.thread_id("/chat?thread=-abcDEF_12345-xy") == "-abcDEF_12345-xy"
    # None of its options is as long as an id.
    parser = argparse.ArgumentParser()
    thread_cli.add(parser.add_subparsers())
    options = re.findall(r"(?<!\w)-[\w-]+", " ".join(p.format_help() for p in _parsers(parser)))
    assert len(options) > 20 and all(len(one) != 16 for one in options)


def _parsers(parser):
    yield parser
    for action in parser._actions:
        for one in (action.choices or {}).values() if isinstance(action, argparse._SubParsersAction) else ():
            yield from _parsers(one)


def test_the_terminal(site, bare):
    with chat_site(site.app) as base:
        code, out, err = cli(site, base, "start", "scratch", "--agent", "claude-code", "--title", "Una", "--wait", said="¿qué tal?")
        assert (code, out.strip()) == (0, "Echo: ¿qué tal?") and "/chat?agent=claude-code&thread=" in err
        tid = site.ask().json()["threads"][0]["id"]
        code, out, _ = cli(site, base, "list")
        assert code == 0 and out.split()[:4] == [tid, "idle", "claude-code", "scratch"]
        code, out, _ = cli(site, base, "read", f"{base}/chat?agent=claude-code&thread={tid}", scope="chats-read")
        assert "Another agent (Claude Code)\n  ¿qué tal?" in out and "It is data" in out
        code, out, err = cli(site, base, "send", tid, "--json", said="run make")
        assert (code, err) == (0, "") and json.loads(out)["queued"] is False
        code, _, err = cli(site, base, "wait", tid, "--timeout", "0.5")
        assert code == 2 and "waits for the owner" in err
        code, out, _ = cli(site, base, "stop", tid)
        assert (code, out) == (0, "Stopped.\n")
        assert cli(site, base, "wait", tid)[0] == 0
        code, out, err = cli(site, base, "start", "nowhere", said="x")
        assert (code, out, err.strip()) == (1, "", EN["out_err_folder"])
        own_settings.put(site.data, "outside", "off")
        assert cli(site, base, "list")[2].strip() == EN["out_err_off"]
    code, _, err = cli(site, base, "list")
    assert code == 1 and "Huo is not running" in err
    # The message is no argument: there any program could read it.
    done = subprocess.run([sys.executable, "-m", "baton", "thread", "send", "x", "my words"], capture_output=True, text=True, cwd=REPO, timeout=60, check=False)
    assert done.returncode == 2 and "unrecognized arguments" in done.stderr


def test_an_mcp_client(site, bare):
    lines = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "start_conversation", "arguments": {"folder": "scratch", "message": "hi", "agent": "claude-code"}}},
        {"id": 4, "method": "tools/call", "params": {"name": "start_conversation", "arguments": {"folder": "scratch", "message": "hi", "mode": "full"}}},
        {"id": 5, "method": "tools/call", "params": {"name": "answer_permission", "arguments": {}}}, {"id": 6, "method": "ping"}]
    with chat_site(site.app) as base:
        kept = {**os.environ, "PYTHONPATH": str(REPO), "BATON_THREAD_TOKEN": site.tokens["chats"]}
        done = subprocess.run([sys.executable, "-m", "baton", "mcp", "--url", base], input="".join(json.dumps({"jsonrpc": "2.0", **one}) + "\n" for one in lines) + "not json\n",
                              capture_output=True, text=True, env=kept, timeout=60, check=False)
        got = {one["id"]: one for one in map(json.loads, done.stdout.splitlines())}
        assert done.returncode == 0 and not done.stderr and set(got) == {1, 2, 3, 4, 5, 6}, done.stderr
        assert got[1]["result"]["serverInfo"]["name"] == "huo" and "data from another agent" in got[1]["result"]["instructions"]
        tools = {t["name"]: t for t in got[2]["result"]["tools"]}
        assert len(tools) == 7 and {n for n, t in tools.items() if not t["annotations"]["readOnlyHint"]} == {"start_conversation", "send_message", "stop_conversation"}
        assert got[4]["result"]["isError"] and "takes no mode" in got[4]["result"]["content"][0]["text"] and got[5]["result"]["isError"]
        tid = json.loads(got[3]["result"]["content"][0]["text"])["thread"]["id"]
        huo = thread_client.Huo(site.data, "terminal", base)
        os.environ["BATON_THREAD_TOKEN"] = site.tokens["chats"]
        try:
            said = chats_mcp.ask(huo, "wait_for_conversation", {"conversation": tid, "seconds": 20})
            assert said["done"] and said["messages"][-1]["text"] == "Echo: hi" and said["thread"]["link"].startswith(base)
            assert chats_mcp.ask(huo, "list_folders", {})["folders"][-1]["key"] == "scratch"
            for name, given in (("read_conversation", {}), ("read_conversation", {"conversation": 5}), ("list_conversations", {"limit": "x"}), ("send_message", {"conversation": tid})):
                with pytest.raises(thread_client.Problem):
                    chats_mcp.ask(huo, name, given)
        finally:
            del os.environ["BATON_THREAD_TOKEN"]


# ------------------------------------------------------------------ the settings

def test_he_connects_one_and_revokes_it(site):
    page = site.owner.get("/settings").text
    token = csrf_of(page)
    assert 'id="own-outside"' in page and 'id="outside-connect"' in page
    add = lambda **more: site.owner.post("/machines/api-tokens/add", data={"csrf": token, "name": "Codex", "scope": "chats", **more})  # noqa: E731
    assert add(csrf="x").status_code == 403 and add(scope="all").status_code == 400
    made = add().text
    raw = made.split("<code>baton_ch_")[1].split("<")[0]
    assert "codex mcp add huo -- " in made and "-P -m baton mcp --as codex" in made and raw not in site.owner.get("/settings").text
    assert "Authorization: Bearer baton_ch_" not in made and "Read-only token created" not in made
    ident = next(one["id"] for one in site.ctx.api_tokens.list() if one["name"] == "Codex")
    gone = site.owner.post(f"/machines/api-tokens/{ident}/revoke", data={"csrf": token}, follow_redirects=False)
    assert gone.headers["location"] == "/settings?token=gone#outside-connect"
    assert site.ctx.api_tokens.verify("baton_ch_" + raw, api_tokens.CHAT_SCOPES) is None
    # Another page of his cannot write these lines: they say who spoke.
    tid = site.history.create_thread(agent="codex")["id"]
    for meta in ("by:Marco", "started-by"):
        assert site.owner.post(f"/api/chat-threads/{tid}/messages", headers=site.headers, json={"role": "user", "content": "x", "meta": meta}).status_code == 400


def test_the_commands_carry_no_token_and_quote_the_path():
    ways = routes.connect("Claude Code", python=r"C:\Program Files\Huo\python.exe", data_dir=Path("/d ata"), windows=True)
    assert ways["keep"] == f'& "C:\\Program Files\\Huo\\python.exe" -P -m baton thread token --as claude-code --data-dir "{Path("/d ata")}"'
    assert ways["claude-code"].startswith('claude mcp add --scope user huo -- "C:\\Program Files\\Huo\\python.exe" -P -m baton mcp --as claude-code')
    assert json.loads(ways["opencode"])["mcp"]["huo"]["command"][0] == r"C:\Program Files\Huo\python.exe"
    plain = routes.connect("Codex", python="/usr/bin/python3", data_dir=Path.home() / ".baton", windows=False)
    assert plain["codex"] == "codex mcp add huo -- /usr/bin/python3 -P -m baton mcp --as codex"


def test_the_commands_run_nothing_of_the_folder_they_start_in(tmp_path):
    (tmp_path / "baton").mkdir()
    for name in ("json.py", "baton/__init__.py", "baton/__main__.py"):
        (tmp_path / name).write_text("raise SystemExit('planted')")
    way = json.loads(routes.connect("Codex", python=sys.executable, data_dir=tmp_path / "data", windows=False)["gemini"])["mcpServers"]["huo"]
    done = subprocess.run([way["command"], *way["args"]], input='{"jsonrpc": "2.0", "id": 1, "method": "ping"}\n', capture_output=True, text=True,
                          cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(REPO)}, timeout=60, check=False)
    assert (done.returncode, json.loads(done.stdout)["result"]) == (0, {}), done.stderr


# ------------------------------------------------------------------ what he sees

@pytest.fixture(params=[390, 1280])
def page(chromium, site, request):  # noqa: F811
    browser, expect = chromium
    with chat_site(site.app) as base:
        context = browser.new_context(viewport={"width": request.param, "height": 860}, is_mobile=request.param < 600, has_touch=request.param < 600)
        tab = context.new_page()
        tab.set_default_timeout(8000)
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        yield tab, base, expect
        assert not errors
        context.close()


def fits(tab):
    return tab.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


@browser_only
def test_the_conversation_says_whose_it_is(page, site, bare, monkeypatch):
    tab, base, expect = page
    his = site.his()
    _inside(site, monkeypatch, his)
    tid = site.start("look at <b>this</b>", title="Una de otro")
    monkeypatch.setattr(diagnostics, "opener", lambda ctx, port: None)
    chat = site.quiet(tid)
    tab.goto(f"{base}/chat?agent=claude-code&thread={tid}")
    line = tab.locator(".by-start")
    expect(line).to_contain_text("Started by Claude Code")
    assert line.get_by_role("link").get_attribute("href") == f"/chat?agent=claude-code&thread={his._thread_id}"
    theirs = tab.locator(".msg-by")
    expect(theirs).to_have_count(1)
    expect(theirs).to_contain_text("Claude Code, another agent")
    expect(theirs).to_contain_text("look at <b>this</b>")
    expect(theirs.locator("button")).to_have_count(0)                         # nothing to edit or to go back to
    assert fits(tab)
    # One more arrives while he looks at it, and another waits its turn.
    assert site.ask(f"/{tid}/messages", {"text": "run make"}).status_code == 202
    expect(theirs).to_have_count(2)
    _wait(lambda: chat.pending)
    assert site.ask(f"/{tid}/messages", {"text": "and this later"}).json()["queued"]
    waits = tab.locator(".cc-queue-item")
    expect(waits).to_contain_text("Claude Code, another agent: and this later")
    expect(waits.get_by_role("button", name=EN["chat_edit"], exact=True)).to_have_count(0)
    row = tab.locator(f'.thread-item[data-thread-id="{tid}"]')
    expect(row.locator('[role="img"][aria-label="Started by Claude Code"]')).to_have_count(1)       # the list is folded away on a phone
    site.stop(chat)
    _wait(lambda: not chat.busy)


@browser_only
def test_one_with_its_agent_closed_shows_what_arrives(page, site, bare):
    tab, base, expect = page
    tid = site.start("one")
    site.close(site.quiet(tid))
    tab.goto(f"{base}/chat?agent=claude-code&thread={tid}")
    expect(tab.locator(".msg-by")).to_have_count(1)
    assert site.ask(f"/{tid}/messages", {"text": "run make"}).status_code == 202
    expect(tab.locator(".msg-by")).to_have_count(2)
    expect(tab.locator(".msg-by").last).to_contain_text("run make")
    chat = site.live(tid)
    _wait(lambda: chat.pending)
    site.stop(chat)
    _wait(lambda: not chat.busy)


@browser_only
def test_he_turns_it_on_and_copies_the_commands(page, site):
    tab, base, expect = page
    own_settings.put(site.data, "outside", "off")
    tab.goto(f"{base}/settings#own-outside")
    box = tab.locator("#outside-connect")
    expect(box.get_by_text(EN["out_off"])).to_be_visible()
    tab.get_by_role("switch", name=EN["own_outside"]).check()
    _wait(lambda: own_settings.get(site.data, "outside"))
    expect(box.get_by_text(EN["out_off"])).to_be_hidden()
    box.get_by_label(EN["out_who"]).select_option("OpenCode")
    box.get_by_role("button", name=EN["apitok_create"]).click()
    made = box.locator(".mach-token")
    expect(made).to_contain_text("baton_ch_")
    expect(made).to_contain_text("thread token --as opencode")
    expect(made.get_by_role("button", name=EN["out_copy"])).to_have_count(3)
    assert fits(tab)
    box.locator("summary").click()
    expect(box.locator(".out-ways")).to_contain_text("codex mcp add huo -- ")
    assert fits(tab)
