"""HX-140: the keys of a project (a payment service, a database), kept encrypted by Windows and given to its tasks.

He writes one once, in the settings of the project. A task of that repository gets it as an environment variable, which
is where programs look for one, and so do Huo's quick checks and the commands that prepare its worktree.

- What is on the disk is sealed with Windows' own encryption for his user (DPAPI), tied to its repository and its name:
  a copy of the database opens in no other account or computer. It does not stop a program that runs as him, and an
  agent with full permissions is one. Where there is no such encryption nothing is kept: never in plain text.
- No page, log or notice gets a value back. The page has the names and whether each one still opens.
- Only a task he can trust with it: Claude Code, Codex or Gemini on this computer. Not one that came from outside (the
  inbox, a webhook), nor a work folder, nor a managed task, nor OpenCode, whose models are whoever's, nor what an agent
  gives another one with `baton delegate`.
- What the agent prints goes through `Hider` before it reaches the log, so everything made from the log (the summary, the
  pull request, a notice) is clean too. Before each push `in_push` looks in the commits that would go: with a value in
  one of them nothing is pushed.
- The keys of the AI providers are never kept, here or anywhere in Huo.

What this cannot do: an agent that has a key can use it, and can send it to its own provider when it prints it.
"""

from __future__ import annotations

import base64
import contextlib
import ctypes
import json
import logging
import os
import re
import subprocess
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Protocol
from urllib.parse import quote

from . import db, mcp_servers, secret_scrub, workbench
from .ping import AGENT_STRIPPED_VARS, SECRET_NAMES
from .projects import ProjectError

log = logging.getLogger(__name__)

AGENTS = ("claude-code", "codex", "gemini")
MAX_SECRETS = 30                    # in one project
MIN_VALUE, MAX_VALUE = 8, 4000      # a shorter one could not be told apart from the rest of a log
NAME = re.compile(r"[A-Z_][A-Z0-9_]{0,63}\Z")
# They already mean something: to Windows, to git, to Python, Node and the shells. One of them would change what runs.
TAKEN = re.compile(r"(?:BATON|GIT|LD|DYLD|NPM_CONFIG|BASH|XDG|LC)_\w*\Z|PYTHON\w*\Z|MSYS\w*\Z"
                   r"|(?:PATH|PATHEXT|HOME|HOMEDRIVE|HOMEPATH|USER|USERNAME|USERPROFILE|APPDATA|LOCALAPPDATA|PROGRAMDATA|TEMP|TMP|TMPDIR|SHELL|COMSPEC"
                   r"|SYSTEMROOT|WINDIR|LANG|TERM|EDITOR|VISUAL|PAGER|BROWSER|ENV|CDPATH|IFS|CLASSPATH|PSMODULEPATH|SSH_ASKPASS|SSH_AUTH_SOCK"
                   r"|NODE_OPTIONS|NODE_PATH|NODE_EXTRA_CA_CERTS|NODE_TLS_REJECT_UNAUTHORIZED"
                   r"|HTTP_PROXY|HTTPS_PROXY|ALL_PROXY|NO_PROXY|SSL_CERT_FILE|SSL_CERT_DIR|REQUESTS_CA_BUNDLE|CURL_CA_BUNDLE)\Z")
AI = re.compile(r"(?:ANTHROPIC|CLAUDE|OPENAI|CODEX|CHATGPT|GEMINI|GOOGLE_(?:GENERATIVE_)?AI|OPENROUTER|OPENCODE|MISTRAL|GROQ|DEEPSEEK|XAI|COHERE|PERPLEXITY)(?:_|\Z)")
GIT_SECONDS = 300


class SealError(Exception):
    """Windows did not seal it or did not open it. It never carries the value."""


class Sealer(Protocol):
    def seal(self, value: bytes, about: bytes) -> bytes: ...
    def open(self, sealed: bytes, about: bytes) -> bytes: ...


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


