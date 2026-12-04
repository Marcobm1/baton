"""GN-125: the owner can ask the lead for a new plan after Huo refused the mandate.

Hermetic like test_orchestration.py: the lead is a scripted prompt-only adapter. HU-05's
case: plan v1 asks for a check the owner never set up, the mandate is refused, and the
only way out used to be registering the objective again. (HU-05's plan asked for
`run_check ./`; since Town Hall 78a923e a path scope is refused when the plan is drafted,
so the mandate-level case is a well-formed name missing from `named-checks.json`.)
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from test_orchestration import REPO, approve, confirm, create, make_app, plan_json
from townhall.workflow import WorkflowState
from townhall.workflow_store import EventKind

from baton.orchestration import OWNER_ID


def with_check(raw: str, scope: str = "unit-tests") -> str:
    plan = json.loads(raw)
    for task in plan["tasks"]:
        task["capabilities"].append({"operation": "run_check", "resource": {"kind": "repository", "key": REPO},
                                     "scope": scope})
    return json.dumps(plan)


def refused_mandate(tmp_path, monkeypatch, *, lang="en"):
    """An objective whose plan v1 asks for `run_check unit-tests` (not set up) and whose mandate Huo refused."""
    app, lead = make_app(tmp_path, monkeypatch, answer=with_check(plan_json(rationale="First try.")), lang=lang)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    assert ctx.orchestration.load(oid).mandate is None
    return ctx, client, oid, lead


def ask_again(ctx, client, oid):
    res = client.post(f"/townhall/orchestrations/{oid}/new-plan", data={"csrf": ctx.csrf_token})
    assert res.status_code == 303
    return res


def test_the_refusal_stays_next_to_the_plan_with_the_button_to_ask_again(tmp_path, monkeypatch):
    ctx, client, oid, _ = refused_mandate(tmp_path, monkeypatch)
    notes = [ev for ev in ctx.orchestration.journal.events(oid) if ev.payload.get("mandate_refused")]
    assert len(notes) == 1 and "Unknown named check" in notes[0].reason

    # Not a flash message: it is still there after a reload, in the card that holds the plan's grants.
    for _ in range(2):
        html = client.get(f"/townhall/orchestrations/{oid}").text
        card = html[html.index("Approve the mandate"):]
        assert "Huo refused the mandate:" in card and "Unknown named check" in card
        assert "Ask the lead for a new plan" in card
    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    assert "Unknown named check" in snap["mandate_refusal"] and snap["actions"]["replan"] is True


def test_a_new_plan_replaces_the_refused_one_as_revision_2_under_the_owner(tmp_path, monkeypatch):
    ctx, client, oid, lead = refused_mandate(tmp_path, monkeypatch)
    lead.answer = plan_json(rationale="No checks this time.", instruction="Read src/app.py only.")
    ask_again(ctx, client, oid)

    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.PLANNING and view.mandate is None
    assert view.plan_revision == 2 and view.plan.parent_revision == 1
    # The lead reused "review" and "summarise" for different work: Town Hall needs fresh IDs.
    ids = [t.task_id for t in view.plan.tasks]
    assert ids == ["review-r2", "summarise-r2"]
    assert view.plan.tasks[1].depends_on == ("review-r2",)
    assert view.plan.completion[0].outputs[0].task_id == "summarise-r2"
    assert not any(c.operation.value == "run_check" for t in view.plan.tasks for c in t.capabilities)

    installs = [ev for ev in ctx.orchestration.journal.events(oid) if ev.kind == EventKind.PLAN_INSTALLED]
    assert [ev.actor_id for ev in installs] == ["claude-code", OWNER_ID]
    assert "Owner asked for a new plan" in installs[1].reason and "No checks this time." in installs[1].reason

    # The lead was told why: the refusal, as data, and what it asked for before.
    prompt = [r for r in lead.requests if r.phase == "lead_plan"][-1].user_prompt
    assert "<<<MANDATE_REFUSAL>>>" in prompt and "Unknown named check" in prompt
    assert "run_check unit-tests" in prompt

    # The old refusal belongs to the old plan: the page no longer shows it, and the mandate can be approved.
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "orch-mandate-refusal" not in html and "review-r2" in html
    approve(client, ctx, oid)
    assert ctx.orchestration.load(oid).mandate is not None


def test_the_new_plan_goes_through_the_same_validation(tmp_path, monkeypatch):
    ctx, client, oid, lead = refused_mandate(tmp_path, monkeypatch)
    lead.answer = "I would rather not."
    ask_again(ctx, client, oid)

    view = ctx.orchestration.load(oid)
    assert view.plan_revision == 1                     # the old plan stands
    assert len([r for r in lead.requests if r.phase == "lead_plan"]) == 3   # 1 + the two attempts (GN-124)
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "The lead could not draft a plan" in html and "Ask the lead for a new plan" in html


def test_asking_for_a_new_plan_needs_the_owner_and_a_plan_without_a_mandate(tmp_path, monkeypatch):
    ctx, client, oid, lead = refused_mandate(tmp_path, monkeypatch)
    url = f"/townhall/orchestrations/{oid}/new-plan"
    before = ctx.orchestration.load(oid).sequence
    assert client.post(url, data={"csrf": "wrong"}).status_code == 403
    assert client.post(url, data={"csrf": ctx.csrf_token},
                       headers={"origin": "https://evil.example"}).status_code == 403
    assert ctx.orchestration.load(oid).sequence == before

    # Once a mandate exists the plan is no longer the owner's to swap this way.
    lead.answer = plan_json(rationale="Fine.")
    ask_again(ctx, client, oid)
    approve(client, ctx, oid)
    assert ctx.orchestration.load(oid).mandate is not None
    seq = ctx.orchestration.load(oid).sequence
    html = client.get(client.post(url, data={"csrf": ctx.csrf_token}).headers["location"]).text
    assert "while the plan waits for a mandate" in html
    assert ctx.orchestration.load(oid).plan_revision == 2
    assert ctx.orchestration.load(oid).sequence >= seq


def test_no_button_before_a_plan_exists(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    assert snap["actions"]["replan"] is False
    res = client.post(f"/townhall/orchestrations/{oid}/new-plan", data={"csrf": ctx.csrf_token})
    assert "while the plan waits for a mandate" in client.get(res.headers["location"]).text


def test_the_refusal_and_the_button_are_in_spanish(tmp_path, monkeypatch):
    ctx, client, oid, _ = refused_mandate(tmp_path, monkeypatch, lang="es")
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Huo rechazó el mandato:" in html and "Pedir un plan nuevo al líder" in html
