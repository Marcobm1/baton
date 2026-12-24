"""Command line: python -m baton <command>  (or just `baton <command>`)."""

from __future__ import annotations

import argparse
import asyncio
import faulthandler
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

_SAFE_TASK_NAME = re.compile(r"^[A-Za-z0-9 _.-]{1,128}$")


def _settings():
    from .config import Settings

    return Settings.from_env()


def windows_restart(data_dir: Path, task_name: str = "Baton"):
    """Hand off to an independent process before the server starts shutting down."""
    name = (task_name or "").strip()
    if not _SAFE_TASK_NAME.fullmatch(name):
        raise ValueError(f"Unsafe Windows scheduled task name: {task_name!r}")
    subprocess.run(["schtasks", "/Query", "/TN", name], check=True,
                   capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    # The scheduled action can include the venv launcher, which exits just
    # after pythonw. Wait for Task Scheduler to release the instance as well.
    script = f"""
        $ErrorActionPreference = 'Stop'
        Wait-Process -Id {os.getpid()} -ErrorAction SilentlyContinue
        $scheduler = New-Object -ComObject Schedule.Service
        $scheduler.Connect()
        $task = $scheduler.GetFolder('\\').GetTask('{name}')
        for ($i = 0; $i -lt 120; $i++) {{
            if ($task.State -eq 3) {{
                schtasks /Run /TN '{name}'
                if ($LASTEXITCODE -eq 0) {{ exit 0 }}
            }}
            Start-Sleep -Seconds 1
        }}
        throw 'Scheduled task {name} did not become ready or restart.'
    """
    with (data_dir / "update-restart.log").open("ab") as log:
        subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB)


def start_watchdog(data_dir: Path, root: Path, old: str, new: str, *, host: str, port: int,
                   task_name: str = "Baton"):
    """TL-10: an independent `baton watchdog` that rolls back if `new` never answers /healthz."""
    argv = [sys.executable, "-m", "baton", "watchdog", "--old", old, "--new", new, "--root", str(root),
            "--data-dir", str(data_dir), "--host", host, "--port", str(port), "--task", task_name,
            "--pid", str(os.getpid())]
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB) if os.name == "nt" else 0
    with (data_dir / "update-restart.log").open("ab") as log:
        return subprocess.Popen(argv, cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                creationflags=flags, start_new_session=os.name != "nt")


LOG_MAX_BYTES = 5 * 1024 * 1024


def _rotate_log(path: Path, max_bytes: int = LOG_MAX_BYTES) -> Path:
    """Keep one previous log: baton.log over the limit becomes baton.log.1.

    Done once at start-up, before the file is opened, so nothing holds it open
    (Windows cannot rename an open file). Baton restarts on every update, which
    is often enough for a log this small.
    """
    try:
        if path.stat().st_size > max_bytes:
            path.replace(path.with_name(path.name + ".1"))
    except OSError:
        pass
    return path


def _log_config() -> dict:
    """Uvicorn's own log format with the date and time in front of every line."""
    import copy

    from uvicorn.config import LOGGING_CONFIG

    config = copy.deepcopy(LOGGING_CONFIG)
    for name in ("default", "access"):
        fmt = config["formatters"][name]
        fmt["fmt"] = "%(asctime)s " + fmt["fmt"]
        fmt["datefmt"] = "%Y-%m-%d %H:%M:%S"
    # Baton's own warnings (a background step that failed, a hook that raised)
    # go to the same log, with the same date in front.
    config["loggers"]["baton"] = {"handlers": ["default"], "level": "INFO", "propagate": False}
    return config


# Seconds an open connection may hold up a shutdown: an answer that is being written has them to end.
# The event streams of the pages, which never end by themselves, are ended at once (closing.py).
SHUTDOWN_GRACE = 5


# HX-117: and how long its process may go on after the server has closed. Python waits for every thread that still works
# (asyncio, up to 5 minutes), and until the process ends Windows does not start the next one.
LEAVE_SECONDS = 10


def _leave(end) -> None:
    """The process did not end by itself: say what it was waiting for, and end it."""
    try:
        print(f"baton: still here {LEAVE_SECONDS} s after closing; what it waits for:", file=sys.stderr, flush=True)
        faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
    except (AttributeError, OSError, ValueError):   # silent: a log that cannot be written must not keep it alive
        pass
    end()


def _server(app, host: str, port: int, end=None):
    """`end` leaves the process at once, if it has not ended by itself. All that has to be saved was, when the app closed."""
    import uvicorn

    class Server(uvicorn.Server):
        async def shutdown(self, sockets=None) -> None:
            if (streams := getattr(getattr(app, "state", None), "streams", None)) is not None:
                streams.end()
            await super().shutdown(sockets)

        async def serve(self, sockets=None) -> None:
            try:
                await super().serve(sockets)
            finally:
                if end is not None:
                    last = threading.Timer(LEAVE_SECONDS, _leave, (end,))
                    last.daemon = True
                    last.start()

    return Server(uvicorn.Config(app, host=host, port=port, log_level="info", log_config=_log_config(),
                                         timeout_graceful_shutdown=SHUTDOWN_GRACE))


