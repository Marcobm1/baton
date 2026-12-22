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
- HX-67: it can start from a pull request instead, on its branch, so what is pushed from the copy goes to it; a
  fork's comes on a branch of the copy's own. Opening it runs nothing of what it brings (`_from_pull`).
- A copy being made or deleted has another name on the disk (`.making`, `.gone`), so what is offered is
  always whole. `sweep()` clears what a stop in the middle left; it never touches a finished copy.
- HX-90: new copies can live in another folder he chose (`copy_place.py`); each one remembers its own. What may be
  deleted by itself, and what never is, is in `copy_rules.py`: there a copy is put `.aside` for the last look.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import stat
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import branches, db, git_actions, workbench, worktree

_log = logging.getLogger(__name__)

FOLDER = "copies"
PREFIX = "huo/"                 # how its branch begins, unless he chose another for the project (HX-68)
MAX_COPIES = 20
MAX_MB = 2000                   # of history: more would take minutes and fill the disk
CLONE_SECONDS = 600
ORIGIN_HEAD = "refs/remotes/origin/HEAD"
CAME = "refs/huo/came"          # the tags that came with the copy: their commits are his already
MAKING, GONE, ASIDE = ".making", ".gone", ".aside"
PLACE = "copies_place"           # HX-90: the folder he chose for the new ones, in the `meta` table
SHOWN = 4                       # names of ignored files said before deleting
_ID = re.compile(r"[0-9a-f]{8}\Z")
_REPO = re.compile(r"[\w.-]+/[\w.-]+\Z")
PULLED = "refs/huo/pull"        # the commit of the pull request it was opened for
# What an agent takes orders from, or runs, as soon as it starts in a folder.
_ORDERS = re.compile(r"(?:^|/)(?:\.(?:claude|codex|opencode|gemini|agents|cursor|mcp\.json|envrc)(?:/|$)|(?:claude|claude\.local|agents|agents\.override|gemini)\.md$"
                     r"|opencode\.jsonc?$)", re.IGNORECASE)
# His settings for this repository that travel. Only values: none makes git run anything.
_CARRIED = ("user.name", "user.email", "core.autocrlf", "core.eol", "core.longpaths")


class CopyError(Exception):
    """`key` names the message (`wb_err_copy_<key>`)."""

    def __init__(self, key: str, status: int = 409, **words: Any):
        super().__init__(key)
        self.key, self.status, self.words = key, status, words


def usual(data_dir: Path) -> Path:
    return Path(data_dir).resolve() / FOLDER


def chosen(data_dir: Path) -> str:
    """The folder he chose for the new ones, or "" for the usual one. It was checked when he chose it (`copy_place.check`)."""
    return db.meta_value(data_dir, PLACE) or ""


def folders(data_dir: Path) -> list[Path]:
    """Every folder that has copies, or will have: the usual one, where he had them before and where they go now."""
    with db.connect(data_dir) as conn:
        kept = [r["place"] for r in conn.execute("SELECT DISTINCT place FROM chat_copies WHERE place != '' ORDER BY place")]
    return list(dict.fromkeys([usual(data_dir), *(Path(one) for one in [*kept, chosen(data_dir)] if one)]))


def elsewhere(data_dir: Path) -> list[Path]:
    """The ones outside Huo's data, for whoever looks at that anyway."""
    return folders(data_dir)[1:] if (Path(data_dir) / "baton.sqlite3").is_file() else []


def is_link(path: Path) -> bool:
    """A symbolic link or a Windows junction: what is there is somewhere else."""
    try:
        info = os.lstat(path)
    except OSError:                          # silent: there is nothing
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def path_of(data_dir: Path, repo: str, id_: str, place: str = "") -> Path:
    """Always worked out from the id: no path comes from outside."""
    if not _REPO.match(repo) or not _ID.match(id_):
        raise CopyError("gone", 404)
    return (Path(place) if place else usual(data_dir)) / f"{repo.split('/')[1]}-{id_}"


def like_one(name: str) -> bool:
    """Whether a folder is called like a finished copy."""
    return bool(re.fullmatch(r"[\w.-]+-[0-9a-f]{8}", name))


def _row(data_dir: Path, row: Any) -> dict[str, Any]:
    return {"id": row["id"], "key": f"{row['repo']}@{row['id']}", "repo": row["repo"], "branch": row["branch"],
            "start": row["start"], "path": path_of(data_dir, row["repo"], row["id"], row["place"]), "created_at": row["created_at"],
            "pull": row["pull"], "fork": row["fork"]}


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


def branch_name(hint: str, id_: str, prefix: str = "") -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", hint.lower()) if not unicodedata.combining(c))
    words = re.findall(r"[a-z0-9]+", plain)
    slug = ""
    for word in words:
        if len(slug) + len(word) > 24:
            break
        slug += ("-" if slug else "") + word
    return f"{prefix or PREFIX}{slug + '-' if slug else ''}{id_[:4]}"


