"""GN-226: hold an agent's queue while its usage limit is used up.

On 2026-12-13 Claude Code hit its 5-hour limit in a running task, and the queue then
started each of Claude's queued tasks, which failed within seconds for the same reason.
Now a run that ends on a usage limit (`usage_limits.detect`) is saved as *stopped by
quota* (`Task.limit_stop`, status still "failed"), and while that stop is not released
the queue starts no other task of the same agent. Other agents' tasks keep running, and
no task is ever moved to another agent.

The hold is not stored apart: it is read from the stopped tasks, so a restart keeps it.
It ends (`due`):
  * at the reset time the CLI printed ("resets 9:10pm (Europe/Madrid)"), plus a margin;
  * without one, when the Quotas readings (`quotas.all_windows`) show room again: a
    window read after the stop that is not used up, or one whose reset time has passed
    since the stop, and no window still used up;
  * or when the owner presses "Resume now" on Tasks.
After it ends, one task of that agent starts first (`PROBE_S`): if the limit is in fact
still there, only that one stops, and the hold starts again.
"""

from __future__ import annotations

import time
from typing import Iterable

from . import usage_limits
from .agents import AGENTS
from .next_step import clock_text
from .quotas import next_reset

MARGIN_S = 30.0        # after the reset, so the provider has surely let go (as chat_limit)
PROBE_S = 120.0        # a usage limit stops a run within seconds; two minutes prove there is room
PROVIDER = {"claude-code": "claude", "codex": "codex", "gemini": "gemini", "opencode": "opencode"}


def stop_record(agent: str, line: str, *, now: float, zone: str, windows: list[dict]) -> dict:
    """What `Task.limit_stop` keeps for a run `line` stopped: when it resets and who says so.

    Order: the CLI's own line ("cli"); else the window the line names, then the provider's
    next reset, in what the CLIs report on the Quotas page ("quotas"); else no time ("")."""
    at = usage_limits.reset_at(line, now, zone)
    source = "cli" if at else ""
    if at is None:
        own = {v["kind"]: v for v in windows if v.get("provider") == PROVIDER.get(agent)}
        named = own.get(usage_limits.window(line))
        candidates = [named] if named else []
        candidates.append(next_reset(own))
        for view in candidates:
            when = (view or {}).get("resets_at")
            if (view or {}).get("resets_in_s") is not None and isinstance(when, (int, float)) \
                    and now < when <= now + usage_limits.MAX_WAIT_S:
                at, source = float(when), "quotas"
                break
    return {"agent": agent, "line": line[-500:], "at": now, "resets_at": at, "source": source}


def active(task) -> bool:
    """Whether this task's stop still holds its agent's queue."""
    stop = task.limit_stop or {}
    return bool(stop) and task.status == "failed" and not stop.get("released")


def holds(tasks: Iterable) -> dict[str, dict]:
    """Agent -> its hold: {"agent", "label", "until" (unix time or None), "source",
    "since", "line", "tasks" (ids of the stopped runs, newest first), "to_retry" (those not
    retried yet)}."""
    out: dict[str, dict] = {}
    for task in sorted((t for t in tasks if active(t)), key=lambda t: -(t.limit_stop.get("at") or 0)):
        stop = task.limit_stop
        agent = stop.get("agent") or task.agent
        hold = out.setdefault(agent, {"agent": agent, "label": AGENTS.get(agent, agent), "until": None,
                                      "source": "", "since": stop.get("at") or 0, "line": stop.get("line", ""),
                                      "tasks": [], "to_retry": []})
        hold["tasks"].append(task.id)
        if not stop.get("retry"):
            hold["to_retry"].append(task.id)
        at = stop.get("resets_at")
        if isinstance(at, (int, float)) and (hold["until"] is None or at > hold["until"]):
            hold["until"], hold["source"] = float(at), stop.get("source", "")
    return out


def has_room(agent: str, since: float, windows: list[dict], now: float) -> bool:
    """Whether the Quotas readings say `agent` can work again after a stop at `since`."""
    own = [v for v in windows if v.get("provider") == PROVIDER.get(agent)]
    positive = False
    for v in own:
        reset = v.get("resets_at")
        if isinstance(reset, (int, float)) and since < reset <= now:
            positive = True                   # that window has reset since the stop
        elif (v.get("seen_at") or 0) > since:
            if v.get("verdict") == "exhausted":
                return False                  # read after the stop: still used up
            positive = True
        elif v.get("verdict") == "exhausted":
            return False                      # used up when last read, and not reset since
    return positive


def due(hold: dict, windows: list[dict] | None, now: float) -> str:
    """Why the hold can end now ("time" | "quotas"), or "" while it must go on."""
    if hold.get("until") is not None:
        return "time" if now >= hold["until"] + MARGIN_S else ""
    if windows and has_room(hold["agent"], hold.get("since") or 0, windows, now):
        return "quotas"
    return ""


def release(task, by: str, now: float | None = None) -> None:
    task.limit_stop = {**task.limit_stop, "released": time.time() if now is None else now,
                       "released_by": by}


def view(hold: dict, waiting: int, now: float) -> dict:
    """What Tasks shows about one hold: who, until when and how many tasks wait."""
    until = hold.get("until")
    resume_at = None if until is None else until + MARGIN_S
    return {**hold, "waiting": waiting, "in_s": None if resume_at is None else max(0.0, resume_at - now),
            "resume_at": resume_at, "resume_text": "" if resume_at is None else clock_text(resume_at, now)}
