"""Task rows as three-line cards and the times shown for a task (GN-110).

A row on /tasks reads, top to bottom:

    ● Fix the login page                         5m ago
    Failed · Timed out                (or "Your turn · Open PR", a summary line, the last step)
    me/app · Claude Code · opus · ran 4m

and a running task's page says "running 6m · last step 3m ago", in amber once
nothing has happened for STALE_AFTER seconds. Everything here is computed from
the stored task and, for running tasks, the log file's modification time: no
log is read, so the list stays cheap to render every ten seconds.

The runner stamps each step with the local time of day only ("12:04:31 Running
claude-code…"), and steps are coarse: one "Running …" step can be followed by
twenty minutes of agent work. So "last step" means the latest sign of life:
the newer of the last step's stamp and the log's mtime (the agent's output goes
to the log as it works).
"""

from __future__ import annotations

import datetime as dt
import re
import time

from . import task_plan, task_questions
from .artifacts import parse_structured_report
from .github import parse_pr_url

STALE_AFTER = 600       # seconds with no new step or log output before the time turns amber
_STEP_TIME = re.compile(r"^(\d{2}):(\d{2}):(\d{2}) ")

# English messages the runner stores for a failed task -> the short word shown in
# the row (i18n key fail_<kind>). Anything else shows "Failed" plus the message.
_FAILURES = [
    ("timeout", re.compile(r"took longer than \d+ minutes|^Stopped after \d+ minutes")),
    ("quota", re.compile(r"usage limit|rate limit|quota", re.I)),
    ("exit", re.compile(r"stopped with exit code")),
    ("chain", re.compile(r"^Chain stopped")),
    ("hot", re.compile(r"GPU temperature")),
    ("interrupted", re.compile(r"stopped while this task was running")),
    ("policy", re.compile(r"^Policy violation|^Managed worker changed")),
]


# GN-148: a monochrome mark before the agent's name (letters, drawn in the text colour: no
# provider colours, which tire the eye). The word next to it still names the agent.
AGENT_MARKS = {"claude-code": "Cc", "codex": "Cx", "gemini": "G", "opencode": "Oc", "local": "L", "cloud": "☁"}

# GN-148: the PR checks chip: open_pulls() state -> (i18n key, css class). "none" shows nothing.
PR_CHIPS = {"passed": ("pr_chip_ready", "pr-ok"), "failed": ("pr_chip_failing", "pr-bad"),
            "pending": ("pr_chip_running", "pr-muted")}


def pr_checks_chip(task, pulls_by_repo: dict[str, list[dict]]) -> tuple[str, str] | None:
    """The chip (i18n key, css class) for a finished task whose pull request is still open.

    `pulls_by_repo` is Hub.open_pulls() per repo (cached), so a PR missing from it is not
    open any more and gets no chip."""
    if task.status != "done" or not task.pr_url or task.merged:
        return None
    ref = parse_pr_url(task.pr_url)
    if not ref:
        return None
    for pull in pulls_by_repo.get(ref[0], []):
        if pull.get("number") == ref[1]:
            return PR_CHIPS.get(pull.get("checks", "none"))
    return None


def step_text(step: str) -> str:
    """A step without the runner's "HH:MM:SS " stamp."""
    return _STEP_TIME.sub("", step or "", count=1)


def step_time(step: str, now: float) -> float | None:
    """When a step was recorded, from its local "HH:MM:SS" stamp (None without one).

    The stamp has no date: it is taken as today, or yesterday when that would put
    it in the future (a run that went past midnight)."""
    m = _STEP_TIME.match(step or "")
    if not m:
        return None
    h, mi, s = (int(g) for g in m.groups())
    if h > 23 or mi > 59 or s > 59:
        return None
    day = time.localtime(now)
    ts = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, h, mi, s, 0, 0, -1))
    return ts - 86400 if ts > now + 60 else ts


def last_activity(task, log_mtime: float | None, now: float) -> float | None:
    """The latest sign of life of a running task: its last step or its log's mtime."""
    seen = [x for x in (step_time(task.steps[-1], now) if task.steps else None, log_mtime, task.started_at)
            if x is not None]
    return max(seen) if seen else None


def short_duration(seconds: float | None) -> str:
    """'45s', '4m', '1h 05m', '2d 3h' (the same shape static/task-live.js writes)."""
    if seconds is None:
        return ""
    s = int(max(0, seconds))
    if s < 60:
        return f"{s}s"
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m:02d}m"
    return f"{m}m"


