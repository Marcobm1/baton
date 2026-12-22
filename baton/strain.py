"""HX-91: when this computer has too much on it to go on well: for a while, not for a peak.

Read from the samples Huo keeps already (about one a minute), so a page that shows the list costs nothing more.
Three things count: the memory, the disk and the processor. A warning, and nothing is ended by itself.
"""

from __future__ import annotations

from typing import Any

# (what, column of the sample, from here on, in how many of the last samples)
LIMITS = (("memory", "ram_pct", 94.0, 2), ("disk", "disk_pct", 97.0, 1), ("cpu", "cpu_pct", 97.0, 3))
STALE = 240.0                   # seconds: an older sample says nothing of now


def warning(samples: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    """[{"what", "value"}] of what is over its limit, newest sample first in `samples`."""
    fresh = [s for s in samples if now - float(s["ts"]) < STALE]
    found = []
    for what, column, limit, times in LIMITS:
        last = [s[column] for s in fresh[:times]]
        if len(last) == times and all(value is not None and value >= limit for value in last):
            found.append({"what": what, "value": round(last[0])})
    return found
