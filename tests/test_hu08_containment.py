"""HU-08: Huo containment, evidence review and quota reservations.

Hermetic: no Docker, no signed-in CLI, no network. Workers are small Python
scripts the fake sandbox builder runs in the attempt's staging folder; leads and
reviewers are scripted prompt-only callbacks; repositories and work folders are
disposable folders under pytest's temporary directory.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_orchestration import REPO, approve, confirm, create, finish, make_app, plan_json
from test_workflow_bridge import (
    FOLDER_RES,
    OBJECTIVE,
    OWNER,
    _attempt_request,
    _build_env,
    _folder_task,
    _git,
    _make_git_repo,
    _make_mandate,
    _wait_for_task,
)
from townhall.cli_adapters import ClaudeCLIAdapter
from townhall.models import Participant, TurnRequest
from townhall.workflow import Capability, Operation, Resource, ResourceKind, WorkflowState
from townhall.workflow_lead import LeadTurnRefusedError, require_prompt_only
from townhall.workflow_store import HostOutcome

from baton import attempt_workspace
from baton.colleague_transport import ContainedColleagueAdapter, contained_adapters
from baton.orchestration import planning_snapshots

WORKER_REPORT = 'print("BATON_SUMMARY_BEGIN\\nWrote the requested file.\\nBATON_SUMMARY_END")'


# ------------------------------------------------------------ staging folder
def test_stage_copies_only_granted_files_and_never_git(tmp_path):
    src = tmp_path / "src"
    (src / ".git").mkdir(parents=True)
    (src / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    (src / "docs").mkdir()
    (src / "docs" / "a.md").write_text("A\n", encoding="utf-8")
    (src / "secret.txt").write_text("no\n", encoding="utf-8")
    staged = attempt_workspace.stage(src, tmp_path / "attempts", lambda rel: rel.startswith("docs/"))
    try:
        assert sorted(staged.baseline) == ["docs/a.md"]
        assert staged.not_granted == 1                       # secret.txt; .git is never walked
        assert not (staged.root / ".git").exists() and not (staged.root / "secret.txt").exists()
        assert staged.root.parent == tmp_path / "attempts"
    finally:
        attempt_workspace.discard(staged)
    assert not staged.root.exists() and (src / "secret.txt").exists()


def test_publish_applies_checked_changes_and_refuses_conflicts_and_links(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.md").write_text("A\n", encoding="utf-8")
    (src / "gone.md").write_text("G\n", encoding="utf-8")
    staged = attempt_workspace.stage(src, tmp_path / "attempts", lambda rel: True)
    (staged.root / "a.md").write_text("A2\n", encoding="utf-8")
    (staged.root / "new").mkdir()
    (staged.root / "new" / "b.md").write_text("B\n", encoding="utf-8")
    (staged.root / "gone.md").unlink()
    change = attempt_workspace.changes(staged)
    assert (change.created, change.modified, change.deleted) == (["new/b.md"], ["a.md"], ["gone.md"])

    # The owner edited a.md while the attempt ran: nothing at all is published.
    (src / "a.md").write_text("owner\n", encoding="utf-8")
    with pytest.raises(attempt_workspace.StagingError, match="changed in the workspace"):
        attempt_workspace.publish(staged, change)
    assert (src / "a.md").read_text(encoding="utf-8") == "owner\n"
    assert (src / "gone.md").exists() and not (src / "new").exists()

    (src / "a.md").write_text("A\n", encoding="utf-8")
    attempt_workspace.publish(staged, change)
    assert (src / "a.md").read_text(encoding="utf-8") == "A2\n"
    assert (src / "new" / "b.md").read_text(encoding="utf-8") == "B\n" and not (src / "gone.md").exists()

    # Git metadata the worker created is reported and never published.
    (staged.root / ".git").mkdir()
    refused = attempt_workspace.changes(staged)
    assert refused.refused == [".git"]
    with pytest.raises(attempt_workspace.StagingError, match="Git metadata"):
        attempt_workspace.publish(staged, refused)
    attempt_workspace.discard(staged)


def test_leftover_attempt_folders_are_removed_on_recovery(tmp_path):
    _, _, _, _, _, bridge, _, _, _, _ = _build_env(tmp_path)
    left = bridge.staging_dir() / "attempt-crashed"
    left.mkdir(parents=True)
    (left / "half.md").write_text("x", encoding="utf-8")
    other = bridge.staging_dir() / "keep-me"
    other.mkdir()
    bridge.recover()
    assert not left.exists() and other.exists()


# ------------------------------------------------- folder runs on the runner
def _folder_env(tmp_path, script):
    clock, _, briefs, store, runner, bridge, calls, _, _, _ = _build_env(tmp_path, script_code=script)
    (briefs / "private.txt").write_text("owner only\n", encoding="utf-8")
    (briefs / "summary.md").write_text("old\n", encoding="utf-8")
    bridge.register_mandate(_make_mandate(clock, (
        Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"),
    )), registered_by=OWNER)
    return briefs, store, runner, bridge, calls


def test_folder_worker_sees_only_granted_files_and_publishes_after_check6(tmp_path):
    script = ("import pathlib, sys\n"
              "if pathlib.Path('private.txt').exists(): sys.exit(3)\n"
              "pathlib.Path('summary.md').write_bytes(b'Total: 12\\n')\n" + WORKER_REPORT)
    briefs, store, _, bridge, calls = _folder_env(tmp_path, script)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1), _folder_task())
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "done", done.message
    assert (briefs / "summary.md").read_bytes() == b"Total: 12\n"
    assert (briefs / "private.txt").exists()
    assert calls[0]["folder"] != briefs and not calls[0]["folder"].exists()
    final = bridge.get_attempt(rec.key)
    kinds = {e["kind"] for e in final.evidence}
    assert final.outcome == HostOutcome.SUCCEEDED and kinds == {"artifact", "report"}
    report = next(e for e in final.evidence if e["kind"] == "report")
    assert bridge.read_report(done.policy_key).decode() == "Wrote the requested file."
    assert report["bytes"] == len(b"Wrote the requested file.")


def test_failed_folder_worker_leaves_the_folder_intact(tmp_path):
    script = "import pathlib, sys; pathlib.Path('summary.md').write_bytes(b'half'); sys.exit(1)"
    briefs, store, _, bridge, _ = _folder_env(tmp_path, script)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1), _folder_task())
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "failed" and "Nothing was copied" in done.message
    assert (briefs / "summary.md").read_text(encoding="utf-8") == "old\n"
    assert not list(bridge.staging_dir().iterdir())


def test_stop_during_the_run_publishes_nothing(tmp_path, monkeypatch):
    script = "import pathlib; pathlib.Path('summary.md').write_bytes(b'new')\n" + WORKER_REPORT
    briefs, store, runner, bridge, _ = _folder_env(tmp_path, script)
    real_check = runner._check_staged

    def check_then_stop(task, staged):
        result = real_check(task, staged)
        bridge.revoke_mandate(OBJECTIVE, reason="Owner pressed Stop", actor_id=OWNER, stop=True)
        return result

    monkeypatch.setattr(runner, "_check_staged", check_then_stop)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1), _folder_task())
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "failed" and "stopped" in done.message.lower()
    assert (briefs / "summary.md").read_text(encoding="utf-8") == "old\n"


# --------------------------------------------------------------------- quota
def test_reservation_must_cover_the_host_quote_and_keep_the_floor(tmp_path):
    clock, _, _, _, runner, bridge, _, _, _, _ = _build_env(tmp_path)
    runner.dispatch = lambda: None                    # attempts stay queued and keep their reservation
    bridge.register_mandate(_make_mandate(clock, (
        Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "a.md"),
        Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "b.md"),
        Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "c.md"),
    )), registered_by=OWNER)
    left = {"claude-code": 32.0}
    bridge.quota_left = lambda agent: left.get(agent)

    # 4 turns x 1 % per turn: a reservation of 2 % cannot pay for the attempt.
    low = bridge.submit_attempt(_attempt_request("a", 1, reservation={"quota_percent:claude-code": 2}),
                                _folder_task("a", out_path="a.md"))
    assert low.outcome == HostOutcome.REFUSED and "below the host quote of 4" in low.reason

    # 32 % left, floor 25 %: one attempt of 4 % fits, a second one would cross the floor.
    first = bridge.submit_attempt(_attempt_request("b", 1), _folder_task("b", out_path="b.md"))
    assert first.outcome is None and first.queue_task_id
    second = bridge.submit_attempt(_attempt_request("c", 1), _folder_task("c", out_path="c.md"))
    assert second.outcome == HostOutcome.REFUSED and "4% held by active attempts" in second.reason
    assert second.usage == {"quota_percent:claude-code": 0}   # refused before any worker: measured zero

    # Unknown quota fails closed.
    left.clear()
    unknown = bridge.submit_attempt(_attempt_request("c", 2), _folder_task("c", out_path="c.md"))
    assert unknown.outcome == HostOutcome.REFUSED and "unknown" in unknown.reason


def test_quota_floor_is_part_of_quota_available(tmp_path):
    _, _, _, _, runner, _, _, _, _, _ = _build_env(tmp_path)
    from baton.workflow_bridge import PolicyExecutionBridge
    bridge = PolicyExecutionBridge(runner, quota_left=lambda agent: 20.0, quota_floor=25,
                                   sandbox_ready=lambda agent: True)
    assert bridge.quota_available("claude-code") is False
    assert "below the floor of 25%" in bridge.colleague_denial("claude-code")
    with pytest.raises(ValueError):
        PolicyExecutionBridge(runner, quota_floor=100)


# --------------------------------------------------- prompt-only colleagues
SCRIPTED_CLI = (
    "import json, os, sys; prompt = sys.stdin.read(); "
    "print(json.dumps({'result': 'files:' + ','.join(sorted(os.listdir('.'))) + ' prompt:' + str(len(prompt)), "
    "'usage': {'input_tokens': 7}}))"
)


def test_contained_colleague_runs_on_an_empty_read_only_folder(tmp_path):
    built = []

    def builder(agent, folder, cmd, **kwargs):
        built.append({"agent": agent, "folder": Path(folder), "cmd": cmd, **kwargs})
        assert not list(Path(folder).iterdir())     # nothing of the host in /workspace
        return [sys.executable, "-c", SCRIPTED_CLI, "--"]

    adapter = ContainedColleagueAdapter("claude-code", admit=lambda p, m: (None, lambda: None),
                                        scratch_dir=tmp_path / "scratch",
                                        command_builder=builder, stop_container_fn=lambda name: None)
    require_prompt_only(adapter)                      # Town Hall accepts it (HU-07)
    request = TurnRequest("s", "lead_plan", 1, Participant("claude-code", "Claude", "claude-code", ""),
                          "system", "user prompt", workspace=str(tmp_path), timeout_seconds=30)
    result = adapter.run_turn(request)
    assert not result.error, result.error
    assert result.content.startswith("files:") and result.tokens_in == 7
    call = built[0]
    # HU-10: Claude's own turn cap, and the provider network only through an egress route.
    assert call["cmd"] == ["claude", "--max-turns", "3"]
    assert call["read_only"] is True and call["egress_mode"] == "provider"
    assert call["egress_route"] is not None and "api.anthropic.com" in call["egress_route"].hosts
    assert call["folder"] != tmp_path and not call["folder"].exists()


def test_a_long_prompt_reaches_the_contained_cli_whole(tmp_path):
    """HX-146: past 32,767 characters Windows refuses a command line, and Town Hall used to cut at 22,000."""
    adapters = contained_adapters(lambda p, m: (None, lambda: None), tmp_path)
    assert {name: a.max_prompt_chars for name, a in adapters.items()} == {
        "claude-code": 200_000, "codex": 200_000, "opencode": 200_000, "gemini": 95_000}
    adapter = ContainedColleagueAdapter("claude-code", admit=lambda p, m: (None, lambda: None), scratch_dir=tmp_path,
                                        command_builder=lambda *a, **k: [sys.executable, "-c", SCRIPTED_CLI, "--"],
                                        stop_container_fn=lambda name: None)
    result = adapter.run_turn(TurnRequest("s", "lead_plan", 1, Participant("claude-code", "Claude", "claude-code", ""),
                                          "system", "x" * 150_000, timeout_seconds=30))
    assert result.content.endswith(f"prompt:{150_000 + len('system') + 2}"), result.error


def test_contained_colleague_refuses_without_signals_and_host_clis_are_refused(tmp_path):
    built = []
    adapter = ContainedColleagueAdapter(
        "codex", admit=lambda p, m: (f"The Docker sandbox is not ready for {p}.", lambda: None), scratch_dir=tmp_path,
        command_builder=lambda *a, **k: built.append(a) or [sys.executable, "-c", "pass"],
    )
    request = TurnRequest("s", "review_result", 1, Participant("codex", "Codex", "codex", ""), "s", "u")
    result = adapter.run_turn(request)
    assert "not ready for codex" in result.error and not built
    with pytest.raises(LeadTurnRefusedError):
        require_prompt_only(ClaudeCLIAdapter())       # a host CLI can read the host: refused
    assert set(contained_adapters(lambda p: (None, lambda: None), tmp_path)) == {
        "claude-code", "codex", "gemini", "opencode"}


def test_planning_snapshots_are_small_text_files_with_exact_grants(tmp_path):
    root = tmp_path / "ws"
    (root / "sub").mkdir(parents=True)
    (root / "README.md").write_bytes(b"# Hi\n")
    (root / "sub" / "a.md").write_bytes(b"A\n")
    (root / ".env").write_text("TOKEN=x\n", encoding="utf-8")
    (root / "server.pem").write_text("key\n", encoding="utf-8")
    (root / "big.txt").write_text("x" * 40_000, encoding="utf-8")
    (root / "blob.bin").write_bytes(b"\xff\xfe\x00\x01")
    res = Resource(ResourceKind.WORK_FOLDER, "folder:ws")
    snaps = planning_snapshots(res, root)
    assert [(a.path, text) for a, text in snaps.items()] == [("README.md", "# Hi\n"), ("sub/a.md", "A\n")]


# ------------------------------------------- AI-02 review on the normal path
def _active_folder_objective(tmp_path, monkeypatch, **app_kwargs):
    app, lead = make_app(tmp_path, monkeypatch, work_folder=True, allow_writes=True,
                         answer=plan_json(kind="work_folder", key="folder:briefs", write=True, scope="drafts/"),
                         **app_kwargs)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx, goal="Draft a summary", workspace="folder:briefs")
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    return app, lead, ctx, client, oid


def test_a_rejecting_reviewer_keeps_the_task_from_acceptance(tmp_path, monkeypatch):
    _, lead, ctx, client, oid = _active_folder_objective(tmp_path, monkeypatch)
    lead.review_passes = False
    finish(ctx, oid)
    view = ctx.orchestration.load(oid)
    assert view.task_states["review"].value != "accepted"
    assert len(lead.reviews) == 1 and lead.reviews[0].participant.id == "codex"
    # Rejected, then retried: a second attempt is queued.
    assert [t.policy_key for t in ctx.store.all() if t.status == "queued"] == [f"{oid}:review:2"]
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Rejected by review" in html


def test_missing_or_tampered_evidence_is_rejected_without_a_model(tmp_path, monkeypatch):
    _, lead, ctx, _, oid = _active_folder_objective(tmp_path, monkeypatch)
    finish(ctx, oid, verify=False)                  # host success, but no evidence at all
    assert ctx.orchestration.load(oid).task_states["review"].value != "accepted"
    assert not lead.reviews

    folder = tmp_path / "briefs"
    task = next(t for t in ctx.store.all() if t.policy_key == f"{oid}:review:2")
    (folder / "drafts" / "summary.md").write_text("# Summary\n", encoding="utf-8")
    ok, reason = ctx.orchestration.bridge.verify_completion(
        task, changed_paths=["drafts/summary.md"], deleted_paths=[], root=folder, report="Done.")
    assert ok, reason
    (folder / "drafts" / "summary.md").write_text("# Changed later\n", encoding="utf-8")
    finish(ctx, oid, verify=False)
    view = ctx.orchestration.load(oid)
    assert view.task_states["review"].value != "accepted" and not lead.reviews
    notes = [e for e in ctx.orchestration.journal.events(oid)
             if e.kind.value == "note" and "review_verdict" in e.payload]
    assert [n.payload["review_verdict"]["accepted"] for n in notes] == [False, False]
    assert "digest" in notes[-1].payload["review_verdict"]["summary"]


def test_a_recorded_verdict_survives_a_restart(tmp_path, monkeypatch):
    _, lead, ctx, _, oid = _active_folder_objective(tmp_path, monkeypatch)
    finish(ctx, oid)
    svc = ctx.orchestration
    view = svc.load(oid)
    assert view.task_states["review"].value == "accepted" and len(lead.reviews) == 1
    attempt = next(a for a in view.attempts.values() if a.request.key.task_id == "review")
    task = next(t for t in view.plan.tasks if t.task_id == "review")
    # A coordinator built after a restart reads the verdict back instead of asking again.
    assert svc._coordinator(oid).reviewer.accepts(task, attempt.settlement) is True
    assert len(lead.reviews) == 1


def test_no_ready_independent_reviewer_fails_closed(tmp_path, monkeypatch):
    _, lead, ctx, _, oid = _active_folder_objective(tmp_path, monkeypatch)
    ctx.orchestration.bridge.sandbox_ready = lambda agent: agent == "claude-code"
    finish(ctx, oid)
    assert ctx.orchestration.load(oid).task_states["review"].value != "accepted"
    assert not lead.reviews


# ----------------------------------- end to end through the normal service
def _run_workers(ctx, script):
    """Let the real queue run managed tasks with `script` as the sandboxed worker."""
    del ctx.runner.dispatch                         # make_app() replaced it with a no-op
    ctx.orchestration.bridge.sandbox_command_builder = lambda agent, folder, cmd, **kw: [sys.executable, "-c", script]


def _wait_closed(svc, oid, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = svc.load(oid)
        if view.state in (WorkflowState.COMPLETED, WorkflowState.FAILED, WorkflowState.CANCELLED):
            return view
        time.sleep(0.1)
    events = [(e.kind.value, e.reason) for e in svc.journal.events(oid)][-6:]
    raise AssertionError(f"objective still {svc.load(oid).state}: {events}")


def test_folder_objective_runs_end_to_end_with_review(tmp_path, monkeypatch):
    app, lead = make_app(tmp_path, monkeypatch, work_folder=True, allow_writes=True,
                         answer=plan_json(kind="work_folder", key="folder:briefs", write=True, scope="drafts/"))
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    folder = tmp_path / "briefs"
    (folder / "private.txt").write_text("owner only\n", encoding="utf-8")
    _run_workers(ctx, "import pathlib, sys\n"
                      "if pathlib.Path('private.txt').exists(): sys.exit(3)\n"
                      "p = pathlib.Path('drafts/summary.md')\n"
                      "if p.parent.is_dir() and not p.exists(): p.write_text('# Summary\\n')\n" + WORKER_REPORT)
    oid = create(client, ctx, goal="Draft a summary", workspace="folder:briefs")
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    view = _wait_closed(ctx.orchestration, oid)
    assert view.state == WorkflowState.COMPLETED, [t.message for t in ctx.store.all()]
    assert (folder / "drafts" / "summary.md").read_text(encoding="utf-8") == "# Summary\n"
    assert (folder / "private.txt").exists() and not (folder / ".git").exists()
    assert [r.participant.id for r in lead.reviews] == ["codex", "codex"]
    assert "drafts/summary.md" in lead.reviews[0].user_prompt


def test_repository_objective_runs_end_to_end_with_review(tmp_path, monkeypatch):
    app, lead = make_app(tmp_path, monkeypatch, allow_writes=True, answer=plan_json(write=True))
    ctx = app.state.ctx
    _, clone = _make_git_repo(tmp_path / "remote")
    ctx.runner.repos.all = lambda: {REPO: clone}
    ctx.runner.repos.get = lambda key: clone if key == REPO else None
    client = TestClient(app, follow_redirects=False)
    # Only the first task may write; the second one (read-only) just reports.
    _run_workers(ctx, "import pathlib, sys\n"
                      "if 'Review src/app.py' in sys.stdin.read():\n"
                      "    pathlib.Path('src/notes.md').write_text('Looks fine.\\n')\n" + WORKER_REPORT)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    view = _wait_closed(ctx.orchestration, oid)
    assert view.state == WorkflowState.COMPLETED, [t.message for t in ctx.store.all()]
    first = next(t for t in ctx.store.all() if t.policy_key == f"{oid}:review:1")
    assert _git(clone, "show", f"{first.branch}:src/notes.md") == "Looks fine."
    assert not _git(clone, "ls-remote", "origin", "refs/heads/" + first.branch)   # never pushed
    review = lead.reviews[0]
    assert '"kind": "diff"' in review.user_prompt and "src/notes.md" in review.user_prompt
    # The checkout the owner works in was never touched.
    assert _git(clone, "status", "--porcelain") == "" and not (clone / "src" / "notes.md").exists()
    assert os.listdir(ctx.orchestration.bridge.staging_dir()) == []


def test_git_blob_helper_rejects_option_like_paths(tmp_path):
    _, clone = _make_git_repo(tmp_path)
    from baton.runner import Runner
    head = _git(clone, "rev-parse", "HEAD")
    assert Runner._git_blob(clone, head, "README.md") == subprocess.run(
        ["git", "-C", str(clone), "cat-file", "blob", f"{head}:README.md"], capture_output=True).stdout
    assert Runner._git_blob(clone, head, "--help") is None
