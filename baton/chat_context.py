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
and a compaction that fails leaves everything as it was. Baton starts one when
the owner clicks, and by itself only if he asked for it on /machines (HX-76):
from a share of the window on, right after a turn and with nothing waiting
(`compact_at`), or just before the cache of a long one goes cold (`chat_kept.py`).

TL-20, the cold cache: Claude keeps the start of a conversation in its prompt
cache for a while after each request (1 hour when the usage block reports
`ephemeral_1h_input_tokens`, else 5 minutes). After that the next message
reads the whole conversation again at full price. Baton keeps the time of the
last answer and that lifetime, so the page can say "May be cold" beside Send
for a long conversation. Only Claude Code reports its cache this way; the
other agents get no chip rather than a guess.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

_log = logging.getLogger(__name__)

OFFER_AT = 0.8      # the page offers to compact from this share of the window on
COMPACT_COMMAND = "/compact"
CACHE_SHORT_S = 300          # Claude's default prompt-cache lifetime
CACHE_LONG_S = 3600          # with `ephemeral_1h_input_tokens` (a subscription)
COLD_FROM = 200_000          # tokens: below this a cold cache costs little, so no chip
_now = time.time             # tests replace it with a fake clock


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


def claude_parts(usage: Any) -> dict[str, int]:
    """HX-92: that request, split: what came from its cache, what was new, and its answer."""
    if not isinstance(usage, dict):
        return {}
    return {"cached": tokens(usage.get("cache_read_input_tokens")), "answer": tokens(usage.get("output_tokens")),
            "fresh": tokens(usage.get("input_tokens")) + tokens(usage.get("cache_creation_input_tokens"))}


def codex_parts(last: Any) -> dict[str, int]:
    """The same from Codex, whose input counts what came from the cache too."""
    if not isinstance(last, dict) or not tokens(last.get("inputTokens")):
        return {}
    cached = min(tokens(last.get("cachedInputTokens")), tokens(last.get("inputTokens")))
    return {"cached": cached, "answer": tokens(last.get("outputTokens")), "fresh": tokens(last.get("inputTokens")) - cached}


def claude_window(model_usage: Any) -> int:
    """The context window from a `result`'s `modelUsage` (the largest, if a helper model ran too).

    Only `contextWindow` is read; the rest of that message is never kept.
    """
    if not isinstance(model_usage, dict):
        return 0
    return max((tokens(entry.get("contextWindow")) for entry in model_usage.values()
                if isinstance(entry, dict)), default=0)


def claude_cache_ttl(usage: Any, previous: int = 0) -> int:
    """The prompt cache's lifetime from one Claude request's `usage`, in seconds.

    A request that wrote to the cache says for how long (`cache_creation`); one that
    only read it says nothing new, so the lifetime seen before stays."""
    created = usage.get("cache_creation") if isinstance(usage, dict) else None
    if isinstance(created, dict):
        if tokens(created.get("ephemeral_1h_input_tokens")):
            return CACHE_LONG_S
        if tokens(created.get("ephemeral_5m_input_tokens")):
            return CACHE_SHORT_S
    return previous or CACHE_SHORT_S


def cache_view(used: Any, answered_at: Any, ttl: Any, now: float | None = None) -> dict:
    """What the page needs for the cold-cache chip.

    `left_s` is how long the cache should still be warm (None when unknown), counted
    here so the page never compares its own clock with the server's; `cold` is True
    from `COLD_FROM` tokens once the lifetime has passed."""
    used, ttl = tokens(used), tokens(ttl)
    at = answered_at if isinstance(answered_at, (int, float)) and not isinstance(answered_at, bool) else 0
    if not ttl or at <= 0:
        return {"used": used, "ttl": 0, "left_s": None, "cold": False}
    left = max(0, round(at + ttl - (_now() if now is None else now)))
    return {"used": used, "ttl": ttl, "left_s": left, "cold": used >= COLD_FROM and left == 0}


