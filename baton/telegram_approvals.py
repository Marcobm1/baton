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

GN-189 reuses the same poller for the Snooze buttons on machine alerts:
"1 h", "4 h" and "Until 08:00". Their tokens follow the same rules (owner's
chat only, random, single use: one press burns all three) and only ever
snooze; they live longer (`SNOOZE_TTL`) because an alert may be read hours later.

GN-202 adds Allow / Deny buttons for a task from the GitHub task inbox
("y:<token>" / "n:<token>"). Same rules: owner's chat only, random tokens
bound to one inbox item and one answer, single use (one press burns both).
They live until the inbox item expires (at most `MAX_DECISION_TTL`); the
answer goes to `on_decision(key, allow)`, which launches or refuses the task.

TL-19 closes an approval's message once it is settled. `sent` keeps Telegram's
`message_id` and text per approval; when it is answered on the page, pressed,
expired or cancelled, the message is edited: no buttons, and one line such as
"Answered on the page, 14:03" or "Allowed once, 14:03". The spent tokens are
kept a while so a late second press says it was answered.

AO-04 adds one button per option of a question a running task's agent asked
("q:<token>"). Same rules: owner's chat only, random tokens bound to one
question and one option, single use (one press burns the whole message). The
press only hands that option to `on_answer(task_id, question_id, option)`, which
writes it back to that task's outbox: it approves nothing. Free text is never
taken here. The message closes like an approval's when the question ends.

AO-07 adds Approve and Cancel under a plan a "Plan first" task waits on
("p:<token>"), bound to that task and that round of its plan: a newer plan gets new
buttons, and an old one's press is refused. A press hands the action to
`on_plan(task_id, "plan-<round>", action)`. Change needs his note, so it is only
on the task page, which the message links to.

AO-08 adds Approve and Deny under a worker a chat's agent asked for ("w:<token>"),
bound to that conversation and that request. A press hands the action to
`on_worker(thread_id, "worker-<request id>", action)`, which launches the worker Huo
suggested or denies it. Change needs his note, so it is only on the chat page.

HX-128 hands what he writes to `telegram_write.Writer`, while he has it on in Settings. Only then does it poll all the time and
ask Telegram for messages; the rest of the time they are not fetched.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx

from . import chat_approvals
from .alerts import snoozable
from .telegram_write import TO, Writer

_log = logging.getLogger(__name__)

POLL_SECONDS = 25            # how long Telegram holds one getUpdates call open
ERROR_PAUSE = 5.0            # wait after a failed poll before the next one
DEFAULT_TTL = 600.0          # when the permission's own expiry is unknown
MAX_TTL = 3600.0             # never longer than this, whatever the permission says
MAX_TOKENS = 200             # pending buttons kept at once (oldest dropped)
ALLOW, DENY = "a", "d"       # callback_data is "<a|d>:<token>", well under Telegram's 64 bytes
SNOOZE = "s"                 # "s:<token>" (GN-189)
SNOOZE_TTL = 12 * 3600.0     # an alert read the next morning can still be snoozed
MAX_SNOOZES = 150            # pending snooze buttons kept at once (oldest message dropped)
YES, NO = "y", "n"           # "y:<token>" / "n:<token>": a task inbox decision (GN-202)
MAX_DECISION_TTL = 48 * 3600.0
MAX_DECISIONS = 100          # pending inbox items with buttons (oldest dropped)
MAX_MESSAGES = MAX_TOKENS    # approval messages kept for closing (oldest dropped; TL-19)
MAX_SPENT = 2 * MAX_TOKENS   # used tokens remembered so a second press says "answered"
OPTION = "q"                 # "q:<token>": one option of a task's question (AO-04)
MAX_QUESTIONS = 50           # questions with buttons kept at once (oldest dropped)
OPTION_LABEL = 60            # characters of an option on its button
PLAN = "p"                   # "p:<token>": Approve or Cancel under a plan (AO-07)
WORKER = "w"                 # "w:<token>": Approve or Deny under a worker request (AO-08)
WORKER_TTL = 24 * 3600.0     # a request read the next morning can still be approved
GUARD = "g"                  # "g:<token>": Continue or Cancel a task agent-guard stopped (AO-14)
_FILE = re.compile(r"[\w./-]{1,200}", re.A)
_KINDS = {OPTION: "question", PLAN: "plan", WORKER: "worker", GUARD: "guard"}
TEXT_LIMIT = 4096            # Telegram's longest message

# Results of a button press.
DONE_ALLOWED, DONE_DENIED = "allowed", "denied"
IGNORED, UNKNOWN, EXPIRED, ANSWERED = "ignored", "unknown", "expired", "answered"
SNOOZED, FAILED = "snoozed", "failed"
DECIDED = "decided"
ANSWERED_HERE = "answered_here"     # a question's option taken from Telegram (AO-04)


@dataclass
class _Grant:
    chat_id: str            # the agent conversation
    permission_id: str
    allow: bool
    expires: float
    sibling: str            # the other button's token: both go when one is used


@dataclass
class _Sent:
    message_id: int         # Telegram's id of the approval message (TL-19)
    text: str               # what it said, so the edit keeps it and adds one line