class Dpapi:
    """CryptProtectData and CryptUnprotectData, for his user. `about` has to be the same to open it."""

    def __init__(self) -> None:
        self._crypt = ctypes.WinDLL("crypt32", use_last_error=True)
        self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel.LocalFree.argtypes = [ctypes.c_void_p]
        self._kernel.LocalFree.restype = ctypes.c_void_p
        for call in (self._crypt.CryptProtectData, self._crypt.CryptUnprotectData):
            call.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
                             ctypes.c_uint32, ctypes.POINTER(_Blob)]
            call.restype = ctypes.c_int

    def _call(self, which: Any, data: bytes, about: bytes) -> bytes:
        given = [ctypes.create_string_buffer(one, len(one)) for one in (data, about)]
        blobs = [_Blob(len(one), ctypes.cast(kept, ctypes.POINTER(ctypes.c_char))) for one, kept in zip((data, about), given, strict=True)]
        out = _Blob()
        if not which(ctypes.byref(blobs[0]), None, ctypes.byref(blobs[1]), None, None, 1, ctypes.byref(out)):     # 1: no window may ask
            raise SealError(f"Windows error {ctypes.get_last_error()}")
        try:
            return ctypes.string_at(out.data, out.size)
        finally:
            self._kernel.LocalFree(out.data)

    def seal(self, value: bytes, about: bytes) -> bytes:
        return self._call(self._crypt.CryptProtectData, value, about)

    def open(self, sealed: bytes, about: bytes) -> bytes:
        return self._call(self._crypt.CryptUnprotectData, sealed, about)


def windows() -> Sealer | None:
    if os.name != "nt":
        return None
    try:
        return Dpapi()
    except (OSError, AttributeError) as exc:
        log.warning("Windows' encryption is not there, so no key of a project is kept (%s)", type(exc).__name__)
        return None


# ------------------------------------------------------------------ out of sight

