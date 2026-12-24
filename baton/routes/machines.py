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
from ..alerts import UNSNOOZABLE_KINDS, local_gpu_busy
from ..api_tokens import CHAT_SCOPES, READ
from ..machines import MAX_HEARTBEAT_BYTES
from ..notify_preferences import APPROVAL_MINUTES, DEFAULT_ZONE, NotificationPreferences
from ..worktree_cleanup import DEFAULT_DAYS, MAX_DAYS
from . import settings
from .deps import CTX, AppContext
from .outside import turned_off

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
        local_gpu_busy=local_gpu_busy(ctx.models, ctx.lang),
    )



def _flaky(ctx: AppContext) -> list[dict]:
    """The latest tests that failed on GitHub and passed on Baton's re-run (GN-173)."""
    log = getattr(ctx.runner, "flaky", None)
    return log.latest(10) if log is not None else []


async def _render_machines(request: Request, ctx: AppContext, *, cards: list[dict], created: dict | None = None, error: str = ""):
    """The alerts and the computers. The settings that were here are at /settings (HX-75)."""
    active, recent, snoozes, samples = await asyncio.gather(
        asyncio.to_thread(ctx.alerts.active_alerts),
        asyncio.to_thread(ctx.alerts.recent_alerts),
        asyncio.to_thread(ctx.alerts.active_snoozes),
        asyncio.to_thread(lambda: [ctx.machines.recent_samples(m["id"], hours=24.0, limit=5000) for m in cards]),
    )
    return ctx.page(
        request, "machines.html", "machines",
        machines=[{**m, "day": settings.chart_rows(own)} for m, own in zip(cards, samples, strict=True)],
        active_alerts=active, recent_alerts=recent,
        snoozes=snoozes, snooze_choices=alert_snooze.CHOICES,
        unsnoozable_kinds=sorted(UNSNOOZABLE_KINDS),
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
async def machines_page(request: Request, ctx: AppContext = CTX):
    cards = await asyncio.to_thread(ctx.machines.list_machines)
    await asyncio.to_thread(_evaluate, ctx, cards)
    return await _render_machines(request, ctx, cards=cards)


@router.post("/machines/worktrees/clean")
async def worktrees_clean(request: Request, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    count = await asyncio.to_thread(ctx.worktree_cleanup.clean_now)
    return RedirectResponse(f"/settings?cleaned={count}#worktrees", status_code=303)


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
    return RedirectResponse("/settings?cleanup=saved#worktrees", status_code=303)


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
    return RedirectResponse("/settings?awake=saved#keep-awake", status_code=303)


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
    return RedirectResponse("/settings?continue=saved#restart-continue", status_code=303)


@router.post("/machines/own")
async def own_setting(request: Request, key: str = Form(""), value: str = Form("off"), csrf: str = Form(""), ctx: AppContext = CTX):
    """HX-57: one of the owner's small choices (`own_settings`). A switch that is off sends nothing."""
    ctx.check_post(request, csrf)
    try:
        now = await asyncio.to_thread(own_settings.put, ctx.settings.data_dir, key, value)
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, "Unknown setting.") from exc
    if key == "outside" and not now:
        await turned_off(ctx)           # HX-78: and what other agents had at work stops
    if key == "telegram_write" and getattr(ctx.notifier, "approvals", None) is not None:
        ctx.notifier.approvals.look_again()         # HX-128
    if key == "updates_when" and now == "auto":
        ctx.update_requested.set()      # HX-95: the one that waited for him goes in now
    return RedirectResponse(f"/settings?own={key}#own-{key}", status_code=303)


@router.post("/machines/places")
async def places_settings(request: Request, ctx: AppContext = CTX):
    """AO-09: the table of places per agent or model. Saving may free places: dispatch."""
    form = await request.form()
    ctx.check_post(request, str(form.get("csrf", "")))
    try:
        pools = places.parse(form.getlist("agent"), form.getlist("model"), form.getlist("places"))
    except ValueError:
        return RedirectResponse("/settings?places=invalid#places", status_code=303)
    await asyncio.to_thread(places.save, ctx.store.dir, pools)
    await asyncio.to_thread(ctx.runner.dispatch)
    return RedirectResponse("/settings?places=saved#places", status_code=303)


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
    await asyncio.to_thread(ctx.devices.end_others, session.device if session else "")
    response = RedirectResponse("/settings?signedout=1#sessions", status_code=303)
    ctx.set_session_cookie(request, response, issued=session.issued if session else None, device=session.device if session else "")
    return response


@router.post("/machines/api-tokens/add", response_class=HTMLResponse)
async def api_token_add(request: Request, name: str = Form("", max_length=200), scope: str = Form(READ), csrf: str = Form(""), ctx: AppContext = CTX):
    """GN-205: create a read-only API token, or one for the conversations (HX-78); the page shows it once, Huo keeps only its hash."""
    ctx.check_post(request, csrf)
    if ctx.api_tokens is None:
        raise HTTPException(404, "API tokens are not available.")
    created, error = None, ""
    try:
        info, raw_token = await asyncio.to_thread(lambda: ctx.api_tokens.create(name, scope=scope))
        created = {**info, "token": raw_token}
    except KeyError as exc:
        raise HTTPException(400, "Unknown kind of token.") from exc
    except ValueError:
        error = ctx.t["apitok_name_required"]
    return await settings.render(
        request, ctx, section="access",
        api_token_created=created, api_token_error=error, status_code=400 if error else 200,
    )


@router.post("/machines/api-tokens/{token_id}/revoke")
async def api_token_revoke(request: Request, token_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    """GN-205: revoke an API token; it stops working at once."""
    ctx.check_post(request, csrf)
    if ctx.api_tokens is None:
        raise HTTPException(404, "API tokens are not available.")
    chats = any(one["id"] == token_id and one["scope"] in CHAT_SCOPES for one in await asyncio.to_thread(ctx.api_tokens.list))
    await asyncio.to_thread(ctx.api_tokens.revoke, token_id)
    return RedirectResponse(f"/settings?token={'gone#outside-connect' if chats else 'revoked#api-tokens'}", status_code=303)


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
    return await _render_machines(request, ctx, cards=cards, created=created, error=error)


@router.post("/machines/notify/test", response_class=HTMLResponse)
async def notify_test(
    request: Request,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    ok, msg = await asyncio.to_thread(ctx.notifier.send_test)
    return await settings.render(
        request, ctx, section="notices",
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
    return RedirectResponse("/settings?notify=saved#notify", status_code=303)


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
        return await settings.render(
            request, ctx, section="notices",
            notify_result={"ok": False, "msg": str(exc)}, plain_draft=queue, status_code=400,
        )
    await asyncio.to_thread(plain.set_enabled, enabled == "on")
    return RedirectResponse("/settings?notify=plain#notify", status_code=303)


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
        return await settings.render(
            request, ctx, section="notices", status_code=400,
            notify_result={"ok": False, "msg": ctx.t[str(exc)]}, preferences_draft=draft,
        )
    await asyncio.to_thread(ctx.notifier.set_preferences, preferences)
    # TL-14: the next approval in every chat waits this long.
    ctx.agent_chats.set_permission_timeout(preferences.approval_seconds)
    ctx.local_harness.set_permission_timeout(preferences.approval_seconds)
    return RedirectResponse("/settings?notify=preferences#notify", status_code=303)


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
        return await settings.render(
            request, ctx, section="notices", status_code=400,
            notify_result={"ok": False, "msg": ctx.t[str(exc)]},
        )
    await asyncio.to_thread(ctx.notifier.set_preferences, updated)
    return RedirectResponse("/settings?notify=preferences#notify", status_code=303)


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
    return await settings.render(
        request, ctx, section="updates",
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
