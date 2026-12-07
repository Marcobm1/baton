"""Exercise pilot admission through create_app with synthetic rows and on-disk readings."""

import json
import time
from datetime import datetime, timezone

import pytest
from test_orchestration import Lead, finish, plan_json
from test_workflow_bridge import FOLDER_RES, OBJECTIVE, OWNER, _attempt_request, _make_mandate
from townhall.models import TurnResult
from townhall.workflow import Capability, Operation, Output, ProviderEligibility, Task, TaskCriterion
from townhall.workflow_store import HostOutcome

from baton import web, workflow_bridge
from baton.colleague_transport import ContainedColleagueAdapter
from baton.config import Settings

GO_MODEL = "opencode-go/gpt-6-luna"


@pytest.fixture
def file_app(tmp_path, monkeypatch):
    folder = tmp_path / "briefs"
    (folder / "src").mkdir(parents=True)
    (folder / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    # Simulate installed sandboxes and keep admitted workers queued. Both quota
    # checks and the application's callback stay wired as in production.
    monkeypatch.setattr(workflow_bridge, "sandbox_setup", lambda agent, image, **_kw: [])
    ctx = web.create_app(Settings(
        data_dir=tmp_path / "data", codex_home=tmp_path / "codex",
        work_folders=[("Briefs", str(folder))], self_update=False,
    )).state.ctx
    ctx.runner.set_overheated(True)  # Pause launches while exercising real queue admission.
    assert not ctx.orchestration.allow_writes
    # OpenCode is off in orchestration by default (its sandbox has no credentials,
    # HU-05 pilot); these tests check its quota admission for when it is turned on.
    ctx.orchestration.bridge.automation_allowed = lambda agent: agent in ("claude-code", "codex", "opencode")
    return ctx


def test_opencode_and_gemini_are_off_in_orchestration_by_default():
    allowed = workflow_bridge.PolicyExecutionBridge._default_automation_allowed
    assert allowed("claude-code") is True and allowed("codex") is True
    assert allowed("opencode") is False and allowed("gemini") is False


def test_python_workers_write_no_bytecode_or_pytest_cache():
    assert workflow_bridge.PYTHON_QUIET_ENV == {
        "PYTHONDONTWRITEBYTECODE": "1", "PYTEST_ADDOPTS": "-p no:cacheprovider"}


def fresh_row(provider, kind, left):
    return {"provider": provider, "kind": kind, "left": left, "age_s": 30, "expired_reading": False}


@pytest.fixture
def admission_app(file_app, monkeypatch):
    windows = [fresh_row("claude", "5h", 80), fresh_row("opencode", "week", 99), fresh_row("opencode", "month", 99)]
    monkeypatch.setattr(web.quotas, "all_windows", lambda data_dir, codex_home: windows)
    return file_app, windows


def register_worker(bridge, agent="opencode"):
    caps = (Capability(Operation.READ_ARTIFACT, FOLDER_RES, "src/"),)
    bridge.register_mandate(_make_mandate(
        bridge.clock, caps, providers=(ProviderEligibility("worker", agent, ("public",)),),
        cost={f"quota_percent:{agent}": 20},
    ), registered_by=OWNER)
    return caps


def submit_worker(bridge, caps, task_id, agent="opencode"):
    return bridge.submit_attempt(
        _attempt_request(task_id, worker_id=agent),
        Task(objective_id=OBJECTIVE, task_id=task_id, instruction="Read src/app.py and report what it does.",
             outputs=(Output("report"),), capabilities=caps,
             criteria=(TaskCriterion("explained", "Explain what the script prints.", "report"),)),
        model=GO_MODEL if agent == "opencode" else "sonnet",
    )


@pytest.mark.parametrize(("left", "colleague_reason", "worker_reason"), [
    pytest.param(80, None, None, id="known"),
    pytest.param(None, "is unknown: no reading yet", "quota unavailable or unknown", id="missing-five-hour-window"),
    pytest.param(24, "below the floor of 25% (24% left)", "quota unavailable or unknown", id="below-floor"),
    pytest.param(27, "Not enough quota", "Not enough quota", id="above-floor-but-short-of-quote"),
])
def test_app_admits_opencode_workers_and_colleagues_from_the_go_window(
    admission_app, left, colleague_reason, worker_reason,
):
    ctx, windows = admission_app
    if left is not None:
        windows[0] = fresh_row("claude", "5h", left)
        windows.append(fresh_row("opencode", "5h", left))
    assert ctx.runner.quota_left("opencode") == left
    bridge = ctx.orchestration.bridge
    claude_denial, release = bridge.admit_colleague("claude-code")
    release()
    if left in (24, 27):
        assert claude_denial and (colleague_reason if left == 27 else "below the floor") in claude_denial
    else:
        assert claude_denial is None
    caps = register_worker(bridge)
    denial, release = bridge.admit_colleague("opencode", GO_MODEL)
    release()
    worker = submit_worker(bridge, caps, "read_app")
    if colleague_reason is None:
        assert denial is None
        assert worker.status == "queued" and ctx.store.get(worker.queue_task_id).model == GO_MODEL
    else:
        assert denial and colleague_reason in denial
        assert worker.outcome == HostOutcome.REFUSED and worker.queue_task_id is None
        assert worker_reason in worker.reason


def test_app_shares_the_opencode_reservation_between_workers_and_colleagues(admission_app):
    ctx, windows = admission_app
    # 6% above the floor covers either the 3% colleague hold or 4% worker
    # reservation, but never both.
    windows.append(fresh_row("opencode", "5h", 31))
    bridge = ctx.orchestration.bridge
    caps = register_worker(bridge)
    denial, release = bridge.admit_colleague("opencode", GO_MODEL)
    assert denial is None
    try:
        blocked = submit_worker(bridge, caps, "first")
        assert blocked.outcome == HostOutcome.REFUSED and "3% held" in blocked.reason
    finally:
        release()

    worker = submit_worker(bridge, caps, "second")
    assert worker.status == "queued"
    denial, release = bridge.admit_colleague("opencode", GO_MODEL)
    release()
    assert denial and "4% held" in denial


def test_locked_app_admits_claude_worker_and_independent_opencode_reviewer(admission_app, monkeypatch):
    ctx, windows = admission_app
    windows.append(fresh_row("opencode", "5h", 80))
    svc = ctx.orchestration
    assert not svc.allow_writes
    monkeypatch.setattr(svc, "_spawn", lambda work: work())
    lead = Lead(plan_json(kind="work_folder", key="folder:briefs"))

    def answer(self, request):
        # Simulate the provider response after the real adapter admits the turn.
        return TurnResult(
            participant_id=request.participant.id, participant_name=request.participant.name,
            model=request.participant.model, phase=request.phase, round_num=request.round_num,
            content=lead(request), created_at=time.time(),
        )

    monkeypatch.setattr(ContainedColleagueAdapter, "_run_admitted", answer)
    oid = svc.create_objective("Review the app", "Summary written", "folder:briefs")
    recommendation = svc.load(oid).lead_recommendation
    assert "opencode" in recommendation.candidates
    svc.confirm_lead(oid, recommendation.recommendation_id, "opencode", GO_MODEL)
    svc.approve_mandate(oid, plan_revision=svc.load(oid).plan_revision, worker_id="claude-code", max_turns=4)
    worker = finish(ctx, oid)
    assert worker.agent == "claude-code"
    assert svc.load(oid).task_states["review"].value == "accepted"
    [review] = lead.reviews
    assert review.participant.id == "opencode" and review.participant.model == GO_MODEL


@pytest.mark.parametrize("agent", ["claude-code", "opencode"])
@pytest.mark.parametrize(("age", "reset_in", "used", "expected"), [
    pytest.param(60, 3600, 70, 30, id="fresh"),
    pytest.param(16 * 60, 3600, 70, None, id="over-15-minutes"),
    pytest.param(4 * 3600, 3600, 70, None, id="hu13-four-hours"),
    pytest.param(60, -30, 90, None, id="fresh-but-reset"),
    pytest.param(179 * 3600, -174 * 3600, 90, None, id="hu13-expired"),
])
def test_file_quota_admission(file_app, agent, age, reset_in, used, expected):
    now = time.time()
    reset = now + reset_in
    if agent == "opencode":
        path = file_app.settings.data_dir / "opencode-go.json"
        later = datetime.fromtimestamp(now + 7 * 86400, timezone.utc).isoformat()
        reading = {"usage": {"rolling": {
            "percent": used, "resetsAt": datetime.fromtimestamp(reset, timezone.utc).isoformat(),
        }, "weekly": {"percent": 10, "resetsAt": later}, "monthly": {"percent": 10, "resetsAt": later}}}
    else:
        path = file_app.settings.data_dir / "claude-usage.json"
        reading = {"rate_limits": {"five_hour": {"used_percentage": used, "resets_at": reset}}}
    path.write_text(json.dumps({**reading, "seen_at": now - age}), encoding="utf-8")

    assert file_app.runner.quota_left(agent) == expected
    bridge = file_app.orchestration.bridge
    caps = register_worker(bridge, agent)
    denial, release = bridge.admit_colleague(agent, GO_MODEL if agent == "opencode" else "")
    release()
    worker = submit_worker(bridge, caps, "read_app", agent)
    if expected is None:
        stale = age in (16 * 60, 4 * 3600)
        reset = age in (60, 179 * 3600)  # fresh-but-reset and hu13-expired
        word = "stale" if stale else "window reset" if reset else "unknown"
        assert denial and word in denial and "unknown or below the floor" not in denial
        assert worker.outcome == HostOutcome.REFUSED and worker.queue_task_id is None
        assert "quota unavailable or unknown" in worker.reason and word in worker.reason
    else:
        assert denial is None
        assert worker.status == "queued"
