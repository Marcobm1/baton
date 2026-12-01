"""Workers launched from a chat conversation (CH-07): /api/chat-threads/{id}/workers.

A worker is a task in the ordinary queue, linked to the conversation. These
routes only add that link and what the chat page needs to draw it; the task
itself follows the same rules as one created on /tasks/new.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import chat_workers
from ..agents import AGENTS, FOLDER_PREFIX
from ..db import managed_thread_objective
from ..task_store import Task, UpdateInProgress, new_id
from .deps import CTX, AppContext
from .tasks import Refused, local_choice

router = APIRouter()

MAX_TITLE = 200
MAX_DETAILS = 8000
MAX_OPEN_WORKERS = 5      # unfinished workers per conversation; the queue runs them in turn anyway


async def _thread(ctx: AppContext, thread_id: str) -> dict[str, Any]:
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    if thread is None:
        raise HTTPException(404, "Unknown thread")
    return thread


async def _where(ctx: AppContext, thread: dict[str, Any]) -> tuple[str, str, str]:
    """(repo key, base branch, why not) for a worker of this conversation.

    A worker works where its conversation does: a repository Baton tracks and
    has cloned here, or one of the owner's work folders. Never a path from the
    browser, and not the scratch folder, which no task can use."""
    if thread.get("agent") == "local":
        # The local model's chat keeps its messages in the page and saves them
        # whole: a result added by the server would be overwritten (CH-13).
        return "", "", ctx.t["worker_off_local"]
    key = str(thread.get("folder_key") or "")
    if key.startswith(FOLDER_PREFIX):
        if key in {f["key"] for f in ctx.work_folders()}:
            return key, "", ""
        return "", "", ctx.t["worker_off_folder"]
    projects, _ = await ctx.hub.load()
    project = next((p for p in projects if p.repo.casefold() == key.casefold()), None) if key else None
    if project is None or not ctx.runner.repos.get(project.repo):
        return "", "", ctx.t["worker_off_folder"]
    return project.repo, project.branch, ""


def _choices(ctx: AppContext, repo: str) -> list[dict[str, Any]]:
    """The agents a worker can use here, with the models each one lists."""
    available = ctx.runner.agents_available()
    out = []
    for agent in chat_workers.agents_for(repo):
        if available.get(agent, "missing"):
            continue
        item: dict[str, Any] = {"agent": agent, "label": AGENTS.get(agent, agent), "models": []}
        if agent in ("claude-code", "codex", "gemini"):
            item["models"] = [{"id": m, "label": v.get("label") or m, "efforts": list(v.get("efforts") or [])}
                              for m, v in ctx.catalog_fn(agent).items()]
        elif agent == "opencode":
            item["models"] = [{"id": m, "label": m, "efforts": []} for m in ctx.opencode_models_fn()]
            if not item["models"]:
                continue
        out.append(item)
    return out


@router.get("/api/chat-threads/{thread_id}/workers")
async def workers_list(thread_id: str, ctx: AppContext = CTX):
    """The conversation's workers and their state. Saves any result not saved yet,
    so the page polls this while a worker runs."""
    await _thread(ctx, thread_id)
    items = await asyncio.to_thread(chat_workers.workers, ctx.chat_history, ctx.store, thread_id, ctx.t)
    return JSONResponse({"workers": items})


@router.get("/api/chat-threads/{thread_id}/workers/form")
async def workers_form(thread_id: str, ctx: AppContext = CTX):
    """What the launch form needs: where it would run, which agents and models,
    and the end of the conversation as context."""
    thread = await _thread(ctx, thread_id)
    repo, _, reason = await _where(ctx, thread)
    if reason:
        return JSONResponse({"allowed": False, "reason": reason})
    choices = await asyncio.to_thread(_choices, ctx, repo)
    if not choices:
        return JSONResponse({"allowed": False, "reason": ctx.t["worker_off_agents"]})
    effort = str(thread.get("effort") or "")
    in_folder = repo.startswith(FOLDER_PREFIX)
    where = next((f["name"] for f in ctx.work_folders() if f["key"] == repo), repo) if in_folder else repo
    return JSONResponse({
        "allowed": True,
        "where": where,
        "where_kind": "folder" if in_folder else "repo",
        "choices": choices,
        # The conversation's own agent and model, if a worker can use them.
        "default": {"agent": thread.get("agent") or "", "model": thread.get("model") or "",
                    "effort": "" if effort == "default" else effort},
        "context": chat_workers.context(thread, ctx.settings.lang),
        "max_details": MAX_DETAILS,
        "effort_labels": {e: chat_workers.effort_label(e, ctx.t)
                          for c in choices for m in c["models"] for e in m["efforts"]},
    })


@router.post("/api/chat-threads/{thread_id}/workers")
async def workers_launch(request: Request, thread_id: str, ctx: AppContext = CTX):
    """Launch a worker: a task in the queue, linked to this conversation."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "A JSON object is needed.")
    thread = await _thread(ctx, thread_id)
    managed_obj = await asyncio.to_thread(managed_thread_objective, ctx.store.dir, thread_id)
    if managed_obj:
        raise HTTPException(
            409,
            f"This conversation is managed by Town Hall objective {managed_obj!r}; ad hoc worker launches are disabled.",
        )
    repo, base, reason = await _where(ctx, thread)
    if reason:
        raise HTTPException(409, reason)
    title = " ".join(str(body.get("title") or "").split())[:MAX_TITLE]
    details = str(body.get("details") or "").replace("\r\n", "\n").strip()
    agent, model, effort = (str(body.get(k) or "") for k in ("agent", "model", "effort"))
    if not title:
        raise HTTPException(400, ctx.t["worker_err_title"])
    if len(details) > MAX_DETAILS:
        raise HTTPException(400, ctx.t["worker_err_long"].format(MAX_DETAILS))
    if agent not in chat_workers.agents_for(repo):
        raise HTTPException(400, ctx.t["worker_err_agent"])
    open_now = [t for t in await asyncio.to_thread(ctx.store.for_thread, thread_id) if not t.finished]
    if len(open_now) >= MAX_OPEN_WORKERS:
        raise HTTPException(409, ctx.t["worker_err_many"].format(MAX_OPEN_WORKERS))
    try:
        model, effort = await local_choice(ctx, repo, agent, model, effort, oc_model=model)
    except Refused as exc:
        raise HTTPException(409, str(exc)) from exc
    task_id = new_id(title)
    in_folder = repo.startswith(FOLDER_PREFIX)
    task = Task(id=task_id, repo=repo, title=title, details=details, agent=agent, where="local",
                created_at=time.time(), branch="" if in_folder else f"baton/{task_id}", base=base,
                model=model, effort=effort, chat_thread_id=thread_id)
    try:
        await asyncio.to_thread(ctx.runner.submit, task)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except UpdateInProgress as exc:
        raise HTTPException(503, ctx.t["update_testing"]) from exc
    # Where it was launched, so a reload draws its card in the same place.
    await asyncio.to_thread(ctx.chat_history.append_message, thread_id, "system", title,
                            meta=chat_workers.launch_meta(task.id))
    saved = await asyncio.to_thread(ctx.store.get, task.id) or task
    return JSONResponse(chat_workers.view(saved, ctx.t), status_code=201)
