"""Recurring tasks: templates and schedule (TL-16, docs/recurring-tasks.md).

The owner writes a template on Tasks > Recurring: the task's fields (title, details,
repository, agent, model, effort), the weekdays and the time in his time zone (the
one of his notification settings), and a switch. Once a minute `RecurringTasks.tick`
looks at each template that is on and finds its newest slot (the last weekday and
time at or before now). That slot queues one normal local task, with its own
worktree, pull request, quota hold and review, exactly like one from the form. The
rules, after T3 Code's scheduled tasks (`scheduledTasks/Schedule.ts`):

- **One task per slot.** The slot handled last is kept with the template, so a tick
  that comes again in the same minute, or after a restart, does not queue it twice.
- **A slot missed by more than `MISSED_AFTER` (10 minutes) is skipped**, not caught up:
  after Huo was off for a night, Monday's 09:00 does not start at 14:00.
- **A slot whose previous run is still queued or running is skipped**: one run of a
  template at a time, never a pile of them behind a slow one.
- **Saving or switching on a template counts from that moment**: a slot that passed
  before it does not run (a template made at 09:05 for 09:00 first runs next time).
- A switched-off template queues nothing.

Every handled slot leaves one line on the template (`last_note`: queued, busy, missed
or refused, with the reason) that the Recurring page shows. Nothing here asks
GitHub: the base branch is the project's branch, read when the template was saved.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .db import connect
from .task_store import Task, UpdateInProgress, _slug

_log = logging.getLogger(__name__)

MISSED_AFTER = 600.0          # seconds: a slot later than this is skipped, not caught up
MAX_TITLE = 200
MAX_DETAILS = 5000
MAX_TEMPLATES = 50
QUEUED, BUSY, MISSED, REFUSED = "queued", "busy", "missed", "refused"
DEFAULT_ZONE = "Europe/Madrid"
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_ID = re.compile(r"[a-f0-9]{8}")
_COLUMNS = ("id", "title", "details", "repo", "base", "agent", "model", "effort", "weekdays", "at",
            "enabled", "created_at", "armed_at", "last_slot", "last_task", "last_note")


class Refused(ValueError):
    """A template that cannot queue its task now; the message says why, for the owner."""


@dataclass(frozen=True)
class Template:
    id: str
    title: str
    details: str
    repo: str
    base: str
    agent: str
    model: str = ""
    effort: str = ""
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)   # 0 = Monday ... 6 = Sunday
    at: str = "09:00"                              # HH:MM in his time zone
    enabled: bool = True
    created_at: float = 0.0
    armed_at: float = 0.0          # slots at or before this never run
    last_slot: float | None = None  # the newest slot handled (queued or skipped)
    last_task: str = ""            # the task the last queued slot made
    last_note: str = ""            # queued | busy | missed | "refused: <reason>"

    def __post_init__(self) -> None:
        if not _ID.fullmatch(self.id):
            raise ValueError("rt_invalid")
        if not self.title.strip() or len(self.title) > MAX_TITLE or len(self.details) > MAX_DETAILS:
            raise ValueError("rt_invalid_title")
        if not _CLOCK.fullmatch(self.at):
            raise ValueError("rt_invalid_time")
        if not self.weekdays or any(not isinstance(d, int) or not 0 <= d <= 6 for d in self.weekdays) \
                or len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError("rt_invalid_days")
        if not self.repo or not self.agent:
            raise ValueError("rt_invalid")

    @property
    def note_kind(self) -> str:
        return self.last_note.split(":", 1)[0]

    @property
    def note_reason(self) -> str:
        return self.last_note.split(":", 1)[1].strip() if ":" in self.last_note else ""


def new_template_id() -> str:
    return secrets.token_hex(4)


def parse_weekdays(values: list[str] | tuple[str, ...]) -> tuple[int, ...]:
    """The form's checked days ("0" to "6") as sorted ints; anything else is refused."""
    days = set()
    for value in values:
        if value not in {str(d) for d in range(7)}:
            raise ValueError("rt_invalid_days")
        days.add(int(value))
    return tuple(sorted(days))