def _forms(value: str) -> set[bytes]:
    """The value as it can appear in a text: as it is, inside JSON (once or twice), in an address, in base64, in UTF-16."""
    texts = {value, quote(value, safe="")}
    for ascii_only in (True, False):
        once = json.dumps(value, ensure_ascii=ascii_only)[1:-1]
        texts |= {once, json.dumps(once, ensure_ascii=ascii_only)[1:-1]}
    raw = value.encode("utf-8", "surrogatepass")
    # Whole groups of three bytes only: the last letters change with what follows it, such as the line end of `echo`.
    return {t.encode("utf-8", "surrogatepass") for t in texts} | {base64.b64encode(raw[:len(raw) // 3 * 3]), value.encode("utf-16-le", "surrogatepass")}


class Hider:
    """Puts `[hidden: NAME]` where one of these values is."""

    def __init__(self, values: Mapping[str, str]) -> None:
        self._names = {form: name for name, value in values.items() for form in _forms(value)}
        self._forms = sorted(self._names, key=len, reverse=True)
        self._find = re.compile(b"|".join(map(re.escape, self._forms)) or rb"(?!)")

    def _mark(self, found: re.Match[bytes]) -> bytes:
        return f"[hidden: {self._names[found.group()]}]".encode()

    def data(self, raw: bytes) -> bytes:
        return self._find.sub(self._mark, raw)

    def text(self, said: str) -> str:
        return self.data(said.encode("utf-8", "surrogatepass")).decode("utf-8", "surrogatepass") if said and self._forms else said

    def who(self, raw: bytes) -> str:
        """The name of the first one in it, or ""."""
        found = self._find.search(raw)
        return self._names[found.group()] if found else ""

    def _ready(self, raw: bytes) -> int:
        """How much of it can go already: the rest may be the beginning of a value that has not all come."""
        cut = len(raw)
        for form in self._forms:
            at = raw.find(form[:1], max(0, len(raw) - len(form) + 1))
            while 0 <= at < cut and not form.startswith(raw[at:]):
                at = raw.find(form[:1], at + 1)
            cut = at if 0 <= at < cut else cut
        return next((m.end() for m in self._find.finditer(raw) if m.start() < cut < m.end()), cut)

    def _pour(self, source: int, target: BinaryIO) -> None:
        left = b""
        try:
            while came := os.read(source, 65536):
                left += came
                cut = self._ready(left)
                target.write(self.data(left[:cut]))
                left = left[cut:]
            target.write(self.data(left))
        except OSError as exc:
            log.warning("The output of an agent stopped reaching its log (%s)", type(exc).__name__)
        finally:
            os.close(source)
            target.close()

    @contextlib.contextmanager
    def through(self, path: Path) -> Iterator[Pipe]:
        """Where a program writes instead of to `path`: what it says gets there without the values."""
        pipe = Pipe(self, path)
        try:
            yield pipe
        finally:
            pipe.end(10)


class Pipe:
    """The end a program writes to (`fileno`), and the thread that carries it to the file."""

    def __init__(self, hider: Hider, path: Path) -> None:
        target = open(path, "ab", buffering=0)       # noqa: SIM115 - the thread closes it
        source, self._in = os.pipe()
        self._thread = threading.Thread(target=hider._pour, args=(source, target), name="hidden-output", daemon=True)
        self._thread.start()

    def fileno(self) -> int:
        return self._in

    def end(self, seconds: float) -> None:
        """The program has ended: wait for the last it said. One it left open may still hold the other end."""
        if self._in >= 0:
            os.close(self._in)
            self._in = -1
        self._thread.join(seconds)


def in_push(folder: Path, hider: Hider) -> str:
    """The name of a key whose value is in a commit that `origin` does not have yet, or "". What a commit takes away does
    not count: that is how one that was already there is removed."""
    git = ["git", *workbench.SAFE, "-C", str(folder), "log", "--no-color", "--no-ext-diff", "--no-textconv"]
    new = ["HEAD", "--not", "--remotes=origin", "--"]
    for what in (["--format=%an%n%ae%n%B", "-s"], ["--format=", "--cc", "--text", "-U0", "-M"]):
        diff = "--cc" in what
        with subprocess.Popen([*git, *what, *new], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=0x08000000 if os.name == "nt" else 0) as proc:
            timer = threading.Timer(GIT_SECONDS, proc.kill)
            timer.start()
            try:
                for line in proc.stdout:
                    if not (diff and line.startswith((b"-", b" -"))) and (name := hider.who(line)):
                        proc.kill()
                        return name
            finally:
                timer.cancel()
        if proc.returncode:
            raise RuntimeError("Git could not list the commits to look for keys in them, so nothing was pushed.")
    return ""


# ------------------------------------------------------------------ what a task gets

@dataclass(frozen=True)
class Given:
    values: dict[str, str] = field(default_factory=dict, repr=False)
    closed: tuple[str, ...] = ()            # kept, but Windows did not open them here
    hider: Hider = field(default_factory=lambda: Hider({}), repr=False)

    def over(self, env: Mapping[str, str]) -> dict[str, str]:
        """`env` with them, in the place of any of the same name (to Windows `Pay_Key` is `PAY_KEY`), and with the list of their
        names, so that `agent_env` leaves them out of what an agent starts with `baton`."""
        rest = {name: value for name, value in env.items() if name.upper() not in self.values}
        return {**rest, **self.values, SECRET_NAMES: ",".join(self.values)} if self.values else rest


NOTHING = Given()


def rule(names: list[str]) -> str:
    """The line of the prompt that says which ones there are."""
    if not names:
        return ""
    return ("\n- The owner put these keys of the project in your environment for the work and its tests: "
            + ", ".join(f"`{name}`" for name in names)
            + ". Use them by name. Never print, write or commit a value: Baton does not push a commit that has one.")


def _name(raw: Any) -> str:
    name = raw.strip().upper() if isinstance(raw, str) else ""
    if not NAME.match(name):
        raise ProjectError("secret_name", 400)
    if AI.match(name) or mcp_servers.barred(name) and not name.startswith("BATON_"):
        raise ProjectError("secret_ai", 400)
    if TAKEN.match(name) or name in AGENT_STRIPPED_VARS:
        raise ProjectError("secret_taken", 400, name=name)
    return name


def _value(raw: Any, name: str) -> str:
    value = raw.strip() if isinstance(raw, str) else ""
    if not MIN_VALUE <= len(value) <= MAX_VALUE or not value.isprintable():
        raise ProjectError("secret_value", 400)
    if mcp_servers.provider_key(value, name):
        raise ProjectError("secret_ai", 400)
    return value


class ProjectSecrets:
    def __init__(self, data_dir: Path, sealer: Sealer | None = None) -> None:
        self._data, self._sealer, self._lock = data_dir, sealer, threading.Lock()

    @property
    def ready(self) -> bool:
        return self._sealer is not None

    @staticmethod
    def _about(repo: str, name: str) -> bytes:
        return f"huo project key\0{repo.casefold()}\0{name}".encode()

    def _open(self, row: Any) -> str | None:
        if self._sealer is None:
            return None
        try:
            return self._sealer.open(bytes(row["sealed"]), self._about(row["repo"], row["name"])).decode("utf-8")
        except (SealError, UnicodeDecodeError) as exc:
            log.warning("A key of a project does not open on this computer (%s)", type(exc).__name__)
            return None

    def _rows(self, repo: str) -> list[Any]:
        with db.connect(self._data) as conn:
            return conn.execute("SELECT * FROM project_secrets WHERE repo = ? ORDER BY name", (repo.casefold(),)).fetchall()

    def listed(self, repo: str) -> list[dict[str, Any]]:
        """For the page: never a value, nor how long it is."""
        return [{"name": r["name"], "at": r["changed_at"], "opens": self._open(r) is not None} for r in self._rows(repo)]

    def put(self, repo: str, name: Any, value: Any) -> None:
        if self._sealer is None:
            raise ProjectError("secret_off", 409)
        name = _name(name)
        value = _value(value, name)
        try:
            sealed = self._sealer.seal(value.encode("utf-8"), self._about(repo, name))
        except SealError as exc:
            log.warning("A key of a project could not be sealed (%s)", exc)
            raise ProjectError("secret_kept", 500) from exc
        with self._lock, db.connect(self._data) as conn:
            there = {r["name"] for r in conn.execute("SELECT name FROM project_secrets WHERE repo = ?", (repo.casefold(),))}
            if name not in there and len(there) >= MAX_SECRETS:
                raise ProjectError("many", n=MAX_SECRETS)
            conn.execute("INSERT INTO project_secrets (repo, name, sealed, changed_at) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT(repo, name) DO UPDATE SET sealed = excluded.sealed, changed_at = excluded.changed_at",
                         (repo.casefold(), name, sealed, time.time()))

    def remove(self, repo: str, name: Any) -> None:
        with self._lock, db.connect(self._data) as conn:
            if not conn.execute("DELETE FROM project_secrets WHERE repo = ? AND name = ?", (repo.casefold(), str(name))).rowcount:
                raise ProjectError("gone", 404)

    def given(self, repo: str) -> Given:
        opened = {r["name"]: self._open(r) for r in self._rows(repo)}
        values = {name: value for name, value in opened.items() if value is not None}
        if not opened:
            return NOTHING
        hider = Hider(values)
        secret_scrub.also(repo.casefold(), hider.text)
        return Given(values, tuple(name for name, value in opened.items() if value is None), hider)

    def for_task(self, task: Any) -> Given:
        """What this task gets: nothing where the text or the model is not one he chose to trust."""
        if (task.agent not in AGENTS or task.where != "local" or task.untrusted or task.policy_key or task.repo.startswith("folder:")):
            return NOTHING
        return self.given(task.repo)
