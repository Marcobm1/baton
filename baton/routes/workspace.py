"""Authenticated daily workspace. Streams contain invalidations only."""
from __future__ import annotations

import asyncio
import hashlib
import re
import time
from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .. import chat_approvals, db
from ..task_queue import ordered_queue
from ..auth import COOKIE_NAME, verify_session_token
from .deps import CTX, AppContext

router = APIRouter()
PRIVATE = {"Cache-Control": "private, no-store"}
RETENTION_MS = 30 * 86400 * 1000


class Mark(BaseModel):
    key: str = Field(min_length=1, max_length=256)
    action: Literal["seen", "unseen", "hour", "tonight", "tomorrow", "change", "dismiss", "wake"]
    until: int = Field(default=0, ge=0, le=2**53 - 1)


def save_marks(folder, changes):
    now = int(time.time() * 1000)
    with db.connect(folder) as conn:
        conn.execute("DELETE FROM workspace_marks WHERE changed_ms < ?", (now - RETENTION_MS,))
        for item in changes:
            key = hashlib.sha256(item.key.encode()).hexdigest()
            if item.action == "seen":
                conn.execute("""INSERT INTO workspace_marks(key,seen,changed_ms) VALUES(?,1,?)
                    ON CONFLICT(key) DO UPDATE SET seen=1,changed_ms=excluded.changed_ms""", (key, now))
            elif item.action == "unseen":   # TL-12: Undo after "Mark all seen"
                conn.execute("UPDATE workspace_marks SET seen=0,changed_ms=? WHERE key=?", (now, key))
            else:
                how = None if item.action == "wake" else item.action
                until = min(item.until, now + RETENTION_MS)
                conn.execute("""INSERT INTO workspace_marks(key,how,until_ms,changed_ms) VALUES(?,?,?,?)
                    ON CONFLICT(key) DO UPDATE SET how=excluded.how,until_ms=excluded.until_ms,
                    changed_ms=excluded.changed_ms""", (key, how, until, now))
        conn.execute("""INSERT INTO meta(key,value) VALUES ('workspace_marks','1')
                     ON CONFLICT(key) DO UPDATE SET value=CAST(value AS INTEGER)+1""")


@router.post("/api/workspace/marks")
async def mark(request: Request, changes: list[Mark], ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("X-CSRF-Token", ""))
    if not 0 < len(changes) <= 100:
        return JSONResponse({"error": "Invalid batch length"}, status_code=422)
    await asyncio.to_thread(save_marks, ctx.store.dir, changes)
    return JSONResponse({"ok": True}, headers=PRIVATE)


@router.get("/api/workspace/marks")
def marks(ctx: AppContext = CTX):
    now = int(time.time() * 1000)
    with db.connect(ctx.store.dir) as conn:
        rows = conn.execute("""SELECT * FROM workspace_marks WHERE changed_ms >= ?
            ORDER BY changed_ms DESC LIMIT 2000""", (now - RETENTION_MS,))
        return JSONResponse({row["key"]: dict(row) for row in rows}, headers=PRIVATE)


@router.get("/api/workspace/activity")
def activity(since: int = Query(0, ge=0, le=2**40), repo: str = Query("", max_length=256),
             ctx: AppContext = CTX):
    now = int(time.time())
    since = min(since, now)
    where = "finished_at >= ? AND finished_at < ? AND status NOT IN ('running','queued')"
    args = [since, now]
    if repo:
        where += " AND repo = ? COLLATE NOCASE"
        args.append(repo)
    with db.connect(ctx.store.dir) as conn:
        conn.execute("BEGIN")
        counts = dict(conn.execute(f"SELECT status, COUNT(*) FROM tasks WHERE {where} GROUP BY status", args))
        rows = conn.execute(f"""SELECT id,title,repo,agent,status,finished_at,merged FROM tasks
            WHERE {where} ORDER BY finished_at DESC, rowid DESC LIMIT 80""", args).fetchall()
    return JSONResponse({"now": now, "since": since, "counts": counts, "items": [dict(r) for r in rows]},
                        headers=PRIVATE)


def revisions(folder):
    with db.connect(folder) as conn:
        found = dict(conn.execute("SELECT key,value FROM meta WHERE key IN ('workspace_tasks','workspace_marks')"))
        # HX-57: what the list of conversations shows. Small enough to look at each time.
        found["chats"] = tuple(conn.execute("""SELECT COUNT(*), MAX(updated_at), TOTAL(pinned_at), TOTAL(archived_at), TOTAL(failed),
            TOTAL(LENGTH(title)), TOTAL(UNICODE(title)), TOTAL(snoozed_until), TOTAL(snoozed_until BETWEEN 1 AND ?) FROM chat_threads""",
            (time.time(),)).fetchone())
        return found


