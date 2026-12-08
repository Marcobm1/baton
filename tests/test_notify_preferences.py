"""GN-117 delivery policy, Telegram payloads and native settings form."""

import json
import threading
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from baton.notify import Notifier
from baton.notify_preferences import NotificationPreferences


@pytest.mark.parametrize("mode,expected", [
    ("all", ["done", "failed", "cancelled"]),
    ("failures", ["failed"]),
    ("off", []),
])
def test_task_modes_and_repo_mute(tmp_path, monkeypatch, mode, expected):
    notifier = Notifier(telegram_bot_token="dummy-token", telegram_chat_id="1",
                        webhook_url="https://example.test/notice", data_dir=tmp_path)
    notifier.set_preferences(NotificationPreferences(task_mode=mode, muted_repos="Owner/Muted\nowner/other"))
    sent = []
    prepared = []

    def format_report(task, **kwargs):
        prepared.append(task.status)
        return "<b>Report</b>"

    monkeypatch.setattr(notifier, "format_task_html", format_report)
    monkeypatch.setattr(notifier, "send_async", lambda title, body, **kwargs: sent.append(body))
    for repo in ("owner/muted", "owner/muted-extra"):
        for status in ("done", "failed", "cancelled"):
            notifier.notify_task(SimpleNamespace(repo=repo, status=status, title=f"{repo} {status}",
                                                 message="Chain stopped because an upstream task failed"))
    assert [body.splitlines()[0] for body in sent] == [f"owner/muted-extra {status}" for status in expected]
    assert prepared == expected

    notifier.notify_tasks = False
    notifier.notify_task(SimpleNamespace(repo="owner/unmuted", status="failed", title="disabled by env"))
    assert len(sent) == len(expected)
    assert prepared == expected


@pytest.mark.parametrize("instant,expected", [
    ("2026-12-03T21:59:59", False),  # 22:59:59 in Madrid
    ("2026-12-03T22:00:00", True),   # 23:00
    ("2026-12-03T23:00:00", True),   # midnight
    ("2026-12-04T06:29:59", True),   # 07:29:59
    ("2026-12-04T06:30:00", False),  # 07:30
    ("2026-07-03T21:00:00", True),   # 23:00 with summer time
])
def test_overnight_quiet_hours_in_madrid(instant, expected):
    now = datetime.fromisoformat(instant).replace(tzinfo=timezone.utc)
    assert NotificationPreferences(quiet_enabled=True).is_quiet(now) is expected
    assert not NotificationPreferences().is_quiet(now)


def test_quiet_hours_within_a_day_in_selected_zone():
    prefs = NotificationPreferences(quiet_enabled=True, quiet_start="10:00", quiet_end="11:00", quiet_zone="UTC")
    assert prefs.is_quiet(datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc))
    assert not prefs.is_quiet(datetime(2026, 12, 3, 11, 0, tzinfo=timezone.utc))


def test_quiet_delivery_preserves_photo_and_html_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(NotificationPreferences, "is_quiet", lambda self: self.quiet_enabled)
    calls = []

    def handle(request):
        calls.append(request)
        if request.url.path.endswith("/sendMessage") and "parse_mode" in json.loads(request.content):
            return httpx.Response(400)
        return httpx.Response(200)

    notifier = Notifier(telegram_bot_token="dummy-token", telegram_chat_id="1",
                        webhook_url="https://example.test/notice",
                        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    notifier.set_preferences(NotificationPreferences(quiet_enabled=True))
    image = tmp_path / "sample.png"
    image.write_bytes(b"mock photo")
    sent = threading.Event()
    notifier.send_async("Title", "Body", photo=(image, "image/png"), telegram_html="<b>Title</b>",
                        on_sent=lambda ok: sent.set() if ok else None)
    assert sent.wait(5)
    photo, html, fallback, webhook = calls
    assert photo.url.path.endswith("/sendPhoto")
    assert b'name="disable_notification"\r\n\r\ntrue\r\n' in photo.content
    assert json.loads(html.content)["disable_notification"] is True
    fallback_payload = json.loads(fallback.content)
    assert fallback_payload["disable_notification"] is True
    assert fallback_payload["text"] == "Title\nBody"
    assert json.loads(webhook.content) == {"title": "Title", "message": "Body", "severity": "info", "source": "baton"}


@pytest.mark.parametrize("quiet_failures", [False, True])
def test_failures_have_quiet_opt_in_and_approvals_bypass_all_task_controls(monkeypatch, quiet_failures):
    monkeypatch.setattr(NotificationPreferences, "is_quiet", lambda self: self.quiet_enabled)
    calls = []
    delivered = threading.Event()

    def handle(request):
        calls.append(json.loads(request.content))
        delivered.set()
        return httpx.Response(200)

    notifier = Notifier(telegram_bot_token="dummy-token", telegram_chat_id="1",
                        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    notifier.set_style("short")
    notifier.set_preferences(NotificationPreferences(task_mode="failures", quiet_enabled=True,
                                                       quiet_failures=quiet_failures))
    notifier.notify_task(SimpleNamespace(status="failed", repo="owner/repo", title="Failed task"))
    assert delivered.wait(5)
    assert calls[-1].get("disable_notification", False) is quiet_failures

    delivered.clear()
    notifier.notify_tasks = False
    notifier.set_preferences(NotificationPreferences(task_mode="off", muted_repos="owner/repo", quiet_enabled=True,
                                                       quiet_failures=quiet_failures))
    notifier.notify_permission({"agent": "codex", "folder": "owner/repo"})
    assert delivered.wait(5)
    assert "Approval waiting" in calls[-1]["text"]
    assert not calls[-1].get("disable_notification")


def test_preferences_form_validates_and_persists(tmp_path, monkeypatch):
    app = web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False,
                                  telegram_bot_token="dummy-token", telegram_chat_id="1"))
    monkeypatch.setattr(app.state.ctx.machines, "list_machines", lambda: [])
    notifier = app.state.ctx.notifier
    notifier.set_style("short")
    client = TestClient(app)
    action = "/machines/notify/preferences"
    form = {"task_mode": "failures", "quiet_enabled": "on", "quiet_start": "22:45", "quiet_end": "07:15",
            "quiet_zone": "Europe/Madrid", "quiet_failures": "on", "muted_repos": "owner/example", "chats": "on"}
    assert client.post(action, data=form).status_code == 403
    form["csrf"] = app.state.ctx.csrf_token
    assert client.post(action, data=form, headers={"Origin": "https://elsewhere.test"}).status_code == 403
    for invalid in ({"task_mode": "unknown"}, {"quiet_end": "22:45"}, {"quiet_start": "25:00"},
                    {"quiet_zone": "Mars/Olympus"}, {"muted_repos": "https://example.test/repo"}):
        response = client.post(action, data=form | invalid)
        assert response.status_code == 400
        assert '<details class="mach-drawer" id="notify" data-notify-box open>' in response.text
        assert notifier.preferences == NotificationPreferences()
    response = client.post(action, data=form, follow_redirects=False)
    assert response.status_code == 303
    page = client.get(response.headers["location"]).text
    assert "Preferencias de avisos guardadas." in page
    assert '<option value="failures" selected>' in page
    reloaded = Notifier(data_dir=tmp_path)
    assert reloaded.preferences == NotificationPreferences(task_mode="failures", quiet_enabled=True,
        quiet_start="22:45", quiet_end="07:15", quiet_failures=True, muted_repos="owner/example")
    assert reloaded.style == "short"
