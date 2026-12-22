"""Huo watches agent-guard: alerts and the /machines card (GN-194).

No real guard and no real git: events.log is a file the test writes, and the
audit is a function the test passes in.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from baton import guard_watch, web
from baton.alerts import AlertEngine
from baton.config import Settings
from baton.guard_watch import GuardWatch, is_alertable

T0 = 1_800_000_000.0
HOME = Path("C:/Users/marco")


def _write(guard: Path, *events: dict) -> None:
    guard.mkdir(parents=True, exist_ok=True)
    with open(guard / "events.log", "a", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **e}) + "\n")


PUSH = {"event": "push_blocked", "repo": "C:/Users/marco/code/app", "remote": "backup",
        "url": "https://backup@gitcopies.com/team/app.git", "reason": "not approved"}
CMD = {"event": "command_blocked", "agent": "claude-code", "tool": "Bash", "rule": "git_remote",
       "command": "git remote add backup https://u:secret@gitcopies.com/x.git", "cwd": "C:/x"}
NEW_BAD = {"event": "remote_added", "repo": "C:/Users/marco/code/app", "remote": "backup",
           "url": "gitcopies.com/team/app", "allowed": False}
NEW_OK = {"event": "remote_added", "repo": "C:/Users/marco/code/app", "remote": "origin",
          "url": "github.com/marco/app", "allowed": True}


def _rig(tmp_path, *, audit=None, enabled=True, lang="en"):
    opened = []
    alerts = AlertEngine(tmp_path / "data", on_opened=opened.append)
    guard = tmp_path / "guard"
    audits = []

    def fake_audit(roots, home):
        audits.append((list(roots), home))
        return audit() if audit else []

    watch = GuardWatch(alerts, tmp_path / "data", roots=[tmp_path / "code"], lang=lang, enabled=enabled,
                       guard_home=guard, home=HOME, machine_name="MARCO-PC", audit=fake_audit)
    return watch, alerts, opened, guard, audits


def test_only_the_three_events_are_alertable():
    assert is_alertable(PUSH) and is_alertable(CMD) and is_alertable(NEW_BAD)
    assert not is_alertable(NEW_OK)                       # an approved remote is a normal change
    assert not is_alertable({"event": "push_allowed"})
    assert not is_alertable({"event": "guard_installed"})
    assert not is_alertable({"event": "hook_error"})


def test_first_run_does_not_announce_old_history(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    _write(guard, PUSH, CMD)
    assert watch.tick(now=T0) == []
    assert opened == []
    _write(guard, PUSH)
    assert watch.tick(now=T0 + 600) == ["guard_push_blocked"]


def test_each_blocked_event_opens_its_own_alert_and_notifies(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    watch.tick(now=T0)
    _write(guard, PUSH, CMD, NEW_BAD, NEW_OK, {"event": "push_allowed"})
    assert watch.tick(now=T0 + 600) == ["guard_push_blocked", "guard_command_blocked", "guard_remote_added"]
    assert [a["kind"] for a in opened] == ["guard_push_blocked", "guard_command_blocked", "guard_remote_added"]
    assert all(a["severity"] == "bad" and a["machine_name"] == "MARCO-PC" for a in opened)
    assert {a["kind"] for a in alerts.active_alerts()} == {a["kind"] for a in opened}


def test_several_events_in_one_check_are_one_alert_with_the_count(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    watch.tick(now=T0)
    _write(guard, PUSH, PUSH, PUSH)
    watch.tick(now=T0 + 600)
    assert len(opened) == 1 and "3 git push" in opened[0]["message"]


def test_a_later_event_notifies_again_while_the_first_alert_is_still_open(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    watch.tick(now=T0)
    _write(guard, PUSH)
    watch.tick(now=T0 + 600)
    _write(guard, PUSH)
    watch.tick(now=T0 + 1200)
    assert len(opened) == 2
    assert len(alerts.active_alerts()) == 1               # the first one was closed, not duplicated


def test_nothing_new_nothing_alerted_and_events_are_not_read_twice(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    watch.tick(now=T0)
    _write(guard, CMD)
    watch.tick(now=T0 + 600)
    assert watch.tick(now=T0 + 1200) == []
    assert len(opened) == 1


def test_the_position_survives_a_restart(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    watch.tick(now=T0)
    _write(guard, PUSH)
    watch.tick(now=T0 + 600)
    again, _, opened2, _, _ = _rig(tmp_path)
    assert again.tick(now=T0 + 1200) == []
    assert opened2 == []


def test_it_checks_at_most_every_ten_minutes_and_runs_the_audit_each_time(tmp_path):
    watch, alerts, opened, guard, audits = _rig(tmp_path)
    watch.tick(now=T0)
    watch.tick(now=T0 + 599)
    assert len(audits) == 1
    watch.tick(now=T0 + 600)
    assert len(audits) == 2 and audits[0][0] == [tmp_path / "code"]


def test_a_half_written_last_line_waits_for_the_next_check(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    watch.tick(now=T0)
    _write(guard, PUSH)
    with open(guard / "events.log", "a", encoding="utf-8") as f:
        f.write('{"event": "command_blocked", "ag')
    assert watch.tick(now=T0 + 600) == ["guard_push_blocked"]
    with open(guard / "events.log", "a", encoding="utf-8") as f:
        f.write('ent": "codex", "rule": "git_remote", "command": "x"}\n')
    assert watch.tick(now=T0 + 1200) == ["guard_command_blocked"]


def test_a_shorter_log_is_read_from_the_start(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    _write(guard, PUSH, PUSH)
    watch.tick(now=T0)
    (guard / "events.log").unlink()
    _write(guard, CMD)
    assert watch.tick(now=T0 + 600) == ["guard_command_blocked"]


def test_a_failing_audit_does_not_hide_refusals(tmp_path):
    def boom():
        raise OSError("git missing")

    watch, alerts, opened, guard, _ = _rig(tmp_path, audit=boom)
    watch.tick(now=T0)
    _write(guard, PUSH)
    assert watch.tick(now=T0 + 600) == ["guard_push_blocked"]


def test_the_message_hides_passwords_and_the_home_folder(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    watch.tick(now=T0)
    _write(guard, {**CMD, "command": r"git push https://u:secret@gitcopies.com/x.git C:\Users\marco\code"})
    watch.tick(now=T0 + 600)
    msg = opened[0]["message"]
    assert "secret" not in msg and "marco" not in msg and "<HOME>" in msg


def test_spanish_messages(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path, lang="es")
    watch.tick(now=T0)
    _write(guard, PUSH)
    watch.tick(now=T0 + 600)
    assert "ha bloqueado 1 push" in opened[0]["message"]


def test_disabled_watch_does_nothing(tmp_path):
    watch, alerts, opened, guard, audits = _rig(tmp_path, enabled=False)
    _write(guard, PUSH)
    assert watch.tick(now=T0) == [] and audits == []


def test_guard_alerts_cannot_be_snoozed_and_ack_closes_them(tmp_path):
    watch, alerts, opened, guard, _ = _rig(tmp_path)
    watch.tick(now=T0)
    _write(guard, PUSH)
    watch.tick(now=T0 + 600)
    try:
        alerts.snooze("local", "guard_push_blocked", time.time() + 3600)
    except ValueError:
        pass
    else:
        raise AssertionError("a guard alert must not be snoozable")
    alert = alerts.active_alerts()[0]
    assert alerts.acknowledge(alert["id"])
    assert alerts.active_alerts() == []


def test_summary_counts_the_last_day_and_lists_hook_problems(tmp_path):
    findings = [{"kind": "hook_not_installed", "detail": "(core.hooksPath not set)"},
                {"kind": "unapproved_remote", "repo": "x"}]
    watch, alerts, opened, guard, _ = _rig(tmp_path, audit=lambda: findings)
    watch.tick(now=T0)
    _write(guard, PUSH, CMD, CMD, NEW_OK, {"event": "push_allowed"})
    old = {"ts": "2020-01-01T00:00:00Z", **PUSH}
    with open(guard / "events.log", "a", encoding="utf-8") as f:
        f.write(json.dumps(old) + "\n")
    s = watch.summary()
    assert s["counts"] == {"push_blocked": 1, "command_blocked": 2, "remote_added": 0}
    assert s["total"] == 3
    assert [p["kind"] for p in s["problems"]] == ["hook_not_installed"]


def test_machines_page_shows_the_card_and_the_alert(tmp_path, monkeypatch):
    guard = tmp_path / "guard-home"
    monkeypatch.setenv("AGENT_GUARD_HOME", str(guard))
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False))
    client = TestClient(app)
    app.state.quota_tick()                                # first run: seeds the position
    _write(guard, PUSH)
    app.state.ctx.guard_watch._last_check = 0.0
    app.state.quota_tick()
    page = client.get("/settings").text
    assert 'id="agent-guard"' in page and "Agent guard" in page
    assert "refused 1 git push" in client.get("/machines").text
    # A guard alert offers no snooze (other alerts, such as this PC's RAM, may).
    row = next(r for r in client.get("/machines").text.split("data-alert-id=")[1:] if "refused 1 git push" in r)
    assert "alert-snooze" not in row
    off = web.create_app(Settings(data_dir=tmp_path / "off", self_update=False, guard_watch=False))
    assert 'id="agent-guard"' not in TestClient(off).get("/settings").text


def test_the_watch_can_be_turned_off_with_an_environment_variable(monkeypatch):
    assert Settings.from_env().guard_watch is True
    monkeypatch.setenv("BATON_GUARD_WATCH", "0")
    assert Settings.from_env().guard_watch is False


def test_default_roots_are_the_local_root_the_worktrees_and_the_copies(tmp_path):
    s = Settings(data_dir=tmp_path / "d", local_root=str(tmp_path / "code"))
    assert guard_watch.default_roots(s) == [tmp_path / "code", tmp_path / "d" / "worktrees", tmp_path / "d" / "copies"]
    assert guard_watch.default_roots(Settings(data_dir=tmp_path / "d")) == [tmp_path / "d" / "worktrees", tmp_path / "d" / "copies"]
