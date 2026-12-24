"""GN-235: say when something new in a repository would make git run a program.

An agent confined to its container writes in the repository's `.git`. A filter, an alias or an ssh
command in its config, or a hook, does nothing there, and nothing in what Huo reads (GN-234). But
the next `git` of his terminal, his editor or a task would run it on his computer, as him.

- What a repository had the first time Huo saw it is his, unless a confined agent already had the
  folder. Only digests of the values are kept.
- A new one is shown in the conversations of that folder and opens an alert. He removes it or says
  that it is his.
- One that appeared while a confined agent had the folder also holds the tasks of that repository in
  the queue: they wait, they do not fail.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from . import agent_guard, db, git_actions, workbench
from .workbench import WorkbenchError, git

_log = logging.getLogger(__name__)

SEEN = ""                       # the row that says this repository was looked at
PLACE = "@"                     # the row of a folder that says where its repository's data is
MINE, TOLD, AGENT = "mine", "told", "agent"
HOOK = "hooks/"
OFF = ".removed"                # what a removed hook is called: git does not run it
SHOWN = 240
NESTED = 3                      # how deep a repository inside the folder (a submodule) is looked for
# Besides what `workbench.PLANTED` names, which are the ones that act on Huo's own commits: what
# his other commands would run (a pager on `git log`, a tool on `git difftool`...).
MORE = re.compile(
    r"^(core\.(pager|alternaterefscommand)|pager\..*|interactive\.difffilter|(difftool|mergetool|guitool|man|browser)\..*\.(cmd|path)"
    r"|web\.browser|trailer\..*\.(cmd|command)|tar\..*\.command|sendemail\.(.*cmd|smtpserver)|imap\.tunnel|instaweb\.(httpd|browser)"
    r"|lfs\.(customtransfer|extension)\..*)$", re.IGNORECASE)
# (name, value) that run nothing; agents and tools write some of them all the time.
_PLAIN = [(re.compile(name, re.IGNORECASE), re.compile(value, re.IGNORECASE)) for name, value in (
    (r"core\.fsmonitor", r"true|false"), (r"core\.pager|pager\..*", r"true|false|cat|"), (r"core\.(editor|askpass)|sequence\.editor", r"true|:|"),
    (r"credential\.(.*\.)?(usehttppath|username|interactive)", r"[^\n]*"), (r"credential\.(.*\.)?helper", r""), (r"credential\..*\.provider", r"[\w-]+"),
    (r"protocol\.version", r"\d"), (r"extensions\.worktreeconfig", r"\w*"))]
# The four hooks `git lfs install` writes, to the letter.
_LFS_HOOK = re.compile(git_actions.LFS_HOOK.pattern.replace("lfs pre-push", "lfs (pre-push|post-checkout|post-commit|post-merge)"))
_KEY = re.compile(r"(://)[^/@\s]+@(?=[\w.-]+)")


@dataclass(frozen=True)
class Line:
    name: str
    value: str = ""
    worktree: bool = False      # in the config of this worktree alone
    changed: bool = False       # his own one, and it is not as it was


def _digest(*parts: str | bytes) -> str:
    return hashlib.sha256(b"\0".join(p if isinstance(p, bytes) else p.encode() for p in parts)).hexdigest()[:24]


def _common(folder: Path) -> Path:
    """A repository and its worktrees share one config: they are one here."""
    return Path(os.path.realpath(git(folder, ["rev-parse", "--path-format=absolute", "--git-common-dir"]).strip()))


def _runs(name: str, value: str) -> bool:
    low = name.lower()
    if workbench.is_lfs(name, value) or any(n.fullmatch(name) and v.fullmatch(value) for n, v in _PLAIN):
        return False
    if low.startswith("alias."):
        return value.lstrip().startswith("!") or bool(re.search(r"(^|\s)(-c|-C|--config-env|--exec|--ext-diff|--textconv|--upload-pack)", value))
    if low.startswith("submodule.") and low.endswith(".update"):
        return value.lstrip().startswith("!")
    if low.startswith("remote.") and low.endswith(("url", ".vcs")):
        return low.endswith(".vcs") or bool(re.match(r"[\w+-]+::", value))
    return bool(workbench.PLANTED.match(name) or MORE.match(name))


def programs(folder: Path) -> list[Line]:
    """The lines of its own config that make some git command run a program."""
    def lines(*scope: str) -> list[tuple[str, str]]:
        out = git(folder, ["config", *scope, "--no-includes", "--list", "-z"], ok=(0, 1))
        return [(name, value) for name, _, value in (record.partition("\n") for record in out.split("\0")) if name]

    local = lines("--local")
    found = [Line(name, value) for name, value in local if _runs(name, value)]
    if any(name.lower() == "extensions.worktreeconfig" and value.lower() in ("true", "yes", "on", "1", "") for name, value in local):
        own = Path(git(folder, ["rev-parse", "--path-format=absolute", "--git-path", "config.worktree"]).strip())
        if own.is_file():
            found += [Line(name, value, worktree=True) for name, value in lines("--file", str(own)) if _runs(name, value)]
    return found


def _content(folder: Path, common: Path, line: Line) -> str:
    """What a line points to, when an agent can change it without touching the line."""
    low = line.name.lower()
    try:
        if low.startswith("include"):
            target = common / os.path.expanduser(line.value)
            return _digest(target.read_bytes()) if target.is_file() else ""
        if low == "core.hookspath":
            place = folder / os.path.expanduser(line.value)
            # Those kept in the repository are in Changes, as any other file of it.
            kept = set(git(folder, ["ls-files", "-z", "--", str(place)]).split("\0")) if place.resolve().is_relative_to(folder.resolve()) else set()
            files = [f for f in sorted(place.iterdir()) if f.is_file() and not (kept and f.resolve().relative_to(folder.resolve()).as_posix() in kept)]
            return _digest(*(part for f in files[:200] for part in (f.name, f.read_bytes())))
    except (OSError, ValueError, WorkbenchError):
        return "unread"
    return ""


def _found(folder: Path, common: Path) -> dict[str, Line]:
    """{line id: line} of everything there that makes git run something."""
    found = {}
    for line in programs(folder):
        found[f"{'worktree:' if line.worktree else ''}{line.name} {_digest(line.value, _content(folder, common, line))}"] = line
    try:
        hooks = sorted(os.listdir(common / "hooks"))
    except OSError:  # silent: no hooks folder means no hooks
        hooks = []
    for name in hooks:
        path = common / "hooks" / name
        if name.endswith(".sample") or OFF in name:
            continue
        try:
            if path.is_dir():
                continue
            data = path.read_bytes()
        except OSError as exc:              # it is there and cannot be read: say so
            data = type(exc).__name__.encode()
        if not _LFS_HOOK.fullmatch(data.decode("utf-8", errors="replace").replace("\r\n", "\n")):
            found[f"{HOOK}{name} {_digest(data)}"] = Line(HOOK + name)
    return found


def _written(folder: Path) -> str:
    """A digest of all that `_common` and `_found` answer from: where the data is, the configs and the
    hooks. "" when only git can tell, because a line points to other files (an include, a hooks path)."""
    try:
        place, said = folder / ".git", []
        if place.is_file():
            said.append(place.read_bytes())
            place = folder / said[0].decode("utf-8").strip().removeprefix("gitdir:").strip()
        common = place
        if (place / "commondir").is_file():
            said.append((place / "commondir").read_bytes())
            common = place / said[-1].decode("utf-8").strip()
        own = place / "config.worktree"
        configs = [(common / "config").read_bytes(), own.read_bytes() if own.is_file() else b""]
        if re.search(rb"\[\s*include|hookspath", b"\n".join(configs), re.IGNORECASE):
            return ""
        said += [os.fsencode(os.path.realpath(place)), os.fsencode(os.path.realpath(common)), *configs]
        hooks = common / "hooks"
        for name in sorted(os.listdir(hooks)) if hooks.is_dir() else ():
            if not name.endswith(".sample") and not (hooks / name).is_dir():
                said += [os.fsencode(name), (hooks / name).read_bytes()]
    except (OSError, ValueError):
        return ""
    return _digest(*(part for one in said for part in (str(len(one)), one)))


def _shown(line: Line) -> dict[str, Any]:
    value = _KEY.sub(r"\1***@", " ".join(line.value.split()) if "\n" not in line.value.strip() else line.value.strip().replace("\n", " ⏎ "))
    cut = len(value) - SHOWN
    return {"name": line.name, "value": value if cut <= 0 else f"{value[:SHOWN]}… (+{cut})", "changed": line.changed}


class GitLines:
    """`confined()` says the folders where an agent in a container has a conversation open;
    `tell(folder, names)` is told what is new, once."""

    def __init__(self, data_dir: Path, confined: Callable[[], Iterable[Path]] = tuple,
                 tell: Callable[[Path, list[str]], None] | None = None):
        self.data_dir, self.confined, self.tell = data_dir, confined, tell
        self._looked: dict[Path, str] = {}          # folder → `_written` when it was last looked at

    # -------------------------------------------------------------- what is kept
    def _rows(self, key: Path | str) -> dict[str, str]:
        with db.connect(self.data_dir) as conn:
            return {r["line"]: r["state"] for r in conn.execute("SELECT line, state FROM git_lines WHERE folder = ?", (str(key),))}

    def _keep(self, key: Path | str, lines: Iterable[str], state: str) -> None:
        with db.connect(self.data_dir) as conn:
            conn.executemany("INSERT INTO git_lines (folder, line, state, at) VALUES (?, ?, ?, ?)"
                             " ON CONFLICT (folder, line) DO UPDATE SET state = excluded.state",
                             [(str(key), line, state, time.time()) for line in lines])

    def _forget(self, key: Path | str, lines: Iterable[str]) -> None:
        with db.connect(self.data_dir) as conn:
            conn.executemany("DELETE FROM git_lines WHERE folder = ? AND line = ?", [(str(key), line) for line in lines])

    def _taken(self, folder: Path, common: Path) -> bool:
        """Whether a confined agent has this folder, one above it, or the same repository."""
        here = Path(os.path.realpath(folder))
        for place in self.confined():
            place = Path(os.path.realpath(place))
            if here.is_relative_to(place) or common.is_relative_to(place):
                return True
            try:
                if workbench.is_repo(place) and _common(place) == common:
                    return True
            except WorkbenchError:
                continue
        return False

    def _new(self, folder: Path, confined: bool | None = None) -> tuple[Path, dict[str, Line], dict[str, str]]:
        """(where its data is, what is new there, what was kept)."""
        common, here = _common(folder), os.path.realpath(folder)
        found, rows = _found(folder, common), self._rows(common)
        place = f"{PLACE}{_digest(str(common))}"
        places = {line for line in self._rows(here) if line.startswith(PLACE)}
        moved = bool(places) and place not in places       # `.git` points to another place than before
        if not places:
            self._keep(here, [place], MINE)
        if SEEN not in rows:
            taken = moved or (self._taken(folder, common) if confined is None else confined)
            self._keep(common, [SEEN] if taken else [SEEN, *found], MINE)
            rows = self._rows(common)
        mine = {line.rsplit(" ", 1)[0] for line, state in rows.items() if state == MINE and line}
        new = {id_: Line(line.name, line.value, line.worktree, id_.rsplit(" ", 1)[0] in mine)
               for id_, line in found.items() if rows.get(id_) != MINE}
        if moved:
            new[place] = Line(".git", str(common), changed=True)
        return common, new, rows

    # -------------------------------------------------------------- looking
    def learn(self, folder: Path) -> None:
        """Before a confined agent gets the folder: what is there, inside too, is his."""
        for repo in agent_guard.find_repos([folder], NESTED):
            try:
                self._new(repo)
            except (WorkbenchError, OSError) as exc:
                _log.info("The git config was not looked at (%s)", type(exc).__name__)

    def look(self, folder: Path) -> dict[str, Any]:
        """{"lines": [{name, value, changed}], "stamp", "stops"}: what waits for his answer."""
        if not workbench.is_repo(folder):
            return {"lines": [], "stamp": "", "stops": False}
        self.note(folder)
        _common_dir, new, rows = self._new(folder)
        return {"lines": [_shown(line) for line in new.values()], "stamp": _digest(*sorted(new)) if new else "",
                "stops": any(rows.get(id_) == AGENT for id_ in new)}

    def note(self, folder: Path, confined: bool | None = None) -> list[str]:
        """Names of what is new since the last note, which are told. Those that appear while a confined
        agent has the repository may be the agent's: its tasks wait until he answers."""
        if not workbench.is_repo(folder):
            return []
        common, new, rows = self._new(folder, confined)
        fresh = [id_ for id_ in new if id_ not in rows]
        if not fresh:
            return []
        taken = self._taken(folder, common) if confined is None else confined
        self._keep(common, fresh, AGENT if taken else TOLD)
        names = sorted({new[id_].name for id_ in fresh})
        _log.warning("New in the git of %s: %s", folder.name, ", ".join(names))
        if self.tell is not None:
            self.tell(folder, names)
        return names

    def stops(self, folder: Path) -> list[str]:
        """Names of what a confined agent may have left there, still without his answer."""
        if not workbench.is_repo(folder):
            return []
        self.note(folder)
        _common_dir, new, rows = self._new(folder)
        return sorted({line.name for id_, line in new.items() if rows.get(id_) == AGENT})

    def watch(self, folders: Iterable[Path]) -> None:
        """Every repository, from the minute tick. Git takes three or four programs for each, so one
        whose files say, byte by byte, what they said the last time is not asked about again."""
        before, self._looked = self._looked, {}
        for folder in folders:
            written = _written(folder)          # before looking: what changes meanwhile is seen the next time
            try:
                if not written or before.get(folder) != written:
                    self.note(folder)
            except WorkbenchError as exc:
                if workbench.REFUSED not in exc.detail:
                    continue                    # git runs nothing there either, until its files change
            except OSError:
                continue
            self._looked[folder] = written

    def attach(self, chat: Any) -> None:
        """Look when a confined agent stops: at the end of a turn, and when its container goes."""
        emit = chat.emit

        def watched(event_type: str, /, **data: Any) -> None:
            emit(event_type, **data)
            if event_type in ("done", "error", "closed"):       # on its own: it may send an alert, and the chat waits for `emit`
                threading.Thread(target=self._after, args=(Path(chat.folder),), name="git-lines", daemon=True).start()

        chat.emit = watched

    def _after(self, folder: Path) -> None:
        for repo in agent_guard.find_repos([folder], NESTED):
            try:
                self.note(repo, True)
            except Exception as exc:                 # the watcher looks again in minutes
                _log.warning("Could not look at the git config after a turn (%s)", type(exc).__name__)

    # -------------------------------------------------------------- his answer
    def answer(self, folder: Path, stamp: str, *, mine: bool) -> None:
        """About exactly what he was shown: they are his, or they go."""
        if not workbench.is_repo(folder):
            raise WorkbenchError("no_git", 404)
        common, new, _was = self._new(folder)
        if not stamp or not new or _digest(*sorted(new)) != stamp:
            raise WorkbenchError("lines_moved", 409)
        if mine:
            here, place = os.path.realpath(folder), [id_ for id_ in new if id_.startswith(PLACE)]
            if place:
                self._forget(here, [line for line in self._rows(here) if line.startswith(PLACE)])
                self._keep(here, place, MINE)
            self._keep(common, new, MINE)
            return
        for line in new.values():
            if line.name.startswith(HOOK):
                self._set_aside(common / "hooks" / line.name.removeprefix(HOOK))
            elif line.name == ".git":
                if (folder / ".git" / "commondir").is_file():       # in a clone of its own it is never git's
                    self._set_aside(folder / ".git" / "commondir")
            else:
                git(folder, ["config", "--worktree" if line.worktree else "--local", "--fixed-value", "--unset-all", line.name, line.value], ok=(0, 5))
        self._forget(common, new)
        if self.look(folder)["lines"]:
            raise WorkbenchError("lines_left", 409)

    @staticmethod
    def _set_aside(path: Path) -> None:
        to, n = path.with_name(path.name + OFF), 1
        while os.path.lexists(to):
            n += 1
            to = path.with_name(f"{path.name}{OFF}-{n}")
        try:
            path.rename(to)
        except OSError as exc:
            raise WorkbenchError("write", 409, type(exc).__name__) from exc
