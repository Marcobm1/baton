"""GN-139: Allow once / Deny a chat approval from Telegram buttons."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import httpx

from baton import web
from baton.agent_chat import AgentChats
from baton.config import Settings
from baton.notify import Notifier
from baton.telegram_approvals import (
    ANSWERED, DONE_ALLOWED, DONE_DENIED, EXPIRED, IGNORED, UNKNOWN, TelegramApprovals,
)

FAKE_ACP = Path(__file__).with_name("fake_acp_agent.py")
TOKEN = "123456:SECRET_BOT_TOKEN"
OWNER = "987654321"


class FakePerm:
    def __init__(self, expires: float):
        self.expires = expires


class FakeChat:
    """Just enough of a conversation for `chat.answer` and `chat_approvals.state`."""

    def __init__(self, chat_id: str = "c1"):
        self.id = chat_id
        self.cond = threading.Condition()
        self.alive = True
        self.pending: dict[str, FakePerm] = {}
        self.events: list[dict] = []
        self.answers: list[tuple[str, bool]] = []

    def ask(self, pid: str, expires: float) -> None:
        self.pending[pid] = FakePerm(expires)

    def answer(self, pid: str, allow: bool, why: str = "") -> bool:
        with self.cond:
            if self.pending.pop(pid, None) is None:
                return False
            self.answers.append((pid, allow))
            self.events.append({"type": "permission_done", "id": pid,
                                "outcome": "allowed" if allow else "denied"})
            return True


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def _setup(chat_id: str = OWNER, lang: str = "en"):
    clock = Clock()
    chat = FakeChat()
    chats = {chat.id: chat}
    approvals = TelegramApprovals(bot_token=TOKEN, chat_id=chat_id, find_chat=chats.get,
                                  lang=lang, clock=clock)
    return approvals, chat, clock


def _query(data: str, *, chat: str = OWNER, sender: str = OWNER, message_id: int = 7) -> dict:
    return {"id": "q1", "data": data, "from": {"id": int(sender)},
            "message": {"message_id": message_id, "chat": {"id": int(chat)}}}


def _datas(markup: dict) -> tuple[str, str]:
    row = markup["inline_keyboard"][0]
    return row[0]["callback_data"], row[1]["callback_data"]


def test_buttons_are_allow_once_and_deny_only():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 600)
    markup = approvals.buttons("c1", "p1", clock.now + 600)
    row = markup["inline_keyboard"][0]
    assert [b["text"] for b in row] == ["✅ Allow once", "⛔ Deny"]
    allow, deny = _datas(markup)
    assert allow.startswith("a:") and deny.startswith("d:")
    # The tokens carry no ids and fit Telegram's 64-byte callback_data.
    # Each is "<a|d>:<random token>": no field is an id. (A substring check failed at random:
    # a token can contain "c1" by chance.)
    for data, kind in ((allow, "a"), (deny, "d")):
        fields = data.split(":")
        assert fields[0] == kind and len(fields) == 2
        assert fields[1] not in ("p1", "c1") and len(fields[1]) >= 16
    assert all(len(d.encode()) <= 64 for d in (allow, deny))
    assert "always" not in json.dumps(markup).lower()
    es, _, _ = _setup(lang="es")
    assert [b["text"] for b in es.buttons("c1", "p1", clock.now + 60)["inline_keyboard"][0]] == [
        "✅ Permitir una vez", "⛔ Denegar"]


def test_allow_once_button_answers_the_permission():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 600)
    allow, _ = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    assert approvals.press(_query(allow)) == DONE_ALLOWED
    assert chat.answers == [("p1", True)]


def test_deny_button_answers_the_permission():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 600)
    _, deny = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    assert approvals.press(_query(deny)) == DONE_DENIED
    assert chat.answers == [("p1", False)]


def test_another_chat_or_sender_is_ignored():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 600)
    allow, deny = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    assert approvals.press(_query(allow, chat="111", sender="111")) == IGNORED
    # Same chat id in the message but someone else pressing (a forwarded keyboard).
    assert approvals.press(_query(deny, sender="222")) == IGNORED
    assert approvals.press({"data": allow}) == IGNORED
    assert chat.answers == []
    # The owner's buttons still work after the strangers tried.
    assert approvals.press(_query(allow)) == DONE_ALLOWED


def test_group_chat_accepts_any_member_of_that_group_only():
    approvals, chat, clock = _setup(chat_id="-100555")
    chat.ask("p1", clock.now + 600)
    allow, _ = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    assert approvals.press(_query(allow, chat="-100666", sender="42")) == IGNORED
    assert approvals.press(_query(allow, chat="-100555", sender="42")) == DONE_ALLOWED


def test_a_token_works_once_and_burns_the_other_button():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 600)
    allow, deny = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    assert approvals.press(_query(allow)) == DONE_ALLOWED
    # TL-19: a replay, or the other button, answers nothing and says it was answered.
    assert approvals.press(_query(allow)) == ANSWERED     # replayed
    assert approvals.press(_query(deny)) == ANSWERED      # the other button went too
    assert chat.answers == [("p1", True)]
    assert approvals.waiting() == 0


def test_made_up_or_swapped_tokens_do_nothing():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 600)
    allow, deny = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    assert approvals.press(_query("a:not-a-token")) == UNKNOWN
    assert approvals.press(_query("x:" + allow[2:])) == UNKNOWN
    # The deny token cannot be turned into an allow by changing the prefix.
    assert approvals.press(_query("a:" + deny[2:])) == UNKNOWN
    assert chat.answers == []


def test_an_expired_token_does_not_answer():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 60)
    allow, _ = _datas(approvals.buttons("c1", "p1", clock.now + 30))
    clock.now += 31
    assert approvals.press(_query(allow)) == EXPIRED
    assert chat.answers == []
    # Never longer than an hour, whatever the permission says.
    far, _ = _datas(approvals.buttons("c1", "p1", clock.now + 10 * 3600))
    clock.now += 3601
    assert approvals.press(_query(far)) == EXPIRED
    assert approvals.press(_query(far)) == EXPIRED       # burned: still only "expired"
    assert chat.answers == []
    assert approvals.buttons("c1", "p1", clock.now - 1) is None


def test_expired_between_lookup_and_answer_reports_expired():
    approvals, chat, clock = _setup()
    allow, _ = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    # The permission timed out in the chat (its 10-minute timer) before the press.
    assert approvals.press(_query(allow)) == EXPIRED
    # A conversation that is gone.
    allow2, _ = _datas(approvals.buttons("gone", "p2", clock.now + 600))
    assert approvals.press(_query(allow2)) == EXPIRED


def test_already_answered_on_the_web():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 600)
    allow, _ = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    assert chat.answer("p1", False)                       # the owner denied it on /chat
    assert approvals.press(_query(allow)) == ANSWERED
    assert chat.answers == [("p1", False)]


def _telegram(updates: list[dict], calls: list[dict]):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else {}
        method = str(request.url).rsplit("/", 1)[-1]
        calls.append({"method": method, "url": str(request.url), "json": body})
        if method == "getUpdates":
            batch = [u for u in updates if u["update_id"] >= body.get("offset", 0)]
            return httpx.Response(200, json={"ok": True, "result": batch})
        return httpx.Response(200, json={"ok": True, "result": True})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_poll_answers_the_press_and_removes_the_buttons():
    approvals, chat, clock = _setup()
    chat.ask("p1", clock.now + 600)
    allow, _ = _datas(approvals.buttons("c1", "p1", clock.now + 600))
    calls: list[dict] = []
    updates = [{"update_id": 50, "message": {"text": "allow", "chat": {"id": int(OWNER)}}},
               {"update_id": 51, "callback_query": _query(allow, chat="111", sender="111")},
               {"update_id": 52, "callback_query": _query(allow)}]
    with _telegram(updates, calls) as client:
        assert approvals.poll_once(client, timeout=0)
        assert chat.answers == [("p1", True)]
        methods = [c["method"] for c in calls]
        assert methods == ["getUpdates", "answerCallbackQuery", "editMessageReplyMarkup"]
        assert calls[0]["json"]["allowed_updates"] == ["callback_query"]
        assert calls[1]["json"]["text"] == "Allowed once."
        assert calls[2]["json"] == {"chat_id": OWNER, "message_id": 7, "reply_markup": {"inline_keyboard": []}}
        # The next poll starts after the last update: nothing is handled twice.
        calls.clear()
        assert approvals.poll_once(client, timeout=0)
        assert calls[0]["json"]["offset"] == 53 and len(calls) == 1


def test_telegram_errors_never_show_the_token(caplog):
    approvals, _, _ = _setup()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text=f"bad token {TOKEN}")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert approvals.poll_once(client, timeout=0) is False
    assert TOKEN not in caplog.text and "***" in caplog.text


def test_the_poller_stays_off_telegram_until_a_button_is_sent():
    calls: list[dict] = []
    approvals = TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat=lambda _id: None,
                                  client_factory=lambda: _telegram([], calls))
    approvals.start()
    try:
        time.sleep(0.2)
        assert calls == []
        approvals.buttons("c1", "p1", time.time() + 600)
        deadline = time.time() + 5
        while not calls and time.time() < deadline:
            time.sleep(0.02)
        assert calls and calls[0]["method"] == "getUpdates"
    finally:
        approvals.stop()


def test_reminder_carries_the_buttons_and_webhook_does_not():
    approvals, chat, clock = _setup()
    sent: list[dict] = []
    done = threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append({"url": str(request.url), "json": json.loads(request.content.decode())})
        if len(sent) == 2:
            done.set()
        return httpx.Response(200, json={"ok": True})
    notifier = Notifier(telegram_bot_token=TOKEN, telegram_chat_id=OWNER, webhook_url="https://ntfy.example/t",
                        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    notifier.approvals = approvals
    notifier.notify_permission({"chat_id": "c1", "id": "p1", "expires": clock.now + 600,
                                "agent_label": "Codex", "command": "pytest -q"})
    assert done.wait(5)
    tg = next(s for s in sent if "api.telegram.org" in s["url"])
    hook = next(s for s in sent if "ntfy.example" in s["url"])
    assert tg["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"].startswith("a:")
    assert "Use the buttons below" in tg["json"]["text"]
    assert "reply_markup" not in hook["json"]
    # Without an id there is nothing to bind a button to: the old reminder.
    sent.clear()
    done.clear()
    notifier.notify_permission({"agent": "codex"})
    assert done.wait(5)
    tg = next(s for s in sent if "api.telegram.org" in s["url"])
    assert "reply_markup" not in tg["json"] and "Open /chat" in tg["json"]["text"]


def test_real_conversation_allowed_from_telegram(tmp_path):
    """End to end with the fake ACP agent: the reminder's Allow once answers the real question."""
    calls: list[dict] = []
    reminders: list[dict] = []
    reminded = threading.Event()
    chats = AgentChats(command=lambda: [sys.executable, str(FAKE_ACP)], data_dir=tmp_path,
                       on_permission_wait=lambda info: (reminders.append(info), reminded.set()),
                       permission_notify_after=0.05, reap_interval=0)
    approvals = TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat=chats.get)
    folder = tmp_path / "repo"
    folder.mkdir()
    chat = chats.create(folder, "repo", "opencode-go/glm-5.3", "default", "host", "opencode")
    try:
        chat.prompt("write a file")
        assert reminded.wait(5)
        info = reminders[0]
        assert info["chat_id"] == chat.id and info["id"] in chat.pending and info["expires"]
        allow, _ = _datas(approvals.buttons(info["chat_id"], info["id"], info["expires"]))
        updates = [{"update_id": 1, "callback_query": _query(allow)}]
        with _telegram(updates, calls) as client:
            assert approvals.poll_once(client, timeout=0)
        done = [e for e in chat.events if e.get("type") == "permission_done" and e.get("id") == info["id"]]
        assert done and done[0]["outcome"] == "allowed"
        assert calls[1]["json"]["text"] == "Allowed once."
    finally:
        chats.close(chat.id)


