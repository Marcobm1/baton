"""HX-91: the moments he can put a conversation off until, in the words of the page and in his order.

Each is one line of the setting `chat_snooze`: `in 90` (minutes from now), `day 1 09:00` (0 today, 1 tomorrow)
or `week 1 09:00` (the next Monday; 7 is Sunday). The page works out the moment, with the clock of the device.
"""

from __future__ import annotations

import re

USUAL = "in 60\nday 0 20:00\nday 1 09:00\nweek 1 09:00"
MOST = 8
FOREVER = 32503680000.0         # "until I bring it back": the year 3000
_LINE = re.compile(r"in ([1-9]\d{0,5})|day ([01]) ([01]\d|2[0-3]):([0-5]\d)|week ([1-7]) ([01]\d|2[0-3]):([0-5]\d)")


def clean(raw: str) -> str:
    """The lines as they are kept. ValueError for one that is no moment."""
    lines = list(dict.fromkeys(" ".join(line.split()) for line in raw.splitlines() if line.strip()))
    if len(lines) > MOST or not all(_LINE.fullmatch(line) for line in lines):
        raise ValueError(raw[:80])
    return "\n".join(lines)


def chosen(raw: str) -> list[str]:
    try:
        return (clean(raw) or USUAL).splitlines()
    except ValueError:                       # silent: written by a version that knew other words
        return USUAL.splitlines()
