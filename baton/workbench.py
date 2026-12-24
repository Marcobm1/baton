"""HX-20: what the chat's side panel reads from the conversation's folder.

The panel shows two things beside the conversation: the changes in its folder and its files.
Everything here only reads, runs on the owner's computer and answers to his session alone.

- **Changes**: git tells which files differ and one file's patch is read when it is opened.
  Scopes: `working` (not committed yet, new files included) and `branch` (everything since the
  branch left the main one). Other scopes give their own base (`base=`): one turn, HX-22.
- **Files**: one directory at a time, a search by name and one file's text.

Two things a folder an agent writes in must never do to the computer that reads it:

- **Run something.** Git executes commands named in a repository's own config (a file monitor,
  an external diff, a text converter, a filter). `git()` switches off the ones with one name.
  A filter has any name, and git runs it to compare a file: what reads the files themselves goes
  through `apart()`, which leaves the repository's config out (GN-234). `planted()` names what is
  there, for the callers that write (HX-21, HX-22).
- **Lead outside.** `inside()` resolves links and junctions and refuses a path that ends out of
  the folder. Files that hold keys by their name are listed but never opened.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from . import live_changes
from .folder_changes import SKIP_DIRS
from .ping import _NO_WINDOW, agent_env
from .pr_patch import beside_code

log = logging.getLogger(__name__)

GIT_TIMEOUT = 20.0
MAX_FILES = 400              # changed files listed; the counts are always complete
MAX_ROWS = 3000              # lines of one patch
MAX_TEXT = 400_000           # bytes of a file the page shows
MAX_ENTRIES = 1000           # of one directory
MAX_NAMES = 40_000           # names a search looks at
WALK_SECONDS = 2.5           # a folder without git is walked for this long at most
NAMES_FRESH = 10.0
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
          ".webp": "image/webp"}
MAX_IMAGE = 8_000_000

# GN-236: since git 2.54 a hook can also be a line of the config (`hook.<name>.command`), and
# `core.hooksPath` does not reach those. A later git has this switch for each event; for 2.54 there is
# `PLANTED`. Not pre-push: agent-guard's is one, and Huo's push passes through it.
EVENTS = ("reference-transaction", "post-index-change", "pre-commit", "prepare-commit-msg", "commit-msg", "post-commit",
          "pre-merge-commit", "post-merge", "post-checkout", "post-rewrite", "pre-auto-gc")
# Never executed: the owner did not write this repository's config, nor the hooks in it (even
# storing a name runs one).
SAFE = ["-c", "core.fsmonitor=false", "-c", "core.quotepath=off", "-c", "core.pager=cat",
        "-c", "diff.external=", "-c", "diff.trustExitCode=false", "-c", "log.showSignature=false",
        "-c", "core.hooksPath=/dev/null", *(part for event in EVENTS for part in ("-c", f"hook.{event}.enabled=false"))]
# Keys that make git run a command while it adds, commits, checks out or pushes.
PLANTED = re.compile(
    r"^(filter\..*\.(clean|smudge|process)|core\.(fsmonitor|hookspath|sshcommand|gitproxy|editor|askpass|worktree)"
    r"|include\.path|includeif\..*|diff\.(external|.*\.(command|textconv))|merge\..*\.driver|credential\..*|gpg\..*program"
    r"|hook\..*\.(command|event)|gc\.recentobjectshook|gpg\.ssh\.defaultkeycommand"
    r"|gpg\.program|remote\..*\.(uploadpack|receivepack|proxy)|url\..*|alias\..*|sequence\.editor|protocol\..*"
    r"|extensions\.worktreeconfig)$",        # a second config file this list would not see
    re.IGNORECASE)
LFS = re.compile(r"^filter\.lfs\.(clean git-lfs clean -- %f|smudge git-lfs smudge( --skip)? -- %f"
                 r"|process git-lfs filter-process( --skip)?)$", re.IGNORECASE)

SECRET_NAMES = re.compile(
    r"^(\.env(\..+)?|.*\.(pem|key|pfx|p12|kdbx|ppk)|id_(rsa|dsa|ecdsa|ed25519)|\.netrc|_netrc|\.npmrc|\.pypirc"
    r"|\.git-credentials|credentials(\.json)?|auth\.json|\.credentials\.json|secrets?\.(json|ya?ml|toml))$",
    re.IGNORECASE)
SECRET_OK = re.compile(r"\.(example|sample|template|dist)$", re.IGNORECASE)


REFUSED = "detected dubious ownership"      # git does not work in a folder of another account


class WorkbenchError(Exception):
    """`key` names the page's text (`wb_err_<key>`)."""

    def __init__(self, key: str, status: int = 400, detail: str = ""):
        super().__init__(key)
        self.key, self.status, self.detail = key, status, detail


