"""HF-40. Exercise the installed entry points on a disposable origin only."""

from functools import lru_cache
import secrets

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse

from baton.devices import only_looks

THREADS = ("pilot-a", "pilot-b", "pilot-empty")


def landing(request: Request):
    """Only explicit, known destinations cross the boundary. Keep classic chat reachable."""
    if request.method != "GET":
        return None
    path = request.url.path
    params = request.query_params.multi_items()
    if path == "/" and not params:
        target = "/pilot/"
    elif path == "/chat" and params in ([("shared", "1")], [("shared", "0")]):
        target = "/pilot/?thread=pilot-empty&shared=" + params[0][1]
    elif path == "/chat" and len(params) == 1 and params[0][0] == "thread" and params[0][1] in THREADS:
        target = "/pilot/?thread=" + params[0][1]
    else:
        return None
    return RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store"})


def add_mobile(app: FastAPI, preview):
    """Acknowledge opaque sample IDs. No prompt, file or model ever crosses the wire."""
    ctx = app.state.ctx
    receipts = {}

    @lru_cache(maxsize=256)
    def scope(activation, device, issued, generation):
        # Opaque retry boundary only. Eviction requires manual confirmation.
        return secrets.token_hex(16)

    def receipt_scope(session):
        return scope(preview.generation, session.device, session.issued, session.generation)

    def pinned(request):
        active = preview.active
        if not active or request.headers.getlist("x-huo-pilot") != [active.digest] or (
            request.headers.getlist("x-huo-build") != [preview.baseline["server"]]
        ):
            raise HTTPException(409, "Preview changed")
        session = ctx.read_session(request)
        if not ctx.auth_enabled or session is None:
            raise HTTPException(401, "Session required")
        if only_looks(session.device):
            raise HTTPException(403, "Full session required")
        if request.headers.getlist("x-huo-receipt-scope") != [receipt_scope(session)]:
            raise HTTPException(409, "Receipt session changed")
        return session.device

    @app.post("/pilot/api/mobile-receipt")
    async def accept(request: Request):
        device = pinned(request)
        origin = f"{request.url.scheme}://{request.url.netloc}"
        tokens = request.headers.getlist("x-baton-csrf")
        if (len(tokens) != 1 or not tokens[0].isascii() or request.headers.getlist("host") != [request.url.netloc]
                or request.headers.getlist("origin") != [origin]
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Invalid origin or token")
        ctx.check_post(request, tokens[0])
        if request.url.query or request.headers.getlist("content-type") != ["text/plain"]:
            raise HTTPException(400, "Expected a receipt")
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > 64:
                raise HTTPException(413, "Receipt too large")
            body.extend(part)
        thread, _, once = bytes(body).partition(b":")
        if thread not in [key.encode() for key in THREADS] or len(once) != 32 or any(
            c not in b"0123456789abcdef" for c in once
        ):
            raise HTTPException(400, "Invalid receipt")
        if pinned(request) != device:
            raise HTTPException(403, "Session changed")
        # No await between the second check and commit. Retried requests get the same receipt.
        key = (device, once)
        if key in receipts and receipts[key] != thread:
            raise HTTPException(409, "Receipt belongs to another chat")
        if key not in receipts and len(receipts) >= 512:
            raise HTTPException(429, "Rehearsal full")
        first = key not in receipts
        receipts[key] = thread
        return {"once": once.decode(), "first": first}

    return receipt_scope
