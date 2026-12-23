"""What runs by itself: templates, schedule, conditions and Run now (TL-16, TL-17, HX-79;
docs/recurring-tasks.md).

The owner writes a template on Tasks > Scheduled. It does one of three things: it queues a task
(title, details, repository, agent, model, effort), it sends a message to a conversation, the
same one each time or a new one, or it begins one of his workflows (HX-80, `flow_runs.py`). And it
says when (`recurring_when.py`): on some days at some times, every so often, once, when its own
address is called (`hooks.py`) or, a workflow, when an issue or a pull request is opened. Once a minute
`RecurringTasks.tick` looks at each template that is on and finds its newest slot (the last time
at or before now). One may be of a helper (HX-109, `aides.py`): then the agent, the project and what it asks him are
that helper's, read each time, and the message begins a conversation of it. A task goes to the queue like one from the form, with its own worktree, pull
request, quota hold and review; a message goes like one he writes (`routes/recurring_chat.py`).
The rules, after T3 Code's scheduled tasks (`scheduledTasks/Schedule.ts`):

- **One run per slot.** The slot handled last is kept with the template, so a tick that comes
  again in the same minute, or after a restart, does not run it twice.
- **A slot missed by more than `MISSED_AFTER` (10 minutes) is skipped**, not caught up: after Huo
  was off for a night, Monday's 09:00 does not start at 14:00, and a template of every hour runs
  once, not nine times. What he sends once is his letter: it still goes up to a day late.
- **A slot whose previous run has not ended is skipped**: one run of a template at a time, never
  a pile of them behind a slow one.
- **Saving or switching on a template counts from that moment**: a slot that passed
  before it does not run (a template made at 09:05 for 09:00 first runs next time).
- **After `MAX_FAILS` failures in a row it is switched off** and he is told.

TL-17 adds three things:

- **"Only if"**: a template may name one check of the owner's `named-checks.json`
  (by name only: never free text, never a file from the repository). Before a run,
  the check runs in the repository's local clone (`TaskChecks.run_in_folder`: the
  Docker sandbox when ready, else this computer) in a thread of its own, so the
  minute tick never waits for it. Only a pass (exit 0) goes on; anything
  else is one `skipped` line in the template's history, with no notice and no agent.
- **A weekly cap** (`weekly_cap`): what a template ran since Monday 00:00 in his
  zone, by itself or by Run now. The next one is `capped`.
- **Run now** runs it at once: it ignores the days, the time and the switch
  (and the condition: he is there and pressed it), but not the cap nor "one run at a
  time".

Every handled slot leaves one line in `recurring_runs` (queued, busy, missed, capped,
skipped, refused or paused, with the reason) that the page shows; the newest one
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
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from . import aides, flows, hooks, named_checks, recurring_when
from .db import connect
from .inbox_sandbox import SANDBOX_AGENTS
from .named_checks import CheckRun, ChecksConfigError, NamedCheck
from .recurring_when import DAYS, DEFAULT_ZONE, EVERY, HOOK, ONCE, OPENED, latest_slot, next_slot, parse_weekdays, week_start, zone_info
from .task_store import Task, UpdateInProgress, _slug

__all__ = ["DAYS", "EVERY", "HOOK", "ONCE", "OPENED", "latest_slot", "next_slot", "parse_weekdays", "week_start", "zone_info"]
_log = logging.getLogger(__name__)

TASK, CHAT, FLOW = "task", "chat", "flow"   # what a template does
MISSED_AFTER = 600.0          # seconds: a slot later than this is skipped, not caught up
ONCE_LATE = 86400.0           # the same for what is sent once
WAITS = 2 * 3600.0            # how long a run waits for something that passes (a container that starts, others at work)
DONE_DAYS = 7                 # what was sent once leaves the page after these
MAX_TITLE = 200
MAX_DETAILS = 5000
MAX_MESSAGE = 20_000
MAX_TEMPLATES = 50
DEFAULT_CAP = 7               # most runs of a template in one week
MAX_CAP, MAX_CHAT_CAP = 50, 700      # a task costs far more than a message; every 15 minutes are 672
MAX_FAILS = 3
CALLS_AT_ONCE = 3             # runs that calls to an address may have open: nobody sends an event twice because Huo was busy
HISTORY_DAYS = 35             # history lines older than this are dropped
HISTORY_SHOWN = 10            # lines the page shows per template
QUEUED, BUSY, MISSED, REFUSED = "queued", "busy", "missed", "refused"
CAPPED, SKIPPED, CHECKING, SENDING, PAUSED = "capped", "skipped", "checking", "sending", "paused"
OK, FAILED, LIMIT, STOPPED = "ok", "failed", "limit", "stopped"      # how a run ended; "" while it has not
ASKS = ("each", "edits", "auto", "full")
_ID = re.compile(r"[a-f0-9]{8}")
_COLUMNS = ("id", "title", "details", "repo", "base", "agent", "model", "effort", "weekdays", "at",
            "enabled", "created_at", "armed_at", "last_slot", "last_task", "last_note", "only_if", "weekly_cap",
            "kind", "timing", "every", "hours", "once_at", "thread_id", "folder", "asks", "conditions", "fails",
            "hook_hash", "hook_at", "flow_id", "opened", "aide_id", "look")

# (check, folder) -> (where it ran, result). The default is `TaskChecks.run_in_folder`.
ConditionRunner = Callable[[NamedCheck, Path], tuple[str, CheckRun]]


class Refused(ValueError):
    """A template that cannot run now; the message says why, for the owner."""


class Skip(Refused):
    """It should not run now, and nothing is wrong: he stopped that conversation, there is no quota."""


class NoQuota(Skip):
    """Its agent has none left until the reset."""


class NotYet(Refused):
    """Something that passes: the next minute asks again, up to `WAITS`. `bad`: if it does not, something is wrong."""

    def __init__(self, why: str, *, bad: bool = False):
        super().__init__(why)
        self.bad = bad


class Gone(Refused):
    """What it wrote in does not exist any more."""


OPENINGS = ("issue", "pr")                         # HX-80: what is opened on GitHub begins a workflow or a helper
WAKES = (*OPENINGS, "merged", "checks", "task")   # HX-122: and a helper too, a pull request that is merged, the checks of the main branch that fail, a task that ends


@dataclass(frozen=True)
class Said:
    """What a call to its address says: the text for the agent, and what the page shows of it."""
    given: str
    shown: str
    line: int = 0             # its line of the log
    values: dict[str, dict[str, str]] = field(default_factory=dict)      # HX-80: what a workflow begins with (`flows.values_of`)
    key: str = ""             # which call or issue it is
    about: dict[str, Any] = field(default_factory=dict)       # the issue or the pull request
    his: bool = False                                         # he opened it himself


@dataclass(frozen=True)
class Template:
    id: str
    title: str
    details: str
    repo: str                                      # "" for a message in a folder without one
    base: str
    agent: str
    model: str = ""
    effort: str = ""
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)   # 0 = Monday ... 6 = Sunday
    at: str = "09:00"                              # HH:MM in his time zone; several with a space between
    enabled: bool = True
    created_at: float = 0.0
    armed_at: float = 0.0          # slots at or before this never run
    last_slot: float | None = None  # the newest slot handled (queued or skipped)
    last_task: str = ""            # the task the last queued slot made
    last_note: str = ""            # queued | busy | missed | capped | checking | "<kind>: <reason>"
    only_if: str = ""              # TL-17: a check name from named-checks.json ("" = none)
    weekly_cap: int = DEFAULT_CAP  # TL-17: most runs from Monday to Sunday
    kind: str = TASK               # HX-79: from here on
    timing: str = DAYS
    every: int = 0                 # minutes
    hours: str = ""                # "09:00-18:00", or all day
    once_at: float = 0.0
    thread_id: str = ""            # the conversation it writes in; "" starts one each time
    folder: str = ""               # where that one starts
    asks: str = "each"             # what that one asks him; with an address, the most any may do without asking
    conditions: str = ""           # which calls count (`hooks.conditions`)
    fails: int = 0                 # in a row
    hook_hash: str = field(default="", repr=False)
    hook_at: float = 0.0
    flow_id: str = ""              # HX-80: the workflow it begins; `details` has its values, one `name = value` a line
    opened: str = ""               # with that timing, what happens in `repo`: one of WAKES
    aide_id: str = ""              # HX-109: the helper that begins a conversation with it (`aides.py`)
    look: bool = False             # HX-110: that helper looks around instead, and proposes; `details` is what to look at, or ""

    def __post_init__(self) -> None:
        if not _ID.fullmatch(self.id) or self.kind not in (TASK, CHAT, FLOW) or self.asks not in ASKS:
            raise ValueError("rt_invalid")
        most = MAX_MESSAGE if self.kind == CHAT and self.timing != HOOK else MAX_DETAILS
        if not self.title.strip() or len(self.title) > MAX_TITLE or len(self.details) > most:
            raise ValueError("rt_invalid_title")
        recurring_when.check(self)
        if not self.agent and self.kind != FLOW or self.kind == TASK and not self.repo:
            raise ValueError("rt_invalid")
        if self.kind == FLOW:
            flows.check_values(self.details)
            if not _ID.fullmatch(self.flow_id):
                raise ValueError("rt_invalid_flow")
        if self.aide_id and (not aides.ID.fullmatch(self.aide_id) or self.kind != CHAT or self.thread_id):
            raise ValueError("rt_invalid")
        if self.look and (not self.aide_id or self.timing == OPENED):
            raise ValueError("rt_invalid")
        if self.timing == OPENED and (self.kind != FLOW and not self.aide_id or self.opened not in (WAKES if self.aide_id else OPENINGS) or not self.repo):
            raise ValueError("rt_invalid_opened")
        if self.kind == CHAT and not self.details.strip() and not self.look:
            raise ValueError("rt_invalid_message")
        if self.kind == CHAT and bool(self.thread_id) == bool(self.folder):
            raise ValueError("rt_invalid_where")
        if self.only_if and (len(self.only_if) > 64 or not named_checks.CHECK_NAME.fullmatch(self.only_if)):
            raise ValueError("rt_invalid_check")
        if type(self.weekly_cap) is not int or not 1 <= self.weekly_cap <= self.most_cap:
            raise ValueError("rt_invalid_cap")
        if self.timing in (HOOK, OPENED):
            hooks.check(self.details, self.conditions)
            if self.kind == TASK and self.agent not in SANDBOX_AGENTS:
                raise ValueError("rt_invalid_called_task")     # any other would run on this computer itself

    @property
    def most_cap(self) -> int:
        return MAX_CAP if self.kind == TASK else MAX_CHAT_CAP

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
    slot: float | None        # the scheduled slot (None for Run now and for a call)
    kind: str                 # queued | busy | missed | capped | skipped | refused | paused
    reason: str = ""
    task_id: str = ""         # what it made: a task, or a run of a workflow (its id begins with "wf-")
    manual: bool = False      # Run now
    thread_id: str = ""       # HX-79: the conversation it wrote in
    ended: str = ""           # ok | failed | limit | stopped, with a reason after ":"
    times: int = 1            # the same line, several slots in a row
    id: int = 0


def new_template_id() -> str:
    return secrets.token_hex(4)


def parse_cap(value: str, most: int = MAX_CAP) -> int:
    """The form's "most per week" (1 to `most`); empty is the default."""
    value = (value or "").strip()
    if not value:
        return DEFAULT_CAP
    if not value.isdecimal() or len(value) > 4 or not 1 <= int(value) <= most:
        raise ValueError("rt_invalid_cap")
    return int(value)


