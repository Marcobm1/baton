"""HX-128: he writes to a conversation or to a helper from Telegram, and its answer comes back there."""

from __future__ import annotations

import json
import logging
import time

import httpx
import pytest

from baton import aides, db, own_settings
from baton.i18n import strings
from baton.routes.telegram_write import Sends
from baton.telegram_approvals import TelegramApprovals
from baton.telegram_write import AN_HOUR, NotSent, Place, Sent, Writer, in_words
from test_agents_phase2 import _wait
from test_gn178_confirm_container import CLAUDE, env  # noqa: F401
from test_hx78_outside import Site

T = strings("en")
BOT, HIM = "777:SECRET_BOT_TOKEN", "4242"


class Telegram:
    """What Telegram is told, and what it has for Huo."""

    def __init__(self):
        self.said, self.updates, self.last = [], [], 1000

    def __call__(self, request: httpx.Request) -> httpx.Response:
        method, body = request.url.path.rsplit("/", 1)[-1], json.loads(request.content or b"{}")
        if method == "getUpdates":
            self.asked, now, self.updates = body, self.updates, []
            return httpx.Response(200, json={"ok": True, "result": now})
        self.last += 1
        self.said.append((method, body))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": self.last}})

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self))

    def texts(self):
        return [body["text"] for method, body in self.said if method == "sendMessage"]

    def buttons(self):
        return [(row[0]["text"], row[0]["callback_data"]) for row in next(b["reply_markup"]["inline_keyboard"] for m, b in reversed(self.said) if m == "sendMessage" and "reply_markup" in b)]


class Places:
    """Two conversations and a helper, where what is sent is kept."""

    def __init__(self):
        self.sent, self.fails = [], None

    def places(self):
        return [Place("chat:one", "Fix the form", "web"), Place("chat:two", "Notes", "docs"), Place("aide:a1", "Lookout", T["tg_new"])]

    def send(self, key, text, message_id):
        if self.fails:
            raise self.fails
        self.sent.append((key, text, message_id))
        return Sent("one" if key == "chat:one" else "two", "Fix the form" if key == "chat:one" else "Notes")


class Bot:
    def __init__(self, data, *, chat_id=HIM, sends=None):
        self.telegram, self.places, self.now, self.on, self.count = Telegram(), sends or Places(), time.time(), True, 0
        self.approvals = TelegramApprovals(bot_token=BOT, chat_id=chat_id, find_chat=lambda _id: None, client_factory=self.telegram.client, clock=lambda: self.now)
        self.writer = self.approvals.writer = Writer(data_dir=data, bot_token=BOT, chat_id=chat_id, on=lambda: self.on, sends=self.places, words=lambda: T,
                                                     post=self.approvals.call, asks=self.approvals.asks, clock=lambda: self.now, run=lambda job: job())

    def message(self, text="", **more):
        self.count += 1
        return {"message_id": self.count, "date": int(self.now), "chat": {"id": int(HIM), "type": "private"}, "from": {"id": int(HIM), "is_bot": False}, **({"text": text} if text else {}), **more}

    def writes(self, text="", **more):
        message = self.message(text, **more)
        self.give({"update_id": self.count, "message": message})
        return message["message_id"]

    def give(self, update):
        self.telegram.updates.append(update)
        with self.telegram.client() as client:
            assert self.approvals.poll_once(client, timeout=0)

    def press(self, data, sender=HIM):
        self.give({"update_id": 5000, "callback_query": {"id": "q", "data": data, "from": {"id": int(sender)}, "message": {"message_id": self.telegram.last, "chat": {"id": int(sender)}}}})


@pytest.fixture
def data(tmp_path):
    with db.connect(tmp_path) as conn:
        for ident, title in (("one", "Fix the form"), ("two", "Notes")):
            conn.execute("INSERT INTO chat_threads (id, title, agent, model, effort, folder_key, folder_label, mode, session_id, created_at, updated_at) VALUES (?, ?, 'codex', '', '', 'scratch', 'scratch', 'confirm', '', 1, 1)", (ident, title))
    return tmp_path


@pytest.fixture
def bot(data):
    return Bot(data)


# ------------------------------------------------------------------ for whom

