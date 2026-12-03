"""Say when Docker Desktop is down or crashed, with the known fix (GN-103).

On 2026-12-03 Docker Desktop 4.75 crashed at start on stale sockets
(`%LOCALAPPDATA%\\Docker\\run\\dockerInference`, `...\\docker-secrets-engine\\engine.sock`:
"remove ... The file cannot be accessed by the system") and sandboxed tasks
waited silently.

Every few minutes the minute tick asks the Docker engine whether it answers
(the same `sandbox.docker_running()` the sandbox readiness check uses). After
two failed checks in a row the outage becomes an alert of the existing alert
engine, kind `docker_down` on this PC: it shows on /machines, in the sidebar
badge and goes to Telegram once. Because the alert stays open until the engine
answers again, one outage is one alert, even across a Baton restart. When the
engine answers again the alert closes and Telegram hears "recovered".

When Docker's backend log has a "backend crashed" line from this outage, the
alert carries it (the user's home replaced by `<HOME>`) plus the known fix.
This module only reads that log: it never deletes, renames or changes anything.
"""

from __future__ import annotations

import logging
import re
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import sandbox
from .alerts import AlertEngine
from .config import DEFAULT_TITLE
from .i18n import strings

_log = logging.getLogger(__name__)

KIND = "docker_down"
MACHINE_ID = "local"
CHECK_EVERY = 180.0         # ask the engine every 3 minutes
CONFIRM_DOWN = 2            # failed checks in a row before alerting (a slow start is not an outage)
CRASH_MARK = "backend crashed"
TAIL_BYTES = 256 * 1024     # the log can be large: only its end is read
LINE_LIMIT = 300
UNKNOWN_WINDOW = 24 * 3600  # a crash line older than this is not about this outage
SLACK = 120.0               # clock difference between the log line and Baton
_STAMP = re.compile(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:?\d\d)?")


def engine_state() -> str:
    """`absent` (no Docker on this PC: nothing to watch), `up` or `down`."""
    if not sandbox.find_docker():
        return "absent"
    return "up" if sandbox.docker_running() else "down"


def default_log_path() -> Path:
    """Docker Desktop's backend log on Windows (`%LOCALAPPDATA%\\Docker\\log\\host`)."""
    import os

    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    return root / "Docker" / "log" / "host" / "com.docker.backend.exe.log"


def hide_home(text: str, home: Path) -> str:
    """Replace the user's home folder (written with `\\`, `/` or `\\\\`) with `<HOME>`."""
    # Build every spelling from the forward-slash form, so it works whichever
    # OS turned `home` into a string (Linux keeps `C:/Users/x` with `/`).
    forward = str(home).replace("\\", "/")
    variants = {forward, forward.replace("/", "\\"), forward.replace("/", "\\\\")}
    for variant in sorted((v for v in variants if len(v) > 3), key=len, reverse=True):
        text = re.sub(re.escape(variant), "<HOME>", text, flags=re.IGNORECASE)
    return text


def _line_time(line: str) -> float | None:
    """The time a log line starts with, as a Unix time; None when it has none."""
    found = _STAMP.search(line[:80])
    if not found:
        return None
    try:
        moment = datetime.fromisoformat(f"{found.group(1)}T{found.group(2)}")
    except ValueError:
        return None
    zone = found.group(3)
    if zone == "Z":
        moment = moment.replace(tzinfo=timezone.utc)
    elif zone:
        sign = -1 if zone[0] == "-" else 1
        digits = zone[1:].replace(":", "")
        moment = moment.replace(tzinfo=timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))))
    else:
        moment = moment.astimezone()   # no zone written: this computer's local time
    return moment.timestamp()


def last_crash_line(log_path: Path | None, home: Path, *, since: float) -> str:
    """The last "backend crashed" line of Docker's log from `since` on, with the
    home folder hidden and the length capped; "" when there is none."""
    if log_path is None:
        return ""
    try:
        with log_path.open("rb") as fh:
            size = log_path.stat().st_size
            fh.seek(max(0, size - TAIL_BYTES))
            tail = fh.read().decode("utf-8", errors="replace")
        modified = log_path.stat().st_mtime
    except FileNotFoundError:
        return ""
    except OSError as exc:
        _log.warning("Could not read Docker's backend log (%s)", type(exc).__name__)
        return ""
    lines = [ln for ln in tail.splitlines() if CRASH_MARK in ln.lower()]
    if not lines:
        return ""
    line = lines[-1]
    when = _line_time(line)
    if (when if when is not None else modified) < since - SLACK:
        return ""   # an old crash, not the reason Docker is down now
    line = hide_home(line, home)
    line = " ".join("".join(ch if ch.isprintable() else " " for ch in line).split())
    return line if len(line) <= LINE_LIMIT else line[:LINE_LIMIT - 1] + "…"


class DockerWatch:
    """Checks the Docker engine on the minute tick and keeps one alert per outage."""

    def __init__(
        self,
        alerts: AlertEngine,
        *,
        lang: str = "en",
        app_name: str = DEFAULT_TITLE,
        enabled: bool = True,
        probe: Callable[[], str] | None = None,
        log_path: Path | None = None,
        home: Path | None = None,
        machine_name: str | None = None,
        every: float = CHECK_EVERY,
        confirm: int = CONFIRM_DOWN,
    ):
        self.alerts = alerts
        self.t = strings(lang, app_name)
        self.enabled = bool(enabled)
        # Looked up at call time so a test can replace `docker_watch.engine_state`.
        self.probe = probe or (lambda: engine_state())
        self.log_path = log_path if log_path is not None else default_log_path()
        self.home = home if home is not None else Path.home()
        self.machine_name = machine_name or socket.gethostname()
        self.every = float(every)
        self.confirm = max(1, int(confirm))
        self._lock = threading.Lock()
        self._last_check = 0.0
        self._fails = 0
        self._last_up = 0.0
        self.state = "unknown"

    def message(self, crash: str) -> str:
        """The alert text: what is wrong, the log line when Docker crashed, and the fix."""
        if not crash:
            return self.t["dock_down"]
        return f"{self.t['dock_crashed']}\n{crash}\n{self.t['dock_fix']} {self.t['dock_fix_ai']}"

    def tick(self, *, now: float | None = None) -> str:
        """One check, at most every `every` seconds. Returns the state seen
        (`up`, `down`, `absent`, `unknown` before the first check or when off)."""
        if not self.enabled:
            return self.state
        ts = time.time() if now is None else float(now)
        with self._lock:
            if self._last_check and ts - self._last_check < self.every:
                return self.state
            self._last_check = ts
        state = self.probe()
        self.state = state
        if state == "up":
            self._fails = 0
            self._last_up = ts
            self.alerts.set_condition(
                machine_id=MACHINE_ID, machine_name=self.machine_name, kind=KIND,
                down_message=None, ok_message=self.t["dock_recovered"], now=ts,
            )
        elif state == "down":
            self._fails += 1
            if self._fails >= self.confirm:
                since = self._last_up or ts - UNKNOWN_WINDOW
                crash = last_crash_line(self.log_path, self.home, since=since)
                self.alerts.set_condition(
                    machine_id=MACHINE_ID, machine_name=self.machine_name, kind=KIND,
                    down_message=self.message(crash), now=ts,
                )
        else:
            self._fails = 0   # no Docker on this PC: nothing to watch
        return state
