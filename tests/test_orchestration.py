"""HU-03: Town Hall orchestration interface in Huo.

Hermetic: no Docker, no signed-in CLI. The lead is a scripted read-only adapter,
the policy bridge is Huo's real one (HU-01) with injected provider signals, and
the queue never starts an agent (`dispatch` is a no-op); a test finishes a queue
task by hand and lets the bridge and coordinator reconcile it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from townhall import CallableAdapter
from townhall.workflow import HandoffDecision, WorkflowState

from baton import github, web
from baton.config import Settings
from baton.orchestration import OWNER_ID
from browser_proxy import serve_from

REPO = "u/demo"


def _git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    for args in (
        ["init", "-q", "-b", "main"],
        ["config", "user.name", "Test"],
        ["config", "user.email", "test@example.com"],
        ["config", "commit.gpgsign", "false"],
    ):
        subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)
    (path / "src").mkdir(exist_ok=True)
    (path / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "commit", "-qm", "init"], check=True, capture_output=True)
    return path


def plan_json(*, kind="repository", key=REPO, write=False, instruction="Review src/app.py.",
              rationale="Two small read-only steps.", first_id="review", second_id="summarise",
              scope="src/") -> str:
    res = {"kind": kind, "key": key}
    caps = [{"operation": "read_artifact", "resource": res, "scope": scope}]
    if write:
        caps.append({"operation": "write_artifact", "resource": res, "scope": scope})
    return json.dumps({
        "rationale": rationale,
        "tasks": [
            {"task_id": first_id, "instruction": instruction, "depends_on": [], "capabilities": caps,
             "outputs": [{"output_id": "notes"}],
             "criteria": [{"criterion_id": "ok", "verify": "Notes exist.", "output_id": "notes"}]},
            {"task_id": second_id, "instruction": "Summarise the review.", "depends_on": [first_id],
             "capabilities": caps[:1], "outputs": [{"output_id": "summary"}],
             "criteria": [{"criterion_id": "ok", "verify": "Summary exists.", "output_id": "summary"}]},
        ],
        "completion": [{"criterion_id": "c1", "outputs": [{"task_id": second_id, "output_id": "summary"}]}],
    })


class Lead:
    """Scripted read-only colleague: records each prompt and answers with a plan, or,
    as the AI-02 reviewer (HU-08), with findings that cite the evidence it was shown."""

    def __init__(self, answer: str):
        self.answer = answer
        self.requests = []
        self.review_passes = True

    def __call__(self, request):
        self.requests.append(request)
        if request.phase == "review_result":
            criteria = sorted(set(re.findall(r'"criterion_id": "([^"]+)"', request.user_prompt)))
            cited = sorted(set(re.findall(r'"evidence_id": "(ev:[^"]+)"', request.user_prompt)))
            return json.dumps({"summary": "Checked against the host evidence.", "findings": [
                {"criterion_id": c, "passed": self.review_passes, "evidence_ids": cited, "summary": "ok"}
                for c in criteria]})
        return self.answer

    @property
    def reviews(self):
        return [r for r in self.requests if r.phase == "review_result"]


def make_app(tmp_path, monkeypatch, *, access_key="", lang="en", answer=None, allow_writes=False,
             ready=True, work_folder=False):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "catalog", lambda agent: {})
    monkeypatch.setattr(web, "opencode_models", lambda: [])
    repo = _git_repo(tmp_path / "repo")
    folders = []
    if work_folder:
        brief = tmp_path / "briefs"
        (brief / "drafts").mkdir(parents=True)
        (brief / "drafts" / "intro.md").write_text("# Intro\n", encoding="utf-8")
        folders = [("Briefs", str(brief))]
    app = web.create_app(Settings(
        data_dir=tmp_path / "data", lang=lang, self_update=False, access_key=access_key,
        work_folders=folders, orchestration_writes=allow_writes,
    ))
    ctx = app.state.ctx
    ctx.runner.repos.all = lambda: {REPO: repo}
    ctx.runner.repos.get = lambda key: repo if key == REPO else None
    ctx.runner.agents_available = lambda: {"claude-code": "", "codex": "", "gemini": "", "opencode": ""}
    ctx.runner.dispatch = lambda: None          # queue tasks stay queued; no agent ever starts
    svc = ctx.orchestration
    svc._spawn = lambda fn: fn()                # background work runs inline in tests
    lead = Lead(answer if answer is not None else plan_json())
    # A trusted test callback with no files or tools: Town Hall's prompt-only contract (HU-07).
    svc._lead_adapters = lambda: CallableAdapter(lead, prompt_only=True)
    bridge = svc.bridge
    bridge.automation_allowed = lambda agent: agent != "gemini"
    # These flows use Codex as the independent reviewer; the HU-10 rule that refuses
    # providers without an enforced turn cap is tested in test_hu10_limits.py.
    bridge.turn_capped = lambda agent: True
    bridge.sandbox_ready = lambda agent: ready
    bridge.quota_available = lambda agent: ready
    bridge.quota_left = lambda agent: 90.0 if ready else None   # % of the 5 h window left
    return app, lead


def create(client, ctx, goal="Review the app", criteria="Summary written", workspace=REPO):
    res = client.post("/townhall/orchestrations", data={
        "csrf": ctx.csrf_token, "goal": goal, "criteria": criteria, "workspace": workspace,
    })
    assert res.status_code == 303, res.text
    return res.headers["location"].rsplit("/", 1)[-1]


def confirm(client, ctx, oid, lead="claude-code"):
    rec = ctx.orchestration.load(oid).lead_recommendation
    res = client.post(f"/townhall/orchestrations/{oid}/lead", data={
        "csrf": ctx.csrf_token, "recommendation": rec.recommendation_id, "lead": lead,
    })
    assert res.status_code == 303


def approve(client, ctx, oid, **extra):
    view = ctx.orchestration.load(oid)
    data = {"csrf": ctx.csrf_token, "plan_revision": view.plan_revision, "worker": "claude-code",
            "leads": ["claude-code", "codex"], "approve": "1", "max_turns": "10", "budget": "100"}
    data.update(extra)
    res = client.post(f"/townhall/orchestrations/{oid}/mandate", data=data)
    assert res.status_code == 303
    return res


def finish(ctx, oid, status="done", pr_url="", report="Notes written for every criterion.", verify=True):
    """Finish the queued task of the objective by hand, as the runner would: Check 6
    records the worker's report as evidence (HU-08), then the queue task ends."""
    store = ctx.store
    task = next(t for t in store.all() if t.policy_key.startswith(oid + ":") and t.status == "queued")
    if verify and status == "done":
        ok, reason = ctx.orchestration.bridge.verify_completion(
            task, changed_paths=[], deleted_paths=[], report=report)
        assert ok, reason
    task.status = status
    task.pr_url = pr_url
    store.save(task)
    ctx.orchestration.bridge.reconcile_task(task)
    ctx.orchestration.on_task_finished(task)   # the runner hook reconciles the journal
    return task


