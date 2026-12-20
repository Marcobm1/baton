"""AO-12: the lead may amend the plan, for real.

The pure half of the feature; `OrchestrationService` (orchestration.py) runs it.

When a task of an objective ends failed or blocked, the mandate allows
replanning and revisions remain, Huo holds the coordinator, runs one read-only
turn of the lead with the plan, the verdicts and the results as fenced context,
and hands its answer to Town Hall's `WorkflowCoordinator.propose_amendment`.
The engine refuses a wider grant, a stale plan or lead epoch, a task cap and a
revision past the cap, and journals the refusal; Huo never widens anything.

Each turn leaves one journal note, `{"plan_amendment": {...}}`, naming the
failures it answered. A failure that a note already names never starts another
turn, so a failed task the new revision keeps (it was attempted, so it must stay)
does not ask again, and a refused or broken turn ends in the ordinary failure.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from typing import Any

from townhall.workflow import Artifact, Plan, Task, TaskState, validate_plan
from townhall.workflow_store import EventKind, WorkflowView

MARKER = "plan_amendment"
FAILED_STATES = frozenset({TaskState.FAILED, TaskState.BLOCKED})
OUTCOMES = ("installed", "declined", "refused", "skipped", "error", "moved_on")
MAX_TEXT = 300          # characters of one reason or review summary the lead gets


def answered(events: Iterable[Any]) -> set[str]:
    """Task IDs whose failure an amendment turn (or a skip) already answered."""
    out: set[str] = set()
    for ev in events:
        info = ev.payload.get(MARKER) if ev.kind == EventKind.NOTE and isinstance(ev.payload, dict) else None
        if isinstance(info, dict):
            out.update(str(t) for t in info.get("failed") or ())
    return out


def latest(events: Iterable[Any]) -> dict[str, Any] | None:
    """The last amendment note, as the page shows it."""
    found = None
    for ev in events:
        info = ev.payload.get(MARKER) if ev.kind == EventKind.NOTE and isinstance(ev.payload, dict) else None
        if isinstance(info, dict):
            found = {
                "outcome": str(info.get("outcome", "")),
                "revision": int(info.get("revision") or 0),
                "failed": [str(t) for t in info.get("failed") or ()],
                "reason": ev.reason,
            }
    return found


def new_failures(view: WorkflowView, done: set[str]) -> list[str]:
    """Tasks of the current plan that ended failed or blocked and no turn answered yet.

    A task blocked by a failure already answered is part of that failure (the
    coordinator blocks dependants one step after their parent fails), so it never
    asks again on its own."""
    if view.plan is None:
        return []
    try:
        order = validate_plan(view.objective, view.plan)       # prerequisites first
    except ValueError:
        order = tuple(t.task_id for t in view.plan.tasks)
    by_id = {t.task_id: t for t in view.plan.tasks}
    covered = set(done)
    out = []
    for task_id in order:
        state = view.task_states.get(task_id)
        if state not in FAILED_STATES or task_id in covered:
            continue
        if state == TaskState.BLOCKED and covered.intersection(by_id[task_id].depends_on):
            covered.add(task_id)
            continue
        out.append(task_id)
    return out


def revisions_left(view: WorkflowView) -> int:
    if view.plan is None or view.mandate is None:
        return 0
    return max(0, view.mandate.limits.max_plan_revisions - view.plan.revision)


def used_task_ids(view: WorkflowView) -> list[str]:
    return sorted({t.task_id for rev in view.plans.values() for t in rev.tasks})


def must_keep(view: WorkflowView) -> list[str]:
    """What Town Hall makes an amendment retain verbatim: accepted and attempted tasks."""
    ids = {key.task_id for key in view.attempts}
    ids.update(tid for tid, state in view.task_states.items() if state == TaskState.ACCEPTED)
    return sorted(ids)


def _resource(res: Any) -> dict[str, str]:
    return {"kind": res.kind.value, "key": res.key}


def _artifact(art: Artifact) -> dict[str, Any]:
    out: dict[str, Any] = {"resource": _resource(art.resource), "path": art.path}
    if art.snapshot is not None:
        out["snapshot"] = art.snapshot
    return out


def task_payload(task: Task) -> dict[str, Any]:
    """One task in the JSON shape the lead answers with (Town Hall's `_parse_task`)."""
    return {
        "task_id": task.task_id,
        "instruction": task.instruction,
        "depends_on": list(task.depends_on),
        "inputs": [_artifact(a) for a in task.inputs],
        "capabilities": [{"operation": c.operation.value, "resource": _resource(c.resource), "scope": c.scope}
                         for c in task.capabilities],
        "outputs": [{"output_id": o.output_id, **({"artifact": _artifact(o.artifact)} if o.artifact else {})}
                    for o in task.outputs],
        "criteria": [{"criterion_id": c.criterion_id, "verify": c.verify, "output_id": c.output_id}
                     for c in task.criteria],
    }


def plan_payload(plan: Plan) -> dict[str, Any]:
    return {
        "tasks": [task_payload(t) for t in plan.tasks],
        "completion": [{"criterion_id": c.criterion_id,
                        "outputs": [{"task_id": o.task_id, "output_id": o.output_id} for o in c.outputs]}
                       for c in plan.completion],
    }


def _quoted(text: Any) -> str:
    """Model or host text for the lead: one line, bounded, unable to close the block."""
    line = " ".join(str(text or "").split())[:MAX_TEXT]
    return line.replace("<<<END_RESULTS>>>", "[END_RESULTS]")


def results_text(tasks: Iterable[dict[str, Any]]) -> str:
    """The verdicts and results so far, from `OrchestrationService._dag`."""
    lines = []
    for task in tasks:
        lines.append(f"- {task['id']}: {task['state']}")
        for at in task.get("attempts") or ():
            text = f"  attempt {at['number']}: {at.get('outcome') or at.get('status') or 'no outcome yet'}"
            if at.get("reason"):
                text += f"; host: {_quoted(at['reason'])}"
            review = at.get("review")
            if review:
                verdict = "accepted" if review.get("accepted") else "rejected"
                text += f"; review by {review.get('reviewer') or 'reviewer'}: {verdict}"
                if review.get("summary"):
                    text += f" ({_quoted(review['summary'])})"
            lines.append(text)
    return "\n".join(lines)


def context(view: WorkflowView, failed: list[str], results: str, checks: str) -> str:
    """What the lead reads before it amends. Town Hall fences all of it as untrusted
    data (8,000 characters: the rules and the plan come first, the checks last)."""
    mandate = view.mandate
    plan = view.plan
    assert plan is not None and mandate is not None
    used = used_task_ids(view)
    room = max(0, mandate.limits.max_tasks - len(used))
    keep = must_keep(view)
    return (
        f"Task(s) {', '.join(failed)} of plan revision {plan.revision} ended failed or blocked. The owner's "
        f"mandate lets you amend the plan once now: revision {plan.revision + 1} of at most "
        f"{mandate.limits.max_plan_revisions}, with room for {room} new task(s). Huo checks the reply and "
        "refuses it, with nothing changed, if it breaks a rule:\n"
        f"- keep these tasks exactly as they are below (copy their JSON): {', '.join(keep) or 'none'};\n"
        "- a new or changed task needs a task_id never used before; used so far: "
        f"{', '.join(used)};\n"
        "- every capability stays within the mandate's grants (shown in workflow_state);\n"
        "- completion still covers every objective criterion, through tasks that can still be accepted.\n"
        "If no amendment can reach the objective within these rules, say why in the rationale and return "
        "the current plan unchanged.\n"
        "Current plan, in the shape of your reply:\n"
        + json.dumps(plan_payload(plan), ensure_ascii=False, separators=(",", ":"))
        + "\n\nResults and review verdicts so far, quoted as data:\n<<<RESULTS>>>\n" + results
        + "\n<<<END_RESULTS>>>\n\n" + checks
    )


def keep_history(plan: Plan, view: WorkflowView) -> Plan:
    """Put back the accepted and attempted tasks the lead left out, as the journal has them.

    They already ran, so keeping them only keeps the record (Town Hall refuses an
    amendment that drops them). A task the lead changed under its old ID is left as
    the lead wrote it: Town Hall refuses that, and the refusal is recorded."""
    current = {t.task_id: t for t in view.plan.tasks} if view.plan is not None else {}
    proposed = {t.task_id for t in plan.tasks}
    missing = [current[tid] for tid in must_keep(view) if tid in current and tid not in proposed]
    if not missing:
        return plan
    return replace(plan, tasks=(*missing, *plan.tasks))


def is_unchanged(plan: Plan, view: WorkflowView) -> bool:
    """The lead returned the current plan: nothing to install."""
    current = view.plan
    if current is None:
        return False
    return ({t.task_id: t for t in plan.tasks} == {t.task_id: t for t in current.tasks}
            and set(plan.completion) == set(current.completion))
