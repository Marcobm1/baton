"""Huo host bridge for the open-source `townhall` library.

Mounts `TownHallStore`, `TownHallEngine`, and `TownHallScheduler` inside Huo
with:
  - Durable SQLite storage at `<data_dir>/townhall.sqlite3`,
  - Live per-session event buffers for FastAPI SSE streaming,
  - Cooperative cancellation,
  - Automatic Telegram/Webhook completion notifications via `Notifier`,
  - Conversion of any Town Hall conclusion into a `/tasks/new` draft.
"""

from __future__ import annotations

import contextlib
import itertools
import logging
import math
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from townhall import (
    ClaudeCLIAdapter,
    CodexCLIAdapter,
    DemoAdapter,
    GeminiCLIAdapter,
    OpenCodeCLIAdapter,
    Participant,
    ParticipantAdapter,
    ScheduleSpec,
    SessionConfig,
    SessionEvent,
    SessionRecord,
    TownHallEngine,
    TownHallStore,
    TurnResult,
)
from townhall.planning import longest_run
from townhall.scheduler import is_schedule_due

from .task_store import UpdateInProgress
from .townhall_recovery import RecoveryStore

# Order in which sessions finished. time.time() moves in ~15 ms steps on Windows, so
# sessions that end together share a timestamp; this counter keeps their real order.
_FINISH_ORDER = itertools.count()

_log = logging.getLogger(__name__)

# Finished sessions kept in memory for pages still reading their events (GN-59). A
# page that opens one later reads it from the store instead, so the limits only
# bound memory: at most this many, and none older than this.
KEEP_FINISHED = 20
KEEP_FINISHED_SECONDS = 15 * 60

# Saved as "running" by a Baton that stopped (a self-update restart, a crash): the
# thread that ran it died with that process, so it will never end by itself (GN-91).
INTERRUPTED = "interrupted"
INTERRUPTED_ERROR = "Baton stopped while this session was running."


DEFAULT_GUEST_POOL = (
    "opencode-go/deepseek-v4-pro",
    "opencode-go/qwen4-max",
    "opencode-go/kimi-k3.1-pro",
    "opencode-go/glm-5.3",
)

MIN_PARTICIPANTS = 2
MAX_PARTICIPANTS = 4
MIN_TURN_TIMEOUT_SECONDS = 10
MAX_TURN_TIMEOUT_SECONDS = 1800
# HX-146: at 120 s, 10 of 72 calls in Marco's first debates were stopped and their answers lost.
DEFAULT_TURN_TIMEOUT_SECONDS = 600
MAX_DEBATE_SECONDS = 3600
VALID_PROVIDERS = ("claude-code", "codex", "gemini", "opencode")
PROVIDER_LABELS = {
    "claude-code": "Claude Code",
    "codex": "Codex",
    "gemini": "Gemini",
    "opencode": "OpenCode",
}
_SHORT_NAMES = {
    "claude-code": ("claude", "Claude"),
    "codex": ("codex", "Codex"),
    "gemini": ("gemini", "Gemini"),
    "opencode": ("opencode", "OpenCode"),
}
_QUOTA_PROVIDER_TO_FAMILY = {
    "claude": "claude-code",
    "codex": "codex",
    "gemini": "gemini",
    "opencode": "opencode",
}
_WINDOW_LABELS = {"5h": "5h", "week": "7d", "month": "30d"}