def _git(folder: Path, *args: str, timeout: float = 60, ok: tuple[int, ...] = (0,)) -> str:
    return workbench.git(folder, list(args), timeout=timeout, ok=ok, env={"GIT_LFS_SKIP_SMUDGE": "1"}).strip()


def _without_password(url: str) -> str:
    """A key written inside the address stays where it is: it is not copied to another file. A
    plain user name stays, since it says which of his accounts goes there."""
    found = re.match(r"(\w+://)([^/@]*)@", url)
    if found and (":" in found[2] or re.match(r"gh[a-z]_|github_pat_|glpat-|x-access-token|[\w-]{30,}", found[2])):
        return found[1] + url[found.end():]
    return url


def _of_pull(data_dir: Path, repo: str, pull: dict[str, Any]) -> dict[str, Any] | None:
    return next((c for c in every(data_dir) if c["repo"] == repo and c["pull"] == pull["number"]), None)


def _from_pull(target: Path, repo: str, pull: dict[str, Any], id_: str) -> tuple[str, str]:
    """HX-67: (the commit to start from, the branch) of a pull request, read from GitHub with his own login.

    Git runs nothing here: hooks are off in every command and the copy's config is only what `create` wrote. From
    a fork, the files that tell an agent what to do or to run (AGENTS.md, .claude/, opencode.json...) stay out of
    the disk when the fork changed them: a stranger wrote them, and an agent would obey them at its first message."""
    git_actions.check(target, repo, network=True)
    head, fork, theirs = pull["head"], pull["fork"], f"{PULLED}/{pull['number']}"
    main = git_actions.default_branch(target)
    # Its own branch while it is open and is his repository's; never one called like the main one.
    own = not fork and pull["open"] and head not in ("", main) and _git(target, "check-ref-format", "--branch", head, ok=(0, 1, 128)) == head
    refs = [f"+refs/pull/{pull['number']}/head:{theirs}", f"+refs/heads/{pull['base']}:refs/remotes/origin/{pull['base']}"]
    git_actions.fetch(target, *refs, *([f"+refs/heads/{head}:refs/remotes/origin/{head}"] if own else []))
    if fork:
        _leave_out(target, f"refs/remotes/origin/{pull['base']}", theirs)
    start = _git(target, "rev-parse", "--verify", (f"refs/remotes/origin/{head}" if own else theirs) + "^{commit}")
    return start, head if own else f"huo/pr-{pull['number']}-{id_[:4]}"