def test_it_asks_for_whom_and_goes_on_with_that_one(bot):
    first = bot.writes("Is the form done?")
    assert bot.places.sent == [] and bot.telegram.texts() == [T["tg_whom"]]
    names = bot.telegram.buttons()
    assert [name for name, _ in names] == ["Fix the form · web", "Notes · docs", f"Lookout · {T['tg_new']}"]
    assert not any("one" in data or "a1" in data.split(":")[0] for _, data in names)             # a button says nothing of whose it is
    bot.press(names[0][1])
    assert bot.places.sent == [("chat:one", "Is the form done?", first)]
    assert ("editMessageText", T["tg_to"].format(name="Fix the form")) in [(m, b.get("text")) for m, b in bot.telegram.said]
    assert bot.telegram.said[-1] == ("setMessageReaction", {"chat_id": HIM, "message_id": first, "reaction": [{"type": "emoji", "emoji": "👀"}]})
    # The next one goes there too, for a while; and a button works once.
    second = bot.writes("And the tests?")
    assert bot.places.sent[-1] == ("chat:one", "And the tests?", second)
    bot.press(names[0][1])
    assert len(bot.places.sent) == 2 and bot.telegram.said[-2] == ("answerCallbackQuery", {"callback_query_id": "q", "text": T["tg_gone"]})
    bot.now += 31 * 60
    bot.writes("Hello again")
    assert len(bot.places.sent) == 2 and bot.telegram.texts()[-1] == T["tg_whom"]


def test_an_answer_to_a_message_goes_to_its_conversation(bot, data):
    bot.writer.remember(900, "two")
    ident = bot.writes("Add this", reply_to_message={"message_id": 900})
    assert bot.places.sent == [("chat:two", "Add this", ident)]
    # What comes back can be answered as well, and Huo may have started again in between.
    bot.writer.answered(ident, "two", "Notes", "Added.")
    assert bot.telegram.texts()[-1] == "💬 Notes\n\nAdded." and bot.telegram.said[-1][1]["reply_parameters"]["message_id"] == ident
    again = Bot(data)
    again.count = ident
    again.writes("Thanks", reply_to_message={"message_id": bot.telegram.last})
    assert again.places.sent[0][:2] == ("chat:two", "Thanks")
    # One about nothing that is known asks.
    again.now += 3600
    again.writes("What?", reply_to_message={"message_id": 55})
    assert again.telegram.texts() == [T["tg_whom"]]


def test_he_can_choose_first_and_write_later(bot):
    bot.writes("/chats")
    bot.press(bot.telegram.buttons()[2][1])
    assert bot.places.sent == []
    ident = bot.writes("Look at the checks")
    assert bot.places.sent == [("aide:a1", "Look at the checks", ident)]
    bot.writes("And now?")
    assert bot.places.sent[-1][0] == "chat:two"                     # the one that the helper began, not another
    bot.writes("/start")
    bot.writes("/permissions full")                                # no command of an agent goes through
    assert bot.telegram.texts()[-2:] == [T["tg_help"], T["tg_help"]] and len(bot.places.sent) == 2


# ------------------------------------------------------------------ what holds it

def test_off_nothing_is_fetched_nor_taken(bot):
    bot.on = False
    bot.writes("Hello")
    assert bot.telegram.asked["allowed_updates"] == ["callback_query"] and bot.telegram.said == [] == bot.places.sent
    bot.on = True
    bot.writes("Hello")
    assert "message" in bot.telegram.asked["allowed_updates"]
    data = bot.telegram.buttons()[0][1]
    bot.on = False
    bot.press(data)
    assert bot.places.sent == []


@pytest.mark.parametrize("other", [
    {"chat": {"id": 5, "type": "private"}, "from": {"id": 5}},                      # somebody else
    {"chat": {"id": -100, "type": "group"}, "from": {"id": int(HIM)}},              # a group he is in
    {"from": {"id": 5}}, {"from": {"id": int(HIM), "is_bot": True}}, {"from": None}, {"chat": None},
])
def test_what_is_not_from_him_is_dropped_without_a_word(bot, caplog, other):
    with caplog.at_level(logging.INFO):
        bot.writes("let me in, PLEASE-7", **other)
        bot.writes("let me in, PLEASE-7", **other)
    assert bot.telegram.said == [] == bot.places.sent
    assert "PLEASE-7" not in caplog.text and caplog.text.count("not from its owner") == 1
    bot.writes("Hello")                                             # and it does not take his turn
    data = bot.telegram.buttons()[0][1]
    bot.press(data, sender="5")
    assert bot.places.sent == []


