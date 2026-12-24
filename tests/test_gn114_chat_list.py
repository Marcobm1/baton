"""GN-114: the chat list shows when a conversation last moved and what it is doing.
The browser checks are in test_chat_list_state_browser.py (opt-in); these run anywhere."""
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from baton import db, web
from baton.chat_history import ChatHistory
from baton.config import Settings
from baton.routes.chat import _chat_strings, _sync_agent_thread

STATIC = Path(web.__file__).parent / "static"
KEYS = ("group_today", "group_yesterday", "group_earlier", "state_running", "state_approval",
        "state_failed", "time_now", "time_min", "time_hour", "time_day")


def _app(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path, self_update=False))
    return app, TestClient(app)


def _thread(history, agent="claude-code"):
    return history.create_thread(agent=agent, model="m", effort="", folder_key="k", folder_label="k",
                                 mode="confirm", session_id="")["id"]


def _states(client):
    return {t["id"]: t["state"] for t in client.get("/api/chat-threads").json()["threads"]}


def test_both_chats_get_the_list_strings(tmp_path):
    app, _ = _app(tmp_path)
    for agent in ("local", "claude-code"):
        strings = _chat_strings(app.state.ctx.t, "en", agent)
        assert not [key for key in KEYS if not strings.get(key)], agent
        assert "{n}" in strings["time_min"] and "{n}" in strings["time_hour"] and "{n}" in strings["time_day"]


def test_a_quiet_thread_has_no_state(tmp_path):
    app, client = _app(tmp_path)
    tid = _thread(app.state.ctx.chat_history)
    assert _states(client) == {tid: ""}


def test_a_live_agent_shows_running_and_approval_beats_running(tmp_path, monkeypatch):
    app, client = _app(tmp_path)
    history = app.state.ctx.chat_history
    busy, waiting, idle = _thread(history), _thread(history), _thread(history)
    live = {busy: SimpleNamespace(busy=True, pending={}),
            waiting: SimpleNamespace(busy=True, pending={"p1": object()}),
            idle: SimpleNamespace(busy=False, pending={})}
    monkeypatch.setattr(app.state.ctx.agent_chats, "for_thread", lambda tid: live.get(tid))
    assert _states(client) == {busy: "running", waiting: "approval", idle: ""}


def test_failed_stays_until_the_owner_writes_again_and_running_beats_it(tmp_path, monkeypatch):
    app, client = _app(tmp_path)
    history = app.state.ctx.chat_history
    tid = _thread(history)
    assert history.set_failed(tid, True) and _states(client) == {tid: "failed"}
    before = history.get_thread(tid)["updated_at"]
    assert history.get_thread(tid)["updated_at"] == before          # failing is not activity
    # A live agent that is working again is running, not failed.
    monkeypatch.setattr(app.state.ctx.agent_chats, "for_thread",
                        lambda _tid: SimpleNamespace(busy=True, pending={}))
    assert _states(client) == {tid: "running"}
    monkeypatch.undo()
    history.append_message(tid, "assistant", "partial")             # the agent's own message does not clear it
    assert _states(client) == {tid: "failed"}
    history.append_message(tid, "user", "try again")                # the owner writing does
    assert _states(client) == {tid: ""}
    assert history.set_failed("missing", True) is False


def _fake_chat(tid, events):
    return SimpleNamespace(_thread_id=tid, _persisted_seq=0, _persist_lock=threading.Lock(), events=events,
                           session_id="", agent="gemini")


def test_a_turn_that_ended_in_an_error_marks_the_thread_failed(tmp_path):
    app, client = _app(tmp_path)
    ctx = app.state.ctx
    tid = _thread(ctx.chat_history, "gemini")
    events = [{"type": "text", "text": "starting"}, {"type": "error", "text": "boom"}, {"type": "done", "reason": "end_turn"}]
    _sync_agent_thread(ctx, _fake_chat(tid, events))
    assert _states(client) == {tid: "failed"}


def test_an_error_followed_by_a_new_message_is_not_failed(tmp_path):
    app, client = _app(tmp_path)
    ctx = app.state.ctx
    tid = _thread(ctx.chat_history, "gemini")
    events = [{"type": "error", "text": "boom"}, {"type": "done", "reason": "end_turn"},
              {"type": "user", "text": "again", "queued": True}, {"type": "text", "text": "ok"},
              {"type": "done", "reason": "end_turn"}]
    _sync_agent_thread(ctx, _fake_chat(tid, events))
    assert _states(client) == {tid: ""}


def test_a_database_from_before_gets_the_failed_column(tmp_path):
    history = ChatHistory(tmp_path)
    tid = _thread(history)
    with sqlite3.connect(db.db_path(tmp_path)) as conn:
        conn.execute("ALTER TABLE chat_threads DROP COLUMN failed")      # as it was before GN-114
    db._initialized.clear()
    assert history.list_threads()[0]["failed"] is False
    assert history.set_failed(tid, True) and history.list_threads()[0]["failed"] is True


def test_the_chat_page_boots_with_states_and_ships_the_list_code(tmp_path):
    app, client = _app(tmp_path)
    tid = _thread(app.state.ctx.chat_history)
    app.state.ctx.chat_history.set_failed(tid, True)
    assert client.get("/chat?agent=claude-code").status_code == 200
    common = (STATIC / "thread-list.js").read_text(encoding="utf-8")
    for needle in ("relTime", "dayGroup", "thread-dot", "thread-group", "setState"):
        assert needle in common, needle
    css = (STATIC / "thread-list.css").read_text(encoding="utf-8")
    assert ".thread-dot" in css and ".thread-group" in css
    for name in ("chat.js", "agents-chat.js"):
        source = (STATIC / name).read_text(encoding="utf-8")
        assert "labels: BC.listLabels(T)" in source, name
    assert "T.state_running" in common and "T.time_min" in common      # listLabels, the same words for whoever starts the list
