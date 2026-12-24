"""Update the checkout used by the server. A new version is tested in a copy apart (HX-99, `update_copy.py`) while Huo
goes on working; the checkout moves, with exclusive local task admission, only for a version that passed."""

import calendar
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from typing import Callable

from . import update_copy
from .git_lock import GitLockError, is_lock_error, run_locked
from .watchdog import stale_git_pins  # noqa: F401  (also used by tests)
from .worktree import _remote_repo


class CommandFailure(RuntimeError):
    def __init__(self, label, returncode):
        super().__init__(f"{label} (exit {returncode})")
        self.returncode = returncode


# The whole suite took about 14 minutes on Marco's PC on 2026-12-03 and the next
# update (cf73234) went past the old 15-minute limit and rolled back. HX-124: 30 minutes
# cut runs that were going well while he used the PC (4070 tests of 4908 in one of them). What is
# stuck does not get here: each test has 180 seconds of its own (pyproject.toml).
PYTEST_TIMEOUT = 3600
# HX-107: a run cut by that limit says that the PC was busy, not that the version is bad: again, later.
# HX-99: and so with a copy that could not be prepared (no network for pip, no room on the disk).
NOT_ITS_FAULT = ("pytest -q timed out", update_copy.TROUBLE)
SLOW_AGAIN = 2 * 3600
SLOW_TRIES = 3                  # HX-124: how many runs in all may end like that before it waits for him
# HX-141: what failed is run again one test at a time, up to this many. With other work of his on the PC
# (2026-12-24) the same 17 tests failed together twice, and all passed one by one.
# More than these at once is no accident, and one by one they would take too long.
ONE_BY_ONE = 60
# TL-10: building the app once in a fresh process takes seconds; this is generous.
SMOKE_TIMEOUT = 180
SETTLE = 180
# Run in a new process from the checkout, so it imports the new commit's code and
# builds the app on an empty, temporary data folder. Exits at once: create_app
# starts no server, and a stray thread must not keep the check waiting.
SMOKE_SCRIPT = """import os, sys
from pathlib import Path
from baton.config import Settings
from baton.web import create_app
data = Path(sys.argv[1])
create_app(Settings(data_dir=data, codex_home=data, claude_home=data, opencode_db=data / "opencode.db",
                    self_update=False, docker_watch=False, guard_watch=False))
sys.stdout.flush()
os._exit(0)
"""


def command(root, argv, label, timeout=120, env=None):
    # Git URLs, pip configuration and test output can contain private data.
    # Only record the failing operation and exit status.
    try:
        result = subprocess.run(argv, cwd=root, capture_output=True, timeout=timeout,
                                encoding="utf-8", errors="replace",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0",
                                     "BATON_SELF_UPDATE": "0", **(env or {})})
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{label} timed out") from None
    if result.returncode:
        if argv[0] == "git" and is_lock_error(result.stderr):
            raise GitLockError(f"{label} (exit {result.returncode}): Git lock contention")
        raise CommandFailure(label, result.returncode)
    return result.stdout.strip()


_TEST_NAME = re.compile(r"[\w.-][\w./-]*\.py::\w+(?:::\w+)*")


