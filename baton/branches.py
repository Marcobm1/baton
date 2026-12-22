"""HX-65: the branches and the commits of a folder, for the chat and its side panel.

T3 Code's branch picker: a list with a search, switch to another, make one, and the same list to
choose where a copy starts or what to compare with. An agent works in these folders, so:

- a name is what `git check-ref-format` takes, and goes to git behind `--` or `--end-of-options`;
  a branch of the list is always named in full (`refs/heads/...`), so a tag cannot pass for it;
- what would make git run something of the repository's (`git_actions.check`) stops a switch
  before it starts, as it stops a commit, and its hooks do not run;
- a switch never forces. Git refuses when a file that is not committed would be written over, and
  here one it ignores counts too (git alone replaces those without a word);
- commits that no branch holds, and a folder where an agent is working, keep it where it is;
- a branch is deleted only when the main one has all its commits, and only at the commit that was
  looked at.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import git_actions, workbench
from .chat_history import text_pattern
from .workbench import WorkbenchError, git
from .worktree import _remote_repo

LISTED = 100                 # branches shown before he searches
COUNTED = 20                 # of them, how many are counted against GitHub's: one git each
COMMITS = 100
SWITCH_SECONDS = 900.0       # a git stopped half way leaves half the files: only for one that hangs
SEARCHED = 20_000            # commits a search looks at
MAX_NAME = 200
HEADS, REMOTES = "refs/heads/", "refs/remotes/"
_SHA = re.compile(r"[0-9a-f]{7,64}\Z")
_NOT_A_FILE = re.compile(r'[<>"|]')           # Windows keeps a branch in a file of its name
_FIELDS = "%(refname)%00%(objectname)%00%(committerdate:unix)%00%(symref)%00%(worktreepath)"


# ------------------------------------------------------------------ names

def valid(folder: Path, name: Any) -> str:
    """A name for a branch, as git takes it. WorkbenchError "branch_name" otherwise."""
    name = str(name or "").strip()
    if not name or len(name) > MAX_NAME or name.upper() == "HEAD" or "\0" in name or _NOT_A_FILE.search(name):
        raise WorkbenchError("branch_name")
    # It answers with the name; "@{-1}" and the like come back as another one.
    if git(folder, ["check-ref-format", "--branch", name], ok=(0, 1, 128)).rstrip("\n") != name:
        raise WorkbenchError("branch_name")
    return name


def resolve(folder: Path, ref: Any) -> str:
    """The commit behind a branch of the list or a commit's id. WorkbenchError "no_branch"."""
    ref = str(ref or "")
    if not (_SHA.match(ref) or (ref.startswith((HEADS, REMOTES)) and len(ref) <= MAX_NAME + 100)) or "\0" in ref:
        raise WorkbenchError("no_branch", 404)
    try:
        if not _SHA.match(ref):
            git(folder, ["check-ref-format", ref])
        return git(folder, ["rev-parse", "--verify", "-q", "--end-of-options", ref + "^{commit}"]).strip()
    except WorkbenchError as exc:
        raise WorkbenchError("no_branch", 404) from exc


def short(ref: str) -> str:
    """As the page says it: `x`, `origin/x`, or the first letters of a commit's id."""
    return ref[:8] if _SHA.match(ref) else ref.removeprefix(HEADS).removeprefix(REMOTES)


def _own(ref: str) -> str:
    """The name a branch of GitHub's has here."""
    return ref.removeprefix(REMOTES).partition("/")[2]


def _ancestor(folder: Path, one: str, of: str) -> bool:
    return git(folder, ["merge-base", one, of], ok=(0, 1)).strip() == one


def free(folder: Path, name: str, start: str, apart: bool = False) -> None:
    """Refuse a new name another branch has: a push of the new one would go to it. The same name is
    fine for GitHub's own when it starts inside it, and for his too in a copy (`apart`)."""
    same = name.casefold()                        # one file for "Fix" and "fix" on Windows
    for line in git(folder, ["for-each-ref", "--format=%(refname) %(objectname)", HEADS, REMOTES]).splitlines():
        ref, _, sha = line.rpartition(" ")
        his = ref.startswith(HEADS)
        if (short(ref) if his else _own(ref)).casefold() == same and ((his and not apart) or not _ancestor(folder, start, sha)):
            raise WorkbenchError("branch_taken", 409)


# ------------------------------------------------------------------ the list

