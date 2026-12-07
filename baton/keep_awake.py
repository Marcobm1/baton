"""GN-153: keep the PC awake while tasks run.

A sleeping PC stops every agent mid-task, and after it wakes Huo shows those
tasks as "Interrupted". With the switch on `/machines` turned on, Huo asks
Windows not to sleep while at least one local task runs, and lets go 60 seconds
after the last one ends (so a short gap between two queued tasks does not let
the PC drop off).

How: `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` is the call
Windows offers programs that must not be interrupted (video players, backups).
It belongs to the *thread* that makes it and lasts until that thread calls it
again with `ES_CONTINUOUS` alone, or ends. So one long-lived thread of its own
makes every call; a request handler's thread would lose it at once.

What it does not do: the screen still turns off (`ES_DISPLAY_REQUIRED` is not
asked for), and it only stops *idle* sleep. Closing the lid, the Start menu's
Sleep, a low battery or Windows Update can still put the PC to sleep.
`powercfg /requests` lists Huo's request while it holds one.

Off by default: it overrides the owner's power plan, so it is a visible choice.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable

from . import db

ENABLED_KEY = "keep_awake"
LINGER = 60.0          # seconds the PC stays awake after the last task ends
POLL = 10.0            # seconds between looks at the queue

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

_log = logging.getLogger(__name__)


def _windows_call() -> Callable[[int], int] | None:
    """`kernel32.SetThreadExecutionState`, or None off Windows."""
    if os.name != "nt":
        return None
    import ctypes

    fn = ctypes.windll.kernel32.SetThreadExecutionState
    fn.argtypes = [ctypes.c_uint32]
    fn.restype = ctypes.c_uint32
    return fn


class KeepAwake:
    """Holds a "system required" request while `busy()` is true and the switch is on.

    `tick()` makes the decision; the thread started by `start()` calls it every
    POLL seconds. Tests call `tick()` directly with a fake `set_state` and clock."""

    def __init__(self, data_dir, busy: Callable[[], bool], *,
                 set_state: Callable[[int], int] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 linger: float = LINGER, poll: float = POLL):
        self.data_dir = data_dir
        self.busy = busy
        self._set_state = set_state if set_state is not None else _windows_call()
        self.clock = clock
        self.linger = linger
        self.poll = poll
        self.holding = False
        self._last_busy: float | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def supported(self) -> bool:
        return self._set_state is not None

    # ------------------------------------------------------------ the switch
    @property
    def enabled(self) -> bool:
        try:
            return db.meta_value(self.data_dir, ENABLED_KEY, "0") == "1"
        except Exception as exc:
            _log.warning("Could not read the keep-awake switch (%s)", type(exc).__name__)
            return False

    def set_enabled(self, on: bool) -> None:
        db.set_meta_value(self.data_dir, ENABLED_KEY, "1" if on else "0")
        self._wake.set()          # apply it now, not at the next poll

    def state(self) -> dict:
        """What /machines shows: the switch, whether a request is held, and why not."""
        return {"enabled": self.enabled, "holding": self.holding, "supported": self.supported}

    # ------------------------------------------------------------- deciding
    def wanted(self) -> bool:
        """True while a task runs, and for `linger` seconds after the last one."""
        now = self.clock()
        try:
            running = bool(self.busy())
        except Exception as exc:
            _log.warning("Keep-awake could not read the running tasks (%s)", type(exc).__name__)
            running = False
        if running:
            self._last_busy = now
            return True
        return self._last_busy is not None and now - self._last_busy < self.linger

    def tick(self) -> None:
        with self._lock:
            want = self.supported and self.enabled and self.wanted()
            if want == self.holding:
                return
            flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if want else 0)
            if not self._set_state(flags):
                _log.warning("SetThreadExecutionState refused the keep-awake request")
                return
            self.holding = want
            _log.info("Keep-awake %s", "on: tasks are running" if want else "released")

    # --------------------------------------------------------------- thread
    def start(self) -> None:
        if not self.supported or self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="keep-awake", daemon=True)
        self._thread.start()

    def poke(self) -> None:
        """Look again now (a task just started or ended)."""
        self._wake.set()

    def stop(self) -> None:
        thread = self._thread
        if thread is None:
            return
        self._stop.set()
        self._wake.set()
        thread.join(timeout=5)
        self._thread = None

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception as exc:
                    _log.warning("Keep-awake tick failed (%s)", type(exc).__name__)
                self._wake.wait(self.poll)
                self._wake.clear()
        finally:
            # Release on the same thread that holds the request.
            if self.holding:
                self._set_state(ES_CONTINUOUS)
                self.holding = False
