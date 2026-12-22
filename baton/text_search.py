"""HX-72: search the text inside the files of a chat's folder.

`git grep` reads a repository: it knows what is ignored and is quick. Any other folder, and a git
without Perl's expressions, goes to `text_grep.py`, over the names the panel already lists. Both
are a process of their own that prints the same thing, because an expression of his can take for
ever (`(a+)+$`) and only a process can be stopped: when its time ends, when there is enough, or
when the page that asked has gone or asks something else.

What is found passes the panel's own rules before the page sees it: nothing that leads out of the
folder, no file that holds keys. Ignored and binary files are never read.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .file_views import MAX_FULL
from .ping import _NO_WINDOW, agent_env
from .proc import attach_job, close_job, kill_tree
from .workbench import SAFE, Names, WorkbenchError, apart, inside, is_repo, secret

log = logging.getLogger(__name__)

SECONDS = 15.0
MOST = 500                   # lines the page gets
EACH = 100                   # of one file
OUTPUT = 8_000_000           # bytes read of what the search prints
AT_ONCE = 2                  # searches running; the others wait their turn
WIDE = 240                   # characters of a line that are shown
BEFORE = 60                  # of them, before the first match of a long line
BIG_FRESH = 60.0             # seconds the list of files too big to read is good for
ARGUMENTS = 16_000           # characters of names on git's command line: Windows has 32,767 for all
# A colour nobody writes: git puts it around each match, so the marks are the engine's own.
START, END = "\x1b[38;2;1;2;3m", "\x1b[m"
RECORD = re.compile(rb"([^\0]+)\0(\d+)[\0:]([^\n]*)\n")
PLAIN = [part for name in ("filename", "linenumber", "column", "separator", "selected", "context", "function")
         for part in ("-c", f"color.grep.{name}=")]


def expression(query: str, *, word: bool, regex: bool) -> str:
    """What both engines look for. A whole word ends where letters end, in any language."""
    if regex:
        return rf"(?<!\w)(?:{query})(?!\w)" if word else query
    first, last = (r"(?<!\w)", r"(?!\w)") if word else ("", "")
    return (first if re.match(r"\w", query) else "") + re.escape(query) + (last if re.search(r"\w\Z", query) else "")


def globs(said: str) -> list[str]:
    """"src, *.py" as git's patterns: each one a file or a folder, at any depth unless it starts with "/"."""
    out = []
    for one in said.replace("\\", "/").split(","):
        one = one.strip()
        top = one.startswith(("/", "./"))
        one = one.removeprefix(".").strip("/") if top else one.strip("/")
        if not one:
            continue
        if ".." in one.split("/") or "\0" in one:
            raise WorkbenchError("path")
        if not top and not one.startswith("**/"):
            one = "**/" + one
        out += [one, one + "/**"]
    return out


def pieces(line: bytes) -> list[str]:
    """A line as the page draws it: plain, match, plain, match…, cut around the first match."""
    first, *rest = line.removesuffix(b"\r").split(START.encode())
    said = [first]
    for one in rest:
        said += one.partition(END.encode())[::2]
    parts = [part.decode("utf-8", "replace").replace("\r", "") for part in said]
    parts[0] = parts[0].lstrip()
    if len(parts) > 1 and len(parts[0]) > BEFORE * 2:
        parts[0] = "…" + parts[0][-BEFORE:]
    left, out = WIDE, []
    for part in parts:
        if len(part) > left:
            cut = [part[:left], "…"] if len(out) % 2 else [part[:left] + "…"]
            return out + cut
        out.append(part)
        left -= len(part)
    return out


def _run(argv: list[str], env: dict[str, str], stop: threading.Event, data: bytes | None = None) -> tuple[int, bytes, str, str]:
    """(exit code, what it printed, its error, why it was stopped: "", "time", "enough" or "left")."""
    apart_from_huo: dict[str, Any] = {} if os.name == "nt" else {"start_new_session": True}
    with tempfile.TemporaryFile() as errors:
        try:
            proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL if data is None else subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=errors, env=env, **apart_from_huo, **_NO_WINDOW)
        except OSError as exc:
            log.warning("Search: %s could not run (%s)", Path(argv[0]).name, type(exc).__name__)
            raise WorkbenchError("git", 502, type(exc).__name__) from exc
        attach_job(proc)
        why, over = "", threading.Event()

        def watch() -> None:
            nonlocal why
            until = time.monotonic() + SECONDS
            while not over.wait(.05):
                if stop.is_set() or time.monotonic() > until:
                    why = why or ("left" if stop.is_set() else "time")
                    kill_tree(proc)
                    return

        watcher = threading.Thread(target=watch, name="text-search", daemon=True)
        watcher.start()
        out, lines = bytearray(), 0
        try:
            if data is not None:
                try:
                    proc.stdin.write(data)
                    proc.stdin.close()
                except OSError:
                    log.debug("Search: it ended before reading what to look for")
            while chunk := proc.stdout.read1(65_536):
                out += chunk
                lines += chunk.count(b"\n")
                if lines > MOST * 2 or len(out) > OUTPUT:      # some of them may not be for the page
                    why = why or "enough"
                    kill_tree(proc)
                    break
            code = proc.wait()
        finally:
            over.set()
            watcher.join()
            proc.stdout.close()
            close_job(proc)
        errors.seek(0)
        return code, bytes(out), errors.read(4000).decode("utf-8", "replace"), why


