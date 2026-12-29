"""HF-28. One signed-in snapshot of one fixed Atlas document, with no live browser handle."""

import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from math import ceil, floor, isfinite
import re
import secrets
from threading import Lock, Thread
from time import monotonic
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

from baton.web_view import WebError, WebViews
from hf28_pages import HOME, REPORTS, SCRIPT_HASH, page

_PAGES = {url: page(url).encode("utf-8") for url in (HOME, REPORTS)}
_LOAD_SECONDS = 15


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid browser request")


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


async def _body(request: Request):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 4096:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error
    _require(isinstance(body, dict) and body.keys() == {"thread", "url", "width", "height", "dark", "point"})
    _require(body["thread"] in ("pilot-a", "pilot-b"))
    _require(isinstance(body["url"], str) and body["url"] in _PAGES)
    _require(type(body["dark"]) is bool)
    for size in (body["width"], body["height"]):
        _require(type(size) is int and 320 <= size <= 1440)
    point = body["point"]
    if point is not None:
        _require(isinstance(point, dict) and point.keys() == {"x", "y"})
        for value, limit in ((point["x"], body["width"]), (point["y"], body["height"])):
            _require(type(value) is int and 0 <= value < limit)
    return body


@contextmanager
def _document(html: bytes):
    """Serve only this document. Neither the destination nor its path comes from the client."""
    path = "/" + secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        timeout = 1

        def do_GET(self):
            if self.path != path or self.headers.get_all("Host") != [host]:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", f"default-src 'none'; script-src 'sha256-{SCRIPT_HASH}'; "
                             "style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'; "
                             "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        worker = Thread(target=server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        try:
            yield f"http://{host}{path}"
        finally:
            server.shutdown()
            worker.join()


class _AtlasViews(WebViews):
    """Also restrict subsequent document requests, including redirects and popups."""

    def __init__(self, target):
        super().__init__()
        self.target = target

    def refuse(self, url, held):
        return super().refuse(url, held) if url == self.target else "web_outside"


def _text(value, limit):
    # WebViews has already scrubbed secrets. Omit diagnostics with paths, links or markup.
    if not isinstance(value, str) or re.search(r"[<\\/]|127\.0\.0\.1|localhost:|[\x00-\x1f]", value, re.I):
        return ""
    return value.encode("utf-16-le")[:2 * limit].decode("utf-16-le", errors="ignore")


def _selection(view, body):
    if body["point"] is None:
        return None
    try:
        picked = view.point({"do": "pick", **body["point"]})
    except WebError as error:
        if error.key == "web_nothing":
            return None
        raise
    selector = _text(picked.get("selector"), 400)
    box = picked.get("box")
    if not selector or not isinstance(box, list) or len(box) != 4:
        return None
    if not all(type(n) in (float, int) and isfinite(n) for n in box):
        return None
    x, y, w, h = box
    left, top = max(0, floor(x)), max(0, floor(y))
    right, bottom = min(body["width"], ceil(x + w)), min(body["height"], ceil(y + h))
    if w <= 0 or h <= 0 or right <= left or bottom <= top:
        return None
    return {"selector": selector, "text": _text(picked.get("text"), 300),
            "box": [left, top, right - left, bottom - top]}


def _snapshot(view, target, body):
    deadline = monotonic() + _LOAD_SECONDS
    turn = 0
    while (remaining := deadline - monotonic()) > 0:
        turn, state = view.next(turn, remaining)
        if state["closed"] or state["failed"] or state["tell"] or state["url"] != target:
            raise WebError("web_failed")
        if state["answered"] and not state["loading"] and state["title"] == "Atlas":
            break
    else:
        raise WebError("web_slow", 504)

    # Capture after load. The first screencast frame can still be about:blank.
    frame = view.picture()
    if not isinstance(frame, str) or len(frame) > 3_000_000:
        raise WebError("web_failed")
    jpeg = base64.b64decode(frame, validate=True)
    if not jpeg.startswith(b"\xff\xd8\xff") or not jpeg.endswith(b"\xff\xd9"):
        raise WebError("web_failed")
    lines = [{"level": line["level"], "text": text} for line in view.listed()["lines"]
             if line["level"] in ("log", "warn", "error") and (text := _text(line["text"], 500))]
    return {**body, "frame": frame, "title": "Atlas", "lines": lines[-30:], "selection": _selection(view, body)}


def _render(body):
    with _document(_PAGES[body["url"]]) as target:
        views = _AtlasViews(target)
        try:
            view = views.open(target, body["width"], body["height"], 1, False, "dark" if body["dark"] else "light")
            return _snapshot(view, target, body)
        finally:
            views.close_all()


def add_browser(app: FastAPI, preview):
    ctx = app.state.ctx
    lock = Lock()

    def pinned(request: Request):
        active = preview.active
        if (not active or request.headers.getlist("x-huo-pilot") != [active.digest]
                or request.headers.getlist("x-huo-build") != [preview.baseline["server"]]):
            raise HTTPException(409, "Inactive rehearsal")

    async def check(request: Request):
        pinned(request)
        if not ctx.auth_enabled:
            raise HTTPException(401, "Authentication required")
        origin = f"{request.url.scheme}://{request.url.netloc}"
        if (request.headers.getlist("host") != [request.url.netloc]
                or request.headers.getlist("origin") != [origin]
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Expected the rehearsal origin")
        tokens = request.headers.getlist("x-baton-csrf")
        if len(tokens) != 1 or not tokens[0].isascii():
            raise HTTPException(403, "Invalid CSRF token")
        ctx.check_post(request, tokens[0])
        if request.url.query:
            raise HTTPException(422, "Unexpected parameters")
        return await _body(request)

    @app.post("/pilot/api/browser")
    def render(request: Request, body: Annotated[dict, Depends(check)]):
        # Keep browser startup off the event loop and bound concurrent processes per rehearsal.
        with lock:
            pinned(request)
            try:
                result = _render(body)
            except (WebError, OSError, ValueError) as error:
                timeout = isinstance(error, TimeoutError) or (isinstance(error, WebError) and error.status == 504)
                raise HTTPException(504 if timeout else 502, "Preview unavailable") from error
            pinned(request)
            return result
