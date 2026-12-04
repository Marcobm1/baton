"""GN-129: the host runs a plan's named checks and gives the reviewer the result.

Hermetic: no Docker. The check's container is replaced by a small Python
command (the same injection the worker tests use), run in the attempt's staging
folder; everything around it (lookup, mandate refusal, time limit, record,
evidence, review) is the real code.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_orchestration import REPO, approve, confirm, create, make_app
from test_workflow_bridge import (
    FOLDER_RES,
    OWNER,
    REPO_RES,
    _attempt_request,
    _build_env,
    _folder_task,
    _make_mandate,
    _repo_task,
    _wait_for_task,
)
from townhall.workflow import Capability, Operation
from townhall.workflow_review import FindingStatus
from townhall.workflow_store import HostOutcome

from baton import named_checks
from baton.orchestration_review import HostEvidenceReview
from baton.sandbox import CONTAINER_WORKSPACE, sandbox_check_docker_command

WRITE_SUMMARY = ("import pathlib\npathlib.Path('summary.md').write_bytes(b'Total: 12\\n')\n"
                 'print("BATON_SUMMARY_BEGIN\\nWrote it; python -m pytest -q passes.\\nBATON_SUMMARY_END")')
UNIT_TESTS = Capability(Operation.RUN_CHECK, FOLDER_RES, "unit-tests")


def _write_checks(data_dir: Path, workspaces: dict) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / named_checks.CHECKS_FILE).write_text(
        json.dumps({"version": 1, "workspaces": workspaces}), encoding="utf-8")


def _owner_checks(data_dir: Path, key: str = "folder:briefs", **extra) -> None:
    _write_checks(data_dir, {key: {"unit-tests": {"command": ["python", "-m", "pytest", "-q"], **extra}}})


def _check_script(bridge, code: str, calls: list | None = None) -> None:
    """Stand-in for the check's container: run `code` with this Python, in the staging folder."""
    def build(folder, cmd, **kwargs):
        if calls is not None:
            calls.append({"folder": Path(folder), "cmd": cmd, **kwargs})
        return [sys.executable, "-c", code]
    bridge.check_command_builder = build


# ------------------------------------------------------------- owner's table
def test_table_parses_and_refuses_anything_unclear(tmp_path):
    table = named_checks.parse(json.dumps({"version": 1, "workspaces": {
        "Marcobm1/Pilot": {"unit-tests": {"command": ["python", "-m", "pytest", "-q"], "timeout_seconds": 60}},
    }}))
    check = named_checks.for_workspace(table, "marcobm1/pilot")["unit-tests"]
    assert check.command == ("python", "-m", "pytest", "-q") and check.timeout == 60
    assert check.command_text == "python -m pytest -q"
    assert named_checks.load(tmp_path / "missing.json") == {}

    bad = [
        "{not json",
        json.dumps({"workspaces": {}}),                                        # no version
        json.dumps({"version": 1, "workspaces": {"r": {"../x": {"command": ["a"]}}}}),
        json.dumps({"version": 1, "workspaces": {"r": {"t": {"command": "pytest -q && rm -rf /"}}}}),
        json.dumps({"version": 1, "workspaces": {"r": {"t": {"command": []}}}}),
        json.dumps({"version": 1, "workspaces": {"r": {"t": {"command": ["a"], "timeout_seconds": 0}}}}),
        json.dumps({"version": 1, "workspaces": {"r": {"t": {"command": ["a"], "timeout_seconds": 9999}}}}),
        json.dumps({"version": 1, "workspaces": {"r": {"t": {"command": ["a"], "shell": True}}}}),
        json.dumps({"version": 1, "workspaces": {"R": {}, "r": {}}}),          # same workspace twice
    ]
    for text in bad:
        with pytest.raises(named_checks.ChecksConfigError):
            named_checks.parse(text)


