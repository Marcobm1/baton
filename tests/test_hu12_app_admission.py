"""HU-12: exercise the application's live quota lookup with synthetic readings."""

import time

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
def admission_app(tmp_path, monkeypatch):
    folder = tmp_path / "briefs"
    (folder / "src").mkdir(parents=True)
    (folder / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    windows = [
        {"provider": "claude", "kind": "5h", "left": 80},
        {"provider": "opencode", "kind": "week", "left": 99},
    ]
    monkeypatch.setattr(web.quotas, "all_windows", lambda data_dir, codex_home: windows)
    # Simulate installed sandboxes and keep admitted workers queued. Both quota
    # checks and the application's callback stay wired as in production.
    monkeypatch.setattr(workflow_bridge, "sandbox_setup", lambda agent, image: [])
    ctx = web.create_app(Settings(
        data_dir=tmp_path / "data", codex_home=tmp_path / "codex",
        work_folders=[("Briefs", str(folder))], self_update=False,
    )).state.ctx
    ctx.runner.set_overheated(True)  # Pause launches while exercising real queue admission.
    return ctx, windows


def register_opencode_worker(bridge):
    caps = (Capability(Operation.READ_ARTIFACT, FOLDER_RES, "src/"),)
    bridge.register_mandate(_make_mandate(
        bridge.clock, caps, providers=(ProviderEligibility("worker", "opencode", ("public",)),),
        cost={"quota_percent:opencode": 20},
    ), registered_by=OWNER)
    return caps


def submit_opencode_worker(bridge, caps, task_id):
    return bridge.submit_attempt(
        _attempt_request(task_id, worker_id="opencode"),
        Task(objective_id=OBJECTIVE, task_id=task_id, instruction="Read src/app.py and report what it does.",
             outputs=(Output("report"),), capabilities=caps,
             criteria=(TaskCriterion("explained", "Explain what the script prints.", "report"),)),
        model=GO_MODEL,
    )


@pytest.mark.parametrize(("left", "colleague_reason", "worker_reason"), [
    pytest.param(80, None, None, id="known"),
    pytest.param(None, "unknown or below the floor", "quota unavailable or unknown", id="missing-five-hour-window"),
    pytest.param(24, "unknown or below the floor", "quota unavailable or unknown", id="below-floor"),
    pytest.param(27, "Not enough quota", "Not enough quota", id="above-floor-but-short-of-quote"),
])
def test_app_admits_opencode_workers_and_colleagues_from_the_go_window(
    admission_app, left, colleague_reason, worker_reason,
):
    ctx, windows = admission_app
    if left is not None:
        windows.append({"provider": "opencode", "kind": "5h", "left": left})
    assert ctx.runner.quota_left("opencode") == left
    bridge = ctx.orchestration.bridge
    caps = register_opencode_worker(bridge)
    denial, release = bridge.admit_colleague("opencode")
    release()
    worker = submit_opencode_worker(bridge, caps, "read_app")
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
    windows.append({"provider": "opencode", "kind": "5h", "left": 31})
    bridge = ctx.orchestration.bridge
    caps = register_opencode_worker(bridge)
    denial, release = bridge.admit_colleague("opencode")
    assert denial is None
    try:
        blocked = submit_opencode_worker(bridge, caps, "first")
        assert blocked.outcome == HostOutcome.REFUSED and "3% held" in blocked.reason
    finally:
        release()

    worker = submit_opencode_worker(bridge, caps, "second")
    assert worker.status == "queued"
    denial, release = bridge.admit_colleague("opencode")
    release()
    assert denial and "4% held" in denial


def test_locked_app_admits_claude_worker_and_independent_opencode_reviewer(admission_app, monkeypatch):
    ctx, windows = admission_app
    windows.append({"provider": "opencode", "kind": "5h", "left": 80})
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
