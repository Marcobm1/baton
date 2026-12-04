"""A goal for a conversation: keep going, with limits (CH-05).

An agent's turn ends when the agent stops, not when the work is finished. With
a goal, Baton sends one "continue" message when a turn ends without the goal
met, and counts it. It is a small loop around the agent, with every way out
written here:

- the agent says the goal is met (a line `GOAL-DONE`) or that it needs the
  owner (`GOAL-BLOCKED: <what>`, or a step for him, `chat_steps.py`);
- the cap of automatic messages the owner chose (1 to 10) is used up;
- the owner writes a message, presses Stop or ends the goal;
- an approval went unanswered until it timed out: nobody is there to approve;
- the turn ended in an error, or the conversation was closed;
- the agent's quota window is nearly used up.

Anything unclear stops the loop: it only goes on after a turn that ended
normally, with no message of the owner's waiting.

The message from the goal is text for the agent and nothing else. It never
answers an approval: it is only sent between turns, and an approval belongs to
a turn that is still running.

Codex has goals of its own (`thread/goal/set`, read from its schema on
2026-11-29). They are not used: its only limit is a token budget and it starts
turns by itself, so the cap and the ways out above could not be the same, or
be checked, for the four agents.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Callable

from . import chat_steps

_log = logging.getLogger(__name__)

TURN_CHOICES = (1, 3, 5, 10)   # what the page offers
MAX_TURNS = 10                 # what the server accepts
MAX_OBJECTIVE = 300            # characters of the goal kept to show it
QUOTA_MIN_LEFT = 10.0          # % of the agent's quota window; below it the goal stops
DONE = "GOAL-DONE"
BLOCKED = "GOAL-BLOCKED"
# A line with only the marker. Agents like to decorate: **GOAL-DONE**, `GOAL-DONE`, "- GOAL-DONE."
_DECOR = " \t*_`>#-.·"
_BLOCKED_RE = re.compile(rf"^{BLOCKED}\s*[:：-]?\s*(.*)$", re.IGNORECASE)

RULES = """\
<goal-rules>
The message above is a goal, not a single request. The owner may not be watching. When a turn of yours ends \
without the goal met, you will get an automatic "continue" message, up to {max} time(s).
- When the goal is fully met, end your answer with a line that says only: {done}
- If you cannot go on without the owner (a decision, or something only he can do), end with a line: \
{blocked}: <what you need>
Write neither line otherwise. Approvals work as always: nothing here grants any.
</goal-rules>"""

CONTINUE = ("Continue working on the goal. This is automatic message {n} of {max}; the owner has not written. "
            "End with a line {done} when the goal is fully met, or {blocked}: <what you need> if you cannot go on "
            "without the owner.")
# Seen with a real agent (2026-11-30): told only that this was the last message, it declared
# itself blocked "because the automatic turns ran out". That is the cap, not a need.
LAST = (" This is the last automatic message: leave the work where the owner can pick it up and say what is left. "
        "Running out of automatic messages is not a reason to write {blocked}.")


class GoalError(RuntimeError):
    """The goal cannot start. `key` names the translated text."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key
        self.detail = ""


def turns(value: Any) -> int:
    """The cap the owner asked for: a whole number from 1 to MAX_TURNS. Anything else is 0."""
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_TURNS:
        return 0
    return value


def with_rules(text: str, cap: int) -> str:
    return f"{text}\n\n" + RULES.format(max=cap, done=DONE, blocked=BLOCKED)


def continue_text(n: int, cap: int) -> str:
    last = LAST.format(blocked=BLOCKED) if n >= cap else ""
    return CONTINUE.format(n=n, max=cap, done=DONE, blocked=BLOCKED) + last


def verdict(text: str) -> tuple[str, str]:
    """What the agent declared in its answer: ("done", ""), ("blocked", what it needs) or ("", "").

    Only a line of its own counts, and the last one wins: an agent that explains
    the rules back ("I will write GOAL-DONE when...") has declared nothing.
    """
    for raw in reversed(str(text or "").splitlines()):
        line = raw.strip(_DECOR)
        if not line:
            continue
        if line.upper() == DONE:
            return "done", ""
        match = _BLOCKED_RE.match(line)
        if match:
            return "blocked", match.group(1).strip(_DECOR)[:MAX_OBJECTIVE]
    return "", ""


