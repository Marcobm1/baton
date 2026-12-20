"""Policy-aware execution bridge on Huo's existing task queue (HU-01).

Reuses Baton's single `TaskStore`, `Runner`, CH-07 thread link (`chat_thread_id`),
Docker sandbox (`baton.sandbox`) and folder-change observer (`baton.folder_changes`)
instead of creating a second runner.

Enforces DS-03 host checks 3 through 6 against the host's own durable mandate copy:
  - Check 3 (Enqueue): active mandate + epoch fence in `host_mandates`, capability
    coverage, single-use owner gates, server-side resource resolution, provider
    eligibility + live readiness/automation/quota/cost-unit signals, write-scope
    isolation, atomic AttemptKey deduplication and persisted no-job refusals.
  - Check 4 (Start): repeats Check 3 against the current fence inside `Runner._run`
    before creating a worktree or starting any agent; revoked/expired mandates or
    stale epochs cancel the queued job cleanly.
  - Check 5 (Running): hardened Docker sandbox command with read-only mount when
    no write/delete grant applies, explicit egress policy (`--network=none` by
    default), allowlisted environment (no `BATON_*`/GitHub tokens), hardlink
    refusal, PID/memory limits, per-attempt timeout and turn cap. Never uses
    unrestricted host routes.
  - Check 6 (Completion): inspects observed changed/deleted paths (since HU-08,
    every file of the attempt's staging folder, hashed) against the
    host's own mandate copy before committing or marking done. Any out-of-scope
    write/delete or incomplete folder listing becomes `policy_violation`.
    Auto-merge is unconditionally disabled for policy-governed tasks.

HU-08 adds containment, evidence and budget rules on top:
  - The worker runs in a per-attempt staging copy holding only the files its
    grants cover (`baton.attempt_workspace`); changes reach the registered
    folder or the task worktree only after Check 6 passes, under the same
    authority fence as the launch (`publication_fence`).
  - The worker's final report is kept by the host with its SHA-256, and a
    repository commit is re-hashed from Git itself, so the reviewer (AI-02, see
    `baton.orchestration_review`) reads evidence the host produced.
  - Quota is reserved in the declared unit (`quota_percent:<agent>`): the
    request must reserve at least the host's own quote (percent per turn x
    turn cap), and the provider must keep the agreed floor after every active
    reservation. Usage stays unknown (None, charged in full by the journal)
    unless the host knows the worker never started (measured zero).

HU-10 closes the provider network and budget limits:
  - Egress: every sandboxed worker reaches only its provider's API hosts plus
    the hosts its `network_fetch` grants name, through a per-attempt internal
    Docker network and allowlist proxy (`baton.egress`). No route, no launch.
  - Turn caps: only providers whose CLI enforces the mandate's turn cap may
    work or answer as colleagues (`TURN_CAP_ENFORCEMENT`); the others are
    refused at Check 3/4 and before a colleague turn. Since GN-101 Baton
    enforces Codex's cap itself (`baton.codex_turns`): it runs `codex exec
    --json`, counts the tool and message items as they arrive and stops the
    container at the cap.
  - One quota admission for workers and colleagues: a colleague turn holds
    its own quote (per-turn quote x `COLLEAGUE_MAX_TURNS`) while it runs, and
    both checks subtract every other worker reservation and colleague hold in
    the same unit before comparing with the floor.

GN-129: a `run_check <name>` means only the command the owner set up for that
workspace in `named-checks.json`; unknown names are refused at the mandate and
at Check 3/4. After Check 6 the runner calls `run_named_checks`, which runs each
one in the staging copy (no network, read-only, time limit) and records its
result as `check` evidence for the reviewer (`docs/named-checks.md`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from townhall.workflow import (
    AttemptKey,
    AttemptRequest,
    Capability,
    Mandate,
    Operation,
    Resource,
    ResourceKind,
    Task as WorkflowTask,
    new_id as new_uuid,
)
from townhall.workflow_policy import (
    GateDecision,
    _scope as validate_policy_scope,
    covers as policy_covers,
    needs_attempt_gate,
    request_digest,
    requires_mandate_gate,
    task_capabilities,
    write_conflict,
)
from townhall.workflow_store import AttemptSettlement, HostOutcome

from . import attempt_workspace, named_checks, retry_notes
from .egress import EgressError, EgressGateway, EgressRoute
from .agents import FOLDER_PREFIX, READ_RULES
from .codex_turns import CodexTurnCounter
from .db import connect as db_connect
from .sandbox import (
    AGENT_SANDBOX_PROFILES,
    CONTAINER_WORKSPACE,
    DEFAULT_AGENTS_SANDBOX_IMAGE,
    DEFAULT_SANDBOX_IMAGE,
    FULL_RULES,
    OPENCODE_POLICY_PROVIDERS,
    find_hardlinks,
    opencode_policy_config,
    safe_container_name,
    sandbox_check_docker_command,
    sandbox_policy_docker_command,
    sandbox_setup,
    stop_container,
)
from .task_store import Task as QueueTask, new_id as new_queue_task_id, prerequisite_start

if TYPE_CHECKING:
    from .runner import Runner

log = logging.getLogger(__name__)

DEFAULT_HOST_ID = "huo-local"
# Running Python or pytest in a granted folder writes __pycache__/*.pyc and
# .pytest_cache, which the write-scope check rightly reports as writes outside the
# grant and pauses the workflow (HU-05 pilot, 2026-12-04). Workers run without them.
PYTHON_QUIET_ENV = {"PYTHONDONTWRITEBYTECODE": "1", "PYTEST_ADDOPTS": "-p no:cacheprovider"}
_WRITE_OPERATIONS = frozenset({Operation.WRITE_ARTIFACT, Operation.DELETE_ARTIFACT})
_ACTIVE_ATTEMPT_STATUSES = ("queued", "running")
_STAGED_OPERATIONS = frozenset({Operation.READ_ARTIFACT, Operation.WRITE_ARTIFACT, Operation.DELETE_ARTIFACT})
QUOTA_UNIT_PREFIX = "quota_percent:"
DEFAULT_QUOTA_FLOOR = 25          # % of the 5 h window that orchestration never spends
DEFAULT_QUOTA_MAX_AGE = 15 * 60   # seconds: the oldest 5 h reading admission accepts (HU-14)
# GN-134: the models a provider may run in orchestration, by prefix. OpenCode runs only
# OpenCode Go models: others bill pay-as-you-go credits that no quota reading covers.
ORCHESTRATION_MODEL_PREFIX = {"opencode": f"{OPENCODE_POLICY_PROVIDERS[0]}/"}
DEFAULT_QUOTA_PER_TURN = 1        # declared worst case: one turn may use 1 % of the window
# HU-10: a colleague answers one prompt (plan or review) with no workspace; three
# agentic turns cover a draft with a retry. Each CLI enforces it (see below).
COLLEAGUE_MAX_TURNS = 3
# How Baton makes each CLI stop at the turn cap. `codex exec` has no such limit,
# so the host counts its `--json` items and stops the container (GN-101). Gemini
# (`agy -p`) has neither, so it is refused for orchestration (HU-10).
TURN_CAP_ENFORCEMENT: dict[str, str] = {
    "claude-code": "claude --max-turns",
    "codex": "host-counted `codex exec --json` items",
    "opencode": "OpenCode agent `steps`",
}
# Providers whose cap the host enforces by reading their output (GN-101).
HOST_COUNTED_TURNS = frozenset({"codex"})
MAX_REPORT_CHARS = 20_000
_TERMINAL_OUTCOMES = frozenset({
    HostOutcome.SUCCEEDED,
    HostOutcome.FAILED,
    HostOutcome.CANCELLED,
    HostOutcome.REFUSED,
    HostOutcome.POLICY_VIOLATION,
})
# GN-96: what the owner may record for an attempt a restart left `unresolved`.
OWNER_SETTLEMENT_OUTCOMES = frozenset({HostOutcome.SUCCEEDED, HostOutcome.FAILED, HostOutcome.CANCELLED})
INTERRUPTED_REASON = "Interrupted external effects require owner verification."
MAX_OWNER_NOTE = 500


class AttemptConflictError(ValueError):
    """Raised when an AttemptKey is re-submitted with a different request or task spec."""


class AttemptNotUnresolvedError(ValueError):
    """Raised when the owner settles an attempt that is not (or no longer) unresolved."""


class PolicyViolationError(RuntimeError):
    """Raised when observed execution effects violate the host's mandate copy."""


@dataclass(frozen=True)
class ResolvedWorkspace:
    """Server-side resolved execution target for a repository or work folder."""

    resource: Resource
    repo_key: str        # "owner/repo" for repositories, "folder:<slug>" for work folders
    base_branch: str     # target base branch for repositories, "" for work folders
    path: Path


@dataclass(frozen=True)
class HostMandateRecord:
    """Durable host copy of an owner-approved mandate and its live epoch/revocation fence."""

    mandate: Mandate
    active_epoch: int
    revoked: bool
    revoked_reason: str
    registered_by: str
    registered_at: str
    updated_at: str


@dataclass(frozen=True)
class SandboxRunSpec:
    """Hardened sandbox launch specification returned by DS-03 Check 5."""

    cmd: list[str]
    stdin_text: str
    env: dict[str, str]
    timeout: int
    container_name: str
    read_only: bool
    egress_mode: str
    max_turns: int
    # GN-101: set when the CLI cannot stop itself; the runner feeds it the run's
    # output while it runs and stops the container when it passes the cap.
    turn_counter: CodexTurnCounter | None = None


@dataclass(frozen=True)
class HostAttemptRecord:
    """Durable state of one policy-governed AttemptKey on the Huo host."""

    key: AttemptKey
    policy_key: str
    request: AttemptRequest
    mandate_id: str
    mandate_revision: int
    queue_task_id: str | None
    status: str
    outcome: HostOutcome | None
    observation_id: str
    result_id: str | None
    reason: str
    usage: dict[str, int] | None
    evidence: tuple[dict[str, Any], ...]
    container_name: str
    # GN-96: {"outcome", "actor", "decision_id", "at", "note"} when the owner settled it.
    owner_settlement: dict[str, Any] | None = None
    # AO-01: the worker's prompt carried the previous reviewer's notes.
    reviewer_notes: bool = False

    @property
    def is_terminal(self) -> bool:
        return self.outcome in _TERMINAL_OUTCOMES

    def to_settlement(self) -> AttemptSettlement | None:
        if self.outcome is None:
            return None
        if self.outcome == HostOutcome.REFUSED:
            return AttemptSettlement(
                key=self.key,
                outcome=HostOutcome.REFUSED,
                observation_id=self.observation_id,
                usage=dict.fromkeys(self.request.reservation, 0),
                job_id=None,
                result_id=None,
                reason=self.reason,
            )
        return AttemptSettlement(
            key=self.key,
            outcome=self.outcome,
            observation_id=self.observation_id,
            usage=dict(self.usage) if self.usage is not None else None,
            job_id=self.queue_task_id,
            result_id=self.result_id,
            reason=self.reason,
        )


