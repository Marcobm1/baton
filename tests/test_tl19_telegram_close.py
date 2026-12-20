"""TL-19: Telegram notices open the exact chat, and an approval's message closes itself."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import httpx
import pytest

from baton.agent_chat import AgentChats
from baton.notify import Notifier
from baton.telegram_approvals import ANSWERED, DONE_ALLOWED, TelegramApprovals

FAKE_ACP = Path(__file__).with_name("fake_acp_agent.py")
TOKEN = "123456:SECRET_BOT_TOKEN"
OWNER = "987654321"
PUBLIC = "https://huo.tail1234.ts.net"
INFO = {"chat_id": "c1", "id": "p1", "agent": "codex", "agent_label": "Codex",
        "thread_id": "t1", "command": "pytest -q"}


class FakePerm:
    def __init__(self, expires: float):
        self.expires = expires


class FakeChat:
    """A conversation whose `answer` emits `permission_done` like the real ones."""

    def __init__(self, on_done=None):
        self.id = "c1"
        self.cond = threading.Condition()
        self.alive = True
        self.pending: dict[str, FakePerm] = {}
        self.events: list[dict] = []
        self.answers: list[tuple[str, bool]] = []
        self.on_done = on_done

    def answer(self, pid: str, allow: bool, why: str = "") -> bool:
        with self.cond:
            if self.pending.pop(pid, None) is None:
                return False
            self.answers.append((pid, allow))
            outcome = why or ("allowed" if allow else "denied")
            self.events.append({"type": "permission_done", "id": pid, "outcome": outcome})
            if self.on_done is not None:
                self.on_done({"chat_id": self.id, "id": pid, "outcome": outcome})
            return True


def _fake_telegram(calls: list[dict], *, message_id: int | None = 42):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else {}
        method = str(request.url).rsplit("/", 1)[-1]
        calls.append({"method": method, "json": body})
        if method == "sendMessage" and message_id is not None:
            return httpx.Response(200, json={"ok": True, "result": {"message_id": message_id}})
        return httpx.Response(200, json={"ok": True, "result": True})
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


def _setup(public_url: str = PUBLIC, lang: str = "en", message_id: int | None = 42):
    calls: list[dict] = []
    factory = _fake_telegram(calls, message_id=message_id)
    notifier = Notifier(telegram_bot_token=TOKEN, telegram_chat_id=OWNER, public_url=public_url,
                        lang=lang, client_factory=factory)
    chat = FakeChat(on_done=notifier.permission_settled)
    chat.pending["p1"] = FakePerm(10**12)
    approvals = TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat={"c1": chat}.get, lang=lang,
                                  client_factory=factory, clock_text=lambda _t: "14:03",
                                  run_async=lambda job: job())
    notifier.approvals = approvals
    return notifier, approvals, chat, calls


def _send_and_wait(notifier: Notifier, approvals: TelegramApprovals, info: dict) -> None:
    """notify_permission sends on a thread: wait until Telegram's answer was handed back."""
    kept = threading.Event()
    original = approvals.sent

    def sent(*args):
        original(*args)
        kept.set()
    approvals.sent = sent
    notifier.notify_permission(info)
    assert kept.wait(5)


def _press(approvals: TelegramApprovals, data: str, calls: list[dict]) -> str:
    query = {"id": "q1", "data": data, "from": {"id": int(OWNER)},
             "message": {"message_id": 42, "chat": {"id": int(OWNER)}}}
    with approvals._client_factory() as client:
        return approvals.handle_update(client, {"update_id": 1, "callback_query": query})


def _methods(calls: list[dict]) -> list[str]:
    return [c["method"] for c in calls]


# ------------------------------------------------------------ the exact chat
def test_keyboard_with_a_public_address_has_open_chat():
    notifier, approvals, _, calls = _setup()
    _send_and_wait(notifier, approvals, INFO)
    sent = calls[0]["json"]
    rows = sent["reply_markup"]["inline_keyboard"]
    assert [b["text"] for b in rows[0]] == ["✅ Allow once", "⛔ Deny"]
    assert rows[1] == [{"text": "💬 Open chat", "url": f"{PUBLIC}/chat?agent=codex&thread=t1"}]
    assert f"{PUBLIC}/chat?agent=codex&thread=t1" in sent["text"]
    assert "open the chat before it times out" in sent["text"]


