"""GitHub's rate limit, as GitHub reports it in each answer's headers (TL-05).

GitHub sends ``x-ratelimit-limit``, ``x-ratelimit-remaining``,
``x-ratelimit-reset`` (epoch seconds) and ``x-ratelimit-resource`` ("core",
"graphql", ...) with every API answer, and ``Retry-After`` with a secondary
limit. A rate-limited answer is a 403 or a 429.

`RateGuard` remembers the last numbers per resource and says when reads
should wait:

* after a rate-limited answer, every read waits until the time GitHub gave;
* under `RESERVE` of the limit left, background reads (polling the checks of a
  task's pull request, the task inbox) wait for the reset, so page opens and
  Merge now keep the rest.

Standard library only: it is fed plain status codes and header mappings.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping

RESERVE = 0.10          # below this share left, background reads wait for the reset
DEFAULT_PAUSE = 60      # seconds, when a rate-limited answer gives no time at all


def _int(value: str | None) -> int | None:
    try:
        return int(str(value).strip()) if value is not None else None
    except ValueError:
        return None


def is_rate_limited(status: int, headers: Mapping[str, str], text: str = "") -> bool:
    """True for GitHub's "slow down" answers: a 429, or a 403 that says so."""
    if status == 429:
        return True
    if status != 403:
        return False
    return (headers.get("x-ratelimit-remaining") == "0" or headers.get("retry-after") is not None
            or "rate limit" in text.lower())


def clock_time(epoch: float) -> str:
    """'14:05': the local time a pause ends."""
    return time.strftime("%H:%M", time.localtime(epoch))


class RateGuard:
    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._left: dict[str, tuple[int, int, float]] = {}   # resource -> (remaining, limit, reset)
        self._until = 0.0                                      # GitHub said stop until then

    def now(self) -> float:
        return self._clock()

    def note(self, status: int, headers: Mapping[str, str], text: str = "") -> float:
        """Record one answer. Returns the epoch GitHub said to wait until, or 0."""
        now = self._clock()
        remaining = _int(headers.get("x-ratelimit-remaining"))
        limit = _int(headers.get("x-ratelimit-limit"))
        reset = _int(headers.get("x-ratelimit-reset")) or 0
        resource = headers.get("x-ratelimit-resource") or "core"
        with self._lock:
            if remaining is not None and limit:
                self._left[resource] = (remaining, limit, float(reset))
            if not is_rate_limited(status, headers, text):
                return 0.0
            retry = _int(headers.get("retry-after"))
            if retry is not None:
                until = now + max(retry, 1)
            elif reset > now:
                until = float(reset)
            else:
                until = now + DEFAULT_PAUSE
            self._until = max(self._until, until)
            return until

    def paused_until(self, *, background: bool = False, resource: str = "core") -> float:
        """0 when a read may go now; otherwise the epoch it may go again."""
        now = self._clock()
        with self._lock:
            if self._until > now:
                return self._until
            left = self._left.get(resource)
            if background and left is not None:
                remaining, limit, reset = left
                if reset > now and remaining < limit * RESERVE:
                    return reset
        return 0.0

    def notice(self, *, background: bool = False) -> str:
        """'GitHub paused until 14:05', or '' when it is not paused."""
        until = self.paused_until(background=background)
        return f"GitHub paused until {clock_time(until)}" if until else ""
