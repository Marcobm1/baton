"""HX-24: a page of this computer seen from the chat (`baton/web_view.py`), only for his session."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .. import web_view
from ..auth import COOKIE_NAME, verify_session_token
from ..sse import PING, PING_SECONDS
from ..web_view import WebError
from .deps import CTX, AppContext
from .workbench import FOLDER, folder_of, private

router = APIRouter()
MAX_EVENTS = 200


async def _body(request: Request, ctx: AppContext) -> dict[str, Any]:
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["wb_err_web_input"])
    return body


async def _do(ctx: AppContext, fn: Callable[..., Any], *args: Any) -> Any:
    try:
        return await asyncio.to_thread(fn, *args)
    except WebError as exc:
        raise HTTPException(exc.status, ctx.t["wb_err_" + exc.key]) from exc


@router.get("/api/web/servers")
async def web_servers(folder: str = FOLDER, ctx: AppContext = CTX):
    """The development servers of this computer, his folder's first."""
    path = await folder_of(ctx, folder)
    return private({"servers": await asyncio.to_thread(web_view.servers, path)})


@router.post("/api/web")
async def web_open(request: Request, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    page = await _do(ctx, ctx.web_views.open, body.get("url"), body.get("width", 390), body.get("height", 800),
                     body.get("scale", 1), body.get("mobile", False))
    return JSONResponse({"id": page.id}, status_code=201, headers={"Cache-Control": "no-store"})


@router.get("/api/web/{page_id}/events")
async def web_events(request: Request, page_id: str, ctx: AppContext = CTX):
    """Its address, its state and its picture (a JPEG, base64) each time one changes."""
    page = await _do(ctx, ctx.web_views.get, page_id)

    async def stream():
        turn = 0
        with page.bell.listen() as ear:
            while not await request.is_disconnected():
                if ctx.auth_enabled and not verify_session_token(
                        request.cookies.get(COOKIE_NAME), ctx.access_key, generation=ctx.session_generation):
                    return
                ear.clear()
                now, data = page.next(turn, 0)
                if now == turn and not data["closed"]:
                    if not await ear.wait(PING_SECONDS):
                        yield PING
                    continue
                turn = now
                yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
                if data["closed"]:
                    return
                await asyncio.sleep(.05)         # at most twenty pictures a second

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/api/web/{page_id}/do")
async def web_do(request: Request, page_id: str, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    events = body.get("events")
    if not isinstance(events, list) or len(events) > MAX_EVENTS:
        raise HTTPException(400, ctx.t["wb_err_web_input"])
    page = await _do(ctx, ctx.web_views.get, page_id)

    def run() -> dict[str, Any]:
        out: dict[str, Any] = {}
        for event in events:
            out.update(page.act(event))
        return out

    return JSONResponse(await _do(ctx, run))


@router.post("/api/web/{page_id}/go")
async def web_go(request: Request, page_id: str, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    page = await _do(ctx, ctx.web_views.get, page_id)
    await _do(ctx, lambda: page.go(web_view.address(body.get("url"))))
    return JSONResponse({"ok": True})


@router.post("/api/web/{page_id}/size")
async def web_size(request: Request, page_id: str, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    page = await _do(ctx, ctx.web_views.get, page_id)
    await _do(ctx, page.resize, *(body.get(k) for k in ("width", "height", "scale", "mobile")))
    return JSONResponse({"ok": True})


@router.post("/api/web/{page_id}/close")
async def web_close(request: Request, page_id: str, ctx: AppContext = CTX):
    await _body(request, ctx)
    await asyncio.to_thread(ctx.web_views.close, page_id)
    return JSONResponse({"ok": True})
