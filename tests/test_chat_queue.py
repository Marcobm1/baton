"""CH-02: messages written while an agent works wait in a queue on the server."""

import threading

import pytest
from fastapi.testclient import TestClient

from baton.chat_queue import QUEUE_MAX, PromptQueue, QueueError
from baton.i18n import strings
from test_agents_chat import create, env, finished, pending_permission, say, stream, wait  # noqa: F401
from test_agents_phase2 import _events, _make_app, _wait

ES = strings("es")


def post(env, cid, path, **body):  # noqa: F811
    return env["client"].post(f"/api/agents/{cid}/{path}", json=body, headers=env["headers"])


def users(chat):
    return [e.get("note") or e["text"] for e in chat.events if e["type"] == "user"]


def test_messages_sent_during_a_turn_wait_and_are_delivered_in_order(env):  # noqa: F811
    cid = create(env).json()["id"]
    chat = say(env, cid, "run first")
    permission = pending_permission(chat)

    # Two messages while the agent waits for an approval: both are queued, nothing starts.
    first = post(env, cid, "prompt", text="second message")
    assert first.status_code == 202 and first.json()["queued"] is True
    queued = post(env, cid, "prompt", text="third").json()["queue"]
    assert [q["text"] for q in queued["items"]] == ["second message", "third"] and queued["held"] is False
    assert users(chat) == ["run first"]
    # A queued message is text for the agent: the approval is still waiting for the owner.
    assert permission["id"] in chat.pending
    # A page that reloads, or the phone opening the same thread, joins the running agent:
    # it gets the queue back, and reads events from after the messages already saved.
    tid = env["client"].get(f"/api/agents/{cid}").json()["thread_id"]
    live = env["client"].get(f"/api/chat-threads/{tid}").json()["live"]
    assert live["id"] == cid and live["busy"] is True
    assert [q["text"] for q in live["queue"]["items"]] == ["second message", "third"]
    assert not [e for e in chat.events[live["after"]:] if e["type"] == "user"]
    assert '"live"' in env["client"].get(f"/chat?agent=opencode&thread={tid}").text

    assert post(env, cid, "permission", id=permission["id"], allow=True).status_code == 200
    wait(lambda: len(users(chat)) == 3)
    finished(chat)
    assert users(chat) == ["run first", "second message", "third"]
    assert chat.queue == [] and chat.queue_state()["items"] == [] and not chat.queue_state()["held"]

    events = stream(env, cid)
    answers = [e["text"] for e in events if e["type"] == "text"]
    assert "turn 2: second message (previous: run first" in "".join(answers)
    assert "turn 3: third (previous: second message" in "".join(answers)
    # The page was told about every change of the queue, ending with an empty one.
    snapshots = [[q["text"] for q in e["items"]] for e in events if e["type"] == "queue"]
    assert snapshots[0] == ["second message"] and snapshots[1] == ["second message", "third"] and snapshots[-1] == []

    # Saved history has each message where it was delivered, once.
    thread = env["client"].get(f"/api/chat-threads/{env['client'].get(f'/api/agents/{cid}').json()['thread_id']}").json()
    assert [m["content"] for m in thread["messages"] if m["role"] == "user"] == ["run first", "second message", "third"]
    assert [m["role"] for m in thread["messages"]] == ["user", "assistant"] * 3
    # Still joined while the agent is alive and idle; not once the conversation is closed.
    assert thread["live"]["busy"] is False and thread["live"]["after"] == len(chat.events)
    assert post(env, cid, "close").status_code == 200
    assert "live" not in env["client"].get(f"/api/chat-threads/{tid}").json()


