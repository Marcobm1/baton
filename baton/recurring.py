"""Recurring tasks: templates, schedule, conditions and Run now (TL-16, TL-17;
docs/recurring-tasks.md).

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

TL-17 adds three things:

- **"Only if"**: a template may name one check of the owner's `named-checks.json`
  (by name only: never free text, never a file from the repository). Before queuing,
  the check runs in the repository's local clone (`TaskChecks.run_in_folder`: the
  Docker sandbox when ready, else this computer) in a thread of its own, so the
  minute tick never waits for it. Only a pass (exit 0) queues the task; anything
  else is one `skipped` line in the template's history, with no notice and no agent.
- **A weekly cap** (`weekly_cap`, default 7): the tasks a template queued since
  Monday 00:00 in his zone, scheduled or by Run now. The next one is `capped`.
- **Run now** queues the task at once: it ignores the days, the time and the switch
  (and the condition: he is there and pressed it), but not the cap nor "one run at a
  time".

Every handled slot leaves one line in `recurring_runs` (queued, busy, missed, capped,
skipped or refused, with the reason) that the Recurring page shows; the newest one
is also kept on the template (`last_note`). Nothing here asks GitHub: the base
branch is the project's branch, read when the template was saved.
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

from . import named_checks
from .db import connect
from .named_checks import CheckRun, ChecksConfigError, NamedCheck
from .task_store import Task, UpdateInProgress, _slug

_log = logging.getLogger(__name__)

MISSED_AFTER = 600.0          # seconds: a slot later than this is skipped, not caught up
MAX_TITLE = 200
MAX_DETAILS = 5000
MAX_TEMPLATES = 50
DEFAULT_CAP = 7               # most tasks a template queues in one week
MAX_CAP = 50
HISTORY_DAYS = 35             # history lines older than this are dropped
HISTORY_SHOWN = 10            # lines the page shows per template
QUEUED, BUSY, MISSED, REFUSED = "queued", "busy", "missed", "refused"
CAPPED, SKIPPED, CHECKING = "capped", "skipped", "checking"
DEFAULT_ZONE = "Europe/Madrid"
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_ID = re.compile(r"[a-f0-9]{8}")
_COLUMNS = ("id", "title", "details", "repo", "base", "agent", "model", "effort", "weekdays", "at",
            "enabled", "created_at", "armed_at", "last_slot", "last_task", "last_note", "only_if", "weekly_cap")

# (check, folder) -> (where it ran, result). The default is `TaskChecks.run_in_folder`.
ConditionRunner = Callable[[NamedCheck, Path], tuple[str, CheckRun]]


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
    last_note: str = ""            # queued | busy | missed | capped | checking | "<kind>: <reason>"
    only_if: str = ""              # TL-17: a check name from named-checks.json ("" = none)
    weekly_cap: int = DEFAULT_CAP  # TL-17: most tasks queued from Monday to Sunday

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
        if self.only_if and (len(self.only_if) > 64 or not named_checks.CHECK_NAME.fullmatch(self.only_if)):
            raise ValueError("rt_invalid_check")
        if type(self.weekly_cap) is not int or not 1 <= self.weekly_cap <= MAX_CAP:
            raise ValueError("rt_invalid_cap")

    @property
    def note_kind(self) -> str:
        return self.last_note.split(":", 1)[0]

    @property
    def note_reason(self) -> str:
        return self.last_note.split(":", 1)[1].strip() if ":" in self.last_note else ""


@dataclass(frozen=True)
class Run:
    """One line of a template's history: a handled slot or a Run now press."""
    at: float                 # when it was decided
    slot: float | None        # the scheduled slot (None for Run now)
    kind: str                 # queued | busy | missed | capped | skipped | refused
    reason: str = ""
    task_id: str = ""
    manual: bool = False      # Run now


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


def parse_cap(value: str) -> int:
    """The form's "most per week" (1 to MAX_CAP); empty is the default."""
    value = (value or "").strip()
    if not value:
        return DEFAULT_CAP
    if not value.isdigit() or not 1 <= int(value) <= MAX_CAP:
        raise ValueError("rt_invalid_cap")
    return int(value)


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


def week_start(now: float, zone_name: str) -> float:
    """Monday 00:00 of the week of `now`, in his zone: the weekly cap counts from it."""
    zone = zone_info(zone_name)
    today = datetime.fromtimestamp(now, zone).date()
    monday = today - timedelta(days=today.weekday())
    return datetime(monday.year, monday.month, monday.day, tzinfo=zone).timestamp()


