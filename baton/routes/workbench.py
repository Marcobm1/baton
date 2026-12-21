"""HX-20: the chat's side panel asks here for the folder's changes and files.

The page names a folder by its key, one of `ctx.chat_folders()`; a path of the disk never
comes from it. Read only: nothing here writes, and every answer is for the owner's session
(the read-only tokens have their own short list of paths).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse

from .. import workbench
from ..workbench import WorkbenchError
from .deps import CTX, AppContext

router = APIRouter()
names = workbench.Names()

FOLDER = Query("", max_length=300)
PATH = Query("", max_length=1000)
SCOPES = ("working", "branch", "turn")


async def folder_of(ctx: AppContext, key: str) -> Path:
    """The folder behind a key of the page, links resolved as for the agent that works in it."""
    folders = {f["key"]: f["path"] for f in await asyncio.to_thread(ctx.chat_folders)}
    path = folders.get(key)
    if path is None or not Path(path).is_dir():
        raise HTTPException(404, ctx.t["wb_err_folder"])
    return Path(path)


async def answer(ctx: AppContext, fn: Callable[..., Any], *args: Any) -> Any:
    """Run a reader off the event loop; its error becomes the page's text."""
    try:
        return await asyncio.to_thread(fn, *args)
    except WorkbenchError as exc:
        raise HTTPException(exc.status, ctx.t.get("wb_err_" + exc.key, exc.key)) from exc


def private(data: Any) -> JSONResponse:
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


async def _scope(ctx: AppContext, scope: str, thread: str) -> tuple[str, str, str]:
    """(scope, base, to) for the readers: the latest turn of a chat is two pictures (HX-22)."""
    if scope not in SCOPES:
        raise HTTPException(400, ctx.t["wb_err_path"])
    if scope != "turn":
        return scope, "", ""
    turn = await asyncio.to_thread(ctx.checkpoints.last, thread) if thread else None
    if turn is None:
        raise HTTPException(404, ctx.t["wb_err_turn"])
    return scope, turn["before"], turn["after"]


@router.get("/api/workbench/changes")
async def changes(folder: str = FOLDER, scope: str = "working", thread: str = "", ctx: AppContext = CTX):
    path = await folder_of(ctx, folder)
    return private(await answer(ctx, workbench.changes, path, *await _scope(ctx, scope, thread)))


@router.get("/api/workbench/patch")
async def patch(folder: str = FOLDER, path: str = PATH, scope: str = "working", thread: str = "",
                ctx: AppContext = CTX):
    where = await folder_of(ctx, folder)
    return private(await answer(ctx, workbench.patch, where, path, *await _scope(ctx, scope, thread)))


@router.get("/api/workbench/files")
async def files(folder: str = FOLDER, path: str = PATH, ctx: AppContext = CTX):
    where = await folder_of(ctx, folder)
    return private(await answer(ctx, workbench.list_dir, where, path))


@router.get("/api/workbench/search")
async def search(folder: str = FOLDER, q: str = Query("", max_length=200), ctx: AppContext = CTX):
    where = await folder_of(ctx, folder)
    return private({"files": await answer(ctx, names.search, where, q)})


@router.get("/api/workbench/file")
async def file(folder: str = FOLDER, path: str = PATH, ctx: AppContext = CTX):
    where = await folder_of(ctx, folder)
    return private(await answer(ctx, workbench.read_file, where, path))


@router.get("/api/workbench/image")
async def image(folder: str = FOLDER, path: str = PATH, ctx: AppContext = CTX):
    where = await folder_of(ctx, folder)
    target, mime = await answer(ctx, workbench.image, where, path)
    return FileResponse(target, media_type=mime, headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; sandbox"})
