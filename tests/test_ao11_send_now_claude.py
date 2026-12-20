"""AO-11: "Send now" gives a Claude chat the message without cutting the turn.

The fake Claude acts as Claude Code 2.1.330 did live on 2026-12-20: a message written
with `priority: "next"` waits for the next model request, `background_tasks` moves a
running shell command, `--replay-user-messages` echoes a message with its uuid when it is
taken, and a message that waited survives an interrupt and runs right after.
"""

from fastapi.testclient import TestClient

from baton.chat_claude import claude_chat_command
from test_agents_phase2 import _events, _make_app, _wait


def _start(tmp_path, monkeypatch, *extra: str):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    if extra:
        chats = app.state.agent_chats
        command = chats.claude_command
        chats.claude_command = lambda model, effort, resume: command(model, effort, resume) + list(extra)
    return app, scratch


def _open(client, app):
    headers = {"X-Baton-CSRF": client.get("/chat?agent=claude-code").text.split('data-csrf="')[1].split('"')[0]}
    cid = client.post("/api/agents", json={"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "high",
                                           "folder": "scratch", "mode": "host"}, headers=headers).json()["id"]
    return headers, cid, app.state.agent_chats.get(cid)


def _queue(client, headers, cid, text):
    return client.post(f"/api/agents/{cid}/prompt", json={"text": text}, headers=headers).json()["queue"]["items"][0]["id"]


def _running_shell(chat):
    return any(t["name"] == "Bash" and t["status"] == "in_progress" for t in chat.tools.values())


def _kinds(chat, kind):
    return [e for e in chat.events if e["type"] == kind]


def _text(chat):
    return "".join(e["text"] for e in _kinds(chat, "text"))


def test_the_real_command_asks_for_the_echo():
    assert "--replay-user-messages" in claude_chat_command("m", binary="/usr/bin/claude")
    assert "--replay-user-messages" in claude_chat_command("m", binary="claude", mode="full")


def test_a_running_command_moves_to_the_background_and_the_turn_goes_on(tmp_path, monkeypatch):
    app, _ = _start(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers, cid, chat = _open(client, app)
        chat.background_after = 0.2
        client.post(f"/api/agents/{cid}/prompt", json={"text": "slow npm run build"}, headers=headers)
        _wait(lambda: _running_shell(chat))
        item = _queue(client, headers, cid, "check the tests")

        sent = client.post(f"/api/agents/{cid}/queue/{item}/send", json={}, headers=headers)
        assert sent.json()["outcome"] == "steered"
        assert chat.queue == []
        _wait(lambda: not chat.busy)

        # One turn, not cut: the command went to the background and the message was answered in it.
        assert [e.get("reason") for e in _kinds(chat, "done")] == ["end_turn"]
        assert not _kinds(chat, "error")
        assert _text(chat) == "Command running in the background. Also: check the tests."
        assert [e["text"] for e in _kinds(chat, "user") if e.get("steered")] == ["check the tests"]
        assert not chat.queue_held

        # Saved history: the message sits inside the turn it joined.
        _events(client, cid)
        thread = client.get(f"/api/chat-threads/{client.get(f'/api/agents/{cid}').json()['thread_id']}").json()
        assert [m["content"] for m in thread["messages"] if m["role"] == "user"] == [
            "slow npm run build", "check the tests"]


def test_a_message_waits_for_an_approval_without_cutting_the_turn(tmp_path, monkeypatch):
    app, scratch = _start(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers, cid, chat = _open(client, app)
        client.post(f"/api/agents/{cid}/prompt", json={"text": "write yes.txt body"}, headers=headers)
        _wait(lambda: bool(chat.pending))
        item = _queue(client, headers, cid, "check the tests")

        assert client.post(f"/api/agents/{cid}/queue/{item}/send", json={}, headers=headers).json()["outcome"] == "steered"
        # Nothing was interrupted: the approval still waits for the owner.
        assert chat.busy and chat.pending

        client.post(f"/api/agents/{cid}/permission", json={"id": next(iter(chat.pending)), "allow": True},
                    headers=headers)
        _wait(lambda: not chat.busy)
        assert (scratch / "yes.txt").exists()
        assert _text(chat) == "Written. Also: check the tests."
        assert [e.get("reason") for e in _kinds(chat, "done")] == ["end_turn"]


def test_a_refused_background_request_interrupts_and_the_message_still_runs(tmp_path, monkeypatch):
    app, _ = _start(tmp_path, monkeypatch, "--refuse-background")
    with TestClient(app) as client:
        headers, cid, chat = _open(client, app)
        chat.background_after = 0.2
        client.post(f"/api/agents/{cid}/prompt", json={"text": "slow npm run build"}, headers=headers)
        _wait(lambda: _running_shell(chat))
        item = _queue(client, headers, cid, "check the tests")

        assert client.post(f"/api/agents/{cid}/queue/{item}/send", json={}, headers=headers).json()["outcome"] == "steered"
        _wait(lambda: not chat.busy)

        # The command was cut, Claude answered the message right after, and that is one
        # turn for Baton: no error for the cut, no hold on the queue.
        assert [t["status"] for t in chat.tools.values() if t["name"] == "Bash"] == ["failed"]
        assert "Echo: check the tests" in _text(chat)
        assert not _kinds(chat, "error")
        assert [e.get("reason") for e in _kinds(chat, "done")] == ["end_turn"]
        assert not chat.queue_held


def test_stop_withdraws_a_message_claude_has_not_taken(tmp_path, monkeypatch):
    app, _ = _start(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers, cid, chat = _open(client, app)
        chat.background_after = 60      # the command keeps the message waiting
        client.post(f"/api/agents/{cid}/prompt", json={"text": "slow npm run build"}, headers=headers)
        _wait(lambda: _running_shell(chat))
        item = _queue(client, headers, cid, "check the tests")
        assert client.post(f"/api/agents/{cid}/queue/{item}/send", json={}, headers=headers).json()["outcome"] == "steered"

        client.post(f"/api/agents/{cid}/cancel", json={}, headers=headers)
        _wait(lambda: not chat.busy)
        assert [e.get("reason") for e in _kinds(chat, "done")] == ["cancelled"]
        assert "check the tests" not in _text(chat)

        # The next message is a turn of its own, with nothing left over from the old one.
        client.post(f"/api/agents/{cid}/prompt", json={"text": "hello"}, headers=headers)
        _wait(lambda: len(_kinds(chat, "done")) == 2)
        _wait(lambda: not chat.busy)
        assert _text(chat).endswith("Echo: hello")
        assert "check the tests" not in _text(chat)


def test_an_older_claude_is_asked_once(tmp_path, monkeypatch):
    app, _ = _start(tmp_path, monkeypatch, "--old-cli")
    with TestClient(app) as client:
        _headers, _cid, chat = _open(client, app)
        chat.busy = True                # as during a turn
        chat._turn_open = True
        assert chat.steer("one") is False and chat._can_steer is False
        assert chat.steer("two") is False
        chat.busy = chat._turn_open = False
