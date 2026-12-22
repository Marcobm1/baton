"""Quotas page and manual self-update trigger routes."""

from __future__ import annotations

import asyncio
import math
import time

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import evidence, own_settings, provider_status, quotas, usage_history, usage_page
from ..usage_prices import Rate
from .deps import CTX, AppContext

router = APIRouter()


@router.get("/api/providers/status")
async def provider_says(agent: str, ctx: AppContext = CTX):
    """HX-08: what the agent's provider says of itself on its public status page."""
    if agent not in provider_status.SOURCES:
        raise HTTPException(404, "No status page for this agent.")
    got = await ctx.provider_status.get(agent)
    name = f"{got['who']} ({got['part']})" if got["part"] and got["part"].casefold() != got["who"].casefold() else got["who"]
    return JSONResponse({**got, "text": ctx.t[f"pv_{got['state']}"].format(who=name), "link": ctx.t["pv_open"]},
                        headers={"Cache-Control": "no-store"})


@router.get("/quotas", response_class=HTMLResponse)
async def quotas_page(request: Request, ctx: AppContext = CTX):
    go_error = ctx.refresh_go()
    gemini_error = ctx.gemini_error()
    ctx.schedule_usage_refresh()
    now, ask = time.time(), usage_page.Ask.of(request.query_params)

    def spent() -> dict:        # HX-73: from Huo's own history, never from the logs
        folder = ctx.settings.data_dir
        data = usage_history.view(folder, usage_history.PERIODS[ask.period], agents=ask.agents, models=ask.models, now=now)
        return usage_page.build(data, ask, ctx.t, ctx.settings.lang, keep=own_settings.get(folder, "usage_keep"),
                                reading=not ctx.usage_error and not ctx.usage_at, now=now)

    windows, spending = await asyncio.gather(
        asyncio.to_thread(quotas.all_windows, ctx.settings.data_dir, ctx.settings.codex_home), asyncio.to_thread(spent))
    for window in windows:
        window["ahead"] = evidence.ahead(window)
    return ctx.page(
        request, "quotas.html", "quotas",
        go_error=go_error,
        gemini_error=gemini_error,
        providers=quotas.by_provider(windows),
        sched=ctx.scheduler,
        # The countdowns run in the browser against the server's clock (a phone's may be off).
        now=now,
        u=spending,
        usage_error=ctx.usage_error,
        sched_results={
            k: {"age": now - v[0], "ok": v[1], "msg": v[2]}
            for k, v in ctx.scheduler.results.items()
        },
    )


@router.post("/quotas/price")
async def usage_price(request: Request, ctx: AppContext = CTX):
    """HX-73: his own price of a model he has used, in dollars per million tokens, or none (`public`)."""
    form = await request.form()
    ctx.check_post(request, str(form.get("csrf", "")))
    folder, model = ctx.settings.data_dir, str(form.get("about", ""))

    def number(name: str) -> float | None:
        text = str(form.get(name, "")).strip().replace(",", ".")
        value = float(text) if text else None
        if value is not None and not (math.isfinite(value) and 0 <= value <= 10_000):
            raise ValueError(name)
        return value

    rate = None
    if not form.get("public"):
        try:
            paid = {name: number(name) for name in ("input", "output", "read", "written")}
        except ValueError:
            paid = {}
        if paid.get("input") is None or paid.get("output") is None:
            raise HTTPException(400, ctx.t["us_price_bad"])
        rate = Rate(**paid)
    if not await asyncio.to_thread(usage_history.known_model, folder, model) and rate:
        raise HTTPException(404, "Unknown model.")
    await asyncio.to_thread(usage_history.set_price, folder, model, rate)
    return RedirectResponse(usage_page.Ask.of(form).url(), status_code=303)


@router.post("/quotas/leave-out")
async def usage_leave_out(request: Request, ctx: AppContext = CTX):
    """HX-73: leave a model out of the totals, or count it again (`out` empty)."""
    form = await request.form()
    ctx.check_post(request, str(form.get("csrf", "")))
    folder, model, out = ctx.settings.data_dir, str(form.get("about", "")), bool(form.get("out"))
    if out and not await asyncio.to_thread(usage_history.known_model, folder, model):
        raise HTTPException(404, "Unknown model.")
    await asyncio.to_thread(usage_history.leave_out, folder, model, out)
    return RedirectResponse(usage_page.Ask.of(form).url(), status_code=303)


@router.post("/self-update")
async def update_now(request: Request, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    if ctx.updater.enabled:
        ctx.updater.request_manual()
        ctx.update_requested.set()
    return RedirectResponse("/settings#self-update", status_code=303)