def command(folder: Path, args: list[str], env: dict[str, str] | None = None) -> tuple[list[str], dict[str, str]]:
    """How git starts in `folder`, with nothing of the repository's own to execute: the line and its environment."""
    # A missing object is an error: fetching it would go wherever the repository's config says.
    return ["git", *SAFE, "-C", str(folder), *args], {**agent_env(), "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1",
                                                      "LC_ALL": "C", **(env or {})}


def git(folder: Path, args: list[str], *, env: dict[str, str] | None = None, data: str | None = None,
        timeout: float = GIT_TIMEOUT, ok: Iterable[int] = (0,)) -> str:
    """Run git in `folder` (`command`). WorkbenchError "git"."""
    line, run_env = command(folder, args, env)
    try:
        r = subprocess.run(line, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, env=run_env,
                           **({"input": data} if data is not None else {"stdin": subprocess.DEVNULL}), **_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("Workbench: git %s could not run (%s)", args[0], type(exc).__name__)
        raise WorkbenchError("git", 502, type(exc).__name__) from exc
    if r.returncode not in tuple(ok):
        # A folder that is no repository, or whose files are of another account, is asked about all day: that is an answer, not news.
        log.log(logging.DEBUG if any(said in (r.stderr or "") for said in ("not a git repository", REFUSED)) else logging.INFO, "Workbench: git %s exited with %s", args[0], r.returncode)
        raise WorkbenchError("git", 502, (r.stderr or "").strip()[-600:])
    return r.stdout


# Values of the repository's config that change how its files compare, and run nothing.
_PLAIN = re.compile(r"^(core\.(autocrlf|eol|safecrlf|filemode|symlinks|ignorecase|longpaths|precomposeunicode)|filter\.lfs\.clean)$")
# What it stores goes where the repository keeps it, and what is not there is not asked for.
_LFS_CONFIG = '[lfs]\n\tstorage = "{}"\n\tskipdownloaderrors = true\n[filter "lfs"]\n\tclean = git-lfs clean -- %f\n\tsmudge = git-lfs smudge -- %f\n\tprocess = git-lfs filter-process\n\trequired = true\n'


@dataclass(frozen=True)
class Look:
    """What git says of a repository in two questions, for whoever has more than one thing to ask of it (HX-138)."""
    form: str                               # "sha1" or "sha256"
    git_dir: Path                           # of this copy: a worktree has its own
    index: Path
    objects: Path
    exclude: Path
    head: str                               # "" before the first commit
    config: tuple[tuple[str, str], ...]     # the repository's own: whoever has several lines of one name, the last counts

    def value(self, name: str) -> str:
        return next((value for one, value in reversed(self.config) if one == name), "")


def look(folder: Path) -> Look:
    ask = ["rev-parse", "--path-format=absolute", "--show-object-format", "--absolute-git-dir", "--git-path", "index", "--git-path", "objects",
           "--git-path", "info/exclude"]
    said = git(folder, [*ask, "HEAD"], ok=(0, 128)).splitlines()        # 128 with the rest said: there is no commit yet
    if len(said) != 6:
        said = [*git(folder, ask).splitlines(), ""]
    if len(said) != 6:
        raise WorkbenchError("git", 502, "unexpected answer of rev-parse")
    return Look(said[0], *map(Path, said[1:5]), said[5] if said[5] != "HEAD" else "", tuple(own_config(folder)))


def own_config(folder: Path) -> list[tuple[str, str]]:
    """The repository's own config, name and value, without what it includes."""
    out = git(folder, ["config", "--local", "--no-includes", "--list", "-z"], ok=(0, 1))
    return [(name, value) for name, _, value in (record.partition("\n") for record in out.split("\0") if record)]


@contextmanager
def apart(folder: Path, seen: Look | None = None) -> Iterator[dict[str, str]]:
    """GN-234: the environment for git commands that read the files of `folder` (`diff`, `status`,
    `add`): its objects, its index and its files, with a config of Huo's instead of the
    repository's. An agent confined to its container can write that config, and a filter named
    there would run here, out of the container, each time the page asked for the changes."""
    seen = seen or look(folder)
    form, index, objects, exclude, here = seen.form, seen.index, seen.objects, seen.exclude, seen.head
    config = ["[core]", f"\trepositoryformatversion = {0 if form == 'sha1' else 1}", "\tbare = false"]
    lfs = False
    for name, value in seen.config:
        if not _PLAIN.match(name):
            continue
        if name == "filter.lfs.clean":
            lfs = value.strip().startswith("git-lfs ")
        elif re.fullmatch(r"[A-Za-z0-9]{0,12}", value):
            config.append(f"\t{name.removeprefix('core.')} = {value}")
    if form != "sha1":
        config += ["[extensions]", f"\tobjectformat = {form}"]
    with tempfile.TemporaryDirectory(prefix="huo-git-") as tmp:
        own = Path(tmp)
        for name in ("refs", "objects", "info"):
            (own / name).mkdir()
        (own / "HEAD").write_text((here or "ref: refs/heads/none") + "\n", encoding="utf-8", newline="\n")
        store = _LFS_CONFIG.format((objects.parent / "lfs").as_posix()) if lfs else ""
        (own / "config").write_text("\n".join(config) + "\n" + store, encoding="utf-8", newline="\n")
        try:
            if exclude.is_file():
                shutil.copyfile(exclude, own / "info" / "exclude")
            for shared in index.parent.glob("sharedindex.*"):      # a split index keeps part of itself there
                shutil.copyfile(shared, own / shared.name)
        except OSError as exc:
            raise WorkbenchError("git", 502, type(exc).__name__) from exc
        yield {"GIT_DIR": str(own), "GIT_WORK_TREE": str(folder), "GIT_INDEX_FILE": str(index),
               "GIT_OBJECT_DIRECTORY": str(objects)}


# Not into a submodule's folder: git would start another one there, with the submodule's config.
SUBMODULES = "--ignore-submodules=dirty"


def status(folder: Path, *args: str, seen: Look | None = None) -> str:
    """`git status --porcelain -z` of a folder an agent writes in."""
    with apart(folder, seen) as env:
        return git(folder, ["status", "--porcelain", "-z", SUBMODULES, *args], env=env)


def is_repo(folder: Path) -> bool:
    return (folder / ".git").exists()


def is_lfs(name: str, value: str) -> bool:
    """Exactly what `git lfs install` writes: anything after it would run too."""
    return bool(LFS.match(f"{name} {value.strip()}"))


def planted(folder: Path) -> list[str]:
    """Names in the repository's own config that would make git run something. Git LFS, by its
    usual command, is not one: `git lfs install --local` writes it."""
    found = []
    for name, value in own_config(folder):
        if not PLANTED.match(name):
            continue
        if is_lfs(name, value):
            continue
        found.append(name)
    return sorted(set(found))


# ------------------------------------------------------------------ changes

def head(folder: Path) -> str:
    return git(folder, ["rev-parse", "--verify", "-q", "HEAD"], ok=(0, 1)).strip()


def _commit(folder: Path, name: str) -> str:
    """Its id: `apart()` knows no branch nor tag."""
    if name in ("HEAD", EMPTY_TREE) or re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", name):
        return name
    return git(folder, ["rev-parse", "--verify", "-q", "--end-of-options", name + "^{commit}"]).strip()


_MAINS = ("refs/remotes/origin/main", "refs/remotes/origin/master", "refs/heads/main", "refs/heads/master")


@dataclass(frozen=True)
class Ref:
    commit: str
    to: str             # the name it stands for, if it is only another name
    here: bool          # the branch this copy is in


def refs(folder: Path, *under: str) -> dict[str, Ref]:
    """The branches with those names, or under them, and the commit of each: one question for all (HX-138)."""
    out = git(folder, ["for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)%00%(HEAD)", *under])
    lines = (line.split("\0") for line in out.split("\n") if line.count("\0") == 3)
    return {name: Ref(commit, to, here == "*") for name, commit, to, here in lines}


def main_branch(folder: Path, known: dict[str, Ref] | None = None) -> str:
    """The branch this one will go to: what `origin` calls its default, or main or master."""
    known = refs(folder, "refs/remotes/origin/HEAD", *_MAINS) if known is None else known
    default = known.get("refs/remotes/origin/HEAD")             # git leaves it out when the one it stands for is gone
    named = [default.to] if default else []
    return next((name.removeprefix("refs/remotes/").removeprefix("refs/heads/") for name in (*named, *_MAINS) if name in known or name in named), "")


def base_of(folder: Path, scope: str) -> tuple[str, str]:
    """(commit to compare with, the name of what it came from)."""
    here = head(folder)
    if not here:
        return EMPTY_TREE, ""
    if scope != "branch":
        return "HEAD", ""
    main = main_branch(folder)
    if not main:
        return "HEAD", ""
    fork = git(folder, ["merge-base", "HEAD", main], ok=(0, 1)).strip()
    return fork or "HEAD", main


@contextmanager
def _known(folder: Path, env: dict[str, str], base: str) -> Iterator[dict[str, str]]:
    """HX-65: to compare the files as they are with another commit. A file it has and git does not
    follow here (new before the turn began, or only on the other branch) is compared with it: git
    alone says that it was deleted, and `status` that it is new."""
    raw = git(folder, ["diff-index", "--cached", "--raw", "-z", "--no-renames", "--diff-filter=D", SUBMODULES, base, "--"], env=env).split("\0")
    lines = [f"{what.split(' ')[0][1:]} {what.split(' ')[2]}\t{path}" for what, path in zip(raw[::2], raw[1::2], strict=False)
             if os.path.lexists(folder / path)]
    if not lines:
        yield env
        return
    with tempfile.TemporaryDirectory(prefix="huo-index-") as tmp:
        copy = Path(tmp) / "index"
        if os.path.isfile(env["GIT_INDEX_FILE"]):
            shutil.copy2(env["GIT_INDEX_FILE"], copy)
        env = {**env, "GIT_INDEX_FILE": str(copy)}
        git(folder, ["update-index", "-z", "--index-info"], env=env, data="\0".join(lines) + "\0")
        yield env


def changes(folder: Path, scope: str = "working", base: str = "", to: str = "", *, spaces: bool = True) -> dict[str, Any]:
    """What differs in the folder. With `to` the two commits are compared and the folder as it
    is now plays no part (a past turn)."""
    if not is_repo(folder):
        return {"git": False, "files": [], "count": 0, "ins": 0, "del": 0, "more": 0}
    name = ""
    if not base:
        base, name = base_of(folder, scope)
    pair = [base, *([to] if to else [])]
    diff = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", SUBMODULES, "-z", *([] if spaces else ["-w"])]
    pair = [_commit(folder, one) for one in pair]
    with apart(folder) as own, (nullcontext(own) if to or pair == ["HEAD"] else _known(folder, own, pair[0])) as env:
        numstat = git(folder, [*diff, "--numstat", *pair, "--"], env=env)
        kinds = _kinds(git(folder, [*diff, "--name-status", *pair, "--"], env=env))
        new = "" if to else git(folder, ["status", "--porcelain", "-z", SUBMODULES, "--untracked-files=all", "--no-renames"], env=env)
    found = live_changes.parse(numstat, new, folder, limit=MAX_FILES)
    files = [{"path": f["path"], "ins": f["ins"], "del": f["del"], "binary": f["binary"],
              "kind": "added" if f["new"] else kinds.get(f["path"], "modified"), "new": f["new"],
              "locked": secret(f["path"]), "aside": beside_code(f["path"])}
             for f in sorted(found["paths"], key=lambda f: f["path"].lower())
             if spaces or f["ins"] or f["del"] or f["binary"] or f["new"] or kinds.get(f["path"], "modified") != "modified"]
    return {"git": True, "scope": scope, "base": name, "branch": branch(folder), "files": files,
            "count": found["files"] if spaces else len(files), "ins": found["insertions"], "del": found["deletions"], "more": found["more"]}


def branch(folder: Path) -> str:
    return git(folder, ["branch", "--show-current"], ok=(0, 1, 128)).strip()


def _kinds(name_status: str) -> dict[str, str]:
    records = name_status.split("\0")
    words = {"A": "added", "D": "deleted"}
    return {path: words.get(code[:1], "modified") for code, path in zip(records[::2], records[1::2], strict=False)}


HUNK_START = re.compile(r"(?m)^@@ ")
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@ ?(.*)$")


def patch(folder: Path, path: str, scope: str = "working", base: str = "", to: str = "", *, spaces: bool = True) -> dict[str, Any]:
    """One file's lines: [kind, old number, new number, text], kind "+", "-", " " or "@"."""
    if not is_repo(folder):
        raise WorkbenchError("no_git", 404)
    clean(path)
    if not base:
        base, _name = base_of(folder, scope)
    if secret(path):
        raise WorkbenchError("secret", 403)
    pair = [_commit(folder, one) for one in (base, *([to] if to else []))]
    with apart(folder) as own, (nullcontext(own) if to or pair == ["HEAD"] else _known(folder, own, pair[0])) as env:
        def ask(*how: str) -> str:
            return git(folder, ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", SUBMODULES, "-U3", *how,
                                *pair, "--", ":(literal)" + path], env=env)
        out = ask(*([] if spaces else ["-w"]))
        if not spaces and not HUNK_START.search(out) and HUNK_START.search(ask()):
            return {"rows": [], "binary": False, "cut": False, "only_spaces": True}
    if not out and not to:
        return _new_file(folder, path)
    return patch_rows(out)


