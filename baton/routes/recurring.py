"""Tasks > Recurring: the owner's recurring task templates (TL-16, docs/recurring-tasks.md).

Registered before `tasks.router`, so `/tasks/recurring` is this page and not a task id.
The form takes the same agent, model and effort rules as New task (`local_choice`), and
only repositories with a local clone: a template never runs in a work folder (no git,
no undo) and never in the cloud.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import recurring as rc
from ..agents import AGENTS
from ..task_models import opencode_groups
from .deps import CTX, AppContext
from .tasks import Refused, local_choice

router = APIRouter()
PAGE = "/tasks/recurring"


def _service(ctx: AppContext) -> rc.RecurringTasks:
    if ctx.recurring is None:
        raise HTTPException(404, "Recurring tasks are not available")
    return ctx.recurring


def _clock_text(ts: float | None, zone: str, t: dict, *, day: bool) -> str:
    if ts is None:
        return ""
    local = datetime.fromtimestamp(ts, rc.zone_info(zone))
    if day:
        return f"{t['rt_day_' + str(local.weekday())]} {local.strftime('%H:%M')}"
    return local.strftime("%Y-%m-%d %H:%M")


def _last_text(tpl: rc.Template, zone: str, t: dict) -> str:
    if tpl.last_slot is None or not tpl.last_note:
        return ""
    when = _clock_text(tpl.last_slot, zone, t, day=False)
    kind = tpl.note_kind
    if kind == rc.REFUSED:
        return t["rt_last_refused"] % (when, tpl.note_reason)
    if kind in (rc.QUEUED, rc.BUSY, rc.MISSED):
        return t["rt_last_" + kind] % when
    return ""


@router.get(PAGE, response_class=HTMLResponse)
async def recurring_page(request: Request, edit: str = "", error: str = "", saved: int = 0,
                         ctx: AppContext = CTX):
    svc = _service(ctx)
    templates = await asyncio.to_thread(svc.list)
    zone = svc.zone()
    now = svc.clock()
    editing = next((x for x in templates if x.id == edit), None)
    projects, _ = await ctx.hub.load()
    repos = sorted({p.repo for p in projects if ctx.runner.repos.get(p.repo)})
    available = await asyncio.to_thread(ctx.runner.agents_available)
    agents = [a for a in ("claude-code", "codex", "gemini") if not available.get(a, "missing")]
    oc_list, *choices = await asyncio.gather(
        asyncio.to_thread(ctx.opencode_models_fn) if not available.get("opencode", "missing")
        else asyncio.sleep(0, result=[]),
        *(asyncio.to_thread(ctx.catalog_fn, a) for a in agents),
    )
    catalogs = dict(zip(agents, choices, strict=True))
    efforts = sorted({e for cat in catalogs.values() for m in cat.values() for e in m.get("efforts", [])},
                     key=lambda e: ("low", "medium", "high", "xhigh", "max", "ultra").index(e)
                     if e in ("low", "medium", "high", "xhigh", "max", "ultra") else 99)
    rows = [{"tpl": x, "next": _clock_text(rc.next_slot(x, now, zone), zone, ctx.t, day=True) if x.enabled else "",
             "last": _last_text(x, zone, ctx.t)} for x in templates]
    return ctx.page(
        request, "recurring.html", "tasks", rows=rows, editing=editing, error=error[:300], saved=bool(saved),
        repos=repos, available=available, catalogs=catalogs, efforts=efforts,
        oc_groups=opencode_groups(oc_list, ctx.t), zone=zone, weekdays=range(7),
    )


def _back(msg_key: str, ctx: AppContext, edit: str = "", text: str = "") -> RedirectResponse:
    msg = text or ctx.t.get(msg_key, ctx.t["rt_invalid"])
    tail = f"&edit={quote(edit)}" if edit else ""
    return RedirectResponse(f"{PAGE}?error={quote(msg[:300])}{tail}", status_code=303)


@router.post(PAGE)
async def recurring_save(
    request: Request,
    title: str = Form(""),
    details: str = Form(""),
    repo: str = Form(""),
    agent: str = Form(""),
    model: str = Form(""),
    effort: str = Form(""),
    oc_model: str = Form(""),
    at: str = Form(""),
    days: Annotated[list[str] | None, Form()] = None,
    enabled: str = Form(""),
    template_id: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    svc = _service(ctx)
    if template_id and await asyncio.to_thread(svc.get, template_id) is None:
        raise HTTPException(404, "Unknown template")
    projects, _ = await ctx.hub.load()
    project = next((p for p in projects if p.repo == repo), None)
    if project is None or not ctx.runner.repos.get(repo):
        return _back("rt_unknown_repo", ctx, template_id)
    if agent not in AGENTS:
        return _back("rt_invalid", ctx, template_id)
    try:
        model, effort = await local_choice(ctx, repo, agent, model, effort, oc_model)
    except Refused as exc:
        return _back("", ctx, template_id, text=str(exc))
    try:
        template = rc.Template(
            id=template_id or rc.new_template_id(), title=title.strip(),
            details=details.replace("\r\n", "\n").strip(), repo=repo, base=project.branch, agent=agent,
            model=model, effort=effort, weekdays=rc.parse_weekdays(days or []), at=at.strip(),
            enabled=bool(enabled), created_at=time.time())
        await asyncio.to_thread(svc.save, template)
    except ValueError as exc:
        return _back(str(exc), ctx, template_id)
    return RedirectResponse(f"{PAGE}?saved=1#tpl-{template.id}", status_code=303)


@router.post(PAGE + "/{template_id}/switch")
async def recurring_switch(request: Request, template_id: str, on: str = Form(""), csrf: str = Form(""),
                           ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    try:
        await asyncio.to_thread(_service(ctx).set_enabled, template_id, on == "1")
    except KeyError as exc:
        raise HTTPException(404, "Unknown template") from exc
    return RedirectResponse(f"{PAGE}#tpl-{template_id}", status_code=303)


@router.post(PAGE + "/{template_id}/delete")
async def recurring_delete(request: Request, template_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    if not await asyncio.to_thread(_service(ctx).delete, template_id):
        raise HTTPException(404, "Unknown template")
    return RedirectResponse(PAGE, status_code=303)
