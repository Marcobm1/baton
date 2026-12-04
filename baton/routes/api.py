"""JSON API and health check routes (/api/projects, /api/quotas, /api/models, /healthz)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response

from .. import pwa, quotas
from .deps import CTX, AppContext

router = APIRouter()


@router.get("/api/projects")
async def api_projects(refresh: int = 0, ctx: AppContext = CTX):
    projects, errors = await ctx.hub.load(force=bool(refresh))
    return JSONResponse({"projects": [p.to_dict() for p in projects], "errors": errors})


@router.get("/api/quotas")
async def api_quotas(ctx: AppContext = CTX):
    await asyncio.to_thread(ctx.refresh_go)
    return JSONResponse({"windows": quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home)})


@router.get("/api/models")
async def api_models(ctx: AppContext = CTX):
    return JSONResponse(await asyncio.to_thread(ctx.models.overview, ctx.settings.lang))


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
        "background_color": "#0c0c0d",
        "theme_color": "#0c0c0d",
        "icons": [
            {"src": "/static/huo-icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "/static/huo-icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
            {"src": "/static/huo-icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
        ],
        # GN-118: Android lists the installed app in its share sheet; the shared title,
        # text and address open New task prefilled (GET /share, docs/offline-and-share.md).
        "share_target": {
            "action": "/share",
            "method": "GET",
            "params": {"title": "title", "text": "text", "url": "url"},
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
    body = pwa.service_worker_js(ctx.t, ctx.settings.title, ctx.settings.lang)
    return Response(body, media_type="text/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@router.get("/healthz")
async def healthz():
    return {"ok": True}
