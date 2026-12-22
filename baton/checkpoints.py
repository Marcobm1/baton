"""HX-22: a picture of the folder before and after each turn, so a chat can go back.

"Edit from here" on one of his messages starts the conversation again from before it. The files
can go back too, and for that Baton keeps, in the repository itself and out of sight, how the
folder was when each turn began and ended.

**The picture** is a git commit that no branch holds: a copy of the index, everything of the
folder added to the copy (new files too; ignored ones not), and a hidden name for the result,
`refs/huo/checkpoints/<chat>/<turn>-before` or `-after`. The real index, the branch and the files
are not touched, and a push does not send these names. No picture is taken when the folder is not
a repository, when there is too much new to store (`MAX_BYTES`, `MAX_FILES`), or when the
repository's own config would make git run something (`workbench.planted`).

**Going back** is narrower than T3 Code's, which returns the whole folder and undoes the owner's
own edits with it. Here only what the agent's turns changed goes back. A file that also changed
between two turns or since the last one was touched by somebody else (the owner, his editor,
another chat): it stays as it is and is named. The branch and its commits never move. A picture
of the folder is taken right before, so going back can be undone.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from . import db, workbench
from .workbench import WorkbenchError, git

log = logging.getLogger(__name__)

ROOT = "refs/huo/checkpoints/"
MAX_BYTES = 100_000_000     # new or changed files hashed for one picture
MAX_FILES = 5_000
KEEP_DAYS = 30
CAPTURE_TIMEOUT = 30.0
WHO = {f"GIT_{role}_{what}": value for role in ("AUTHOR", "COMMITTER")
       for what, value in (("NAME", "Huo"), ("EMAIL", "huo@localhost"))}


def _home(thread_id: str) -> str:
    # A thread's id can differ from another only in case, which a Windows disk does not see.
    return ROOT + hashlib.sha256(thread_id.encode()).hexdigest()[:24]


def capture(folder: Path, ref: str) -> str:
    """Store the folder as it is under `ref`; returns the commit. WorkbenchError "no_git",
    "planted", "big" or "git" when there is no picture."""
    if not workbench.is_repo(folder):
        raise WorkbenchError("no_git")
    if workbench.planted(folder):
        raise WorkbenchError("planted")
    _measure(folder)
    parent = workbench.head(folder)
    index = Path(git(folder, ["rev-parse", "--path-format=absolute", "--git-path", "index"]).strip())
    with tempfile.TemporaryDirectory(prefix="huo-index-") as tmp, workbench.apart(folder) as own:
        copy = Path(tmp) / "index"
        if index.is_file():
            shutil.copy2(index, copy)       # with its time: git uses it to know which files to look into
        env = {**own, "GIT_INDEX_FILE": str(copy), **WHO}
        git(folder, ["-c", "core.safecrlf=false", "-c", "advice.addEmbeddedRepo=false", "add", "-A", "--", "."],
            env=env, timeout=CAPTURE_TIMEOUT)
        tree = git(folder, ["write-tree"], env=env, timeout=CAPTURE_TIMEOUT).strip()
        commit = git(folder, ["commit-tree", tree, *(["-p", parent] if parent else []), "-m", "Huo checkpoint"],
                     env=env).strip()
    _keep(folder, ref, commit)
    return commit


def _keep(folder: Path, ref: str, commit: str) -> None:
    """Give a picture its name without `git update-ref`: that runs the hook a git 2.54 config can
    name (GN-236), and an agent may be writing that config at this very moment."""
    common = Path(git(folder, ["rev-parse", "--path-format=absolute", "--git-common-dir"]).strip())
    if (common / "reftable").is_dir():                       # another store of names, which only git writes
        if workbench.planted(folder):
            raise WorkbenchError("planted")
        git(folder, ["update-ref", ref, commit])
        return
    path = common / ref
    if not Path(os.path.realpath(path.parent)).is_relative_to(os.path.realpath(common)):
        raise WorkbenchError("git", 502, "refs/huo leaves the repository")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = path.with_name(path.name + ".lock")           # as git names it
        lock.write_text(commit + "\n", encoding="ascii", newline="\n")
        os.replace(lock, path)
    except OSError as exc:
        raise WorkbenchError("git", 502, type(exc).__name__) from exc


def _measure(folder: Path) -> None:
    records = iter(workbench.status(folder, "--untracked-files=all", "--no-renames").split("\0"))
    size = count = 0
    for record in records:
        if len(record) < 4:
            continue
        count += 1
        try:
            size += os.lstat(folder / record[3:]).st_size
        except OSError:
            continue            # deleted: nothing to store
        if size > MAX_BYTES or count > MAX_FILES:
            raise WorkbenchError("big")


def _between(folder: Path, a: str, b: str) -> set[str]:
    out = git(folder, ["diff-tree", "-r", "-z", "--name-only", "--no-renames", "--no-ext-diff", a, b])
    return set(filter(None, out.split("\0")))


def _entries(folder: Path, commit: str, paths: set[str]) -> dict[str, str]:
    """path -> "mode blob" of these paths in a picture; a path it does not have is left out."""
    if not paths:
        return {}
    out = git(folder, ["ls-tree", "-r", "-z", commit])
    found = {}
    for record in filter(None, out.split("\0")):
        what, _, path = record.partition("\t")
        if path in paths:
            mode, _kind, blob = what.split(" ")[:3]
            found[path] = f"{mode} {blob}"
    return found


class Checkpoints:
    """The turns of each chat with their pictures (`chat_turns`), and going back to one."""

    def __init__(self, data_dir: Path | str):
        self.data_dir = data_dir
        self._undo: dict[str, dict[str, Any]] = {}

    # -------------------------------------------------------- around a turn
    def attach(self, chat: Any) -> None:
        """Take the pictures of a chat's turns: the first on the turn's own thread, before the
        agent reads the message, the second when the turn ends. A failure never stops a turn."""
        turn, emit = chat._turn, chat.emit
        state: dict[str, Any] = {}

        def with_picture(text: str) -> None:
            state["row"] = self.begin(str(getattr(chat, "_thread_id", "") or ""), Path(chat.folder), state.pop("said", 0.0))
            turn(text)

        def watched(event_type: str, /, **data: Any) -> None:
            if event_type == "user" and not data.get("steered"):
                # It begins with his message, which is saved while this thread starts: a turn that said to be later than
                # it would be of the one before, and the files could not go back.
                state["said"] = time.time()
            emit(event_type, **data)
            if event_type in ("done", "error", "closed") and state.get("row"):
                self.end(state.pop("row"), Path(chat.folder))

        chat._turn, chat.emit = with_picture, watched

    def begin(self, thread_id: str, folder: Path, said: float = 0.0) -> int:
        """A turn starts: its row, with the picture or why there is none. 0 when not recorded. `said`: when he sent its message."""
        if not thread_id or getattr(folder, "name", None) is None:
            return 0
        try:
            started = said or time.time()
            commit, why, branch = "", "", ""
            with db.connect(self.data_dir) as conn:
                if conn.execute("SELECT 1 FROM chat_threads WHERE id = ?", (thread_id,)).fetchone() is None:
                    return 0
                row = conn.execute("INSERT INTO chat_turns (thread_id, started_at) VALUES (?, ?)",
                                   (thread_id, started)).lastrowid
            try:
                branch = workbench.branch(folder) if workbench.is_repo(folder) else ""
                commit = capture(folder, f"{_home(thread_id)}/{row}-before")
            except WorkbenchError as exc:
                why = exc.key
            with db.connect(self.data_dir) as conn:
                conn.execute("UPDATE chat_turns SET before = ?, branch = ?, why = ? WHERE id = ?", (commit, branch, why, row))
            return int(row)
        except Exception as exc:         # the turn matters more than its picture
            log.warning("Could not take a chat checkpoint (%s)", type(exc).__name__)
            return 0

    def end(self, row: int, folder: Path) -> None:
        try:
            with db.connect(self.data_dir) as conn:
                found = conn.execute("SELECT thread_id, before FROM chat_turns WHERE id = ?", (row,)).fetchone()
            commit = made = ""
            if found and found["before"]:
                try:
                    commit = capture(folder, f"{_home(found['thread_id'])}/{row}-after")
                    # HX-91: where this turn left what it did. An agent can make its branch in the middle of one.
                    two = git(folder, ["log", "--no-walk=unsorted", "--format=%T %P", found["before"], commit]).splitlines()
                    made = workbench.branch(folder) if len(set(two)) > 1 else ""
                except WorkbenchError as exc:
                    log.info("No picture after a chat turn (%s)", exc.key)
            with db.connect(self.data_dir) as conn:
                conn.execute("UPDATE chat_turns SET after = ?, made = ?, ended_at = ? WHERE id = ?", (commit, made, time.time(), row))
        except Exception as exc:
            log.warning("Could not take a chat checkpoint (%s)", type(exc).__name__)

    # ------------------------------------------------------------- reading
    def turns(self, thread_id: str) -> list[dict[str, Any]]:
        with db.connect(self.data_dir) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM chat_turns WHERE thread_id = ? ORDER BY id", (thread_id,))]

    def pair(self, thread_id: str, turn: int = 0) -> tuple[str, str] | None:
        """The folder before and after a turn (the latest with a picture without `turn`). After is
        "" while it runs, which is the folder as it is now, and the next turn's start if its own
        picture could not be taken, as in `plan()`."""
        turns = self.turns(thread_id)
        at = next((i for i in range(len(turns) - 1, -1, -1) if turns[i]["before"] and turn in (0, turns[i]["id"])), None)
        if at is None:
            return None
        return turns[at]["before"], turns[at]["after"] or next((t["before"] for t in turns[at + 1:] if t["before"]), "")

    def listed(self, thread: dict[str, Any]) -> list[dict[str, Any]]:
        """HX-65: every turn, the latest first, with the message that started it. `message` is what
        "Edit from here" takes; without a picture (`saved`) there is nothing to compare."""
        turns, own = self.turns(thread["id"]), [m for m in thread.get("messages") or [] if m.get("role") == "user"]
        out = []
        for i, turn in enumerate(turns):
            until = turns[i + 1]["started_at"] if i + 1 < len(turns) else float("inf")
            said = [m for m in own if turn["started_at"] <= m["created_at"] < until]     # one may have joined it later
            asked: dict[str, Any] = said[0] if said else {}
            his = asked.get("meta") in ("", None, "goal")            # not one Huo wrote for a goal
            text = next((line.strip() for line in str(asked.get("content") or "").splitlines() if line.strip()), "") if his else ""
            out.append({"id": turn["id"], "n": i + 1, "at": turn["started_at"], "message": asked.get("id") if his else None, "messages": [m.get("id") for m in said],
                        "text": text[:200], "saved": bool(turn["before"])})
        return out[::-1]

    def from_message(self, thread: dict[str, Any], message_id: int) -> list[dict[str, Any]]:
        """The turns to undo to be before one of his messages: the one it started and the later.
        A message steered into a running turn started none: [] (only the conversation goes back)."""
        own = [m for m in thread.get("messages") or [] if m.get("role") == "user"]
        asked = next((m for m in own if m.get("id") == message_id), None)
        if asked is None:
            return []
        turns = self.turns(thread["id"])
        at = next((i for i in range(len(turns) - 1, -1, -1) if turns[i]["started_at"] <= asked["created_at"]), None)
        if at is None or any(turns[at]["started_at"] <= m["created_at"] < asked["created_at"] for m in own if m is not asked):
            return []
        return turns[at:]

    # ---------------------------------------------------------- going back
    def plan(self, thread: dict[str, Any], message_id: int, folder: Path) -> dict[str, Any]:
        """What going back would do to the files: {"back", "removed", "kept", "stamp"}, or
        {"why"} when they cannot go back. Takes a picture of now; changes nothing."""
        turns = self.from_message(thread, message_id)
        if not turns:
            return {"why": "no_turn"}
        gap = next((t["why"] or "git" for t in turns if not t["before"]), "")
        if gap:
            return {"why": gap}
        if workbench.branch(folder) != turns[0]["branch"]:
            return {"why": "branch"}
        try:
            now = capture(folder, f"{_home(thread['id'])}/now")
            target = turns[0]["before"]
            agent: set[str] = set()
            other: set[str] = set()
            for i, turn in enumerate(turns):
                nxt = turns[i + 1]["before"] if i + 1 < len(turns) else now
                agent |= _between(folder, turn["before"], turn["after"] or nxt)
                if turn["after"]:
                    other |= _between(folder, turn["after"], nxt)
            touched = agent & _between(folder, target, now)
        except WorkbenchError as exc:
            return {"why": exc.key}
        there = _entries(folder, target, touched)
        kept = sorted(touched & other)
        back = sorted(p for p in touched - other if p in there)
        removed = sorted(p for p in touched - other if p not in there)
        # A submodule is another repository: its own state is not in this picture.
        links = {p for p, e in {**there, **_entries(folder, now, touched)}.items() if e.startswith("160000")}
        kept = sorted({*kept, *links})
        back, removed = [p for p in back if p not in links], [p for p in removed if p not in links]
        tree = git(folder, ["rev-parse", now + "^{tree}"]).strip()
        stamp = hashlib.sha256("\0".join([target, tree, *back, "", *removed]).encode()).hexdigest()[:32]
        return {"back": back, "removed": removed, "kept": kept, "stamp": stamp, "target": target, "now": now}

    def restore(self, thread: dict[str, Any], message_id: int, folder: Path, stamp: str) -> dict[str, Any]:
        """Do what `plan()` said, if it still says the same. Returns the plan with "undo"."""
        plan = self.plan(thread, message_id, folder)
        if plan.get("why"):
            raise WorkbenchError(plan["why"], 409)
        if plan["stamp"] != stamp:
            raise WorkbenchError("moved", 409)
        key = uuid.uuid4().hex
        _keep(folder, f"{ROOT}undo/{key}", plan["now"])
        apply(folder, plan["target"], plan["back"], plan["removed"])
        self._undo[key] = {"folder": folder, "commit": plan["now"], "after": plan["target"],
                           "paths": [*plan["back"], *plan["removed"]]}
        while len(self._undo) > 20:
            self._undo.pop(next(iter(self._undo)))
        return {**plan, "undo": key}

    def undo(self, key: str) -> int:
        """Bring back what `restore()` replaced; a file changed since then stays. How many came back."""
        kept = self._undo.pop(key, None)
        if kept is None:
            raise WorkbenchError("undo", 404)
        folder, paths = kept["folder"], set(kept["paths"])
        now = capture(folder, f"{ROOT}undo/{key}-now")
        paths -= _between(folder, kept["after"], now) & paths
        there = _entries(folder, kept["commit"], paths)
        apply(folder, kept["commit"], sorted(there), sorted(paths - set(there)))
        return len(paths)

    # ------------------------------------------------------------ clean-up
    def forget(self, thread_id: str, folder: Path | None) -> None:
        """The chat was deleted: its pictures go too (git frees the space by itself later)."""
        with db.connect(self.data_dir) as conn:
            conn.execute("DELETE FROM chat_turns WHERE thread_id = ?", (thread_id,))
        if folder is not None and workbench.is_repo(folder):
            _drop(folder, _home(thread_id) + "/")

    def prune(self, folders: list[Path], now: float | None = None) -> int:
        """Names older than KEEP_DAYS go, in every folder a chat can work in. Returns how many."""
        limit, gone = (now or time.time()) - KEEP_DAYS * 86400, 0
        for folder in folders:
            if workbench.is_repo(folder):
                try:
                    gone += _drop(folder, ROOT, limit)
                except WorkbenchError:
                    continue
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE chat_turns SET before = '', after = '', why = 'old' WHERE started_at < ? AND before != ''",
                         (limit,))
        return gone


def _drop(folder: Path, prefix: str, older: float | None = None) -> int:
    out = git(folder, ["for-each-ref", "--format=%(refname) %(committerdate:unix)", prefix])
    names = [name for name, _, when in (line.rpartition(" ")[::1] for line in out.splitlines())
             if older is None or float(when or 0) < older]
    if not names:
        return 0
    common = Path(git(folder, ["rev-parse", "--path-format=absolute", "--git-common-dir"]).strip())
    inside = os.path.realpath(common)
    for name in names:
        path = common / name
        if Path(os.path.realpath(path.parent)).is_relative_to(inside):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                continue            # git is asked below, or the next clean-up is
    # Those that git had packed in one file: only git takes them out, and it runs hooks to do it (GN-236).
    left = set(git(folder, ["for-each-ref", "--format=%(refname)", prefix]).split()) & set(names)
    if left and not workbench.planted(folder):
        git(folder, ["update-ref", "--stdin", "-z"], data="".join(f"delete {n}\0\0" for n in sorted(left)))
        left = set()
    return len(names) - len(left)


def apply(folder: Path, commit: str, back: list[str], removed: list[str]) -> None:
    """Write these paths as a picture has them and remove those it does not have. Only the
    files: the index and the branch stay."""
    for path in [*back, *removed]:
        workbench.inside(folder, path.rpartition("/")[0])      # its directory must be in the folder
    for path in removed:
        parent = workbench.inside(folder, path.rpartition("/")[0])
        target = parent / path.rsplit("/", 1)[-1]
        try:
            target.unlink()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise WorkbenchError("write", 409, type(exc).__name__) from exc
        root = Path(os.path.realpath(folder))
        while parent != root and not any(parent.iterdir()):    # a directory left empty goes with it
            parent.rmdir()
            parent = parent.parent
    if back:
        with workbench.apart(folder) as own:         # writing a file runs filters too
            git(folder, ["-c", "core.safecrlf=false", "restore", "--source=" + commit, "--worktree",
                         "--pathspec-from-file=-", "--pathspec-file-nul"],
                env={**own, "GIT_LITERAL_PATHSPECS": "1"}, data="\0".join(back), timeout=CAPTURE_TIMEOUT)
