"""Exercise the updater against two clones and a bare origin, without a live restart."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from baton import __main__ as cli, self_update, update_copy
from baton.config import Settings
from baton.runner import UpdateInProgress
from baton.self_update import SelfUpdate
from baton.web import create_app
from test_queue import _runner, _task
from test_runner import git, make_repo


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    work, origin = make_repo(tmp_path)
    publisher = tmp_path / "publisher"
    git(tmp_path, "clone", "-q", str(origin), str(publisher))
    git(publisher, "config", "user.email", "t@example.com")
    git(publisher, "config", "user.name", "T")
    (publisher / "README.md").write_text("new")
    git(publisher, "commit", "-qam", "update")
    git(publisher, "push")
    _, runner = _runner(tmp_path, {}, tmp_path / "gates")
    updater = SelfUpdate(work, runner, True, Mock())
    # The boot check (TL-10) is exercised in test_tl10_boot_check.py.
    updater.smoke = lambda apart=False: None
    # HX-99: the files of the copy are real; its environment (test_hx99_copy_apart.py) would need the network.
    monkeypatch.setattr(update_copy.Copy, "environment", lambda self: None)
    monkeypatch.setattr(update_copy.Copy, "sweep", lambda self: 0)
    monkeypatch.setattr(update_copy.Copy, "python", Path(sys.executable))
    monkeypatch.setattr(sys, "base_prefix", "test-base")
    return updater, publisher


@pytest.mark.parametrize("dependency_change", [False, True])
def test_update_validates_before_restart(checkout, dependency_change):
    update, publisher = checkout
    old = update.running
    if dependency_change:
        (publisher / "pyproject.toml").write_text("")
        git(publisher, "add", "pyproject.toml")
        git(publisher, "commit", "-qm", "dependencies")
        git(publisher, "push")
    steps = []
    update.install = lambda: steps.append("pip")

    def validate():                          # HX-99: in the copy, and the folder that runs is as it was
        assert (update.copy.repo / "README.md").read_text() == "new"
        assert (update.root / "README.md").read_text() != "new" and update.git("rev-parse", "HEAD") == old
        assert update.runner.reserve_update()
        update.runner.release_update()
        steps.append("tests")

    def restart(**_):
        assert (update.root / "README.md").read_text() == "new"
        with pytest.raises(UpdateInProgress):
            update.runner.submit(_task("late"))
        steps.append("restart")

    update.validate, update.restart = validate, restart
    update.check()
    assert steps == ["tests"] + (["pip"] if dependency_change else []) + ["restart"]
    assert update.restarting and update.running == old
    record = json.loads(update.history.read_text())
    assert record["date"] and record["old"] == old
    assert record["new"] == update.git("rev-parse", "origin/main") != old
    assert record["result"] == "validated"
    booted = SelfUpdate(update.root, update.runner, True, Mock())
    assert booted.running == record["new"]
    assert json.loads(update.history.read_text().splitlines()[-1])["result"] == "running"


@pytest.mark.parametrize("reason", ["running", "queued", "dirty", "branch", "diverged"])
def test_waits_without_changing_checkout(checkout, reason):
    update, _ = checkout
    if reason in ("running", "queued"):
        task = _task("other", repo="other/repo")
        task.status = reason
        update.runner.store.save(task)
    elif reason == "dirty":
        (update.root / "notes").write_text("mine")
    elif reason == "branch":
        git(update.root, "switch", "-qc", "feature")
    else:
        git(update.root, "commit", "-q", "--allow-empty", "-m", "local")
        update.running = update.git("rev-parse", "HEAD")
    update.validate = Mock()
    update.check()
    assert update.checked and update.pending and not update.restarting
    assert update.validate.called == (reason in ("running", "queued"))       # HX-99: tested meanwhile, ready for when they end
    assert update.reason == {"running": "busy", "queued": "busy", "diverged": "failed"}.get(reason, reason)
    assert update.git("rev-parse", "HEAD") == update.running
    update.restart.assert_not_called()


def test_update_and_restart_wait_for_a_town_hall_session(checkout, tmp_path):
    """GN-91: a restart killed a running debate; only queue tasks were counted."""
    from townhall import CallableAdapter, SessionConfig

    from baton.townhall_bridge import TownHallService, build_core_participants
    from test_townhall import _Slow, _wait

    update, _ = checkout
    slow = _Slow()
    svc = TownHallService(tmp_path / "townhall", adapter=CallableAdapter(slow))
    svc.bind_updates(update.runner)
    update.validate = Mock()
    sid = svc.start_session(SessionConfig(topic="Ship?", participants=build_core_participants()))
    try:
        update.check()
        assert update.reason == "busy" and update.pending
        assert update.git("rev-parse", "HEAD") == update.running
        assert update.restart_now() == (False, "busy")
        update.restart.assert_not_called()
    finally:
        slow.release.set()
    _wait(lambda: svc.get_active(sid).done)
    update.check()
    assert update.reason == "restart" and update.restarting
    update.validate.assert_called_once()                     # not again: the version that waited is the one tested
    update.restart.assert_called_once()


def test_failed_tests_never_touch_what_runs(checkout, monkeypatch):
    update, publisher = checkout
    (publisher / "pyproject.toml").write_text("")
    (publisher / "test_candidate.py").write_text("def test_new(): assert False\n")
    git(publisher, "add", "-A")
    git(publisher, "commit", "-qm", "broken")
    git(publisher, "push")
    update.install = Mock()
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    update.check()
    update.install.assert_not_called()
    assert update.git("rev-parse", "HEAD") == update.running != update.pending == update.failed_target
    assert not (update.root / "test_candidate.py").exists()
    assert "pytest -q (exit 1)" in update.error
    assert "test_candidate.py::test_new" in update.error
    assert "pytest retry (exit 1)" in update.error and "rolled back" not in update.error
    assert json.loads(update.history.read_text())["result"] == update.error
    assert update.runner.reserve_update()
    update.restart.assert_not_called()


@pytest.mark.parametrize("many, alone", [(self_update.ONE_BY_ONE, ["-n", "0"]), (self_update.ONE_BY_ONE + 1, [])])
def test_many_failures_are_not_run_again_one_by_one(checkout, monkeypatch, many, alone):
    update, _ = checkout
    node_ids = [f"tests/test_other.py::test_{n}" for n in range(many)]
    real_run, calls = subprocess.run, []

    def fake_pytest(argv, **kwargs):
        if argv[1:3] != ["-m", "pytest"]:
            return real_run(argv, **kwargs)
        calls.append(argv)
        if len(calls) == 1:
            cache = Path(argv[6].removeprefix("cache_dir=")) / "v/cache/lastfailed"
            cache.parent.mkdir(parents=True)
            cache.write_text(json.dumps(dict.fromkeys(node_ids, True)), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 1, "", "")

    monkeypatch.setattr(subprocess, "run", fake_pytest)
    update.check()
    assert calls[1:] == [[*calls[0], *alone, "--", *node_ids]]
    assert update.failed_target == update.pending


@pytest.mark.parametrize("retry_exit", [0, 1])
def test_update_retries_only_the_failed_tests_once(checkout, monkeypatch, tmp_path, retry_exit):
    update, _ = checkout
    name = "tests/test_accessibility.py::test_keyboard_walk"
    other = "tests/test_other.py::TestMenu::test_focus"
    node_ids = [f"{name}[private-parameter]", f"{name}[desktop]", other]
    real_run = subprocess.run
    calls = []

    def fake_pytest(argv, **kwargs):
        if argv[1:3] != ["-m", "pytest"]:
            return real_run(argv, **kwargs)
        calls.append(argv)
        assert kwargs["cwd"] == update.copy.repo and argv[0] == update.copy.python and kwargs["env"]["PYTHONPATH"] == ""
        if len(calls) == 1:
            assert argv[3:6] == ["-q", "--rootdir=.", "-o"]
            cache_dir = Path(argv[6].removeprefix("cache_dir="))
            assert argv[6:] == [f"cache_dir={cache_dir}"]
            cache = cache_dir / "v/cache/lastfailed"
            assert not cache.exists()
            cache.parent.mkdir(parents=True)
            cache.write_text(json.dumps(dict.fromkeys(node_ids, True)), encoding="utf-8")
            return subprocess.CompletedProcess(argv, 1, "private-output", "")
        assert argv == [*calls[0], "-n", "0", "--", *node_ids]              # HX-141: one at a time
        return subprocess.CompletedProcess(argv, retry_exit, "private-output", "")

    monkeypatch.setattr(subprocess, "run", fake_pytest)
    update.check()
    assert len(calls) == 2
    history = update.history.read_text(encoding="utf-8")
    assert "private-parameter" not in history and "private-output" not in history
    if retry_exit:
        assert update.git("rev-parse", "HEAD") == update.running
        assert update.failed_target == update.pending
        assert "pytest retry (exit 1)" in update.error and "rolled back" not in update.error
        assert name in update.error and other in update.error
        assert update.flaky_tests == []
        update.restart.assert_not_called()
        return

    assert update.git("rev-parse", "HEAD") == update.pending != update.running
    assert not update.failed_target and not update.error
    update.restart.assert_called_once()
    assert json.loads(history)["flaky_tests"] == [name, other]

    booted = SelfUpdate(update.root, update.runner, True, Mock())
    rows = [json.loads(line) for line in update.history.read_text(encoding="utf-8").splitlines()]
    assert [row["result"] for row in rows] == ["validated", "running"]
    assert all(row["flaky_tests"] == [name, other] for row in rows)
    assert booted.flaky_tests == [name, other] and not booted.error

    from baton import web
    monkeypatch.setattr(web, "SelfUpdate", lambda *args: booted)
    app = create_app(Settings(data_dir=tmp_path, codex_home=tmp_path, lang="es"))
    response = TestClient(app).get("/settings")
    assert response.status_code == 200
    card = response.text.split('id="self-update"', 1)[1].split("</details>", 1)[0]
    assert "Pruebas que pasaron en el segundo intento" in card
    assert f"<code>{name}</code>" in card and f"<code>{other}</code>" in card
    assert "private-parameter" not in card and "private-output" not in card


def test_disabled_and_non_git(tmp_path, checkout):
    update, _ = checkout
    for root, enabled in ((tmp_path, True), (update.root, False)):
        disabled = SelfUpdate(root, update.runner, enabled, Mock())
        disabled.check()
        assert not disabled.enabled and not disabled.checked


def test_windows_restart_waits_for_own_pid(tmp_path, monkeypatch):
    query, spawn = Mock(), Mock()
    monkeypatch.setattr(subprocess, "run", query)
    monkeypatch.setattr(subprocess, "Popen", spawn)
    for flag in ("CREATE_NO_WINDOW", "CREATE_BREAKAWAY_FROM_JOB"):
        monkeypatch.setattr(subprocess, flag, 1, raising=False)
    cli.windows_restart(tmp_path)
    assert query.call_args.args[0] == ["schtasks", "/Query", "/TN", "Baton"]
    script = spawn.call_args.args[0][-1]
    assert f"Wait-Process -Id {os.getpid()}" in script
    assert "schtasks /Run /TN 'Baton'" in script
    assert "CommandLine" not in script and "baton serve" not in script


def test_update_button_csrf(tmp_path, monkeypatch, checkout):
    update, _ = checkout
    # Keep the web app on a disposable checkout even when invoked in production.
    from baton import web
    monkeypatch.setattr(web, "SelfUpdate", lambda *args: update)
    checked = threading.Event()
    update.check = Mock(side_effect=checked.set)
    update.repo = "owner/baton"
    monkeypatch.setattr(web, "Runner", lambda *args, **kwargs: update.runner)
    with TestClient(create_app(Settings(data_dir=tmp_path, codex_home=tmp_path, lang="es"))) as client:
        html = client.get("/settings").text
        assert "Actualizar ahora" in html and update.running[:12] in html
        assert checked.wait(5)
        checked.clear()
        task = _task("merged", repo="Owner/Baton")
        task.merged = True
        update.runner.on_finished(task)
        assert checked.wait(5)
        checked.clear()
        token = re.search(r'name="csrf" value="([^"]+)"', html)[1]
        assert client.post("/self-update").status_code == 403
        assert client.post("/self-update", data={"csrf": token},
                           headers={"origin": "https://example.org"}).status_code == 403
        resp = client.post("/self-update", data={"csrf": token}, follow_redirects=False)
        assert resp.status_code == 303 and resp.headers["location"] == "/settings#self-update"
        assert checked.wait(5)
    assert update.check.call_count >= 2


def test_a_later_successful_update_clears_an_old_error(tmp_path):
    work, _ = make_repo(tmp_path)
    _, runner = _runner(tmp_path, {}, tmp_path / "gates")
    history = runner.store.dir / "updates.jsonl"
    history.parent.mkdir(parents=True, exist_ok=True)
    rows = [dict(date="d", old="a", new="b", result="pytest -q (exit 1): x (rolled back)"),
            dict(date="d", old="a", new="c", result="validated"),
            dict(date="d", old="a", new="c", result="running")]
    history.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert SelfUpdate(work, runner, True, Mock()).error == ""
    with history.open("a", encoding="utf-8") as log:
        log.write(json.dumps(dict(date="d", old="c", new="e", result="boom")) + "\n")
    assert SelfUpdate(work, runner, True, Mock()).error == "boom"


def test_skips_automatic_retry_of_failed_sha_until_new_commit_or_manual(checkout):
    update, publisher = checkout
    broken_sha = update.git("rev-parse", "origin/main")
    # Fetch once so broken_sha matches publisher HEAD.
    git(update.root, "fetch", "origin", "main")
    broken_sha = update.git("rev-parse", "origin/main")

    attempts = []

    def flaky_validate():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("pytest -q (exit 1): tests/test_x.py::test_fail")

    update.validate = flaky_validate
    update.restart = Mock()

    # 1. First automatic check fails, recording failed_target.
    update.check()
    assert len(attempts) == 1
    assert update.failed_target == broken_sha
    assert update.reason == "failed"
    assert update.git("rev-parse", "HEAD") == update.running
    update.restart.assert_not_called()

    # 2. Second automatic check on the same SHA skips without running validate().
    update.check()
    assert len(attempts) == 1
    assert update.reason == "skipped"
    assert update.pending == broken_sha
    update.restart.assert_not_called()

    # 3. After a Baton restart, updates.jsonl restores failed_target and still skips.
    restarted = SelfUpdate(update.root, update.runner, True, Mock())
    restarted.validate, restarted.smoke = flaky_validate, update.smoke
    assert restarted.failed_target == broken_sha
    restarted.check()
    assert len(attempts) == 1
    assert restarted.reason == "skipped"

    # 4. Manual trigger (POST /self-update -> request_manual()) retries the same SHA.
    restarted.request_manual()
    restarted.check()
    assert len(attempts) == 2
    assert restarted.restarting
    assert restarted.failed_target == ""
    assert restarted.error == ""
    restarted.restart.assert_called_once()


def test_a_run_that_was_only_slow_is_tried_again_later(checkout, monkeypatch):
    """The PC was busy with something else and the tests went past their limit (2026-12-23)."""
    update, _publisher = checkout
    runs = []

    def slow():
        runs.append(1)
        raise RuntimeError("pytest -q timed out")

    update.validate = slow
    now, gmtime = self_update.time.time(), self_update.time.gmtime
    monkeypatch.setattr(self_update.time, "gmtime", lambda at=None: gmtime(self_update.time.time() if at is None else at))      # what is noted has the hour of the test
    update.check()
    update.check()
    assert len(runs) == 1 and update.reason == "skipped"            # not at once
    monkeypatch.setattr(self_update.time, "time", lambda: now + self_update.SLOW_AGAIN + 60)
    after = SelfUpdate(update.root, update.runner, True, Mock())     # and a restart does not forget it
    after.smoke, after.validate = update.smoke, slow
    after.check()
    assert len(runs) == 2 and after.reason == "failed"
    after.check()
    assert len(runs) == 2 and after.reason == "skipped"             # each one waits as long as the first
    monkeypatch.setattr(self_update.time, "time", lambda: now + 2 * self_update.SLOW_AGAIN + 120)
    after.check()
    assert len(runs) == 3 and after.reason == "failed"
    monkeypatch.setattr(self_update.time, "time", lambda: now + 9 * self_update.SLOW_AGAIN)
    after.check()
    assert len(runs) == self_update.SLOW_TRIES and after.reason == "skipped"      # that is enough: it waits for him


def test_one_that_failed_for_something_else_is_not_tried_again_for_having_been_slow_too(checkout):
    update, _publisher = checkout
    old = "2026-12-23T10:00:00Z"
    line = '{"date": "%s", "old": "a", "new": "b", "result": "%s"}\n'
    update.history.parent.mkdir(parents=True, exist_ok=True)
    update.history.write_text(line % (old, "pytest -q timed out (rolled back)"), encoding="utf-8")
    assert update.only_slow("b") and not update.only_slow("c")
    with update.history.open("a", encoding="utf-8") as file:
        file.write(line % (old, "pytest -q (exit 1) [tests/test_x.py::test_y]. Retry failed (rolled back)"))
    assert not update.only_slow("b")


def test_retries_automatically_when_origin_main_advances(checkout):
    update, publisher = checkout
    runs = []

    def fail_on_first_sha():
        sha = update.copy.run(update.copy.repo, ["git", "rev-parse", "HEAD"], "git rev-parse")
        runs.append(sha)
        if len(runs) == 1:
            raise RuntimeError("pytest -q (exit 1): broken")

    update.validate = fail_on_first_sha
    update.restart = Mock()

    # First commit fails and is remembered; a repeat automatic check skips it.
    update.check()
    failed_sha = update.failed_target
    assert failed_sha and len(runs) == 1
    update.check()
    assert update.reason == "skipped" and len(runs) == 1

    # Push a new commit to origin/main -> automatic check runs and succeeds.
    (publisher / "README.md").write_text("fixed")
    git(publisher, "commit", "-qam", "fix")
    git(publisher, "push")

    update.check()
    assert len(runs) == 2 and runs[1] != failed_sha
    assert update.restarting and update.failed_target == "" and update.error == ""
    update.restart.assert_called_once()



def test_install_reinstalls_a_git_pin_whose_commit_moved(tmp_path, monkeypatch):
    """pip keeps the installed copy when a git pin moves and the version does not."""
    from baton import self_update, watchdog

    old, new = "a" * 40, "b" * 40
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = [\n  "httpx==0.28.1",\n'
        f'  "moved @ git+https://example.com/moved.git@{new}",\n'
        f'  "same @ git+https://example.com/same.git@{new}",\n'
        f'  "absent @ git+https://example.com/absent.git@{new}",\n]\n', encoding="utf-8")
    installed = {"moved": old, "same": new}

    def distribution(name):
        if name not in installed:
            raise watchdog.metadata.PackageNotFoundError(name)
        return Mock(read_text=lambda _file: json.dumps({"vcs_info": {"commit_id": installed[name]}}))

    monkeypatch.setattr(watchdog.metadata, "distribution", distribution)
    moved = f"moved @ git+https://example.com/moved.git@{new}"
    assert self_update.stale_git_pins(tmp_path) == [moved]
    assert self_update.stale_git_pins(tmp_path / "missing") == []

    calls = []
    monkeypatch.setattr(self_update, "command", lambda root, argv, label, timeout=120: calls.append(argv[3:]))
    _, runner = _runner(tmp_path, {}, tmp_path / "gates")
    SelfUpdate(tmp_path, runner, False, Mock()).install()
    assert calls == [["install", "-e", ".[dev]"], ["install", "--force-reinstall", "--no-deps", moved]]
