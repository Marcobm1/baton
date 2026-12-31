"""AI-02 evidence review on Huo's normal orchestration path (HU-08).

A host success is not enough to accept a task. `HostEvidenceReview` is what the
Town Hall `WorkflowCoordinator` asks (`accepts(task, result)`) when an attempt
settles as succeeded:

1. The host checks its own record first, without any model: the settlement
   must match the host attempt (result and job IDs), every evidence item must
   resolve and match its SHA-256 (files in the work folder, blobs of the
   recorded commit, the stored worker report, the records of the named checks
   the host ran (GN-129)), every output the task declares as a file must be
   among them, and every `run_check` it declares needs a host result; a check
   that did not pass rejects the result here. Missing, mismatched or unavailable
   evidence rejects the result here. A recorded deletion needs positive proof
   (HU-09): the recorded commit or the work folder must be readable and the path
   absent from it; a folder or commit the host cannot read proves nothing.
2. Only then an independent colleague reviews it with Town Hall's AI-02
   `EvidenceReviewer`: a different provider from the worker, read-only, in an
   empty folder, seeing nothing but the resolved evidence. A pass must cite
   evidence; reviewer errors fail closed.

Every verdict is written to the workflow journal (a NOTE with
`review_verdict`). A later call for the same result, also after a restart,
returns that verdict instead of reviewing again.
"""

from __future__ import annotations

import hashlib
import logging
import os
import stat
import subprocess
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

from townhall import Participant
from townhall.workflow import Operation, Resource, ResourceKind, Task, new_id
from townhall.workflow_host import HostEvidencePayload, HostReconciliationError
from townhall.workflow_policy import task_capabilities
from townhall.workflow_review import (
    CriterionFinding,
    EvidenceItem,
    EvidenceKind,
    EvidenceReviewer,
    FindingStatus,
    ResolvedEvidence,
    ReviewVerdict,
    record_review_verdict,
)
from townhall.workflow_store import AttemptRecord, AttemptSettlement, EventKind, HostOutcome, WorkflowJournal

from .ping import _NO_WINDOW

log = logging.getLogger(__name__)

HOST_CHECKER = "huo-evidence-check"
REPORT_LOCATOR = "worker-report"
# More than any reviewer's prompt takes (`max_prompt_chars`), so Town Hall decides what fits. Evidence cut
# here is marked, and Town Hall refuses a pass that cites evidence the reviewer did not see whole (HX-146).
MAX_CONTENT = 256 * 1024


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _deleted_digest(path: str) -> str:
    return _sha(f"deleted:{path}".encode())


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=120, **_NO_WINDOW)


