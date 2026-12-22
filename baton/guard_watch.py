"""Huo watches agent-guard: Telegram alert and /machines card (GN-194).

agent-guard (GN-191, GN-192) refuses pushes and shell commands that could send a
repository somewhere unapproved, and writes one JSON line per refusal to
`~/.agent-guard/events.log`. Nobody reads that file by hand, so this watcher
does, on the minute tick:

1. every 10 minutes it runs the same audit as `baton guard audit` (it records
   a `remote_added` line for each new git remote it finds);
2. it reads the lines added to `events.log` since the last check;
3. for `push_blocked`, `command_blocked` and `remote_added` with `allowed: false`
   it opens one alert per kind (`guard_push_blocked`, ...), which shows on
   /machines and goes to Telegram. Several events in one check are one alert
   that says how many; a later check with new events opens a new alert.

4. it looks at each repository's own git config and hooks (`git_lines.py`,
   GN-235): something new there that would make git run a program is an alert too.

The read position is kept in `guard-watch.json` in Baton's data folder (the
guard's own folder is not touched). The first time it runs it starts at the end
of the log: history from before Huo watched is not announced as new.

Only reads the log and runs the audit; it never edits the guard's files.
"""

from __future__ import annotations

import calendar
import json
import logging
import re
import socket
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import agent_guard
from .alerts import AlertEngine
from .config import DEFAULT_TITLE
from .docker_watch import hide_home
from .i18n import strings

_log = logging.getLogger(__name__)

MACHINE_ID = "local"
CHECK_EVERY = 600.0                 # audit and read the log every 10 minutes
STATE_FILE = "guard-watch.json"
MAX_READ = 512 * 1024               # never read more than this much new log in one check
DETAIL_LIMIT = 160
SUMMARY_WINDOW = 24 * 3600
# event name in events.log -> alert kind
KINDS = {
    "push_blocked": "guard_push_blocked",
    "command_blocked": "guard_command_blocked",
    "remote_added": "guard_remote_added",
}
_USERINFO = re.compile(r"(://)[^/@\s]+@")


def run_audit(roots: list[Path], home: Path | None) -> list[dict]:
    """`baton guard audit` in-process. Looked up at call time so tests can replace it."""
    return agent_guard.audit(roots, home)


def default_roots(settings: Any) -> list[Path]:
    """Where `baton guard audit` looks: the local root, Baton's worktrees and the chats' copies."""
    roots = [Path(settings.local_root)] if getattr(settings, "local_root", "") else []
    return roots + [Path(settings.data_dir) / name for name in ("worktrees", "copies")]


def is_alertable(event: dict) -> bool:
    name = event.get("event")
    if name == "remote_added":
        return event.get("allowed") is False      # an approved remote is a normal change
    return name in KINDS


def _clean(text: Any, home: Path) -> str:
    """One short line: no password in a URL, the home folder hidden, no control characters."""
    s = _USERINFO.sub(r"\1", str(text or ""))
    s = hide_home(s, home)
    s = " ".join("".join(ch if ch.isprintable() else " " for ch in s).split())
    return s if len(s) <= DETAIL_LIMIT else s[:DETAIL_LIMIT - 1] + "…"