def test_stop_holds_the_queue_until_the_owner_sends_one(env):  # noqa: F811
    cid = create(env).json()["id"]
    chat = say(env, cid, "write a.txt never")
    pending_permission(chat)
    one = post(env, cid, "prompt", text="one").json()["queue"]["items"][0]["id"]
    two = post(env, cid, "prompt", text="two").json()["queue"]["items"][1]["id"]

    stopped = post(env, cid, "cancel")
    assert stopped.status_code == 200 and stopped.json()["queue"]["held"] is True
    finished(chat)
    # The turn was stopped: nothing written for it fires by itself.
    assert users(chat) == ["write a.txt never"]
    assert chat.queue_state()["held"] is True and len(chat.queue) == 2
    assert not (env["scratch"] / "a.txt").exists()

    # Removing returns the text, which the page puts back in the composer to edit.
    removed = post(env, cid, f"queue/{two}/remove")
    assert removed.status_code == 200 and removed.json()["text"] == "two"
    assert [q["text"] for q in removed.json()["queue"]["items"]] == ["one"]

    # Sending one on purpose starts a turn and releases the hold.
    sent = post(env, cid, f"queue/{one}/send")
    assert sent.status_code == 200 and sent.json()["outcome"] == "started"
    wait(lambda: len(users(chat)) == 2)
    finished(chat)
    assert users(chat) == ["write a.txt never", "one"]
    assert chat.queue_state()["items"] == [] and not chat.queue_state()["held"]

    # An item that is no longer there, and an unknown action.
    gone = post(env, cid, f"queue/{one}/send")
    assert gone.status_code == 409 and ES["ag_err_queue_gone"] in gone.text
    assert post(env, cid, f"queue/{one}/explode").status_code == 404
    # The form token is required, as for every other change.
    assert env["client"].post(f"/api/agents/{cid}/queue/{one}/remove", json={}).status_code == 403


def test_send_now_interrupts_the_turn_and_delivers_that_message_first(env):  # noqa: F811
    cid = create(env).json()["id"]
    chat = say(env, cid, "write b.txt never")
    pending_permission(chat)
    post(env, cid, "prompt", text="later")
    urgent = post(env, cid, "prompt", text="urgent").json()["queue"]["items"][1]["id"]

    sent = post(env, cid, f"queue/{urgent}/send")
    assert sent.status_code == 200 and sent.json()["outcome"] == "interrupting"
    wait(lambda: len(users(chat)) == 3)
    finished(chat)
    # The chosen message jumps the queue; the rest follow because the owner resumed it.
    assert users(chat) == ["write b.txt never", "urgent", "later"]
    assert not (env["scratch"] / "b.txt").exists()
    outcomes = [e["outcome"] for e in chat.events if e["type"] == "permission_done"]
    assert outcomes == ["cancelled"]


def test_the_queue_has_a_limit_and_closing_empties_it(env):  # noqa: F811
    cid = create(env).json()["id"]
    chat = say(env, cid, "write c.txt never")
    pending_permission(chat)
    for i in range(QUEUE_MAX):
        assert post(env, cid, "prompt", text=f"m{i}").json()["queued"] is True
    full = post(env, cid, "prompt", text="one too many")
    assert full.status_code == 409 and ES["ag_err_queue_full"] in full.text
    assert len(chat.queue) == QUEUE_MAX

    assert post(env, cid, "close").status_code == 200
    wait(lambda: not chat.busy)
    assert chat.queue == [] and users(chat) == ["write c.txt never"]


