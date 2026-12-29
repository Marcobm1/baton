"""HF-29. Two disposable projects, generated keys and a metadata-only API."""

from dataclasses import dataclass, field
import json
import secrets
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

from baton import projects
from baton.project_secrets import ProjectSecrets, SealError

_REPOS = {"atlas": "sample/atlas", "beacon": "sample/beacon"}
_NAMES = ("DEMO_MAP", "DEMO_BUILD", "DEMO_REPORTS")
_EMPTY = dict(agent="", model="", effort="", place="")
_MODELS = {"": "", "codex": "Astra", "claude-code": "Opus", "gemini": "Neon"}


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid project request")


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


def _valid(defaults):
    return (isinstance(defaults, dict) and defaults.keys() == _EMPTY.keys()
            and all(isinstance(value, str) for value in defaults.values())
            and _MODELS.get(defaults["agent"]) == defaults["model"]
            and defaults["effort"] in ("", "low", "medium", "high")
            and (defaults["agent"] != "" or defaults["effort"] == "")
            and defaults["place"] in ("", "folder", "copy"))


async def _body(request: Request):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 4096:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error
    _require(isinstance(body, dict) and isinstance(body.get("repo"), str) and body["repo"] in _REPOS)
    action = body.get("action")
    if action == "read":
        _require(body.keys() == {"repo", "action"})
        return body
    _require(type(body.get("revision")) is int and 0 <= body["revision"] <= 2**53 - 1)
    if action == "defaults":
        _require(body.keys() == {"repo", "action", "revision", "defaults"} and _valid(body["defaults"]))
    else:
        _require(action in ("create", "rotate", "remove"))
        _require(body.keys() == {"repo", "action", "revision", "name"} and body["name"] in _NAMES)
    return body


class _MemorySealer:
    """SQLite gets an unrelated random handle. Only this rehearsal can resolve it."""

    def __init__(self):
        self.current = {}

    def seal(self, value: bytes, about: bytes) -> bytes:
        handle = secrets.token_bytes(32)
        self.current[about] = (handle, value)
        return handle

    def open(self, sealed: bytes, about: bytes) -> bytes:
        entry = self.current.get(about)
        if entry is None or entry[0] != sealed:
            raise SealError()
        return entry[1]

    def forget(self, repo, name):
        self.current.pop(ProjectSecrets._about(repo, name), None)


@dataclass
class _Project:
    revision: int = 0
    versions: dict[str, int] = field(default_factory=dict)


def add_projects(app: FastAPI, preview):
    ctx = app.state.ctx
    data = ctx.settings.data_dir
    sealer = _MemorySealer()
    keys = ProjectSecrets(data, sealer)
    states = {repo: _Project() for repo in _REPOS}
    lock = Lock()

    def pinned(request: Request):
        active = preview.active
        if (not active or request.headers.getlist("x-huo-pilot") != [active.digest]
                or request.headers.getlist("x-huo-build") != [preview.baseline["server"]]):
            raise HTTPException(409, "Inactive rehearsal")

    async def check(request: Request):
        pinned(request)
        if not ctx.auth_enabled:
            raise HTTPException(401, "Authentication required")
        origin = f"{request.url.scheme}://{request.url.netloc}"
        if (request.headers.getlist("host") != [request.url.netloc]
                or request.headers.getlist("origin") != [origin]
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Expected the rehearsal origin")
        tokens = request.headers.getlist("x-baton-csrf")
        if len(tokens) != 1 or not tokens[0].isascii():
            raise HTTPException(403, "Invalid CSRF token")
        ctx.check_post(request, tokens[0])
        if request.url.query:
            raise HTTPException(422, "Unexpected parameters")
        return await _body(request)

    def apply(body):
        repo, action = body["repo"], body["action"]
        project, state = _REPOS[repo], states[repo]
        if action != "read" and body["revision"] != state.revision:
            raise HTTPException(409, "Refresh the project")
        start = projects.rows(data).get(project, {}).get("start", {})
        listed = keys.listed(project)
        if (not _valid(_EMPTY | start) or {row["name"] for row in listed} != state.versions.keys()
                or not all(row["opens"] for row in listed)):
            raise HTTPException(409, "Project unavailable")
        if action == "defaults":
            new = projects.start(body["defaults"])
            if projects.freer(new, start, "each") or _EMPTY | new != body["defaults"]:
                raise HTTPException(403, "Unsafe project defaults")
            projects.change(data, project, start=new)
            start = new
        elif action != "read":
            name = body["name"]
            if action == "create" and name in state.versions:
                raise HTTPException(409, "Key already exists")
            if action != "create" and name not in state.versions:
                raise HTTPException(404, "Key unavailable")
            if action == "remove":
                keys.remove(project, name)
                sealer.forget(project, name)
                del state.versions[name]
            else:
                keys.put(project, name, "demo-" + secrets.token_hex(24))
                state.versions[name] = state.versions.get(name, 0) + 1
        if action != "read":
            state.revision += 1
        return {"repo": repo, "revision": state.revision, "defaults": _EMPTY | start,
                "keys": [{"name": name, "version": version} for name, version in sorted(state.versions.items())]}

    @app.post("/pilot/api/projects")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        # A tab can lose its session, its release or its revision while waiting for another tab.
        with lock:
            pinned(request)
            if ctx.read_session(request) is None:
                raise HTTPException(401, "Authentication required")
            try:
                return apply(body)
            except projects.ProjectError as error:
                raise HTTPException(error.status, "Project unavailable") from error
