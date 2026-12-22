"""Town Hall orchestration pages (HU-03): /townhall/orchestrations/*.

Every POST checks the CSRF token and origin (`ctx.check_post`) and goes through
Huo's access-key middleware like the rest of the app. The owner identity is
fixed on the server (`orchestration.OWNER_ID`); the browser only sends choices
(which colleague, which limits), never who is deciding.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse

from .. import chat_work, next_step, quotas, teams
from ..orchestration import LEAD_PROVIDERS, PROVIDER_LABELS, OrchestrationError, WorkspaceHardlinksError
from ..sandbox import setup_text
from ..sse import PING
from . import once
from .deps import CTX, AppContext
from .townhall import render_townhall

log = logging.getLogger(__name__)
router = APIRouter()

# A refusal is shown once on the next render of that objective's page. Huo has
# one owner, so a small in-memory map is enough (lost on restart, by design).
_FLASH: dict[str, str] = {}
# GN-126: "Refresh now" asks the provider's CLI for a new 5 h reading (it spends a little
# quota), so each provider is refreshed at most once per interval and never twice at once.
REFRESH_PROVIDERS = {"claude-code": "claude", "codex": "codex"}
REFRESH_MIN_INTERVAL = 60.0
_refresh_at: dict[str, float] = {}
_refreshing: set[str] = set()
_refresh_lock = threading.Lock()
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


def _stale_readings(ctx: AppContext) -> list[dict]:
    """Providers whose 5 h reading admission refuses as too old (GN-126), for the Refresh button."""
    bridge = _svc(ctx).bridge
    out = []
    for agent in REFRESH_PROVIDERS:
        problem = bridge.quota_staleness(agent)
        if problem is not None:
            kind, age_s = problem
            out.append({"agent": agent, "label": PROVIDER_LABELS.get(agent, agent), "kind": kind,
                        "minutes": age_s // 60, "limit": bridge.quota_max_age // 60})
    return out


def _sandbox_notes(ctx: AppContext) -> list[str]:
    """GN-135: one line per colleague the last sandbox probe left out (not signed in,
    no image, Docker down), in the page's language. Read from the bridge's record,
    so rendering the page starts no Docker command. Agents whose automation is off
    (Gemini) are left out anyway and get no line."""
    bridge = _svc(ctx).bridge
    notes = []
    for agent, steps in sorted(bridge.sandbox_missing().items()):
        if not steps or bridge.automation_allowed(agent) is not True:
            continue
        label = PROVIDER_LABELS.get(agent, agent)
        if steps[0].get("step") == "login":
            notes.append(ctx.t["or_not_signed_in"].format(label=label, command=steps[0].get("command") or ""))
        else:
            notes.append(ctx.t["or_sandbox_missing"].format(label=label, why=setup_text(ctx.t, steps)))
    return notes


def _labels() -> dict[str, str]:
    return dict(PROVIDER_LABELS)


@once.post(router, "/townhall/orchestrations")
async def orchestration_create(
    request: Request,
    csrf: str = Form(""),
    goal: str = Form(""),
    criteria: str = Form(""),
    constraints: str = Form(""),
    workspace: str = Form(""),
    from_thread: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    svc = _svc(ctx)
    form = {"goal": goal, "criteria": criteria, "constraints": constraints, "workspace": workspace,
            "from_thread": from_thread}
    try:
        oid = await asyncio.to_thread(svc.create_objective, goal, criteria, workspace, constraints)
    except WorkspaceHardlinksError as exc:
        msg = ctx.t["or_hardlinks"].replace("{files}", ", ".join(exc.hardlinks))
        return await render_townhall(
            request, ctx, status_code=400, orch_error=msg,
            orch_form=form,
        )
    except OrchestrationError as exc:
        return await render_townhall(
            request, ctx, status_code=400, orch_error=str(exc),
            orch_form=form,
        )
    await asyncio.to_thread(chat_work.link, ctx.store.dir, from_thread, chat_work.OBJECTIVE, oid)
    return _back(oid)


@router.get("/townhall/orchestrations/{objective_id}", response_class=HTMLResponse)
async def orchestration_page(request: Request, objective_id: str, ctx: AppContext = CTX):
    snap = await _snapshot(ctx, objective_id)
    return ctx.page(
        request, "orchestration.html", "townhall",
        o=snap, labels=_labels(), flash=_FLASH.pop(objective_id, ""),
        allow_writes=_svc(ctx).allow_writes, stale_readings=_stale_readings(ctx),
        sandbox_notes=_sandbox_notes(ctx),
        chat_origin=await asyncio.to_thread(chat_work.origin, ctx.store.dir, chat_work.OBJECTIVE, objective_id),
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
    cursor = max(0, int(after))
    raw_last = (request.headers.get("last-event-id") or "").strip()
    if raw_last.isdigit():
        cursor = max(cursor, int(raw_last))

    try:
        initial = await asyncio.to_thread(svc.stream_poll, objective_id, cursor)
    except OrchestrationError as exc:
        raise HTTPException(404, str(exc)) from exc

    async def stream():
        nonlocal cursor
        batch, state = initial
        last_sent = time.monotonic()
        while True:
            if await request.is_disconnected():
                return
            for ev in batch:
                cursor = ev["seq"]
                yield f"id: {ev['seq']}\nevent: journal\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                last_sent = time.monotonic()
            if state in ("completed", "failed", "cancelled") and not svc.is_planning(objective_id):
                yield f"event: end\ndata: {json.dumps({'state': state})}\n\n"
                return
            if time.monotonic() - last_sent >= SSE_KEEPALIVE:
                yield PING
                last_sent = time.monotonic()
            await asyncio.sleep(SSE_POLL)
            batch, state = await asyncio.to_thread(svc.stream_poll, objective_id, cursor)

    return StreamingResponse(
        stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ------------------------------------------------------------------ teams (HX-05)

@router.get("/api/teams")
async def teams_list(ctx: AppContext = CTX):
    return JSONResponse({"teams": await asyncio.to_thread(teams.saved, ctx.store.dir)})


@router.post("/api/teams")
async def teams_save(request: Request, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["mt_err_team"])
    try:
        team = await asyncio.to_thread(teams.save, ctx.store.dir, body.get("name"), body.get("team"), LEAD_PROVIDERS)
    except teams.TeamError as exc:
        raise HTTPException(400, ctx.t[str(exc)]) from exc
    return JSONResponse(team, status_code=201)


@router.delete("/api/teams/{team_id}")
async def teams_forget(request: Request, team_id: int, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if not await asyncio.to_thread(teams.forget, ctx.store.dir, team_id):
        raise HTTPException(404, ctx.t["mt_err_gone"])
    return JSONResponse({"ok": True})


@router.get("/api/townhall/orchestrations/{objective_id}/preview")
async def orchestration_preview(
    objective_id: str, worker: str = "", worker_model: str = "", max_attempts: int = 2, max_concurrent: int = 1,
    max_turns: int = 30, max_minutes: int = 30, hours: int = 8, ctx: AppContext = CTX,
):
    """What the mandate on the form could take. Reads only: it approves and starts nothing."""
    snap = await _snapshot(ctx, objective_id)
    try:
        team = teams.clean({"worker": worker, "worker_model": worker_model, "max_attempts": max_attempts, "hours": hours,
                            "max_concurrent": max_concurrent, "max_turns": max_turns, "max_minutes": max_minutes}, LEAD_PROVIDERS)
    except teams.TeamError as exc:
        raise HTTPException(400, ctx.t[str(exc)]) from exc
    if not snap["plan"]:
        return JSONResponse({"lines": []})
    available, windows, past = await asyncio.gather(
        asyncio.to_thread(ctx.runner.agents_available),
        asyncio.to_thread(quotas.all_windows, ctx.settings.data_dir, ctx.settings.codex_home),
        asyncio.to_thread(teams.past, ctx.store.dir))
    quota = next_step.quota_lines(available, windows, ctx.t).get(worker)
    lines = teams.preview([one["layer"] for one in snap["plan"]["tasks"]], team, ctx.t, past=past, quota=quota,
                          missing=available.get(worker) or "")
    return JSONResponse({"lines": lines}, headers={"Cache-Control": "no-store"})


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


@router.post("/townhall/orchestrations/{objective_id}/new-plan")
async def orchestration_new_plan(request: Request, objective_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    """GN-125: ask the lead for another plan while no mandate exists."""
    ctx.check_post(request, csrf)
    return await _act(objective_id, _svc(ctx).request_new_plan, objective_id)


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


@router.post("/townhall/orchestrations/{objective_id}/quota-refresh")
async def orchestration_quota_refresh(
    request: Request, objective_id: str, csrf: str = Form(""), provider: str = Form(""), ctx: AppContext = CTX,
):
    """GN-126: the owner refreshes one provider's quota reading (the same refresh as
    `baton ping claude|codex`), then admission is checked again and the answer shown."""
    ctx.check_post(request, csrf)
    svc = _svc(ctx)
    await _snapshot(ctx, objective_id)   # 404 for an unknown objective
    name = REFRESH_PROVIDERS.get(provider)
    label = PROVIDER_LABELS.get(provider, provider)
    t = ctx.t
    if name is None:
        _FLASH[objective_id] = t["or_q_unknown"]
        return _back(objective_id)
    with _refresh_lock:
        wait = REFRESH_MIN_INTERVAL - (time.monotonic() - _refresh_at.get(provider, -REFRESH_MIN_INTERVAL))
        if provider in _refreshing:
            _FLASH[objective_id] = t["or_q_busy"].format(label=label)
            return _back(objective_id)
        if wait > 0:
            _FLASH[objective_id] = t["or_q_wait"].format(label=label, n=int(wait) + 1)
            return _back(objective_id)
        _refreshing.add(provider)
    try:
        ok, msg = await asyncio.to_thread(ctx.refresh_quota_fn, name)
    except Exception as exc:
        log.warning("Quota refresh for %s failed: %s", provider, type(exc).__name__)
        ok, msg = False, type(exc).__name__
    finally:
        with _refresh_lock:
            _refreshing.discard(provider)
            _refresh_at[provider] = time.monotonic()
    if not ok:
        _FLASH[objective_id] = t["or_q_failed"].format(label=label, msg=msg)
        return _back(objective_id)
    denial = await asyncio.to_thread(svc.bridge.colleague_denial, provider)
    _FLASH[objective_id] = (t["or_q_admitted"].format(label=label) if denial is None
                            else t["or_q_refused"].format(label=label, reason=denial))
    return _back(objective_id)