def test_codex_takes_send_now_into_the_running_turn(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": client.get("/chat?agent=codex").text.split('data-csrf="')[1].split('"')[0]}
        cid = client.post("/api/agents", json={"agent": "codex", "model": "gpt-6.2-sol", "effort": "high",
                                               "folder": "scratch", "mode": "host"}, headers=headers).json()["id"]
        chat = app.state.agent_chats.get(cid)
        client.post(f"/api/agents/{cid}/prompt", json={"text": "run echo hi"}, headers=headers)
        _wait(lambda: bool(chat.pending))
        item = client.post(f"/api/agents/{cid}/prompt", json={"text": "also check the tests"},
                           headers=headers).json()["queue"]["items"][0]["id"]

        sent = client.post(f"/api/agents/{cid}/queue/{item}/send", json={}, headers=headers)
        assert sent.status_code == 200 and sent.json()["outcome"] == "steered"
        # The turn was not interrupted: the approval is still there, and the queue is empty.
        assert chat.busy and chat.pending and chat.queue == []
        steered = [e for e in chat.events if e["type"] == "user" and e.get("steered")]
        assert [e["text"] for e in steered] == ["also check the tests"]

        client.post(f"/api/agents/{cid}/permission", json={"id": next(iter(chat.pending)), "allow": True}, headers=headers)
        _wait(lambda: not chat.busy)
        text = "".join(e["text"] for e in chat.events if e["type"] == "text")
        assert text == "Executed: echo hi. Steered: also check the tests."
        assert (scratch / "accepted.txt").exists()

        # History (saved as the page reads the events): the steered message sits inside its turn.
        _events(client, cid)
        thread = client.get(f"/api/chat-threads/{client.get(f'/api/agents/{cid}').json()['thread_id']}").json()
        assert [(m["role"], m["content"]) for m in thread["messages"] if m["role"] == "user"] == [
            ("user", "run echo hi"), ("user", "also check the tests")]
        assert thread["messages"][-1]["role"] == "assistant"

        # With no turn to join, Codex refuses and Baton falls back to starting one.
        assert chat.steer("nobody is listening") is False


def _old_claude(app):
    """A Claude Code that knows neither `priority` nor `background_tasks` (AO-11)."""
    chats = app.state.agent_chats
    command = chats.claude_command
    chats.claude_command = lambda model, effort, resume: command(model, effort, resume) + ["--old-cli"]


def test_claude_code_send_now_interrupts_and_continues(tmp_path, monkeypatch):
    # An older Claude Code refuses the probe: "Send now" interrupts, as before AO-11.
    app, scratch = _make_app(tmp_path, monkeypatch)
    _old_claude(app)
    (scratch).mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": client.get("/chat?agent=claude-code").text.split('data-csrf="')[1].split('"')[0]}
        cid = client.post("/api/agents", json={"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "high",
                                               "folder": "scratch", "mode": "host"}, headers=headers).json()["id"]
        chat = app.state.agent_chats.get(cid)
        client.post(f"/api/agents/{cid}/prompt", json={"text": "write no.txt body"}, headers=headers)
        _wait(lambda: bool(chat.pending))
        item = client.post(f"/api/agents/{cid}/prompt", json={"text": "remember kiwi"},
                           headers=headers).json()["queue"]["items"][0]["id"]
        sent = client.post(f"/api/agents/{cid}/queue/{item}/send", json={}, headers=headers)
        assert sent.json()["outcome"] == "interrupting"
        _wait(lambda: len(users(chat)) == 2)
        _wait(lambda: not chat.busy)
        assert users(chat) == ["write no.txt body", "remember kiwi"]
        assert not [e for e in chat.events if e["type"] == "error"]   # the interrupt is not an error
        assert not (scratch / "no.txt").exists()
        assert "kiwi" in "".join(e["text"] for e in chat.events if e["type"] == "text")


class _Bare(PromptQueue):
    """The queue rules alone, without an agent behind them."""

    def __init__(self):
        self.cond = threading.Condition()
        self.events, self.busy, self.alive, self.turns, self.cancelled = [], False, True, [], 0
        self._queue_init()

    def emit(self, kind, /, **data):
        self.events.append({"type": kind, **data})

    def prompt(self, text, note=""):
        with self.cond:
            if self.busy:
                error = RuntimeError("busy")
                error.key = "ag_err_busy"
                raise error
            self.busy = True
        self.emit("user", text=text)
        self.turns.append(text)

    def _turn(self, text):
        self.turns.append(text)

    def cancel(self):
        self.cancelled += 1

    def end(self, kind="done", **data):
        self.emit(kind, **data)
        self._finish_turn()


def test_a_turn_that_ends_badly_holds_the_queue():
    for ending in ({"kind": "error", "text": "boom"}, {"kind": "done", "reason": "cancelled"}):
        chat = _Bare()
        assert chat.submit("first") == "started" and chat.submit("next") == "queued"
        chat.end(**ending)
        assert chat.turns == ["first"] and chat.busy is False
        assert chat.queue_state()["held"] is True

    chat = _Bare()
    chat.submit("first")
    chat.submit("next")
    chat.end(reason="end_turn")
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.daemon:
            thread.join(timeout=2)
    # A clean end hands over to the queue without ever looking idle.
    assert chat.turns == ["first", "next"] and chat.busy is True and chat.queue == []


def test_send_now_that_arrives_as_the_stopped_turn_ends_starts_one():
    """He presses Stop and then "Send now": the turn may end while the second press is being read."""
    chat = _Bare()
    chat.submit("first")
    chat.submit("next")
    chat.user_stop()
    (waiting,) = chat.queue

    def ends_meanwhile(text):
        chat.end(reason="cancelled")
        return False

    chat.steer = ends_meanwhile
    assert chat.queue_send_now(waiting["id"]) == "started"
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.daemon:
            thread.join(timeout=2)
    assert chat.turns == ["first", "next"] and chat.queue == [] and chat.busy and not chat.queue_state()["held"]


def test_a_closed_chat_takes_nothing():
    chat = _Bare()
    chat.alive = False
    with pytest.raises(QueueError) as refused:
        chat.submit("hello")
    assert refused.value.key == "ag_err_closed"


@pytest.mark.parametrize("agent", ["opencode", "claude-code", "codex"])
def test_a_stop_that_comes_before_the_agent_has_the_message_is_not_lost(agent, env, tmp_path, monkeypatch):  # noqa: F811
    # The picture of the files goes first, and in a big repository it takes a while: Stop was forgotten when the turn
    # began after it, and the whole turn ran (seen as a flaky wait of test_hx78_outside in CI).
    if agent == "opencode":
        app, client, headers = env["client"].app, env["client"], env["headers"]
        cid = create(env).json()["id"]
    else:
        app, scratch = _make_app(tmp_path / "other", monkeypatch)
        scratch.mkdir(parents=True)
        client = TestClient(app)
        headers = {"X-Baton-CSRF": client.get("/chat?agent=" + agent).text.split('data-csrf="')[1].split('"')[0]}
        model = {"claude-code": "claude-sonnet-4-6", "codex": "gpt-6.2-sol"}[agent]
        cid = client.post("/api/agents", headers=headers, json={"agent": agent, "model": model, "effort": "low", "folder": "scratch", "mode": "host"}).json()["id"]
    pictures, taken, go = app.state.ctx.checkpoints, threading.Event(), threading.Event()
    begin = pictures.begin
    monkeypatch.setattr(pictures, "begin", lambda *a: (taken.set(), go.wait(20), begin(*a))[2])
    chat = app.state.agent_chats.get(cid)
    assert client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "first of all"}).status_code == 202
    assert taken.wait(10) and chat.busy
    assert client.post(f"/api/agents/{cid}/cancel", headers=headers).status_code == 200
    go.set()
    _wait(lambda: not chat.busy)
    assert [e["reason"] for e in chat.events if e["type"] == "done"] == ["cancelled"] and not [e for e in chat.events if e["type"] in ("text", "tool", "error")]
    # That stop was of that turn: the next one runs whole.
    assert client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "and now"}).status_code == 202
    _wait(lambda: not chat.busy)
    assert [e["type"] for e in chat.events if e["type"] == "text"] and [e["reason"] for e in chat.events if e["type"] == "done"][-1] != "cancelled"
    app.state.agent_chats.close(cid)
