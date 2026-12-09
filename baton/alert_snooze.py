"""Snooze one machine alert for a while (GN-189).

A snooze covers one alert kind of one machine (e.g. this PC's RAM) and ends at
a fixed time. While it lasts the alert is still opened, stored and shown on
`/machines`; only the Telegram and webhook messages are held back. New-login
alerts can never be snoozed: an unknown session must always reach the owner.

The three lengths are the same on Telegram and on `/machines`:
"1h", "4h" and "morning" (the next 08:00 in the quiet-hours time zone).
"""

from __future__ import annotations

import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .alerts import snoozable
from .notify_preferences import NotificationPreferences

CHOICES = ("1h", "4h", "morning")
_SECONDS = {"1h": 3600.0, "4h": 4 * 3600.0}


def until_for(choice: str, prefs: NotificationPreferences, now: float | None = None) -> float:
    """When a snooze picked now ends. ValueError for an unknown choice."""
    moment = time.time() if now is None else float(now)
    if choice in _SECONDS:
        return moment + _SECONDS[choice]
    if choice == "morning":
        return prefs.tomorrow(datetime.fromtimestamp(moment, ZoneInfo(prefs.quiet_zone)))
    raise ValueError(f"Unknown snooze length: {choice!r}")


def clock_text(until: float, zone: str) -> str:
    """"HH:MM" of the end, in the owner's time zone (the quiet-hours one)."""
    return datetime.fromtimestamp(until, ZoneInfo(zone)).strftime("%H:%M")


def apply(alerts, prefs: NotificationPreferences, *, machine_id: str, kind: str, choice: str,
          machine_name: str = "", now: float | None = None) -> tuple[float, str]:
    """Snooze `kind` on `machine_id`; returns the end time and its "HH:MM".

    ValueError when the kind cannot be snoozed or the choice is unknown."""
    if not machine_id or not snoozable(kind):
        raise ValueError(f"This alert cannot be snoozed: {kind!r}")
    until = until_for(choice, prefs, now)
    alerts.snooze(machine_id, kind, until, machine_name=machine_name, now=now)
    return until, clock_text(until, prefs.quiet_zone)
