"""GN-135: OpenCode is on in orchestration as lead, colleague (reviewer) and worker.

Hermetic: "OpenCode" is `tests/fake_opencode_cli.py`, a Python process that acts
like the real CLI signed in to OpenCode Go only. Docker, the egress route and
the quota are fakes; the sandbox probe is the bridge's real default with
`sandbox_setup` answering "signed in" or "not signed in".
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_hu10_limits import FakeGateway
from test_orchestration import REPO, create, finish, make_app, plan_json
from test_workflow_bridge import OWNER, _attempt_request, _build_env, _folder_task, _make_mandate, _wait_for_task
from townhall.models import Participant, TurnRequest
from townhall.workflow import ProviderEligibility
from townhall.workflow_store import HostOutcome

from baton import workflow_bridge
from baton.colleague_transport import ContainedColleagueAdapter, _opencode_config
from baton.sandbox import OPENCODE_POLICY_PROVIDERS

FAKE_CLI = str(Path(__file__).with_name("fake_opencode_cli.py"))
GO_MODEL = "opencode-go/glm-5.3"
LOGIN = [{"step": "login", "command": "baton sandbox-login opencode"}]


def calls(log: Path) -> list[dict]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def signin(monkeypatch):
    """The bridge's default sandbox probe, with OpenCode signed in until a test says not."""
    missing: dict[str, list[dict[str, str]]] = {}
    monkeypatch.setattr(workflow_bridge, "sandbox_setup",
                        lambda agent, image, **kw: list(missing.get(agent, [])))
    return missing


def use_defaults(bridge) -> None:
    bridge.automation_allowed = bridge._default_automation_allowed
    bridge.sandbox_ready = bridge._default_sandbox_ready


def colleague_builder(log: Path, answer: Path | None = None):
    """Stands in for `sandbox_policy_docker_command` for a colleague: the fake CLI
    instead of `docker run … opencode`, with the inline config as an argument."""
    built: list[dict] = []

    def build(provider, folder, cli, **kw):
        built.append({"provider": provider, "cli": list(cli), **kw})
        extra = ["--answer", str(answer)] if answer else []
        return [sys.executable, FAKE_CLI, "--log", str(log), *extra,
                "--config-json", kw["opencode_config_json"]]

    return build, built


# ------------------------------------------------------------------ the switch
def test_opencode_is_on_by_default_and_gemini_stays_off():
    allowed = workflow_bridge.PolicyExecutionBridge._default_automation_allowed
    assert allowed("opencode") is True
    assert allowed("claude-code") is True and allowed("codex") is True
    assert allowed("gemini") is False and allowed("someone-else") is None


def test_both_policy_configs_load_only_the_opencode_go_provider():
    assert OPENCODE_POLICY_PROVIDERS == ("opencode-go",)
    assert workflow_bridge.ORCHESTRATION_MODEL_PREFIX["opencode"] == "opencode-go/"
    config = json.loads(_opencode_config(3))
    assert config["enabled_providers"] == ["opencode-go"]
    assert config["agents"]["townhall-ro"]["steps"] == 3


# --------------------------------------------------------------------- worker
def _opencode_worker(tmp_path, *, model=GO_MODEL):
    clock, _, briefs, store, _, bridge, _, stopped, _, _ = _build_env(tmp_path)
    use_defaults(bridge)
    bridge.egress_gateway = FakeGateway()
    log = tmp_path / "opencode-calls.jsonl"

    def build(agent, folder, inner_cmd, **kw):
        assert inner_cmd[0] == "opencode"
        return [sys.executable, FAKE_CLI, "--log", str(log), "--config-json", kw["opencode_config_json"],
                *inner_cmd[1:]]

    bridge.sandbox_command_builder = build
    providers = (ProviderEligibility("worker", "opencode", ("public",)),)
    bridge.register_mandate(_make_mandate(clock, _folder_task().capabilities, providers=providers,
                                          cost={"quota_percent:opencode": 20}), registered_by=OWNER)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1, worker_id="opencode"), _folder_task(),
                                model=model)
    return briefs, store, rec, log


def test_opencode_worker_signed_in_runs_a_go_model_with_only_the_go_provider(tmp_path, signin):
    briefs, store, rec, log = _opencode_worker(tmp_path)
    assert rec.outcome is None, rec.reason
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "done", done.message
    assert (briefs / "summary.md").read_text() == "Total: 12"
    [call] = calls(log)
    assert call["args"][:5] == ["run", "--standalone", "--auto", "--agent", "baton-policy-rw"]
    assert call["args"][call["args"].index("-m") + 1] == GO_MODEL
    assert call["config"]["enabled_providers"] == ["opencode-go"]
    assert call["config"]["agents"]["baton-policy-rw"]["steps"] == 4


def test_opencode_worker_signed_out_is_refused_as_not_signed_in(tmp_path, signin):
    signin["opencode"] = LOGIN
    _, _, rec, log = _opencode_worker(tmp_path)
    assert rec.outcome == HostOutcome.REFUSED and rec.queue_task_id is None
    assert "not signed in" in rec.reason and "baton sandbox-login opencode" in rec.reason
    assert "Model unavailable" not in rec.reason
    assert calls(log) == []                              # OpenCode never started


def test_a_sign_in_after_a_refusal_is_seen_by_the_next_probe(tmp_path, signin):
    signin["opencode"] = LOGIN
    _, _, refused, _ = _opencode_worker(tmp_path / "before")
    assert refused.outcome == HostOutcome.REFUSED
    signin.clear()
    _, store, rec, _ = _opencode_worker(tmp_path / "after")
    assert rec.outcome is None, rec.reason
    assert _wait_for_task(store, rec.queue_task_id).status == "done"