def _at(value: str) -> int:
    return int(value) if value.isdigit() else 0


def _all(folder: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], str, str]:
    """(his by name, GitHub's, the current one, the short name of the main one)."""
    if not workbench.is_repo(folder):
        raise WorkbenchError("no_git", 404)
    current, main = workbench.branch(folder), workbench.main_branch(folder)
    heads: dict[str, dict[str, Any]] = {}
    remotes: list[dict[str, Any]] = []
    for line in git(folder, ["for-each-ref", "--format=" + _FIELDS, HEADS, REMOTES]).splitlines():
        ref, sha, at, points, place = line.split("\0")
        if points:
            continue                              # origin/HEAD, which only says which one is the main
        name = short(ref)
        row = {"ref": ref, "name": name, "sha": sha, "at": _at(at), "remote": ref.startswith(REMOTES)}
        if row["remote"]:
            remotes.append({**row, "default": name == main})
        else:
            here = name == current
            heads[name] = {**row, "default": name == main.removeprefix("origin/"), "current": here, "held": bool(place) and not here}
    known = [one for one in (main, main.removeprefix("origin/")) if one and (one in heads or one == main)]
    joined = set(git(folder, ["for-each-ref", "--format=%(refname)", *(f"--merged={_full(one)}" for one in dict.fromkeys(known)),
                              HEADS]).splitlines()) if known else set()
    for row in heads.values():
        row["merged"] = row["ref"] in joined and not (row["current"] or row["default"] or row["held"])
    return heads, remotes, current, main


def _far(name: str, query: str) -> int:
    """How far a name is from what he wrote: that name, one with a part that starts so, or any other."""
    name = name.casefold().removeprefix("origin/")
    return 0 if not query or name == query else 1 if any(part.startswith(query) for part in name.split("/")) else 2


def every(folder: Path, query: str = "", limit: int = LISTED, both: bool = False) -> dict[str, Any]:
    """The branches: the current one, the main one, his by date, then those only GitHub has.
    With `both`, GitHub's version of one of his is a row too when it is another commit."""
    heads, remotes, current, main = _all(folder)
    theirs = {row["name"].removeprefix("origin/"): row["sha"] for row in remotes if row["name"].startswith("origin/")}
    rows = [*heads.values(), *(row for row in remotes if _own(row["ref"]) not in heads
                               or (both and heads[_own(row["ref"])]["sha"] != row["sha"]))]
    words = query.casefold().split()
    rows = [row for row in rows if all(word in row["name"].casefold() for word in words)]
    rows.sort(key=lambda row: (_far(row["name"], query.strip().casefold()), not row.get("current"), not row["default"], row["remote"], -row["at"], row["name"]))
    shown, counted = rows[:max(1, min(limit, 1000))], 0
    for row in (r for r in shown if not r["remote"]):
        # Against its namesake on GitHub, as the Git button counts, not against what it "tracks".
        there = theirs.get(row["name"])
        row["sent"], row["ahead"], row["behind"] = there is not None, 0, 0
        if there and there != row["sha"] and counted < COUNTED:
            counted += 1
            sides = git(folder, ["rev-list", "--left-right", "--count", f"{row['sha']}...{there}", "--"]).split()
            row["ahead"], row["behind"] = int(sides[0]), int(sides[1])
    sha = query.strip().lower()
    return {"current": current, "default": main.removeprefix("origin/"), "items": shown, "more": len(rows) - len(shown),
            "origin": bool(git(folder, ["config", "--get", "remote.origin.url"], ok=(0, 1)).strip()), "fetched": _fetched(folder),
            "here": "" if current else workbench.head(folder)[:8], "commit": _one(folder, sha) if _SHA.match(sha) else None}


def _full(name: str) -> str:
    """`main_branch()` answers with a short name."""
    return (REMOTES if name.startswith("origin/") else HEADS) + name


def _fetched(folder: Path) -> int:
    """When GitHub was last asked, or 0."""
    path = Path(git(folder, ["rev-parse", "--path-format=absolute", "--git-path", "FETCH_HEAD"]).strip())
    try:
        found = path.stat()
        return int(found.st_mtime) if found.st_size else 0        # one that failed leaves it empty
    except OSError:                               # silent: never asked, which 0 says
        return 0


# ------------------------------------------------------------------ switch, make, delete