def make_policy_key(key: AttemptKey) -> str:
    """Canonical unique text key binding a `tasks.policy_key` row to an AttemptKey."""
    return f"{key.objective_id}:{key.task_id}:{key.number}"


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _spec_digest(request: AttemptRequest, task_spec: WorkflowTask) -> str:
    raw = _canonical_json({"request": asdict(request), "task": asdict(task_spec)})
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalize_rel_path(path: str) -> str:
    norm = path.replace("\\", "/").strip()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def parse_git_porcelain_z(raw: str) -> tuple[list[str], list[str]]:
    """Parse `git status --porcelain -z -uall` into `(changed_paths, deleted_paths)`."""
    changed: list[str] = []
    deleted: list[str] = []
    if not raw:
        return changed, deleted
    tokens = raw.split("\0")
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if not entry or len(entry) < 4:
            continue
        code = entry[:2]
        path = _normalize_rel_path(entry[3:])
        if "R" in code or "C" in code:
            orig = _normalize_rel_path(tokens[i]) if i < len(tokens) else ""
            i += 1
            if "R" in code and orig:
                deleted.append(orig)
            if path:
                changed.append(path)
        elif code in ("D ", " D", "DD"):
            if path:
                deleted.append(path)
        else:
            if path:
                changed.append(path)
    return changed, deleted


def _minimal_docker_host_env() -> dict[str, str]:
    """Allowlisted minimal host environment for launching the `docker` CLI itself."""
    env: dict[str, str] = {}
    for key in ("PATH", "SystemRoot", "COMSPEC", "WINDIR", "TEMP", "TMP", "HOME", "USERPROFILE",
                "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"):
        val = os.environ.get(key)
        if val:
            env[key] = val
    return env


def _build_scoped_prompt(task_spec: WorkflowTask, workspace: ResolvedWorkspace, mandate: Mandate,
                         reviewer_notes: str = "") -> str:
    """Build a bounded, mandate-scoped prompt (never asks for unrelated STATUS edits).

    AO-01: a retry also gets the last reviewer's notes, fenced as untrusted data."""
    caps = "\n".join(
        f"- {cap.operation.value} on {cap.resource.kind.value}:{cap.resource.key} ({cap.scope})"
        for cap in task_capabilities(task_spec)
    )
    criteria = "\n".join(f"- {c.criterion_id} ({c.output_id}): {c.verify}" for c in task_spec.criteria)
    return (
        f"You are executing managed workflow task `{task_spec.task_id}` "
        f"for objective `{task_spec.objective_id}` inside `{CONTAINER_WORKSPACE}`.\n"
        f"Workspace: {workspace.resource.kind.value}:{workspace.resource.key}.\n"
        f"Mandate: {mandate.mandate_id} rev {mandate.revision} "
        f"(max turns: {mandate.limits.max_turns_per_attempt}, "
        f"max seconds: {mandate.limits.max_seconds_per_attempt}).\n\n"
        f"Rules:\n"
        f"- Work strictly within the granted capabilities and scopes below.\n"
        f"- Do NOT modify files outside your granted write scopes.\n"
        f"- Do NOT run git commit, git push, or merge commands.\n"
        f"- Do NOT read or modify secrets, credentials, or `.git` internals.\n\n"
        f"Granted capabilities:\n{caps or '- (none)'}\n\n"
        f"Instruction:\n{task_spec.instruction}\n\n"
        f"Acceptance criteria:\n{criteria}\n\n"
        f"{retry_notes.block(reviewer_notes)}"
        f"When you finish, write a short report of what you did and how each criterion is met,\n"
        f"between a line BATON_SUMMARY_BEGIN and a line BATON_SUMMARY_END. An independent reviewer\n"
        f"checks it against the files the host recorded.\n"
    )


def _build_container_agent_cmd(
    agent: str,
    *,
    prompt: str,
    model: str,
    effort: str,
    max_turns: int,
    read_only: bool,
) -> tuple[list[str], str]:
    """Return `(inner_cmd, stdin_text)` to execute inside the hardened Docker container."""
    if agent == "claude-code":
        perm = ["--permission-mode", "plan"] if read_only else ["--dangerously-skip-permissions"]
        cmd = ["claude", "-p", *perm, "--max-turns", str(max_turns)]
        if model:
            cmd.extend(["--model", model])
        if effort:
            cmd.extend(["--effort", effort])
        return cmd, prompt
    if agent == "codex":
        sandbox_mode = "read-only" if read_only else "workspace-write"
        # The attempt's staging folder never holds Git metadata (HU-08), repository or not.
        # `--json`: one event per line, so the host can count turns (GN-101).
        cmd = ["codex", "exec", "--json", "-s", sandbox_mode, "--color", "never", "-C", CONTAINER_WORKSPACE,
               "--skip-git-repo-check"]
        if model:
            cmd.extend(["-m", model])
        if effort:
            cmd.extend(["-c", f"model_reasoning_effort={json.dumps(effort)}"])
        cmd.append("-")
        return cmd, prompt
    if agent == "gemini":
        cmd = ["agy", "-p", prompt, "--output-format", "stream-json"]
        if not read_only:
            cmd.append("--dangerously-skip-permissions")
        if model:
            cmd.extend(["--model", model])
        if effort:
            cmd.extend(["--effort", effort])
        return cmd, ""
    if agent == "opencode":
        agent_profile = "baton-policy-ro" if read_only else "baton-policy-rw"
        cmd = ["opencode", "run", "--standalone", "--auto", "--agent", agent_profile]
        if model:
            cmd.extend(["-m", model])
        cmd.append(prompt)
        return cmd, ""
    raise ValueError(f"Unsupported policy sandbox agent: {agent!r}")


