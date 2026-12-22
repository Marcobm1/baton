"""CH-13: a message while a local model works. "Send now" joins the running loop
before its next request to the model; once the turn is over it is refused, and
the page sends it as the next message."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from baton.agent_chat import MAX_PROMPT_CHARS
from baton import github, models, web
from baton.config import Settings
from baton.local_harness import MAX_INBOX, HarnessRun
from test_local_harness import _parse_sse, _start_fake_tool_llm
from test_models import model_item, write_config


def _app(tmp_path: Path, monkeypatch, script):
    server, port, recorded = _start_fake_tool_llm(script)

    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(models, "_is_llama_server", lambda proc: True)
    write_config(tmp_path, [model_item(tmp_path, "qwen", port=port)])
    app = web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False))
    return app, server, recorded


def _the_run(app) -> HarnessRun:
    runs = list(app.state.ctx.local_harness._runs.values())
    assert len(runs) == 1
    return runs[0]


def _ask(app, client, content="What is 6*7?"):
    resp = client.post("/api/chat/qwen/harness", json={"messages": [{"role": "user", "content": content}],
                                                       "trace": True},
                       headers={"X-Baton-CSRF": app.state.ctx.csrf_token})
    assert resp.status_code == 200
    return _parse_sse(resp.text)


def test_send_now_joins_the_loop_before_the_next_round(tmp_path, monkeypatch):
    holder = {}

    def script(call_num, body):
        if call_num == 1:
            # The owner presses "Send now" while the model is on its first round.
            assert _the_run(holder["app"]).steer("q1", "Use a calculator, please.")
            return [{"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "c1", "type": "function",
                 "function": {"name": "calculate", "arguments": '{"expression": "6 * 7"}'}}]}}]}]
        return [{"choices": [{"delta": {"content": "It is 42."}}]}]

    app, server, recorded = _app(tmp_path, monkeypatch, script)
    holder["app"] = app
    try:
        with TestClient(app) as client:
            events = _ask(app, client)
    finally:
        server.shutdown()
    # Round 2 carried the tool result and then his message, in that order.
    second = recorded[1]["messages"]
    assert [m["role"] for m in second[-3:]] == ["assistant", "tool", "user"]
    assert second[-1]["content"] == "Use a calculator, please."
    kinds = [e["type"] + ("/" + e["phase"] if e["type"] == "trace" else "") for e in events]
    # The page hears of it before the request that carries it, and the trace shows it sent.
    assert kinds.index("user") < kinds.index("trace/sent", kinds.index("trace/tool"))
    user = next(e for e in events if e["type"] == "user")
    assert user == {"type": "user", "id": "q1", "text": "Use a calculator, please."}
    sent2 = [e for e in events if e.get("phase") == "sent"][1]
    assert sent2["new"][-1] == {"role": "user", "chars": 25, "content": "Use a calculator, please."}
    assert [e for e in events if e["type"] == "done"][0]["rounds"] == 2


def test_a_message_during_the_final_answer_keeps_the_turn_going(tmp_path, monkeypatch):
    holder = {}

    def script(call_num, body):
        if call_num == 1:
            assert _the_run(holder["app"]).steer("q7", "Now in Spanish.")
            return [{"choices": [{"delta": {"content": "It is 42."}}]}]
        return [{"choices": [{"delta": {"content": "Son 42."}}]}]

    app, server, recorded = _app(tmp_path, monkeypatch, script)
    holder["app"] = app
    try:
        with TestClient(app) as client:
            events = _ask(app, client)
            # The turn is over: nothing more is accepted, and the page is told so.
            assert app.state.ctx.local_harness._runs == {}
            late = client.post("/api/chat-harness/gone/steer", json={"id": "q8", "text": "hi"},
                               headers={"X-Baton-CSRF": app.state.ctx.csrf_token})
            assert late.status_code == 409 and "siguiente" in late.json()["detail"]
    finally:
        server.shutdown()
    # Its first answer stayed in the conversation, then his message; the model answered again.
    assert [(m["role"], m["content"]) for m in recorded[1]["messages"][-2:]] == [
        ("assistant", "It is 42."), ("user", "Now in Spanish.")]
    order = [(e["type"], e.get("id") or e.get("text")) for e in events if e["type"] in ("text", "user")]
    assert order == [("text", "It is 42."), ("user", "q7"), ("text", "Son 42.")]


def test_steering_has_limits(tmp_path, monkeypatch):
    run = HarnessRun(model_id="m", model_name="m")
    for n in range(MAX_INBOX):
        assert run.steer(f"q{n}", "x")
    assert not run.steer("q99", "x")                 # too many waiting
    assert [i for i, _ in run.take_inbox()] == [f"q{n}" for n in range(MAX_INBOX)]
    assert run.close_unless_steered() is True        # nothing waiting: the turn is over
    assert not run.steer("late", "x")
    stopped = HarnessRun(model_id="m", model_name="m")
    stopped.cancel()
    assert not stopped.steer("q1", "x")

    app, server, _ = _app(tmp_path, monkeypatch, lambda n, b: [])
    try:
        with TestClient(app) as client:
            headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
            url = "/api/chat-harness/nope/steer"
            assert client.post(url, json={"id": "q1", "text": "hi"}).status_code == 403
            assert client.post(url, json={"id": "bad id!", "text": "hi"}, headers=headers).status_code == 400
            assert client.post(url, json={"id": "q1", "text": "  "}, headers=headers).status_code == 400
            assert client.post(url, json={"id": "q1", "text": "x" * (MAX_PROMPT_CHARS + 1)}, headers=headers).status_code == 400
            assert client.post(url, json={"id": "q1", "text": "hi"}, headers=headers).status_code == 409
    finally:
        server.shutdown()