def test_full_flow_lead_plan_mandate_dag_evidence_and_completion(tmp_path, monkeypatch):
    app, lead = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)

    page = client.get("/townhall")
    assert page.status_code == 200 and 'id="orchestrations"' in page.text
    assert f'value="{REPO}"' in page.text

    oid = create(client, ctx)
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.NEW
    # Gemini's automation is off, so it is skipped; the first eligible colleague is recommended.
    assert view.lead_recommendation.lead_id == "claude-code"
    assert "gemini" not in view.lead_recommendation.candidates
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Confirm the lead" in html and "Review the app" in html

    confirm(client, ctx, oid)
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.PLANNING and view.plan is not None
    assert view.active_lead_id == "claude-code" and view.active_lead_epoch == 1
    assert lead.requests and lead.requests[0].phase == "lead_plan"
    # HU-07/HU-08: the lead gets no path at all, only host-made text snapshots.
    assert lead.requests[0].workspace == ""
    assert '"path": "src/app.py"' in lead.requests[0].user_prompt
    assert "print('hi')" in lead.requests[0].user_prompt

    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Approve the mandate" in html
    assert 'data-orch-node="review"' in html and 'data-orch-node="summarise"' in html
    assert "data-deps='[\"review\"]'" in html
    assert "read_artifact src/" in html
    assert "Two small read-only steps." in html

    approve(client, ctx, oid)
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.ACTIVE and view.mandate is not None
    host = ctx.orchestration.bridge.get_mandate(oid)
    assert host is not None and host.active_epoch == 1 and not host.revoked
    queued = [t for t in ctx.store.all() if t.policy_key.startswith(oid + ":")]
    assert len(queued) == 1 and queued[0].policy_key == f"{oid}:review:1"
    assert queued[0].agent == "claude-code" and queued[0].status == "queued"

    first = finish(ctx, oid)
    view = ctx.orchestration.load(oid)
    assert view.task_states["review"].value == "accepted"
    # AI-02 on the normal path: an independent colleague (not the worker) reviewed it.
    review = lead.reviews[0]
    assert review.participant.id == "codex" and review.workspace == ""
    assert "Notes written for every criterion." in review.user_prompt
    second = [t for t in ctx.store.all() if t.policy_key == f"{oid}:summarise:1"]
    assert len(second) == 1
    finish(ctx, oid, pr_url="https://github.com/u/demo/pull/7")
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.COMPLETED

    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    assert snap["state"] == "completed" and snap["closed"] is True
    tasks = {t["id"]: t for t in snap["plan"]["tasks"]}
    assert tasks["review"]["layer"] == 0 and tasks["summarise"]["layer"] == 1
    assert tasks["review"]["attempts"][0]["job_id"] == first.id
    pr = next(e for e in tasks["summarise"]["attempts"][0]["evidence"] if e["kind"] == "pull_request")
    assert pr["safe_url"] == "https://github.com/u/demo/pull/7"
    assert tasks["review"]["attempts"][0]["review"]["accepted"] is True
    assert not snap["actions"]["stop"]

    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert f'href="/tasks/{first.id}"' in html
    assert 'href="https://github.com/u/demo/pull/7"' in html
    assert "Approve the mandate" not in html
    live = client.get(f"/townhall/orchestrations/{oid}/live").text
    assert 'class="orch-live-body"' in live and "<html" not in live
    listing = client.get("/api/townhall/orchestrations").json()["objectives"]
    assert listing[0]["id"] == oid and listing[0]["state"] == "completed"
    # Never auto-merged: a policy task carries no merge.
    assert all(not t.merged for t in ctx.store.all())