class PolicyExecutionBridge:
    """DS-03 Checks 3–6 enforcement bridge mounted on Huo's existing Runner and TaskStore."""

    def __init__(
        self,
        runner: Runner,
        *,
        host_id: str = DEFAULT_HOST_ID,
        clock: Callable[[], datetime] | None = None,
        automation_allowed: Callable[[str], bool | None] | None = None,
        sandbox_ready: Callable[[str], bool | None] | None = None,
        quota_available: Callable[[str], bool | None] | None = None,
        cost_unit: Callable[[str], str | None] | None = None,
        resource_class: Callable[[Resource], str | None] | None = None,
        repo_base_branch: Callable[[str], str] | None = None,
        sandbox_image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
        opencode_sandbox_image: str = DEFAULT_SANDBOX_IMAGE,
        sandbox_command_builder: Callable[..., list[str]] | None = None,
        stop_container_fn: Callable[[str], None] | None = None,
        egress_for_provider: Callable[[str, Mandate, WorkflowTask], str] | None = None,
        quota_left: Callable[[str], float | None] | None = None,
        quota_staleness: Callable[[str], tuple[str, int] | None] | None = None,
        quota_window: Callable[[str], str | None] | None = None,
        quota_max_age: int = DEFAULT_QUOTA_MAX_AGE,
        quota_floor: int = DEFAULT_QUOTA_FLOOR,
        quota_per_turn: int = DEFAULT_QUOTA_PER_TURN,
        turn_capped: Callable[[str], bool | None] | None = None,
        egress_gateway: EgressGateway | None = None,
        check_command_builder: Callable[..., list[str]] | None = None,
    ) -> None:
        self.runner = runner
        self.store = runner.store
        self.host_id = host_id
        self.clock = clock or (lambda: datetime.now(UTC))
        self.automation_allowed = automation_allowed or self._default_automation_allowed
        self.sandbox_ready = sandbox_ready or self._default_sandbox_ready
        self.quota_available = quota_available or self._default_quota_available
        self.cost_unit = cost_unit or self._default_cost_unit
        self.resource_class = resource_class or (lambda _res: "public")
        self.repo_base_branch = repo_base_branch or (lambda _repo: "main")
        self.sandbox_image = sandbox_image
        self.opencode_sandbox_image = opencode_sandbox_image
        self.sandbox_command_builder = sandbox_command_builder or sandbox_policy_docker_command
        self.stop_container_fn = stop_container_fn or stop_container
        self.egress_for_provider = egress_for_provider or self._default_egress_mode
        if not 0 <= quota_floor < 100 or quota_per_turn < 1:
            raise ValueError("quota_floor must be 0-99 and quota_per_turn at least 1")
        self.quota_left = quota_left if quota_left is not None else runner.quota_left
        # GN-126: why a reading cannot be used, ("stale" | "reset", age in seconds), or None.
        self.quota_staleness = quota_staleness or (lambda _agent: None)
        # GN-134: the window `quota_left` comes from ("5h", "week", "month"), for reasons.
        self.quota_window = quota_window or (lambda _agent: None)
        self.quota_max_age = quota_max_age
        self.quota_floor = quota_floor
        self.quota_per_turn = quota_per_turn
        self.turn_capped = turn_capped or (lambda agent: agent in TURN_CAP_ENFORCEMENT)
        self.egress_gateway = egress_gateway or EgressGateway()
        # GN-129: wraps an owner's named check in its no-network container.
        self.check_command_builder = check_command_builder or sandbox_check_docker_command
        # HU-10: quota held by colleague turns in flight, {token: (unit, amount)}; guarded by _lock.
        self._colleague_holds: dict[str, tuple[str, int]] = {}
        # Egress routes of launched workers, {container_name: route}; closed when the run ends.
        self._egress_routes: dict[str, EgressRoute] = {}
        # GN-135: missing sandbox steps from the last default probe, {agent: steps}.
        # Own lock: the probe also runs inside `_evaluate_policy`, which holds `_lock`.
        self._sandbox_missing: dict[str, list[dict[str, str]]] = {}
        self._sandbox_lock = threading.Lock()
        self._lock = threading.Lock()
        # AO-01: the recorded review verdicts of an objective, by result ID. Set by
        # the orchestration service, which keeps the journal they live in.
        self.review_verdicts: Callable[[str], dict[str, dict[str, Any]]] | None = None
        self.runner.policy_bridge = self

    def _notes_for(self, conn: sqlite3.Connection, key: AttemptKey) -> str:
        """AO-01: the last reviewer's notes for a retry, or "" (attempt 1, no review)."""
        if key.number <= 1 or self.review_verdicts is None:
            return ""
        try:
            verdicts = self.review_verdicts(key.objective_id)

            def host_attempt(k: AttemptKey) -> HostAttemptRecord | None:
                found = self._find_attempt(conn, k)
                return self._attempt_from_row(found) if found is not None else None

            return retry_notes.previous_notes(
                key, verdicts=verdicts, host_attempt=host_attempt,
                read_check=self.read_check, make_key=AttemptKey,
            )
        except Exception as exc:
            # A retry without notes still runs: it is what every retry did before AO-01.
            log.warning("Could not gather the reviewer's notes for %s: %s", key.task_id, type(exc).__name__)
            return ""

    @staticmethod
    def _prerequisite_commits(conn: sqlite3.Connection, objective_id: str, spec: WorkflowTask,
                              seen: set[str] | None = None) -> list[str]:
        """Commits a repository task must start from: the last successful attempt of
        each prerequisite (a prerequisite accepts at most one attempt, and stops
        attempting once accepted). A prerequisite that committed nothing passes on
        its own prerequisites' commits. Without this every task started from the
        base branch and never saw the work before it (HU-05 pilot, 2026-12-04)."""
        seen = set() if seen is None else seen
        commits: list[str] = []
        for dep in spec.depends_on:
            if dep in seen:
                continue
            seen.add(dep)
            row = conn.execute(
                """SELECT task_spec_json, evidence_json FROM host_attempts
                   WHERE objective_id = ? AND task_id = ? AND outcome = ?
                   ORDER BY number DESC LIMIT 1""",
                (objective_id, dep, HostOutcome.SUCCEEDED.value),
            ).fetchone()
            if row is None:
                continue
            shas = [e["sha"] for e in json.loads(row["evidence_json"] or "[]")
                    if e.get("kind") == "commit" and e.get("sha")]
            if shas:
                commits.append(shas[-1])
            else:
                dep_spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
                commits.extend(PolicyExecutionBridge._prerequisite_commits(conn, objective_id, dep_spec, seen))
        return list(dict.fromkeys(commits))

    # ------------------------------------------------------------ default probes
    @staticmethod
    def _default_automation_allowed(agent: str) -> bool | None:
        # Fail closed for unknown agents; Gemini automation requires explicit opt-in until GN-66 settles.
        # OpenCode was off from the HU-05 pilot (#239) until GN-135: its sandbox had no
        # credentials, so every model ended with "Model unavailable". It now has its own
        # sign-in volume (GN-133), which `_default_sandbox_ready` requires, and runs only
        # OpenCode Go models (GN-134), so it may be lead, colleague and worker.
        if agent in ("claude-code", "codex", "opencode"):
            return True
        if agent == "gemini":
            return False
        return None

    def _default_sandbox_ready(self, agent: str) -> bool | None:
        image = self.opencode_sandbox_image if agent == "opencode" else self.sandbox_image
        if agent != "opencode" and agent not in AGENT_SANDBOX_PROFILES:
            steps = [{"step": "unsupported", "command": ""}]
        else:
            # Orchestration needs every agent signed in, OpenCode included (GN-133).
            steps = sandbox_setup(agent, image, signin=True)
        # GN-135: kept so a refusal (and the page) can say what is missing,
        # "not signed in" rather than a bare "not ready". No new Docker probe.
        with self._sandbox_lock:
            if steps:
                self._sandbox_missing[agent] = steps
            else:
                self._sandbox_missing.pop(agent, None)
        return not steps

    def sandbox_missing(self) -> dict[str, list[dict[str, str]]]:
        """What the last sandbox probe found missing, per agent (`sandbox_setup` steps)."""
        with self._sandbox_lock:
            return {agent: list(steps) for agent, steps in self._sandbox_missing.items()}

    def sandbox_denial_text(self, agent: str) -> str:
        """Why the sandbox is not ready for `agent`, from the last probe's first missing step."""
        with self._sandbox_lock:
            steps = self._sandbox_missing.get(agent) or []
        step = steps[0] if steps else {}
        command = step.get("command") or ""
        kind = step.get("step")
        if kind == "login":
            return (f"{agent} is not signed in inside its Docker sandbox. "
                    f"Sign in on this computer with `{command}`, then try again.")
        if kind == "signin_check":
            return (f"Baton could not ask whether {agent} is signed in inside its Docker sandbox. "
                    f"Try again; if it keeps failing, sign in again with `{command}`.")
        if kind == "image":
            return f"The Docker sandbox image for {agent} is not built: {command}"
        if kind == "start":
            return f"Docker is not running, so the sandbox for {agent} cannot start."
        if kind == "install":
            return f"Docker is not installed, so {agent} has no sandbox."
        return f"The Docker sandbox is not ready for {agent}."

    def _read_quota_left(self, agent: str) -> float | None:
        if self.quota_left is None:
            return None
        try:
            left = self.quota_left(agent)
        except Exception as exc:
            log.warning("Could not read quota for %s: %s", agent, type(exc).__name__)
            return None
        return float(left) if left is not None else None

    def _default_quota_available(self, agent: str) -> bool | None:
        """True only when the quota is known and above the agreed floor."""
        left = self._read_quota_left(agent)
        if left is None:
            return None
        return left > self.quota_floor

    def quota_denial_text(self, agent: str) -> str:
        """Why the quota signal is not affirmative, in words that tell the owner what to do
        (GN-126): an old or reset reading needs a refresh; a low or missing one does not."""
        problem = self.quota_staleness(agent)
        if problem is not None:
            kind, age_s = problem
            if kind == "reset":
                return (f"Quota reading for {agent} is from before its window reset ({age_s // 60} min old): "
                        "refresh it to see the new window.")
            return (f"Quota reading for {agent} is stale: {age_s // 60} min old, limit "
                    f"{self.quota_max_age // 60} min. Refresh it and try again.")
        left = self._read_quota_left(agent)
        if left is None:
            return f"Quota for {agent} is unknown: no reading yet."
        return f"Quota for {agent} is below the floor of {self.quota_floor}% ({left:.0f}% left){self._in_window(agent)}."

    def _in_window(self, agent: str) -> str:
        """' in its week window': the window a quota number comes from, or '' (GN-134)."""
        try:
            kind = self.quota_window(agent)
        except Exception as exc:
            log.warning("Could not name the quota window for %s: %s", agent, type(exc).__name__)
            return ""
        return f" in its {kind} window" if kind else ""

    @staticmethod
    def model_denial(agent: str, model: str) -> str | None:
        """GN-134: refuse a model the provider may not run in orchestration, or None."""
        prefix = ORCHESTRATION_MODEL_PREFIX.get(agent)
        if prefix is None or (model.startswith(prefix) and len(model) > len(prefix)):
            return None
        asked = f"model {model!r}" if model else "no model"
        return (f"{agent} runs only {prefix}* models in orchestration, not {asked}: other models "
                f"bill pay-as-you-go credits that Baton's quota admission cannot see. Pick an {prefix} model.")

    def turn_cap_denial(self, agent: str) -> str | None:
        """HU-10: refuse a provider whose CLI cannot be held to a turn cap."""
        if self.turn_capped(agent) is True:
            return None
        return (f"{agent} has no turn cap Baton can enforce, so it may not run orchestration turns "
                f"(allowed: {', '.join(sorted(TURN_CAP_ENFORCEMENT))}).")

    def colleague_quote(self, agent: str) -> tuple[str, int] | None:
        """The quota one colleague turn holds: (unit, per-turn quote x COLLEAGUE_MAX_TURNS)."""
        unit = self.cost_unit(agent)
        if not unit:
            return None
        return unit, (self.cost_per_turn(agent) or {}).get(unit, 1) * COLLEAGUE_MAX_TURNS

    def _colleague_signals_denial(self, agent: str, model: str | None) -> str | None:
        # The slow probes (Docker) run outside the bridge lock.
        if model is not None:
            denial = self.model_denial(agent, model)
            if denial:
                return denial
        if self.automation_allowed(agent) is not True:
            return f"Automation is off or unknown for {agent}."
        if self.sandbox_ready(agent) is not True:
            return self.sandbox_denial_text(agent)
        denial = self.turn_cap_denial(agent)
        if denial:
            return denial
        if self.quota_available(agent) is not True:
            return self.quota_denial_text(agent)
        return None

    def _colleague_quota_denial(self, conn: sqlite3.Connection, agent: str) -> str | None:
        """Same headroom rule as a worker (HU-10). Caller holds `_lock`."""
        quote = self.colleague_quote(agent)
        if quote is None:
            return f"No cost unit is declared for {agent}."
        unit, amount = quote
        return self._headroom_denial(conn, agent, unit, amount)

    def colleague_denial(self, agent: str, model: str | None = None) -> str | None:
        """Why a colleague turn (plan or review) may not run now, or None. Town Hall
        needs every live signal affirmative before each call (HU-07); since HU-10
        the quota must also cover the turn's quote after everything already held.
        With `model` (GN-134) the model must be one the provider may run; `None`
        asks about the provider only (signals and quota), as the refresh button does."""
        denial = self._colleague_signals_denial(agent, model)
        if denial:
            return denial
        with self._lock, db_connect(self.store.dir) as conn:
            return self._colleague_quota_denial(conn, agent)

    def admit_colleague(self, agent: str, model: str = "") -> tuple[str | None, Callable[[], None]]:
        """Check a colleague turn with `model` and hold its quote until `release()` (HU-10).

        Returns `(denial, release)`. With a denial nothing is held and `release`
        does nothing; otherwise worker admissions and other colleague turns see
        the hold until the turn ends.
        """
        denial = self._colleague_signals_denial(agent, model)
        if denial:
            return denial, lambda: None
        with self._lock, db_connect(self.store.dir) as conn:
            denial = self._colleague_quota_denial(conn, agent)
            if denial:
                return denial, lambda: None
            quote = self.colleague_quote(agent)
            assert quote is not None
            token = uuid.uuid4().hex
            self._colleague_holds[token] = quote

        def release() -> None:
            with self._lock:
                self._colleague_holds.pop(token, None)

        return None, release

    def cost_per_turn(self, agent: str) -> dict[str, int] | None:
        """The host's declared worst-case cost of one turn, in the provider's unit."""
        unit = self.cost_unit(agent)
        if not unit:
            return None
        return {unit: self.quota_per_turn if unit.startswith(QUOTA_UNIT_PREFIX) else 1}

    def _quota_denial(
        self, conn: sqlite3.Connection, request: AttemptRequest, mandate: Mandate, unit: str,
    ) -> str | None:
        """Refuse an attempt whose reservation is below the host's quote, or that would
        take the provider's remaining quota below the floor once every other active
        (or unresolved) reservation in the same unit is counted."""
        per_turn = (self.cost_per_turn(request.worker_id) or {}).get(unit, 1)
        quote = per_turn * mandate.limits.max_turns_per_attempt
        reserved = request.reservation.get(unit, 0)
        if reserved < quote:
            return (
                f"Reservation of {reserved} {unit} is below the host quote of {quote} "
                f"({per_turn} per turn x {mandate.limits.max_turns_per_attempt} turns)."
            )
        return self._headroom_denial(conn, request.worker_id, unit, reserved,
                                     exclude_policy_key=make_policy_key(request.key))

    def _held(self, conn: sqlite3.Connection, unit: str, *, exclude_policy_key: str = "") -> int:
        """Quota already promised in `unit`: queued, running or unresolved worker
        reservations plus colleague turns in flight. Caller holds `_lock`."""
        held = sum(amount for held_unit, amount in self._colleague_holds.values() if held_unit == unit)
        for row in conn.execute(
            "SELECT policy_key, request_json FROM host_attempts WHERE status IN ('queued', 'running', 'unresolved')"
        ).fetchall():
            if row["policy_key"] == exclude_policy_key:
                continue
            held += int(json.loads(row["request_json"]).get("reservation", {}).get(unit, 0))
        return held

    def _headroom_denial(
        self, conn: sqlite3.Connection, agent: str, unit: str, amount: int, *, exclude_policy_key: str = "",
    ) -> str | None:
        """The one quota rule for workers and colleagues (HU-10): `amount` must fit in
        what is left above the floor after everything already promised in `unit`."""
        if not unit.startswith(QUOTA_UNIT_PREFIX) or self.quota_left is None:
            return None
        left = self._read_quota_left(agent)
        if left is None:
            return f"Quota left for {agent!r} is unknown. {self.quota_denial_text(agent)}"
        others = self._held(conn, unit, exclude_policy_key=exclude_policy_key)
        headroom = left - self.quota_floor - others
        if amount > headroom:
            return (
                f"Not enough quota for {agent!r}: {left:.0f}% left{self._in_window(agent)}, floor {self.quota_floor}%, "
                f"{others}% held by active attempts and colleague turns, this one needs {amount}%."
            )
        return None

    @staticmethod
    def _default_cost_unit(agent: str) -> str | None:
        if agent in ("claude-code", "codex", "gemini", "opencode"):
            return f"quota_percent:{agent}"
        return None

    @staticmethod
    def _default_egress_mode(_agent: str, _mandate: Mandate, _task_spec: WorkflowTask) -> str:
        """HU-10: every orchestration provider is a remote CLI that must reach its own
        API, so workers always get the allowlist route (`--network=none` left them
        unable to answer). What the route lets through comes from `_egress_hosts`."""
        return "provider"

    @staticmethod
    def _egress_hosts(task_spec: WorkflowTask) -> tuple[str, ...]:
        """Hosts the task's `network_fetch` capabilities name (Check 3 made sure the
        mandate grants them), added to the provider's own API hosts."""
        return tuple(sorted({
            cap.scope.lower() for cap in task_capabilities(task_spec)
            if cap.operation == Operation.NETWORK_FETCH
        }))

    # ---------------------------------------------------------- mandate registry
    def register_mandate(
        self,
        mandate: Mandate,
        *,
        registered_by: str,
        active_epoch: int = 1,
        gate: GateDecision | None = None,
    ) -> HostMandateRecord:
        """Install an authenticated owner-approved mandate into the host's own registry."""
        if not isinstance(registered_by, str) or not registered_by.strip():
            raise ValueError("registered_by must be a non-empty owner ID")
        if registered_by != mandate.approved_by:
            raise ValueError("registered_by must match mandate.approved_by")
        if active_epoch <= 0:
            raise ValueError("active_epoch must be a positive integer")
        if not mandate.grants:
            raise ValueError("mandate must declare at least one grant")
        for grant in mandate.grants:
            validate_policy_scope(grant)
        unknown = self.named_check_denial(mandate.grants)
        if unknown is not None:
            raise ValueError(unknown)

        now = self.clock()
        if now >= datetime.fromisoformat(mandate.expires_at):
            raise ValueError("cannot register an already expired mandate")

        now_iso = now.isoformat()
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM host_stops WHERE objective_id=?", (mandate.objective_id,)).fetchone():
                raise ValueError("Owner stopped this objective.")
            prev_row = conn.execute(
                """SELECT * FROM host_mandates
                   WHERE objective_id = ? ORDER BY revision DESC LIMIT 1""",
                (mandate.objective_id,),
            ).fetchone()
            previous = self._mandate_from_row(prev_row) if prev_row is not None else None
            if previous is not None:
                if mandate.revision <= previous.mandate.revision:
                    raise ValueError("new mandate revision must exceed the latest host mandate revision")
                if active_epoch < previous.active_epoch:
                    raise ValueError("active_epoch cannot move backwards")

            if requires_mandate_gate(previous.mandate if previous else None, mandate):
                if (gate is None or gate.owner_id != registered_by or gate.objective_id != mandate.objective_id
                        or gate.mandate_revision != mandate.revision):
                    raise ValueError("mandate expansion or CI grant requires an owner GateDecision")
                self._consume_gate(conn, gate, mandate, now)

            conn.execute(
                """INSERT INTO host_mandates(
                       objective_id, mandate_id, revision, mandate_json, active_epoch,
                       revoked, revoked_reason, registered_by, registered_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, 0, '', ?, ?, ?)""",
                (
                    mandate.objective_id,
                    mandate.mandate_id,
                    mandate.revision,
                    _canonical_json(asdict(mandate)),
                    active_epoch,
                    registered_by,
                    now_iso,
                    now_iso,
                ),
            )
            row = conn.execute(
                """SELECT * FROM host_mandates
                   WHERE objective_id = ? AND mandate_id = ? AND revision = ?""",
                (mandate.objective_id, mandate.mandate_id, mandate.revision),
            ).fetchone()
        return self._mandate_from_row(row)

    def get_mandate(self, objective_id: str, revision: int | None = None) -> HostMandateRecord | None:
        with db_connect(self.store.dir) as conn:
            if revision is None:
                row = conn.execute(
                    """SELECT * FROM host_mandates
                       WHERE objective_id = ? ORDER BY revision DESC LIMIT 1""",
                    (objective_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    """SELECT * FROM host_mandates
                       WHERE objective_id = ? AND revision = ? LIMIT 1""",
                    (objective_id, revision),
                ).fetchone()
        return self._mandate_from_row(row) if row is not None else None

    def revoke_mandate(self, objective_id: str, *, reason: str, actor_id: str, stop: bool = False) -> int:
        """Revoke all host mandate copies for `objective_id` and cancel queued jobs."""
        if not reason.strip() or not actor_id.strip():
            raise ValueError("revocation requires non-empty reason and actor_id")
        now_iso = self.clock().isoformat()
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if stop:
                conn.execute("INSERT OR IGNORE INTO host_stops VALUES (?)", (objective_id,))
            cur = conn.execute(
                """UPDATE host_mandates
                   SET revoked = 1, revoked_reason = ?, updated_at = ?
                   WHERE objective_id = ? AND revoked = 0""",
                (f"{reason} (by {actor_id})", now_iso, objective_id),
            )
            updated = cur.rowcount
        if not stop:
            self.cancel_revoked(objective_id, reason)
        return updated

    def cancel_revoked(self, objective_id: str, reason: str) -> None:
        with db_connect(self.store.dir) as conn:
            rows = conn.execute(
                """SELECT queue_task_id FROM host_attempts
                   WHERE objective_id = ? AND status IN ('queued','running') AND queue_task_id IS NOT NULL""",
                (objective_id,),
            ).fetchall()
            queued_ids = [str(r["queue_task_id"]) for r in rows]
        for task_id in queued_ids:
            if self.runner.cancel(task_id):
                task = self.store.get(task_id)
                if task is not None:
                    self.reconcile_task(task, forced_reason=f"Mandate revoked: {reason}")

    def stopped_objectives(self) -> set[str]:
        with db_connect(self.store.dir) as conn:
            return {row[0] for row in conn.execute("SELECT objective_id FROM host_stops")}

    def advance_epoch(self, objective_id: str, new_epoch: int, *, actor_id: str) -> None:
        """Advance the host's epoch fence for `objective_id` after an agreed handoff or override."""
        if not actor_id.strip():
            raise ValueError("actor_id is required")
        now_iso = self.clock().isoformat()
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT active_epoch FROM host_mandates
                   WHERE objective_id = ? ORDER BY revision DESC LIMIT 1""",
                (objective_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"No host mandate registered for objective {objective_id!r}")
            current = int(row["active_epoch"])
            if new_epoch <= current:
                raise ValueError(f"new_epoch ({new_epoch}) must exceed current epoch ({current})")
            conn.execute(
                """UPDATE host_mandates SET active_epoch = ?, updated_at = ?
                   WHERE objective_id = ?""",
                (new_epoch, now_iso, objective_id),
            )

    # --------------------------------------------------- CH-07 thread ownership
    def bind_chat_thread(self, thread_id: str, objective_id: str) -> None:
        """Bind a CH-07 chat thread to a managed objective so ad hoc launches are refused."""
        if not thread_id.strip() or not objective_id.strip():
            raise ValueError("thread_id and objective_id must be non-empty")
        now_iso = self.clock().isoformat()
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT objective_id FROM host_managed_threads WHERE thread_id = ?",
                (thread_id,),
            ).fetchone()
            if existing is not None and str(existing["objective_id"]) != objective_id:
                raise ValueError(f"Thread {thread_id!r} is already bound to objective {existing['objective_id']!r}")
            conn.execute(
                """INSERT OR REPLACE INTO host_managed_threads(thread_id, objective_id, bound_at)
                   VALUES (?, ?, ?)""",
                (thread_id, objective_id, now_iso),
            )

    def unbind_chat_thread(self, thread_id: str) -> None:
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("DELETE FROM host_managed_threads WHERE thread_id = ?", (thread_id,))

    def is_managed_thread(self, thread_id: str) -> str | None:
        with db_connect(self.store.dir) as conn:
            row = conn.execute(
                "SELECT objective_id FROM host_managed_threads WHERE thread_id = ?",
                (thread_id,),
            ).fetchone()
        return str(row["objective_id"]) if row is not None else None

    # ---------------------------------------------------- resource & policy eval
    def resolve_resource(self, resource: Resource) -> ResolvedWorkspace | None:
        """Resolve a typed DS-02 Resource server-side against Huo's registered repos or folders."""
        if resource.kind == ResourceKind.REPOSITORY:
            repo_dir = self.runner.repos.get(resource.key)
            if repo_dir is None or not Path(repo_dir).is_dir():
                return None
            return ResolvedWorkspace(
                resource=resource,
                repo_key=resource.key,
                base_branch=self.repo_base_branch(resource.key),
                path=Path(repo_dir).resolve(),
            )
        if resource.kind == ResourceKind.WORK_FOLDER:
            folders = self.runner.folders()
            key = resource.key if resource.key.startswith(FOLDER_PREFIX) else f"{FOLDER_PREFIX}{resource.key}"
            folder_path = folders.get(key) or folders.get(resource.key)
            if not folder_path or not Path(folder_path).is_dir():
                return None
            return ResolvedWorkspace(
                resource=resource,
                repo_key=key,
                base_branch="",
                path=Path(folder_path).resolve(),
            )
        return None

    def _mandate_fence(
        self, conn: sqlite3.Connection, request: AttemptRequest,
    ) -> tuple[HostMandateRecord | None, str | None]:
        """Cheap host fence: owner Stop, mandate presence, revocation, revision and epoch."""
        if conn.execute("SELECT 1 FROM host_stops WHERE objective_id = ?",
                        (request.key.objective_id,)).fetchone():
            return None, "Owner stopped this objective."
        latest_row = conn.execute(
            """SELECT * FROM host_mandates
               WHERE objective_id = ? ORDER BY revision DESC LIMIT 1""",
            (request.key.objective_id,),
        ).fetchone()
        if latest_row is None:
            return None, "No owner-approved mandate registered on host."
        latest = self._mandate_from_row(latest_row)
        if latest.revoked:
            return latest, f"Host mandate revoked: {latest.revoked_reason or 'revoked'}."
        if latest.mandate.revision != request.mandate_revision:
            return latest, (
                f"Attempt mandate revision {request.mandate_revision} does not match "
                f"active host mandate revision {latest.mandate.revision}."
            )
        if request.lead_epoch != latest.active_epoch:
            return latest, f"Stale lead epoch {request.lead_epoch}; host requires epoch {latest.active_epoch}."
        return latest, None

    def _approval_denial(
        self,
        conn: sqlite3.Connection,
        mandate: Mandate,
        request: AttemptRequest,
        task_spec: WorkflowTask,
        *,
        gate: GateDecision | None,
        checking_start: bool,
    ) -> tuple[str | None, bool]:
        """Mandate expiry and the owner's attempt approval, judged at the current clock.

        At start the approval consumed at enqueue is read back from the attempt row, so a
        queued attempt whose approval expired while it waited stays fenced (HU-06).
        """
        now = self.clock()
        if now >= datetime.fromisoformat(mandate.expires_at):
            return "Host mandate expired.", True
        if not needs_attempt_gate(mandate, task_spec):
            return None, False
        if checking_start:
            row = self._find_attempt(conn, request.key)
            gate = GateDecision(**json.loads(row["approval_json"])) if row and row["approval_json"] else None
        if (gate is None or gate.owner_id != mandate.approved_by
                or gate.objective_id != request.key.objective_id
                or gate.mandate_revision != mandate.revision or not gate.matches(request, now)):
            return "Mandatory owner GateDecision missing, expired or invalid.", checking_start
        if not checking_start and self._gate_already_consumed(conn, gate.decision_id):
            return f"GateDecision {gate.decision_id!r} was already consumed.", False
        return None, False

    def _evaluate_policy(
        self,
        conn: sqlite3.Connection,
        request: AttemptRequest,
        task_spec: WorkflowTask,
        *,
        gate: GateDecision | None,
        checking_start: bool,
    ) -> tuple[HostMandateRecord | None, ResolvedWorkspace | None, str | None, bool]:
        """Run DS-03 Check 3 (enqueue) or Check 4 (start) against the host's own mandate copy.

        Returns `(mandate_record, primary_workspace, denial_reason, cancel_on_denial)`.
        """
        if request.host_id != self.host_id:
            return None, None, f"Attempt targets host {request.host_id!r}, not {self.host_id!r}.", False
        if task_spec.objective_id != request.key.objective_id or task_spec.task_id != request.key.task_id:
            return None, None, "Task specification does not match attempt key.", False

        latest, denial = self._mandate_fence(conn, request)
        if denial is not None:
            return latest, None, denial, True
        assert latest is not None
        mandate = latest.mandate
        # Validate every task capability against the host's own mandate copy.
        caps = task_capabilities(task_spec)
        if not caps:
            return latest, None, "Task declares no capabilities.", False
        try:
            for cap in caps:
                validate_policy_scope(cap)
                if not any(policy_covers(grant, cap) for grant in mandate.grants):
                    return latest, None, (
                        f"Capability {cap.operation.value} on {cap.resource.kind.value}:{cap.resource.key} "
                        f"({cap.scope}) is not granted by the host mandate."
                    ), False
        except ValueError as exc:
            return latest, None, f"Invalid or forbidden capability: {exc}.", False
        unknown = self.named_check_denial(caps)
        if unknown is not None:
            return latest, None, unknown, False

        # Resolve all referenced resources server-side.
        resources = tuple(dict.fromkeys(cap.resource for cap in caps))
        resolved_map: dict[Resource, ResolvedWorkspace] = {}
        for res in resources:
            ws = self.resolve_resource(res)
            if ws is None:
                return latest, None, f"Resource {res.kind.value}:{res.key} could not be resolved on host.", False
            resolved_map[res] = ws

        if len(resolved_map) != 1:
            return latest, None, "One queue attempt must target a single resolved workspace resource.", False
        primary = next(iter(resolved_map.values()))

        # Work folders must be free of hardlinks before sandbox mounting.
        if primary.resource.kind == ResourceKind.WORK_FOLDER:
            hardlinks = find_hardlinks(primary.path)
            if hardlinks:
                return latest, primary, (
                    f"Workspace contains hardlinks and cannot be mounted safely: {', '.join(hardlinks)}."
                ), False

        # Check provider eligibility in the host's own mandate copy.
        eligible = next(
            (p for p in mandate.eligible_providers if p.role == "worker" and p.provider_id == request.worker_id),
            None,
        )
        if eligible is None:
            return latest, primary, f"Provider {request.worker_id!r} is not an eligible worker in host mandate.", False

        for res in resources:
            data_cls = self.resource_class(res)
            if not data_cls or data_cls not in eligible.data_classes:
                return latest, primary, (
                    f"Provider {request.worker_id!r} is not permitted for resource data class {data_cls!r}."
                ), False

        # Live host provider signals — fail closed whenever False or None.
        if self.automation_allowed(request.worker_id) is not True:
            return latest, primary, f"Provider automation is disabled or unavailable for {request.worker_id!r}.", False
        turn_cap_denial = self.turn_cap_denial(request.worker_id)
        if turn_cap_denial is not None:
            return latest, primary, turn_cap_denial, False
        if self.sandbox_ready(request.worker_id) is not True:
            return latest, primary, self.sandbox_denial_text(request.worker_id), False
        if self.quota_available(request.worker_id) is not True:
            return latest, primary, (
                f"Provider quota unavailable or unknown for {request.worker_id!r}: "
                f"{self.quota_denial_text(request.worker_id)}"
            ), False
        unit = self.cost_unit(request.worker_id)
        if not unit or unit not in mandate.limits.cost:
            return latest, primary, f"Provider cost unit {unit!r} has no declared limit in host mandate.", False
        quota_denial = self._quota_denial(conn, request, mandate, unit)
        if quota_denial is not None:
            return latest, primary, quota_denial, False

        # Prevent overlapping write scopes among active attempts of the same objective.
        if not checking_start:
            active_rows = conn.execute(
                """SELECT policy_key, task_spec_json FROM host_attempts
                   WHERE objective_id = ? AND status IN ('queued', 'running', 'unresolved')""",
                (request.key.objective_id,),
            ).fetchall()
            for row in active_rows:
                other_spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
                if write_conflict(other_spec, task_spec):
                    return latest, primary, (
                        f"Overlapping write scope with active attempt {row['policy_key']}."
                    ), False

        # Read the clock after potentially slow host probes, immediately before admission or launch.
        denial, cancel = self._approval_denial(conn, mandate, request, task_spec, gate=gate,
                                               checking_start=checking_start)
        if denial is not None:
            return latest, None, denial, cancel

        return latest, primary, None, False

    # ---------------------------------------------------- DS-03 Check 3: Enqueue
    def submit_attempt(
        self,
        request: AttemptRequest,
        task_spec: WorkflowTask,
        *,
        gate: GateDecision | None = None,
        chat_thread_id: str = "",
        model: str = "",
        effort: str = "",
    ) -> HostAttemptRecord:
        """Admit a policy-checked attempt onto Huo's queue or persist a refusal (DS-03 Check 3)."""
        pkey = make_policy_key(request.key)
        digest = _spec_digest(request, task_spec)
        now_iso = self.clock().isoformat()

        with self.runner.queue_admission() as accepting, self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = self._find_attempt(conn, request.key)
            if existing is not None:
                if existing["request_digest"] != digest:
                    raise AttemptConflictError(
                        f"Attempt {pkey} is already bound to a different request or task specification."
                    )
                return self._attempt_from_row(existing)

            # GN-134: the model is fixed at enqueue; a refused model never reaches the queue.
            denial = self.model_denial(request.worker_id, model)
            mandate_rec, primary, policy_denial, _ = self._evaluate_policy(
                conn, request, task_spec, gate=gate, checking_start=False,
            )
            denial = denial or policy_denial
            if not accepting:
                denial = "Queue rejected submission: update in progress."
            obs_id = f"obs:{new_uuid()}"
            if denial is not None or mandate_rec is None or primary is None:
                mandate_id = mandate_rec.mandate.mandate_id if mandate_rec else ""
                conn.execute(
                    """INSERT INTO host_attempts(
                           objective_id, task_id, number, policy_key, request_json, request_digest,
                           mandate_id, mandate_revision, task_spec_json, queue_task_id, status,
                           outcome, observation_id, result_id, reason, usage_json, evidence_json,
                           container_name, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'refused', ?, ?, NULL, ?, ?, '[]', '', ?, ?)""",
                    (
                        request.key.objective_id,
                        request.key.task_id,
                        request.key.number,
                        pkey,
                        _canonical_json(asdict(request)),
                        digest,
                        mandate_id,
                        request.mandate_revision,
                        _canonical_json(asdict(task_spec)),
                        HostOutcome.REFUSED.value,
                        obs_id,
                        denial or "Refused by host policy.",
                        _canonical_json(dict.fromkeys(request.reservation, 0)),
                        now_iso,
                        now_iso,
                    ),
                )
                row = self._find_attempt(conn, request.key)
                return self._attempt_from_row(row)

            # Consume mandatory attempt gate atomically with admission.
            if needs_attempt_gate(mandate_rec.mandate, task_spec) and gate is not None:
                self._consume_gate(conn, gate, request, self.clock())

            in_folder = primary.resource.kind == ResourceKind.WORK_FOLDER
            q_id = new_queue_task_id(f"{request.key.task_id}-{request.key.number}")
            queue_task = QueueTask(
                id=q_id,
                repo=primary.repo_key,
                title=f"[{request.key.objective_id}] {request.key.task_id} #{request.key.number}",
                details=task_spec.instruction,
                agent=request.worker_id,
                where="local",
                created_at=time.time(),
                branch="" if in_folder else f"baton/{q_id}",
                base=primary.base_branch,
                open_pr=False,
                model=model,
                effort=effort,
                chat_thread_id=chat_thread_id,
                policy_key=pkey,
                start_from="" if in_folder else prerequisite_start(
                    self._prerequisite_commits(conn, request.key.objective_id, task_spec)),
            )
            conn.execute(
                """INSERT INTO host_attempts(
                       objective_id, task_id, number, policy_key, request_json, request_digest,
                       mandate_id, mandate_revision, task_spec_json, queue_task_id, status,
                       outcome, observation_id, result_id, reason, usage_json, evidence_json,
                       container_name, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', NULL, ?, ?, '', NULL, '[]', '', ?, ?)""",
                (
                    request.key.objective_id,
                    request.key.task_id,
                    request.key.number,
                    pkey,
                    _canonical_json(asdict(request)),
                    digest,
                    mandate_rec.mandate.mandate_id,
                    mandate_rec.mandate.revision,
                    _canonical_json(asdict(task_spec)),
                    q_id,
                    obs_id,
                    f"result:{q_id}",
                    now_iso,
                    now_iso,
                ),
            )

            if gate is not None and needs_attempt_gate(mandate_rec.mandate, task_spec):
                conn.execute("UPDATE host_attempts SET approval_json=? WHERE policy_key=?",
                             (_canonical_json(asdict(gate)), pkey))
            self.store.save_in_transaction(conn, queue_task)

        self.runner.dispatch()
        return self.get_attempt(request.key)  # type: ignore[return-value]

    def recover(self) -> None:
        """Repair legacy admissions interrupted before queue insertion and terminal deliveries,
        remove attempt staging folders a stopped run left behind (HU-08) and undo
        publications it cut part-way (HU-09)."""
        self._recover_publications()
        try:
            removed = attempt_workspace.clear_leftovers(self.staging_dir())
        except OSError as exc:
            log.warning("Could not remove leftover attempt folders: %s", type(exc).__name__)
        else:
            if removed:
                log.info("Removed %d leftover attempt folder(s)", removed)
        with db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""UPDATE host_attempts SET status='refused', outcome='refused',
                            reason='Admission interrupted before queue insertion.', result_id=NULL,
                            queue_task_id=NULL, updated_at=?
                            WHERE status='queued' AND outcome IS NULL AND NOT EXISTS
                            (SELECT 1 FROM tasks WHERE tasks.id=host_attempts.queue_task_id)""",
                         (self.clock().isoformat(),))
            pending = conn.execute("""SELECT queue_task_id FROM host_attempts
                                      WHERE outcome IS NULL AND status IN ('queued', 'running')""").fetchall()
        for row in pending:
            task = self.store.get(row["queue_task_id"])
            if task is not None and task.finished:
                self.reconcile_task(task)

    def _start_denial(self, conn, row, task: QueueTask) -> tuple[str | None, bool]:
        request = AttemptRequest.from_dict(json.loads(row["request_json"]))
        spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
        _, ws, denial, cancel = self._evaluate_policy(conn, request, spec, gate=None, checking_start=True)
        if denial:
            return denial, cancel
        assert ws is not None
        branch = f"baton/{task.id}" if ws.resource.kind == ResourceKind.REPOSITORY else ""
        if (task.repo, task.base, task.branch, task.agent) != (ws.repo_key, ws.base_branch, branch, request.worker_id):
            return "Queue target does not match the authorized attempt.", False
        return self.model_denial(task.agent, task.model or ""), False

    @contextmanager
    def launch_fence(self, task: QueueTask):
        """Serialize the last authority check and process creation with revocation."""
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._find_by_policy_key(conn, task.policy_key)
            if row is None or row["queue_task_id"] != task.id or row["status"] != "running":
                raise PolicyViolationError("Missing active attempt binding.")
            # Only the authority checks: the slow host probes (Docker, quota, hardlinks) ran
            # in `before_start` and must not run while the Runner's cancel lock is held.
            request = AttemptRequest.from_dict(json.loads(row["request_json"]))
            spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
            latest, denial = self._mandate_fence(conn, request)
            if denial is None and latest is not None:
                denial, _ = self._approval_denial(conn, latest.mandate, request, spec, gate=None,
                                                  checking_start=True)
            if denial is not None:
                raise PolicyViolationError(denial)
            yield

    def publication_fence(self, task: QueueTask):
        """HU-08: the launch check again, held while checked changes are copied from
        the attempt's staging folder to the work folder or the task worktree."""
        return self.launch_fence(task)

    # ------------------------------------------------------ DS-03 Check 4: Start
    def before_start(self, task: QueueTask) -> tuple[bool, str, str]:
        """Re-verify the host's mandate copy and epoch fence right before execution starts.

        Returns `(allowed, terminal_task_status, reason)`.
        When `allowed` is False, `Runner._run` aborts before creating a worktree or running an agent.
        """
        if not task.policy_key:
            return True, "", ""
        now_iso = self.clock().isoformat()
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._find_by_policy_key(conn, task.policy_key)
            if row is None or row["queue_task_id"] != task.id:
                return False, "failed", f"Unknown policy attempt binding {task.policy_key!r}."
            if row["outcome"] is not None:
                existing = HostOutcome(row["outcome"])
                q_status = "cancelled" if existing == HostOutcome.CANCELLED else "failed"
                return False, q_status, row["reason"] or f"Attempt already terminal ({existing.value})."

            if row["status"] != "queued":
                return False, "failed", f"Attempt cannot start from {row['status']}."
            denial, cancel_job = self._start_denial(conn, row, task)
            if denial is not None:
                request = AttemptRequest.from_dict(json.loads(row["request_json"]))
                outcome = HostOutcome.CANCELLED if cancel_job else HostOutcome.FAILED
                q_status = "cancelled" if cancel_job else "failed"
                # No worker started, so the host knows the usage: zero in every reserved unit.
                conn.execute(
                    """UPDATE host_attempts
                       SET status = ?, outcome = ?, reason = ?, usage_json = ?, updated_at = ?
                       WHERE policy_key = ?""",
                    (outcome.value, outcome.value, denial,
                     _canonical_json(dict.fromkeys(request.reservation, 0)), now_iso, task.policy_key),
                )
                return False, q_status, denial

            conn.execute(
                """UPDATE host_attempts SET status = 'running', updated_at = ?
                   WHERE policy_key = ?""",
                (now_iso, task.policy_key),
            )
            return True, "", ""

    # ---------------------------------------------------- DS-03 Check 5: Sandbox
    def build_sandbox_run(self, task: QueueTask, cwd: Path) -> SandboxRunSpec:
        """Build the hardened Docker sandbox command and caps for a running managed task."""
        with self._lock, db_connect(self.store.dir) as conn:
            row = self._find_by_policy_key(conn, task.policy_key)
            if row is None:
                raise PolicyViolationError(f"Missing policy binding for task {task.id!r}")
            mandate_rec = self._load_mandate_for_row(conn, row)
            if mandate_rec is None or mandate_rec.revoked:
                raise PolicyViolationError("Host mandate is missing or revoked before sandbox launch.")
            task_spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))

            caps = task_capabilities(task_spec)
            has_writes = any(cap.operation in _WRITE_OPERATIONS for cap in caps)
            read_only = not has_writes
            egress_mode = self.egress_for_provider(task.agent, mandate_rec.mandate, task_spec)
            primary_res = caps[0].resource
            ws = self.resolve_resource(primary_res)
            if ws is None:
                raise PolicyViolationError(f"Workspace {primary_res.kind.value}:{primary_res.key} disappeared.")

            # Enforce hardlink safety on the actual execution directory (worktree or folder).
            hardlinks = find_hardlinks(cwd)
            if hardlinks:
                raise PolicyViolationError(
                    f"Refusing sandbox mount with hardlinks in workspace: {', '.join(hardlinks)}"
                )

            notes = self._notes_for(conn, AttemptKey(str(row["objective_id"]), str(row["task_id"]), int(row["number"])))
            if notes:
                conn.execute("UPDATE host_attempts SET reviewer_notes = 1 WHERE policy_key = ?", (task.policy_key,))
            prompt = _build_scoped_prompt(task_spec, ws, mandate_rec.mandate, notes)
            max_turns = mandate_rec.mandate.limits.max_turns_per_attempt
            timeout = min(self.runner.timeout, mandate_rec.mandate.limits.max_seconds_per_attempt)
            inner_cmd, stdin_text = _build_container_agent_cmd(
                task.agent,
                prompt=prompt,
                model=task.model,
                effort=task.effort,
                max_turns=max_turns,
                read_only=read_only,
            )
            container_name = safe_container_name(f"policy-{task.id}")
            opencode_cfg = ""
            if task.agent == "opencode":
                agent_name = "baton-policy-ro" if read_only else "baton-policy-rw"
                # GN-135: only the OpenCode Go provider loads (`enabled_providers`).
                opencode_cfg = json.dumps(opencode_policy_config({
                    agent_name: {
                        "mode": "primary",
                        "description": "Policy-governed Town Hall worker inside Docker sandbox",
                        "permissions": READ_RULES if read_only else FULL_RULES,
                        # HU-10: OpenCode stops the agent loop after this many steps.
                        "steps": max_turns,
                    }
                }))
            image = self.opencode_sandbox_image if task.agent == "opencode" else self.sandbox_image
            extra_hosts = self._egress_hosts(task_spec)
            conn.execute(
                """UPDATE host_attempts SET container_name = ?, updated_at = ?
                   WHERE policy_key = ?""",
                (container_name, self.clock().isoformat(), task.policy_key),
            )
        # Docker is slow: the route is opened outside the bridge lock (HU-10).
        route: EgressRoute | None = None
        try:
            if egress_mode == "provider":
                route = self.egress_gateway.open(task.agent, container_name, image, extra_hosts)
            cmd = self.sandbox_command_builder(
                task.agent,
                cwd,
                inner_cmd,
                container_name=container_name,
                read_only=read_only,
                egress_mode=egress_mode,
                image=image,
                opencode_config_json=opencode_cfg,
                extra_env={"TOWNHALL_MAX_TURNS": str(max_turns), **PYTHON_QUIET_ENV},
                egress_route=route,
            )
        except (EgressError, ValueError) as exc:
            self.egress_gateway.close(route)
            raise PolicyViolationError(f"Sandbox not started: {exc}") from exc
        if route is not None:
            with self._lock:
                self._egress_routes[container_name] = route
        return SandboxRunSpec(
            cmd=cmd,
            stdin_text=stdin_text,
            env=_minimal_docker_host_env(),
            timeout=timeout,
            container_name=container_name,
            read_only=read_only,
            egress_mode=egress_mode,
            max_turns=max_turns,
            turn_counter=CodexTurnCounter(max_turns) if task.agent in HOST_COUNTED_TURNS else None,
        )

    def release_sandbox_run(self, container_name: str) -> None:
        """Close the egress route of a finished (or never started) worker (HU-10)."""
        with self._lock:
            route = self._egress_routes.pop(container_name, None)
        self.egress_gateway.close(route)

    @contextmanager
    def sandbox_session(self, spec: SandboxRunSpec) -> Iterator[dict[str, str]]:
        """Yield the docker client's environment for one run, and close the run's
        egress route when the run ends, however it ends."""
        try:
            yield spec.env
        finally:
            self.release_sandbox_run(spec.container_name)

    # ------------------------------------------------- DS-03 Check 6: Completion
    def verify_completion(
        self,
        task: QueueTask,
        *,
        changed_paths: list[str],
        deleted_paths: list[str],
        complete: bool = True,
        root: Path | None = None,
        usage: dict[str, int] | None = None,
        refused: list[str] | tuple[str, ...] = (),
        report: str = "",
    ) -> tuple[bool, str]:
        """Verify observed workspace changes against the host's mandate copy (DS-03 Check 6).

        Returns `(ok, message)`. Any out-of-scope write/delete or incomplete observation
        persists `HostOutcome.POLICY_VIOLATION` so `Runner` rejects the attempt.
        """
        if not task.policy_key:
            return True, ""
        now_iso = self.clock().isoformat()
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._find_by_policy_key(conn, task.policy_key)
            if row is None:
                return False, f"Policy violation: missing host record for {task.policy_key!r}."
            mandate_rec = self._load_mandate_for_row(conn, row)
            if mandate_rec is None:
                return False, "Policy violation: missing host mandate record at completion."
            task_spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
            caps = task_capabilities(task_spec)
            resource = caps[0].resource
            grants = mandate_rec.mandate.grants

            violations: list[str] = []
            if not complete:
                violations.append("incomplete workspace change listing (cannot verify write scope)")
            for rel in refused:
                violations.append(f"link or Git metadata created: {rel}")

            norm_changed = sorted({_normalize_rel_path(p) for p in changed_paths if _normalize_rel_path(p)})
            norm_deleted = sorted({_normalize_rel_path(p) for p in deleted_paths if _normalize_rel_path(p)})

            for rel in norm_changed:
                if not self._path_allowed(grants, caps, resource, Operation.WRITE_ARTIFACT, rel):
                    violations.append(f"write outside granted scope: {rel}")
            for rel in norm_deleted:
                if not self._path_allowed(grants, caps, resource, Operation.DELETE_ARTIFACT, rel):
                    violations.append(f"delete outside granted scope: {rel}")

            evidence: list[dict[str, Any]] = []
            if root is not None:
                resolved_root = Path(root).resolve()
                for rel in norm_changed:
                    entry: dict[str, Any] = {"kind": "artifact", "path": rel, "action": "write"}
                    try:
                        target = (resolved_root / rel).resolve()
                        target.relative_to(resolved_root)
                        if target.is_file():
                            entry["sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
                            entry["bytes"] = target.stat().st_size
                    except (OSError, ValueError):
                        entry["unreadable"] = True
                    evidence.append(entry)
            for rel in norm_deleted:
                evidence.append({"kind": "artifact", "path": rel, "action": "delete"})
            report_entry = self._store_report(task.policy_key, report)
            if report_entry is not None:
                evidence.append(report_entry)

            if violations:
                reason = "Policy violation: " + "; ".join(violations)
                conn.execute(
                    """UPDATE host_attempts
                       SET status = 'policy_violation', outcome = ?, reason = ?,
                           usage_json = ?, evidence_json = ?, updated_at = ?
                       WHERE policy_key = ?""",
                    (
                        HostOutcome.POLICY_VIOLATION.value,
                        reason,
                        _canonical_json(usage) if usage is not None else None,
                        _canonical_json(evidence),
                        now_iso,
                        task.policy_key,
                    ),
                )
                return False, reason

            conn.execute(
                """UPDATE host_attempts
                   SET usage_json = ?, evidence_json = ?, updated_at = ?
                   WHERE policy_key = ?""",
                (
                    _canonical_json(usage) if usage is not None else None,
                    _canonical_json(evidence),
                    now_iso,
                    task.policy_key,
                ),
            )
            return True, ""

    # ------------------------------------------------ HU-08 staging and evidence
    def granted_input(self, task: QueueTask) -> Callable[[str], bool]:
        """Which workspace files a managed attempt may see: those its own read,
        write or delete capabilities cover (and the host mandate grants)."""
        with db_connect(self.store.dir) as conn:
            row = self._find_by_policy_key(conn, task.policy_key)
            if row is None:
                raise PolicyViolationError(f"Missing policy binding for task {task.id!r}")
            mandate_rec = self._load_mandate_for_row(conn, row)
        if mandate_rec is None:
            raise PolicyViolationError("Host mandate is missing before staging.")
        spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
        caps = [c for c in task_capabilities(spec) if c.operation in _STAGED_OPERATIONS]
        grants = mandate_rec.mandate.grants

        def include(rel: str) -> bool:
            rel = _normalize_rel_path(rel)
            return any(
                self._path_allowed(grants, (cap,), cap.resource, cap.operation, rel) for cap in caps
            )

        return include

    def staging_dir(self) -> Path:
        return Path(self.store.dir) / "attempts"

    def publication_dir(self) -> Path:
        """Journals and backups of publications in progress (HU-09). Kept apart from
        `staging_dir`, whose leftovers a restart deletes."""
        return Path(self.store.dir) / "publications"

    def mark_unresolved(self, task: QueueTask, reason: str) -> None:
        """Hold an attempt whose publication may have left some files changed: no
        settlement (so the coordinator neither accepts nor retries it) and its write
        scope stays blocked, until a restart undoes it or the owner settles it."""
        if not task.policy_key:
            return
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""UPDATE host_attempts SET status='unresolved', reason=?, updated_at=?
                            WHERE policy_key=? AND outcome IS NULL""",
                         (reason[:2000], self.clock().isoformat(), task.policy_key))

    def _recover_publications(self) -> None:
        """Undo publications a stopped run left part-way (HU-09).

        A work folder is the owner's: every path the journal names is put back,
        and only when all of them hold their earlier content again is the attempt
        settled as failed (a retry then starts from the restored folder).
        Otherwise it stays unresolved and the journal stays for the next restart.
        A task worktree is Baton's own and was never committed, so its journal is
        only dropped."""
        try:
            pending = attempt_workspace.pending_publications(self.publication_dir())
        except OSError as exc:
            log.warning("Could not list interrupted publications: %s", type(exc).__name__)
            return
        for pub in pending:
            with db_connect(self.store.dir) as conn:
                row = self._find_by_policy_key(conn, pub.label) if pub.label else None
            spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"])) if row is not None else None
            caps = task_capabilities(spec) if spec is not None else ()
            if caps and caps[0].resource.kind == ResourceKind.REPOSITORY:
                pub.forget()
                continue
            left = pub.rollback()
            now_iso = self.clock().isoformat()
            if left:
                log.warning("An interrupted publication could not be undone (%d file(s))", len(left))
                reason = ("Publication was cut part-way and these files could not be put back: "
                          + "; ".join(left[:10]) + ". Baton keeps their backups until this is resolved.")
                status, outcome = "unresolved", None
            else:
                pub.forget()
                reason = "Publication was cut part-way; every file was put back, so nothing was published."
                status, outcome = HostOutcome.FAILED.value, HostOutcome.FAILED.value
            if row is None:
                continue
            with self._lock, db_connect(self.store.dir) as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("""UPDATE host_attempts SET status=?, outcome=?, reason=?, updated_at=?
                                WHERE policy_key=? AND outcome IS NULL""",
                             (status, outcome, reason[:2000], now_iso, pub.label))

    def _report_path(self, policy_key: str) -> Path:
        name = hashlib.sha256(policy_key.encode("utf-8")).hexdigest()[:32]
        return Path(self.store.dir) / "attempt-reports" / f"{name}.md"

    def _store_report(self, policy_key: str, report: str) -> dict[str, Any] | None:
        text = (report or "").strip()[:MAX_REPORT_CHARS]
        if not text:
            return None
        raw = text.encode("utf-8")
        path = self._report_path(policy_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return {"kind": "report", "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}

    def read_report(self, policy_key: str) -> bytes | None:
        """The worker's final report as the host stored it, or None."""
        try:
            return self._report_path(policy_key).read_bytes()
        except OSError:
            return None

    # ------------------------------------------------------ GN-129 named checks
    def named_checks_path(self) -> Path:
        return Path(self.store.dir) / named_checks.CHECKS_FILE

    def _workspace_key(self, resource: Resource) -> str:
        ws = self.resolve_resource(resource)
        return ws.repo_key if ws is not None else resource.key

    def named_checks_for(self, resource: Resource) -> dict[str, named_checks.NamedCheck]:
        """The checks the owner set up for this workspace. Raises ChecksConfigError."""
        return named_checks.for_workspace(named_checks.load(self.named_checks_path()),
                                          self._workspace_key(resource))

    def named_check_denial(self, caps: tuple[Capability, ...] | list[Capability]) -> str | None:
        """Why a `run_check` among `caps` cannot be honoured, or None (GN-129).
        A name only means something if the owner set it up for that workspace."""
        wanted = [cap for cap in caps if cap.operation == Operation.RUN_CHECK]
        if not wanted:
            return None
        try:
            table = named_checks.load(self.named_checks_path())
        except named_checks.ChecksConfigError as exc:
            return f"Named checks cannot be used: {exc}"
        for cap in wanted:
            if cap.scope not in named_checks.for_workspace(table, self._workspace_key(cap.resource)):
                return (f"Unknown named check {cap.scope!r} for {cap.resource.kind.value}:{cap.resource.key}: "
                        f"the owner has not set it up in {named_checks.CHECKS_FILE}.")
        return None

    def _check_path(self, policy_key: str, name: str) -> Path:
        # Hashed names: a check called "con" or "nul" must not reach Windows as a device.
        folder = hashlib.sha256(policy_key.encode("utf-8")).hexdigest()[:32]
        file = hashlib.sha256(name.encode("utf-8")).hexdigest()[:32]
        return Path(self.store.dir) / "attempt-checks" / folder / f"{file}.txt"

    def read_check(self, policy_key: str, name: str) -> bytes | None:
        """A named check's record as the host stored it, or None."""
        if not named_checks.CHECK_NAME.fullmatch(name or ""):
            return None
        try:
            return self._check_path(policy_key, name).read_bytes()
        except OSError:
            return None

    def run_named_checks(
        self,
        task: QueueTask,
        root: Path,
        *,
        on_start: Callable[[str, Any], None] | None = None,
    ) -> list[dict[str, Any]]:
        """Run the task's `run_check` capabilities in the staging copy `root`, after
        the worker and Check 6, and add each result to the attempt's evidence.

        Each check runs in its own no-network container with the owner's command
        and time limit. `on_start(container_name, process)` lets the runner stop it
        on Cancel. Returns the evidence entries it recorded."""
        if not task.policy_key:
            return []
        with db_connect(self.store.dir) as conn:
            row = self._find_by_policy_key(conn, task.policy_key)
        if row is None:
            return []
        spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
        wanted = list(dict.fromkeys(cap for cap in task_capabilities(spec) if cap.operation == Operation.RUN_CHECK))
        if not wanted:
            return []
        revision = "tree:" + attempt_workspace.tree_digest(root)
        try:
            table: dict[str, dict[str, named_checks.NamedCheck]] | None = named_checks.load(self.named_checks_path())
            problem = ""
        except named_checks.ChecksConfigError as exc:
            table, problem = None, str(exc)
        entries: list[dict[str, Any]] = []
        for idx, cap in enumerate(wanted, start=1):
            name = cap.scope
            check = (named_checks.for_workspace(table, self._workspace_key(cap.resource)).get(name)
                     if table is not None else None)
            if check is None:
                run = named_checks.CheckRun(
                    name, (), "error",
                    note=problem or f"The owner's {named_checks.CHECKS_FILE} no longer sets up this check.")
            else:
                container = safe_container_name(f"check-{idx}-{task.id}")
                try:
                    cmd = self.check_command_builder(root, list(check.command), container_name=container,
                                                     image=self.sandbox_image, extra_env=dict(PYTHON_QUIET_ENV))
                except ValueError as exc:
                    run = named_checks.CheckRun(name, check.command, "error",
                                                note=f"The check container was not started: {exc}")
                else:
                    def started(proc: Any, container: str = container) -> None:
                        if on_start is not None:
                            on_start(container, proc)

                    run = named_checks.execute(
                        check, cmd, cwd=root, env=_minimal_docker_host_env(),
                        stop=lambda container=container: self.stop_container_fn(container), on_start=started,
                    )
            raw = named_checks.record(run)
            path = self._check_path(task.policy_key, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            entries.append({
                "kind": "check", "check_name": name, "locator": f"check:{name}",
                "input_revision": revision, "observed_outcome": run.outcome,
                "digest": hashlib.sha256(raw).hexdigest(), "exit_code": run.exit_code, "bytes": len(raw),
            })
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._find_by_policy_key(conn, task.policy_key)
            if row is None:
                return entries
            evidence = [e for e in json.loads(row["evidence_json"] or "[]") if e.get("kind") != "check"]
            conn.execute(
                "UPDATE host_attempts SET evidence_json = ?, updated_at = ? WHERE policy_key = ?",
                (_canonical_json(evidence + entries), self.clock().isoformat(), task.policy_key),
            )
        return entries

    def attest_commit(self, task: QueueTask, read_blob: Callable[[str], bytes | None],
                      commit_sha: str = "") -> None:
        """Re-hash written artifacts from the commit itself, so the evidence matches
        what Git stored (line-ending filters can change the bytes). Named checks ran
        on the staging copy the commit was just made from, so they now name the
        commit as their input revision (GN-129)."""
        if not task.policy_key:
            return
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._find_by_policy_key(conn, task.policy_key)
            if row is None:
                return
            evidence = json.loads(row["evidence_json"] or "[]")
            for entry in evidence:
                if entry.get("kind") == "check" and commit_sha:
                    entry["input_revision"] = commit_sha
                    continue
                if entry.get("kind") != "artifact" or entry.get("action") != "write":
                    continue
                blob = read_blob(str(entry.get("path", "")))
                entry.pop("unreadable", None)
                if blob is None:
                    entry.pop("sha256", None)
                    entry.pop("bytes", None)
                    entry["unreadable"] = True
                else:
                    entry["sha256"] = hashlib.sha256(blob).hexdigest()
                    entry["bytes"] = len(blob)
            conn.execute(
                "UPDATE host_attempts SET evidence_json = ?, updated_at = ? WHERE policy_key = ?",
                (_canonical_json(evidence), self.clock().isoformat(), task.policy_key),
            )

    @staticmethod
    def _path_allowed(
        mandate_grants: tuple[Capability, ...],
        task_caps: tuple[Capability, ...],
        resource: Resource,
        op: Operation,
        rel_path: str,
    ) -> bool:
        try:
            observed = Capability(op, resource, rel_path)
            validate_policy_scope(observed)
        except ValueError:
            return False
        return (
            any(policy_covers(grant, observed) for grant in mandate_grants)
            and any(policy_covers(cap, observed) for cap in task_caps)
        )

    # ---------------------------------------------- terminal reconciliation / stop
    def reconcile_task(
        self,
        task: QueueTask,
        *,
        commit_sha: str = "",
        forced_reason: str = "",
    ) -> HostAttemptRecord | None:
        """Persist final terminal outcome for a managed queue task (preserving prior policy_violation)."""
        if not task.policy_key:
            return None
        now_iso = self.clock().isoformat()
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._find_by_policy_key(conn, task.policy_key)
            if row is None or row["queue_task_id"] != task.id:
                return None
            # Never overwrite an already-recorded terminal outcome (e.g. policy_violation or refusal).
            if row["outcome"] is not None or row["status"] == "unresolved":
                return self._attempt_from_row(row)

            # A legacy runner may have pushed before it crashed. A failure settlement
            # would let the coordinator retry a publication that already happened.
            interrupted = task.status == "failed" and task.message == "Baton stopped while this task was running."
            if interrupted and row["container_name"]:
                self.stop_container_fn(row["container_name"])
            possible_folder_writes = False
            if interrupted and task.repo.startswith(FOLDER_PREFIX) and row["container_name"]:
                spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
                possible_folder_writes = any(cap.operation in _WRITE_OPERATIONS for cap in task_capabilities(spec))
            if interrupted and (task.open_pr or possible_folder_writes):
                conn.execute("""UPDATE host_attempts SET status='unresolved', reason=?, updated_at=?
                                WHERE policy_key=?""", (INTERRUPTED_REASON, now_iso, task.policy_key))
                return self._attempt_from_row(self._find_by_policy_key(conn, task.policy_key))

            if task.status in ("done", "no-changes"):
                outcome = HostOutcome.SUCCEEDED
            elif task.status == "cancelled":
                outcome = HostOutcome.CANCELLED
            elif task.status == "failed":
                outcome = HostOutcome.FAILED
            else:
                return self._attempt_from_row(row)

            evidence = json.loads(row["evidence_json"] or "[]")
            if commit_sha:
                evidence.append({"kind": "commit", "sha": commit_sha, "branch": task.branch})
            if task.pr_url:
                evidence.append({"kind": "pull_request", "url": task.pr_url})
            reason = forced_reason or task.message or ""
            conn.execute(
                """UPDATE host_attempts
                   SET status = ?, outcome = ?, reason = ?, evidence_json = ?, updated_at = ?
                   WHERE policy_key = ?""",
                (
                    outcome.value,
                    outcome.value,
                    reason,
                    _canonical_json(evidence),
                    now_iso,
                    task.policy_key,
                ),
            )
            updated = self._find_by_policy_key(conn, task.policy_key)
        return self._attempt_from_row(updated)

    def cancel_attempt(
        self,
        key: AttemptKey,
        *,
        request: AttemptRequest | None = None,
        task_spec: WorkflowTask | None = None,
        reason: str = "Cancelled by owner or coordinator.",
        wait: float = 30.0,
    ) -> HostAttemptRecord:
        """Cancel a live/queued attempt or fence an absent key against delayed delivery (DS-02)."""
        pkey = make_policy_key(key)
        now_iso = self.clock().isoformat()
        queue_task_id: str | None = None
        container_name = ""

        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._find_attempt(conn, key)
            if row is None:
                if request is None or task_spec is None:
                    raise ValueError("Cancelling an unseen AttemptKey requires request and task_spec to fence it.")
                digest = _spec_digest(request, task_spec)
                conn.execute(
                    """INSERT INTO host_attempts(
                           objective_id, task_id, number, policy_key, request_json, request_digest,
                           mandate_id, mandate_revision, task_spec_json, queue_task_id, status,
                           outcome, observation_id, result_id, reason, usage_json, evidence_json,
                           container_name, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, '', ?, ?, NULL, 'refused', ?, ?, NULL, ?, ?, '[]', '', ?, ?)""",
                    (
                        key.objective_id,
                        key.task_id,
                        key.number,
                        pkey,
                        _canonical_json(asdict(request)),
                        digest,
                        request.mandate_revision,
                        _canonical_json(asdict(task_spec)),
                        HostOutcome.REFUSED.value,
                        f"obs:{new_uuid()}",
                        reason,
                        _canonical_json(dict.fromkeys(request.reservation, 0)),
                        now_iso,
                        now_iso,
                    ),
                )
                return self._attempt_from_row(self._find_attempt(conn, key))

            if request is not None and task_spec is not None:
                if row["request_digest"] != _spec_digest(request, task_spec):
                    raise AttemptConflictError(f"Attempt {pkey} is bound to a different request.")
            if row["outcome"] is not None:
                return self._attempt_from_row(row)
            queue_task_id = row["queue_task_id"]
            container_name = row["container_name"] or ""

        if container_name:
            self.stop_container_fn(container_name)
        if queue_task_id:
            self.runner.cancel(queue_task_id, wait=wait)
            q_task = self.store.get(queue_task_id)
            if q_task is not None and q_task.finished:
                self.reconcile_task(q_task, forced_reason=reason)
        rec = self.get_attempt(key)
        assert rec is not None
        return rec

    # ------------------------------------------- GN-96: the owner settles it
    def interruption(self, key: AttemptKey) -> dict[str, Any] | None:
        """What the owner should check for an `unresolved` attempt, or None.

        Plain facts from the host's own records (never model text): where the
        run could have left effects and through which grants."""
        with db_connect(self.store.dir) as conn:
            row = self._find_attempt(conn, key)
        if row is None or row["status"] != "unresolved" or row["outcome"] is not None:
            return None
        spec = WorkflowTask.from_dict(json.loads(row["task_spec_json"]))
        task = self.store.get(row["queue_task_id"]) if row["queue_task_id"] else None
        repo = task.repo if task is not None else ""
        return {
            "kind": "work_folder" if repo.startswith(FOLDER_PREFIX) else "repository",
            "repo": repo,
            "branch": task.branch if task is not None else "",
            "may_have_pushed": bool(task is not None and task.open_pr),
            # task_capabilities also adds the grants the declared outputs imply: dedupe.
            "write_scopes": list(dict.fromkeys(f"{cap.operation.value} {cap.scope}" for cap in task_capabilities(spec)
                                               if cap.operation in _WRITE_OPERATIONS)),
            "since": str(row["updated_at"]),
        }

    def settle_unresolved(
        self,
        key: AttemptKey,
        outcome: HostOutcome,
        *,
        actor_id: str,
        decision_id: str,
        note: str = "",
    ) -> HostAttemptRecord:
        """Record the owner's outcome for an attempt a restart left `unresolved`.

        Only the owner can know whether an interrupted push or folder write took
        effect, so Huo never settles these on its own. The worker did start, so
        usage stays unknown (the journal charges the whole reservation). Once
        settled, the attempt no longer holds its quota reservation or write scope,
        and the coordinator reads the outcome like any other settlement."""
        outcome = HostOutcome(outcome)
        if outcome not in OWNER_SETTLEMENT_OUTCOMES:
            raise ValueError(f"The owner can record succeeded, failed or cancelled, not {outcome.value!r}.")
        if not actor_id or not decision_id:
            raise ValueError("An owner settlement needs the owner and a decision ID.")
        note = " ".join((note or "").split())[:MAX_OWNER_NOTE]
        now_iso = self.clock().isoformat()
        record = {"outcome": outcome.value, "actor": actor_id, "decision_id": decision_id,
                  "at": now_iso, "note": note}
        reason = f"Settled by the owner after an interrupted run: {outcome.value}."
        if note:
            reason += f" {note}"
        with self._lock, db_connect(self.store.dir) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._find_attempt(conn, key)
            if row is None or row["status"] != "unresolved" or row["outcome"] is not None:
                raise AttemptNotUnresolvedError("That attempt is not waiting for your check any more.")
            conn.execute(
                """UPDATE host_attempts
                   SET status = ?, outcome = ?, reason = ?, usage_json = NULL,
                       owner_settlement_json = ?, updated_at = ?
                   WHERE policy_key = ? AND status = 'unresolved' AND outcome IS NULL""",
                (outcome.value, outcome.value, reason, _canonical_json(record), now_iso, row["policy_key"]),
            )
            updated = self._find_attempt(conn, key)
        log.info("Owner settled unresolved attempt %s as %s", row["policy_key"], outcome.value)
        return self._attempt_from_row(updated)

    def get_attempt(self, key: AttemptKey) -> HostAttemptRecord | None:
        with db_connect(self.store.dir) as conn:
            row = self._find_attempt(conn, key)
        if row is None:
            return None
        rec = self._attempt_from_row(row)
        # Reconcile crash/restart recovery (e.g. Runner.recover() marked task failed).
        if not rec.is_terminal and rec.queue_task_id:
            q_task = self.store.get(rec.queue_task_id)
            if q_task is not None and q_task.finished:
                reconciled = self.reconcile_task(q_task)
                if reconciled is not None:
                    return reconciled
        return rec

    def lookup(self, key: AttemptKey) -> str | AttemptSettlement | None:
        """DS-02 host lookup: return `None`, active `queue_task_id`, or terminal `AttemptSettlement`."""
        rec = self.get_attempt(key)
        if rec is None:
            return None
        settlement = rec.to_settlement()
        if settlement is not None:
            return settlement
        return rec.queue_task_id

    # ------------------------------------------------------------ internal SQL
    @staticmethod
    def _gate_already_consumed(conn: sqlite3.Connection, decision_id: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM host_consumed_gates WHERE decision_id = ?", (decision_id,)
        ).fetchone()
        return row is not None

    def _consume_gate(
        self,
        conn: sqlite3.Connection,
        gate: GateDecision,
        record: Mandate | AttemptRequest,
        now: datetime,
    ) -> None:
        if not gate.matches(record, now):
            raise ValueError("GateDecision is expired or does not match the request digest.")
        if self._gate_already_consumed(conn, gate.decision_id):
            raise ValueError(f"GateDecision {gate.decision_id!r} was already consumed.")
        conn.execute(
            """INSERT INTO host_consumed_gates(
                   decision_id, objective_id, mandate_revision, request_digest, consumed_at
               ) VALUES (?, ?, ?, ?, ?)""",
            (gate.decision_id, gate.objective_id, gate.mandate_revision, request_digest(record), now.isoformat()),
        )

    @staticmethod
    def _find_attempt(conn: sqlite3.Connection, key: AttemptKey) -> sqlite3.Row | None:
        return conn.execute(
            """SELECT * FROM host_attempts
               WHERE objective_id = ? AND task_id = ? AND number = ?""",
            (key.objective_id, key.task_id, key.number),
        ).fetchone()

    @staticmethod
    def _find_by_policy_key(conn: sqlite3.Connection, policy_key: str) -> sqlite3.Row | None:
        return conn.execute(
            "SELECT * FROM host_attempts WHERE policy_key = ?", (policy_key,)
        ).fetchone()

    @classmethod
    def _load_mandate_for_row(cls, conn: sqlite3.Connection, attempt_row: sqlite3.Row) -> HostMandateRecord | None:
        row = conn.execute(
            """SELECT * FROM host_mandates
               WHERE objective_id = ? AND mandate_id = ? AND revision = ?""",
            (attempt_row["objective_id"], attempt_row["mandate_id"], attempt_row["mandate_revision"]),
        ).fetchone()
        return cls._mandate_from_row(row) if row is not None else None

    @staticmethod
    def _mandate_from_row(row: sqlite3.Row) -> HostMandateRecord:
        return HostMandateRecord(
            mandate=Mandate.from_dict(json.loads(row["mandate_json"])),
            active_epoch=int(row["active_epoch"]),
            revoked=bool(row["revoked"]),
            revoked_reason=str(row["revoked_reason"] or ""),
            registered_by=str(row["registered_by"]),
            registered_at=str(row["registered_at"]),
            updated_at=str(row["updated_at"]),
        )

    @staticmethod
    def _attempt_from_row(row: sqlite3.Row) -> HostAttemptRecord:
        key = AttemptKey(str(row["objective_id"]), str(row["task_id"]), int(row["number"]))
        request = AttemptRequest.from_dict(json.loads(row["request_json"]))
        outcome = HostOutcome(row["outcome"]) if row["outcome"] else None
        usage = json.loads(row["usage_json"]) if row["usage_json"] is not None else None
        evidence = tuple(json.loads(row["evidence_json"] or "[]"))
        return HostAttemptRecord(
            key=key,
            policy_key=str(row["policy_key"]),
            request=request,
            mandate_id=str(row["mandate_id"]),
            mandate_revision=int(row["mandate_revision"]),
            queue_task_id=str(row["queue_task_id"]) if row["queue_task_id"] else None,
            status=str(row["status"]),
            outcome=outcome,
            observation_id=str(row["observation_id"]),
            result_id=str(row["result_id"]) if row["result_id"] else None,
            reason=str(row["reason"] or ""),
            usage=usage,
            evidence=evidence,
            container_name=str(row["container_name"] or ""),
            owner_settlement=json.loads(row["owner_settlement_json"]) if row["owner_settlement_json"] else None,
            reviewer_notes=bool(row["reviewer_notes"]) if "reviewer_notes" in row.keys() else False,
        )
