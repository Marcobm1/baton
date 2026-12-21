"""Shift left (SL): the cards of the SHIFT-LEFT lines, and the owner's Apply and Discard.

Huo's server is the only writer of a global rule, and only on the owner's
click (`shift_left.apply`). The agent never gets a route or a tool for it.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import shift_left
from ..shift_left import APPLIED, DISCARDED, PROPOSED, ShiftLeftError
from .deps import CTX, AppContext

log = logging.getLogger(__name__)

router = APIRouter()

META = "shift-left"     # chat message meta "shift-left:<id>", where its card is drawn


def strings(t: dict[str, str]) -> dict[str, str]:
    """What shift-left.js needs: the cards' words and the button's fixed message."""
    out = {k: v for k, v in t.items() if k.startswith("sl_")}
    out["notes_keep_global"] = t["notes_keep_global"]
    out.update(sl_request=shift_left.REQUEST, sl_correction=shift_left.CORRECTION)
    return out


def error_text(ctx: AppContext, exc: ShiftLeftError) -> str:
    text = ctx.t.get("sl_err_" + exc.key, exc.key)
    return text.replace("%s", exc.detail) if "%s" in text else text


def answered(ctx: AppContext, chat: Any, text: str) -> list[dict[str, Any]]:
    """A chat's turn ended with `text`: keep its SHIFT-LEFT lines and tell the page.

    Runs on the chat's own thread (`worker_requests.attach`). Nothing is written to
    any instruction file here: a line is only a proposal until the owner clicks."""
    tid = str(getattr(chat, "_thread_id", "") or "")
    if not tid or getattr(chat, "agent", "") == "local" or getattr(chat, "read_only", False):
        return []
    found = shift_left.parse(text)
    if not found:
        return []
    rows = ctx.shift_left.record(found, source="chat", ref=tid, agent=str(getattr(chat, "agent", "") or ""),
                                 title=str(getattr(chat, "title", "") or ""),
                                 folder=str(getattr(chat, "folder_key", "") or ""))
    for row in rows:
        chat.emit("shift_left", id=row["id"], level=row["level"], rule=row["rule"])
    return rows


def _link(ctx: AppContext, entry: dict[str, Any]) -> dict[str, str]:
    """Where the line came from: the chat, or the task with its pull request or branch."""
    ref = str(entry.get("ref") or "")
    if entry.get("source") == "task":
        task = ctx.store.get(ref)
        out = {"href": f"/tasks/{quote(ref)}", "label": (task.title if task else "") or ref}
        if task is not None and task.pr_url:
            out["pr"] = task.pr_url
        elif task is not None and task.branch:
            out["branch"] = task.branch
        return out
    return {"href": f"/chat?agent={quote(str(entry.get('agent') or ''))}&thread={quote(ref)}",
            "label": str(entry.get("title") or "")}


def view(ctx: AppContext, entry: dict[str, Any], *, rule: str = "", target: str = "") -> dict[str, Any]:
    """What a card shows: the entry, its origin, the earlier rule it repeats and, for a
    global proposal, the exact diff of each file (with `rule` and `target` when retouched)."""
    out = ctx.shift_left.view(entry)
    out["link"] = _link(ctx, entry)
    out["targets"] = [{"key": k, "path": "~/" + p} for k, p in shift_left.GLOBAL_FILES.items()]
    out["targets"].append({"key": shift_left.ALL, "path": shift_left.ALL})
    if entry["level"] == "global" and entry["state"] == PROPOSED:
        rule = rule or entry["rule"]
        target = target or entry["target"]
        keys = shift_left.targets(target, ctx.shift_left.home)
        out["edit"] = {"rule": rule, "target": target, "keys": keys, "files": [], "error": ""}
        if not keys:
            out["edit"]["error"] = error_text(ctx, ShiftLeftError("target"))
        else:
            try:
                out["edit"]["files"] = shift_left.preview(rule, keys, ctx.shift_left.home)
            except ShiftLeftError as exc:
                out["edit"]["error"] = error_text(ctx, exc)
            for item in out["edit"]["files"]:
                if item["error"]:
                    item["error_text"] = error_text(ctx, ShiftLeftError(item["error"], item["path"]))
    if entry.get("problem"):
        out["problem_text"] = error_text(ctx, ShiftLeftError(entry["problem"], str(shift_left.MAX_RULE)))
    return out


def _entry(ctx: AppContext, entry_id: str) -> dict[str, Any]:
    entry = ctx.shift_left.get(entry_id)
    if entry is None:
        raise HTTPException(404, "Unknown shift-left line")
    return entry


async def _body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "A JSON object is needed.")
    return body


@router.get("/api/shift-left/{entry_id}")
async def shift_left_get(entry_id: str, ctx: AppContext = CTX):
    entry = await asyncio.to_thread(_entry, ctx, entry_id)
    return JSONResponse(await asyncio.to_thread(view, ctx, entry))


@router.post("/api/shift-left/{entry_id}/preview")
async def shift_left_preview(entry_id: str, request: Request, ctx: AppContext = CTX):
    """Retouch: the diff again with the owner's text and target. Writes nothing."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _body(request)
    entry = await asyncio.to_thread(_entry, ctx, entry_id)
    return JSONResponse(await asyncio.to_thread(
        view, ctx, entry, rule=str(body.get("rule") or ""), target=str(body.get("target") or "")))