def test_pages_api_and_stream_need_the_access_key(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch, access_key="top-secret-key")
    client = TestClient(app, follow_redirects=False)
    for url in ("/townhall/orchestrations/abc", "/townhall/orchestrations/abc/live"):
        res = client.get(url)
        assert res.status_code == 303 and res.headers["location"].startswith("/login")
    for url in ("/api/townhall/orchestrations", "/api/townhall/orchestrations/abc",
                "/api/townhall/orchestrations/abc/events"):
        assert client.get(url).status_code == 401
    res = client.post("/townhall/orchestrations", data={"csrf": app.state.ctx.csrf_token, "goal": "x",
                                                        "criteria": "y", "workspace": REPO})
    assert res.status_code in (303, 401)
    assert app.state.ctx.orchestration.list_objectives() == []


def test_every_decision_checks_csrf_and_origin(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    assert client.post("/townhall/orchestrations", data={
        "csrf": "wrong", "goal": "x", "criteria": "y", "workspace": REPO}).status_code == 403
    oid = create(client, ctx)
    before = ctx.orchestration.load(oid).sequence
    rec = ctx.orchestration.load(oid).lead_recommendation.recommendation_id
    posts = {
        "lead": {"recommendation": rec, "lead": "claude-code"},
        "recommend": {}, "plan": {}, "new-plan": {}, "mandate": {"approve": "1"}, "attempt": {"attempt": "x#1"},
        "override": {"lead": "codex"}, "resume": {}, "stop": {},
    }
    for action, data in posts.items():
        url = f"/townhall/orchestrations/{oid}/{action}"
        assert client.post(url, data={"csrf": "wrong", **data}).status_code == 403, action
        assert client.post(url, data={"csrf": "", **data}).status_code == 403, action
        cross = client.post(url, data={"csrf": ctx.csrf_token, **data},
                            headers={"origin": "https://evil.example"})
        assert cross.status_code == 403, action
    assert ctx.orchestration.load(oid).sequence == before
    # Workspaces come from Huo's own list, never a path from the browser.
    assert client.post("/townhall/orchestrations", data={
        "csrf": ctx.csrf_token, "goal": "x", "criteria": "y", "workspace": "../../etc"}).status_code == 400


def test_model_and_owner_text_is_escaped_everywhere(tmp_path, monkeypatch):
    evil = "<script>alert(1)</script>"
    answer = plan_json(instruction="<img src=x onerror=alert(2)>", rationale="</script><script>alert(3)</script>",
                       first_id="a'><svg onload=alert(4)>")
    app, _ = make_app(tmp_path, monkeypatch, answer=answer)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx, goal=evil, criteria="<b onmouseover=alert(5)>done</b>")
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    finish(ctx, oid, pr_url="javascript:alert(6)")

    for url in (f"/townhall/orchestrations/{oid}", f"/townhall/orchestrations/{oid}/live", "/townhall"):
        html = client.get(url).text
        assert "<script>alert" not in html, url
        assert "<img src=x" not in html and "<svg onload" not in html and "<b onmouseover" not in html, url
        assert 'href="javascript:' not in html, url
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;img src=x onerror=alert(2)&gt;" in html
    # A task ID inside the JSON data attribute cannot close the attribute.
    assert "data-deps='[\"a\\u0027\\u003e\\u003csvg onload=alert(4)\\u003e\"]'" in html
    # The JSON API is JSON, not HTML.
    api = client.get(f"/api/townhall/orchestrations/{oid}")
    assert api.headers["content-type"].startswith("application/json")
    assert api.json()["goal"] == evil
    attempts = api.json()["plan"]["tasks"][0]["attempts"]
    pr = next(e for e in attempts[0]["evidence"] if e["kind"] == "pull_request")
    assert pr["safe_url"] == ""
    # The script only ever swaps in server-rendered HTML and uses textContent for its own text.
    js = (Path(web.__file__).parent / "static" / "orchestration.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "eval(" not in js


def test_event_stream_ids_resume_and_end(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    client.post(f"/townhall/orchestrations/{oid}/stop", data={"csrf": ctx.csrf_token})
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.CANCELLED
    total = view.sequence

    with client.stream("GET", f"/api/townhall/orchestrations/{oid}/events") as res:
        assert res.headers["content-type"].startswith("text/event-stream")
        assert res.headers["cache-control"] == "no-cache"
        text = "".join(res.iter_text())
    ids = [int(m) for m in re.findall(r"^id: (\d+)$", text, re.M)]
    assert ids == list(range(1, total + 1))
    assert "event: journal" in text and text.rstrip().endswith('data: {"state": "cancelled"}')
    first = json.loads(re.search(r"^data: (\{.*\})$", text, re.M).group(1))
    assert first["kind"] == "objective_registered" and first["actor"] == OWNER_ID

    with client.stream("GET", f"/api/townhall/orchestrations/{oid}/events",
                       headers={"Last-Event-ID": str(total - 1)}) as res:
        resumed = "".join(res.iter_text())
    assert re.findall(r"^id: (\d+)$", resumed, re.M) == [str(total)]
    with client.stream("GET", f"/api/townhall/orchestrations/{oid}/events?after={total}") as res:
        tail = "".join(res.iter_text())
    assert "id:" not in tail and "event: end" in tail
    assert client.get("/api/townhall/orchestrations/nope/events").status_code == 404


def test_live_stream_follows_a_running_objective(tmp_path, monkeypatch):
    from baton.routes import orchestration as routes

    monkeypatch.setattr(routes, "SSE_POLL", 0.01)
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    start = ctx.orchestration.load(oid).sequence
    with client.stream("GET", f"/api/townhall/orchestrations/{oid}/events?after={start}") as res:
        finish(ctx, oid)
        finish(ctx, oid)
        text = "".join(res.iter_text())   # ends by itself once the objective completes
    assert "event: end" in text
    ids = [int(m) for m in re.findall(r"^id: (\d+)$", text, re.M)]
    assert ids and ids[0] == start + 1 and ids == sorted(ids)


def test_writes_stay_locked_until_the_audit(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch, answer=plan_json(write=True))
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Writes stay locked until the HU-04 audit" in html
    assert 'action="/townhall/orchestrations/%s/mandate"' % oid not in html
    approve(client, ctx, oid)
    assert ctx.orchestration.load(oid).mandate is None
    assert ctx.orchestration.bridge.get_mandate(oid) is None
    assert "Writes stay locked" in client.get(f"/townhall/orchestrations/{oid}").text

    app2, _ = make_app(tmp_path / "w", monkeypatch, answer=plan_json(write=True), allow_writes=True)
    ctx2 = app2.state.ctx
    client2 = TestClient(app2, follow_redirects=False)
    oid2 = create(client2, ctx2)
    confirm(client2, ctx2, oid2)
    approve(client2, ctx2, oid2)
    assert ctx2.orchestration.load(oid2).state == WorkflowState.ACTIVE


def test_a_stale_or_unticked_approval_is_refused(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid, approve="")
    approve(client, ctx, oid, plan_revision="7")
    approve(client, ctx, oid, worker="gemini")
    assert ctx.orchestration.load(oid).mandate is None
    page = client.get(f"/townhall/orchestrations/{oid}").text
    assert 'role="alert"' in page


def test_each_attempt_can_wait_for_the_owner(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid, review_each_attempt="1")
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.PAUSED and view.pending_gate is not None
    assert not [t for t in ctx.store.all() if t.policy_key.startswith(oid)]
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Approve this attempt" in html
    client.post(f"/townhall/orchestrations/{oid}/attempt", data={"csrf": ctx.csrf_token, "attempt": "review#9"})
    assert ctx.orchestration.load(oid).state == WorkflowState.PAUSED
    client.post(f"/townhall/orchestrations/{oid}/attempt", data={"csrf": ctx.csrf_token, "attempt": "review#1"})
    assert ctx.orchestration.load(oid).state == WorkflowState.ACTIVE
    assert [t.policy_key for t in ctx.store.all()] == [f"{oid}:review:1"]


def test_override_moves_the_host_fence_and_stop_revokes_and_cancels(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Override the lead" in html and 'value="codex"' in html

    client.post(f"/townhall/orchestrations/{oid}/override",
                data={"csrf": ctx.csrf_token, "lead": "gemini", "reason": "try"})
    assert ctx.orchestration.load(oid).active_lead_id == "claude-code"   # not in the mandate
    client.post(f"/townhall/orchestrations/{oid}/override",
                data={"csrf": ctx.csrf_token, "lead": "codex", "reason": "Second opinion"})
    view = ctx.orchestration.load(oid)
    assert view.active_lead_id == "codex" and view.active_lead_epoch == 2
    assert ctx.orchestration.bridge.get_mandate(oid).active_epoch == 2

    queued = next(t for t in ctx.store.all() if t.policy_key.startswith(oid))
    assert queued.status == "queued"
    client.post(f"/townhall/orchestrations/{oid}/stop", data={"csrf": ctx.csrf_token})
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.CANCELLED
    assert ctx.orchestration.bridge.get_mandate(oid).revoked
    assert ctx.store.get(queued.id).status == "cancelled"
    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    assert snap["mandate"]["revoked"] and not snap["actions"]["stop"] and not snap["actions"]["override"]


def test_agreed_handoffs_show_and_move_the_host_epoch(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    svc = ctx.orchestration
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    coordinator = svc._coordinator(oid)
    expires = (svc.clock() + timedelta(minutes=5)).isoformat()
    view = coordinator.offer_handoff(oid, "codex", outgoing_lead_id="claude-code",
                                     reason="Codex knows the tests", expires_at=expires)
    offer = next(iter(view.handoffs.values())).offer
    coordinator.respond_to_handoff(HandoffDecision(offer.offer_id, oid, "codex", True, view.sequence, "Agreed"))
    svc.advance(oid)
    assert svc.bridge.get_mandate(oid).active_epoch == 2
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Codex knows the tests" in html and "Claude Code → Codex" in html
    handoff = client.get(f"/api/townhall/orchestrations/{oid}").json()["handoffs"][0]
    assert handoff["outcome"] == "accepted" and handoff["new_epoch"] == 2


def test_no_eligible_lead_says_why_and_can_try_again(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch, ready=False)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "No colleague can lead right now" in html and "No eligible lead candidate" in html
    assert "Recommend a lead again" in html
    ctx.orchestration.bridge.sandbox_ready = lambda agent: True
    ctx.orchestration.bridge.quota_available = lambda agent: True
    client.post(f"/townhall/orchestrations/{oid}/recommend", data={"csrf": ctx.csrf_token})
    assert ctx.orchestration.load(oid).lead_recommendation is not None
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert 'class="orch-error' not in html and "Confirm the lead" in html   # the journal keeps the old reason


def test_a_failed_plan_is_reported_and_can_be_asked_again(tmp_path, monkeypatch):
    app, lead = make_app(tmp_path, monkeypatch, answer="I would rather not.")
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "The lead could not draft a plan" in html and "Ask the lead for a plan again" in html
    lead.answer = plan_json()
    client.post(f"/townhall/orchestrations/{oid}/plan", data={"csrf": ctx.csrf_token})
    assert ctx.orchestration.load(oid).plan is not None


def test_a_work_folder_objective_shows_its_files_to_the_lead(tmp_path, monkeypatch):
    app, lead = make_app(tmp_path, monkeypatch, work_folder=True,
                         answer=plan_json(kind="work_folder", key="folder:briefs"))
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    assert 'value="folder:briefs"' in client.get("/townhall").text
    oid = create(client, ctx, workspace="folder:briefs")
    confirm(client, ctx, oid)
    request = lead.requests[0]
    assert request.workspace == "" or not Path(request.workspace).samefile(tmp_path / "briefs")
    assert "drafts/intro.md" in request.user_prompt
    approve(client, ctx, oid)
    task = next(t for t in ctx.store.all() if t.policy_key.startswith(oid))
    assert task.repo == "folder:briefs" and task.branch == ""


def test_a_work_folder_objective_runs_to_the_end_with_file_evidence(tmp_path, monkeypatch):
    """The work-folder twin of the full repository flow: file evidence, XSS, SSE end and Stop."""
    app, _ = make_app(tmp_path, monkeypatch, work_folder=True, allow_writes=True,
                      answer=plan_json(kind="work_folder", key="folder:briefs", write=True, scope="drafts/"))
    ctx = app.state.ctx
    svc = ctx.orchestration
    client = TestClient(app, follow_redirects=False)
    folder = tmp_path / "briefs"
    oid = create(client, ctx, goal="Draft a summary", workspace="folder:briefs")
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    assert svc.load(oid).state == WorkflowState.ACTIVE

    # The colleague writes in the folder itself; the host hashes what changed.
    task = next(t for t in ctx.store.all() if t.policy_key == f"{oid}:review:1")
    (folder / "drafts" / "summary.md").write_text("# Summary\n", encoding="utf-8")
    ok, reason = svc.bridge.verify_completion(task, changed_paths=["drafts/summary.md"],
                                              deleted_paths=[], root=folder)
    assert ok, reason
    finish(ctx, oid, verify=False)
    finish(ctx, oid)
    assert svc.load(oid).state == WorkflowState.COMPLETED

    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    evidence = snap["plan"]["tasks"][0]["attempts"][0]["evidence"]
    digest = hashlib.sha256((folder / "drafts" / "summary.md").read_bytes()).hexdigest()
    assert evidence == [{"kind": "artifact", "path": "drafts/summary.md", "action": "write", "sha256": digest}]
    for url in (f"/townhall/orchestrations/{oid}", f"/townhall/orchestrations/{oid}/live"):
        html = client.get(url).text
        assert "<code>drafts/summary.md</code>" in html and f"sha256 {digest[:12]}" in html, url
    with client.stream("GET", f"/api/townhall/orchestrations/{oid}/events") as res:
        assert "event: end" in "".join(res.iter_text())

    # Nothing turned the folder into a repository or left a worktree in it.
    assert not (folder / ".git").exists()
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")) == [
        "drafts", "drafts/intro.md", "drafts/summary.md"]

    # A file name the model chose is a policy violation (never a path, never markup); Stop ends it.
    other = create(client, ctx, goal="Another draft", workspace="folder:briefs")
    confirm(client, ctx, other)
    approve(client, ctx, other)
    task = next(t for t in ctx.store.all() if t.policy_key == f"{other}:review:1")
    evil = "drafts/<img src=x onerror=alert(7)>.md"
    ok, reason = svc.bridge.verify_completion(task, changed_paths=[evil], deleted_paths=[], root=folder)
    assert not ok and "outside granted scope" in reason
    finish(ctx, other, status="failed")
    html = client.get(f"/townhall/orchestrations/{other}").text
    assert "<img src=x" not in html and "&lt;img src=x onerror=alert(7)&gt;" in html
    client.post(f"/townhall/orchestrations/{other}/stop", data={"csrf": ctx.csrf_token})
    assert svc.load(other).state == WorkflowState.CANCELLED
    assert svc.bridge.get_mandate(other).revoked
    assert not [t for t in ctx.store.all() if t.policy_key.startswith(other + ":") and t.status == "queued"]
    assert not (folder / ".git").exists()


def test_a_work_folder_objective_needs_the_key_and_csrf(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch, work_folder=True, access_key="top-secret-key")
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    data = {"csrf": ctx.csrf_token, "goal": "x", "criteria": "y", "workspace": "folder:briefs"}
    # Signed out: even the right CSRF token creates nothing.
    assert client.post("/townhall/orchestrations", data=data).status_code in (303, 401)
    login_csrf = ctx.login_csrf
    assert client.post("/login", data={"key": "top-secret-key", "csrf": login_csrf}).status_code == 303
    assert client.post("/townhall/orchestrations", data=data | {"csrf": "wrong"}).status_code == 403
    # A folder outside BATON_WORK_FOLDERS is refused, by key or by path.
    for workspace in ("folder:other", str(tmp_path / "briefs")):
        assert client.post("/townhall/orchestrations", data=data | {"workspace": workspace}).status_code == 400
    assert ctx.orchestration.list_objectives() == []
    assert client.post("/townhall/orchestrations", data=data).status_code == 303
    assert len(ctx.orchestration.list_objectives()) == 1


def test_the_page_works_in_spanish(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch, lang="es")
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    assert "Orquestación" in client.get("/townhall").text
    oid = create(client, ctx)
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Confirma quién dirige" in html


def test_mobile_layout_rules():
    css = (Path(web.__file__).parent / "static" / "townhall.css").read_text(encoding="utf-8")
    block = css[css.index("@media (max-width: 700px)"):]
    assert ".orch-dag { grid-template-columns: minmax(0, 1fr)" in block
    assert "overflow-wrap: anywhere" in css
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgb\(", css[css.index("Town Hall orchestration"):])


def test_mobile_page_has_no_sideways_scroll(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx, goal="A long objective " * 12)
    confirm(client, ctx, oid)

    serve = serve_from(client, default_type="text/html")

    with pw.sync_playwright() as driver:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(driver.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
        browser = driver.chromium.launch(channel=channel)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.add_init_script("window.EventSource = undefined")
        page.route("http://testserver/**", serve)
        out = Path(os.environ.get("BATON_ARTIFACTS", tmp_path))
        out.mkdir(parents=True, exist_ok=True)
        page.goto(f"http://testserver/townhall/orchestrations/{oid}")
        pw.expect(page.locator("#or-worker")).to_be_visible()   # the mandate form fits a phone
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
        page.screenshot(path=str(out / "orchestration-mandate-mobile.png"), full_page=True)
        approve(client, ctx, oid)
        page.reload()
        pw.expect(page.locator('[data-orch-node="summarise"]')).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
        first = page.locator('[data-orch-node="review"]').bounding_box()
        second = page.locator('[data-orch-node="summarise"]').bounding_box()
        assert second["y"] > first["y"] + first["height"] - 1     # layers stack on a phone
        assert page.locator("[data-orch-edges] path").count() == 1
        page.screenshot(path=str(out / "orchestration-mobile.png"), full_page=True)
        page.set_viewport_size({"width": 1280, "height": 800})
        page.reload()
        first = page.locator('[data-orch-node="review"]').bounding_box()
        second = page.locator('[data-orch-node="summarise"]').bounding_box()
        assert second["x"] > first["x"] + first["width"] - 1      # left to right on a wide screen
        page.screenshot(path=str(out / "orchestration-desktop.png"), full_page=True)
        browser.close()


@pytest.mark.parametrize("journal_first", [False, True])
def test_restart_completes_interrupted_stop(tmp_path, monkeypatch, journal_first):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    svc = ctx.orchestration
    task, = ctx.store.all()
    if journal_first:
        svc._coordinator(oid).request_stop(oid, owner_id=OWNER_ID)
    else:
        svc.bridge.revoke_mandate(oid, reason="Owner pressed Stop", actor_id=OWNER_ID, stop=True)
        assert svc.bridge.get_mandate(oid).revoked
    restarted = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False)).state.ctx
    svc = restarted.orchestration
    svc.recover_stops()
    assert svc.load(oid).state == WorkflowState.CANCELLED
    assert svc.bridge.get_mandate(oid).revoked
    assert ctx.store.get(task.id).status == "cancelled"


def test_work_folder_with_hardlinks_is_refused_at_objective_creation(tmp_path, monkeypatch):
    """GN-94: a work folder with hard links is refused when the objective is created, naming the files."""
    from baton.orchestration import WorkspaceHardlinksError

    app, _ = make_app(tmp_path, monkeypatch, work_folder=True)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    folder = tmp_path / "briefs"
    outside = tmp_path / "outside.txt"
    outside.write_text("host secret\n", encoding="utf-8")
    link_dir = folder / "nested"
    link_dir.mkdir(exist_ok=True)
    link_a = link_dir / "first_link.txt"
    link_b = link_dir / "second_link.txt"
    try:
        os.link(str(outside), str(link_a))
        os.link(str(outside), str(link_b))
    except OSError:
        pytest.skip("Filesystem does not support hardlinks")

    # Create one repo objective first so the "New objective" <details> would normally start closed.
    create(client, ctx, goal="Existing repo objective", workspace=REPO)
    assert len(ctx.orchestration.list_objectives()) == 1

    res = client.post("/townhall/orchestrations", data={
        "csrf": ctx.csrf_token,
        "goal": "Audit the briefs",
        "criteria": "Notes written",
        "constraints": "Read-only only",
        "workspace": "folder:briefs",
    })
    assert res.status_code == 400
    html = res.text
    assert 'role="alert"' in html and "data-orch-create-error" in html
    assert "hard links" in html
    assert str(Path("nested") / "first_link.txt") in html
    assert str(Path("nested") / "second_link.txt") in html
    # The form stays open and keeps what the owner typed so they can pick another folder.
    assert '<details class="th-sched-new" open>' in html
    assert "Audit the briefs" in html
    assert "Notes written" in html
    assert "Read-only only" in html
    assert 'value="folder:briefs" selected' in html
    # Nothing was created in the journal or metadata table.
    assert len(ctx.orchestration.list_objectives()) == 1

    # Service-level check raises WorkspaceHardlinksError with the relative paths.
    with pytest.raises(WorkspaceHardlinksError) as exc_info:
        ctx.orchestration.create_objective("Audit", "Done", "folder:briefs")
    assert set(exc_info.value.hardlinks) == {
        str(Path("nested") / "first_link.txt"),
        str(Path("nested") / "second_link.txt"),
    }

    # Once the hard links are gone, creation succeeds.
    link_a.unlink()
    link_b.unlink()
    ok = client.post("/townhall/orchestrations", data={
        "csrf": ctx.csrf_token, "goal": "Audit the briefs", "criteria": "Notes written",
        "workspace": "folder:briefs",
    })
    assert ok.status_code == 303
    assert len(ctx.orchestration.list_objectives()) == 2


def test_work_folder_hardlink_error_is_localized_and_escaped(tmp_path, monkeypatch):
    from baton import orchestration

    app, _ = make_app(tmp_path, monkeypatch, lang="es", work_folder=True)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    monkeypatch.setattr(orchestration, "find_hardlinks", lambda _path: ["sub/<script>alert(1)</script>.txt"])

    res = client.post("/townhall/orchestrations", data={
        "csrf": ctx.csrf_token, "goal": "Revisar carpeta", "criteria": "Resumen listo",
        "workspace": "folder:briefs",
    })
    assert res.status_code == 400
    assert "enlaces duros" in res.text
    assert "<script>alert(1)</script>" not in res.text
    assert "sub/&lt;script&gt;alert(1)&lt;/script&gt;.txt" in res.text
    assert ctx.orchestration.list_objectives() == []


def test_repository_objective_creation_skips_hardlink_scan(tmp_path, monkeypatch):
    from baton import orchestration

    app, _ = make_app(tmp_path, monkeypatch, work_folder=True)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    monkeypatch.setattr(
        orchestration, "find_hardlinks",
        lambda _path: (_ for _ in ()).throw(AssertionError("should not scan repositories")),
    )
    oid = create(client, ctx, workspace=REPO)
    assert ctx.orchestration.load(oid).state == WorkflowState.NEW


def test_tick_reconciles_old_work_and_skips_unchanged_idle_journals(tmp_path, monkeypatch):
    from contextlib import closing
    from dataclasses import asdict

    from townhall.workflow import Criterion, Objective
    from townhall.workflow_store import EventKind

    from baton.orchestration import OrchestrationService

    svc = OrchestrationService(tmp_path, None, workspaces=lambda: [], lead_adapters=lambda: {})
    with closing(svc._connect()) as conn, conn:
        conn.executemany(
            """INSERT INTO huo_objectives
               (objective_id, workspace_kind, workspace_key, workspace_label, created_at)
               VALUES (?, 'repository', 'test', 'test', ?)""",
            [(str(i), f"2026-01-01T00:{i // 60:02}:{i % 60:02}") for i in range(201)],
        )
    for i in range(201):
        obj = Objective(str(i), OWNER_ID, "Review", (Criterion("ok", "Reviewed"),))
        svc.journal.append(str(i), EventKind.OBJECTIVE_REGISTERED, asdict(obj),
                           event_id=f"new-{i}", actor_id=OWNER_ID, expected_sequence=0)
    original_load = svc.load
    loaded, advanced = [], []
    states = {"0": WorkflowState.ACTIVE, "1": WorkflowState.PAUSED, "200": WorkflowState.STOPPING}

    def load(oid):
        loaded.append(oid)
        if oid == "2":
            raise ValueError("one broken journal")
        view = original_load(oid)
        view.state = states.get(oid, WorkflowState.NEW)
        return view

    monkeypatch.setattr(svc, "load", load)
    monkeypatch.setattr(svc, "advance", advanced.append)
    svc.tick()
    assert sorted(advanced) == ["0", "1", "200"]
    loaded.clear()
    advanced.clear()
    states["3"] = WorkflowState.ACTIVE
    svc.journal.append("3", EventKind.NOTE, {"message": "changed"}, event_id="changed",
                       actor_id=OWNER_ID, expected_sequence=1)
    svc.tick()
    assert sorted(loaded) == ["0", "1", "2", "200", "3"]
    assert sorted(advanced) == ["0", "1", "200", "3"]


def test_live_refresh_coalesces_events_during_fetch_and_keeps_edits():
    import shutil

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the live refresh regression test")
    script = Path(__file__).resolve().parents[1] / "baton/static/orchestration.js"
    subprocess.run([node, "-e", """
const assert = require("node:assert/strict");
const timers = [], requests = [], handlers = {};
const stale = {hidden:true};
function fragment(seq, phase = "active") {
  return { dataset:{seq:String(seq), phase}, replaceWith(other) {
    assert.equal(this, current);
    current = other;
  }};
}
let current = fragment(1);
const body = {querySelector:s=>s===".orch-live-body"?current:null, querySelectorAll:()=>[]};
const live = {dataset:{},querySelector:s=>s==="[data-orch-body]"?body:s==="[data-orch-stale]"?stale:null};
global.document = {
  getElementById:s=>s==="orch-live"?live:null,
  querySelectorAll:s=>s==="form"?[{addEventListener:(k,h)=>handlers[k]=h}]:[],
  importNode:x=>x
};
// TL-07: the page opens its stream through BatonStream; this stand-in hands its events on.
global.window = {addEventListener(){}, location:{reload(){assert.fail("draft lost")}},
  BatonStream: function (url, opts) {
    (opts.events || []).forEach(k => { handlers[k] = () => opts.onEvent({type: k}, this); });
    this.close = () => {};
  }};
global.DOMParser = class {parseFromString(x){return {querySelector:()=>x}}};
global.setTimeout = cb=>timers.push(cb);
global.fetch = ()=>new Promise(resolve=>requests.push(x=>resolve({ok:true,text:async()=>x})));
require(process.argv[1]);
(async()=>{
  handlers.input();
  handlers.journal();
  const first = timers.shift()();
  handlers.journal();
  handlers.end();
  assert.equal(timers.length,0);
  requests.shift()(fragment(2));
  await first;
  assert.equal(current.dataset.seq,"2");
  assert.equal(timers.length,1);
  const last = timers.shift()();
  requests.shift()(fragment(3,"completed"));
  await last;
  assert.equal(current.dataset.seq,"3");
  assert.equal(stale.hidden,false);
  handlers.journal();
  const late = timers.shift()();
  requests.shift()(fragment(1));
  await late;
  assert.equal(current.dataset.seq,"3");
  assert.equal(timers.length,0);
})().catch(err=>{console.error(err); process.exitCode=1});
""", str(script)], check=True, timeout=60)   # node can take over 10 s to start on a busy Windows runner