def test_app_wires_the_buttons_only_with_telegram_and_the_switch(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path, self_update=False,
                                  telegram_bot_token=TOKEN, telegram_chat_id=OWNER))
    assert isinstance(app.state.ctx.notifier.approvals, TelegramApprovals)
    off = web.create_app(Settings(data_dir=tmp_path / "off", self_update=False, telegram_bot_token=TOKEN,
                                  telegram_chat_id=OWNER, telegram_approvals=False))
    assert off.state.ctx.notifier.approvals is None
    none = web.create_app(Settings(data_dir=tmp_path / "none", self_update=False))
    assert none.state.ctx.notifier.approvals is None


def test_local_model_permission_wait_sends_one_telegram_reminder(tmp_path):
    calls: list[dict] = []
    delivered = threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content.decode()))
        delivered.set()
        return httpx.Response(200, json={"ok": True, "result": True})

    app = web.create_app(Settings(data_dir=tmp_path, self_update=False,
                                  telegram_bot_token=TOKEN, telegram_chat_id=OWNER))
    ctx = app.state.ctx
    ctx.notifier._client_factory = lambda: httpx.Client(transport=httpx.MockTransport(handler))
    ctx.local_harness.notify_delay = 0.01
    run = ctx.local_harness.create(model_id="qwen", model_name="Qwen", folder_label="owner/repo")
    try:
        run.register_permission("write_file: notes.txt")
        assert delivered.wait(5)
        assert len(calls) == 1
        text = calls[0]["text"]
        assert calls[0]["chat_id"] == OWNER
        assert "Approval waiting · local:Qwen" in text
        assert "Folder: owner/repo" in text
        assert "write_file: notes.txt" in text
        assert "Open /chat" in text
    finally:
        ctx.local_harness.close_all()
