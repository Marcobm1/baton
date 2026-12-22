"""HX-77: the devices that are signed in, one more with a QR code, and the address they use."""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import qr
from ..devices import only_looks
from .auth import sign_in
from .chat import _json_body
from .deps import CTX, AppContext

router = APIRouter()
PRIVATE = {"Cache-Control": "no-store, private"}


def _head(ctx: AppContext, request: Request) -> None:
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))


def _mine(ctx: AppContext, request: Request) -> str:
    session = ctx.read_session(request) if ctx.auth_enabled else None
    return session.device if session else ""


async def _reach(ctx: AppContext, request: Request, *, fresh: bool = False, serve: bool = False) -> dict[str, Any]:
    """The address for the others, and how Tailscale is."""
    ctx.reach.port = ctx.reach.port or int((request.scope.get("server") or ("", 0))[1] or 0)
    state = await asyncio.to_thread(ctx.reach.serve if serve else lambda: ctx.reach.look(fresh))
    proto = "https" if ctx.is_https(request) else "http"
    base = await asyncio.to_thread(ctx.reach.base, f"{proto}://{request.headers.get('host', '')}")
    return {"url": base, "tailscale": state["state"], "port": ctx.reach.port, "own": bool(ctx.reach.public_url)}


@router.get("/api/devices")
async def devices(request: Request, ctx: AppContext = CTX):
    return JSONResponse({"devices": ctx.devices.list(_mine(ctx, request))}, headers=PRIVATE)


@router.get("/api/devices/reach")
async def reach(request: Request, ctx: AppContext = CTX):
    return JSONResponse(await _reach(ctx, request, fresh=request.query_params.get("again") == "1"), headers=PRIVATE)


@router.post("/api/devices/reach")
async def serve(request: Request, ctx: AppContext = CTX):
    """Give Huo its address in his Tailscale network. Only his own devices can open it."""
    _head(ctx, request)
    return JSONResponse(await _reach(ctx, request, serve=True), headers=PRIVATE)


@router.post("/api/devices/offer")
async def offer(request: Request, ctx: AppContext = CTX):
    """A QR code with the address and a code that works once, for five minutes. {"looks": true}: its device will only look."""
    _head(ctx, request)
    looks = bool(await request.body()) and (await _json_body(request)).get("looks") is True      # a page of before sends nothing
    base = (await _reach(ctx, request))["url"]
    if not base:
        raise HTTPException(409, ctx.t["dv_no_address"])
    until, url = 0.0, base + "/"
    if ctx.auth_enabled:
        code, until = ctx.devices.offer(looks)
        url = f"{base}/pair#{code}"
    try:
        image = qr.svg(url, ctx.t["dv_qr"])
    except ValueError as exc:
        raise HTTPException(409, ctx.t["dv_no_address"]) from exc
    return JSONResponse({"url": url, "shown": base.split("://", 1)[-1], "svg": image, "seconds": max(0, round(until - ctx.devices.clock())) if until else 0}, headers=PRIVATE)


@router.delete("/api/devices/offer")
async def withdraw(request: Request, ctx: AppContext = CTX):
    _head(ctx, request)
    ctx.devices.withdraw()
    return JSONResponse({"ok": True}, headers=PRIVATE)


@router.post("/api/devices/{ident}/name")
async def rename(ident: str, request: Request, ctx: AppContext = CTX):
    _head(ctx, request)
    body = await _json_body(request)
    if not await asyncio.to_thread(ctx.devices.rename, ident, str(body.get("name") or "")):
        raise HTTPException(404, ctx.t["dv_gone"])
    return JSONResponse({"devices": ctx.devices.list(_mine(ctx, request))}, headers=PRIVATE)


@router.delete("/api/devices/{ident}")
async def end(ident: str, request: Request, ctx: AppContext = CTX):
    """Sign another one out. This one has its own button."""
    _head(ctx, request)
    mine = _mine(ctx, request)
    if ident == mine or not await asyncio.to_thread(ctx.devices.end, ident):
        raise HTTPException(404, ctx.t["dv_gone"])
    return JSONResponse({"devices": ctx.devices.list(mine)}, headers=PRIVATE)


# ------------------------------------------------------------- on the new device

def _page(request: Request, ctx: AppContext, *, error: str = "", status_code: int = 200) -> HTMLResponse:
    return ctx.templates.TemplateResponse(
        request, "pair.html", {"login_csrf": ctx.login_csrf, "error": error}, status_code=status_code,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "same-origin"})


@router.get("/pair", response_class=HTMLResponse)
async def pair_page(request: Request, ctx: AppContext = CTX):
    """What the QR code opens. The code is in the fragment, which never gets here; he presses, and it does."""
    if not ctx.auth_enabled:
        return RedirectResponse("/", status_code=303)
    return _page(request, ctx)


@router.post("/pair", response_class=HTMLResponse)
async def pair(request: Request, code: str = Form("", max_length=200), csrf: str = Form(""), ctx: AppContext = CTX):
    if not ctx.auth_enabled:
        return RedirectResponse("/", status_code=303)
    if not secrets.compare_digest((csrf or "").encode(), ctx.login_csrf.encode()):
        raise HTTPException(403, "Invalid form token; reload the page.")
    ctx.check_origin(request)
    client = request.client.host if request.client else "unknown"
    if ctx.login_limiter.is_limited(client):
        return _page(request, ctx, error=ctx.t["auth_too_many"], status_code=429)
    if not (kind := ctx.devices.take(code)):
        ctx.login_limiter.record_failure(client)
        return _page(request, ctx, error=ctx.t["dv_code_over"], status_code=401)
    was = ctx.read_session(request)
    response = RedirectResponse("/", status_code=303)
    if was is None or only_looks(was.device) != (kind == "look"):       # one that was in already as this code says stays as it was
        if was is not None:
            await asyncio.to_thread(ctx.devices.end, was.device)
        await asyncio.to_thread(sign_in, ctx, request, response, looks=kind == "look")
    return response
