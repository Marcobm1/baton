"""HX-79: the address of a recurring template, for another program to call (`baton/hooks.py` has the rules).

`web.require_auth` lets only `POST /api/hooks/<id>` by, and here the caller shows the secret of that template or
signs the body with it. Without one, the answer is the same whether the template exists or not. The answer comes
at once: opening a conversation can take longer than a sender waits.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import flows, hooks
from ..recurring import FLOW, HOOK, NotYet, Refused, Said, Skip, Template
from .deps import CTX, AppContext

_log = logging.getLogger(__name__)
router = APIRouter()
SLOW = 10                       # seconds the body may take


def _no(status: int, why: str) -> HTTPException:
    return HTTPException(status, why, headers={"Retry-After": "60"} if status in (429, 503) else None)


async def _body(request: Request) -> bytes:
    """The body, up to a size: what the header says of it may not be true."""
    size = request.headers.get("content-length", "0")
    if not size.isdecimal() or int(size) > hooks.MAX_BODY:
        raise _no(413, "too_large")
    out = bytearray()

    async def read() -> None:
        async for piece in request.stream():
            out.extend(piece)
            if len(out) > hooks.MAX_BODY:
                raise _no(413, "too_large")
    try:
        await asyncio.wait_for(read(), SLOW)
    except TimeoutError as exc:
        raise _no(408, "too_slow") from exc
    return bytes(out)


async def _caller(request: Request, template: Template | None) -> bytes:
    """The body, once whoever calls has shown that it knows the secret."""
    kept = template.hook_hash if template and template.timing == HOOK else ""
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    signature = request.headers.get("x-hub-signature-256", "")
    known = scheme.lower() == "bearer" and hooks.shows(kept, given.strip())
    body = await _body(request) if known or kept and signature else b""        # nobody makes Huo read for nothing
    if not known and not hooks.signs(kept, body, signature):
        raise _no(401, "unauthorized")
    return body


@router.post(hooks.PATH + "{template_id}")
async def called(request: Request, template_id: str, ctx: AppContext = CTX):
    svc, who = ctx.recurring, request.client.host if request.client else ""
    if svc is None or not hooks.ADDRESS.fullmatch(request.url.path):
        raise _no(404, "not_found")
    template = await asyncio.to_thread(svc.get, template_id)
    who += f" {template_id}" if template else ""            # one that calls with an old secret does not shut the others out
    if svc.calls.wrong.is_limited(who) or template and svc.calls.asked.is_limited(template_id):
        raise _no(429, "too_many")
    if template:
        svc.calls.asked.record_failure(template_id)
    try:
        body = await _caller(request, template)
    except HTTPException as exc:
        if exc.status_code == 401:
            svc.calls.wrong.record_failure(who)
            if template and template.hook_hash:
                await asyncio.to_thread(svc.calls.add, template_id, hooks.REFUSED, "rt_call_secret")
        raise
    call = hooks.Call.of({k.lower(): v for k, v in request.headers.items()}, body)
    outcome, reason, status = await asyncio.to_thread(_take, ctx, template, call)
    if status >= 400:
        raise _no(status, reason)
    return JSONResponse({"status": outcome, **({"reason": reason} if reason else {})}, status_code=status)


def _take(ctx: AppContext, template: Template, call: hooks.Call, *, about: dict | None = None, his: bool = False) -> tuple[str, str, int]:
    """(what was done, why, the status of the answer) with one call of somebody who knows the secret. The answer
    says it in a word: his conversations and his limits are not the caller's business. `about` and `his` (HX-80): it is
    no call but an issue or a pull request that was opened, and whether he opened it."""
    svc, tid = ctx.recurring, template.id
    if svc.calls.known(tid, call.delivery):
        svc.calls.add(tid, hooks.AGAIN, "", call)
        return hooks.AGAIN, "", 200
    unmet = hooks.unmet(template.conditions, call)
    if unmet:
        svc.calls.add(tid, hooks.FILTERED, unmet, call)
        return hooks.FILTERED, "", 200
    if svc.calls.full(tid):
        svc.calls.add(tid, hooks.REFUSED, "rt_call_hour", call)
        return hooks.REFUSED, "too_many", 429
    given, shown = hooks.opened(template.details, call.data) if template.aide_id else hooks.fill(template.details, call)
    if template.kind != FLOW and not shown.strip() and template.details.strip():
        svc.calls.add(tid, hooks.REFUSED, "rt_call_empty", call)
        return hooks.REFUSED, "empty", 422
    # Written down before it starts: the same delivery that comes meanwhile is the same one.
    line = svc.calls.add(tid, hooks.ACCEPTED, "", call)
    said = Said(given, shown, line, about=about or {}, his=his) if template.kind != FLOW else Said(
        "", "", line, flows.values_of(template.details, call, his=his), f"call:{call.delivery or line}", about or {})
    try:
        svc.called(tid, said)
    except Refused as exc:
        svc.calls.change(line, hooks.REFUSED, str(exc))
        return (hooks.REFUSED, "busy", 503) if isinstance(exc, NotYet) else (hooks.REFUSED, "off" if isinstance(exc, Skip) else "refused", 409)
    return hooks.ACCEPTED, "", 202
