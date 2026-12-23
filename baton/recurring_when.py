"""When a recurring template runs (TL-16, HX-79; docs/recurring-tasks.md).

Five ways, `timing`:

- `days`: some weekdays at one or several times of the day.
- `every`: every so many minutes on those weekdays, all day or only between two hours. It counts from
  the first hour of each day, not from the last run: what he reads on the page is when it runs.
- `once`: one date and time.
- `hook`: when its address is called (`hooks.py`). It has no slots.
- `opened`: when an issue or a pull request is opened in a repository (HX-80, `routes/flow_steps.opened`), or something else happens
  in it that wakes a helper (HX-122, `recurring.WAKES`). Neither has this.

A slot is a wall-clock time in his zone, as unix seconds.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_log = logging.getLogger(__name__)

DAYS, EVERY, ONCE, HOOK, OPENED = TIMINGS = ("days", "every", "once", "hook", "opened")
DEFAULT_ZONE = "Europe/Madrid"
LEAST_EVERY, MOST_EVERY = 15, 24 * 60       # minutes
MAX_TIMES = 12                              # times of one day
MAX_AHEAD = 366 * 86400                     # how far a "once" may be
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_HOURS = re.compile(rf"({CLOCK.pattern})-({CLOCK.pattern})")


def check(t: Any) -> None:
    """Refuse a template whose schedule means nothing; the message names the text for the page."""
    times = t.at.split(" ")
    if not all(CLOCK.fullmatch(at) for at in times) or len(set(times)) != len(times) or len(times) > MAX_TIMES:
        raise ValueError("rt_invalid_time")
    if not t.weekdays or any(not isinstance(d, int) or not 0 <= d <= 6 for d in t.weekdays) or len(set(t.weekdays)) != len(t.weekdays):
        raise ValueError("rt_invalid_days")
    if t.timing not in TIMINGS:
        raise ValueError("rt_invalid")
    if t.timing == EVERY and (type(t.every) is not int or not LEAST_EVERY <= t.every <= MOST_EVERY):
        raise ValueError("rt_invalid_every")
    if t.hours and (not (found := _HOURS.fullmatch(t.hours)) or found[1] == found[2]):
        raise ValueError("rt_invalid_hours")
    if t.timing == ONCE and not t.once_at > 0:
        raise ValueError("rt_invalid_once")


def _minutes(at: str) -> int:
    return int(at[:2]) * 60 + int(at[3:])


def times(t: Any) -> list[str]:
    """The times of one of its days. An hour that goes past midnight belongs to the day it falls on."""
    if t.timing == DAYS:
        return sorted(t.at.split(" "))
    if t.timing != EVERY:
        return []
    start, end = (_minutes(x) for x in t.hours.split("-")) if t.hours else (0, 1439)
    if end < start:
        end += 1440
    return sorted({f"{m % 1440 // 60:02d}:{m % 60:02d}" for m in range(start, end + 1, t.every)})


def a_week(t: Any) -> int:
    """How many times a week it runs by its schedule."""
    return len(times(t)) * len(t.weekdays)


def zone_info(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or DEFAULT_ZONE)
    except (ValueError, ZoneInfoNotFoundError):
        _log.warning("Recurring tasks: unknown time zone %r, using %s", name, DEFAULT_ZONE)
        return ZoneInfo(DEFAULT_ZONE)


def moment(day: date, at: str, zone: ZoneInfo) -> float:
    hour, minute = (int(x) for x in at.split(":"))
    # A time the clocks skip in spring (02:30 on that Sunday) is read with the offset
    # before the change, so it still happens once, an hour later on the wall clock.
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone).timestamp()


def latest_slot(t: Any, now: float, zone_name: str) -> float | None:
    """The newest slot of `t` at or before `now` (unix seconds)."""
    if t.timing not in (DAYS, EVERY):
        return t.once_at if t.timing == ONCE and t.once_at <= now else None
    zone, clock = zone_info(zone_name), times(t)
    today = datetime.fromtimestamp(now, zone).date()
    for back in range(8):
        day = today - timedelta(days=back)
        past = [slot for at in clock if (slot := moment(day, at, zone)) <= now] if day.weekday() in t.weekdays else []
        if past:
            return max(past)
    return None


def next_slot(t: Any, now: float, zone_name: str) -> float | None:
    """The first slot of `t` after `now`, for the page ("Next: Mon 09:00")."""
    if t.timing not in (DAYS, EVERY):
        return t.once_at if t.timing == ONCE and t.once_at > now else None
    zone, clock = zone_info(zone_name), times(t)
    today = datetime.fromtimestamp(now, zone).date()
    for ahead in range(9):
        day = today + timedelta(days=ahead)
        coming = [slot for at in clock if (slot := moment(day, at, zone)) > now] if day.weekday() in t.weekdays else []
        if coming:
            return min(coming)
    return None


def week_start(now: float, zone_name: str) -> float:
    """Monday 00:00 of the week of `now`, in his zone: the weekly cap counts from it."""
    zone = zone_info(zone_name)
    today = datetime.fromtimestamp(now, zone).date()
    monday = today - timedelta(days=today.weekday())
    return datetime(monday.year, monday.month, monday.day, tzinfo=zone).timestamp()


# ------------------------------------------------------------------ what the form sends

def parse_weekdays(values: list[str] | tuple[str, ...]) -> tuple[int, ...]:
    """The form's checked days ("0" to "6") as sorted ints; anything else is refused."""
    days = set()
    for value in values:
        if value not in {str(d) for d in range(7)}:
            raise ValueError("rt_invalid_days")
        days.add(int(value))
    return tuple(sorted(days))


def parse_times(values: list[str]) -> str:
    """The form's times, in order and once each. An empty one is a row he left alone."""
    return " ".join(sorted({v.strip() for v in values if v.strip()}))


def parse_every(number: str, unit: str) -> int:
    if not number.strip().isdecimal() or len(number.strip()) > 4 or unit not in ("m", "h"):
        raise ValueError("rt_invalid_every")
    return int(number) * (60 if unit == "h" else 1)


def parse_hours(start: str, end: str) -> str:
    start, end = start.strip(), end.strip()
    if bool(start) != bool(end):
        raise ValueError("rt_invalid_hours")
    return f"{start}-{end}" if start else ""


def parse_once(value: str, zone_name: str, now: float) -> float:
    """A date and time of the form ("2026-12-24T09:00"), in his zone, still to come."""
    try:
        there = datetime.strptime(value.strip()[:16], "%Y-%m-%dT%H:%M")
    except ValueError:
        raise ValueError("rt_invalid_once") from None
    return later(moment(there.date(), there.strftime("%H:%M"), zone_info(zone_name)), now)


def later(at: float, now: float) -> float:
    if not now < at <= now + MAX_AHEAD:
        raise ValueError("rt_invalid_once")
    return at