def cmd_serve(args) -> int:
    from .web import create_app

    s = _settings()
    if sys.stdout is None or sys.stderr is None:
        # Started without a console (pythonw.exe, a Windows scheduled task):
        # there is nowhere to print, so the server log goes to a file.
        s.data_dir.mkdir(parents=True, exist_ok=True)
        log = open(_rotate_log(s.data_dir / "baton.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    restarting = False

    def restart(boot_check: tuple[str, str] | None = None):
        nonlocal restarting
        if os.name == "nt":
            try:
                windows_restart(s.data_dir, s.scheduled_task)
            except (subprocess.SubprocessError, ValueError) as exc:
                raise RuntimeError(f"Could not prepare scheduled task {s.scheduled_task}") from exc
        if boot_check:
            # A self-update (not a plain restart): watch that the new commit comes up.
            try:
                start_watchdog(s.data_dir, Path(__file__).resolve().parent.parent, *boot_check,
                               host=args.host, port=args.port, task_name=s.scheduled_task)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                print(f"baton: could not start the boot check ({type(exc).__name__}); restarting without it",
                      file=sys.stderr, flush=True)
        restarting = True
        server.should_exit = True

    def end():
        if restarting and os.name != "nt":
            os.execv(sys.executable, [sys.executable, "-m", "baton", *sys.argv[1:]])
        os._exit(0)

    server = _server(create_app(s, restart=restart), args.host, args.port, end)
    try:                    # HX-78: where `baton thread` and `baton mcp` find it
        (s.data_dir / "serving.json").write_text(json.dumps({"port": args.port}), encoding="utf-8")
    except OSError as exc:
        print(f"baton: could not say which port it uses ({type(exc).__name__}); `baton thread` will need --url", file=sys.stderr)
    server.run()
    if restarting and os.name != "nt":
        os.execv(sys.executable, [sys.executable, "-m", "baton", *sys.argv[1:]])
    return 0


def cmd_index(args) -> int:
    from .github import Hub, index_markdown

    s = _settings()
    projects, errors = asyncio.run(Hub(s).load(force=True))
    text = index_markdown(projects, lang=args.lang or s.lang)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    for e in errors:
        print(f"warning: {e}", file=sys.stderr)
    return 1 if errors and not projects else 0


def cmd_check(args) -> int:
    from .project_detail import normalize_owner_tag
    from .status import parse, size_warnings
    from .status_check import base_problems, map_problems, read_archive

    # The same owner tag as the queue (BATON_OWNER_TAG), unless given here.
    owner_tag = normalize_owner_tag(args.owner_tag or os.environ.get("BATON_OWNER_TAG", ""))
    bad = 0
    for path in args.files:
        file = Path(path)
        text = file.read_text(encoding="utf-8")
        archive = read_archive(file)
        st = parse(text, owner_tag=owner_tag, archive=archive)
        problems = st.problems + map_problems(text, owner_tag, archive)
        if args.base:
            problems += base_problems(file, text, archive, args.base)
        if problems:
            bad += 1
            for p in problems:
                print(f"{path}: {p}")
        else:
            print(f"{path}: ok ({st.name}, {st.status}, {st.priority}, updated {st.updated})")
        # Size is advice: it never changes the exit status.
        for w in size_warnings(text):
            print(f"{path}: warning: {w}")
    return 1 if bad else 0


def cmd_learn_check(args) -> int:
    from .config import configured_learning_dir
    from .learn_run import REQUIREMENTS_FILE, read_requirements
    from .learning import Part, load_course

    folder = args.dir or configured_learning_dir()
    if not folder:
        print("baton learn check: no folder given and BATON_LEARNING_DIR is not set", file=sys.stderr)
        return 2
    course = load_course(Path(folder))
    problems = [str(p) for p in course.problems]
    try:     # LE-07: the pins python run blocks are built with
        read_requirements(Path(folder))
    except (ValueError, OSError) as exc:
        problems.append(f"{REQUIREMENTS_FILE}: {exc}")
    for problem in problems:
        print(problem)
    # LE-18: warnings (options that seem to need their order, an explanation naming an
    # option by position) are printed but never fail the check.
    for warning in course.warnings:
        where = f"{warning.file}:{warning.line}" if warning.line else warning.file
        print(f"{where}: warning: {warning.message}")
    warned = f", {len(course.warnings)} warning(s)" if course.warnings else ""
    if problems:
        print(f"{folder}: {len(problems)} problem(s){warned}", file=sys.stderr)
        return 1
    topics = list(course.topics())
    parts = sum(1 for t in topics for p in t.parts if isinstance(p, Part))
    print(f"{folder}: ok ({len(course.subjects)} subjects, {len(topics)} topics, {parts} parts{warned})")
    return 0


def cmd_learn_build_runner(args) -> int:
    """LE-07: build the image python run blocks run in, from the content's requirements-run.txt."""
    from .config import Settings, configured_learning_dir
    from .learn_run import BUILD_LOG, IMAGE, REQUIREMENTS_FILE, LearnRunner

    folder = args.dir or configured_learning_dir()
    if not folder:
        print("baton learn build-runner: no folder given and BATON_LEARNING_DIR is not set", file=sys.stderr)
        return 2
    runner = LearnRunner(Settings.from_env().data_dir)
    print(f"Building {IMAGE} from {Path(folder) / REQUIREMENTS_FILE} (log: {runner.build_log}) ...")
    try:
        ok = runner.build_now(Path(folder))
    except (ValueError, OSError) as exc:
        print(f"baton learn build-runner: {exc}", file=sys.stderr)
        return 1
    if not ok:
        print(f"The build failed: see {BUILD_LOG} in Baton's data folder ({runner.build_log}).", file=sys.stderr)
        return 1
    print(f"{IMAGE}: ready ({runner.status(Path(folder)).state})")
    return 0


def _here(args):
    """HX-93: (settings, port) of the Huo of this installation, from whatever folder this is run in."""
    from .service import ROOT
    from .thread_client import SERVING

    if "BATON_ENV_FILE" not in os.environ and (ROOT / ".env").is_file():
        os.environ["BATON_ENV_FILE"] = str(ROOT / ".env")
    settings = _settings()
    port = args.port
    if not port:
        try:
            port = int(json.loads((settings.data_dir / SERVING).read_text(encoding="utf-8"))["port"])
        except (OSError, ValueError, KeyError, TypeError):      # silent: it has not started here yet
            port = 8787
    return settings, port


def cmd_status(args) -> int:
    from . import qr
    from .reach import Reach
    from .service import Service, ServiceError
    from .watchdog import answering_build, health_url

    s, port = _here(args)
    here = health_url("127.0.0.1", port).removesuffix("/healthz")
    build, reach = answering_build(here + "/healthz"), Reach(s.public_url, port)
    other = reach.base()
    starts = None
    if os.name == "nt":
        try:
            service = Service(s.scheduled_task, port=port)
            task = service.installed()
            starts = "no" if not task else "yes" if service.is_ours(task) else "another"
        except ServiceError as exc:
            print(f"baton: {exc}", file=sys.stderr)
    if args.json:
        print(json.dumps({"up": bool(build), "build": build, "here": here, "other": other, "tailscale": reach.look()["state"],
                          "starts_with_windows": starts, "data": str(s.data_dir)}, indent=2))
        return 0 if build else 1
    print("Huo            " + (f"up ({build.partition('-')[0]})" if build else "not running: baton service restart, or baton serve"))
    print(f"This computer  {here}")
    print(f"Other devices  {other or 'no address yet: Settings > Access and security'}")
    if starts is not None:
        print("With Windows   " + {"yes": "yes", "no": "no: baton service install", "another": f"the task {s.scheduled_task} starts another one"}[starts])
    print(f"Its data       {s.data_dir}")
    if other and build and sys.stdout.isatty():
        try:
            print("\n" + qr.text(other + "/"))
            # What runs here as him, an agent too, could make itself a session with a code given here.
            print("A device that is not signed in yet needs the code of Settings > Access and security.")
        except (ValueError, UnicodeEncodeError):                # silent: the address is above
            pass
    return 0 if build else 1


def cmd_doctor(args) -> int:
    from . import doctor

    s, port = _here(args)
    found = doctor.look(s, port=port)
    done = doctor.fix(s, found) if args.fix else []
    if args.json:
        print(json.dumps({"found": found, "done": done}, indent=2))
    else:
        wide = max(len(one["name"]) for one in found)
        for one in found:
            print(f"{ {'ok': ' ok ', 'note': 'note', 'bad': ' NO '}[one['state']]}  {one['name']:<{wide}}  {one['said']}")
            if one["do"] and not (done and one.get("fix")):
                print(f"{'':<{wide + 8}}{one['do']}")
        for each in done:
            print(each)
    return 1 if any(one["state"] == "bad" for one in found) else 0


def _under_way(data_dir: Path) -> int:
    """How many tasks an order to stop would cut."""
    from .task_store import TaskStore

    return sum(task.status == "running" for task in TaskStore(data_dir).all()) if (data_dir / "baton.sqlite3").is_file() else 0


def cmd_service(args) -> int:
    from .service import Service, ServiceError

    if os.name != "nt":
        print("baton service: only on Windows. Elsewhere run `baton serve` from systemd or launchd.", file=sys.stderr)
        return 2
    s, port = _here(args)
    try:
        service = Service(s.scheduled_task, port=port)
        if args.do == "status":
            task, build = service.installed(), service.answers()
            print(f"Starts with Windows: {'no' if not task else 'yes' if service.is_ours(task) else 'the task of that name runs something else'}")
            print("Running: " + (f"yes, {service.url.removesuffix('/healthz')} ({build.partition('-')[0]})" if build else "no"))
            print(f"Log: {s.data_dir / 'baton.log'}")
            return 0 if task and build else 1
        if args.do in ("restart", "uninstall") and not args.yes and (busy := _under_way(s.data_dir)):
            print(f"baton service: {busy} task(s) under way would stop. Wait for them, or add --yes.", file=sys.stderr)
            return 1
        if args.do == "install":
            said = {"same": "It was already installed, and it runs.", "installed": "Installed. Huo is already open, so it starts by itself from the next time you sign in.",
                    "started": f"Installed and running: {service.url.removesuffix('/healthz')}",
                    "silent": f"Installed, but it does not answer yet. Look at {s.data_dir / 'baton.log'}"}[done := service.install(force=args.force)]
            print(said)
            return 1 if done == "silent" else 0
        if args.do == "restart":
            up = service.restart()
            print("Running again." if up else f"It does not answer yet. Look at {s.data_dir / 'baton.log'}")
            return 0 if up else 1
        print(f"Taken away. What Huo keeps stays in {s.data_dir}" if service.uninstall() else "It was not installed.")
        return 0
    except ServiceError as exc:
        print(f"baton service: {exc}", file=sys.stderr)
        return 1


def cmd_status_compact(args) -> int:
    from .status import size_warnings
    from .status_compact import compact_file

    path = Path(args.path)
    if not path.is_file():
        print(f"{path}: not found", file=sys.stderr)
        return 1
    before = path.stat().st_size
    result = compact_file(path, dry_run=args.dry_run)
    if not result.changed:
        print(f"{path}: nothing passes the caps ({before / 1000:.1f} KB)")
        return 0
    order = ("next", "decisions", "done recently", "log")
    moved = ", ".join(f"{result.moved[key]} from {key.capitalize()}" for key in order if result.moved.get(key))
    after = len(result.status.encode("utf-8"))
    verb = "would move" if args.dry_run else "moved"
    print(f"{path}: {verb} {moved}; {before / 1000:.1f} KB -> {after / 1000:.1f} KB")
    for name in result.files:
        print(f"  {'would write' if args.dry_run else 'wrote'} {path.parent / name}")
    for w in size_warnings(result.status):
        print(f"{path}: warning: {w}")
    return 0


def cmd_status_review(args) -> int:
    from .map_review import command

    return command(_settings(), args.interactive)


def cmd_new(args) -> int:
    from .status import template

    target = Path(args.path)
    if target.exists() and not args.force:
        print(f"{target} already exists (use --force to overwrite)", file=sys.stderr)
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(template(args.name, args.who), encoding="utf-8")
    print(f"created {target}")
    return 0


def cmd_quotas(args) -> int:
    from .quotas import all_windows

    s = _settings()
    print(json.dumps(all_windows(s.data_dir, s.codex_home), indent=2))
    return 0


def cmd_usage(args) -> int:
    """HX-73: what was spent, from Huo's own history, after reading what the agents' logs have new."""
    from . import own_settings, usage, usage_history
    from .usage_page import money

    s = _settings()
    keep = own_settings.get(s.data_dir, "usage_keep")
    usage.collect(s.claude_home, s.codex_home, s.opencode_db, data_dir=s.data_dir, keep_days=None if keep == "always" else int(keep))
    data = usage_history.view(s.data_dir, args.days)
    if args.json:
        print(json.dumps(usage_history.as_json(data), indent=2))
        return 0
    rows = [(model, agent, one) for (agent, model), one in data["models"]]
    width = max((len(model) for model, *_ in rows), default=5)
    for model, agent, one in (*rows, ("total", "", data["total"])):
        cost = "no price" if one.total and one.unpriced == one.total else money(one.cost, "en")
        print(f"{model:<{width}}  {agent:<11}  {usage.human(one.total):>8}  {cost:>10}".rstrip())
    print("The cost is an estimate of what the API would charge; a subscription is paid instead.")
    return 0


def cmd_ping(args) -> int:
    from .ping import refresh

    s = _settings()
    rc = 0
    for name in ("claude", "codex"):
        if args.what in (name, "all"):
            ok, msg = refresh(name, s.data_dir, s.ping_model)
            print(f"{name}: {msg}")
            rc |= 0 if ok else 1
    return rc


def cmd_delegate(args) -> int:
    from . import delegate
    from .agents import opencode_models

    if args.list:
        print("\n".join(opencode_models()) or "No models (is OpenCode installed?)")
        return 0
    if not args.model:
        print("Choose a model with -m (see: baton delegate --list)", file=sys.stderr)
        return 2
    if args.web and args.write:
        # A web page could carry hidden instructions ("prompt injection"); they
        # must never reach a model that has a terminal.
        print("--web and --write can't be used together.", file=sys.stderr)
        return 2
    prompt = sys.stdin.read() if args.prompt in (None, "-") else args.prompt
    if not prompt.strip():
        print("Give the subtask as an argument, or with - read it from stdin.", file=sys.stderr)
        return 2
    if not args.kind.strip():
        print("Give the assignment a type.", file=sys.stderr)
        return 2
    return delegate.run(args.model, prompt, cwd=args.dir, write=args.write, timeout=args.timeout,
                        web=args.web, kind=args.kind.strip())


def cmd_rate(args) -> int:
    from .ranking import cli_ranking

    try:
        cli_ranking().review(args.job, args.agent, args.fulfillment,
                             args.correctness, args.rework, args.comment)
    except KeyError:
        print(f"Unknown delegation #{args.job}.", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"Saved agent review for delegation #{args.job}.")
    return 0


def cmd_say(args) -> int:
    """AO-03: one report from a running task's agent, written to its outbox."""
    from . import outbox

    try:
        outbox.write(args.kind, " ".join(args.text), args.pct)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Could not write the report ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(f"Reported {args.kind} to Baton.")
    return 0


def cmd_ask(args) -> int:
    """AO-04: ask the owner from inside a running task and print the answer.

    Exit 0 with the answer, or with the default when none came in time; with no
    default it prints "pending" (exit 0 too: the agent decides how to go on).
    Exit 1 when refused (five a task) or the task ended; 2 for a bad question."""
    from . import task_questions

    try:
        wait = task_questions.parse_wait(args.wait) if args.wait else task_questions.WAIT_DEFAULT
        how, text = task_questions.ask(" ".join(args.text), args.option or [], args.default or "", wait)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Could not write the question ({type(exc).__name__}).", file=sys.stderr)
        return 1
    if how == "answered":
        print(text)
        return 0
    if how == "default":
        print("No answer in time; using the default.", file=sys.stderr)
        print(text)
        return 0
    if how == "pending":
        print("No answer in time and no default: decide yourself or stop and explain.", file=sys.stderr)
        print("pending")
        return 0
    print(f"Not asked: {text}" if how == "refused" and text else "Not asked: the task is ending.",
          file=sys.stderr)
    print(how)
    return 1


def cmd_statusline(args) -> int:
    from .statusline import main

    return main()


def cmd_monitor_agent(args) -> int:
    from .monitor_agent import run_agent

    url = args.url or os.environ.get("BATON_URL", "")
    token = args.token or os.environ.get("BATON_AGENT_TOKEN", "")
    return run_agent(url, token, interval=args.interval, once=args.once)


def cmd_prune_worktrees(args) -> int:
    from .config import _load_dotenv, configured_data_dir, parse_work_folders
    from .task_store import TaskStore
    from .worktree import LocalRepos, prune_task_worktrees

    env_file = Path(os.environ.get("BATON_ENV_FILE", ".env"))
    for key in ("BATON_LOCAL_ROOT", "BATON_LOCAL_PATHS", "BATON_WORK_FOLDERS"):
        _load_dotenv(env_file, only=key)
    repos = LocalRepos(os.environ.get("BATON_LOCAL_ROOT", ""), os.environ.get("BATON_LOCAL_PATHS", ""))
    folders = [Path(path) for _, path in parse_work_folders(os.environ.get("BATON_WORK_FOLDERS", ""))]
    print("Applying worktree cleanup." if args.apply else "Preview only. Use --apply to remove candidates.")
    for task_id, result in prune_task_worktrees(
        TaskStore(configured_data_dir()), repos, apply=args.apply, work_folders=folders,
    ):
        print(f"{task_id}: {result}")
    return 0


def cmd_sandbox_login(args) -> int:
    from .sandbox import AGENT_SANDBOX_PROFILES, docker_available, find_docker, sandbox_login_command

    s = _settings()
    # OpenCode lives in its own image (GN-133); the other CLIs share the agents image.
    opencode = args.agent == "opencode"
    image = args.image or (s.sandbox_image if opencode else s.agents_sandbox_image)
    dockerfile = "opencode-sandbox" if opencode else "agents-sandbox"
    if not find_docker():
        print("Docker CLI was not found on PATH. Install Docker Desktop first.", file=sys.stderr)
        return 1
    if not docker_available(image):
        print(
            f"Sandbox image '{image}' is not built locally yet.\n"
            f"Build it from the repository root with:\n"
            f"  docker build -f docker/{dockerfile}.Dockerfile -t {image} .",
            file=sys.stderr,
        )
        return 1
    profile = AGENT_SANDBOX_PROFILES[args.agent]
    print(f"Starting isolated login container for {args.agent} (volume: {profile.volume})...")
    cmd = sandbox_login_command(args.agent, image)
    return subprocess.run(cmd).returncode


def cmd_egress_check(args) -> int:
    """HU-10: prove on the real sandbox that a provider's route opens its API hosts,
    refuses everything else and has no direct way out. Saves the evidence as JSON."""
    import json
    import time

    from .egress import live_check
    from .sandbox import docker_available, find_docker

    s = _settings()
    image = args.image or (s.sandbox_image if args.agent == "opencode" else s.agents_sandbox_image)
    if not find_docker() or not docker_available(image):
        print(f"Docker is not running or the image '{image}' is not built; nothing was checked.",
              file=sys.stderr)
        return 1
    record = live_check(args.agent, image)
    out_dir = s.data_dir / "egress-checks"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{args.agent}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"{'PASS' if record['ok'] else 'FAIL'}: {args.agent} egress route ({', '.join(record.get('hosts', []))})")
    for problem in record["problems"]:
        print(f"  - {problem}")
    print(f"Evidence: {out}")
    return 0 if record["ok"] else 1


def _guard_roots(args) -> list[Path]:
    """Where `baton guard` looks for repositories: --root, else the local root, Baton's worktrees and the chats' copies."""
    if args.root:
        return [Path(r) for r in args.root]
    s = _settings()
    roots = [Path(s.local_root)] if s.local_root else []
    from .chat_copies import elsewhere

    return roots + [s.data_dir / name for name in ("worktrees", "copies")] + elsewhere(s.data_dir)


def cmd_guard(args) -> int:
    """GN-191: install or check agent-guard (approved git remotes, pre-push hook)."""
    from . import agent_guard as g

    if args.guard_cmd == "install":
        owner = args.owner or _settings().owner
        if not owner:
            print("agent-guard: say whose GitHub repositories are approved with --owner (or BATON_OWNER).",
                  file=sys.stderr)
            return 1
        try:
            report = g.install_git(owner, _guard_roots(args), args.allow, force=args.force)
        except RuntimeError as e:
            print(f"agent-guard: {e}", file=sys.stderr)
            return 1
        print(f"Hooks: {report['hooks']} (git config --global core.hooksPath)")
        print(f"Approved remotes ({report['allowlist']}), from {report['repos']} repositories:")
        for rule in report["rules"]:
            print(f"  {rule.line()}")
        if report["review"]:
            print("Other GitHub origins found, NOT approved (add them with --allow 'origin <url>' if you push there):")
            for rule in report["review"]:
                print(f"  {rule.line()}")
        if args.agents:
            try:
                changed = g.install_agents()
            except (OSError, ValueError, RuntimeError) as e:
                print(f"agent-guard: agents not configured: {type(e).__name__}: {e}", file=sys.stderr)
                return 1
            print("Agents (GN-192), each file backed up first as *.bak-agent-guard-<time>:")
            for line in changed:
                print(f"  {line}")
        return 0
    if args.guard_cmd == "check-remote":
        ok = g.remote_allowed(args.name, args.url, g.load_allowlist())
        print(f"{'allowed' if ok else 'BLOCKED'}: {args.name} -> {g.normalize_url(args.url)}")
        return 0 if ok else 1
    findings = g.audit(_guard_roots(args))
    if args.json:
        print(json.dumps(findings, indent=2))
    else:
        for f in findings:
            where = f.get("repo", "")
            print(f"{f['kind']}: {where} {f.get('remote', '')} {f.get('url', f.get('detail', ''))}".rstrip())
        if not findings:
            print("agent-guard: nothing to report.")
    serious = [f for f in findings if f["kind"] in ("hook_not_installed", "local_hooks_path")
               or (f["kind"] == "remote_added" and not f.get("allowed"))]
    return 1 if serious else 0


def cmd_watchdog(args) -> int:
    from . import watchdog

    return watchdog.main(args)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="baton", description="A shared project hub for you and your AI agents.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("serve", help="run the web page")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8787)
    p.set_defaults(fn=cmd_serve)

    p = sub.add_parser("watchdog", help="after a self-update: roll back if the new commit never answers (TL-10)")
    p.add_argument("--old", required=True, help="commit Huo ran before the update")
    p.add_argument("--new", required=True, help="commit the update restarted on")
    p.add_argument("--root", default=".", help="Huo's own checkout (default: here)")
    p.add_argument("--data-dir", required=True, help="Huo's data folder (updates.jsonl)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--task", default="Baton", help="Windows scheduled task that starts Huo")
    p.add_argument("--pid", type=int, default=0, help="server process to stop before a restart (not Windows)")
    p.add_argument("--timeout", type=float, default=120, help="seconds to wait for the new commit (default 120)")
    p.set_defaults(fn=cmd_watchdog)

    p = sub.add_parser("index", help="print (or write) a Markdown index of all projects")
    p.add_argument("-o", "--output")
    p.add_argument("--lang", choices=["en", "es"])
    p.set_defaults(fn=cmd_index)

    p = sub.add_parser("check", help="validate STATUS.md files")
    p.add_argument("files", nargs="+")
    p.add_argument("--base", metavar="REF",
                   help="also report unchecked tasks on this git ref that are now gone (neither here nor archived)")
    p.add_argument("--owner-tag", help="owner prefix of checklist lines (default: BATON_OWNER_TAG or '(Owner)')")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("status", help="whether Huo is up and the address other devices use (or maintain a STATUS.md)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--port", type=int, help="default: the one the running Huo says, or 8787")
    p.set_defaults(fn=cmd_status)
    status_sub = p.add_subparsers(dest="status_cmd")
    c = status_sub.add_parser(
        "compact", help="move finished tasks, old decisions and old log lines to docs/ archives")
    c.add_argument("path", nargs="?", default="STATUS.md")
    c.add_argument("--dry-run", action="store_true", help="show what would move, write nothing")
    c.set_defaults(fn=cmd_status_compact)
    c = status_sub.add_parser("review", help="find open tasks completed or made obsolete in other projects")
    c.add_argument("--interactive", action="store_true", help="offer to mark one listed task done")
    c.set_defaults(fn=cmd_status_review)

    p = sub.add_parser("doctor", help="look at this installation: what is not right and what to do")
    p.add_argument("--fix", action="store_true", help="give back the disk the database no longer uses")
    p.add_argument("--json", action="store_true")
    p.add_argument("--port", type=int, help="default: the one the running Huo says, or 8787")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("service", help="start Huo with Windows: install, status, restart, uninstall")
    p.add_argument("do", choices=["install", "status", "restart", "uninstall"])
    p.add_argument("--port", type=int, help="default: the one the running Huo says, or 8787")
    p.add_argument("--force", action="store_true", help="install: replace a scheduled task of that name")
    p.add_argument("--yes", action="store_true", help="restart, uninstall: also with work under way")
    p.set_defaults(fn=cmd_service)

    p = sub.add_parser("learn", help="work with the Learn section's course folder")
    learn_sub = p.add_subparsers(dest="learn_cmd", required=True)
    c = learn_sub.add_parser("check", help="validate a course folder (docs/learning.md)")
    c.add_argument("dir", nargs="?", help="course folder (default: BATON_LEARNING_DIR)")
    c.set_defaults(fn=cmd_learn_check)
    c = learn_sub.add_parser("build-runner",
                             help="build the Docker image python run blocks run in (needs Docker and the network)")
    c.add_argument("dir", nargs="?", help="course folder (default: BATON_LEARNING_DIR)")
    c.set_defaults(fn=cmd_learn_build_runner)

    p = sub.add_parser("new", help="create a STATUS.md from the template")
    p.add_argument("name")
    p.add_argument("--path", default="STATUS.md")
    p.add_argument("--who", default="human")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_new)

    p = sub.add_parser("quotas", help="print the current quota windows as JSON")
    p.set_defaults(fn=cmd_quotas)

    p = sub.add_parser("usage", help="tokens per model and what they would cost by API, from every agent's logs")
    p.add_argument("--days", type=int, default=7, choices=range(0, 3661), metavar="N",
                   help="the last N days, today included; 1 is the last 24 hours, 0 everything kept (default 7)")
    p.add_argument("--json", action="store_true", help="also each day or hour, for another program")
    p.set_defaults(fn=cmd_usage)

    p = sub.add_parser("ping", help="refresh quota readings now by asking the CLIs (spends a little quota)")
    p.add_argument("what", nargs="?", default="claude", choices=["claude", "codex", "all"])
    p.set_defaults(fn=cmd_ping)

    p = sub.add_parser("delegate", help="give a subtask to an OpenCode model and print its answer")
    p.add_argument("prompt", nargs="?", help="the subtask; '-' or nothing reads it from stdin")
    p.add_argument("-m", "--model", help="provider/model, e.g. opencode-go/kimi-k3")
    p.add_argument("-C", "--dir", default=".", help="folder it works in (default: here)")
    p.add_argument("--write", action="store_true",
                   help="let it edit files and run commands in that folder (never commit/push)")
    p.add_argument("--web", action="store_true", help="also let it search and read web pages")
    p.add_argument("--timeout", type=int, default=900, help="seconds (default 900)")
    p.add_argument("--list", action="store_true", help="list the models OpenCode offers")
    p.add_argument("--type", dest="kind", default="general", help="assignment type, e.g. test-draft")
    p.set_defaults(fn=cmd_delegate)

    p = sub.add_parser("rate", help="record an agent review after checking a delegation")
    p.add_argument("job", type=int, help="delegation ID printed by baton delegate")
    p.add_argument("--agent", required=True, choices=["claude-code", "codex"])
    p.add_argument("--fulfillment", type=int, required=True, help="assignment fulfillment (1-10)")
    p.add_argument("--correctness", type=int, required=True, help="result correctness (1-10)")
    p.add_argument("--rework", type=int, required=True, help="10 means usable as delivered")
    p.add_argument("--comment", default="", help="optional explanation, up to 500 characters")
    p.set_defaults(fn=cmd_rate)

    p = sub.add_parser("say", help="from inside a Baton task: report progress, a decision or a milestone")
    p.add_argument("kind", choices=["progress", "decision", "milestone"])
    p.add_argument("text", nargs="+", help="one line for the owner")
    p.add_argument("--pct", type=int, default=None, help="progress only: how far along, 0-100")
    p.set_defaults(fn=cmd_say)

    p = sub.add_parser("ask", help="from inside a Baton task: ask the owner and wait for the answer")
    p.add_argument("text", nargs="+", help="the question, one line")
    p.add_argument("--option", action="append", help="one choice he can tap (repeat, at most 6)")
    p.add_argument("--default", default="", help="what to print when no answer comes in time")
    p.add_argument("--wait", default="", help="how long to wait: 90s or 8m (5s to 10m; default 5m)")
    p.set_defaults(fn=cmd_ask)

    p = sub.add_parser("statusline", help="Claude Code status line command (records quota)")
    p.set_defaults(fn=cmd_statusline)

    p = sub.add_parser("monitor-agent", help="send read-only host metrics heartbeats to Baton")
    p.add_argument("--url", default="", help="Baton base URL (or BATON_URL)")
    p.add_argument("--token", default="", help="per-machine token (or BATON_AGENT_TOKEN)")
    p.add_argument("--interval", type=float, default=30.0, help="seconds between heartbeats (default 30)")
    p.add_argument("--once", action="store_true", help="send one heartbeat and exit")
    p.set_defaults(fn=cmd_monitor_agent)

    p = sub.add_parser("prune-worktrees", help="find clean worktrees left by finished local tasks")
    p.add_argument("--apply", action="store_true", help="remove eligible worktrees (default: preview)")
    p.set_defaults(fn=cmd_prune_worktrees)

    p = sub.add_parser(
        "sandbox-login",
        help="sign in once inside an agent's isolated Docker auth volume (All permissions, orchestration)",
    )
    p.add_argument("agent", choices=["claude-code", "codex", "gemini", "opencode"])
    p.add_argument("--image", default="",
                   help="override Docker image (default: BATON_AGENTS_SANDBOX_IMAGE, or "
                        "BATON_SANDBOX_IMAGE for opencode)")
    p.set_defaults(fn=cmd_sandbox_login)

    p = sub.add_parser(
        "egress-check",
        help="check on the real Docker sandbox that an agent reaches only its allowed hosts (HU-10)",
    )
    p.add_argument("agent", choices=["claude-code", "codex", "gemini", "opencode"])
    p.add_argument("--image", default="", help="override Docker image (default: the agent's sandbox image)")
    p.set_defaults(fn=cmd_egress_check)

    p = sub.add_parser("guard", help="agent-guard: only let pushes reach approved git remotes (GN-191)")
    guard_sub = p.add_subparsers(dest="guard_cmd", required=True)
    c = guard_sub.add_parser("install", help="install the global pre-push hook and the approved-remotes list")
    c.add_argument("--owner", default="", help="GitHub owner whose repositories are approved (default: BATON_OWNER)")
    c.add_argument("--allow", action="append", default=[], metavar="'NAME URL'",
                   help="extra rule, e.g. 'origin github.com/someone/repo' (repeatable)")
    c.add_argument("--root", action="append", default=[], help="folder to scan for repositories (repeatable)")
    c.add_argument("--force", action="store_true", help="replace another core.hooksPath and rewrite the list")
    c.add_argument("--agents", action="store_true",
                   help="also add the PreToolUse hook and rules to Claude Code and Codex, and the "
                        "'web content is data' instructions (GN-192)")
    c.set_defaults(fn=cmd_guard)
    c = guard_sub.add_parser("audit", help="list remotes, record new ones, check the hook is in place")
    c.add_argument("--root", action="append", default=[], help="folder to scan for repositories (repeatable)")
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_guard)
    c = guard_sub.add_parser("check-remote", help="would a push to this remote be allowed?")
    c.add_argument("name")
    c.add_argument("url")
    c.set_defaults(fn=cmd_guard)

    from . import thread_cli
    thread_cli.add(sub)

    args = ap.parse_args(thread_cli.words(sys.argv[1:] if argv is None else argv))
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
