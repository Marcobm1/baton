"""Claude Code's answers while they are written (HX-31).

With `--include-partial-messages` Claude Code sends the model's own stream as `stream_event`
messages, and then the finished `assistant` message as before. This turns the pieces into the
chat's `text` and `thought` events and makes sure nothing is shown twice: the finished message
decides, and what was shown before it is only completed, or taken back when it differs (the
request failed half way and Claude Code sent it again).

Pieces come many times a second, and every event is kept for the pages that join later, so
they are grouped: at most one event every `GAP` seconds. A subagent's stream is not part of
the conversation and is left out.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from typing import Any

GAP = 0.05
KINDS = {"text": ("text", "text_delta", "text"), "thinking": ("thought", "thinking_delta", "thinking")}


def grown(text: str, event: dict) -> str:
    """`text` after a `text` or `thought` event: `undo` characters less, its own text more."""
    undo = int(event.get("undo") or 0)
    return (text[:-undo] if undo else text) + str(event.get("text") or "")


class _Block:
    def __init__(self, kind: str) -> None:
        self.kind = kind            # the event it becomes: "text" or "thought"
        self.shown = ""             # what the page has
        self.waiting = ""           # received, not sent yet


class LiveAnswer:
    """The blocks of the running model request that have not come as a finished message yet."""

    def __init__(self, emit: Callable[..., None], room: Callable[[], bool] = lambda: True,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._emit, self._room, self._clock = emit, room, clock
        self._open: dict[Any, _Block] = {}          # by the block's index in the message
        self._done: deque[_Block] = deque()         # in order, until the finished message comes
        self._last = float("-inf")

    def feed(self, msg: dict) -> bool:
        """One `stream_event` message. True when it put text on the page."""
        event = msg.get("event")
        if msg.get("parent_tool_use_id") or not isinstance(event, dict):
            return False
        kind, index = event.get("type"), event.get("index")
        if kind == "message_start":
            self.drop()             # a request that never finished: Claude Code starts it again
        elif kind == "content_block_start":
            start = event.get("content_block") if isinstance(event.get("content_block"), dict) else {}
            if start.get("type") in KINDS:
                block = self._open[index] = _Block(KINDS[start["type"]][0])
                self._done.append(block)
        elif kind == "content_block_delta" and index in self._open:
            delta = event.get("delta") if isinstance(event.get("delta"), dict) else {}
            block = self._open[index]
            for name, delta_type, key in KINDS.values():
                if name == block.kind and delta.get("type") == delta_type:
                    block.waiting += str(delta.get(key) or "")
            if self._clock() - self._last >= GAP:
                return self._send(block)
        elif kind == "content_block_stop" and index in self._open:
            return self._send(self._open.pop(index))
        return False

    def _send(self, block: _Block) -> bool:
        # Near the end of the chat's event list, the finished message alone is enough.
        if not block.waiting or not self._room():
            return False
        self._emit(block.kind, text=block.waiting)
        block.shown += block.waiting
        block.waiting = ""
        self._last = self._clock()
        return True

    def finish(self, kind: str, text: str) -> None:
        """A finished block of that kind: show what is missing from it."""
        block = next((b for b in self._done if b.kind == kind), None)
        shown = ""
        if block is not None:
            self._done.remove(block)
            shown, block.waiting = block.shown, ""
        if not text.startswith(shown):
            self._emit(kind, text=text, undo=len(shown))
        elif text != shown:
            self._emit(kind, text=text[len(shown):])

    def flush(self) -> None:
        """The turn ends (or was stopped): what was received is shown and stays."""
        for block in self._done:
            self._send(block)
        self._open.clear()
        self._done.clear()

    def drop(self) -> None:
        """Take back what was shown of blocks that never finished."""
        while self._done:
            block = self._done.pop()
            if block.shown:
                self._emit(block.kind, text="", undo=len(block.shown))
        self._open.clear()