def _row_template(row: Any, aide: aides.Aide | None = None) -> Template:
    fields = {name: row[name] for name in _COLUMNS}
    if aide is not None:                           # what he changes in the helper changes what it does by itself
        fields |= {"agent": aide.agent, "model": aide.model, "effort": aide.effort, "asks": aide.asks, "folder": aide.folder_key,
                   "repo": row["repo"] and (aide.repo or row["repo"])}
    return Template(**fields | {
        "weekdays": tuple(int(d) for d in row["weekdays"] if d.isdigit()), "enabled": bool(row["enabled"]),
        "look": bool(row["look"]), "last_task": row["last_task"] or "", "last_note": row["last_note"] or "", "only_if": row["only_if"] or ""})


def _careful(t: Template, said: Said | None) -> Template:
    """HX-109: what somebody else opened may have orders in it, so there a helper asks him about everything, however free it is."""
    return replace(t, asks="each") if t.aide_id and said is not None and not said.his else t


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
    """The owner's recurring templates and the minute step that runs them.

    `runner` is the task runner (`agents_available()`, `repos.get()`, `submit()`,
    `store.active_local()`); `zone()` names his time zone; `clock()` is the time, which
    tests replace. `condition` runs a template's "only if" check (TL-17); without it a
    template with a condition never runs (its line says so). `background=False` does what is
    slow inside the tick, for tests. `chats` writes in the conversations (HX-79,
    `routes/recurring_chat.Chats`), `flows` begins the workflows (HX-80), and `on_paused` tells him that one was switched off."""

    def __init__(self, data_dir: Path, runner, zone: Callable[[], str] = lambda: DEFAULT_ZONE,
                 clock: Callable[[], float] = time.time, condition: ConditionRunner | None = None,
                 background: bool = True):
        self.data_dir = Path(data_dir)
        self.runner = runner
        self.zone = zone
        self.clock = clock
        self.condition = condition
        self.background = background
        self.chats: Any = None
        self.flows: Any = None             # flow_runs.Flows (HX-80)
        self.on_paused: Callable[[Template, str], None] | None = None
        self.calls = hooks.Calls(self.data_dir, lambda: self.clock())
        self._tick_lock = threading.Lock()
        self._going: dict[str, int] = {}   # templates whose condition or message is under way now
        self._going_lock = threading.Lock()
        self._waiting: dict[str, tuple[float, NotYet]] = {}     # the slot that waits, and for what

    # ------------------------------------------------------------- templates
    def list(self) -> list[Template]:
        with connect(self.data_dir) as conn:
            rows = conn.execute("SELECT * FROM recurring_templates ORDER BY created_at, id").fetchall()
        own = {a.id: a for a in aides.every(self.data_dir)} if any(row["aide_id"] for row in rows) else {}
        out = []
        for row in rows:
            try:
                out.append(_row_template(row, own.get(row["aide_id"])))
            except ValueError as exc:
                _log.warning("Recurring tasks: template %s is not valid (%s); skipped", row["id"], exc)
        return out

    def get(self, template_id: str) -> Template | None:
        return next((t for t in self.list() if t.id == template_id), None)

    def names(self) -> dict[str, str]:
        """Template id -> title, for the "Scheduled: <template>" line of task rows."""
        return {t.id: t.title for t in self.list()}

    def of_thread(self, thread_id: str) -> list[Template]:
        """What is on and writes in this conversation."""
        return [t for t in self.list() if t.thread_id == thread_id and t.enabled]

    def of_aide(self, aide_id: str) -> list[Template]:
        """What one of his helpers does by itself."""
        return [t for t in self.list() if t.aide_id == aide_id]

    def threads(self) -> set[str]:
        """The conversations something writes in: they are not old, however long he has not looked."""
        return {t.thread_id for t in self.list() if t.thread_id and t.enabled}

    def save(self, template: Template) -> Template:
        """Create or replace a template. A save counts from now: earlier slots never run."""
        with self._tick_lock:                      # what a run writes of it is not lost under this
            now = self.clock()
            old = self.get(template.id)
            if old is None and len(self.list()) >= MAX_TEMPLATES:
                raise ValueError("rt_too_many")
            template = replace(template, created_at=old.created_at if old else now, armed_at=now, fails=0,
                               last_slot=old.last_slot if old else None,
                               last_task=old.last_task if old else "", last_note=old.last_note if old else "",
                               hook_hash=old.hook_hash if old else "", hook_at=old.hook_at if old else 0.0)
            values = {name: getattr(template, name) for name in _COLUMNS} | {
                "weekdays": "".join(str(d) for d in template.weekdays), "enabled": int(template.enabled)}
            updates = ", ".join(f"{c} = excluded.{c}" for c in _COLUMNS[1:])
            with connect(self.data_dir) as conn:
                conn.execute(f"INSERT INTO recurring_templates({', '.join(_COLUMNS)}) VALUES ({', '.join('?' for _ in _COLUMNS)}) "
                             f"ON CONFLICT(id) DO UPDATE SET {updates}", tuple(values.values()))
        return template

    def _set(self, template_id: str, **what: Any) -> bool:
        """Change only these columns: the names are this module's, never the page's."""
        with connect(self.data_dir) as conn:
            return conn.execute(f"UPDATE recurring_templates SET {', '.join(f'{k} = ?' for k in what)} WHERE id = ?",
                                (*what.values(), template_id)).rowcount > 0

    def set_enabled(self, template_id: str, enabled: bool) -> Template:
        what: dict[str, Any] = {"enabled": 1, "armed_at": self.clock(), "fails": 0} if enabled else {"enabled": 0}
        if not self._set(template_id, **what):
            raise KeyError(template_id)
        return self.get(template_id)  # type: ignore[return-value]

    def new_secret(self, template_id: str) -> str:
        """The secret of its address, to show once. The one before stops at that moment."""
        template = self.get(template_id)
        if template is None or template.timing != HOOK:
            raise KeyError(template_id)
        secret = hooks.new_secret()
        self._set(template_id, hook_hash=hooks.hash_token(secret), hook_at=self.clock())
        return secret

    def drop_secret(self, template_id: str) -> None:
        if not self._set(template_id, hook_hash="", hook_at=0.0):
            raise KeyError(template_id)

    def delete(self, template_id: str) -> bool:
        """Remove a template and its history. Its tasks and conversations stay, without the link's name."""
        with connect(self.data_dir) as conn:
            conn.execute("DELETE FROM recurring_runs WHERE template_id = ?", (template_id,))
            self.calls.forget(conn, template_id)
            return conn.execute("DELETE FROM recurring_templates WHERE id = ?", (template_id,)).rowcount > 0

    def _mark(self, t: Template, slot: float | None, kind: str, reason: str = "", *, task_id: str = "", thread_id: str = "") -> None:
        """Record what became of a run on the template (only these columns, so a save meanwhile
        keeps its fields) and, unless it is still under way, as a history line. No slot: a call."""
        what: dict[str, Any] = {"last_note": f"{kind}: {reason}" if reason else kind}
        if slot is not None:
            what["last_slot"] = slot
        if task_id:
            what["last_task"] = task_id
        if t.timing == ONCE:
            what["enabled"] = 0                    # from the first mark: it never goes twice
        self._set(t.id, **what)
        if kind not in (CHECKING, SENDING):
            with connect(self.data_dir) as conn:
                self._record(conn, t.id, kind, slot=slot, reason=reason, task_id=task_id, thread_id=thread_id)

    # --------------------------------------------------------------- history
    def _record(self, conn, template_id: str, kind: str, *, slot: float | None = None, reason: str = "",
                task_id: str = "", thread_id: str = "", manual: bool = False) -> None:
        now, reason = self.clock(), reason[:300]
        last = conn.execute("SELECT * FROM recurring_runs WHERE template_id = ? ORDER BY at DESC, id DESC LIMIT 1", (template_id,)).fetchone()
        if last and kind not in (QUEUED, PAUSED) and (last["kind"], last["reason"]) == (kind, reason):
            # Every quarter of an hour with the same to say is one line, not a hundred.
            conn.execute("UPDATE recurring_runs SET at = ?, slot = ?, times = times + 1 WHERE id = ?", (now, slot, last["id"]))
        else:
            conn.execute("INSERT INTO recurring_runs(template_id, at, slot, kind, reason, task_id, thread_id, manual) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (template_id, now, slot, kind, reason, task_id, thread_id, 1 if manual else 0))
        conn.execute("DELETE FROM recurring_runs WHERE at < ?", (now - HISTORY_DAYS * 86400,))

    def history(self, template_id: str, limit: int = HISTORY_SHOWN) -> list[Run]:
        """The template's newest history lines, newest first."""
        with connect(self.data_dir) as conn:
            rows = conn.execute("SELECT * FROM recurring_runs WHERE template_id = ? ORDER BY at DESC, id DESC "
                                "LIMIT ?", (template_id, limit)).fetchall()
        return [_row_run(r) for r in rows]

    def _open_runs(self, template_id: str) -> list[Run]:
        with connect(self.data_dir) as conn:
            return [_row_run(r) for r in conn.execute("SELECT * FROM recurring_runs WHERE template_id = ? AND kind = ? AND ended = '' ORDER BY id",
                                                      (template_id, QUEUED))]

    def queued_this_week(self, template_id: str, now: float | None = None) -> int:
        """Runs of the template since Monday 00:00 in his zone (by itself or by Run now)."""
        now = self.clock() if now is None else now
        with connect(self.data_dir) as conn:
            return conn.execute("SELECT COUNT(*) FROM recurring_runs WHERE template_id = ? AND kind = ? "
                                "AND at >= ?", (template_id, QUEUED, week_start(now, self.zone()))).fetchone()[0]

    def _cap_reason(self, template: Template, now: float) -> str:
        done = self.queued_this_week(template.id, now)
        return f"{done} of {template.weekly_cap} this week" if done >= template.weekly_cap else ""

    # --------------------------------------------------------- how runs ended
    def _settle(self, t: Template) -> Template:
        """Ask how its runs ended, and count the failures in a row."""
        for run in self._open_runs(t.id):
            ended = self._ended(t, run)
            if not ended:
                continue
            with connect(self.data_dir) as conn:
                conn.execute("UPDATE recurring_runs SET ended = ? WHERE id = ?", (ended[:300], run.id))
            how, _, why = ended.partition(":")
            if how == FAILED:
                t = self._failed(t, why)
            elif how == OK and t.fails:
                self._set(t.id, fails=0)
                t = replace(t, fails=0)
        return t

    def _ended(self, t: Template, run: Run) -> str:
        if t.kind == FLOW:
            # One that waits for him has not ended: the next time finds it busy, and nothing piles up behind his answer.
            made = self.flows.get(run.task_id) if self.flows is not None else None
            return OK if made is None or made.state == "done" else STOPPED if made.ended_at else ""
        if t.look or run.thread_id:
            return self.chats.ended(t, run) if self.chats is not None else OK
        task = self.runner.store.get(run.task_id) if run.task_id else None
        if task is None:
            return OK
        if not task.finished:
            return ""
        # The queue has its own way of waiting for a limit.
        return f"{FAILED}:{task.message}" if task.status == "failed" and not task.limit_stop else OK if task.status in ("done", "no-changes") else STOPPED

    def _failed(self, t: Template, reason: str) -> Template:
        t = replace(t, fails=t.fails + 1)
        self._set(t.id, fails=t.fails)
        return self._pause(t, reason) if t.fails >= MAX_FAILS and t.enabled else t

    def _pause(self, t: Template, reason: str) -> Template:
        """Switch it off, say so in its history and tell him."""
        self._set(t.id, enabled=0, last_note=f"{PAUSED}: {reason}"[:300])
        with connect(self.data_dir) as conn:
            self._record(conn, t.id, PAUSED, reason=reason)
        _log.info("Recurring tasks: %s was switched off", t.id)
        if self.on_paused is not None:
            try:
                self.on_paused(t, reason)
            except Exception as exc:               # his notice is not worth the others' minute
                _log.warning("Recurring tasks: could not tell that %s was switched off (%s)", t.id, type(exc).__name__)
        return replace(t, enabled=False)

    def _refuse(self, t: Template, slot: float | None, exc: ValueError) -> None:
        """One run that did not start: why, and what it means for the next ones."""
        reason, fine = str(exc)[:200], isinstance(exc, Skip) or isinstance(exc, NotYet) and not exc.bad
        if isinstance(exc, Gone) and t.timing == ONCE:
            self.delete(t.id)                      # he deleted the conversation and what was for it
            return
        self._mark(t, slot, SKIPPED if fine else REFUSED, reason)
        if isinstance(exc, Gone):
            self._pause(t, reason)
        elif not fine:
            self._failed(t, reason)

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
        """Its previous task, while that one is still queued or running."""
        return next((t for t in self.runner.store.active_local() if t.recurring == template_id), None)

    def checking(self, template_id: str) -> bool:
        with self._going_lock:
            return self._going.get(template_id, 0) > 0

    def _hold(self, template_id: str, more: int) -> None:
        with self._going_lock:
            self._going[template_id] = self._going.get(template_id, 0) + more
            if not self._going[template_id]:
                del self._going[template_id]

    def going(self, t: Template) -> int:
        """How many runs of it have not ended."""
        with self._going_lock:
            starting = self._going.get(t.id, 0)
        return starting + (len(self._open_runs(t.id)) if t.kind != TASK else sum(1 for x in self.runner.store.active_local() if x.recurring == t.id))

    def busy(self, t: Template) -> bool:
        """Whether a run of it is under way right now, for the page: the minute writes down how they ended."""
        if t.kind != TASK:
            return self.checking(t.id) or any(not self._ended(t, run) for run in self._open_runs(t.id))
        return self.going(t) > 0

    def tick(self, now: float | None = None) -> list[str]:
        """The minute step: run the due slots; returns the new task ids (what is slow, a
        condition or a message, goes on from a thread of its own)."""
        if not self._tick_lock.acquire(blocking=False):
            return []           # the last tick is still at it
        try:
            now = self.clock() if now is None else now
            queued: list[str] = []
            for template in self.list():
                if template.timing == ONCE and not template.enabled and (template.last_slot or now) < now - DONE_DAYS * 86400:
                    self.delete(template.id)
                    continue
                template = self._settle(template)
                slot = self.due(template, now)
                waited = self._waiting.pop(template.id, None)
                if waited and waited[0] != slot and template.enabled:
                    self._refuse(template, *waited)            # another time came while it waited
                    template = self.get(template.id) or replace(template, enabled=False)
                if slot is None or not template.enabled:
                    continue
                waited = waited if waited and waited[0] == slot else None
                if now - slot > (ONCE_LATE if template.timing == ONCE else WAITS if waited else MISSED_AFTER):
                    if waited:
                        self._refuse(template, *waited)
                    else:
                        self._mark(template, slot, MISSED)
                    continue
                if self.going(template):
                    self._mark(template, slot, BUSY)
                    continue
                capped = self._cap_reason(template, now)
                if capped:
                    self._mark(template, slot, CAPPED, capped)
                    continue
                try:
                    self._ready(template)
                    check = self._condition_check(template)
                except NotYet as exc:
                    self._waiting[template.id] = (slot, exc)
                    continue
                except Refused as exc:
                    self._refuse(template, slot, exc)
                    continue
                if check is not None or template.kind != TASK:
                    made = self._start(template, slot, check)
                    if made:
                        queued.append(made)
                    continue
                try:
                    task = self._submit(template, slot, now)
                except UpdateInProgress:
                    # Not marked: the next tick tries again, while the slot is not missed.
                    _log.info("Recurring tasks wait for the self-update")
                    break
                except ValueError as exc:   # the runner refusing the task
                    _log.warning("Recurring tasks: %s did not queue (%s)", template.id, type(exc).__name__)
                    self._refuse(template, slot, exc)
                    continue
                self._mark(template, slot, QUEUED, task_id=task.id)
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

    def _start(self, template: Template, slot: float | None, check: NamedCheck | None, said: Said | None = None) -> str:
        """What is slow: the check, and opening a conversation. The slot is marked before anything
        is sent, so a stop of Huo in the middle loses one run and never makes two. Returns what it
        made when it ran here (`background` off)."""
        self._mark(template, slot, CHECKING if check else SENDING)
        self._hold(template.id, 1)
        if self.background:
            threading.Thread(target=self._check_then_run, args=(template, slot, check, said),
                             name=f"recurring-check-{template.id}", daemon=True).start()
            return ""
        return self._check_then_run(template, slot, check, said)

    def _passes(self, template: Template, check: NamedCheck) -> None:
        folder = self.runner.repos.get(template.repo)
        if not folder:
            raise Refused("There is no local clone of this repository on this computer.")
        try:
            where, run = self.condition(check, Path(folder))  # type: ignore[misc]
        except Exception as exc:   # recorded as "could not run" below; the type is logged
            _log.warning("Recurring tasks: the condition of %s failed to run (%s)", template.id,
                         type(exc).__name__)
            where, run = "host", CheckRun(check.name, check.command, "error",
                                          note=f"The check failed to run ({type(exc).__name__}).")
        if run.outcome != "pass":
            raise Skip(condition_reason(check.name, where, run))

    def _check_then_run(self, template: Template, slot: float | None, check: NamedCheck | None, said: Said | None = None) -> str:
        try:
            try:
                if check is not None:
                    self._passes(template, check)
                current = self.get(template.id)
                if current is None:   # deleted while its check ran
                    return ""
                current = _careful(current, said)
                if current.kind == CHAT:
                    made = {"thread_id": self.chats.send(current, said)}
                elif current.kind == FLOW:
                    made = {"task_id": self._begin(current, f"slot:{slot}", said)}
                else:
                    made = {"task_id": self._submit(current, slot or self.clock(), self.clock(), said=said).id}
            except UpdateInProgress:
                self._mark(template, slot, REFUSED, "A self-update was in progress.")
                return ""
            except ValueError as exc:
                self._refuse(template, slot, exc)
                if said is not None:
                    self.calls.change(said.line, hooks.REFUSED, str(exc))
                return ""
            self._mark(current, slot, QUEUED, **made)
            return next(iter(made.values()))
        except Exception as exc:   # a background thread must not die in silence
            _log.warning("Recurring tasks: a run of %s failed (%s)", template.id, type(exc).__name__)
            self._refuse(template, slot, Refused("rt_why_broke"))
            return ""
        finally:
            self._hold(template.id, -1)

    # --------------------------------------------------------------- Run now
    def run_now(self, template_id: str) -> Task | str:
        """Run the template now (Tasks > Scheduled > Run now): the task it queued, or the id of the
        conversation it wrote in or of the run of its workflow.

        Ignores the days, the time, the switch and the condition; keeps the weekly cap
        and one run at a time. Raises KeyError for an unknown template, Refused with the
        reason otherwise, and UpdateInProgress during a self-update."""
        if not self._tick_lock.acquire(timeout=30):
            raise Refused("Recurring tasks are busy; try again in a moment.")
        try:
            template = self.get(template_id)
            if template is None:
                raise KeyError(template_id)
            if template.timing in (HOOK, OPENED):
                raise Refused("rt_why_only_called")       # it is made of what a call brings
            now = self.clock()
            template = self._settle(template)
            if self.going(template):
                raise Refused("Its previous run is still queued, running or checking its condition.")
            capped = self._cap_reason(template, now)
            if capped:
                raise Refused(f"It already queued {capped} (most per week).")
            self._ready(template)
            if template.kind == FLOW:
                run = self._begin(template, f"now:{secrets.token_hex(8)}")
                self._ran(template, task_id=run)
                return run
            if template.kind == TASK:
                task = self._submit(template, now, now, manual=True)
                self._ran(template, task_id=task.id)
                return task
            self._hold(template.id, 1)
        finally:
            self._tick_lock.release()
        try:
            thread_id = self.chats.send(template, None)
            self._ran(template, thread_id=thread_id)
            return thread_id
        finally:
            self._hold(template.id, -1)

    def _ran(self, template: Template, **made: str) -> None:
        if template.timing == ONCE:
            self._set(template.id, enabled=0, last_slot=self.clock())      # it has gone: not again at its time
        with connect(self.data_dir) as conn:
            self._record(conn, template.id, QUEUED, manual=True, **made)

    # --------------------------------------------------------------- its address
    def called(self, template_id: str, said: Said) -> None:
        """HX-79: somebody with its secret called. It starts and this returns; Refused says why not."""
        if not self._tick_lock.acquire(timeout=8):
            raise NotYet("rt_why_busy")
        try:
            template = self.get(template_id)
            template = template and _careful(self._settle(template), said)
            if template is None or template.timing not in (HOOK, OPENED) or not template.enabled:
                raise Skip("rt_why_off")
            if template.kind != FLOW and self.going(template) >= CALLS_AT_ONCE:        # those of a workflow wait in a queue of its own
                raise NotYet("rt_why_busy")
            capped = self._cap_reason(template, self.clock())
            if capped:
                raise Skip("rt_run_capped")
            self._ready(template)
            self._start(template, None, None, said)
        finally:
            self._tick_lock.release()

    def room(self, template: Template) -> bool:
        """HX-80: whether it may begin another one this week: without it nobody asks GitHub what was opened."""
        return template.enabled and not self._cap_reason(template, self.clock())

    # ---------------------------------------------------------------- launch
    def _begin(self, t: Template, key: str, said: Said | None = None) -> str:
        """HX-80: begin its workflow. The key is the same for the same slot, call or issue: it begins once."""
        run = self.flows.start(t.flow_id, said.values if said else flows.values_of(t.details), key=f"{t.id}:{said.key if said else key}", began=t.id,
                               about=said.about if said else None, trust="fork" if said and said.about.get("fork") else "")
        return run.id

    def _ready(self, template: Template) -> None:
        if template.kind == FLOW:
            if self.flows is None:
                raise Refused("rt_why_broke")
            if flows.get(self.data_dir, template.flow_id) is None:
                raise Gone("fl_why_no_flow")
            return
        if template.kind == CHAT:
            if self.chats is None:
                raise Refused("rt_why_broke")
            if template.aide_id and aides.get(self.data_dir, template.aide_id) is None:
                raise Gone("hp_err_gone")
            last = next((r.ended for r in self.history(template.id) if r.ended), "")
            until = last.partition(":")[2]
            self.chats.ready(template, limited=float(until) if last.startswith(LIMIT) and until else 0.0)
            return
        reason = self.runner.agents_available().get(template.agent, "unknown agent")
        if reason:
            raise Refused(reason)
        if not self.runner.repos.get(template.repo):
            raise Refused("There is no local clone of this repository on this computer.")

    def _submit(self, template: Template, slot: float, now: float, *, manual: bool = False, said: Said | None = None) -> Task:
        """One normal local task from `template`, queued like one from the form.

        Its id comes from the slot, not the clock: one slot is handled once per
        template, so two runs of a template never share an id (and a row). A Run now
        id ends in "-now", and one of a call in a number of its own, so they never meet
        a scheduled slot's id. What a call started is `untrusted`, like a task of the inbox: in its
        container, and its pull request waits for him."""
        stamp = datetime.fromtimestamp(slot).strftime("%Y%m%d-%H%M%S")
        task_id = f"{stamp}-{_slug(template.title)}-{template.id}" + ("-now" if manual else f"-{secrets.token_hex(3)}" if said else "")
        task = Task(id=task_id, repo=template.repo, title=template.title, details=said.given if said else template.details,
                    agent=template.agent, where="local", created_at=now, branch=f"baton/{task_id}",
                    base=template.base, model=template.model, effort=template.effort,
                    recurring=template.id, untrusted=said is not None)
        self.runner.submit(task)
        return task


def _row_run(r: Any) -> Run:
    return Run(at=r["at"], slot=r["slot"], kind=r["kind"], reason=r["reason"], task_id=r["task_id"], manual=bool(r["manual"]),
               thread_id=r["thread_id"], ended=r["ended"], times=r["times"], id=r["id"])
