"""HX-23: real terminals in a chat's folder, seen from any of his devices.

A terminal is a shell of this computer behind a pseudo-terminal: ConPTY on Windows (pywinpty), a
pty elsewhere. It lives in Huo's process, not in the page: closing the page, locking the phone or
losing the network leaves it running, and coming back replays what it printed meanwhile. It ends
with "close", when its shell ends and when Huo stops.

It is as powerful as sitting at the PC, so the routes ask for more than the rest of the chat: an
access key must be set (`BATON_ACCESS_KEY`), it is only for his session, and `BATON_TERMINAL=0`
turns it off. The shell's environment is the agents': without Huo's own keys.
"""

from __future__ import annotations

import codecs
import ctypes
import logging
import os
import queue
import re
import secrets
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from .ping import agent_env
from .secret_scrub import scrub
from .sse import Bell

log = logging.getLogger(__name__)

MAX_TERMINALS = 8
MAX_KEPT = 1_000_000         # characters replayed to a page that comes back
MAX_WRITE = 65_536           # characters of one write
MAX_QUEUED = 64              # writes waiting for a program that does not read
COLS, ROWS = (20, 500), (4, 300)
MAX_TITLE = 60               # characters of the name he gives one
IN_USE = 600.0               # seconds after the last key in which an update of Huo waits


class TerminalError(Exception):
    """`key` names the page's text (`wb_err_<key>`)."""

    def __init__(self, key: str, status: int = 409):
        super().__init__(key)
        self.key, self.status = key, status


@dataclass(frozen=True)
class Shell:
    """HX-71: one he can choose. The page only ever says its `id`; the program comes from here."""

    id: str
    name: str
    argv: tuple[str, ...]


def shells() -> list[Shell]:
    """The shells of this computer that Huo opens, the usual one first."""
    if os.name == "nt":
        return _windows_shells()
    found: dict[str, Shell] = {}
    for asked in (os.environ.get("SHELL", ""), "bash", "zsh", "fish", "sh"):
        path = shutil.which(asked) if asked else None
        if path:
            name = Path(path).name
            id_ = name if name in ("bash", "zsh", "fish", "sh") else "own"
            found.setdefault(id_, Shell(id_, name, (path, "-i")))
    return list(found.values())


