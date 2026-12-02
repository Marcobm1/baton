"""Town Hall orchestration pages (HU-03): /townhall/orchestrations/*.

Every POST checks the CSRF token and origin (`ctx.check_post`) and goes through
Huo's access-key middleware like the rest of the app. The owner identity is
fixed on the server (`orchestration.OWNER_ID`); the browser only sends choices
(which colleague, which limits), never who is deciding.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse

from ..orchestration import PROVIDER_LABELS, OrchestrationError, WorkspaceHardlinksError
from .deps import CTX, AppContext
from .townhall import render_townhall

router = APIRouter()

# A refusal is shown once on the next render of that objective's page. Huo has
# one owner, so a small in-memory map is enough (lost on restart, by design).
_FLASH: dict[str, str] = {}
SSE_POLL = 1.0
SSE_KEEPALIVE = 15.0


def _svc(ctx: AppContext):
    if ctx.orchestration is None:
        raise HTTPException(404, "Orchestration is not available.")
    return ctx.orchestration


async def _snapshot(ctx: AppContext, objective_id: str) -> dict:
    try:
        return await asyncio.to_thread(_svc(ctx).snapshot, objective_id)
    except OrchestrationError as exc:
        raise HTTPException(404, str(exc)) from exc


def _back(objective_id: str) -> RedirectResponse:
    return RedirectResponse(f"/townhall/orchestrations/{objective_id}", status_code=303)


async def _act(objective_id: str, fn, *args, **kwargs) -> RedirectResponse:
    """Run one owner decision; a refusal comes back as a message on the page."""
    try:
        await asyncio.to_thread(fn, *args, **kwargs)
    except OrchestrationError as exc:
        if len(_FLASH) > 100:
            _FLASH.clear()
        _FLASH[objective_id] = str(exc)
    return _back(objective_id)


def _labels() -> dict[str, str]:
    return dict(PROVIDER_LABELS)


@router.post("/townhall/orchestrations")
async def orchestration_create(
    request: Request,
    csrf: str = Form(""),
    goal: str = Form(""),
    criteria: str = Form(""),
    constraints: str = Form(""),
    workspace: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    svc = _svc(ctx)
    try:
        oid = await asyncio.to_thread(svc.create_objective, goal, criteria, workspace, constraints)
    except WorkspaceHardlinksError as exc:
        msg = ctx.t["or_hardlinks"].replace("{files}", ", ".join(exc.hardlinks))
        return await render_townhall(
            request, ctx, status_code=400, orch_error=msg,
            orch_form={"goal": goal, "criteria": criteria, "constraints": constraints, "workspace": workspace},
        )
    except OrchestrationError as exc:
        return await render_townhall(
            request, ctx, status_code=400, orch_error=str(exc),
            orch_form={"goal": goal, "criteria": criteria, "constraints": constraints, "workspace": workspace},
        )
    return _back(oid)


@router.get("/townhall/orchestrations/{objective_id}", response_class=HTMLResponse)
async def orchestration_page(request: Request, objective_id: str, ctx: AppContext = CTX):
    snap = await _snapshot(ctx, objective_id)
    return ctx.page(
        request, "orchestration.html", "townhall",
        o=snap, labels=_labels(), flash=_FLASH.pop(objective_id, ""),
        allow_writes=_svc(ctx).allow_writes,
    )


@router.get("/townhall/orchestrations/{objective_id}/live", response_class=HTMLResponse)
async def orchestration_live(request: Request, objective_id: str, ctx: AppContext = CTX):
    """The live part of the page (status, DAG, evidence, handoffs, journal), for the script."""
    snap = await _snapshot(ctx, objective_id)
    return ctx.page(request, "orchestration_live.html", "townhall", o=snap, labels=_labels())


@router.get("/api/townhall/orchestrations")
async def api_orchestrations(ctx: AppContext = CTX):
    return JSONResponse({"objectives": await asyncio.to_thread(_svc(ctx).list_objectives, 50)})


@router.get("/api/townhall/orchestrations/{objective_id}")
async def api_orchestration(objective_id: str, ctx: AppContext = CTX):
    return JSONResponse(await _snapshot(ctx, objective_id))


@router.get("/api/townhall/orchestrations/{objective_id}/events")
async def api_orchestration_events(objective_id: str, request: Request, after: int = 0, ctx: AppContext = CTX):
    """Journal events as Server-Sent Events. `id:` is the journal sequence, so a
    reconnect (`Last-Event-ID`, or `?after=`) resumes exactly where it stopped."""
    svc = _svc(ctx)
    await _snapshot(ctx, objective_id)   # 404 for an unknown objective
    cursor = max(0, int(after))
    raw_last = (request.headers.get("last-event-id") or "").strip()
    if raw_last.isdigit():
        cursor = max(cursor, int(raw_last))

    async def stream():
        nonlocal cursor
        last_sent = time.monotonic()
        while True:
            if await request.is_disconnected():
                return
            batch = await asyncio.to_thread(svc.events, objective_id, cursor)
            for ev in batch:
                cursor = ev["seq"]
                yield f"id: {ev['seq']}\nevent: journal\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                last_sent = time.monotonic()
            view = await asyncio.to_thread(svc.load, objective_id)
            planning = svc.is_planning(objective_id)
            if view.state.value in ("completed", "failed", "cancelled") and not planning and not batch:
                yield f"event: end\ndata: {json.dumps({'state': view.state.value})}\n\n"
                return
            if time.monotonic() - last_sent >= SSE_KEEPALIVE:
                yield ": keepalive\n\n"
                last_sent = time.monotonic()
            await asyncio.sleep(SSE_POLL)

    return StreamingResponse(
        stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/townhall/orchestrations/{objective_id}/recommend")
async def orchestration_recommend(request: Request, objective_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    return await _act(objective_id, _svc(ctx).recommend_lead, objective_id)


@router.post("/townhall/orchestrations/{objective_id}/lead")
async def orchestration_confirm_lead(
    request: Request,
    objective_id: str,
    csrf: str = Form(""),
    recommendation: str = Form(""),
    lead: str = Form(""),
    lead_model: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    return await _act(objective_id, _svc(ctx).confirm_lead, objective_id, recommendation, lead, lead_model)


@router.post("/townhall/orchestrations/{objective_id}/plan")
async def orchestration_plan(request: Request, objective_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    return await _act(objective_id, _svc(ctx).request_plan, objective_id)


@router.post("/townhall/orchestrations/{objective_id}/mandate")
async def orchestration_mandate(
    request: Request,
    objective_id: str,
    csrf: str = Form(""),
    plan_revision: int = Form(0),
    worker: str = Form(""),
    worker_model: str = Form(""),
    leads: Annotated[list[str] | None, Form()] = None,
    max_attempts: int = Form(2),
    max_concurrent: int = Form(1),
    max_turns: int = Form(30),
    max_minutes: int = Form(30),
    budget: int = Form(120),
    hours: int = Form(8),
    allow_replanning: str = Form(""),
    review_each_attempt: str = Form(""),
    approve: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    if approve != "1":
        _FLASH[objective_id] = "Tick the approval box to approve the mandate."
        return _back(objective_id)
    return await _act(
        objective_id, _svc(ctx).approve_mandate, objective_id,
        plan_revision=plan_revision, worker_id=worker, worker_model=worker_model, leads=leads or [],
        max_attempts=max_attempts, max_concurrent=max_concurrent, max_turns=max_turns,
        max_minutes=max_minutes, budget=budget, hours=hours,
        allow_replanning=allow_replanning == "1", review_each_attempt=review_each_attempt == "1",
    )


@router.post("/townhall/orchestrations/{objective_id}/attempt")
async def orchestration_attempt(
    request: Request, objective_id: str, csrf: str = Form(""), attempt: str = Form(""), ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    return await _act(objective_id, _svc(ctx).approve_attempt, objective_id, attempt)


@router.post("/townhall/orchestrations/{objective_id}/settle")
async def orchestration_settle(
    request: Request,
    objective_id: str,
    csrf: str = Form(""),
    attempt: str = Form(""),
    outcome: str = Form(""),
    note: str = Form(""),
    checked: str = Form(""),
    ctx: AppContext = CTX,
):
    """GN-96: the owner records what an interrupted (`unresolved`) attempt really did."""
    ctx.check_post(request, csrf)
    if checked != "1":
        _FLASH[objective_id] = ctx.t["or_settle_tick"]
        return _back(objective_id)
    return await _act(objective_id, _svc(ctx).settle_attempt, objective_id, attempt, outcome, note)


@router.post("/townhall/orchestrations/{objective_id}/override")
async def orchestration_override(
    request: Request,
    objective_id: str,
    csrf: str = Form(""),
    lead: str = Form(""),
    lead_model: str = Form(""),
    reason: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    return await _act(objective_id, _svc(ctx).override_lead, objective_id, lead, reason, lead_model)


@router.post("/townhall/orchestrations/{objective_id}/resume")
async def orchestration_resume(request: Request, objective_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    return await _act(objective_id, _svc(ctx).resume, objective_id)


@router.post("/townhall/orchestrations/{objective_id}/stop")
async def orchestration_stop(request: Request, objective_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    return await _act(objective_id, _svc(ctx).stop, objective_id)
