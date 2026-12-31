"""HU-09: all-or-nothing folder publication and positive deletion evidence.

Findings 1 and 2 of Town Hall's HU-04 recheck (docs/hu-04-audit.md there):
a write error on the second of two files left the first one published, and a
recorded deletion passed the host evidence check when the work folder could not
be read at all.

Hermetic like the HU-08 suite: I/O failures and crashes are injected by
replacing `os.replace` for chosen file names only; workers are small Python
scripts; folders and repositories live under pytest's temporary directory.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_hu08_containment import WORKER_REPORT
from test_orchestration import approve, confirm, create, finish, make_app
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
from townhall.workflow import AttemptKey, Capability, Operation, Resource, ResourceKind
from townhall.workflow_review import EvidenceItem, EvidenceKind, FindingStatus
from townhall.workflow_store import HostOutcome

from baton import attempt_workspace
from baton.orchestration_review import HostEvidenceReader, _deleted_digest


class Crash(BaseException):
    """Stands for the process dying mid-publication: not an ordinary error, so
    nothing is undone on the spot and only the journal survives."""


def _flaky_replace(monkeypatch, plan):
    """Make `os.replace` fail for chosen destination names.

    `plan` maps a file name to `(exception, calls_that_succeed_first)`; set
    `state["on"] = False` to let every call through again (the "repaired disk")."""
    real = os.replace
    state = {"on": True, "seen": {}}

    def replace(src, dst, *args, **kwargs):
        name = Path(dst).name
        if state["on"] and name in plan:
            exc, ok_first = plan[name]
            state["seen"][name] = state["seen"].get(name, 0) + 1
            if state["seen"][name] > ok_first:
                raise exc
        return real(src, dst, *args, **kwargs)

    monkeypatch.setattr(attempt_workspace.os, "replace", replace)
    return state


def _leftover_temp_files(folder: Path) -> list[str]:
    return [p.name for p in folder.rglob(".baton-publish-*")]


# --------------------------------------------------------- publish() itself
def _staged(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    for name, body in (("a.md", b"A\n"), ("b.md", b"B\n"), ("gone.md", b"G\n")):
        (src / name).write_bytes(body)
    staged = attempt_workspace.stage(src, tmp_path / "attempts", lambda rel: True)
    (staged.root / "a.md").write_bytes(b"A2\n")
    (staged.root / "b.md").write_bytes(b"B2\n")
    (staged.root / "new" / "deep").mkdir(parents=True)
    (staged.root / "new" / "deep" / "c.md").write_bytes(b"C\n")
    (staged.root / "gone.md").unlink()
    change = attempt_workspace.changes(staged)
    assert change.changed == ["a.md", "b.md", "new/deep/c.md"] and change.deleted == ["gone.md"]
    return src, staged, change, tmp_path / "journals"


def _original(src: Path) -> bool:
    return ((src / "a.md").read_bytes(), (src / "b.md").read_bytes(), (src / "gone.md").read_bytes()) \
        == (b"A\n", b"B\n", b"G\n") and not (src / "new").exists() and not _leftover_temp_files(src)


def test_an_io_error_on_the_second_file_puts_the_first_one_back(tmp_path, monkeypatch):
    src, staged, change, journals = _staged(tmp_path)
    _flaky_replace(monkeypatch, {"b.md": (OSError("disk full"), 0)})
    with pytest.raises(attempt_workspace.StagingError, match="every file was put back") as caught:
        attempt_workspace.publish(staged, change, journal_dir=journals, label="k")
    assert not isinstance(caught.value, attempt_workspace.PublicationUnresolved)
    assert _original(src)
    assert attempt_workspace.pending_publications(journals) == [] and not list(journals.iterdir())
    attempt_workspace.discard(staged)


def test_an_undo_that_fails_keeps_the_journal_and_a_restart_finishes_it(tmp_path, monkeypatch):
    src, staged, change, journals = _staged(tmp_path)
    # b.md never lands; a.md lands once, then its restore fails too.
    state = _flaky_replace(monkeypatch, {"b.md": (OSError("disk full"), 0), "a.md": (OSError("disk full"), 1)})
    with pytest.raises(attempt_workspace.PublicationUnresolved, match="could not be put back: a.md") as caught:
        attempt_workspace.publish(staged, change, journal_dir=journals, label="obj:task:1")
    assert (src / "a.md").read_bytes() == b"A2\n" and (src / "b.md").read_bytes() == b"B\n"
    attempt_workspace.discard(staged)                 # the staging copy is not needed to undo

    state["on"] = False                               # after the restart the disk works again
    pending = attempt_workspace.pending_publications(journals)
    assert [(p.label, p.paths) for p in pending] == [("obj:task:1", ["a.md", "b.md", "new/deep/c.md", "gone.md"])]
    assert pending[0].folder == caught.value.publication.folder
    assert pending[0].rollback() == []
    pending[0].forget()
    assert _original(src) and attempt_workspace.pending_publications(journals) == []


def test_the_undo_never_overwrites_a_later_owner_edit(tmp_path, monkeypatch):
    src, staged, change, journals = _staged(tmp_path)
    state = _flaky_replace(monkeypatch, {"b.md": (OSError("disk full"), 0), "a.md": (OSError("disk full"), 1)})
    with pytest.raises(attempt_workspace.PublicationUnresolved):
        attempt_workspace.publish(staged, change, journal_dir=journals)
    state["on"] = False
    (src / "a.md").write_bytes(b"owner edit\n")       # the owner fixed it by hand meanwhile
    [pub] = attempt_workspace.pending_publications(journals)
    assert pub.rollback() == ["a.md (changed since it was published)"]
    assert (src / "a.md").read_bytes() == b"owner edit\n"
    assert attempt_workspace.pending_publications(journals)      # still unresolved: the journal stays


def test_an_unavailable_folder_is_not_taken_as_undone(tmp_path, monkeypatch):
    src, staged, change, journals = _staged(tmp_path)
    state = _flaky_replace(monkeypatch, {"b.md": (OSError("disk full"), 0), "a.md": (OSError("disk full"), 1)})
    with pytest.raises(attempt_workspace.PublicationUnresolved):
        attempt_workspace.publish(staged, change, journal_dir=journals)
    state["on"] = False
    src.rename(tmp_path / "offline")                  # e.g. an unplugged drive
    [pub] = attempt_workspace.pending_publications(journals)
    assert all("not available" in left for left in pub.rollback())
    (tmp_path / "offline").rename(src)
    assert pub.rollback() == [] and _original(src)


def test_a_crash_mid_publication_is_undone_from_the_journal(tmp_path, monkeypatch):
    src, staged, change, journals = _staged(tmp_path)
    state = _flaky_replace(monkeypatch, {"b.md": (Crash(), 0)})
    with pytest.raises(Crash):
        attempt_workspace.publish(staged, change, journal_dir=journals, label="k")
    assert (src / "a.md").read_bytes() == b"A2\n" and _leftover_temp_files(src)   # b.md's copy was waiting
    state["on"] = False
    [pub] = attempt_workspace.pending_publications(journals)
    journal = json.loads((pub.folder / attempt_workspace.JOURNAL).read_text(encoding="utf-8"))
    assert journal["entries"][0]["before"] and journal["entries"][2]["before"] is None   # c.md was new
    assert journal["created_dirs"] == ["new", "new/deep"]
    assert pub.rollback() == []
    assert _original(src)


def test_an_unused_journal_folder_is_dropped(tmp_path):
    journals = tmp_path / "journals"
    (journals / "pub-empty").mkdir(parents=True)      # stopped before its journal was written
    assert attempt_workspace.pending_publications(journals) == [] and not (journals / "pub-empty").exists()


# ----------------------------------------------- the host service (runner)
TWO_FILES = ("import pathlib\npathlib.Path('a.md').write_bytes(b'new a\\n')\n"
             "pathlib.Path('b.md').write_bytes(b'new b\\n')\n" + WORKER_REPORT)
CAPS = (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "a.md"),
        Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "b.md"))


def _two_file_env(tmp_path):
    clock, _, briefs, store, runner, bridge, _, _, _, _ = _build_env(tmp_path, script_code=TWO_FILES)
    (briefs / "a.md").write_bytes(b"old a\n")
    (briefs / "b.md").write_bytes(b"old b\n")
    bridge.register_mandate(_make_mandate(clock, CAPS), registered_by=OWNER)
    return briefs, store, runner, bridge


def _submit(bridge, number):
    return bridge.submit_attempt(_attempt_request("write_two", number), _folder_task("write_two", caps=CAPS,
                                                                                     out_path="a.md"))


def _files(briefs):
    return (briefs / "a.md").read_bytes(), (briefs / "b.md").read_bytes()


OLD, NEW = (b"old a\n", b"old b\n"), (b"new a\n", b"new b\n")


def test_service_io_failure_publishes_nothing_and_a_retry_publishes_both(tmp_path, monkeypatch):
    briefs, store, _, bridge = _two_file_env(tmp_path)
    state = _flaky_replace(monkeypatch, {"b.md": (OSError("disk full"), 0)})
    first = _submit(bridge, 1)
    done = _wait_for_task(store, first.queue_task_id)
    assert done.status == "failed" and "every file was put back" in done.message
    assert _files(briefs) == OLD and not _leftover_temp_files(briefs)
    settled = bridge.get_attempt(first.key)
    assert settled.outcome == HostOutcome.FAILED                  # the coordinator may retry
    assert not list(bridge.publication_dir().iterdir())

    state["on"] = False
    retry = _submit(bridge, 2)
    assert _wait_for_task(store, retry.queue_task_id).status == "done"
    assert _files(briefs) == NEW and bridge.get_attempt(retry.key).outcome == HostOutcome.SUCCEEDED


def test_service_failed_undo_stays_unresolved_until_a_restart_restores_the_folder(tmp_path, monkeypatch):
    briefs, store, _, bridge = _two_file_env(tmp_path)
    state = _flaky_replace(monkeypatch, {"b.md": (OSError("disk full"), 0), "a.md": (OSError("disk full"), 1)})
    first = _submit(bridge, 1)
    done = _wait_for_task(store, first.queue_task_id)
    assert done.status == "failed" and "could not be put back" in done.message
    assert _files(briefs) == (b"new a\n", b"old b\n")
    held = bridge.get_attempt(first.key)
    assert held.status == "unresolved" and held.outcome is None
    assert bridge.lookup(first.key) == first.queue_task_id        # no settlement: neither accepted nor retried
    # A retry cannot publish over the ambiguous files.
    blocked = _submit(bridge, 2)
    assert blocked.outcome == HostOutcome.REFUSED and "Overlapping write scope" in blocked.reason

    state["on"] = False
    bridge.recover()                                               # what Baton runs when it starts
    settled = bridge.get_attempt(first.key)
    assert settled.outcome == HostOutcome.FAILED and "every file was put back" in settled.reason
    assert _files(briefs) == OLD and not list(bridge.publication_dir().iterdir())
    retry = _submit(bridge, 3)
    assert _wait_for_task(store, retry.queue_task_id).status == "done" and _files(briefs) == NEW


def test_service_restart_after_an_owner_edit_keeps_the_edit_and_stays_unresolved(tmp_path, monkeypatch):
    briefs, store, _, bridge = _two_file_env(tmp_path)
    state = _flaky_replace(monkeypatch, {"b.md": (OSError("disk full"), 0), "a.md": (OSError("disk full"), 1)})
    first = _submit(bridge, 1)
    _wait_for_task(store, first.queue_task_id)
    state["on"] = False
    (briefs / "a.md").write_bytes(b"owner edit\n")
    bridge.recover()
    held = bridge.get_attempt(first.key)
    assert held.status == "unresolved" and held.outcome is None and "a.md (changed since" in held.reason
    assert (briefs / "a.md").read_bytes() == b"owner edit\n" and list(bridge.publication_dir().iterdir())


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_service_crash_mid_publication_is_undone_on_restart(tmp_path, monkeypatch):
    briefs, store, runner, bridge = _two_file_env(tmp_path)
    state = _flaky_replace(monkeypatch, {"b.md": (Crash(), 0)})
    first = _submit(bridge, 1)
    deadline = time.monotonic() + 15
    while first.queue_task_id in runner._threads and time.monotonic() < deadline:
        time.sleep(0.05)
    assert store.get(first.queue_task_id).status == "running"     # the process "died" mid-publication
    assert _files(briefs) == (b"new a\n", b"old b\n")

    state["on"] = False
    runner.recover()                                               # the restart, in Baton's order
    bridge.recover()
    settled = bridge.get_attempt(first.key)
    assert settled.outcome == HostOutcome.FAILED and "every file was put back" in settled.reason
    assert _files(briefs) == OLD and not _leftover_temp_files(briefs)


# ------------------------------------------------------ deletion evidence
def _deletion(path: str, resource: Resource, revision: str = "") -> EvidenceItem:
    return EvidenceItem("ev:deleted:r1:1", EvidenceKind.ARTIFACT, path, _deleted_digest(path), "huo-local",
                        resource, AttemptKey(OBJECTIVE, "t", 1), input_revision=revision)


def _status(reader: HostEvidenceReader, item: EvidenceItem):
    failure = reader.resolve(item).failure
    return failure[0] if failure else None


def test_folder_deletion_needs_a_readable_folder_and_a_positive_absence(tmp_path, monkeypatch):
    root = tmp_path / "briefs"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "kept.md").write_bytes(b"k\n")
    (root / "plain.txt").write_bytes(b"p\n")

    def reader(path):
        return HostEvidenceReader(kind=ResourceKind.WORK_FOLDER, root=path, commit_sha="", report=None)

    ok = reader(root)
    assert _status(ok, _deletion("docs/gone.md", FOLDER_RES)) is None
    assert _status(ok, _deletion("missing-dir/gone.md", FOLDER_RES)) is None
    assert _status(ok, _deletion("plain.txt/gone.md", FOLDER_RES)) is None     # a file where a folder would be
    assert _status(ok, _deletion("docs/kept.md", FOLDER_RES)) == FindingStatus.CONTRADICTORY_EVIDENCE
    assert _status(ok, _deletion("../outside.md", FOLDER_RES)) == FindingStatus.UNRESOLVABLE_EVIDENCE

    # The audit's probe: an unavailable work folder used to "verify" the deletion.
    assert _status(reader(None), _deletion("docs/gone.md", FOLDER_RES)) == FindingStatus.UNRESOLVABLE_EVIDENCE
    assert _status(reader(tmp_path / "unplugged"), _deletion("docs/gone.md", FOLDER_RES)) \
        == FindingStatus.UNRESOLVABLE_EVIDENCE

    real_lstat = os.lstat

    def denied(path, *a, **k):
        if Path(path).name == "gone.md":
            raise PermissionError(13, "denied")
        return real_lstat(path, *a, **k)

    monkeypatch.setattr("baton.orchestration_review.os.lstat", denied)
    assert _status(ok, _deletion("docs/gone.md", FOLDER_RES)) == FindingStatus.UNRESOLVABLE_EVIDENCE


def test_evidence_the_host_cuts_is_marked_so_no_approval_can_rest_on_it(tmp_path):
    (tmp_path / "long.log").write_bytes(b"ok\n" * 100_000)
    (tmp_path / "short.log").write_bytes(b"ok\n" * 30_000)
    report = b"done\n" * 60_000
    reader = HostEvidenceReader(kind=ResourceKind.WORK_FOLDER, root=tmp_path, commit_sha="", report=report,
                                checks=lambda name: report)

    def resolved(evidence_id, locator, kind=EvidenceKind.ARTIFACT, **check):
        raw = report if check or locator == "worker-report" else (tmp_path / locator).read_bytes()
        found = reader.resolve(EvidenceItem(evidence_id, kind, locator, hashlib.sha256(raw).hexdigest(), "huo-local",
                                            FOLDER_RES, AttemptKey(OBJECTIVE, "t", 1), **check))
        assert found.usable
        return found.truncated

    assert resolved("ev:1", "long.log") is True and resolved("ev:2", "short.log") is False
    assert resolved("ev:report:r1", "worker-report") is True
    assert resolved("ev:3", "tests", EvidenceKind.CHECK, check_name="tests", input_revision="r",
                    observed_outcome="pass") is True


def test_repository_deletion_needs_the_recorded_commit(tmp_path):
    _, clone = _make_git_repo(tmp_path)
    (clone / "README.md").unlink()
    _git(clone, "commit", "-am", "drop readme")
    head = _git(clone, "rev-parse", "HEAD")
    res = Resource(ResourceKind.REPOSITORY, "demo/app")

    def reader(root, sha):
        return HostEvidenceReader(kind=ResourceKind.REPOSITORY, root=root, commit_sha=sha, report=None)

    assert _status(reader(clone, head), _deletion("README.md", res, head)) is None
    assert _status(reader(clone, head), _deletion("src/app.py", res, head)) == FindingStatus.CONTRADICTORY_EVIDENCE
    for broken in (reader(clone, "0" * 40), reader(clone, ""), reader(None, head)):
        assert _status(broken, _deletion("README.md", res, head)) == FindingStatus.UNRESOLVABLE_EVIDENCE


def test_service_rejects_a_deletion_while_the_folder_is_unavailable(tmp_path, monkeypatch):
    res = {"kind": "work_folder", "key": "folder:briefs"}
    caps = [{"operation": op, "resource": res, "scope": "drafts/"}
            for op in ("read_artifact", "write_artifact", "delete_artifact")]
    plan = json.dumps({
        "rationale": "Tidy the drafts.",
        "tasks": [{"task_id": "tidy", "instruction": "Delete drafts/intro.md.", "depends_on": [],
                   "capabilities": caps, "outputs": [{"output_id": "notes"}],
                   "criteria": [{"criterion_id": "ok", "verify": "intro.md is gone.", "output_id": "notes"}]}],
        "completion": [{"criterion_id": "c1", "outputs": [{"task_id": "tidy", "output_id": "notes"}]}],
    })
    app, lead = make_app(tmp_path, monkeypatch, work_folder=True, allow_writes=True, answer=plan)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx, goal="Tidy the drafts", workspace="folder:briefs")
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    folder = tmp_path / "briefs"
    svc = ctx.orchestration

    def settle_deletion():
        task = next(t for t in ctx.store.all() if t.policy_key.startswith(oid + ":") and t.status == "queued")
        ok, reason = svc.bridge.verify_completion(task, changed_paths=[], deleted_paths=["drafts/intro.md"],
                                                  root=folder, report="Deleted drafts/intro.md.")
        assert ok, reason
        finish(ctx, oid, verify=False)

    (folder / "drafts" / "intro.md").unlink()
    # The folder's drive fails to list when the review runs (still registered,
    # so the retry is admitted): absence there proves nothing.
    real_scandir, failing = os.scandir, {"on": True}

    def scandir(path="."):
        if failing["on"] and Path(path).resolve() == folder.resolve():
            raise OSError(5, "I/O error")
        return real_scandir(path)

    monkeypatch.setattr("baton.orchestration_review.os.scandir", scandir)
    settle_deletion()
    assert svc.load(oid).task_states["tidy"].value != "accepted" and not lead.reviews
    notes = [e.payload["review_verdict"] for e in svc.journal.events(oid)
             if e.kind.value == "note" and "review_verdict" in e.payload]
    assert notes[-1]["accepted"] is False and "cannot be confirmed" in notes[-1]["summary"]

    failing["on"] = False                            # readable again, and the file is really absent
    settle_deletion()
    assert svc.load(oid).task_states["tidy"].value == "accepted" and len(lead.reviews) == 1
    assert "drafts/intro.md is absent" in lead.reviews[0].user_prompt
