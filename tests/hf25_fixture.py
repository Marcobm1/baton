"""HF-25. Real Git in two disposable repositories. Setup and checks are simulations."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request

from baton import branches, git_actions, workbench, worktree
from baton.git_lock import GitLockTimeout
from baton.ping import _NO_WINDOW
from hf23_fixture import _TEXT

_FILES = {
    "atlas": {"src/atlas.ts": "export const layers = [];\n", "docs/guide.md": "# Atlas\n"},
    "beacon": {"src/beacon.ts": "export const arrivals = [];\n", "docs/guide.md": "# Beacon\n"},
}
_CHECKS = {"atlas": "Check maps", "beacon": "Check flights"}
_EXTRA = {"switch": {"branch"}, "create": {"branch"}, "copy": {"branch", "base"},
          "remove": set(), "setup": set(), "script": set(), "commit": {"message", "paths"}}
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _require(ok, detail="Operation refused"):
    if not ok:
        raise HTTPException(400, detail)


def _branch(name: str) -> bool:
    return len(name) <= 80 and ".." not in name and all(
        _SEGMENT.fullmatch(part) and not part.lower().endswith((".", ".lock")) and part.upper() != "HEAD"
        for part in name.split("/")
    )


def _git(folder: Path, *args: str) -> str:
    # Keep Huo's hook protections, but inherit no Git overrides, credentials, signing
    # settings, templates, attributes or filter drivers from the rehearsal host.
    env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "WINDIR") if key in os.environ}
    env.update(HOME=str(folder.parent), GIT_CEILING_DIRECTORIES=str(folder.parent),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ATTR_NOSYSTEM="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
               GIT_OPTIONAL_LOCKS="0", GIT_LITERAL_PATHSPECS="1", GIT_TERMINAL_PROMPT="0",
               GIT_AUTHOR_NAME="Pilot", GIT_COMMITTER_NAME="Pilot", LC_ALL="C",
               GIT_AUTHOR_EMAIL="pilot@example.invalid", GIT_COMMITTER_EMAIL="pilot@example.invalid")
    result = subprocess.run(["git", *workbench.SAFE, "-c", "gc.auto=0", *args], cwd=folder, env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=workbench.GIT_TIMEOUT,
                            check=True, **_NO_WINDOW)
    return result.stdout.decode("utf-8").rstrip("\n")


def _plain(path: Path, directory=False):
    info = path.lstat()
    _require(not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))
    _require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)


def _metadata(directory: Path):
    # The demo's private Git database is tiny. Even its refs and object store
    # must stay here, including when a test replaces a directory with a junction.
    _plain(directory, directory=True)
    for item in directory.iterdir():
        if stat.S_ISDIR(item.lstat().st_mode):
            _metadata(item)
        else:
            _plain(item)


def _inventory(folder: Path, allowed: set[str]) -> dict[str, str]:
    # Refuse even ignored or linked extras before status, switch or cleanup. Only
    # hash the fixed demo files. A second edit to an already dirty file matters.
    hashes = {}
    for entry in folder.iterdir():
        if entry.name == ".git":
            continue
        _require(entry.name in {"src", "docs"})
        _plain(entry, directory=True)
        for file in entry.iterdir():
            path = file.relative_to(folder).as_posix()
            _require(path in allowed)
            _plain(file)
            _require(file.stat().st_size <= 1024 * 1024)
            hashes[path] = sha256(file.read_bytes()).hexdigest()
    return hashes


class Project:
    def __init__(self, root: Path, name: str):
        self.name = name
        self.local = root / name
        self.local.mkdir()
        self.copy = root / f"{name}-copy"
        self.copy_branch = ""
        self.setup = "none"
        self.checks = 0
        self.version = 0
        self.nonce = secrets.token_hex(16)
        self.lock = Lock()
        if name == "folder":
            return
        _git(self.local, "init", "-q", "--template=", "-b", "main")
        self.config = (self.local / ".git/config").read_bytes()
        for path, text in _FILES[name].items():
            file = self.local / path
            file.parent.mkdir()
            file.write_text(text, encoding="utf-8", newline="")
        _git(self.local, "add", "--", *_FILES[name])
        _git(self.local, "commit", "-qm", f"Start {name.title()}")
        if name == "atlas":
            _git(self.local, "branch", "release/atlas")
            _git(self.local, "switch", "-qc", "layout")
            for path in _FILES[name]:
                (self.local / path).write_text(_TEXT[path], encoding="utf-8", newline="")
        else:
            _git(self.local, "switch", "-qc", "arrivals")

    def _guard(self):
        # Never let a substituted checkout or Git pointer redirect a command.
        _plain(self.local.parent, directory=True)
        _plain(self.local, directory=True)
        common = self.local / ".git"
        _metadata(common)
        _require(not (common / "commondir").exists() and not (common / "objects/info/alternates").exists())
        _require((common / "config").read_bytes() == self.config)
        registry = common / "worktrees"
        registered = {path.name for path in registry.iterdir()} if registry.exists() else set()
        _require(registered == ({self.copy.name} if self.copy_branch else set()))
        if self.copy_branch:
            admin = registry / self.copy.name
            _plain(self.copy, directory=True)
            _plain(self.copy / ".git")
            _require((self.copy / ".git").read_text(encoding="utf-8").strip() == f"gitdir: {admin.as_posix()}")
            _require((admin / "commondir").read_text().strip() == "../..")
            _require(Path((admin / "gitdir").read_text(encoding="utf-8").strip()) == self.copy / ".git")
            _require((admin / "HEAD").read_text().strip() == "ref: " + branches.HEADS + self.copy_branch)
        else:
            _require(not os.path.lexists(self.copy))

    def snapshot(self):
        state = dict(project=self.name, local=None, copy=None, setup=self.setup, checks=self.checks)
        marks = [self.nonce, self.version]
        if self.name != "folder":
            self._guard()
            allowed = {*_FILES[self.name], "src/shortcuts.ts"}
            for target in ("local", "copy") if self.copy_branch else ("local",):
                folder = getattr(self, target)
                marks.append(_inventory(folder, allowed))
                refs = _git(folder, "for-each-ref", "--format=%(HEAD)%00%(refname:lstrip=2)%00%(objectname)%00%(subject)",
                            branches.HEADS)
                marks.append(refs)
                rows = [line.split("\0") for line in refs.split("\n")]
                _require(all(len(row) == 4 and _branch(row[1]) for row in rows))
                current, = [row for row in rows if row[0] == "*"]
                status = _git(folder, "status", "--porcelain=v1", "--no-renames", "--untracked-files=all", "--ignored", "-z")
                marks.append(status)
                files = []
                for item in status.split("\0"):
                    if not item:
                        continue
                    code, path = item[:2], item[3:]
                    _require(path in allowed and code in (" M", "M ", "MM", "A ", "AM", "??", " D", "D "))
                    kind = "added" if code[0] in "A?" else "deleted" if "D" in code else "modified"
                    files.append({"path": path, "status": kind})
                state[target] = dict(branch=current[1], head=current[2], subject=current[3],
                                     branches=[row[1] for row in rows], files=files)
        state["revision"] = sha256(json.dumps([state, marks], sort_keys=True).encode()).hexdigest()
        return state

    def apply(self, body: dict, state: dict):
        target, action = body["target"], body["action"]
        checkout = state[target]
        _require(checkout is not None)
        folder = self.local if target == "local" else self.copy
        if action in ("switch", "create", "copy"):
            name = body["branch"]
            _require(target == "local")
            names = checkout["branches"]
            if action != "switch":
                key = name.lower()
                _require(len(names) < 1000 and not any(
                    key == other or key.startswith(other + "/") or other.startswith(key + "/")
                    for other in map(str.lower, names)
                ))
            if action == "copy":
                _require(not self.copy_branch and body["base"] in names)
                _git(folder, "worktree", "add", "-q", "-b", name, str(self.copy), branches.HEADS + body["base"])
                self.copy_branch, self.setup = name, "pending"
            else:
                _require(not checkout["files"])
                if action == "switch":
                    _require(name in names and name != self.copy_branch and name != checkout["branch"])
                args = ["--create", name, "HEAD"] if action == "create" else ["--end-of-options", name]
                _git(folder, "switch", "-q", "--no-guess", "--no-recurse-submodules", "--no-overwrite-ignore", *args)
        elif action == "remove":
            _require(target == "copy" and not checkout["files"])
            reason = worktree.remove_clean_worktree(self.local, self.copy, self.copy_branch, git=_git)
            _require(not reason, "Cannot remove this copy")
            self.copy_branch, self.setup = "", "none"
        elif action == "setup":
            _require(target == "copy" and self.setup in ("pending", "failed"))
            self.setup = "failed" if self.name == "atlas" and self.setup == "pending" else "ready"
        elif action == "script":
            _require(self.name in _CHECKS and (target == "local" or self.setup == "ready"))
            self.checks += 1
        elif action == "commit":
            paths, message = body["paths"], body["message"].strip()
            dirty = {file["path"] for file in checkout["files"]}
            _require(message and len(message.encode("utf-16-le")) <= 400
                     and not re.search(r"[\x00-\x1f\x7f]", body["message"]))
            _require(paths and len(paths) == len(set(paths)) and set(paths) <= dirty and not git_actions.refused_files(paths))
            # Like git_actions.commit, leave unrelated staged files alone. Names
            # here come from a tiny fixed inventory and are literal pathspecs.
            _git(folder, "add", "-A", "--", *paths)
            _git(folder, "commit", "-q", "--only", "--cleanup=whitespace", "-m", message, "--", *paths)
        self.version += 1


def _unique(pairs):
    result = dict(pairs)
    _require(len(pairs) == len(result), "Duplicate field")
    return result


async def _body(request: Request):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 65536:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        _require(isinstance(body, dict))
        for key, value in body.items():
            if key == "paths":
                _require(isinstance(value, list) and all(isinstance(p, str) for p in value))
            else:
                _require(isinstance(value, str))
                value.encode("utf-8")
        action = body.get("action")
        _require(action in _EXTRA and body.keys() == {"project", "target", "action", "revision"} | _EXTRA[action])
        _require(body["target"] in ("local", "copy") and re.fullmatch("[0-9a-f]{64}", body["revision"]))
        if "branch" in body:
            _require(_branch(body["branch"]))
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error
    return body


def add_git(app: FastAPI, root: Path, preview):
    root.mkdir(mode=0o700)
    projects = {name: Project(root.resolve(), name) for name in (*_FILES, "folder")}
    app.state.hf25_root = root
    ctx = app.state.ctx

    def pinned(request: Request):
        active = preview.active
        if (not active or request.headers.getlist("x-huo-pilot") != [active.digest]
                or request.headers.getlist("x-huo-build") != [preview.baseline["server"]]):
            raise HTTPException(409, "Inactive rehearsal")

    async def check(request: Request):
        pinned(request)
        origin = f"{request.url.scheme}://{request.url.netloc}"
        post = request.method == "POST"
        if (request.headers.getlist("origin") not in ([[origin]] if post else [[], [origin]])
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Expected the rehearsal origin")
        params = request.query_params.multi_items()
        if (post and params) or (not post and (len(params) != 1 or params[0][0] != "project")):
            raise HTTPException(422, "Unexpected Git parameters")

    async def checked_action(request: Request):
        tokens = request.headers.getlist("x-baton-csrf")
        if len(tokens) != 1 or not tokens[0].isascii():
            raise HTTPException(403, "Invalid CSRF token")
        ctx.check_post(request, tokens[0])
        return await _body(request)

    def visit(request: Request, name: str, body=None):
        _require(name in projects, "Unknown project")
        project = projects[name]
        with project.lock:
            try:
                pinned(request)
                state = project.snapshot()
                if body is None:
                    return state
                if body["revision"] != state["revision"]:
                    raise HTTPException(409, "Project changed")
                pinned(request)
                project.apply(body, state)
                return project.snapshot()
            except (OSError, ValueError, subprocess.SubprocessError, GitLockTimeout) as error:
                raise HTTPException(400, "Git operation refused") from error

    router = APIRouter(dependencies=[Depends(check)])

    @router.get("/pilot/api/git")
    def read(request: Request, project: str):
        return visit(request, project)

    @router.post("/pilot/api/git")
    def act(request: Request, body: Annotated[dict, Depends(checked_action)]):
        return visit(request, body["project"], body)

    app.include_router(router)
