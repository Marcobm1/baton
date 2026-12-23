"""Docker Desktop down or crashed is said on /machines and Telegram (GN-103).

On 2026-12-03 Docker Desktop 4.75 crashed at start on stale sockets and sandboxed
tasks waited silently. No real Docker and no real log here: the engine probe is a
list of answers and Docker's backend log is a file written by the test.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from baton import docker_watch, web
from baton.alerts import AlertEngine
from baton.config import Settings
from baton.docker_watch import DockerWatch, hide_home, last_crash_line
from baton.i18n import strings
from baton.notify import Notifier

_REAL_ENGINE_STATE = docker_watch.engine_state   # before the autouse stub hides it
T0 = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc).timestamp()
STEP = 180.0
HOME = Path("C:/Users/marco")
CRASH = (r"[2026-12-03T10:15:22.123456000Z][com.docker.backend.exe][E] backend crashed: remove "
         r"C:\Users\marco\AppData\Local\Docker\run\dockerInference: The file cannot be accessed by the system.")
OLD_CRASH = "[2026-11-20T08:00:00.000000000Z][com.docker.backend.exe][E] backend crashed: something old"


class Engine:
    """A fake Docker engine: each probe answers the next state, the last one repeats."""

    def __init__(self, *states: str):
        self.states, self.calls = list(states), 0

    def __call__(self) -> str:
        self.calls += 1
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def set(self, *states: str) -> None:
        self.states = list(states)


def _log(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "Docker" / "log" / "host" / "com.docker.backend.exe.log"
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _rig(tmp_path, engine, *, log: Path | None = None, lang: str = "en", enabled: bool = True):
    opened, resolved = [], []
    alerts = AlertEngine(tmp_path / "data", on_opened=opened.append, on_resolved=resolved.append)
    watch = DockerWatch(alerts, lang=lang, enabled=enabled, probe=engine, log_path=log, home=HOME,
                        machine_name="MARCO-PC")
    return watch, alerts, opened, resolved


def _run(watch, count: int, *, start: float = T0) -> float:
    """`count` checks, each past the check interval; returns the time of the last."""
    ts = start
    for i in range(count):
        ts = start + i * STEP
        watch.tick(now=ts)
    return ts


def test_a_running_engine_raises_nothing(tmp_path):
    watch, alerts, opened, resolved = _rig(tmp_path, Engine("up"))
    _run(watch, 4)
    assert alerts.active_alerts() == [] and opened == [] and resolved == []
    assert watch.state == "up"


def test_no_docker_on_this_pc_is_not_an_outage(tmp_path):
    watch, alerts, opened, _ = _rig(tmp_path, Engine("absent"))
    _run(watch, 5)
    assert alerts.active_alerts() == [] and opened == []


def test_one_failed_check_is_not_an_outage_but_two_in_a_row_are(tmp_path):
    engine = Engine("up", "down", "up", "down", "down")
    watch, alerts, opened, _ = _rig(tmp_path, engine)
    _run(watch, 4)                       # up, down, up, down: never two failures in a row
    assert opened == []
    watch.tick(now=T0 + 4 * STEP)        # second failure in a row
    assert len(opened) == 1 and opened[0]["kind"] == "docker_down"
    assert opened[0]["severity"] == "bad" and opened[0]["machine_name"] == "MARCO-PC"


def test_the_engine_is_asked_only_every_few_minutes(tmp_path):
    engine = Engine("up")
    watch, *_ = _rig(tmp_path, engine)
    for ts in (T0, T0 + 10, T0 + 60, T0 + 179):
        watch.tick(now=ts)
    assert engine.calls == 1
    watch.tick(now=T0 + 181)
    assert engine.calls == 2


def test_one_alert_per_outage_then_recovered_then_a_new_outage_alerts_again(tmp_path):
    engine = Engine("up")
    watch, alerts, opened, resolved = _rig(tmp_path, engine)
    watch.tick(now=T0)
    engine.set("down")
    _run(watch, 6, start=T0 + STEP)      # six failed checks in a row
    assert len(opened) == 1
    assert [a["kind"] for a in alerts.active_alerts()] == ["docker_down"]
    assert alerts.active_count() == 1    # the sidebar badge on /machines

    engine.set("up")
    watch.tick(now=T0 + 10 * STEP)
    assert alerts.active_alerts() == []
    assert len(resolved) == 1
    assert resolved[0]["message"] == strings("en")["dock_recovered"]
    assert [a["kind"] for a in alerts.recent_alerts()] == ["docker_down"]
    watch.tick(now=T0 + 11 * STEP)
    assert len(resolved) == 1            # saying it is back is said once

    engine.set("down")
    _run(watch, 2, start=T0 + 12 * STEP)
    assert len(opened) == 2              # a second outage is a second alert


def test_an_outage_still_open_after_a_restart_is_not_alerted_again(tmp_path):
    watch, alerts, opened, _ = _rig(tmp_path, Engine("down"))
    _run(watch, 3)
    again = DockerWatch(alerts, probe=Engine("down"), log_path=None, home=HOME, machine_name="MARCO-PC")
    _run(again, 3, start=T0 + 10 * STEP)
    assert len(opened) == 1


def test_plain_down_says_so_without_the_crash_fix(tmp_path):
    watch, alerts, *_ = _rig(tmp_path, Engine("down"), log=tmp_path / "missing.log")
    _run(watch, 2)
    text = alerts.active_alerts()[0]["message"]
    assert text == strings("en")["dock_down"]
    assert "docker-secrets-engine" not in text


def test_a_crash_alert_carries_the_last_log_line_without_the_home_and_the_fix(tmp_path):
    log = _log(tmp_path, OLD_CRASH, "[2026-12-03T10:10:00.0Z][x][I] fine", CRASH, "[2026-12-03T10:16:00.0Z][x][I] after")
    engine = Engine("up")
    watch, alerts, opened, _ = _rig(tmp_path, engine, log=log)
    watch.tick(now=T0)
    engine.set("down")
    _run(watch, 2, start=T0 + 20 * STEP)
    text = alerts.active_alerts()[0]["message"]
    t = strings("en")
    assert text.startswith(t["dock_crashed"])
    assert "backend crashed: remove <HOME>\\AppData\\Local\\Docker\\run\\dockerInference" in text
    assert "marco" not in text.lower() and "something old" not in text
    assert t["dock_fix"] in text and text.endswith(t["dock_fix_ai"])
    assert "docker-secrets-engine" in text and "Docker AI" in text
    assert opened[0]["message"] == text


def test_spanish_texts(tmp_path):
    log = _log(tmp_path, CRASH)
    watch, alerts, _, resolved = _rig(tmp_path, Engine("down"), log=log, lang="es")
    _run(watch, 2)
    es = strings("es")
    text = alerts.active_alerts()[0]["message"]
    assert es["dock_crashed"] in text and es["dock_fix"] in text and es["dock_fix_ai"] in text
    assert "docker-secrets-engine" in text
    watch.probe = Engine("up")
    watch.tick(now=T0 + 10 * STEP)
    assert resolved[0]["message"] == es["dock_recovered"]


def test_an_old_crash_line_is_not_blamed_for_this_outage(tmp_path):
    log = _log(tmp_path, OLD_CRASH)
    assert last_crash_line(log, HOME, since=T0) == ""
    assert "something old" in last_crash_line(log, HOME, since=T0 - 90 * 86400)


def test_log_reading_is_safe(tmp_path):
    assert last_crash_line(None, HOME, since=0) == ""
    assert last_crash_line(tmp_path / "nope.log", HOME, since=0) == ""
    assert last_crash_line(tmp_path, HOME, since=0) == ""    # a folder, not a file: no crash, no error
    # Only the end of a big log is read, and a long line is capped.
    long_line = "[2026-12-03T10:15:00Z] backend crashed " + "x" * 1000
    log = _log(tmp_path, "noise " * 100_000, long_line)
    found = last_crash_line(log, HOME, since=T0)
    assert found.startswith("[2026-12-03T10:15:00Z] backend crashed") and len(found) <= 300


def test_a_line_without_a_time_falls_back_to_the_files_age(tmp_path):
    log = _log(tmp_path, "backend crashed with no time at all")
    now = time.time()
    os.utime(log, (now, now))        # with the clock moved (clock.yml) a new file keeps the real date
    assert last_crash_line(log, HOME, since=now - 3600) != ""
    assert last_crash_line(log, HOME, since=now + 3600) == ""


def test_hide_home_covers_every_way_a_path_is_written():
    for written in (r"C:\Users\marco\x", "C:/Users/marco/x", r"C:\\Users\\marco\\x", r"c:\users\MARCO\x"):
        out = hide_home(f"remove {written}: denied", HOME)
        assert out.startswith("remove <HOME>") and "marco" not in out.lower()


def test_nothing_is_asked_when_the_watch_is_off(tmp_path):
    engine = Engine("down")
    watch, alerts, *_ = _rig(tmp_path, engine, enabled=False)
    _run(watch, 4)
    assert engine.calls == 0 and alerts.active_alerts() == []


def test_telegram_gets_one_alert_per_outage_and_then_recovered(tmp_path):
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    notifier = Notifier(telegram_bot_token="123456:SECRET", telegram_chat_id="42", data_dir=tmp_path / "data",
                        lang="es", client_factory=lambda: httpx.Client(transport=transport))
    # Deliver on the calling thread so the test can count what was sent.
    notifier.send_async = lambda title, body, **kw: notifier.send_sync(title, body, severity=kw.get("severity", "info"))
    alerts = AlertEngine(tmp_path / "data", on_opened=notifier.notify_alert, on_resolved=notifier.notify_alert_resolved)
    engine = Engine("up")
    watch = DockerWatch(alerts, lang="es", probe=engine, log_path=_log(tmp_path, CRASH), home=HOME,
                        machine_name="MARCO-PC")
    watch.tick(now=T0)
    engine.set("down")
    _run(watch, 5, start=T0 + 20 * STEP)
    assert len(calls) == 1
    text = calls[0]["text"]
    es = strings("es")
    assert "CRÍTICA" in text and "MARCO-PC" in text
    assert "<HOME>" in text and "marco\\" not in text.lower()
    assert es["dock_fix"] in text                       # the fix is not cut at 400 characters

    engine.set("up")
    watch.tick(now=T0 + 40 * STEP)
    assert len(calls) == 2
    assert "RECUPERADO" in calls[1]["text"] and es["dock_recovered"] in calls[1]["text"]


def test_machines_page_shows_the_outage_in_both_languages(tmp_path):
    for lang in ("en", "es"):
        settings = Settings(data_dir=tmp_path / lang / "data", self_update=False, lang=lang)
        app = web.create_app(settings)
        ctx = app.state.ctx
        watch = DockerWatch(ctx.alerts, lang=lang, probe=Engine("down"), log_path=_log(tmp_path / lang, CRASH), home=HOME)
        _run(watch, 2)
        page = TestClient(app).get("/machines").text
        t = strings(lang)
        assert "&lt;HOME&gt;" in page                      # escaped, never raw markup
        assert "docker-secrets-engine" in page
        assert t["dock_crashed"].replace("'", "&#39;") in page


def test_the_minute_tick_runs_the_docker_watch(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(docker_watch, "engine_state", lambda: seen.append("asked") or "up")
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False))
    app.state.quota_tick()
    assert seen == ["asked"]
    off = web.create_app(Settings(data_dir=tmp_path / "off", self_update=False, docker_watch=False))
    off.state.quota_tick()
    assert seen == ["asked"]


def test_the_watch_can_be_turned_off_with_an_environment_variable(monkeypatch):
    assert Settings.from_env().docker_watch is True
    monkeypatch.setenv("BATON_DOCKER_WATCH", "0")
    assert Settings.from_env().docker_watch is False


def test_the_real_probe_reports_no_docker_without_the_binary(monkeypatch):
    from baton import sandbox

    monkeypatch.setattr(sandbox, "find_docker", lambda: None)
    assert _REAL_ENGINE_STATE() == "absent"
    monkeypatch.setattr(sandbox, "find_docker", lambda: "docker")
    monkeypatch.setattr(sandbox, "docker_running", lambda: True)
    assert _REAL_ENGINE_STATE() == "up"
    monkeypatch.setattr(sandbox, "docker_running", lambda: False)
    assert _REAL_ENGINE_STATE() == "down"