@router.get("/api/workspace/events")
async def events(request: Request, ctx: AppContext = CTX):
    # Only invalidations cross the stream. Each tab reads data with its own session.
    async def stream():
        previous = None
        ping = 0
        while not await request.is_disconnected():
            if ctx.auth_enabled and not verify_session_token(
                    request.cookies.get(COOKIE_NAME), ctx.access_key, generation=ctx.session_generation):
                return
            revision = await asyncio.to_thread(revisions, ctx.store.dir)
            chats = ctx.agent_chats.open_chats()
            approvals = tuple((x["chat_id"], x["id"]) for x in chat_approvals.pending(chats))
            current = (revision.get("workspace_tasks"), revision.get("workspace_marks"), approvals,
                       (revision["chats"], tuple((c.id, bool(c.busy)) for c in chats), approvals))
            now = time.monotonic()
            if previous is None:
                yield "data: ready\n\n"
            else:
                for name, old, new in zip(("tasks", "marks", "approvals", "chats"), previous, current, strict=True):
                    if old != new:
                        yield f"data: {name}\n\n"
                if now >= ping:
                    yield "data: pulse\n\n"
            previous = current
            if now >= ping:
                ping = now + 12
            await asyncio.sleep(0.65)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={**PRIVATE, "X-Accel-Buffering": "no"})


class QueuePreview(BaseModel):
    repo: str = Field(max_length=256)
    files: list[str] = Field(default_factory=list, max_length=80)


@router.post("/api/workspace/queue")
def queue_preview(request: Request, preview: QueuePreview, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("X-CSRF-Token", ""))
    with db.connect(ctx.store.dir) as conn:
        from ..task_store import _task_from_row
        active = [_task_from_row(row) for row in conn.execute(
            "SELECT * FROM tasks WHERE where_kind='local' AND status IN ('queued','running') "
            "ORDER BY created_at DESC")]
    running = [t for t in active if t.status == "running"]
    wanted = {name.casefold() for name in preview.files if 0 < len(name) <= 200}
    rows = []
    for task in running + ordered_queue(active):
        if task.repo.casefold() != preview.repo.casefold():
            continue
        mentions = set(re.findall(r"[\w.-]+\.[a-z0-9]{1,10}\b", (task.title + " " + task.details).casefold()))
        rows.append({"title": task.title, "id": task.id, "status": task.status, "agent": task.agent,
                     "after": task.predecessor_runs, "scheduled": task.start_after,
                     "overlap": sorted(wanted & mentions)})
    return JSONResponse({"running": len(running), "capacity": ctx.runner.max_parallel, "rows": rows}, headers=PRIVATE)


class Transfer(BaseModel):
    thread: str = Field(min_length=1, max_length=150)
    action: Literal["put", "take", "clear"]
    body: str = Field(default="", max_length=20000)


@router.post("/api/workspace/draft")
async def transfer(request: Request, change: Transfer, ctx: AppContext = CTX):
    """Explicit, one-use device transfer. No draft is persisted by this endpoint."""
    ctx.check_post(request, request.headers.get("X-CSRF-Token", ""))
    with db.connect(ctx.store.dir) as conn:
        if not conn.execute("SELECT 1 FROM chat_threads WHERE id=?", (change.thread,)).fetchone():
            return JSONResponse({"error": "Thread unavailable"}, status_code=404, headers=PRIVATE)
    state = request.app.state
    if not hasattr(state, "workspace_drafts"):
        state.workspace_drafts = {}
    drafts = state.workspace_drafts
    key = (ctx.session_generation, change.thread)
    if change.action == "put":
        if not change.body.strip() or len(drafts) >= 50:
            return JSONResponse({"error": "Unavailable"}, status_code=422, headers=PRIVATE)
        if key in drafts:
            return JSONResponse({"error": "Already shared"}, status_code=409, headers=PRIVATE)
        handle = asyncio.get_running_loop().call_later(600, drafts.pop, key, None)
        drafts[key] = (handle, change.body)
        return JSONResponse({"ok": True}, headers=PRIVATE)
    handle, text = drafts.pop(key, (None, ""))
    if handle:
        handle.cancel()
    return JSONResponse({"body": text if change.action == "take" else ""}, headers=PRIVATE)
