"""HX-92: one file outside the conversation's folder, opened to read in the side panel.

It is his own press, never something a text can do by itself: an answer may name the file, but what
opens is a question with the whole path as this computer resolves it, and only his "Open" there
gives the page a ticket for that one file. The routes take both steps only with the page's token
and from a browser on this computer. The ticket reads that file and no other, nothing is written
through it, and it is gone when Huo restarts.

Files that hold keys stay closed (`workbench.secret`), and so do the folders where programs keep
theirs, Huo's own data and what is not on a disk of this computer: asking Windows for a network
path already sends his name there.
"""

from __future__ import annotations

import os
import re
import secrets
import stat
import threading
import time
from pathlib import Path

from .workbench import WorkbenchError, secret

PREFIX = "outside:"
ASKED_SECONDS = 180                 # he reads the path and decides
MAX_TICKETS = 50
MAX_PATH = 1000
# Where programs keep keys, whatever the name of the file is. By any part of its path.
CLOSED_DIRS = frozenset({".git", ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".oci", ".gcloud", "gcloud",
                         "keychains", "keyrings", "credentials", "user data"})
CLOSED_PLACES = re.compile(r"/(microsoft/(protect|crypto|vault|systemcertificates)|\.config/gh|github cli|windows/system32/config)/", re.IGNORECASE)
CLOSED_NAMES = re.compile(r"^(\.claude\.json|oauth_creds\.json|google_accounts\.json|login data.*|cookies.*|key[34]\.db|logins\.json|local state"
                          r"|\.(bash|zsh|python|node_repl|psql|mysql)_history|consolehost_history\.txt|\.pgpass|\.my\.cnf|\.htpasswd|shadow|gshadow|sam|security"
                          r"|authorized_keys|known_hosts|wallet\.dat|.*\.(jks|keystore|ovpn|rdp|kdb|asc|gpg))$", re.IGNORECASE)
CLOSED_ROOTS = ("/proc", "/sys", "/dev", "/run")


def _resolved(said: str) -> str:
    """The real path behind what he wrote, or WorkbenchError. Nothing of a network address is asked for."""
    path = str(said or "").strip().strip('"').strip()
    if path.startswith("~"):
        path = os.path.expanduser(path)
    slashed = path.replace("\\", "/")
    drive, rest = os.path.splitdrive(path)
    if not path or len(path) > MAX_PATH or "\0" in path or slashed.startswith("//") or not os.path.isabs(path) or ":" in (rest if os.name == "nt" else ""):
        raise WorkbenchError("full_path", 400)
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError) as exc:
        raise WorkbenchError("gone", 404) from exc
    if real.replace("\\", "/").startswith("//"):          # a link, or a letter, that leads to another computer
        raise WorkbenchError("full_path", 400)
    return real


def _closed(real: str, data_dir: Path) -> bool:
    parts = [p.lower() for p in Path(real).parts]
    own = os.path.normcase(os.path.realpath(data_dir))
    return (secret(parts[-1]) or bool(CLOSED_NAMES.match(parts[-1])) or any(p in CLOSED_DIRS for p in parts[:-1]) or bool(CLOSED_PLACES.search(real.replace("\\", "/")))
            or os.path.normcase(real).startswith(own + os.sep) or real.startswith(tuple(root + "/" for root in CLOSED_ROOTS)))


class Elsewhere:
    """What he was asked about and what he opened. In memory only."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self._asked: dict[str, tuple[str, float]] = {}
        self._open: dict[str, str] = {}
        self._lock = threading.Lock()

    def _look(self, said: str) -> tuple[str, int]:
        real = _resolved(said)
        if _closed(real, self.data_dir):              # before saying whether it is there
            raise WorkbenchError("secret", 403)
        try:
            about = os.stat(real)
        except (OSError, ValueError) as exc:
            raise WorkbenchError("gone", 404) from exc
        if not stat.S_ISREG(about.st_mode):
            raise WorkbenchError("not_file", 400)
        return real, about.st_size

    def ask(self, said: str) -> dict[str, str | int]:
        """What his "Open" would open: the whole path, to show it to him. Nothing of the file is read."""
        real, size = self._look(said)
        ident, now = secrets.token_hex(12), time.monotonic()
        with self._lock:
            self._asked = {k: v for k, v in list(self._asked.items())[-MAX_TICKETS:] if v[1] > now}
            self._asked[ident] = (real, now + ASKED_SECONDS)
        return {"ask": ident, "path": real, "size": size}

    def open(self, ident: str) -> dict[str, str]:
        """He said yes to that path: the ticket to read it."""
        with self._lock:
            real, until = self._asked.pop(ident, ("", 0.0))
        if not real or time.monotonic() > until:
            raise WorkbenchError("asked_late", 410)
        if self._look(real)[0] != real:               # it became a link to another file meanwhile
            raise WorkbenchError("moved", 409)
        ticket = secrets.token_hex(16)
        with self._lock:
            self._open[ticket] = real
            for old in list(self._open)[:-MAX_TICKETS]:
                del self._open[old]
        return {"folder": PREFIX + ticket, "name": os.path.basename(real), "path": real}

    def file(self, key: str, name: str) -> Path:
        """The file behind a ticket, looked at again each time it is read."""
        with self._lock:
            real = self._open.get(key.removeprefix(PREFIX), "")
        if not real or name != os.path.basename(real):
            raise WorkbenchError("asked_late", 404)
        if self._look(real)[0] != real:
            raise WorkbenchError("moved", 409)
        return Path(real)
