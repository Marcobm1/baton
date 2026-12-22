"""GN-189: snooze a machine alert for a while from Telegram and `/machines`."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from baton import alert_snooze, web
from baton.alerts import AlertEngine, AlertThresholds
from baton.config import Settings
from baton.notify import Notifier
from baton.notify_preferences import NotificationPreferences
from baton.telegram_approvals import EXPIRED, FAILED, IGNORED, SNOOZED, UNKNOWN, TelegramApprovals

TOKEN = "123456:SECRET_BOT_TOKEN"
OWNER = "987654321"
MADRID = ZoneInfo("Europe/Madrid")
# 2026-12-09 15:30 in Madrid.
T0 = datetime(2026, 12, 9, 15, 30, tzinfo=MADRID).timestamp()


def _card(*, ram: float = 40.0, status: str = "online", logins: list[dict] | None = None) -> dict:
    return {"id": "local", "name": "My PC", "local": True, "status": status, "age_s": 600.0,
            "metrics": {"ram_pct": ram, "disk_pct": 50.0, "gpu": None,
                        "net": {"rx_bps": 0.0, "tx_bps": 0.0}, "logins": logins or []}}


def _engine(tmp_path, sent: list, resolved: list | None = None) -> AlertEngine:
    return AlertEngine(tmp_path, thresholds=AlertThresholds(confirm_strikes=1, cooldown_seconds=0),
                       on_opened=sent.append, on_resolved=(resolved.append if resolved is not None else None))


# ------------------------------------------------------------ the window
def test_snooze_lengths_and_clock_text():
    prefs = NotificationPreferences()
    assert alert_snooze.until_for("1h", prefs, T0) == T0 + 3600
    assert alert_snooze.until_for("4h", prefs, T0) == T0 + 4 * 3600
    morning = alert_snooze.until_for("morning", prefs, T0)
    assert datetime.fromtimestamp(morning, MADRID) == datetime(2026, 12, 10, 8, 0, tzinfo=MADRID)
    # Before 08:00 "until 08:00" is this morning, not the day after.
    early = datetime(2026, 12, 9, 2, 0, tzinfo=MADRID).timestamp()
    assert datetime.fromtimestamp(alert_snooze.until_for("morning", prefs, early), MADRID).day == 9
    assert alert_snooze.clock_text(T0 + 3600, "Europe/Madrid") == "16:30"
    with pytest.raises(ValueError):
        alert_snooze.until_for("forever", prefs, T0)


def test_a_snoozed_alert_is_recorded_but_not_sent_until_the_window_ends(tmp_path):
    sent: list[dict] = []
    engine = _engine(tmp_path, sent)
    engine.snooze("local", "ram_high", T0 + 3600, machine_name="My PC", now=T0)

    opened = engine.evaluate([_card(ram=93.0)], now=T0 + 10)
    assert len(opened) == 1 and sent == []                        # recorded, not sent
    active = engine.active_alerts(now=T0 + 10)
    assert active[0]["kind"] == "ram_high" and active[0]["snoozed_until"] == T0 + 3600
    # Only that kind is snoozed: the same machine's disk still reaches the owner.
    engine.evaluate([_card(ram=93.0) | {"metrics": {**_card(ram=93.0)["metrics"], "disk_pct": 95.0}}],
                    now=T0 + 20)
    assert [a["kind"] for a in sent] == ["disk_high"]

    # After the window a new RAM alert is sent again.
    engine.evaluate([_card(ram=40.0)], now=T0 + 3700)            # clears
    sent.clear()
    engine.evaluate([_card(ram=93.0)], now=T0 + 3800)
    assert [a["kind"] for a in sent] == ["ram_high"]
    assert engine.active_snoozes(now=T0 + 3800) == []             # the lapsed snooze is gone


def test_escalation_and_recovery_are_held_back_too(tmp_path):
    sent: list[dict] = []
    resolved: list[dict] = []
    engine = _engine(tmp_path, sent, resolved)
    engine.snooze("local", "ram_high", T0 + 3600, now=T0)
    engine.evaluate([_card(ram=91.0)], now=T0 + 1)                  # warn
    assert engine.evaluate([_card(ram=97.0)], now=T0 + 2)[0]["escalated"] is True
    assert sent == []

    engine.snooze("docker", "docker_down", T0 + 3600, now=T0)
    assert engine.set_condition(machine_id="docker", machine_name="Docker", kind="docker_down",
                                down_message="down", now=T0 + 3) == "opened"
    assert engine.set_condition(machine_id="docker", machine_name="Docker", kind="docker_down",
                                down_message=None, ok_message="back", now=T0 + 4) == "resolved"
    assert sent == [] and resolved == []


def test_unmute_ends_the_snooze(tmp_path):
    engine = _engine(tmp_path, [])
    engine.snooze("local", "ram_high", T0 + 3600, now=T0)
    assert engine.snoozed_until("local", "ram_high", now=T0) == T0 + 3600
    assert engine.unsnooze("local", "ram_high") is True
    assert engine.snoozed_until("local", "ram_high", now=T0) is None
    assert engine.unsnooze("local", "ram_high") is False


def test_new_login_alerts_cannot_be_snoozed(tmp_path):
    engine = _engine(tmp_path, [])
    with pytest.raises(ValueError):
        engine.snooze("local", "login_unusual", T0 + 3600, now=T0)
    with pytest.raises(ValueError):
        alert_snooze.apply(engine, NotificationPreferences(), machine_id="local",
                           kind="login_unusual", choice="1h", now=T0)
    with pytest.raises(ValueError):
        engine.snooze("local", "ram_high", T0 - 1, now=T0)       # must end in the future


# ------------------------------------------------------------ Telegram buttons
def _approvals(snoozed: list, **kw) -> TelegramApprovals:
    def on_snooze(machine_id, machine_name, kind, choice):
        snoozed.append((machine_id, machine_name, kind, choice))
        return "16:30"
    return TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat=lambda _id: None,
                             on_snooze=kw.pop("on_snooze", on_snooze), **kw)


def _query(data: str, *, chat: str = OWNER, sender: str = OWNER) -> dict:
    return {"id": "q9", "data": data, "from": {"id": int(sender)},
            "message": {"message_id": 41, "chat": {"id": int(chat)}}}


def _telegram(updates: list[dict], calls: list[dict]):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else {}
        method = str(request.url).rsplit("/", 1)[-1]
        calls.append({"method": method, "json": body})
        if method == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": [
                u for u in updates if u["update_id"] >= body.get("offset", 0)]})
        return httpx.Response(200, json={"ok": True, "result": True})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_snooze_buttons_three_lengths_and_none_for_logins():
    approvals = _approvals([])
    markup = approvals.snooze_buttons("local", "ram_high", "My PC")
    row = markup["inline_keyboard"][0]
    assert [b["text"] for b in row] == ["🔕 1 h", "🔕 4 h", "🔕 Until 08:00"]
    assert all(b["callback_data"].startswith("s:") and len(b["callback_data"]) <= 64 for b in row)
    assert "local:" not in json.dumps(markup) and "ram_high" not in json.dumps(markup)     # only random tokens, where "ram" may come up
    assert approvals.snooze_buttons("local", "login_unusual") is None
    assert approvals.waiting() == 3
    assert TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat=lambda _id: None
                             ).snooze_buttons("local", "ram_high") is None     # nothing wired


def test_press_snoozes_once_and_burns_the_other_buttons():
    snoozed: list = []
    approvals = _approvals(snoozed)
    row = approvals.snooze_buttons("local", "ram_high", "My PC")["inline_keyboard"][0]
    assert approvals.press_snooze(_query(row[1]["callback_data"], chat="111", sender="111")) == (IGNORED, "")
    assert approvals.press_snooze(_query(row[1]["callback_data"])) == (SNOOZED, "16:30")
    assert snoozed == [("local", "My PC", "ram_high", "4h")]
    assert approvals.press_snooze(_query(row[1]["callback_data"]))[0] == UNKNOWN
    assert approvals.press_snooze(_query(row[0]["callback_data"]))[0] == UNKNOWN
    assert approvals.press_snooze(_query("s:made-up"))[0] == UNKNOWN
    assert approvals.waiting() == 0 and len(snoozed) == 1


def test_expired_or_failing_snooze_buttons():
    now = [T0]
    approvals = _approvals([], clock=lambda: now[0])
    row = approvals.snooze_buttons("local", "ram_high")["inline_keyboard"][0]
    now[0] += 13 * 3600
    assert approvals.press_snooze(_query(row[0]["callback_data"]))[0] == EXPIRED
    assert approvals.waiting() == 0                                                 # dropped on expiry

    def boom(*_a):
        raise RuntimeError("db locked")
    failing = _approvals([], on_snooze=boom)
    row = failing.snooze_buttons("local", "ram_high")["inline_keyboard"][0]
    assert failing.press_snooze(_query(row[0]["callback_data"]))[0] == FAILED
    assert failing.reply_text(FAILED) == "Could not snooze it."


def test_poll_replies_once_with_snoozed_until_and_removes_the_buttons():
    snoozed: list = []
    approvals = _approvals(snoozed)
    data = approvals.snooze_buttons("local", "ram_high")["inline_keyboard"][0][0]["callback_data"]
    calls: list[dict] = []
    updates = [{"update_id": 70, "callback_query": _query(data)},
               {"update_id": 71, "callback_query": _query(data)}]        # a double tap
    with _telegram(updates, calls) as client:
        assert approvals.poll_once(client, timeout=0)
    methods = [c["method"] for c in calls]
    assert methods == ["getUpdates", "answerCallbackQuery", "editMessageReplyMarkup", "sendMessage",
                       "answerCallbackQuery", "editMessageReplyMarkup"]
    assert calls[1]["json"]["text"] == "Snoozed until 16:30"
    reply = calls[3]["json"]
    assert reply["text"] == "🔕 Snoozed until 16:30." and reply["disable_notification"] is True
    assert reply["reply_parameters"] == {"message_id": 41}
    assert calls[4]["json"]["text"] == "This button no longer works."
    assert len(snoozed) == 1


def test_alert_message_carries_snooze_buttons_but_not_the_webhook():
    sent: list[dict] = []
    done = threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append({"url": str(request.url), "json": json.loads(request.content.decode())})
        if len(sent) == 2:
            done.set()
        return httpx.Response(200, json={"ok": True})
    notifier = Notifier(telegram_bot_token=TOKEN, telegram_chat_id=OWNER, webhook_url="https://ntfy.example/t",
                        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    notifier.approvals = _approvals([])
    notifier.notify_alert({"id": 1, "machine_id": "local", "machine_name": "My PC", "kind": "ram_high",
                           "severity": "warn", "message": "High RAM usage: 93%."})
    assert done.wait(5)
    tg = next(s for s in sent if "api.telegram.org" in s["url"])
    hook = next(s for s in sent if "ntfy.example" in s["url"])
    assert tg["json"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"].startswith("s:")
    assert "reply_markup" not in hook["json"]
    # A new login keeps its plain message.
    sent.clear()
    done.clear()
    notifier.notify_alert({"id": 2, "machine_id": "local", "kind": "login_unusual", "severity": "warn",
                           "message": "New login session detected: x@y"})
    assert done.wait(5)
    tg = next(s for s in sent if "api.telegram.org" in s["url"])
    assert "reply_markup" not in tg["json"]


def test_app_wires_snooze_to_the_alert_engine(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path, telegram_bot_token=TOKEN, telegram_chat_id=OWNER))
    ctx = app.state.ctx
    approvals = ctx.notifier.approvals
    row = approvals.snooze_buttons("local", "ram_high", "My PC")["inline_keyboard"][0]
    result, clock = approvals.press_snooze(_query(row[0]["callback_data"]))
    assert result == SNOOZED and len(clock) == 5 and clock[2] == ":"
    assert ctx.alerts.snoozed_until("local", "ram_high") is not None


# ------------------------------------------------------------ /machines
def test_machines_page_snooze_and_unmute(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path))
    ctx = app.state.ctx
    offline = {"id": "srv-9", "name": "VPS", "local": False, "status": "offline", "age_s": 300.0, "metrics": {}}
    aid = ctx.alerts.evaluate([offline])[0]["id"]
    with TestClient(app) as client:
        page = client.get("/machines").text
        assert f'action="/machines/alerts/{aid}/snooze"' in page and "Until 08:00" in page
        assert "Snoozed alerts" not in page
        csrf = ctx.csrf_token
        assert client.post(f"/machines/alerts/{aid}/snooze", data={"csrf": "bad", "duration": "1h"}
                           ).status_code == 403
        assert client.post(f"/machines/alerts/{aid}/snooze", data={"csrf": csrf, "duration": "forever"}
                           ).status_code == 400
        r = client.post(f"/machines/alerts/{aid}/snooze", data={"csrf": csrf, "duration": "1h"},
                        follow_redirects=False)
        assert r.status_code == 303
        assert ctx.alerts.snoozed_until("srv-9", "offline") is not None
        page = client.get("/machines").text
        assert "Snoozed alerts (1)" in page and "Snoozed until" in page and ">Unmute<" in page
        assert 'data-snooze="srv-9|offline"' in page
        r = client.post("/machines/snoozes/unmute", data={"csrf": csrf, "machine_id": "srv-9", "kind": "offline"},
                        follow_redirects=False)
        assert r.status_code == 303
        assert ctx.alerts.snoozed_until("srv-9", "offline") is None
        assert "Snoozed alerts" not in client.get("/machines").text


def test_login_alert_row_has_no_snooze_buttons(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path))
    ctx = app.state.ctx
    engine = ctx.alerts
    engine.evaluate([_card(logins=[{"user": "me", "host": "local"}])])
    aid = engine.evaluate([_card(logins=[{"user": "me", "host": "local"},
                                         {"user": "eve", "host": "1.2.3.4"}])])[0]["id"]
    with TestClient(app) as client:
        page = client.get("/machines").text
        assert f"/machines/alerts/{aid}/ack" in page
        assert f"/machines/alerts/{aid}/snooze" not in page
        r = client.post(f"/machines/alerts/{aid}/snooze", data={"csrf": ctx.csrf_token, "duration": "1h"})
        assert r.status_code == 400