class HostEvidenceReader:
    """Resolve evidence only from what the host controls: the registered folder,
    the recorded commit in the local clone, and the stored worker report."""

    def __init__(self, *, kind: ResourceKind, root: Path | None, commit_sha: str, report: bytes | None,
                 checks: Callable[[str], bytes | None] | None = None) -> None:
        self.kind = kind
        self.root = Path(root).resolve() if root is not None else None
        self.commit_sha = commit_sha
        self.report = report
        # GN-129: a named check's record as the host stored it, by check name.
        self.checks = checks or (lambda _name: None)

    def _missing(self, item: EvidenceItem, why: str) -> ResolvedEvidence:
        return ResolvedEvidence(item, unresolvable_reason=why)

    def _file_bytes(self, rel: str) -> bytes | None:
        """The artifact as published: a blob of the commit, or the folder's file."""
        if self.root is None:
            return None
        if self.kind == ResourceKind.REPOSITORY:
            if not self.commit_sha or rel.startswith("-"):
                return None
            r = _git(self.root, "cat-file", "blob", f"{self.commit_sha}:{rel}")
            return r.stdout if r.returncode == 0 else None
        try:
            target = (self.root / rel).resolve()
            target.relative_to(self.root)
        except (OSError, ValueError):
            return None
        if target.is_symlink() or not target.is_file():
            return None
        try:
            return target.read_bytes()
        except OSError:
            return None

    def _absent(self, rel: str) -> tuple[bool | None, str]:
        """Whether `rel` is positively absent (HU-09): True when the host read the
        commit or the folder and the path is not there, False when it is there,
        None (with the reason) when the host cannot tell. An unreadable folder, a
        missing commit or a read error is never taken as proof of deletion."""
        parts = PurePosixPath(rel).parts
        if not parts or rel.startswith(("/", "-")) or any(p in ("", ".", "..") or "\\" in p for p in parts):
            return None, f"The deleted path {rel!r} is not a plain relative path."
        if self.root is None:
            return None, "The workspace is not available, so the deletion cannot be confirmed."
        if self.kind == ResourceKind.REPOSITORY:
            if not self.commit_sha:
                return None, "No recorded commit to confirm the deletion in."
            if _git(self.root, "cat-file", "-e", f"{self.commit_sha}^{{commit}}").returncode != 0:
                return None, f"Commit {self.commit_sha[:12]} is not in the local clone."
            listed = _git(self.root, "--literal-pathspecs", "ls-tree", "-z", "--name-only",
                          self.commit_sha, "--", rel)
            if listed.returncode != 0:
                return None, f"The deletion of {rel!r} could not be checked in commit {self.commit_sha[:12]}."
            return not listed.stdout.strip(b"\0"), ""
        try:
            with os.scandir(self.root):
                pass
        except OSError as exc:
            return None, f"The work folder cannot be read ({type(exc).__name__}), so the deletion cannot be confirmed."
        current = self.root
        for depth, part in enumerate(parts, start=1):
            current = current / part
            try:
                mode = os.lstat(current).st_mode
            except FileNotFoundError:
                return True, ""
            except OSError as exc:
                return None, f"The deletion of {rel!r} could not be checked ({type(exc).__name__})."
            if depth == len(parts):
                return False, ""
            if stat.S_ISLNK(mode):
                return None, f"The deletion of {rel!r} cannot be checked through a link."
            if not stat.S_ISDIR(mode):
                return True, ""          # a file stands where a folder of the path would be
        return False, ""

    def resolve(self, item: EvidenceItem) -> ResolvedEvidence:
        if item.kind == EvidenceKind.CHECK:
            raw = self.checks(item.check_name)
            if raw is None:
                return self._missing(item, f"The host has no record of check {item.check_name!r}.")
            # A repository check must name the recorded commit; anything else is stale.
            return ResolvedEvidence(
                item, content=raw[:MAX_CONTENT].decode("utf-8", errors="replace"),
                verified_digest=_sha(raw) == item.digest, truncated=len(raw) > MAX_CONTENT,
                expected_revision=self.commit_sha if self.kind == ResourceKind.REPOSITORY else "",
            )
        if item.kind == EvidenceKind.DIFF:
            if self.root is None or self.kind != ResourceKind.REPOSITORY:
                return self._missing(item, "No repository to read the commit from.")
            if _git(self.root, "cat-file", "-e", f"{item.locator}^{{commit}}").returncode != 0:
                return self._missing(item, f"Commit {item.locator[:12]} is not in the local clone.")
            shown = _git(self.root, "show", "--no-color", "--stat", "--patch", "--format=%H%n%s%n", item.locator)
            text = shown.stdout[:MAX_CONTENT].decode("utf-8", errors="replace")
            return ResolvedEvidence(
                item, content=text or "(empty commit)",
                verified_digest=_sha(item.locator.encode()) == item.digest, truncated=len(shown.stdout) > MAX_CONTENT,
                expected_revision=self.commit_sha,
            )
        if item.locator == REPORT_LOCATOR and item.evidence_id.startswith("ev:report:"):
            if self.report is None:
                return self._missing(item, "The worker report is not stored on the host.")
            return ResolvedEvidence(item, content=self.report[:MAX_CONTENT].decode("utf-8", errors="replace"),
                                    verified_digest=_sha(self.report) == item.digest, truncated=len(self.report) > MAX_CONTENT)
        if item.evidence_id.startswith("ev:deleted:"):
            absent, why = self._absent(item.locator)
            if absent is None:
                return self._missing(item, why)
            if not absent:
                return ResolvedEvidence(item, content=f"{item.locator} still exists.", verified_digest=False)
            return ResolvedEvidence(
                item, content=f"{item.locator} is absent, as recorded.",
                verified_digest=_deleted_digest(item.locator) == item.digest,
                expected_revision=self.commit_sha if self.kind == ResourceKind.REPOSITORY else "",
            )
        raw = self._file_bytes(item.locator)
        if raw is None:
            return self._missing(item, f"Artifact {item.locator!r} is not available.")
        return ResolvedEvidence(item, content=raw[:MAX_CONTENT].decode("utf-8", errors="replace") or "(empty file)",
                                verified_digest=_sha(raw) == item.digest, truncated=len(raw) > MAX_CONTENT)