class SelfUpdate:
    def __init__(self, root, runner, enabled, restart):
        self.root, self.runner, self.restart = root, runner, restart
        self.at_work: Callable[[], bool] = lambda: False       # HX-76: whether an agent works in a chat
        self.python = Path(sys.executable)
        if self.python.name.lower() == "pythonw.exe":
            self.python = self.python.with_name("python.exe")
        self.history = runner.store.dir / "updates.jsonl"
        # `command` is looked up when it runs, so that a test can put another in its place.
        self.copy = update_copy.Copy(runner.store.dir / update_copy.FOLDER, self.python, lambda *a, **k: command(*a, **k))
        self.proved = ""                     # the version whose tests passed in the copy and that has not gone in yet
        self.checked = None
        self.pending = ""
        self.error = ""
        self.flaky_tests: list[str] = []
        self.failed_target = ""
        # HX-95: for the page and his notices (`update_view.py`).
        self.asks: Callable[[], bool] = lambda: False          # whether it waits for him to say so
        self.on_news: Callable[[str], None] = lambda kind: None      # "available" or "failed"
        self.since = 0.0                     # when the checks of the new version began
        self.took = 0.0                      # the seconds they took the last time they passed
        self.came: tuple[str, str] | None = None               # the version before and this one, right after an update
        self.before = ""                     # the version this one took the place of, also after another restart
        self._force_retry = False
        self.running = ""
        self.repo = ""
        self.reason = "off"
        if (root / ".git").exists():
            try:
                self.running = self.git("rev-parse", "HEAD")
                if enabled and restart:
                    self.repo = _remote_repo(self.git("remote", "get-url", "origin"))
                    self.reason = "ready"
            except (OSError, RuntimeError) as exc:
                self.error = str(exc)
        self.enabled = bool(enabled and restart and self.running)
        self.restarting = False
        self._stale, self._stale_at = False, float("-inf")
        if self.enabled and self.history.is_file():
            try:
                self.restore_history()
            except OSError as exc:
                self.error = str(exc)

    def request_manual(self):
        """Force the next check() to retry even if origin/main is on a previously failed SHA."""
        self._force_retry = True

    def restart_now(self) -> tuple[bool, str]:
        """Trigger a safe server restart (reloading .env) when no tasks are running or queued."""
        if not self.restart or self.restarting:
            return False, "unavailable"
        if not self.runner.reserve_update():
            return False, "busy"
        try:
            self.restart()
            self.restarting = True
            self.reason = "restart"
            return True, "restart"
        except (OSError, RuntimeError) as exc:
            self.runner.release_update()
            self.error = str(exc)
            return False, str(exc)

    def restore_history(self):
        last = {}
        with self.history.open(encoding="utf-8") as log:
            for line in log:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and isinstance(entry.get("result"), str):
                    last = entry
                    names = last.get("flaky_tests")
                    self.flaky_tests = (
                        [name for name in names if isinstance(name, str) and _TEST_NAME.fullmatch(name)]
                        if isinstance(names, list) else []
                    )
                    took = last.get("took")
                    if last["result"] == "validated" and isinstance(took, (int, float)) and took > 0:
                        self.took = float(took)
                    if last["result"] == "running" and last.get("new") == self.running:
                        self.before = str(last.get("old") or "")
                    # Only the newest failure counts: a later successful update
                    # clears it, so Machines doesn't show an old error as current.
                    if last["result"] in ("validated", "running"):
                        self.error = ""
                        self.failed_target = ""
                    else:
                        self.error = last["result"]
                        self.failed_target = str(last.get("new") or "")
        if last.get("result") == "validated" and last.get("new") == self.running:
            self.record(last.get("old"), self.running, "running")
            self.before = str(last.get("old") or "")
            self.came = (self.before, self.running)

    def only_slow(self, target: str) -> bool:
        """Whether what is known against `target` is only a run or two that say nothing of it (`NOT_ITS_FAULT`), the last a while ago."""
        tried = []
        for line in self.history.read_text(encoding="utf-8").splitlines() if self.history.is_file() else ():
            try:
                entry = json.loads(line)
                if entry["new"] == target and entry["result"] not in ("validated", "running"):
                    tried.append((entry["result"], calendar.timegm(time.strptime(entry["date"], "%Y-%m-%dT%H:%M:%SZ"))))
            except (ValueError, KeyError, TypeError):
                continue
        return 0 < len(tried) < SLOW_TRIES and all(result.startswith(NOT_ITS_FAULT) for result, _ in tried) and time.time() - tried[-1][1] >= SLOW_AGAIN

    def disk_head(self) -> str:
        """HEAD of the checkout, read straight from .git (no subprocess, no lock)."""
        git_dir = self.root / ".git"
        try:
            head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
            if not head.startswith("ref: "):
                return head
            ref = head[5:].strip()
            loose = git_dir / ref
            if loose.is_file():
                return loose.read_text(encoding="utf-8").strip()
            for line in (git_dir / "packed-refs").read_text(encoding="utf-8").splitlines():
                sha, _, name = line.partition(" ")
                if name.strip() == ref:
                    return sha
        except OSError:
            pass
        return ""

    def stale(self) -> bool:
        """True when the checkout moved since this process started (pull without restart).

        The process keeps its Python code and strings in memory, so until it
        restarts it serves the old version. Checked at most every 15 s.
        """
        now = time.monotonic()
        if now - self._stale_at > 15:
            head = self.disk_head()
            self._stale = bool(self.running and head and head != self.running)
            self._stale_at = now
        return self._stale

    def git(self, *args):
        return run_locked(self.root, lambda: command(self.root, ["git", *args], "git " + args[0]))

    def record(self, old, new, result, took=0.0):
        self.history.parent.mkdir(parents=True, exist_ok=True)
        entry = dict(date=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     old=old, new=new, result=result)
        if self.flaky_tests:
            entry["flaky_tests"] = self.flaky_tests
        if took:
            entry["took"] = round(took)
        with self.history.open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")

    def install(self):
        command(self.root, [self.python, "-m", "pip", "install", "-e", ".[dev]"],
                "pip install", timeout=600)
        for requirement in stale_git_pins(self.root):
            command(self.root, [self.python, "-m", "pip", "install", "--force-reinstall", "--no-deps", requirement],
                    "pip install", timeout=600)

    def smoke(self, apart: bool = False):
        """TL-10: the new commit must at least build the app before Huo restarts on it.

        Twice (HX-99): `apart`, in the copy, and with the environment that Huo runs with once the files are there."""
        root, python = (self.copy.repo, self.copy.python) if apart else (self.root, self.python)
        with TemporaryDirectory(prefix="baton-smoke-", ignore_cleanup_errors=True) as data:
            command(root, [python, "-c", SMOKE_SCRIPT, data], "boot check",
                    timeout=SMOKE_TIMEOUT, env={"BATON_DATA_DIR": data} | (self.copy.around() if apart else {}))

    def validate(self):
        """The whole suite, in the copy."""
        root, around = self.copy.repo, self.copy.around()
        # A fresh pytest cache gives us only this run's failures, including
        # exact parametrized cases, independently of terminal summary settings.
        with TemporaryDirectory(prefix="baton-pytest-") as cache:
            # Node ID paths must be relative to the checkout where both runs start.
            argv = [self.copy.python, "-m", "pytest", "-q", "--rootdir=.", "-o", f"cache_dir={cache}"]
            try:
                command(root, argv, "pytest -q", timeout=PYTEST_TIMEOUT, env=around)
            except CommandFailure as first:
                if first.returncode != 1:  # pytest's exit code for failed tests
                    self.copy.doubt()      # it could not even run them: perhaps for something missing there
                    raise
                try:
                    failed = json.loads((Path(cache) / "v/cache/lastfailed").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    raise RuntimeError(f"{first}. Could not read failed test IDs") from first
                if not isinstance(failed, dict) or not failed:
                    raise RuntimeError(f"{first}. No failed test IDs available") from first
                # Parameter IDs can include private values. Keep them in the
                # selection passed to pytest and record only the test names.
                names = [node_id.partition("[")[0] for node_id in failed]
                if not all(_TEST_NAME.fullmatch(name) for name in names):
                    raise RuntimeError(f"{first}. Could not select failed tests by ID") from first
                names = list(dict.fromkeys(names))
                alone = ["-n", "0"] if len(failed) <= ONE_BY_ONE else []
                try:
                    command(root, [*argv, *alone, "--", *failed], "pytest retry", timeout=PYTEST_TIMEOUT, env=around)
                except (OSError, RuntimeError) as retry:
                    raise RuntimeError(f"{first} [{', '.join(names)}]. Retry failed ({retry})") from retry
                self.flaky_tests = names

    def not_as_it_was(self) -> str:
        """Why the folder that runs cannot move by itself: "branch", "dirty" or "moved". Empty when it can."""
        if self.git("branch", "--show-current") != "main":
            return "branch"
        if self.git("status", "--porcelain", "--untracked-files=all"):
            return "dirty"
        return "moved" if self.git("rev-parse", "HEAD") != self.running else ""

    def check(self, manual: bool = False):
        """Called by one worker shared by the timer, task completion and POST."""
        if not self.enabled or self.restarting:
            return
        force = manual or self._force_retry
        self._force_retry = False
        self.checked = time.time()
        try:
            self.git("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main")
            old = self.git("rev-parse", "HEAD")
            target = self.git("rev-parse", "origin/main")
            self.pending = target if self.git("rev-list", "-1", "HEAD..origin/main") else ""
            if why := self.not_as_it_was():
                self.reason = why
            elif not self.pending:
                self.reason = "current"
            elif not force and self.failed_target and target == self.failed_target and not self.only_slow(target):
                self.reason = "skipped"
                self.on_news("failed")           # also after the watchdog put the version before back
            elif sys.prefix == sys.base_prefix:
                self.reason = "venv"
            elif not force and self.asks() and self.proved != target:        # one already tested is one he asked for
                self.reason = "asked"
                self.on_news("available")
            else:
                # HX-99: he and the agents go on while it is tested; only the last step needs that nothing works.
                if self.proved != target:
                    self.prove(old, target)
                if why := self.not_as_it_was():          # the tests took a while: this says nothing of the version
                    self.reason = why
                elif not self.runner.reserve_update():
                    self.reason = "busy"
                else:
                    try:
                        self.apply(old, target)
                    finally:
                        if not self.restarting:
                            self.runner.release_update()
        except (OSError, RuntimeError) as exc:
            self.error = str(exc)
            self.reason = "failed"
            if self.pending and self.pending == self.failed_target:
                self.on_news("failed")

    def settle(self):
        """HX-76: a turn that began during the last checks may be about to end. After that it is cut, and it
        goes on by itself in the new process (`chat_kept.py`)."""
        until = time.monotonic() + SETTLE
        while self.at_work() and time.monotonic() < until:
            time.sleep(1)

    def failed(self, old, target, why, exc):
        self.failed_target = target
        self.record(old, target, why)
        raise RuntimeError(why) from exc

    def prove(self, old, target):
        """HX-99: test `target` in the copy apart. Nothing of what runs is touched, whatever happens."""
        self.flaky_tests = []
        self.since = time.time()
        self.reason = "testing"
        try:
            if self.git("rev-list", "-1", f"{target}..{old}"):
                raise RuntimeError("Local main and origin/main have diverged; fast-forward is impossible")
            self.copy.ready(self.root, target)
            self.validate()
            self.smoke(apart=True)
        except (OSError, RuntimeError) as exc:
            self.copy.sweep()                # the workers of a run that was cut go on by themselves
            self.failed(old, target, str(exc), exc)
        self.proved, self.took = target, time.time() - self.since

    def apply(self, old, target):
        """Move the folder that runs to `target`, which passed its tests, and restart. It takes seconds."""
        new = None
        dependencies = False
        try:
            self.reason = "moving"
            dependencies = bool(self.git("diff", "--name-only", old, target, "--", "pyproject.toml"))
            self.git("merge", "--ff-only", "--no-autostash", target)          # the one tested, even if there is a newer one by now
            new = self.git("rev-parse", "HEAD")
            if dependencies:
                self.install()
            self.smoke()
            if (self.git("branch", "--show-current") != "main" or
                    self.git("rev-parse", "HEAD") != new or self.git("status", "--porcelain")):
                raise RuntimeError("Checkout changed during validation")
            self.failed_target = ""
            self.error = ""
            self.record(old, new, "validated", self.took)
            self.settle()
            # TL-10: the restart helper starts `baton watchdog`, which rolls back
            # if a server built from `new` never answers /healthz.
            self.restart(boot_check=(old, new))
            self.restarting = True
            self.reason = "restart"
        except (OSError, RuntimeError) as exc:
            result = str(exc)
            if new and new != old:
                try:
                    if self.git("branch", "--show-current") != "main" or self.git("rev-parse", "HEAD") != new:
                        raise RuntimeError("Checkout moved before rollback")
                    if self.git("diff", "--cached", "--name-only"):
                        raise RuntimeError("Index changed before rollback")
                    self.git("reset", "--keep", old)
                    if dependencies:
                        self.install()
                    result += " (rolled back)"
                except (OSError, RuntimeError) as rollback:
                    result += f"; rollback failed: {rollback}"
            self.failed(old, target, result, exc)