def _row_template(row) -> Template:
    keys = row.keys()
    return Template(
        id=row["id"], title=row["title"], details=row["details"], repo=row["repo"], base=row["base"],
        agent=row["agent"], model=row["model"], effort=row["effort"],
        weekdays=tuple(int(d) for d in row["weekdays"] if d.isdigit()), at=row["at"],
        enabled=bool(row["enabled"]), created_at=row["created_at"], armed_at=row["armed_at"],
        last_slot=row["last_slot"], last_task=row["last_task"] or "", last_note=row["last_note"] or "",
        only_if=(row["only_if"] if "only_if" in keys else "") or "",
        weekly_cap=int(row["weekly_cap"]) if "weekly_cap" in keys and row["weekly_cap"] is not None
        else DEFAULT_CAP,
    )


def condition_reason(check: str, where: str, run: CheckRun) -> str:
    """The history line of a condition that did not pass, for the owner."""
    place = "Docker sandbox" if where == "sandbox" else "this computer"
    if run.outcome == "fail":
        return f"{check} failed (exit {run.exit_code}, {place})"
    return f"{check} could not run ({place}): {run.note or run.outcome}"[:200]


def fold_no_changes(items: list[Task]) -> tuple[list[Task], dict[str, int]]:
    """TL-17: on a page of Tasks, the runs of one template that ended with no changes
    fold into one line, its newest (`items` is newest first). Returns the rows to show
    and, for each kept row, how many earlier ones it stands for."""
    kept: list[Task] = []
    first: dict[str, str] = {}      # template id -> the kept row's task id
    folded: dict[str, int] = {}
    for task in items:
        if task.recurring and task.status == "no-changes":
            if task.recurring in first:
                folded[first[task.recurring]] = folded.get(first[task.recurring], 0) + 1
                continue
            first[task.recurring] = task.id
        kept.append(task)
    return kept, folded


