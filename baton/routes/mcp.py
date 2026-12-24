"""HX-69: the MCP servers of /settings: the list, one of them, a try before or after it is kept, a piece of
configuration that fills in the form, and what his agents have of their own. Each change is one press of his with the
token of his page, and no answer has a value of the ones that are kept."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import mcp_read, mcp_servers, mcp_try, projects
from ..agents import AGENTS
from ..mcp_servers import McpError
from ..tongue import under
from .deps import CTX, AppContext
from .pulls import private, sent

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/mcp-servers")
_trying = asyncio.Semaphore(2)          # each one can be a program that brings half the internet with it


def said(ctx: AppContext, exc: McpError) -> str:
    return ctx.t["mcp_err_" + exc.key].format(**exc.words)


def _refused(ctx: AppContext, exc: McpError) -> JSONResponse:
    return private({"detail": said(ctx, exc), "field": exc.field}, exc.status)


async def _do(ctx: AppContext, fn: Callable[..., Any], *args: Any) -> JSONResponse:
    """Run it and give back the list as it is then, or what is wrong and where."""
    try:
        got = await asyncio.to_thread(fn, *args)
        return private({"id": got["id"] if isinstance(got, dict) else "", **await asyncio.to_thread(_all, ctx)})
    except McpError as exc:
        return _refused(ctx, exc)
    except OSError as exc:
        _log.warning("The list of MCP servers could not be written (%s)", type(exc).__name__)
        return _refused(ctx, McpError("write", status=500))


def _all(ctx: AppContext) -> dict[str, Any]:
    kept = projects.rows(ctx.settings.data_dir)
    folders = [{"key": f["key"], "name": (kept.get(f["key"]) or {}).get("name") or f["label"]} for f in ctx.chat_folders()
               if f.get("kind") not in ("copy", "local-ai") and f["key"] not in ("scratch", "local-ai") and not f.get("hidden")]
    return {"servers": [ctx.mcp.view(s) for s in ctx.mcp.all()], "projects": folders,
            "agents": [{"agent": a, "name": AGENTS[a]} for a in mcp_servers.AGENTS]}


@router.get("")
async def listed(ctx: AppContext = CTX):
    return await _do(ctx, lambda: None)


@router.get("/words")
async def words(ctx: AppContext = CTX):
    """The texts of `mcp-servers.js`. Its address has the build."""
    return JSONResponse({k: v for k, v in under(ctx.t, "mcp_").items() if not k.startswith(("err_", "n_"))},
                        headers={"Cache-Control": "private, max-age=86400"})


@router.get("/found")
async def found(ctx: AppContext = CTX):
    """What each agent has in its own files: names and commands, never a value."""
    rows = await asyncio.to_thread(mcp_read.found, ctx.settings.codex_home)
    return private({"found": [{**one, "agents": [AGENTS[a] for a in one["agents"]]} for one in rows]})


@router.post("")
async def save(request: Request, ctx: AppContext = CTX):
    """{id?, name, kind, command, args, url, values: [{name, value | keep}], agents, projects, on, unasked}"""
    return await _do(ctx, ctx.mcp.save, await sent(request, ctx))


@router.post("/switch")
async def switch(request: Request, ctx: AppContext = CTX):
    body = await sent(request, ctx)
    return await _do(ctx, ctx.mcp.switch, str(body.get("id") or ""), body.get("on") is True)


@router.post("/remove")
async def remove(request: Request, ctx: AppContext = CTX):
    body = await sent(request, ctx)
    return await _do(ctx, ctx.mcp.remove, str(body.get("id") or ""))


@router.post("/read")
async def read(request: Request, ctx: AppContext = CTX):
    """{text}: what he pasted, as the form takes it. Nothing is kept."""
    body = await sent(request, ctx)
    got = await asyncio.to_thread(mcp_read.pasted, str(body.get("text") or ""))
    if not got:
        raise HTTPException(400, ctx.t["mcp_err_paste"])
    return private({"servers": got})


@router.post("/try")
async def attempt(request: Request, ctx: AppContext = CTX):
    """The same as for `save`: it is started or connected to as it is in the form, asked for its tools, and ended."""
    body = await sent(request, ctx)

    def run() -> dict[str, Any]:
        draft = ctx.mcp.checked(body)
        try:
            return mcp_try.tools(ctx.mcp.ready(draft))
        except mcp_try.Failed as exc:
            return {"failed": ctx.t["mcp_err_try_" + exc.key].format(**exc.words), "what": exc.what}
    try:
        async with _trying:
            return private(await asyncio.to_thread(run))
    except McpError as exc:
        return _refused(ctx, exc)
