"""HX-68: where a project comes from and goes to: a clone of GitHub's, a new one, his own on GitHub, and up to date.

- **Clone**: only `owner/name` or `https://github.com/owner/name`. Git gets the address Huo writes, after `--`, and may use
  https and nothing else. It is made under another name (`.huo-making/<id>`, in the root it goes to) and gets its own when it
  is whole; cancelled, failed or cut by a stop, it goes. Nothing that comes in it runs: no hooks (nor those of a template),
  no submodules, and what Git LFS keeps stays as pointers, because a repository says which server those come from.
- **New**: a folder nobody had, with a README and a first commit. A folder that exists is never written in.
- **Publish**: `standing()` says what would be seen by others before he presses. Files that hold keys by their name stop
  it, also when only an earlier commit has them: the history goes with the rest.
- **Up to date**: `bring()` moves the folder's branch forward to GitHub's, and only when nothing of his is in the way.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import branches, chat_copies, git_actions, projects, workbench
from .ping import _NO_WINDOW, agent_env
from .proc import attach_job, close_job, kill_tree
from .projects import ProjectError
from .pulls import REPO
from .workbench import WorkbenchError

_log = logging.getLogger(__name__)

MAKING = ".huo-making"
CLONE_SECONDS = 3600.0
AT_ONCE = 2
KEPT = 900.0                    # one that ended is still told for this long
MAX_LINE = 4000                 # of what git, and through it a server, says at once
STANDING_SECONDS = 60.0
EVERY = 600.0                   # between two looks at GitHub for a project that follows it
AFTER_FAILURE = 3600.0
_ID = re.compile(r"[0-9a-f]{8}\Z")
_STAGES = (("remote: Enumerating objects", "counting"), ("remote: Counting objects", "counting"), ("remote: Compressing objects", "counting"),
           ("Receiving objects", "receiving"), ("Resolving deltas", "resolving"), ("Updating files", "files"))
_PERCENT = re.compile(r":\s+(\d{1,3})%")
_SIZE = re.compile(r", ([\d.]+ [KMGT]?i?B)")
_GROUP: dict[str, Any] = {} if os.name == "nt" else {"start_new_session": True}


def repo_of(text: Any) -> str:
    """`owner/name` of what he wrote, or ProjectError "address": what is not exactly that is no address for git to read."""
    repo = str(text or "").strip().removeprefix("https://github.com/").removesuffix("/").removesuffix(".git")
    if not REPO.match(repo) or "/-" in repo or repo.lower().endswith("/.git"):
        raise ProjectError("address", 400)
    return repo


# ------------------------------------------------------------------ clone

class Clone:
    def __init__(self, repo: str, target: Path, root: Path):
        self.id, self.repo, self.target = secrets.token_hex(4), repo, target
        self.making = root / MAKING / self.id
        self.state, self.stage, self.percent, self.size = "running", "start", None, ""
        self.why: ProjectError | WorkbenchError | None = None
        self.key = ""
        self.large = False              # it keeps files in Git LFS, which stayed as pointers
        self.ended = 0.0
        self.said: list[str] = []
        self.stopped = ""               # "cancelled" or "slow": who ended git
        self.proc: subprocess.Popen[bytes] | None = None
        self.lock = threading.Lock()

    def hear(self, line: str) -> None:
        """One line of git's progress, or of what went wrong."""
        line = line.strip()
        stage = next((name for start, name in _STAGES if line.startswith(start)), "")
        if stage:
            percent, size = _PERCENT.search(line), _SIZE.search(line)
            self.stage, self.percent, self.size = stage, min(100, int(percent[1])) if percent else None, size[1] if size else self.size
        elif line:
            self.said = [*self.said, line[:500]][-12:]

    def stop(self, who: str) -> None:
        with self.lock:
            if self.state != "running" or self.stopped:
                return
            self.stopped, proc = who, self.proc
        if proc is not None:
            kill_tree(proc)


