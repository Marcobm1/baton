"""HX-39: make and delete the copy a conversation works in (`baton/chat_copies.py`)."""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import chat_copies, project_commands
from ..terminals import TerminalError
from .deps import CTX, AppContext

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/workbench/copies")
_making = asyncio.Semaphore(1)          # one clone at a time: it is the disk that waits


async def _body(request: Request, ctx: AppContext) -> dict[str, Any]:
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["wb_err_path"])
    return body


def _lost(ctx: AppContext, left: dict[str, Any]) -> str:
    names = left["ignored"]
    shown = ", ".join(names[:chat_copies.SHOWN]) + (f" (+{len(names) - chat_copies.SHOWN})" if len(names) > chat_copies.SHOWN else "")
    return " ".join([*([ctx.t["wb_err_copy_work"].format(**left)] if left["files"] or left["commits"] else []),
                     *([ctx.t["wb_err_copy_ignored"].format(names=shown)] if names else [])])


def _error(ctx: AppContext, exc: chat_copies.CopyError) -> HTTPException:
    return HTTPException(exc.status, {"text": ctx.t["wb_err_copy_" + exc.key].format(**exc.words), "ask": False})


async def _ask(ctx: AppContext, key: str, terminal: bool) -> None:
    """What he has to know before it goes, all of it at once: his next press deletes it."""
    why = [ctx.t["wb_err_copy_terminal"]] if terminal else []
    try:
        await asyncio.to_thread(chat_copies.check, ctx.settings.data_dir, key)
    except chat_copies.CopyError as exc:
        if exc.key not in ("work", "unread"):
            raise
        why.append(_lost(ctx, exc.words) if exc.key == "work" else ctx.t["wb_err_copy_unread"])
    if why:
        raise HTTPException(409, {"text": " ".join(why), "ask": True})


@router.post("")
async def copy_make(request: Request, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    key, hint = str(body.get("folder") or ""), body.get("hint")
    start, name = body.get("start") or "", body.get("name") or ""               # HX-65
    if not isinstance(start, str) or not isinstance(name, str) or len(start) > 300:
        raise HTTPException(400, ctx.t["wb_err_path"])
    folder = next((f for f in await asyncio.to_thread(ctx.chat_folders) if f["key"] == key), None)
    if folder is None or folder.get("kind") or key == "scratch":
        raise _error(ctx, chat_copies.CopyError("repo", 400))
    try:
        async with _making:
            copy = await asyncio.to_thread(chat_copies.create, ctx.settings.data_dir, key, folder["path"],
                                           hint[:200] if isinstance(hint, str) else "", start, name)
    except chat_copies.CopyError as exc:
        raise _error(ctx, exc) from exc
    return JSONResponse({"key": copy["key"], "label": ctx.copy_label(copy["repo"]), "branch": copy["branch"],
                         "preparing": await asyncio.to_thread(_prepare, ctx, copy)}, status_code=201, headers={"Cache-Control": "no-store"})


def _prepare(ctx: AppContext, copy: dict[str, Any]) -> list[dict[str, str]]:
    """HX-44: his commands marked for it (`npm install`) start in the copy, each in a terminal he
    can see. They are lines he wrote for this repository, never one of the copy's own files."""
    if not ctx.terminal_ready:
        return []
    started = []
    for command in project_commands.of(ctx.settings.data_dir, copy["key"]):
        if not command["on_copy"]:
            continue
        try:
            terminal = ctx.terminals.open(copy["key"], copy["path"], name=command["name"], command_id=command["id"])
            terminal.write(command["command"] + "\r")
        except TerminalError as exc:            # no room for another: the copy is made all the same
            _log.warning("A copy's command did not start (%s)", exc.key)
            break
        started.append({"id": terminal.id, "name": command["name"]})
    return started


@router.post("/delete")
async def copy_delete(request: Request, ctx: AppContext = CTX):
    """Not while something works in it. Without `sure`, not while it holds work that is nowhere else."""
    body = await _body(request, ctx)
    key = str(body.get("folder") or "")
    terminals = ctx.terminals.of(key)
    try:
        place = (await asyncio.to_thread(chat_copies.get, ctx.settings.data_dir, key))["path"]
        # By the folder itself: a comparison or a question aside runs there too.
        here = [c for c in ctx.agent_chats.open_chats() if Path(os.path.realpath(c.folder)).is_relative_to(place)]
        if any(c.alive and (c.busy or c.pending) for c in here):
            raise chat_copies.CopyError("running")
        if body.get("sure") is not True:
            await _ask(ctx, key, any(not t.ended for t in terminals))
        # An agent that waits for his next message holds the folder open, and Windows would keep it.
        for chat in here:
            await asyncio.to_thread(ctx.agent_chats.close, chat.id)
        for terminal in terminals:
            await asyncio.to_thread(ctx.terminals.close, terminal.id)
        await asyncio.to_thread(chat_copies.remove, ctx.settings.data_dir, key)
    except chat_copies.CopyError as exc:
        raise _error(ctx, exc) from exc
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})