@dataclass
class _Snooze:
    machine_id: str
    machine_name: str
    kind: str
    choice: str             # "1h", "4h" or "morning"
    expires: float
    group: tuple[str, ...]  # the message's three tokens: all go when one is used


@dataclass
class _Option:
    task_id: str
    question_id: str
    choice: str             # the agent's option, exactly as it asked
    expires: float
    group: tuple[str, ...]  # every button of the message: all go when one is used
    kind: str = "question"  # or "plan" (AO-07): choice is then "approve" or "cancel";
                            # or "worker" (AO-08): task_id is the chat thread, choice "approve" or "deny";
                            # or "guard" (AO-14): choice "continue" or "cancel"


@dataclass
class _Decision:
    key: str                # the inbox item ("owner/repo#12")
    allow: bool
    expires: float
    sibling: str


def _mask(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


def _in_thread(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="telegram-close", daemon=True).start()


class TelegramApprovals:
    """Hands out button tokens and turns presses into `chat.answer(id, allow)`."""

    def __init__(
        self,
        *,
        bot_token: str,
        chat_id: str,
        find_chat: Callable[[str], Any],
        on_snooze: Callable[[str, str, str, str], str] | None = None,
        on_decision: Callable[[str, bool], str] | None = None,
        on_answer: Callable[[str, str, str], str] | None = None,
        on_plan: Callable[[str, str, str], str] | None = None,
        on_worker: Callable[[str, str, str], str] | None = None,
        on_guard: Callable[[str, str], str] | None = None,
        lang: str = "en",
        client_factory: Callable[[], httpx.Client] | None = None,
        clock: Callable[[], float] = time.time,
        clock_text: Callable[[float], str] | None = None,
        run_async: Callable[[Callable[[], None]], None] = _in_thread,
    ) -> None:
        self.bot_token = (bot_token or "").strip()
        self.chat_id = (chat_id or "").strip()
        self.find_chat = find_chat
        # (machine_id, machine_name, kind, choice) -> "HH:MM" of the end; raises when it cannot.
        self.on_snooze = on_snooze
        # GN-202: (inbox key, allow) -> the line to show under the message; may raise.
        self.on_decision = on_decision
        # AO-04: (task id, question id, option) -> a task_questions result ("ok", "closed", ...).
        self.on_answer = on_answer
        # AO-07: (task id, "plan-<round>", "approve" | "cancel") -> a task_plan result ("ok", ...).
        self.on_plan = on_plan
        # AO-08: (thread id, "worker-<id>", "approve" | "deny") -> "ok", "closed", "gone" or "invalid".
        self.on_worker = on_worker
        # AO-14: (task id, "continue" | "cancel") -> "ok", "gone" or "invalid".
        self.on_guard = on_guard
        self.lang = lang
        self._client_factory = client_factory or (lambda: httpx.Client(timeout=POLL_SECONDS + 15))
        self._clock = clock
        # "HH:MM" in his zone for the closing line; the server's zone when not given.
        self._clock_text = clock_text
        # Where a closing edit runs: off the caller's thread (it may hold a chat's lock).
        self._run_async = run_async
        self._lock = threading.Lock()
        self._tokens: dict[str, _Grant] = {}
        self._snoozes: dict[str, _Snooze] = {}
        self._decisions: dict[str, _Decision] = {}
        self._options: dict[str, _Option] = {}
        self._question_messages: dict[tuple[str, str], _Sent] = {}
        self._settled_questions: dict[tuple[str, str], str] = {}   # ended before Telegram took it
        self._messages: dict[tuple[str, str], _Sent] = {}
        self._spent: dict[str, _Grant] = {}
        self._offset = 0
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.writer: Writer | None = None           # HX-128

    @property
    def listens(self) -> bool:
        """HX-128: he may write to his conversations from there."""
        return self.writer is not None and self.writer.on

    def look_again(self) -> None:
        """Something changed in Settings: the poller, asleep or not, finds out."""
        self._wake.set()

    def asks(self, message_id: int) -> bool:
        """Whether this message of the bot still waits for one of its buttons."""
        with self._lock:
            return any(one.message_id == message_id for kept in (self._messages, self._question_messages) for one in kept.values())

    def call(self, method: str, payload: dict) -> dict | None:
        """One request of its own, from any thread."""
        with self._client_factory() as client:
            return self._post(client, method, payload)

    def fetch(self, file_id: str, most: int) -> bytes | None:
        """HX-132: a file that he sent to the bot, in memory. The address has the bot's key in it: it is in no line of the log."""
        with self._client_factory() as client:
            path = ((self._post(client, "getFile", {"file_id": file_id}) or {}).get("result") or {}).get("file_path")
            if not isinstance(path, str) or not _FILE.fullmatch(path) or ".." in path:
                return None
            got = bytearray()
            try:
                with client.stream("GET", f"https://api.telegram.org/file/bot{self.bot_token}/{path}", follow_redirects=False) as answer:
                    if answer.status_code != 200:
                        _log.warning("Telegram did not give a file: HTTP %s", answer.status_code)
                        return None
                    for piece in answer.iter_bytes():
                        got += piece
                        if len(got) > most:
                            _log.warning("A file from Telegram was larger than it said")
                            return None
            except httpx.HTTPError as exc:
                _log.warning("Telegram did not give a file (%s)", type(exc).__name__)
                return None
        return bytes(got)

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

    def snooze_buttons(self, machine_id: str, kind: str, machine_name: str = "") -> dict | None:
        """The Snooze keyboard for one machine alert, or None if it cannot have one (GN-189)."""
        if not (self.ready and self.on_snooze is not None and machine_id and snoozable(kind)):
            return None
        now = self._clock()
        choices = ("1h", "4h", "morning")
        tokens = tuple(secrets.token_urlsafe(16) for _ in choices)
        with self._lock:
            self._drop_expired(now)
            while len(self._snoozes) >= MAX_SNOOZES:
                self._burn_snooze(next(iter(self._snoozes)))
            for tok, choice in zip(tokens, choices, strict=True):
                self._snoozes[tok] = _Snooze(machine_id, machine_name or machine_id, kind, choice,
                                             now + SNOOZE_TTL, tokens)
        self._wake.set()
        es = self.lang == "es"
        labels = ("🔕 1 h", "🔕 4 h", "🔕 Hasta las 08:00" if es else "🔕 Until 08:00")
        return {"inline_keyboard": [[
            {"text": label, "callback_data": f"{SNOOZE}:{tok}"} for label, tok in zip(labels, tokens, strict=True)
        ]]}

    def decision_buttons(self, key: str, expires: float) -> dict | None:
        """Allow / Deny for one task inbox item (GN-202), or None if it cannot have them.

        Asking again for the same key replaces the old buttons (they stop working)."""
        if not (self.ready and self.on_decision is not None and key):
            return None
        now = self._clock()
        until = min(float(expires), now + MAX_DECISION_TTL)
        if until <= now:
            return None
        yes_tok, no_tok = secrets.token_urlsafe(16), secrets.token_urlsafe(16)
        with self._lock:
            self._drop_expired(now)
            self._forget_decision(key)
            while len(self._decisions) >= 2 * MAX_DECISIONS:
                self._burn_decision(next(iter(self._decisions)))
            self._decisions[yes_tok] = _Decision(key, True, until, no_tok)
            self._decisions[no_tok] = _Decision(key, False, until, yes_tok)
        self._wake.set()
        es = self.lang == "es"
        return {"inline_keyboard": [[
            {"text": "✅ Permitir" if es else "✅ Allow", "callback_data": f"{YES}:{yes_tok}"},
            {"text": "⛔ Denegar" if es else "⛔ Deny", "callback_data": f"{NO}:{no_tok}"},
        ]]}

    def question_buttons(self, task_id: str, question_id: str, options: list[str], expires: float) -> dict | None:
        """One button per option of a task's question (AO-04), or None if it cannot have them."""
        if not (self.ready and self.on_answer is not None and task_id and question_id and options):
            return None
        now = self._clock()
        until = min(float(expires), now + MAX_TTL)
        if until <= now:
            return None
        tokens = tuple(secrets.token_urlsafe(16) for _ in options)
        with self._lock:
            self._drop_expired(now)
            while len({(o.task_id, o.question_id) for o in self._options.values()}) >= MAX_QUESTIONS:
                self._burn_option(next(iter(self._options)))
            for tok, choice in zip(tokens, options, strict=True):
                self._options[tok] = _Option(task_id, question_id, choice, until, tokens)
        self._wake.set()
        return {"inline_keyboard": [
            [{"text": choice[:OPTION_LABEL], "callback_data": f"{OPTION}:{tok}"}]
            for tok, choice in zip(tokens, options, strict=True)
        ]}

    def plan_buttons(self, task_id: str, round_id: str, expires: float) -> dict | None:
        """Approve and Cancel under a plan's round (AO-07), or None if it cannot have them."""
        if not (self.ready and self.on_plan is not None and task_id and round_id):
            return None
        now = self._clock()
        until = min(float(expires), now + MAX_DECISION_TTL)
        if until <= now:
            return None
        tokens = (secrets.token_urlsafe(16), secrets.token_urlsafe(16))
        with self._lock:
            self._drop_expired(now)
            while len({(o.task_id, o.question_id) for o in self._options.values()}) >= MAX_QUESTIONS:
                self._burn_option(next(iter(self._options)))
            for tok, choice in zip(tokens, ("approve", "cancel"), strict=True):
                self._options[tok] = _Option(task_id, round_id, choice, until, tokens, kind="plan")
        self._wake.set()
        es = self.lang == "es"
        return {"inline_keyboard": [[
            {"text": "✅ Aprobar" if es else "✅ Approve", "callback_data": f"{PLAN}:{tokens[0]}"},
            {"text": "⏹ Cancelar" if es else "⏹ Cancel", "callback_data": f"{PLAN}:{tokens[1]}"},
        ]]}

    def worker_buttons(self, thread_id: str, round_id: str) -> dict | None:
        """Approve and Deny under a worker request (AO-08), or None if it cannot have them."""
        if not (self.ready and self.on_worker is not None and thread_id and round_id):
            return None
        now = self._clock()
        tokens = (secrets.token_urlsafe(16), secrets.token_urlsafe(16))
        with self._lock:
            self._drop_expired(now)
            while len({(o.task_id, o.question_id) for o in self._options.values()}) >= MAX_QUESTIONS:
                self._burn_option(next(iter(self._options)))
            for tok, choice in zip(tokens, ("approve", "deny"), strict=True):
                self._options[tok] = _Option(thread_id, round_id, choice, now + WORKER_TTL, tokens, kind="worker")
        self._wake.set()
        es = self.lang == "es"
        return {"inline_keyboard": [[
            {"text": "✅ Aprobar" if es else "✅ Approve", "callback_data": f"{WORKER}:{tokens[0]}"},
            {"text": "⛔ Denegar" if es else "⛔ Deny", "callback_data": f"{WORKER}:{tokens[1]}"},
        ]]}

    def guard_buttons(self, task_id: str, expires: float) -> dict | None:
        """Continue and Cancel under a task agent-guard stopped (AO-14), or None."""
        if not (self.ready and self.on_guard is not None and task_id):
            return None
        now = self._clock()
        until = min(float(expires), now + MAX_DECISION_TTL)
        if until <= now:
            return None
        tokens = (secrets.token_urlsafe(16), secrets.token_urlsafe(16))
        with self._lock:
            self._drop_expired(now)
            while len({(o.task_id, o.question_id) for o in self._options.values()}) >= MAX_QUESTIONS:
                self._burn_option(next(iter(self._options)))
            for tok, choice in zip(tokens, ("continue", "cancel"), strict=True):
                self._options[tok] = _Option(task_id, "guard", choice, until, tokens, kind="guard")
        self._wake.set()
        es = self.lang == "es"
        return {"inline_keyboard": [[
            {"text": "▶️ Continuar" if es else "▶️ Continue", "callback_data": f"{GUARD}:{tokens[0]}"},
            {"text": "⏹ Cancelar" if es else "⏹ Cancel", "callback_data": f"{GUARD}:{tokens[1]}"},
        ]]}

    def guard_line(self, how: str) -> str:
        """The line under a closed agent-guard stop message (AO-14), with the time."""
        es = self.lang == "es"
        words = {
            "continue": ("▶️ Continúa", "▶️ Going on"),
            "cancel": ("⏹ Cancelada", "⏹ Cancelled"),
        }.get(how, ("⏹ La tarea ya no espera", "⏹ The task no longer waits"))
        return f"{words[0 if es else 1]}, {self._hhmm()}"

    def question_sent(self, task_id: str, question_id: str, message_id: int, text: str) -> None:
        """Telegram took a question's message: keep its id to close it when the question ends."""
        if not (self.ready and task_id and question_id):
            return
        key = (task_id, question_id)
        with self._lock:
            how = self._settled_questions.pop(key, "")
            if not how:
                self._question_messages[key] = _Sent(int(message_id), str(text or ""))
                while len(self._question_messages) > MAX_MESSAGES:
                    self._question_messages.pop(next(iter(self._question_messages)))
        if how:
            # Settled while the message was on its way: close it now.
            line = self._settled_line(question_id, how)
            self._run_async(lambda: self._close(_Sent(int(message_id), str(text or "")), line))

    def settle_question(self, task_id: str, question_id: str, how: str) -> bool:
        """The question ended ("page", "expired", "ended"): its buttons stop and its message closes.

        A press from Telegram claims the message first, so this edits only what was
        answered on the page, timed out or ended with the task. True when an edit was queued."""
        key = (task_id, question_id)
        with self._lock:
            for tok in [t for t, o in self._options.items() if (o.task_id, o.question_id) == key]:
                self._burn_option(tok)
            record = self._question_messages.pop(key, None)
            if record is None:
                self._settled_questions[key] = how
                while len(self._settled_questions) > MAX_MESSAGES:
                    self._settled_questions.pop(next(iter(self._settled_questions)))
        if record is None or not self.ready:
            return False
        line = self._settled_line(question_id, how)
        self._run_async(lambda: self._close(record, line))
        return True

    def _settled_line(self, question_id: str, how: str) -> str:
        if question_id.startswith("worker-"):
            return self.worker_line(how)
        return self.plan_line(how) if question_id.startswith("plan-") else self.question_line(how)

    def worker_line(self, how: str, via: str = "page") -> str:
        """The line under a closed worker request message (AO-08), with the time it ended."""
        es = self.lang == "es"
        here = via == "telegram"
        words = {
            "approved": (("✅ Aprobado", "✅ Approved") if here
                         else ("✅ Aprobado en la página", "✅ Approved on the page")),
            "denied": (("⛔ Denegado", "⛔ Denied") if here
                       else ("⛔ Denegado en la página", "⛔ Denied on the page")),
            "changed": ("✏️ Cambios pedidos en la página", "✏️ Changes asked on the page"),
            EXPIRED: ("⌛ Ya no espera", "⌛ It no longer waits"),
        }.get(how, ("⏹ El chat se borró", "⏹ The chat was deleted"))
        return f"{words[0 if es else 1]}, {self._hhmm()}"

    def plan_line(self, how: str, via: str = "page") -> str:
        """The line under a closed plan message (AO-07), with the time it ended."""
        es = self.lang == "es"
        here = via == "telegram"
        words = {
            "approved": (("✅ Aprobado", "✅ Approved") if here
                         else ("✅ Aprobado en la página", "✅ Approved on the page")),
            "cancelled": (("⏹ Cancelado", "⏹ Cancelled") if here
                          else ("⏹ Cancelado en la página", "⏹ Cancelled on the page")),
            "changed": ("✏️ Cambios pedidos en la página", "✏️ Changes asked on the page"),
            EXPIRED: ("⌛ Sin respuesta a tiempo", "⌛ No answer in time"),
        }.get(how, ("⏹ La tarea terminó", "⏹ The task ended"))
        return f"{words[0 if es else 1]}, {self._hhmm()}"

    def question_line(self, how: str, choice: str = "") -> str:
        """The line under a closed question message, with the time it ended."""
        es = self.lang == "es"
        if how == "telegram":
            return f"{'✔️ Respondida' if es else '✔️ Answered'}: {choice[:OPTION_LABEL]}, {self._hhmm()}"
        words = {
            "page": ("✔️ Respondida en la página", "✔️ Answered on the page"),
            EXPIRED: ("⌛ Sin respuesta a tiempo", "⌛ No answer in time"),
        }.get(how, ("⏹ La tarea terminó", "⏹ The task ended"))
        return f"{words[0 if es else 1]}, {self._hhmm()}"

    def _burn_option(self, token: str) -> _Option | None:
        """Remove an option's token and the rest of its message's buttons (lock held)."""
        grant = self._options.pop(token, None)
        if grant is not None:
            for other in grant.group:
                self._options.pop(other, None)
        return grant

    def forget_decision(self, key: str) -> None:
        """Drop the buttons of one inbox item (its message was not sent, or it expired)."""
        with self._lock:
            self._forget_decision(key)

    def asking(self, key: str) -> bool:
        """Whether the buttons of this inbox item can still be pressed."""
        with self._lock:
            self._drop_expired(self._clock())
            return any(d.key == key for d in self._decisions.values())

    def _forget_decision(self, key: str) -> None:
        for tok in [t for t, d in self._decisions.items() if d.key == key]:
            self._decisions.pop(tok, None)

    def _burn_decision(self, token: str) -> _Decision | None:
        grant = self._decisions.pop(token, None)
        if grant is not None:
            self._decisions.pop(grant.sibling, None)
        return grant

    def _burn_snooze(self, token: str) -> _Snooze | None:
        """Remove a snooze token and the rest of its message's buttons (lock held)."""
        grant = self._snoozes.pop(token, None)
        if grant is not None:
            for other in grant.group:
                self._snoozes.pop(other, None)
        return grant

    def _burn(self, token: str) -> _Grant | None:
        """Remove a token and its sibling (lock held)."""
        grant = self._tokens.pop(token, None)
        if grant is not None:
            self._tokens.pop(grant.sibling, None)
        return grant

    def _drop_expired(self, now: float) -> None:
        for tok in [t for t, g in self._tokens.items() if g.expires <= now]:
            self._burn(tok)
        for tok in [t for t, g in self._snoozes.items() if g.expires <= now]:
            self._burn_snooze(tok)
        for tok in [t for t, g in self._decisions.items() if g.expires <= now]:
            self._burn_decision(tok)
        for tok in [t for t, g in self._options.items() if g.expires <= now]:
            self._burn_option(tok)

    def waiting(self) -> int:
        """How many buttons can still be pressed."""
        with self._lock:
            self._drop_expired(self._clock())
            return len(self._tokens) + len(self._snoozes) + len(self._decisions) + len(self._options)

    # ------------------------------------------------------------ closing (TL-19)
    def _spend(self, token: str) -> _Grant | None:
        """Burn a token and its sibling, remembering both for a late press (lock held)."""
        grant = self._burn(token)
        if grant is not None:
            self._spent[token] = grant
            sibling = _Grant(grant.chat_id, grant.permission_id, not grant.allow, grant.expires, token)
            self._spent[grant.sibling] = sibling
            while len(self._spent) > MAX_SPENT:
                self._spent.pop(next(iter(self._spent)))
        return grant

    def sent(self, chat_id: str, permission_id: str, message_id: int, text: str) -> None:
        """Telegram took the reminder of one approval or question: keep its id to close it later."""
        if not (self.ready and chat_id and permission_id):
            return
        with self._lock:
            self._messages.pop((chat_id, permission_id), None)
            self._messages[(chat_id, permission_id)] = _Sent(int(message_id), str(text or ""))
            while len(self._messages) > MAX_MESSAGES:
                self._messages.pop(next(iter(self._messages)))
        # Settled while the message was on its way: close it now.
        chat = self.find_chat(chat_id)
        if chat_approvals.state(chat, permission_id, self._clock()) != chat_approvals.PENDING:
            self.settle(chat_id, permission_id, chat_approvals.outcome(chat, permission_id) or "cancelled")

    def settle(self, chat_id: str, permission_id: str, outcome: str) -> bool:
        """The question ended (`permission_done`): its buttons stop working and its message closes.

        A press from Telegram claims the message first, so this edits only what
        was answered elsewhere, timed out or was cancelled. True when an edit was queued."""
        with self._lock:
            for tok in [t for t, g in self._tokens.items()
                        if g.chat_id == chat_id and g.permission_id == permission_id]:
                self._spend(tok)
            record = self._messages.pop((chat_id, permission_id), None)
        if record is None or not self.ready:
            return False
        if chat_approvals.answered(outcome):
            line = self.closing_line("page")
        else:
            line = self.closing_line(EXPIRED if outcome == "timeout" else "cancelled")
        self._run_async(lambda: self._close(record, line))
        return True

    def _hhmm(self) -> str:
        now = self._clock()
        if self._clock_text is not None:
            try:
                return str(self._clock_text(now))
            except Exception as exc:
                _log.warning("Could not format the closing time (%s)", type(exc).__name__)
        return time.strftime("%H:%M", time.localtime(now))

    def closing_line(self, how: str) -> str:
        """The line added under a settled approval message, with the time it ended."""
        es = self.lang == "es"
        words = {
            "page": ("✔️ Respondido en la página", "✔️ Answered on the page"),
            DONE_ALLOWED: ("✅ Permitido una vez", "✅ Allowed once"),
            DONE_DENIED: ("⛔ Denegado", "⛔ Denied"),
            EXPIRED: ("⌛ Caducado", "⌛ Expired"),
            "cancelled": ("⏹ Cancelado", "⏹ Cancelled"),
        }.get(how)
        if words is None:
            return ""
        return f"{words[0 if es else 1]}, {self._hhmm()}"

    def _closed_payload(self, message_id: int, text: str, line: str) -> dict:
        body = text.rstrip()[: TEXT_LIMIT - len(line) - 2]
        return {"chat_id": self.chat_id, "message_id": message_id,
                "text": f"{body}\n\n{line}" if body else line,
                "disable_web_page_preview": True, "reply_markup": {"inline_keyboard": []}}

    def _close(self, record: _Sent, line: str) -> None:
        try:
            with self._client_factory() as client:
                self._post(client, "editMessageText", self._closed_payload(record.message_id, record.text, line))
        except Exception as exc:
            _log.warning("Could not close an approval message on Telegram (%s)", type(exc).__name__)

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
        return self._press(query)[0]

    def _press(self, query: dict) -> tuple[str, _Sent | None]:
        """`press`, plus the approval's message when this press settles it (TL-19)."""
        if not self.ready or not self._from_owner(query):
            return IGNORED, None
        data = str(query.get("data") or "")
        action, _, token = data.partition(":")
        if action not in (ALLOW, DENY) or not token:
            return UNKNOWN, None
        now = self._clock()
        with self._lock:
            grant = self._tokens.get(token)
            spent = self._spent.get(token) if grant is None else None
            if grant is not None and grant.allow == (action == ALLOW):
                self._spend(token)        # single use, whatever happens next
                # Claimed before `chat.answer`, whose `permission_done` would close it as a page answer.
                record = self._messages.pop((grant.chat_id, grant.permission_id), None)
            elif spent is None or spent.allow != (action == ALLOW):
                return UNKNOWN, None      # made up, or the other button's token
        if grant is None:
            # A second press of a message already settled: say how it ended.
            state = chat_approvals.state(self.find_chat(spent.chat_id), spent.permission_id, now)
            return (ANSWERED if state == chat_approvals.ANSWERED else EXPIRED), None
        if grant.expires <= now:
            return EXPIRED, record
        chat = self.find_chat(grant.chat_id)
        if chat is None:
            return EXPIRED, record
        if chat.answer(grant.permission_id, grant.allow):
            return (DONE_ALLOWED if grant.allow else DONE_DENIED), record
        state = chat_approvals.state(chat, grant.permission_id, now)
        return (ANSWERED if state == chat_approvals.ANSWERED else EXPIRED), record

    def press_snooze(self, query: dict) -> tuple[str, str]:
        """Act on one Snooze press: (result, "HH:MM" of the end when it worked)."""
        if not self.ready or not self._from_owner(query):
            return IGNORED, ""
        action, _, token = str(query.get("data") or "").partition(":")
        if action != SNOOZE or not token:
            return UNKNOWN, ""
        now = self._clock()
        with self._lock:
            grant = self._snoozes.get(token)
            if grant is None:
                return UNKNOWN, ""        # replayed, made up, or another button of a used message
            self._burn_snooze(token)      # single use, whatever happens next
        if grant.expires <= now or self.on_snooze is None:
            return EXPIRED, ""
        try:
            clock = self.on_snooze(grant.machine_id, grant.machine_name, grant.kind, grant.choice)
        except Exception as exc:
            _log.warning("Could not snooze an alert from Telegram (%s)", type(exc).__name__)
            return FAILED, ""
        return SNOOZED, str(clock or "")

    def press_decision(self, query: dict) -> tuple[str, str]:
        """Act on one inbox Allow / Deny press: (result, the line `on_decision` returned)."""
        if not self.ready or not self._from_owner(query):
            return IGNORED, ""
        action, _, token = str(query.get("data") or "").partition(":")
        if action not in (YES, NO) or not token:
            return UNKNOWN, ""
        now = self._clock()
        with self._lock:
            grant = self._decisions.get(token)
            if grant is None or grant.allow != (action == YES):
                return UNKNOWN, ""        # replayed, made up, or the other button's token
            self._burn_decision(token)    # single use, whatever happens next
        if grant.expires <= now or self.on_decision is None:
            return EXPIRED, ""
        try:
            line = self.on_decision(grant.key, grant.allow)
        except Exception as exc:
            _log.warning("Could not act on a task inbox answer from Telegram (%s)", type(exc).__name__)
            return FAILED, ""
        return DECIDED, str(line or "")

    def press_option(self, query: dict) -> tuple[str, _Option | None, _Sent | None]:
        """Act on one question option press (AO-04): (result, the option, its message to close)."""
        if not self.ready or not self._from_owner(query):
            return IGNORED, None, None
        action, _, token = str(query.get("data") or "").partition(":")
        if action not in _KINDS or not token:
            return UNKNOWN, None, None
        now = self._clock()
        with self._lock:
            grant = self._options.get(token)
            if grant is None or grant.kind != _KINDS[action]:
                return UNKNOWN, None, None    # replayed, made up, or another button of a used message
            self._burn_option(token)          # single use, whatever happens next
            # Claimed before `on_answer`, whose "settled" would close it as a page answer.
            record = self._question_messages.pop((grant.task_id, grant.question_id), None)
        if grant.kind == "guard":
            guard = self.on_guard
            callback = None if guard is None else (lambda task_id, _q, choice: guard(task_id, choice))
        else:
            callback = {"plan": self.on_plan, "worker": self.on_worker}.get(grant.kind, self.on_answer)
        if grant.expires <= now or callback is None:
            return EXPIRED, grant, record
        try:
            result = callback(grant.task_id, grant.question_id, grant.choice)
        except Exception as exc:
            _log.warning("Could not pass on an answer from Telegram (%s)", type(exc).__name__)
            return FAILED, grant, record
        if result == "ok":
            return ANSWERED_HERE, grant, record
        if result == "invalid" and grant.kind == "worker":
            return FAILED, grant, record      # it still waits on the chat page, which says why
        return (ANSWERED if result == "closed" else EXPIRED), grant, record

    def _handle_option(self, client: httpx.Client, query: dict) -> str:
        result, grant, record = self.press_option(query)
        if result == IGNORED:
            return result
        es = self.lang == "es"
        plan = grant is not None and grant.kind == "plan"
        worker = grant is not None and grant.kind == "worker"
        guard = grant is not None and grant.kind == "guard"
        reply = {ANSWERED_HERE: ("Hecho." if es else "Done.") if plan or worker or guard
                 else ("Respuesta enviada." if es else "Answer sent."),
                 ANSWERED: "Ya estaba respondida o caducada." if es else "Already answered or timed out.",
                 EXPIRED: ("La petición ya no espera; mira el chat." if es else "The request no longer waits; see the chat.")
                 if worker else ("La tarea ya no espera." if es else "The task no longer waits."),
                 FAILED: ("No se pudo lanzar; decide en el chat." if es else "It could not start; decide in the chat.")
                 if worker else ("No se pudo enviar; mira el registro." if es else "It could not be sent; see the log."),
                 }.get(result, self.reply_text(result))
        self._post(client, "answerCallbackQuery", {"callback_query_id": str(query.get("id") or ""), "text": reply})
        message = query.get("message") if isinstance(query.get("message"), dict) else {}
        message_id = record.message_id if record is not None else message.get("message_id")
        text = record.text if record is not None else str(message.get("text") or "")
        if guard:
            line = self.guard_line(grant.choice if result == ANSWERED_HERE else EXPIRED)
        elif result == ANSWERED_HERE and worker:
            line = self.worker_line("approved" if grant.choice == "approve" else "denied", "telegram")
        elif worker and result in (ANSWERED, EXPIRED):
            line = self.worker_line(EXPIRED)
        elif result == ANSWERED_HERE and plan:
            line = self.plan_line("approved" if grant.choice == "approve" else "cancelled", "telegram")
        elif result == ANSWERED_HERE and grant is not None:
            line = self.question_line("telegram", grant.choice)
        elif result in (ANSWERED, EXPIRED):
            line = self.plan_line(EXPIRED) if plan else self.question_line(EXPIRED)
        else:
            line = ""
        if message_id is not None and line and text:
            self._post(client, "editMessageText", self._closed_payload(message_id, text, line))
        elif message_id is not None:
            self._post(client, "editMessageReplyMarkup",
                       {"chat_id": self.chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}})
        return result

    def reply_text(self, result: str) -> str:
        es = self.lang == "es"
        return {
            DONE_ALLOWED: "Permitido una vez." if es else "Allowed once.",
            DONE_DENIED: "Denegado." if es else "Denied.",
            ANSWERED: "Ya estaba respondido." if es else "Already answered.",
            EXPIRED: "Ha caducado." if es else "It expired.",
            UNKNOWN: "Este botón ya no vale." if es else "This button no longer works.",
            FAILED: "No se pudo silenciar." if es else "Could not snooze it.",
        }.get(result, "")

    def handle_update(self, client: httpx.Client, update: dict) -> str:
        """One update from getUpdates: answer the press and remove the buttons, or hand on what he wrote."""
        query = update.get("callback_query") if isinstance(update.get("callback_query"), dict) else None
        if query is None:
            if self.writer is not None and isinstance(update.get("message"), dict):
                self.writer.take(update["message"])
            return IGNORED
        if str(query.get("data") or "").startswith(f"{TO}:"):
            if self.writer is not None and self._from_owner(query):
                self.writer.press(query)
            return IGNORED
        if str(query.get("data") or "").startswith(f"{SNOOZE}:"):
            return self._handle_snooze(client, query)
        if str(query.get("data") or "").startswith((f"{YES}:", f"{NO}:")):
            return self._handle_decision(client, query)
        if str(query.get("data") or "").startswith((f"{OPTION}:", f"{PLAN}:", f"{WORKER}:", f"{GUARD}:")):
            return self._handle_option(client, query)
        result, record = self._press(query)
        if result == IGNORED:
            return result               # another chat: not even an acknowledgement
        self._post(client, "answerCallbackQuery",
                   {"callback_query_id": str(query.get("id") or ""), "text": self.reply_text(result)})
        message = query.get("message") if isinstance(query.get("message"), dict) else {}
        message_id = record.message_id if record is not None else message.get("message_id")
        text = record.text if record is not None else str(message.get("text") or "")
        line = self.closing_line(result) if result in (DONE_ALLOWED, DONE_DENIED, EXPIRED) else ""
        if message_id is not None and line and text:
            # TL-19: the message says how it ended, with no buttons.
            self._post(client, "editMessageText", self._closed_payload(message_id, text, line))
        elif message_id is not None:
            # The question is settled either way: its buttons go.
            self._post(client, "editMessageReplyMarkup",
                       {"chat_id": self.chat_id, "message_id": message_id,
                        "reply_markup": {"inline_keyboard": []}})
        return result

    def _handle_snooze(self, client: httpx.Client, query: dict) -> str:
        result, clock = self.press_snooze(query)
        if result == IGNORED:
            return result
        es = self.lang == "es"
        done = (f"Silenciada hasta las {clock}" if es else f"Snoozed until {clock}") if result == SNOOZED else ""
        self._post(client, "answerCallbackQuery",
                   {"callback_query_id": str(query.get("id") or ""), "text": done or self.reply_text(result)})
        message = query.get("message") if isinstance(query.get("message"), dict) else {}
        if message.get("message_id") is not None:
            self._post(client, "editMessageReplyMarkup",
                       {"chat_id": self.chat_id, "message_id": message["message_id"],
                        "reply_markup": {"inline_keyboard": []}})
            if done:
                # One quiet reply under the alert, so the chat shows how long it is snoozed.
                self._post(client, "sendMessage",
                           {"chat_id": self.chat_id, "text": f"🔕 {done}.", "disable_notification": True,
                            "reply_parameters": {"message_id": message["message_id"]}})
        return result

    def _handle_decision(self, client: httpx.Client, query: dict) -> str:
        result, line = self.press_decision(query)
        if result == IGNORED:
            return result
        if result == FAILED:
            line = ("No se pudo hacer; mira el registro." if self.lang == "es"
                    else "It could not be done; see the log.")
        self._post(client, "answerCallbackQuery",
                   {"callback_query_id": str(query.get("id") or ""),
                    "text": (line or self.reply_text(result))[:190]})
        message = query.get("message") if isinstance(query.get("message"), dict) else {}
        if message.get("message_id") is not None:
            self._post(client, "editMessageReplyMarkup",
                       {"chat_id": self.chat_id, "message_id": message["message_id"],
                        "reply_markup": {"inline_keyboard": []}})
            if line:
                # What happened stays in the chat under the question (task link or "denied").
                self._post(client, "sendMessage",
                           {"chat_id": self.chat_id, "text": line, "disable_notification": True,
                            "disable_web_page_preview": True,
                            "reply_parameters": {"message_id": message["message_id"]}})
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
            "offset": self._offset, "timeout": timeout, "allowed_updates": ["callback_query", "message"] if self.listens else ["callback_query"],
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
        if self.writer is not None:
            self.writer.close()

    def _tell_menu(self, client: httpx.Client, told: bool | None) -> bool:
        """The menu of the bot offers its command while he can write, and nothing when he cannot."""
        now = self.listens
        if self.writer is not None and now != bool(told):
            scope = {"scope": {"type": "chat", "chat_id": self.chat_id}}
            self._post(client, "setMyCommands" if now else "deleteMyCommands", scope | ({"commands": self.writer.commands()} if now else {}))
        return now

    def pause(self, failed: int) -> float:
        """Before asking again, after so many times without an answer. While he may write Huo asks day and night, so a bot that another
        program reads (HTTP 409) or a night without network would fill the log; a button that waits is worth asking every five seconds."""
        return ERROR_PAUSE if self.waiting() else min(60.0, ERROR_PAUSE * 2 ** (failed - 1))

    def _run(self) -> None:
        told, failed = False, 0
        while not self._stop.is_set():
            if not (self.waiting() or self.listens or told):
                # Nothing to press: do not touch Telegram until a button is sent.
                self._wake.wait()
                self._wake.clear()
                continue
            try:
                with self._client_factory() as client:
                    while not self._stop.is_set():
                        told = self._tell_menu(client, told)
                        if not (self.waiting() or told):
                            break
                        if self.poll_once(client):
                            failed = 0
                        else:
                            failed += 1
                            self._stop.wait(self.pause(failed))
            except Exception as exc:
                _log.warning("Telegram approval polling stopped for a moment (%s)", type(exc).__name__)
                self._stop.wait(ERROR_PAUSE)