@pytest.mark.parametrize("public_url", ["", "http://huo.tail1234.ts.net", "https://localhost:8787",
                                        "https://127.0.0.1:8787", "https://[::1]:8787"])
def test_keyboard_without_a_public_https_address_has_no_link_button(public_url):
    notifier, approvals, _, calls = _setup(public_url)
    _send_and_wait(notifier, approvals, INFO)
    sent = calls[0]["json"]
    rows = sent["reply_markup"]["inline_keyboard"]
    assert len(rows) == 1 and all("url" not in b for b in rows[0])
    # The text still names the exact chat.
    assert "/chat?agent=codex&thread=t1" in sent["text"]


def test_no_thread_keeps_the_old_reminder():
    notifier, _, _, _ = _setup()
    _, body = notifier.format_permission({"agent": "codex", "command": "ls"})
    assert "Open /chat in" in body and "thread=" not in body
    assert notifier.open_chat_row({"agent": "codex"}) is None


def test_chat_notice_links_the_exact_chat_with_a_button(monkeypatch):
    notifier, _, _, _ = _setup()
    seen: list[dict] = []
    monkeypatch.setattr(notifier, "send_async", lambda title, body, **kw: seen.append({"body": body, **kw}))
    notifier.notify_chat({"kind": "goal_done", "agent": "claude-code", "thread_id": "t7", "text": "done"})
    link = f"{PUBLIC}/chat?agent=claude-code&thread=t7"
    assert seen[0]["body"].endswith(link)
    assert seen[0]["reply_markup"] == {"inline_keyboard": [[{"text": "💬 Open chat", "url": link}]]}
    seen.clear()
    notifier.public_url = ""
    notifier.notify_chat({"kind": "goal_done", "agent": "claude-code", "thread_id": "t7"})
    assert seen[0]["reply_markup"] is None
    assert seen[0]["body"].endswith("http://127.0.0.1:8787/chat?agent=claude-code&thread=t7")


def test_question_links_the_exact_chat_and_closes_when_answered():
    notifier, approvals, chat, calls = _setup()
    _send_and_wait(notifier, approvals, {**INFO, "kind": "question", "title": "Which branch?"})
    sent = calls[0]["json"]
    assert sent["reply_markup"]["inline_keyboard"] == [
        [{"text": "💬 Open chat", "url": f"{PUBLIC}/chat?agent=codex&thread=t1"}]]
    calls.clear()
    chat.answer("p1", True, "replied")
    assert _methods(calls) == ["editMessageText"]
    assert calls[0]["json"]["text"].endswith("✔️ Answered on the page, 14:03")


# ------------------------------------------------------------ closing the message
def test_a_page_answer_edits_that_message_once():
    notifier, approvals, chat, calls = _setup()
    _send_and_wait(notifier, approvals, INFO)
    first = calls[0]["json"]["text"]
    calls.clear()
    assert chat.answer("p1", True)            # answered on the page
    assert _methods(calls) == ["editMessageText"]
    edit = calls[0]["json"]
    assert edit["message_id"] == 42 and edit["chat_id"] == OWNER
    assert edit["text"] == f"{first}\n\n✔️ Answered on the page, 14:03"
    assert edit["reply_markup"] == {"inline_keyboard": []}
    # Nothing else closes it again.
    notifier.permission_settled({"chat_id": "c1", "id": "p1", "outcome": "allowed"})
    assert _methods(calls) == ["editMessageText"]


