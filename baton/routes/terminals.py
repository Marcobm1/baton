"""HX-23: the terminals of the chat (`baton/terminals.py`). A shell of this computer: only for
his session, only with an access key set, and only when `BATON_TERMINAL` is not 0."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .. import project_commands
from ..auth import COOKIE_NAME, verify_session_token
from ..sse import PING, PING_SECONDS
from ..terminals import TerminalError
from .deps import CTX, AppContext
from .workbench import FOLDER, folder_of, private

router = APIRouter()


def _allowed(ctx: AppContext) -> None:
    if not ctx.terminal_ready:
        raise HTTPException(404, ctx.t["wb_err_term_off"])


async def _body(request: Request, ctx: AppContext) -> dict[str, Any]:
    _allowed(ctx)
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["wb_err_term_input"])
    return body


def _error(ctx: AppContext, exc: TerminalError) -> HTTPException:
    return HTTPException(exc.status, ctx.t["wb_err_" + exc.key])


@router.get("/api/terminals")
async def terminals_of(folder: str = FOLDER, ctx: AppContext = CTX):
    _allowed(ctx)
    await folder_of(ctx, folder)
    return private({"terminals": [t.to_dict() for t in ctx.terminals.of(folder)]})


@router.post("/api/terminals")
async def terminal_open(request: Request, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    key = str(body.get("folder") or "")
    path = await folder_of(ctx, key)
    command = None
    if body.get("command"):                      # HX-38: one of his commands, by its id
        command = await asyncio.to_thread(project_commands.get, ctx.settings.data_dir, key, str(body["command"]))
        if command is None:
            raise HTTPException(404, ctx.t["wb_err_cmd_gone"])
    try:
        terminal = await asyncio.to_thread(ctx.terminals.open, key, path, body.get("cols", 100), body.get("rows", 30),
                                           name=command["name"] if command else "", command_id=command["id"] if command else "")
        if command:
            terminal.write(command["command"] + "\r")
    except TerminalError as exc:
        raise _error(ctx, exc) from exc
    return JSONResponse(terminal.to_dict(), status_code=201, headers={"Cache-Control": "no-store"})


@router.get("/api/terminals/{terminal_id}/events")
async def terminal_events(request: Request, terminal_id: str, after: int = Query(0, ge=0), ctx: AppContext = CTX):
    """What it prints from character `after` on, and `end` when its shell ends. `old` marks what
    was printed before this page came: the page draws it and does not answer its questions."""
    _allowed(ctx)
    try:
        terminal = ctx.terminals.get(terminal_id)
    except TerminalError as exc:
        raise _error(ctx, exc) from exc
    last = request.headers.get("last-event-id", "")
    if last.isdigit():
        after = int(last)
    known = terminal.end

    async def stream():
        position = after
        with terminal.bell.listen() as ear:
            while not await request.is_disconnected():
                # Signing the other devices out also ends what they are looking at.
                if not verify_session_token(request.cookies.get(COOKIE_NAME), ctx.access_key,
                                            generation=ctx.session_generation):
                    return
                ear.clear()
                start, text, ended = terminal.since(position, 0)
                if text or start != position:
                    data = {"text": text, "old": start < known, "reset": start != position}
                    position = start + len(text)
                    yield f"id: {position}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                    await asyncio.sleep(.012)    # a program that prints a lot sends fewer, bigger pieces
                elif ended:
                    yield f"event: end\ndata: {json.dumps({'code': terminal.code})}\n\n"
                    return
                elif not await ear.wait(PING_SECONDS):
                    yield PING

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/api/terminals/{terminal_id}/input")
async def terminal_input(request: Request, terminal_id: str, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    try:
        ctx.terminals.get(terminal_id).write(body.get("text"))
    except TerminalError as exc:
        raise _error(ctx, exc) from exc
    return JSONResponse({"ok": True})


@router.post("/api/terminals/{terminal_id}/size")
async def terminal_size(request: Request, terminal_id: str, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    try:
        await asyncio.to_thread(ctx.terminals.get(terminal_id).resize, body.get("cols"), body.get("rows"))
    except TerminalError as exc:
        raise _error(ctx, exc) from exc
    return JSONResponse({"ok": True})


@router.post("/api/terminals/{terminal_id}/close")
async def terminal_close(request: Request, terminal_id: str, ctx: AppContext = CTX):
    await _body(request, ctx)
    await asyncio.to_thread(ctx.terminals.close, terminal_id)
    return JSONResponse({"ok": True})


# ------------------------------------------------------- HX-38: his commands in a folder

@router.get("/api/project-commands")
async def commands_of(folder: str = FOLDER, ctx: AppContext = CTX):
    """His, the terminals open for them, and what the project's own files suggest."""
    _allowed(ctx)
    path = await folder_of(ctx, folder)
    mine = await asyncio.to_thread(project_commands.of, ctx.settings.data_dir, folder)
    alive = {t.command_id: t.id for t in ctx.terminals.of(folder) if t.command_id and not t.ended}
    return private({"commands": [{**c, "terminal": alive.get(c["id"], "")} for c in mine],
                    "suggested": await asyncio.to_thread(project_commands.suggested, path, mine)})


@router.post("/api/project-commands")
async def command_save(request: Request, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    key = str(body.get("folder") or "")
    await folder_of(ctx, key)
    try:
        return private(await asyncio.to_thread(project_commands.save, ctx.settings.data_dir, key, body.get("name"), body.get("command"), str(body.get("id") or ""),
                                               on_copy=body.get("on_copy") is True))
    except project_commands.CommandError as exc:
        raise HTTPException(404 if exc.key == "cmd_gone" else 400, ctx.t["wb_err_" + exc.key]) from exc


@router.post("/api/project-commands/{command_id}/delete")
async def command_delete(request: Request, command_id: str, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    key = str(body.get("folder") or "")
    await folder_of(ctx, key)
    await asyncio.to_thread(project_commands.remove, ctx.settings.data_dir, key, command_id)
    return private({"ok": True})
