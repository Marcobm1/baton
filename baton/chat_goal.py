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
- the agent's quota window is nearly used up;
- with a named check (AO-13, `goal_check.py`): the check passes (met), the
  agent wrote `GOAL-DONE` and it does not ("Claimed, not verified"), it printed
  the same output twice in a row, or no file changed in two turns.

With a check, a turn that would go on (or that says `GOAL-DONE`) is not judged
at once: `_goal_after_turn` answers `CHECK_NOW`, the queue keeps the chat busy
and runs the check on its own thread (`_goal_check_then_finish`), then ends the
turn again with the result in hand. Nothing else changes while it runs: what the
owner writes waits in the queue and ends the goal, as during a turn.

He can pause it (the turn that is running ends, and nothing follows) and go on with it later, also when it
stopped by itself before it was met (HX-92). Going on is his decision, so the count starts again; it is one
more "continue" message, with the goal written in it because other things may have been said since.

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

import json
import logging
import re
from typing import Any, Callable

from . import chat_steps, goal_check
from .named_checks import CheckRun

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
# What `_goal_after_turn` answers when the goal's check must run before it decides (AO-13).
CHECK_NOW = {"check_now": True}

RULES = """\
<goal-rules>
The message above is a goal, not a single request. The owner may not be watching. When a turn of yours ends \
without the goal met, you will get an automatic "continue" message, up to {max} time(s).
- When the goal is fully met, end your answer with a line that says only: {done}
- If you cannot go on without the owner (a decision, or something only he can do), end with a line: \
{blocked}: <what you need>
Write neither line otherwise. Approvals work as always: nothing here grants any.{check}
</goal-rules>"""

CHECK_RULE = ("\n- After each of your turns the owner's check `{name}` runs on the folder. The goal is met only when "
              "it passes (exit code 0): {done} alone does not end it as met. When it fails, the next message "
              "carries the end of its output.")

CONTINUE = ("Continue working on the goal. This is automatic message {n} of {max}; the owner has not written. "
            "End with a line {done} when the goal is fully met, or {blocked}: <what you need> if you cannot go on "
            "without the owner.")
# Seen with a real agent (2026-11-30): told only that this was the last message, it declared
# itself blocked "because the automatic turns ran out". That is the cap, not a need.
LAST = (" This is the last automatic message: leave the work where the owner can pick it up and say what is left. "
        "Running out of automatic messages is not a reason to write {blocked}.")


AGAIN = "The owner decided to go on with this goal: {objective}\n\n"
OVER = ("done", "met", "ended")     # it is finished, or he finished it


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


def with_rules(text: str, cap: int, check: str = "") -> str:
    rule = CHECK_RULE.format(name=check, done=DONE) if check else ""
    return f"{text}\n\n" + RULES.format(max=cap, done=DONE, blocked=BLOCKED, check=rule)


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


def can_go_on(goal: dict[str, Any] | None) -> bool:
    return bool(goal) and (goal["state"] == "paused" or goal["state"] == "ended" and goal["reason"] not in OVER)


def keep(goal: dict[str, Any] | None) -> str:
    """What is saved of a goal for when its agent starts again: only one he can go on with."""
    if not can_go_on(goal):
        return ""
    return json.dumps({k: goal.get(k) for k in ("objective", "max", "used", "state", "reason", "detail", "check")}, ensure_ascii=False)


