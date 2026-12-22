"""HX-93: `baton doctor`: what of this installation is right, what is not, and what to do about it.

It only looks, at this computer: no page on the internet is asked, nothing that was not open is left open (an agent's
program only says its version and whether somebody is signed in), and no value of `.env` is ever printed. `--fix` does the one thing that is safe to do by itself: give back the room the database
no longer uses. Everything else is told with the order to run.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tomllib
from collections.abc import Callable
from contextlib import closing
from importlib import metadata
from pathlib import Path
from typing import Any

from .config import Settings, read_dotenv
from .service import ROOT, Service, ServiceError
from .watchdog import _NO_WINDOW, answering_build, health_url

_log = logging.getLogger(__name__)
LITTLE = 2 * 1024 ** 3              # bytes free on the disk below which it is told
WORTH = 200 * 1024 ** 2             # and that the database can give back
OK, NOTE, BAD = "ok", "note", "bad"
_PIN = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s;]+)\s*(?:;\s*(.+))?$")


def _size(count: float) -> str:
    return f"{count / 1024 ** 3:.1f} GB" if count >= 1024 ** 3 else f"{count / 1024 ** 2:.0f} MB"


def line(name: str, state: str, said: str, do: str = "") -> dict[str, str]:
    return {"name": name, "state": state, "said": said, "do": do}


def _run(*argv: str, cwd: Path | None = None, timeout: float = 15) -> tuple[int, str]:
    """(exit code, what it printed); 127 when it is not there or it did not answer."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              cwd=cwd, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):       # silent: the code says it
        return 127, ""
    return done.returncode, done.stdout.strip()


# -------------------------------------------------------------------- each look

def python(settings: Settings, root: Path) -> dict[str, str]:
    version, own = sys.version.split()[0], sys.prefix != sys.base_prefix
    if sys.version_info < (3, 11):
        return line("Python", BAD, f"{version}, and Huo needs 3.11 or later", "Make the .venv again with a newer Python (README, Quick start)")
    return line("Python", OK if own else NOTE, version + ("" if own else ", outside a .venv: other programs can change what Huo uses"))


def packages(settings: Settings, root: Path) -> dict[str, str]:
    try:
        wanted = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    except (OSError, ValueError, KeyError):             # silent: an installation without its repository has none to compare
        return line("Packages", NOTE, "there is no pyproject.toml here to compare them with")
    wrong = []
    for one in wanted:
        pin = _PIN.match(one)
        if not pin or (pin[3] and "win32" in pin[3] and sys.platform != "win32"):
            continue
        try:
            have = metadata.version(pin[1])
        except metadata.PackageNotFoundError:
            have = "missing"
        if have != pin[2]:
            wrong.append(f"{pin[1]} {have} (wants {pin[2]})")
    if wrong:
        return line("Packages", BAD, ", ".join(wrong[:4]) + (f" and {len(wrong) - 4} more" if len(wrong) > 4 else ""), 'pip install -e ".[dev]"')
    return line("Packages", OK, "the ones this version asks for")


def env(settings: Settings, root: Path) -> dict[str, str]:
    """That it can be read, and whether what matters is set. Never a value."""
    path = Path(settings.env_file) if settings.env_file else Path(os.environ.get("BATON_ENV_FILE", ".env"))
    if not path.is_file():
        return line("Settings file", NOTE, f"there is no {path.name} here: Huo works with what it has by default")
    try:
        names = read_dotenv(path)
    except (OSError, UnicodeDecodeError) as exc:
        return line("Settings file", BAD, f"{path} cannot be read ({type(exc).__name__})", "Save it again as UTF-8 text")
    return line("Settings file", OK, f"{path}, {len(names)} settings; GitHub: {'a token of ' + settings.token_source if settings.github_token else 'no token'}; "
                f"key to come in: {'yes' if settings.access_key else 'no'}")


