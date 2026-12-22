"""HX-38: the commands he runs in a project ("Start", "Tests"), one press away in the chat.

He writes them; Huo keeps them (`project_commands`) and types them in a new terminal of that folder
(`terminals.py`), where they are seen, stopped and answered like anything he typed. They need
what a terminal needs: his session and an access key. A page only ever names a command by its id.

What the project itself offers (the scripts of `package.json`, the targets of a `Makefile`,
Django's server) is only suggested. An agent can change those files, so a suggestion is not run:
he adds it first, and what is saved is the text he saw.
"""

from __future__ import annotations

import json
import re
import secrets
import socket
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import db
from .agents import repo_key
from .keys import _PRESS
from .web_view import WebError, address

MAX_COMMANDS = 20               # in one folder
MAX_NAME, MAX_COMMAND = 40, 500
MAX_SUGGESTED = 12
MAX_READ = 200_000
# HX-90: the agent of a new copy waits for it; it also runs in the worktrees of tasks; it is the button of the bar; its
# drawing, its key, the address that opens when it runs, and what it does when the conversation of a copy is put away.
MORE = ("waits", "on_task", "main", "icon", "key", "url", "on_away")
ICONS = ("play", "globe", "flask", "check", "wrench", "tasks", "console", "download", "rocket", "chart", "book", "eraser")
AWAY = ("run", "stop")
_PLAIN = re.compile(r"[\w.:@/-]{1,80}\Z")
_LOCKS = (("pnpm-lock.yaml", "pnpm run"), ("yarn.lock", "yarn run"), ("bun.lock", "bun run"), ("bun.lockb", "bun run"))
_FIRST = ("dev", "start", "serve", "test", "build", "lint")       # what is asked for most, first


class CommandError(ValueError):
    """`key` names the message (`wb_err_<key>`)."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def _one(row: Any) -> dict[str, Any]:
    try:
        more = json.loads(row["more"] or "{}")
    except ValueError:                          # silent: a command without any of it still runs
        more = {}
    return {"id": row["id"], "name": row["name"], "command": row["command"], "on_copy": bool(row["on_copy"]), **{k: more[k] for k in MORE if more.get(k)}}


def extras(asked: dict[str, Any]) -> dict[str, Any]:
    """HX-90: what else he says of a command, checked. Only what is not as it comes is kept."""
    out: dict[str, Any] = {name: True for name in ("waits", "on_task", "main") if asked.get(name) is True}
    icon, key, url, away = (str(asked.get(name) or "").strip() for name in ("icon", "key", "url", "on_away"))
    if icon and icon not in ICONS or away not in ("", *AWAY) or key and not _PRESS.fullmatch(key):
        raise CommandError("cmd_more")
    if url:
        try:
            url = address(url)
        except WebError as exc:
            raise CommandError("cmd_url") from exc
        if "@" in url.split("://", 1)[1].split("/", 1)[0]:         # a password would be read by whoever sees the menu
            raise CommandError("cmd_url")
    return out | {name: value for name, value in (("icon", icon), ("key", key), ("url", url[:300]), ("on_away", away)) if value}


def answers(url: str) -> bool:
    """Something listens at an address of this computer. Another computer is not asked: it is said to."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not (host in ("localhost", "::1", "0.0.0.0") or host.endswith(".localhost") or re.fullmatch(r"127(?:\.\d{1,3}){3}", host)):
        return True
    for near in ("127.0.0.1", "::1") if not host.startswith("127.") else (host,):
        try:
            with socket.create_connection((near, parts.port or (443 if parts.scheme == "https" else 80)), timeout=.5):
                return True
        except OSError:                         # silent: it is still starting, which is the answer
            continue
    return False


def of(data_dir: Path, folder: str) -> list[dict[str, str]]:
    with db.connect(data_dir) as conn:
        return [_one(r) for r in conn.execute("SELECT * FROM project_commands WHERE folder = ? ORDER BY created_at, id", (repo_key(folder),))]


def get(data_dir: Path, folder: str, id_: str) -> dict[str, str] | None:
    """One of this folder's: an id of another folder is nobody's here."""
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT * FROM project_commands WHERE id = ? AND folder = ?", (id_, repo_key(folder))).fetchone()
    return _one(row) if row else None