@dataclass
class ActiveTownHall:
    """In-memory state for a currently running Town Hall session."""

    session_id: str
    topic: str
    mode: str
    schedule_id: str = ""         # the schedule it runs for, if any
    closes_at: float = 0.0        # TC-14: when no more rounds start (0 = no limit), and the synthesis ends at the latest
    ends_by: float = 0.0
    cancel_event: threading.Event = field(default_factory=threading.Event)
    events: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False
    finished_at: float = 0.0
    finish_seq: int = 0
    cond: threading.Condition = field(default_factory=threading.Condition)

    def begin(self, config: SessionConfig) -> None:
        """TC-14: from now, the engine's clock is running."""
        now = time.time()
        self.closes_at = now + config.max_duration_seconds if config.max_duration_seconds else 0.0
        self.ends_by = now + longest_run(config)

    def push(self, ev: SessionEvent) -> None:
        with self.cond:
            self.events.append(ev.to_dict())
            if ev.type in ("session_completed", "session_cancelled", "session_failed"):
                self._finish()
            self.cond.notify_all()

    def mark_done(self) -> None:
        with self.cond:
            self._finish()
            self.cond.notify_all()

    def _finish(self) -> None:
        if not self.done:
            self.done = True
            self.finished_at = time.time()
            self.finish_seq = next(_FINISH_ORDER)


def pick_strong_model(catalog: dict[str, dict], preferred_tokens: tuple[str, ...]) -> str:
    """Choose the strongest matching model ID from a CLI catalog, or the first entry."""
    if not catalog:
        return ""
    keys = list(catalog.keys())
    for token in preferred_tokens:
        for k in keys:
            if token in k.casefold():
                return k
    return keys[0]


def build_core_participants(
    *,
    gemini_model: str = "",
    codex_model: str = "",
    claude_model: str = "",
) -> list[Participant]:
    return [
        Participant(id="gemini", name="Gemini", provider="gemini", model=gemini_model, role="core"),
        Participant(id="codex", name="Codex", provider="codex", model=codex_model, role="core"),
        Participant(id="claude", name="Claude", provider="claude-code", model=claude_model, role="core"),
    ]


def build_participants(entries: list[tuple[str, str]]) -> list[Participant]:
    """Build 2–4 validated core participants from user-selected `(provider, model)` pairs.

    Supports any mix of families (including multiple models from the same family)
    while assigning unique participant IDs and readable names.
    """
    cleaned: list[tuple[str, str]] = []
    for raw_provider, raw_model in entries:
        provider = (raw_provider or "").strip()
        model = (raw_model or "").strip()
        if provider not in VALID_PROVIDERS:
            raise ValueError(f"Unsupported participant family: {provider!r}")
        if not model:
            raise ValueError("Every participant must select a model.")
        cleaned.append((provider, model))
    if not (MIN_PARTICIPANTS <= len(cleaned) <= MAX_PARTICIPANTS):
        raise ValueError(
            f"Choose between {MIN_PARTICIPANTS} and {MAX_PARTICIPANTS} participants."
        )

    counts: dict[str, int] = {}
    for prov, _ in cleaned:
        counts[prov] = counts.get(prov, 0) + 1

    seen: dict[str, int] = {}
    participants: list[Participant] = []
    for prov, model in cleaned:
        base_id, base_name = _SHORT_NAMES[prov]
        seen[prov] = seen.get(prov, 0) + 1
        if counts[prov] == 1:
            pid = base_id
            name = base_name
        else:
            idx = seen[prov]
            short_model = model.rsplit("/", 1)[-1]
            pid = f"{base_id}_{idx}"
            name = f"{base_name} #{idx} ({short_model})"
        participants.append(
            Participant(id=pid, name=name, provider=prov, model=model, role="core")
        )
    return participants


def resolve_moderator_id(moderator: str, participants: list[Participant]) -> str:
    """Resolve a moderator selection (participant id or 0-based index) to an active participant id."""
    if not participants:
        return ""
    raw = (moderator or "").strip()
    by_id = {p.id: p.id for p in participants}
    if raw in by_id:
        return by_id[raw]
    if raw.isdigit():
        idx = int(raw)
        if 0 <= idx < len(participants):
            return participants[idx].id
    return participants[0].id


