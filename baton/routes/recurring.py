"""Tasks > Scheduled: what runs by itself (TL-16, TL-17, HX-79; docs/recurring-tasks.md).

Registered before `tasks.router`, so `/tasks/recurring` is this page and not a task id.
A task takes the same agent, model and effort rules as New task (`local_choice`), and
only repositories with a local clone: a template never runs in a work folder (no git,
no undo) and never in the cloud. TL-17: a template may name one check of the
owner's `named-checks.json` for that repository as its condition, has a "most per
week" number, and a Run now button. HX-79: it may write in a conversation instead, at more
kinds of times, or when its own address is called; and a conversation shows what is on its way to it.
HX-80: or begin one of his workflows (`routes/flows.py`), also when something is opened on GitHub.
"""

from __future__ import annotations

import asyncio
import re
import secrets
import time
from datetime import datetime
from types import SimpleNamespace
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import aides, chat_rules, flows, hooks, named_checks, recurring_when as when
from .. import recurring as rc
from ..agent_chat import CHAT_AGENTS
from ..agents import AGENTS
from ..chat_history import written_by
from ..task_card import AGENT_MARKS
from ..task_models import opencode_groups
from ..task_store import Task, UpdateInProgress
from . import chat as chats
from . import outside as outside_routes
from .deps import CTX, AppContext
from .recurring_chat import folder_repo
from .tasks import Refused, local_choice
from .workbench import private

router = APIRouter()
PAGE = "/tasks/recurring"
LATER = "/api/chat-threads/{thread_id}/later"
EXAMPLES = ("morning", "tests", "deps", "alarm")
_TASK_REF = re.compile(r"[\w-]{1,200}")
_typed: dict[str, dict[str, Any]] = {}          # a form that was refused, for the page that says why; the last few


def _service(ctx: AppContext) -> rc.RecurringTasks:
    if ctx.recurring is None:
        raise HTTPException(404, "Recurring tasks are not available")
    return ctx.recurring


# ------------------------------------------------------------------ in words

def _clock_text(ts: float | None, zone: str, t: dict, *, day: bool) -> str:
    if ts is None:
        return ""
    local = datetime.fromtimestamp(ts, rc.zone_info(zone))
    if day:
        return f"{t['rt_day_' + str(local.weekday())]} {local.strftime('%H:%M')}"
    return local.strftime("%Y-%m-%d %H:%M")


def _why(t: dict, reason: str) -> str:
    """A reason is a text of the page by its name, or what the agent's program or a check said."""
    return t.get(reason, reason)


def _run_text(run: rc.Run, zone: str, t: dict) -> str:
    """One history line (TL-17): when, and what happened."""
    stamp = _clock_text(run.slot if run.slot is not None else run.at, zone, t, day=False)
    if run.kind == rc.QUEUED:
        how = "now" if run.manual else "called" if run.slot is None else "queued"
        text = t[f"rt_h_{how}_chat" if run.thread_id else f"rt_h_{how}"] % stamp
        ended, _, why = run.ended.partition(":")
        if ended in (rc.FAILED, rc.LIMIT):
            text += f" · {t['rt_h_failed'] % _why(t, why)}" if ended == rc.FAILED and why else f" · {t['rt_h_limit' if ended == rc.LIMIT else 'rt_h_broke']}"
        return text
    text = t["rt_h_" + run.kind] % (stamp if run.kind in (rc.BUSY, rc.MISSED) else (stamp, _why(t, run.reason))) \
        if run.kind in (rc.BUSY, rc.MISSED, rc.CAPPED, rc.SKIPPED, rc.REFUSED, rc.PAUSED) else ""
    return f"{text} ({t['rt_h_times'] % run.times})" if run.times > 1 else text


def _last_text(tpl: rc.Template, newest: rc.Run | None, zone: str, t: dict) -> str:
    if tpl.note_kind in (rc.CHECKING, rc.SENDING) and tpl.last_slot is not None and (newest is None or newest.at < tpl.last_slot):
        stamp = _clock_text(tpl.last_slot, zone, t, day=False)
        return t["rt_last_checking"] % (stamp, tpl.only_if) if tpl.note_kind == rc.CHECKING else t["rt_last_sending"] % stamp
    return t["rt_last"] % _run_text(newest, zone, t) if newest else ""