def patch_rows(diff: str) -> dict[str, Any]:
    """The lines of one file's diff, from git here or from a pull request on GitHub."""
    rows: list[list[Any]] = []
    old = new = 0
    started = False
    for line in diff.split("\n"):
        m = HUNK.match(line)
        if m:
            started, old, new = True, int(m.group(1)), int(m.group(2))
            rows.append(["@", None, None, m.group(3)[:200]])
        elif not started:
            if line.startswith("Binary files "):
                return {"rows": [], "binary": True, "cut": False}
        elif line.startswith("+"):
            rows.append(["+", None, new, line[1:]])
            new += 1
        elif line.startswith("-"):
            rows.append(["-", old, None, line[1:]])
            old += 1
        elif line.startswith(" "):
            rows.append([" ", old, new, line[1:]])
            old, new = old + 1, new + 1
        if len(rows) > MAX_ROWS:
            return {"rows": rows[:MAX_ROWS], "binary": False, "cut": True}
    return {"rows": rows, "binary": False, "cut": False}


def _new_file(folder: Path, path: str) -> dict[str, Any]:
    """A file git does not know yet is all new lines."""
    target = inside(folder, path)
    if not target.is_file():
        return {"rows": [], "binary": False, "cut": False}
    text = _text(target)
    if text is None:
        return {"rows": [], "binary": True, "cut": False}
    lines = text[0].split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    rows = [["+", None, n, line] for n, line in enumerate(lines[:MAX_ROWS], 1)]
    return {"rows": rows, "binary": False, "cut": text[1] or len(lines) > MAX_ROWS}


