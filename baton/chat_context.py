"""How full an agent's context is, and "Compact and continue" (CH-04).

Each agent says how much of its context window is in use in its own way
(all four checked on Marco's PC on 2026-11-29):

- Codex: `thread/tokenUsage/updated`, with the last request's tokens and
  `modelContextWindow`.
- Claude Code: `usage` on each `assistant` message (one model request) and the
  window in `modelUsage` of the turn's `result`.
- ACP agents: a `usage_update` session update with `used` and `size`
  (seen from Gemini; an agent that sends none gets no meter).

And each one compacts by itself, keeping the same session:

- Codex: the `thread/compact/start` request.
- Claude Code: the message `/compact`.
- ACP agents: the prompt `/compact`, only when the agent lists `compact`
  among its commands. Otherwise that text would be an ordinary message.

So the session behind a Baton thread is never replaced: it stays resumable,
and a compaction that fails leaves everything as it was. Baton only starts one
when the owner clicks; nothing here runs by itself.
"""

from __future__ import annotations

import threading
from typing import Any

OFFER_AT = 0.8      # the page offers to compact from this share of the window on
COMPACT_COMMAND = "/compact"


class CompactError(RuntimeError):
    """The conversation cannot be compacted now. `key` names the translated text."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key
        self.detail = ""


def tokens(value: Any) -> int:
    """A token count from an agent's message: a whole number, never negative."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(0, int(value))


def claude_request_tokens(usage: Any) -> int:
    """What one Claude Code model request held: its input (cached or not) and its answer."""
    if not isinstance(usage, dict):
        return 0
    return sum(tokens(usage.get(key)) for key in (
        "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))


def claude_window(model_usage: Any) -> int:
    """The context window from a `result`'s `modelUsage` (the largest, if a helper model ran too).

    Only `contextWindow` is read; the rest of that message is never kept.
    """
    if not isinstance(model_usage, dict):
        return 0
    return max((tokens(entry.get("contextWindow")) for entry in model_usage.values()
                if isinstance(entry, dict)), default=0)


class ContextState:
    """Mixin for a chat with `cond`, `busy`, `alive` and `emit`: the meter and compaction."""

    context: dict[str, int]
    compacting: bool

    def _context_init(self) -> None:
        self.context = {"used": 0, "limit": 0}
        self.compacting = False
        self._compact_before = 0
        self._compact_done = False

    def set_context(self, used: Any, limit: Any = 0) -> None:
        """Remember the latest figures and tell the page when they change."""
        new = {"used": tokens(used), "limit": tokens(limit) or self.context["limit"]}
        if new != self.context:
            self.context = new
            # With whether it can compact: an ACP agent lists its commands after it starts.
            self.emit("context", **new, can_compact=self.can_compact())   # type: ignore[attr-defined]

    def context_state(self) -> dict:
        return {**self.context, "can_compact": self.can_compact(), "compacting": self.compacting}

    # ------------------------------------------------------------ compact
    def can_compact(self) -> bool:
        """Whether this agent has a way to compact. Each chat class answers for its agent."""
        return False

    def compact(self) -> None:
        """Start a compaction as a turn of its own. Only ever called for the owner's click."""
        with self.cond:   # type: ignore[attr-defined]
            if not self.alive:   # type: ignore[attr-defined]
                raise CompactError("ag_err_closed")
            if self.busy:   # type: ignore[attr-defined]
                raise CompactError("ag_err_busy")
            if not self.can_compact():
                raise CompactError("ctx_err_compact")
            self.busy = True
            self.compacting = True
            self._compact_before = self.context["used"]
            self._compact_done = False
        self.emit("compact")   # type: ignore[attr-defined]
        threading.Thread(target=self._compact_turn, daemon=True).start()

    def _compact_turn(self) -> None:
        raise NotImplementedError

    def _compacted(self, before: Any = 0, after: Any = 0) -> None:
        """The agent confirmed it compacted. Figures are shown only when they went down."""
        if not self.compacting or self._compact_done:
            return
        self._compact_done = True
        before, after = tokens(before) or self._compact_before, tokens(after)
        if not 0 < after < before:
            before = after = 0
        self.emit("compacted", before=before, after=after)   # type: ignore[attr-defined]

    def _compact_end(self, *, cancelled: bool = False) -> None:
        """End of any turn. A compaction the agent never confirmed is said, not assumed."""
        if not self.compacting:
            return
        self.compacting = False
        if self._compact_done or cancelled or not self.alive:   # type: ignore[attr-defined]
            return
        with self.cond:   # type: ignore[attr-defined]
            said = False   # an error since the compaction began already tells the owner why
            for event in reversed(self.events):   # type: ignore[attr-defined]
                if event.get("type") == "compact":
                    break
                said = said or event.get("type") == "error"
        if not said:
            self.emit("notice", key="ctx_compact_failed")   # type: ignore[attr-defined]