class GoalState:
    """Mixin for a chat with `cond`, `busy`, `alive`, `events`, `pending`, `queue`, `emit` and `prompt`."""

    goal: dict[str, Any] | None
    goal_quota: Callable[[], float | None] | None

    def _goal_init(self) -> None:
        self.goal = None
        self.goal_quota = None     # % left of the agent's quota window, if known

    def goal_state(self) -> dict[str, Any] | None:
        with self.cond:   # type: ignore[attr-defined]
            return dict(self.goal) if self.goal else None

    def _goal_active(self) -> bool:
        return bool(self.goal and self.goal["state"] == "active")

    def _goal_changed(self) -> None:
        self.emit("goal", **(self.goal or {}))   # type: ignore[attr-defined]

    # --------------------------------------------------------------- owner
    def start_goal(self, text: str, *, note: str, cap: int) -> None:
        """Start a turn with the owner's message as a goal. `text` already carries the rules."""
        if not 1 <= cap <= MAX_TURNS:
            raise GoalError("goal_err_turns")
        with self.cond:   # type: ignore[attr-defined]
            if not self.alive:   # type: ignore[attr-defined]
                raise GoalError("ag_err_closed")
            if self.busy or self.queue:   # type: ignore[attr-defined]
                # A goal starts a loop: it is never queued behind a turn or behind his own messages.
                raise GoalError("goal_err_busy")
            self.goal = {"objective": " ".join(note.split())[:MAX_OBJECTIVE], "max": cap, "used": 0,
                         "state": "active", "reason": "", "detail": ""}
        try:
            self.prompt(text, note=note, goal="start")   # type: ignore[attr-defined]
        except RuntimeError:
            self.goal = None
            raise
        with self.cond:   # type: ignore[attr-defined]
            # The turn runs on its own thread and may already have ended the goal, which
            # emitted its final state; announcing it again would show it ended twice.
            if self._goal_active():
                self._goal_changed()

    def stop_goal(self, reason: str, detail: str = "") -> bool:
        """End the goal (the turn that is running is not touched). True when one was active."""
        with self.cond:   # type: ignore[attr-defined]
            if not self._goal_active():
                return False
            self.goal.update(state="ended", reason=reason, detail=str(detail or "")[:MAX_OBJECTIVE])
        self._goal_changed()
        return True

    # ------------------------------------------------------------ the loop
    def _goal_turn(self) -> tuple[bool, bool, str]:
        """The turn that just ended: (ended normally, an approval timed out, its text)."""
        ended, timed_out, parts = False, False, []
        for event in reversed(self.events):   # type: ignore[attr-defined]
            kind = event.get("type")
            if kind == "compact" or (kind == "user" and not event.get("steered")):
                break
            if kind in ("error", "closed") or (kind == "done" and event.get("reason") == "cancelled"):
                return False, timed_out, ""
            if kind == "done":
                ended = True
            elif kind == "text":
                parts.append(str(event.get("text") or ""))
            elif kind == "permission_done" and event.get("outcome") == "timeout":
                timed_out = True
        return ended, timed_out, "".join(reversed(parts))

    def _goal_after_turn(self, owner_waiting: bool) -> dict | None:
        """Called when a turn ends, with `cond` held. The next automatic message, or None."""
        if not self._goal_active():
            return None
        goal = self.goal
        if not self.alive:   # type: ignore[attr-defined]
            self.stop_goal("closed")
            return None
        ended, timed_out, text = self._goal_turn()
        said, detail = verdict(text) if ended else ("", "")
        if ended and not said:
            steps = chat_steps.parse(text)
            if steps:
                # A step for the owner: nobody does it by continuing (CH-06).
                said, detail = "step", steps[0].what
        if not ended:
            reason = "error"
        elif said:
            reason = said
        elif timed_out or self.pending:   # type: ignore[attr-defined]
            reason = "approval"
        elif owner_waiting:
            reason = "message"
        elif goal["used"] >= goal["max"]:
            reason, detail = "cap", str(goal["max"])
        else:
            left = self._goal_quota_left()
            if left is None or left >= QUOTA_MIN_LEFT:
                goal["used"] += 1
                self._goal_changed()
                n, cap = goal["used"], goal["max"]
                return {"id": "", "text": continue_text(n, cap), "note": f"{n}/{cap}", "attachments": 0,
                        "flags": {"goal": "continue", "n": n, "max": cap}}
            reason, detail = "quota", f"{left:.0f}"
        self.stop_goal(reason, detail)
        return None

    def _goal_quota_left(self) -> float | None:
        """% left of the agent's quota window. Not knowing it does not stop a goal; the cap still does."""
        if self.goal_quota is None:
            return None
        try:
            return self.goal_quota()
        except Exception as exc:
            _log.warning("Could not read the quota for a chat goal (%s)", type(exc).__name__)
            return None
