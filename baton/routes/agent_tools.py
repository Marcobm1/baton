"""HX-74: the agents of this computer: their version and its update, on or off, their models, and
what a new chat or task starts with (/settings#agents, and the list of models of the chat)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from .. import agent_accounts, agent_health, agent_prefs, agents
from ..agent_updates import UPDATE_LIMIT, WORDS, UpdateRefused
from ..agents import AGENTS, REVIEWED_AGENTS
from ..sandbox import setup_text
from ..task_card import AGENT_MARKS, short_duration
from ..task_models import readable_model_name, renew
from .chat import _json_body, composer_profile
from .deps import CTX, AppContext
from .model_lists import groups

router = APIRouter()
_PRIVATE = {"Cache-Control": "no-store"}
SHOWN_FOR = 3600            # how long the end of an update stays on the page


# ------------------------------------------------------------ what is in the way

def at_work(ctx: AppContext, agent: str) -> list[dict[str, str]]:
    """What the program of `agent` is doing now. Asked with the queue held: it takes no lock of the runner's."""
    def uses(task) -> bool:
        return (task.agent == agent or (agent == "codex" and task.agent == "local")
                or (agent == "claude-code" and task.agent in REVIEWED_AGENTS))         # it reviews their work
    found = [{"kind": "task", "name": t.title, "href": f"/tasks/{t.id}"} for t in ctx.runner.at_work() if uses(t)]
    chats = ctx.agent_chats.at_work_with(agent)
    names = ctx.chat_history.titles([str(getattr(c, "_thread_id", "")) for c in chats]) if chats else {}
    for chat in chats:
        thread = str(getattr(chat, "_thread_id", ""))
        found.append({"kind": "chat", "name": names.get(thread) or ctx.t["chat_untitled"],
                      "href": f"/chat?agent={agent}&thread={thread}" if thread else ""})
    if ctx.townhall.active_count():
        found.append({"kind": "debate", "name": "", "href": "/townhall"})
    return found


def changed(ctx: AppContext, agent: str, ran: bool) -> None:
    """The program may be another one (`ran`): its models are read again. What waited for it goes on."""
    if ran and agent == "opencode":
        agents.renew_opencode_models()
    elif ran:
        renew(agent)
    ctx.townhall_catalog = None
    ctx.runner.forget_available()
    ctx.runner.dispatch()


# ------------------------------------------------------------------ in words

def _why(ctx: AppContext, why: list[dict[str, str]]) -> list[dict[str, str]]:
    """What is in the way, each with its words and where to see it."""
    out = [{"text": ctx.t["agv_in_" + w["kind"]].format(name=AGENTS.get(w["name"], w["name"])[:80]), "href": w["href"]} for w in why[:3]]
    return out + ([{"text": f"+{len(why) - 3}", "href": ""}] if len(why) > 3 else [])


def wrong(ctx: AppContext, agent: str, known: dict[str, Any] | None = None) -> dict[str, Any]:
    """HX-93: what keeps this agent from working here, in words, with the order that puts it right. `state` "": nothing."""
    t, now = ctx.t, ctx.agent_health.known(agent)
    state, words = now["state"], {"agent": AGENTS[agent]}
    out = {"agent": agent, "name": AGENTS[agent], "state": state, "asking": now["asking"]}
    if not state:
        return out
    key = "agh_" + state.replace("-", "_")
    command = agent_health.order(agent, state, known or ctx.agent_versions.known(agent))
    return {**out, "title": t[key].format(**words), "text": t[key + "_text" if command else "agh_by_page"].format(**words), "command": command, "page": agent_health.PAGES[agent]}