class GoalState:
    """Mixin for a chat with `cond`, `busy`, `alive`, `events`, `pending`, `queue`, `emit` and `prompt`."""

    goal: dict[str, Any] | None
    goal_quota: Callable[[], float | None] | None
    goal_check: goal_check.Runner | None
    goal_files: Callable[[], str | None] | None

    def _goal_init(self) -> None:
        self.goal = None
        self.goal_quota = None     # % left of the agent's quota window, if known
        self.goal_check = None     # runs a named check by name: (where, CheckRun) (AO-13)
        self.goal_files = None     # the folder's fingerprint (`goal_check.fingerprint`)
        self._goal_checking = False                  # a check runs between two turns
        self._goal_checked: tuple[str, CheckRun, str | None] | None = None   # its result, for the turn
        self._goal_memo: dict[str, Any] = {}         # the last output and files, for "the same twice"

    def goal_state(self) -> dict[str, Any] | None:
        with self.cond:   # type: ignore[attr-defined]
            return dict(self.goal) if self.goal else None

    def _goal_active(self) -> bool:
        return bool(self.goal and self.goal["state"] == "active")

    def _goal_changed(self) -> None:
        self.emit("goal", **(self.goal or {}))   # type: ignore[attr-defined]

    # --------------------------------------------------------------- owner
    def start_goal(self, text: str, *, note: str, cap: int, check: str = "", files: str | None = None,
                   attached: list[dict] | None = None) -> None:
        """Start a turn with the owner's message as a goal. `text` already carries the rules.

        `check` names the owner's check the goal ends on ("" for the agent's word, as
        before); `files` is the folder's fingerprint before the first turn."""
        if not 1 <= cap <= MAX_TURNS:
            raise GoalError("goal_err_turns")
        with self.cond:   # type: ignore[attr-defined]
            if not self.alive:   # type: ignore[attr-defined]
                raise GoalError("ag_err_closed")
            if self.busy or self.queue:   # type: ignore[attr-defined]
                # A goal starts a loop: it is never queued behind a turn or behind his own messages.
                raise GoalError("goal_err_busy")
            self.goal = {"objective": " ".join(note.split())[:MAX_OBJECTIVE], "max": cap, "used": 0,
                         "state": "active", "reason": "", "detail": "",
                         "check": check, "checking": False, "result": None}
            self._goal_checked = None
            self._goal_memo = {"output": "", "same": 0, "files": files, "idle": 0}
            # Announce the start before the turn exists: the turn runs on its own thread and may
            # already have counted an automatic message, so announcing afterwards raced (used 1, not 0).
            self._goal_changed()
        try:
            self.prompt(text, note=note, goal="start", **({"files": attached} if attached else {}))   # type: ignore[attr-defined]
        except RuntimeError:
            self.goal = None
            raise

    def stop_goal(self, reason: str, detail: str = "") -> bool:
        """End the goal (the turn that is running is not touched). True when one was active."""
        with self.cond:   # type: ignore[attr-defined]
            if not self._goal_active():
                return False
            self.goal.update(state="ended", reason=reason, detail=str(detail or "")[:MAX_OBJECTIVE], checking=False)
        self._goal_changed()
        return True

    def pause_goal(self) -> bool:
        with self.cond:   # type: ignore[attr-defined]
            if not self._goal_active():
                return False
            self.goal.update(state="paused", checking=False)      # a check that is running ends for nobody
        self._goal_changed()
        return True

    def resume_goal(self, wrap: Callable[[str], str] = str, attached: list | None = None) -> bool:
        """Go on with one he paused or that stopped before it was met. False: the turn that was running when he
        paused it still is. `wrap` puts before the message what an agent that has just started must know."""
        with self.cond:   # type: ignore[attr-defined]
            if not self.alive:   # type: ignore[attr-defined]
                raise GoalError("ag_err_closed")
            if not can_go_on(self.goal):
                raise GoalError("goal_err_none")
            goal = self.goal
            running = goal["state"] == "paused" and self.busy   # type: ignore[attr-defined]
            if not running and (self.busy or self.queue):   # type: ignore[attr-defined]
                raise GoalError("goal_err_busy")
            before = dict(goal)
            goal.update(state="active", reason="", detail="", checking=running and self._goal_checking, used=goal["used"] if running else 1)
            self._goal_checked = None
            self._goal_memo = {"output": "", "same": 0, "files": self._goal_memo.get("files"), "idle": 0}
            self._goal_changed()
        if running:
            return False
        text = AGAIN.format(objective=goal["objective"]) + continue_text(1, goal["max"])
        try:
            # `queued`: nobody saves it when it is sent, as with the other automatic ones.
            self.prompt(wrap(text), note=f"1/{goal['max']}", queued=True, goal="continue", n=1, max=goal["max"], **({"files": attached} if attached else {}))   # type: ignore[attr-defined]
        except RuntimeError:
            self.goal = before
            self._goal_changed()
            raise
        return True

    def clear_goal(self) -> None:
        """He wants no more of it: neither to go on nor to see it."""
        if not self.stop_goal("ended") and self.goal:
            self.goal.update(state="ended", reason="ended", detail="")
            self.emit("goal", **self.goal, quiet=True)   # type: ignore[attr-defined]

    def restore_goal(self, goal: dict[str, Any] | None) -> None:
        """One saved with its conversation (`keep`), when its agent starts again."""
        if goal and not self.goal:
            self.goal = {"detail": "", "check": "", "result": None, **goal, "checking": False}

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
        """Called when a turn ends, with `cond` held. The next automatic message, None, or
        CHECK_NOW: run the goal's check first, then call this again (AO-13)."""
        checked, self._goal_checked = self._goal_checked, None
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
        check = str(goal.get("check") or "")
        block = ""
        if not ended:
            reason = "error"
        elif said and (said != "done" or not check):
            reason = said
        elif timed_out or self.pending:   # type: ignore[attr-defined]
            reason = "approval"
        elif owner_waiting:
            reason = "message"
        elif check and checked is None:
            # Not judged yet: the agent's word (or its silence) waits for the check.
            goal["checking"] = True
            self._goal_checking = True   # set here, with `cond` held: Stop must not cancel a turn that is not there
            self._goal_changed()
            return CHECK_NOW
        else:
            reason = ""
            if check and checked is not None:
                reason, detail = self._goal_judge(checked, claimed=said == "done")
                block = "" if reason else goal_check.block(checked[1])
            if not reason and goal["used"] >= goal["max"]:
                reason, detail = "cap", str(goal["max"])
            elif not reason:
                left = self._goal_quota_left()
                if left is None or left >= QUOTA_MIN_LEFT:
                    goal["used"] += 1
                    self._goal_changed()
                    n, cap = goal["used"], goal["max"]
                    body = continue_text(n, cap) + (f"\n\n{block}" if block else "")
                    return {"id": "", "text": body, "note": f"{n}/{cap}", "attachments": 0,
                            "flags": {"goal": "continue", "n": n, "max": cap}}
                reason, detail = "quota", f"{left:.0f}"
        self.stop_goal(reason, detail)
        return None

    def _goal_judge(self, checked: tuple[str, CheckRun, str | None], *, claimed: bool) -> tuple[str, str]:
        """What the check says about the turn: a reason to end the goal, or ("", "") to go on."""
        where, run, files = checked
        goal, memo = self.goal, self._goal_memo
        goal["checking"] = False
        goal["result"] = goal_check.view(run, where, goal["used"] + 1)
        key = goal_check.output_key(run)
        memo["same"] = memo.get("same", 0) + 1 if key == memo.get("output") else 1
        memo["output"] = key
        before = memo.get("files")
        memo["idle"] = memo.get("idle", 0) + 1 if files is not None and files == before else 0
        memo["files"] = files
        if run.outcome == "pass":
            return "met", run.name
        if claimed:
            return "claimed", run.name
        if memo["same"] >= goal_check.SAME_OUTPUT:
            return "same_output", run.name
        if memo["idle"] >= goal_check.IDLE_TURNS:
            return "no_change", str(memo["idle"])
        return "", ""

    def _goal_check_then_finish(self) -> None:
        """On its own thread: the folder's fingerprint, the goal's check, then the end of the
        turn again (`_finish_turn`), which now judges with the result. `busy` stays set."""
        with self.cond:   # type: ignore[attr-defined]
            name = str((self.goal or {}).get("check") or "")
        files: str | None = None
        try:
            if self.goal_files is not None:
                files = self.goal_files()
        except Exception as exc:   # an unknown fingerprint only switches the "no file changed" rule off
            _log.warning("Could not read the folder for a chat goal (%s)", type(exc).__name__)
        where, run = "", CheckRun(name, (), "error", note="Checks cannot run here.")
        try:
            if self.goal_check is not None:
                where, run = self.goal_check(name)
        except Exception as exc:   # the goal reads it as a check that could not run
            _log.warning("The check of a chat goal failed to run (%s)", type(exc).__name__)
            run = CheckRun(name, (), "error", note=f"The check failed to run ({type(exc).__name__}).")
        with self.cond:   # type: ignore[attr-defined]
            self._goal_checking = False
            self._goal_checked = (where, run, files)
        self._finish_turn()   # type: ignore[attr-defined]

    def _goal_quota_left(self) -> float | None:
        """% left of the agent's quota window. Not knowing it does not stop a goal; the cap still does."""
        if self.goal_quota is None:
            return None
        try:
            return self.goal_quota()
        except Exception as exc:
            _log.warning("Could not read the quota for a chat goal (%s)", type(exc).__name__)
            return None
