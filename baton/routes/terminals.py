"""HX-23: the terminals of the chat (`baton/terminals.py`). A shell of this computer: only for
his session, only with an access key set, and only when `BATON_TERMINAL` is not 0."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .. import chat_copies, db, own_settings, project_commands
from ..auth import COOKIE_NAME, verify_session_token
from ..sse import PING, PING_SECONDS
from ..terminals import MAX_TERMINALS, Terminal, TerminalError, ending, shell, shells
from .deps import CTX, AppContext
from .workbench import FOLDER, folder_of, private

_log = logging.getLogger(__name__)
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
    found = await asyncio.to_thread(shells)
    chosen = await asyncio.to_thread(own_settings.get, ctx.settings.data_dir, "terminal_shell")
    return private({"terminals": [t.to_dict() for t in ctx.terminals.of(folder)], "shells": [{"id": s.id, "name": s.name} for s in found],
                    "shell": chosen if any(s.id == chosen for s in found) else found[0].id if found else ""})


async def _which(ctx: AppContext, body: dict[str, Any]) -> str:
    """HX-71: the shell for a new terminal, by its id. One he asks for is the one of the next too."""
    asked = body.get("shell")
    if asked:
        kind = (await asyncio.to_thread(shell, str(asked))).id
        await asyncio.to_thread(own_settings.put, ctx.settings.data_dir, "terminal_shell", kind)
        return kind
    kept = await asyncio.to_thread(own_settings.get, ctx.settings.data_dir, "terminal_shell")
    return kept if any(s.id == kept for s in await asyncio.to_thread(shells)) else ""       # it may be gone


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
        # His commands were written for the usual shell, whatever he likes to type in.
        terminal = await asyncio.to_thread(ctx.terminals.open, key, path, body.get("cols", 100), body.get("rows", 30),
                                           name=command["name"] if command else "", command_id=command["id"] if command else "",
                                           kind="" if command else await _which(ctx, body))
        if command:
            terminal.write(command["command"] + "\r")
    except TerminalError as exc:
        raise _error(ctx, exc) from exc
    return JSONResponse(terminal.to_dict(), status_code=201, headers={"Cache-Control": "no-store"})


def _places(ctx: AppContext, said: str) -> dict[str, int]:
    """"id:12,id:0" as where the page is in each terminal."""
    out = {}
    for one in said.split(","):
        id_, _, at = one.partition(":")
        if not id_ or not (at.isascii() and at.isdigit()) or len(out) >= MAX_TERMINALS:
            raise HTTPException(400, ctx.t["wb_err_term_input"])
        out[id_] = int(at)
    return out


@router.get("/api/terminals/events")
async def terminal_events(request: Request, of: str = Query("", max_length=600), ctx: AppContext = CTX):
    """What the terminals of a page print, each from the character it has on, and `end` when its shell
    ends. All in one stream (HX-71): a browser opens six connections to Huo, and a split view would
    take them. `old` marks what was printed before this page came: it draws it and does not answer its
    questions."""
    _allowed(ctx)
    places = _places(ctx, request.headers.get("last-event-id") or of)
    terminals: dict[str, Terminal] = {}
    for id_ in places:
        try:
            terminals[id_] = ctx.terminals.get(id_)
        except TerminalError:
            continue                             # it was closed: the stream says it ended
    known = {id_: t.end for id_, t in terminals.items()}

    async def stream():
        for id_ in places:
            if id_ not in terminals:
                yield f"event: end\ndata: {json.dumps({'id': id_, 'code': None})}\n\n"
        said_at = time.monotonic()
        with ctx.terminals.bell.listen() as ear:
            while terminals:
                # Signing the other devices out also ends what they are looking at.
                if not verify_session_token(request.cookies.get(COOKIE_NAME), ctx.access_key,
                                            generation=ctx.session_generation):
                    return
                ear.clear()
                said = False
                for id_, terminal in list(terminals.items()):
                    start, text, ended = terminal.since(places[id_], 0)
                    if text or start != places[id_]:
                        data = {"id": id_, "text": text, "old": start < known[id_], "reset": start != places[id_], "at": start + len(text)}
                        places[id_] = data["at"]
                        cursor = ",".join(f"{one}:{places[one]}" for one in terminals)
                        yield f"id: {cursor}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                        said = True
                    elif ended:
                        yield f"event: end\ndata: {json.dumps({'id': id_, 'code': terminal.code})}\n\n"
                        del terminals[id_]
                        said = True
                quiet = time.monotonic() - said_at
                if said:
                    said_at = time.monotonic()
                    await asyncio.sleep(.012)    # a program that prints a lot sends fewer, bigger pieces
                elif quiet >= PING_SECONDS:      # also when it is another page's terminal that rings
                    said_at = time.monotonic()
                    yield PING
                else:
                    await ear.wait(PING_SECONDS - quiet)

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


@router.post("/api/terminals/{terminal_id}/name")
async def terminal_name(request: Request, terminal_id: str, ctx: AppContext = CTX):
    """HX-71: the name he gives it. Empty, it has its own again."""
    body = await _body(request, ctx)
    try:
        terminal = ctx.terminals.get(terminal_id)
        terminal.rename(body.get("name"))
    except TerminalError as exc:
        raise _error(ctx, exc) from exc
    return private(terminal.to_dict())


@router.post("/api/terminals/{terminal_id}/clear")
async def terminal_clear(request: Request, terminal_id: str, ctx: AppContext = CTX):
    await _body(request, ctx)
    try:
        await asyncio.to_thread(ctx.terminals.get(terminal_id).clear)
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
async def commands_of(folder: str = FOLDER, mine_only: bool = False, ctx: AppContext = CTX):
    """His, the terminals open for them, and what the project's own files suggest."""
    _allowed(ctx)
    path = await folder_of(ctx, folder)
    mine = await asyncio.to_thread(project_commands.of, ctx.settings.data_dir, folder)
    alive = {t.command_id: t.id for t in ctx.terminals.of(folder) if t.command_id and not t.ended}
    return private({"commands": [{**c, "terminal": alive.get(c["id"], "")} for c in mine],
                    "suggested": [] if mine_only else await asyncio.to_thread(project_commands.suggested, path, mine)})