def save(data_dir: Path, folder: str, name: Any, command: Any, id_: str = "", *, on_copy: bool = False, more: dict[str, Any] | None = None) -> dict[str, Any]:
    """`on_copy`: it also runs by itself in each new copy of the repository (HX-44). `more`: see `extras`; None leaves it as it was."""
    name, command = str(name or "").strip(), str(command or "").strip()
    # One line: what he reads in the button is all that is typed.
    if not name or len(name) > MAX_NAME or not command or len(command) > MAX_COMMAND or any(ord(c) < 32 or ord(c) == 127 for c in name + command):
        raise CommandError("cmd_text")
    folder = repo_key(folder)                    # a chat's copy (HX-39) runs its repository's
    with db.connect(data_dir) as conn:
        if id_:
            if not conn.execute("UPDATE project_commands SET name = ?, command = ?, on_copy = ? WHERE id = ? AND folder = ?", (name, command, on_copy, id_, folder)).rowcount:
                raise CommandError("cmd_gone")
        else:
            if conn.execute("SELECT COUNT(*) FROM project_commands WHERE folder = ?", (folder,)).fetchone()[0] >= MAX_COMMANDS:
                raise CommandError("cmd_many")
            id_ = secrets.token_urlsafe(9)
            conn.execute("INSERT INTO project_commands (id, folder, name, command, on_copy, created_at) VALUES (?, ?, ?, ?, ?, ?)", (id_, folder, name, command, on_copy, time.time()))
        if more is not None:
            for other in conn.execute("SELECT * FROM project_commands WHERE folder = ? AND id != ?", (folder, id_)).fetchall():
                has = {k: v for k, v in _one(other).items() if k in MORE}
                if more.get("key") and has.get("key") == more["key"]:
                    raise CommandError("cmd_key")
                if more.get("main") and has.pop("main", None):          # one main button
                    conn.execute("UPDATE project_commands SET more = ? WHERE id = ?", (json.dumps(has), other["id"]))
            conn.execute("UPDATE project_commands SET more = ? WHERE id = ?", (json.dumps(more), id_))
        return _one(conn.execute("SELECT * FROM project_commands WHERE id = ?", (id_,)).fetchone())


def remove(data_dir: Path, folder: str, id_: str) -> None:
    with db.connect(data_dir) as conn:
        conn.execute("DELETE FROM project_commands WHERE id = ? AND folder = ?", (id_, repo_key(folder)))


def _read(path: Path) -> str:
    """A small file that is really in the folder; "" otherwise (a link out of it included)."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_READ:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def suggested(folder: Path, have: list[dict[str, str]]) -> list[dict[str, str]]:
    """[{name, command, source}] from the project's own files, without those he has."""
    out: list[dict[str, str]] = []
    try:
        package = json.loads(_read(folder / "package.json") or "{}")
        scripts = package.get("scripts") if isinstance(package, dict) else None
    except (ValueError, RecursionError):
        scripts = None
    if isinstance(scripts, dict):
        runner = next((run for lock, run in _LOCKS if (folder / lock).is_file()), "npm run")
        names = [n for n in scripts if isinstance(n, str) and _PLAIN.match(n) and not n.startswith("-")]
        names.sort(key=lambda n: _FIRST.index(n) if n in _FIRST else len(_FIRST))
        out += [{"name": n[:MAX_NAME], "command": f"{runner} {n}", "source": "package.json"} for n in names]
    targets = re.findall(r"^([A-Za-z0-9][\w.-]{0,60})\s*:(?!=)", _read(folder / "Makefile"), re.M)
    out += [{"name": n[:MAX_NAME], "command": f"make {n}", "source": "Makefile"} for n in dict.fromkeys(targets)]
    if "django" in _read(folder / "manage.py"):
        out.append({"name": "Django", "command": "python manage.py runserver", "source": "manage.py"})
    mine = {c["command"] for c in have}
    return [c for c in out if c["command"] not in mine][:MAX_SUGGESTED]