def _days_text(days: tuple[int, ...], t: dict) -> str:
    return t["rt_every_day"] if len(days) == 7 else t["rt_weekdays"] if days == (0, 1, 2, 3, 4) else ", ".join(t[f"rt_day_{d}"] for d in days)


def when_text(x: rc.Template, zone: str, t: dict) -> str:
    """When it runs, as its row says it: "Monday to Friday · 09:00, 13:30"."""
    if x.timing == rc.HOOK:
        return t["rt_when_hook"]
    if x.timing == rc.OPENED:
        return t["rt_when_" + x.opened] % x.repo
    if x.timing == rc.ONCE:
        return t["rt_when_once"] % _clock_text(x.once_at, zone, t, day=False)
    if x.timing == rc.DAYS:
        return f"{_days_text(x.weekdays, t)} · {', '.join(x.at.split(' '))}"
    each = t["rt_when_hours"] % (x.every // 60) if x.every % 60 == 0 and x.every > 60 else t["rt_when_hour"] if x.every == 60 else t["rt_when_minutes"] % x.every
    return " · ".join(filter(None, [each, x.hours.replace("-", "–"), _days_text(x.weekdays, t)]))


# ------------------------------------------------------------------ the page

def _conditions(ctx: AppContext, repos: list[str]) -> tuple[dict[str, list[str]], str]:
    """Check names the owner listed per repository in named-checks.json, and an error
    when the file cannot be used (the form then offers no condition)."""
    try:
        table = named_checks.load(ctx.settings.data_dir / named_checks.CHECKS_FILE)
    except named_checks.ChecksConfigError as exc:
        return {}, str(exc)
    return {r: sorted(named_checks.for_workspace(table, r)) for r in repos
            if named_checks.for_workspace(table, r)}, ""


def _link(agent: str, thread_id: str) -> str:
    return f"/chat?agent={quote(agent)}&thread={quote(thread_id)}"


def _rows(ctx: AppContext, svc: rc.RecurringTasks, templates: list[rc.Template], zone: str, now: float) -> list[dict]:
    t, rows = ctx.t, []
    names = ctx.chat_history.titles([x.thread_id for x in templates if x.thread_id])
    flow_names = {f["id"]: f["name"] for f in flows.every(ctx.settings.data_dir)} if any(x.flow_id for x in templates) else {}
    aide_names = {a.id: a.name for a in aides.every(ctx.settings.data_dir)} if any(x.aide_id for x in templates) else {}
    for x in templates:
        history = svc.history(x.id)
        done = x.timing == rc.ONCE and not x.enabled and x.last_slot is not None
        rows.append({
            "tpl": x, "when": when_text(x, zone, t), "done": done,
            "next": _clock_text(rc.next_slot(x, now, zone), zone, t, day=True) if x.enabled and x.timing != rc.ONCE else "",
            "last": _last_text(x, history[0] if history else None, zone, t),
            "bad": bool(history) and (history[0].kind in (rc.REFUSED, rc.PAUSED) or history[0].ended.startswith(rc.FAILED)),
            "last_link": _made(x, history[0]) if history else "",
            "history": [{"text": _run_text(h, zone, t), "link": _made(x, h)} for h in history],
            "week": svc.queued_this_week(x.id, now),
            "busy": svc.busy(x),
            "chat": {"link": _link(x.agent, x.thread_id), "title": names.get(x.thread_id) or t["rt_untitled"]} if x.thread_id in names else None,
            "flow": flow_names.get(x.flow_id, ""), "aide": aide_names.get(x.aide_id, ""),
            "calls": [{"text": _call_text(c, zone, t), "event": c.event, "size": c.size} for c in svc.calls.last(x.id)] if x.timing in (rc.HOOK, rc.OPENED) else [],
        })
    # What was sent once and is over goes last.
    return sorted(rows, key=lambda r: r["done"])


def _made(x: rc.Template, run: rc.Run) -> str:
    if run.task_id.startswith("wf-"):
        return f"/tasks/workflows?run={quote(run.task_id)}"
    return f"/tasks/{quote(run.task_id)}" if run.task_id else _link(x.agent, run.thread_id) if run.thread_id else ""


def _call_text(line: hooks.Line, zone: str, t: dict) -> str:
    what = t["rt_c_" + line.outcome]
    return f"{_clock_text(line.at, zone, t, day=False)} · {what}{': ' + _why(t, line.reason) if line.reason else ''}"


def _threads(ctx: AppContext, chosen: str) -> list[tuple[str, list[dict[str, str]]]]:
    """The conversations a message can go to, by project, the latest first."""
    found = [x for x in ctx.chat_history.list_threads(limit=120) if x["agent"] in CHAT_AGENTS and x["msg_count"]]
    if chosen and all(x["id"] != chosen for x in found):
        one = ctx.chat_history.get_thread(chosen)
        found = [one, *found] if one and one["agent"] in CHAT_AGENTS else found
    groups: dict[str, list[dict[str, str]]] = {}
    for x in found:
        groups.setdefault(x["folder_label"] or "—", []).append({"id": x["id"], "title": x["title"] or ctx.t["rt_untitled"]})
    return list(groups.items())


def _folders(ctx: AppContext) -> list[dict[str, str]]:
    return [{"key": f["key"], "label": f.get("name") or f["label"]} for f in ctx.folder_choices()
            if f.get("kind") not in (*outside_routes.CLOSED_FOLDERS, "copy") and not f.get("hidden")]


def _blank(ctx: AppContext, now: float, zone: str) -> dict[str, Any]:
    """The form before he writes anything."""
    hour = datetime.fromtimestamp(now + 3600, rc.zone_info(zone)).replace(minute=0)
    return {"title": "", "details": "", "repo": "", "agent": "", "model": "", "effort": "", "weekdays": (0, 1, 2, 3, 4), "at": ["09:00"], "enabled": True,
            "only_if": "", "weekly_cap": rc.DEFAULT_CAP, "kind": rc.TASK, "timing": rc.DAYS, "every": "2", "every_unit": "h", "start": "", "end": "",
            "once": f"{hour:%Y-%m-%dT%H:%M}", "thread_id": "", "folder": "", "asks": "each", "conditions": "", "flow_id": "", "opened": "issue"}


def _of(x: rc.Template, blank: dict[str, Any], zone: str) -> dict[str, Any]:
    """The form with what a template says."""
    start, _, end = x.hours.partition("-")
    hours = x.every and x.every % 60 == 0
    return blank | {k: getattr(x, k) for k in ("title", "details", "repo", "agent", "model", "effort", "weekdays", "enabled", "only_if", "weekly_cap", "kind",
                                               "timing", "thread_id", "folder", "asks", "conditions", "flow_id")} | {"opened": x.opened or "issue",
        "at": x.at.split(" "), "start": start, "end": end, **({"every": str(x.every // 60 if hours else x.every), "every_unit": "h" if hours else "m"} if x.every else {}),
        **({"once": f"{datetime.fromtimestamp(x.once_at, rc.zone_info(zone)):%Y-%m-%dT%H:%M}"} if x.once_at else {})}


def _example(ctx: AppContext, name: str) -> dict[str, Any]:
    """One of the ready-made ones (`EXAMPLES`), as T3 Code starts an empty page."""
    t = ctx.t
    own = {"morning": {"kind": rc.CHAT, "at": ["08:30"], "weekly_cap": 5},
           "tests": {"kind": rc.CHAT, "timing": rc.EVERY, "every": "4", "start": "09:00", "end": "21:00", "weekly_cap": 20},
           "deps": {"at": ["03:00"], "weekdays": (0,), "weekly_cap": 1},
           "alarm": {"kind": rc.CHAT, "timing": rc.HOOK, "weekly_cap": 20}}[name]
    return {"title": t[f"rt_ex_{name}"], "details": t[f"rt_ex_{name}_text"], **own}


def _repeat(ctx: AppContext, thread_id: str) -> dict[str, Any]:
    """"Repeat a message…" of a conversation: it and his last message, for him to change."""
    thread = ctx.chat_history.get_thread(thread_id)
    if thread is None or thread["agent"] not in CHAT_AGENTS:
        return {}
    said = [m["content"] for m in thread["messages"] if m["role"] == "user" and not m["meta"] and not written_by(m)]
    return {"kind": rc.CHAT, "thread_id": thread_id, "title": (thread["title"] or "")[:rc.MAX_TITLE], "details": said[-1][:rc.MAX_DETAILS] if said else ""}


def _flow(ctx: AppContext, flow_id: str) -> dict[str, Any]:
    """"Begin it by itself…" of a workflow: it, and its values for him to fill."""
    found = flows.get(ctx.settings.data_dir, flow_id)
    return {"kind": rc.FLOW, "flow_id": flow_id, "title": found["name"], "details": "\n".join(f"{v['name']} = {' '.join(v['default'].split())}" for v in found["start"])} if found else {}


async def _page(request: Request, ctx: AppContext, *, edit: str = "", error: str = "", saved: bool = False, ran: str = "", sent: str = "",
                new: bool = False, fill: dict[str, Any] | None = None, made: dict[str, str] | None = None) -> HTMLResponse:
    svc = _service(ctx)
    templates = await asyncio.to_thread(svc.list)
    zone = svc.zone()
    now = svc.clock()
    editing = next((x for x in templates if x.id == edit and not x.aide_id), None)      # HX-109: a helper's is written on the page of that helper
    blank = _blank(ctx, now, zone)
    e = (_of(editing, blank, zone) if editing else blank) | (fill or {})
    projects, _ = await ctx.hub.load()
    repos = sorted({p.repo for p in projects if ctx.runner.repos.get(p.repo)})
    available = await asyncio.to_thread(ctx.runner.agents_available)
    agents = [a for a in ("claude-code", "codex", "gemini") if not available.get(a, "missing")]
    keep = [e["model"]] if e["model"] else []            # HX-74: the one it runs with, hidden or not
    oc_list, *choices = await asyncio.gather(
        asyncio.to_thread(ctx.offered_opencode, *keep) if not available.get("opencode", "missing")
        else asyncio.sleep(0, result=[]),
        *(asyncio.to_thread(ctx.offered, a, *keep) for a in agents),
    )
    catalogs = dict(zip(agents, choices, strict=True))
    efforts = sorted({e for cat in catalogs.values() for m in cat.values() for e in m.get("efforts", [])},
                     key=lambda e: ("low", "medium", "high", "xhigh", "max", "ultra").index(e)
                     if e in ("low", "medium", "high", "xhigh", "max", "ultra") else 99)
    rows = await asyncio.to_thread(_rows, ctx, svc, templates, zone, now)
    conditions, conditions_error = await asyncio.to_thread(_conditions, ctx, repos)
    here = f"{request.headers.get('x-forwarded-proto') or request.url.scheme}://{request.headers.get('host', '')}"
    called = any(x.timing == rc.HOOK for x in templates)
    wrote = await asyncio.to_thread(ctx.chat_history.get_thread, sent) if _TASK_REF.fullmatch(sent) else None
    return ctx.page(
        request, "recurring.html", "tasks", rows=rows, editing=editing, e=SimpleNamespace(**e),
        error=error[:300], saved=saved, open_form=bool(editing or error or fill or new or not rows),
        ran=ran if _TASK_REF.fullmatch(ran) else "", sent=_link(wrote["agent"], sent) if wrote else "",
        repos=repos, every_repo=sorted({p.repo for p in projects}), available=available, catalogs=catalogs, efforts=efforts,
        oc_groups=opencode_groups(oc_list, ctx.t), zone=zone, weekdays=range(7),
        conditions=conditions, conditions_error=conditions_error, max_cap=rc.MAX_CHAT_CAP, task_cap=rc.MAX_CAP,
        marks=AGENT_MARKS, threads=await asyncio.to_thread(_threads, ctx, e["thread_id"]), folders=await asyncio.to_thread(_folders, ctx),
        flows=await asyncio.to_thread(flows.every, ctx.settings.data_dir), examples=EXAMPLES, address=(await asyncio.to_thread(ctx.reach.base, here) or here) + hooks.PATH if called else "", made=made, asks=rc.ASKS,
    )


@router.get(PAGE, response_class=HTMLResponse)
async def recurring_page(request: Request, edit: str = "", error: str = "", saved: int = 0, ran: str = "", sent: str = "",
                         new: int = 0, example: str = "", thread: str = "", flow: str = "", typed: str = "", ctx: AppContext = CTX):
    _service(ctx)
    fill = _typed.get(typed) or (_example(ctx, example) if example in EXAMPLES else await asyncio.to_thread(_repeat, ctx, thread) if thread
                                 else await asyncio.to_thread(_flow, ctx, flow) if flow else None)
    return await _page(request, ctx, edit=edit, error=error, saved=bool(saved), ran=ran, sent=sent, new=bool(new), fill=fill)


def _back(msg_key: str, ctx: AppContext, edit: str = "", text: str = "", typed: dict[str, Any] | None = None) -> RedirectResponse:
    msg = text or ctx.t.get(msg_key, ctx.t["rt_invalid"])
    tail = f"&edit={quote(edit)}" if edit else ""
    if typed is not None:
        # What he wrote comes back with the reason. In memory: a message may be private, and it is for a moment.
        ident = secrets.token_urlsafe(9)
        _typed[ident] = typed
        for old in list(_typed)[:-8]:
            _typed.pop(old, None)
        tail += f"&typed={ident}"
    return RedirectResponse(f"{PAGE}?error={quote(msg[:300])}{tail}#recurring-form", status_code=303)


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
    at: Annotated[list[str] | None, Form()] = None,
    days: Annotated[list[str] | None, Form()] = None,
    enabled: str = Form(""),
    only_if: str = Form(""),
    weekly_cap: str = Form(""),
    kind: str = Form(rc.TASK),
    timing: str = Form(rc.DAYS),
    every: str = Form(""),
    every_unit: str = Form("h"),
    start: str = Form(""),
    end: str = Form(""),
    once: str = Form(""),
    thread: str = Form(""),
    folder: str = Form(""),
    asks: str = Form("each"),
    call_if: str = Form(""),
    flow: str = Form(""),
    opened: str = Form("issue"),
    opened_in: str = Form(""),
    template_id: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    svc = _service(ctx)
    if template_id and ((was := await asyncio.to_thread(svc.get, template_id)) is None or was.aide_id):
        raise HTTPException(404, "Unknown template")
    details = details.replace("\r\n", "\n").strip()
    typed = {"title": title, "details": details, "repo": repo, "agent": agent, "model": oc_model if agent == "opencode" else model, "effort": effort,
             "weekdays": tuple(int(d) for d in days or [] if d in set("0123456")), "at": [x for x in at or [] if x] or ["09:00"], "enabled": bool(enabled),
             "only_if": only_if, "weekly_cap": weekly_cap, "kind": kind, "timing": timing, "every": every, "every_unit": every_unit, "start": start, "end": end,
             "once": once, "thread_id": thread, "folder": folder, "asks": asks, "conditions": call_if, "flow_id": flow, "opened": opened}
    if timing == rc.OPENED:
        typed["repo"] = opened_in

    def no(key: str, text: str = "") -> RedirectResponse:
        return _back(key, ctx, template_id, text=text, typed=typed)

    base = ""
    if kind == rc.FLOW:
        # What it begins has its own agents and projects. Here only what is opened needs a repository, one of his.
        found = await asyncio.to_thread(flows.get, ctx.settings.data_dir, flow)
        if found is None:
            return no("rt_invalid_flow")
        names = [v["name"] for v in found["start"]]
        try:
            flows.check_values(details)
        except ValueError as exc:
            return no(str(exc))
        if set(flows.values_of(details)) - set(names):
            return no("", text=ctx.t["rt_invalid_names"].format(names=", ".join(names) or "—"))
        repo = opened_in if timing == rc.OPENED else ""
        if repo and repo not in {p.repo for p in (await ctx.hub.load())[0]}:
            return no("rt_unknown_repo")
        agent = model = effort = only_if = thread = folder = ""
        asks = "each"
    elif kind == rc.CHAT:
        try:
            repo, agent, model, effort, folder = await _conversation(ctx, thread, folder, agent, model, effort, oc_model, asks)
        except Refused as exc:
            return no(str(exc), text="" if str(exc) in ctx.t else str(exc))
    else:
        thread = folder = ""
        projects, _ = await ctx.hub.load()
        project = next((p for p in projects if p.repo == repo), None)
        if project is None or not ctx.runner.repos.get(repo):
            return no("rt_unknown_repo")
        if agent not in AGENTS:
            return no("rt_invalid")
        base = project.branch
        try:
            model, effort = await local_choice(ctx, repo, agent, model, effort, oc_model)
        except Refused as exc:
            return no("", text=str(exc))
    only_if = only_if.strip()
    if only_if:
        # Only a name the owner listed for this repository; what it runs is read again at each slot.
        listed, problem = await asyncio.to_thread(_conditions, ctx, [repo] if repo else [])
        if problem or only_if not in listed.get(repo, []):
            return no("rt_unknown_check")
    try:
        template = rc.Template(
            id=template_id or rc.new_template_id(), title=title.strip(), details=details, repo=repo, base=base, agent=agent,
            model=model, effort=effort, weekdays=rc.parse_weekdays(days or []) if timing in (rc.DAYS, rc.EVERY) else (0, 1, 2, 3, 4),
            at=when.parse_times(at or []) if timing == rc.DAYS else "09:00", enabled=bool(enabled), created_at=time.time(), only_if=only_if,
            weekly_cap=rc.parse_cap(weekly_cap, rc.MAX_CAP if kind == rc.TASK else rc.MAX_CHAT_CAP), kind=kind, timing=timing,
            every=when.parse_every(every, every_unit) if timing == rc.EVERY else 0, hours=when.parse_hours(start, end) if timing == rc.EVERY else "",
            once_at=when.parse_once(once, svc.zone(), svc.clock()) if timing == rc.ONCE else 0.0, thread_id=thread, folder=folder,
            asks=asks, conditions=call_if.replace("\r\n", "\n").strip() if timing in (rc.HOOK, rc.OPENED) else "",
            flow_id=flow if kind == rc.FLOW else "", opened=opened if timing == rc.OPENED else "")
        await asyncio.to_thread(svc.save, template)
    except ValueError as exc:
        return no(str(exc))
    return RedirectResponse(f"{PAGE}?saved=1#tpl-{template.id}", status_code=303)


async def _conversation(ctx: AppContext, thread_id: str, folder: str, agent: str, model: str, effort: str, oc_model: str, asks: str) -> tuple[str, str, str, str, str]:
    """(repository, agent, model, effort, folder) of a message: the ones of its conversation, or the ones he chose for
    a new one each time. Refused with the text's name, or with the text."""
    if thread_id:
        thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
        if thread is None or thread["agent"] not in CHAT_AGENTS:
            raise Refused("rt_invalid_where")
        return await asyncio.to_thread(folder_repo, ctx, thread["folder_key"]), thread["agent"], thread["model"], thread["effort"], ""
    if folder not in {f["key"] for f in await asyncio.to_thread(_folders, ctx)}:
        raise Refused("rt_invalid_where")
    if agent not in CHAT_AGENTS:
        raise Refused("rt_invalid_chat_agent")
    if asks != "full" and asks not in chat_rules.levels_for(agent, "confirm", True):
        raise Refused("rt_invalid_asks")
    try:
        # Without a model, the one his new conversations start with: written down, so that the page says it.
        agent, model, effort = await outside_routes._with(ctx, {"agent": agent, "model": oc_model if agent == "opencode" else model, "effort": effort}, folder)
        await chats._check_model(ctx, agent, model)
        if asks == "full":
            await chats._check_full_model(ctx, agent, model)
    except HTTPException as exc:
        raise Refused(str(exc.detail)) from exc
    return await asyncio.to_thread(folder_repo, ctx, folder), agent, model, "" if effort == "default" else effort, folder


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
    """TL-17: run it now (not its schedule; still its weekly cap)."""
    ctx.check_post(request, csrf)
    try:
        made = await asyncio.to_thread(_service(ctx).run_now, template_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown template") from exc
    except UpdateInProgress:
        return _back("rt_run_updating", ctx)
    except ValueError as exc:   # rc.Refused, or the runner refusing the task
        return _back("", ctx, text=_why(ctx.t, str(exc)))
    if isinstance(made, str) and made.startswith("wf-"):
        return RedirectResponse(f"/tasks/workflows?run={quote(made)}", status_code=303)
    return RedirectResponse(f"{PAGE}?{f'ran={quote(made.id)}' if isinstance(made, Task) else f'sent={quote(made)}'}#tpl-{template_id}", status_code=303)


@router.post(PAGE + "/{template_id}/secret", response_class=HTMLResponse)
async def recurring_secret(request: Request, template_id: str, do: str = Form("new"), csrf: str = Form(""), ctx: AppContext = CTX):
    """HX-79: make the secret of its address, and show it this once; or take it away, and the address stops."""
    ctx.check_post(request, csrf)
    svc = _service(ctx)
    try:
        if do == "off":
            await asyncio.to_thread(svc.drop_secret, template_id)
            return RedirectResponse(f"{PAGE}#tpl-{template_id}", status_code=303)
        secret = await asyncio.to_thread(svc.new_secret, template_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown template") from exc
    answer = await _page(request, ctx, made={"id": template_id, "secret": secret})
    answer.headers["Cache-Control"] = "no-store"
    return answer


@router.post(PAGE + "/{template_id}/delete")
async def recurring_delete(request: Request, template_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    if not await asyncio.to_thread(_service(ctx).delete, template_id):
        raise HTTPException(404, "Unknown template")
    return RedirectResponse(PAGE, status_code=303)


# ------------------------------------------------------------------ from a conversation

async def _coming(ctx: AppContext, thread_id: str) -> dict[str, Any]:
    """What is on its way to a conversation: what he sends once, and what repeats."""
    svc = _service(ctx)
    if await asyncio.to_thread(ctx.chat_history.get_thread, thread_id) is None:
        raise HTTPException(404, ctx.t["rt_why_deleted"])
    zone, now = svc.zone(), svc.clock()
    return {"coming": [{"id": x.id, "once": x.timing == rc.ONCE, "text": x.details if x.timing == rc.ONCE else x.title, "at": rc.next_slot(x, now, zone),
                        "when": when_text(x, zone, ctx.t)} for x in await asyncio.to_thread(svc.of_thread, thread_id)]}


@router.get(LATER)
async def later_list(thread_id: str, ctx: AppContext = CTX):
    return private(await _coming(ctx, thread_id))


@router.post(LATER)
async def later_add(request: Request, thread_id: str, ctx: AppContext = CTX):
    """{text, at}: send this message to this conversation once, at `at` (unix seconds)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    svc, body = _service(ctx), await chats._json_body(request)
    text, at = body.get("text"), body.get("at")
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    if thread is None or thread["agent"] not in CHAT_AGENTS:
        raise HTTPException(404, ctx.t["rt_why_deleted"])
    try:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("rt_invalid_message")
        if isinstance(at, bool) or not isinstance(at, (int, float)):
            raise ValueError("rt_invalid_once")
        first = next(line.strip() for line in text.splitlines() if line.strip())
        added = await asyncio.to_thread(svc.save, rc.Template(
            id=rc.new_template_id(), title=first[:80], details=text.strip(), repo="", base="", agent=thread["agent"], model=thread["model"],
            effort=thread["effort"], kind=rc.CHAT, timing=rc.ONCE, once_at=when.later(float(at), svc.clock()), thread_id=thread_id))
    except ValueError as exc:
        raise HTTPException(400, ctx.t.get(str(exc), ctx.t["rt_invalid"])) from exc
    return private({**await _coming(ctx, thread_id), "added": added.id})


@router.delete(LATER + "/{template_id}")
async def later_cancel(request: Request, thread_id: str, template_id: str, ctx: AppContext = CTX):
    """Take back what was to be sent once. What repeats is stopped on its page."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    svc = _service(ctx)
    found = await asyncio.to_thread(svc.get, template_id)
    if found is None or found.thread_id != thread_id or found.timing != rc.ONCE:
        raise HTTPException(404, ctx.t["rt_later_gone"])
    await asyncio.to_thread(svc.delete, template_id)
    return private({**await _coming(ctx, thread_id), "text": found.details})
