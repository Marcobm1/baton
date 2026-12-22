"""GN-116: a chat turn stopped by the provider's usage limit.

The page used to show the CLI's error line and nothing else. Now it shows a card:
"Claude Code resets at 14:00 (in 2h 10m)", with two ways on, send the last message
again once the limit has reset, or switch to another agent.

Where the reset time comes from, in this order (never a provider credential):
  1. the CLI's own error line, when it carries the time ("... limit reached|1760000000");
  2. the window the line names ("weekly", "session") in what the CLIs report
     (`quotas.all_windows`: Codex's session logs, Claude's status line);
  3. the provider's next reset in those same readings (`quotas.next_reset`).
No reading, no time: the card then says so and offers only "switch".

"Send at reset" is a timer inside Baton, on the live conversation. A copy is kept in
SQLite (GN-140, `chat_resend.py`), so after a restart the minute tick resumes the chat
and sends at the reset time. It sends the owner's last message once, and only if the
owner has not written since and no turn is running.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable

from . import next_step
from .agents import AGENTS
from .quotas import next_reset

_log = logging.getLogger(__name__)

SEND_MARGIN_S = 30.0          # after the reset, so the provider has surely let go
MAX_WAIT_S = 8 * 86400        # a week's window plus a day: anything further is not a reset time

# HX-76: what the agent is told when a turn the limit stopped half-way goes on. Sent with an empty note.
AFTER_LIMIT = ("Your usage limit stopped you while you were working on this, and it has reset. The owner has not written. "
               "Go on from where you were and finish; check first whether the step you were on already happened.")

_EPOCH_RE = re.compile(r"limit reached\s*\|\s*(\d{9,11})\b", re.I)
_WEEK_RE = re.compile(r"week", re.I)
_SESSION_RE = re.compile(r"5.?hour|session", re.I)

_lock = threading.Lock()


class LimitError(RuntimeError):
    """`key` names the translated text, like the other chat errors."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(key)
        self.key = key
        self.detail = detail


# --------------------------------------------------------------- what stopped it

def last_limit_text(chat: Any) -> str | None:
    """The CLI's usage-limit line of the turn that just ended, or None.

    Only the last turn counts: an error from before the owner's latest message
    has already been dealt with."""
    for ev in reversed(list(getattr(chat, "events", []))):
        kind = ev.get("type")
        if kind == "user" and not ev.get("steered"):
            return None
        if kind == "error" and ev.get("limit"):
            return str(ev.get("text") or "")
    return None


def last_message(chat: Any) -> tuple[str, str] | None:
    """(text sent to the agent, text the owner typed) of the owner's last message.

    None when that message cannot be sent again as it was: a goal's messages and the
    answer to a step belong to a flow that a plain message would not continue."""
    for ev in reversed(list(getattr(chat, "events", []))):
        if ev.get("type") != "user" or ev.get("steered"):
            continue
        if ev.get("goal") or ev.get("step") or ev.get("by") or (ev.get("sched") or {}).get("hook"):
            return None                      # HX-79: nor what others wrote, that would be kept as his
        if ev.get("after"):                  # HX-76: Huo's own "go on": it goes on again, his message is not repeated
            return AFTER_LIMIT, ""
        text = str(ev.get("text") or "")
        return (text, str(ev.get("note") or text)) if text.strip() else None
    return None


def did_something(chat: Any) -> bool:
    """HX-76: whether the turn the limit stopped had already said or done something: it then goes on
    from there, because his message sent again would start it over."""
    for ev in reversed(list(getattr(chat, "events", []))):
        if ev.get("type") in ("text", "tool"):
            return True
        if ev.get("type") == "user" and not ev.get("steered"):
            break
    return False


# ------------------------------------------------------------------- reset time

def reset_time(agent: str, text: str, windows: list[dict], now: float | None = None) -> dict | None:
    """{"resets_at", "source"} for `agent`'s limit, or None when nothing says."""
    now = time.time() if now is None else now

    def sane(at: Any) -> bool:
        return isinstance(at, (int, float)) and now < at <= now + MAX_WAIT_S

    found = _EPOCH_RE.search(text or "")
    if found and sane(float(found.group(1))):
        return {"resets_at": float(found.group(1)), "source": "cli"}
    own = {v["kind"]: v for v in windows if v.get("provider") == next_step.QUOTA_PROVIDER.get(agent)}
    named = "week" if _WEEK_RE.search(text or "") else "5h" if _SESSION_RE.search(text or "") else ""
    view = own.get(named)
    if view and view.get("resets_in_s") is not None and sane(view.get("resets_at")):
        return {"resets_at": view["resets_at"], "source": "quotas"}
    soonest = next_reset(own)
    if soonest and sane(soonest.get("resets_at")):
        return {"resets_at": soonest["resets_at"], "source": "quotas"}
    return None


