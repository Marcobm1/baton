"""Machines monitoring & alerts routes (/machines, /api/machines, /api/alerts, /api/machines/heartbeat),
plus the read-only API tokens on /machines (GN-205)."""

from __future__ import annotations

import asyncio
import json
import os
import time
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import alert_snooze, oversight, own_settings, places, restart_continue
from ..agents import AGENTS
from ..alerts import UNSNOOZABLE_KINDS, local_gpu_busy
from ..machines import MAX_HEARTBEAT_BYTES
from ..notify_preferences import APPROVAL_MINUTES, DEFAULT_ZONE, NotificationPreferences
from ..worktree_cleanup import DEFAULT_DAYS, MAX_DAYS
from . import agent_tools
from .deps import CTX, AppContext

router = APIRouter()


def _bearer_token(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer":
        return ""
    return token.strip()


# GN-169: the New task form's limits for a prefilled title and description.
TITLE_LIMIT, DETAILS_LIMIT = 200, 5000


def _mask_home(text: str, home: str) -> str:
    """Hide the owner's home folder (it carries the Windows user name) from a summary."""
    if not home or len(home) < 4:
        return text
    for variant in {home, home.replace("\\", "/"), home.replace("/", "\\")}:
        text = text.replace(variant, "~")
    return text


def investigate_href(report: dict, t, repo: str, home: str | None = None) -> str:
    """GN-169: a link to New task, prefilled with a read-only brief and the caught errors.

    Only the places, exception types and the one-line summaries GN-141 already cleaned
    (secrets masked) go in, with the home folder masked too and within the form limits.
    It is a plain link: nothing starts until the owner reads the draft and sends it.
    """
    recent = report.get("recent") or []
    if not recent:
        return ""
    home = os.path.expanduser("~") if home is None else home
    head = " ".join(t[k] for k in ("bg_errors_task_rules", "bg_errors_task_ask", "bg_errors_task_report")) + "\n\n" + t["bg_errors_task_list"].format(count=report.get("count", len(recent)))
    lines = []
    for error in recent:
        kind, sep, message = str(error.get("message", "")).partition(": ")
        if not sep:
            kind, message = "", kind
        stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(error.get("at") or 0))
        line = f"- {stamp} · {error.get('where', '?')}" + (f" · {kind}" if kind else "")
        line += f": {_mask_home(message, home)}" if message else ""
        if len(head) + sum(len(x) + 1 for x in lines) + len(line) + 1 > DETAILS_LIMIT:
            break
        lines.append(line)
    details = (head + "\n" + "\n".join(lines))[:DETAILS_LIMIT]
    query = {"title": t["bg_errors_task_title"][:TITLE_LIMIT], "details": details}
    if repo:
        query = {"repo": repo, **query}
    return "/tasks/new?" + urlencode(query)


def _baton_repo(ctx: AppContext) -> str:
    """Baton's own repository: the self-updater's origin, else a listed `*/baton`."""
    repo = getattr(ctx.updater, "repo", "") or ""
    if repo:
        return repo
    return next((r for r in ctx.settings.repos if r.lower().rsplit("/", 1)[-1] == "baton"), "")


def _evaluate(ctx: AppContext, cards: list[dict]) -> None:
    ctx.alerts.evaluate(
        cards,
        local_gpu_busy=local_gpu_busy(ctx.models, ctx.settings.lang),
    )



def _flaky(ctx: AppContext) -> list[dict]:
    """The latest tests that failed on GitHub and passed on Baton's re-run (GN-173)."""
    log = getattr(ctx.runner, "flaky", None)
    return log.latest(10) if log is not None else []