def zone_info(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or DEFAULT_ZONE)
    except (ValueError, ZoneInfoNotFoundError):
        _log.warning("Recurring tasks: unknown time zone %r, using %s", name, DEFAULT_ZONE)
        return ZoneInfo(DEFAULT_ZONE)


def _slot_on(day: date, at: str, zone: ZoneInfo) -> float:
    hour, minute = (int(x) for x in at.split(":"))
    # A time the clocks skip in spring (02:30 on that Sunday) is read with the offset
    # before the change, so it still happens once, an hour later on the wall clock.
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone).timestamp()


def latest_slot(template: Template, now: float, zone_name: str) -> float | None:
    """The newest slot of `template` at or before `now` (unix seconds)."""
    zone = zone_info(zone_name)
    today = datetime.fromtimestamp(now, zone).date()
    for back in range(8):
        day = today - timedelta(days=back)
        if day.weekday() in template.weekdays:
            slot = _slot_on(day, template.at, zone)
            if slot <= now:
                return slot
    return None


def next_slot(template: Template, now: float, zone_name: str) -> float | None:
    """The first slot of `template` after `now`, for the page ("Next: Mon 09:00")."""
    zone = zone_info(zone_name)
    today = datetime.fromtimestamp(now, zone).date()
    for ahead in range(9):
        day = today + timedelta(days=ahead)
        if day.weekday() in template.weekdays:
            slot = _slot_on(day, template.at, zone)
            if slot > now:
                return slot
    return None


def _row_template(row) -> Template:
    return Template(
        id=row["id"], title=row["title"], details=row["details"], repo=row["repo"], base=row["base"],
        agent=row["agent"], model=row["model"], effort=row["effort"],
        weekdays=tuple(int(d) for d in row["weekdays"] if d.isdigit()), at=row["at"],
        enabled=bool(row["enabled"]), created_at=row["created_at"], armed_at=row["armed_at"],
        last_slot=row["last_slot"], last_task=row["last_task"] or "", last_note=row["last_note"] or "",
    )


