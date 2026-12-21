"""CH-05: a goal keeps the agent going, with a cap and every way out."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from baton import chat_goal, quotas
from baton.chat_goal import GoalState
from baton.chat_queue import PromptQueue
from baton.config import Settings
from test_agents_phase2 import _events, _make_app, _wait
from test_chat_plan import start
from test_work_folders import env  # noqa: F401  (a chat with the fake ACP agent)

MODEL = "local-inkling/inkling-2-mini"


def goal(client, headers, cid, text, cap=3, status=202):
    r = client.post(f"/api/agents/{cid}/prompt", json={"text": text, "goal": cap}, headers=headers)
    assert r.status_code == status, r.text
    return r.json()


def new_chat(env):  # noqa: F811
    client, app, headers = env["client"], env["app"], env["headers"]
    cid = start(client, headers, "opencode", MODEL)["id"]
    return client, app, headers, cid, app.state.agent_chats.get(cid)


def automatic(events):
    return [(e["n"], e["max"]) for e in events if e["type"] == "user" and e.get("goal") == "continue"]


def ended(events):
    return [(e["reason"], e["detail"]) for e in events if e["type"] == "goal" and e["state"] == "ended"]


def test_what_counts_as_the_agent_declaring_the_goal():
    assert chat_goal.verdict("All tests pass.\n\nGOAL-DONE") == ("done", "")
    assert chat_goal.verdict("Done.\n**GOAL-DONE**\n\n") == ("done", "")
    assert chat_goal.verdict("- `goal-done`.") == ("done", "")
    assert chat_goal.verdict("x\nGOAL-BLOCKED: I need the API key.\n") == ("blocked", "I need the API key")
    assert chat_goal.verdict("> GOAL-BLOCKED - which branch?") == ("blocked", "which branch?")
    # The last declaration wins, and talking about the markers declares nothing.
    assert chat_goal.verdict("GOAL-BLOCKED: x\nSolved it after all.\nGOAL-DONE") == ("done", "")
    assert chat_goal.verdict("I will write GOAL-DONE when it is met.\nStill working.") == ("", "")
    assert chat_goal.verdict("end with a line: GOAL-BLOCKED: <what you need>") == ("", "")
    assert chat_goal.verdict("GOAL-DONE soon") == ("", "") and chat_goal.verdict("") == ("", "")
    # The rules the agent gets, echoed back whole, declare nothing either.
    assert chat_goal.verdict(chat_goal.with_rules("Fix it", 3) + "\n" + chat_goal.continue_text(1, 3)) == ("", "")
    assert [chat_goal.turns(v) for v in (1, 10, 0, 11, -1, True, "3", 2.0, None)] == [1, 10, 0, 0, 0, 0, 0, 0, 0]
    assert "last automatic message" in chat_goal.continue_text(3, 3)
    assert "is not a reason to write GOAL-BLOCKED." in chat_goal.continue_text(3, 3)
    assert "last automatic message" not in chat_goal.continue_text(2, 3)


def test_the_cap_is_respected_and_every_automatic_message_is_counted_and_shown(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)
    made = goal(client, headers, cid, "Ordena la carpeta", cap=3)
    # (The fake answers at once, so some automatic messages may already be counted.)
    assert {**made["goal"], "used": 0, "state": "active", "reason": "", "detail": ""} == {
        "objective": "Ordena la carpeta", "max": 3, "used": 0, "state": "active", "reason": "", "detail": "",
        "check": "", "checking": False, "result": None}
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    users = [e for e in events if e["type"] == "user"]
    # His message (shown as he wrote it, sent with the rules), then exactly three automatic ones.
    assert users[0]["note"] == "Ordena la carpeta" and users[0]["goal"] == "start"
    assert "<goal-rules>" in users[0]["text"] and "up to 3 time(s)" in users[0]["text"]
    assert automatic(events) == [(1, 3), (2, 3), (3, 3)] and len(users) == 4
    assert "automatic message 2 of 3" in users[2]["text"] and "last automatic message" in users[3]["text"]
    assert [e["used"] for e in events if e["type"] == "goal" and e["state"] == "active"] == [0, 1, 2, 3]
    assert ended(events) == [("cap", "3")]
    # Four turns reached the agent, not five. It echoed the rules back, which declares nothing.
    answers = "".join(e["text"] for e in events if e["type"] == "text")
    assert "turn 4:" in answers and "turn 5:" not in answers
    assert chat.alive and not chat.busy and chat.goal["state"] == "ended"
    info = client.get(f"/api/agents/{cid}").json()
    assert info["goal"]["reason"] == "cap"
    # Saved so a reload reads the same: his goal, each automatic message, and why it ended.
    thread = client.get(f"/api/chat-threads/{info['thread_id']}").json()
    assert [(m["role"], m["meta"], m["content"]) for m in thread["messages"] if m["role"] != "assistant"] == [
        ("user", "goal", "Ordena la carpeta"), ("user", "goal-continue", "1/3"), ("user", "goal-continue", "2/3"),
        ("user", "goal-continue", "3/3"), ("system", "goal-end", "cap 3")]
    assert [m["role"] for m in thread["messages"]].count("assistant") == 4
    # An ordinary message afterwards is ordinary: nothing automatic follows it.
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": "gracias"}, headers=headers).status_code == 202
    _wait(lambda: not chat.busy)
    assert len(automatic(_events(client, cid))) == 3
    page = client.get("/chat?agent=opencode").text
    assert 'data-cc-chip="goal"' in page and "data-goal hidden" in page and '"goal_end_btn": "Terminar objetivo"' in page


def test_the_agent_ends_the_goal_by_declaring_it_done_or_blocked(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)
    goal(client, headers, cid, "finish in 2 turns", cap=5)
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    assert automatic(events) == [(1, 5)] and ended(events) == [("done", "")]
    goal(client, headers, cid, "blocked in 1 turn", cap=5)
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    assert len(automatic(events)) == 1 and ended(events)[-1] == ("blocked", "need the API key")


def test_what_the_owner_does_ends_the_goal_and_goes_first(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)

    def allow():
        client.post(f"/api/agents/{cid}/permission", json={"id": next(iter(chat.pending)), "allow": True},
                    headers=headers)

    # 1. He writes while the goal's turn is running (waiting for his approval).
    goal(client, headers, cid, "run echo uno", cap=5)
    _wait(lambda: chat.pending)
    # A goal is never queued behind a turn; an ordinary message is, and ends the goal there.
    busy = client.post(f"/api/agents/{cid}/prompt", json={"text": "otro objetivo", "goal": 3}, headers=headers)
    assert busy.status_code == 409 and "agente libre" in busy.json()["detail"]
    assert chat.goal["state"] == "active"
    queued = client.post(f"/api/agents/{cid}/prompt", json={"text": "espera, mejor esto"}, headers=headers).json()
    assert queued["queued"] is True and queued["goal"]["reason"] == "message"
    allow()
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    assert automatic(events) == [] and ended(events) == [("message", "")]
    assert [e["note"] for e in events if e["type"] == "user"] == ["run echo uno", "espera, mejor esto"]

    # 2. He presses Stop.
    goal(client, headers, cid, "run echo dos", cap=5)
    _wait(lambda: chat.pending)
    assert client.post(f"/api/agents/{cid}/cancel", headers=headers).status_code == 200
    _wait(lambda: not chat.busy)
    assert ended(_events(client, cid))[-1] == ("stopped", "") and automatic(_events(client, cid)) == []

    # 3. He ends the goal: the turn that is running finishes, and nothing follows it.
    goal(client, headers, cid, "run echo tres", cap=5)
    _wait(lambda: chat.pending)
    assert client.post(f"/api/agents/{cid}/goal/stop").status_code == 403         # the page's token, as always
    stopped = client.post(f"/api/agents/{cid}/goal/stop", headers=headers).json()
    assert stopped["goal"]["reason"] == "ended" and stopped["busy"] is True
    allow()
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    assert automatic(events) == [] and ended(events)[-1] == ("ended", "")
    assert "Command once." in "".join(e["text"] for e in events if e["type"] == "text")

    # 4. An approval he answers does not stop it: the next automatic message follows.
    goal(client, headers, cid, "run echo cuatro", cap=1)
    _wait(lambda: chat.pending)
    allow()
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    assert automatic(events) == [(1, 1)] and ended(events)[-1] == ("cap", "1")


def test_an_unanswered_approval_low_quota_or_a_closed_chat_stop_it(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)
    # Nobody answers the approval until it times out: nobody is there, so the goal stops.
    chat.permission_timeout = 0.3
    goal(client, headers, cid, "run echo solo", cap=5)
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    assert [e["outcome"] for e in events if e["type"] == "permission_done"] == ["timeout"]
    assert automatic(events) == [] and ended(events) == [("approval", "")]

    # The quota window is nearly used up: stop. Not knowing it does not stop the goal.
    seen = []
    chat.goal_quota = lambda: seen.append(1) or 7.4
    goal(client, headers, cid, "sigue", cap=5)
    _wait(lambda: not chat.busy)
    assert automatic(_events(client, cid)) == [] and ended(_events(client, cid))[-1] == ("quota", "7") and seen
    chat.goal_quota = lambda: 1 / 0
    goal(client, headers, cid, "sigue", cap=1)
    _wait(lambda: not chat.busy)
    assert automatic(_events(client, cid)) == [(1, 1)] and ended(_events(client, cid))[-1] == ("cap", "1")
    chat.goal_quota = lambda: 10.0             # exactly at the threshold still goes on
    goal(client, headers, cid, "sigue", cap=1)
    _wait(lambda: not chat.busy)
    assert len(automatic(_events(client, cid))) == 2

    # Closed while a goal's turn runs: nothing is sent afterwards.
    chat.permission_timeout = 600
    goal(client, headers, cid, "run echo cierre", cap=5)
    _wait(lambda: chat.pending)
    assert client.post(f"/api/agents/{cid}/close", headers=headers).status_code == 200
    _wait(lambda: not chat.busy)
    kinds = [e["type"] for e in chat.events]
    assert "user" not in kinds[kinds.index("closed"):] and chat.goal["state"] == "ended"
    assert len(automatic(chat.events)) == 2


def test_a_goal_needs_a_message_and_a_cap_from_1_to_10(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)
    for bad in (11, -1, "3", True, 2.5):
        r = client.post(f"/api/agents/{cid}/prompt", json={"text": "x", "goal": bad}, headers=headers)
        assert r.status_code == 400 and "1 a 10" in r.json()["detail"], bad
    r = client.post(f"/api/agents/{cid}/prompt", json={"text": "  ", "goal": 3, "documents": [
        {"name": "a.txt", "kind": "text", "text": "hola"}]}, headers=headers)
    assert r.status_code == 400 and "Escribe el objetivo" in r.json()["detail"]
    assert chat.goal is None and not chat.busy and not chat.events
    # `goal: 0` or none is an ordinary message.
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": "hola", "goal": 0}, headers=headers).status_code == 202
    _wait(lambda: not chat.busy)
    assert chat.goal is None and automatic(_events(client, cid)) == []


@pytest.mark.parametrize("agent,model", [("claude-code", "claude-sonnet-4-6"), ("codex", "gpt-6.2-sol")])
def test_claude_code_and_codex_follow_the_same_loop(tmp_path, monkeypatch, agent, model):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        cid = start(client, headers, agent, model)["id"]
        chat = app.state.agent_chats.get(cid)
        goal(client, headers, cid, "hola", cap=2)
        _wait(lambda: not chat.busy)
        events = _events(client, cid)
        assert automatic(events) == [(1, 2), (2, 2)] and ended(events) == [("cap", "2")]
        assert [e.get("goal") for e in events if e["type"] == "user"] == ["start", "continue", "continue"]
        assert len([e for e in events if e["type"] == "done"]) == 3


def test_approval_timeout_is_recorded_before_the_agent_can_finish_the_turn(tmp_path, monkeypatch, env):  # noqa: F811
    # GN-77: if the timer thread sends the denial to the agent before emitting
    # `permission_done`, a fast agent reply can reach `_finish_turn()` first and
    # launch one more automatic turn. Delay right after the pipe write to make
    # that race deterministic on all three transports.
    def run_case(client, headers, cid, chat, is_claude=False):
        chat.permission_timeout = 0.1
        if is_claude:
            orig_send = chat.client.send

            def slow_send(msg):
                orig_send(msg)
                if msg.get("type") == "control_response":
                    time.sleep(0.2)

            chat.client.send = slow_send
        else:
            orig_respond = chat.client.respond

            def slow_respond(*args, **kwargs):
                orig_respond(*args, **kwargs)
                time.sleep(0.2)

            chat.client.respond = slow_respond

        goal(client, headers, cid, "run echo solo", cap=5)
        _wait(lambda: not chat.busy)
        events = _events(client, cid)
        kinds = [e["type"] for e in events]
        assert [e["outcome"] for e in events if e["type"] == "permission_done"] == ["timeout"]
        assert kinds.index("permission") < kinds.index("permission_done") < kinds.index("done")
        assert automatic(events) == [] and ended(events) == [("approval", "")]

    client, app, headers, cid, chat = new_chat(env)
    run_case(client, headers, cid, chat)

    app2, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app2) as client2:
        headers2 = {"X-Baton-CSRF": app2.state.ctx.csrf_token}
        for agent, model in (("claude-code", "claude-sonnet-4-6"), ("codex", "gpt-6.2-sol")):
            cid2 = start(client2, headers2, agent, model)["id"]
            run_case(client2, headers2, cid2, app2.state.agent_chats.get(cid2), is_claude=(agent == "claude-code"))


def test_the_owners_real_codex_quota_never_reaches_a_test(tmp_path):
    # GN-98: the app above uses the default Codex home, which on the owner's PC holds
    # his real logs; under 10 % left, the Codex goal stopped with "quota" before any turn.
    assert quotas.codex_windows(Settings().codex_home) == []
    assert not [v for v in quotas.all_windows(tmp_path, Settings().codex_home) if v["provider"] == "codex"]
    # A Codex home a test writes itself is still read.
    (tmp_path / "sessions").mkdir()
    (tmp_path / "sessions" / "a.jsonl").write_text(
        '{"timestamp": "2026-12-02T10:00:00Z", "payload": {"rate_limits": '
        '{"primary": {"used_percent": 95, "window_minutes": 300}}}}\n', encoding="utf-8")
    assert [(w.kind, w.used) for w in quotas.codex_windows(tmp_path)] == [("5h", 95.0)]


def test_a_turn_that_went_wrong_never_continues_and_the_owner_always_goes_first():
    class Chat(PromptQueue, GoalState):
        def __init__(self):
            self.cond, self.events, self.pending = threading.Condition(), [], {}
            self.busy = self.alive = True
            self._queue_init()
            self._goal_init()
            self.goal = {"objective": "x", "max": 3, "used": 0, "state": "active", "reason": "", "detail": ""}

        def emit(self, kind, /, **data):
            self.events.append({"type": kind, **data})

    def after(*events, owner_waiting=False, **changes):
        chat = Chat()
        chat.events = [{"type": "user", "text": "x"}, *events]
        for key, value in changes.items():
            setattr(chat, key, value)
        with chat.cond:
            item = chat._goal_after_turn(owner_waiting)
        return item, chat.goal["reason"]

    done = {"type": "done", "reason": "end_turn"}
    item, reason = after({"type": "text", "text": "working"}, done)
    assert item["flags"] == {"goal": "continue", "n": 1, "max": 3} and item["note"] == "1/3" and reason == ""
    assert after({"type": "error", "text": "boom"}) == (None, "error")
    assert after({"type": "text", "text": "GOAL-DONE"}, {"type": "error", "text": "boom"}) == (None, "error")
    assert after({"type": "done", "reason": "cancelled"}) == (None, "error")
    assert after() == (None, "error")                                   # no end of turn seen at all
    assert after(done, owner_waiting=True) == (None, "message")
    assert after(done, pending={"p": object()}) == (None, "approval")   # never sent while an approval waits
    assert after(done, alive=False) == (None, "closed")
    # Only the turn that just ended counts: an older "done" declaration is not this turn's.
    old = [{"type": "text", "text": "GOAL-DONE"}, done, {"type": "user", "text": "more"}]
    chat = Chat()
    chat.events = old + [{"type": "text", "text": "still going"}, done]
    with chat.cond:
        assert chat._goal_after_turn(False) is not None


def test_a_goal_whose_first_turn_ends_at_once_is_announced_ended_only_once():
    # The turn runs on its own thread; seen in CI (2026-12-04): it ended the goal before
    # start_goal announced it, so the page got two "ended" events. Here the turn ends inside prompt().
    class Chat(PromptQueue, GoalState):
        def __init__(self):
            self.cond, self.events, self.pending = threading.Condition(), [], {}
            self.busy, self.alive = False, True
            self._queue_init()
            self._goal_init()

        def emit(self, kind, /, **data):
            with self.cond:
                self.events.append({"type": kind, **data})

        def prompt(self, text, note="", **flags):
            self.emit("user", text=text, note=note, **flags)
            self.emit("text", text="GOAL-DONE")
            self.emit("done", reason="end_turn")
            with self.cond:
                self._goal_after_turn(False)

    chat = Chat()
    chat.start_goal(chat_goal.with_rules("x", 3), note="x", cap=3)
    goals = [e for e in chat.events if e["type"] == "goal"]
    # Announced when it starts, then ended exactly once.
    assert [(e["state"], e["reason"]) for e in goals] == [("active", ""), ("ended", "done")]


def test_the_quota_a_goal_watches_is_the_agents_own(env, monkeypatch):  # noqa: F811
    left = env["app"].state.agent_chats.quota_left
    windows = [{"provider": "claude", "kind": "5h", "left": 62.0}, {"provider": "claude", "kind": "7d", "left": 8.5},
               {"provider": "codex", "kind": "5h", "left": 40.0}, {"provider": "opencode", "kind": "5h", "left": 3.0}]
    monkeypatch.setattr(quotas, "all_windows", lambda data_dir, codex_home: windows)
    assert left("claude-code", "opus") == 8.5 and left("codex", "gpt") == 40.0
    assert left("gemini", "flash") is None                       # no reading: the cap is the only limit
    assert left("opencode", "opencode-go/glm-5.3") == 3.0
    assert left("opencode", "local-inkling/inkling-2-mini") is None   # a local model uses no quota