@router.post("/api/shift-left/{entry_id}/apply")
async def shift_left_apply(entry_id: str, request: Request, ctx: AppContext = CTX):
    """The owner pressed Apply on a global rule: write it, as the card showed it.

    `bases` are the hashes of the files the card's diff was made from: a file that
    changed since then is refused (409) and the card shows the new diff."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _body(request)
    entry = await asyncio.to_thread(_entry, ctx, entry_id)
    if entry["level"] != "global":
        raise HTTPException(400, error_text(ctx, ShiftLeftError("not_global")))
    if entry["state"] != PROPOSED:
        raise HTTPException(409, error_text(ctx, ShiftLeftError("decided")))
    rule = str(body.get("rule") or entry["rule"])
    target = str(body.get("target") or entry["target"])
    bases = body.get("bases") if isinstance(body.get("bases"), dict) else {}
    keys = shift_left.targets(target, ctx.shift_left.home)
    try:
        if not keys:
            raise ShiftLeftError("target")
        files = await asyncio.to_thread(shift_left.apply, rule, keys, bases, ctx.shift_left.home)
        clean = shift_left.clean_rule(rule)
        done = await asyncio.to_thread(ctx.shift_left.decide, entry_id, APPLIED, rule=clean,
                                       target=shift_left.target_label(keys), files=files)
    except ShiftLeftError as exc:
        raise HTTPException(409 if exc.key in ("changed", "decided") else 400, error_text(ctx, exc)) from exc
    log.info("Shift left: a global rule was written to %s file(s)", len(files))
    return JSONResponse(await asyncio.to_thread(view, ctx, done))


@router.post("/api/shift-left/{entry_id}/discard")
async def shift_left_discard(entry_id: str, request: Request, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    await asyncio.to_thread(_entry, ctx, entry_id)
    try:
        done = await asyncio.to_thread(ctx.shift_left.decide, entry_id, DISCARDED)
    except ShiftLeftError as exc:
        raise HTTPException(409, error_text(ctx, exc)) from exc
    return JSONResponse(await asyncio.to_thread(view, ctx, done))


def note_kept(ctx: AppContext, entry_id: str, text: str) -> None:
    """A `nota` line was kept through the note card (`/api/chat-notes/append`)."""
    entry = ctx.shift_left.get(entry_id)
    if entry is None or entry["level"] != "nota" or entry["state"] != PROPOSED:
        return
    try:
        ctx.shift_left.decide(entry_id, APPLIED, rule=" ".join(str(text or "").split())[:shift_left.MAX_RULE])
    except ShiftLeftError as exc:
        log.warning("Note kept, but its shift-left line was not marked (%s)", exc.key)


def recent(ctx: AppContext, limit: int = 40) -> list[dict[str, Any]]:
    """The newest lines first, for the list on /notes."""
    entries = ctx.shift_left.entries()[-limit:]
    titles: dict[str, str] = {}
    if any(e.get("source") == "chat" for e in entries):
        # A chat's title as it is now (it is often named after the first turn).
        titles = {t["id"]: str(t.get("title") or "") for t in ctx.chat_history.list_threads(limit=200, archived=None)}
    out = []
    for entry in reversed(entries):
        item = ctx.shift_left.view(entry)
        item["link"] = _link(ctx, entry)
        if entry.get("source") == "chat" and titles.get(entry["ref"]):
            item["link"]["label"] = titles[entry["ref"]]
        out.append(item)
    return out