def _loose(folder: Path) -> None:
    """Out of any branch, a commit is only where the folder is: leaving would lose sight of it."""
    if workbench.branch(folder) or not workbench.head(folder):
        return
    if int(git(folder, ["rev-list", "--count", "HEAD", "--not", "--branches", "--remotes", "--tags", "--"]).strip() or 0):
        raise WorkbenchError("loose", 409)


def _move(folder: Path, args: list[str], onto: str) -> int:
    """`git switch` that never writes over anything of his. How many changes came along."""
    try:
        git(folder, ["switch", "-q", "--no-guess", "--no-recurse-submodules", "--no-overwrite-ignore", *args, "--end-of-options", onto],
            timeout=SWITCH_SECONDS)
    except WorkbenchError as exc:
        if re.search("would be overwritten|before you switch", exc.detail):
            names = [line.strip() for line in exc.detail.splitlines() if line.startswith("\t")]
            raise WorkbenchError("in_the_way", 409, ", ".join(names[:4]) + ("…" if len(names) > 4 else "")) from exc
        if re.search("already (checked out|used by)", exc.detail):
            raise WorkbenchError("held", 409) from exc
        raise git_actions.refused(exc) from exc
    return len([r for r in workbench.status(folder, "--untracked-files=normal", "--no-renames").split("\0") if len(r) > 3])


def switch(folder: Path, ref: Any) -> dict[str, Any]:
    """To one of his branches, or to one of GitHub's, which gets a branch here that follows it."""
    at, ref = resolve(folder, ref), str(ref)
    if _SHA.match(ref):
        raise WorkbenchError("no_branch", 404)
    _loose(folder)
    name = short(ref)
    if ref.startswith(REMOTES):
        name = valid(folder, _own(ref))
        if not _exists(folder, HEADS + name):
            free(folder, name, at)
            return {"branch": name, "carried": _move(folder, [f"--create={name}", "--track"], ref)}
    return {"branch": name, "carried": _move(folder, [], name)}


def _exists(folder: Path, ref: str) -> bool:
    return bool(git(folder, ["for-each-ref", "--format=%(refname)", ref]).strip() == ref)


def create(folder: Path, name: Any, start: Any = "", go: bool = True) -> dict[str, Any]:
    """A branch from another one, from a commit, or from here. With `go` the folder moves to it."""
    name = valid(folder, name)
    at = resolve(folder, start) if start else workbench.head(folder)
    if not at:
        raise WorkbenchError("no_commit", 409)
    free(folder, name, at)
    if go:
        if at != workbench.head(folder):
            _loose(folder)
        return {"branch": name, "carried": _move(folder, [f"--create={name}", "--no-track"], at)}
    git_actions.write(folder, ["branch", "--no-track", "--", name, at])
    return {"branch": workbench.branch(folder), "carried": 0}


def delete(folder: Path, name: Any) -> dict[str, str]:
    """Only one whose commits are all in the main branch. Its commit comes back, to undo it."""
    name = valid(folder, name)
    row = _all(folder)[0].get(name)
    if row is None:
        raise WorkbenchError("no_branch", 404)
    if row["current"] or row["default"]:
        raise WorkbenchError("branch_in_use", 409)
    if row["held"]:
        raise WorkbenchError("held", 409)
    if not row["merged"]:
        raise WorkbenchError("not_merged", 409)
    git_actions.write(folder, ["update-ref", "-d", row["ref"], row["sha"]])       # nothing, if it moved since it was looked at
    git(folder, ["config", "--local", "--remove-section", "branch." + name], ok=(0, 1, 5, 128))
    return {"name": name, "sha": row["sha"]}


def act(actions: git_actions.Actions, folder: Path, action: str, *, ref: Any = "", name: Any = "", go: bool = True) -> dict[str, Any]:
    """One of the page's actions, alone in the folder and after the checks every write has."""
    steps: dict[str, Callable[[], dict[str, Any]]] = {
        "switch": lambda: switch(folder, ref), "create": lambda: create(folder, name, ref, go), "delete": lambda: delete(folder, name)}
    if action not in steps:
        raise WorkbenchError("path")
    return actions.alone(folder, "switch", steps[action])


# ------------------------------------------------------------------ commits

_LINE = "--format=%H%x00%an%x00%at%x00%s%x00%D"


