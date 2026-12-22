"""GN-235: say when something new in a repository would make git run a program.

An agent confined to its container writes in the repository's `.git`. A filter, an alias or an ssh
command in its config, or a hook, does nothing there, and nothing in what Huo reads (GN-234). But
the next `git` of his terminal, his editor or a task would run it on his computer, as him.

- What a repository had the first time Huo saw it is his. Only digests of the values are kept.
- A new one is shown in the conversations of that folder and opens an alert. He removes it or says
  that it is his.
- One that appeared while a confined agent had the folder also stops new tasks of that repository.
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from . import db, git_actions, workbench
from .workbench import WorkbenchError, git

_log = logging.getLogger(__name__)

SEEN = ""                       # the row that says this repository was looked at
MINE, TOLD, AGENT = "mine", "told", "agent"
HOOK = "hooks/"
OFF = ".removed"                # what a removed hook is called: git does not run it
SHOWN = 160
# Besides what `workbench.PLANTED` names, which are the ones that act on Huo's own commits: what
# his other commands would run (a pager on `git log`, a tool on `git difftool`...).
MORE = re.compile(
    r"^(core\.(pager|alternaterefscommand)|pager\..*|interactive\.difffilter|(difftool|mergetool|guitool|man|browser)\..*\.(cmd|path)"
    r"|web\.browser|trailer\..*\.(cmd|command)|tar\..*\.command|sendemail\..*cmd|lfs\.(customtransfer|extension)\..*)$", re.IGNORECASE)
_PLAIN = re.compile(r"^(core\.fsmonitor (true|false)|pager\..* (true|false|cat))$", re.IGNORECASE)
# The four hooks `git lfs install` writes, to the letter.
_LFS_HOOK = re.compile(git_actions.LFS_HOOK.pattern.replace("lfs pre-push", "lfs (pre-push|post-checkout|post-commit|post-merge)"))
_KEY = re.compile(r"(://)[^/@\s]+@")


def _common(folder: Path) -> Path:
    """A repository and its worktrees share one config: they are one here."""
    return Path(git(folder, ["rev-parse", "--path-format=absolute", "--git-common-dir"]).strip())


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:24]


def programs(folder: Path) -> list[tuple[str, str]]:
    """(name, value) of the lines of its own config that make some git command run a program."""
    found = []
    for record in git(folder, ["config", "--local", "--no-includes", "--list", "-z"], ok=(0, 1)).split("\0"):
        name, _, value = record.partition("\n")
        low = name.lower()
        runs = (workbench.PLANTED.match(name) or MORE.match(name)
                or low.startswith("submodule.") and low.endswith(".update") and value.lstrip().startswith("!")
                or low.startswith("remote.") and low.endswith(("url", ".vcs")) and (low.endswith(".vcs") or re.match(r"[\w+-]+::", value)))
        if runs and not workbench.is_lfs(name, value) and not _PLAIN.match(f"{name} {value}"):
            found.append((name, value))
    return found


def _found(folder: Path, common: Path) -> dict[str, tuple[str, str]]:
    """{line id: (name, value)} of everything there that makes git run something."""
    found = {}
    for name, value in programs(folder):
        found[f"{name} {_digest(value.encode())}"] = (name, value)
    try:
        for path in sorted((common / "hooks").iterdir()):
            if path.is_file() and not path.name.endswith((".sample", OFF)):
                data = path.read_bytes()
                if not _LFS_HOOK.fullmatch(data.decode("utf-8", errors="replace").replace("\r\n", "\n")):
                    found[f"{HOOK}{path.name} {_digest(data)}"] = (HOOK + path.name, "")
    except OSError:  # silent: no hooks folder means no hooks
        pass
    return found


def _rows(data_dir: Path, common: Path) -> dict[str, str]:
    with db.connect(data_dir) as conn:
        return {r["line"]: r["state"] for r in conn.execute("SELECT line, state FROM git_lines WHERE folder = ?", (str(common),))}


def _keep(data_dir: Path, common: Path, lines: Iterable[str], state: str) -> None:
    with db.connect(data_dir) as conn:
        conn.executemany("INSERT INTO git_lines (folder, line, state, at) VALUES (?, ?, ?, ?)"
                         " ON CONFLICT (folder, line) DO UPDATE SET state = excluded.state",
                         [(str(common), line, state, time.time()) for line in lines])


def _new(data_dir: Path, folder: Path) -> tuple[Path, dict[str, tuple[str, str]], dict[str, str]]:
    common = _common(folder)
    found, rows = _found(folder, common), _rows(data_dir, common)
    if SEEN not in rows:
        _keep(data_dir, common, [SEEN, *found], MINE)
        return common, {}, rows
    return common, {line: what for line, what in found.items() if rows.get(line) != MINE}, rows


def look(data_dir: Path, folder: Path) -> dict[str, Any]:
    """What is new: {"lines": [{name, value}], "stamp", "stops"}. The first look only learns what is there."""
    if not workbench.is_repo(folder):
        return {"lines": [], "stamp": "", "stops": False}
    _common_dir, new, rows = _new(data_dir, folder)
    return {"lines": [{"name": name, "value": _KEY.sub(r"\1", value)[:SHOWN]} for name, value in new.values()],
            "stamp": _digest("\n".join(sorted(new)).encode()) if new else "",
            "stops": any(rows.get(line) == AGENT for line in new)}


def note(data_dir: Path, folder: Path, *, confined: bool = False) -> list[str]:
    """Names of what is new since the last note. `confined`: an agent in its container had the
    folder, so it may be the agent's, and no task starts there until he answers."""
    if not workbench.is_repo(folder):
        return []
    common, new, rows = _new(data_dir, folder)
    fresh = [line for line in new if line not in rows]
    if fresh:
        _keep(data_dir, common, fresh, AGENT if confined else TOLD)
        _log.warning("New in the git config of %s: %s", folder.name, ", ".join(new[line][0] for line in fresh))
    return sorted({new[line][0] for line in fresh})


