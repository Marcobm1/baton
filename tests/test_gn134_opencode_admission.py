"""GN-134: OpenCode orchestration admission takes only `opencode-go/*` models and
reads all three OpenCode Go windows (5 h, week, month), each fresh and above the floor."""

import pytest
from test_hu12_app_admission import GO_MODEL, file_app, fresh_row, register_worker, submit_worker  # noqa: F401
from test_workflow_bridge import OBJECTIVE, _attempt_request
from townhall.models import Participant, TurnRequest
from townhall.workflow import Output, Task, TaskCriterion
from townhall.workflow_store import HostOutcome

from baton import web
from baton.colleague_transport import ContainedColleagueAdapter
from baton.workflow_bridge import PolicyExecutionBridge


@pytest.fixture
def go_windows(file_app, monkeypatch):  # noqa: F811
    windows = {kind: fresh_row("opencode", kind, 80) for kind in ("5h", "week", "month")}
    monkeypatch.setattr(web.quotas, "all_windows", lambda data_dir, codex_home: list(windows.values()))
    return file_app, windows


@pytest.mark.parametrize("model", ["", "opencode-go/", "opencode/claude-sonnet", "anthropic/claude-opus",
                                   "local-qwen/qwen3.8-27b"])
def test_only_opencode_go_models_are_admitted(go_windows, model):
    ctx, _ = go_windows
    bridge = ctx.orchestration.bridge
    caps = register_worker(bridge)
    denial, release = bridge.admit_colleague("opencode", model)
    release()
    assert denial and "runs only opencode-go/* models" in denial
    assert bridge.colleague_denial("opencode", model) == denial
    worker = bridge.submit_attempt(
        _attempt_request("non_go", worker_id="opencode"),
        Task(objective_id=OBJECTIVE, task_id="non_go", instruction="Read src/app.py.", outputs=(Output("report"),),
             capabilities=caps, criteria=(TaskCriterion("explained", "Explain it.", "report"),)),
        model=model,
    )
    assert worker.outcome == HostOutcome.REFUSED and worker.queue_task_id is None
    assert "runs only opencode-go/* models" in worker.reason


def test_a_go_model_is_admitted_and_other_providers_keep_their_models(go_windows):
    ctx, _ = go_windows
    bridge = ctx.orchestration.bridge
    caps = register_worker(bridge)
    denial, release = bridge.admit_colleague("opencode", GO_MODEL)
    release()
    assert denial is None
    assert submit_worker(bridge, caps, "go_worker").status == "queued"
    assert PolicyExecutionBridge.model_denial("claude-code", "") is None
    assert PolicyExecutionBridge.model_denial("codex", "gpt-6-luna") is None
    # Asking about the provider only (the quota refresh button) does not check a model.
    assert bridge.colleague_denial("opencode") is None


@pytest.mark.parametrize("kind", ["week", "month"])
def test_a_low_week_or_month_refuses_opencode(go_windows, kind):
    ctx, windows = go_windows
    windows[kind] = fresh_row("opencode", kind, 20)
    assert ctx.runner.quota_left("opencode") == 20
    bridge = ctx.orchestration.bridge
    caps = register_worker(bridge)
    denial, release = bridge.admit_colleague("opencode", GO_MODEL)
    release()
    assert denial == f"Quota for opencode is below the floor of 25% (20% left) in its {kind} window."
    worker = submit_worker(bridge, caps, f"low_{kind}")
    assert worker.outcome == HostOutcome.REFUSED and f"in its {kind} window" in worker.reason


def test_a_week_just_above_the_floor_still_needs_room_for_the_quote(go_windows):
    ctx, windows = go_windows
    windows["month"] = fresh_row("opencode", "month", 27)    # above 25 %, short of a 3 % colleague hold
    denial, release = ctx.orchestration.bridge.admit_colleague("opencode", GO_MODEL)
    release()
    assert denial and "Not enough quota for 'opencode': 27% left in its month window" in denial


@pytest.mark.parametrize("kind", ["5h", "week", "month"])
def test_a_missing_go_window_is_unknown(go_windows, kind):
    ctx, windows = go_windows
    del windows[kind]
    assert ctx.runner.quota_left("opencode") is None
    denial, release = ctx.orchestration.bridge.admit_colleague("opencode", GO_MODEL)
    release()
    assert denial == "Quota for opencode is unknown: no reading yet."


@pytest.mark.parametrize("kind", ["week", "month"])
def test_a_stale_or_reset_week_or_month_reading_is_refused(go_windows, kind):
    ctx, windows = go_windows
    bridge = ctx.orchestration.bridge
    windows[kind] = {**fresh_row("opencode", kind, 90), "age_s": 16 * 60}
    denial, release = bridge.admit_colleague("opencode", GO_MODEL)
    release()
    assert denial and "is stale: 16 min old, limit 15 min" in denial
    windows[kind] = {**fresh_row("opencode", kind, 90), "expired_reading": True}
    assert "before its window reset" in bridge.colleague_denial("opencode", GO_MODEL)


def test_the_colleague_adapter_passes_the_model_to_admission(tmp_path):
    asked = []

    def admit(provider, model):
        asked.append((provider, model))
        return PolicyExecutionBridge.model_denial(provider, model), lambda: None

    adapter = ContainedColleagueAdapter("opencode", admit=admit, scratch_dir=tmp_path)
    request = TurnRequest("s", "review_result", 1, Participant("opencode", "OpenCode", "opencode", "opencode/big"),
                          "s", "u")
    result = adapter.run_turn(request)
    assert asked == [("opencode", "opencode/big")]
    assert "runs only opencode-go/* models" in result.error