def recorded_verdicts(journal: WorkflowJournal, objective_id: str) -> dict[str, dict[str, Any]]:
    """Verdicts already in the journal, by reviewed result ID (the latest wins)."""
    out: dict[str, dict[str, Any]] = {}
    for ev in journal.events(objective_id):
        if ev.kind != EventKind.NOTE:
            continue
        verdict = ev.payload.get("review_verdict") if isinstance(ev.payload, dict) else None
        if isinstance(verdict, dict) and verdict.get("target_kind") == "result" and verdict.get("target_id"):
            out[str(verdict["target_id"])] = verdict
    return out


class HostEvidenceReview:
    """The coordinator's reviewer on Huo: host evidence checks, then AI-02."""

    def __init__(
        self,
        journal: WorkflowJournal,
        bridge: Any,
        *,
        adapters: Callable[[], Any],
        reviewer_for: Callable[[str, str], Participant | None],
        timeout_seconds: float = 300.0,
    ) -> None:
        self.journal = journal
        self.bridge = bridge
        self.adapters = adapters
        self.reviewer_for = reviewer_for
        self.timeout_seconds = timeout_seconds

    # ------------------------------------------------------------- protocol
    def accepts(self, task: Task, result: AttemptSettlement) -> bool:
        if result.outcome != HostOutcome.SUCCEEDED or not result.result_id:
            return False
        known = recorded_verdicts(self.journal, task.objective_id).get(result.result_id)
        if known is not None:
            return bool(known.get("accepted"))
        view = self.journal.load(task.objective_id)
        attempt = view.attempts.get(result.key) if view is not None else None
        if attempt is None:
            return False
        try:
            verdict = self.review(task, attempt, result)
        except Exception as exc:
            log.warning("Reviewing %s failed: %s", result.result_id, type(exc).__name__)
            verdict = self._reject(task, result.result_id, FindingStatus.REVIEWER_ERROR,
                                   f"The review could not run ({type(exc).__name__}).")
        record_review_verdict(self.journal, verdict, actor_id=verdict.reviewer_id)
        return verdict.accepted

    # --------------------------------------------------------------- review
    def _reject(self, task: Task, target: str, status: FindingStatus, reason: str,
                evidence_ids: tuple[str, ...] = ()) -> ReviewVerdict:
        criteria = [c.criterion_id for c in task.criteria] or ["result"]
        findings = tuple(CriterionFinding(cid, status, evidence_ids, reason) for cid in criteria)
        return ReviewVerdict(new_id(), task.objective_id, "result", target, HOST_CHECKER, False, findings,
                             summary=reason[:2000])

    def evidence(self, task: Task, attempt: AttemptRecord, result: AttemptSettlement
                 ) -> tuple[list[EvidenceItem], HostEvidenceReader] | str:
        """The host's evidence for this settled attempt, or why there is none."""
        key = result.key
        host = self.bridge.get_attempt(key)
        if host is None:
            return "The host has no record of this attempt."
        if host.outcome != HostOutcome.SUCCEEDED or host.result_id != result.result_id \
                or host.queue_task_id != result.job_id:
            return "The settlement does not match the host's record of this attempt."
        resource: Resource | None = next((c.resource for c in task_capabilities(task)), None)
        if resource is None:
            return "The task names no workspace."
        try:
            payload = HostEvidencePayload.from_host_evidence(
                result_id=result.result_id, job_id=result.job_id or "", key=key, raw_entries=host.evidence,
            )
        except HostReconciliationError as exc:
            return f"The host evidence is malformed: {exc}"
        items = list(payload.to_evidence_items(self.bridge.host_id, resource))
        for idx, entry in enumerate(host.evidence, start=1):
            kind, path = entry.get("kind"), str(entry.get("path", ""))
            if kind == "artifact" and entry.get("action") == "write" and not entry.get("sha256"):
                return f"The host could not hash the written file {path!r}."
            if kind == "artifact" and entry.get("action") == "delete":
                items.append(EvidenceItem(f"ev:deleted:{result.result_id}:{idx}", EvidenceKind.ARTIFACT, path,
                                          _deleted_digest(path), self.bridge.host_id, resource, key,
                                          input_revision=payload.commit_sha))
            elif kind == "report" and entry.get("sha256"):
                items.append(EvidenceItem(f"ev:report:{result.result_id}", EvidenceKind.ARTIFACT, REPORT_LOCATOR,
                                          str(entry["sha256"]), self.bridge.host_id, resource, key))
        resolved = self.bridge.resolve_resource(resource)
        reader = HostEvidenceReader(
            kind=resource.kind, root=resolved.path if resolved is not None else None,
            commit_sha=payload.commit_sha, report=self.bridge.read_report(host.policy_key),
            checks=lambda name: self.bridge.read_check(host.policy_key, name),
        )
        return items, reader

    def owner_verdict(self, task: Task, result: AttemptSettlement) -> ReviewVerdict | None:
        """GN-96: the owner checked an interrupted run by hand and kept its result.

        Read from the host's durable record, so it holds after a restart too. The
        host has no evidence of its own for such a run, so the verdict cites the
        owner's recorded decision and says so; nothing else is accepted this way."""
        host = self.bridge.get_attempt(result.key)
        owner = getattr(host, "owner_settlement", None) if host is not None else None
        if not owner or owner.get("outcome") != HostOutcome.SUCCEEDED.value \
                or host.outcome != HostOutcome.SUCCEEDED or host.result_id != result.result_id:
            return None
        decision = str(owner.get("decision_id") or "")
        actor = str(owner.get("actor") or "")
        if not decision or not actor:
            return None
        summary = "Accepted by the owner after checking an interrupted run; the host holds no evidence of its own."
        if owner.get("note"):
            summary += f" Note: {owner['note']}"
        criteria = [c.criterion_id for c in task.criteria] or ["result"]
        findings = tuple(
            CriterionFinding(cid, FindingStatus.PASSED, (f"owner-decision:{decision}",),
                             "The owner verified the result by hand.")
            for cid in criteria
        )
        return ReviewVerdict(new_id(), task.objective_id, "result", result.result_id or "", actor, True,
                             findings, summary=summary[:2000])

    def review(self, task: Task, attempt: AttemptRecord, result: AttemptSettlement) -> ReviewVerdict:
        target = result.result_id or ""
        owner = self.owner_verdict(task, result)
        if owner is not None:
            return owner
        found = self.evidence(task, attempt, result)
        if isinstance(found, str):
            return self._reject(task, target, FindingStatus.UNRESOLVABLE_EVIDENCE, found)
        items, reader = found
        if not items:
            return self._reject(task, target, FindingStatus.MISSING_EVIDENCE,
                                "The host recorded no evidence for this result.")
        usable: dict[str, ResolvedEvidence] = {}
        for item in items:
            res = reader.resolve(item)
            failure = res.failure
            if failure is not None:
                return self._reject(task, target, failure[0], failure[1], (item.evidence_id,))
            usable[item.evidence_id] = res
        written = {i.locator for i in items
                   if i.kind == EvidenceKind.ARTIFACT and i.evidence_id.startswith("ev:artifact:")}
        for out in task.outputs:
            if out.artifact is not None and out.artifact.path.strip("/") not in written:
                return self._reject(
                    task, target, FindingStatus.MISSING_EVIDENCE,
                    f"Expected output {out.output_id!r} ({out.artifact.path}) has no verified file.",
                )
        # GN-129: every named check the task declares needs the host's own result.
        ran = {i.check_name for i in items if i.kind == EvidenceKind.CHECK}
        for cap in task_capabilities(task):
            if cap.operation == Operation.RUN_CHECK and cap.scope not in ran:
                return self._reject(task, target, FindingStatus.MISSING_EVIDENCE,
                                    f"Named check {cap.scope!r} has no result recorded by the host.")
        reviewer = self.reviewer_for(task.objective_id, attempt.request.worker_id)
        if reviewer is None:
            return self._reject(task, target, FindingStatus.REVIEWER_ERROR,
                                "No independent colleague can review this result.")
        engine = EvidenceReviewer(self.adapters(), timeout_seconds=self.timeout_seconds)
        return engine.review_result(
            reviewer, task, attempt, items, reader=reader, workspace="",
            require_distinct_family=True, worker_provider=attempt.request.worker_id,
        )


def verdict_summary(verdict: dict[str, Any] | None) -> dict[str, Any] | None:
    """What the page shows of a recorded verdict."""
    if not verdict:
        return None
    return {
        "accepted": bool(verdict.get("accepted")),
        "reviewer": str(verdict.get("reviewer_id", "")),
        "summary": str(verdict.get("summary", ""))[:500],
    }

