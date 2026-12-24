"""HX-128: what he writes from Telegram, into a conversation or as the first message of one with a helper.

No page asks for this: the poller does, from its own thread (`telegram_write.py`, which decides whether it may). It goes in by
the same two doors as from the page, `open_chat` and `say`, so it can do nothing that a message of his could not.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException

from .. import aides
from ..agent_chat import CHAT_AGENTS
from ..telegram_write import CHATS, HELPERS, NotSent, Place, Sent
from ..voice import VoiceError, from_ogg
from . import chat as chats
from .deps import AppContext
from .workers import _loop_call

OPENING = 150.0                 # seconds an agent may take to open: its container may start first
HOST = "host"


class Sends:
    def __init__(self, ctx: Callable[[], AppContext]) -> None:
        self._ctx = ctx                                 # the poller is made before it

    @property
    def ctx(self) -> AppContext:
        return self._ctx()

    def places(self) -> list[Place]:
        """The conversations he used last, and his helpers, who begin a new one."""
        ctx = self.ctx
        rows = [r for r in ctx.chat_history.list_threads(limit=60, snoozed=False, done=False) if r["agent"] in CHAT_AGENTS and r["mode"] != HOST]
        rows.sort(key=lambda r: r["updated_at"], reverse=True)
        found = [Place("chat:" + r["id"], r["title"] or ctx.t["chat_untitled"], (r["folder_label"] or "").rsplit("/", 1)[-1]) for r in rows[:CHATS]]
        return found + [Place("aide:" + a.id, a.name, ctx.t["tg_new"]) for a in aides.every(ctx.settings.data_dir)[:HELPERS]]

    def send(self, key: str, text: str, message_id: int) -> Sent:
        going = _loop_call(self.ctx, self._send(key, text, message_id))
        try:
            return going.result(timeout=OPENING)
        except HTTPException as exc:                    # the page's own words
            raise NotSent(str(exc.detail.get("text") if isinstance(exc.detail, dict) else exc.detail)) from exc
        except TimeoutError as exc:
            going.cancel()
            raise NotSent(self.ctx.t["tg_slow"]) from exc

    def deaf(self) -> str:
        """HX-132: what is missing on this computer to write down what he says. Said before anything is fetched."""
        state, t = self.ctx.voice.state(), self.ctx.t
        return "" if state["ready"] else t["voc_err_model" if state["server"] else "voc_err_server"]

    def hear(self, sound: bytes) -> str:
        try:
            return self.ctx.voice.write(from_ogg(sound))
        except VoiceError as exc:
            raise NotSent(self.ctx.t["voc_err_" + exc.key].format(**exc.words)) from exc

    async def _send(self, key: str, text: str, message_id: int) -> Sent:
        ctx, (kind, _, ident) = self.ctx, key.partition(":")
        chat: Any = None
        if kind == "aide":
            aide = await asyncio.to_thread(aides.get, ctx.settings.data_dir, ident)
            if aide is None:
                raise NotSent(ctx.t["hp_err_gone"])
            chat = await chats.open_chat(ctx, {"agent": aide.agent, "model": aide.model, "effort": aide.effort or "default", "folder": aide.folder_key,
                                               "mode": "full" if aide.asks == "full" else "confirm", "asks": aide.asks, "aide": aide.id})
        else:
            thread = await asyncio.to_thread(ctx.chat_history.get_thread, ident)
            if thread is None or thread["agent"] not in CHAT_AGENTS:
                raise NotSent(ctx.t["tg_chat_gone"])
            if thread["mode"] == HOST:
                raise NotSent(ctx.t["tg_host"])
            chat = ctx.agent_chats.for_thread(ident) or await chats.open_chat(ctx, {
                "agent": thread["agent"], "model": thread["model"], "effort": thread["effort"] or "default", "mode": thread["mode"], "folder": thread["folder_key"], "thread_id": ident})
        if chat.mode == HOST:                           # asked again now that it is open: that is what it really has
            raise NotSent(ctx.t["tg_host"])
        outcome = await chats.say(ctx, chat, {"text": text}, telegram=message_id)
        tid = chat._thread_id
        names = await asyncio.to_thread(ctx.chat_history.titles, [tid])
        return Sent(tid, names.get(tid) or ctx.t["chat_untitled"], outcome == "queued")
