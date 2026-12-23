"""Boot check after a self-update (TL-10): roll back a commit that never starts.

`python -m baton watchdog --old SHA --new SHA` is started by the restart helper
just before Huo stops for an update. It polls `/healthz` until an answer carries
the new commit in `X-Huo-Build` (the old server answers too while it shuts down,
so any answer is not enough). If none comes within the time limit it puts the
checkout back on the old commit with `git reset --keep`, only on a clean `main`
whose HEAD is still the new commit, reinstalls when `pyproject.toml` changed,
writes the result to `updates.jsonl` (so the next check skips that commit),
restarts Huo and sends one Telegram line.

Standard library only, and no other Baton module: it must work when the new
commit's dependencies or code are broken. See docs/self-update.md.
"""

from __future__ import annotations

from contextlib import closing
from importlib import metadata
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
import time
import tomllib
import urllib.parse
import urllib.request

# The old server's shutdown (up to 5 s of grace), Task Scheduler's hand-off and
# the new server's start-up (task recovery, first reads) all have to fit in this.
BOOT_TIMEOUT = 120
POLL_SECONDS = 2
SECOND_START = 45      # seconds with nobody there before it is started once more; a start takes 5 to 15
_PYTHON = ("python.exe", "pythonw.exe")
FAILED = "failed to start"
_SHA = re.compile(r"[0-9a-f]{40}")
_SAFE_TASK_NAME = re.compile(r"^[A-Za-z0-9 _.-]{1,128}$")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_GIT_PIN = re.compile(r"\s*([A-Za-z0-9_.-]+)\s*@\s*git\+\S+@([0-9a-f]{40})\s*")
MESSAGES = {
    "en": "Huo: update {new} failed to start{how}.",
    "es": "Huo: la actualización {new} no arrancó{how}.",
}
HOW = {
    "en": {"rolled": "; back on {old}", "left": "; checkout changed, not rolled back",
           "error": "; rollback failed"},
    "es": {"rolled": "; vuelve a {old}", "left": "; la copia cambió, no se deshizo",
           "error": "; no se pudo deshacer"},
}


def log(text: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "watchdog:", text, flush=True)


def stale_git_pins(root) -> list[str]:
    """Dependencies pinned to a git commit whose installed copy is another commit.

    pip keeps the installed copy when the pin moves to a new commit and the
    package version stays the same, even with --upgrade, so these need a forced
    reinstall. A package that is not installed is left to the normal install.
    """
    try:
        deps = tomllib.loads((Path(root) / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    except (OSError, ValueError, KeyError):
        return []
    stale = []
    for dep in deps:
        pin = _GIT_PIN.fullmatch(dep)
        if not pin:
            continue
        try:
            info = json.loads(metadata.distribution(pin.group(1)).read_text("direct_url.json") or "{}")
        except (metadata.PackageNotFoundError, ValueError):
            continue
        if (info.get("vcs_info") or {}).get("commit_id") != pin.group(2):
            stale.append(dep.strip())
    return stale


def health_url(host: str, port: int) -> str:
    """Where this computer reaches Huo: a server on every address answers on 127.0.0.1."""
    host = (host or "").strip()
    if host in ("", "0.0.0.0", "::"):
        host = "127.0.0.1"
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{int(port)}/healthz"


def answering_build(url: str, timeout: float = 3) -> str:
    """The X-Huo-Build of the server answering /healthz, or "" when none answers."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            if response.status != 200:
                return ""
            return response.headers.get("X-Huo-Build", "") or "?"
    except (OSError, ValueError):   # silent: not answering yet is what is being measured
        return ""


def started(build: str, new: str) -> bool:
    return build.partition("-")[0] == new[:7]


def wait_for(url: str, new: str, timeout: float = BOOT_TIMEOUT, poll: float = POLL_SECONDS,
             probe=answering_build, clock=time.monotonic, sleep=time.sleep, again=None) -> bool:
    """True once a server built from `new` answers; False after `timeout` seconds. `again` is called once, when
    nobody at all has answered for `SECOND_START` seconds: a start that Windows took and never made."""
    deadline, answered = clock() + timeout, clock()
    while True:
        build = probe(url)
        if started(build, new):
            return True
        now = clock()
        if now >= deadline:
            return False
        if build:
            answered = now
        elif again is not None and now - answered >= SECOND_START:
            again()
            again = None
        sleep(poll)


def end_old(pid: int) -> bool:
    """HX-117: the old server said goodbye long ago; while its process lives, its task counts as running and Windows starts
    no other. Only that number, and only while it is a Python: the number of one that ended may be another program's."""
    if pid <= 0:
        return False
    try:
        found = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, timeout=30,
                               creationflags=_NO_WINDOW, encoding="utf-8", errors="replace").stdout or ""
        if not found.strip().lower().startswith(tuple(f'"{name}","{pid}"' for name in _PYTHON)):
            return False
        code = subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, timeout=30, creationflags=_NO_WINDOW).returncode
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"the old server could not be ended ({type(exc).__name__})")
        return False
    log(f"the old server was still there after {SECOND_START} s: ended it (exit {code})")
    return code == 0