# ------------------------------------------------------------------ files

def clean(rel: str) -> str:
    """A path of the page, relative and with "/" only. WorkbenchError "path" otherwise."""
    rel = str(rel or "").strip("/")
    parts = rel.split("/") if rel else []
    if len(rel) > 1000 or "\0" in rel or "\\" in rel or any(p in ("", ".", "..") or ":" in p for p in parts):
        raise WorkbenchError("path")
    if any(p.lower() == ".git" for p in parts):
        raise WorkbenchError("path")
    return rel


SAID_LINE = re.compile(r"(?:#L(\d{1,6})(?:-L?\d+)?|:(\d{1,6})(?::\d+|-\d+)?|\((\d{1,6})(?:,\d+)?\))$")


def named(folder: Path, said: str) -> str:
    """HX-54: a path as an agent writes it (absolute, with "\\", from "./", as a link) as one of the
    page's. An absolute one out of the folder is refused; `inside` judges the rest."""
    path = str(said or "").strip().strip("<>")
    if path.lower().startswith("file://"):
        path = path[7:].lstrip("/") if re.match(r"(?i)file:///[a-z]:", path) else path[7:]
    if "%" in path:
        path = unquote(path)
    path = path.replace("\\", "/")
    root = os.path.realpath(folder).replace(os.sep, "/")
    if re.match(r"^(?:/|[A-Za-z]:/)", path):
        for base in {root, str(folder).replace("\\", "/")}:
            if os.path.normcase(path).startswith(os.path.normcase(base.rstrip("/") + "/")):
                return path[len(base.rstrip("/")) + 1:]
        raise WorkbenchError("path", 403)
    while path.startswith("./"):
        path = path[2:]
    return path