def data(settings: Settings, root: Path) -> dict[str, str]:
    folder = settings.data_dir
    if not folder.is_dir():
        return line("Data", NOTE, f"{folder} is not there yet: it is made the first time Huo starts")
    if not os.access(folder, os.W_OK):
        return line("Data", BAD, f"Huo cannot write in {folder}", "Look at the permissions of that folder")
    free = shutil.disk_usage(folder).free
    if free < LITTLE:
        return line("Data", BAD, f"{folder}, on a disk with only {_size(free)} free", "Settings > Storage says what can go")
    return line("Data", OK, f"{folder}, {_size(free)} free on its disk")


def database(settings: Settings, root: Path) -> dict[str, Any]:
    path = settings.data_dir / "baton.sqlite3"
    if not path.is_file():
        return line("Database", NOTE, "it is not there yet")
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)) as conn:
            said = conn.execute("PRAGMA quick_check(1)").fetchone()[0]
            page, pages, spare = (conn.execute(f"PRAGMA {what}").fetchone()[0] for what in ("page_size", "page_count", "freelist_count"))
    except sqlite3.Error as exc:
        return line("Database", BAD, f"it does not open ({type(exc).__name__})", "Close Huo and put back a copy of baton.sqlite3")
    if said != "ok":
        return line("Database", BAD, "it is damaged", "Close Huo and put back a copy of baton.sqlite3")
    about = f"{_size(page * pages)}, right"
    if page * spare >= WORTH:
        return {**line("Database", NOTE, f"{about}; {_size(page * spare)} of it are not used any more", "baton doctor --fix"), "fix": "compact"}
    return line("Database", OK, about)


def git(settings: Settings, root: Path) -> dict[str, str]:
    code, said = _run("git", "--version")
    if code:
        return line("Git", BAD, "it was not found, and no task can start without it", "winget install --id Git.Git --exact" if os.name == "nt" else "Install git")
    from . import agent_guard
    hook = any(one["kind"] == "hook_not_installed" for one in agent_guard.audit([]))
    if hook:
        return line("Git", NOTE, f"{said}; the guard of the pushes is not in place", "baton guard install")
    return line("Git", OK, f"{said}, with the guard of the pushes")


def _agents(settings: Settings, root: Path) -> list[dict[str, str]]:
    from . import agent_health, agent_prefs, agents, ping
    find = {"claude-code": ping.find_claude, "codex": ping.find_codex, "gemini": ping.find_agy, "opencode": agents.find_opencode}
    off, out = agent_prefs.load(settings.data_dir)["off"] if settings.data_dir.is_dir() else (), []
    says = {"missing": "it is not installed", "broken": "it does not start", "signed-out": "nobody is signed in"}
    for agent, where in find.items():
        name = agents.AGENTS[agent]
        if agent in off:
            out.append(line(name, OK, "off in Settings > Agents"))
            continue
        exe = where() or ""
        version = agent_health.agent_updates.read_version(exe) if exe else ""
        state = agent_health.state_of(agent, exe, version)
        if state:
            out.append(line(name, NOTE if state == "missing" else BAD, says[state], agent_health.order(agent, state) or agent_health.PAGES[agent]))
        else:
            out.append(line(name, OK, version or "it starts"))
    return out


def docker(settings: Settings, root: Path) -> dict[str, str]:
    """Asked, never started: a Docker opened from here would die with this window (docs/docker-start.md)."""
    if not shutil.which("docker"):
        return line("Docker", NOTE, "it is not installed: chats and checks that run apart from this computer are off")
    code, said = _run("docker", "version", "--format", "{{.Server.Version}}", timeout=10)
    return line("Docker", OK, said) if code == 0 and said else line("Docker", NOTE, "it does not answer: what runs inside it waits until it is open")