def test_a_group_cannot_have_it(data):
    bot = Bot(data, chat_id="-100")
    assert not bot.writer.on and not bot.approvals.listens


def test_only_text_that_he_wrote(bot):
    bot.writes("Do this", forward_origin={"type": "user"})
    bot.writes("", photo=[{"file_id": "x"}], caption="Look")
    assert bot.telegram.texts() == [T["tg_forwarded"], T["tg_only_text"]] and bot.places.sent == []


def test_it_does_not_answer_a_permission(bot):
    bot.approvals._messages[("c", "p")] = type("Kept", (), {"message_id": 900})()
    bot.writes("yes", reply_to_message={"message_id": 900})
    assert bot.telegram.texts() == [T["tg_use_buttons"]] and bot.places.sent == []


def test_one_that_waited_is_asked_about_and_none_goes_twice(bot):
    bot.writes("Hello")
    bot.press(bot.telegram.buttons()[0][1])
    late = bot.message("Delete the old branch")
    bot.now += 11 * 60
    bot.give({"update_id": 60, "message": late})
    assert len(bot.places.sent) == 1 and bot.telegram.texts()[-1] == T["tg_late"]
    ident = bot.writes("Go on")
    bot.count -= 1
    bot.writes("Go on")                                             # Telegram gives it again after a restart
    assert [s[1:] for s in bot.places.sent] == [("Hello", 1), ("Go on", ident)]


def test_so_many_an_hour_and_what_fails_is_said(bot, caplog):
    bot.writes("0")
    bot.press(bot.telegram.buttons()[0][1])
    bot.places.fails = NotSent(T["tg_host"])
    bot.writes("1")
    assert bot.telegram.texts()[-1] == T["tg_host"]
    bot.places.fails = RuntimeError("C:/secret/path")
    bot.writes("2")
    assert bot.telegram.texts()[-1] == T["tg_failed"] and "secret" not in caplog.text
    bot.places.fails = None
    for n in range(3, AN_HOUR + 1):
        bot.writes(str(n))
    assert bot.telegram.texts()[-1] == T["tg_many"].format(n=AN_HOUR) and len(bot.places.sent) == AN_HOUR - 2


# ------------------------------------------------------------------ what comes back

def test_he_is_told_when_it_cannot_say_for_whom(bot, caplog, monkeypatch):
    def broken():
        raise OSError("the list of a private folder")

    monkeypatch.setattr(bot.places, "places", broken)
    bot.writes("Hello")
    assert bot.telegram.texts() == [T["tg_failed"]] and "OSError" in caplog.text and "private folder" not in caplog.text


def test_an_answer_is_told_in_words_and_without_keys(bot):
    said = """## Done

The **form** saves it: see [the pull request](https://github.com/o/r/pull/1) and `app.py`.

```python
x = 1 ** 2
```

```huo-helpers
{"secret": 1}
```
The key is ghp_abcdefghijklmnopqrstuvwxyz0123456789."""
    words = in_words(said, "in Huo")
    assert words.startswith("Done\n\nThe form saves it: see the pull request (https://github.com/o/r/pull/1) and app.py.\n\nx = 1") and "[in Huo]" in words and "secret" not in words
    bot.writer.answered(3, "one", "Fix", said)
    assert "ghp_abc" not in bot.telegram.texts()[-1]
    bot.writer.answered(3, "one", "Fix", "word " * 2000)
    assert len(bot.telegram.texts()[-1]) < 4000 and bot.telegram.texts()[-1].endswith(T["tg_longer"])
    bot.writer.answered(3, "one", "Fix", "", failed=True)
    assert bot.telegram.texts()[-1] == f"❌ Fix\n\n{T['tg_no_words']}"


