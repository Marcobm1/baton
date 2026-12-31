"""AO-12: "The lead may amend the plan" does something.

Hermetic like test_orchestration.py: the lead is a scripted prompt-only adapter and
the queue never starts an agent. A task fails when the test finishes its queue task
as failed (one attempt allowed), and the lead's amendment answer is scripted.
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from test_orchestration import Lead, approve, confirm, create, finish, make_app, plan_json
from townhall.workflow import TaskState, WorkflowState
from townhall.workflow_coordinator import WorkflowCoordinator
from townhall.workflow_lead import _parse_plan_payload, _plan_json
from townhall.workflow_store import EventKind

from baton import plan_amendment
from baton.notify import Notifier


class AmendingLead(Lead):
    """Answers the first plan and reviews like `Lead`; each amendment turn takes the next answer."""

    def __init__(self, answer: str):
        super().__init__(answer)
        self.amendments: list[str] = []
        self.during_amend = None

    def __call__(self, request):
        if request.phase == "lead_amend":
            self.requests.append(request)
            if self.during_amend is not None:
                self.during_amend()
            return self.amendments.pop(0)
        return super().__call__(request)

    @property
    def amend_turns(self):
        return [r for r in self.requests if r.phase == "lead_amend"]


def amendment(n: int, **extra) -> str:
    return plan_json(first_id=f"review-{n}", second_id=f"summarise-{n}",
                     rationale=f"Retry the review, take {n}.", **extra)


def setup(tmp_path, monkeypatch, *, replanning=True):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    svc = ctx.orchestration
    lead = AmendingLead(plan_json())
    from townhall import CallableAdapter
    svc._lead_adapters = lambda: CallableAdapter(lead, prompt_only=True)
    notices: list[dict] = []
    svc.on_amendment = notices.append
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    extra = {"max_attempts": "1"}
    if replanning:
        extra["allow_replanning"] = "1"
    approve(client, ctx, oid, **extra)
    view = svc.load(oid)
    assert view.state == WorkflowState.ACTIVE and view.mandate.allowed_replanning is replanning
    return ctx, client, oid, lead, notices


def notes(ctx, oid, key):
    return [ev for ev in ctx.orchestration.journal.events(oid)
            if ev.kind == EventKind.NOTE and ev.payload.get(key)]


def test_a_failed_task_gets_revision_2_from_the_lead(tmp_path, monkeypatch):
    ctx, client, oid, lead, notices = setup(tmp_path, monkeypatch)
    lead.amendments.append(amendment(2))
    finish(ctx, oid, status="failed")

    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.ACTIVE and view.plan_revision == 2
    assert view.plan.parent_revision == 1 and view.plan.proposer_id == "claude-code"
    # The lead left out the failed task; Huo kept it, as Town Hall requires.
    assert [t.task_id for t in view.plan.tasks] == ["review", "review-2", "summarise-2"]
    assert view.task_states["review"] == TaskState.FAILED
    assert len(lead.amend_turns) == 1
    # The new first task is on the queue under the same mandate.
    assert any(t.policy_key == f"{oid}:review-2:1" for t in ctx.store.all())

    # The lead was shown the plan in its own shape and the results, all fenced as data.
    prompt = lead.amend_turns[0].user_prompt
    assert '<<<UNTRUSTED_DATA source="context">>>' in prompt
    assert "Task(s) review of plan revision 1 ended failed" in prompt
    assert '"task_id":"summarise"' in prompt and "<<<RESULTS>>>" in prompt
    assert "- review: failed" in prompt and "attempt 1: failed" in prompt
    assert "revision 2 of at most 3" in prompt

    installs = [ev for ev in ctx.orchestration.journal.events(oid) if ev.kind == EventKind.PLAN_INSTALLED]
    assert installs[-1].actor_id == "claude-code"
    assert installs[-1].reason.startswith("Lead proposed revision 2: Retry the review, take 2.")
    marker = notes(ctx, oid, plan_amendment.MARKER)
    assert len(marker) == 1 and marker[0].payload[plan_amendment.MARKER]["failed"] == ["review"]

    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    assert snap["amendment"]["outcome"] == "installed" and snap["plan"]["revision"] == 2
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Lead proposed revision 2: Retry the review, take 2." in html and 'id="orch-amendment"' in html

    assert len(notices) == 1 and notices[0]["outcome"] == "installed" and notices[0]["revision"] == 2
    assert notices[0]["repo"] == "u/demo"

    # The kept failed task never asks again; the new plan runs to the end.
    finish(ctx, oid)
    finish(ctx, oid)
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.COMPLETED and len(lead.amend_turns) == 1


def test_an_amendment_that_widens_a_grant_is_refused_and_recorded(tmp_path, monkeypatch):
    ctx, client, oid, lead, notices = setup(tmp_path, monkeypatch)
    lead.amendments.append(amendment(2, write=True))
    finish(ctx, oid, status="failed")

    view = ctx.orchestration.load(oid)
    assert view.plan_revision == 1
    assert view.state == WorkflowState.FAILED              # then it ends as it would have
    rejected = notes(ctx, oid, "rejected_proposal")
    assert len(rejected) == 1 and rejected[0].payload["rejected_proposal"] == "plan_amendment"
    assert "Capability not granted" in rejected[0].reason
    marker = notes(ctx, oid, plan_amendment.MARKER)
    assert [m.payload[plan_amendment.MARKER]["outcome"] for m in marker] == ["refused"]
    assert "Huo refused the lead's revision 2" in marker[0].reason
    assert len(notices) == 1 and notices[0]["outcome"] == "refused"
    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    assert snap["amendment"]["outcome"] == "refused" and snap["error"] == ""


def test_no_revision_past_the_cap(tmp_path, monkeypatch):
    ctx, _, oid, lead, notices = setup(tmp_path, monkeypatch)
    lead.amendments += [amendment(2), amendment(3)]
    finish(ctx, oid, status="failed")
    assert ctx.orchestration.load(oid).plan_revision == 2
    finish(ctx, oid, status="failed")
    view = ctx.orchestration.load(oid)
    assert view.plan_revision == 3 and view.mandate.limits.max_plan_revisions == 3
    finish(ctx, oid, status="failed")

    view = ctx.orchestration.load(oid)
    assert view.plan_revision == 3 and view.state == WorkflowState.FAILED
    assert len(lead.amend_turns) == 2                      # no third turn
    outcomes = [m.payload[plan_amendment.MARKER]["outcome"] for m in notes(ctx, oid, plan_amendment.MARKER)]
    assert outcomes == ["installed", "installed", "skipped"]
    assert [n["outcome"] for n in notices] == ["installed", "installed"]


def test_with_the_box_off_there_is_no_turn(tmp_path, monkeypatch):
    ctx, _, oid, lead, notices = setup(tmp_path, monkeypatch, replanning=False)
    finish(ctx, oid, status="failed")
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.FAILED and view.plan_revision == 1
    assert not lead.amend_turns and not notices
    assert not notes(ctx, oid, plan_amendment.MARKER)


def test_a_lead_answer_that_is_not_a_plan_ends_the_turn(tmp_path, monkeypatch):
    ctx, _, oid, lead, notices = setup(tmp_path, monkeypatch)
    lead.amendments.append("I would rather not.")
    finish(ctx, oid, status="failed")
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.FAILED and len(lead.amend_turns) == 1
    assert [n["outcome"] for n in notices] == ["refused"]


def test_the_lead_may_keep_the_plan(tmp_path, monkeypatch):
    ctx, _, oid, lead, notices = setup(tmp_path, monkeypatch)
    lead.amendments.append(json.dumps(json.loads(plan_json()) | {"rationale": "Nothing else can reach it."}))
    finish(ctx, oid, status="failed")
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.FAILED and view.plan_revision == 1
    assert [n["outcome"] for n in notices] == ["declined"]
    assert "Nothing else can reach it." in notices[0]["reason"]


def test_stop_during_the_lead_turn_works_as_before(tmp_path, monkeypatch):
    ctx, _, oid, lead, notices = setup(tmp_path, monkeypatch)
    lead.amendments.append(amendment(2))
    # The owner presses Stop while the lead is still answering: the turn holds no lock.
    lead.during_amend = lambda: ctx.orchestration.stop(oid)
    finish(ctx, oid, status="failed")
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.CANCELLED and view.plan_revision == 1
    outcomes = [m.payload[plan_amendment.MARKER]["outcome"] for m in notes(ctx, oid, plan_amendment.MARKER)]
    assert outcomes == ["moved_on"] and not notices


def test_the_plan_the_lead_is_shown_parses_back_to_the_same_tasks(tmp_path, monkeypatch):
    ctx, _, oid, _, _ = setup(tmp_path, monkeypatch)
    view = ctx.orchestration.load(oid)
    data = json.loads(_plan_json(view.plan)) | {"rationale": "Same."}
    plan, _ = _parse_plan_payload(data, objective=view.objective, proposer_id="claude-code", revision=2,
                                  parent_revision=1, lead_epoch=1)
    assert plan.tasks == view.plan.tasks and plan.completion == view.plan.completion
    assert plan_amendment.is_unchanged(plan, view)


def test_the_hold_still_overrides_town_halls_step():
    # HoldingCoordinator overrides this private method; a Town Hall update that renames it fails here.
    assert callable(getattr(WorkflowCoordinator, "_step", None))


def test_the_phone_line_in_both_languages():
    info = {"objective_id": "o1", "goal": "Review the app", "lead": "claude-code", "revision": 2,
            "outcome": "installed", "reason": "Lead proposed revision 2: narrower review."}
    title, body = Notifier(lang="en").format_plan_amendment(info)
    assert "Plan amended" in title and "installed revision 2" in body and "/townhall/orchestrations/o1" in body
    title, body = Notifier(lang="es").format_plan_amendment(info | {"outcome": "refused"})
    assert "Plan sin corregir" in title and "no hay revisión 2 (refused)" in body