class ContextState:
    """Mixin for a chat with `cond`, `busy`, `alive` and `emit`: the meter and compaction."""

    context: dict[str, int]
    compacting: bool

    def _context_init(self) -> None:
        self.context = {"used": 0, "limit": 0}
        self.context_parts: dict[str, int] = {}             # HX-92: of the last request; {} when the agent does not say
        self.compacting = False
        self._compact_before = 0
        self._compact_done = False
        self.cache_ttl = 0          # TL-20: seconds, 0 = this agent does not say
        self.compact_at: Callable[[], int] = lambda: 0      # HX-76: % of the window; 0 = only when he asks
        self._compact_useless = False                       # one that freed nothing: not again by itself
        self.answered_at = 0.0

    def set_context(self, used: Any, limit: Any = 0, parts: dict[str, int] | None = None) -> None:
        """Remember the latest figures and tell the page when they change. `parts` are those of the
        request that gave `used`, kept only when they add up to it; a new figure without them (after
        compacting) forgets the old ones."""
        new = {"used": tokens(used), "limit": tokens(limit) or self.context["limit"]}
        if new != self.context:
            if parts is not None or new["used"] != self.context["used"]:
                self.context_parts = parts if parts and sum(parts.values()) == new["used"] else {}
            self.context = new
            # With whether it can compact: an ACP agent lists its commands after it starts.
            self.emit("context", **new, **self._parts(), can_compact=self.can_compact())   # type: ignore[attr-defined]

    def _parts(self) -> dict:
        return {"parts": self.context_parts} if self.context_parts else {}

    def context_state(self) -> dict:
        return {**self.context, **self._parts(), "can_compact": self.can_compact(), "compacting": self.compacting}

    # ------------------------------------------------------------ cache (TL-20)
    def note_cache(self, usage: Any) -> None:
        """One model request of the conversation itself: its cache lifetime, if it says."""
        self.cache_ttl = claude_cache_ttl(usage, self.cache_ttl)

    def cache_answered(self) -> dict:
        """A turn ended: the cache was last refreshed now. Returns the fields its `done`
        event carries, so the page and the saved thread learn it with no event of its own
        ({} when this agent does not say)."""
        if not self.cache_ttl:
            return {}
        self.answered_at = _now()
        return {"cache_used": self.context["used"], "cache_ttl": self.cache_ttl,
                "cache_at": round(self.answered_at, 1)}

    def cache_state(self, now: float | None = None) -> dict:
        return cache_view(self.context["used"], self.answered_at, self.cache_ttl, now)

    # ------------------------------------------------------------ compact
    def can_compact(self) -> bool:
        """Whether this agent has a way to compact. Each chat class answers for its agent."""
        return False

    def _compact_due(self) -> bool:
        """HX-76: whether a turn that ends with nothing waiting compacts before he writes again. Called
        with `cond` held. Never after a compaction: one that freed nothing would go on for ever."""
        if self._compact_useless:
            return False
        used, limit = self.context["used"], self.context["limit"]
        if not limit or self.compacting or not self.alive or not self.can_compact():   # type: ignore[attr-defined]
            return False
        for event in reversed(self.events):   # type: ignore[attr-defined]
            if event.get("type") in ("error", "compact") or event.get("type") == "done" and event.get("reason") == "cancelled":
                return False
            if event.get("type") == "user" and not event.get("steered"):
                break
        try:
            at = self.compact_at()
        except Exception as exc:
            _log.warning("Could not read when a conversation compacts by itself (%s)", type(exc).__name__)
            return False
        return bool(at) and used * 100 >= limit * at

    def _compact_begin(self) -> None:
        self.compacting = True
        self._compact_before = self.context["used"]
        self._compact_done = False

    def compact(self) -> None:
        """Start a compaction as a turn of its own, when no turn runs."""
        with self.cond:   # type: ignore[attr-defined]
            if not self.alive:   # type: ignore[attr-defined]
                raise CompactError("ag_err_closed")
            if self.busy:   # type: ignore[attr-defined]
                raise CompactError("ag_err_busy")
            if not self.can_compact():
                raise CompactError("ctx_err_compact")
            self.busy = True
            self._new_turn()   # type: ignore[attr-defined]
            self._compact_begin()
        self._compact_go()

    def _compact_go(self) -> None:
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
            self._compact_useless = self._compact_useless and not self._compact_done
            return
        self._compact_useless = True
        with self.cond:   # type: ignore[attr-defined]
            said = False   # an error since the compaction began already tells the owner why
            for event in reversed(self.events):   # type: ignore[attr-defined]
                if event.get("type") == "compact":
                    break
                said = said or event.get("type") == "error"
        if not said:
            self.emit("notice", key="ctx_compact_failed")   # type: ignore[attr-defined]