class GuardWatch:
    """Runs the audit and turns new refusals in events.log into alerts."""

    def __init__(
        self,
        alerts: AlertEngine,
        data_dir: Path,
        *,
        roots: Callable[[], list[Path]] | list[Path] = (),
        lang: str = "en",
        app_name: str = DEFAULT_TITLE,
        enabled: bool = True,
        guard_home: Path | None = None,
        home: Path | None = None,
        machine_name: str | None = None,
        every: float = CHECK_EVERY,
        audit: Callable[[list[Path], Path | None], list[dict]] | None = None,
        lines: Callable[[], list[tuple[Path, list[str]]]] | None = None,
    ):
        self.alerts = alerts
        self.state_path = Path(data_dir) / STATE_FILE
        self.t = strings(lang, app_name)
        self.enabled = bool(enabled)
        self._roots = roots if callable(roots) else (lambda r=list(roots): r)
        self.guard_home = guard_home          # None: agent_guard.guard_home() at call time
        self.home = home if home is not None else Path.home()
        self.machine_name = machine_name or socket.gethostname()
        self.every = float(every)
        # Looked up at call time so a test can replace `guard_watch.run_audit`.
        self._audit = audit or (lambda roots, gh: run_audit(roots, gh))
        self._lines = lines
        self._lock = threading.Lock()
        self._last_check = 0.0
        self.last_findings: list[dict] = []
        self.last_checked_at = 0.0

    # ------------------------------------------------------------ state
    def _log_path(self) -> Path:
        return (self.guard_home or agent_guard.guard_home()) / agent_guard.EVENTS_FILE

    def _load_offset(self) -> int | None:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return int(data["offset"])
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError) as exc:
            _log.warning("Could not read the agent-guard watch state (%s)", type(exc).__name__)
            return None

    def _save_offset(self, offset: int) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps({"offset": offset}), encoding="utf-8")
        except OSError as exc:
            _log.warning("Could not save the agent-guard watch state (%s)", type(exc).__name__)

    def _size(self) -> int:
        try:
            return self._log_path().stat().st_size
        except OSError:  # silent: no events.log yet means no events
            return 0

    def new_events(self, offset: int) -> tuple[list[dict], int]:
        """(events added after `offset`, new offset). A log that shrank is read from its start."""
        path = self._log_path()
        size = self._size()
        if size < offset:
            offset = 0
        if size == offset:
            return [], offset
        start = max(offset, size - MAX_READ)
        try:
            with path.open("rb") as fh:
                fh.seek(start)
                raw = fh.read(size - start)
        except OSError as exc:
            _log.warning("Could not read agent-guard's events.log (%s)", type(exc).__name__)
            return [], offset
        end = raw.rfind(b"\n") + 1            # a half-written last line waits for the next check
        events = []
        for line in raw[:end].decode("utf-8", errors="replace").splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                events.append(item)
        return events, start + end

    # ------------------------------------------------------------ alerts
    def _detail(self, event: dict) -> str:
        if event.get("event") == "command_blocked":
            what = f"{event.get('agent') or '?'}: {event.get('rule') or '?'}: {event.get('command') or ''}"
        else:
            repo = Path(str(event.get("repo") or "")).name
            what = f"{repo} {event.get('remote') or ''} -> {event.get('url') or ''}"
        return _clean(what, self.home)

    def message(self, name: str, events: list[dict]) -> str:
        key = {"push_blocked": "guard_push", "command_blocked": "guard_cmd", "remote_added": "guard_remote"}[name]
        return self.t[key].format(n=len(events), detail=self._detail(events[-1]))

    def raise_alerts(self, events: list[dict], *, now: float | None = None) -> list[str]:
        """One alert per kind for these events; returns the kinds alerted."""
        sent = []
        for name, kind in KINDS.items():
            found = [e for e in events if e.get("event") == name and is_alertable(e)]
            if not found:
                continue
            self.alerts.open_event(machine_id=MACHINE_ID, machine_name=self.machine_name, kind=kind,
                                   message=self.message(name, found), now=now)
            sent.append(kind)
        return sent

    def config_added(self, folder: Path, names: list[str], *, now: float | None = None) -> None:
        """GN-235: something new in a repository would make git run a program (`git_lines.py`)."""
        if self.enabled:
            self.alerts.open_event(
                machine_id=MACHINE_ID, machine_name=self.machine_name, kind="guard_config_added", now=now,
                message=self.t["guard_config"].format(repo=_clean(Path(folder).name, self.home), names=_clean(", ".join(names), self.home)))

    # ------------------------------------------------------------ tick
    def tick(self, *, now: float | None = None) -> list[str]:
        """One check, at most every `every` seconds. Returns the alert kinds raised."""
        if not self.enabled:
            return []
        ts = time.time() if now is None else float(now)
        with self._lock:
            if self._last_check and ts - self._last_check < self.every:
                return []
            self._last_check = ts
        offset = self._load_offset()
        if offset is None:
            offset = self._size()            # first run: what came before is not news
            self._save_offset(offset)
        try:
            self.last_findings = self._audit(list(self._roots()), self.guard_home)
        except Exception as exc:
            # The log is still read below: the audit failing must not hide refusals.
            _log.warning("agent-guard audit failed (%s)", type(exc).__name__)
        try:
            for folder, names in self._lines() if self._lines else ():
                self.config_added(folder, names, now=ts)
        except Exception as exc:
            _log.warning("Could not look at the git configs (%s)", type(exc).__name__)
        self.last_checked_at = ts
        events, new_offset = self.new_events(offset)
        raised = self.raise_alerts(events, now=ts)
        if new_offset != offset:
            self._save_offset(new_offset)
        return raised

    # ------------------------------------------------------------ /machines card
    def summary(self, *, now: float | None = None) -> dict[str, Any]:
        """What the /machines card shows: counts of the last 24 h, last check, audit warnings."""
        ts = time.time() if now is None else float(now)
        counts = dict.fromkeys(KINDS, 0)
        for event in agent_guard.recent_events(self.guard_home, limit=500):
            name = event.get("event")
            if name not in counts or not is_alertable(event):
                continue
            try:
                when = calendar.timegm(time.strptime(str(event.get("ts")), "%Y-%m-%dT%H:%M:%SZ"))
            except ValueError:
                continue
            if ts - when <= SUMMARY_WINDOW:
                counts[name] += 1
        problems = [f for f in self.last_findings if f.get("kind") in ("hook_not_installed", "local_hooks_path")]
        return {
            "enabled": self.enabled,
            "last_checked_at": self.last_checked_at,
            "counts": counts,
            "total": sum(counts.values()),
            "problems": [{"kind": p["kind"], "detail": _clean(p.get("repo") or p.get("detail"), self.home)}
                         for p in problems],
        }