# -------------------------------------------------------- lead and reviewer
def _colleague(tmp_path, bridge, answer: Path | None = None):
    log = tmp_path / "colleague-calls.jsonl"
    build, built = colleague_builder(log, answer)
    adapter = ContainedColleagueAdapter(
        "opencode", admit=bridge.admit_colleague, scratch_dir=tmp_path / "scratch",
        command_builder=build, stop_container_fn=lambda name: None, egress=FakeGateway(),
    )
    return adapter, log, built


def _request(phase: str, user_prompt: str) -> TurnRequest:
    return TurnRequest("s", phase, 1, Participant("opencode", "OpenCode", "opencode", GO_MODEL),
                       "You are a read-only colleague.", user_prompt)


@pytest.mark.parametrize(("phase", "prompt", "expected"), [
    pytest.param("lead_plan", "Draft the plan.", plan_json(), id="lead"),
    pytest.param("review_result", 'Criteria: "criterion_id": "ok"; evidence: "evidence_id": "ev:1"',
                 "Checked against the host evidence.", id="reviewer"),
])
def test_opencode_colleague_signed_in_answers_through_the_contained_cli(tmp_path, signin, phase, prompt, expected):
    _, _, _, _, _, bridge, _, _, _, _ = _build_env(tmp_path)
    use_defaults(bridge)
    answer = tmp_path / "plan.json"
    answer.write_text(plan_json(), encoding="utf-8")
    adapter, log, built = _colleague(tmp_path, bridge, answer)
    result = adapter.run_turn(_request(phase, prompt))
    assert not result.error, result.error
    assert expected in result.content
    [call] = calls(log)
    assert call["args"][:5] == ["run", "--standalone", "--auto", "--agent", "townhall-ro"]
    assert call["config"]["enabled_providers"] == ["opencode-go"]
    assert built[0]["read_only"] is True and built[0]["egress_mode"] == "provider"


def test_opencode_colleague_signed_out_is_refused_before_the_cli_starts(tmp_path, signin):
    signin["opencode"] = LOGIN
    _, _, _, _, _, bridge, _, _, _, _ = _build_env(tmp_path)
    use_defaults(bridge)
    adapter, log, built = _colleague(tmp_path, bridge)
    result = adapter.run_turn(_request("lead_plan", "Draft the plan."))
    assert result.error and "not signed in" in result.error and "Model unavailable" not in result.error
    assert calls(log) == [] and built == []


def test_the_fake_cli_says_model_unavailable_without_the_go_provider(tmp_path, signin):
    """Why the policy config matters: the same turn with a non-Go model fails as in the pilot
    (admission refuses it first since GN-134, so this calls the CLI directly)."""
    import subprocess

    log = tmp_path / "calls.jsonl"
    config = json.loads(_opencode_config(3))
    r = subprocess.run([sys.executable, FAKE_CLI, "--log", str(log), "--config-json", json.dumps(config),
                        "run", "--agent", "townhall-ro", "-m", "opencode/some-zen-model", "hi"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 1 and "Model unavailable" in r.stderr


# ------------------------------------------------------------ the whole page
def test_app_lead_and_reviewer_are_opencode_with_a_claude_worker(tmp_path, monkeypatch, signin):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    svc, bridge = ctx.orchestration, ctx.orchestration.bridge
    use_defaults(bridge)
    answer = tmp_path / "plan.json"
    answer.write_text(plan_json(), encoding="utf-8")
    adapter, log, _ = _colleague(tmp_path, bridge, answer)
    svc._lead_adapters = lambda: {"opencode": adapter}

    oid = svc.create_objective("Review the app", "Summary written", REPO)
    rec = svc.load(oid).lead_recommendation
    assert "opencode" in rec.candidates and "gemini" not in rec.candidates
    svc.confirm_lead(oid, rec.recommendation_id, "opencode", GO_MODEL)
    view = svc.load(oid)
    assert view.plan is not None and [t.task_id for t in view.plan.tasks] == ["review", "summarise"]

    svc.approve_mandate(oid, plan_revision=view.plan_revision, worker_id="claude-code", max_turns=4)
    worker = finish(ctx, oid)
    assert worker.agent == "claude-code"
    deadline = time.monotonic() + 10
    while svc.load(oid).task_states["review"].value != "accepted" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert svc.load(oid).task_states["review"].value == "accepted"
    lead_call, review_call = calls(log)
    for call in (lead_call, review_call):
        assert call["args"][call["args"].index("-m") + 1] == GO_MODEL
        assert call["config"]["enabled_providers"] == ["opencode-go"]


def test_app_page_says_opencode_is_not_signed_in(tmp_path, monkeypatch, signin):
    signin["opencode"] = LOGIN
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    use_defaults(ctx.orchestration.bridge)
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    rec = ctx.orchestration.load(oid).lead_recommendation
    assert "opencode" not in rec.candidates and rec.lead_id == "claude-code"
    page = client.get(f"/townhall/orchestrations/{oid}")
    assert page.status_code == 200
    assert "OpenCode is not signed in inside its Docker sandbox" in page.text
    assert "baton sandbox-login opencode" in page.text
    assert "Model unavailable" not in page.text
    # Gemini is off anyway, so a missing Gemini sign-in is not listed.
    assert "Gemini" not in page.text.split("orch-decide", 1)[-1].split("</section>", 1)[0]


def test_app_page_is_quiet_when_every_colleague_is_ready(tmp_path, monkeypatch, signin):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    use_defaults(ctx.orchestration.bridge)
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    page = client.get(f"/townhall/orchestrations/{oid}")
    assert "not signed in" not in page.text and "is left out" not in page.text
