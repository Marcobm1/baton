"""HX-95: Huo's own update for the round button of the page, and the feed of the two apps (docs/apps.md)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .chat import _json_body
from .deps import CTX, AppContext
from .tasks import needs_items

router = APIRouter()
PRIVATE = {"Cache-Control": "no-store, private"}
LONGEST = 50                  # seconds one question waits: less than what a proxy lets a quiet one live
LOOK_EVERY = 5.0              # what waits for him and the update are looked at this often
COUNT_EVERY = 3               # and what waits, which reads the disk, one time of these


@router.get("/api/update")
async def update_state(ctx: AppContext = CTX):
    return JSONResponse(await asyncio.to_thread(ctx.update_view.state) | {"repo": ctx.updater.repo}, headers=PRIVATE)


@router.post("/api/update")
async def update_now(request: Request, ctx: AppContext = CTX):
    """"Update now", and "Try again" for one that failed."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if (await _json_body(request)).get("do") != "now":
        raise HTTPException(400, "Unknown action.")
    if not ctx.updater.enabled:
        raise HTTPException(409, ctx.t["update_off"])
    ctx.updater.request_manual()
    ctx.update_requested.set()
    return JSONResponse({"ok": True}, headers=PRIVATE)


def _mark(said: dict[str, Any]) -> str:
    """A short name for what waits and how the update stands. The seconds that pass are not a change."""
    now = {k: v for k, v in said["update"].items() if k not in ("ago", "about")}
    return hashlib.sha256(json.dumps([said["waiting"], now], sort_keys=True).encode()).hexdigest()[:12]


@router.get("/api/app/feed")
async def app_feed(request: Request, after: str = "", state: str = "", wait: int = 0, ctx: AppContext = CTX):
    """What an app has to tell him: it answers as soon as there is something, or when `wait` ends."""
    apps, loop = ctx.notifier.apps, asyncio.get_running_loop()
    await asyncio.to_thread(apps.asked)
    until, turn, waiting = loop.time() + max(0, min(LONGEST, wait)), 0, 0
    with apps.bell.listen() as ear:
        while True:
            ear.clear()
            last, notices = await asyncio.to_thread(apps.since, after)
            if turn % COUNT_EVERY == 0:
                waiting = len(await needs_items(ctx))
            said = {"waiting": waiting, "update": await asyncio.to_thread(ctx.update_view.state)}
            mark, left = _mark(said), until - loop.time()
            if notices or not after or mark != state or left <= 0 or await request.is_disconnected():
                return JSONResponse({"last": last, "state": mark, "notices": notices, **said,
                                     "build": ctx.templates.env.globals["build_id"]}, headers=PRIVATE)
            await ear.wait(min(left, LOOK_EVERY))
            turn += 1
