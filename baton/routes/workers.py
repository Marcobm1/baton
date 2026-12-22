"""Workers launched from a chat conversation (CH-07): /api/chat-threads/{id}/workers.

A worker is a task in the ordinary queue, linked to the conversation. These
routes only add that link and what the chat page needs to draw it; the task
itself follows the same rules as one created on /tasks/new.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from .. import chat_work, chat_workers, next_step, quotas, worker_requests
from ..agents import AGENTS, FOLDER_PREFIX, repo_key
from ..db import managed_thread_objective
from ..task_models import readable_model_name
from ..task_store import Task, UpdateInProgress, new_id
from .deps import CTX, AppContext
from .tasks import Refused, local_choice

router = APIRouter()
log = logging.getLogger(__name__)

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
    key = repo_key(str(thread.get("folder_key") or ""))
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
                              for m, v in ctx.offered(agent).items()]
        elif agent == "opencode":
            item["models"] = [{"id": m, "label": m, "efforts": []} for m in ctx.offered_opencode()]
            if not item["models"]:
                continue
        out.append(item)
    return out


@router.get("/api/workbench/worker-models")
async def worker_models(folder: str = Query(..., max_length=300), q: str = Query("", max_length=120), mode: str = Query("", max_length=20),
                        ctx: AppContext = CTX):
    """HX-92: the models a worker of a conversation in this folder may have, for "@" in the message box."""
    repo, _, reason = await _where(ctx, {"folder_key": folder})
    choices = [] if reason else worker_requests.within(await asyncio.to_thread(_choices, ctx, repo), worker_requests.confined(mode))
    wanted = q.casefold()
    models = [{"agent": c["agent"], "agent_label": c["label"], "model": m["id"], "label": m["label"], "mention": worker_requests.mention(c["agent"], m["id"])}
              for c in choices for m in c["models"]]
    # Only what comes back as the same model from the message.
    found = [m for m in models if (wanted in m["label"].casefold() or wanted in m["mention"].casefold())
             and worker_requests.mentions(m["mention"]) == [{"agent": m["agent"], "model": m["model"]}]]
    return JSONResponse({"models": found[:6]}, headers={"Cache-Control": "no-store"})


@router.get("/api/chat-threads/{thread_id}/workers")
async def workers_list(thread_id: str, ctx: AppContext = CTX):
    """The conversation's workers and their state. Saves any result not saved yet,
    so the page polls this while a worker runs."""
    await _thread(ctx, thread_id)
    items = await asyncio.to_thread(chat_workers.workers, ctx.chat_history, ctx.store, thread_id, ctx.t)
    return JSONResponse({"workers": items})


@router.get("/api/chat-threads/{thread_id}/work")
async def work_list(thread_id: str, ctx: AppContext = CTX):
    """HX-04: everything that came out of the conversation (tasks, debates, objectives), newest first.
    Read only: opening it, or switching what it shows, never starts or changes anything."""
    await _thread(ctx, thread_id)
    items = await asyncio.to_thread(chat_work.of_thread, ctx.store.dir, ctx.store, thread_id, ctx.t,
                                    debates=ctx.townhall.store, orchestration=ctx.orchestration)
    managed = await asyncio.to_thread(managed_thread_objective, ctx.store.dir, thread_id)
    return JSONResponse({"work": items, "managed": managed or ""})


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
    saved = await _launch(ctx, thread, str(body.get("title") or ""), str(body.get("details") or ""),
                          *(str(body.get(k) or "") for k in ("agent", "model", "effort")))
    return JSONResponse(chat_workers.view(saved, ctx.t), status_code=201)


async def _launch(ctx: AppContext, thread: dict[str, Any], title: str, details: str,
                  agent: str, model: str, effort: str) -> Task:
    """Queue a worker of this conversation (the form's Launch, or an approved request).
    Raises HTTPException with the reason when it cannot."""
    thread_id = str(thread["id"])
    managed_obj = await asyncio.to_thread(managed_thread_objective, ctx.store.dir, thread_id)
    if managed_obj:
        raise HTTPException(
            409,
            f"This conversation is managed by Town Hall objective {managed_obj!r}; ad hoc worker launches are disabled.",
        )
    repo, base, reason = await _where(ctx, thread)
    if reason:
        raise HTTPException(409, reason)
    title = " ".join(title.split())[:MAX_TITLE]
    details = details.replace("\r\n", "\n").strip()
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
    return await asyncio.to_thread(ctx.store.get, task.id) or task


# ------------------------------------------------------------------ AO-08: requests

def _loop_call(ctx: AppContext, coro) -> Any:
    """Run a coroutine of these routes from another thread (a chat turn, Telegram's poller)."""
    loop = getattr(ctx, "loop", None)
    if loop is None or loop.is_closed():
        coro.close()
        raise RuntimeError("The server's event loop is not running")
    return asyncio.run_coroutine_threadsafe(coro, loop)


async def _options(ctx: AppContext, thread: dict[str, Any], is_confined: bool) -> dict[str, Any]:
    """Where a requested worker would work, who may take it, and Huo's suggestion."""
    repo, _, reason = await _where(ctx, thread)
    if reason:
        return {"reason": reason, "choices": [], "suggested": None, "repo": repo, "where": ""}
    choices = worker_requests.within(await asyncio.to_thread(_choices, ctx, repo), is_confined)
    if not choices:
        key = "wreq_off_confined" if is_confined else "worker_off_agents"
        return {"reason": ctx.t[key], "choices": [], "suggested": None, "repo": repo, "where": ""}

    def ranked() -> tuple[list[dict], dict[str, float]]:
        windows = quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home)
        quota = next_step.rank_agents("", ctx.runner.agents_available(), windows)
        try:
            scores = worker_requests.model_scores(ctx.ranking.overview()[0])
        except Exception as exc:   # no ranking: the suggestion goes by quota alone
            log.warning("Could not read the ranking for a worker suggestion (%s)", type(exc).__name__)
            scores = {}
        return quota, scores

    quota, scores = await asyncio.to_thread(ranked)
    suggested = worker_requests.suggest(choices, scores=scores, quota=quota,
                                        chat_agent=str(thread.get("agent") or ""),
                                        chat_model=str(thread.get("model") or ""))
    in_folder = repo.startswith(FOLDER_PREFIX)
    where = next((f["name"] for f in ctx.work_folders() if f["key"] == repo), repo) if in_folder else repo
    return {"reason": "" if suggested else ctx.t["worker_off_agents"], "choices": choices,
            "suggested": suggested, "repo": repo, "where": where}


def _is_confined(thread: dict[str, Any], req: dict[str, Any]) -> bool:
    """Confirm when the agent asked, or now: either keeps the worker narrow."""
    return bool(req.get("confined")) or worker_requests.confined(str(thread.get("mode") or ""))


def _who(agent: str, model: str) -> str:
    return " · ".join(filter(None, (AGENTS.get(agent, agent), readable_model_name(model))))


def _pick(thread: dict[str, Any], req: dict[str, Any], opts: dict[str, Any]) -> dict[str, str] | None:
    """Who does it: the one he named in his message (HX-92), or Huo's suggestion."""
    return worker_requests.wished(thread.get("messages") or [], req, opts["choices"]) or opts["suggested"]


def _request_view(ctx: AppContext, req: dict[str, Any], opts: dict[str, Any] | None) -> dict[str, Any]:
    """One request as the chat page draws its card."""
    out: dict[str, Any] = {
        "id": req["rid"], "what": req["what"], "role": req["role"], "instructions": req["instructions"],
        "state": req["state"], "state_label": ctx.t.get(f"wreq_state_{req['state']}", req["state"]),
        "via": req["via"], "note": req["note"], "task_id": req["task_id"], "give_result": req["give_result"],
        "confined": bool(opts is not None and opts.get("confined")),
    }
    if req["task_id"]:
        out["task_url"] = f"/tasks/{req['task_id']}"
        out["who"] = _who(req["agent"], req["model"])
    if req["state"] != worker_requests.OPEN or opts is None:
        return out
    pick = opts.get("suggested")
    proposal = {"agent": req["agent"], "model": req["model"], "effort": req["effort"]} if req["agent"] else pick
    agents = {c["agent"]: c for c in opts["choices"]}
    if proposal and proposal["agent"] not in agents:
        proposal = pick
    out["reason"] = opts["reason"]
    out["choices"] = [{
        "agent": c["agent"], "label": c["label"],
        "models": [{"id": m["id"], "label": m["label"]} for m in c["models"]],
        "permissions": worker_requests.permissions(c["agent"], opts["repo"], opts["where"], ctx.t,
                                                   auto_merge=ctx.runner.auto_merge),
    } for c in opts["choices"]]
    out["suggested"] = proposal
    return out


async def _views(ctx: AppContext, thread: dict[str, Any]) -> list[dict[str, Any]]:
    rows = await asyncio.to_thread(worker_requests.for_thread, ctx.store.dir, thread["id"])
    cache: dict[bool, dict[str, Any]] = {}
    out = []
    for req in rows:
        opts = None
        if req["state"] == worker_requests.OPEN:
            narrow = _is_confined(thread, req)
            if narrow not in cache:
                cache[narrow] = {**await _options(ctx, thread, narrow), "confined": narrow}
            opts = {**cache[narrow], "suggested": _pick(thread, req, cache[narrow])}
        out.append(_request_view(ctx, req, opts))
    return out


@router.get("/api/chat-threads/{thread_id}/worker-requests")
async def worker_requests_list(thread_id: str, ctx: AppContext = CTX):
    """The workers this conversation's agent asked for, and what each card offers."""
    thread = await _thread(ctx, thread_id)
    return JSONResponse({"requests": await _views(ctx, thread)}, headers={"Cache-Control": "no-store"})


@router.post("/api/chat-threads/{thread_id}/worker-requests/{rid}")
async def worker_requests_decide(request: Request, thread_id: str, rid: str, ctx: AppContext = CTX):
    """Approve, Change or Deny one request from its card."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "A JSON object is needed.")
    result = await decide(ctx, thread_id, rid, str(body.get("action") or ""), via="page",
                          agent=str(body.get("agent") or ""), model=str(body.get("model") or ""),
                          effort=str(body.get("effort") or ""), give_result=body.get("give_result") is True,
                          note=str(body.get("note") or ""))
    status = {"ok": 200, "gone": 404, "closed": 409, "invalid": 400}.get(result["result"], 409)
    if status != 200:
        raise HTTPException(status, result.get("detail") or ctx.t.get(f"wreq_err_{result['result']}", result["result"]))
    thread = await _thread(ctx, thread_id)
    views = await _views(ctx, thread)
    return JSONResponse({"request": next((v for v in views if v["id"] == rid), None), "task_id": result.get("task_id", "")})


def _settle_telegram(ctx: AppContext, thread_id: str, rid: str, how: str) -> None:
    approvals = getattr(ctx.notifier, "approvals", None)
    if approvals is not None:
        try:
            approvals.settle_question(thread_id, worker_requests.round_id(rid), how)
        except Exception as exc:
            log.warning("Could not close a worker request's Telegram message (%s)", type(exc).__name__)


async def decide(ctx: AppContext, thread_id: str, rid: str, action: str, *, via: str = "page",
                 agent: str = "", model: str = "", effort: str = "", give_result: bool = False,
                 note: str = "") -> dict[str, Any]:
    """The owner's answer to a request: {"result": "ok" | "gone" | "closed" | "invalid", ...}.

    Approve creates the worker task once (the request is claimed first, so two presses
    make one task); on the page he may pick another agent and model among the card's,
    from Telegram the suggestion is used. Change sends his note to the chat's agent.
    The block's own text never chooses the permissions."""
    data = ctx.store.dir
    req = await asyncio.to_thread(worker_requests.get, data, thread_id, rid)
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    if req is None or thread is None:
        return {"result": "gone"}
    if req["state"] != worker_requests.OPEN:
        return {"result": "closed"}
    via = via if via in ("page", "telegram") else "page"
    if action == worker_requests.DENY:
        if not await asyncio.to_thread(worker_requests.claim, data, thread_id, rid, worker_requests.OPEN,
                                       worker_requests.DENIED, via=via):
            return {"result": "closed"}
        if via == "page":
            _settle_telegram(ctx, thread_id, rid, "denied")
        return {"result": "ok"}
    if action == worker_requests.CHANGE:
        note = worker_requests.clean_note(note)
        if not note:
            return {"result": "invalid", "detail": ctx.t["wreq_err_note"]}
        chat = ctx.agent_chats.for_thread(thread_id)
        if chat is None:
            return {"result": "invalid", "detail": ctx.t["wreq_err_closed_chat"]}
        if not await asyncio.to_thread(worker_requests.claim, data, thread_id, rid, worker_requests.OPEN,
                                       worker_requests.CHANGED, via=via, note=note):
            return {"result": "closed"}
        try:
            await asyncio.to_thread(_tell_agent, ctx, chat, worker_requests.change_text(req["what"], note), note)
        except Exception as exc:
            await asyncio.to_thread(worker_requests.claim, data, thread_id, rid, worker_requests.CHANGED,
                                    worker_requests.OPEN, note="")
            return {"result": "invalid", "detail": ctx.t.get(getattr(exc, "key", ""), str(exc)[:200])}
        _settle_telegram(ctx, thread_id, rid, "changed")
        return {"result": "ok"}
    if action != worker_requests.APPROVE:
        return {"result": "invalid"}
    opts = await _options(ctx, thread, _is_confined(thread, req))
    allowed = {c["agent"]: c for c in opts["choices"]}
    if via == "telegram" or not agent:
        pick = ({"agent": req["agent"], "model": req["model"], "effort": req["effort"]}
                if req["agent"] in allowed else _pick(thread, req, opts))
        if not pick:
            return {"result": "invalid", "detail": opts["reason"] or ctx.t["worker_off_agents"]}
        agent, model, effort = pick["agent"], pick["model"], pick["effort"]
    if agent not in allowed:
        return {"result": "invalid", "detail": opts["reason"] or ctx.t["worker_err_agent"]}
    if not await asyncio.to_thread(worker_requests.claim, data, thread_id, rid, worker_requests.OPEN,
                                   worker_requests.APPROVING, via=via):
        return {"result": "closed"}
    try:
        task = await _launch(ctx, thread, req["what"], worker_requests.task_details(req), agent, model, effort)
    except HTTPException as exc:
        await asyncio.to_thread(worker_requests.claim, data, thread_id, rid, worker_requests.APPROVING,
                                worker_requests.OPEN)
        return {"result": "invalid", "detail": str(exc.detail)}
    except Exception:
        await asyncio.to_thread(worker_requests.claim, data, thread_id, rid, worker_requests.APPROVING,
                                worker_requests.OPEN)
        raise
    await asyncio.to_thread(worker_requests.claim, data, thread_id, rid, worker_requests.APPROVING,
                            worker_requests.APPROVED, task_id=task.id, agent=task.agent, model=task.model,
                            effort=task.effort, give_result=give_result)
    if via == "page":
        _settle_telegram(ctx, thread_id, rid, "approved")
    return {"result": "ok", "task_id": task.id}


def _tell_agent(ctx: AppContext, chat: Any, text: str, note: str) -> str:
    """Hand the chat's agent a message as the owner's (a change, or a worker's result).
    Saved in the conversation like his own when it starts a turn; a queued one is
    saved when it is delivered (`_sync_agent_thread`)."""
    outcome = chat.submit(text, note=note)
    tid = getattr(chat, "_thread_id", "")
    if tid and outcome == "started":
        ctx.chat_history.append_message(tid, "user", note)
    return outcome


def answered(ctx: AppContext, chat: Any, text: str) -> list[dict[str, Any]]:
    """A chat's turn ended with `text` (`worker_requests.attach`): save its requests.

    Runs on the chat's own thread. Each new request is announced to the page as a
    `worker_request` event and to Telegram with Approve and Deny."""
    tid = str(getattr(chat, "_thread_id", "") or "")
    if not tid or getattr(chat, "agent", "") == "local" or getattr(chat, "read_only", False):
        return []
    found = worker_requests.parse(text)
    if not found or managed_thread_objective(ctx.store.dir, tid):
        return []
    rows = worker_requests.record(ctx.store.dir, tid, found,
                                  confined=worker_requests.confined(str(getattr(chat, "mode", "") or "")))
    for row in rows:
        chat.emit("worker_request", id=row["rid"], what=row["what"])
    if rows:
        try:
            _loop_call(ctx, _announce(ctx, tid, [r["rid"] for r in rows]))
        except RuntimeError as exc:
            log.warning("Worker requests saved but not sent to Telegram (%s)", type(exc).__name__)
    return rows


async def _announce(ctx: AppContext, thread_id: str, rids: list[str]) -> None:
    """Suggest a worker for each new request, save the suggestion, and tell the phone."""
    try:
        thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
        if thread is None:
            return
        for rid in rids:
            req = await asyncio.to_thread(worker_requests.get, ctx.store.dir, thread_id, rid)
            if req is None or req["state"] != worker_requests.OPEN:
                continue
            opts = await _options(ctx, thread, _is_confined(thread, req))
            pick = _pick(thread, req, opts)
            if pick:
                await asyncio.to_thread(worker_requests.propose, ctx.store.dir, thread_id, rid, **pick)
            info = {"thread_id": thread_id, "agent": thread.get("agent") or "", "rid": rid,
                    "what": req["what"], "role": req["role"], "instructions": req["instructions"],
                    "folder": thread.get("folder_label") or "", "repo": opts["repo"] if "/" in opts["repo"] else "",
                    "who": _who(pick["agent"], pick["model"]) if pick else "",
                    "permissions": worker_requests.permissions(pick["agent"], opts["repo"], opts["where"], ctx.t,
                                                               auto_merge=ctx.runner.auto_merge) if pick else "",
                    "reason": opts["reason"]}
            await asyncio.to_thread(ctx.notifier.notify_worker_request, info)
    except Exception as exc:
        log.warning("Could not announce a worker request (%s)", type(exc).__name__)


def telegram_answer(ctx: AppContext, thread_id: str, round_id: str, action: str) -> str:
    """Telegram's Approve or Deny under a request (`TelegramApprovals.on_worker`)."""
    rid = round_id.removeprefix("worker-")
    future = _loop_call(ctx, decide(ctx, thread_id, rid, action, via="telegram"))
    return str(future.result(timeout=90).get("result") or "")


def hand_back(ctx: AppContext, task: Task) -> bool:
    """A worker ended: if its request asked for it, give the chat's agent its report.

    Only while the conversation is open; otherwise the result waits on its card, as
    for any worker. The report is defused first: its blocks cannot ask for workers."""
    if not getattr(task, "chat_thread_id", "") or not task.finished:
        return False
    req = worker_requests.by_task(ctx.store.dir, task.id)
    if req is None or not req["give_result"]:
        return False
    chat = ctx.agent_chats.for_thread(task.chat_thread_id)
    if chat is None:
        return False
    text = worker_requests.defuse(chat_workers.agent_text(task))
    _tell_agent(ctx, chat, text, ctx.t["wreq_result_note"].format(title=task.title))
    return True


async def cancel_workers(ctx: AppContext, thread_id: str) -> int:
    """Stop or delete with "Also cancel N workers": cancel the conversation's unfinished workers."""
    tasks = [t for t in await asyncio.to_thread(ctx.store.for_thread, thread_id) if not t.finished]
    done = 0
    for task in tasks:
        if await asyncio.to_thread(ctx.runner.cancel, task.id, 10):
            done += 1
    return done


async def forget_requests(ctx: AppContext, thread_id: str) -> None:
    """The conversation is being deleted: the Telegram messages of its waiting requests close
    (the rows go with the thread)."""
    for req in await asyncio.to_thread(worker_requests.for_thread, ctx.store.dir, thread_id):
        if req["state"] == worker_requests.OPEN:
            _settle_telegram(ctx, thread_id, req["rid"], "ended")
