"""LE-19: one message a day about today's session (docs/learning.md#a-reminder-a-day-le-19-2026-12-22)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from baton import db
from baton.learn_reminder import META_KEY, LearnReminder, Waiting, message
from baton.notify import Notifier
from baton.notify_preferences import NotificationPreferences
from baton.routes.learn_session import waiting
from test_learn_review import Clock, at, client_at, reviews
from test_learn_progress import CHECK1, send_check, token


class Telegram:
    """What Telegram got; ``fail`` answers 500."""

    def __init__(self):
        self.sent: list[dict] = []
        self.fail = False

    def client(self) -> httpx.Client:
        def handle(request):
            if self.fail:
                return httpx.Response(500)
            self.sent.append(json.loads(request.content))
            return httpx.Response(200)
        return httpx.Client(transport=httpx.MockTransport(handle))


TODAY = Waiting(reviews=3, new=2)


def make(tmp_path, *, has: Waiting | None = TODAY, public: str = "", **prefs):
    telegram, clock = Telegram(), Clock(at(1, 8, 0))
    notifier = Notifier(telegram_bot_token="dummy-token", telegram_chat_id="1", data_dir=tmp_path, lang="es",
                        app_name="Huo", public_url=public, client_factory=telegram.client)
    notifier.set_preferences(NotificationPreferences(**prefs))
    state = SimpleNamespace(has=has, asked=0)

    def ask():
        state.asked += 1
        return state.has
    return LearnReminder(notifier, tmp_path, ask, clock=clock), telegram, clock, state


# --- when it speaks ------------------------------------------------------------------------

def test_one_message_a_day_from_the_time_he_chose(tmp_path):
    reminder, telegram, clock, state = make(tmp_path)
    assert not reminder.tick() and state.asked == 0            # 08:00
    clock.set(1, 8, 59)
    assert not reminder.tick()
    clock.set(1, 9, 0)
    assert reminder.tick()
    clock.set(1, 9, 1)
    assert not reminder.tick()
    again = LearnReminder(reminder.notifier, tmp_path, reminder.waiting, clock=clock)      # a restart
    assert not again.tick()
    assert len(telegram.sent) == 1
    clock.set(2, 9, 0)
    assert again.tick() and len(telegram.sent) == 2


def test_a_computer_that_was_off_reminds_when_it_comes_back(tmp_path):
    reminder, telegram, clock, _ = make(tmp_path)
    clock.set(1, 17, 40)
    assert reminder.tick() and len(telegram.sent) == 1


def test_nothing_to_do_is_silence_for_the_whole_day(tmp_path):
    reminder, telegram, clock, state = make(tmp_path, has=None)
    clock.set(1, 9, 0)
    assert not reminder.tick()
    state.has = Waiting(new=5)
    clock.set(1, 18, 0)
    assert not reminder.tick() and state.asked == 1 and telegram.sent == []


def test_it_waits_until_quiet_hours_end(tmp_path, monkeypatch):
    reminder, telegram, clock, _ = make(tmp_path, learn_at="07:00", quiet_enabled=True)     # quiet until 07:30
    # Sending looks at the hours again, with the time it is: here that of the test, or this fails every night.
    is_quiet = NotificationPreferences.is_quiet
    monkeypatch.setattr(NotificationPreferences, "is_quiet",
                        lambda self, now=None: is_quiet(self, now or datetime.fromtimestamp(clock(), timezone.utc)))
    clock.set(1, 7, 0)
    assert not reminder.tick()
    clock.set(1, 7, 30)
    assert reminder.tick()
    assert "disable_notification" not in telegram.sent[0]


@pytest.mark.parametrize("off", ["switch", "channels"])
def test_off_or_nowhere_to_send_asks_nothing(tmp_path, off):
    reminder, telegram, clock, state = make(tmp_path, learn=off != "switch")
    if off == "channels":
        reminder.notifier.telegram_bot_token = ""
    clock.set(1, 12, 0)
    assert not reminder.tick() and state.asked == 0 and telegram.sent == []
    assert db.meta_value(tmp_path, META_KEY) == ""             # switched on later today, it still speaks


def test_a_message_that_fails_is_tried_again_ten_minutes_later(tmp_path):
    reminder, telegram, clock, state = make(tmp_path)
    telegram.fail = True
    clock.set(1, 9, 0)
    assert not reminder.tick()
    telegram.fail = False
    clock.set(1, 9, 5)
    assert not reminder.tick() and state.asked == 1
    clock.set(1, 9, 10)
    assert reminder.tick() and len(telegram.sent) == 1


# --- what it says --------------------------------------------------------------------------

@pytest.mark.parametrize("has,text", [
    (Waiting(reviews=3, new=2), "5 preguntas · unos 5 min\nDe repaso: 3 · Nuevas: 2"),
    (Waiting(reviews=4), "4 preguntas · unos 4 min\nDe repaso: 4"),
    (Waiting(new=1), "1 pregunta · 1 min\nNuevas: 1"),
    (Waiting(place=3, total=5), "Vas por la pregunta 3 de 5"),
])
def test_the_text(has, text):
    assert message(has, "es", "Huo") == ("📚 Huo · Sesión de hoy", text)


def test_the_link_is_a_button_with_a_public_address_and_text_without(tmp_path):
    reminder, telegram, clock, _ = make(tmp_path)
    clock.set(1, 9, 0)
    reminder.tick()
    assert telegram.sent[0]["text"].endswith("\nhttp://127.0.0.1:8787/learn/session")
    (tmp_path / "public").mkdir()
    reminder, telegram, clock, _ = make(tmp_path / "public", public="https://huo.example.ts.net")
    clock.set(1, 9, 0)
    reminder.tick()
    assert "http" not in telegram.sent[0]["text"]
    assert telegram.sent[0]["reply_markup"]["inline_keyboard"] == [
        [{"text": "Sesión de hoy", "url": "https://huo.example.ts.net/learn/session"}]]


# --- what there is to do, from his answers ----------------------------------------------------

def test_waiting_follows_the_session(tmp_path):
    client, clock = client_at(tmp_path)
    ctx = client.app.state.ctx
    first = waiting(ctx)
    assert first.reviews == 0 and first.new > 0 and first.place == 0
    send_check(client, CHECK1, [1])                            # a miss: tomorrow it is a review
    reviews(client).queue(ctx.learning.get())
    clock.set(2)
    assert waiting(ctx).reviews > 0
    client.post("/learn/session/start", data={"csrf": token(client)})
    begun = waiting(ctx)
    assert begun.place == 1 and begun.total > 0
    with db.connect(ctx.settings.data_dir) as conn:            # every question answered
        items = json.loads(conn.execute("SELECT items FROM learn_sessions").fetchone()[0])
        done = json.dumps([item | {"at": clock(), "correct": True} for item in items])
        conn.execute("UPDATE learn_sessions SET items = ?, finished_at = ?", (done, clock()))
    assert waiting(ctx) is None
    clock.set(3)
    assert waiting(ctx) is not None                            # a new day


def test_without_learn_there_is_nothing_waiting(tmp_path):
    from fastapi.testclient import TestClient

    from baton import web
    from baton.config import Settings
    app = web.create_app(Settings(data_dir=tmp_path, self_update=False, telegram_bot_token="dummy-token",
                                  telegram_chat_id="1"))
    assert waiting(app.state.ctx) is None
    page = TestClient(app).get("/settings").text
    assert 'name="chats"' in page and 'name="learn_at"' not in page


# --- the setting -----------------------------------------------------------------------------

def test_the_switch_and_the_time_are_saved_with_the_other_notices(tmp_path):
    client, _ = client_at(tmp_path)
    notifier = client.app.state.ctx.notifier
    form = {"csrf": token(client), "task_mode": "all"}
    assert notifier.preferences.learn and notifier.preferences.learn_at == "09:00"
    url = "/machines/notify/preferences"
    assert client.post(url, data=form | {"learn": "on", "learn_at": "25:00"}).status_code == 400
    client.post(url, data=form | {"learn": "on", "learn_at": "20:15"})
    assert notifier.preferences.learn and notifier.preferences.learn_at == "20:15"
    client.post(url, data=form | {"learn_at": "20:15"})
    assert not notifier.preferences.learn
    client.post(url, data=form)                                # a form without it (Learn is off) keeps what he chose
    assert not notifier.preferences.learn and notifier.preferences.learn_at == "20:15"


def test_the_minute_step_is_there(tmp_path):
    client, _ = client_at(tmp_path)
    assert isinstance(client.app.state.ctx.learn_reminder, LearnReminder)
