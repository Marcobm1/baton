"""Allow once / Deny a chat approval from Telegram (GN-139).

The approval reminder (`Notifier.notify_permission`) carries two inline
buttons. Telegram does not call Baton: Baton asks Telegram for button presses
with outbound long polling (`getUpdates`), so no port is opened. It polls only
while a button can still be pressed.

Security rules (docs/telegram-approvals.md):
  - Only presses in `BATON_TELEGRAM_CHAT_ID` count; in a private chat the
    person pressing must be that chat's owner too. Everything else is ignored.
  - Each button carries a random token, bound to one pending permission of one
    conversation and to one answer. It expires with the permission and works
    once: using either button burns both.
  - The answer is always "allow once" or "deny". There is no "always allow".
  - The bot token never appears in a log line or an error.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx

from . import chat_approvals

_log = logging.getLogger(__name__)

POLL_SECONDS = 25            # how long Telegram holds one getUpdates call open
ERROR_PAUSE = 5.0            # wait after a failed poll before the next one
DEFAULT_TTL = 600.0          # when the permission's own expiry is unknown
MAX_TTL = 3600.0             # never longer than this, whatever the permission says
MAX_TOKENS = 200             # pending buttons kept at once (oldest dropped)
ALLOW, DENY = "a", "d"       # callback_data is "<a|d>:<token>", well under Telegram's 64 bytes

# Results of a button press.
DONE_ALLOWED, DONE_DENIED = "allowed", "denied"
IGNORED, UNKNOWN, EXPIRED, ANSWERED = "ignored", "unknown", "expired", "answered"


@dataclass
class _Grant:
    chat_id: str            # the agent conversation
    permission_id: str
    allow: bool
    expires: float
    sibling: str            # the other button's token: both go when one is used


def _mask(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


class TelegramApprovals:
    """Hands out button tokens and turns presses into `chat.answer(id, allow)`."""

    def __init__(
        self,
        *,
        bot_token: str,
        chat_id: str,
        find_chat: Callable[[str], Any],
        lang: str = "en",
        client_factory: Callable[[], httpx.Client] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.bot_token = (bot_token or "").strip()
        self.chat_id = (chat_id or "").strip()
        self.find_chat = find_chat
        self.lang = lang
        self._client_factory = client_factory or (lambda: httpx.Client(timeout=POLL_SECONDS + 15))
        self._clock = clock
        self._lock = threading.Lock()
        self._tokens: dict[str, _Grant] = {}
        self._offset = 0
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def ready(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def _api(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self.bot_token}/{method}"

    # ------------------------------------------------------------ tokens
    def buttons(self, chat_id: str, permission_id: str, expires: float | None = None) -> dict | None:
        """The inline keyboard for one pending permission, or None if it cannot have one."""
        if not (self.ready and chat_id and permission_id):
            return None
        now = self._clock()
        until = now + DEFAULT_TTL if not expires else float(expires)
        until = min(until, now + MAX_TTL)
        if until <= now:
            return None
        allow_tok, deny_tok = secrets.token_urlsafe(16), secrets.token_urlsafe(16)
        with self._lock:
            self._drop_expired(now)
            while len(self._tokens) >= MAX_TOKENS:
                self._burn(next(iter(self._tokens)))
            self._tokens[allow_tok] = _Grant(chat_id, permission_id, True, until, deny_tok)
            self._tokens[deny_tok] = _Grant(chat_id, permission_id, False, until, allow_tok)
        self._wake.set()
        es = self.lang == "es"
        return {"inline_keyboard": [[
            {"text": "✅ Permitir una vez" if es else "✅ Allow once", "callback_data": f"{ALLOW}:{allow_tok}"},
            {"text": "⛔ Denegar" if es else "⛔ Deny", "callback_data": f"{DENY}:{deny_tok}"},
        ]]}

    def _burn(self, token: str) -> _Grant | None:
        """Remove a token and its sibling (lock held)."""
        grant = self._tokens.pop(token, None)
        if grant is not None:
            self._tokens.pop(grant.sibling, None)
        return grant

    def _drop_expired(self, now: float) -> None:
        for tok in [t for t, g in self._tokens.items() if g.expires <= now]:
            self._burn(tok)

    def waiting(self) -> int:
        """How many buttons can still be pressed."""
        with self._lock:
            self._drop_expired(self._clock())
            return len(self._tokens)

    # ------------------------------------------------------------ presses
    def _from_owner(self, query: dict) -> bool:
        message = query.get("message") if isinstance(query.get("message"), dict) else {}
        chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        if str(chat.get("id", "")) != self.chat_id:
            return False
        if not self.chat_id.startswith("-"):
            # A private chat's id is its owner's user id: nobody else can press there.
            sender = query.get("from") if isinstance(query.get("from"), dict) else {}
            return str(sender.get("id", "")) == self.chat_id
        return True

    def press(self, query: dict) -> str:
        """Act on one callback query; returns what happened (one of the result constants)."""
        if not self.ready or not self._from_owner(query):
            return IGNORED
        data = str(query.get("data") or "")
        action, _, token = data.partition(":")
        if action not in (ALLOW, DENY) or not token:
            return UNKNOWN
        now = self._clock()
        with self._lock:
            grant = self._tokens.get(token)
            if grant is None or grant.allow != (action == ALLOW):
                return UNKNOWN            # replayed, made up, or the other button's token
            self._burn(token)             # single use, whatever happens next
        if grant.expires <= now:
            return EXPIRED
        chat = self.find_chat(grant.chat_id)
        if chat is None:
            return EXPIRED
        if chat.answer(grant.permission_id, grant.allow):
            return DONE_ALLOWED if grant.allow else DONE_DENIED
        state = chat_approvals.state(chat, grant.permission_id, now)
        return ANSWERED if state == chat_approvals.ANSWERED else EXPIRED

    def reply_text(self, result: str) -> str:
        es = self.lang == "es"
        return {
            DONE_ALLOWED: "Permitido una vez." if es else "Allowed once.",
            DONE_DENIED: "Denegado." if es else "Denied.",
            ANSWERED: "Ya estaba respondido." if es else "Already answered.",
            EXPIRED: "Ha caducado." if es else "It expired.",
            UNKNOWN: "Este botón ya no vale." if es else "This button no longer works.",
        }.get(result, "")

    def handle_update(self, client: httpx.Client, update: dict) -> str:
        """One update from getUpdates: answer the press and remove the buttons."""
        query = update.get("callback_query") if isinstance(update.get("callback_query"), dict) else None
        if query is None:
            return IGNORED
        result = self.press(query)
        if result == IGNORED:
            return result               # another chat: not even an acknowledgement
        self._post(client, "answerCallbackQuery",
                   {"callback_query_id": str(query.get("id") or ""), "text": self.reply_text(result)})
        message = query.get("message") if isinstance(query.get("message"), dict) else {}
        if message.get("message_id") is not None:
            # The question is settled either way: its buttons go.
            self._post(client, "editMessageReplyMarkup",
                       {"chat_id": self.chat_id, "message_id": message["message_id"],
                        "reply_markup": {"inline_keyboard": []}})
        return result

    def _post(self, client: httpx.Client, method: str, payload: dict) -> dict | None:
        try:
            resp = client.post(self._api(method), json=payload)
        except httpx.HTTPError as exc:
            _log.warning("Telegram %s failed (%s)", method, type(exc).__name__)
            return None
        if not 200 <= resp.status_code < 300:
            _log.warning("Telegram %s: HTTP %s %s", method, resp.status_code,
                         _mask(resp.text[:160], self.bot_token))
            return None
        try:
            return resp.json()
        except ValueError:
            _log.warning("Telegram %s: the answer was not JSON", method)
            return None

    def poll_once(self, client: httpx.Client, timeout: int = POLL_SECONDS) -> bool:
        """One long-poll round. False when Telegram could not be read."""
        body = self._post(client, "getUpdates", {
            "offset": self._offset, "timeout": timeout, "allowed_updates": ["callback_query"],
        })
        if body is None or not body.get("ok"):
            return False
        for update in body.get("result") or []:
            if not isinstance(update, dict):
                continue
            try:
                self._offset = max(self._offset, int(update.get("update_id", 0)) + 1)
            except (TypeError, ValueError):
                continue
            try:
                self.handle_update(client, update)
            except Exception as exc:
                _log.warning("Could not handle a Telegram button press (%s)", type(exc).__name__)
        return True

    # ------------------------------------------------------------ thread
    def start(self) -> None:
        if not self.ready or self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="telegram-approvals", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self.waiting():
                # Nothing to press: do not touch Telegram until a button is sent.
                self._wake.wait()
                self._wake.clear()
                continue
            try:
                with self._client_factory() as client:
                    while not self._stop.is_set() and self.waiting():
                        if not self.poll_once(client):
                            self._stop.wait(ERROR_PAUSE)
            except Exception as exc:
                _log.warning("Telegram approval polling stopped for a moment (%s)", type(exc).__name__)
                self._stop.wait(ERROR_PAUSE)
