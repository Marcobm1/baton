"""HX-39: a chat in a copy of its own, so two agents can change one repository at the same time.

T3 Code gives a thread its own git worktree. Huo makes a clone of his clone instead, under
`<data>/copies/`: a worktree keeps its history in the first folder, so git would not work in it
from the container where Confirm runs. A clone is whole by itself, and nothing done in it (a
reset, a deleted branch) can reach his folder.

- It starts from the commit his folder is on, in a branch of its own (`huo/...`). What he has not
  committed stays in his folder. Files are copied, never hard-linked.
- `origin` is GitHub's address, and `origin/*` what his clone knew of it, so Changes, the Git button
  and the agents' `git push` work as in his folder.
- Its key is `owner/repo@id`: `agents.repo_key` gives the repository back for whatever belongs to it
  (notes, checks, tasks).
- It goes when he deletes it. With changes that are in no other place, it says how many first.
"""

from __future__ import annotations

import logging
import re
import secrets
import time
import unicodedata
from pathlib import Path
from typing import Any

from . import db, workbench, worktree

_log = logging.getLogger(__name__)

FOLDER = "copies"
MAX_COPIES = 20
MAX_MB = 2000                   # of history: more would take minutes and fill the disk
CLONE_SECONDS = 600
ORIGIN_HEAD = "refs/remotes/origin/HEAD"
_ID = re.compile(r"[0-9a-f]{8}\Z")
_REPO = re.compile(r"[\w.-]+/[\w.-]+\Z")
# His settings for this repository that travel. Only values: none makes git run anything.
_CARRIED = ("user.name", "user.email", "core.autocrlf", "core.eol", "core.longpaths")


class CopyError(Exception):
    """`key` names the message (`wb_err_copy_<key>`)."""

    def __init__(self, key: str, status: int = 409, **words: Any):
        super().__init__(key)
        self.key, self.status, self.words = key, status, words


def path_of(data_dir: Path, repo: str, id_: str) -> Path:
    """Always worked out from the id: no path comes from outside."""
    if not _REPO.match(repo) or not _ID.match(id_):
        raise CopyError("gone", 404)
    return Path(data_dir).resolve() / FOLDER / f"{repo.split('/')[1]}-{id_}"


def _row(data_dir: Path, row: Any) -> dict[str, Any]:
    return {"id": row["id"], "key": f"{row['repo']}@{row['id']}", "repo": row["repo"], "branch": row["branch"],
            "start": row["start"], "path": path_of(data_dir, row["repo"], row["id"]), "created_at": row["created_at"]}


def every(data_dir: Path) -> list[dict[str, Any]]:
    """The copies whose folder is there, the latest first."""
    with db.connect(data_dir) as conn:
        rows = [_row(data_dir, r) for r in conn.execute("SELECT * FROM chat_copies ORDER BY created_at DESC")]
    return [r for r in rows if r["path"].is_dir()]


def get(data_dir: Path, key: str) -> dict[str, Any]:
    found = next((c for c in every(data_dir) if c["key"] == key), None)
    if found is None:
        raise CopyError("gone", 404)
    return found


