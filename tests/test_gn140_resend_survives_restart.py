"""GN-140: "send at reset" survives a Huo restart.

Each test builds the app, schedules a send, shuts the app down (the shutdown a self-update
does) and builds a second app on the same data folder. The reset time is passed to
`run_due` as `now`, so nothing waits on the clock."""
import time
from pathlib import Path

from fastapi.testclient import TestClient

from baton import chat_limit, chat_resend, db, web
from test_agents_phase2 import _events, _make_app, _wait

BODY = {"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low", "folder": "scratch", "mode": "confirm"}


def _schedule(tmp_path, monkeypatch, body=None, *, wrote_after=False):
    """App #1: a chat hits the limit, the owner asks "send at reset", the app shuts down.
    Returns (thread id, reset time)."""
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    at = int(time.time()) + 3600
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        made = client.post("/api/agents", headers=headers, json=body or BODY).json()
        client.post(f"/api/agents/{made['id']}/prompt", headers=headers, json={"text": "fix it"})
        chat = app.state.agent_chats.get(made["id"])
        _wait(lambda: not chat.busy)
        _events(client, made["id"])                       # the stream's end saves the turn and the session id
        chat.emit("error", text=f"Claude AI usage limit reached|{at}", limit=True)
        r = client.post(f"/api/agents/{made['id']}/resend", headers=headers)
        assert r.status_code == 202, r.text
        tid = client.get(f"/api/agents/{made['id']}").json()["thread_id"]
        rows = db.list_chat_resends(app.state.ctx.settings.data_dir)
        assert [(x["thread_id"], x["send_at"], x["note"]) for x in rows] == [(tid, at, "fix it")]
    return tid, at


def _users(ctx, tid):
    return [m["content"] for m in ctx.chat_history.get_thread(tid)["messages"] if m["role"] == "user"]


def test_after_a_restart_the_chat_resumes_and_sends_at_the_reset_time(tmp_path, monkeypatch):
    tid, at = _schedule(tmp_path, monkeypatch)
    app, _ = _make_app(tmp_path, monkeypatch)             # the restarted Huo: no open chats, no timers
    with TestClient(app):
        ctx = app.state.ctx
        assert ctx.agent_chats.open_chats() == []
        # Before the reset (and its margin) nothing happens, and the row stays.
        assert chat_resend.run_due(ctx, now=at + chat_limit.SEND_MARGIN_S - 1) == []
        assert len(db.list_chat_resends(ctx.settings.data_dir)) == 1
        assert chat_resend.run_due(ctx, now=at + chat_limit.SEND_MARGIN_S + 1) == [(tid, "sent")]
        chat = ctx.agent_chats.for_thread(tid)
        assert chat is not None
        _wait(lambda: not chat.busy)
        users = [e for e in chat.events if e["type"] == "user"]
        assert [u["note"] for u in users] == ["fix it"] and users[0]["resent"] is True
        assert chat.resume_id                              # it was the saved session, not a fresh chat
        assert _users(ctx, tid) == ["fix it", "fix it"]
        # Used once: the row is gone and a second tick sends nothing.
        assert db.list_chat_resends(ctx.settings.data_dir) == []
        assert chat_resend.run_due(ctx, now=at + 999) == []


def test_after_a_restart_nothing_is_sent_if_the_owner_wrote_since(tmp_path, monkeypatch):
    tid, at = _schedule(tmp_path, monkeypatch)
    app, _ = _make_app(tmp_path, monkeypatch)
    with TestClient(app):
        ctx = app.state.ctx
        ctx.chat_history.append_message(tid, "user", "never mind, do something else")   # e.g. from another device
        assert chat_resend.run_due(ctx, now=at + 60) == [(tid, "skipped")]
        assert ctx.agent_chats.open_chats() == []
        assert _users(ctx, tid) == ["fix it", "never mind, do something else"]
        assert db.list_chat_resends(ctx.settings.data_dir) == []


def test_a_chat_that_cannot_resume_drops_the_send_and_the_card_stays_in_the_thread(tmp_path, monkeypatch):
    tid, at = _schedule(tmp_path, monkeypatch)
    app, _ = _make_app(tmp_path, monkeypatch)
    with TestClient(app):
        ctx = app.state.ctx
        # The session is gone (e.g. an OpenCode thread has none): nothing can be resumed.
        with db.connect(ctx.settings.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET session_id = '' WHERE id = ?", (tid,))
        assert chat_resend.run_due(ctx, now=at + 60) == [(tid, "dropped")]
        assert ctx.agent_chats.open_chats() == [] and db.list_chat_resends(ctx.settings.data_dir) == []
        assert _users(ctx, tid) == ["fix it"]               # nothing was sent


def test_a_live_chat_keeps_its_own_timer_and_cancelling_forgets_the_saved_send(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    at = int(time.time()) + 3600
    with TestClient(app) as client:
        ctx = app.state.ctx
        headers = {"X-Baton-CSRF": ctx.csrf_token}
        cid = client.post("/api/agents", headers=headers, json=BODY).json()["id"]
        client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "fix it"})
        chat = ctx.agent_chats.get(cid)
        _wait(lambda: not chat.busy)
        chat.emit("error", text=f"Claude AI usage limit reached|{at}", limit=True)
        assert client.post(f"/api/agents/{cid}/resend", headers=headers).status_code == 202
        # Still up: the open conversation's timer sends, so the tick leaves the row alone.
        assert chat_resend.run_due(ctx, now=at + 999) == []
        assert len(db.list_chat_resends(ctx.settings.data_dir)) == 1
        assert client.post(f"/api/agents/{cid}/resend/cancel", headers=headers).json() == {"cancelled": True}
        assert db.list_chat_resends(ctx.settings.data_dir) == []


def test_the_minute_tick_runs_the_saved_sends():
    source = Path(web.__file__).read_text(encoding="utf-8")
    assert "chat_resend.run_due(ctx)" in source
