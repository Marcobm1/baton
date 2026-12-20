"""Notes that carry over between conversations: the page to read and save them (CH-09)."""

from __future__ import annotations

import asyncio
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from ..chat_notes import GLOBAL, MAX_NOTE_CHARS, NoteError
from . import shift_left as shift_left_routes
from .deps import CTX, AppContext

router = APIRouter()


def _folder(ctx: AppContext, key: str) -> dict | None:
    """A folder the chat may work in, by its key. A note is never filed under anything else."""
    return next((f for f in ctx.chat_folders() if f["key"] == key), None) if key else None


def _note_error(ctx: AppContext, exc: NoteError) -> str:
    text = ctx.t.get("notes_err_" + exc.key, exc.key)
    return text.replace("%s", exc.detail) if exc.detail else text


@router.get("/notes", response_class=HTMLResponse)
async def notes_page(request: Request, folder: str = "", error: str = "", saved: str = "", ctx: AppContext = CTX):
    folders = await asyncio.to_thread(ctx.chat_folders)
    chosen = next((f for f in folders if f["key"] == folder), None)
    everywhere = await asyncio.to_thread(ctx.notes.read, GLOBAL)
    here = await asyncio.to_thread(ctx.notes.read, chosen["key"]) if chosen else None
    return ctx.page(
        request, "notes.html", "chat", folders=folders, chosen=chosen, everywhere=everywhere, here=here,
        limit=MAX_NOTE_CHARS, error=error[:300], saved=saved in (GLOBAL, "project"),
        global_path=ctx.notes.path(GLOBAL), here_path=ctx.notes.path(chosen["key"]) if chosen else None,
        shift_lefts=await asyncio.to_thread(shift_left_routes.recent, ctx),
        sl_js=shift_left_routes.strings(ctx.t),
    )


@router.post("/notes/save")
async def notes_save(
    request: Request,
    scope: Literal["global", "project"] = Form(...),
    folder: str = Form(""),
    text: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    """The owner pressed Save: this, and accepting a proposal, are the only ways a note is written."""
    ctx.check_post(request, csrf)
    chosen = _folder(ctx, folder)
    if scope == "project" and chosen is None:
        raise HTTPException(400, "Unknown folder")
    back = f"/notes?folder={quote(folder)}" if chosen else "/notes"
    sep = "&" if "?" in back else "?"
    try:
        await asyncio.to_thread(ctx.notes.save, chosen["key"] if scope == "project" else GLOBAL, text)
    except NoteError as exc:
        return RedirectResponse(f"{back}{sep}error={quote(_note_error(ctx, exc))}", status_code=303)
    return RedirectResponse(f"{back}{sep}saved={scope}", status_code=303)


@router.get("/api/chat-notes")
async def chat_notes(folder: str = "", ctx: AppContext = CTX):
    """What the chat page shows on its Notes chip, and what a new conversation would start with."""
    chosen = _folder(ctx, folder)
    summary = await asyncio.to_thread(
        ctx.notes.summary, chosen["key"] if chosen else "", chosen["label"] if chosen else "")
    return JSONResponse(summary)


@router.post("/api/chat-notes/append")
async def chat_notes_append(request: Request, ctx: AppContext = CTX):
    """The owner accepted a note an agent proposed (after reading, and perhaps editing, it)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or body.get("scope") not in ("global", "project"):
        raise HTTPException(400, "A scope and a text are needed.")
    chosen = _folder(ctx, str(body.get("folder") or ""))
    if body["scope"] == "project" and chosen is None:
        raise HTTPException(400, "Unknown folder")
    try:
        await asyncio.to_thread(ctx.notes.append, chosen["key"] if body["scope"] == "project" else GLOBAL,
                                body.get("text"))
    except NoteError as exc:
        raise HTTPException(409 if exc.key == "review_first" else 400, _note_error(ctx, exc)) from exc
    if body.get("shift_left"):
        # SL: the note came from a `SHIFT-LEFT: nota` line; its entry is now applied.
        await asyncio.to_thread(shift_left_routes.note_kept, ctx, str(body["shift_left"]), str(body.get("text") or ""))
    summary = await asyncio.to_thread(
        ctx.notes.summary, chosen["key"] if chosen else "", chosen["label"] if chosen else "")
    return JSONResponse(summary)
