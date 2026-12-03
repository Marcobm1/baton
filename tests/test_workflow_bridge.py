"""Hermetic tests for HU-01: Policy-aware execution bridge on Huo's queue (DS-03 Checks 3-6)."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import attempt_workspace
from baton.config import Settings
from baton.db import connect
from baton.egress import EgressRoute
from baton.runner import LocalRepos, Runner
from baton.sandbox import sandbox_policy_docker_command
from baton.task_store import Task as QueueTask, TaskStore
from baton.web import create_app
from baton.workflow_bridge import (
    AttemptConflictError,
    AttemptNotUnresolvedError,
    PolicyExecutionBridge,
    PolicyViolationError,
    parse_git_porcelain_z,
)
from townhall.workflow import (
    Artifact,
    AttemptKey,
    AttemptRequest,
    BudgetLimits,
    Capability,
    Mandate,
    Operation,
    Output,
    ProviderEligibility,
    Resource,
    ResourceKind,
    Task as WorkflowTask,
    TaskCriterion,
)
from townhall.workflow_policy import GateDecision, request_digest
from townhall.workflow_store import AttemptSettlement, HostOutcome

OWNER = "owner"
OBJECTIVE = "hu-01-obj"
REPO_NAME = "demo/app"
REPO_RES = Resource(ResourceKind.REPOSITORY, REPO_NAME)
FOLDER_RES = Resource(ResourceKind.WORK_FOLDER, "briefs")


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> datetime:
        self.now += timedelta(**kwargs)
        return self.now


def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True, text=True, check=True,
    )
    return r.stdout.strip()


def _make_git_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Create a bare origin + local clone with an initial commit on main."""
    origin = tmp_path / "origin.git"
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(origin)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(origin), str(clone)], check=True, capture_output=True)
    _git(clone, "config", "user.name", "Test")
    _git(clone, "config", "user.email", "test@example.com")
    _git(clone, "config", "commit.gpgsign", "false")
    (clone / "src").mkdir()
    (clone / "src" / "app.py").write_bytes(b"def total(a, b):\n    return a + b\n")
    (clone / "README.md").write_bytes(b"# Demo\n")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-m", "initial")
    _git(clone, "push", "-u", "origin", "main")
    return origin, clone


def _make_mandate(
    clock: Clock,
    grants: tuple[Capability, ...],
    *,
    revision: int = 1,
    mandate_id: str = "m-1",
    providers: tuple[ProviderEligibility, ...] | None = None,
    mandatory_gates: tuple[str, ...] = (),
    cost: dict[str, int] | None = None,
    max_seconds: int = 60,
    max_turns: int = 4,
    ttl_minutes: int = 30,
) -> Mandate:
    return Mandate(
        objective_id=OBJECTIVE,
        mandate_id=mandate_id,
        revision=revision,
        plan_revision=1,
        approved_by=OWNER,
        decision_id=f"dec-{revision}",
        expires_at=(clock() + timedelta(minutes=ttl_minutes)).isoformat(),
        limits=BudgetLimits(
            max_tasks=6,
            max_plan_revisions=3,
            max_attempts_per_task=3,
            max_concurrent_attempts=2,
            max_turns_per_attempt=max_turns,
            max_seconds_per_attempt=max_seconds,
            cost=cost if cost is not None else {"quota_percent:claude-code": 20, "quota_percent:codex": 20},
        ),
        grants=grants,
        eligible_providers=providers if providers is not None else (
            ProviderEligibility("worker", "claude-code", ("public",)),
            ProviderEligibility("worker", "codex", ("public",)),
        ),
        mandatory_gates=mandatory_gates,
    )


def _repo_task(
    task_id: str = "fix_app",
    *,
    caps: tuple[Capability, ...] | None = None,
    out_path: str = "src/app.py",
) -> WorkflowTask:
    return WorkflowTask(
        objective_id=OBJECTIVE,
        task_id=task_id,
        instruction="Update src/app.py cleanly.",
        outputs=(Output("code", Artifact(REPO_RES, out_path)),),
        criteria=(TaskCriterion("updated", "Confirm src/app.py updated.", "code"),),
        capabilities=caps if caps is not None else (
            Capability(Operation.READ_ARTIFACT, REPO_RES, "src/"),
            Capability(Operation.WRITE_ARTIFACT, REPO_RES, "src/"),
        ),
    )


def _folder_task(
    task_id: str = "write_summary",
    *,
    caps: tuple[Capability, ...] | None = None,
    out_path: str = "summary.md",
) -> WorkflowTask:
    return WorkflowTask(
        objective_id=OBJECTIVE,
        task_id=task_id,
        instruction="Write Total: 12 into summary.md.",
        outputs=(Output("summary", Artifact(FOLDER_RES, out_path)),),
        criteria=(TaskCriterion("exact_total", "Confirm Total: 12.", "summary"),),
        capabilities=caps if caps is not None else (
            Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, out_path),
        ),
    )


def _attempt_request(
    task_id: str = "fix_app",
    number: int = 1,
    *,
    worker_id: str = "claude-code",
    mandate_revision: int = 1,
    lead_epoch: int = 1,
    host_id: str = "huo-local",
    reservation: dict[str, int] | None = None,
) -> AttemptRequest:
    return AttemptRequest(
        key=AttemptKey(OBJECTIVE, task_id, number),
        plan_revision=1,
        mandate_revision=mandate_revision,
        lead_epoch=lead_epoch,
        host_id=host_id,
        worker_id=worker_id,
        reservation=reservation if reservation is not None else {f"quota_percent:{worker_id}": 4},
    )


def _wait_for_task(store: TaskStore, task_id: str, timeout: float = 15.0) -> QueueTask:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        t = store.get(task_id)
        if t is not None and t.finished:
            return t
        time.sleep(0.05)
    raise AssertionError(f"Task {task_id} did not finish within {timeout}s")


