"""Notes that carry over between conversations: the page to read and save them (CH-09)."""

from __future__ import annotations

import asyncio
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import aides
from ..chat_given import SKIPPABLE
from ..chat_notes import GLOBAL, MAX_NOTE_CHARS, MAX_PROFILES, NoteError, profile_name, profile_scope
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

    def profiles() -> list[dict]:
        return [{"name": name, "note": ctx.notes.read(profile_scope(name)), "path": ctx.notes.path(profile_scope(name))}
                for name in ctx.notes.profiles()]

    def origins(note) -> list[dict]:
        found = ctx.notes.origins(note) if note else []
        there = ctx.chat_history.titles([one["thread"] for one in found])
        return [{**one, "alive": one["thread"] in there} for one in found]
    return ctx.page(
        request, "notes.html", "chat", folders=folders, chosen=chosen, everywhere=everywhere, here=here,
        limit=MAX_NOTE_CHARS, error=error[:300], saved=saved in (GLOBAL, "project", "profile"),
        global_path=ctx.notes.path(GLOBAL), here_path=ctx.notes.path(chosen["key"]) if chosen else None,
        profiles=await asyncio.to_thread(profiles), max_profiles=MAX_PROFILES,
        origins={"global": await asyncio.to_thread(origins, everywhere), "project": await asyncio.to_thread(origins, here)},
        shift_lefts=await asyncio.to_thread(shift_left_routes.recent, ctx),
        sl_js=shift_left_routes.strings(ctx.t),
    )


@router.post("/notes/save")
async def notes_save(
    request: Request,
    scope: Literal["global", "project", "profile"] = Form(...),
    folder: str = Form(""),
    text: str = Form(""),
    name: str = Form(""),
    drop: str = Form(""),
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
        if scope == "profile":
            await asyncio.to_thread(_save_profile, ctx, name, text, drop == "1")
        else:
            await asyncio.to_thread(ctx.notes.save, chosen["key"] if scope == "project" else GLOBAL, text)
    except NoteError as exc:
        return RedirectResponse(f"{back}{sep}error={quote(_note_error(ctx, exc))}", status_code=303)
    return RedirectResponse(f"{back}{sep}saved={scope}" + ("#profiles" if scope == "profile" else ""), status_code=303)


def _save_profile(ctx: AppContext, name: str, text: str, drop: bool) -> None:
    """HX-06: a profile is a note he chooses for one conversation; saving it is what accepts it."""
    if drop:
        ctx.notes.drop_profile(name)
        return
    scope = profile_scope(profile_name(name))
    if not scope:
        raise NoteError("profile_name")
    if not text.strip():
        raise NoteError("empty")
    known = ctx.notes.profiles()
    if scope.split(":", 1)[1] not in known and len(known) >= MAX_PROFILES:
        raise NoteError("profile_many", str(MAX_PROFILES))
    ctx.notes.save(scope, text)


@router.get("/api/chat-notes")
async def chat_notes(folder: str = "", skip: str = "", profile: str = "", aide: str = "", ctx: AppContext = CTX):
    """What the chat page shows on its Notes chip, and what a new conversation would start with."""
    chosen = _folder(ctx, folder)
    summary = await asyncio.to_thread(
        ctx.notes.summary, chosen["key"] if chosen else "", chosen["label"] if chosen else "",
        skip=tuple(s for s in SKIPPABLE if s in skip.split(",")), profile=profile)
    return JSONResponse(summary | await asyncio.to_thread(_its_memory, ctx, await asyncio.to_thread(aides.get, ctx.settings.data_dir, aide)))


def _its_memory(ctx: AppContext, aide: aides.Aide | None) -> dict:
    """HX-108: what the helper of this conversation has kept, so that the page does not offer a line twice."""
    return {"aide": {"text": ctx.notes.read(aide.scope).text}} if aide else {}


@router.post("/api/chat-notes/append")
async def chat_notes_append(request: Request, ctx: AppContext = CTX):
    """The owner accepted a note an agent proposed (after reading, and perhaps editing, it)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or body.get("scope") not in ("global", "project", "aide"):
        raise HTTPException(400, "A scope and a text are needed.")
    chosen = _folder(ctx, str(body.get("folder") or ""))
    if body["scope"] == "project" and chosen is None:
        raise HTTPException(400, "Unknown folder")
    # HX-06: the chat it was proposed in, only if there is such a chat; the page's word is not enough.
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, str(body.get("thread") or "")) if body.get("thread") else None
    origin = {"thread": thread["id"], "agent": thread["agent"], "title": thread.get("title") or ""} if thread else None
    # HX-108: the helper is the one of that conversation, whatever the page says.
    aide = await asyncio.to_thread(aides.of, ctx.settings.data_dir, thread["id"]) if thread else None
    if body["scope"] == "aide" and aide is None:
        raise HTTPException(409, ctx.t["hp_err_gone"])
    try:
        await asyncio.to_thread(ctx.notes.append, {"project": chosen and chosen["key"], "aide": aide and aide.scope}.get(body["scope"]) or GLOBAL,
                                body.get("text"), origin)
    except NoteError as exc:
        raise HTTPException(409 if exc.key == "review_first" else 400, _note_error(ctx, exc)) from exc
    if body.get("shift_left"):
        # SL: the note came from a `SHIFT-LEFT: nota` line; its entry is now applied.
        await asyncio.to_thread(shift_left_routes.note_kept, ctx, str(body["shift_left"]), str(body.get("text") or ""))
    summary = await asyncio.to_thread(
        ctx.notes.summary, chosen["key"] if chosen else "", chosen["label"] if chosen else "")
    return JSONResponse(summary | await asyncio.to_thread(_its_memory, ctx, aide))