class Clones:
    """The clones being made and the ones that have just ended. `ready(clone)` puts a whole one on the list."""

    def __init__(self, ready: Callable[[Clone], str]):
        self._ready, self._lock, self._all = ready, threading.Lock(), {}
        self.protocol = "https"                  # the one git may use; a test has no GitHub and uses its disk

    def running(self) -> bool:
        with self._lock:
            return any(c.state == "running" for c in self._all.values())

    def every(self) -> list[Clone]:
        with self._lock:
            now = time.monotonic()
            self._all = {i: c for i, c in self._all.items() if c.state == "running" or now - c.ended < KEPT}
            return list(self._all.values())

    def get(self, id_: str) -> Clone:
        found = next((c for c in self.every() if c.id == id_), None)
        if found is None:
            raise ProjectError("gone", 404)
        return found

    def forget(self, id_: str) -> None:
        """He has read how it ended."""
        with self._lock:
            if id_ in self._all and self._all[id_].state != "running":
                del self._all[id_]

    def start(self, repo: str, target: Path, root: Path) -> Clone:
        """`target`, inside `root`, is checked by who calls; nothing may be there."""
        with self._lock:
            busy = [c for c in self._all.values() if c.state == "running"]
            same = next((c for c in busy if c.repo.lower() == repo.lower()), None)
            if same:
                return same
            if len(busy) >= AT_ONCE:
                raise ProjectError("cloning")
            if os.path.lexists(target) or any(c.target == target for c in busy):
                raise ProjectError("exists", name=target.name)
            clone = Clone(repo, target, root)
            self._all[clone.id] = clone
        threading.Thread(target=self._run, args=(clone,), daemon=True, name="project-clone").start()
        return clone

    def _run(self, clone: Clone) -> None:
        try:
            self._make(clone)
            if not clone.stopped:
                # Whole: only now does it have its name, and only if nobody took it meanwhile.
                if os.path.lexists(clone.target):
                    raise ProjectError("exists", name=clone.target.name)
                clone.large = _has_lfs(clone.making)
                chat_copies.move(clone.making, clone.target)
                clone.key = self._ready(clone)
        except (ProjectError, WorkbenchError) as exc:
            clone.why = exc
        except OSError as exc:
            _log.warning("A clone could not be put in its place (%s)", type(exc).__name__)
            clone.why = ProjectError("disk", 500)
        except Exception as exc:
            _log.exception("A clone stopped (%s)", type(exc).__name__)
            clone.why = ProjectError("git", 500)
        finally:
            _clear(clone.making)
            with clone.lock:
                clone.ended = time.monotonic()
                clone.state = "done" if clone.key else "cancelled" if clone.stopped == "cancelled" else "failed"
                if clone.stopped == "slow":
                    clone.why = ProjectError("slow", 504)

    def _make(self, clone: Clone) -> None:
        clone.making.parent.mkdir(exist_ok=True)
        args = ["git", *workbench.SAFE, "-c", "protocol.allow=never", "-c", f"protocol.{self.protocol}.allow=always", "-c", "credential.interactive=false",
                "-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=120", "clone", "--progress", "--no-recurse-submodules", "--template=",
                "--", f"https://github.com/{clone.repo}.git", str(clone.making)]
        env = {**agent_env(), **git_actions.login_env(), "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "GIT_LFS_SKIP_SMUDGE": "1", "LC_ALL": "C"}
        with clone.lock:
            if clone.stopped:
                return
            try:
                clone.proc = proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                                     cwd=clone.making.parent, env=env, **_GROUP, **_NO_WINDOW)
            except OSError as exc:
                raise ProjectError("no_git", 500) from exc
            attach_job(proc)
        timer = threading.Timer(CLONE_SECONDS, clone.stop, args=("slow",))
        timer.daemon = True
        timer.start()
        try:
            _listen(proc, clone.hear)
            code = proc.wait()
        finally:
            timer.cancel()
            close_job(proc)
        if code and not clone.stopped:
            _log.info("git clone exited with %s", code)
            text = "\n".join(clone.said)
            if re.search(r"Repository not found|not found$", text, re.IGNORECASE | re.MULTILINE):
                raise ProjectError("no_repo", 404)
            raise git_actions.refused(WorkbenchError("git", 502, text))

    def close_all(self) -> None:
        """Huo stops: none is left half made."""
        for clone in self.every():
            clone.stop("cancelled")
        until = time.monotonic() + 10
        while self.running() and time.monotonic() < until:
            time.sleep(.05)


