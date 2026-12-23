"""HX-110: how a look of a helper begins (`baton/aide_looks.py`), pressed on its page or at one of its times.

What is open in its repository is read here and goes in what it is asked: in its container it cannot ask GitHub.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from pathlib import Path
from typing import Any

from .. import aide_looks, aides
from ..agent_chat import ChatError
from ..aides import Aide, AideError
from ..chat_history import MAX_LISTED
from ..pulls import PullError
from . import chat as chats
from .deps import AppContext
from .outside import CLOSED_FOLDERS

_log = logging.getLogger(__name__)
MOST_OPEN, MOST_WORK = 20, 12


async def _github(ctx: AppContext, repo: str) -> list[dict[str, Any]] | None:
    """What is open there, what moved last first; None when GitHub does not say."""
    try:
        pulls, issues = await asyncio.gather(*(ctx.pulls.list(kind, repo=repo) for kind in ("pr", "issue")))
    except PullError as exc:
        _log.info("A helper looks around without GitHub (%s)", exc.key)
        return None
    return [*pulls["items"][:MOST_OPEN], *issues["items"][:MOST_OPEN]]


def _work(ctx: AppContext, aide: Aide) -> list[tuple[str, str]]:
    now = time.time()
    rows = [r for r in chats._list_threads(ctx, limit=MAX_LISTED, snoozed=None, done=None, aided=True) if r["aide_id"] == aide.id and r["title"]]
    return [(" ".join(r["title"].split())[:120], aides.stands(r, now)) for r in sorted(rows, key=lambda r: -r["updated_at"])[:MOST_WORK]]


async def begin(ctx: AppContext, aide_id: str, *, focus: str = "", here: bool = False, alone: bool = False) -> None:
    """Open its session and ask it. `here`: on this computer, because he said so when its container was not ready. `alone`: at one of its times."""
    data = ctx.settings.data_dir
    aide = await asyncio.to_thread(aides.get, data, aide_id)
    if aide is None:
        raise AideError("gone", 404)
    if aide.agent not in aide_looks.READERS:
        raise AideError("reader")
    folder = await chats._chat_folder(ctx, aide.folder_key)
    if folder is None or folder.get("kind") in CLOSED_FOLDERS:
        raise AideError("folder")
    look = await asyncio.to_thread(ctx.looks.reserve, aide, alone)
    chat = None
    try:
        mode = "host" if here else "confirm"
        if not here and await asyncio.to_thread(ctx.agent_chats.confirm_setup, aide.agent, aide.model):
            raise AideError("place", 403)       # never on this computer instead, without his word
        github = await _github(ctx, aide.repo) if aide.repo else []
        memory, work, kept = await asyncio.gather(asyncio.to_thread(ctx.notes.read, aide.scope), asyncio.to_thread(_work, ctx, aide), asyncio.to_thread(aide_looks.remembered, data, aide.id))
        text = aide_looks.prompt(aide, memory, focus=focus, github=github, work=work, kept=kept)
        path = Path(os.path.realpath(folder["path"]))
        if mode != "host":
            await asyncio.to_thread(ctx.git_lines.learn, path)
        chat = await asyncio.to_thread(ctx.agent_chats.create, path, folder["label"], aide.model, aide.effort or "default", mode, aide.agent, folder_key=folder["key"], aside=True)
        chat._notes_sent = True                 # `prompt` is all it gets
        await asyncio.to_thread(chat.submit, text)
    except BaseException as exc:
        if chat is not None:
            await asyncio.to_thread(ctx.agent_chats.close, chat.id)
        await asyncio.to_thread(ctx.looks.drop, aide.id, look)
        if isinstance(exc, ChatError):
            raise chats._agent_error(ctx, exc, chats._start_status(exc)) from exc
        raise
    await asyncio.to_thread(ctx.looks.opened, look, chat)