def card(agent: str, text: str, windows: list[dict], available: dict[str, str],
         now: float | None = None, prefs: dict | None = None) -> dict:
    """What the page draws: the agent, when it resets (or None), and where else to go."""
    now = time.time() if now is None else now
    reset = reset_time(agent, text, windows, now)
    others = [{**a, "label": AGENTS.get(a["agent"], a["agent"])}
              for a in next_step.rank_agents(agent, available, windows, prefs)]
    return {
        "agent": agent, "label": AGENTS.get(agent, agent),
        "resets_at": reset["resets_at"] if reset else None,
        "resets_in_s": reset["resets_at"] - now if reset else None,
        "source": reset["source"] if reset else "",
        "others": others,
    }


# ----------------------------------------------------------------- send at reset

def pending(chat: Any) -> dict | None:
    """The message waiting for the reset, {"at", "note"}, or None."""
    with _lock:
        state = getattr(chat, "_resend", None)
        # Once the owner has written, the card it belonged to is over.
        if not state or state["users"] != _user_turns(chat):
            return None
        return {"at": state["at"], "note": state["note"]}


def _user_turns(chat: Any) -> int:
    return sum(1 for ev in list(getattr(chat, "events", [])) if ev.get("type") == "user")


def schedule(chat: Any, at: float, fire: Callable[[str, str], Any], *, now: float | None = None,
             timer: Callable[..., Any] = threading.Timer,
             keep: Callable[[], Any] | None = None, done: Callable[[], Any] | None = None, on: bool = False) -> dict:
    """Send the owner's last message again once `at` (a unix time) has passed.

    `fire(text, note)` does the sending (and saving); it runs on the timer's thread.
    `keep()` runs once it is set up and before it can go off or be cancelled: the copy in SQLite.
    `done()` runs when this send ends in any way (sent, skipped, cancelled, replaced):
    the route uses it to forget the copy kept in SQLite (GN-140).
    `on` (HX-76) goes on from where the turn was, if it had got anywhere: `note` is then "".
    A second call replaces the first. Raises LimitError when there is nothing to send."""
    now = time.time() if now is None else now
    last = last_message(chat)
    if last and on and did_something(chat):
        last = AFTER_LIMIT, ""
    if last is None:
        raise LimitError("limit_err_nothing")
    if not now < at <= now + MAX_WAIT_S:
        raise LimitError("limit_err_time")
    cancel(chat, emit=False)
    token = object()
    wake = timer(max(0.0, at + SEND_MARGIN_S - now), _fire, args=(chat, token, fire))
    wake.daemon = True
    with _lock:
        chat._resend = {"at": at, "text": last[0], "note": last[1], "users": _user_turns(chat),
                        "token": token, "timer": wake, "done": done}
        chat.resend_at = at           # the idle reaper leaves a conversation that is waiting
    if keep is not None:
        keep()
    wake.start()
    chat.emit("resend", state="scheduled", at=at)
    return {"at": at, "note": last[1]}


def cancel(chat: Any, *, emit: bool = True) -> bool:
    with _lock:
        state = getattr(chat, "_resend", None)
        chat._resend = None
        chat.resend_at = None
    if state is None:
        return False
    state["timer"].cancel()
    _finish(state)
    if emit:
        chat.emit("resend", state="cancelled")
    return True


def _finish(state: dict) -> None:
    done = state.get("done")
    if done is None:
        return
    try:
        done()
    except Exception as exc:
        _log.warning("Could not forget a saved send-at-reset (%s)", type(exc).__name__)


def _fire(chat: Any, token: object, fire: Callable[[str, str], Any]) -> None:
    with _lock:
        state = getattr(chat, "_resend", None)
        if state is None or state["token"] is not token:
            return                        # cancelled or replaced while the timer was running
        chat._resend = None
        chat.resend_at = None
    _finish(state)
    # The owner moved on (wrote, or a turn is running): the old message would be a surprise.
    if (not getattr(chat, "alive", False) or chat.busy or chat.queue_state()["items"]
            or _user_turns(chat) != state["users"]):
        chat.emit("resend", state="skipped")
        return
    try:
        fire(state["text"], state["note"])
    except Exception as exc:  # the timer thread must say what failed, never die silently
        _log.warning("Could not send a chat message again after a usage limit (%s)", type(exc).__name__)
        chat.emit("resend", state="failed")
        return
    chat.emit("resend", state="sent")