def view(ctx: AppContext, agent: str, prefs: dict[str, Any] | None = None) -> dict[str, Any]:
    """One agent as the pages draw it, with its lines already written."""
    t, name = ctx.t, AGENTS[agent]
    known = ctx.agent_versions.known(agent)
    prefs = prefs or ctx.agent_prefs
    if not known["installed"]:
        kind, line = "missing", t["agv_missing"]
    elif not known["version"]:
        kind, line = ("reading", t["agv_reading"]) if known["checking"] or not known["read_at"] else ("unknown", t["agv_unread"])
    elif known["new"]:
        kind, line = "new", t["agv_new"].format(version=known["latest"])
    elif not known["package"]:
        kind, line = "unknown", t["agv_no_latest"]
    elif known["latest"]:
        kind, line = "ok", t["agv_ok"]
    else:
        kind, line = ("reading", t["agv_asking"]) if known["checking"] else ("unknown", t["agv_no_answer"])
    note = t.get("agv_by_" + known["how"], "") if known["installed"] and not known["can_update"] else ""
    run, update = known["update"], None
    if run and (not run["ended"] or time.time() - run["ended"] < SHOWN_FOR):
        words = {"agent": name, "what": "", "before": run["before"] or "?", "after": run["after"] or "?",
                 "reason": run["reason"] or "?", "minutes": UPDATE_LIMIT // 60}
        text = t["agv_" + run["state"]].format(**words).strip()
        if run["state"] == "same" and known["also"]:
            text += " " + t["agv_also"]
        update = {"state": run["state"], "text": text, "tail": run["tail"], "why": _why(ctx, run["why"])}
    return {
        "agent": agent, "name": name, "mark": AGENT_MARKS[agent], "on": agent not in prefs["off"], "installed": known["installed"],
        "version": known["version"], "latest": known["latest"], "new": known["new"], "kind": kind, "line": line, "note": note,
        "command": known["also"] if run and run["state"] == "same" and known["also"] else known["command"],
        "can_update": known["can_update"], "checking": known["checking"],
        "checked": t["agv_checked"].format(age=short_duration(max(0, time.time() - known["read_at"]))) if known["read_at"] else "",
        "notice": t["agv_notice"].format(agent=name, version=known["latest"]) if known["new"] and not known["quiet"] else "",
        "update": update, "wrong": wrong(ctx, agent, known),
    }


def everyone(ctx: AppContext) -> list[dict[str, Any]]:
    prefs = ctx.agent_prefs
    return [view(ctx, agent, prefs) for agent in agent_prefs.MANAGED]


def _agent(ctx: AppContext, agent: str) -> str:
    if agent not in WORDS or ctx.agent_versions is None:
        raise HTTPException(404, "Unknown agent")
    return agent


def _look(ctx: AppContext, force: bool = False) -> None:
    ctx.agent_versions.look(force=force)
    for agent in agent_prefs.MANAGED:
        if agent not in ctx.agent_prefs["off"]:
            ctx.agent_health.look(agent, force=force)


# ------------------------------------------------------------ what is wrong with it

@router.post("/api/agent-setup")
async def sandbox_status(request: Request, agent: str = "", ctx: AppContext = CTX):
    """The same display hint as /chat. No change of permissions or launch here."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if agent not in (*agent_accounts.PROVIDERS, "opencode") or agent in await asyncio.to_thread(lambda: ctx.agent_prefs["off"]):
        raise HTTPException(404, "Unknown agent")
    if agent == "opencode":
        steps, confirm = await asyncio.gather(asyncio.to_thread(ctx.agent_chats.sandbox_setup),
                                              asyncio.to_thread(ctx.agent_chats.confirm_setup, agent))
        return JSONResponse({"ready": not steps, "hint": setup_text(ctx.t, steps),
                             "confirm": setup_text(ctx.t, confirm)}, headers=_PRIVATE)
    steps = await asyncio.to_thread(ctx.agent_chats.sandbox_setup, agent)
    return JSONResponse({"ready": not steps, "hint": setup_text(ctx.t, steps)}, headers=_PRIVATE)


@router.post("/api/agent-accounts")
async def accounts(request: Request, ctx: AppContext = CTX, agent: str = ""):
    """Explicit scans only. Send each status separately to the panel, keep older clients host-only."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    state = request.app.state
    if agent and agent not in agent_accounts.PROVIDERS:
        raise HTTPException(404, "Unknown agent")
    if request.headers.get("accept") == "text/event-stream":
        if not hasattr(state, "agent_account_checks"):
            state.agent_account_checks = {}
        selected = (agent,) if agent else agent_accounts.PROVIDERS
        return StreamingResponse(agent_accounts.stream(ctx, state.agent_account_checks, selected),
                                 media_type="text/event-stream", headers={**_PRIVATE, "X-Accel-Buffering": "no"})
    if agent:
        raise HTTPException(406, "Expected an account stream")

    async def check():
        try:
            off = await asyncio.to_thread(lambda: ctx.agent_prefs["off"])
            found = await agent_accounts.discover(ctx.agent_versions, off)
            off = await asyncio.to_thread(lambda: ctx.agent_prefs["off"])
            return [row | {"state": "off"} if row["agent"] in off else row for row in found]
        finally:
            state.agent_account_scan = None

    scan = getattr(state, "agent_account_scan", None)
    if scan is None:
        scan = state.agent_account_scan = asyncio.create_task(check())
    # Closing one tab leaves the shared check running for the others.
    return JSONResponse({"accounts": await asyncio.shield(scan)}, headers=_PRIVATE)


@router.get("/api/agent-health")
async def health(agent: str = "", ctx: AppContext = CTX):
    """What is known now; `asking` says to come back for the rest."""
    await asyncio.to_thread(ctx.agent_health.look, _agent(ctx, agent))
    return JSONResponse(await asyncio.to_thread(wrong, ctx, agent), headers=_PRIVATE)


@router.post("/api/agent-health/{agent}/check")
async def health_check(request: Request, agent: str, ctx: AppContext = CTX):
    """Look again now: he has just put it right, or a turn has failed."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    await asyncio.to_thread(ctx.agent_health.look, _agent(ctx, agent), force=True)
    ctx.runner.forget_available()
    return JSONResponse(await asyncio.to_thread(wrong, ctx, agent), headers=_PRIVATE)


# ----------------------------------------------------------------- versions

@router.get("/api/agent-versions")
async def versions(ctx: AppContext = CTX):
    """What is known now. What is not, or is old, is looked for meanwhile: `checking` says to ask again."""
    await asyncio.to_thread(_look, ctx)
    return JSONResponse({"agents": await asyncio.to_thread(everyone, ctx)}, headers=_PRIVATE)


@router.post("/api/agent-versions/check")
async def versions_check(request: Request, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    await asyncio.to_thread(_look, ctx, True)
    return JSONResponse({"agents": await asyncio.to_thread(everyone, ctx)}, headers=_PRIVATE)


@router.post("/api/agent-versions/{agent}/update")
async def version_update(request: Request, agent: str, ctx: AppContext = CTX):
    """Run the update of this agent's own program. The page names the agent and nothing else."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    _agent(ctx, agent)
    try:
        await asyncio.to_thread(ctx.agent_versions.update, agent, wait=body.get("wait") is True)
    except UpdateRefused as exc:
        why = _why(ctx, exc.why)
        text = ctx.t[exc.key].format(agent=AGENTS[agent], what=", ".join(w["text"] for w in why))
        return JSONResponse({"detail": text, "lead": ctx.t[exc.key].format(agent=AGENTS[agent], what="").strip(), "why": why,
                             "open": exc.key == "agv_err_open"}, status_code=409)
    return JSONResponse(await asyncio.to_thread(view, ctx, agent), status_code=202)


@router.post("/api/agent-versions/{agent}/withdraw")
async def version_withdraw(request: Request, agent: str, ctx: AppContext = CTX):
    """Do not wait to update it any longer."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if not ctx.agent_versions.withdraw(_agent(ctx, agent)):
        raise HTTPException(409, ctx.t["agv_err_late"])
    return JSONResponse({"ok": True})


@router.post("/api/agent-versions/{agent}/quiet")
async def version_quiet(request: Request, agent: str, ctx: AppContext = CTX):
    """Take the notice of one version away, on every device."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    try:
        await asyncio.to_thread(ctx.agent_versions.hush, _agent(ctx, agent), str(body.get("version") or ""))
    except ValueError as exc:
        raise HTTPException(400, "Unknown version") from exc
    return JSONResponse({"ok": True})


# ------------------------------------------------------------------- models

@router.get("/api/agent-models")
async def models(agent: str = "", keep: str = "", ctx: AppContext = CTX, composer: bool = False):
    """The list of the chat (`groups`), and all of them with their marks for the settings (`all`)."""
    _agent(ctx, agent)

    def read() -> dict[str, Any]:
        families = ctx.models.active_families() if agent == "opencode" else None
        if composer:
            profile = composer_profile(ctx, agent)
            return {**groups(ctx, agent, families=families), "profile": profile}
        kept = ctx.agent_prefs["models"].get(agent) or {}
        whole = dict.fromkeys(ctx.opencode_models_fn(), {}) if agent == "opencode" else ctx.catalog_fn(agent)
        rows = [{"id": m, "label": readable_model_name(m, v.get("label", "")), "efforts": list(v.get("efforts") or []),
                 **{mark: m in kept.get(mark, ()) for mark in agent_prefs.MARKS}} for m, v in whole.items()]
        order = {m: i for i, m in enumerate(kept.get("fav", ()))}
        rows.sort(key=lambda r: (r["hidden"], not r["fav"], order.get(r["id"], 0)))
        listed = groups(ctx, agent, keep[:200], families=families)
        return {**listed, "all": [row | {"new": row["id"] in listed["new"]} for row in rows]}

    return JSONResponse(await asyncio.to_thread(read), headers=_PRIVATE)


@router.post("/api/agent-models")
async def models_mark(request: Request, ctx: AppContext = CTX):
    """A favourite, a hidden one or one of his own: {"agent", "model", "what", "on"}."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    agent, model, what = (str(body.get(k) or "").strip() for k in ("agent", "model", "what"))
    _agent(ctx, agent)
    if what == "own" and body.get("on") is True:
        if not agent_prefs.is_model(agent, model):
            raise HTTPException(400, ctx.t["agm_err_name_oc" if agent == "opencode" else "agm_err_name"])
        whole = await asyncio.to_thread(ctx.opencode_models_fn if agent == "opencode" else ctx.catalog_fn, *(() if agent == "opencode" else (agent,)))
        if model in whole:
            raise HTTPException(409, ctx.t["agm_err_there"])
    try:
        await asyncio.to_thread(agent_prefs.mark, ctx.settings.data_dir, agent, model, what, body.get("on") is True)
    except ValueError as exc:
        raise HTTPException(400, "Unknown model or mark") from exc
    ctx.townhall_catalog = None
    return JSONResponse({"ok": True})


# ------------------------------------------------------- on, off, and what is first

@router.post("/machines/agents")
async def agent_power(request: Request, agent: str = Form(""), enabled: bool = Form(False), csrf: str = Form(""), ctx: AppContext = CTX):
    """Offer an agent for new chats and tasks, or not."""
    ctx.check_post(request, csrf)
    await asyncio.to_thread(agent_prefs.set_on, ctx.settings.data_dir, _agent(ctx, agent), enabled)
    ctx.townhall_catalog = None
    ctx.runner.forget_available()
    return RedirectResponse(f"/settings?agent={agent}#agent-{agent}", status_code=303)


@router.post("/machines/agent-start")
async def agent_start(request: Request, key: str = Form(""), choice: str = Form(""), effort: str = Form(""), csrf: str = Form(""),
                      ctx: AppContext = CTX):
    """What a new chat or a new task starts with, or where to go when an agent has no quota left."""
    ctx.check_post(request, csrf)
    agent, _, model = choice.partition("|")
    if agent:
        _agent(ctx, agent)
        whole = dict.fromkeys(await asyncio.to_thread(ctx.opencode_models_fn), {}) if agent == "opencode" else await asyncio.to_thread(ctx.catalog_fn, agent)
        if model and model not in whole:
            raise HTTPException(400, ctx.t["invalid_model"])
        if not model or effort not in (whole[model].get("efforts") or ()):
            effort = ""
    try:
        await asyncio.to_thread(agent_prefs.choose, ctx.settings.data_dir, key, agent, model, effort if agent else "")
    except ValueError as exc:
        raise HTTPException(400, "Unknown choice") from exc
    return RedirectResponse(f"/settings?start={key}#start-{key}", status_code=303)


def for_page(ctx: AppContext) -> dict[str, Any]:
    """What /settings draws. It runs no program: the script fills the lists of models afterwards."""
    prefs = ctx.agent_prefs
    return {"rows": [view(ctx, agent, prefs) for agent in agent_prefs.MANAGED], "prefs": prefs,
            "choices": agent_prefs.CHOICES, "label": readable_model_name}
