"""TL-01: a refused or failed action shows a page of Huo's, not `{"detail": ...}`.

A request that wants HTML (a browser's own navigation or form post: its Accept
header names text/html) gets `error.html`: the message in the `notice` macro,
Back and Reload, and the same status code. Everything else keeps FastAPI's JSON
answers: `/api/` routes, scripts (`fetch` sends Accept `*/*`), tests.

`error.html` stands alone like `login.html`: it never shows the form token or the
sidebar, because the error may reach someone who is not signed in (a missing
static file, a refused sign-in form).
"""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import safe_next_path

# Status codes whose answer has no body; FastAPI's own handler deals with them.
_NO_BODY = {204, 304}


def wants_html(request: Request) -> bool:
    """True for a browser navigation or form post, False for programs and scripts."""
    if request.url.path.startswith("/api/") or request.headers.get("x-huo-async") == "1":
        return False
    return "text/html" in request.headers.get("accept", "").lower()


def _same_site_path(request: Request, url: str) -> str:
    """The path of a Referer on this same site, or "" (never another site's address)."""
    try:
        parts = urlparse(url)
    except ValueError:
        return ""
    if not parts.netloc or parts.netloc not in {request.headers.get("host"),
                                                 request.headers.get("x-forwarded-host")}:
        return ""
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    return safe_next_path(path) if path else ""


def _links(request: Request) -> tuple[str, str]:
    """Back goes where the person came from; Reload asks again for the page to show.

    After a failed POST, reloading the POST would send it again: Reload is a fresh
    GET of the page the form was on."""
    came_from = _same_site_path(request, request.headers.get("referer", ""))
    back = came_from or "/"
    if request.method in ("GET", "HEAD"):
        here = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        again = safe_next_path(here)
    else:
        again = back
    return back, again


def _page(request: Request, status_code: int, message: str, headers=None, lost: bool = False):
    ctx = request.app.state.ctx
    back, again = _links(request)
    return ctx.templates.TemplateResponse(
        request, "error.html",
        {"nav": "", "status_code": status_code, "message": message, "back": back, "reload": again, "lost": lost},
        status_code=status_code, headers=headers)


def refused(request: Request, status_code: int, message: str):
    """The same answer for who is stopped before any route (HX-93: a device that only looks)."""
    return _page(request, status_code, message) if wants_html(request) else JSONResponse({"detail": message}, status_code=status_code)


async def _http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code in _NO_BODY or not wants_html(request):
        return await http_exception_handler(request, exc)
    detail, t = exc.detail if isinstance(exc.detail, str) else "", request.app.state.ctx.t
    # HX-102: an address with nothing. Asking again does not help, and what a route says of it
    # ("Unknown task") is for programs, unless it is one of Huo's own texts.
    lost = exc.status_code == 404 and request.method in ("GET", "HEAD")
    if lost and detail not in t.values():
        detail = t["err_lost_text"]
    return _page(request, exc.status_code, detail or t["err_generic"], headers=getattr(exc, "headers", None), lost=lost)


async def _validation_error(request: Request, exc: RequestValidationError):
    if not wants_html(request):
        return await request_validation_exception_handler(request, exc)
    return _page(request, 422, request.app.state.ctx.t["err_form_incomplete"])


def install(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