class TextSearch:
    def __init__(self, names: Names) -> None:
        self.names = names
        self._turns = threading.BoundedSemaphore(AT_ONCE)
        self._big: dict[str, tuple[float, list[str]]] = {}

    def run(self, folder: Path, query: str, *, case: bool = False, word: bool = False, regex: bool = False,
            only: str = "", skip: str = "", stop: threading.Event | None = None) -> dict[str, Any]:
        """{files: [{path, lines: [[number, pieces]]}], count, more, slow}."""
        query = re.sub(r"[\r\n\0]", "", query)
        stop = stop or threading.Event()
        ask = {"pattern": expression(query, word=word, regex=regex), "case": case, "only": globs(only), "skip": globs(skip)}
        if not query.strip():
            return {"files": [], "count": 0, "more": False, "slow": False}
        while not self._turns.acquire(timeout=.1):
            if stop.is_set():
                raise WorkbenchError("find_left", 499)
        try:
            found = self._git(folder, ask, stop) if is_repo(folder) else None
            code, out, error, why = found or self._apart(folder, ask, stop)
        finally:
            self._turns.release()
        if why == "left":
            raise WorkbenchError("find_left", 499)
        if not why and code not in (0, 1):
            log.info("Search: it exited with %s", code)
            if regex and re.search(r"match limit|error code|stack overflow", error):
                raise WorkbenchError("find_slow", 422)
            raise WorkbenchError("find_regex", 400) if regex else WorkbenchError("git", 502, error.strip()[-600:])
        return self._for_page(folder, out, why)

    def _git(self, folder: Path, ask: dict[str, Any], stop: threading.Event) -> tuple[int, bytes, str, str] | None:
        """None when this git cannot: it was made without Perl's expressions, or there is too much to leave out."""
        big = [f":(exclude,literal){name}" for name in self._too_big(folder)]
        if sum(map(len, big)) > ARGUMENTS:
            return None
        where = [*(f":(glob,icase){one}" for one in ask["only"]), *(f":(exclude,glob,icase){one}" for one in ask["skip"]), *big]
        with apart(folder) as env:
            found = _run(["git", *SAFE, "-c", "submodule.recurse=false", "-c", "color.grep.match=#010203", *PLAIN, "-C", str(folder),
                          "grep", "--untracked", "--no-recurse-submodules", "--color=always", "-I", "-n", "-z", "-m", str(EACH), "-P",
                          *([] if ask["case"] else ["-i"]),
                          "-e", "(*UCP)(*ANYCRLF)" + ask["pattern"], *(["--", *where] if where else [])],
                         # C.UTF-8: its expressions read letters, not bytes, and its errors stay in English.
                         {**agent_env(), "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1",
                          **env, "LC_ALL": "C.UTF-8"}, stop)
        return None if found[0] == 128 and "Perl-compatible" in found[2] else found

    def _apart(self, folder: Path, ask: dict[str, Any], stop: threading.Event) -> tuple[int, bytes, str, str]:
        data = {**ask, "root": os.path.realpath(folder), "names": sorted(n for n in self.names.all(folder) if not secret(n)),
                "start": START, "end": END, "each": EACH, "biggest": MAX_FULL}
        return _run([sys.executable, "-I", str(Path(__file__).with_name("text_grep.py"))], agent_env(), stop,
                    json.dumps(data).encode())

    def _too_big(self, folder: Path) -> list[str]:
        """git reads a whole file before it knows that it is a video."""
        key, now = str(folder), time.monotonic()
        kept = self._big.get(key)
        if kept and now - kept[0] < BIG_FRESH:
            return kept[1]
        big = []
        for name in self.names.all(folder):
            try:
                if os.stat(os.path.join(folder, name), follow_symlinks=False).st_size > MAX_FULL:
                    big.append(name)
            except OSError:
                continue                         # deleted and not committed yet
        self._big = {**dict(list(self._big.items())[-7:]), key: (now, big)}
        return big

    @staticmethod
    def _for_page(folder: Path, out: bytes, why: str) -> dict[str, Any]:
        files: dict[str, list[list[Any]]] = {}
        shown: dict[str, bool] = {}
        count, more = 0, bool(why)
        for hit in RECORD.finditer(out):
            path = hit[1].decode("utf-8", "replace")
            if path not in shown:
                shown[path] = _readable(folder, path)
            if not shown[path]:
                continue
            if count >= MOST:
                more = True
                break
            lines = files.setdefault(path, [])
            lines.append([int(hit[2]), pieces(hit[3])])
            count += 1
            more = more or len(lines) >= EACH
        return {"files": [{"path": path, "lines": lines} for path, lines in files.items()], "count": count, "more": more,
                "slow": why == "time"}


def _readable(folder: Path, path: str) -> bool:
    if secret(path):
        return False
    try:
        target = inside(folder, path)
    except WorkbenchError:                       # a link that leads out, or a name the panel cannot open
        return False
    return target.is_file() and not secret(target.name)
