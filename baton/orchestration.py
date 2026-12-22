"""Town Hall orchestration inside Huo (HU-03).

One owner-facing service over two pieces that already exist:

- the `ai-townhall` workflow journal and coordinator (objective, lead, plan,
  mandate, attempts, handoffs; an append-only SQLite log is the truth), and
- Huo's `PolicyExecutionBridge` (HU-01), which runs each attempt on the normal
  task queue inside the Docker sandbox and checks it against the host's own
  copy of the mandate.

The page in `routes/orchestration.py` only calls the methods here. Every
decision the owner takes (confirm the lead, approve the mandate or one attempt,
override the lead, resume, Stop) is recorded with the fixed owner identity
`OWNER_ID`: Huo has one owner, and the routes are behind its access key and
CSRF check, so the identity comes from the server, never from the browser.

HU-08: a host success is never enough. The coordinator's reviewer is
`HostEvidenceReview` (`orchestration_review.py`): the host checks its own
evidence, then an independent colleague (a lead other than the worker) reviews
it with Town Hall's AI-02 `EvidenceReviewer`. Budget quotes use the host's own
cost per turn (`PolicyExecutionBridge.cost_per_turn`). Leads and reviewers get
no path: the lead's first plan reads host-made text snapshots
(`planning_snapshots`), and in the app both answer through
`colleague_transport` (their CLI in the sandbox, on an empty folder).
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from concurrent.futures import Future
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

from townhall import Participant
from townhall.workflow import (
    Artifact,
    AttemptKey,
    BudgetLimits,
    Capability,
    Criterion,
    CriterionOutputs,
    Mandate,
    Objective,
    Operation,
    ProviderEligibility,
    Resource,
    ResourceKind,
    Plan,
    TaskOutput,
    TaskState,
    WorkflowState,
    new_id,
    validate_plan,
)
from townhall.workflow_coordinator import WorkflowCoordinator
from townhall.workflow_host import HostRunnerAdapter, HuoBridgeClient
from townhall.workflow_lead import LeadOutputError, ReadOnlyLeadAdapter
from townhall.workflow_policy import GateDecision, request_digest, task_capabilities, validate_artifact_path
from townhall.workflow_store import EventKind, HostOutcome, JournalConflict, WorkflowJournal, WorkflowView

from . import plan_amendment
from .orchestration_review import HostEvidenceReview, recorded_verdicts, verdict_summary
from .sandbox import find_hardlinks

log = logging.getLogger(__name__)

OWNER_ID = "owner"
DATA_CLASS = "public"
LEAD_PROVIDERS = ("claude-code", "codex", "gemini", "opencode")
PROVIDER_LABELS = {
    "claude-code": "Claude Code",
    "codex": "Codex",
    "gemini": "Gemini",
    "opencode": "OpenCode",
}
# Operations that change the workspace. Locked until the HU-04 audit closes
# (BATON_ORCHESTRATION_WRITES=1 unlocks them).
WRITE_OPERATIONS = frozenset({
    Operation.WRITE_ARTIFACT, Operation.DELETE_ARTIFACT, Operation.COMMIT, Operation.OPEN_PR,
})
CLOSED_STATES = frozenset({WorkflowState.COMPLETED, WorkflowState.FAILED, WorkflowState.CANCELLED})
RUNNING_STATES = frozenset({WorkflowState.ACTIVE, WorkflowState.PAUSED, WorkflowState.STOPPING})
GATE_MINUTES = 10
# What the lead sees of the workspace when it drafts the first plan (HU-08).
MAX_SNAPSHOT_FILES = 40
MAX_SNAPSHOT_FILE_BYTES = 32 * 1024
MAX_SNAPSHOT_CHARS = 120_000
MAX_GOAL = 2000
PLAN_ATTEMPTS = 2           # GN-124: the lead's first plan, plus one retry that shows it the refusal
MAX_REFUSAL = 2000          # characters of a refusal the lead gets back
MAX_LINE = 500
MAX_LINES = 10
OWNER_REVIEW_GATE = "owner-review"
# GN-96: what the owner may record for an interrupted (`unresolved`) attempt.
OWNER_OUTCOMES = ("succeeded", "failed", "cancelled")
_GITHUB_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")

_META_SQL = """CREATE TABLE IF NOT EXISTS huo_objectives (
    objective_id TEXT PRIMARY KEY,
    workspace_kind TEXT NOT NULL,
    workspace_key TEXT NOT NULL,
    workspace_label TEXT NOT NULL,
    lead_model TEXT NOT NULL DEFAULT '',
    worker_id TEXT NOT NULL DEFAULT '',
    worker_model TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
)"""


class OrchestrationError(ValueError):
    """A refusal the owner can read on the page (HTTP 400/409)."""


class WorkspaceHardlinksError(OrchestrationError):
    """The chosen work folder contains hard links and cannot be mounted safely."""

    def __init__(self, hardlinks: list[str]) -> None:
        self.hardlinks = tuple(hardlinks)
        super().__init__(
            "This work folder cannot be mounted in the orchestration sandbox because it contains "
            f"hard links: {', '.join(self.hardlinks)}. Choose another folder or remove those hard links."
        )


@dataclass(frozen=True)
class Workspace:
    """Where an objective may work: a registered repository or a work folder."""

    kind: ResourceKind
    key: str
    label: str
    path: Path

    @property
    def resource(self) -> Resource:
        return Resource(self.kind, self.key)


def _lines(raw: str, field: str, *, required: bool) -> tuple[str, ...]:
    items = tuple(line.strip() for line in (raw or "").splitlines() if line.strip())
    if required and not items:
        raise OrchestrationError(f"Write at least one {field}.")
    if len(items) > MAX_LINES:
        raise OrchestrationError(f"At most {MAX_LINES} {field} lines.")
    if any(len(line) > MAX_LINE for line in items):
        raise OrchestrationError(f"Each {field} line must be under {MAX_LINE} characters.")
    return items


def capability_text(cap: Capability) -> str:
    return f"{cap.operation.value} {cap.scope}"


def task_capability_lines(task: Any) -> list[str]:
    """A task's capabilities as text, each once, in `task_capabilities` order.

    `task_capabilities` adds a read for every declared input and a write for
    every output, so a file the plan also lists as a capability appears twice."""
    return list(dict.fromkeys(capability_text(c) for c in task_capabilities(task)))


def _listed_files(root: Path, *, limit: int = 200, depth: int = 3) -> tuple[list[str], bool]:
    """Up to `limit` relative file names (no hidden ones, no links), and whether
    the list was cut."""
    names: list[str] = []
    base = len(root.parts)
    for current, dirs, files in os.walk(root):
        here = Path(current)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (here / d).is_symlink())[:50]
        if len(here.parts) - base >= depth:
            dirs[:] = []
        for name in sorted(files):
            if name.startswith(".") or (here / name).is_symlink():
                continue
            names.append(here.joinpath(name).relative_to(root).as_posix())
            if len(names) >= limit:
                return names, True
    return names, False


def _bounded_listing(root: Path, *, limit: int = 200, depth: int = 3) -> str:
    """A short list of relative file names, so the lead knows what is there."""
    names, cut = _listed_files(root, limit=limit, depth=depth)
    return "\n".join(names) + ("\n…" if cut else "")


def _refusal_context(refusal: str) -> str:
    """GN-124: the host's note for a retried plan. The refusal may echo the lead's own
    words, so it stays data inside markers it cannot close (and Town Hall fences the
    whole context as untrusted on top)."""
    if not refusal:
        return ""
    quoted = refusal.replace("<<<END_PLAN_REFUSAL>>>", "[END_PLAN_REFUSAL]")
    return ("Huo's plan validation refused your previous reply. The refusal is quoted below as data. "
            "Reply with a complete corrected plan in the same JSON shape; the rules have not changed.\n"
            "<<<PLAN_REFUSAL>>>\n" + quoted + "\n<<<END_PLAN_REFUSAL>>>\n\n")


def _replan_context(refusal: str, plan: Plan) -> str:
    """GN-125: what the lead is told when the owner asks for a new plan: the owner did
    not approve the last one, and why Huo refused its mandate (if it did). Both are host
    or owner facts quoted as data; Town Hall fences the whole context as untrusted."""
    asked = sorted({capability_text(c) for task in plan.tasks for c in task_capabilities(task)})
    text = ("The owner did not approve your previous plan and asked for a new one. Reply with a complete "
            "new plan in the same JSON shape; the rules have not changed.\n"
            "Capabilities your previous plan asked for:\n" + "\n".join(f"- {c}" for c in asked[:40]) + "\n")
    if refusal:
        quoted = refusal.replace("<<<END_MANDATE_REFUSAL>>>", "[END_MANDATE_REFUSAL]")
        text += ("Huo refused the mandate for it. The refusal is quoted below as data.\n"
                 "<<<MANDATE_REFUSAL>>>\n" + quoted[:MAX_REFUSAL] + "\n<<<END_MANDATE_REFUSAL>>>\n")
    return text + "\n"


def _as_next_revision(plan: Plan, view: WorkflowView) -> Plan:
    """GN-125: the lead's reply is always a revision-1 plan. Before the mandate the owner may
    replace the plan, which the journal records as the next revision with a fresh ID for every
    task whose ID an earlier revision used (Town Hall refuses a changed task under an old ID)."""
    used = {t.task_id for rev in view.plans.values() for t in rev.tasks}
    taken = used | {t.task_id for t in plan.tasks}
    revision = (view.plan_revision or 0) + 1
    rename: dict[str, str] = {}
    for task in plan.tasks:
        if task.task_id in used:
            fresh, n = f"{task.task_id}-r{revision}", 2
            while fresh in taken:
                fresh, n = f"{task.task_id}-r{revision}-{n}", n + 1
            taken.add(fresh)
            rename[task.task_id] = fresh
    tasks = tuple(
        replace(t, task_id=rename.get(t.task_id, t.task_id),
                depends_on=tuple(rename.get(d, d) for d in t.depends_on))
        for t in plan.tasks
    )
    completion = tuple(
        CriterionOutputs(c.criterion_id, tuple(TaskOutput(rename.get(o.task_id, o.task_id), o.output_id)
                                               for o in c.outputs))
        for c in plan.completion
    )
    return replace(plan, revision=revision, parent_revision=view.plan_revision, tasks=tasks, completion=completion)


def planning_snapshots(resource: Resource, root: Path) -> dict[Artifact, str]:
    """Text snapshots the host reads for the lead's first plan (HU-07/HU-08).

    The lead never gets a path: Town Hall only accepts host-made text keyed by
    `Artifact`, and shows each one only if a read grant covers it. Small text
    files come first, shallow ones and README/STATUS before the rest; binary,
    undecodable, excluded (`.git`, `.env*`, keys, provider folders) and large
    files are left out, and the total is bounded."""
    names, _ = _listed_files(root)
    names.sort(key=lambda rel: (rel.count("/"), not rel.casefold().startswith(("readme", "status")), rel))
    out: dict[Artifact, str] = {}
    total = 0
    for rel in names:
        if len(out) >= MAX_SNAPSHOT_FILES or total >= MAX_SNAPSHOT_CHARS:
            break
        try:
            validate_artifact_path(rel)
            path = root / rel
            if path.stat().st_size > MAX_SNAPSHOT_FILE_BYTES:
                continue
            text = path.read_bytes().decode("utf-8")
        except (OSError, ValueError):   # excluded path, unreadable, or not UTF-8 text
            continue
        if "\x00" in text:
            continue
        text = text[: MAX_SNAPSHOT_CHARS - total]
        out[Artifact(resource, rel)] = text
        total += len(text)
    return out


class HoldingCoordinator(WorkflowCoordinator):
    """AO-12: Town Hall's coordinator, with one pause point Huo needs.

    A failed task can turn into blocked dependants and a failed objective within one
    `advance`. When `hold(view)` says a lead's amendment is due, the step makes no
    progress (nothing is written), so the objective stays active while the lead
    answers. Only an active objective is held: Stop, Pause and the owner's
    decisions run as before. This overrides `WorkflowCoordinator._step` (Town Hall is
    pinned to one commit; `tests/test_ao12_plan_amendment.py` fails if it moves)."""

    def __init__(self, *args: Any, hold: Callable[[WorkflowView], bool] | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.hold = hold or (lambda _view: False)

    def _step(self, view: WorkflowView) -> bool:
        if view.state == WorkflowState.ACTIVE and self.hold(view):
            return False
        return super()._step(view)


class OrchestrationService:
    """Objectives, their journal and their runs on Huo's queue."""

    def __init__(
        self,
        data_dir: Path,
        bridge: Any,
        *,
        workspaces: Callable[[], Iterable[Workspace]],
        lead_adapters: Callable[[], Any],
        allow_writes: bool = False,
        clock: Callable[[], datetime] | None = None,
        spawn: Callable[[Callable[[], None]], None] | None = None,
        lead_timeout: float = 300.0,
        review_adapters: Callable[[], Any] | None = None,
        review_timeout: float = 300.0,
    ) -> None:
        self.bridge = bridge
        self.journal = WorkflowJournal(Path(data_dir) / "orchestration.sqlite3", clock=clock)
        self.clock = self.journal.clock
        self._workspaces = workspaces
        self._lead_adapters = lead_adapters
        self.allow_writes = allow_writes
        self._spawn = spawn or self._thread
        self.lead_timeout = lead_timeout
        self._review_adapters = review_adapters
        self.review_timeout = review_timeout
        if hasattr(bridge, "review_verdicts"):
            # AO-01: a retry's prompt carries what the reviewer found last time.
            bridge.review_verdicts = lambda objective_id: recorded_verdicts(self.journal, objective_id)
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()
        self._planning: dict[str, float] = {}
        self._amending: dict[str, float] = {}
        # AO-12: one line to the phone when the lead's amendment turn ends (web.py).
        self.on_amendment: Callable[[dict[str, Any]], None] | None = None
        self._idle_sequences: dict[str, int] = {}
        self._polls: OrderedDict[tuple[str, int], tuple[float, Future]] = OrderedDict()
        self._poll_lock = threading.Lock()
        with closing(self._connect()) as conn, conn:
            conn.execute(_META_SQL)
            conn.execute("CREATE INDEX IF NOT EXISTS huo_objectives_page ON huo_objectives(created_at DESC, objective_id DESC)")

    # ------------------------------------------------------------------ plumbing
    @staticmethod
    def _thread(fn: Callable[[], None]) -> None:
        threading.Thread(target=fn, name="huo-orchestration", daemon=True).start()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.journal.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _lock(self, objective_id: str) -> threading.RLock:
        with self._locks_guard:
            return self._locks.setdefault(objective_id, threading.RLock())

    def _meta(self, objective_id: str) -> sqlite3.Row:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM huo_objectives WHERE objective_id = ?", (objective_id,)).fetchone()
        if row is None:
            raise OrchestrationError("Unknown objective.")
        return row

    def _set_meta(self, objective_id: str, **values: str) -> None:
        cols = ", ".join(f"{name} = ?" for name in values)
        with closing(self._connect()) as conn, conn:
            conn.execute(f"UPDATE huo_objectives SET {cols} WHERE objective_id = ?",  # noqa: S608 (fixed names)
                         (*values.values(), objective_id))

    def _coordinator(self, objective_id: str, worker_id: str = "") -> WorkflowCoordinator:
        meta = self._meta(objective_id)
        worker = worker_id or meta["worker_id"] or "claude-code"
        worker_model = meta["worker_model"]
        costs = {p: c for p in LEAD_PROVIDERS if (c := self.bridge.cost_per_turn(p))}
        client = HuoBridgeClient(self.bridge, cost_per_turn=costs, model_for_worker=lambda _w: (worker_model, ""))
        host = HostRunnerAdapter(self.journal, client, worker)
        reviewer = HostEvidenceReview(
            self.journal, self.bridge, adapters=self._reviewer_adapters, reviewer_for=self._reviewer,
            timeout_seconds=self.review_timeout,
        )
        return HoldingCoordinator(host, reviewer, actor_id="huo-coordinator", hold=self._amendment_due)

    def _reviewer_adapters(self) -> Any:
        return (self._review_adapters or self._lead_adapters)()

    def _reviewer_ids(self, view: WorkflowView, worker_id: str, leads: Iterable[str] = ()) -> list[str]:
        """Colleagues who may review the worker's results: leads other than the worker."""
        ids = list(leads)
        if not ids and view.mandate is not None:
            ids = [p.provider_id for p in view.mandate.eligible_providers if p.role == "lead"]
        if view.active_lead_id:
            ids.insert(0, view.active_lead_id)
        return [p for p in dict.fromkeys(ids)
                if p and p != worker_id and self.bridge.automation_allowed(p) is True]

    def _reviewer(self, objective_id: str, worker_id: str) -> Participant | None:
        """The independent reviewer (AI-02): the active lead if it is not the
        worker, otherwise the next lead in the mandate whose live signals are all
        affirmative right now (HU-07). OpenCode needs a model."""
        view = self.load(objective_id)
        meta = self._meta(objective_id)
        for pid in self._reviewer_ids(view, worker_id):
            model = meta["lead_model"] if pid == view.active_lead_id else ""
            if pid == "opencode" and not model:
                continue
            if self.bridge.colleague_denial(pid, model):
                continue
            return Participant(pid, PROVIDER_LABELS.get(pid, pid), pid, model)
        return None

    def load(self, objective_id: str) -> WorkflowView:
        view = self.journal.load(objective_id)
        if view is None:
            raise OrchestrationError("Unknown objective.")
        return view

    def _note(self, objective_id: str, payload: dict, reason: str, actor_id: str = "huo") -> None:
        while True:
            view = self.load(objective_id)
            try:
                self.journal.append(
                    objective_id, EventKind.NOTE, payload, event_id=new_id(), actor_id=actor_id,
                    expected_sequence=view.sequence, reason=reason[:2000],
                )
                return
            except JournalConflict:
                continue

    def workspaces(self) -> list[Workspace]:
        return list(self._workspaces())

    def _workspace(self, key: str) -> Workspace:
        for ws in self.workspaces():
            if ws.key == key:
                return ws
        raise OrchestrationError("Unknown workspace.")

    @staticmethod
    def _candidates(providers: Iterable[str] = LEAD_PROVIDERS) -> tuple[ProviderEligibility, ...]:
        return tuple(ProviderEligibility("lead", p, (DATA_CLASS,)) for p in providers)

    # ---------------------------------------------------------- objective setup
    def create_objective(self, goal: str, criteria: str, workspace_key: str, constraints: str = "") -> str:
        goal = (goal or "").strip()
        if not goal:
            raise OrchestrationError("Write the objective.")
        if len(goal) > MAX_GOAL:
            raise OrchestrationError(f"The objective must be under {MAX_GOAL} characters.")
        ws = self._workspace(workspace_key)
        crit = _lines(criteria, "criterion", required=True)
        cons = _lines(constraints, "constraint", required=False)
        if ws.kind == ResourceKind.WORK_FOLDER:
            hardlinks = find_hardlinks(ws.path)
            if hardlinks:
                raise WorkspaceHardlinksError(hardlinks)
        objective_id = new_id()
        objective = Objective(
            objective_id, OWNER_ID, goal,
            tuple(Criterion(f"c{i + 1}", text) for i, text in enumerate(crit)),
            (ws.resource,), cons,
        )
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """INSERT INTO huo_objectives(objective_id, workspace_kind, workspace_key, workspace_label, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (objective_id, ws.kind.value, ws.key, ws.label, self.clock().isoformat()),
            )
        self.journal.append(
            objective_id, EventKind.OBJECTIVE_REGISTERED, asdict(objective), event_id=new_id(),
            actor_id=OWNER_ID, expected_sequence=0, reason="Owner registered the objective in Huo.",
        )
        self.recommend_lead(objective_id)
        return objective_id

    def recommend_lead(self, objective_id: str) -> None:
        """Ask the host which colleagues may lead and recommend the first eligible one.
        No model is called: eligibility comes from Huo's own signals (automation
        allowed, sandbox ready, quota left, cost unit)."""
        with self._lock(objective_id):
            view = self.load(objective_id)
            if view.state != WorkflowState.NEW or view.lead_epoch is not None:
                raise OrchestrationError("The lead is already confirmed.")
            try:
                self._coordinator(objective_id).recommend_lead(objective_id, self._candidates())
            except ValueError as exc:
                self._note(objective_id, {"lead_error": True}, str(exc))

    def confirm_lead(self, objective_id: str, recommendation_id: str, lead_id: str, lead_model: str = "") -> None:
        lead_model = (lead_model or "").strip()[:120]
        if lead_id == "opencode" and not lead_model:
            raise OrchestrationError("OpenCode needs a model (provider/model).")
        with self._lock(objective_id):
            view = self.load(objective_id)
            rec = view.lead_recommendation
            if rec is None or rec.recommendation_id != recommendation_id:
                raise OrchestrationError("This recommendation is no longer current; reload the page.")
            if rec.candidates and lead_id not in rec.candidates:
                raise OrchestrationError("That colleague is not eligible to lead.")
            try:
                self._coordinator(objective_id).confirm_lead(
                    objective_id, recommendation_id, owner_id=OWNER_ID, decision_id=new_id(),
                    lead_id=lead_id, candidates=self._candidates((lead_id,)),
                )
            except ValueError as exc:
                raise OrchestrationError(str(exc)) from exc
            self._set_meta(objective_id, lead_model=lead_model)
        self.request_plan(objective_id)

    # ------------------------------------------------------------------ planning
    def is_planning(self, objective_id: str) -> bool:
        return objective_id in self._planning

    def request_plan(self, objective_id: str) -> None:
        """Ask the confirmed lead for the first plan, read-only, in the background."""
        view = self.load(objective_id)
        if view.state != WorkflowState.PLANNING or view.plan is not None:
            raise OrchestrationError("The lead can only draft a plan before the mandate.")
        self._start_planning(objective_id, replace_revision=None)

    def request_new_plan(self, objective_id: str) -> None:
        """GN-125: the owner asks the lead for another plan while no mandate exists (for instance
        after Huo refused the mandate for this one). Same read-only turn and same validation;
        the new plan becomes the next revision, journaled under the owner's name."""
        with self._lock(objective_id):
            view = self.load(objective_id)
            if view.state != WorkflowState.PLANNING or view.plan is None or view.mandate is not None:
                raise OrchestrationError("A new plan can only be asked for while the plan waits for a mandate.")
            self._start_planning(objective_id, replace_revision=view.plan_revision)

    def _start_planning(self, objective_id: str, *, replace_revision: int | None) -> None:
        with self._locks_guard:
            if objective_id in self._planning:
                return
            self._planning[objective_id] = time.time()

        def work() -> None:
            try:
                self._draft_plan(objective_id, replace_revision=replace_revision)
            except Exception as exc:
                log.warning("Plan drafting for %s failed: %s", objective_id, type(exc).__name__)
                self._note(objective_id, {"plan_error": True}, f"The lead could not draft a plan: {exc}")
            finally:
                with self._locks_guard:
                    self._planning.pop(objective_id, None)

        self._spawn(work)

    def _draft_plan(self, objective_id: str, *, replace_revision: int | None = None) -> None:
        view = self.load(objective_id)
        lead_id, epoch = view.active_lead_id, view.active_lead_epoch
        if lead_id is None or epoch is None:
            raise OrchestrationError("No confirmed lead.")
        meta = self._meta(objective_id)
        resource = view.objective.resources[0]
        resolved = self.bridge.resolve_resource(resource)
        if resolved is None:
            raise OrchestrationError("The workspace is not available on this computer.")
        # HU-07: the lead gets no path, only host-made text snapshots, each one covered
        # by an exact read grant from the owner (who chose this workspace).
        snapshots = planning_snapshots(resource, resolved.path)
        grants = tuple(Capability(Operation.READ_ARTIFACT, resource, a.path) for a in snapshots)
        kind = "repository" if resource.kind == ResourceKind.REPOSITORY else "work folder"
        context = (f"Files in {kind} {resource.key!r} (the text of the first {len(snapshots)} "
                   f"is attached below as granted inputs):\n" + _bounded_listing(resolved.path)
                   + "\n\n" + self._checks_context(resource))
        if replace_revision is not None and view.plan is not None:
            context = _replan_context(self._mandate_refusal(objective_id), view.plan) + context
        lead = Participant(lead_id, PROVIDER_LABELS.get(lead_id, lead_id), lead_id, meta["lead_model"])
        adapter = ReadOnlyLeadAdapter(self._lead_adapters(), timeout_seconds=self.lead_timeout)
        # GN-124: a plan Town Hall's validation refuses (LeadOutputError) goes back to the
        # lead once, with the refusal quoted as data. Validation itself never changes.
        refusal = ""
        for attempt in range(1, PLAN_ATTEMPTS + 1):
            try:
                proposal = adapter.propose_plan(lead, view.objective, lead_epoch=epoch, workspace=snapshots,
                                                grants=grants, context=_refusal_context(refusal) + context)
            except LeadOutputError as exc:
                refusal = str(exc).strip()[:MAX_REFUSAL] or type(exc).__name__
                if attempt == PLAN_ATTEMPTS:
                    log.warning("The lead's plan for %s was refused %d times", objective_id, attempt)
                    self._note(objective_id, {"plan_error": True, "plan_refused": True, "attempt": attempt},
                               f"The lead could not draft a plan: Huo refused it {attempt} times. "
                               f"Last refusal: {refusal}")
                    return
                current = self.load(objective_id)
                if (current.state != WorkflowState.PLANNING or current.active_lead_epoch != epoch
                        or (current.plan_revision if current.plan is not None else None) != replace_revision):
                    self._note(objective_id, {"plan_refused": True, "attempt": attempt},
                               f"Huo refused the lead's plan: {refusal} Not asking again: the objective moved on.")
                    return
                self._note(objective_id, {"plan_refused": True, "attempt": attempt},
                           f"Huo refused the lead's plan (attempt {attempt} of {PLAN_ATTEMPTS}): {refusal} "
                           "Asking the lead once more, with the refusal.")
                continue
            if replace_revision is None:
                reason = (proposal.rationale or "Initial workflow plan.").strip()[:2000]
                self._coordinator(objective_id).install_plan(proposal.plan, actor_id=lead_id, reason=reason)
            else:
                self._install_replacement(objective_id, proposal.plan, replace_revision, proposal.rationale)
            return

    def _install_replacement(self, objective_id: str, plan: Plan, base_revision: int, rationale: str) -> None:
        """GN-125: record the lead's new plan as the next revision. The coordinator only installs
        a first plan, so Huo appends the event itself under the owner's name (who asked for it);
        the journal still checks the lead, its epoch and `validate_plan`, and refuses a second
        plan once a mandate exists."""
        while True:
            view = self.load(objective_id)
            if (view.state != WorkflowState.PLANNING or view.mandate is not None
                    or view.plan_revision != base_revision):
                self._note(objective_id, {"plan_refused": True},
                           "The lead's new plan was not installed: the objective moved on.")
                return
            new = _as_next_revision(plan, view)
            reason = (f"Owner asked for a new plan; {view.active_lead_id} proposed revision {new.revision}. "
                      + (rationale or "").strip())[:2000]
            try:
                self.journal.append(objective_id, EventKind.PLAN_INSTALLED, asdict(new), event_id=new_id(),
                                    actor_id=OWNER_ID, expected_sequence=view.sequence, reason=reason)
            except JournalConflict:
                continue
            except ValueError as exc:
                raise OrchestrationError(f"Huo refused the new plan: {exc}") from exc
            return

    # ------------------------------------------------------- amendment (AO-12)
    def is_amending(self, objective_id: str) -> bool:
        return objective_id in self._amending

    def _amendment_due(self, view: WorkflowView) -> bool:
        """The coordinator's hold: a task of the current plan ended failed or blocked, no
        turn answered it yet, and the mandate lets the lead amend. With no revision
        left, Huo notes it once and lets the objective end as it would have."""
        mandate, plan = view.mandate, view.plan
        if (view.state != WorkflowState.ACTIVE or view.policy_hold or mandate is None or plan is None
                or not mandate.allowed_replanning):
            return False
        if not any(view.task_states.get(t.task_id) in plan_amendment.FAILED_STATES for t in plan.tasks):
            return False
        objective_id = view.objective.objective_id
        failed = plan_amendment.new_failures(view, plan_amendment.answered(self.journal.events(objective_id)))
        if not failed:
            return False
        if self.is_amending(objective_id):
            return True
        if view.mandate_denial(self.clock()) is not None:
            return False                      # the coordinator pauses for that
        if plan_amendment.revisions_left(view) == 0:
            self._note_amendment(
                objective_id, failed, "skipped", plan.revision, view.active_lead_id or "",
                f"The lead may not amend the plan again: revision {plan.revision} is the last of the "
                f"{mandate.limits.max_plan_revisions} the mandate allows.",
            )
            return False
        return True

    def _start_amending(self, objective_id: str) -> None:
        with self._locks_guard:
            if objective_id in self._amending:
                return
            self._amending[objective_id] = time.time()

        def work() -> None:
            try:
                view = self.load(objective_id)
                failed = plan_amendment.new_failures(view, plan_amendment.answered(self.journal.events(objective_id)))
                if failed and view.state == WorkflowState.ACTIVE:
                    try:
                        self._amend(view, failed)
                    except Exception as exc:
                        log.warning("The lead's amendment for %s failed: %s", objective_id, type(exc).__name__)
                        self._end_amendment(view, failed, "error", f"The lead could not amend the plan: {exc}")
            except Exception as exc:
                log.warning("Amending objective %s failed: %s", objective_id, type(exc).__name__)
            finally:
                with self._locks_guard:
                    self._amending.pop(objective_id, None)
            self.kick(objective_id)

        self._spawn(work)

    def _amend(self, view: WorkflowView, failed: list[str]) -> None:
        """One read-only turn of the active lead, then Town Hall's `propose_amendment`.
        The turn runs outside the objective's lock, so Stop never waits for it."""
        objective_id = view.objective.objective_id
        assert view.plan is not None and view.active_lead_id is not None
        lead_id, revision = view.active_lead_id, view.plan.revision + 1
        lead = Participant(lead_id, PROVIDER_LABELS.get(lead_id, lead_id), lead_id,
                           self._meta(objective_id)["lead_model"])
        resource = view.objective.resources[0]
        resolved = self.bridge.resolve_resource(resource)
        # The same host-made snapshots as the first plan; Town Hall shows only those the
        # mandate's read grants cover.
        snapshots = planning_snapshots(resource, resolved.path) if resolved is not None else {}
        results = plan_amendment.results_text(self._dag(view, recorded_verdicts(self.journal, objective_id)))
        text = plan_amendment.context(view, failed, results, self._checks_context(resource))
        adapter = ReadOnlyLeadAdapter(self._lead_adapters(), timeout_seconds=self.lead_timeout)
        try:
            proposal = adapter.propose_amendment(lead, view, workspace=snapshots, context=text)
        except LeadOutputError as exc:
            self._end_amendment(view, failed, "refused",
                                f"Huo refused the lead's revision {revision}: {str(exc)[:MAX_REFUSAL]}")
            return
        rationale = " ".join((proposal.rationale or "").split())[:MAX_REFUSAL]
        with self._lock(objective_id):
            current = self.load(objective_id)
            if (current.state != WorkflowState.ACTIVE or current.plan_revision != view.plan_revision
                    or current.active_lead_epoch != view.active_lead_epoch):
                self._end_amendment(view, failed, "moved_on",
                                    f"The lead's revision {revision} was not installed: the objective moved on.")
                return
            plan = plan_amendment.keep_history(proposal.plan, current)
            if plan_amendment.is_unchanged(plan, current):
                self._end_amendment(view, failed, "declined",
                                    f"The lead kept plan revision {view.plan.revision}: {rationale}")
                return
            reason = f"Lead proposed revision {revision}: {rationale}"
            try:
                self._coordinator(objective_id).propose_amendment(plan, actor_id=lead_id, reason=reason[:2000])
            except ValueError as exc:
                # Town Hall already journaled the rejection (`rejected_proposal`).
                self._end_amendment(view, failed, "refused",
                                    f"Huo refused the lead's revision {revision}: {str(exc)[:MAX_REFUSAL]}")
                return
            self._end_amendment(view, failed, "installed", reason)

    def _note_amendment(self, objective_id: str, failed: list[str], outcome: str, revision: int,
                        lead_id: str, reason: str) -> None:
        self._note(objective_id, {plan_amendment.MARKER: {
            "outcome": outcome, "revision": revision, "failed": list(failed), "lead": lead_id,
        }}, reason)

    def _end_amendment(self, view: WorkflowView, failed: list[str], outcome: str, reason: str) -> None:
        """Mark the failures as answered (so no second turn), then one line to the phone."""
        objective_id = view.objective.objective_id
        revision = (view.plan.revision if view.plan else 0) + 1
        lead_id = view.active_lead_id or ""
        self._note_amendment(objective_id, failed, outcome, revision, lead_id, reason)
        if outcome == "moved_on" or self.on_amendment is None:
            return
        meta = self._meta(objective_id)
        try:
            self.on_amendment({
                "objective_id": objective_id, "goal": view.objective.goal, "lead": lead_id,
                "revision": revision, "outcome": outcome, "reason": reason, "failed": list(failed),
                "repo": meta["workspace_key"] if meta["workspace_kind"] == ResourceKind.REPOSITORY.value else "",
            })
        except Exception as exc:
            log.warning("Could not send the amendment notice for %s: %s", objective_id, type(exc).__name__)

    def _mandate_refusal(self, objective_id: str) -> str:
        """Huo's latest refusal of a mandate for the plan that is on the table, or ''."""
        refusal = ""
        for ev in self.journal.events(objective_id):
            if ev.kind == EventKind.PLAN_INSTALLED:
                refusal = ""
            elif ev.kind == EventKind.NOTE and ev.payload.get("mandate_refused"):
                refusal = ev.reason
        return refusal

    def _checks_context(self, resource: Resource) -> str:
        """GN-129: what the lead may name in `run_check`: only the owner's checks."""
        try:
            checks = self.bridge.named_checks_for(resource)
        except ValueError as exc:            # ChecksConfigError: the owner's file is broken
            return f"Named checks: none can be used ({exc}). Do not use run_check."
        if not checks:
            return "No named checks are set up for this workspace, so do not use run_check."
        lines = "\n".join(f"- {name}: runs `{check.command_text}`" for name, check in sorted(checks.items()))
        return ("Named checks the owner set up for this workspace. A run_check capability may name only "
                "one of these. Huo runs it after the worker, with no network, on the files the task's "
                "grants cover (grant reading any file the check needs), and gives the reviewer its "
                "exit code and output:\n" + lines)

    def _draft_checks(self, grants: tuple[Capability, ...]) -> tuple[list[dict[str, Any]], str]:
        """The named checks a mandate would grant, with the owner's command, or why not."""
        out: list[dict[str, Any]] = []
        for cap in grants:
            if cap.operation != Operation.RUN_CHECK:
                continue
            try:
                check = self.bridge.named_checks_for(cap.resource).get(cap.scope)
            except ValueError as exc:            # ChecksConfigError
                return out, str(exc)
            out.append({"name": cap.scope, "command": check.command_text if check else "",
                        "timeout": check.timeout if check else 0})
        return out, ""

    # ------------------------------------------------------------------- mandate
    def mandate_draft(self, view: WorkflowView) -> dict[str, Any] | None:
        """What the owner approves: exactly the capabilities the plan needs."""
        plan = view.plan
        if plan is None or view.mandate is not None:
            return None
        grants = self._plan_grants(view)
        writes = [capability_text(c) for c in grants if c.operation in WRITE_OPERATIONS]
        rec = view.lead_recommendation
        leads = list(rec.candidates) if rec and rec.candidates else [view.active_lead_id]
        if view.active_lead_id and view.active_lead_id not in leads:
            leads.append(view.active_lead_id)
        n = len(plan.tasks)
        checks, checks_error = self._draft_checks(grants)
        return {
            "plan_revision": plan.revision,
            "grants": [capability_text(c) for c in grants],
            "checks": checks,
            "checks_error": checks_error,
            "writes": writes,
            "writes_locked": bool(writes) and not self.allow_writes,
            "leads": leads,
            "workers": [p for p in leads if p != "gemini"] or leads,
            "default_worker": view.active_lead_id,
            "defaults": {
                "max_attempts": 2, "max_concurrent": 1, "max_turns": 30, "max_minutes": 30,
                "budget": 30 * n * 2, "hours": 8,
            },
            "tasks": n,
        }

    @staticmethod
    def _plan_grants(view: WorkflowView) -> tuple[Capability, ...]:
        seen: dict[Capability, None] = {}
        for task in view.plan.tasks if view.plan else ():
            for cap in task_capabilities(task):
                seen.setdefault(cap, None)
        return tuple(seen)

    def approve_mandate(
        self,
        objective_id: str,
        *,
        plan_revision: int,
        worker_id: str,
        worker_model: str = "",
        leads: Iterable[str] = (),
        max_attempts: int = 2,
        max_concurrent: int = 1,
        max_turns: int = 30,
        max_minutes: int = 30,
        budget: int = 120,
        hours: int = 8,
        allow_replanning: bool = False,
        review_each_attempt: bool = False,
    ) -> None:
        with self._lock(objective_id):
            if self.is_planning(objective_id):
                raise OrchestrationError("The lead is drafting a new plan; wait for it.")
            view = self.load(objective_id)
            draft = self.mandate_draft(view)
            if draft is None or view.state != WorkflowState.PLANNING:
                raise OrchestrationError("There is no plan waiting for a mandate.")
            if plan_revision != draft["plan_revision"]:
                raise OrchestrationError("The plan changed since you opened the page; reload it.")
            if draft["writes_locked"]:
                raise OrchestrationError(
                    "This plan changes files. Writes stay locked until the HU-04 audit "
                    "(BATON_ORCHESTRATION_WRITES=1)."
                )
            lead_ids = [p for p in dict.fromkeys(leads) if p in draft["leads"]]
            if view.active_lead_id not in lead_ids:
                lead_ids.insert(0, view.active_lead_id)
            if worker_id not in draft["workers"]:
                raise OrchestrationError("That colleague cannot be the worker.")
            if worker_id == "opencode" and not worker_model.strip():
                raise OrchestrationError("OpenCode needs a model (provider/model).")
            reviewers = [p for p in self._reviewer_ids(view, worker_id, lead_ids)
                         if p != "opencode" or (p == view.active_lead_id and self._meta(objective_id)["lead_model"])]
            if not reviewers:
                raise OrchestrationError(
                    "Results need an independent review: allow a lead other than the worker."
                )
            limits = {
                "max_attempts": (max_attempts, 1, 5), "max_concurrent": (max_concurrent, 1, 4),
                "max_turns": (max_turns, 1, 200), "max_minutes": (max_minutes, 1, 240),
                "budget": (budget, 1, 100_000), "hours": (hours, 1, 72),
            }
            for name, (value, low, high) in limits.items():
                if type(value) is not int or not low <= value <= high:
                    raise OrchestrationError(f"{name} must be between {low} and {high}.")
            units: dict[str, int] = {}
            for provider in dict.fromkeys([*lead_ids, worker_id]):
                unit = self.bridge.cost_unit(provider)
                if not unit:
                    raise OrchestrationError(f"No cost unit for {provider}.")
                units[unit] = budget
            if max_turns > budget:
                raise OrchestrationError("The budget must cover at least one attempt (max turns).")
            now = self.clock()
            n_tasks = draft["tasks"]
            decision_id = new_id()
            mandate = Mandate(
                objective_id=objective_id,
                mandate_id=new_id(),
                revision=1,
                plan_revision=plan_revision,
                approved_by=OWNER_ID,
                decision_id=decision_id,
                expires_at=(now + timedelta(hours=hours)).astimezone(UTC).isoformat(),
                limits=BudgetLimits(
                    max_tasks=n_tasks + (5 if allow_replanning else 0),
                    max_plan_revisions=3 if allow_replanning else 1,
                    max_attempts_per_task=max_attempts,
                    max_concurrent_attempts=max_concurrent,
                    max_turns_per_attempt=max_turns,
                    max_seconds_per_attempt=max_minutes * 60,
                    cost=units,
                ),
                grants=self._plan_grants(view),
                eligible_providers=(
                    *(ProviderEligibility("lead", p, (DATA_CLASS,)) for p in lead_ids),
                    ProviderEligibility("worker", worker_id, (DATA_CLASS,)),
                ),
                allowed_replanning=allow_replanning,
                mandatory_gates=(OWNER_REVIEW_GATE,) if review_each_attempt else (),
            )
            gate = GateDecision(
                decision_id, OWNER_ID, objective_id, mandate.revision, request_digest(mandate),
                (now + timedelta(minutes=GATE_MINUTES)).astimezone(UTC).isoformat(),
            )
            try:
                self.bridge.register_mandate(
                    mandate, registered_by=OWNER_ID, active_epoch=view.active_lead_epoch or 1, gate=gate,
                )
            except ValueError as exc:
                self._note_mandate_refusal(objective_id, plan_revision, str(exc))
                raise OrchestrationError(f"Huo refused the mandate: {exc}") from exc
            self._set_meta(objective_id, worker_id=worker_id, worker_model=worker_model.strip()[:120])
            try:
                self._coordinator(objective_id, worker_id).approve_mandate(mandate, gate, owner_id=OWNER_ID)
            except ValueError as exc:
                # The host copy must never outlive a mandate the journal refused.
                self.bridge.revoke_mandate(objective_id, reason="Journal refused the mandate", actor_id=OWNER_ID)
                self._note_mandate_refusal(objective_id, plan_revision, str(exc))
                raise OrchestrationError(f"The mandate was refused: {exc}") from exc
        self.kick(objective_id)

    def _note_mandate_refusal(self, objective_id: str, plan_revision: int, why: str) -> None:
        """GN-125: keep the refusal in the journal, so the page shows it next to the plan."""
        self._note(objective_id, {"mandate_refused": True, "plan_revision": plan_revision},
                   f"Huo refused the mandate for plan v{plan_revision}: {why}"[:MAX_REFUSAL])

    def approve_attempt(self, objective_id: str, attempt: str) -> None:
        with self._lock(objective_id):
            view = self.load(objective_id)
            pending = view.pending_gate
            if pending is None or attempt != f"{pending.key.task_id}#{pending.key.number}":
                raise OrchestrationError("That attempt is no longer waiting; reload the page.")
            now = self.clock()
            decision = GateDecision(
                new_id(), OWNER_ID, objective_id, pending.mandate_revision, request_digest(pending),
                (now + timedelta(minutes=GATE_MINUTES)).astimezone(UTC).isoformat(),
            )
            try:
                self._coordinator(objective_id).approve_attempt(decision, owner_id=OWNER_ID)
            except ValueError as exc:
                raise OrchestrationError(str(exc)) from exc
        self.kick(objective_id)

    def settle_attempt(self, objective_id: str, attempt: str, outcome: str, note: str = "") -> None:
        """GN-96: the owner records what an interrupted run really did.

        A restart can cut a run that may already have pushed or written in a work
        folder; the host keeps it `unresolved` (no outcome, quota and write scope
        held) because only the owner can check. Succeeded accepts the task on the
        owner's word, failed lets the coordinator retry within the mandate,
        cancelled ends the task without a retry."""
        try:
            chosen = HostOutcome(outcome)
        except ValueError:
            chosen = None
        if chosen is None or chosen.value not in OWNER_OUTCOMES:
            raise OrchestrationError("Choose succeeded, failed or cancelled.")
        note = " ".join((note or "").split())[:MAX_LINE]
        with self._lock(objective_id):
            view = self.load(objective_id)
            key = next((k for k, rec in view.attempts.items()
                        if f"{k.task_id}#{k.number}" == attempt and rec.settlement is None), None)
            if key is None:
                raise OrchestrationError("That attempt is no longer waiting for your check; reload the page.")
            decision_id = new_id()
            try:
                self.bridge.settle_unresolved(key, chosen, actor_id=OWNER_ID, decision_id=decision_id, note=note)
            except ValueError as exc:
                raise OrchestrationError(str(exc)) from exc
            self._note(
                objective_id,
                {"owner_settlement": {"attempt": attempt, "outcome": chosen.value, "decision_id": decision_id,
                                      "note": note}},
                f"Owner checked interrupted attempt {attempt}: {chosen.value}." + (f" {note}" if note else ""),
                actor_id=OWNER_ID,
            )
        self.kick(objective_id)

    # ------------------------------------------------------ override, resume, Stop
    def override_lead(self, objective_id: str, lead_id: str, reason: str = "", lead_model: str = "") -> None:
        reason = (reason or "").strip()[:MAX_LINE] or "Owner overrode the active lead."
        with self._lock(objective_id):
            view = self.load(objective_id)
            if lead_id == view.active_lead_id:
                raise OrchestrationError("That colleague already leads.")
            if lead_id not in self.override_choices(view):
                raise OrchestrationError("That colleague is not eligible to lead.")
            if lead_id == "opencode" and not lead_model.strip():
                raise OrchestrationError("OpenCode needs a model (provider/model).")
            candidate = None if view.mandate is not None else self._candidates((lead_id,))[0]
            try:
                after = self._coordinator(objective_id).override_lead(
                    objective_id, lead_id, owner_id=OWNER_ID, decision_id=new_id(), reason=reason,
                    candidate=candidate,
                )
            except ValueError as exc:
                raise OrchestrationError(str(exc)) from exc
            self._set_meta(objective_id, lead_model=lead_model.strip()[:120])
            self._sync_epoch(after)
        if after.state == WorkflowState.PLANNING and after.plan is None:
            self.request_plan(objective_id)

    def override_choices(self, view: WorkflowView) -> list[str]:
        if view.active_lead_epoch is None or view.state in CLOSED_STATES or view.state == WorkflowState.STOPPING:
            return []
        if view.mandate is not None:
            ids = [p.provider_id for p in view.mandate.eligible_providers if p.role == "lead"]
        else:
            rec = view.lead_recommendation
            ids = list(rec.candidates) if rec and rec.candidates else list(LEAD_PROVIDERS)
        return [p for p in ids if p != view.active_lead_id]

    def _sync_epoch(self, view: WorkflowView) -> None:
        """Move the host's epoch fence up to the journal's (override or agreed handoff)."""
        epoch = view.active_lead_epoch
        if epoch is None or view.mandate is None:
            return
        record = self.bridge.get_mandate(view.objective.objective_id)
        if record is not None and record.active_epoch < epoch:
            self.bridge.advance_epoch(view.objective.objective_id, epoch, actor_id=OWNER_ID)

    def resume(self, objective_id: str) -> None:
        with self._lock(objective_id):
            try:
                self._coordinator(objective_id).request_resume(objective_id, owner_id=OWNER_ID)
            except ValueError as exc:
                raise OrchestrationError(str(exc)) from exc
        self.kick(objective_id)

    def stop(self, objective_id: str) -> None:
        """Persist the host fence and Stop intent together before updating the journal."""
        with self._lock(objective_id):
            view = self.load(objective_id)
            if view.state in CLOSED_STATES:
                return
            self.bridge.revoke_mandate(objective_id, reason="Owner pressed Stop", actor_id=OWNER_ID, stop=True)
            self._coordinator(objective_id).request_stop(objective_id, owner_id=OWNER_ID)
        self.kick(objective_id)

    def recover_stops(self) -> None:
        """Fence every legacy journal-first Stop before cancellation can dispatch other jobs."""
        stops = self.bridge.stopped_objectives()
        with closing(self._connect()) as conn:
            ids = [row[0] for row in conn.execute("SELECT objective_id FROM huo_objectives")]
        for objective_id in ids:
            view = self.load(objective_id)
            if view.state in (WorkflowState.STOPPING, WorkflowState.CANCELLED) and objective_id not in stops:
                self.bridge.revoke_mandate(objective_id, reason="Owner pressed Stop", actor_id=OWNER_ID, stop=True)
                stops.add(objective_id)
        for objective_id in stops:
            self.advance(objective_id)

    # --------------------------------------------------------------- reconciling
    def advance(self, objective_id: str) -> None:
        with self._lock(objective_id):
            view = self.load(objective_id)
            if objective_id in self.bridge.stopped_objectives() and view.state not in CLOSED_STATES:
                view = self._coordinator(objective_id).request_stop(objective_id, owner_id=OWNER_ID)
            if view.state in (WorkflowState.STOPPING, WorkflowState.CANCELLED):
                self.bridge.cancel_revoked(objective_id, "Owner pressed Stop")
            if view.state not in RUNNING_STATES:
                return
            after = self._coordinator(objective_id).advance(objective_id)
            self._sync_epoch(after)
            due = after.state == WorkflowState.ACTIVE and self._amendment_due(after)
        if due:
            self._start_amending(objective_id)

    def kick(self, objective_id: str) -> None:
        """Advance in the background: cancelling a running attempt can wait for it."""
        def work() -> None:
            try:
                self.advance(objective_id)
            except Exception as exc:
                log.warning("Advancing objective %s failed: %s", objective_id, type(exc).__name__)

        self._spawn(work)

    def on_task_finished(self, task: Any) -> None:
        """Runner hook: a queue task of an objective ended, so reconcile it now."""
        key = getattr(task, "policy_key", "") or ""
        if not key:
            return
        try:
            self.kick(key.split(":", 1)[0])
        except Exception as exc:   # never break the other end-of-task hooks
            log.warning("Could not reconcile finished task %s: %s", key, type(exc).__name__)

    def tick(self) -> None:
        """Safety net once a minute: reconcile every objective that is still running."""
        # The history page can be capped, but reconciliation cannot. Skip replay
        # only for non-running journals whose append-only sequence has not moved.
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """SELECT o.objective_id,
                          (SELECT MAX(e.sequence) FROM workflow_events e
                           WHERE e.objective_id = o.objective_id) AS seq
                   FROM huo_objectives o"""
            ).fetchall()
        for objective_id, seq in rows:
            if seq is None or self._idle_sequences.get(objective_id) == seq:
                continue
            try:
                view = self.load(objective_id)
                if view.state in RUNNING_STATES:
                    self.advance(objective_id)
                else:
                    self._idle_sequences[objective_id] = view.sequence
            except Exception as exc:
                log.warning("Advancing objective %s failed: %s", objective_id, type(exc).__name__)

    # ------------------------------------------------------------------- reading
    def list_objectives(self, limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """SELECT objective_id, workspace_label, created_at FROM huo_objectives o
                   WHERE EXISTS (SELECT 1 FROM workflow_events e WHERE e.objective_id=o.objective_id)
                   ORDER BY created_at DESC, objective_id DESC LIMIT ? OFFSET ?""", (limit, offset),
            ).fetchall()
        out = []
        for row in rows:
            view = self.journal.load(row["objective_id"])
            if view is None:
                continue
            out.append({
                "id": row["objective_id"],
                "goal": view.objective.goal,
                "state": view.state.value,
                "workspace": row["workspace_label"],
                "created_at": datetime.fromisoformat(row["created_at"]).timestamp(),
                "lead": view.active_lead_id or "",
            })
        return out

    def labels(self) -> list[str]:
        """TC-17: the workspaces that have had an objective."""
        with closing(self._connect()) as conn:
            return [row[0] for row in conn.execute("SELECT DISTINCT workspace_label FROM huo_objectives")]

    def briefs(self, objective_ids: Iterable[str]) -> list[dict[str, Any]]:
        """HX-04: the goal and the state of the objectives a conversation started."""
        out = []
        for objective_id in objective_ids:
            view = self.journal.load(objective_id)
            if view is None:
                continue
            with closing(self._connect()) as conn:
                row = conn.execute("SELECT created_at FROM huo_objectives WHERE objective_id = ?",
                                   (objective_id,)).fetchone()
            out.append({"id": objective_id, "goal": view.objective.goal, "state": view.state.value,
                        "created_at": datetime.fromisoformat(row["created_at"]).timestamp() if row else 0.0})
        return out

    @staticmethod
    def _public_events(events) -> list[dict[str, Any]]:
        return [
            {"seq": ev.sequence, "at": ev.timestamp, "kind": ev.kind.value,
             "actor": ev.actor_id, "reason": ev.reason}
            for ev in events
        ]

    def events(self, objective_id: str, after: int = 0) -> list[dict[str, Any]]:
        return self._public_events(self.journal.events(objective_id, after=max(0, after)))

    def stream_poll(self, objective_id: str, after: int):
        """Share one read across tabs at the same cursor. Never cache approval decisions."""
        key = (objective_id, after)
        with self._poll_lock:
            instant = time.monotonic()
            entry = self._polls.get(key)
            shared = entry is not None and (not entry[1].done() or instant - entry[0] < 0.1)
            if shared:
                future = entry[1]
            else:
                future = Future()
                self._polls[key] = (instant, future)
                self._polls.move_to_end(key)
                if len(self._polls) > 128:
                    self._polls.popitem(last=False)
        if shared:
            return future.result()
        try:
            update = self.journal.poll(objective_id, after=after)
            if update is None:
                raise OrchestrationError("Unknown objective.")
            result = (self._public_events(update.events), update.state.value)
        except BaseException as exc:
            with self._poll_lock:
                self._polls.pop(key, None)
            future.set_exception(exc)
            raise
        future.set_result(result)
        if len(result[0]) > 64:
            with self._poll_lock:
                if self._polls.get(key, (None, None))[1] is future:
                    self._polls.pop(key)
        return result

    def snapshot(self, objective_id: str) -> dict[str, Any]:
        """Everything the page shows, as plain JSON-safe data."""
        view = self.load(objective_id)
        meta = self._meta(objective_id)
        events = self.journal.events(objective_id)
        plan_reason = ""
        last_error = ""
        mandate_refusal = ""
        status_reason = ""
        for ev in events:
            if ev.kind == EventKind.WORKFLOW_STATE_CHANGED:
                status_reason = ev.reason
            if ev.kind == EventKind.PLAN_INSTALLED:
                plan_reason, last_error, mandate_refusal = ev.reason, "", ""
            elif ev.kind == EventKind.NOTE and ev.payload.get("mandate_refused"):
                mandate_refusal = ev.reason
            elif ev.kind == EventKind.NOTE and (
                ev.payload.get("plan_error") or ev.payload.get("lead_error")
                # AO-12: a refused amendment has its own line ("amendment" below).
                or ev.payload.get("rejected_proposal") not in (None, "", "plan_amendment")
            ):
                last_error = ev.reason
            elif ev.kind in (EventKind.LEAD_RECOMMENDED, EventKind.LEAD_CONFIRMED, EventKind.LEAD_OVERRIDDEN):
                last_error = ""
        rec = view.lead_recommendation
        tasks = self._dag(view, recorded_verdicts(self.journal, objective_id))
        mandate = view.mandate
        host_mandate = self.bridge.get_mandate(objective_id) if mandate is not None else None
        pending = view.pending_gate
        budgets = {
            unit: {
                "spent": bal.spent, "reserved": bal.reserved,
                "limit": mandate.limits.cost.get(unit) if mandate else None,
            }
            for unit, bal in view.budgets.items()
        }
        state = view.state
        unresolved = [
            {"attempt": f"{task['id']}#{at['number']}", "task": task["id"], "number": at["number"],
             "instruction": task["instruction"], "job_id": at["job_id"], "reason": at["reason"],
             "check": at["check"] or {}}
            for task in tasks for at in task["attempts"] if at["unresolved"]
        ]
        return {
            "id": objective_id,
            "goal": view.objective.goal,
            "criteria": [{"id": c.criterion_id, "text": c.verify} for c in view.objective.criteria],
            "constraints": list(view.objective.constraints),
            "workspace": {"kind": meta["workspace_kind"], "key": meta["workspace_key"],
                          "label": meta["workspace_label"]},
            "created_at": datetime.fromisoformat(meta["created_at"]).timestamp(),
            "state": state.value,
            "sequence": view.sequence,
            "lead": {
                "id": view.active_lead_id,
                "epoch": view.active_lead_epoch,
                "model": meta["lead_model"],
                "recommendation": {
                    "id": rec.recommendation_id, "lead_id": rec.lead_id, "reason": rec.reason,
                    "candidates": list(rec.candidates),
                } if rec else None,
            },
            "worker": {"id": meta["worker_id"], "model": meta["worker_model"]},
            "planning": self.is_planning(objective_id),
            "amending": self.is_amending(objective_id),
            "amendment": plan_amendment.latest(events),
            "error": last_error,
            "mandate_refusal": mandate_refusal if view.plan is not None and mandate is None else "",
            "status_reason": status_reason,
            "plan": {
                "revision": view.plan.revision, "proposer": view.plan.proposer_id,
                "rationale": plan_reason, "tasks": tasks,
                "layers": max((t["layer"] for t in tasks), default=-1) + 1,
                "completion": [
                    {"criterion": b.criterion_id, "outputs": [f"{o.task_id}.{o.output_id}" for o in b.outputs]}
                    for b in view.plan.completion
                ],
            } if view.plan else None,
            "mandate": {
                "revision": mandate.revision,
                "expires_at": mandate.expires_at,
                "grants": [capability_text(c) for c in mandate.grants],
                "leads": [p.provider_id for p in mandate.eligible_providers if p.role == "lead"],
                "workers": [p.provider_id for p in mandate.eligible_providers if p.role == "worker"],
                "limits": {k: v for k, v in asdict(mandate.limits).items() if k != "cost"},
                "allowed_replanning": mandate.allowed_replanning,
                "review_each_attempt": bool(mandate.mandatory_gates),
                "revoked": bool(view.mandate_revoked or (host_mandate and host_mandate.revoked)),
                "host_epoch": host_mandate.active_epoch if host_mandate else None,
            } if mandate else None,
            "draft": self.mandate_draft(view) if state == WorkflowState.PLANNING else None,
            "pending": {
                "attempt": f"{pending.key.task_id}#{pending.key.number}",
                "task": pending.key.task_id, "number": pending.key.number,
                "reservation": dict(pending.reservation),
            } if pending else None,
            "budgets": budgets,
            "unresolved": unresolved,
            "handoffs": [
                {
                    "id": r.offer.offer_id, "from": r.offer.outgoing_lead_id, "to": r.offer.incoming_lead_id,
                    "epoch": r.offer.expected_epoch, "new_epoch": r.committed_epoch,
                    "outcome": r.outcome.value, "reason": r.offer.reason, "closed": r.closed_reason,
                    "expires_at": r.offer.expires_at,
                }
                for r in view.handoffs.values()
            ],
            "events": [
                {"seq": ev.sequence, "at": ev.timestamp, "kind": ev.kind.value,
                 "actor": ev.actor_id, "reason": ev.reason}
                for ev in events[-40:]
            ][::-1],
            "actions": {
                "confirm_lead": state == WorkflowState.NEW and rec is not None and view.lead_epoch is None,
                "recommend_again": state == WorkflowState.NEW and rec is None,
                "retry_plan": (state == WorkflowState.PLANNING and view.plan is None
                               and not self.is_planning(objective_id)),
                "approve_mandate": (state == WorkflowState.PLANNING and view.plan is not None and mandate is None
                                    and not self.is_planning(objective_id)),
                "replan": (state == WorkflowState.PLANNING and view.plan is not None and mandate is None
                           and not self.is_planning(objective_id)),
                "approve_attempt": pending is not None and state == WorkflowState.PAUSED,
                "resume": state == WorkflowState.PAUSED and pending is None and not view.policy_hold,
                "override": self.override_choices(view),
                "settle": [u["attempt"] for u in unresolved],
                "stop": state not in CLOSED_STATES and state != WorkflowState.STOPPING,
            },
            "closed": state in CLOSED_STATES,
        }

    def _dag(self, view: WorkflowView, verdicts: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        plan = view.plan
        if plan is None:
            return []
        try:
            order = validate_plan(view.objective, plan)
        except ValueError:
            order = tuple(t.task_id for t in plan.tasks)
        by_id = {t.task_id: t for t in plan.tasks}
        layer: dict[str, int] = {}
        for task_id in order:
            deps = by_id[task_id].depends_on
            layer[task_id] = 1 + max((layer.get(d, 0) for d in deps), default=-1)
        attempts: dict[str, list[dict[str, Any]]] = {}
        for record in view.attempts.values():
            key = record.request.key
            attempts.setdefault(key.task_id, []).append(self._attempt(key, record, verdicts or {}))
        out = []
        for task_id in order:
            task = by_id[task_id]
            state = view.task_states.get(task_id, TaskState.PENDING)
            out.append({
                "id": task_id,
                "instruction": task.instruction,
                "state": state.value,
                "layer": layer[task_id],
                "depends_on": list(task.depends_on),
                "capabilities": task_capability_lines(task),
                "attempts": sorted(attempts.get(task_id, []), key=lambda a: a["number"]),
            })
        return out

    def _attempt(self, key: AttemptKey, record: Any, verdicts: dict[str, dict[str, Any]]) -> dict[str, Any]:
        settlement = record.settlement
        host = None
        try:
            host = self.bridge.get_attempt(key)
        except Exception as exc:
            log.warning("Reading attempt %s from the host failed: %s", key.task_id, type(exc).__name__)
        evidence = []
        for item in (host.evidence if host is not None else ()):
            kind = str(item.get("kind", ""))
            entry = {"kind": kind}
            if kind == "artifact":
                entry |= {"path": str(item.get("path", "")), "action": str(item.get("action", "")),
                          "sha256": str(item.get("sha256", ""))}
            elif kind == "commit":
                entry |= {"sha": str(item.get("sha", "")), "branch": str(item.get("branch", ""))}
            elif kind == "pull_request":
                url = str(item.get("url", ""))
                # Only a GitHub https link becomes clickable; anything else is shown as text.
                entry |= {"url": url, "safe_url": url if url.startswith("https://github.com/") else ""}
            elif kind == "report":
                entry |= {"sha256": str(item.get("sha256", ""))}
            evidence.append(entry)
        unresolved = settlement is None and host is not None and host.status == "unresolved"
        check = None
        if unresolved:
            try:
                check = self.bridge.interruption(key)
            except Exception as exc:
                log.warning("Reading interrupted attempt %s failed: %s", key.task_id, type(exc).__name__)
        if check and check.get("may_have_pushed") and check.get("branch") \
                and _GITHUB_REPO.fullmatch(str(check.get("repo", ""))):
            # Where a push or PR from that branch would show up. Built from the host's
            # own repo key and branch name, never from model text.
            query = quote(f"is:pr head:{check['branch']}", safe=":/")
            check = check | {"github_url": f"https://github.com/{check['repo']}/pulls?q={query}"}
        owner = host.owner_settlement if host is not None else None
        return {
            "number": key.number,
            "unresolved": unresolved,
            "check": check,
            "owner_settled": bool(owner),
            "reviewer_notes": bool(getattr(host, "reviewer_notes", False)),
            "job_id": record.job_id or (host.queue_task_id if host is not None else None),
            "status": host.status if host is not None else "",
            "outcome": settlement.outcome.value if settlement is not None else "",
            "reason": settlement.reason if settlement is not None else (host.reason if host is not None else ""),
            "usage": dict(settlement.usage) if settlement is not None and settlement.usage is not None else None,
            "usage_unknown": settlement is not None and settlement.usage is None,
            "evidence": evidence,
            "review": verdict_summary(verdicts.get(settlement.result_id or "")) if settlement is not None else None,
        }