def stops(data_dir: Path, folder: Path) -> list[str]:
    """Names of what a confined agent may have left there, still without his answer."""
    _common_dir, new, rows = _new(data_dir, folder)
    return sorted({name for line, (name, _value) in new.items() if rows.get(line) == AGENT})


def answer(data_dir: Path, folder: Path, stamp: str, *, mine: bool) -> None:
    """His answer about exactly what he was shown: they are his, or they go."""
    if not stamp or look(data_dir, folder)["stamp"] != stamp:
        raise WorkbenchError("lines_moved", 409)
    common, new, _rows_ = _new(data_dir, folder)
    if mine:
        _keep(data_dir, common, new, MINE)
        return
    for name, value in new.values():
        if name.startswith(HOOK):
            path = common / "hooks" / name.removeprefix(HOOK)
            try:
                path.replace(path.with_name(path.name + OFF))
            except OSError as exc:
                raise WorkbenchError("write", 409, type(exc).__name__) from exc
        else:
            git(folder, ["config", "--local", "--fixed-value", "--unset-all", name, value], ok=(0, 5))
    if look(data_dir, folder)["lines"]:
        raise WorkbenchError("lines_left", 409)


def attach(data_dir: Path, chat: Any, tell: Callable[[Path, list[str]], None] | None = None) -> None:
    """Look when a confined agent stops: at the end of a turn, and when its container goes."""
    emit = chat.emit

    def watched(event_type: str, /, **data: Any) -> None:
        emit(event_type, **data)
        if event_type in ("done", "error", "closed"):
            try:
                names = note(data_dir, Path(chat.folder), confined=True)
                if names and tell is not None:
                    tell(Path(chat.folder), names)
            except Exception as exc:                 # the chat goes on; the watcher looks again in minutes
                _log.warning("Could not look at the git config after a turn (%s)", type(exc).__name__)

    chat.emit = watched


def watch(data_dir: Path, folders: Iterable[Path], confined: Callable[[], set[Path]]) -> list[tuple[Path, list[str]]]:
    """Every repository, from the minute tick: [(folder, names not told before)]."""
    inside, told, done = confined(), [], set()
    for folder in folders:
        try:
            common = _common(folder)
            if common in done:
                continue
            done.add(common)
            names = note(data_dir, folder, confined=folder.resolve() in inside)
        except (WorkbenchError, OSError):
            continue
        if names:
            told.append((folder, names))
    return told
