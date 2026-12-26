"""HX-04: what the chat's side panel shows of a task, a debate or an objective.

Every route here is a GET that only reads: no job starts, no worktree is made and nothing is
written, however often the panel is opened or its views are changed. What acts on a task
(merge, cancel, answer, approve) stays on the task's own page.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from .. import artifacts, chat_work, chat_workers, replay, run_record, run_trail, task_card, task_plan, workbench
from ..agents import is_folder_task
from ..github import parse_pr_url
from ..orchestration import PROVIDER_LABELS, OrchestrationError
from ..pr_patch import valid_sha
from ..task_models import readable_model_name
from ..task_store import Task
from ..worktree import task_worktree_path
from .compare import _catalog, _close_side, _open, _side
from .deps import CTX, AppContext
from .tasks import _load_log_and_report
from .workbench import PATH, answer, private

router = APIRouter()

MAX_ASKED = 6000
MAX_STEPS = 60
MAX_REVIEW = 2000


async def _task(ctx: AppContext, task_id: str) -> Task:
    task = await asyncio.to_thread(ctx.store.get, task_id)
    if task is None:
        raise HTTPException(404, ctx.t["wb_w_gone"])
    return task


def _around(ctx: AppContext, task: Task) -> tuple[dict | None, list[dict]]:
    """The run this one goes on from and the ones that go on from it, in the same conversation.
    An earlier run is never replaced: it keeps its own report, changes and log."""
    if not task.chat_thread_id:
        return None, []
    family = {one.id: one for one in ctx.store.for_thread(task.chat_thread_id)}
    links = chat_work.continues(list(family.values()))

    def brief(one: Task) -> dict[str, str]:
        return {"id": one.id, "title": one.title, "status": one.status, "status_label": ctx.t.get(f"st_{one.status}", one.status)}
    before = family.get(links.get(task.id, ""))
    return brief(before) if before else None, [brief(family[a]) for a, b in links.items() if b == task.id]


def _task_view(ctx: AppContext, task: Task) -> dict[str, Any]:
    view = chat_workers.view(task, ctx.t)
    now = time.time()
    _start, _lines, report, mtime = _load_log_and_report(ctx, task)
    before, after = _around(ctx, task)
    plan = task_plan.view(task, now)
    cost = run_record.line(run_record.get(ctx.store.dir, task.id), ctx.t) if task.finished and task.where == "local" else ""
    return {
        "kind": "task", "id": task.id, "title": task.title, "agent": task.agent, "who": view["who"],
        "status": task.status, "status_label": view["status_label"], "finished": task.finished, "url": view["url"],
        "pr_url": task.pr_url, "merged": task.merged, "repo": task.repo, "branch": task.branch,
        "created_at": task.created_at, "started_at": task.started_at, "finished_at": task.finished_at,
        "step": view["step"] or view["message"], "cost": cost, "asked": (task.details or "")[:MAX_ASKED],
        "result": chat_workers.result_text(task) if task.finished else "",
        "said_checks": (report.get("checks") or "")[:400],
        "steps": list(task.steps or [])[-MAX_STEPS:],
        "active_at": task_card.last_activity(task, mtime, now) if task.status == "running" else None,
        "plan": {"state": plan["state"], "text": (plan["latest"] or {}).get("text", ""), "round": plan["round"],
                 "outside": plan["outside"]} if plan else None,
        "before": before, "after": after,
    }


def _debate_view(ctx: AppContext, ref: str) -> dict[str, Any]:
    rec = ctx.townhall.store.get(ref)
    if rec is None:
        raise HTTPException(404, ctx.t["wb_w_gone"])
    end = rec.conclusion
    return {
        "kind": "debate", "id": ref, "title": rec.topic, "status": rec.status, "url": f"/townhall/{ref}",
        "status_label": ctx.t.get(f"th_st_{rec.status}", rec.status), "finished": rec.status != "running",
        "created_at": rec.started_at, "finished_at": rec.finished_at, "turns": len(rec.turns),
        "people": [{"name": p.name, "model": p.model, "label": readable_model_name(p.model), "provider": p.provider}
                   for p in rec.participants],
        "partial": bool(rec.partial or rec.synthesis_failed),
        "result": end.conclusion if end else "",
        "agreements": list(end.agreements) if end else [], "disagreements": list(end.disagreements) if end else [],
        "actions": list(end.action_items) if end else [],
    }


def _objective_view(ctx: AppContext, ref: str) -> dict[str, Any]:
    if ctx.orchestration is None:
        raise HTTPException(404, ctx.t["wb_w_gone"])
    try:
        snap = ctx.orchestration.snapshot(ref)
    except OrchestrationError as exc:
        raise HTTPException(404, ctx.t["wb_w_gone"]) from exc
    plan = snap["plan"] or {}

    def node(one: dict[str, Any]) -> dict[str, Any]:
        jobs = [a["job_id"] for a in one["attempts"] if a.get("job_id")]
        return {"id": one["id"], "title": one["instruction"], "state": one["state"], "layer": one["layer"],
                "state_label": ctx.t.get(f"or_ts_{one['state']}", one["state"]), "needs": one["depends_on"],
                "attempts": len(one["attempts"]), "job": jobs[-1] if jobs and ctx.store.get(jobs[-1]) else ""}
    lead = snap["lead"]["id"] or ""
    return {
        "kind": "objective", "id": ref, "title": snap["goal"], "status": snap["state"],
        "status_label": ctx.t.get(f"or_st_{snap['state']}", snap["state"]),
        "finished": snap["state"] in ("completed", "cancelled", "failed"), "url": f"/townhall/orchestrations/{ref}",
        "created_at": snap["created_at"], "criteria": [c["text"] for c in snap["criteria"]],
        "constraints": snap["constraints"], "lead": PROVIDER_LABELS.get(lead, lead), "error": snap["error"],
        "reason": plan.get("rationale", ""), "nodes": [node(one) for one in plan.get("tasks", [])],
    }


@router.get("/api/work/task/{task_id}/changes")
async def task_changes(task_id: str, ctx: AppContext = CTX):
    """The files a task changed: in its own copy while that exists, then in its pull request."""
    task = await _task(ctx, task_id)
    if is_folder_task(task):
        return private({"from": "folder", "files": [], "count": 0, "ins": 0, "del": 0, "more": 0})
    copy = await _copy(ctx, task)
    if copy is not None:
        return private({"from": "copy", **await answer(ctx, workbench.changes, copy, "branch")})
    pr = parse_pr_url(task.pr_url)
    if pr is None or not ctx.settings.github_token:
        return private({"from": "", "files": [], "count": 0, "ins": 0, "del": 0, "more": 0})
    got = await ctx.hub.pull_files(*pr)
    if got["error"]:
        raise HTTPException(502, ctx.t["wb_err_offline"])
    words = {"added": "added", "removed": "deleted"}
    files = [{"path": f["path"], "ins": f["additions"], "del": f["deletions"], "binary": False, "new": f["status"] == "added",
              "kind": words.get(f["status"], "modified"), "locked": workbench.secret(f["path"])} for f in got["files"]]
    return private({"from": "pr", "sha": got["sha"], "files": files, "count": len(files), "more": 0,
                    "ins": sum(f["ins"] for f in files), "del": sum(f["del"] for f in files)})


@router.get("/api/work/task/{task_id}/patch")
async def task_patch(task_id: str, path: str = PATH, sha: str = Query("", max_length=64), ctx: AppContext = CTX):
    task = await _task(ctx, task_id)
    if not sha:
        copy = await _copy(ctx, task)
        if copy is None:
            raise HTTPException(404, ctx.t["wb_err_gone"])
        return private(await answer(ctx, workbench.patch, copy, path, "branch"))
    pr = parse_pr_url(task.pr_url)
    if pr is None or not valid_sha(sha):
        raise HTTPException(404, ctx.t["wb_err_gone"])
    if workbench.secret(path):
        raise HTTPException(403, ctx.t["wb_err_secret"])
    file = ctx.hub.cached_pull_file(*pr, sha, path)
    if file is None:                    # a restart, or it left the small cache
        await ctx.hub.pull_files(*pr, sha)
        file = ctx.hub.cached_pull_file(*pr, sha, path)
    if file is None:
        raise HTTPException(404, ctx.t["wb_err_gone"])
    if not file["patch"]:
        return private({"rows": [], "binary": file["missing"] == "no_diff", "cut": file["missing"] == "too_large"})
    return private(workbench.patch_rows(file["patch"]))


@router.get("/api/work/task/{task_id}/checks")
async def task_checks(task_id: str, ctx: AppContext = CTX):
    """GitHub's checks of the pull request and the owner's own checks, each with who says it."""
    task = await _task(ctx, task_id)
    pr = parse_pr_url(task.pr_url)
    state = await ctx.hub.pull_state(*pr) if pr and not task.merged else None
    own = await asyncio.to_thread(ctx.task_checks.results, task.id) if ctx.task_checks else {}
    return private({
        "pr": {"url": task.pr_url, "number": pr[1], "state": "merged" if task.merged else (state or {}).get("state", ""),
               "conflicts": (state or {}).get("conflicts", ""), "checks": (state or {}).get("checks"),
               "error": (state or {}).get("error", "")} if pr else None,
        "own": [{"name": name, "outcome": r.get("outcome") or "error", "at": r.get("finished_at") or 0} for name, r in own.items()],
        "review": (task.review or "").strip()[:MAX_REVIEW],
    })


def _record(ctx: AppContext, task: Task) -> tuple[list[dict], dict | None]:
    """The run's saved tool calls and its report's sections."""
    return run_trail.read(run_trail.journal_path(ctx.store.dir, task.id)), artifacts.parse_structured_report(task.summary or "")


@router.get("/api/work/task/{task_id}/replay")
async def task_replay(task_id: str, ctx: AppContext = CTX):
    """HX-07: the run event by event, and what stands out in it. Read from what is saved: playing
    it on the page asks the server for nothing more."""
    task = await _task(ctx, task_id)
    calls, report = await asyncio.to_thread(_record, ctx, task)
    seen = await asyncio.to_thread(replay.view, task, calls, report)
    asking = await _observed(ctx, task, calls)
    return private({**seen, "running": not task.finished, "asking": asking, "opinion": await asyncio.to_thread(replay.opinion, ctx.store.dir, task.id),
                    "choices": await asyncio.to_thread(_catalog, ctx) if task.finished else []})


async def _observed(ctx: AppContext, task: Task, calls: list[dict]) -> dict[str, str] | None:
    """The observer at work on this task. Once it has ended, what it said is saved and it is closed."""
    side = ctx.observers.get(task.id)
    if side is None:
        return None
    if side.state == "working":
        return {"label": side.label}
    if ctx.observers.pop(task.id, None) is None:
        return None
    said, line = side.read(), replay.events(task, calls)
    await _close_side(ctx, side)
    if side.state != "done" and not said:
        return {"label": side.label, "error": side.error or ctx.t["cmp_err_none"]}
    found = replay.opinions(said, line)
    await asyncio.to_thread(replay.save_opinion, ctx.store.dir, task.id, side.label, found, replay.claims(said) - len(found))
    return None


@router.post("/api/work/task/{task_id}/observe")
async def task_observe(request: Request, task_id: str, ctx: AppContext = CTX):
    """HX-07: one agent, in a read-only session of its own in an empty folder, reads the record and
    says what to look at. What it says is an opinion: it changes nothing about the task."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    task = await _task(ctx, task_id)
    if not task.finished:
        raise HTTPException(409, ctx.t["obs_err_running"])
    if task.id in ctx.observers:
        raise HTTPException(409, ctx.t["obs_err_busy"])
    try:
        body = await request.json()
    except ValueError:
        body = None
    side = await _side(ctx, body, await asyncio.to_thread(_catalog, ctx))
    calls, report = await asyncio.to_thread(_record, ctx, task)
    line = replay.events(task, calls)
    if not line:
        raise HTTPException(409, ctx.t["obs_err_empty"])
    # Where the conversation runs is where he let agents run: its container, or this computer.
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, task.chat_thread_id) if task.chat_thread_id else None
    empty = Path(ctx.settings.data_dir) / "observer"
    empty.mkdir(parents=True, exist_ok=True)
    ctx.observers[task.id] = side
    try:
        await _open(ctx, side, {"path": empty, "label": "observer", "key": "observer"},
                    "host" if (thread or {}).get("mode") == "host" else "confirm", replay.observer_prompt(task, line, report))
    except Exception:
        ctx.observers.pop(task.id, None)
        await _close_side(ctx, side)
        raise
    return private({"asking": {"label": side.label}})


async def _copy(ctx: AppContext, task: Task) -> Path | None:
    """The worktree Huo itself derives for the task, while it is there."""
    path = task_worktree_path(ctx.store.dir, task)
    return path if path is not None and await asyncio.to_thread(workbench.is_repo, path) else None


@router.get("/api/work/{kind}/{ref}")
async def inspect(kind: str, ref: str, ctx: AppContext = CTX):
    if kind == "task":
        return private(await asyncio.to_thread(_task_view, ctx, await _task(ctx, ref)))
    if kind == chat_work.DEBATE:
        return private(await asyncio.to_thread(_debate_view, ctx, ref))
    if kind == chat_work.OBJECTIVE:
        return private(await asyncio.to_thread(_objective_view, ctx, ref))
    raise HTTPException(404, ctx.t["wb_w_gone"])