def relative_time(ts: float | None, now: float, t: dict) -> str:
    """'just now', '5m ago', '3h ago', '2d ago', then the date after a week."""
    if not ts:
        return ""
    s = max(0, now - ts)
    if s < 60:
        return t["time_now"]
    if s < 3600:
        amount = f"{int(s // 60)}m"
    elif s < 86400:
        amount = f"{int(s // 3600)}h"
    elif s < 7 * 86400:
        amount = f"{int(s // 86400)}d"
    else:
        return time.strftime("%Y-%m-%d", time.localtime(ts))
    return t["time_ago"] % amount


def failure_kind(message: str) -> str:
    """The short failure word's key for a stored failure message ("" = plain "Failed")."""
    for kind, pattern in _FAILURES:
        if pattern.search(message or ""):
            return kind
    return ""


def _plain(line: str) -> str:
    """One Markdown line as plain text for a one-line preview."""
    line = re.sub(r"^\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)", "", line)
    line = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", line)        # [text](url) -> text
    line = re.sub(r"(\*\*|__|`)", "", line)
    return re.sub(r"^(?:Summary|Resumen):\s*", "", line.strip(), flags=re.I)


def summary_line(summary: str) -> str:
    """The first line of a task's summary (its "Summary:" section when structured)."""
    structured = parse_structured_report(summary)
    text = structured.get("summary", "") if structured else (summary or "")
    for raw in text.splitlines():
        line = _plain(raw)
        if line and not re.fullmatch(r"BATON_SUMMARY_(?:BEGIN|END)", line):
            return line[:300]
    return ""


def _took(task) -> float | None:
    """How long a finished task ran (None if it never started or its clock went backwards)."""
    if task.finished and task.started_at and task.finished_at and task.finished_at >= task.started_at:
        return task.finished_at - task.started_at
    return None


def _question(task):
    """AO-04: the question a running task's agent waits on, or None."""
    if task.status != "running":
        return None
    return task_questions.pending(getattr(task, "questions", None))


def _plan(task):
    """AO-07: the plan a running task waits to have approved, or None."""
    return task_plan.waiting(task) if getattr(task, "plan", None) else None


def needs_owner(task) -> bool:
    """Waiting on the owner: an open pull request to merge, an owner checkpoint in the queue,
    a question from a running task's agent (AO-04) or its plan to approve (AO-07).

    A pull request GitHub says was closed without merging waits on nobody (GN-229)."""
    if task.status == "running":
        return _question(task) is not None or _plan(task) is not None
    if task.status == "done" and task.pr_url and not task.merged and not getattr(task, "pr_closed", False):
        return True
    return task.status == "queued" and (task.message or "").startswith("Waiting at an owner checkpoint")


def needs_owner_key(task) -> str:
    """What the "Needs you" badge counts for a task (GN-112), or "" when it waits on nobody.

    "<id>:pr" for an open pull request and "<id>:checkpoint" for an owner checkpoint,
    so a task seen at its checkpoint counts again when it later opens a pull request;
    "<id>:ask-<question id>" for a question, so each new question counts again, and
    "<id>:plan-<round>" for a plan (AO-07), so a changed plan counts again.
    The browser keeps the keys already seen in localStorage (static/needs-you.js)."""
    if not needs_owner(task):
        return ""
    if _plan(task) is not None:
        return f"{task.id}:{task_plan.round_id(len(task_plan.rounds(task)))}"
    question = _question(task)
    if question is not None:
        return f"{task.id}:ask-{question['id']}"
    return f"{task.id}:{'pr' if task.status == 'done' else 'checkpoint'}"


def needs_owner_keys(tasks) -> list[str]:
    """The badge's keys for these tasks, in their order, without the ones that wait on nobody."""
    return [key for key in map(needs_owner_key, tasks) if key]


def snooze_key(task) -> str:
    """What "Later" puts off for a task row (GN-155), or "" when the row has no "Later".

    The "Needs you" key for a "Your turn" row, "<id>:failed" for a failed one. The key
    names the item's state, so a snooze ends by itself when the state changes: a task
    put off at its checkpoint is back once it opens a pull request."""
    key = needs_owner_key(task)
    if key:
        return key
    return f"{task.id}:failed" if task.status == "failed" else ""


def waiting_since(task) -> float:
    """When a task started waiting on the owner: its finish for a PR, its creation for a
    checkpoint, the moment its agent asked for a question."""
    plan = _plan(task)
    if plan is not None:
        return float(plan.get("at") or 0.0)
    question = _question(task)
    if question is not None:
        return float(question.get("asked_at") or 0.0)
    if task.status == "done" and task.finished_at:
        return task.finished_at
    return task.created_at or 0.0