def test_a_second_press_says_it_was_answered():
    notifier, approvals, chat, calls = _setup()
    _send_and_wait(notifier, approvals, INFO)
    allow = calls[0]["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    chat.answer("p1", True)                   # on the page first
    calls.clear()
    assert _press(approvals, allow, calls) == ANSWERED
    assert calls[0] == {"method": "answerCallbackQuery",
                        "json": {"callback_query_id": "q1", "text": "Already answered."}}
    assert "editMessageText" not in _methods(calls)
    assert chat.answers == [("p1", True)]


def test_a_telegram_press_says_allowed_once_and_edits_once():
    notifier, approvals, chat, calls = _setup()
    _send_and_wait(notifier, approvals, INFO)
    first = calls[0]["json"]["text"]
    allow = calls[0]["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    calls.clear()
    assert _press(approvals, allow, calls) == DONE_ALLOWED
    # The press's own `permission_done` does not also close it as a page answer.
    assert _methods(calls) == ["answerCallbackQuery", "editMessageText"]
    assert calls[1]["json"]["text"] == f"{first}\n\n✅ Allowed once, 14:03"
    assert calls[1]["json"]["message_id"] == 42
    calls.clear()
    assert _press(approvals, allow, calls) == ANSWERED   # the second press
    assert calls[0]["json"]["text"] == "Already answered."
    assert chat.answers == [("p1", True)]


@pytest.mark.parametrize(("outcome", "line"), [("timeout", "⌛ Expired, 14:03"),
                                               ("cancelled", "⏹ Cancelled, 14:03")])
def test_expired_or_cancelled_close_the_message(outcome, line):
    notifier, approvals, chat, calls = _setup()
    _send_and_wait(notifier, approvals, INFO)
    allow = calls[0]["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    calls.clear()
    chat.answer("p1", False, outcome)
    assert _methods(calls) == ["editMessageText"]
    assert calls[0]["json"]["text"].endswith(line)
    calls.clear()
    assert _press(approvals, allow, calls) != DONE_ALLOWED and chat.answers == [("p1", False)]


def test_spanish_closing_line():
    notifier, approvals, chat, calls = _setup(lang="es")
    _send_and_wait(notifier, approvals, INFO)
    calls.clear()
    chat.answer("p1", True)
    assert calls[0]["json"]["text"].endswith("✔️ Respondido en la página, 14:03")


def test_settled_before_telegram_answered_still_closes():
    notifier, approvals, chat, calls = _setup()
    chat.answer("p1", True)                   # answered while the message was on its way
    calls.clear()
    approvals.sent("c1", "p1", 42, "🔐 Approval waiting")
    assert _methods(calls) == ["editMessageText"]
    assert calls[0]["json"]["text"] == "🔐 Approval waiting\n\n✔️ Answered on the page, 14:03"


def test_a_reply_without_message_id_keeps_nothing():
    notifier, approvals, chat, calls = _setup(message_id=None)
    notifier.send_sync("t", "b", on_telegram_message=lambda *_: pytest.fail("no id to keep"))
    notifier.notify_permission(INFO)
    chat.answer("p1", True)
    assert "editMessageText" not in _methods(calls)


def test_real_conversation_passes_thread_and_closes(tmp_path):
    """With the fake ACP agent: the reminder carries the thread, and the answer reaches the hook."""
    reminders: list[dict] = []
    done: list[dict] = []
    reminded = threading.Event()
    chats = AgentChats(command=lambda: [sys.executable, str(FAKE_ACP)], data_dir=tmp_path,
                       on_permission_wait=lambda info: (reminders.append(info), reminded.set()),
                       on_permission_done=done.append, permission_notify_after=0.05, reap_interval=0)
    folder = tmp_path / "repo"
    folder.mkdir()
    chat = chats.create(folder, "repo", "opencode-go/glm-5.3", "default", "host", "opencode")
    chat._thread_id = "t9"
    try:
        chat.prompt("write a file")
        assert reminded.wait(5)
        info = reminders[0]
        assert info["thread_id"] == "t9" and info["agent"] == "opencode"
        assert chat.answer(info["id"], True)
        assert done == [{"chat_id": chat.id, "id": info["id"], "outcome": "allowed"}]
    finally:
        chats.close(chat.id)