async def _render_machines(
    request: Request,
    ctx: AppContext,
    *,
    cards: list[dict],
    active: list[dict],
    recent: list[dict],
    created: dict | None = None,
    error: str = "",
    notify_result: dict | None = None,
    restart_result: dict | None = None,
    plain_draft: str | None = None,
    preferences_draft: dict | None = None,
    cleanup_notice: str = "",
    api_token_created: dict | None = None,
    api_token_error: str = "",
    status_code: int = 200,
):
    cleanup = ctx.worktree_cleanup
    (enabled, days), flaky, snoozes, guard, tokens = await asyncio.gather(
        asyncio.to_thread(cleanup.preferences),
        asyncio.to_thread(_flaky, ctx),
        asyncio.to_thread(ctx.alerts.active_snoozes),
        asyncio.to_thread(ctx.guard_watch.summary) if ctx.guard_watch else asyncio.sleep(0, result=None),
        asyncio.to_thread(ctx.api_tokens.list) if ctx.api_tokens else asyncio.sleep(0, result=[]),
    )
    count, size = await asyncio.to_thread(cleanup.preview, days)
    errors = ctx.background_steps.error_report()
    return ctx.page(
        request, "machines.html", "machines", status_code=status_code,
        plain_draft=plain_draft, preferences_draft=preferences_draft,
        own=await asyncio.to_thread(own_settings.everything, ctx.settings.data_dir), own_kinds=own_settings.SETTINGS,
        agents_view=await asyncio.to_thread(agent_tools.for_page, ctx),
        machines=cards, active_alerts=active, recent_alerts=recent,
        notifier=ctx.notifier, notify_result=notify_result,
        restart_result=restart_result, env_file=ctx.settings.env_file,
        updater=ctx.updater,
        flaky=flaky,
        cleanup_enabled=enabled, cleanup_days=days, cleanup_max_days=MAX_DAYS,
        cleanup_count=count, cleanup_size=size, cleanup_notice=cleanup_notice,
        background_errors=errors,
        snoozes=snoozes,
        snooze_choices=alert_snooze.CHOICES,
        unsnoozable_kinds=sorted(UNSNOOZABLE_KINDS),
        guard=guard,
        investigate_href=investigate_href(errors, ctx.t, _baton_repo(ctx)),
        keep_awake=ctx.keep_awake.state() if ctx.keep_awake else None,
        keep_awake_notice=ctx.t["ka_saved"] if request.query_params.get("awake") == "saved" else "",
        restart_continue=await asyncio.to_thread(restart_continue.enabled, ctx.store.dir),
        restart_continue_notice=ctx.t["rc_saved"] if request.query_params.get("continue") == "saved" else "",
        places=await asyncio.to_thread(places.load, ctx.store.dir), place_agents=AGENTS,
        places_max=places.MAX_PLACES,
        places_notice={"saved": ctx.t["pl_saved"], "invalid": ctx.t["pl_invalid"]}.get(
            request.query_params.get("places", ""), ""),
        auth_enabled=ctx.auth_enabled,
        signed_out_notice=ctx.t["so_done"] if request.query_params.get("signedout") == "1" else "",
        api_tokens=tokens,
        api_token_created=api_token_created, api_token_error=api_token_error,
        api_token_revoked=request.query_params.get("token") == "revoked",
        created=created, error=error,
    )


@router.get("/machines/inspection", response_class=HTMLResponse)
def inspection(request: Request, ctx: AppContext = CTX):
    cards = ctx.machines.list_machines()
    return ctx.page(
        request, "inspection.html", "machines", snapshot=oversight.snapshot(ctx.store, time.time()),
        total=len(cards), online=sum(m.get("status") == "online" for m in cards),
        alerts=ctx.alerts.active_count(), errors=ctx.background_steps.error_report()["count"],
    )


@router.get("/machines", response_class=HTMLResponse)
async def machines_page(request: Request, ctx: AppContext = CTX, cleaned: int | None = None):
    cards = await asyncio.to_thread(ctx.machines.list_machines)
    await asyncio.to_thread(_evaluate, ctx, cards)
    active, recent = await asyncio.gather(
        asyncio.to_thread(ctx.alerts.active_alerts),
        asyncio.to_thread(ctx.alerts.recent_alerts),
    )
    saved = {"saved": "ntf_style_saved", "plain": "ntf_plain_saved", "preferences": "ntf_preferences_saved"}.get(
        request.query_params.get("notify", ""),
    )
    notify_result = {"ok": True, "msg": ctx.t[saved]} if saved else None
    cleanup_notice = ""
    if cleaned is not None and cleaned >= 0:
        key = "wt_removed_one" if cleaned == 1 else "wt_removed_many"
        cleanup_notice = ctx.t[key].format(count=cleaned)
    elif request.query_params.get("cleanup") == "saved":
        cleanup_notice = ctx.t["wt_saved"]
    return await _render_machines(
        request, ctx, cards=cards, active=active, recent=recent,
        notify_result=notify_result, cleanup_notice=cleanup_notice,
    )


