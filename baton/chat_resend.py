"""GN-140: "send at reset" survives a Huo restart.

GN-116's timer lives on the open conversation, so a restart (every self-update after a
merge) lost it. Now the pending send is also kept in SQLite (`chat_resends`, one row per
saved thread). While Baton stays up the in-memory timer does the sending, as before, and
forgets the row when it ends. After a restart nothing holds a timer, so the once-a-minute
tick calls `run_due`: for each row whose reset (plus the margin) has passed it

  * drops it if the owner wrote in that thread since (the message would be a surprise);
  * otherwise resumes the chat from the thread's saved CLI session (Claude Code, Codex)
    and sends the message, saving it in the thread like any other;
  * drops it when the chat cannot resume (OpenCode and Gemini sessions do not survive,
    the session or folder is gone, the agent will not start). The usage-limit card is
    still in the thread, so the owner sees it again and decides.

A row is deleted before anything is sent, so a message goes out at most once.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

from . import chat_limit, db

_log = logging.getLogger(__name__)

RESUMABLE = ("claude-code", "codex")


def _user_turns(thread: dict | None) -> int:
    return sum(1 for m in (thread or {}).get("messages", []) if m.get("role") == "user")


def save(ctx: Any, thread_id: str, chat: Any, at: float) -> bool:
    """Keep the send that `chat_limit.schedule` just set up. False when there is nothing to keep."""
    last = chat_limit.last_message(chat)
    if last is None or not thread_id:
        return False
    users = _user_turns(ctx.chat_history.get_thread(thread_id))
    return db.save_chat_resend(ctx.settings.data_dir, thread_id, at, last[0], last[1], users)


def run_due(ctx: Any, now: float | None = None) -> list[tuple[str, str]]:
    """Handle every saved send whose time has come. Returns (thread id, outcome) pairs:
    "sent", "skipped" (the owner wrote since), "dropped" (could not resume) or "failed"."""
    now = time.time() if now is None else now
    out: list[tuple[str, str]] = []
    for row in db.list_chat_resends(ctx.settings.data_dir):
        tid = row["thread_id"]
        if now < row["send_at"] + chat_limit.SEND_MARGIN_S:
            continue
        live = ctx.agent_chats.for_thread(tid)
        if live is not None and getattr(live, "resend_at", None):
            continue                      # the live conversation's own timer will send it
        if not db.claim_chat_resend(ctx.settings.data_dir, tid):
            continue                      # someone else took it
        if live is not None:
            out.append((tid, "dropped"))  # a live chat without a timer: the owner took over
            continue
        try:
            out.append((tid, _resume_and_send(ctx, tid, row)))
        except Exception as exc:  # one broken thread must not stop the others
            _log.warning("Could not send a saved message after a usage limit (%s)", type(exc).__name__)
            out.append((tid, "failed"))
    return out


def resume(ctx: Any, thread: dict) -> Any | None:
    """The conversation of a saved thread, open again on its CLI session with what it was allowed, or None."""
    from .agent_chat import ChatError
    from .routes.chat import _attach_thread

    session = thread.get("session_id") or ""
    if thread["agent"] not in RESUMABLE or not session:
        return None
    folder = next((f for f in ctx.chat_folders() if f["key"] == thread["folder_key"]), None)
    if folder is None or (thread["mode"] == "full" and folder.get("kind") == "folder"):
        return None
    path = Path(os.path.realpath(folder["path"]))
    # A session saved on this computer resumes only there, and so does a work folder (GN-178).
    mode = ctx.agent_chats.resolve_mode(
        thread["agent"], thread["mode"], work_folder=folder.get("kind") == "folder", resume_id=session)
    try:
        chat = ctx.agent_chats.create(
            path, folder["label"], thread["model"], thread["effort"], mode, thread["agent"],
            folder_key=folder["key"], resume_id=session,
        )
    except ChatError as exc:
        _log.info("A saved conversation could not be resumed (%s)", exc.key)
        return None
    _attach_thread(chat, thread["id"])
    chat._notes_folder = (folder["key"], folder["label"])
    chat._notes_sent = True               # the conversation already had its start
    if hasattr(chat, "restore_plan"):
        chat.restore_plan(thread.get("plan"))
    return chat


def _resume_and_send(ctx: Any, tid: str, row: dict) -> str:
    thread = ctx.chat_history.get_thread(tid)
    if thread is None or _user_turns(thread) != row["users"]:
        return "skipped"                  # gone, or the owner wrote since
    chat = resume(ctx, thread)
    if chat is None or chat.submit(row["text"], note=row["note"], flags={"resent": True}) != "started":
        return "dropped"
    ctx.chat_history.append_message(tid, "user", row["note"])
    chat.emit("resend", state="sent")
    return "sent"
