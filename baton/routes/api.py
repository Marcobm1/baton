"""JSON API and health check routes (/api/projects, /api/quotas, /api/tasks, /api/models, /healthz)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response

from .. import pwa, quotas
from ..task_queue import ordered_queue
from . import settings
from .deps import CTX, AppContext

router = APIRouter()

# HX-42: the frame that draws a diagram an agent wrote. It has no origin, so it reads nothing of
# Huo; its scripts are Huo's two files and it cannot ask the network for anything else.
DIAGRAM_CSP = ("default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; "
               "frame-ancestors 'self'; sandbox allow-scripts")


# HX-63: the wall around a page an agent wrote (static/frame.js). That page is a frame inside this one
# and has this same policy: scripts and styles of its own, pictures it carries, and no address at all,
# not even to go to.
VISUAL_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
              "media-src data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self'; sandbox allow-scripts")


@router.get("/diagram-frame")
async def diagram_frame(request: Request, ctx: AppContext = CTX):
    response = ctx.page(request, "diagram_frame.html", "chat")
    response.headers["Content-Security-Policy"] = DIAGRAM_CSP
    return response


@router.get("/visual-frame")
async def visual_frame(request: Request, ctx: AppContext = CTX):
    response = ctx.page(request, "visual_frame.html", "chat")
    response.headers["Content-Security-Policy"] = VISUAL_CSP
    return response


# GN-209: what GET /api/tasks shows of each task. An allow-list, not a deny-list:
# a field added to Task later stays private until it is named here. Never the
# details (the prompt), the message or review (may quote logs), the branch,
# worktree or any other path.
TASK_FIELDS = ("id", "title", "repo", "agent", "model", "status",
               "created_at", "started_at", "finished_at", "pr_url")
FINISHED_SHOWN = 10


def _task_row(task, **extra) -> dict:
    return {**{name: getattr(task, name) for name in TASK_FIELDS}, **extra}


def tasks_overview(tasks, queue_info: dict) -> dict:
    """Running, queued (in start order, with their place) and the last finished tasks."""
    running = [_task_row(t) for t in tasks if t.status in ("running", "sent") and not t.finished]
    queued = [
        _task_row(t, position=n, repo_position=queue_info.get(t.id, {}).get("position"),
                  start_after=t.start_after)
        for n, t in enumerate(ordered_queue(tasks), start=1)
    ]
    finished = sorted((t for t in tasks if t.finished),
                      key=lambda t: t.finished_at or t.created_at, reverse=True)[:FINISHED_SHOWN]
    return {"running": running, "queued": queued, "finished": [_task_row(t) for t in finished]}


@router.get("/api/workspace-search")
async def workspace_search(q: str = Query("", max_length=100), ctx: AppContext = CTX):
    """Session-only jump targets. Do not extend read-only token permissions."""
    words = q.strip().casefold().split()
    if not words:
        return JSONResponse({"projects": [], "tasks": [], "threads": [], "settings": [], "folders": []}, headers={"Cache-Control": "no-store"})
    (projects, _), tasks, threads, places = await asyncio.gather(
        ctx.hub.load(), asyncio.to_thread(ctx.store.search_titles, q.strip()),
        asyncio.to_thread(ctx.chat_history.list_threads, limit=5, query=q.strip()), asyncio.to_thread(ctx.folder_choices))
    # HX-68: a new conversation in one of his projects.
    folders = [{"key": f["key"], "title": f.get("name") or f["label"]} for f in places if f.get("kind") != "copy" and not f.get("hidden")
               and all(word in f"{f.get('name', '')} {f['label']}".casefold() for word in words)]
    threads = [{"id": t["id"], "agent": t["agent"], "title": t["title"], **({"found": t["found"]} if "found" in t else {})} for t in threads]
    matches = [{"id": p.id, "title": p.status.name, "repo": p.repo} for p in projects
               if all(word in f"{p.status.name} {p.repo} {p.id}".casefold() for word in words)]
    if not matches and len(words) == 1 and len(words[0]) >= 4:
        from difflib import get_close_matches
        names = {p.status.name.casefold(): p for p in projects}
        for name in get_close_matches(words[0], names, n=3, cutoff=0.75):
            p = names[name]
            matches.append({"id": p.id, "title": p.status.name, "repo": p.repo})
    return JSONResponse({"projects": matches[:6], "tasks": tasks, "threads": threads, "settings": settings.find(ctx.t, words), "folders": folders[:5]}, headers={"Cache-Control": "no-store"})


@router.get("/api/projects")
async def api_projects(refresh: int = 0, ctx: AppContext = CTX):
    projects, errors = await ctx.hub.load(force=bool(refresh))
    return JSONResponse({"projects": [p.to_dict() for p in projects], "errors": errors})


@router.get("/api/quotas")
async def api_quotas(ctx: AppContext = CTX):
    ctx.refresh_go()
    windows = await asyncio.to_thread(quotas.all_windows, ctx.settings.data_dir, ctx.settings.codex_home)
    return JSONResponse({"windows": windows})


@router.get("/api/tasks")
async def api_tasks(ctx: AppContext = CTX):
    """Where the tasks stand, for read-only helpers such as the Telegram assistant (GN-209)."""
    tasks = await asyncio.to_thread(ctx.runner.store.api_overview, FINISHED_SHOWN)
    return JSONResponse(tasks_overview(tasks, ctx.runner.queue_info(tasks)))


@router.get("/api/models")
async def api_models(ctx: AppContext = CTX):
    return JSONResponse(await asyncio.to_thread(ctx.models.overview, ctx.lang))


@router.get("/manifest.webmanifest")
async def webmanifest(ctx: AppContext = CTX):
    name = ctx.settings.title
    t = ctx.t
    shortcut_icons = [{"src": "/static/huo-icon-192.png", "sizes": "192x192", "type": "image/png"}]
    payload = {
        "name": name,
        "short_name": name,
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        # HX-95: installed on a computer it can have the window's buttons in its own top bar.
        "display_override": ["window-controls-overlay", "standalone"],
        # One value each, so Night's (the splash screen in a dark room); the pages set the
        # bar's colour per mode with their theme-color tags (DS-02, docs/design.md).
        "background_color": pwa.mode_colours()["dark"]["ground"],
        "theme_color": pwa.theme_colours()["dark"],
        "icons": [
            {"src": "/static/huo-icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/huo-icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/static/huo-mask-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},        # the phone cuts its shape
            {"src": "/static/huo-icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
        ],
        # The share sheet lists the installed app (GN-118), also for pictures and files (HX-85):
        # they open a new conversation with them in the message (docs/offline-and-share.md).
        "share_target": {
            "action": "/share",
            "method": "POST",
            "enctype": "multipart/form-data",
            "params": {"title": "title", "text": "text", "url": "url",
                       "files": [{"name": "files", "accept": pwa.SHARED_TYPES}]},
        },
        "shortcuts": [
            {
                "name": t["shortcut_new_task"],
                "short_name": t["shortcut_new_task"],
                "description": t["shortcut_new_task_desc"],
                "url": "/tasks/new",
                "icons": shortcut_icons,
            },
            {
                "name": t["shortcut_chat"],
                "short_name": t["shortcut_chat"],
                "description": t["shortcut_chat_desc"],
                "url": "/chat",
                "icons": shortcut_icons,
            },
            {
                "name": t["shortcut_quotas"],
                "short_name": t["shortcut_quotas"],
                "description": t["shortcut_quotas_desc"],
                "url": "/quotas",
                "icons": shortcut_icons,
            },
        ],
    }
    return JSONResponse(payload, media_type="application/manifest+json")


@router.get("/sw.js")
async def service_worker(ctx: AppContext = CTX):
    """The service worker (GN-118). It must live at the root to control every page."""
    body = pwa.service_worker_js(ctx.t, ctx.settings.title, ctx.lang)
    return Response(body, media_type="text/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@router.get("/healthz")
async def healthz():
    return {"ok": True}