def _listen(proc: subprocess.Popen[bytes], hear: Callable[[str], None]) -> None:
    """Git redraws its progress with "\\r", so a line ends there too."""
    assert proc.stderr is not None
    kept = b""
    with proc.stderr as pipe:
        while part := pipe.read1(4096):          # type: ignore[attr-defined]
            *lines, kept = re.split(rb"[\r\n]", kept + part)
            for line in lines:
                hear(line[:MAX_LINE].decode("utf-8", "replace"))
            kept = kept[-MAX_LINE:]
    hear(kept.decode("utf-8", "replace"))


def _has_lfs(folder: Path) -> bool:
    try:
        with open(folder / ".gitattributes", encoding="utf-8", errors="replace") as f:
            return "filter=lfs" in f.read(200_000)
    except OSError:                              # silent: it has none
        return False


def _clear(making: Path) -> None:
    """The unfinished one, and the folder of the unfinished ones when it was the last."""
    if not chat_copies.erase(making):
        _log.warning("Part of a clone that did not end is still on the disk; the next start tries again")
    try:
        making.parent.rmdir()
    except OSError:                              # silent: another one is being made, or it was never there
        pass


def sweep(roots: list[Path]) -> None:
    """At the start: what a stop in the middle left. Only folders with a name of ours, inside ours."""
    for root in roots:
        ours = root / MAKING
        if ours.is_symlink() or not ours.is_dir():
            continue
        for path in list(ours.iterdir()):
            if _ID.match(path.name):
                _clear(path)


# ------------------------------------------------------------------ a new one

def create(parent: Path, name: str) -> tuple[Path, str]:
    """An empty project with this name: (its folder, "" or why it has no first commit yet)."""
    folder = projects.slug(name)
    if not folder:
        raise ProjectError("name", 400)
    path = parent / folder
    try:
        path.mkdir()                             # it is nobody's until now, or this fails
    except FileExistsError as exc:
        raise ProjectError("exists", name=folder) from exc
    except OSError as exc:
        raise ProjectError("disk", 500) from exc
    try:
        (path / "README.md").write_text(f"# {projects.clean_name(name)}\n", encoding="utf-8", newline="\n")
        workbench.git(path, ["init", "-q", "-b", "main"])
    except (WorkbenchError, OSError) as exc:
        chat_copies.erase(path)
        raise ProjectError("no_git" if isinstance(exc, WorkbenchError) else "disk", 500) from exc
    try:
        git_actions.commit(path, ["README.md"], "First commit")
    except WorkbenchError as exc:
        return path, exc.key
    return path, ""


# ------------------------------------------------------------------ on GitHub

def _keys(names: list[str]) -> list[str]:
    return sorted({n for n in (one.strip("\n") for one in names) if n and workbench.secret(n)})


def standing(folder: Path) -> dict[str, Any]:
    """What publishing this folder would send, and what stops it (`why`, "" for nothing)."""
    out: dict[str, Any] = {"why": "", "branch": "", "commits": 0, "changed": False, "keys": [], "old_keys": []}
    if not workbench.is_repo(folder):
        return out | {"why": "plain"}
    state = git_actions.state(folder)
    out |= {"branch": state["branch"], "changed": state["changed"]}
    if state["origin"]:
        return out | {"why": "has_origin", "repo": state["repo"]}
    if state["stopped"] or not state["branch"]:
        return out | {"why": "stopped" if state["stopped"] else "detached"}
    if not workbench.head(folder):
        return out | {"why": "no_commit"}
    out["commits"] = int(workbench.git(folder, ["rev-list", "--count", "HEAD"], timeout=STANDING_SECONDS).strip())
    now = _keys(workbench.git(folder, ["ls-files", "-z"]).split("\0"))
    # Each merge against each of its parents, so a file that only a merge brought is seen too.
    ever = _keys(workbench.git(folder, ["-c", "log.showRoot=true", "log", "-m", "--format=", "--name-only", "--no-renames", "--diff-filter=AM", "-z", "HEAD", "--"],
                               timeout=STANDING_SECONDS).split("\0"))
    out |= {"keys": now, "old_keys": [n for n in ever if n not in now]}
    return out | ({"why": "keys"} if ever or now else {})


