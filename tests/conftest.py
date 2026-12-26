"""Setup shared by every test: keep the suite independent of this computer.

Huo runs the whole suite on the owner's PC before every self-update. Since
GN-46/GN-65 that PC has the agents' Docker image and signed-in volumes, so the
real ``sandbox_setup()`` said "ready" there and tests that expect All
permissions to be unavailable failed only on that PC, blocking updates (GN-70).

The PC also has Codex's own session logs in ``~/.codex``. ``Settings`` reads
them by default, so a Codex chat goal saw the owner's real quota and stopped
with "quota" whenever his Codex window was under 10 % (GN-98).
"""

import contextlib
import functools
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import anyio.from_thread
import pytest
from jinja2 import FileSystemLoader
from starlette.testclient import TestClient

from baton import agent_chat, agents, config, egress, ping, plain_report, quotas, reach, usage

try:
    from playwright.sync_api import Browser, BrowserContext, Page, expect
except ImportError:         # silent: the tests that need a browser skip themselves and say so
    Browser = None
else:
    # HX-100: what a page must come to show has 20 s, not 5. It costs nothing when it comes, and a PC that runs eight
    # tests at once (his, at each update) takes over 5 s to start a program or make a copy of a folder.
    expect.set_options(timeout=20_000)

    def _patient(kind) -> None:
        """HX-107: the same for opening a page and pressing something, also where a test asks for less."""
        short = kind.set_default_timeout
        kind.set_default_timeout = lambda self, timeout: short(self, max(timeout, 20_000))

    _patient(Page)
    _patient(BrowserContext)


def _host_codex_homes() -> set[Path]:
    homes = {Path(config.Settings.codex_home), Path.home() / ".codex"}
    if os.environ.get("CODEX_HOME"):
        homes.add(Path(os.environ["CODEX_HOME"]))
    return {p.resolve() for p in homes}


_HOST_CODEX_HOMES = _host_codex_homes()


@functools.cache
def _holds_requests(path: Path) -> bool:
    return ".route(" in path.read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _requests_are_watched_from_the_start(request, monkeypatch):
    # HX-103: `page.route()` on an open page returns before Chromium has begun to hold its requests: one sent in the next
    # few milliseconds went past (17 of 900 times with the computer busy), and the test waited for it in vain. A route from
    # the start, for an address that nobody asks for, has it holding them before the page loads. Only where a test uses
    # one: a page that is held has no cache, so "back" loads it again.
    if Browser is None or not _holds_requests(request.path):
        return
    def watched(real):
        def made(self, *args, **kwargs):
            got = real(self, *args, **kwargs)
            getattr(got, "context", got).route("**/nobody-asks-for-this", lambda route: route.abort())
            return got
        return made
    for name in ("new_context", "new_page"):
        monkeypatch.setattr(Browser, name, watched(getattr(Browser, name)))


@pytest.fixture(autouse=True)
def _host_sandbox_not_ready(monkeypatch):
    # As on a computer with Docker but no sandbox image built. A test that needs
    # a ready sandbox injects ``sandbox_command`` / ``agent_sandbox_command`` or
    # patches this name again; tests of ``baton.sandbox`` itself are unaffected.
    monkeypatch.setattr(agent_chat, "sandbox_setup",
                        lambda agent, image, **_kw: [{"step": "image", "command": ""}])


