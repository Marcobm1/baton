"""HX-128: he writes to a conversation, or to one of his helpers, from Telegram, and its answer comes back there.

The poller is the one of the buttons (`telegram_approvals.py`): Huo asks Telegram, nothing listens on the network. What he
writes becomes a message of his, so here is what holds it (docs/telegram-write.md):

- it is off until he turns it on in Settings; off, his messages are not even fetched;
- only from his own account in the private chat with the bot: never from a group, and what comes from anybody else is dropped
  without an answer and without keeping a word of it;
- it is only text he wrote, or what he said: what he forwards are the words of somebody else;
- a voice message is written down on this computer, and what it understood goes when he presses, not before (HX-132);
- it answers no permission and no question, and changes no setting. It goes in the queue, as any message of his;
- never to a conversation that works on this computer without a container;
- one that waited while Huo was away is asked about before it goes, and none goes twice.

This module keeps where each message belongs and says so; what sends it is `routes/telegram_write.py`.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from . import db
from .secret_scrub import scrub
from .voice import MAX_SECONDS

_log = logging.getLogger("baton.telegram")
TO = "t"                        # "t:<token>": the button that says for whom
STAYS = 30 * 60                 # a conversation stays the one he writes to, without choosing it again
HELD = 60 * 60                  # what he wrote waits this long for him to say for whom
LATE = 10 * 60                  # older than this when it arrives: Huo was away
AN_HOUR = 60
CHATS, HELPERS = 6, 12          # offered
KEEP = 30 * 86400               # which conversation a message was about
LONGEST = 3800                  # of an answer: Telegram takes 4096
QUIET = 3600                    # one line of log an hour for messages of others
SEEN = "👀"
LAST = "telegram_last"          # in `meta`: "<bot>:<number of the last message taken>"
MOST = 5_000_000                # bytes of a voice message: five minutes are a third of it


class NotSent(RuntimeError):
    """Why it did not go, in his language."""


@dataclass(frozen=True)
class Place:
    key: str                    # "chat:<conversation>" or "aide:<helper>"
    name: str
    where: str = ""


OTHER, DROP = Place("?", ""), Place("", "")       # two buttons that are nobody


@dataclass(frozen=True)
class Sent:
    thread_id: str
    name: str
    queued: bool = False


class Sends(Protocol):
    def places(self) -> list[Place]: ...
    def send(self, key: str, text: str, message_id: int) -> Sent: ...
    def deaf(self) -> str: ...                      # why it cannot write down a voice message, or ""
    def hear(self, sound: bytes) -> str: ...


@dataclass
class _Held:
    text: str                   # "" when he only chose whom to write to
    message_id: int
    keys: dict[str, Place]      # by token
    until: float
    shown: str = ""             # what it understood of a voice message


_OURS = re.compile(r"^```(?:worker-request|step-for-you|shift-left|huo-[a-z-]+|(?:html|svg)[ \t]+visual\b)[^\n]*\n.*?(?:^```[ \t]*$|\Z)", re.S | re.M)
_FENCE, _LINK, _HEAD = re.compile(r"^```[^\n]*\n?", re.M), re.compile(r"!?\[([^\]\n]*)\]\((https?://[^)\s]+)[^)\n]*\)"), re.compile(r"^#{1,6}[ \t]+", re.M)


def in_words(text: str, instead: str) -> str:
    """An answer without its Markdown, which Telegram shows as signs. The code stays; what only the page draws is said to be there."""
    text = _FENCE.sub("", _OURS.sub(lambda _: f"[{instead}]", text))
    text = _HEAD.sub("", _LINK.sub(lambda m: m[2] if m[1] in ("", m[2]) else f"{m[1]} ({m[2]})", text))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"\*\*|(?<!`)`(?!`)", "", text)).strip()


Post = Callable[[str, dict[str, Any]], Any]         # (method, payload) -> Telegram's answer, or None
Fetch = Callable[[str, int], bytes | None]          # (file, bytes at most) -> it, or None


class Writer:
    def __init__(self, *, data_dir: Path, bot_token: str, chat_id: str, on: Callable[[], bool], sends: Sends, words: Callable[[], Mapping[str, str]],
                 post: Post, asks: Callable[[int], bool] = lambda _id: False, fetch: Fetch = lambda _id, _most: None, clock: Callable[[], float] = time.time,
                 run: Callable[[Callable[[], None]], Any] | None = None) -> None:
        self.data_dir, self.chat_id, self.sends = Path(data_dir), (chat_id or "").strip(), sends
        self._bot = (bot_token or "").partition(":")[0]                 # its number, which is no secret
        self._on, self._words, self._post, self._asks, self._fetch, self._clock = on, words, post, asks, fetch, clock
        # One at a time and in order, and never on the poller's thread: opening a conversation takes seconds and a permission can wait.
        self._pool = None if run else ThreadPoolExecutor(max_workers=1, thread_name_prefix="telegram-write")
        self._run = run or self._pool.submit
        self._lock = threading.Lock()
        self._held: list[_Held] = []
        self._now: tuple[Place, float] | None = None
        self._times: list[float] = []
        self._told = 0.0

    # ------------------------------------------------------------ whether
    @property
    def possible(self) -> bool:
        """A private chat is the number of its owner; one of a group begins with "-", and anybody in it could write."""
        return self.chat_id.isdecimal()

    @property
    def on(self) -> bool:
        try:
            return self.possible and self._on()
        except Exception as exc:
            _log.warning("Could not read whether Telegram may write (%s)", type(exc).__name__)
            return False

    def close(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)

    def _his(self, message: dict[str, Any]) -> bool:
        chat, who = message.get("chat"), message.get("from")
        return isinstance(chat, dict) and isinstance(who, dict) and str(chat.get("id")) == self.chat_id == str(who.get("id")) and chat.get("type") == "private" and not who.get("is_bot")

    def _first_time(self, message_id: int) -> bool:
        """Kept before anything is done with it: after a restart Telegram gives the last ones again."""
        bot, _, last = db.meta_value(self.data_dir, LAST).partition(":")
        if bot == self._bot and last.isdecimal() and message_id <= int(last):
            return False
        db.set_meta_value(self.data_dir, LAST, f"{self._bot}:{message_id}")
        return True

    # ------------------------------------------------------------ what he writes
    def take(self, message: dict[str, Any]) -> None:
        if not self.on:
            return
        if not self._his(message):
            if self._clock() - self._told > QUIET:
                self._told = self._clock()
                _log.warning("A message to the Telegram bot that is not from its owner was dropped")
            return
        ident = message.get("message_id")
        if not isinstance(ident, int) or not self._first_time(ident):
            return
        try:
            self._taken(message, ident)
        except Exception as exc:                # it will not come again: he has to know
            _log.warning("A message from Telegram could not be handled (%s)", type(exc).__name__)
            self._say(self._words()["tg_failed"], ident)

    def _taken(self, message: dict[str, Any], ident: int) -> None:
        t, text = self._words(), message.get("text")
        if any(message.get(k) for k in ("forward_origin", "forward_from", "forward_from_chat", "forward_sender_name", "forward_date", "via_bot")):
            return self._say(t["tg_forwarded"], ident)
        voice, text = message.get("voice"), text.strip() if isinstance(text, str) else ""
        if not text and not isinstance(voice, dict):
            return self._say(t["tg_only_text"], ident)
        if text.startswith("/"):                # the commands of the bot, never one of an agent
            return self._ask("", ident, t["tg_whom"]) if text.split()[0].partition("@")[0] == "/chats" else self._say(t["tg_help"], ident)
        answers = message.get("reply_to_message")
        about = answers.get("message_id") if isinstance(answers, dict) else None
        if isinstance(about, int) and self._asks(about):
            return self._say(t["tg_use_buttons"], ident)
        late = self._clock() - float(message.get("date") or 0) > LATE
        place = None if late else self._about(about) if isinstance(about, int) else self._current()
        if not text:
            return self._listen(voice, place, ident, t["tg_late" if late else "tg_whom"])
        if late:
            return self._ask(text, ident, t["tg_late"])
        if place is None:
            return self._ask(text, ident, t["tg_whom"])
        self._go(place, text, ident)

    def _current(self) -> Place | None:
        with self._lock:
            return self._now[0] if self._now and self._clock() - self._now[1] < STAYS else None

    def _about(self, message_id: int) -> Place | None:
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT m.thread_id, t.title FROM telegram_messages m JOIN chat_threads t ON t.id = m.thread_id WHERE m.bot = ? AND m.message_id = ?",
                               (self._bot, message_id)).fetchone()
        return Place("chat:" + row["thread_id"], row["title"] or "") if row else None

    def remember(self, message_id: int, thread_id: str) -> None:
        """A message of this chat is about a conversation: what he answers to it goes there."""
        if not thread_id or not self.possible:
            return
        try:
            now = self._clock()
            with db.connect(self.data_dir) as conn:
                conn.execute("DELETE FROM telegram_messages WHERE at < ?", (now - KEEP,))
                conn.execute("INSERT OR REPLACE INTO telegram_messages (bot, message_id, thread_id, at) SELECT ?, ?, id, ? FROM chat_threads WHERE id = ?",
                             (self._bot, int(message_id), now, thread_id))
        except Exception as exc:
            _log.warning("Could not keep what a Telegram message is about (%s)", type(exc).__name__)

    # ------------------------------------------------------------ what he says (HX-132)
    def _listen(self, voice: dict[str, Any], place: Place | None, ident: int, question: str) -> None:
        t = self._words()
        if why := self.sends.deaf():
            return self._say(why, ident)
        if int(voice.get("duration") or 0) > MAX_SECONDS or int(voice.get("file_size") or 0) > MOST:
            return self._say(t["voc_err_long"].format(n=MAX_SECONDS // 60), ident)
        if self._room(ident):
            self._run(lambda: self._heard(str(voice.get("file_id") or ""), place, ident, question))

    def _heard(self, file_id: str, place: Place | None, ident: int, question: str) -> None:
        """Got, written down here, and shown to him. A word heard wrong would give work to an agent, so it waits for his press."""
        t = self._words()
        if not self.on:
            return
        self._post("sendChatAction", {"chat_id": self.chat_id, "action": "typing"})
        try:
            sound = self._fetch(file_id, MOST)
            text = self.sends.hear(sound).lstrip("/ ") if sound else ""         # a "/" would be a command of the agent
            if not self.on:
                return
            if not text:
                return self._say(t["tg_no_voice" if not sound else "tg_no_speech"], ident)
            *before, last = [text[at:at + LONGEST - 300] for at in range(0, len(text), LONGEST - 300)]
            for piece in before:
                self._say(piece, ident)
            self._ask(text, ident, "" if place else question, places=[place, OTHER] if place else None, shown=f"🎙 {last}")
        except NotSent as exc:
            self._say(str(exc), ident)
        except Exception as exc:
            _log.warning("A voice message from Telegram could not be handled (%s)", type(exc).__name__)
            self._say(t["tg_failed"], ident)

    # ------------------------------------------------------------ for whom
    def _ask(self, text: str, message_id: int, question: str, *, places: list[Place] | None = None, shown: str = "") -> None:
        places = places or self.sends.places()
        if not places:
            return self._say("\n\n".join(filter(None, (shown, self._words()["tg_nobody"]))), message_id)
        rows = self._hold(_Held(text, message_id, {}, 0, shown), places)
        self._post("sendMessage", self._payload("\n\n".join(filter(None, (shown, question))), message_id) | {"reply_markup": {"inline_keyboard": rows}})

    def _hold(self, held: _Held, places: list[Place]) -> list[list[dict[str, str]]]:
        """It waits for one of these buttons. Under a voice message there is one more, to leave it."""
        t, sure = self._words(), OTHER in places
        held.keys = {secrets.token_urlsafe(16): place for place in (*places, *([DROP] if held.shown else []))}
        with self._lock:
            now = self._clock()
            held.until = now + HELD
            self._held = [h for h in self._held if h.until > now][-19:] + [held]

        def label(place: Place) -> str:
            if place in (OTHER, DROP):
                return t["tg_other" if place is OTHER else "tg_drop"]
            return t["tg_send"].format(name=place.name or t["chat_untitled"]) if sure else " · ".join(filter(None, (place.name, place.where)))
        return [[{"text": label(place)[:60], "callback_data": f"{TO}:{token}"}] for token, place in held.keys.items()]

    def press(self, query: dict[str, Any]) -> None:
        """He says for whom. The poller looked at who presses already."""
        token, t = str(query.get("data") or "").partition(":")[2], self._words()
        with self._lock:
            held = next((h for h in self._held if token in h.keys and h.until > self._clock()), None)
            if held is not None:
                self._held.remove(held)
        self._post("answerCallbackQuery", {"callback_query_id": str(query.get("id") or ""), "text": "" if held and self.on else t["tg_gone"]})
        message = query.get("message") if isinstance(query.get("message"), dict) else {}
        where = {"chat_id": self.chat_id, "message_id": message.get("message_id")}
        place = held.keys[token] if held else None
        if place is None or place is OTHER or not self.on:
            rows = self._hold(held, self.sends.places()) if place is OTHER and self.on else []
            if where["message_id"] is not None:
                self._post("editMessageReplyMarkup", where | {"reply_markup": {"inline_keyboard": rows}})
            return
        if where["message_id"] is not None:
            now = t["tg_dropped"] if place is DROP else t["tg_to"].format(name=place.name)
            self._post("editMessageText", where | {"text": "\n\n".join(filter(None, (held.shown, now))), "reply_markup": {"inline_keyboard": []}})
        if place is DROP:
            return
        if held.text:
            return self._go(place, held.text, held.message_id, counted=bool(held.shown))
        with self._lock:
            self._now = (place, self._clock())

    # ------------------------------------------------------------ sending it
    def _room(self, message_id: int) -> bool:
        with self._lock:
            now = self._clock()
            self._times = [at for at in self._times if at > now - 3600]
            full = len(self._times) >= AN_HOUR
            if not full:
                self._times.append(now)
        if full:
            self._say(self._words()["tg_many"].format(n=AN_HOUR), message_id)
        return not full

    def _go(self, place: Place, text: str, message_id: int, *, counted: bool = False) -> None:
        if counted or self._room(message_id):           # a voice message counted when it came
            self._run(lambda: self._send(place, text, message_id))

    def _send(self, place: Place, text: str, message_id: int) -> None:
        t = self._words()
        if not self.on:                         # he turned it off while it waited its turn
            return
        try:
            sent = self.sends.send(place.key, text, message_id)
        except NotSent as exc:
            return self._say(str(exc), message_id)
        except Exception as exc:
            _log.warning("A message from Telegram did not reach its conversation (%s)", type(exc).__name__)
            return self._say(t["tg_failed"], message_id)
        _log.info("A message from Telegram went to a conversation (%s)", sent.thread_id)
        with self._lock:
            self._now = (Place("chat:" + sent.thread_id, sent.name), self._clock())
        self.remember(message_id, sent.thread_id)
        self._post("setMessageReaction", {"chat_id": self.chat_id, "message_id": message_id, "reaction": [{"type": "emoji", "emoji": SEEN}]})
        if sent.queued:
            self._say(t["tg_queued"].format(name=sent.name), message_id, thread_id=sent.thread_id)

    def answered(self, message_id: int, thread_id: str, name: str, text: str, *, failed: bool = False, row: list[dict[str, Any]] | None = None) -> None:
        """The turn that a message of his began has ended: what it says, under his message."""
        if not self.possible:
            return
        t = self._words()

        def tell() -> None:
            said = scrub(in_words(text or "", t["tg_in_huo"]))
            if len(said) > LONGEST:
                said = said[:LONGEST].rstrip() + "…\n\n" + t["tg_longer"]
            with self._lock:
                if self._now and self._now[0].key == "chat:" + thread_id:
                    self._now = (self._now[0], self._clock())
            self._say(f"{'❌' if failed else '💬'} {name or t['chat_untitled']}\n\n{said or t['tg_no_words']}", message_id, thread_id=thread_id, row=row)
        self._run(tell)

    # ------------------------------------------------------------ in words
    def _payload(self, text: str, message_id: int = 0) -> dict[str, Any]:
        about = {"reply_parameters": {"message_id": message_id, "allow_sending_without_reply": True}} if message_id else {}
        return {"chat_id": self.chat_id, "text": text, "disable_web_page_preview": True, **about}

    def _say(self, text: str, message_id: int = 0, *, thread_id: str = "", row: list[dict[str, Any]] | None = None) -> None:
        answer = self._post("sendMessage", self._payload(text, message_id) | ({"reply_markup": {"inline_keyboard": [row]}} if row else {}))
        ident = ((answer or {}).get("result") or {}).get("message_id") if isinstance(answer, dict) else None
        if thread_id and isinstance(ident, int):
            self.remember(ident, thread_id)

    def commands(self) -> list[dict[str, str]]:
        """What the menu of the bot offers while it is on."""
        return [{"command": "chats", "description": self._words()["tg_command"]}]
