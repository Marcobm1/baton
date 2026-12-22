"""GN-158: Telegram lines for chat turns, goals and the usage limit, and a timed mute."""

import time
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient

from baton import web
from baton.chat_notify import attach, viewing
from baton.config import Settings
from baton.notify import Notifier
from baton.notify_preferences import NotificationPreferences


class FakeChat:
    def __init__(self, folder_key="owner/repo"):
        self.id, self.agent, self.folder_label = "c1", "claude-code", "repo"
        self.folder_key, self.goal, self.viewers = folder_key, None, 0
        self.log = []

    def emit(self, event_type, /, **data):
        self.log.append(event_type)


def chat_with_clock(**kwargs):
    chat, sent, now = FakeChat(**kwargs), [], [1000.0]
    attach(chat, sent.append, clock=lambda: now[0])
    return chat, sent, now


def test_long_turn_sends_one_line_and_a_short_one_only_to_his_devices():
    chat, sent, now = chat_with_clock()
    chat.emit("user", text="go")
    chat.emit("text", text="Finished the work.")
    now[0] += 30
    chat.emit("done", reason="end_turn")
    assert [s.get("short") for s in sent] == [True]         # HX-59: `Notifier.notify_chat` keeps it off Telegram
    sent.clear()
    chat.emit("user", text="again")
    now[0] += 150
    chat.emit("done", reason="end_turn")
    assert [s["kind"] for s in sent] == ["turn"] and "short" not in sent[0]
    assert sent[0]["repo"] == "owner/repo" and sent[0]["seconds"] == 150


def test_no_line_while_a_page_watches():
    chat, sent, now = chat_with_clock()
    chat.emit("user", text="go")
    now[0] += 300
    with viewing(chat):
        assert chat.viewers == 1
        chat.emit("done", reason="end_turn")
    assert chat.viewers == 0 and sent == []


def test_goal_end_and_limit_each_send_once():
    chat, sent, now = chat_with_clock()
    chat.emit("user", text="goal")
    chat.goal = {"state": "active"}
    now[0] += 500
    chat.emit("done", reason="end_turn")        # the goal decides, not the turn
    chat.goal = {"state": "ended"}
    chat.emit("goal", state="ended", reason="done", detail="")
    chat.emit("goal", state="ended", reason="message", detail="")   # he wrote: quiet
    assert [s["kind"] for s in sent] == ["goal_done"]
    chat.emit("user", text="more")
    chat.emit("error", text="usage limit reached", limit=True)
    chat.emit("goal", state="ended", reason="error", detail="")      # same event: no second line
    assert [s["kind"] for s in sent] == ["goal_done", "limit"]


def make_notifier(tmp_path, monkeypatch):
    notifier = Notifier(telegram_bot_token="dummy-token", telegram_chat_id="1", data_dir=tmp_path)
    sent = []
    monkeypatch.setattr(notifier, "send_async", lambda title, body, **kw: sent.append((title, body, kw)))
    return notifier, sent


def test_notifier_obeys_chats_switch_and_mute(tmp_path, monkeypatch):
    notifier, sent = make_notifier(tmp_path, monkeypatch)
    info = {"kind": "turn", "repo": "owner/repo", "agent": "codex", "folder": "repo", "text": "x\ny", "seconds": 130}
    notifier.notify_chat(info)
    assert len(sent) == 1 and "/chat" in sent[0][1] and "2 min" in sent[0][1]
    notifier.set_preferences(NotificationPreferences(chats=False))
    notifier.notify_chat(info)
    notifier.set_preferences(NotificationPreferences(task_mode="failures"))
    notifier.notify_chat(info)                                    # news is skipped in failures mode
    notifier.notify_chat({**info, "kind": "limit"})
    assert len(sent) == 2 and sent[1][2]["severity"] == "bad"


def test_timed_mute_silences_then_lapses(tmp_path, monkeypatch):
    notifier, sent = make_notifier(tmp_path, monkeypatch)
    prefs = NotificationPreferences().with_mute("Owner/Repo", 5000.0, now=1000.0)
    assert prefs.is_muted("owner/repo", now=4999.0) and not prefs.is_muted("owner/other", now=4999.0)
    assert not prefs.is_muted("owner/repo", now=5000.0)             # lapsed
    assert prefs.with_mute("owner/repo", None, now=1000.0).timed_mutes(now=1000.0) == {}
    task = SimpleNamespace(repo="owner/repo", status="failed", title="t", message="")
    notifier.set_preferences(NotificationPreferences().with_mute("owner/repo", time.time() + 3600))
    notifier.notify_chat({"kind": "limit", "repo": "owner/repo"})
    notifier.notify_task(task)
    assert sent == []
    notifier.set_preferences(NotificationPreferences().with_mute("owner/repo", time.time() - 1))
    notifier.notify_chat({"kind": "limit", "repo": "owner/repo"})
    assert len(sent) == 1


def test_until_tomorrow_is_next_0800_in_madrid():
    prefs = NotificationPreferences()
    evening = datetime(2026, 12, 8, 21, 0, tzinfo=timezone.utc)      # 22:00 Madrid
    assert datetime.fromtimestamp(prefs.tomorrow(evening), timezone.utc).isoformat() == "2026-12-09T07:00:00+00:00"
    early = datetime(2026, 12, 8, 5, 0, tzinfo=timezone.utc)         # 06:00 Madrid: today's 08:00
    assert datetime.fromtimestamp(prefs.tomorrow(early), timezone.utc).isoformat() == "2026-12-08T07:00:00+00:00"


def test_mute_form_saves_and_survives_a_preferences_save(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path, self_update=False,
                                  telegram_bot_token="dummy-token", telegram_chat_id="1"))
    notifier, csrf = app.state.ctx.notifier, app.state.ctx.csrf_token
    client = TestClient(app)
    action = "/machines/notify/mute"
    assert client.post(action, data={"repo": "owner/repo", "duration": "2h"}).status_code == 403
    done = client.post(action, data={"repo": "owner/repo", "duration": "2h", "csrf": csrf}, follow_redirects=False)
    assert done.status_code == 303
    assert notifier.preferences.is_muted("owner/repo")
    assert client.post(action, data={"repo": "nope", "duration": "2h", "csrf": csrf}).status_code == 400
    assert client.post(action, data={"repo": "owner/repo", "duration": "week", "csrf": csrf}).status_code == 400
    client.post("/machines/notify/preferences", data={"task_mode": "all", "chats": "on", "csrf": csrf})
    assert notifier.preferences.is_muted("owner/repo")               # the settings form keeps it
    client.post(action, data={"repo": "owner/repo", "duration": "off", "csrf": csrf})
    assert not notifier.preferences.is_muted("owner/repo")