def next_for_you(tasks, exclude_id: str = "", limit: int = 10) -> list[dict]:
    """The tasks that wait on the owner, oldest wait first, for "Next for you: … →" (GN-155).

    The browser shows the first one it has not put off ("Later" is per device), so a
    few extra come along; the task being looked at is left out."""
    waiting = [x for x in tasks if x.id != exclude_id and needs_owner(x)]
    waiting.sort(key=waiting_since)
    return [{"key": needs_owner_key(x), "href": f"/tasks/{x.id}", "title": x.title}
            for x in waiting[:limit]]


def card(task, now: float, t: dict, log_mtime: float | None = None,
         pulls_by_repo: dict[str, list[dict]] | None = None) -> dict:
    """What the three lines of a task's row show, besides title, repo and agent.

    `line2` is one of:
      {"kind": "failed", "word": "...", "text": "..."}   the failure word (+ message if unknown)
      {"kind": "turn"}                                   your turn: open PR / owner checkpoint
      {"kind": "step", "text": "...", "stale": bool}     a running task's last step
      {"kind": "queue"}                                  the queue line (position, waiting for)
      {"kind": "text", "text": "..."}                    the summary's first line or the message
      {"kind": ""}                                       nothing to say
    """
    out: dict = {"line2": {"kind": ""}, "when": None, "duration": "", "stale": False, "idle": "", "needs_key": "",
           "mark": AGENT_MARKS.get("cloud" if task.where == "cloud" else task.agent, ""),
           "pr_chip": None, "snooze_key": snooze_key(task)}
    chip = pr_checks_chip(task, pulls_by_repo or {})
    if chip:
        out["pr_chip"] = {"text": t[chip[0]], "cls": chip[1]}
    out["when"] = (task.finished_at if task.finished and task.finished_at else
                   task.started_at if task.status == "running" and task.started_at else task.created_at)
    out["when_text"] = relative_time(out["when"], now, t)
    out["when_age"] = int(max(0, now - out["when"])) if out["when"] else 0   # static/ago.js (TL-12)
    # UTC: valid for <time datetime> and safe on Windows, where astimezone() fails before 1970 + a day.
    out["when_iso"] = (dt.datetime.fromtimestamp(out["when"], dt.timezone.utc).isoformat(timespec="seconds")
                       if out["when"] else "")
    if task.status == "running":
        if task.started_at:
            out["duration"] = t["running_for"] % short_duration(now - task.started_at)
        seen = last_activity(task, log_mtime, now)
        out["stale"] = seen is not None and now - seen > STALE_AFTER
        if seen is not None:
            out["idle"] = t["last_step_ago"] % short_duration(now - seen)
        out["line2"] = {"kind": "step", "text": step_text(task.steps[-1]) if task.steps else "",
                        "stale": out["stale"]}
        question = _question(task)
        if question is not None:
            # AO-04: "Your turn · Use SQLite or JSON?" (the agent's text, escaped by the page).
            out["line2"] = {"kind": "turn", "text": str(question.get("text") or "")}
            out["needs_key"] = needs_owner_key(task)
        elif _plan(task) is not None:
            # AO-07: "Your turn · Plan to approve".
            out["line2"] = {"kind": "turn", "text": "", "label": t.get("plan_waiting", "")}
            out["needs_key"] = needs_owner_key(task)
        return out
    if _took(task) is not None:
        out["duration"] = t["ran_for"] % short_duration(_took(task))
    if needs_owner(task):
        out["line2"] = {"kind": "turn"}
        out["needs_key"] = needs_owner_key(task)
    elif task.status == "failed":
        kind = "limit_stop" if getattr(task, "limit_stop", None) else failure_kind(task.message)
        out["line2"] = {"kind": "failed", "word": t["fail_" + kind] if kind else t["st_failed"].capitalize(),
                        "text": "" if kind else (task.message or "")}
    elif task.status == "queued" and task.where == "local":
        out["line2"] = {"kind": "queue"}
    else:
        text = summary_line(task.summary) or task.message or ""
        if text:
            out["line2"] = {"kind": "text", "text": text}
    return out


def timing(task, now: float, log_mtime: float | None) -> dict:
    """The task page's time line: running for, last sign of life (and whether it is stale), took."""
    out = {"started": task.started_at, "activity": None, "stale": False, "took": ""}
    if task.status == "running":
        out["activity"] = last_activity(task, log_mtime, now)
        out["stale"] = out["activity"] is not None and now - out["activity"] > STALE_AFTER
    elif _took(task) is not None:
        out["took"] = short_duration(_took(task))
    return out
