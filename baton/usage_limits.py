"""GN-226: what each agent CLI prints when the account's usage limit stops it.

The one place for these patterns. `task_report` (the task page, GN-111), the chat's
usage-limit card (GN-116) and the queue hold (GN-226, `Runner._limit_stop`) all read them.

Real lines, from task logs on the owner's PC (2026-12-02 and 2026-12-13):
  Claude Code: "You've hit your 5-hour limit · resets 9:10pm (Europe/Madrid)"
  Codex:       "ERROR: You’ve hit your usage limit. Upgrade to Pro (...) or try again at 11:30 AM."
Gemini and OpenCode had not hit a limit on this PC yet; their patterns follow the wording
the CLIs and their providers document ("RESOURCE_EXHAUSTED", "exhausted your capacity",
"Rate limit exceeded", "429 Too Many Requests"). A wrong guess here costs a held queue,
so a task only counts as stopped by a limit when its agent exited with an error and the
line is among the last ones it printed.

`reset_at()` reads the reset time a line gives, in the zone the line names
("(Europe/Madrid)") or else the owner's own zone (Settings > Notifications).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_WAIT_S = 8 * 86400        # a week's window plus a day: anything further is not a reset time

# Any wording of a usage limit (broad: the chat card and the task page's "failed on quota").
LIMIT_RE = re.compile(
    r"rate.limit|usage.limit|hit your [\w -]{0,20}limit|"
    r"quota.{0,30}(?:exceed|exhaust)|out of (?:usage|credits|extra usage)|"
    r"insufficient_quota|too many requests|resource.exhausted|exhausted your (?:capacity|quota)",
    re.I)

# GN-111: Codex and OpenCode only count as stopped by a limit when one of the last lines is
# an error the CLI printed ("ERROR: …", "Error: …", "AI_APICallError: …", a JSON error event),
# not when the agent's own answer talks about rate limits.
ERROR_LINE_RE = re.compile(r"(?:^|[\s\[\]()>|■│])(?:[A-Za-z_]*Error|ERROR|error)\b\s*[:\]]"
                           r"|stream error|\"type\"\s*:\s*\"(?:error|turn\.failed)\"")

# Claude Code prints its own line, alone, as the run's result.
_CLAUDE_RE = re.compile(r"(?:you've|you’ve|you have) hit your [\w -]{0,20}limit"
                        r"|claude ai usage limit reached|out of extra usage", re.I)
# Gemini: the API's status or the CLI's own sentence count alone; the generic words
# (LIMIT_RE) only on an error line, like Codex and OpenCode.
_GEMINI_RE = re.compile(r"resource.exhausted|exhausted your (?:capacity|quota)|"
                        r"quota will reset", re.I)

TAIL_LINES = 8

_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MONTH = r"(?P<month>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?:{_MONTH}\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?,?\s*(?P<year>\d{{4}})?,?\s*(?:at\s+)?)?"
_CLOCK = r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<ampm>[ap]\.?m\.?)?"
_ZONE = r"(?:\s*\((?P<zone>[A-Za-z_]+(?:/[A-Za-z0-9_+-]+){1,2}|UTC)\))?"
# Claude "resets 9:10pm (Europe/Madrid)", "resets Dec 15, 9am (Europe/Madrid)";
# Codex "try again at 11:30 AM", "try again at Dec 3rd, 2026 11:30 AM".
_AT_RE = re.compile(rf"(?:resets?(?:\s+at)?|try again at|available again at)\s+{_DATE}{_CLOCK}{_ZONE}", re.I)
_EPOCH_RE = re.compile(r"limit reached\s*\|\s*(\d{9,11})\b", re.I)
# Gemini "Your quota will reset after 2h13m5s", "Please retry in 45.2s", "resets in 3 hours".
_AFTER_RE = re.compile(r"(?:reset after|retry in|retry after|resets? in|try again in)\s+"
                       r"(?P<span>(?:\d+(?:\.\d+)?\s*(?:h|hours?|m|min(?:utes?)?|s|sec(?:onds?)?)\s*,?\s*(?:and\s+)?)+)",
                       re.I)
_PART_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(h|m|s)", re.I)
_WEEK_RE = re.compile(r"week", re.I)
_SESSION_RE = re.compile(r"5.?hour|session", re.I)


def is_limit_text(text: str) -> bool:
    """Whether a CLI's error text says the account's usage limit stopped it (broad)."""
    return bool(LIMIT_RE.search(text or ""))


def _tail(output: str, n: int = TAIL_LINES) -> list[str]:
    return [line.strip() for line in (output or "").splitlines() if line.strip()][-n:]


def detect(agent: str, output: str) -> str:
    """The line where `agent` said its usage limit stopped it, or "".

    `output` is what the agent printed in a run that exited with an error; only the
    last lines count. Local AI has no account, so it never hits one."""
    tail = _tail(output)
    for line in reversed(tail):
        if agent == "claude-code":
            hit = _CLAUDE_RE.search(line)
        elif agent == "gemini":
            hit = _GEMINI_RE.search(line) or (ERROR_LINE_RE.search(line) and LIMIT_RE.search(line))
        elif agent in ("codex", "opencode"):
            hit = ERROR_LINE_RE.search(line) and LIMIT_RE.search(line)
        else:
            hit = None
        if hit:
            return line[-1000:]
    return ""


def window(line: str) -> str:
    """The window the line names: "week", "5h" or "" (it does not say)."""
    if _WEEK_RE.search(line or ""):
        return "week"
    return "5h" if _SESSION_RE.search(line or "") else ""


def _zone(name: str | None, fallback: str) -> ZoneInfo:
    for candidate in (name, fallback, "UTC"):
        if not candidate:
            continue
        try:
            return ZoneInfo(candidate)
        except (ValueError, ZoneInfoNotFoundError):
            continue
    return ZoneInfo("UTC")


def reset_at(line: str, now: float, zone: str) -> float | None:
    """The unix time the line says the limit resets, or None.

    A clock with no date is the next time it comes round (today, else tomorrow).
    A time in the past or more than 8 days away is not a reset time."""
    text = line or ""

    def sane(at: float) -> float | None:
        return at if now < at <= now + MAX_WAIT_S else None

    found = _EPOCH_RE.search(text)
    if found:
        return sane(float(found.group(1)))
    found = _AFTER_RE.search(text)
    if found:
        span = sum(float(n) * {"h": 3600, "m": 60, "s": 1}[u.lower()]
                   for n, u in _PART_RE.findall(found.group("span")))
        return sane(now + span) if span > 0 else None
    found = _AT_RE.search(text)
    if not found:
        return None
    hour, minute = int(found["hour"]), int(found["minute"] or 0)
    ampm = (found["ampm"] or "").replace(".", "").lower()
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm == "pm" else 0)
    elif not found["minute"]:
        return None                    # a bare number ("resets 3") is not a clock
    if hour > 23 or minute > 59:
        return None
    tz = _zone(found["zone"], zone)
    local_now = datetime.fromtimestamp(now, tz)
    try:
        if found["month"]:
            year = int(found["year"]) if found["year"] else local_now.year
            moment = datetime(year, _MONTHS[found["month"][:3].lower()], int(found["day"]),
                              hour, minute, tzinfo=tz)
            if not found["year"] and moment.timestamp() < now - 86400:
                moment = moment.replace(year=year + 1)   # "Jan 2" read on Dec 30
        else:
            moment = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if moment.timestamp() <= now:
                day = moment.date() + timedelta(days=1)
                moment = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
    except ValueError:
        return None                    # "Feb 30"
    return sane(moment.timestamp())