def send(actions: git_actions.Actions, folder: Path, repo: str) -> WorkbenchError | None:
    """Give the folder its address and push its branch there. What stopped the push comes back: the address stays,
    so the Git button of the panel can try again."""
    try:
        actions.alone(folder, "push", lambda: git_actions.write(folder, ["remote", "add", "origin", f"https://github.com/{repo}.git"]))
    except WorkbenchError as exc:
        return exc
    return actions.run(folder, repo.lower(), "push", paths=[], message="", branch=False, write_message=lambda *_: "",
                       open_pull=lambda _: {}).get("error")


# ------------------------------------------------------------------ up to date

def bring(actions: git_actions.Actions, folder: Path, key: str, busy: Callable[[], str | None], *, main_only: bool = False) -> int:
    """How many commits of GitHub's came. WorkbenchError with what is in the way: his changes, his commits, an agent
    at work or another branch than the main one (`main_only`). Everything is looked at again when Git's lock is held."""
    def free() -> dict[str, Any]:
        working = busy()
        if working is not None:
            raise WorkbenchError("at_work", 409, working)
        state = git_actions.state(folder)
        for wrong, why in ((not state["branch"], "detached"), (main_only and not state["is_main"], "not_main"), (state["changed"], "has_changes")):
            if wrong:
                raise WorkbenchError(why, 409)
        return state

    git_actions.check(folder, key, network=True)
    branch = free()["branch"]
    git_actions.fetch(folder, f"+refs/heads/{branch}:refs/remotes/origin/{branch}")

    def go() -> int:
        state = free()
        if state["branch"] != branch or not state["behind"]:
            return 0
        if state["ahead"]:
            raise WorkbenchError("ff_only", 409)
        git_actions.forward(folder, branch)
        return state["behind"]

    return actions.alone(folder, "pull", go)


class Following:
    """The projects that follow GitHub by themselves: at most one look at a time, off the minute's tick."""

    def __init__(self, bring: Callable[[dict[str, Any]], int]):
        self._bring, self._lock = bring, threading.Lock()
        self._next: dict[str, float] = {}
        self.last: dict[str, dict[str, Any]] = {}          # key -> {"at", "n", "why"}

    def note(self, key: str, n: int = 0, why: str = "", detail: str = "") -> None:
        self.last[key] = {"at": time.time(), "n": n, "why": why, "detail": detail}

    def tick(self, mine: list[dict[str, Any]]) -> threading.Thread | None:
        """`mine`: the folders that follow it. The next one whose turn it is goes in a thread of its own: a
        connection that hangs must not hold what else the minute does."""
        now = time.monotonic()
        due = next((f for f in mine if self._next.get(f["key"], 0.0) <= now), None)
        if due is None or not self._lock.acquire(blocking=False):
            return None
        self._next[due["key"]] = now + EVERY
        thread = threading.Thread(target=self._look, args=(due,), daemon=True, name="project-follow")
        thread.start()
        return thread

    def _look(self, folder: dict[str, Any]) -> None:
        key = folder["key"]
        try:
            self.note(key, self._bring(folder))
        except WorkbenchError as exc:
            self.note(key, why=exc.key, detail=exc.detail)
            if exc.key in ("login", "offline", "planted", "other_origin", "no_origin", "git"):
                self._next[key] = time.monotonic() + AFTER_FAILURE
            _log.info("A project was not brought up to date (%s)", exc.key)
        except Exception as exc:
            _log.warning("A project was not brought up to date (%s)", type(exc).__name__)
        finally:
            self._lock.release()


def check_prefix(folder: Path, prefix: str) -> None:
    """A beginning that git takes in a branch's name."""
    if prefix and workbench.is_repo(folder):
        try:
            branches.valid(folder, prefix + "x")
        except WorkbenchError as exc:
            raise ProjectError("prefix", 400) from exc