def _leave_out(target: Path, base: str, theirs: str) -> None:
    """With git's sparse checkout, so the branch is whole and `git status` stays clean."""
    before = _git(target, "merge-base", base, theirs, ok=(0, 1))
    changed = _git(target, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", "-z", before or workbench.EMPTY_TREE, theirs, "--")
    orders = [name for name in changed.split("\0") if _ORDERS.search(name)]
    if not orders:
        return
    # Written by hand: `git sparse-checkout` would add a second config file.
    listed = target / ".git" / "info" / "sparse-checkout"
    his = _git(target, "config", "--local", "--get", "core.sparseCheckout", ok=(0, 1)) == "true"          # `_patterns`
    lines = [*(listed.read_text(encoding="utf-8").splitlines() if his else ["/*"]), *("!/" + re.sub(r"([\\*?\[\] ])", r"\\\1", name).replace("\n", "?") for name in orders)]
    _git(target, "config", "--local", "core.sparseCheckout", "true")
    listed.parent.mkdir(exist_ok=True)
    listed.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")          # on Windows too: git reads a CR as part of the name


def _patterns(target: Path, lines: list[str]) -> None:
    """HX-90: only the files these patterns name are written to the disk (git's sparse checkout, one pattern a line). Before `_leave_out`, whose lines win."""
    _git(target, "config", "--local", "core.sparseCheckout", "true")
    listed = target / ".git" / "info" / "sparse-checkout"
    listed.parent.mkdir(exist_ok=True)
    listed.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def create(data_dir: Path, repo: str, source: Path, hint: str = "", start: str = "", name: str = "",
           pull: dict[str, Any] | None = None, prefix: str = "", *, sparse: list[str] | None = None,
           stop: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """`start` is a branch of `branches.every()` or a commit; without it, where his folder is. `pull`: {number, head, base, fork, open} of the pull request to open it on (HX-67). The one there is for it
    already is given again, with whatever he has in it. HX-90: `sparse` are the patterns of the files it has; `stop` is
    looked at between steps."""
    if pull and (there := _of_pull(data_dir, repo, pull)):
        return there
    if not _REPO.match(repo):
        raise CopyError("repo", 400)
    if len(every(data_dir)) >= MAX_COPIES:
        raise CopyError("many", n=MAX_COPIES)
    id_ = secrets.token_hex(4)
    place = chosen(data_dir)
    final, branch = path_of(data_dir, repo, id_, place), branch_name(hint, id_, prefix)
    target = final.with_name(final.name + MAKING)

    def go_on() -> None:
        if stop():
            raise CopyError("stopped")
    try:
        go_on()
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
        go_on()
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
        for setting in _CARRIED:
            value = _git(source, "config", "--local", "--get", setting, ok=(0, 1))
            if value:
                _git(target, "config", "--local", setting, value)
        if sparse:
            _patterns(target, sparse)
        if pull:
            start, branch = _from_pull(target, repo, pull, id_)
        go_on()
        # Only its own branch: a `main` here would be one more place where his could be wrong.
        _git(target, "checkout", "--quiet", "--detach", start, timeout=CLONE_SECONDS)
        for other in _git(target, "for-each-ref", "refs/heads", "--format=%(refname:lstrip=2)").splitlines():
            _git(target, "branch", "--quiet", "-D", "--", other)
        _git(target, "checkout", "--quiet", "--no-track", "-b", branch)
        if sparse and not any(line.startswith("H ") for line in _git(target, "ls-files", "-v").splitlines()):
            raise CopyError("sparse")
        go_on()
        move(target, final)
        with db.connect(data_dir) as conn:
            conn.execute("INSERT INTO chat_copies (id, repo, branch, start, created_at, pull, fork, place) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (id_, repo, branch, start, time.time(), pull["number"] if pull else 0, pull["fork"] if pull else "", place))
    except CopyError:
        erase(target)
        raise
    except (workbench.WorkbenchError, OSError) as exc:
        _log.warning("A copy of %s could not be made (%s)", repo, type(exc).__name__)
        erase(target)
        raise CopyError("git", 502) from exc
    return get(data_dir, f"{repo}@{id_}")


def call_it(data_dir: Path, copy: dict[str, Any], words: str, prefix: str = "") -> str:
    """HX-90: give its branch the name a model wrote, which comes some seconds after the copy is made. Only while nobody
    has used the first one: it is where the copy is, with no commit of its own, and GitHub has none called like it. The
    name it has then."""
    path, old, new = copy["path"], copy["branch"], branch_name(words, copy["id"], prefix)
    git = lambda *args: _git(path, *args, ok=(0, 1, 128))  # noqa: E731
    used = git("symbolic-ref", "--quiet", "HEAD") != f"refs/heads/{old}" or git("rev-parse", "HEAD") != copy["start"] \
        or git("config", "--local", "--get", f"branch.{old}.merge") or git("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{old}")
    if used or new == old or git("check-ref-format", "--branch", new) != new or git("rev-parse", "--verify", "--quiet", f"refs/heads/{new}"):
        return old
    _git(path, "branch", "-m", old, new)
    with db.connect(data_dir) as conn:
        conn.execute("UPDATE chat_copies SET branch = ? WHERE id = ?", (new, copy["id"]))
    return new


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
        move(copy["path"], gone)
    except OSError as exc:
        raise CopyError("busy") from exc
    drop(data_dir, copy, gone)


def drop(data_dir: Path, copy: dict[str, Any], gone: Path) -> None:
    """The end of one that has its last name already."""
    with db.connect(data_dir) as conn:
        conn.execute("DELETE FROM chat_copies WHERE id = ?", (copy["id"],))
    if not erase(gone):
        _log.warning("Part of a deleted copy is still on the disk; the next start tries again")


def move(path: Path, to: Path) -> None:
    """Give a folder its name, or another one. Windows refuses while a program that is ending, or its antivirus, has a file open."""
    for left in range(7, -1, -1):
        try:
            path.rename(to)
            return
        except OSError:
            if not left:
                raise
            time.sleep(.3)


def sweep(data_dir: Path) -> None:
    """At the start: what a stop in the middle of making or deleting a copy left. One that was put aside for its
    last look gets its name back."""
    for folder in folders(data_dir):
        try:
            inside = [] if is_link(folder) else list(folder.iterdir())
        except OSError:                      # silent: it has had none yet, or its disk is not connected
            continue
        for path in inside:
            if path.name.endswith((MAKING, GONE)) and _ID.match(path.stem[-8:]):
                erase(path)
            elif path.name.endswith(ASIDE) and not os.path.lexists(path.with_suffix("")):
                try:
                    move(path, path.with_suffix(""))
                except OSError as exc:
                    _log.warning("A copy put aside could not get its name back (%s): %s", type(exc).__name__, path.name)


def erase(path: Path) -> bool:
    """With another try for what Windows holds for a moment and for git's read-only objects."""
    if is_link(path):
        return False
    return not path.exists() or worktree.remove_worktree_fallback(path)