@pytest.fixture(autouse=True)
def _no_task_journal(monkeypatch):
    # AO-10: when the tests run inside a Baton task, its agent has BATON_JOURNAL set;
    # a hook test must never append to that real journal (agent_guard.JOURNAL_ENV, JOURNAL_ROOT_ENV).
    for name in ("BATON_JOURNAL", "BATON_JOURNAL_ROOT"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _no_real_global_instructions(monkeypatch, tmp_path_factory):
    # SL: Apply on a global shift-left rule writes ~/.claude/CLAUDE.md and its siblings.
    # No test may ever reach the owner's real files: the home folder is a fresh one.
    from baton import chat_skills, shift_left

    home = tmp_path_factory.mktemp("shift-left-home")
    monkeypatch.setattr(shift_left, "default_home", lambda: home)
    monkeypatch.setattr(chat_skills, "home", lambda: home)


@pytest.fixture(autouse=True)
def _host_harness_container_not_ready(monkeypatch):
    # GN-181: the local harness's run_command asks Docker whether its container
    # can start. Here it never can; a test that runs commands injects a fake
    # ``command_sandbox`` (see tests/test_gn181_harness_command_container.py).
    from baton import local_harness

    monkeypatch.setattr(local_harness, "sandbox_setup",
                        lambda agent, image, **_kw: [{"step": "image", "command": ""}])


@pytest.fixture(autouse=True)
def _host_inbox_sandbox_not_ready(monkeypatch):
    # GN-207: a Claude Code inbox task runs only in the Docker sandbox. Here the
    # sandbox is never ready; a test that runs one injects ``setup`` and a fake
    # ``command_builder`` on ``runner.inbox_sandbox`` (tests/test_gn207_inbox_sandbox.py).
    from baton import inbox_sandbox

    monkeypatch.setattr(inbox_sandbox, "sandbox_setup",
                        lambda agent, image, **_kw: [{"step": "image", "command": ""}])


@pytest.fixture(autouse=True)
def _host_task_check_sandbox_not_ready(monkeypatch):
    # TL-15: a named check from the task page asks Docker whether its container can
    # start. Here it never can; tests inject ``sandbox_missing`` and a fake ``execute``
    # on ``TaskChecks`` (tests/test_tl15_task_checks.py).
    from baton import task_checks

    monkeypatch.setattr(task_checks, "sandbox_setup",
                        lambda agent, image, **_kw: [{"step": "image", "command": ""}])


@pytest.fixture(autouse=True)
def _host_learn_runner_not_ready(monkeypatch):
    # LE-07: python run blocks run in Docker. No test may ask this computer's Docker,
    # run a container or build the image: "no Docker here". Tests that run blocks
    # give ``LearnRunner`` a fake sandbox (tests/test_learn_run.py).
    from baton import learn_run

    def no_run(self, code, limits, data):
        raise learn_run.SandboxError("no Docker in tests")

    monkeypatch.setattr(learn_run.DockerSandbox, "state", lambda self, sha: "no-docker")
    monkeypatch.setattr(learn_run.DockerSandbox, "run", no_run)
    monkeypatch.setattr(learn_run.DockerSandbox, "build", lambda self, requirements, sha, log: False)


@pytest.fixture(autouse=True)
def _host_docker_not_watched(monkeypatch):
    # GN-103: the minute tick asks the Docker engine whether it answers. No test may
    # ask this computer's Docker (or raise an alert about it): "no Docker here".
    # Tests of the watch inject their own probe.
    from baton import docker_watch

    monkeypatch.setattr(docker_watch, "engine_state", lambda: "absent")


@pytest.fixture(autouse=True)
def _host_at_rest(request, monkeypatch):
    # The minute tick reads this computer and raises alerts about it, and a hot graphics card stops
    # tasks. On 2026-12-22 the owner's PC was running a model of his own: a real alert came beside the one
    # each test made, and no update of Huo passed. Every test sees a computer with nothing to do.
    from baton import machines, models

    monkeypatch.setattr(models.LocalModels, "gpus", lambda self: [])
    if request.module.__name__.rpartition(".")[2] == "test_machines":
        return              # what it tests is the reading itself
    real = machines.collect_host_metrics

    def at_rest(*args, **kwargs):
        metrics, net = real(*args, **kwargs)
        return metrics | {"cpu_pct": 5.0, "cpu_temp_c": None, "ram_pct": 30.0, "disk_pct": 40.0, "gpu": None,
                          "net": {"rx_bps": 0.0, "tx_bps": 0.0}, "logins": []}, net

    monkeypatch.setattr(machines, "collect_host_metrics", at_rest)


def _skipping_symlink(real):
    """``os.symlink`` that skips the test when Windows refuses the link (error 1314)."""
    def symlink(*args, **kwargs):
        try:
            return real(*args, **kwargs)
        except OSError as exc:
            # pytest makes a "current" link for every tmp_path and does without it when it cannot. A skip
            # there would skip every test on such a PC, and Huo would update itself with nothing tried.
            caller = sys._getframe(1)
            while caller and caller.f_globals.get("__name__", "").startswith("pathlib"):
                caller = caller.f_back
            ours = not caller or caller.f_globals.get("__name__") != "_pytest.pathlib"
            if ours and getattr(exc, "winerror", 0) == 1314:
                pytest.skip("this computer does not let a test make a symbolic link")
            raise

    return symlink


@pytest.fixture(autouse=True)
def _links_need_a_privilege(monkeypatch):
    # Windows lets a program make symbolic links only with its Developer Mode, which GitHub's has and the
    # owner's PC does not: there, what a test says about a link cannot be tried, and it is skipped.
    if os.name == "nt":
        monkeypatch.setattr(os, "symlink", _skipping_symlink(os.symlink))


@pytest.fixture(autouse=True)
def _host_guard_not_watched(monkeypatch, tmp_path):
    # GN-194: the minute tick audits git repositories and reads ~/.agent-guard. No test
    # may touch this computer's guard or its git settings: an empty guard home and no
    # audit. Tests of the watch inject their own audit and guard home.
    from baton import guard_watch

    monkeypatch.setenv("AGENT_GUARD_HOME", str(tmp_path / "guard-home"))
    monkeypatch.setattr(guard_watch, "run_audit", lambda roots, home: [])


@pytest.fixture(autouse=True)
def _host_docker_hidden_from_egress(monkeypatch):
    # HU-10: a managed worker or colleague opens an egress route (a Docker network
    # and a proxy container) before it starts. No test may touch the host's Docker:
    # every docker command the gateway runs "succeeds" here and the proxy says it
    # is ready. Tests of the gateway itself inject their own ``run``.
    calls: list[list[str]] = []

    def fake_docker(argv):
        calls.append(list(argv))
        out = "egress-proxy ready\n" if len(argv) > 1 and argv[1] == "logs" else ""
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

    monkeypatch.setattr(egress, "_run_docker", fake_docker)
    return calls


@pytest.fixture(autouse=True)
def _host_codex_logs_hidden(monkeypatch):
    # As on a computer where Codex never ran: the host's Codex home reads no
    # quota windows. A test that wants readings writes logs under its own
    # ``tmp_path`` (or patches ``quotas.all_windows``), which still work.
    real = quotas.codex_windows

    def codex_windows(codex_home, *args, **kwargs):
        if Path(codex_home).resolve() in _HOST_CODEX_HOMES:
            return []
        return real(codex_home, *args, **kwargs)

    monkeypatch.setattr(quotas, "codex_windows", codex_windows)
    monkeypatch.setattr(ping, "codex_windows", codex_windows)


def _host_usage_paths() -> set[Path]:
    paths = {Path(config.Settings.claude_home), Path(config.Settings.opencode_db), *_HOST_CODEX_HOMES}
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        paths.add(Path(os.environ["CLAUDE_CONFIG_DIR"]))
    if os.environ.get("BATON_OPENCODE_DB"):
        paths.add(Path(os.environ["BATON_OPENCODE_DB"]))
    return {p.resolve() for p in paths}


_HOST_USAGE_PATHS = _host_usage_paths()


@pytest.fixture(autouse=True)
def _host_usage_logs_hidden(monkeypatch):
    # GN-122: every app a test starts runs the minute tick once, and it read the
    # host's Claude Code, Codex and OpenCode logs for token usage (~0.7 s on the
    # owner's PC, and closing the test client waits for it). As on a computer
    # where no agent ever ran; logs under a test's ``tmp_path`` are still read.
    for name in ("read_claude_code", "read_codex", "read_opencode"):
        real = getattr(usage, name)

        def reader(path, reading, *, _real=real):
            if Path(path).resolve() in _HOST_USAGE_PATHS:
                return None
            return _real(path, reading)

        monkeypatch.setattr(usage, name, reader)


@pytest.fixture(autouse=True)
def _host_gemini_cli_hidden(monkeypatch):
    # GN-122: the minute tick asked the host's signed-in `agy` for its Gemini quota
    # (~2.6 s on the owner's PC, and closing the test client waits for it). No test
    # may run the real CLI: here it "answers" nothing. Tests of the quota read call
    # ``ping.fetch_gemini_quota`` or patch ``deps.fetch_gemini_quota`` themselves.
    from baton.routes import deps

    monkeypatch.setattr(deps, "fetch_gemini_quota",
                        lambda data_dir, *args, **kwargs: (False, "no Gemini CLI in tests"))


@pytest.fixture(autouse=True)
def _host_agents_hidden_from_conversations(monkeypatch):
    # HX-92: a conversation that a test opens without giving it a pretend agent started the host's
    # signed-in one, and spent his quota. As on a computer with none; a pretend one is given as always.
    from baton import agent_chat, chat_claude, chat_codex

    for module, find in ((agent_chat, "find_opencode"), (agent_chat, "find_agy"), (chat_claude, "find_claude"), (chat_codex, "find_codex")):
        monkeypatch.setattr(module, find, lambda: None)


# Where the programs of whoever runs the tests are, before any test changes the PATH.
_HOST_AGENTS = {path for path in (ping.find_claude(), ping.find_codex(), ping.find_agy(), agents.find_opencode()) if path}


def _not_the_hosts(find):
    """`find`, but it finds nothing where it would give the program of this computer. A pretend one is given as always."""
    def hidden():
        path = find()
        return None if path in _HOST_AGENTS else path

    return hidden


# The programs that have an account of his, start containers or read the computer.
_HOST_PROGRAMS = ("agy", "claude", "codex", "docker", "gh", "nvidia-smi", "opencode", "tailscale")
_which = shutil.which           # tests patch the other one
_HOST_FILES = {os.path.normcase(path) for path in (*map(_which, _HOST_PROGRAMS), *_HOST_AGENTS, reach.program()) if path}


@pytest.fixture(autouse=True)
def _host_programs_do_not_start(request, monkeypatch):
    """The net under the fixtures of this file: whatever a test forgets, it finds no such program on this computer.

    HX-100 looked at every program that the suite starts on the owner's PC: his graphics card was asked 1400 times, his
    GitHub token was read, and one test ran three containers with the accounts of his agents.
    """
    if request.module.__name__.rpartition(".")[2] == "test_sandbox":
        return              # one of its tests is of a real container, where there is one
    real = subprocess.Popen.__init__

    def start(self, args, *rest, **kwargs):
        first = str(args if isinstance(args, (str, bytes, os.PathLike)) else args[0])
        if os.path.basename(first).lower().partition(".")[0] in _HOST_PROGRAMS:
            path = first if os.path.dirname(first) else _which(first)
            if path and os.path.normcase(path) in _HOST_FILES:
                raise FileNotFoundError(2, "no test starts this program of the computer (tests/conftest.py)", first)
        real(self, args, *rest, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "__init__", start)


@pytest.fixture(autouse=True)
def _host_agents_hidden_from_the_lists_of_models(monkeypatch):
    # HX-100: every task asks each agent which models it has, and that started the host's own `codex` and `agy`:
    # 6 of the 8 seconds of each of these tests on the owner's PC, and none on GitHub, which has no agents. It made his
    # updates long, and failed in turn the tests that wait for something.
    from baton import model_lists, task_models

    for name in ("find_claude", "find_codex", "find_agy"):
        monkeypatch.setattr(task_models, name, _not_the_hosts(getattr(task_models, name)))
    monkeypatch.setattr(agents, "find_opencode", _not_the_hosts(agents.find_opencode))
    monkeypatch.setattr(task_models, "_cache", {})
    monkeypatch.setattr(agents, "_models_cache", None)
    monkeypatch.setattr(model_lists, "_where", None)
    monkeypatch.setattr(model_lists, "_kept", {})


@pytest.fixture(autouse=True)
def _host_models_hidden_from_plain_reports(monkeypatch):
    # GN-99: a finished task's Telegram report is rewritten by a real model CLI
    # (Claude Code, Codex, OpenCode). No test may call one: every model "fails"
    # here, so the report goes out unchanged. Tests of the rewrite inject a runner.
    def no_model(entry, report, **kwargs):
        raise plain_report.RewriteError("no real model in tests")

    monkeypatch.setattr(plain_report, "run_model", no_model)


@pytest.fixture(autouse=True)
def _host_agent_hidden_from_learn_corrections(monkeypatch):
    # LE-08: an answer to an exercise is corrected by the real Claude Code CLI. No test
    # may start it: here there is no agent, and running one fails. Tests of the
    # correction inject a fake ``run`` and ``find`` on ``ctx.learn_corrector``.
    from baton import learn_correct

    def no_agent(prompt, **kwargs):
        raise learn_correct.CorrectionUnavailable("no_agent", "no real agent in tests")

    monkeypatch.setattr(learn_correct, "find_agent", lambda: None)
    monkeypatch.setattr(learn_correct, "run_claude", no_agent)


@pytest.fixture(autouse=True)
def _host_agent_hidden_from_the_learn_helper(monkeypatch):
    # LE-24: the helper on a part's page asks the real Claude Code CLI too. Same rule: no
    # agent here, so the page does not offer it; its tests inject ``run`` and ``find``.
    from baton import learn_help

    def no_agent(system, user, **kwargs):
        raise learn_help.HelpUnavailable("no_agent", "no real agent in tests")

    monkeypatch.setattr(learn_help, "find_agent", lambda: None)
    monkeypatch.setattr(learn_help, "run_claude", no_agent)


@pytest.fixture(autouse=True)
def _host_agent_hidden_from_the_readings(monkeypatch):
    # LE-26: a reading is explained by the real Claude Code CLI, after Huo downloads it. No
    # agent and no download here: its tests inject ``run``, ``find`` and ``get``.
    from baton import learn_log

    def no_agent(system, user, schema, **kwargs):
        raise learn_log.ReadingUnavailable("no_agent", "no real agent in tests")

    monkeypatch.setattr(learn_log, "find_agent", lambda: None)
    monkeypatch.setattr(learn_log, "run_claude", no_agent)


@pytest.fixture(autouse=True)
def _host_claude_rules_hidden(monkeypatch):
    """What the owner's own Claude Code settings allow is one more request when a conversation opens."""
    from baton import claude_own
    real, host = claude_own.allowed, os.environ.get("CLAUDE_CONFIG_DIR")
    monkeypatch.setattr(claude_own, "allowed", lambda: real() if os.environ.get("CLAUDE_CONFIG_DIR") != host else [])


_TEMPLATES = Path(config.__file__).resolve().parent / "templates"


def _without_waiting(real):
    """``sqlite3.connect`` that does not wait for the disk at each write (HX-137): only a power cut could tell, and a test has nothing to lose."""
    def connect(*args, **kwargs):
        conn = real(*args, **kwargs)
        with contextlib.suppress(sqlite3.Error):            # silent: a file that is not a database says so when it is asked something
            sqlite3.Connection.execute(conn, "PRAGMA synchronous = OFF")
        return conn
    return connect


sqlite3.connect = _without_waiting(sqlite3.connect)
_MOULDS: dict[str, bytes] = {}
# What is tried there is how connections are opened, or that a folder with a database in it can be deleted (Windows does not with an open one).
_NOT_HELD = ("test_hx136_kept", "test_hx98_light", "test_worktree_reviews_collected")


def _mould(tmp_path_factory, name: str, make) -> bytes:
    """A new database of that kind, as Huo makes it. Once for each process of tests."""
    if name not in _MOULDS:
        first = tmp_path_factory.mktemp("mould") / f"{name}.sqlite3"
        make(first)
        with contextlib.closing(sqlite3.connect(first)) as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        _MOULDS[name] = first.read_bytes()
    return _MOULDS[name]


@pytest.fixture(autouse=True)
def _a_new_database_is_a_copy(request, monkeypatch, tmp_path_factory):
    # HX-137: nearly every test has a database of its own, and making its hundred tables was a good part of what a small one took. The
    # first one of each process is made as Huo makes it, and the others are copies of it. While a test goes on its connections are
    # used again, as they are while Huo serves (HX-136), and all are closed when it ends. Not where that is what is tried, nor where
    # the folder has something of an older Huo to bring in.
    from baton import db

    module = request.module.__name__.rpartition(".")[2]
    if module == "test_db":
        yield
        return
    real, held, lock = db._ensure_initialized, {}, threading.RLock()
    finished = False

    def made(data_dir, path):
        if db._file_key(path) is None and not any((path.parent / name).exists() for name in ("tasks.json", "ranking.sqlite3")):
            empty = _mould(tmp_path_factory, "baton", lambda first: real(first.parent, first))
            with db._init_lock:
                if db._file_key(path) is None:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(empty)
                    db._schema_init_count += 1
                    db._initialized[path] = db._file_key(path)
        real(data_dir, path)
        if path not in held and module not in _NOT_HELD and request.node.name not in _NOT_HELD:
            with lock:
                if not finished and path not in held:
                    held[path] = db.held_open(data_dir)
                    held[path].__enter__()

    monkeypatch.setattr(db, "_ensure_initialized", made)
    yield
    # A background chat can still be entering held_open. Wait for its __enter__ and stop
    # admitting new holders before calling __exit__ on any of the generators.
    with lock:
        finished = True
    for one in held.values():
        one.__exit__(None, None, None)


@pytest.fixture(autouse=True)
def _so_are_those_of_the_town_hall(monkeypatch, tmp_path_factory):
    # The same for its two, which each app opens when it begins.
    from townhall.store import TownHallStore
    from townhall.workflow_store import WorkflowJournal

    def copied(kind):
        real = kind.__init__

        def begin(self, db_path, *args, **kwargs):
            path = Path(db_path)
            if not path.exists():
                empty = _mould(tmp_path_factory, kind.__name__, lambda first: real(kind.__new__(kind), first))
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(empty)
            real(self, db_path, *args, **kwargs)
        monkeypatch.setattr(kind, "__init__", begin)
    copied(TownHallStore)
    copied(WorkflowJournal)

    opened = WorkflowJournal._connect

    def connect(self):
        conn = opened(self)                                 # it asks to wait for the disk
        conn.execute("PRAGMA synchronous = OFF")
        return conn
    monkeypatch.setattr(WorkflowJournal, "_connect", connect)


@pytest.fixture(autouse=True)
def _one_loop_for_each_test(monkeypatch):
    # HX-137: a `TestClient` outside of a `with` made a thread, an event loop and its pool of threads for each request, and took them down
    # after it: on Windows more than what Huo did with the request, and a page in a browser asks for eighty things. Here the
    # requests of a test share one, as those of Huo do, and it goes with the test.
    kept, lock, real = [], threading.Lock(), TestClient._portal_factory

    @contextlib.contextmanager
    def shared(self):
        if self.portal is not None:
            with real(self) as portal:
                yield portal
            return
        with lock:
            if not kept:
                opened = anyio.from_thread.start_blocking_portal(**self.async_backend)
                kept.extend((opened, opened.__enter__()))
        yield kept[1]

    monkeypatch.setattr(TestClient, "_portal_factory", shared)
    yield
    if kept:
        kept[0].__exit__(None, None, None)


@functools.cache
def _template(folder: str, name: str):
    return _read_template(FileSystemLoader(folder), None, name)


_read_template = FileSystemLoader.get_source


@pytest.fixture(autouse=True)
def _the_templates_are_read_once(monkeypatch):
    # HX-137: each app reads the sixty templates of Huo when it opens, and they do not change in a run. Those of another folder, as always.
    def read(self, environment, name):
        if [Path(place) for place in self.searchpath] != [_TEMPLATES]:
            return _read_template(self, environment, name)
        return _template(str(_TEMPLATES), name)

    monkeypatch.setattr(FileSystemLoader, "get_source", read)


@pytest.fixture(autouse=True)
def _the_minute_begins_later(monkeypatch):
    # HX-137: with each app that a test opened, the round of the minute (thirty steps) began, and closing the app waited for it. The
    # tests of a step ask for the round themselves (`app.state.quota_tick()`), and would have two at once.
    from baton import web

    monkeypatch.setattr(web, "TICK_AT_START", False)


_HEAD: list[str] = []


@pytest.fixture(autouse=True)
def _the_commit_of_huo_is_asked_once(monkeypatch):
    # HX-137: each app that a test opens asks git which commit it runs, a program for each. It is the same one in the whole run.
    from baton import self_update

    here, real = Path(self_update.__file__).resolve().parent.parent, self_update.command

    def command(root, argv, *args, **how):
        if list(argv) != ["git", "rev-parse", "HEAD"] or Path(root).resolve() != here:
            return real(root, argv, *args, **how)
        if not _HEAD:
            _HEAD.append(real(root, argv, *args, **how))
        return _HEAD[0]

    monkeypatch.setattr(self_update, "command", command)


@pytest.fixture(autouse=True)
def _host_git_config_hidden(monkeypatch, tmp_path_factory):
    # GN-196: the owner's PC sets a global core.hooksPath (agent-guard, GN-191)
    # whose pre-push hook refuses pushes to unapproved remotes, so every test that
    # pushes to a temporary bare repository failed there and blocked updates.
    # Git reads an empty global config instead, as on CI; the real one is never
    # touched. A test can still point GIT_CONFIG_GLOBAL elsewhere itself.
    empty = tmp_path_factory.getbasetemp() / "empty-gitconfig"
    if not empty.exists():
        empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


# GN-212: browser tests skip themselves when Playwright or Chromium is missing, so a
# CI job without a browser stays green while they never run. The CI job that installs
# Chromium sets BATON_REQUIRE_BROWSER=1: there, such a skip is a failure instead.
_BROWSER_SKIP_WORDS = ("chromium", "playwright")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.skipped and os.environ.get("BATON_REQUIRE_BROWSER") == "1":
        reason = str(report.longrepr[-1] if isinstance(report.longrepr, tuple) else report.longrepr)
        if any(word in reason.lower() for word in _BROWSER_SKIP_WORDS):
            report.outcome = "failed"
            report.longrepr = f"BATON_REQUIRE_BROWSER=1 but the browser test was skipped: {reason}"
    return report


@pytest.fixture(autouse=True)
def _no_real_status_pages(monkeypatch):
    # HX-08: Quotas and a failed chat read the providers' public status pages. No test does; one
    # that needs an answer patches this name again (tests/test_hx08_provider_status.py).
    from baton import provider_status

    async def nothing(_url):
        return None

    monkeypatch.setattr(provider_status, "fetch", nothing)


@pytest.fixture(autouse=True)
def _no_real_task_scheduler(monkeypatch):
    # HX-93: `baton service` starts and stops the Huo of whoever runs the tests. tests/test_hx93_cli.py gives it another.
    from baton import service

    monkeypatch.setattr(service, "_schtasks", lambda *args: pytest.fail("a test asked the real Task Scheduler"))


@pytest.fixture(autouse=True)
def _no_real_agent_versions(monkeypatch):
    # HX-74: the pages ask which version of each CLI is here and which one npm has. No test runs a
    # real CLI or asks a registry; tests/test_hx74_agents.py gives both their answers.
    from baton import agent_health, agent_updates

    monkeypatch.setattr(agent_updates, "read_version", lambda exe: "")
    monkeypatch.setattr(agent_updates, "fetch_latest", lambda package: "")
    # HX-93: nor asks one whether he is signed in; tests/test_hx93_health.py does, to a program of its own.
    monkeypatch.setattr(agent_health, "state_of", lambda agent, exe, version="": "" if exe else "missing")