def start_again(task: str, pid: int = 0, sleep=time.sleep) -> None:
    """Ask Task Scheduler once more, without the old server if that is what holds the task. While an instance runs it
    changes nothing (`MultipleInstances IgnoreNew`), so a server that is only slow stays the only one."""
    if not _SAFE_TASK_NAME.fullmatch(task or ""):
        return
    if end_old(pid):
        sleep(3)            # Task Scheduler takes a moment to see it
    try:
        code = subprocess.run(["schtasks", "/Run", "/TN", task], capture_output=True, timeout=30, creationflags=_NO_WINDOW).returncode
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"could not start the task again ({type(exc).__name__})")
        return
    log(f"nobody has answered for {SECOND_START} s: started the task again (exit {code})")


def run(root: Path, argv: list, timeout: float = 120) -> str:
    """Run a command quietly; raise RuntimeError naming only the command and its exit status."""
    try:
        result = subprocess.run(argv, cwd=root, capture_output=True, timeout=timeout, encoding="utf-8",
                                errors="replace", creationflags=_NO_WINDOW,
                                env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "BATON_SELF_UPDATE": "0"})
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{Path(str(argv[0])).name} {argv[1]} timed out") from None
    if result.returncode:
        raise RuntimeError(f"{Path(str(argv[0])).name} {argv[1]} (exit {result.returncode})")
    return result.stdout.strip()


def rollback(root: Path, old: str, new: str, python: str, cmd=run) -> str:
    """Put a clean `main` on `new` back on `old`. Returns "rolled", "left" or "error: ..."."""
    git = lambda *args: cmd(root, ["git", *args])   # noqa: E731
    try:
        if (git("branch", "--show-current") != "main" or git("rev-parse", "HEAD") != new
                or git("status", "--porcelain")):
            return "left"
        dependencies = bool(git("diff", "--name-only", old, new, "--", "pyproject.toml"))
        git("reset", "--keep", old)
    except (OSError, RuntimeError) as exc:
        return f"error: {exc}"
    if dependencies:
        try:
            cmd(root, [python, "-m", "pip", "install", "-e", ".[dev]"], 600)
            for requirement in stale_git_pins(root):
                cmd(root, [python, "-m", "pip", "install", "--force-reinstall", "--no-deps", requirement], 600)
        except (OSError, RuntimeError) as exc:
            log(f"reinstall after rollback failed: {exc}")
            return f"rolled; reinstall failed: {exc}"
    return "rolled"


def record(data_dir: Path, old: str, new: str, result: str) -> None:
    """Same line shape as SelfUpdate.record: the next check skips `new`."""
    data_dir.mkdir(parents=True, exist_ok=True)
    entry = dict(date=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), old=old, new=new, result=result)
    with (data_dir / "updates.jsonl").open("a", encoding="utf-8") as history:
        history.write(json.dumps(entry) + "\n")


def restart(root: Path, python: str, *, task: str = "", pid: int = 0, host: str = "127.0.0.1",
            port: int = 8787, log_file: Path | None = None) -> None:
    """Start Huo again: through its scheduled task on Windows, by hand elsewhere."""
    if os.name == "nt":
        if not _SAFE_TASK_NAME.fullmatch(task or ""):
            raise RuntimeError("unsafe or missing scheduled task name")
        # A new server that hangs still holds the task instance: end it first.
        subprocess.run(["schtasks", "/End", "/TN", task], capture_output=True, timeout=30,
                       creationflags=_NO_WINDOW)
        time.sleep(2)
        subprocess.run(["schtasks", "/Run", "/TN", task], check=True, capture_output=True, timeout=30,
                       creationflags=_NO_WINDOW)
        return
    # Elsewhere the server re-executes itself in the same process (os.execv).
    if pid > 0:
        try:
            os.kill(pid, signal.SIGTERM)
            for _ in range(20):
                time.sleep(0.5)
                os.kill(pid, 0)
        except OSError:   # silent: the process is gone, which is what is wanted
            pass
    with open(log_file or os.devnull, "ab") as out:
        subprocess.Popen([python, "-m", "baton", "serve", "--host", host, "--port", str(port)], cwd=root,
                         stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)