@router.post("/machines/worktrees/clean")
async def worktrees_clean(request: Request, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    count = await asyncio.to_thread(ctx.worktree_cleanup.clean_now)
    return RedirectResponse(f"/machines?cleaned={count}#worktrees", status_code=303)


@router.post("/machines/worktrees/settings")
async def worktrees_settings(
    request: Request,
    enabled: bool = Form(False),
    days: str = Form(str(DEFAULT_DAYS)),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    try:
        await asyncio.to_thread(ctx.worktree_cleanup.set_preferences, enabled, int(days))
    except ValueError as exc:
        raise HTTPException(400, ctx.t["wt_invalid_days"].format(max_days=MAX_DAYS)) from exc
    return RedirectResponse("/machines?cleanup=saved#worktrees", status_code=303)


@router.post("/machines/keep-awake")
async def keep_awake_settings(
    request: Request,
    enabled: bool = Form(False),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    """GN-153: the switch that keeps the PC awake while tasks run."""
    ctx.check_post(request, csrf)
    if ctx.keep_awake is None:
        raise HTTPException(404, "Keep-awake is not available")
    await asyncio.to_thread(ctx.keep_awake.set_enabled, enabled)
    return RedirectResponse("/machines?awake=saved#keep-awake", status_code=303)


@router.post("/machines/restart-continue")
async def restart_continue_settings(
    request: Request,
    enabled: bool = Form(False),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    """TL-13: the switch that continues interrupted tasks after a restart (on by default)."""
    ctx.check_post(request, csrf)
    await asyncio.to_thread(restart_continue.set_enabled, ctx.store.dir, enabled)
    return RedirectResponse("/machines?continue=saved#restart-continue", status_code=303)


@router.post("/machines/own")
async def own_setting(request: Request, key: str = Form(""), value: str = Form("off"), csrf: str = Form(""), ctx: AppContext = CTX):
    """HX-57: one of the owner's small choices (`own_settings`). A switch that is off sends nothing."""
    ctx.check_post(request, csrf)
    try:
        await asyncio.to_thread(own_settings.put, ctx.settings.data_dir, key, value)
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, "Unknown setting.") from exc
    return RedirectResponse(f"/machines?own={key}#own-{key}", status_code=303)


@router.post("/machines/places")
async def places_settings(request: Request, ctx: AppContext = CTX):
    """AO-09: the table of places per agent or model. Saving may free places: dispatch."""
    form = await request.form()
    ctx.check_post(request, str(form.get("csrf", "")))
    try:
        pools = places.parse(form.getlist("agent"), form.getlist("model"), form.getlist("places"))
    except ValueError:
        return RedirectResponse("/machines?places=invalid#places", status_code=303)
    await asyncio.to_thread(places.save, ctx.store.dir, pools)
    await asyncio.to_thread(ctx.runner.dispatch)
    return RedirectResponse("/machines?places=saved#places", status_code=303)


@router.post("/machines/sign-out-all")
async def sign_out_all(request: Request, csrf: str = Form(""), ctx: AppContext = CTX):
    """GN-154: end every signed-in session but this one, without a new access key.

    Bumps the session generation signed into every cookie, then gives this
    browser a fresh cookie so whoever pressed the button stays in. The fresh
    cookie keeps this session's first sign-in (TL-06), so the button cannot
    stretch a session past 180 days without the key."""
    ctx.check_post(request, csrf)
    if not ctx.auth_enabled or ctx.sessions is None:
        raise HTTPException(404, "Sign-in is off: there are no sessions to end.")
    session = ctx.read_session(request)
    await asyncio.to_thread(ctx.sessions.bump)
    response = RedirectResponse("/machines?signedout=1#sessions", status_code=303)
    ctx.set_session_cookie(request, response, issued=session.issued if session else None)
    return response


@router.post("/machines/api-tokens/add", response_class=HTMLResponse)
async def api_token_add(request: Request, name: str = Form(""), csrf: str = Form(""), ctx: AppContext = CTX):
    """GN-205: create a read-only API token; the page shows it once, Huo keeps only its hash."""
    ctx.check_post(request, csrf)
    if ctx.api_tokens is None:
        raise HTTPException(404, "API tokens are not available.")
    created, error = None, ""
    try:
        info, raw_token = await asyncio.to_thread(ctx.api_tokens.create, name)
        created = {**info, "token": raw_token}
    except ValueError:
        error = ctx.t["apitok_name_required"]
    cards = await asyncio.to_thread(ctx.machines.list_machines)
    active = await asyncio.to_thread(ctx.alerts.active_alerts)
    recent = await asyncio.to_thread(ctx.alerts.recent_alerts)
    return await _render_machines(
        request, ctx, cards=cards, active=active, recent=recent,
        api_token_created=created, api_token_error=error, status_code=400 if error else 200,
    )


@router.post("/machines/api-tokens/{token_id}/revoke")
async def api_token_revoke(request: Request, token_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    """GN-205: revoke a read-only API token; it stops working at once."""
    ctx.check_post(request, csrf)
    if ctx.api_tokens is None:
        raise HTTPException(404, "API tokens are not available.")
    await asyncio.to_thread(ctx.api_tokens.revoke, token_id)
    return RedirectResponse("/machines?token=revoked#api-tokens", status_code=303)


@router.post("/machines/add", response_class=HTMLResponse)
async def machines_add(
    request: Request,
    name: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    try:
        machine, raw_token = await asyncio.to_thread(ctx.machines.create_machine, name)
        created = {"id": machine["id"], "name": machine["name"], "token": raw_token}
        error = ""
    except ValueError as exc:
        created = None
        error = str(exc)
    cards = await asyncio.to_thread(ctx.machines.list_machines)
    active = await asyncio.to_thread(ctx.alerts.active_alerts)
    recent = await asyncio.to_thread(ctx.alerts.recent_alerts)
    return await _render_machines(request, ctx, cards=cards, active=active, recent=recent, created=created, error=error)


@router.post("/machines/notify/test", response_class=HTMLResponse)
async def notify_test(
    request: Request,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    ok, msg = await asyncio.to_thread(ctx.notifier.send_test)
    cards = await asyncio.to_thread(ctx.machines.list_machines)
    active = await asyncio.to_thread(ctx.alerts.active_alerts)
    recent = await asyncio.to_thread(ctx.alerts.recent_alerts)
    return await _render_machines(
        request, ctx, cards=cards, active=active, recent=recent,
        notify_result={"ok": ok, "msg": msg},
    )


@router.post("/machines/notify/style", response_class=HTMLResponse)
async def notify_style(
    request: Request,
    style: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    """Short or Detailed Telegram task reports (GN-71)."""
    ctx.check_post(request, csrf)
    try:
        await asyncio.to_thread(ctx.notifier.set_style, style)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return RedirectResponse("/machines?notify=saved#notify", status_code=303)


@router.post("/machines/notify/plain", response_class=HTMLResponse)
async def notify_plain(
    request: Request,
    enabled: str = Form(""),
    queue: str = Form(""),
    reset: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    """Plain reports on/off and the rewrite models' fallback queue (GN-99)."""
    ctx.check_post(request, csrf)
    plain = ctx.notifier.plain
    if plain is None:
        raise HTTPException(404, "Plain reports are not available.")
    try:
        await asyncio.to_thread(plain.set_queue, plain.default_text if reset else queue)
    except ValueError as exc:
        cards = await asyncio.to_thread(ctx.machines.list_machines)
        active = await asyncio.to_thread(ctx.alerts.active_alerts)
        recent = await asyncio.to_thread(ctx.alerts.recent_alerts)
        return await _render_machines(
            request, ctx, cards=cards, active=active, recent=recent,
            notify_result={"ok": False, "msg": str(exc)}, plain_draft=queue, status_code=400,
        )
    await asyncio.to_thread(plain.set_enabled, enabled == "on")
    return RedirectResponse("/machines?notify=plain#notify", status_code=303)


@router.post("/machines/notify/preferences", response_class=HTMLResponse)
async def notify_preferences(
    request: Request,
    task_mode: str = Form(""),
    quiet_enabled: bool = Form(False),
    quiet_start: str = Form("23:00"),
    quiet_end: str = Form("07:30"),
    quiet_zone: str = Form(DEFAULT_ZONE),
    quiet_failures: bool = Form(False),
    muted_repos: str = Form(""),
    chats: bool = Form(False),
    subagent_threshold: str = Form("3"),
    approval_minutes: str = Form(str(APPROVAL_MINUTES[0])),
    learn: bool = Form(False),
    learn_at: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    saved = ctx.notifier.preferences
    if not learn_at:                                      # LE-19: the form has it only where Learn is set up
        learn, learn_at = saved.learn, saved.learn_at
    try:
        threshold = int(subagent_threshold.strip())
    except ValueError:
        threshold = 0                                     # refused below with its own message
    try:
        approval = int(approval_minutes.strip())
    except ValueError:
        approval = 0                                      # refused below with its own message
    draft = dict(task_mode=task_mode, quiet_enabled=quiet_enabled, quiet_start=quiet_start,
                 quiet_end=quiet_end, quiet_zone=quiet_zone.strip() or DEFAULT_ZONE,
                 quiet_failures=quiet_failures, muted_repos=muted_repos.strip(), chats=chats,
                 muted_until=saved.muted_until,           # timed mutes have their own form
                 subagent_threshold=threshold, approval_minutes=approval, learn=learn, learn_at=learn_at)
    try:
        preferences = NotificationPreferences(**draft)
    except ValueError as exc:
        cards = await asyncio.to_thread(ctx.machines.list_machines)
        active = await asyncio.to_thread(ctx.alerts.active_alerts)
        recent = await asyncio.to_thread(ctx.alerts.recent_alerts)
        return await _render_machines(
            request, ctx, cards=cards, active=active, recent=recent, status_code=400,
            notify_result={"ok": False, "msg": ctx.t[str(exc)]}, preferences_draft=draft,
        )
    await asyncio.to_thread(ctx.notifier.set_preferences, preferences)
    # TL-14: the next approval in every chat waits this long.
    ctx.agent_chats.set_permission_timeout(preferences.approval_seconds)
    ctx.local_harness.set_permission_timeout(preferences.approval_seconds)
    return RedirectResponse("/machines?notify=preferences#notify", status_code=303)


@router.post("/machines/notify/mute", response_class=HTMLResponse)
async def notify_mute(
    request: Request,
    repo: str = Form(""),
    duration: str = Form("2h"),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    """GN-158: "Mute this repo for 2 h / until tomorrow" next to the permanent mute ("off" lifts it)."""
    ctx.check_post(request, csrf)
    prefs = ctx.notifier.preferences
    now = time.time()
    until = {"2h": now + 7200, "tomorrow": prefs.tomorrow(), "off": None}.get(duration, False)
    try:
        if until is False:
            raise ValueError("ntf_invalid_mode")
        updated = prefs.with_mute(repo.strip(), until, now)
    except ValueError as exc:
        cards = await asyncio.to_thread(ctx.machines.list_machines)
        active = await asyncio.to_thread(ctx.alerts.active_alerts)
        recent = await asyncio.to_thread(ctx.alerts.recent_alerts)
        return await _render_machines(
            request, ctx, cards=cards, active=active, recent=recent, status_code=400,
            notify_result={"ok": False, "msg": ctx.t[str(exc)]},
        )
    await asyncio.to_thread(ctx.notifier.set_preferences, updated)
    return RedirectResponse("/machines?notify=preferences#notify", status_code=303)


@router.post("/machines/restart", response_class=HTMLResponse)
async def machines_restart(
    request: Request,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    ok, code = await asyncio.to_thread(ctx.updater.restart_now)
    msg = {
        "restart": ctx.t["update_restart"],
        "busy": ctx.t["restart_busy"],
        "unavailable": ctx.t["restart_unavailable"],
    }.get(code, code)
    cards = await asyncio.to_thread(ctx.machines.list_machines)
    active = await asyncio.to_thread(ctx.alerts.active_alerts)
    recent = await asyncio.to_thread(ctx.alerts.recent_alerts)
    return await _render_machines(
        request, ctx, cards=cards, active=active, recent=recent,
        restart_result={"ok": ok, "msg": msg},
    )


@router.post("/machines/{machine_id}/delete")
async def machines_delete(
    request: Request,
    machine_id: str,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    await asyncio.to_thread(ctx.machines.delete_machine, machine_id)
    return RedirectResponse("/machines", status_code=303)


@router.post("/machines/alerts/{alert_id}/ack")
async def alert_ack(
    request: Request,
    alert_id: int,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    await asyncio.to_thread(ctx.alerts.acknowledge, alert_id)
    return RedirectResponse("/machines", status_code=303)


@router.post("/machines/alerts/{alert_id}/snooze")
async def alert_snooze_route(
    request: Request,
    alert_id: int,
    duration: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    """GN-189: hold back this alert kind's messages for this machine (1 h, 4 h or until 08:00)."""
    ctx.check_post(request, csrf)
    alert = next((a for a in await asyncio.to_thread(ctx.alerts.active_alerts) if a["id"] == alert_id), None)
    if alert is None:
        raise HTTPException(404, "No such open alert.")
    try:
        await asyncio.to_thread(
            alert_snooze.apply, ctx.alerts, ctx.notifier.preferences, machine_id=alert["machine_id"],
            kind=alert["kind"], choice=duration, machine_name=alert["machine_name"],
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return RedirectResponse("/machines#snoozes", status_code=303)


@router.post("/machines/snoozes/unmute")
async def alert_unmute(
    request: Request,
    machine_id: str = Form(""),
    kind: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    """GN-189: end a snooze now; the next new alert of that kind is sent again."""
    ctx.check_post(request, csrf)
    await asyncio.to_thread(ctx.alerts.unsnooze, machine_id, kind)
    return RedirectResponse("/machines", status_code=303)


@router.post("/machines/alerts/ack-all")
async def alerts_ack_all(
    request: Request,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    await asyncio.to_thread(ctx.alerts.acknowledge_all)
    return RedirectResponse("/machines", status_code=303)


@router.get("/api/machines")
async def machines_api(ctx: AppContext = CTX):
    cards = await asyncio.to_thread(ctx.machines.list_machines)
    await asyncio.to_thread(_evaluate, ctx, cards)
    active, unacked = await asyncio.gather(
        asyncio.to_thread(ctx.alerts.active_alerts),
        asyncio.to_thread(ctx.alerts.active_count),
    )
    return JSONResponse({"machines": cards, "alerts": active, "unacked": unacked})


@router.get("/api/alerts")
async def alerts_api(ctx: AppContext = CTX):
    active, recent, unacked = await asyncio.gather(
        asyncio.to_thread(ctx.alerts.active_alerts),
        asyncio.to_thread(ctx.alerts.recent_alerts),
        asyncio.to_thread(ctx.alerts.active_count),
    )
    return JSONResponse({"active": active, "recent": recent, "unacked": unacked})


@router.post("/api/machines/heartbeat")
async def machines_heartbeat(request: Request, ctx: AppContext = CTX):
    """Receive one read-only metrics heartbeat authenticated by per-machine Bearer token."""
    token = _bearer_token(request)
    if not token:
        raise HTTPException(401, "Missing machine Bearer token.")
    machine = await asyncio.to_thread(ctx.machines.verify_token, token)
    if machine is None:
        raise HTTPException(401, "Invalid machine token.")
    raw = await request.body()
    if len(raw) > MAX_HEARTBEAT_BYTES:
        raise HTTPException(413, "Heartbeat payload too large.")
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(400, "Invalid JSON payload.") from exc
    try:
        await asyncio.to_thread(ctx.machines.record_heartbeat, machine["id"], body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(401, "Machine no longer registered.") from exc
    cards = await asyncio.to_thread(ctx.machines.list_machines, refresh_local=False)
    await asyncio.to_thread(_evaluate, ctx, cards)
    return JSONResponse({"ok": True, "machine_id": machine["id"]})
