"""An explicitly launched, authenticated review. Never register these routes on a normal app."""

from html import escape
from pathlib import Path
from urllib.parse import parse_qsl

from fastapi import HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from baton.devices import only_looks
from baton.pilot_package import CLIENT_REVISION
from hf22_server import rehearsal

PANEL = Path(__file__).with_name("hf43")
THREADS = ("pilot-a", "pilot-b", "pilot-empty")
PRIVATE = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
           "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"}
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
          "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


def owner_app(tmp_path: Path, package: Path, digest: str, language="es"):
    """Build only on a fresh synthetic profile. Nothing supplied by the browser selects a file."""
    app, preview = rehearsal(tmp_path, language=language, revision=CLIENT_REVISION, owner=True)
    ctx = app.state.ctx
    template = ctx.templates.env.from_string((PANEL / "review.html").read_text(encoding="utf-8"))
    assets = {name: (PANEL / name).read_bytes() for name in ("style.css", "review.js")}
    assets["badge.css"] = (
        'header button[data-classic-chat]::before { content:"' + ctx.t["owner_data"] + '"; position:static; '
        'font-size:12px; color:var(--muted-foreground); margin-right:4px; }'
        '@media(max-width:767px){header button[data-classic-chat]::before { content:"' +
        ctx.t["owner_demo"] + '"; margin-right:0; }}'
    ).encode()
    assets["started.js"] = b'const ready = new BroadcastChannel("owner-review"); ready.postMessage(1); ready.close()'
    epoch = 0

    @app.middleware("http")
    async def owner_only(request: Request, call_next):
        # The URL is not a credential. Never invite someone to type a real key.
        path = request.url.path
        if request.headers.getlist("host") != [request.url.netloc] or request.url.hostname != "127.0.0.1":
            return Response(status_code=400)
        if path == "/chat" and request.method == "GET":
            # Never resolve an arbitrary project or address a non-example conversation.
            params = request.query_params
            if (params.keys() - {"thread", "agent"} or len(params) != len(params.multi_items())
                    or params.get("thread", "") not in (*THREADS, "pilot-done", "pilot-archive", "")
                    or params.get("agent", "") not in ("codex", "claude-code", "gemini", "")):
                return Response(status_code=400)
        if path != "/login" or request.method != "POST":
            session = ctx.read_session(request) if ctx.auth_enabled else None
            if session is None or only_looks(session.device) or path == "/login":
                return Response(ctx.t["owner_closed"], status_code=403 if session else 401,
                                media_type="text/plain", headers=PRIVATE)
        return await call_next(request)

    @app.get("/review")
    async def panel():
        return HTMLResponse(template.render(t=ctx.t, lang=language, csrf=ctx.csrf_token, epoch=epoch,
                                            active=preview.active is not None, revision=CLIENT_REVISION[:8]),
                            headers={**PRIVATE, "Referrer-Policy": "same-origin", "Content-Security-Policy": POLICY})

    @app.get("/review/state")
    async def state():
        return JSONResponse({"epoch": epoch, "active": preview.active is not None}, headers=PRIVATE)

    @app.get("/review/{name}")
    async def asset(name: str):
        if name not in assets:
            return Response(status_code=404)
        return Response(assets[name], media_type="text/css" if name.endswith(".css") else "text/javascript",
                        headers=PRIVATE)

    @app.post("/review/{action}")
    async def choose(request: Request, action: str):
        nonlocal epoch
        if action not in ("start", "stop"):
            raise HTTPException(404)
        if (request.headers.getlist("origin") != [str(request.base_url).rstrip("/")]
                or request.headers.getlist("content-type") != ["application/x-www-form-urlencoded"]
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])
                or request.url.query):
            raise HTTPException(403)
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > 1024:
                raise HTTPException(413)
            body.extend(part)
        try:
            values = parse_qsl(body.decode("ascii"), strict_parsing=True, max_num_fields=3, errors="strict")
        except ValueError as error:
            raise HTTPException(400) from error
        data = dict(values)
        if (len(data) != len(values) or set(data) != {"csrf", "thread", "epoch"}
                or data["thread"] not in THREADS or not data["csrf"].isascii()):
            raise HTTPException(400)
        ctx.check_post(request, data["csrf"])
        if data["epoch"] != str(epoch):
            return Response(ctx.t["owner_stale"], status_code=409, media_type="text/plain", headers=PRIVATE)
        # One process, one event loop, no suspension between the epoch check and the switch.
        if action == "stop":
            preview.rollback()
            epoch += 1
            return RedirectResponse("/review", status_code=303, headers=PRIVATE)
        if preview.active is None:
            if not preview.activate(package, digest):
                return HTMLResponse(
                    f'<!doctype html><html lang="{language}"><meta charset="utf-8">'
                    f'<title>Huo</title><p role="alert">{escape(ctx.t["owner_rejected"])}</p>'
                    f'<a href="/chat?thread={data["thread"]}">{escape(ctx.t["owner_old"])}</a></html>',
                    status_code=503, headers={**PRIVATE, "Content-Security-Policy": POLICY})
            epoch += 1
        return RedirectResponse("/pilot/?thread=" + data["thread"], status_code=303, headers=PRIVATE)

    return app, preview