def telegram(text: str, env=os.environ, opener=urllib.request.urlopen) -> bool:
    """One line to Telegram when it is set up. Never logs the token."""
    token = env.get("BATON_TELEGRAM_BOT_TOKEN", "").strip()
    chat = env.get("BATON_TELEGRAM_CHAT_ID", "").strip()
    if not (token and chat):
        return False
    body = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
    try:
        with opener(urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body),
                    timeout=15) as response:
            return response.status == 200
    except (OSError, ValueError) as exc:
        log(f"Telegram notice failed: {type(exc).__name__}")
        return False


def message(outcome: str, old: str, new: str, lang: str = "en") -> str:
    lang = lang if lang in MESSAGES else "en"
    kind = outcome if outcome in ("rolled", "left") else ("rolled" if outcome.startswith("rolled") else "error")
    return MESSAGES[lang].format(new=new[:7], how=HOW[lang][kind].format(old=old[:7]))


def result_text(outcome: str) -> str:
    """The updates.jsonl / Machines wording for each outcome."""
    if outcome == "rolled":
        return f"{FAILED} (rolled back)"
    if outcome.startswith("rolled; "):
        return f"{FAILED} (rolled back); {outcome[len('rolled; '):]}"
    if outcome == "left":
        return f"{FAILED}; not rolled back: the checkout changed"
    return f"{FAILED}; rollback failed: {outcome.removeprefix('error: ')}"


def watch(*, old: str, new: str, root: Path, data_dir: Path, url: str, python: str = sys.executable,
          timeout: float = BOOT_TIMEOUT, wait=wait_for, roll=rollback, start=restart, notify=telegram,
          lang: str = "en", restart_args: dict | None = None) -> str:
    """The whole boot check. Returns "started" or the outcome of the rollback."""
    if not (_SHA.fullmatch(old or "") and _SHA.fullmatch(new or "")) or old == new:
        raise ValueError("--old and --new must be two different full commit SHAs")
    log(f"waiting for {new[:7]} on {url}")
    task, pid = (restart_args or {}).get("task", ""), (restart_args or {}).get("pid", 0)
    if wait(url, new, timeout, **({"again": lambda: start_again(task, pid)} if os.name == "nt" and task else {})):
        log(f"{new[:7]} started")
        return "started"
    log(f"{new[:7]} did not answer in {timeout:.0f} s")
    outcome = roll(root, old, new, python)
    record(data_dir, old, new, result_text(outcome))
    if outcome.startswith("rolled"):
        try:
            start(root, python, **(restart_args or {}))
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            log(f"restart after rollback failed: {type(exc).__name__}: {exc}")
    log(result_text(outcome))
    notify(message(outcome, old, new, lang))
    return outcome


def _language(data_dir: Path) -> str:
    """The one he chose on /settings (HX-75, `own_settings`), or that of .env. Only the standard library here."""
    chosen = ""
    try:
        with closing(sqlite3.connect(f"file:{(data_dir / 'baton.sqlite3').as_posix()}?mode=ro", uri=True, timeout=5)) as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'own_language'").fetchone()
            chosen = row[0] if row and row[0] in ("en", "es") else ""
    except sqlite3.Error as exc:
        log(f"the chosen language could not be read ({type(exc).__name__})")
    return chosen or os.environ.get("BATON_LANG", "en").strip().lower()[:2]


def main(args) -> int:
    root = Path(args.root).resolve()
    data_dir = Path(args.data_dir)
    outcome = watch(old=args.old, new=args.new, root=root, data_dir=data_dir,
                    url=health_url(args.host, args.port), timeout=args.timeout,
                    lang=_language(data_dir),
                    restart_args=dict(task=args.task, pid=args.pid, host=args.host, port=args.port,
                                      log_file=data_dir / "update-restart.log"))
    return 0 if outcome == "started" else 1