def inside(folder: Path, rel: str) -> Path:
    """The real file behind a path of the page, or WorkbenchError when it is out of the folder."""
    rel = clean(rel)
    root = os.path.realpath(folder)
    real = os.path.realpath(os.path.join(root, *rel.split("/")) if rel else root)
    if os.path.normcase(real) != os.path.normcase(root):
        try:
            if os.path.commonpath([os.path.normcase(root), os.path.normcase(real)]) != os.path.normcase(root):
                raise WorkbenchError("path", 403)
        except ValueError as exc:            # another drive
            raise WorkbenchError("path", 403) from exc
        # A link to a file with keys, or into .git, is judged by where it ends.
        clean(os.path.relpath(real, root).replace(os.sep, "/"))
    return Path(real)


def secret(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return bool(SECRET_NAMES.match(name)) and not SECRET_OK.search(name)


def _text(target: Path) -> tuple[str, bool] | None:
    """(text, cut), or None for a binary file."""
    try:
        with open(target, "rb") as f:
            data = f.read(MAX_TEXT + 1)
    except OSError as exc:
        raise WorkbenchError("read", 404) from exc
    if b"\0" in data[:8000]:
        return None
    return data[:MAX_TEXT].decode("utf-8", "replace").replace("\r\n", "\n"), len(data) > MAX_TEXT


def read_file(folder: Path, rel: str, whole: bool = False) -> dict[str, Any]:
    target = inside(folder, rel)
    if not target.is_file():
        raise WorkbenchError("gone", 404)
    if secret(rel) or secret(target.name):
        raise WorkbenchError("secret", 403)
    size = target.stat().st_size
    if target.suffix.lower() in IMAGES:
        return {"path": rel, "kind": "image", "size": size, "text": "", "cut": size > MAX_IMAGE}
    from . import file_views                 # HX-56: it needs this module

    # A small PDF can be all letters, and it is still a PDF.
    text = None if file_views.is_media(target.name) else _text(target)
    if text is None:
        return {"path": rel, "size": size, "text": "", "cut": False, **file_views.binary(target)}
    said = file_views.full(target) if whole and text[1] else text[0]
    cut = text[1] and not (whole and size <= file_views.MAX_FULL)
    return {"path": rel, "kind": "text", "size": size, "text": said, "cut": cut, "as": file_views.how(rel),
            "more": cut and not whole and size > MAX_TEXT, "mark": "" if cut else file_views.editable(target)}


def image(folder: Path, rel: str) -> tuple[Path, str]:
    target = inside(folder, rel)
    mime = IMAGES.get(target.suffix.lower())
    if not mime or not target.is_file() or secret(rel) or target.stat().st_size > MAX_IMAGE:
        raise WorkbenchError("gone", 404)
    return target, mime


def list_dir(folder: Path, rel: str = "") -> dict[str, Any]:
    """One directory: folders first, then files. What git ignores is marked, not hidden."""
    target = inside(folder, rel)
    dirs, files = [], []
    try:
        with os.scandir(target) as entries:
            for entry in entries:
                if entry.name.lower() == ".git":
                    continue
                try:
                    (dirs if entry.is_dir() else files).append(entry.name)
                except OSError:
                    continue            # gone between the listing and the question
                if len(dirs) + len(files) >= MAX_ENTRIES:
                    break
    except OSError as exc:
        raise WorkbenchError("gone", 404) from exc
    prefix = clean(rel) + "/" if rel else ""
    names = [prefix + d + "/" for d in dirs] + [prefix + f for f in files]
    ignored = _ignored(folder, names)
    key = str.lower
    return {"path": clean(rel), "more": len(names) >= MAX_ENTRIES, "entries": [
        *({"name": d, "dir": True, "ignored": d in SKIP_DIRS or prefix + d + "/" in ignored} for d in sorted(dirs, key=key)),
        *({"name": f, "dir": False, "ignored": prefix + f in ignored, "secret": secret(f)} for f in sorted(files, key=key))]}


def _ignored(folder: Path, names: list[str]) -> set[str]:
    if not names or not is_repo(folder):
        return set()
    try:
        out = git(folder, ["check-ignore", "-z", "--stdin"], data="\0".join(names), ok=(0, 1))
    except WorkbenchError:
        return set()
    return set(filter(None, out.split("\0")))


class Names:
    """The names of a folder's files, for a search and for "@": read at most every 10 s."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._kept: dict[str, tuple[float, list[str]]] = {}

    def all(self, folder: Path) -> list[str]:
        key, now = str(folder), time.monotonic()
        with self._lock:
            kept = self._kept.get(key)
        if kept and now - kept[0] < NAMES_FRESH:
            return kept[1]
        names = self._git(folder) if is_repo(folder) else self._walk(folder)
        with self._lock:
            self._kept[key] = (now, names)
            while len(self._kept) > 8:
                self._kept.pop(next(iter(self._kept)))
        return names

    def forget(self, folder: Path) -> None:
        """Its files are others now: another branch (HX-65)."""
        with self._lock:
            self._kept.pop(str(folder), None)

    @staticmethod
    def _git(folder: Path) -> list[str]:
        out = git(folder, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"])
        return list(dict.fromkeys(filter(None, out.split("\0"))))[:MAX_NAMES]

    @staticmethod
    def _walk(folder: Path) -> list[str]:
        out: list[str] = []
        until = time.monotonic() + WALK_SECONDS
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
            rel = os.path.relpath(root, folder).replace(os.sep, "/")
            out.extend(f if rel == "." else f"{rel}/{f}" for f in sorted(files))
            if len(out) >= MAX_NAMES or time.monotonic() > until:
                break
        return out[:MAX_NAMES]

    def said(self, folder: Path, text: str) -> dict[str, Any] | None:
        """HX-55: the file an answer means with `text`: a path, a path with its line, or just a
        name that only one file has. None when there is none."""
        text = str(text or "").strip()
        line = 0
        found = SAID_LINE.search(text)
        if found:
            text, line = text[:found.start()], int(next(g for g in found.groups() if g))
        try:
            path = clean(named(folder, text))
            target = inside(folder, path) if path else None
        except WorkbenchError:
            return None
        if target is not None and target.is_dir():
            return {"path": path.rstrip("/"), "folder": True, "line": 0}
        if target is None or not target.is_file():
            tail = "/" + path.lower()
            like = [n for n in self.all(folder) if ("/" + n.lower()).endswith(tail)] if path else []
            if len(like) != 1:
                return None
            path = like[0]
        return None if secret(path) else {"path": path, "folder": False, "line": line}

    def search(self, folder: Path, query: str, limit: int = 40, folders: bool = False) -> list[str]:
        """Names that hold the letters of `query` in order; the closest first. A folder ends in "/"."""
        q = query.strip().lower().replace("\\", "/")[:200]
        names = self.all(folder)
        if folders:
            names = [*names, *{n[:i + 1] for n in names for i, c in enumerate(n) if c == "/"}]
        if not q:
            return sorted(names, key=lambda n: (n.rstrip("/").count("/"), n.lower()))[:limit]
        scored = [(s, n) for n in names if (s := score(n.rstrip("/").lower(), q)) is not None]
        return [n for _s, n in sorted(scored, key=lambda x: (x[0], len(x[1]), x[1]))[:limit]]


def score(name: str, q: str) -> int | None:
    """Lower is closer: the file's own name first, then the path, then scattered letters."""
    base = name.rsplit("/", 1)[-1]
    if base == q:
        return 0
    if base.startswith(q):
        return 1
    if q in base:
        return 2
    if q in name:
        return 3
    at = -1
    for ch in q:
        at = name.find(ch, at + 1)
        if at < 0:
            return None
    return 10 + at