def _names(decorations: str) -> list[str]:
    """The branches and tags that are at a commit, out of git's own words for them."""
    found = []
    for one in filter(None, decorations.split(", ")):
        one = one.removeprefix("HEAD -> ").removeprefix("tag: ")
        name = one.removeprefix("refs/tags/").removeprefix(HEADS).removeprefix(REMOTES)
        if one != "HEAD" and not name.endswith("/HEAD"):
            found.append(name)
    return found


def commits(folder: Path, ref: Any = "", query: str = "", skip: int = 0, limit: int = COMMITS) -> dict[str, Any]:
    """The latest commits of the folder's branch (or of `ref`), `limit` at a time. A search looks at
    the message, the author and the id of the last `SEARCHED`."""
    if not workbench.is_repo(folder):
        raise WorkbenchError("no_git", 404)
    start = resolve(folder, ref) if ref else workbench.head(folder)
    out: dict[str, Any] = {"branch": short(str(ref)) if ref else workbench.branch(folder), "items": [], "more": False}
    if not start:
        return out
    skip, limit, query = max(0, min(skip, 1_000_000)), max(1, min(limit, 500)), query.strip()
    how = ["log", "-z", _LINE + ("%x00%b" if query else ""), "--decorate=full",
           *(f"--decorate-refs={kind}" for kind in (HEADS, REMOTES, "refs/tags/"))]
    how += ["-n", str(SEARCHED)] if query else ["-n", str(limit + 1), f"--skip={skip}"]
    parts, wide = git(folder, [*how, start, "--"], timeout=60).split("\0"), 6 if query else 5
    rows = [parts[i:i + wide] for i in range(0, len(parts) - wide + 1, wide)]
    if query:
        pattern, low = text_pattern(query), query.lower()
        rows = [r for r in rows if r[0].startswith(low) or pattern.search(r[3]) or pattern.search(r[1]) or pattern.search(r[5])][skip:skip + limit + 1]
    out["more"] = len(rows) > limit
    out["items"] = [{"sha": r[0], "author": r[1], "at": _at(r[2]), "subject": r[3][:300], "names": _names(r[4])[:4]} for r in rows[:limit]]
    return out


def _one(folder: Path, sha: str) -> dict[str, Any] | None:
    try:
        full = resolve(folder, sha)
    except WorkbenchError:                        # silent: he is writing, or it is a name of letters a to f
        return None
    at, subject = git(folder, ["log", "-1", "--format=%at%x00%s", full, "--"]).rstrip("\n").split("\0", 1)
    return {"ref": full, "name": full[:8], "at": _at(at), "subject": subject[:300]}


def commit(folder: Path, sha: Any) -> dict[str, Any]:
    """One commit: who, when, all it says, and `base`, what it is compared with (its first parent)."""
    if not _SHA.match(str(sha or "")):
        raise WorkbenchError("no_branch", 404)
    full = resolve(folder, sha)
    parents, author, at, text = git(folder, ["log", "-1", "--format=%P%x00%an%x00%at%x00%B", full, "--"]).split("\0", 3)
    subject, _, body = text.strip().partition("\n")
    first = parents.split()
    sent = git(folder, ["for-each-ref", "--count=1", "--format=%(refname)", "--contains=" + full, REMOTES + "origin/"]).strip()
    repo = _remote_repo(git(folder, ["config", "--get", "remote.origin.url"], ok=(0, 1)).strip()) if sent else ""
    return {"sha": full, "author": author, "at": _at(at), "subject": subject[:1000], "body": body.strip()[:20_000],
            "merge": len(first) > 1, "url": f"https://github.com/{repo}/commit/{full}" if repo else "", "base": first[0] if first else workbench.EMPTY_TREE}


def against(folder: Path, ref: Any = "", *, exact: bool = False, committed: bool = False) -> tuple[str, str, str]:
    """(base, to, name) to compare the folder with a branch or a commit he chose, or with the main
    one. From where they parted, or with `exact` from the other as it is, so that what only the
    other has shows as missing here. With `committed`, what is not in a commit is left out."""
    here = workbench.head(folder)
    if not here:
        return workbench.EMPTY_TREE, "", ""
    if not ref:
        name = workbench.main_branch(folder)
        ref = _full(name) if name else here
    else:
        name = short(str(ref))
    there = resolve(folder, ref)
    base = there if exact else git(folder, ["merge-base", here, there], ok=(0, 1)).strip() or there
    return base, here if committed else "", name
