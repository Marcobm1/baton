"""Tasks > Recurring: the owner's recurring task templates (TL-16, TL-17; docs/recurring-tasks.md).

Registered before `tasks.router`, so `/tasks/recurring` is this page and not a task id.
The form takes the same agent, model and effort rules as New task (`local_choice`), and
only repositories with a local clone: a template never runs in a work folder (no git,
no undo) and never in the cloud. TL-17: a template may name one check of the
owner's `named-checks.json` for that repository as its condition, has a "most per
week" number, and a Run now button.
"""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import named_checks
from .. import recurring as rc
from ..agents import AGENTS
from ..task_card import AGENT_MARKS
from ..task_models import opencode_groups
from ..task_store import UpdateInProgress
from .deps import CTX, AppContext
from .tasks import Refused, local_choice

router = APIRouter()
PAGE = "/tasks/recurring"
_TASK_REF = re.compile(r"[\w-]{1,200}")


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


def _run_text(run: rc.Run, zone: str, t: dict) -> str:
    """One history line (TL-17): when, and what happened."""
    when = _clock_text(run.slot if run.slot is not None else run.at, zone, t, day=False)
    if run.kind == rc.QUEUED:
        return t["rt_h_now" if run.manual else "rt_h_queued"] % when
    if run.kind in (rc.BUSY, rc.MISSED):
        return t["rt_h_" + run.kind] % when
    if run.kind in (rc.CAPPED, rc.SKIPPED, rc.REFUSED):
        return t["rt_h_" + run.kind] % (when, run.reason)
    return ""


def _last_text(tpl: rc.Template, newest: rc.Run | None, zone: str, t: dict) -> str:
    if tpl.note_kind == rc.CHECKING and tpl.last_slot is not None and (newest is None or newest.at < tpl.last_slot):
        return t["rt_last_checking"] % (_clock_text(tpl.last_slot, zone, t, day=False), tpl.only_if)
    return t["rt_last"] % _run_text(newest, zone, t) if newest else ""


def _conditions(ctx: AppContext, repos: list[str]) -> tuple[dict[str, list[str]], str]:
    """Check names the owner listed per repository in named-checks.json, and an error
    when the file cannot be used (the form then offers no condition)."""
    try:
        table = named_checks.load(ctx.settings.data_dir / named_checks.CHECKS_FILE)
    except named_checks.ChecksConfigError as exc:
        return {}, str(exc)
    return {r: sorted(named_checks.for_workspace(table, r)) for r in repos
            if named_checks.for_workspace(table, r)}, ""


def _rows(svc: rc.RecurringTasks, templates: list[rc.Template], zone: str, now: float, t: dict) -> list[dict]:
    rows = []
    for x in templates:
        history = svc.history(x.id)
        rows.append({
            "tpl": x,
            "next": _clock_text(rc.next_slot(x, now, zone), zone, t, day=True) if x.enabled else "",
            "last": _last_text(x, history[0] if history else None, zone, t),
            "last_task": history[0].task_id if history and history[0].kind == rc.QUEUED else "",
            "history": [{"text": _run_text(h, zone, t), "task": h.task_id} for h in history],
            "week": svc.queued_this_week(x.id, now),
            "busy": svc.checking(x.id) or svc.active_run(x.id) is not None,
        })
    return rows


@router.get(PAGE, response_class=HTMLResponse)
async def recurring_page(request: Request, edit: str = "", error: str = "", saved: int = 0, ran: str = "",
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
    keep = [editing.model] if editing else []            # HX-74: the one it runs with, hidden or not
    oc_list, *choices = await asyncio.gather(
        asyncio.to_thread(ctx.offered_opencode, *keep) if not available.get("opencode", "missing")
        else asyncio.sleep(0, result=[]),
        *(asyncio.to_thread(ctx.offered, a, *keep) for a in agents),
    )
    catalogs = dict(zip(agents, choices, strict=True))
    efforts = sorted({e for cat in catalogs.values() for m in cat.values() for e in m.get("efforts", [])},
                     key=lambda e: ("low", "medium", "high", "xhigh", "max", "ultra").index(e)
                     if e in ("low", "medium", "high", "xhigh", "max", "ultra") else 99)
    rows = await asyncio.to_thread(_rows, svc, templates, zone, now, ctx.t)
    conditions, conditions_error = await asyncio.to_thread(_conditions, ctx, repos)
    return ctx.page(
        request, "recurring.html", "tasks", rows=rows, editing=editing, error=error[:300], saved=bool(saved),
        ran=ran if _TASK_REF.fullmatch(ran) else "",
        repos=repos, available=available, catalogs=catalogs, efforts=efforts,
        oc_groups=opencode_groups(oc_list, ctx.t), zone=zone, weekdays=range(7),
        conditions=conditions, conditions_error=conditions_error, default_cap=rc.DEFAULT_CAP, max_cap=rc.MAX_CAP,
        marks=AGENT_MARKS,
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
    only_if: str = Form(""),
    weekly_cap: str = Form(""),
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
    only_if = only_if.strip()
    if only_if:
        # Only a name the owner listed for this repository; what it runs is read again at each slot.
        listed, problem = await asyncio.to_thread(_conditions, ctx, [repo])
        if problem or only_if not in listed.get(repo, []):
            return _back("rt_unknown_check", ctx, template_id)
    try:
        template = rc.Template(
            id=template_id or rc.new_template_id(), title=title.strip(),
            details=details.replace("\r\n", "\n").strip(), repo=repo, base=project.branch, agent=agent,
            model=model, effort=effort, weekdays=rc.parse_weekdays(days or []), at=at.strip(),
            enabled=bool(enabled), created_at=time.time(), only_if=only_if,
            weekly_cap=rc.parse_cap(weekly_cap))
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


@router.post(PAGE + "/{template_id}/run")
async def recurring_run_now(request: Request, template_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    """TL-17: queue the template's task now (not its schedule; still its weekly cap)."""
    ctx.check_post(request, csrf)
    try:
        task = await asyncio.to_thread(_service(ctx).run_now, template_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown template") from exc
    except UpdateInProgress:
        return _back("rt_run_updating", ctx)
    except ValueError as exc:   # rc.Refused, or the runner refusing the task
        return _back("", ctx, text=str(exc))
    return RedirectResponse(f"{PAGE}?ran={quote(task.id)}#tpl-{template_id}", status_code=303)


@router.post(PAGE + "/{template_id}/delete")
async def recurring_delete(request: Request, template_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    if not await asyncio.to_thread(_service(ctx).delete, template_id):
        raise HTTPException(404, "Unknown template")
    return RedirectResponse(PAGE, status_code=303)
