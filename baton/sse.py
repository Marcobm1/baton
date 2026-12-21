"""Frames shared by Huo's live streams (TL-07, docs/live-updates.md).

A comment line (`: keepalive`) keeps a proxy from closing a quiet stream, but a
page never sees it. `PING` is a real event: `static/stream.js` counts it as a
frame, so a stream that sends nothing for 40 s is a dead socket and reopens.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

# The data line matters: an event with empty data is never dispatched to the page.
PING = "event: ping\ndata: {}\n\n"
PING_SECONDS = 15.0


class Bell:
    """Wakes the open streams of something that changes in another thread (HX-23, HX-24).

    A stream that waits in a thread of the pool holds one for as long as the page is open, and
    the pool is small and shared by every request. These wait in the event loop instead."""

    def __init__(self) -> None:
        self._ears: set[Callable[[], None]] = set()

    def ring(self) -> None:
        for wake in list(self._ears):
            wake()

    def listen(self) -> Ear:
        return Ear(self._ears)


class Ear:
    """One stream's side. `clear()` before reading what changed, then `wait()`."""

    def __init__(self, ears: set[Callable[[], None]]):
        self._ears, self._loop, self._rang = ears, asyncio.get_running_loop(), asyncio.Event()

    def _wake(self) -> None:
        if not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._rang.set)

    def __enter__(self) -> Ear:
        self._ears.add(self._wake)
        return self

    def __exit__(self, *_: object) -> None:
        self._ears.discard(self._wake)

    def clear(self) -> None:
        self._rang.clear()

    async def wait(self, seconds: float) -> bool:
        """True when it rang, False when the time passed."""
        try:
            await asyncio.wait_for(self._rang.wait(), seconds)
        except TimeoutError:
            return False
        return True
