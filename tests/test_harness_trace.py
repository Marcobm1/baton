"""CH-12: see the loop. The trace must be what the model was sent and what came back."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from baton import github, models, web
from baton.config import Settings
from baton.harness_trace import HIDDEN, Tracer
from test_local_harness import _parse_sse, _start_fake_tool_llm
from test_models import model_item, write_config

SECRET = "ghp_thisIsASecretToken123"


def _round_script(call_num: int, body: dict) -> list[dict]:
    if call_num == 1:
        return [
            {"choices": [{"delta": {"content": "Let me check. "}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "c1", "type": "function",
                 "function": {"name": "calculate", "arguments": '{"expression": "6 * 7"}'}},
                {"index": 1, "id": "c2", "type": "function",
                 "function": {"name": "list_files", "arguments": '{"path": "."}'}},
            ]}}], "timings": {"prompt_n": 812, "predicted_n": 31, "predicted_per_second": 40.5, "cache_n": 0}},
        ]
    return [{"choices": [{"delta": {"content": "It is 42."}}],
             "timings": {"prompt_n": 120, "predicted_n": 5, "cache_n": 800}}]


def _run(tmp_path: Path, monkeypatch, body: dict):
    tmp_path.mkdir(parents=True, exist_ok=True)
    server, port, recorded = _start_fake_tool_llm(_round_script)

    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(models, "_is_llama_server", lambda proc: True)
    write_config(tmp_path, [model_item(tmp_path, "qwen", port=port)])
    folder = tmp_path / "scratch"
    folder.mkdir()
    (folder / "nota.txt").write_text("hola", encoding="utf-8")
    app = web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False, chat_scratch=str(folder),
                                  github_token=SECRET))
    try:
        with TestClient(app) as client:
            resp = client.post("/api/chat/qwen/harness", json=body,
                               headers={"X-Baton-CSRF": app.state.ctx.csrf_token})
            assert resp.status_code == 200
            return _parse_sse(resp.text), recorded
    finally:
        server.shutdown()


def test_the_trace_is_what_was_sent_and_returned(tmp_path, monkeypatch):
    question = f"What is 6*7? My token is {SECRET}"
    events, recorded = _run(tmp_path, monkeypatch, {
        "messages": [{"role": "user", "content": question}], "folder": "scratch", "trace": True})
    trace = [e for e in events if e.get("type") == "trace"]
    assert [(e["phase"], e["round"]) for e in trace] == [
        ("sent", 1), ("answer", 1), ("tool", 1), ("tool", 1), ("sent", 2), ("answer", 2)]
    sent1, answer1, tool_a, tool_b, sent2, answer2 = trace
    assert len(recorded) == 2

    # Round 1 shows every message of the request, the system prompt Baton adds included.
    first = recorded[0]["messages"]
    assert sent1["earlier"] == 0 and sent1["messages_total"] == len(first) == len(sent1["new"])
    assert [m["role"] for m in sent1["new"]] == [m["role"] for m in first] == ["system", "user"]
    assert sent1["new"][0]["content"] == first[0]["content"]
    assert set(sent1["tools"]) == {t["function"]["name"] for t in recorded[0]["tools"]}
    assert sent1["tool_choice"] == "auto"
    # The model was sent the secret (the owner typed it); the view never shows it.
    assert SECRET in first[1]["content"]
    assert SECRET not in str(trace) and "My token is ***" in sent1["new"][1]["content"]

    # What the model asked for, as it wrote it, and the tokens llama-server counted.
    assert answer1["text"] == "Let me check. "
    assert [(c["name"], c["arguments"]) for c in answer1["calls"]] == [
        ("calculate", '{"expression": "6 * 7"}'), ("list_files", '{"path": "."}')]
    assert answer1["tokens"] == {"prompt_n": 812, "predicted_n": 31, "predicted_per_second": 40.5, "cache_n": 0}

    # What each tool gave back is exactly what the next request carried.
    second = recorded[1]["messages"]
    returned = {m["tool_call_id"]: m["content"] for m in second if m["role"] == "tool"}
    assert tool_a["id"] == "c1" and tool_a["content"] == returned["c1"] == "6 * 7 = 42"
    assert tool_b["id"] == "c2" and "nota.txt" in tool_b["content"] and tool_b["content"] == returned["c2"]

    # Round 2 shows only what is new: the model's own tool calls and the two results.
    assert sent2["earlier"] == len(first) and sent2["messages_total"] == len(second)
    assert [m["role"] for m in sent2["new"]] == ["assistant", "tool", "tool"]
    assert [c["name"] for c in sent2["new"][0]["tool_calls"]] == ["calculate", "list_files"]
    assert [m["content"] for m in sent2["new"][1:]] == [returned["c1"], returned["c2"]]
    assert answer2["calls"] == [] and answer2["text"] == "It is 42." and answer2["tokens"]["cache_n"] == 800

    # Off by default: no trace events, and the turn is the same.
    plain, _ = _run(tmp_path / "off", monkeypatch, {
        "messages": [{"role": "user", "content": "What is 6*7?"}], "folder": "scratch"})
    assert not [e for e in plain if e.get("type") == "trace"]
    assert "".join(e["text"] for e in plain if e.get("type") == "text") == "Let me check. It is 42."


def test_env_output_images_and_long_text_are_never_shown_whole():
    tracer = Tracer(["shortsecret-value"])
    assert tracer.hide_call("c1", "read_file", '{"path": "app/.env"}')
    assert not tracer.hide_call("c2", "read_file", '{"path": "app/environment.py"}')
    assert tracer.tool(1, "c1", "read_file", "API_KEY=abc")["content"] == HIDDEN
    assert tracer.tool(1, "c2", "read_file", "x = 1")["content"] == "x = 1"
    sent = tracer.sent(2, {"messages": [
        {"role": "user", "content": [{"type": "text", "text": "Look"},
                                     {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "read_file", "content": "API_KEY=abc"},
        {"role": "tool", "tool_call_id": "c2", "name": "read_file", "content": "y" * 5000 + " shortsecret-value"},
    ]}, [], synthesis=False)
    image, env, long = sent["new"]
    assert image["content"] == "Look\n[image]" and "base64" not in str(sent)
    assert env["content"] == HIDDEN and env["hidden"]
    assert long["chars"] == 5018 and "more characters, sent in full" in long["content"]
    assert len(long["content"]) < 4100