def put_away(ctx: AppContext, folder: str) -> None:
    """HX-90: the last conversation of a copy was put away or deleted: his commands marked for it stop, or run. Only in
    copies: the other folders are his, and what runs there can be for something else."""
    if "@" not in folder or not ctx.terminal_ready:
        return
    data = ctx.settings.data_dir
    with db.connect(data) as conn:
        if conn.execute("SELECT 1 FROM chat_threads WHERE folder_key = ? AND archived_at = 0 AND done_at = 0 LIMIT 1", (folder,)).fetchone():
            return
    copy = next((c for c in chat_copies.every(data) if c["key"] == folder), None)
    if copy is None:
        return
    for command in project_commands.of(data, folder):
        open_ = [t for t in ctx.terminals.of(folder) if t.command_id == command["id"] and not t.ended]
        if command.get("on_away") == "stop":
            for terminal in open_:
                ctx.terminals.close(terminal.id)
        elif command.get("on_away") == "run" and not open_:
            try:
                terminal = ctx.terminals.open(folder, copy["path"], name=command["name"], command_id=command["id"])
                terminal.write(ending(terminal.shell, command["command"]) + "\r")
            except TerminalError as exc:
                _log.warning("A command for the end of a copy did not start (%s)", exc.key)


@router.get("/api/project-commands/{command_id}/up")
async def command_up(command_id: str, folder: str = FOLDER, ctx: AppContext = CTX):
    """Whether the address of a command answers already. Only this computer is asked; any other is said to."""
    _allowed(ctx)
    await folder_of(ctx, folder)
    command = await asyncio.to_thread(project_commands.get, ctx.settings.data_dir, folder, command_id)
    if command is None or not command.get("url"):
        raise HTTPException(404, ctx.t["wb_err_cmd_gone"])
    return private({"up": await asyncio.to_thread(project_commands.answers, command["url"])})


@router.post("/api/project-commands")
async def command_save(request: Request, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    key = str(body.get("folder") or "")
    await folder_of(ctx, key)
    try:
        return private(await asyncio.to_thread(project_commands.save, ctx.settings.data_dir, key, body.get("name"), body.get("command"), str(body.get("id") or ""),
                                               on_copy=body.get("on_copy") is True, more=_extras(ctx, body)))
    except project_commands.CommandError as exc:
        raise HTTPException(404 if exc.key == "cmd_gone" else 409 if exc.key.startswith("cmd_key") else 400, ctx.t["wb_err_" + exc.key]) from exc


def _extras(ctx: AppContext, body: dict[str, Any]) -> dict[str, Any] | None:
    """HX-90: what else he says of it. A page that says none of it leaves it as it was."""
    if not set(body) & set(project_commands.MORE):
        return None
    more = project_commands.extras(body)
    if more.get("key") and ctx.shortcuts.taken(more["key"]):
        raise project_commands.CommandError("cmd_key_huo")
    return more


@router.post("/api/project-commands/{command_id}/delete")
async def command_delete(request: Request, command_id: str, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    key = str(body.get("folder") or "")
    await folder_of(ctx, key)
    await asyncio.to_thread(project_commands.remove, ctx.settings.data_dir, key, command_id)
    return private({"ok": True})
