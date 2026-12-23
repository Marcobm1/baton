"""HX-99: a new version is tested in a copy apart, with its own environment, and what runs moves only when it passed."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from baton import diagnostics, self_update, update_copy
from baton.self_update import SelfUpdate
from baton.update_copy import Copy, CopyTrouble
from baton.update_view import UpdateView
from test_queue import _task
from test_runner import git
from test_self_update import checkout  # noqa: F401  (fixture)

ENVIRONMENT, SWEEP = Copy.environment, Copy.sweep              # the real ones: the fixture puts others in their place


def _said(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout.strip()


def _publish(publisher, name, text):
    (publisher / name).write_text(text, encoding="utf-8")
    git(publisher, "add", ".")
    git(publisher, "commit", "-qm", name)
    git(publisher, "push", "-q")
    return _said(publisher, "rev-parse", "HEAD")


def _last(update):
    return json.loads(update.history.read_text(encoding="utf-8").splitlines()[-1])


# ------------------------------------------------------------------ the files

def test_the_copy_has_the_new_files_and_no_way_back_to_the_one_that_runs(checkout):  # noqa: F811
    update, publisher = checkout
    update.git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main")
    first, refs = update.git("rev-parse", "origin/main"), update.git("for-each-ref")
    copy = update.copy
    copy.ready(update.root, first)
    assert _said(copy.repo, "rev-parse", "HEAD") == first and (copy.repo / "README.md").read_text() == "new"
    assert (copy.repo / ".git").is_dir() and _said(copy.repo, "remote") == "" and _said(copy.repo, "branch", "--show-current") == ""
    # What the tests of a version leave there does not reach the next one, nor the folder that runs.
    (copy.repo / "README.md").write_text("written by a test")
    (copy.repo / "left").mkdir()
    (copy.repo / "left" / "x.txt").write_text("x")
    git(copy.repo, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qam", "by a test")
    second = _publish(publisher, "second.txt", "2")
    update.git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main")
    copy.ready(update.root, second)
    assert _said(copy.repo, "status", "--porcelain", "--ignored") == "" and _said(copy.repo, "rev-parse", "HEAD") == second
    assert (copy.repo / "second.txt").exists() and (copy.repo / "README.md").read_text() == "new"
    assert update.git("rev-parse", "HEAD") == update.running and update.git("status", "--porcelain") == ""
    assert update.git("for-each-ref") == refs.replace(first, second)


def test_a_folder_that_is_not_a_clone_is_made_again(checkout):  # noqa: F811
    """And Git never looks for a repository above it: there, `git clean` would be of another one."""
    update, _publisher = checkout
    update.git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main")
    git(update.history.parent.parent, "init", "-q")
    update.copy.repo.mkdir(parents=True)
    (update.copy.repo / "half").write_text("x")
    kept = update.history.parent / "kept.txt"
    kept.write_text("mine")
    update.copy.ready(update.root, update.git("rev-parse", "origin/main"))
    assert not (update.copy.repo / "half").exists() and (update.copy.repo / "README.md").exists() and kept.read_text() == "mine"


# ------------------------------------------------------------------ the environment

@pytest.fixture
def made(tmp_path):
    """A copy whose programs are only noted: `made.fails` has the label of the one that does not work."""
    ran, fails = [], set()

    def run(folder, argv, label, timeout=120, env=None):
        ran.append(label)
        assert env["PYTHONPATH"] == "" and env["VIRTUAL_ENV"] == str(tmp_path / "env")
        if label == "new environment":
            copy.python.parent.mkdir(parents=True, exist_ok=True)
            copy.python.write_text("")
        if label in fails:
            raise RuntimeError(f"{label} (exit 1)")
        return ""

    copy = Copy(tmp_path, Path("python"), run)
    copy.repo.mkdir()
    (copy.repo / "pyproject.toml").write_text("one")
    return SimpleNamespace(copy=copy, ran=ran, fails=fails)


ALL, ASKED = ["new environment", "pip install", "which code it runs"], ["which code it runs"]


def test_the_environment_is_made_once_and_again_when_what_it_needs_changes(made):
    made.copy.environment()
    assert made.ran == ALL
    made.ran.clear()
    made.copy.environment()
    assert made.ran == ASKED                                  # each time it is asked which code it would run
    made.ran.clear()
    (made.copy.repo / "pyproject.toml").write_text("two")
    made.copy.environment()
    assert made.ran == ALL
    made.ran.clear()
    made.copy.doubt()
    made.copy.environment()
    assert made.ran == ALL


@pytest.mark.parametrize("fails", ALL)
def test_one_that_was_left_half_made_is_not_used(made, fails):
    made.fails.add(fails)
    with pytest.raises(RuntimeError):
        made.copy.environment()
    assert not made.copy.stamp.exists()
    made.fails.clear()
    made.ran.clear()
    made.copy.environment()
    assert made.ran == ALL


def test_without_room_on_the_disk_nothing_is_begun(made, monkeypatch):
    monkeypatch.setattr(update_copy.shutil, "disk_usage", lambda path: SimpleNamespace(free=update_copy.ROOM - 1))
    with pytest.raises(RuntimeError, match="not enough room"):
        made.copy.environment()
    assert made.ran == []


def test_it_is_known_which_code_the_tests_would_run(tmp_path):
    """The worst that could happen is to test the old version and say that the new one passed."""
    for name in ("old", "new"):
        (tmp_path / name / "baton").mkdir(parents=True)
        (tmp_path / name / "baton" / "__init__.py").write_text("")

    def ask(installed):
        return subprocess.run([sys.executable, "-c", update_copy.WHERE, str(tmp_path / "new")], cwd=tmp_path,
                              env={**self_update.os.environ, "PYTHONPATH": str(tmp_path / installed)}).returncode

    assert ask("new") == 0 and ask("old") == 1


def test_what_an_earlier_run_left_alive_is_ended_and_nothing_else(tmp_path, monkeypatch):
    copy = Copy(tmp_path / "update-copy", Path(sys.executable), Mock())
    ours, gone = Mock(info={"cmdline": [str(copy.python), "-m", "pytest"]}), Mock(info={"cmdline": [str(copy.env / "x")]})
    gone.kill.side_effect = update_copy.psutil.NoSuchProcess(1)
    others = [Mock(info={"cmdline": some}) for some in (None, [], [sys.executable, "-m", "baton", "serve"], [str(copy.place / "environment" / "x")])]
    monkeypatch.setattr(update_copy.psutil, "process_iter", lambda what: [*others, gone, ours])
    assert SWEEP(copy) == 1
    ours.kill.assert_called_once()
    assert not any(one.kill.called for one in others)


# ------------------------------------------------------------------ the updater

def test_a_copy_that_cannot_be_made_says_nothing_of_the_version(checkout, monkeypatch):  # noqa: F811
    update, _publisher = checkout
    update.validate = Mock()

    def no_network(self):
        raise RuntimeError("pip install (exit 1)")

    monkeypatch.setattr(Copy, "environment", no_network)
    now, gmtime = self_update.time.time(), self_update.time.gmtime
    monkeypatch.setattr(self_update.time, "gmtime", lambda at=None: gmtime(self_update.time.time() if at is None else at))
    update.check()
    assert update.reason == "failed" and _last(update)["result"] == update.error == "copy apart: pip install (exit 1)"
    assert update.git("rev-parse", "HEAD") == update.running and not update.validate.called
    update.check()
    assert update.reason == "skipped"
    monkeypatch.setattr(self_update.time, "time", lambda: now + self_update.SLOW_AGAIN + 60)     # the network is back
    monkeypatch.setattr(Copy, "environment", lambda self: None)
    update.check()
    assert update.restarting and update.error == "" and update.validate.called


def test_he_goes_on_working_while_it_is_tested_and_it_goes_in_when_he_ends(checkout):  # noqa: F811
    update, _publisher = checkout
    task, seen = _task("meanwhile", repo="other/repo"), []

    def validate():
        task.status = "running"
        update.runner.store.save(task)                        # begun during the tests, as the page would
        seen.append(UpdateView(update).state(notes=False)["state"])

    update.validate = Mock(side_effect=validate)
    update.check()
    assert update.reason == "busy" and update.git("rev-parse", "HEAD") == update.running and seen == ["testing"]
    now = UpdateView(update).state(notes=False)
    assert (now["state"], now["why"]) == ("available", "busy")
    update.check()
    assert update.reason == "busy" and update.validate.call_count == 1
    task.status = "done"
    update.runner.store.save(task)
    update.smoke = lambda apart=False: seen.append(UpdateView(update).state(notes=False)["state"])
    update.check()
    assert update.restarting and update.validate.call_count == 1      # in seconds, and not tested again
    assert seen == ["testing", "restarting"]


def test_a_newer_one_that_came_while_it_waited_is_tested_too(checkout):  # noqa: F811
    update, publisher = checkout
    task = _task("meanwhile", repo="other/repo")
    task.status = "running"
    update.runner.store.save(task)
    update.validate = Mock()
    update.check()
    newer = _publish(publisher, "newer.txt", "x")
    task.status = "done"
    update.runner.store.save(task)
    update.check()
    assert update.validate.call_count == 2 and update.restarting and update.git("rev-parse", "HEAD") == newer


def test_what_goes_in_is_what_was_tested_and_not_what_came_after(checkout):  # noqa: F811
    update, publisher = checkout

    def validate():
        _publish(publisher, "later.txt", "x")
        update.git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main")       # as a task on this repository does

    update.validate = validate
    update.check()
    assert update.restarting and update.git("rev-parse", "HEAD") == update.proved != update.git("rev-parse", "origin/main")
    assert not (update.root / "later.txt").exists()


@pytest.mark.parametrize("change", ["dirty", "branch", "moved"])
def test_a_folder_that_changed_meanwhile_is_left_alone_and_the_version_is_not_blamed(checkout, change):  # noqa: F811
    update, _publisher = checkout

    def validate():
        if change == "dirty":
            (update.root / "notes.txt").write_text("mine")
        elif change == "branch":
            git(update.root, "switch", "-qc", "feature")
        else:
            git(update.root, "commit", "-q", "--allow-empty", "-m", "local")

    update.validate = Mock(side_effect=validate)
    update.check()
    assert update.reason == change and not update.failed_target and not update.restarting and not update.history.exists()
    update.restart.assert_not_called()
    if change == "dirty":
        assert (update.root / "notes.txt").read_text() == "mine"
        (update.root / "notes.txt").unlink()
        update.check()
        assert update.restarting and update.validate.call_count == 1


def test_he_says_it_once(checkout):  # noqa: F811
    """With "when I say": one that was tested because he asked goes in by itself when the work ends."""
    update, _publisher = checkout
    task = _task("other", repo="other/repo")
    task.status = "running"
    update.runner.store.save(task)
    update.asks, update.validate = (lambda: True), Mock()
    update.check()
    assert update.reason == "asked" and not update.validate.called
    update.request_manual()
    update.check()
    assert update.reason == "busy"
    task.status = "done"
    update.runner.store.save(task)
    update.check()
    assert update.restarting and update.validate.call_count == 1


def test_a_run_that_could_not_even_begin_makes_the_environment_again(checkout, monkeypatch):  # noqa: F811
    update, _publisher = checkout
    update.copy.place.mkdir(parents=True)
    update.copy.stamp.write_text("{}")
    real, swept = subprocess.run, []
    monkeypatch.setattr(Copy, "sweep", lambda self: swept.append(1))
    monkeypatch.setattr(subprocess, "run", lambda argv, **how: subprocess.CompletedProcess(argv, 4, "", "") if argv[1:3] == ["-m", "pytest"] else real(argv, **how))
    update.check()
    assert update.error == "pytest -q (exit 4)" and not update.copy.stamp.exists() and len(swept) == 2


def test_the_page_of_storage_says_what_that_folder_is(tmp_path):
    from baton.i18n import STRINGS
    (tmp_path / update_copy.FOLDER / "env").mkdir(parents=True)
    (tmp_path / update_copy.FOLDER / "env" / "x").write_bytes(b"x" * 100)
    assert diagnostics.storage(tmp_path) == [{"key": "update", "bytes": 100, "whole": True}]
    assert all(STRINGS[lang]["stj_part_update"] for lang in ("en", "es"))


def test_a_restart_by_hand_does_not_wait_for_the_tests(checkout):  # noqa: F811
    update, _publisher = checkout
    said = []
    update.validate = lambda: said.append(update.restart_now())
    update.check()
    assert said == [(True, "restart")]


def test_the_real_environment_is_asked_for_with_the_python_that_runs(checkout):  # noqa: F811
    update = checkout[0]
    assert update.copy.maker == update.python and ENVIRONMENT is not Copy.environment
    assert update.copy.place == update.runner.store.dir / "update-copy" and isinstance(SelfUpdate(update.root, update.runner, True, Mock()).copy, Copy)
    assert issubclass(CopyTrouble, RuntimeError) and str(CopyTrouble("x")).startswith(self_update.NOT_ITS_FAULT)
