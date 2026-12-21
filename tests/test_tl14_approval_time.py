"""TL-14: approvals say when they end, and the owner chooses how long they wait.

A setting beside the notification settings (10 minutes, 1 hour or 4 hours) becomes
`permission_timeout` for every chat; the Telegram approval and question messages say
"Valid until HH:MM" in his zone.
"""
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from baton import agent_chat, db
from baton.agent_chat import PERMISSION_TIMEOUT, AgentChats
from baton.local_harness import LocalHarnessManager
from baton.notify import Notifier
from baton.notify_preferences import APPROVAL_MINUTES, META_KEY, NotificationPreferences
from test_agents_chat import create, env, finished, pending_permission, say  # noqa: F401

# 2026-12-20 13:02 in Madrid (UTC+1): a fixed moment so the clock in the text is known.
NOW = datetime(2026, 12, 20, 13, 2, tzinfo=ZoneInfo("Europe/Madrid")).timestamp()


def notifier(lang="en", **prefs) -> Notifier:
    n = Notifier(telegram_bot_token="123:TOK", telegram_chat_id="1", lang=lang)
    n.set_preferences(NotificationPreferences(**prefs))
    return n


def test_the_default_is_ten_minutes_as_before():
    prefs = NotificationPreferences()
    assert prefs.approval_minutes == 10 and prefs.approval_seconds == PERMISSION_TIMEOUT == 600
    assert AgentChats().permission_timeout == 600
    assert LocalHarnessManager().permission_timeout == 600


def test_preferences_saved_before_tl14_read_as_ten_minutes(tmp_path):
    db.set_meta_value(tmp_path, META_KEY, json.dumps({"task_mode": "failures"}))
    prefs = Notifier(data_dir=tmp_path).preferences
    assert prefs.task_mode == "failures" and prefs.approval_minutes == 10


@pytest.mark.parametrize("bad", [0, 5, 30, 600, True, "60"])
def test_only_the_three_choices_are_accepted(bad):
    with pytest.raises(ValueError, match="ntf_invalid_approval"):
        NotificationPreferences(approval_minutes=bad)


@pytest.mark.parametrize(("minutes", "clock"), [(10, "13:12"), (60, "14:02"), (240, "17:02")])
def test_the_approval_message_says_until_when_for_each_setting(minutes, clock):
    n = notifier(approval_minutes=minutes)
    info = {"agent_label": "Claude Code", "command": "pytest -q",
            "expires": NOW + n.preferences.approval_seconds}
    _, body = n.format_permission(info)
    assert f"Valid until {clock}. Then it is denied." in body
    _, with_buttons = n.format_permission(info, buttons=True)
    assert f"Valid until {clock}." in with_buttons
    assert "pytest -q" in body              # the command is still shown


def test_the_question_message_says_until_when_in_spanish():
    n = notifier(lang="es", approval_minutes=60)
    _, body = n.format_question({"agent_label": "Codex", "kind": "question",
                                 "questions": [], "title": "¿Qué rama?", "expires": NOW + 3600})
    assert "Válido hasta las 14:02." in body and "nunca se responde sola" in body


def test_the_clock_follows_his_zone():
    n = notifier(quiet_zone="America/New_York")
    _, body = n.format_permission({"command": "ls", "expires": NOW + 600})
    assert "Valid until 07:12." in body


def test_a_message_without_an_end_time_has_no_line():
    _, body = notifier().format_permission({"command": "ls"})
    assert "Valid until" not in body
    _, body = notifier().format_permission({"command": "ls", "expires": None})
    assert "Valid until" not in body


def test_the_setting_reaches_open_chats_and_running_local_turns():
    chats = AgentChats()

    class Open:
        permission_timeout = 600.0
    open_chat = Open()
    chats._chats["c1"] = open_chat
    chats.set_permission_timeout(3600)
    assert chats.permission_timeout == 3600 and open_chat.permission_timeout == 3600

    local = LocalHarnessManager()
    run = local.create(model_id="m", model_name="m")
    local.set_permission_timeout(14400)
    assert run.permission_timeout == 14400
    assert local.create(model_id="m", model_name="m").permission_timeout == 14400
    local.close_all()


def test_saving_the_setting_times_the_next_approval(env, monkeypatch):  # noqa: F811
    app_ctx = env["client"].app.state.ctx
    form = {"task_mode": "all", "quiet_start": "23:00", "quiet_end": "07:30",
            "quiet_zone": "Europe/Madrid", "muted_repos": "", "chats": "on",
            "subagent_threshold": "3", "approval_minutes": "60", "csrf": app_ctx.csrf_token}
    monkeypatch.setattr(app_ctx.machines, "list_machines", lambda **_: [])
    # The notification settings show once a channel is set up.
    monkeypatch.setattr(app_ctx.notifier, "telegram_bot_token", "123:TOK")
    monkeypatch.setattr(app_ctx.notifier, "telegram_chat_id", "1")
    r = env["client"].post("/machines/notify/preferences", data=form, follow_redirects=False)
    assert r.status_code == 303
    assert app_ctx.notifier.preferences.approval_minutes == 60
    assert env["chats"].permission_timeout == 3600
    assert app_ctx.local_harness.permission_timeout == 3600
    page = env["client"].get("/machines").text
    assert 'name="approval_minutes"' in page and '<option value="60" selected>1 hora</option>' in page

    # The timer of a new approval uses the chosen value, and the card gets its end time.
    cid = create(env).json()["id"]
    before = time.time()                       # the approval may be asked while say() returns
    chat = say(env, cid, "write a.txt timed")
    perm = pending_permission(chat)
    assert before + 3600 <= perm["expires"] <= time.time() + 3600
    assert chat.pending[perm["id"]].timer.interval == 3600
    env["client"].post(f"/api/agents/{cid}/permission", json={"id": perm["id"], "allow": False},
                       headers=env["headers"])
    finished(chat)

    bad = env["client"].post("/machines/notify/preferences", data=form | {"approval_minutes": "30"})
    assert bad.status_code == 400 and "10 minutos, 1 hora o 4 horas" in bad.text
    assert env["chats"].permission_timeout == 3600


def test_the_app_starts_with_the_saved_setting(tmp_path, monkeypatch):
    from baton.config import Settings
    from baton.web import create_app
    db.set_meta_value(tmp_path, META_KEY, json.dumps({"approval_minutes": 240}))
    monkeypatch.setattr(agent_chat, "sandbox_setup", lambda *a, **k: [])
    app = create_app(Settings(data_dir=tmp_path, self_update=False))
    assert app.state.agent_chats.permission_timeout == 14400
    assert app.state.ctx.local_harness.permission_timeout == 14400
    assert APPROVAL_MINUTES == (10, 60, 240)
