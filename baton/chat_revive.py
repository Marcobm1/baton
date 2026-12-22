"""Open a saved conversation again without a page: the same agent, folder, mode, permissions and
session. For a message that waited for a usage limit (GN-140) and for a turn that a restart cut (HX-76).

Only Claude Code and Codex keep a session that can be taken up again.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from . import chat_files

RESUMABLE = ("claude-code", "codex")


class CannotRevive(RuntimeError):
    """It does not open. `soon`: something is still starting (Docker, after the PC does): ask again."""

    def __init__(self, why: str, *, soon: bool = False):
        super().__init__(why)
        self.why, self.soon = why, soon


def revive(ctx: Any, thread: dict[str, Any], *, open_web: bool = False, fast: bool = False, fresh: bool = False) -> Any:
    """The conversation of `thread`, live. `fresh`: with a new session, when it never got one."""
    from .agent_chat import ChatError
    from .chat_settings import SettingsError
    from .routes.chat import _attach_thread, _set_asks

    agent, session = thread["agent"], "" if fresh else str(thread.get("session_id") or "")
    if agent not in RESUMABLE or not (session or fresh):
        raise CannotRevive("session")
    if session and ctx.agent_chats.session(agent, session) is None:
        raise CannotRevive("session")
    folder = next((f for f in ctx.chat_folders() if f["key"] == thread["folder_key"]), None)
    if folder is None or (thread["mode"] == "full" and folder.get("kind") == "folder"):
        raise CannotRevive("folder")
    path = Path(os.path.realpath(folder["path"]))
    # A session saved on this computer resumes only there, and so does a work folder (GN-178).
    mode = ctx.agent_chats.resolve_mode(agent, thread["mode"], work_folder=folder.get("kind") == "folder", resume_id=session)
    if mode == "full" and ctx.agent_chats.sandbox_setup(agent) or mode == "confirm" and ctx.agent_chats.confirm_setup(agent, thread["model"]):
        raise CannotRevive("container", soon=True)
    if mode != "host":                      # GN-235: what its git config runs, before a confined agent has the folder
        ctx.git_lines.learn(path)
    try:
        chat = ctx.agent_chats.create(
            path, folder["label"], thread["model"], thread["effort"], mode, agent, folder_key=folder["key"],
            resume_id=session, open_web=open_web, earlier=chat_files.folders_of(thread["messages"]))
    except ChatError as exc:
        raise CannotRevive(exc.key) from exc
    _attach_thread(chat, thread["id"])
    chat._notes_folder = (folder["key"], folder["label"])
    chat._notes_sent = True                 # the conversation already had its start
    if hasattr(chat, "restore_plan"):
        chat.restore_plan(thread.get("plan"))
    _set_asks(ctx, chat, thread, "")
    if fast:
        try:
            chat.change_speed(True)
        except SettingsError:
            pass                            # it goes on at its usual speed
    return chat
