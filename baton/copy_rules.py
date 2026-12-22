"""HX-90: which copies of the conversations go by themselves, and which never do.

T3 Code deletes a thread's worktree when its pull request is merged, when it has no commits, when the thread is
put away and after some days. Huo has the same rules for its copies (`chat_copies.py`), each apart and off until he
turns it on. What wins over all of them, and over the button that runs them now:

- **Nothing that is only there goes** (`lost`): files changed, new or ignored (but what a tool makes again), a stash, a
  commit that GitHub does not have. GitHub is asked: what the copy remembers of it can be old, or written by anybody.
- **Nothing in use goes** (`used`, given by the routes): a conversation open, a terminal, a workflow, a pull request that
  is followed... nor one used in the last day, nor the copy of a conversation he pinned, put off or took back from Done.
- **Nothing outside his folders of copies goes** (`placed`), and no link is followed.
- **What cannot be checked stays**, and the report says why.

It is looked at when listed, again before it is deleted, and once more with another name, when no program that knew
where it was can write in it (`take`). T3 Code can also throw local changes away; Huo has no such mode.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import chat_copies, db, git_actions, own_settings, workbench
from .diagnostics import _weigh
from .workbench import WorkbenchError
from .worktree import made_again, somebody_in

_log = logging.getLogger(__name__)

RULES = ("clean_merged", "clean_own", "clean_closed", "clean_quiet")
WHYS = ("merged", "closed_pull", "deleted", "away", "own", "quiet", "old")        # why one went (`cr_<key>`)
LAST, DAY_RAN = "copies_last_run", "copies_last_day"
PARTS = {"copies": LAST, "tasks": "worktrees_last_run"}
DAY = 86400
FRESH = DAY                     # one used in the last day stays, whatever the rule
SHOWN = 100                     # of each list, in the report


class Stay(Exception):
    """This copy is kept. `key` names the reason (`cr_<key>`)."""

    def __init__(self, key: str, **words: Any):
        super().__init__(key)
        self.key, self.words = key, words


# ------------------------------------------------------------------ what never goes

class Words(dict):
    """What a reason says of one copy; a word it lacks is left out."""
    def __missing__(self, key: str) -> str:
        return ""


def placed(data_dir: Path, copy: dict[str, Any]) -> None:
    """It is a folder of its own right inside one of his folders of copies, with the name Huo gave it, and no link leads there."""
    path = Path(copy["path"])
    ours = chat_copies.folders(data_dir)
    if path.parent not in ours or path.name != f"{copy['repo'].split('/')[1]}-{copy['id']}":
        raise Stay("outside")
    real = os.path.normcase(os.path.realpath(path))
    if chat_copies.is_link(path) or chat_copies.is_link(path.parent) or real != os.path.normcase(str(path)) or not path.is_dir():
        raise Stay("outside")


def lost(copy: dict[str, Any], at: Path, asked: list[str] | None = None) -> None:
    """Stay with the first thing that would be lost. `asked` keeps what GitHub said for a second look moments later."""
    try:
        _lost(copy, at, [] if asked is None else asked)
    except (WorkbenchError, OSError, ValueError) as exc:
        _log.info("A copy could not be checked and stays (%s)", type(exc).__name__)
        raise Stay("unread") from exc


def _lost(copy: dict[str, Any], at: Path, asked: list[str]) -> None:
    git = lambda *args, **kw: workbench.git(at, list(args), **kw)  # noqa: E731
    dot = at / ".git"
    # Without a .git of its own, or with one that looks elsewhere, git would answer about another folder.
    if chat_copies.is_link(dot) or not dot.is_dir() or not os.path.samefile(git("rev-parse", "--show-toplevel").strip(), at):
        raise Stay("unread")
    git("rev-parse", "--verify", "HEAD^{commit}")
    if any((dot / name).exists() for name in (*git_actions.STOPPED, "index.lock", "HEAD.lock")):
        raise Stay("middle")
    if any((dot / name).is_dir() and any((dot / name).iterdir()) for name in ("worktrees", "modules")):
        raise Stay("inside")
    records = [r for r in workbench.status(at, "--untracked-files=normal", "--ignored", "--no-renames").split("\0") if len(r) > 3]
    changed = sum(not r.startswith("!!") for r in records)
    if changed:
        raise Stay("changes", n=changed)
    for line in git("ls-files", "-s", "-v", "-z").split("\0"):
        what, _, name = line.partition("\t")
        if name and what.split()[1] == "160000" and (at / name).is_dir() and any((at / name).iterdir()):
            raise Stay("inside")
        # Marked so that git does not look at it: a lower case letter, or S and there all the same.
        if name and (what[0].islower() or what[0] == "S" and os.path.lexists(at / name)):
            raise Stay("hidden", names=name)
    ignored = sorted(r[3:] for r in records if r.startswith("!!") and not made_again(r[3:]))
    if ignored:
        raise Stay("ignored", names=", ".join(ignored[:3]) + (f" (+{len(ignored) - 3})" if len(ignored) > 3 else ""))
    refs = [line.split(" ", 1) for line in git("for-each-ref", "--format=%(objectname) %(refname)").splitlines()]
    if any(name == "refs/stash" for _, name in refs):
        raise Stay("stash")
    # Huo's own pictures of each turn are not his commits, and what came from GitHub is asked to GitHub below.
    tips = {sha for sha, name in refs if not name.startswith(("refs/huo/", "refs/remotes/origin/"))} | {git("rev-parse", "HEAD").strip()}
    if not asked:
        asked += _on_github(at, copy["repo"])
    known = [one.split() for one in git("cat-file", "--batch-check", data="\n".join(asked) + "\n").splitlines()]
    there = [f"^{one[0]}" for one in known if len(one) == 3 and one[1] in ("commit", "tag")]
    count = int(git("rev-list", "--count", "--stdin", data="\n".join([*sorted(tips), *there]) + "\n").strip())
    if count:
        raise Stay("commits", n=count)


def _on_github(at: Path, repo: str) -> list[str]:
    """The commits GitHub has a name for now: branches, tags and pull requests."""
    try:
        git_actions.check(at, repo, network=True)
        return [line.split("\t")[0] for line in git_actions._network(at, ["ls-remote", "--quiet", "origin"]).splitlines() if "\t" in line]
    except WorkbenchError as exc:
        _log.info("GitHub could not be asked about a copy, which stays (%s)", exc.key)
        raise Stay("unasked") from exc


def _sure(copy: dict[str, Any], at: Path, used: Callable[[], None], asked: list[str]) -> None:
    try:
        used()
        if somebody_in(at):
            raise Stay("program")
    except Stay:
        raise
    except Exception as exc:
        _log.warning("Whether a copy is in use could not be told, so it stays (%s)", type(exc).__name__)
        raise Stay("unread") from exc
    lost(copy, at, asked)


def take(data_dir: Path, copy: dict[str, Any], used: Callable[[], None], asked: list[str] | None = None) -> None:
    """Delete it, or Stay. It is put aside with another name first: whoever was about to write in it no longer finds
    it, and the last look is at what is really going to be deleted. If that look finds something, it goes back."""
    path, asked = Path(copy["path"]), [] if asked is None else asked
    placed(data_dir, copy)
    _sure(copy, path, used, asked)
    placed(data_dir, copy)
    aside = path.with_name(path.name + chat_copies.ASIDE)
    try:
        chat_copies.move(path, aside)
    except OSError as exc:
        raise Stay("busy") from exc
    try:
        _sure(copy, aside, used, asked)
        gone = path.with_name(path.name + chat_copies.GONE)
        chat_copies.move(aside, gone)
    except (Stay, OSError) as exc:
        chat_copies.move(aside, path)           # if this fails, the next start gives it its name back
        raise exc if isinstance(exc, Stay) else Stay("busy") from exc
    chat_copies.drop(data_dir, copy, gone)


# ------------------------------------------------------------------ the rules

def chosen(data_dir: Path) -> dict[str, Any]:
    """The rules that are on: {key: True, or the days of the last one}."""
    out: dict[str, Any] = {}
    for key in RULES:
        value = own_settings.get(data_dir, key)
        if value not in (False, "never"):
            out[key] = value if value is True else int(value)
    return out


def about(data_dir: Path, copy: dict[str, Any]) -> dict[str, Any]:
    """{threads: its conversations, used: when it was last used}: a message, a commit or a look of git that wrote."""
    with db.connect(data_dir) as conn:
        threads = [dict(r) for r in conn.execute("SELECT id, archived_at OR done_at AS away, pinned_at OR snoozed_until OR stays AND NOT archived_at AND NOT done_at AS held, updated_at FROM chat_threads WHERE folder_key = ?", (copy["key"],))]
    times = [t["updated_at"] for t in threads]
    for name in ("logs/HEAD", "index"):
        try:
            times.append((Path(copy["path"]) / ".git" / name).stat().st_mtime)
        except OSError:                         # silent: it has none
            continue
    return {"threads": threads, "used": max(times, default=0.0)}


def rule(copy: dict[str, Any], who: dict[str, Any], on: dict[str, Any], now: float, pull: Callable[[], str]) -> str:
    """Which rule says this one can go, or "". `pull` asks GitHub, so it is asked last."""
    used, threads = max(copy["created_at"], who["used"]), who["threads"]
    if not on:
        return ""
    if any(t["held"] for t in threads):
        raise Stay("held")
    if now - used < FRESH:
        return ""
    if "clean_closed" in on and all(t["away"] for t in threads):
        return "away" if threads else "deleted"
    if "clean_quiet" in on and now - used >= on["clean_quiet"] * DAY:
        return "quiet"
    if "clean_own" in on and not _own(copy):
        return "own"
    return {"merged": "merged", "closed": "closed_pull"}.get(pull(), "") if "clean_merged" in on else ""


def _own(copy: dict[str, Any]) -> int:
    """Commits made in it, on GitHub or not."""
    path = Path(copy["path"])
    try:
        main = workbench.git(path, ["rev-parse", "--verify", "-q", chat_copies.ORIGIN_HEAD], ok=(0, 1)).strip()
        return int(workbench.git(path, ["rev-list", "--count", "--exclude=refs/huo/*", "--exclude=refs/remotes/*", "--exclude=refs/tags/*", "--all",
                                        "--not", copy["start"], *([main] if main else [])]))
    except (WorkbenchError, ValueError) as exc:
        raise Stay("unread") from exc


# ------------------------------------------------------------------ the report

def keep_report(data_dir: Path, report: dict[str, Any], part: str = "copies") -> None:
    db.set_meta_value(data_dir, PARTS[part], json.dumps({**report, "gone": report["gone"][:SHOWN], "kept": report["kept"][:SHOWN],
                                                         "more": max(0, len(report["gone"]) - SHOWN) + max(0, len(report["kept"]) - SHOWN)}, ensure_ascii=False))


def last(data_dir: Path, part: str = "copies") -> dict[str, Any]:
    """The last run: {at, by, gone, kept}; {} when there was none."""
    try:
        found = json.loads(db.meta_value(data_dir, PARTS[part]) or "{}")
    except ValueError:                          # silent: as if there had been none
        return {}
    return found if isinstance(found, dict) else {}


def first_today(data_dir: Path, key: str, now: float) -> bool:
    """Whether this is the first time today, for whoever asks first."""
    with db.connect(data_dir) as conn:
        return bool(conn.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value WHERE meta.value < excluded.value",
                                 (key, dt.date.fromtimestamp(now).isoformat())).rowcount)


class Cleaner:
    """`used(copy)` raises Stay when something works in it; `pull(copy)` says how its pull request is."""

    def __init__(self, data_dir: Path, used: Callable[[dict[str, Any]], None], pull: Callable[[dict[str, Any]], str],
                 facts: Callable[[dict[str, Any]], dict[str, Any]] | None = None):
        self.data_dir, self.used, self.pull = Path(data_dir), used, pull
        self.facts = facts or (lambda copy: about(self.data_dir, copy))
        self._lock = threading.Lock()           # one run at a time

    def _one(self, copy: dict[str, Any], on: dict[str, Any], now: float, apply: bool) -> tuple[str, int]:
        placed(self.data_dir, copy)
        try:
            why = rule(copy, self.facts(copy), on, now, lambda: self.pull(copy))
        except Stay:
            raise
        except Exception as exc:
            _log.warning("What a rule needs to know of a copy could not be read, so it stays (%s)", type(exc).__name__)
            raise Stay("unasked") from exc
        if not why:
            raise Stay("rule")
        asked: list[str] = []
        _sure(copy, Path(copy["path"]), lambda: self.used(copy), asked)
        size = _weigh(Path(copy["path"]), time.monotonic() + 5)[0]
        if apply:
            take(self.data_dir, copy, lambda: self.used(copy), asked)
        return why, size

    def run(self, now: float | None = None, *, by: str = "self", apply: bool = True) -> dict[str, Any]:
        """Look at every copy and delete those a rule names and nothing holds. Without `apply` it only says so."""
        now = time.time() if now is None else now
        on = chosen(self.data_dir)
        report: dict[str, Any] = {"at": now, "by": by, "gone": [], "kept": []}
        with self._lock:
            known = set()
            for copy in chat_copies.every(self.data_dir):
                known.add(copy["path"])
                one = {"id": copy["id"], "repo": copy["repo"], "branch": copy["branch"]}
                try:
                    why, size = self._one(copy, on, now, apply)
                    report["gone"].append({**one, "why": why, "size": size})
                    if apply:
                        _log.info("Deleted the copy %s (%s)", copy["path"].name, why)
                except Stay as stay:
                    report["kept"].append({**one, "why": stay.key, "words": stay.words})
            report["kept"] += [{"id": path.name[-8:], "repo": path.name[:-9], "branch": "", "why": "unknown", "words": {}} for path in self._strangers(known)]
            if apply:
                keep_report(self.data_dir, report)
        return report

    def _strangers(self, known: set[Path]) -> list[Path]:
        """Folders like a copy that are on no list (another database, a list that was lost): said, never touched."""
        out: list[Path] = []
        for folder in chat_copies.folders(self.data_dir):
            try:
                out += [p for p in folder.iterdir() if p not in known and chat_copies.like_one(p.name) and p.is_dir()]
            except OSError:                     # silent: it has had none, or its disk is not connected
                continue
        return sorted(out)

    def tick(self, now: float | None = None, *, apart: bool = False) -> None:
        """Once a day at most, also across a restart, and only with a rule on. `apart`: GitHub can be slow, and what
        else Huo does each minute does not wait for it."""
        now = time.time() if now is None else now
        if not chosen(self.data_dir) or not first_today(self.data_dir, DAY_RAN, now):
            return
        if apart:
            threading.Thread(target=self._alone, args=(now,), name="copies-cleanup", daemon=True).start()
        else:
            self.run(now)

    def _alone(self, now: float) -> None:
        try:
            self.run(now)
        except Exception as exc:
            _log.warning("The copies could not be looked at (%s)", type(exc).__name__)
