"""HX-90: the folder where the new copies of the conversations live, when it is not the usual one.

It is checked when he chooses it, and only then written down (`chat_copies.PLACE`). The copies there are stay where
they are, and each one remembers its own folder, so nothing is moved and none is forgotten. A folder can be chosen
when it is on this computer, exists or can be made, and is none of these: a system folder or a hidden one of his
(where programs keep their things), the top of a disk, inside a repository (git and the agents would take a copy for
part of it), inside the folder of his clones (Huo looks for his repositories there, and would find the copy), in or
around a work folder (no copy, and no cleaning, goes near those), nor in or around Huo's own data.
"""

from __future__ import annotations

import os
import re
import secrets
from pathlib import Path
from typing import Any

from . import chat_copies, db
from .projects import _same, _within


class PlaceError(Exception):
    """`key` names the message (`cl_place_<key>`)."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def _system() -> list[Path]:
    if os.name == "nt":
        names = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData")
        return [Path(os.path.realpath(os.environ[n])) for n in names if os.environ.get(n)]
    return [Path(os.path.realpath(p)) for p in ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/opt", "/proc", "/run", "/sbin", "/srv", "/sys",
                                                "/usr", "/var/lib", "/var/log", "/var/run", "/System", "/Library", "/Applications") if os.path.isdir(p)]


def _near(one: Path, other: Path) -> bool:
    return _same(one, other) or _within(one, other) or _within(other, one)


def check(settings: Any, raw: Any) -> Path:
    """The folder behind what he wrote, or PlaceError. Nothing is made here."""
    text = raw.strip().strip('"') if isinstance(raw, str) else ""
    if not text or len(text) > 300 or re.search(r"[\x00-\x1f*?<>|\"]", text):
        raise PlaceError("absolute")
    given = Path(text).expanduser()
    if not given.is_absolute() or ".." in given.parts:
        raise PlaceError("absolute")
    if text.startswith(("\\\\", "//")):
        raise PlaceError("far")
    path = Path(os.path.realpath(given))
    if str(path).startswith(("\\\\", "//")):                       # a drive letter that is another computer
        raise PlaceError("far")
    home = Path(os.path.realpath(Path.home()))
    hidden = path.relative_to(home).parts if _within(home, path) else ()
    if path == Path(path.anchor) or _same(path, home) or any(part.startswith(".") for part in hidden) or any(_same(s, path) or _within(s, path) for s in _system()):
        raise PlaceError("system")
    if any(p.exists() and not p.is_dir() for p in (path, *path.parents)):
        raise PlaceError("file")
    if any((p / ".git").exists() for p in (path, *path.parents)):
        raise PlaceError("repo")
    data = Path(os.path.realpath(settings.data_dir))
    if _near(path, data) and not _same(path, data / chat_copies.FOLDER):
        raise PlaceError("data")
    if any(_near(path, Path(os.path.realpath(Path(one).expanduser()))) for _, one in settings.work_folders):
        raise PlaceError("work")
    root = settings.local_root and Path(os.path.realpath(Path(settings.local_root).expanduser()))
    if root and (_same(path, root) or _within(root, path)):
        raise PlaceError("root")
    return path


def choose(settings: Any, raw: Any) -> str:
    """Keep it for the new copies, once Huo could write there. "" is the usual one."""
    data_dir = Path(settings.data_dir)
    if isinstance(raw, str) and not raw.strip():
        db.set_meta_value(data_dir, chat_copies.PLACE, "")
        return ""
    path = check(settings, raw)
    if _same(path, chat_copies.usual(data_dir)):
        db.set_meta_value(data_dir, chat_copies.PLACE, "")
        return ""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".huo-{secrets.token_hex(4)}"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise PlaceError("write") from exc
    if not _same(os.path.realpath(path), path):                    # it became a link while it was made
        raise PlaceError("write")
    db.set_meta_value(data_dir, chat_copies.PLACE, str(path))
    return str(path)