def test_the_poller_listens_only_while_it_is_on(data):
    bot = Bot(data)
    bot.on = False
    methods = lambda: [method for method, _ in bot.telegram.said]  # noqa: E731
    bot.approvals.start()
    try:
        time.sleep(.1)
        assert not hasattr(bot.telegram, "asked")                   # with nothing to wait for, Telegram is left alone
        bot.on = True
        bot.approvals.look_again()
        _wait(lambda: "setMyCommands" in methods())
        bot.telegram.updates.append({"update_id": 9, "message": bot.message("Hello")})
        _wait(lambda: bot.telegram.texts() == [T["tg_whom"]])
        bot.on = False
        _wait(lambda: "deleteMyCommands" in methods())
        _wait(lambda: not bot.approvals._wake.is_set())
        assert methods().count("setMyCommands") == 1 == methods().count("deleteMyCommands")
    finally:
        bot.approvals.stop()


def test_a_bot_that_does_not_answer_is_asked_less_and_less():
    approvals = TelegramApprovals(bot_token=BOT, chat_id=HIM, find_chat=lambda _id: None)
    assert [approvals.pause(n) for n in (1, 2, 3, 9)] == [5, 10, 20, 60]
    approvals.on_snooze = lambda *_a: "08:00"
    approvals.snooze_buttons("pc", "disk_low")
    assert approvals.waiting() and approvals.pause(9) == 5           # a button that waits is not left waiting


# ------------------------------------------------------------------ all of it, with an agent

@pytest.fixture
def site(env):  # noqa: F811
    site = Site(env)
    site.bot = Bot(site.data, sends=Sends(lambda: site.ctx))
    site.bot.writer._on = lambda: own_settings.get(site.data, "telegram_write")
    notifier = site.ctx.notifier
    notifier.approvals, notifier.telegram_bot_token, notifier.telegram_chat_id, notifier._client_factory = site.bot.approvals, BOT, HIM, site.bot.telegram.client
    return site


def test_it_is_off_until_he_turns_it_on(site):
    assert not site.bot.approvals.listens
    page = site.owner.get("/settings").text
    assert 'id="own-telegram_write"' in page and T["own_telegram_write_hint"] in page
    site.owner.post("/machines/own", data={"csrf": site.headers["X-Baton-CSRF"], "key": "telegram_write", "value": "on"})
    assert site.bot.approvals.listens and site.bot.approvals._wake.is_set()


def test_a_message_reaches_the_agent_and_its_answer_comes_back(site):
    own_settings.put(site.data, "telegram_write", "on")
    chat, bot = site.his(), site.bot
    tid = chat._thread_id
    bot.writes("echo from the phone")
    names = [name for name, _ in bot.telegram.buttons()]
    assert len(names) == 1
    bot.press(bot.telegram.buttons()[0][1])
    _wait(lambda: any(text.startswith("💬") for text in bot.telegram.texts()))
    assert ("echo from the phone", "") in site.users(tid)           # as any message of his
    # A page that looks at it does not keep the answer from him, and it opens again if it was closed.
    site.close(site.live(tid))
    ident = bot.writes("again")
    _wait(lambda: sum(text.startswith("💬") for text in bot.telegram.texts()) == 2)
    back = [body for method, body in bot.telegram.said if method == "sendMessage"][-1]
    assert back["reply_parameters"]["message_id"] == ident and site.live(tid).mode == "confirm"


def test_never_one_that_works_without_a_container(site):
    own_settings.put(site.data, "telegram_write", "on")
    chat = site.his(mode="host")
    assert site.bot.places.places() == []
    site.bot.writer.remember(900, chat._thread_id)
    site.bot.writes("hello", reply_to_message={"message_id": 900})
    assert site.bot.telegram.texts()[-1] == T["tg_host"] and [text for text, _ in site.users(chat._thread_id)] == ["hola"]


def test_a_helper_begins_a_conversation(site):
    own_settings.put(site.data, "telegram_write", "on")
    aide = aides.save(site.data, {"name": "Lookout", "icon": "owl", "job": "Look", "agent": "claude-code", "model": CLAUDE["model"], "folder_key": "scratch", "asks": "each"})
    site.bot.writes("What is new?")
    site.bot.press(site.bot.telegram.buttons()[-1][1])
    _wait(lambda: any(text.startswith("💬") for text in site.bot.telegram.texts()))
    row = next(t for t in site.history.list_threads(limit=5) if t["aide_id"] == aide)
    assert ("What is new?", "") in site.users(row["id"])
