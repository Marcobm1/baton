"""TL-10: a smoke step before the restart, and a watchdog that rolls back a commit that never starts."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from unittest.mock import Mock

import pytest

from baton import __main__ as cli
from baton import watchdog
from baton.self_update import SelfUpdate
from test_runner import git
from test_self_update import checkout  # noqa: F401  (fixture)

REPO = Path(__file__).resolve().parent.parent


def _head(root):
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()


# --- smoke step -------------------------------------------------------------------

def test_smoke_builds_this_checkout_on_an_empty_data_folder(tmp_path):
    update = SelfUpdate.__new__(SelfUpdate)
    update.root, update.python = REPO, Path(sys.executable)
    update.smoke()


def test_smoke_fails_when_the_app_cannot_be_built(tmp_path):
    root = tmp_path / "broken"
    (root / "baton").mkdir(parents=True)
    (root / "baton" / "__init__.py").write_text("")
    (root / "baton" / "config.py").write_text("class Settings:\n    def __init__(self, **kw): pass\n")
    (root / "baton" / "web.py").write_text("def create_app(s):\n    raise RuntimeError('private detail')\n")
    update = SelfUpdate.__new__(SelfUpdate)
    update.root, update.python = root, Path(sys.executable)
    with pytest.raises(RuntimeError) as failure:
        update.smoke()
    assert str(failure.value) == "boot check (exit 1)"


@pytest.mark.parametrize("where", ["copy", "running"])
def test_a_smoke_failure_stops_the_update_and_rolls_back(checkout, where):  # noqa: F811
    """HX-99: it is asked twice, in the copy and once the files are where Huo runs."""
    update, _ = checkout
    old, heads = update.running, []
    update.validate = lambda: None
    update.restart = Mock()

    def smoke(apart=False):
        heads.append((_head(update.copy.repo) != old, _head(update.root) != old))
        if where == "copy" or not apart:
            raise RuntimeError("boot check (exit 1)")

    update.smoke = smoke
    update.check()
    update.restart.assert_not_called()
    assert heads == [(True, False), (True, True)][:1 if where == "copy" else 2]       # each time on the new commit
    assert update.reason == "failed" and not update.restarting
    assert _head(update.root) == old
    last = json.loads(update.history.read_text().splitlines()[-1])
    assert last["result"] == "boot check (exit 1)" + (" (rolled back)" if where == "running" else "")
    assert update.failed_target == last["new"] != old


def test_a_validated_update_restarts_with_a_boot_check(checkout):  # noqa: F811
    update, _ = checkout
    old = update.running
    update.validate = lambda: None
    update.restart = Mock()
    update.check()
    new = _head(update.root)
    update.restart.assert_called_once_with(boot_check=(old, new))


# --- watchdog ---------------------------------------------------------------------

class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_wait_for_needs_the_new_commit_not_any_answer():
    new = "b" * 40
    clock = _Clock()
    answers = iter(["", "aaaaaaa-css", "aaaaaaa-css", "", "bbbbbbb-css"])
    assert watchdog.wait_for("u", new, 60, 2, probe=lambda url: next(answers), clock=clock, sleep=clock.sleep)
    assert clock.now == 8
    clock = _Clock()
    assert not watchdog.wait_for("u", new, 60, 2, probe=lambda url: "aaaaaaa-css", clock=clock,
                                 sleep=clock.sleep)
    assert clock.now == 60


def test_with_nobody_there_it_is_started_once_more_and_only_once():
    new, clock, asked = "b" * 40, _Clock(), []

    def probe(url):
        return "aaaaaaa-css" if clock.now < 6 else "bbbbbbb-css" if asked and clock.now > asked[0] + 8 else ""
    assert watchdog.wait_for("u", new, 120, 2, probe=probe, clock=clock, sleep=clock.sleep, again=lambda: asked.append(clock.now))
    assert len(asked) == 1 and 45 <= asked[0] - 4 <= 47           # counted from the old server's last answer
    # One that answers, even with the old commit, is there: it is not started again. Nor is it twice.
    clock, asked = _Clock(), []
    assert not watchdog.wait_for("u", new, 120, 2, probe=lambda url: "aaaaaaa-css", clock=clock, sleep=clock.sleep, again=lambda: asked.append(1))
    assert not asked
    clock = _Clock()
    assert not watchdog.wait_for("u", new, 120, 2, probe=lambda url: "", clock=clock, sleep=clock.sleep, again=lambda: asked.append(1))
    assert asked == [1] and clock.now == 120


def test_the_second_start_asks_the_task_and_never_stops_the_check(monkeypatch, capsys):
    ran = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(watchdog.subprocess, "run", ran)
    watchdog.start_again("Baton")
    assert ran.call_args.args[0] == ["schtasks", "/Run", "/TN", "Baton"] and "started the task again (exit 0)" in capsys.readouterr().out
    ran.side_effect = OSError("no scheduler")
    watchdog.start_again("Baton")
    assert "could not start the task again (OSError)" in capsys.readouterr().out
    ran.reset_mock()
    watchdog.start_again("Baton & calc", 41)
    ran.assert_not_called()


@pytest.mark.parametrize(("listed", "ends"), [('"pythonw.exe","41","Console","6","5.752 KB"', True), ('"notepad.exe","41","Console","6","5 KB"', False),
                                              ('"python.exe","412","Console","6","5 KB"', False), ("INFO: No tasks are running which match", False), (None, False)])
def test_the_old_server_that_does_not_end_is_ended_before(monkeypatch, capsys, listed, ends):
    """HX-117: on 2026-12-23 it lived two minutes after closing, its task counted as running and the good commit went back."""
    ran = Mock(side_effect=lambda argv, **_more: Mock(returncode=0, stdout=listed if argv[0] == "tasklist" else ""))
    monkeypatch.setattr(watchdog.subprocess, "run", ran)
    slept = []
    watchdog.start_again("Baton", 41, sleep=slept.append)
    asked = [call.args[0] for call in ran.call_args_list]
    assert (["taskkill", "/F", "/PID", "41"] in asked) is ends and asked[-1] == ["schtasks", "/Run", "/TN", "Baton"] and bool(slept) is ends
    assert ("was still there" in capsys.readouterr().out) is ends


def test_the_check_knows_the_old_server(monkeypatch, tmp_path):
    again = []
    monkeypatch.setattr(watchdog.os, "name", "nt")
    monkeypatch.setattr(watchdog, "start_again", lambda task, pid: again.append((task, pid)))
    watchdog.watch(old="a" * 40, new="b" * 40, root=tmp_path, data_dir=tmp_path, url="u", restart_args={"task": "Baton", "pid": 41},
                   wait=lambda _url, _new, _timeout, again: again() or True)
    assert again == [("Baton", 41)]


SLOW = """
import sys, threading, time
from baton import __main__ as cli