def _build_env(
    tmp_path: Path,
    *,
    script_code: str = "pass",
    auto_merge: bool = False,
    max_parallel: int = 2,
    automation_allowed=None,
    sandbox_ready=None,
    quota_available=None,
    cost_unit=None,
    resource_class=None,
    open_pr_calls: list | None = None,
    merge_calls: list | None = None,
    stopped_containers: list | None = None,
    captured_sandbox_calls: list | None = None,
):
    clock = Clock()
    _, clone = _make_git_repo(tmp_path)
    briefs = tmp_path / "briefs"
    briefs.mkdir()
    data_dir = tmp_path / "data"
    store = TaskStore(data_dir)
    repos = LocalRepos("", f"{REPO_NAME}={clone}")
    pr_log = open_pr_calls if open_pr_calls is not None else []
    merges = merge_calls if merge_calls is not None else []
    stopped = stopped_containers if stopped_containers is not None else []
    sandbox_calls = captured_sandbox_calls if captured_sandbox_calls is not None else []

    class FakeGitHub:
        def checks(self, repo, sha):
            return []

        def comment(self, repo, n, body):
            pass

        def merge(self, repo, n, sha):
            merges.append((repo, n, sha))

    def fake_open_pr(repo, branch, base, title, body):
        pr_log.append((repo, branch, base, title, body))
        return f"https://github.com/{repo}/pull/{len(pr_log)}"

    runner = Runner(
        store,
        repos,
        timeout=30,
        local_model="",
        local_provider="ollama",
        git_name="Test",
        git_email="test@example.com",
        open_pr=fake_open_pr,
        github=FakeGitHub(),
        auto_merge=auto_merge,
        max_parallel=max_parallel,
        folders=lambda: {"folder:briefs": briefs},
    )

    def fake_sandbox_cmd(agent, folder, inner_cmd, **kwargs):
        sandbox_calls.append({"agent": agent, "folder": Path(folder), "inner_cmd": inner_cmd, **kwargs})
        return [sys.executable, "-c", script_code]

    bridge = PolicyExecutionBridge(
        runner,
        clock=clock,
        automation_allowed=automation_allowed or (lambda a: a in ("claude-code", "codex", "opencode")),
        sandbox_ready=sandbox_ready or (lambda _a: True),
        quota_available=quota_available or (lambda _a: True),
        cost_unit=cost_unit,
        resource_class=resource_class,
        sandbox_command_builder=fake_sandbox_cmd,
        stop_container_fn=lambda name: stopped.append(name),
    )
    return clock, clone, briefs, store, runner, bridge, sandbox_calls, stopped, pr_log, merges