def test_check_container_has_no_network_and_mounts_the_copy_read_only(tmp_path):
    cmd = sandbox_check_docker_command(tmp_path, ["python", "-m", "pytest", "-q"], container_name="c1",
                                       image="img:1", docker_bin="docker", extra_env={"PYTHONDONTWRITEBYTECODE": "1"})
    assert "--network=none" in cmd and "--cap-drop=ALL" in cmd
    mounts = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--mount"]
    assert mounts == [f"type=bind,src={Path(tmp_path).resolve()},dst={CONTAINER_WORKSPACE},readonly"]
    assert cmd[-5:] == ["img:1", "python", "-m", "pytest", "-q"]          # no shell, no sign-in volume
    with pytest.raises(ValueError, match="Forbidden"):
        sandbox_check_docker_command(tmp_path, ["x"], container_name="c", docker_bin="docker",
                                     extra_env={"GITHUB_TOKEN": "t"})


def test_execute_reports_exit_code_bounds_the_output_and_stops_at_the_limit(tmp_path):
    check = named_checks.NamedCheck("unit-tests", ("pytest",), timeout=30)
    stopped = []
    ok = named_checks.execute(check, [sys.executable, "-c", "print('1 passed')"], cwd=tmp_path, env=None,
                              stop=lambda: stopped.append(1))
    assert (ok.outcome, ok.exit_code) == ("pass", 0) and b"1 passed" in ok.tail

    noisy = "import sys; sys.stdout.write('x' * 20000 + 'END'); sys.exit(2)"
    bad = named_checks.execute(check, [sys.executable, "-c", noisy], cwd=tmp_path, env=None, stop=lambda: None)
    assert (bad.outcome, bad.exit_code) == ("fail", 2)
    assert len(bad.tail) == named_checks.MAX_TAIL_BYTES and bad.tail.endswith(b"END") and bad.output_bytes == 20003
    text = named_checks.record(bad).decode()
    assert "Exit code: 2" in text and "Outcome: fail" in text and f"the last {named_checks.MAX_TAIL_BYTES}" in text

    slow = named_checks.NamedCheck("slow", ("sleep",), timeout=1)
    late = named_checks.execute(slow, [sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path,
                                env=None, stop=lambda: stopped.append(1))
    assert late.outcome == "error" and late.exit_code is None and stopped == [1]
    assert "time limit of 1 s" in named_checks.record(late).decode()


# ---------------------------------------------- unknown names refuse at the mandate
def test_mandate_with_an_unknown_check_is_refused(tmp_path):
    clock, _, _, store, _, bridge, _, _, _, _ = _build_env(tmp_path)
    mandate = _make_mandate(clock, (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"), UNIT_TESTS))
    with pytest.raises(ValueError, match="Unknown named check 'unit-tests'"):
        bridge.register_mandate(mandate, registered_by=OWNER)

    _write_checks(store.dir, {})
    (store.dir / named_checks.CHECKS_FILE).write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        bridge.register_mandate(mandate, registered_by=OWNER)

    _owner_checks(store.dir)
    assert bridge.register_mandate(mandate, registered_by=OWNER).mandate.revision == 1


def test_a_check_removed_after_the_mandate_refuses_the_attempt(tmp_path):
    clock, _, _, store, runner, bridge, _, _, _, _ = _build_env(tmp_path)
    runner.dispatch = lambda: None
    _owner_checks(store.dir)
    bridge.register_mandate(_make_mandate(clock, (
        Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"), UNIT_TESTS,
    )), registered_by=OWNER)
    _write_checks(store.dir, {})
    spec = _folder_task(caps=(Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"), UNIT_TESTS))
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1), spec)
    assert rec.outcome == HostOutcome.REFUSED and "Unknown named check" in rec.reason


# --------------------------------------------------- running and reviewing
def _reviewer(bridge, asked: list):
    def reviewer_for(objective_id, worker_id):
        asked.append(worker_id)
        return None                       # only reached when every host check passed
    return HostEvidenceReview(None, bridge, adapters=lambda: None, reviewer_for=reviewer_for)


def _review(bridge, rec, spec, asked):
    final = bridge.get_attempt(rec.key)
    attempt = SimpleNamespace(request=SimpleNamespace(worker_id="claude-code"))
    return _reviewer(bridge, asked).review(spec, attempt, final.to_settlement())


def _folder_run(tmp_path, check_code: str, calls: list | None = None):
    clock, _, briefs, store, _, bridge, _, _, _, _ = _build_env(tmp_path, script_code=WRITE_SUMMARY)
    (briefs / "summary.md").write_text("old\n", encoding="utf-8")
    _owner_checks(store.dir, timeout_seconds=20)
    caps = (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"), UNIT_TESTS)
    bridge.register_mandate(_make_mandate(clock, caps), registered_by=OWNER)
    _check_script(bridge, check_code, calls)
    spec = _folder_task(caps=caps)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1), spec)
    done = _wait_for_task(store, rec.queue_task_id)
    return briefs, store, bridge, rec, spec, done


def test_passing_check_runs_on_the_staged_files_and_becomes_evidence(tmp_path):
    code = ("import pathlib, sys\n"
            "ok = pathlib.Path('summary.md').read_bytes() == b'Total: 12\\n'\n"
            "print('1 passed' if ok else 'summary not written'); sys.exit(0 if ok else 1)")
    calls: list = []
    briefs, store, bridge, rec, spec, done = _folder_run(tmp_path, code, calls)
    assert done.status == "done", done.message
    assert (briefs / "summary.md").read_bytes() == b"Total: 12\n"
    # The owner's command, in the staging copy (gone now), with the quiet-Python settings.
    assert calls[0]["cmd"] == ["python", "-m", "pytest", "-q"] and calls[0]["folder"] != briefs
    assert calls[0]["extra_env"]["PYTHONDONTWRITEBYTECODE"] == "1"
    assert "Named check unit-tests: pass (exit code 0)" in store.log_path(done.id).read_text(encoding="utf-8")

    final = bridge.get_attempt(rec.key)
    check = next(e for e in final.evidence if e["kind"] == "check")
    assert check["observed_outcome"] == "pass" and check["exit_code"] == 0
    assert check["input_revision"].startswith("tree:")
    raw = bridge.read_check(done.policy_key, "unit-tests")
    assert b"Command: python -m pytest -q" in raw and b"1 passed" in raw

    asked: list = []
    verdict = _review(bridge, rec, spec, asked)
    # Every host check passed, so the colleague would be asked (none here).
    assert asked == ["claude-code"] and "No independent colleague" in verdict.summary


def test_failing_check_is_rejected_by_the_host_before_any_model(tmp_path):
    code = "print('FAILED tests/test_text.py::test_palindrome'); raise SystemExit(1)"
    _, _, bridge, rec, spec, done = _folder_run(tmp_path, code)
    assert done.status == "done"            # the check is evidence; the worker's run itself succeeded
    final = bridge.get_attempt(rec.key)
    assert final.outcome == HostOutcome.SUCCEEDED
    assert next(e for e in final.evidence if e["kind"] == "check")["observed_outcome"] == "fail"
    asked: list = []
    verdict = _review(bridge, rec, spec, asked)
    assert not verdict.accepted and asked == []
    assert verdict.findings[0].status == FindingStatus.FAILED and "unit-tests" in verdict.summary


def test_tampered_or_missing_check_record_rejects(tmp_path):
    _, _, bridge, rec, spec, done = _folder_run(tmp_path, "print('ok')")
    path = bridge._check_path(done.policy_key, "unit-tests")
    path.write_bytes(path.read_bytes() + b"edited")
    verdict = _review(bridge, rec, spec, [])
    assert not verdict.accepted and verdict.findings[0].status == FindingStatus.CONTRADICTORY_EVIDENCE
    path.unlink()
    verdict = _review(bridge, rec, spec, [])
    assert not verdict.accepted and verdict.findings[0].status == FindingStatus.UNRESOLVABLE_EVIDENCE


def test_a_declared_check_without_a_host_result_is_missing_evidence(tmp_path):
    _, _, bridge, rec, spec, done = _folder_run(tmp_path, "print('ok')")
    with bridge._lock:
        from baton.db import connect
        with connect(bridge.store.dir) as conn:
            row = bridge._find_by_policy_key(conn, done.policy_key)
            kept = [e for e in json.loads(row["evidence_json"]) if e["kind"] != "check"]
            conn.execute("UPDATE host_attempts SET evidence_json=? WHERE policy_key=?",
                         (json.dumps(kept), done.policy_key))
    verdict = _review(bridge, rec, spec, [])
    assert not verdict.accepted and verdict.findings[0].status == FindingStatus.MISSING_EVIDENCE
    assert "has no result recorded by the host" in verdict.summary


def test_repository_check_names_the_commit_it_was_made_from(tmp_path):
    script = ("import pathlib\npathlib.Path('src/app.py').write_bytes(b'def total(a, b):\\n    return a + b + 0\\n')\n"
              'print("BATON_SUMMARY_BEGIN\\nDone.\\nBATON_SUMMARY_END")')
    clock, _, _, store, _, bridge, _, _, _, _ = _build_env(tmp_path, script_code=script)
    check = Capability(Operation.RUN_CHECK, REPO_RES, "unit-tests")
    caps = (Capability(Operation.READ_ARTIFACT, REPO_RES, "src/"), Capability(Operation.WRITE_ARTIFACT, REPO_RES, "src/"),
            check)
    _owner_checks(store.dir, key=REPO_RES.key.upper())          # repository keys ignore case
    bridge.register_mandate(_make_mandate(clock, caps), registered_by=OWNER)
    _check_script(bridge, "print('3 passed')")
    spec = _repo_task(caps=caps)
    rec = bridge.submit_attempt(_attempt_request("fix_app", 1), spec)
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "done", done.message
    final = bridge.get_attempt(rec.key)
    commit = next(e["sha"] for e in final.evidence if e["kind"] == "commit")
    assert next(e for e in final.evidence if e["kind"] == "check")["input_revision"] == commit
    asked: list = []
    _review(bridge, rec, spec, asked)
    assert asked == ["claude-code"]                         # fresh, verified, passed


# ------------------------------------------------------------ the page and the lead
def test_lead_sees_the_owner_checks_and_the_mandate_draft_shows_the_command(tmp_path, monkeypatch):
    plan = json.loads(__import__("test_orchestration").plan_json())
    for task in plan["tasks"]:
        task["capabilities"].append({"operation": "run_check", "resource": {"kind": "repository", "key": REPO},
                                     "scope": "unit-tests"})
    app, lead = make_app(tmp_path, monkeypatch, answer=json.dumps(plan))
    ctx = app.state.ctx
    _owner_checks(ctx.store.dir, key=REPO, timeout_seconds=120)
    from fastapi.testclient import TestClient
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    prompt = lead.requests[0].user_prompt
    assert "unit-tests: runs `python -m pytest -q`" in prompt

    page = client.get(f"/townhall/orchestrations/{oid}")
    assert "Named checks" in page.text and "python -m pytest -q" in page.text and "at most 120 s" in page.text

    # The owner removes the check before approving: the page says so and Huo refuses the mandate.
    _write_checks(ctx.store.dir, {})
    page = client.get(f"/townhall/orchestrations/{oid}")
    assert "not set up in named-checks.json" in page.text
    res = approve(client, ctx, oid)
    assert ctx.orchestration.load(oid).mandate is None
    assert "Unknown named check" in client.get(res.headers["location"]).text