class RecurringTasks:
    """The owner's recurring templates and the minute step that queues their tasks.

    `runner` is the task runner (`agents_available()`, `repos.get()`, `submit()`,
    `store.active_local()`); `zone()` names his time zone; `clock()` is the time, which
    tests replace. `condition` runs a template's "only if" check (TL-17); without it a
    template with a condition never queues (its line says so). `background=False` runs
    the condition inside the tick, for tests."""

    def __init__(self, data_dir: Path, runner, zone: Callable[[], str] = lambda: DEFAULT_ZONE,
                 clock: Callable[[], float] = time.time, condition: ConditionRunner | None = None,
                 background: bool = True):
        self.data_dir = Path(data_dir)
        self.runner = runner
        self.zone = zone
        self.clock = clock
        self.condition = condition
        self.background = background
        self._tick_lock = threading.Lock()
        self._checking: set[str] = set()   # templates whose condition is running now
        self._checking_lock = threading.Lock()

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
        """Remove a template and its history. Its tasks stay, without the link's name."""
        with connect(self.data_dir) as conn:
            conn.execute("DELETE FROM recurring_runs WHERE template_id = ?", (template_id,))
            return conn.execute("DELETE FROM recurring_templates WHERE id = ?", (template_id,)).rowcount > 0

    def _write(self, t: Template) -> None:
        values = (t.id, t.title, t.details, t.repo, t.base, t.agent, t.model, t.effort,
                  "".join(str(d) for d in t.weekdays), t.at, 1 if t.enabled else 0, t.created_at,
                  t.armed_at, t.last_slot, t.last_task, t.last_note, t.only_if, t.weekly_cap)
        marks = ", ".join("?" for _ in _COLUMNS)
        updates = ", ".join(f"{c} = excluded.{c}" for c in _COLUMNS[1:])
        with connect(self.data_dir) as conn:
            conn.execute(f"INSERT INTO recurring_templates({', '.join(_COLUMNS)}) VALUES ({marks}) "
                         f"ON CONFLICT(id) DO UPDATE SET {updates}", values)

    def _mark(self, template_id: str, slot: float, kind: str, reason: str = "", task_id: str = "") -> None:
        """Record the handled slot on the template (only these columns, so a save meanwhile
        keeps its fields) and, unless it is still being checked, as a history line."""
        note = f"{kind}: {reason}" if reason else kind
        with connect(self.data_dir) as conn:
            if task_id:
                conn.execute("UPDATE recurring_templates SET last_slot = ?, last_note = ?, last_task = ? "
                             "WHERE id = ?", (slot, note, task_id, template_id))
            else:
                conn.execute("UPDATE recurring_templates SET last_slot = ?, last_note = ? WHERE id = ?",
                             (slot, note, template_id))
            if kind != CHECKING:
                self._record(conn, template_id, kind, slot=slot, reason=reason, task_id=task_id)

    # --------------------------------------------------------------- history
    def _record(self, conn, template_id: str, kind: str, *, slot: float | None = None, reason: str = "",
                task_id: str = "", manual: bool = False) -> None:
        now = self.clock()
        conn.execute("INSERT INTO recurring_runs(template_id, at, slot, kind, reason, task_id, manual) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (template_id, now, slot, kind, reason[:300], task_id, 1 if manual else 0))
        conn.execute("DELETE FROM recurring_runs WHERE at < ?", (now - HISTORY_DAYS * 86400,))

    def history(self, template_id: str, limit: int = HISTORY_SHOWN) -> list[Run]:
        """The template's newest history lines, newest first."""
        with connect(self.data_dir) as conn:
            rows = conn.execute("SELECT * FROM recurring_runs WHERE template_id = ? ORDER BY at DESC, id DESC "
                                "LIMIT ?", (template_id, limit)).fetchall()
        return [Run(at=r["at"], slot=r["slot"], kind=r["kind"], reason=r["reason"], task_id=r["task_id"],
                    manual=bool(r["manual"])) for r in rows]

    def queued_this_week(self, template_id: str, now: float | None = None) -> int:
        """Tasks the template queued since Monday 00:00 in his zone (scheduled or Run now)."""
        now = self.clock() if now is None else now
        with connect(self.data_dir) as conn:
            return conn.execute("SELECT COUNT(*) FROM recurring_runs WHERE template_id = ? AND kind = ? "
                                "AND at >= ?", (template_id, QUEUED, week_start(now, self.zone()))).fetchone()[0]

    def _cap_reason(self, template: Template, now: float) -> str:
        done = self.queued_this_week(template.id, now)
        return f"{done} of {template.weekly_cap} this week" if done >= template.weekly_cap else ""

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

    def checking(self, template_id: str) -> bool:
        with self._checking_lock:
            return template_id in self._checking

    def _busy(self, template_id: str) -> bool:
        return self.checking(template_id) or self.active_run(template_id) is not None

    def tick(self, now: float | None = None) -> list[str]:
        """The minute step: queue the due slots; returns the new task ids (a condition
        that runs in the background queues its task later, from its own thread)."""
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
                if self._busy(template.id):
                    self._mark(template.id, slot, BUSY)
                    continue
                capped = self._cap_reason(template, now)
                if capped:
                    self._mark(template.id, slot, CAPPED, capped)
                    continue
                try:
                    self._ready(template)
                    check = self._condition_check(template)
                except Refused as exc:
                    self._mark(template.id, slot, REFUSED, str(exc)[:200])
                    continue
                if check is not None:
                    task_id = self._start_condition(template, slot, check)
                    if task_id:
                        queued.append(task_id)
                    continue
                try:
                    task = self._submit(template, slot, now)
                except UpdateInProgress:
                    # Not marked: the next tick tries again, while the slot is not missed.
                    _log.info("Recurring tasks wait for the self-update")
                    break
                except ValueError as exc:   # the runner refusing the task
                    _log.warning("Recurring tasks: %s did not queue (%s)", template.id, type(exc).__name__)
                    self._mark(template.id, slot, REFUSED, str(exc)[:200])
                    continue
                self._mark(template.id, slot, QUEUED, task_id=task.id)
                queued.append(task.id)
            return queued
        finally:
            self._tick_lock.release()

    # -------------------------------------------------------------- condition
    def _condition_check(self, template: Template) -> NamedCheck | None:
        """The template's "only if" check, read from his file now; None without one."""
        if not template.only_if:
            return None
        if self.condition is None:
            raise Refused("Conditions cannot run here.")
        try:
            checks = named_checks.for_workspace(
                named_checks.load(self.data_dir / named_checks.CHECKS_FILE), template.repo)
        except ChecksConfigError as exc:
            raise Refused(f"Named checks cannot be used: {exc}") from exc
        check = checks.get(template.only_if)
        if check is None:
            raise Refused(f"The condition {template.only_if!r} is not listed for {template.repo} "
                          f"in {named_checks.CHECKS_FILE}.")
        return check

    def _start_condition(self, template: Template, slot: float, check: NamedCheck) -> str:
        """Mark the slot as being checked and run the check (in a thread unless
        `background` is off). Returns the task id when it ran inline and queued one."""
        self._mark(template.id, slot, CHECKING)
        with self._checking_lock:
            self._checking.add(template.id)
        if self.background:
            threading.Thread(target=self._check_then_queue, args=(template, slot, check),
                             name=f"recurring-check-{template.id}", daemon=True).start()
            return ""
        return self._check_then_queue(template, slot, check)

    def _check_then_queue(self, template: Template, slot: float, check: NamedCheck) -> str:
        try:
            folder = self.runner.repos.get(template.repo)
            if not folder:
                self._mark(template.id, slot, REFUSED, "There is no local clone of this repository on this computer.")
                return ""
            try:
                where, run = self.condition(check, Path(folder))
            except Exception as exc:   # recorded as "could not run" below; the type is logged
                _log.warning("Recurring tasks: the condition of %s failed to run (%s)", template.id,
                             type(exc).__name__)
                where, run = "host", CheckRun(check.name, check.command, "error",
                                              note=f"The check failed to run ({type(exc).__name__}).")
            if run.outcome != "pass":
                self._mark(template.id, slot, SKIPPED, condition_reason(check.name, where, run))
                return ""
            current = self.get(template.id)
            if current is None:   # deleted while its check ran
                return ""
            try:
                task = self._submit(current, slot, self.clock())
            except UpdateInProgress:
                self._mark(template.id, slot, REFUSED, "A self-update was in progress.")
                return ""
            except ValueError as exc:
                self._mark(template.id, slot, REFUSED, str(exc)[:200])
                return ""
            self._mark(template.id, slot, QUEUED, task_id=task.id)
            return task.id
        except Exception as exc:   # a background thread must not die in silence
            _log.warning("Recurring tasks: the condition step of %s failed (%s)", template.id, type(exc).__name__)
            return ""
        finally:
            with self._checking_lock:
                self._checking.discard(template.id)

    # --------------------------------------------------------------- Run now
    def run_now(self, template_id: str) -> Task:
        """Queue the template's task now (Tasks > Recurring > Run now).

        Ignores the days, the time, the switch and the condition; keeps the weekly cap
        and one run at a time. Raises KeyError for an unknown template, Refused with the
        reason otherwise, and UpdateInProgress during a self-update."""
        if not self._tick_lock.acquire(timeout=30):
            raise Refused("Recurring tasks are busy; try again in a moment.")
        try:
            template = self.get(template_id)
            if template is None:
                raise KeyError(template_id)
            now = self.clock()
            if self._busy(template.id):
                raise Refused("Its previous run is still queued, running or checking its condition.")
            capped = self._cap_reason(template, now)
            if capped:
                raise Refused(f"It already queued {capped} (most per week).")
            self._ready(template)
            task = self._submit(template, now, now, manual=True)
            with connect(self.data_dir) as conn:
                self._record(conn, template.id, QUEUED, task_id=task.id, manual=True)
            return task
        finally:
            self._tick_lock.release()

    # ---------------------------------------------------------------- launch
    def _ready(self, template: Template) -> None:
        reason = self.runner.agents_available().get(template.agent, "unknown agent")
        if reason:
            raise Refused(reason)
        if not self.runner.repos.get(template.repo):
            raise Refused("There is no local clone of this repository on this computer.")

    def _submit(self, template: Template, slot: float, now: float, *, manual: bool = False) -> Task:
        """One normal local task from `template`, queued like one from the form.

        Its id comes from the slot, not the clock: one slot is handled once per
        template, so two runs of a template never share an id (and a row). A Run now
        id ends in "-now", so it never meets a scheduled slot's id."""
        stamp = datetime.fromtimestamp(slot).strftime("%Y%m%d-%H%M%S")
        task_id = f"{stamp}-{_slug(template.title)}-{template.id}" + ("-now" if manual else "")
        task = Task(id=task_id, repo=template.repo, title=template.title, details=template.details,
                    agent=template.agent, where="local", created_at=now, branch=f"baton/{task_id}",
                    base=template.base, model=template.model, effort=template.effort,
                    recurring=template.id)
        self.runner.submit(task)
        return task