# ----------------------------------------------------------- DS-03 Check 3 tests
def test_check3_enqueue_grants_provider_signals_gates_and_dedup(tmp_path):
    clock, _, briefs, store, _, bridge, _, _, _, _ = _build_env(tmp_path, script_code="pass")
    req1 = _attempt_request("write_summary", 1)
    spec1 = _folder_task("write_summary")

    # 1. Refused without a registered host mandate (persisted no-job refusal).
    rec = bridge.submit_attempt(req1, spec1)
    assert rec.outcome == HostOutcome.REFUSED
    assert rec.queue_task_id is None and rec.result_id is None
    assert "No owner-approved mandate" in rec.reason
    settlement = bridge.lookup(req1.key)
    assert isinstance(settlement, AttemptSettlement)
    assert settlement.outcome == HostOutcome.REFUSED and settlement.job_id is None
    # Identical redelivery returns the persisted refusal without creating a job.
    assert bridge.submit_attempt(req1, spec1) == rec
    # Modified payload on the same AttemptKey raises AttemptConflictError.
    with pytest.raises(AttemptConflictError):
        bridge.submit_attempt(_attempt_request("write_summary", 1, worker_id="codex"), spec1)

    # Register host mandate covering summary.md only.
    mandate = _make_mandate(clock, (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"),))
    bridge.register_mandate(mandate, registered_by=OWNER, active_epoch=1)

    # 2. Out-of-scope capability refused and persisted.
    req_bad_scope = _attempt_request("bad_scope", 1)
    bad_spec = _folder_task("bad_scope", out_path="other.md")
    ref_scope = bridge.submit_attempt(req_bad_scope, bad_spec)
    assert ref_scope.outcome == HostOutcome.REFUSED
    assert "not granted" in ref_scope.reason

    # 3. Direct commit to default branch and open_pr on a work folder are refused.
    with pytest.raises(ValueError, match="needs a branch-aware host"):
        bridge.register_mandate(
            _make_mandate(clock, (Capability(Operation.COMMIT, REPO_RES, "main"),), revision=2),
            registered_by=OWNER,
        )
    with pytest.raises(ValueError, match="needs a branch-aware host"):
        bridge.register_mandate(
            _make_mandate(clock, (Capability(Operation.OPEN_PR, FOLDER_RES, "main"),), revision=2),
            registered_by=OWNER,
        )

    # 4. Stale epoch refused.
    bridge.advance_epoch(OBJECTIVE, 2, actor_id=OWNER)
    ref_epoch = bridge.submit_attempt(_attempt_request("stale_ep", 1, lead_epoch=1), _folder_task("stale_ep"))
    assert ref_epoch.outcome == HostOutcome.REFUSED and "Stale lead epoch" in ref_epoch.reason

    # 5. Expansion requires a single-use GateDecision.
    expanded = _make_mandate(
        clock,
        (
            Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"),
            Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "notes.md"),
        ),
        revision=2,
        mandatory_gates=("owner-check",),
    )
    with pytest.raises(ValueError, match="GateDecision"):
        bridge.register_mandate(expanded, registered_by=OWNER, active_epoch=2)
    m_gate = GateDecision("mg-2", OWNER, OBJECTIVE, 2, request_digest(expanded), (clock() + timedelta(minutes=5)).isoformat())
    bridge.register_mandate(expanded, registered_by=OWNER, active_epoch=2, gate=m_gate)

    # 6. Mandatory attempt gate: missing -> refused; valid -> admitted; replay -> refused.
    req_no_gate = _attempt_request("gated", 1, mandate_revision=2, lead_epoch=2)
    ref_gate = bridge.submit_attempt(req_no_gate, _folder_task("gated"))
    assert ref_gate.outcome == HostOutcome.REFUSED and "GateDecision" in ref_gate.reason

    req_ok = _attempt_request("gated", 2, mandate_revision=2, lead_epoch=2)
    a_gate = GateDecision("ag-1", OWNER, OBJECTIVE, 2, request_digest(req_ok), (clock() + timedelta(minutes=5)).isoformat())
    admitted = bridge.submit_attempt(req_ok, _folder_task("gated"), gate=a_gate)
    assert admitted.queue_task_id is not None
    # Identical redelivery returns the exact same queue_task_id without enqueuing twice.
    redelivery = bridge.submit_attempt(req_ok, _folder_task("gated"), gate=a_gate)
    assert redelivery.queue_task_id == admitted.queue_task_id
    assert len([t for t in store.all() if t.policy_key == admitted.policy_key]) == 1
    _wait_for_task(store, admitted.queue_task_id)
    # The attempt is settled a moment after its queue task finishes (slower on Windows);
    # until then it still holds its write scope and a new attempt would be refused for that.
    deadline = time.monotonic() + 15
    while not bridge.get_attempt(req_ok.key).is_terminal and time.monotonic() < deadline:
        time.sleep(0.05)
    assert bridge.get_attempt(req_ok.key).is_terminal

    # Reusing the same gate decision_id for another attempt is refused.
    req_replay = _attempt_request("gated", 3, mandate_revision=2, lead_epoch=2)
    # Matching digest with same decision_id still fails because decision_id was consumed.
    replayed_gate = GateDecision("ag-1", OWNER, OBJECTIVE, 2, request_digest(req_replay), (clock() + timedelta(minutes=5)).isoformat())
    ref_replay = bridge.submit_attempt(req_replay, _folder_task("gated"), gate=replayed_gate)
    assert ref_replay.outcome == HostOutcome.REFUSED and "already consumed" in ref_replay.reason


@pytest.mark.parametrize("failure_case", [
    "automation_disabled",
    "sandbox_not_ready",
    "quota_unknown",
    "cost_unit_undeclared",
    "data_class_mismatch",
    "unregistered_resource",
])
def test_check3_fail_closed_provider_and_resource_signals(tmp_path, failure_case):
    kwargs = {}
    if failure_case == "automation_disabled":
        kwargs["automation_allowed"] = lambda _a: False
    elif failure_case == "sandbox_not_ready":
        kwargs["sandbox_ready"] = lambda _a: False
    elif failure_case == "quota_unknown":
        kwargs["quota_available"] = lambda _a: None
    elif failure_case == "cost_unit_undeclared":
        kwargs["cost_unit"] = lambda _a: "usd"
    elif failure_case == "data_class_mismatch":
        kwargs["resource_class"] = lambda _r: "private"

    clock, _, _, _, _, bridge, _, _, _, _ = _build_env(tmp_path, **kwargs)
    target_res = Resource(ResourceKind.WORK_FOLDER, "missing") if failure_case == "unregistered_resource" else FOLDER_RES
    mandate = _make_mandate(clock, (Capability(Operation.WRITE_ARTIFACT, target_res, "summary.md"),))
    bridge.register_mandate(mandate, registered_by=OWNER)
    spec = WorkflowTask(
        OBJECTIVE, "t1", "Write summary.",
        (Output("s", Artifact(target_res, "summary.md")),),
        (TaskCriterion("c1", "Verify", "s"),),
        capabilities=(Capability(Operation.WRITE_ARTIFACT, target_res, "summary.md"),),
    )
    rec = bridge.submit_attempt(_attempt_request("t1", 1), spec)
    assert rec.outcome == HostOutcome.REFUSED
    assert rec.queue_task_id is None


def test_check3_rejects_work_folder_hardlinks_and_write_overlap(tmp_path):
    clock, _, briefs, store, _, bridge, _, _, _, _ = _build_env(
        tmp_path,
        script_code="import time; time.sleep(1.5)",
    )
    mandate = _make_mandate(clock, (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"),))
    bridge.register_mandate(mandate, registered_by=OWNER)

    # Hardlink inside work folder is refused at Check 3.
    outside = tmp_path / "secret.txt"
    outside.write_bytes(b"host-secret")
    linked = briefs / "link.txt"
    try:
        os.link(outside, linked)
    except OSError:
        pytest.skip("Filesystem does not support hardlinks")
    ref_hl = bridge.submit_attempt(_attempt_request("hl", 1), _folder_task("hl"))
    assert ref_hl.outcome == HostOutcome.REFUSED and "hardlinks" in ref_hl.reason
    linked.unlink()

    # Overlapping write scope with an active attempt in the same objective is refused.
    a1 = bridge.submit_attempt(_attempt_request("w1", 1), _folder_task("w1"))
    assert a1.queue_task_id is not None
    try:
        a2 = bridge.submit_attempt(_attempt_request("w2", 1), _folder_task("w2"))
        assert a2.outcome == HostOutcome.REFUSED and "Overlapping write scope" in a2.reason
    finally:
        bridge.cancel_attempt(a1.key)


# ----------------------------------------------------------- DS-03 Check 4 tests
def test_check4_revoked_or_expired_mandate_cancels_queued_job_before_start(tmp_path):
    # Hold the repo slot busy with an ordinary task so the managed task stays queued.
    clock, clone, _, store, runner, bridge, sandbox_calls, _, _, _ = _build_env(
        tmp_path,
        script_code="import pathlib; pathlib.Path('src/app.py').write_text('x = 1\\n')",
        max_parallel=1,
    )
    mandate = _make_mandate(
        clock,
        (
            Capability(Operation.READ_ARTIFACT, REPO_RES, "src/"),
            Capability(Operation.WRITE_ARTIFACT, REPO_RES, "src/"),
        ),
    )
    bridge.register_mandate(mandate, registered_by=OWNER)

    # Occupy Runner with update lock via _updating=False? Simpler: pause dispatch by holding _overheated=True.
    runner.set_overheated(True)
    rec = bridge.submit_attempt(_attempt_request("t_exp", 1), _repo_task("t_exp"))
    assert rec.queue_task_id is not None
    assert store.get(rec.queue_task_id).status == "queued"

    # Expire the mandate before the queued job starts, then release the queue.
    clock.advance(minutes=45)
    runner.set_overheated(False)
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "cancelled"
    assert "expired" in done.message.lower()
    assert sandbox_calls == []  # Never launched an agent or worktree!
    settlement = bridge.lookup(rec.key)
    assert isinstance(settlement, AttemptSettlement)
    assert settlement.outcome == HostOutcome.CANCELLED


# ----------------------------------------------------------- DS-03 Check 5 tests
def test_check5_hardened_docker_command_ro_egress_env_and_hardlinks(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "data.csv").write_bytes(b"a,b\n1,2\n")

    ro_cmd = sandbox_policy_docker_command(
        "claude-code", ws, ["claude", "-p", "--permission-mode", "plan"],
        container_name="baton-sandbox-policy-1", read_only=True, egress_mode="none",
        docker_bin="/usr/bin/docker",
    )
    assert "--cap-drop=ALL" in ro_cmd
    assert "--security-opt=no-new-privileges:true" in ro_cmd
    assert "--pids-limit=256" in ro_cmd
    assert "--memory=4g" in ro_cmd
    assert "--network=none" in ro_cmd
    assert any(arg.startswith("type=bind,") and arg.endswith(",dst=/workspace,readonly") for arg in ro_cmd)
    assert any("baton-sandbox-claude-auth" in arg for arg in ro_cmd)

    # HU-10: provider egress without an allowlist route is refused (no open default network).
    with pytest.raises(ValueError, match="allowlist route"):
        sandbox_policy_docker_command(
            "codex", ws, ["codex"], container_name="c0", read_only=False, egress_mode="provider",
            docker_bin="/usr/bin/docker",
        )
    route = EgressRoute(network="p2-net", proxy_name="p2-egress", hosts=("api.openai.com",))
    rw_cmd = sandbox_policy_docker_command(
        "codex", ws, ["codex", "exec", "-s", "workspace-write", "-"],
        container_name="baton-sandbox-policy-2", read_only=False, egress_mode="provider",
        docker_bin="/usr/bin/docker", egress_route=route,
    )
    assert "--network=none" not in rw_cmd
    assert rw_cmd[rw_cmd.index("--network") + 1] == "p2-net"
    assert "HTTPS_PROXY=http://p2-egress:3128" in rw_cmd
    assert any(arg.startswith("type=bind,") and arg.endswith(",dst=/workspace") for arg in rw_cmd)

    with pytest.raises(ValueError, match="Forbidden environment variable"):
        sandbox_policy_docker_command(
            "claude-code", ws, ["claude"], container_name="c1",
            extra_env={"BATON_ACCESS_KEY": "secret"}, docker_bin="docker",
        )
    with pytest.raises(ValueError, match="Unsupported sandbox egress mode"):
        sandbox_policy_docker_command(
            "claude-code", ws, ["claude"], container_name="c2", egress_mode="host", docker_bin="docker",
        )

    # Hardlink refusal inside sandbox_policy_docker_command itself.
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    try:
        os.link(outside, ws / "linked.txt")
    except OSError:
        pytest.skip("Filesystem does not support hardlinks")
    with pytest.raises(ValueError, match="hardlinks"):
        sandbox_policy_docker_command("claude-code", ws, ["claude"], container_name="c3", docker_bin="docker")


# ----------------------------------------------------------- DS-03 Check 6 tests
@pytest.mark.parametrize("legacy_open_pr", [False, True])
def test_managed_write_commits_on_its_own_branch_and_never_publishes(tmp_path, legacy_open_pr):
    """HU-06: the result is committed on the task's own local branch only. A queue row admitted
    before HU-06 with open_pr set still never pushes, opens a PR or merges."""
    script = "import pathlib; pathlib.Path('src/app.py').write_bytes(b'changed')"
    clock, clone, _, store, runner, bridge, _, _, pr_log, merges = _build_env(
        tmp_path, script_code=script, auto_merge=True,
    )
    spec = _repo_task()
    bridge.register_mandate(_make_mandate(clock, spec.capabilities), registered_by=OWNER)
    initial = _git(clone, "rev-parse", "HEAD")
    runner.set_overheated(True)                 # hold the queue to edit the row like a legacy one
    rec = bridge.submit_attempt(_attempt_request(), spec)
    if legacy_open_pr:
        queued = store.get(rec.queue_task_id)
        queued.open_pr = True
        store.save(queued)
    runner.set_overheated(False)
    done = _wait_for_task(store, rec.queue_task_id)

    assert done.status == "done", done.message
    assert "never push" in done.message
    head = _git(clone, "rev-parse", done.branch)
    assert head != initial and _git(clone, "rev-parse", f"{done.branch}~1") == initial
    assert _git(clone, "diff", "--name-only", initial, head) == "src/app.py"
    assert not _git(clone, "ls-remote", "origin", "refs/heads/" + done.branch)
    assert not done.pr_url and not pr_log and not merges
    final = bridge.get_attempt(rec.key)
    assert final is not None and final.outcome == HostOutcome.SUCCEEDED
    assert {"kind": "commit", "sha": head, "branch": done.branch} in final.evidence


def test_managed_worker_never_reaches_the_task_git_metadata(tmp_path):
    """HU-08: the worker runs in a staging copy without `.git`, so it cannot move the
    task's branch; HU-06's branch/commit check stays behind it as a second line."""
    script = ("import pathlib, subprocess, sys; pathlib.Path('src/app.py').write_bytes(b'changed'); "
              "sys.exit(0 if not pathlib.Path('.git').exists() else 3)")
    clock, clone, _, store, _, bridge, calls, _, pr_log, _ = _build_env(tmp_path, script_code=script)
    spec = _repo_task()
    bridge.register_mandate(_make_mandate(clock, spec.capabilities), registered_by=OWNER)
    initial = _git(clone, "rev-parse", "HEAD")
    rec = bridge.submit_attempt(_attempt_request(), spec)
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "done", done.message
    mounted = calls[0]["folder"]
    assert mounted.name.startswith("attempt-") and mounted.parent == bridge.staging_dir()
    assert not mounted.exists()        # the staging copy is gone once the attempt ends
    assert _git(clone, "rev-parse", f"{done.branch}~1") == initial and not pr_log


def test_managed_worker_that_moves_its_branch_is_not_committed(tmp_path, monkeypatch):
    """Second line (HU-06): if the branch moved anyway, nothing is committed."""
    clock, clone, _, store, runner, bridge, _, _, pr_log, _ = _build_env(
        tmp_path, script_code="import pathlib; pathlib.Path('src/app.py').write_bytes(b'changed')")
    spec = _repo_task()
    bridge.register_mandate(_make_mandate(clock, spec.capabilities), registered_by=OWNER)
    initial = _git(clone, "rev-parse", "HEAD")
    real_stage = runner._stage_attempt

    def stage_then_move(task, source, step):
        staged = real_stage(task, source, step)
        _git(source, "checkout", "-q", "-b", "elsewhere")
        return staged

    monkeypatch.setattr(runner, "_stage_attempt", stage_then_move)
    rec = bridge.submit_attempt(_attempt_request(), spec)
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "failed" and "changed its assigned Git branch" in done.message
    assert _git(clone, "rev-parse", done.branch) == initial
    assert _git(clone, "rev-parse", "elsewhere") == initial and not pr_log
    assert bridge.get_attempt(rec.key).outcome == HostOutcome.FAILED


def test_check6_repo_out_of_scope_write_or_delete_triggers_policy_violation(tmp_path):
    # Agent touches README.md outside granted `src/`.
    script = "import pathlib; pathlib.Path('README.md').write_bytes(b'# Tampered\\n')"
    clock, clone, _, store, _, bridge, _, _, pr_log, _ = _build_env(tmp_path, script_code=script, auto_merge=True)
    mandate = _make_mandate(
        clock,
        (
            Capability(Operation.READ_ARTIFACT, REPO_RES, "src/"),
            Capability(Operation.WRITE_ARTIFACT, REPO_RES, "src/"),
        ),
    )
    bridge.register_mandate(mandate, registered_by=OWNER)
    rec = bridge.submit_attempt(_attempt_request("bad_write", 1), _repo_task("bad_write"))
    done = _wait_for_task(store, rec.queue_task_id)

    assert done.status == "failed"
    assert "Policy violation" in done.message and "README.md" in done.message
    assert pr_log == []
    assert done.worktree == ""  # Dirty worktree discarded!
    settlement = bridge.lookup(rec.key)
    assert isinstance(settlement, AttemptSettlement)
    assert settlement.outcome == HostOutcome.POLICY_VIOLATION

    # Unauthorized delete inside src/ without DELETE_ARTIFACT grant also fails with policy_violation.
    clock2, _, _, store2, _, bridge2, _, _, _, _ = _build_env(
        tmp_path / "del_case",
        script_code="import pathlib; pathlib.Path('src/app.py').unlink()",
    )
    bridge2.register_mandate(mandate, registered_by=OWNER)
    rec2 = bridge2.submit_attempt(_attempt_request("bad_del", 1), _repo_task("bad_del"))
    done2 = _wait_for_task(store2, rec2.queue_task_id)
    assert done2.status == "failed"
    assert "delete outside granted scope" in done2.message
    assert bridge2.lookup(rec2.key).outcome == HostOutcome.POLICY_VIOLATION


def test_check6_work_folder_in_scope_and_out_of_scope_and_incomplete_listing(tmp_path, monkeypatch):
    # 1. Work folder in-scope write succeeds with SHA-256 evidence and CH-07 thread link.
    content = b"Total: 12\n"
    script = f"import pathlib; pathlib.Path('summary.md').write_bytes({content!r})"
    clock, _, briefs, store, _, bridge, _, _, _, _ = _build_env(tmp_path, script_code=script)
    mandate = _make_mandate(clock, (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"),))
    bridge.register_mandate(mandate, registered_by=OWNER)

    rec = bridge.submit_attempt(_attempt_request("wf_ok", 1), _folder_task("wf_ok"), chat_thread_id="thread-42")
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "done"
    assert done.chat_thread_id == "thread-42"
    assert [t.id for t in store.for_thread("thread-42")] == [done.id]

    final = bridge.get_attempt(rec.key)
    assert final.outcome == HostOutcome.SUCCEEDED
    expected_sha = hashlib.sha256(content).hexdigest()
    assert any(ev.get("path") == "summary.md" and ev.get("sha256") == expected_sha for ev in final.evidence)

    # 2. Out-of-scope write in work folder triggers policy_violation.
    clock2, _, _, store2, _, bridge2, _, _, _, _ = _build_env(
        tmp_path / "wf_bad",
        script_code="import pathlib; pathlib.Path('sneaky.txt').write_bytes(b'nope')",
    )
    bridge2.register_mandate(mandate, registered_by=OWNER)
    rec2 = bridge2.submit_attempt(_attempt_request("wf_bad", 1), _folder_task("wf_bad"))
    done2 = _wait_for_task(store2, rec2.queue_task_id)
    assert done2.status == "failed"
    assert "sneaky.txt" in done2.message
    assert bridge2.lookup(rec2.key).outcome == HostOutcome.POLICY_VIOLATION
    # HU-08: the refused write never reached the registered folder.
    assert not (tmp_path / "wf_bad" / "briefs" / "sneaky.txt").exists()

    # 3. An incomplete change listing still fails closed as policy_violation.
    clock3, _, _, store3, runner3, bridge3, _, _, _, _ = _build_env(tmp_path / "wf_inc")
    bridge3.register_mandate(mandate, registered_by=OWNER)
    runner3.dispatch = lambda: None   # the attempt stays queued; only Check 6 is exercised
    rec3 = bridge3.submit_attempt(_attempt_request("wf_inc", 1), _folder_task("wf_inc"))
    task3 = store3.get(rec3.queue_task_id)
    ok, reason = bridge3.verify_completion(task3, changed_paths=["summary.md"], deleted_paths=[], complete=False)
    assert not ok and "incomplete workspace change listing" in reason

    # 4. Granted inputs too large to stage: refused before the worker starts, folder intact.

    clock4, _, briefs4, store4, _, bridge4, calls4, _, _, _ = _build_env(
        tmp_path / "wf_big", script_code="import pathlib; pathlib.Path('summary.md').write_bytes(b'x')",
    )
    (briefs4 / "summary.md").write_bytes(b"original\n")
    bridge4.register_mandate(mandate, registered_by=OWNER)
    monkeypatch.setattr(attempt_workspace, "MAX_FILES", 0)
    rec4 = bridge4.submit_attempt(_attempt_request("wf_big", 1), _folder_task("wf_big"))
    done4 = _wait_for_task(store4, rec4.queue_task_id)
    assert done4.status == "failed" and "too large" in done4.message
    assert calls4 == []
    assert (briefs4 / "summary.md").read_bytes() == b"original\n"


# -------------------------------------------- cancellation, recovery, CH-07 fence
def test_cancellation_fences_absent_key_stops_running_container_and_recovers_crash(tmp_path):
    clock, _, _, store, runner, bridge, _, stopped, _, _ = _build_env(
        tmp_path,
        script_code="import time; time.sleep(30)",
    )
    mandate = _make_mandate(clock, (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"),))
    bridge.register_mandate(mandate, registered_by=OWNER)

    # 1. Cancel unseen AttemptKey -> persists REFUSED fence against late delivery.
    unseen_req = _attempt_request("late", 1)
    unseen_spec = _folder_task("late")
    fenced = bridge.cancel_attempt(unseen_req.key, request=unseen_req, task_spec=unseen_spec, reason="Owner Stop")
    assert fenced.outcome == HostOutcome.REFUSED and fenced.queue_task_id is None
    late_res = bridge.submit_attempt(unseen_req, unseen_spec)
    assert late_res.outcome == HostOutcome.REFUSED and late_res.queue_task_id is None

    # 2. Cancel a running managed attempt -> stops container + process and records CANCELLED.
    live = bridge.submit_attempt(_attempt_request("slow", 1), _folder_task("slow"))
    assert live.queue_task_id is not None
    # Wait briefly until Runner marks it running and launches the sandbox subprocess.
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        t = store.get(live.queue_task_id)
        if t is not None and t.status == "running" and bridge.get_attempt(live.key).container_name:
            break
        time.sleep(0.05)
    cancelled = bridge.cancel_attempt(live.key, reason="Owner Stop", wait=10.0)
    assert cancelled.outcome == HostOutcome.CANCELLED
    assert stopped and stopped[0].startswith("baton-sandbox-policy-")

    # 3. Restart recovery: a task left 'running' in TaskStore reconciles to FAILED on lookup.
    runner.set_overheated(True)
    rec = bridge.submit_attempt(_attempt_request("crash", 1), _folder_task("crash"))
    q = store.get(rec.queue_task_id)
    q.status = "running"
    store.save(q)
    runner.recover()
    settlement = bridge.lookup(rec.key)
    assert isinstance(settlement, AttemptSettlement)
    assert settlement.outcome == HostOutcome.FAILED
    assert settlement.job_id == rec.queue_task_id and settlement.result_id is not None


def test_ch07_managed_thread_blocks_ad_hoc_worker_launch(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "data", self_update=False))
    ctx = app.state.ctx
    briefs = tmp_path / "briefs"
    briefs.mkdir()
    ctx.runner.folders = lambda: {"folder:briefs": briefs}
    thread = ctx.chat_history.create_thread(
        agent="claude-code", model="claude-opus", effort="",
        folder_key="folder:briefs", folder_label="briefs", mode="confirm", title="Managed",
    )
    bridge = PolicyExecutionBridge(ctx.runner)
    bridge.bind_chat_thread(thread["id"], OBJECTIVE)

    client = TestClient(app)
    resp = client.post(
        f"/api/chat-threads/{thread['id']}/workers",
        json={"title": "Ad hoc worker", "details": "Try bypass", "agent": "claude-code", "model": "claude-opus"},
        headers={"x-baton-csrf": ctx.csrf_token},
    )
    assert resp.status_code == 409
    assert "managed by Town Hall objective" in resp.json()["detail"]


def test_parse_git_porcelain_z_handles_spaces_untracked_and_renames():
    raw = " M src/app.py\0?? src/new file.py\0 D src/old.py\0R  src/renamed.py\0src/orig.py\0"
    changed, deleted = parse_git_porcelain_z(raw)
    assert changed == ["src/app.py", "src/new file.py", "src/renamed.py"]
    assert deleted == ["src/old.py", "src/orig.py"]


def test_check4_revoke_mandate_cancels_queued_attempt_and_blocks_new_enqueues(tmp_path):
    clock, _, _, store, runner, bridge, sandbox_calls, _, _, _ = _build_env(tmp_path, script_code="pass")
    mandate = _make_mandate(clock, (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"),))
    bridge.register_mandate(mandate, registered_by=OWNER)

    runner.set_overheated(True)
    rec = bridge.submit_attempt(_attempt_request("q_rev", 1), _folder_task("q_rev"))
    assert store.get(rec.queue_task_id).status == "queued"

    count = bridge.revoke_mandate(OBJECTIVE, reason="Emergency stop", actor_id=OWNER)
    assert count == 1
    assert store.get(rec.queue_task_id).status == "cancelled"
    assert bridge.lookup(rec.key).outcome == HostOutcome.CANCELLED
    assert sandbox_calls == []

    # Future attempts under the revoked mandate are refused at Check 3.
    later = bridge.submit_attempt(_attempt_request("after_rev", 1), _folder_task("after_rev"))
    assert later.outcome == HostOutcome.REFUSED and "revoked" in later.reason.lower()


def test_check5_and_check6_readonly_folder_write_fails_closed_and_missing_bridge_refuses(tmp_path):
    # Read-only grant passes read_only=True to Check 5 and fails Check 6 if anything is written.
    clock, _, briefs, store, runner, bridge, sandbox_calls, _, _, _ = _build_env(
        tmp_path,
        script_code="import pathlib; pathlib.Path('rogue.txt').write_bytes(b'x')",
    )
    (briefs / "input.csv").write_bytes(b"n\n12\n")
    mandate = _make_mandate(clock, (Capability(Operation.READ_ARTIFACT, FOLDER_RES, "input.csv"),))
    bridge.register_mandate(mandate, registered_by=OWNER)
    ro_spec = WorkflowTask(
        OBJECTIVE,
        "read_only",
        "Inspect input.csv without modifying files.",
        (Output("report", None),),
        (TaskCriterion("checked", "Confirm total.", "report"),),
        capabilities=(Capability(Operation.READ_ARTIFACT, FOLDER_RES, "input.csv"),),
    )
    rec = bridge.submit_attempt(_attempt_request("read_only", 1), ro_spec)
    done = _wait_for_task(store, rec.queue_task_id)
    assert sandbox_calls[0]["read_only"] is True
    # Python and pytest must not write __pycache__ or .pytest_cache (HU-05 pilot).
    assert sandbox_calls[0]["extra_env"]["PYTHONDONTWRITEBYTECODE"] == "1"
    assert sandbox_calls[0]["extra_env"]["PYTEST_ADDOPTS"] == "-p no:cacheprovider"
    assert done.status == "failed"
    assert "Policy violation" in done.message and "rogue.txt" in done.message
    assert bridge.lookup(rec.key).outcome == HostOutcome.POLICY_VIOLATION
    assert not (briefs / "rogue.txt").exists()   # HU-08: refused work never reaches the folder

    # Runner fails closed if a policy_key task runs when policy_bridge is detached (never host CLI).
    runner.policy_bridge = None
    orphan = QueueTask(
        id="orphan-policy-1",
        repo="folder:briefs",
        title="Orphan managed task",
        details="Must fail closed",
        agent="claude-code",
        where="local",
        created_at=time.time(),
        policy_key=f"{OBJECTIVE}:orphan:1",
    )
    runner.submit(orphan)
    orphan_done = _wait_for_task(store, orphan.id)
    assert orphan_done.status == "failed"
    assert "without a policy bridge" in orphan_done.message


def test_atomic_gated_submission_and_expiry_after_restart(tmp_path, monkeypatch):
    clock, _, _, store, runner, bridge, calls, *_ = _build_env(tmp_path)
    runner.set_overheated(True)
    spec = _folder_task()
    req = _attempt_request(spec.task_id)
    bridge.register_mandate(_make_mandate(clock, spec.capabilities, mandatory_gates=("review",)),
                            registered_by=OWNER)
    gate = GateDecision("approve", OWNER, OBJECTIVE, 1, request_digest(req), (clock() + timedelta(minutes=1)).isoformat())

    def interrupt(*args):
        raise RuntimeError("interrupted queue insertion")

    with monkeypatch.context() as patch:
        patch.setattr(store, "save_in_transaction", interrupt)
        with pytest.raises(RuntimeError, match="interrupted"):
            bridge.submit_attempt(req, spec, gate=gate)
    assert bridge.get_attempt(req.key) is None and not store.all()
    job = bridge.submit_attempt(req, spec, gate=gate)
    restarted = PolicyExecutionBridge(runner, clock=clock, sandbox_ready=lambda _: True, quota_available=lambda _: True)
    restarted.recover()
    assert restarted.submit_attempt(req, spec, gate=gate) == job
    clock.advance(minutes=1)
    runner.set_overheated(False)
    assert _wait_for_task(store, job.queue_task_id).status == "cancelled"
    assert restarted.submit_attempt(req, spec).outcome == HostOutcome.CANCELLED
    assert len(store.all()) == 1 and not calls


def test_recover_legacy_binding_and_uncertain_publication(tmp_path):
    clock, _, _, store, runner, bridge, *_ = _build_env(tmp_path)
    runner.set_overheated(True)
    spec = _repo_task()
    req = _attempt_request()
    bridge.register_mandate(_make_mandate(clock, spec.capabilities), registered_by=OWNER)
    job = bridge.submit_attempt(req, spec)
    with connect(store.dir) as conn:
        conn.execute("DELETE FROM tasks WHERE id=?", (job.queue_task_id,))
    bridge.recover()
    refused = bridge.submit_attempt(req, spec)
    assert refused.outcome == HostOutcome.REFUSED and refused.queue_task_id is None
    assert refused.observation_id == job.observation_id

    req = _attempt_request(number=2)
    job = bridge.submit_attempt(req, spec)
    task = store.get(job.queue_task_id)
    task.open_pr, task.status = True, "running"
    store.save(task)
    runner.recover()
    bridge.recover()
    replay = bridge.submit_attempt(req, spec)
    assert replay.status == "unresolved" and replay.to_settlement() is None
    assert replay.queue_task_id == job.queue_task_id and len(store.all()) == 1

def _interrupt_folder_writer(store, runner, bridge, req, spec):
    """A launched folder writer cut by a restart: the runner's recovery marks its task failed."""
    job = bridge.submit_attempt(req, spec)
    task = store.get(job.queue_task_id)
    task.status = "running"
    store.save(task)
    with connect(store.dir) as conn:
        conn.execute("UPDATE host_attempts SET status='running', container_name='baton-attempt-x' WHERE policy_key=?",
                     (job.policy_key,))
    runner.recover()
    bridge.recover()
    return job


def test_owner_settles_an_interrupted_folder_writer(tmp_path):
    """GN-96: an unresolved attempt holds its write scope and quota until the owner
    records what really happened; then it settles like any other attempt."""
    clock, _, _, store, runner, bridge, _, stopped, *_ = _build_env(tmp_path)
    runner.set_overheated(True)
    spec = _folder_task()
    req = _attempt_request(spec.task_id)
    bridge.register_mandate(_make_mandate(clock, spec.capabilities), registered_by=OWNER)
    job = _interrupt_folder_writer(store, runner, bridge, req, spec)
    rec = bridge.get_attempt(req.key)
    assert rec.status == "unresolved" and rec.to_settlement() is None and rec.owner_settlement is None
    assert stopped == ["baton-attempt-x"]
    assert bridge.lookup(req.key) == job.queue_task_id      # still in flight for the coordinator

    check = bridge.interruption(req.key)
    assert check == {"kind": "work_folder", "repo": "folder:briefs", "branch": "", "may_have_pushed": False,
                     "write_scopes": ["write_artifact summary.md"], "since": clock().isoformat()}
    # It still blocks an overlapping writer of the same objective.
    other = _attempt_request("again", 1)
    blocked = bridge.submit_attempt(other, _folder_task("again"))
    assert blocked.outcome == HostOutcome.REFUSED and "Overlapping write scope" in blocked.reason

    with pytest.raises(ValueError, match="succeeded, failed or cancelled"):
        bridge.settle_unresolved(req.key, HostOutcome.REFUSED, actor_id=OWNER, decision_id="d0")
    settled = bridge.settle_unresolved(req.key, HostOutcome.FAILED, actor_id=OWNER, decision_id="d1",
                                       note="  Nothing\n was written.  ")
    assert settled.status == "failed" and settled.outcome == HostOutcome.FAILED
    assert settled.usage is None                             # the worker started: charged in full
    assert settled.owner_settlement == {"outcome": "failed", "actor": OWNER, "decision_id": "d1",
                                        "at": clock().isoformat(), "note": "Nothing was written."}
    settlement = bridge.lookup(req.key)
    assert isinstance(settlement, AttemptSettlement) and settlement.outcome == HostOutcome.FAILED
    assert settlement.job_id == job.queue_task_id and "Settled by the owner" in settlement.reason
    assert bridge.interruption(req.key) is None
    # Settled once: a second answer is refused, and the write scope is free again.
    with pytest.raises(AttemptNotUnresolvedError):
        bridge.settle_unresolved(req.key, HostOutcome.SUCCEEDED, actor_id=OWNER, decision_id="d2")
    assert bridge.get_attempt(req.key).outcome == HostOutcome.FAILED
    freed = bridge.submit_attempt(_attempt_request("again", 2), _folder_task("again"))
    assert freed.outcome is None and freed.status == "queued"


def test_only_unresolved_attempts_can_be_settled_by_the_owner(tmp_path):
    clock, _, _, store, runner, bridge, *_ = _build_env(tmp_path)
    runner.set_overheated(True)
    spec = _repo_task()
    req = _attempt_request()
    bridge.register_mandate(_make_mandate(clock, spec.capabilities), registered_by=OWNER)
    job = bridge.submit_attempt(req, spec)
    with pytest.raises(AttemptNotUnresolvedError):         # queued, not interrupted
        bridge.settle_unresolved(req.key, HostOutcome.SUCCEEDED, actor_id=OWNER, decision_id="d1")
    assert bridge.interruption(req.key) is None
    # A legacy PR job cut by a restart: the check names the repository and its branch.
    task = store.get(job.queue_task_id)
    task.open_pr, task.status = True, "running"
    store.save(task)
    runner.recover()
    bridge.recover()
    check = bridge.interruption(req.key)
    assert check["kind"] == "repository" and check["may_have_pushed"] is True
    assert check["repo"] == REPO_NAME and check["branch"] == f"baton/{job.queue_task_id}"
    with pytest.raises(ValueError, match="decision"):
        bridge.settle_unresolved(req.key, HostOutcome.CANCELLED, actor_id=OWNER, decision_id="")
    done = bridge.settle_unresolved(req.key, HostOutcome.CANCELLED, actor_id=OWNER, decision_id="d3")
    assert done.outcome == HostOutcome.CANCELLED and done.to_settlement().outcome == HostOutcome.CANCELLED
    with pytest.raises(AttemptNotUnresolvedError):
        bridge.settle_unresolved(_attempt_request(number=9).key, HostOutcome.FAILED, actor_id=OWNER,
                                 decision_id="d4")


@pytest.mark.parametrize("change", ["expired", "revoked", "epoch"])
def test_authority_changes_between_start_and_process_creation(tmp_path, change):
    clock, _, folder, store, runner, bridge, *_ = _build_env(tmp_path)
    runner.set_overheated(True)
    spec = _folder_task()
    req = _attempt_request(spec.task_id)
    mandate = _make_mandate(clock, spec.capabilities, mandatory_gates=("review",))
    bridge.register_mandate(mandate, registered_by=OWNER)
    gate = GateDecision("approve", OWNER, OBJECTIVE, 1, request_digest(req), (clock() + timedelta(minutes=1)).isoformat())
    job = bridge.submit_attempt(req, spec, gate=gate)
    task = store.get(job.queue_task_id)
    assert bridge.before_start(task)[0]
    bridge.build_sandbox_run(task, folder)
    if change == "expired":
        clock.advance(minutes=1)
    elif change == "revoked":
        bridge.revoke_mandate(OBJECTIVE, reason="Stop", actor_id=OWNER, stop=True)
    else:
        bridge.advance_epoch(OBJECTIVE, 2, actor_id=OWNER)
    with pytest.raises(PolicyViolationError), bridge.launch_fence(task):
        pytest.fail("A fenced process would have started")


def test_launch_fence_checks_authority_without_slow_host_probes(tmp_path):
    """The fence runs under the Runner's cancel lock: Docker, quota and folder probes ran in
    before_start and must not run again there, yet a Stop recorded in between still blocks."""
    probes = {"on": True}

    def sandbox_ready(_agent):
        if not probes["on"]:
            raise AssertionError("slow probe ran under the launch fence")
        return True

    clock, _, folder, store, runner, bridge, *_ = _build_env(tmp_path, sandbox_ready=sandbox_ready)
    runner.set_overheated(True)
    spec = _folder_task()
    bridge.register_mandate(_make_mandate(clock, spec.capabilities), registered_by=OWNER)
    job = bridge.submit_attempt(_attempt_request(spec.task_id), spec)
    task = store.get(job.queue_task_id)
    assert bridge.before_start(task)[0]
    probes["on"] = False
    with bridge.launch_fence(task):
        pass
    with connect(store.dir) as conn:
        conn.execute("INSERT INTO host_stops VALUES (?)", (OBJECTIVE,))
    with pytest.raises(PolicyViolationError, match="Owner stopped"), bridge.launch_fence(task):
        pytest.fail("A stopped objective would have started a process")
