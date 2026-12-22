"""HX-39: a chat in a copy of its own, so two agents can change one repository at the same time.

T3 Code gives a thread its own git worktree. Huo makes a clone of his clone instead, under
`<data>/copies/`: a worktree keeps its history in the first folder, so git would not work in it
from the container where Confirm runs. A clone is whole by itself, and nothing done in it (a
reset, a deleted branch) can reach his folder.

- It starts from the commit his folder is on, or from the branch he picks (HX-65), in a branch of its
  own (`huo/...`, or the name he gives). What he has not committed stays in his folder. Files are copied, never hard-linked.
- `origin` is GitHub's address, and `origin/*` what his clone knew of it, so Changes, the Git button
  and the agents' `git push` work as in his folder.
- Its key is `owner/repo@id`: `agents.repo_key` gives the repository back for whatever belongs to it
  (notes, checks, tasks).
- It goes when he deletes it. With work that is in no other place, it says what first.
- A copy being made or deleted has another name on the disk (`.making`, `.gone`), so what is offered is
  always whole. `sweep()` clears what a stop in the middle left; it never touches a finished copy.
"""

from __future__ import annotations

import logging
import re
import secrets
import time
import unicodedata
from pathlib import Path
from typing import Any

from . import branches, db, workbench, worktree

_log = logging.getLogger(__name__)

FOLDER = "copies"
MAX_COPIES = 20
MAX_MB = 2000                   # of history: more would take minutes and fill the disk
CLONE_SECONDS = 600
ORIGIN_HEAD = "refs/remotes/origin/HEAD"
CAME = "refs/huo/came"          # the tags that came with the copy: their commits are his already
MAKING, GONE = ".making", ".gone"
SHOWN = 4                       # names of ignored files said before deleting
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
    """A key written inside the address stays where it is: it is not copied to another file. A
    plain user name stays, since it says which of his accounts goes there."""
    found = re.match(r"(\w+://)([^/@]*)@", url)
    if found and (":" in found[2] or re.match(r"gh[a-z]_|github_pat_|glpat-|x-access-token|[\w-]{30,}", found[2])):
        return found[1] + url[found.end():]
    return url


def create(data_dir: Path, repo: str, source: Path, hint: str = "", start: str = "", name: str = "") -> dict[str, Any]:
    """`start` is a branch of `branches.every()` or a commit; without it, where his folder is."""
    if not _REPO.match(repo):
        raise CopyError("repo", 400)
    if len(every(data_dir)) >= MAX_COPIES:
        raise CopyError("many", n=MAX_COPIES)
    id_ = secrets.token_hex(4)
    final, branch = path_of(data_dir, repo, id_), branch_name(hint, id_)
    target = final.with_name(final.name + MAKING)
    try:
        try:
            start = branches.resolve(source, start) if start else workbench.head(source)
            if start and name:
                branch = branches.valid(source, name)
                branches.free(source, branch, start, apart=True)
        except workbench.WorkbenchError as exc:
            if exc.key not in ("no_branch", "branch_name", "branch_taken"):
                raise
            raise CopyError(exc.key, exc.status) from exc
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
        _git(target, "fetch", "--quiet", "--prune", "origin", "+refs/remotes/origin/*:refs/remotes/origin/*", "^" + ORIGIN_HEAD,
             f"+refs/tags/*:{CAME}/*", timeout=CLONE_SECONDS)
        main = _git(source, "symbolic-ref", "--quiet", ORIGIN_HEAD, ok=(0, 1))
        if main.startswith("refs/remotes/origin/"):
            _git(target, "symbolic-ref", ORIGIN_HEAD, main)
        url = _git(source, "config", "--local", "--get", "remote.origin.url", ok=(0, 1))
        _git(target, "remote", *(("set-url", "origin", _without_password(url)) if url else ("remove", "origin")))
        for name in _CARRIED:
            value = _git(source, "config", "--local", "--get", name, ok=(0, 1))
            if value:
                _git(target, "config", "--local", name, value)
        # Only its own branch: a `main` here would be one more place where his could be wrong.
        _git(target, "checkout", "--quiet", "--detach", start, timeout=CLONE_SECONDS)
        for other in _git(target, "for-each-ref", "refs/heads", "--format=%(refname:lstrip=2)").splitlines():
            _git(target, "branch", "--quiet", "-D", "--", other)
        _git(target, "checkout", "--quiet", "--no-track", "-b", branch)
        _rename(target, final)
        with db.connect(data_dir) as conn:
            conn.execute("INSERT INTO chat_copies (id, repo, branch, start, created_at) VALUES (?, ?, ?, ?, ?)", (id_, repo, branch, start, time.time()))
    except (workbench.WorkbenchError, OSError) as exc:
        _log.warning("A copy of %s could not be made (%s)", repo, type(exc).__name__)
        _erase(target)
        raise CopyError("git", 502) from exc
    return get(data_dir, f"{repo}@{id_}")


def only_here(copy: dict[str, Any]) -> dict[str, Any]:
    """What would be lost: files not committed; commits that neither GitHub nor his folder had (a
    stash, a tag and another worktree's count, Huo's own pictures of each turn do not); and files
    git ignores, which only something in the copy can have made (dependencies are left out)."""
    path = copy["path"]
    records = [r for r in workbench.status(path, "--untracked-files=normal", "--ignored", "--no-renames").split("\0") if len(r) > 3]
    ignored = [r[3:] for r in records if r.startswith("!!") and not workbench.SKIP_DIRS & set(r[3:].strip("/").split("/"))]
    commits = _git(path, "rev-list", "--count", "--exclude=refs/huo/*", "--all", "--not", "--remotes", f"--glob={CAME}", copy["start"])
    return {"files": sum(not r.startswith("!!") for r in records), "commits": int(commits), "ignored": sorted(ignored)}


def check(data_dir: Path, key: str) -> None:
    """Refuse a copy that is gone, or that holds work found nowhere else."""
    copy = get(data_dir, key)
    try:
        left = only_here(copy)
    except (workbench.WorkbenchError, ValueError) as exc:
        raise CopyError("unread") from exc              # git cannot say: he has to
    if any(left.values()):
        raise CopyError("work", **left)


def remove(data_dir: Path, key: str) -> None:
    """All of it or nothing: a folder with a file open keeps its name on Windows, and stays whole."""
    copy = get(data_dir, key)
    gone = copy["path"].with_name(copy["path"].name + GONE)
    try:
        _rename(copy["path"], gone)
    except OSError as exc:
        raise CopyError("busy") from exc
    with db.connect(data_dir) as conn:
        conn.execute("DELETE FROM chat_copies WHERE id = ?", (copy["id"],))
    if not _erase(gone):
        _log.warning("Part of a deleted copy is still on the disk; the next start tries again")


def _rename(path: Path, to: Path) -> None:
    """Windows refuses while a program that is ending, or its antivirus, has a file open."""
    for left in range(7, -1, -1):
        try:
            path.rename(to)
            return
        except OSError:
            if not left:
                raise
            time.sleep(.3)


def sweep(data_dir: Path) -> None:
    """At the start: what a stop in the middle of making or deleting a copy left."""
    folder = Path(data_dir) / FOLDER
    for path in folder.iterdir() if folder.is_dir() else ():
        if path.name.endswith((MAKING, GONE)):
            _erase(path)


def _erase(path: Path) -> bool:
    """With another try for what Windows holds for a moment and for git's read-only objects."""
    if path.is_symlink():
        return False
    return not path.exists() or worktree.remove_worktree_fallback(path)