def running(settings: Settings, root: Path, port: int) -> dict[str, str]:
    build = answering_build(health_url("127.0.0.1", port))
    if not build:
        with closing(socket.socket()) as knock:
            knock.settimeout(1)
            taken = knock.connect_ex(("127.0.0.1", port)) == 0
        if taken:
            return line("Huo", BAD, f"another program is at port {port}", "Close it, or start Huo with --port")
        return line("Huo", BAD, f"nobody answers at http://127.0.0.1:{port}", "baton service restart" if os.name == "nt" else "baton serve")
    code, head = _run("git", "rev-parse", "HEAD", cwd=root)
    mine = build.partition("-")[0]
    if code == 0 and len(mine) == 7 and not head.startswith(mine):
        return line("Huo", NOTE, f"it answers, but it is {mine} and these files are {head[:7]}", "It changes by itself once its tests pass; Settings > Updates says how it goes")
    return line("Huo", OK, f"it answers at http://127.0.0.1:{port} ({mine})")


def updates(settings: Settings, root: Path) -> dict[str, str]:
    try:
        rows = (settings.data_dir / "updates.jsonl").read_text(encoding="utf-8").strip().splitlines()
        last = json.loads(rows[-1])
        result, new = str(last["result"]), str(last["new"])[:7]
    except (OSError, ValueError, KeyError, IndexError, TypeError):       # silent: it has never updated itself
        return line("Updates", OK, "none yet")
    if result in ("running", "validated"):
        return line("Updates", OK, f"{new}, on {str(last.get('date', ''))[:10]}")
    return line("Updates", BAD, f"{new} was not taken: {' '.join(result.split())[:160]}", "Settings > Updates has the whole of it")


def startup(settings: Settings, root: Path, port: int) -> dict[str, str] | None:
    if os.name != "nt":
        return None
    try:
        service = Service(settings.scheduled_task, port=port, root=root)
        task = service.installed()
    except ServiceError as exc:
        return line("Start with Windows", NOTE, str(exc))
    if not task:
        return line("Start with Windows", NOTE, "no: Huo has to be opened by hand", "baton service install")
    if not service.is_ours(task):
        return line("Start with Windows", NOTE, f"the scheduled task {service.name} starts another program or the Huo of another folder: {task['folder'] or task['command']}")
    return line("Start with Windows", OK, f"yes, the scheduled task {service.name}")


def look(settings: Settings, *, port: int = 8787, root: Path = ROOT) -> list[dict[str, Any]]:
    """Every line, in order. One that fails is a line that says so: the others go on."""
    looks: list[tuple[str, Callable[[], Any]]] = [
        ("Huo", lambda: running(settings, root, port)), ("Start with Windows", lambda: startup(settings, root, port)), ("Updates", lambda: updates(settings, root)),
        ("Python", lambda: python(settings, root)), ("Packages", lambda: packages(settings, root)), ("Settings file", lambda: env(settings, root)),
        ("Data", lambda: data(settings, root)), ("Database", lambda: database(settings, root)), ("Git", lambda: git(settings, root)),
        ("Agents", lambda: _agents(settings, root)), ("Docker", lambda: docker(settings, root))]
    out: list[dict[str, Any]] = []
    for name, one in looks:
        try:
            said = one()
        except Exception as exc:
            _log.warning("The doctor could not look at %s (%s)", name, type(exc).__name__)
            said = line(name, BAD, f"it could not be looked at ({type(exc).__name__})")
        out += said if isinstance(said, list) else [said] if said else []
    return out


def fix(settings: Settings, found: list[dict[str, Any]]) -> list[str]:
    """What it did about them, in words."""
    if not any(one.get("fix") == "compact" for one in found):
        return []
    from . import diagnostics
    try:
        return [f"Database: {_size(diagnostics.compact(settings.data_dir))} given back to the disk."]
    except diagnostics.COMPACT_ERRORS as exc:
        return [f"Database: it is in use now ({type(exc).__name__}). Try again in a moment, or from Settings > Storage."]
