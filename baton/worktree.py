"""Local clone discovery, Git helpers, and worktree lifecycle management."""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable, Iterator

import psutil

from . import db
from .git_lock import GitLockError, is_lock_error, run_locked
from .ping import _NO_WINDOW

if TYPE_CHECKING:
    from .task_store import Task, TaskStore


def _remote_repo(url: str) -> str:
    m = re.search(r"github\.com[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?/?$", url.strip())
    return m.group(1).lower() if m else ""


def _origin_url_from_git_config(repo_dir: Path) -> str:
    """Read `[remote "origin"]` url directly from `.git/config` when present."""
    cfg = repo_dir / ".git" / "config"
    if not cfg.is_file():
        return ""
    try:
        in_origin = False
        with cfg.open(encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith(("#", ";")):
                    continue
                if line.startswith("["):
                    in_origin = line.lower() == '[remote "origin"]'
                    continue
                if in_origin and "=" in line:
                    k, v = line.split("=", 1)
                    if k.strip().lower() == "url":
                        return v.strip()
    except OSError:
        return ""
    return ""


class LocalRepos:
    """Maps owner/name -> the folder of its clone on this computer."""

    def __init__(self, root: str, overrides: str):
        self.root = Path(root) if root else None
        self.overrides: dict[str, Path] = {}
        for part in overrides.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                self.overrides[k.strip().lower()] = Path(v.strip())
        self._cache: tuple[float, dict[str, Path]] | None = None
        self._forgot = 0
        self.added: Callable[[], dict[str, Path]] = dict       # HX-68: the ones he added from the page (`projects.clones`)

    def forget(self) -> None:
        """HX-68: look at the folder again: a clone has just come, or got its address."""
        self._forgot += 1
        self._cache = None

    def _parse_remote(self, url: str) -> str:
        return _remote_repo(url)

    def _scan(self) -> dict[str, Path]:
        found: dict[str, list[Path]] = {}
        if self.root and self.root.is_dir():
            for d in self.root.iterdir():
                if not (d / ".git").exists():
                    continue
                url = _origin_url_from_git_config(d)
                if not url:
                    try:
                        url = subprocess.run(["git", "-C", str(d), "remote", "get-url", "origin"],
                                             capture_output=True, text=True, timeout=10,
                                             **_NO_WINDOW).stdout
                    except (OSError, subprocess.SubprocessError):
                        continue
                repo = self._parse_remote(url)
                if repo:
                    found.setdefault(repo, []).append(d)
        result = {}
        for repo, dirs in found.items():
            name = repo.split("/")[1]
            exact = [d for d in dirs if d.name.lower() == name]
            # Prefer the folder named like the repo; otherwise the shortest name
            # (e.g. "Mamporro-git" over "Mamporro-respaldo-u2").
            result[repo] = (exact or sorted(dirs, key=lambda d: len(d.name)))[0]
        return result

    def get(self, repo: str) -> Path | None:
        repo = repo.lower()
        return self.all().get(repo)

    def all(self) -> dict[str, Path]:
        """Every local clone Baton knows: owner/repo (lower case) -> folder."""
        cache = self._cache
        if not cache or time.time() - cache[0] > 300:
            before = self._forgot
            cache = (time.time(), self._scan())
            if before == self._forgot:          # HX-92: one that was looking when a clone came did not see it, and is not kept
                self._cache = cache
        return {**cache[1], **self.added(), **self.overrides}


def git_run(cwd: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300, **_NO_WINDOW)
    if r.returncode:
        message = f"git {' '.join(args[:2])} failed: {r.stderr.strip()[:300]}"
        if is_lock_error(r.stderr):
            raise GitLockError(message)
        if check:
            raise RuntimeError(message)
    return r.stdout.strip()


# What git ignores and a tool makes again. Anything else it ignores (a .env, a result) is only there.
AGAIN = frozenset({"node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".turbo", ".parcel-cache"})

# HX-90: why a worktree is kept, as the page says it (`cr_<key>`).
REASONS = {
    "the configured clone itself": "outside",
    "not a linked Git worktree at the expected path": "outside",
    "the worktree path changed during the check": "outside",
    "checked out on a different branch": "other_branch",
    "the checkout does not match the registered branch": "other_branch",
    "locked or marked prunable by Git": "locked",
    "not registered with this repository": "unread",
    "contains changes, untracked files, or ignored files": "some_changes",
    "has files that Git was told not to look at": "some_hidden",
    "a stash belongs to its branch, or may belong to it": "stash",
    "HEAD is not known to be published on origin": "some_commits",
    "Git left the folder in place": "busy",
    "its pull request is being followed": "pull",
    "a chat works in it": "chat",
    "a program works in it": "program",
    "local clone not configured": "no_clone",
    "the configured clone is in a work folder": "outside",
}


def made_again(name: str) -> bool:
    """Whether an ignored file or folder comes back by itself: `npm install`, a cache."""
    parts = name.strip("/").split("/")
    return bool(AGAIN & set(parts)) or any(part.endswith(".egg-info") for part in parts)


def somebody_in(path: Path) -> bool:
    """A program works in that folder: his own terminal or editor, which Huo did not open."""
    here = os.path.normcase(os.path.realpath(path))
    for proc in psutil.process_iter():
        try:
            cwd = os.path.normcase(proc.cwd() or "")
        except (psutil.Error, OSError):         # silent: somebody else's program, which does not say
            continue
        if cwd == here or cwd.startswith(here + os.sep):
            return True
    return False


def stashed(repo_dir: Path, branch: str, git: Callable[..., str]) -> bool:
    """Whether a stash belongs to a branch. All the worktrees of a clone share their stashes, and each only says in its
    message where it was made: one that names another branch that exists is of that one, and any other may be of this."""
    if not git(repo_dir, "for-each-ref", "--format=%(refname)", "refs/stash"):
        return False
    said = [line for line in git(repo_dir, "stash", "list", "--format=%gs").splitlines() if line.strip()]
    others = set(git(repo_dir, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads").splitlines()) - {branch}
    names = [found[1] if (found := re.match(r"(?:WIP on|On) ([^:]+): ", line)) else "" for line in said]
    return not names or any(name not in others for name in names)


def task_worktree_path(data_dir: Path, task: Task) -> Path | None:
    """Derive the path even for old records that cleared it before removal."""
    if (task.where != "local" or task.branch != f"baton/{task.id}"
            or not re.fullmatch(r"[\w.-]+/[\w.-]+", task.repo)
            or not re.fullmatch(r"[\w-]+", task.id)):
        return None
    root = data_dir.resolve() / "worktrees"
    path = root / f"{task.repo.split('/')[1]}-{task.id}"
    if path.resolve() != path or (task.worktree and Path(task.worktree).resolve() != path):
        return None
    return path


def remove_clean_worktree(
    repo_dir: Path, wt: Path, branch: str, *, preview: bool = False, git: Callable[..., str] = git_run,
    require_published: bool = False,
) -> str:
    """Leave a reason when kept, or return an empty string on success."""
    def remove() -> str:
        if repo_dir.resolve() == wt:
            return "the configured clone itself"
        if wt.resolve() != wt or not (wt / ".git").is_file() or (wt / ".git").is_symlink():
            return "not a linked Git worktree at the expected path"
        for entry in git(repo_dir, "worktree", "list", "--porcelain", "-z").split("\0\0"):
            path, *fields = entry.split("\0")
            if not path.startswith("worktree ") or Path(path[len("worktree "):]) != wt:
                continue
            if f"branch refs/heads/{branch}" not in fields:
                return "checked out on a different branch"
            if any(field.split(" ", 1)[0] in ("locked", "prunable") for field in fields):
                return "locked or marked prunable by Git"
            break
        else:
            return "not registered with this repository"
        if git(wt, "symbolic-ref", "HEAD") != f"refs/heads/{branch}":
            return "the checkout does not match the registered branch"
        left = git(wt, "--no-optional-locks", "status", "--porcelain", "--untracked-files=all", "--ignored", "--ignore-submodules=none", "-z")
        if any(one and not (one.startswith("!! ") and made_again(one[3:])) for one in left.split("\0")):
            return "contains changes, untracked files, or ignored files"
        if any(line[:1].islower() or line[:1] == "S" for line in git(wt, "ls-files", "-v").splitlines()):
            return "has files that Git was told not to look at"
        if stashed(repo_dir, branch, git):
            return "a stash belongs to its branch, or may belong to it"
        # A local branch alone only protects commits until somebody deletes it.
        # Use the clone's record of origin so maintenance needs no network or credentials.
        if require_published and not git(wt, "for-each-ref", "--count=1", "--format=%(refname)",
                                         "--contains=HEAD", "refs/remotes/origin/"):
            return "HEAD is not known to be published on origin"
        if somebody_in(wt):
            return "a program works in it"
        if not preview:
            if wt.resolve() != wt:
                return "the worktree path changed during the check"
            git(repo_dir, "worktree", "remove", str(wt))
            if wt.exists():
                return "Git left the folder in place"
        return ""

    return run_locked(repo_dir, remove)


def prune_task_worktrees(
    store: TaskStore, repos: LocalRepos, *, apply: bool = False,
    finished_before: float | None = None, work_folders: Iterable[Path] = (),
    on_candidate: Callable[[Path], None] | None = None, in_use: Callable[[Task, Path], str] = lambda task, wt: "",
) -> Iterator[tuple[str, str]]:
    """Yield the result for each existing worktree belonging to a finished local task. `in_use` gives a reason
    to keep one that only the server knows."""
    folders = {folder.expanduser().resolve() for folder in work_folders}
    tasks = store.all()
    active = [task for task in tasks if task.status in ("running", "queued")]
    active_paths = {Path(task.worktree).resolve() for task in active if task.worktree}
    followup_branches = {(task.repo.casefold(), task.start_from) for task in active if task.start_from}
    for task in tasks:
        if not task.finished or (finished_before is not None
                                 and (not task.finished_at or task.finished_at > finished_before)):
            continue
        try:
            wt = task_worktree_path(store.dir, task)
            if wt is None or any(wt.is_relative_to(folder) or folder.is_relative_to(wt) for folder in folders):
                continue
            if wt in active_paths or (task.repo.casefold(), task.branch) in followup_branches or not wt.is_dir():
                continue
            repo = repos.get(task.repo)
            if not repo:
                reason = "local clone not configured"
            elif any(repo.resolve().is_relative_to(folder) for folder in folders):
                reason = "the configured clone is in a work folder"
            else:
                reason = _followed(store.dir, task) or in_use(task, wt) or remove_clean_worktree(repo, wt, task.branch, preview=not apply, require_published=True)
        except (OSError, RuntimeError, subprocess.SubprocessError, sqlite3.Error) as exc:
            yield task.id, f"Kept ({type(exc).__name__}): Git or the worktree could not be checked or removed"
            continue
        if reason:
            yield task.id, f"Kept: {reason}"
        elif apply:
            store.clear_worktree(task)
            yield task.id, "Removed"
        else:
            if on_candidate is not None:
                on_candidate(wt)
            yield task.id, "Would remove"


def _followed(data_dir: Path, task: Task) -> str:
    """Read just before each one: he can start to follow a pull request while the others are cleaned."""
    number = re.search(r"/pull/(\d+)(?:\D|\Z)", task.pr_url or "")
    if not number:
        return ""
    with db.connect(data_dir) as conn:
        found = conn.execute("SELECT 1 FROM pull_watches WHERE LOWER(repo) = LOWER(?) AND number = ? LIMIT 1", (task.repo, int(number[1]))).fetchone()
    return "its pull request is being followed" if found else ""


def parse_numstat(output: str, max_paths: int = 50) -> dict | None:
    """Parse `git diff --cached --numstat` into summary counts and per-file entries."""
    files = 0
    insertions = 0
    deletions = 0
    paths: list[dict] = []
    for raw in (output or "").splitlines():
        parts = raw.split("\t", 2)
        if len(parts) != 3:
            continue
        ins_s, del_s, path = parts
        path = path.strip()
        if not path:
            continue
        files += 1
        binary = ins_s == "-" or del_s == "-"
        ins = 0 if binary else int(ins_s) if ins_s.isdigit() else 0
        dels = 0 if binary else int(del_s) if del_s.isdigit() else 0
        insertions += ins
        deletions += dels
        if len(paths) < max_paths:
            paths.append({"path": path, "ins": ins, "del": dels, "binary": binary})
    if not files:
        return None
    return {
        "files": files,
        "insertions": insertions,
        "deletions": deletions,
        "paths": paths,
    }


def branch_published(repo_dir: Path, branch: str) -> bool | None:
    """True if the branch exists on origin, False if not, None if unknown."""
    try:
        r = subprocess.run(["git", "-C", str(repo_dir), "ls-remote", "--exit-code", "--heads",
                            "origin", f"refs/heads/{branch}"], capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL, **_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode == 0:
        return True
    return False if r.returncode == 2 else None  # 2 = "no matching ref"


def remove_worktree_fallback(wt: Path, *, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Remove a worktree directory directly when `git worktree remove` hits locks or read-only files."""
    def _clear_readonly(func, path, _exc):
        try:
            info = os.lstat(path)
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return                       # chmod would change what it points at, which is somewhere else
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            func(path)
        except OSError:
            pass

    for _ in range(6):
        if sys.version_info >= (3, 12):
            shutil.rmtree(wt, onexc=_clear_readonly)
        else:
            shutil.rmtree(wt, onerror=_clear_readonly)
        if not wt.exists():
            return True
        sleep(0.5)
    return not wt.exists()


def discard_worktree(
    task,
    repo_dir: Path | None,
    wt: Path | None,
    *,
    write_git: Callable[..., str],
    check_published: Callable[[Path, str], bool | None] = branch_published,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """After a cancel: drop the worktree and the local branch, unless the
    branch is on GitHub. Returns what happened, for the task's message."""
    if not repo_dir or not wt:
        return "Nothing had been created yet."
    published = check_published(repo_dir, task.branch)
    if published is not False:
        why = "is on GitHub" if published else "could not be checked on GitHub"
        return f"The branch {task.branch} {why}, so the local branch was kept."
    # Windows may keep files of the killed processes open for a moment.
    for _ in range(10):
        write_git(task, repo_dir, "worktree", "remove", "--force", str(wt), check=False)
        if not wt.exists():
            break
        sleep(0.5)
    if wt.exists():
        remove_worktree_fallback(wt, sleep=sleep)
    if wt.exists():
        return f"The worktree could not be removed; delete it by hand: {wt}"
    write_git(task, repo_dir, "worktree", "prune", check=False)
    write_git(task, repo_dir, "branch", "-D", task.branch, check=False)
    task.worktree = ""
    return "Nothing was committed or pushed; the worktree and the local branch were removed."