def format_provider_quotas(views: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Summarize remaining quota per Town Hall family from `quotas.all_windows()` views."""
    from . import quotas

    out: dict[str, dict[str, Any]] = {}
    for entry in quotas.by_provider(views):
        family = _QUOTA_PROVIDER_TO_FAMILY.get(entry.get("provider", ""))
        if not family:
            continue
        windows = entry.get("windows") or {}
        parts: list[str] = []
        min_left: float | None = None
        for kind in ("5h", "week", "month"):
            w = windows.get(kind)
            if not isinstance(w, dict) or w.get("left") is None:
                continue
            left = float(w["left"])
            if min_left is None or left < min_left:
                min_left = left
            parts.append(f"{_WINDOW_LABELS[kind]} {int(round(left))}%")
        out[family] = {
            "summary": " · ".join(parts),
            "age_s": max((w["age_s"] for w in windows.values()), default=0),
            "min_left": round(min_left, 1) if min_left is not None else None,
            "exhausted": min_left is not None and min_left <= 5.0,
        }
    return out


def townhall_task_draft(
    record: SessionRecord,
    *,
    repo: str = "",
    lang: str = "en",
) -> dict[str, str]:
    """Turn a completed Town Hall session into a prefilled `/tasks/new` draft."""
    es = lang == "es"
    title = f"Town Hall: {record.topic}".strip()[:160]
    parts: list[str] = [
        f"Objetivo debatido en Town Hall ({record.id}):\n{record.topic}"
        if es else
        f"Topic deliberated in Town Hall ({record.id}):\n{record.topic}"
    ]
    if record.partial:
        parts.append("Resultado parcial" if es else "Partial result")
        if record.missing_participant_ids:
            parts.append(("Sin intervención válida: " if es else "No valid turn: ")
                         + ", ".join(record.missing_participant_ids))
    if record.conclusion:
        c = record.conclusion
        if record.synthesis_failed:
            parts.append(("Síntesis fallida. Últimas posturas:\n" if es else "Synthesis failed. Latest positions:\n")
                         + c.conclusion)
        else:
            parts.append(
                (f"Conclusión del consejo ({c.moderator_name}):\n{c.conclusion}"
                 if es else f"Council conclusion ({c.moderator_name}):\n{c.conclusion}")
            )
        if c.summary and c.summary != c.conclusion:
            parts.append((f"Resumen:\n{c.summary}" if es else f"Summary:\n{c.summary}"))
        if c.agreements:
            hdr = "Acuerdos:" if es else "Agreements:"
            parts.append(hdr + "\n" + "\n".join(f"- {a}" for a in c.agreements))
        if c.disagreements:
            hdr = "Discrepancias / matices a tener en cuenta:" if es else "Open disagreements / caveats:"
            parts.append(hdr + "\n" + "\n".join(f"- {d}" for d in c.disagreements))
        if c.action_items:
            hdr = "Plan de acción priorizado:" if es else "Prioritized action plan:"
            parts.append(hdr + "\n" + "\n".join(f"{i}. {a}" for i, a in enumerate(c.action_items, 1)))
    if record.guest_selection:
        g = record.guest_selection
        parts.append(
            f"4º modelo invitado por consenso ({g.method}): {g.chosen_model}"
            if es else
            f"4th guest model chosen by consensus ({g.method}): {g.chosen_model}"
        )
    return {
        "repo": repo,
        "title": title,
        "details": "\n\n".join(parts)[:12000],
    }


class LiveTownHallStore(TownHallStore):
    """Stream committed debate replies only. Votes and synthesis use their own views."""

    def __init__(self, path: Path, active_for: Callable[[str], ActiveTownHall | None]):
        super().__init__(path)
        self.active_for = active_for

    def checkpoint_turn(self, sid: str, turn: TurnResult) -> None:
        super().checkpoint_turn(sid, turn)
        if turn.phase in ("independent", "debate", "open_floor"):
            active = self.active_for(sid)
            if active is not None:
                active.push(SessionEvent("turn_saved", sid, time.time(), turn.to_dict()))


class TownHallService:
    """Per-app Town Hall manager owned by `AppContext` (no global singletons)."""

    def __init__(
        self,
        data_dir: Path,
        *,
        on_finished: Callable[[SessionRecord, str], None] | None = None,
        adapter: ParticipantAdapter | dict[str, ParticipantAdapter] | None = None,
        find_claude: Callable[[], str | None] | None = None,
        find_codex: Callable[[], str | None] | None = None,
        find_agy: Callable[[], str | None] | None = None,
        find_opencode: Callable[[], str | None] | None = None,
    ):
        self.store = LiveTownHallStore(Path(data_dir) / "townhall.sqlite3", self.get_active)
        self.recovery = RecoveryStore(self.store.db_path)
        self._on_finished = on_finished
        self._custom_adapter = adapter
        self._find_claude = find_claude
        self._find_codex = find_codex
        self._find_agy = find_agy
        self._find_opencode = find_opencode
        self._lock = threading.Lock()
        self._active: dict[str, ActiveTownHall] = {}
        self._retrying: dict[str, threading.Event] = {}
        self._sched_lock = threading.Lock()
        # Gate shared with the task queue (`Runner.queue_admission`); see bind_updates().
        self._admission: Callable[[], Any] = lambda: contextlib.nullcontext(True)
        # Called after every session ends (any outcome); the app wakes a waiting update.
        self.on_session_end: Callable[[], None] | None = None

    def bind_updates(self, runner: Any) -> None:
        """Self-updates and restarts wait for running sessions (GN-91).

        A restart killed a debate two minutes in: the updater only counted queue
        tasks. Now the runner also asks this service, and a session starts only
        through the runner's admission gate, which is closed while an update is
        reserved, so none can start between that check and the restart.
        Lock order: the runner's lock, then this service's."""
        self._admission = runner.queue_admission
        runner.add_update_guard(lambda: self.active_count() > 0)

    def recover_interrupted(self) -> list[str]:
        """Mark sessions a previous Baton left as "running" as interrupted (GN-91).

        Call once at start-up, before any session starts. Their transcripts so far stay."""
        with self._lock:
            live = set(self._active)
        cut: list[str] = []
        for row in self.store.list_sessions(limit=100_000):
            if row.get("status") != "running" or row.get("id") in live:
                continue
            rec = self.store.get(row["id"])
            if rec is None or rec.status != "running":
                continue
            rec.status = INTERRUPTED
            rec.error = rec.error or INTERRUPTED_ERROR
            rec.finished_at = rec.finished_at or time.time()
            self.store.save(rec)
            cut.append(rec.id)
        if cut:
            _log.warning("Marked %d Town Hall session(s) cut by a restart as interrupted", len(cut))
        return cut

    def _resolve_adapter(self, *, demo: bool = False) -> ParticipantAdapter | dict[str, ParticipantAdapter]:
        if demo:
            return DemoAdapter()
        if self._custom_adapter is not None:
            return self._custom_adapter
        return {
            "claude-code": ClaudeCLIAdapter(binary=self._find_claude() if self._find_claude else None),
            "codex": CodexCLIAdapter(binary=self._find_codex() if self._find_codex else None),
            "gemini": GeminiCLIAdapter(binary=self._find_agy() if self._find_agy else None),
            "opencode": OpenCodeCLIAdapter(binary=self._find_opencode() if self._find_opencode else None),
        }

    def participant_adapters(self) -> ParticipantAdapter | dict[str, ParticipantAdapter]:
        """The read-only adapters a debate uses; orchestration leads draft plans with them."""
        return self._resolve_adapter()

    def get_active(self, session_id: str) -> ActiveTownHall | None:
        with self._lock:
            return self._active.get(session_id)

    def active_count(self) -> int:
        with self._lock:
            return len(self._retrying) + sum(1 for r in self._active.values() if not r.done)

    def _prune(self, now: float | None = None) -> None:
        """Drop finished sessions from memory (call with `_lock` held). Running ones stay.

        Every session's events were kept for the life of the app, so memory only grew.
        A page already reading one keeps its own reference; a page opened later falls
        back to the saved record.
        """
        now = time.time() if now is None else now
        # By finish order, not by timestamp: on Windows several can share one.
        finished = sorted((a.finish_seq, a.finished_at, sid)
                          for sid, a in self._active.items() if a.done)
        extra = len(finished) - KEEP_FINISHED
        for i, (_seq, at, sid) in enumerate(finished):
            if i < extra or now - at > KEEP_FINISHED_SECONDS:
                del self._active[sid]

    def resume_session(self, sid: str, interrupted_at: float, *, approved: bool, workspaces: set[str]) -> str:
        """Continue under the same ID. Only the server supplies admissible workspace paths."""
        if approved is not True:
            raise ValueError("Approval required")
        with self._sched_lock:
            old = self.store.get(sid)
            plan = self.recovery.read(old) if old else None
            if not plan or old.finished_at != interrupted_at:
                raise ValueError("Stale checkpoint")
            if plan.resolved_workspace and plan.resolved_workspace not in workspaces:
                raise ValueError("Workspace no longer available")
            if plan.schedule_id and self._schedule_running(plan.schedule_id):
                raise ValueError("Schedule already running")
            return self._launch(plan.config, demo=plan.demo, schedule_name=plan.schedule_name,
                                schedule_id=plan.schedule_id, prior=old)

    def start_session(
        self,
        config: SessionConfig,
        *,
        demo: bool = False,
        schedule_name: str = "",
        schedule_id: str = "",
    ) -> str:
        """Start a session in its own thread; raises UpdateInProgress during a self-update."""
        return self._launch(config, demo=demo, schedule_name=schedule_name, schedule_id=schedule_id)

    def _launch(self, config: SessionConfig, *, demo: bool, schedule_name: str,
                schedule_id: str, prior: SessionRecord | None = None) -> str:
        sid = prior.id if prior else uuid.uuid4().hex[:12]
        active = ActiveTownHall(session_id=sid, topic=config.topic.strip(), mode=config.mode,
                                schedule_id=schedule_id)
        active.begin(config)
        stub = SessionRecord(
            id=sid,
            topic=config.topic.strip(),
            mode=config.mode,
            status="running",
            workspace=config.workspace,
            language=config.language,
            participants=list(config.participants),
            started_at=time.time(),
        )
        adapter = self._resolve_adapter(demo=demo)
        # Counted as active before the gate opens again, so an update that asks
        # next sees it; refused while an update holds the gate.
        with self._admission() as allowed:
            if not allowed:
                raise UpdateInProgress
            with self._lock:
                self._prune()
                if sid in self._active and not self._active[sid].done:
                    raise ValueError("Already running")
                self._active[sid] = active
        try:
            if prior is None:
                self.store.save(stub)
                try:
                    self.recovery.remember(sid, config, demo, schedule_name, schedule_id)
                except (OSError, ValueError, RuntimeError, sqlite3.Error):
                    self.store.save(replace(stub, status="failed", finished_at=time.time()))
                    raise
            else:
                self.recovery.claim(sid, prior.finished_at)
                stub = replace(prior, status="running", finished_at=0, error="")
        except BaseException:
            with self._lock:
                self._active.pop(sid, None)
            raise

        def _worker() -> None:
            rec: SessionRecord | None = None
            terminal = None

            def forward(event: SessionEvent) -> None:
                nonlocal terminal
                if event.type == "session_started":         # its copy of the folder was made before
                    active.begin(config)
                if event.type in ("session_completed", "session_cancelled", "session_failed"):
                    terminal = event
                else:
                    active.push(event)

            try:
                engine = TownHallEngine(adapter, on_event=forward, checkpoints=self.store)
                if prior is None:
                    result = engine.run(config, session_id=sid, cancel_event=active.cancel_event)
                else:
                    result = engine.resume(config, stub, approved=True, cancel_event=active.cancel_event)
                self.store.save(result)
                rec = result
                if terminal is not None:
                    active.push(terminal)
            except Exception as exc:
                _log.warning("Town Hall session failed (%s)", type(exc).__name__)
                try:
                    failed = self.store.get(sid) or stub
                    failed.status = "failed"
                    failed.error = str(exc) or exc.__class__.__name__
                    failed.finished_at = time.time()
                    self.store.save(failed)
                except Exception as storage_error:
                    _log.warning("Town Hall could not persist failure (%s)", type(storage_error).__name__)
                    active.push(SessionEvent("storage_error", sid, time.time()))
                else:
                    rec = failed
                    active.push(SessionEvent("session_failed", sid, time.time(), {"status": "failed"}))
            finally:
                active.mark_done()
                with self._lock:
                    self._prune()
            if self.on_session_end is not None:
                try:
                    self.on_session_end()
                except Exception as exc:
                    _log.warning("Town Hall session-end hook failed (%s)", type(exc).__name__)
            if rec is not None and rec.status in ("completed", "failed") and self._on_finished is not None:
                try:
                    self._on_finished(rec, schedule_name)
                except Exception as exc:
                    _log.warning("Town Hall finished-session hook failed (%s)", type(exc).__name__)

        try:
            threading.Thread(target=_worker, name=f"huo-townhall-{sid}", daemon=True).start()
        except RuntimeError:
            try:
                self.store.save(prior or replace(stub, status="failed", finished_at=time.time()))
            finally:
                with self._lock:
                    self._active.pop(sid, None)
            raise
        return sid

    def retry_synthesis(self, sid: str, expected_turns: int, *, approved: bool) -> None:
        """Reserve one moderator call. Leave the persisted fallback visible until commit."""
        if approved is not True:
            raise ValueError("Approval required")
        cancel = threading.Event()
        with self._admission() as allowed:
            if not allowed:
                raise UpdateInProgress
            with self._lock:
                active = self._active.get(sid)
                if sid in self._retrying or (active and not active.done):
                    raise ValueError("Busy")
                self._retrying[sid] = cancel
        try:
            old = self.store.get(sid)
            if old is None or len(old.turns) != expected_turns:
                raise ValueError("Stale session")
            engine = TownHallEngine(self._resolve_adapter())
            result = engine.retry_synthesis(old, approved=True, cancel_event=cancel)
            if cancel.is_set() or self.store.get(sid) != old:
                raise ValueError("Session changed")
            self.store.save(result)
        finally:
            with self._lock:
                self._retrying.pop(sid, None)
            if self.on_session_end is not None:
                try:
                    self.on_session_end()
                except Exception as exc:
                    _log.warning("Town Hall retry-end hook failed (%s)", type(exc).__name__)

    def cancel_session(self, session_id: str) -> bool:
        active = self.get_active(session_id)
        if active is None or active.done:
            return False
        active.cancel_event.set()
        return True

    def trigger_schedule_now(self, schedule_id: str, *, demo: bool = False) -> str | None:
        spec = self.store.get_schedule(schedule_id)
        if spec is None:
            return None
        return self._start_schedule(spec, time.time(), demo=demo)

    def _start_schedule(self, spec: ScheduleSpec, now_ts: float, *, demo: bool = False) -> str:
        """A schedule's run, as a live session: events, Cancel, the active count."""
        cfg = replace(spec.to_session_config(), isolate_workspace=not demo)
        sid = self.start_session(cfg, demo=demo, schedule_name=spec.name, schedule_id=spec.id)
        # Marked when it starts, not when it ends: the next minute must not start it again.
        self.store.mark_schedule_run(spec.id, now_ts, sid)
        return sid

    def _schedule_running(self, schedule_id: str) -> bool:
        with self._lock:
            return any(a.schedule_id == schedule_id and not a.done for a in self._active.values())

    def tick_schedules(self, *, now_ts: float | None = None, now_dt: Any = None) -> list[str]:
        """Start the schedules that are due; returns the new session ids (GN-59).

        It used to run them through the library's scheduler, inside the minute tick,
        one after another: for as long as each debate took, with no live events, no
        Cancel and an active count of 0. Now each one starts like **Run now** and the
        tick returns at once. When a schedule is due is still the library's rule
        (`is_schedule_due`: enabled, in its hours, interval elapsed).
        """
        if not self._sched_lock.acquire(blocking=False):
            return []
        try:
            ts = time.time() if now_ts is None else float(now_ts)
            started: list[str] = []
            for spec in self.store.list_schedules():
                if not is_schedule_due(spec, now_ts=ts, now_dt=now_dt):
                    continue
                if self._schedule_running(spec.id):
                    continue     # still running from last time (Run now, or a long one)
                try:
                    started.append(self._start_schedule(spec, ts))
                except UpdateInProgress:
                    # Not marked as run, so it starts on the first tick after the update.
                    _log.info("Town Hall schedules wait for the self-update")
                    break
            return started
        finally:
            self._sched_lock.release()

    def stop_all(self) -> None:
        with self._lock:
            for cancel in self._retrying.values():
                cancel.set()
            for active in self._active.values():
                active.cancel_event.set()
                active.mark_done()


def total_seconds(debate: float, turn: float) -> float:
    """TC-14: how long a session with a debate limit can take. No round starts after the limit, but the
    one under way finishes, and then the moderator writes the synthesis: two more turns at most."""
    return float(debate) + 2 * float(turn)


def short_time(seconds: float) -> str:
    """"45 s", "10 min", "4 min 30 s", as `shortTime` in townhall.js."""
    whole = max(0, round(seconds))
    if whole < 120 and whole != 60:
        return f"{whole} s"
    minutes, rest = divmod(whole, 60)
    return f"{minutes} min {rest} s" if rest else f"{minutes} min"


def clamp_turn_timeout(value: float) -> float:
    """Clamp per-turn timeout to [MIN_TURN_TIMEOUT_SECONDS, MAX_TURN_TIMEOUT_SECONDS]."""
    val = float(value)
    if not math.isfinite(val):
        return float(DEFAULT_TURN_TIMEOUT_SECONDS)
    return max(float(MIN_TURN_TIMEOUT_SECONDS), min(float(MAX_TURN_TIMEOUT_SECONDS), val))


def clamp_debate_limit(value: float, least: float = 10.0) -> float:
    """Seconds after which no round starts. 0 runs every planned round (HX-146)."""
    val = float(value)
    return max(least, min(float(MAX_DEBATE_SECONDS), val)) if math.isfinite(val) and val > 0 else 0.0


def build_schedule_spec(
    *,
    name: str,
    topic: str,
    participants: list[Participant],
    workspace: str = "",
    guest_pool: list[str] | None = None,
    mode: str = "council",
    debate_rounds: int = 1,
    max_duration_seconds: float = 0.0,
    turn_timeout_seconds: float = DEFAULT_TURN_TIMEOUT_SECONDS,
    moderator_id: str = "claude",
    interval_hours: float = 168.0,
    allowed_hours: str = "",
    language: str = "es",
) -> ScheduleSpec:
    return ScheduleSpec(
        id=uuid.uuid4().hex[:10],
        name=name,
        topic=topic,
        participants=participants,
        mode="open_floor" if mode == "open_floor" else "council",
        workspace=workspace,
        guest_pool=list(guest_pool or ()),
        debate_rounds=max(0, min(3, int(debate_rounds))),
        max_duration_seconds=clamp_debate_limit(max_duration_seconds, 30.0),
        turn_timeout_seconds=clamp_turn_timeout(turn_timeout_seconds),
        moderator_id=moderator_id or "claude",
        interval_hours=max(1.0, float(interval_hours)),
        allowed_hours=allowed_hours.strip(),
        language=language,
    )
