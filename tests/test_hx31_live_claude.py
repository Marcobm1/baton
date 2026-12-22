"""HX-31: Claude Code's answers while they are written (`--include-partial-messages`)."""

from __future__ import annotations

import pytest

from baton import chat_claude, chat_notify, worker_requests
from baton.chat_claude import claude_chat_command
from baton.claude_live import LiveAnswer, grown


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def piece(text, index=0, kind="text", **extra):
    return {"type": "stream_event", "event": {"type": "content_block_delta", "index": index,
            "delta": {"type": f"{kind}_delta", kind: text}}, **extra}


def start(index=0, kind="text"):
    return {"type": "stream_event", "event": {"type": "content_block_start", "index": index, "content_block": {"type": kind}}}


STOP = {"type": "stream_event", "event": {"type": "content_block_stop", "index": 0}}
MESSAGE = {"type": "stream_event", "event": {"type": "message_start"}}


def whole(*blocks, **extra):
    return {"type": "assistant", "message": {"content": [{"type": k, k: v} for k, v in blocks]}, **extra}


def shown(events, kind="text"):
    text = ""
    for ev in events:
        if ev["type"] == kind:
            text = grown(text, ev)
    return text


@pytest.fixture
def chat(tmp_path):
    chat = chat_claude.ClaudeChat(id="c1", folder=tmp_path, folder_label="ws", model="m", effort="low")
    chat._live._clock = Clock()
    return chat


def test_the_real_command_asks_for_the_pieces():
    assert "--include-partial-messages" in claude_chat_command("m", binary="claude")
    assert "--include-partial-messages" in claude_chat_command("m", binary="claude", mode="full")


def test_the_answer_grows_and_is_never_said_twice(chat):
    clock = chat._live._clock
    for msg in (MESSAGE, start(), piece("Hel"), piece("lo "), piece("wor")):
        chat._on_message(msg)
    assert shown(chat.events) == "Hel", "pieces closer than the gap wait"
    clock.now = 1.0
    chat._on_message(piece("ld"))
    assert shown(chat.events) == "Hello world"
    chat._on_message(whole(("text", "Hello world.")))
    chat._on_message(STOP)
    chat._on_message({"type": "result", "subtype": "success", "result": "Hello world."})
    assert shown(chat.events) == "Hello world."
    assert [ev["type"] for ev in chat.events].count("text") == 3


def test_reasoning_and_two_answers_in_one_message(chat):
    chat._live._clock = lambda: 0.0
    for msg in (MESSAGE, start(0, "thinking"), piece("Let me", 0, "thinking"), STOP, whole(("thinking", "Let me see")),
                start(1), piece("One", 1), {"type": "stream_event", "event": {"type": "content_block_stop", "index": 1}},
                whole(("text", "One")), start(2), piece(" two", 2), whole(("text", " two"))):
        chat._on_message(msg)
    assert shown(chat.events, "thought") == "Let me see"
    assert shown(chat.events) == "One two"


def test_a_request_that_starts_again_takes_back_what_it_said(chat):
    for msg in (MESSAGE, start(), piece("Half an ans"), MESSAGE, start()):
        chat._on_message(msg)
    assert shown(chat.events) == ""
    chat._live._clock.now = 1.0
    chat._on_message(piece("The answer"))
    chat._on_message(whole(("text", "The answer")))
    assert shown(chat.events) == "The answer"


def test_a_finished_message_that_differs_wins(chat):
    for msg in (MESSAGE, start(), piece("Abc"), whole(("text", "Xyz"))):
        chat._on_message(msg)
    assert shown(chat.events) == "Xyz"


def test_a_stopped_answer_keeps_what_was_written(chat):
    for msg in (MESSAGE, start(), piece("First "), piece("half")):
        chat._on_message(msg)
    chat._cancelled = True
    chat._on_message({"type": "result", "subtype": "error_during_execution", "is_error": True})
    assert shown(chat.events) == "First half"
    assert chat.events[-1]["type"] == "done"


def test_a_subagent_is_not_the_conversation(chat):
    chat._on_message(MESSAGE)
    chat._on_message(start())
    chat._on_message(piece("Mine"))
    chat._on_message(piece(" theirs", parent_tool_use_id="toolu_1"))
    chat._on_message(whole(("text", "Subagent."), parent_tool_use_id="toolu_1"))
    chat._on_message(whole(("text", "Mine.")))
    assert shown(chat.events) == "Mine."              # what it says is read in its own tab (HX-61)


def test_a_long_chat_goes_back_to_whole_answers():
    said = []
    live = LiveAnswer(lambda kind, **data: said.append(data["text"]), room=lambda: False, clock=Clock())
    for msg in (MESSAGE, start(), piece("a"), piece("b"), STOP):
        assert live.feed(msg) is False
    live.finish("text", "ab")
    assert said == ["ab"]


def test_the_notice_has_the_last_answer_not_its_last_piece(chat):
    seen, clock = [], Clock()
    chat_notify.attach(chat, seen.append, long_turn=1, clock=clock)
    chat.emit("user", text="go", note="go")
    chat._on_message(whole(("text", "I will look.")))
    chat.emit("tool", id="t1", name="Read")
    chat._live._clock.now = 5.0
    for msg in (MESSAGE, start(), piece("All "), STOP, piece("lost"), whole(("text", "All good."))):
        chat._on_message(msg)
    clock.now = 10.0
    chat._on_message({"type": "result", "subtype": "success", "result": "All good."})
    assert [(e["kind"], e["text"]) for e in seen] == [("turn", "All good.")]


def test_cards_read_the_answer_without_what_was_taken_back(chat):
    seen = []
    worker_requests.attach(chat, lambda _chat, text: seen.append(text), marker="answer")
    for msg in (MESSAGE, start(), piece("Bad answer"), MESSAGE, whole(("text", "Good answer")),
                {"type": "result", "subtype": "success", "result": "Good answer"}):
        chat._on_message(msg)
    assert seen == ["Good answer"]
