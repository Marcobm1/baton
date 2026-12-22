"""HX-59: which devices get Huo's own notices (`web_push.py`), asked for from the device itself."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .chat import _json_body
from .deps import CTX, AppContext

router = APIRouter()
PRIVATE = {"Cache-Control": "no-store, private"}


def _push(ctx: AppContext) -> Any:
    push = ctx.notifier.push
    if push is None or not push.available:
        raise HTTPException(503, ctx.t["own_push_missing"])
    return push


@router.get("/api/push")
async def push_state(ctx: AppContext = CTX):
    push = ctx.notifier.push
    if push is None or not push.available:
        return JSONResponse({"available": False, "key": "", "devices": []}, headers=PRIVATE)
    return JSONResponse({"available": True, "key": await asyncio.to_thread(push.public_key),
                         "devices": await asyncio.to_thread(push.devices)}, headers=PRIVATE)


@router.post("/api/push")
async def push_add(request: Request, ctx: AppContext = CTX):
    """This browser wants them, or says again that it is still here."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    push, body = _push(ctx), await _json_body(request)
    every, session = body.get("every"), ctx.read_session(request)
    try:
        device = await asyncio.to_thread(
            push.add, body.get("subscription"), agent=request.headers.get("user-agent", ""),
            every=every if isinstance(every, bool) else None, issued=session.issued if session else 0,
            session=session.device if session else "")
    except ValueError:
        raise HTTPException(400, ctx.t["own_push_refused"]) from None
    return JSONResponse({"device": device}, headers=PRIVATE)


@router.post("/api/push/{ident}/test")
async def push_test(ident: str, request: Request, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    ok, said = await asyncio.to_thread(
        lambda: _push(ctx).send(ctx.t["own_push_test_title"], ctx.t["own_push_test_body"], link="/settings#own-notices", tag="test", again=True, shown=True, urgent=True, only=ident))
    if not ok:
        raise HTTPException(502, said)
    return JSONResponse({"ok": True}, headers=PRIVATE)


@router.delete("/api/push/{ident}")
async def push_remove(ident: str, request: Request, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    return JSONResponse({"ok": await asyncio.to_thread(_push(ctx).remove, ident)}, headers=PRIVATE)