def _windows_shells() -> list[Shell]:
    """Each where its installer puts it. The PATH only says where he moved PowerShell 7 or Git to."""
    system, programs = os.environ.get("SystemRoot") or r"C:\Windows", [os.environ.get(n) or "" for n in ("ProgramFiles", "ProgramFiles(x86)")]
    programs.append(os.path.join(os.environ.get("LOCALAPPDATA") or "", "Programs"))
    git = shutil.which("git.exe")
    homes = [os.path.join(p, "Git") for p in programs] + ([str(p) for p in list(Path(git).parents)[1:3]] if git else [])

    def here(*places: str | None) -> str:
        return next((p for p in places if p and os.path.isabs(p) and os.path.isfile(p)), "")

    found = [
        ("pwsh", "PowerShell", here(*(os.path.join(p, "PowerShell", "7", "pwsh.exe") for p in programs)) or shutil.which("pwsh.exe"), ("-NoLogo",)),
        ("powershell", "Windows PowerShell", here(os.path.join(system, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")), ("-NoLogo",)),
        ("cmd", "cmd", here(os.path.join(system, "System32", "cmd.exe")), ()),
        ("gitbash", "Git Bash", here(*(os.path.join(p, "bin", "bash.exe") for p in homes)), ("--login", "-i")),
    ]
    return [Shell(id_, name, (path, *args)) for id_, name, path, args in found if path]


def shell(kind: str = "") -> Shell:
    """The one asked for by its id, or the usual one: PowerShell 7, Windows PowerShell or cmd; $SHELL elsewhere."""
    found = shells()
    if not found:
        raise TerminalError("term_shell", 502)
    if not kind:
        return found[0]
    for one in found:
        if one.id == kind:
            return one
    raise TerminalError("term_no_shell", 404)


def ending(kind: str, command: str) -> str:
    """HX-80: `command` as it is typed in the shell `kind` when somebody waits for how it ends: the shell ends after
    it, with its exit code."""
    if kind in ("pwsh", "powershell"):
        return command + "; if ($?) { exit 0 } elseif ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 1 }"
    return command + (" & exit" if kind == "cmd" else "; exit $status" if kind == "fish" else "; exit $?")


def shell_line(command: str) -> list[str]:
    """HX-90: a saved command of his run without a terminal, by the usual shell: its program and arguments."""
    kind = shell()
    if kind.id in ("pwsh", "powershell"):
        return [kind.argv[0], "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", ending(kind.id, command)]
    return [kind.argv[0], "/d", "/c", command] if kind.id == "cmd" else [kind.argv[0], "-c", command]


# What a terminal draws with: colours, moves, titles.
_DRAWN = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[()][0-9A-B]|\x1b[@-Z\\^_=>78]|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def printed(text: str, typed: str) -> str:
    """What a command printed, without the line that ran it (`ending`), what only draws and what looks like a key."""
    text = _DRAWN.sub("", text.replace("\r\n", "\n"))
    text = "\n".join(line.rsplit("\r", 1)[-1] for line in text.split("\n"))           # a line that was written over
    text = text.rpartition(typed)[2] if typed in text else text
    return scrub(re.sub(r"\n(?:exit|logout)\s*\Z", "", text).strip())


def environment() -> dict[str, str]:
    env = agent_env()
    for name in ("VIRTUAL_ENV", "PYTHONHOME", "NO_COLOR", "TERM_PROGRAM"):
        env.pop(name, None)                      # Huo's own, not his
    # CHERE_INVOKING: Git Bash starts in the folder it is opened in, not in his home.
    return {**env, "TERM": "xterm-256color", "COLORTERM": "truecolor", "TERM_PROGRAM": "huo", "CHERE_INVOKING": "1"}


class PosixPty:
    """A shell on a pty that is its controlling terminal, so Ctrl+C and job control work."""

    def __init__(self, argv: list[str], folder: Path, env: dict[str, str], cols: int, rows: int):
        import pty

        self.master, slave = pty.openpty()
        name = os.ttyname(slave)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.resize(cols, rows)
        try:
            # A session leader without a terminal takes the first one it opens. It has the shell's
            # side from the start: with nobody on it, a read of ours would say it ended.
            self.proc = subprocess.Popen(
                ["/bin/sh", "-c", 'exec <"$0" >"$0" 2>&1; exec "$@"', name, *argv], cwd=folder,
                env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True, close_fds=True)
        except OSError:
            os.close(self.master)
            raise
        finally:
            os.close(slave)
        self.pid = self.proc.pid

    def read(self) -> str | None:
        """What it printed, "" for nothing yet, None at the end."""
        try:
            data = os.read(self.master, 65_536)
        except OSError:                          # EIO: nobody holds the other side any more
            return None
        return self._decoder.decode(data) if data else None

    def write(self, text: str) -> None:
        data = text.encode("utf-8", "replace")
        while data:
            data = data[os.write(self.master, data):]

    def resize(self, cols: int, rows: int) -> None:
        import fcntl
        import struct
        import termios

        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def exit_code(self) -> int | None:
        return self.proc.poll()

    def done(self) -> None:
        """Nothing to let go of: a read ends when the last process on the other side does."""

    def free(self) -> None:
        os.close(self.master)


class WindowsPty:
    """ConPTY through pywinpty's own class; its PtyProcess adds a socket and mixes a mark in the text."""

    def __init__(self, argv: list[str], folder: Path, env: dict[str, str], cols: int, rows: int):
        try:
            from winpty import PTY
        except ImportError as exc:
            log.warning("Terminals: pywinpty is not installed (%s)", exc)
            raise TerminalError("term_missing", 501) from exc
        # HX-100: a Huo that was started by a program with Ctrl+C off (a service, a background shell) hands that on, and
        # then nothing in his terminal stops with it. This says "on" for whatever starts from here.
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
        self.pty = PTY(cols, rows)
        block = "\0".join(f"{k}={v}" for k, v in env.items()) + "\0"
        line = " " + subprocess.list2cmdline(argv[1:]) if len(argv) > 1 else None
        self.pty.spawn(argv[0], cmdline=line, cwd=str(folder), env=block)
        self.pid = self.pty.pid

    def read(self) -> str | None:
        try:
            text = self.pty.read(blocking=True)
        except Exception as exc:                 # winpty raises its own error type at the end
            if self.pty.isalive():
                log.info("Terminals: a read failed (%s)", type(exc).__name__)
            return None
        if not text and (self.pty.iseof() or not self.pty.isalive()):
            return None
        return text

    def write(self, text: str) -> None:
        self.pty.write(text)

    def resize(self, cols: int, rows: int) -> None:
        self.pty.set_size(cols, rows)

    def exit_code(self) -> int | None:
        if self.pty.isalive():
            return None
        return self.pty.get_exitstatus() or 0

    def done(self) -> None:
        try:
            self.pty.cancel_io()                 # a blocking read does not end by itself
        except Exception as exc:                 # winpty's own error type: the read had ended
            log.debug("Terminals: nothing to cancel (%s)", type(exc).__name__)

    def free(self) -> None:
        """pywinpty closes the console when the object goes."""


def open_pty(argv: list[str], folder: Path, env: dict[str, str], cols: int, rows: int) -> Any:
    return (WindowsPty if os.name == "nt" else PosixPty)(argv, folder, env, cols, rows)


def kill_tree(pid: int) -> None:
    """The shell and all it started, a dev server included, also when the shell has ended."""
    found = [p for p in psutil.process_iter() if os.name != "nt" and _session(p.pid) == pid]
    try:
        root = psutil.Process(pid)
        found = list({p.pid: p for p in [*found, *root.children(recursive=True), root]}.values())
    except psutil.NoSuchProcess:
        log.debug("Terminals: the shell had ended")
    for p in found:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            log.warning("Terminals: process %s could not be stopped", p.pid)
    psutil.wait_procs(found, timeout=3)


def _session(pid: int) -> int:
    try:
        return os.getsid(pid)
    except OSError:                              # it ended while the list was read
        return -1


def _fit(value: Any, limits: tuple[int, int]) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TerminalError("term_input", 400)
    return max(limits[0], min(value, limits[1]))


class Terminal:
    """One shell, its last output and who waits for more. Positions count characters since it opened."""

    def __init__(self, key: str, folder: Path, number: int, cols: int, rows: int,
                 opener: Callable[..., Any] = open_pty, name: str = "", command_id: str = "", kind: str = "", bell: Bell | None = None):
        which = shell(kind)
        self.id, self.folder_key, self.number = secrets.token_urlsafe(12), key, number
        self.name, self.command_id = name or which.name, command_id      # HX-38: opened for one of his commands
        self.shell, self.title = which.id, ""                            # HX-71: the name he gives it
        self.created = time.time()
        self.typed_at = 0.0
        self.code: int | None = None
        self.ended = False
        self._chunks: list[str] = []
        self._start = self.end = 0
        self._more, self.bell = threading.Condition(), bell or Bell()
        self._sizing, self._freed = threading.Lock(), False
        self._writes: queue.Queue[str | None] = queue.Queue(MAX_QUEUED)
        try:
            self.pty = opener(list(which.argv), folder, environment(), _fit(cols, COLS), _fit(rows, ROWS))
        except OSError as exc:
            log.warning("Terminals: the shell did not start (%s)", type(exc).__name__)
            raise TerminalError("term_shell", 502) from exc
        for run in (self._read, self._write, self._watch):
            threading.Thread(target=run, name=f"terminal-{number}", daemon=True).start()

    def _read(self) -> None:
        while True:
            text = self.pty.read()
            if text is None:
                break
            if not text:
                time.sleep(.01)
                continue
            with self._more:
                self._chunks.append(text)
                self.end += len(text)
                while self.end - self._start > MAX_KEPT and len(self._chunks) > 1:
                    self._start += len(self._chunks.pop(0))
                self._more.notify_all()
            self.bell.ring()
        self._finish()
        with self._sizing:
            self._freed = True
            self.pty.free()

    def _write(self) -> None:
        while (text := self._writes.get()) is not None:
            try:
                self.pty.write(text)
            except Exception as exc:             # the shell ended, or winpty's own error type
                log.info("Terminals: a write failed (%s)", type(exc).__name__)

    def _watch(self) -> None:
        while (code := self.pty.exit_code()) is None and not self.ended:
            time.sleep(.2)
        self.code = code
        time.sleep(.2)                           # the last lines are still being read
        self.pty.done()
        self._finish()

    def _finish(self) -> None:
        with self._more:
            self.ended = True
            self._more.notify_all()
        self.bell.ring()

    def since(self, position: int, wait: float) -> tuple[int, str, bool]:
        """(where the text starts, the text, whether it ended). A position it no longer has
        starts from the oldest it keeps, and the page clears its screen."""
        with self._more:
            if position >= self.end and not self.ended:
                self._more.wait(wait)
            start = position if self._start <= position <= self.end else self._start
            at, out = self._start, []
            for chunk in self._chunks:
                if at + len(chunk) > start:
                    out.append(chunk[max(0, start - at):])
                at += len(chunk)
            return start, "".join(out), self.ended

    def write(self, text: Any) -> None:
        if not isinstance(text, str) or len(text) > MAX_WRITE:
            raise TerminalError("term_input", 400)
        if self.ended:
            raise TerminalError("term_ended", 410)
        self.typed_at = time.time()
        try:
            self._writes.put_nowait(text)
        except queue.Full as exc:
            raise TerminalError("term_full") from exc

    def rename(self, title: Any) -> None:
        if not isinstance(title, str):
            raise TerminalError("term_input", 400)
        self.title = re.sub(r"[\x00-\x1f\x7f]", "", title).strip()[:MAX_TITLE]

    def clear(self) -> None:
        """What it printed is let go of, and the shell draws its prompt again at the top: a page that
        comes back starts from there. cmd has no key for that, only a command, and only at its prompt."""
        keys = "\x0c"
        if self.shell == "cmd":
            try:
                keys = "" if psutil.Process(self.pty.pid).children() else "\x1bcls\r"
            except psutil.Error:
                keys = ""
        with self._more:
            self._chunks.clear()
            self._start = self.end
        if keys:
            self.write(keys)

    def resize(self, cols: Any, rows: Any) -> None:
        size = _fit(cols, COLS), _fit(rows, ROWS)
        with self._sizing:
            if not self._freed:
                self.pty.resize(*size)

    def close(self) -> None:
        kill_tree(self.pty.pid)
        self.pty.done()
        try:
            self._writes.put_nowait(None)
        except queue.Full:
            log.info("Terminals: closed with writes waiting")
        self._finish()

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "folder": self.folder_key, "name": self.name, "number": self.number, "command": self.command_id,
                "title": self.title, "shell": self.shell,
                "ended": self.ended, "code": self.code, "created": self.created}


class Terminals:
    def __init__(self, opener: Callable[..., Any] = open_pty):
        self._all: dict[str, Terminal] = {}
        self._lock = threading.Lock()
        self._open = opener
        self.bell = Bell()                       # one for all: a page listens to several at once (HX-71)

    def open(self, key: str, folder: Path, cols: Any = 100, rows: Any = 30, *, name: str = "", command_id: str = "",
             kind: str = "") -> Terminal:
        with self._lock:
            if sum(not t.ended for t in self._all.values()) >= MAX_TERMINALS:
                raise TerminalError("term_many")
            for old in sorted((t for t in self._all.values() if t.ended), key=lambda t: t.created)[:-MAX_TERMINALS]:
                del self._all[old.id]            # what they printed is not kept for ever
            used = {t.number for t in self._all.values() if t.folder_key == key}
            number = next(n for n in range(1, len(used) + 2) if n not in used)
            terminal = Terminal(key, folder, number, cols, rows, self._open, name, command_id, kind, self.bell)
            self._all[terminal.id] = terminal
            return terminal

    def get(self, id_: str) -> Terminal:
        terminal = self._all.get(id_)
        if terminal is None:
            raise TerminalError("term_gone", 404)
        return terminal

    def of(self, key: str) -> list[Terminal]:
        with self._lock:
            return sorted((t for t in self._all.values() if t.folder_key == key), key=lambda t: t.created)

    def close(self, id_: str) -> None:
        with self._lock:
            terminal = self._all.pop(id_, None)
        if terminal is not None:
            terminal.close()

    def close_all(self) -> None:
        for id_ in list(self._all):
            self.close(id_)

    def in_use(self) -> bool:
        """He typed in one a moment ago: an update, which ends them all, waits."""
        return any(not t.ended and time.time() - t.typed_at < IN_USE for t in list(self._all.values()))