cli.LEAVE_SECONDS = .5

async def app(scope, receive, send):
    assert scope["type"] == "lifespan"
    await receive()
    await send({"type": "lifespan.startup.complete"})
    import asyncio
    asyncio.get_running_loop().run_in_executor(None, time.sleep, 60)
    server.should_exit = True
    await receive()
    await send({"type": "lifespan.shutdown.complete"})

server = cli._server(app, "127.0.0.1", 0, lambda: cli.os._exit(7))
server.run()
"""


def test_a_thread_that_works_does_not_keep_the_process(tmp_path):
    """Python waits for it up to five minutes. The log says which one it was."""
    began = time.monotonic()
    done = subprocess.run([sys.executable, "-c", SLOW], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=50)
    assert done.returncode == 7 and time.monotonic() - began < 45, done.stderr
    assert "what it waits for" in done.stderr and "Thread" in done.stderr


def test_health_probe_reads_the_build_header():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("X-Huo-Build", "1234567-abc")
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        assert watchdog.answering_build(watchdog.health_url("0.0.0.0", port)) == "1234567-abc"
    finally:
        server.shutdown()
        server.server_close()
    assert watchdog.answering_build(f"http://127.0.0.1:{port}/healthz", timeout=1) == ""
    assert watchdog.health_url("::1", 8787) == "http://[::1]:8787/healthz"


@pytest.fixture
def updated(checkout):  # noqa: F811
    """A checkout the updater just moved to a new commit and restarted on."""
    update, _ = checkout
    update.validate = lambda: None
    update.restart = Mock()
    update.check()
    old, new = update.restart.call_args.kwargs["boot_check"]
    return update, old, new


def _watch(update, old, new, healthy, **kwargs):
    start, notify = Mock(), Mock()
    outcome = watchdog.watch(old=old, new=new, root=update.root, data_dir=update.history.parent,
                             url="http://127.0.0.1:1/healthz", python=sys.executable, timeout=1,
                             wait=lambda *a: healthy, start=start, notify=notify, **kwargs)
    return outcome, start, notify


def test_a_silent_new_commit_is_rolled_back_once_and_not_retried(updated):
    update, old, new = updated
    outcome, start, notify = _watch(update, old, new, healthy=False, lang="es")
    assert outcome == "rolled" and _head(update.root) == old
    start.assert_called_once()
    notify.assert_called_once_with(f"Huo: la actualización {new[:7]} no arrancó; vuelve a {old[:7]}.")
    last = json.loads(update.history.read_text().splitlines()[-1])
    assert (last["old"], last["new"], last["result"]) == (old, new, "failed to start (rolled back)")
    # The old server starts again: it shows the error and skips the failed commit.
    booted = SelfUpdate(update.root, update.runner, True, Mock())
    booted.validate = Mock()
    assert booted.running == old and booted.failed_target == new
    assert booted.error == "failed to start (rolled back)"
    booted.check()
    assert booted.reason == "skipped"
    booted.validate.assert_not_called()
    booted.restart.assert_not_called()


def test_a_healthy_new_commit_changes_nothing(updated):
    update, old, new = updated
    before = update.history.read_text()
    outcome, start, notify = _watch(update, old, new, healthy=True)
    assert outcome == "started" and _head(update.root) == new
    assert update.history.read_text() == before
    start.assert_not_called()
    notify.assert_not_called()


@pytest.mark.parametrize("change", ["dirty", "moved", "branch"])
def test_a_changed_checkout_is_left_alone(updated, change):
    update, old, new = updated
    if change == "dirty":
        (update.root / "README.md").write_text("mine")
    elif change == "moved":
        git(update.root, "commit", "-q", "--allow-empty", "-m", "someone else")
    else:
        git(update.root, "switch", "-qc", "feature")
    head = _head(update.root)
    outcome, start, notify = _watch(update, old, new, healthy=False)
    assert outcome == "left" and _head(update.root) == head
    start.assert_not_called()
    notify.assert_called_once_with(f"Huo: update {new[:7]} failed to start; checkout changed, not rolled back.")
    last = json.loads(update.history.read_text().splitlines()[-1])
    assert last["result"] == "failed to start; not rolled back: the checkout changed"


def test_rollback_reinstalls_when_dependencies_changed(tmp_path):
    calls = []

    def cmd(root, argv, timeout=120):
        calls.append(argv)
        answers = {"branch": "main", "rev-parse": "b" * 40, "status": "", "diff": "pyproject.toml"}
        return answers.get(argv[1], "") if argv[0] == "git" else ""

    assert watchdog.rollback(tmp_path, "a" * 40, "b" * 40, "py", cmd=cmd) == "rolled"
    assert ["git", "reset", "--keep", "a" * 40] in calls
    assert calls[-1] == ["py", "-m", "pip", "install", "-e", ".[dev]"]


def test_watch_refuses_anything_but_two_commits(tmp_path):
    with pytest.raises(ValueError):
        watchdog.watch(old="a" * 40, new="a" * 40, root=tmp_path, data_dir=tmp_path, url="u")
    with pytest.raises(ValueError):
        watchdog.watch(old="HEAD~1", new="b" * 40, root=tmp_path, data_dir=tmp_path, url="u")


def test_telegram_line_never_logs_the_token(capsys):
    env = {"BATON_TELEGRAM_BOT_TOKEN": "123:secret", "BATON_TELEGRAM_CHAT_ID": "42"}
    sent = []

    class Answer:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(request, timeout):
        sent.append(request)
        return Answer()

    assert watchdog.telegram("Huo: line", env=env, opener=opener)
    assert sent[0].full_url == "https://api.telegram.org/bot123:secret/sendMessage"
    assert b"chat_id=42" in sent[0].data and b"Huo%3A+line" in sent[0].data
    assert not watchdog.telegram("x", env={}, opener=Mock(side_effect=AssertionError))

    def refused(request, timeout):
        raise OSError("https://api.telegram.org/bot123:secret/sendMessage refused")

    assert not watchdog.telegram("x", env=env, opener=refused)
    assert "secret" not in capsys.readouterr().out


def test_restart_helper_starts_an_independent_watchdog(tmp_path, monkeypatch):
    spawn = Mock()
    monkeypatch.setattr(subprocess, "Popen", spawn)
    for flag in ("CREATE_NO_WINDOW", "CREATE_BREAKAWAY_FROM_JOB"):
        monkeypatch.setattr(subprocess, flag, 1, raising=False)
    old, new = "a" * 40, "b" * 40
    cli.start_watchdog(tmp_path, REPO, old, new, host="127.0.0.1", port=8787, task_name="Baton")
    argv = spawn.call_args.args[0]
    assert argv[:4] == [sys.executable, "-m", "baton", "watchdog"]
    assert argv[argv.index("--old") + 1] == old and argv[argv.index("--new") + 1] == new
    assert argv[argv.index("--pid") + 1] == str(os.getpid())
    assert spawn.call_args.kwargs["stdin"] == subprocess.DEVNULL
    # `baton watchdog` accepts exactly what the helper passes.
    parsed = {}
    monkeypatch.setattr(watchdog, "main", lambda a: parsed.setdefault("args", a) and 0)
    cli.main(argv[3:])
    assert parsed["args"].old == old and parsed["args"].port == 8787 and parsed["args"].task == "Baton"