class RecurringTasks:
    """The owner's recurring templates and the minute step that queues their tasks.

    `runner` is the task runner (`agents_available()`, `repos.get()`, `submit()`,
    `store.active_local()`); `zone()` names his time zone; `clock()` is the time, which
    tests replace."""

    def __init__(self, data_dir: Path, runner, zone: Callable[[], str] = lambda: DEFAULT_ZONE,
                 clock: Callable[[], float] = time.time):
        self.data_dir = Path(data_dir)
        self.runner = runner
        self.zone = zone
        self.clock = clock
        self._tick_lock = threading.Lock()

    # ------------------------------------------------------------- templates
    def list(self) -> list[Template]:
        with connect(self.data_dir) as conn:
            rows = conn.execute("SELECT * FROM recurring_templates ORDER BY created_at, id").fetchall()
        out = []
        for row in rows:
            try:
                out.append(_row_template(row))
            except ValueError as exc:
                _log.warning("Recurring tasks: template %s is not valid (%s); skipped", row["id"], exc)
        return out

    def get(self, template_id: str) -> Template | None:
        return next((t for t in self.list() if t.id == template_id), None)

    def names(self) -> dict[str, str]:
        """Template id -> title, for the "Recurring: <template>" line of task rows."""
        return {t.id: t.title for t in self.list()}

    def save(self, template: Template) -> Template:
        """Create or replace a template. A save counts from now: earlier slots never run."""
        now = self.clock()
        old = self.get(template.id)
        if old is None and len(self.list()) >= MAX_TEMPLATES:
            raise ValueError("rt_too_many")
        template = replace(template, created_at=old.created_at if old else now, armed_at=now,
                           last_slot=old.last_slot if old else None,
                           last_task=old.last_task if old else "", last_note=old.last_note if old else "")
        self._write(template)
        return template

    def set_enabled(self, template_id: str, enabled: bool) -> Template:
        old = self.get(template_id)
        if old is None:
            raise KeyError(template_id)
        new = replace(old, enabled=enabled, armed_at=self.clock() if enabled else old.armed_at)
        self._write(new)
        return new

    def delete(self, template_id: str) -> bool:
        """Remove a template. Its tasks stay in the history, without the link's name."""
        with connect(self.data_dir) as conn:
            return conn.execute("DELETE FROM recurring_templates WHERE id = ?", (template_id,)).rowcount > 0

    def _write(self, t: Template) -> None:
        values = (t.id, t.title, t.details, t.repo, t.base, t.agent, t.model, t.effort,
                  "".join(str(d) for d in t.weekdays), t.at, 1 if t.enabled else 0, t.created_at,
                  t.armed_at, t.last_slot, t.last_task, t.last_note)
        marks = ", ".join("?" for _ in _COLUMNS)
        updates = ", ".join(f"{c} = excluded.{c}" for c in _COLUMNS[1:])
        with connect(self.data_dir) as conn:
            conn.execute(f"INSERT INTO recurring_templates({', '.join(_COLUMNS)}) VALUES ({marks}) "
                         f"ON CONFLICT(id) DO UPDATE SET {updates}", values)

    def _mark(self, template_id: str, slot: float, note: str, task_id: str = "") -> None:
        """Record the handled slot. Only this column set, so a save meanwhile keeps its fields."""
        with connect(self.data_dir) as conn:
            if task_id:
                conn.execute("UPDATE recurring_templates SET last_slot = ?, last_note = ?, last_task = ? "
                             "WHERE id = ?", (slot, note, task_id, template_id))
            else:
                conn.execute("UPDATE recurring_templates SET last_slot = ?, last_note = ? WHERE id = ?",
                             (slot, note, template_id))

    # -------------------------------------------------------------- schedule
    def due(self, template: Template, now: float) -> float | None:
        """The slot `template` should handle now, or None (off, none yet, or handled)."""
        if not template.enabled:
            return None
        slot = latest_slot(template, now, self.zone())
        if slot is None or slot <= template.armed_at:
            return None
        if template.last_slot is not None and slot <= template.last_slot:
            return None
        return slot

    def active_run(self, template_id: str) -> Task | None:
        """Its previous run, while that one is still queued or running."""
        return next((t for t in self.runner.store.active_local() if t.recurring == template_id), None)

    def tick(self, now: float | None = None) -> list[str]:
        """The minute step: queue the due slots; returns the new task ids."""
        if not self._tick_lock.acquire(blocking=False):
            return []           # the last tick is still at it
        try:
            now = self.clock() if now is None else now
            queued: list[str] = []
            for template in self.list():
                slot = self.due(template, now)
                if slot is None:
                    continue
                if now - slot > MISSED_AFTER:
                    self._mark(template.id, slot, MISSED)
                    continue
                if self.active_run(template.id) is not None:
                    self._mark(template.id, slot, BUSY)
                    continue
                try:
                    task = self._launch(template, slot, now)
                except UpdateInProgress:
                    # Not marked: the next tick tries again, while the slot is not missed.
                    _log.info("Recurring tasks wait for the self-update")
                    break
                except ValueError as exc:   # Refused, or the runner refusing the task
                    _log.warning("Recurring tasks: %s did not queue (%s)", template.id, type(exc).__name__)
                    self._mark(template.id, slot, f"{REFUSED}: {str(exc)[:200]}")
                    continue
                self._mark(template.id, slot, QUEUED, task.id)
                queued.append(task.id)
            return queued
        finally:
            self._tick_lock.release()

    def _launch(self, template: Template, slot: float, now: float) -> Task:
        """One normal local task from `template`, queued like one from the form.

        Its id comes from the slot, not the clock: one slot is handled once per
        template, so two runs of a template never share an id (and a row)."""
        reason = self.runner.agents_available().get(template.agent, "unknown agent")
        if reason:
            raise Refused(reason)
        if not self.runner.repos.get(template.repo):
            raise Refused("There is no local clone of this repository on this computer.")
        stamp = datetime.fromtimestamp(slot).strftime("%Y%m%d-%H%M%S")
        task_id = f"{stamp}-{_slug(template.title)}-{template.id}"
        task = Task(id=task_id, repo=template.repo, title=template.title, details=template.details,
                    agent=template.agent, where="local", created_at=now, branch=f"baton/{task_id}",
                    base=template.base, model=template.model, effort=template.effort,
                    recurring=template.id)
        self.runner.submit(task)
        return task