def branch_name(hint: str, id_: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", hint.lower()) if not unicodedata.combining(c))
    words = re.findall(r"[a-z0-9]+", plain)
    slug = ""
    for word in words:
        if len(slug) + len(word) > 24:
            break
        slug += ("-" if slug else "") + word
    return f"huo/{slug + '-' if slug else ''}{id_[:4]}"


def _git(folder: Path, *args: str, timeout: float = 60, ok: tuple[int, ...] = (0,)) -> str:
    return workbench.git(folder, list(args), timeout=timeout, ok=ok, env={"GIT_LFS_SKIP_SMUDGE": "1"}).strip()


def _without_password(url: str) -> str:
    """A key written inside the address stays where it is: it is not copied to another file."""
    return re.sub(r"^(\w+://)[^/@]*:[^/@]*@", r"\1", url)


def create(data_dir: Path, repo: str, source: Path, hint: str = "") -> dict[str, Any]:
    if not _REPO.match(repo):
        raise CopyError("repo", 400)
    if len(every(data_dir)) >= MAX_COPIES:
        raise CopyError("many", n=MAX_COPIES)
    id_ = secrets.token_hex(4)
    target, branch = path_of(data_dir, repo, id_), branch_name(hint, id_)
    try:
        start = _git(source, "rev-parse", "--verify", "--quiet", "HEAD^{commit}", ok=(0, 1))
        if not start:
            raise CopyError("empty")
        sizes = dict(line.split(": ", 1) for line in _git(source, "count-objects", "-v").splitlines() if ": " in line)
        megabytes = (int(sizes.get("size", 0)) + int(sizes.get("size-pack", 0))) // 1024
        if megabytes > MAX_MB:
            raise CopyError("big", mb=megabytes)
        target.parent.mkdir(parents=True, exist_ok=True)
        _git(source, "clone", "--quiet", "--no-hardlinks", "--no-checkout", "--", str(source), str(target), timeout=CLONE_SECONDS)
        # What `clone` calls origin is his folder: put GitHub's branches, as he last saw them, in their place.
        # origin/HEAD, which says which one is the main branch, is a pointer and is written apart.
        _git(target, "symbolic-ref", "--delete", ORIGIN_HEAD, ok=(0, 1, 128))
        _git(target, "fetch", "--quiet", "--prune", "origin", "+refs/remotes/origin/*:refs/remotes/origin/*", "^" + ORIGIN_HEAD, timeout=CLONE_SECONDS)
        main = _git(source, "symbolic-ref", "--quiet", ORIGIN_HEAD, ok=(0, 1))
        if main.startswith("refs/remotes/origin/"):
            _git(target, "symbolic-ref", ORIGIN_HEAD, main)
        url = _git(source, "config", "--local", "--get", "remote.origin.url", ok=(0, 1))
        _git(target, "remote", *(("set-url", "origin", _without_password(url)) if url else ("remove", "origin")))
        for name in _CARRIED:
            value = _git(source, "config", "--local", "--get", name, ok=(0, 1))
            if value:
                _git(target, "config", "--local", name, value)
        _git(target, "checkout", "--quiet", "--no-track", "-b", branch, start, timeout=CLONE_SECONDS)
        # Only its own branch: a `main` here would be one more place where his could be wrong.
        for other in _git(target, "for-each-ref", "refs/heads", "--format=%(refname:short)").splitlines():
            if other != branch:
                _git(target, "branch", "--quiet", "-D", "--", other)
        with db.connect(data_dir) as conn:
            conn.execute("INSERT INTO chat_copies (id, repo, branch, start, created_at) VALUES (?, ?, ?, ?, ?)", (id_, repo, branch, start, time.time()))
    except (workbench.WorkbenchError, OSError) as exc:
        _log.warning("A copy of %s could not be made (%s)", repo, type(exc).__name__)
        _erase(target)
        raise CopyError("git", 502, why=str(getattr(exc, "detail", "") or exc)[-300:]) from exc
    return get(data_dir, f"{repo}@{id_}")


def only_here(copy: dict[str, Any]) -> dict[str, int]:
    """What would be lost: files not committed, and commits (a stash is one) that neither GitHub
    nor his folder has. `refs/huo` are Huo's own pictures of each turn and do not count; tags came
    with the copy."""
    path = copy["path"]
    files = [line for line in _git(path, "status", "--porcelain", "--untracked-files=all").splitlines() if line]
    commits = _git(path, "rev-list", "--count", "HEAD", "--branches", "--glob=refs/stas[h]",
                   "--not", "--remotes", copy["start"])
    return {"files": len(files), "commits": int(commits)}


def check(data_dir: Path, key: str, *, sure: bool = False) -> None:
    """Refuse a copy that is gone, or that holds work found nowhere else unless he is `sure`."""
    copy = get(data_dir, key)
    if sure:
        return
    try:
        left = only_here(copy)
    except (workbench.WorkbenchError, ValueError) as exc:
        raise CopyError("unread") from exc              # git cannot say: he has to
    if left["files"] or left["commits"]:
        raise CopyError("work", **left)


def remove(data_dir: Path, key: str) -> None:
    copy = get(data_dir, key)
    if not _erase(copy["path"]):
        raise CopyError("busy")
    with db.connect(data_dir) as conn:
        conn.execute("DELETE FROM chat_copies WHERE id = ?", (copy["id"],))


def _erase(path: Path) -> bool:
    """With another try for what Windows holds for a moment and for git's read-only objects."""
    if path.is_symlink():
        return False
    return not path.exists() or worktree.remove_worktree_fallback(path)
