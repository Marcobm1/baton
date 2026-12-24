"""HX-68: the projects of the chat from the page: add, clone, create, publish, and what each one has of its own
(`baton/projects.py`, `baton/project_sources.py`). The page names a folder by a root and a relative path, or a project by
its key; each change is one press of his, with the token of his page."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse

from .. import own_settings, project_sources, projects, workbench
from ..agents import AGENTS, repo_key
from ..chat_rules import levels_for
from ..mcp_servers import McpError
from ..projects import ProjectError
from ..pulls import PullError
from ..workbench import WorkbenchError
from ..tongue import under
from .deps import CTX, AppContext
from .pulls import private, refusal, sent
from .workbench import actions, at_work, error_text

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat-projects")
_publishing = asyncio.Lock()            # two presses must not make two repositories
AGENTS_FIRST = ("claude-code", "codex", "gemini", "opencode")
OTHERS = ("scratch", "local-ai")        # folders of the chat that are no project


def said(ctx: AppContext, exc: ProjectError | WorkbenchError) -> str:
    if isinstance(exc, ProjectError):
        return (ctx.t.get("cp_err_" + exc.key) or ctx.t["wb_err_" + exc.key]).format(**exc.words)
    own = ctx.t.get("cp_err_" + exc.key)
    return own or error_text(ctx, exc).replace("{what}", exc.detail)


def _refused(ctx: AppContext, exc: ProjectError | WorkbenchError) -> HTTPException:
    return HTTPException(exc.status, said(ctx, exc))


async def _run(ctx: AppContext, fn: Callable[..., Any], *args: Any) -> Any:
    try:
        return await asyncio.to_thread(fn, *args)
    except (ProjectError, WorkbenchError) as exc:
        raise _refused(ctx, exc) from exc


def _mine(ctx: AppContext) -> list[dict[str, Any]]:
    return [f for f in ctx.chat_folders() if f.get("kind") not in ("copy", "local-ai") and f["key"] not in OTHERS]


def _known(ctx: AppContext) -> dict[str, str]:
    return {os.path.realpath(f["path"]): f["key"] for f in _mine(ctx)}


def _one(ctx: AppContext, key: str) -> dict[str, Any]:
    found = next((f for f in _mine(ctx) if f["key"] == key), None)
    if found is None:
        raise ProjectError("gone", 404)
    return found


def _is_home(ctx: AppContext, path: Path) -> bool:
    return projects._same(os.path.realpath(path), os.path.realpath(ctx.updater.root))


def _view(ctx: AppContext, folder: dict[str, Any], kept: dict[str, Any], first: list[str]) -> dict[str, Any]:
    key, own = folder["key"], kept.get(folder["key"], {})
    github = not projects.is_local(key) and not folder.get("kind")
    linked = projects.repo_at(folder["path"]) if projects.is_local(key) else ""
    return {"key": key, "label": folder["label"].removesuffix(f" ({folder['path']})"), "name": own.get("name") or "", "path": str(folder["path"]), "kind": folder.get("kind", ""), "branch": folder["branch"],
            "icon": own.get("icon") or {}, "start": own.get("start") or {}, "prefix": own.get("prefix") or "", "sparse": own.get("sparse") or "", "texts": own.get("texts") or {}, "hidden": bool(folder.get("hidden")),
            "pinned": key in first, "github": github, "linked": linked, "local": projects.is_local(key), "home": _is_home(ctx, folder["path"]),
            "follow": bool(own.get("follow")), "words": own.get("words") or "", "last": _last(ctx, key)}


def _last(ctx: AppContext, key: str) -> dict[str, Any] | None:
    last = ctx.following.last.get(key) if ctx.following else None
    if last is None:
        return None
    text = said(ctx, WorkbenchError(last["why"], detail=last["detail"])) if last["why"] else _came(ctx, last["n"])
    return {"at": last["at"], "text": text, "ok": not last["why"]}


def _came(ctx: AppContext, n: int) -> str:
    return ctx.t["cp_came_none"] if not n else ctx.t["cp_came_one"] if n == 1 else ctx.t["cp_came"].format(n=n)


def _clone_view(ctx: AppContext, clone: project_sources.Clone) -> dict[str, Any]:
    return {"id": clone.id, "repo": clone.repo, "where": str(clone.target), "state": clone.state, "percent": clone.percent, "key": clone.key, "large": clone.large,
            "stage": " · ".join(filter(None, (ctx.t["cp_stage_" + clone.stage], clone.size))), "error": said(ctx, clone.why) if clone.why else ""}


# ------------------------------------------------------------------ reading

@router.get("")
async def listed(ctx: AppContext = CTX):
    """Every project, the folders new ones can be in, and the clones under way."""
    def read() -> dict[str, Any]:
        data = ctx.settings.data_dir
        kept, first, off = projects.rows(data), projects.pinned(data), ctx.agent_prefs["off"]
        found = projects.arrange(_mine(ctx), first)
        return {"projects": [_view(ctx, f, kept, first) for f in found], "roots": [{**r, "path": str(r["path"])} for r in projects.roots(ctx.settings)],
                "clones": [_clone_view(ctx, c) for c in ctx.clones.every()], "agents": [{"agent": a, "name": AGENTS[a]} for a in AGENTS_FIRST if a not in off],
                "usual": own_settings.get(data, "chat_asks"), "voice": ctx.voice.state()["on"], "levels": {a: {m: levels_for(a, m) for m in projects.MODES} for a in AGENTS_FIRST}}
    return private(await asyncio.to_thread(read))


@router.get("/words")
async def words(ctx: AppContext = CTX):
    """The texts of `projects.js`, apart from the pages, which seldom need them. Its address has the build."""
    return JSONResponse({k: v for k, v in under(ctx.t, "cp_").items() if not k.startswith("err_")},
                        headers={"Cache-Control": "private, max-age=86400"})


@router.get("/browse")
async def browse(root: str = Query("", max_length=60), path: str = Query("", max_length=1000), ctx: AppContext = CTX):
    return private(await _run(ctx, lambda: projects.browse(ctx.settings, root, path, _known(ctx))))


@router.get("/clones")
async def clones(ctx: AppContext = CTX):
    return private({"clones": [_clone_view(ctx, c) for c in ctx.clones.every()]})


@router.get("/icon")
async def icon(key: str = Query("", max_length=300), path: str = Query("", max_length=1000), ctx: AppContext = CTX):
    """The picture of a project's icon. A drawing (SVG) is a page too: as one it could do nothing."""
    target, kind = await _run(ctx, lambda: projects.picture(Path(_one(ctx, key)["path"]), path))
    return FileResponse(target, media_type=kind, headers={
        "Cache-Control": "private, max-age=600", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"})


# ------------------------------------------------------------------ what it has of its own

@router.post("")
async def change(request: Request, ctx: AppContext = CTX):
    """Any of a project's own things: {key, pinned, name, icon, hidden, start, prefix, sparse, words, texts, follow}. What
    leaves an agent freer than usual needs `sure`, sent after he has read it (409 with `ask` otherwise)."""
    body = await sent(request, ctx)
    key = body.get("key")
    if not isinstance(key, str) or not 0 < len(key) <= 300 or not set(body) & {"pinned", "name", "icon", "hidden", "start", "prefix", "sparse", "words", "texts", "follow"} \
            or not all(isinstance(body.get(k, False), bool) for k in ("pinned", "hidden", "follow")):
        raise HTTPException(400, ctx.t["cp_err_asked"])

    def keep() -> dict[str, Any]:
        data, what = ctx.settings.data_dir, {}
        if set(body) - {"key", "pinned"}:
            folder, old = _one(ctx, key), projects.rows(data).get(key, {})
            if "name" in body:
                what["name"] = projects.clean_name(body["name"])
            if "icon" in body:
                what["icon"] = projects.icon(body["icon"])
                if what["icon"].get("kind") == "file":
                    projects.picture(Path(folder["path"]), what["icon"]["path"])
            if "hidden" in body:
                what["hidden"] = int(body["hidden"])
            if "prefix" in body:
                what["prefix"] = projects.prefix(body["prefix"])
                project_sources.check_prefix(Path(folder["path"]), what["prefix"])
            if "sparse" in body:
                what["sparse"] = projects.sparse(body["sparse"])
            if "words" in body:
                what["words"] = projects.words(body["words"])
            if "texts" in body:
                what["texts"] = projects.texts(body["texts"])
            if "follow" in body:
                if body["follow"] and (projects.is_local(key) or folder.get("kind") or _is_home(ctx, folder["path"])):
                    raise ProjectError("follow", 409)
                what["follow"] = int(body["follow"])
            if "start" in body:
                what["start"] = projects.start(body["start"])
                more = projects.freer(what["start"], old.get("start") or {}, own_settings.get(data, "chat_asks"))
                if more and body.get("sure") is not True:
                    return {"ask": " ".join(ctx.t["cp_sure_" + one] for one in more)}
            projects.change(data, key, **what)
        first = projects.pin(data, key, body["pinned"]) if "pinned" in body else projects.pinned(data)
        found = next((f for f in _mine(ctx) if f["key"] == key), None)
        return {"ok": True, "pinned_projects": first, "project": _view(ctx, found, projects.rows(data), first) if found else None}

    done = await _run(ctx, keep)
    return private(done, 409 if "ask" in done else 200)


# ------------------------------------------------------------------ the keys of its tasks (HX-140)

def _secrets(ctx: AppContext, key: str) -> dict[str, Any]:
    """What the page may know: their names, when each one was written and whether it still opens here."""
    return {"on": ctx.project_secrets.ready, "secrets": ctx.project_secrets.listed(key)}


def _repo(ctx: AppContext, key: Any) -> str:
    """The repository of a project: tasks work in repositories, so nothing else has keys."""
    folder = _one(ctx, str(key or ""))
    if projects.is_local(folder["key"]) or folder.get("kind"):
        raise ProjectError("gone", 404)
    return repo_key(folder["key"])


@router.get("/secrets")
async def secrets(key: str = Query("", max_length=300), ctx: AppContext = CTX):
    return private(await _run(ctx, lambda: _secrets(ctx, _repo(ctx, key))))


@router.post("/secrets")
async def keep_secret(request: Request, ctx: AppContext = CTX):
    """{key, name, value}: a new one, or a new value for the one with that name. No answer has a value."""
    body = await sent(request, ctx)

    def go() -> dict[str, Any]:
        repo = _repo(ctx, body.get("key"))
        ctx.project_secrets.put(repo, body.get("name"), body.get("value"))
        return _secrets(ctx, repo)
    return private(await _run(ctx, go))


@router.post("/secrets/remove")
async def remove_secret(request: Request, ctx: AppContext = CTX):
    body = await sent(request, ctx)

    def go() -> dict[str, Any]:
        repo = _repo(ctx, body.get("key"))
        ctx.project_secrets.remove(repo, body.get("name"))
        return _secrets(ctx, repo)
    return private(await _run(ctx, go))


# ------------------------------------------------------------------ adding one

def _new_folder(ctx: AppContext, body: dict[str, Any]) -> tuple[Path, Path]:
    """(the root, the folder it goes in) for one that is made here."""
    root, parent = projects.place(ctx.settings, str(body.get("root") or ""), str(body.get("path") or ""))
    around = next((p for p in (parent, *parent.parents) if (p == root or p.is_relative_to(root)) and workbench.is_repo(p)), None)
    if around:
        raise ProjectError("in_repo", name=around.name)
    return root, parent


@router.post("/add")
async def add(request: Request, ctx: AppContext = CTX):
    """A folder of his computer: {root, path, git}."""
    body = await sent(request, ctx)

    def run() -> str:
        _root, path = projects.place(ctx.settings, str(body.get("root") or ""), str(body.get("path") or ""))
        ctx.runner.repos.forget()
        return projects.add(ctx.settings, path, _known(ctx), git=body.get("git") is True)
    return private({"key": await _run(ctx, run)}, 201)


@router.post("/new")
async def new(request: Request, ctx: AppContext = CTX):
    """An empty project: {root, path, name}."""
    body = await sent(request, ctx)

    def run() -> dict[str, Any]:
        _root, parent = _new_folder(ctx, body)
        name = projects.clean_name(body.get("name"))
        path, why = project_sources.create(parent, name)
        key = projects.add(ctx.settings, path, _known(ctx), name=name if name != path.name else "")
        return {"key": key, "note": said(ctx, WorkbenchError(why)) if why else ""}
    return private(await _run(ctx, run), 201)


@router.post("/clone")
async def clone(request: Request, ctx: AppContext = CTX):
    """A repository of GitHub: {repo, root, path, name}. It is made in the background; `/clones` says how it goes."""
    body = await sent(request, ctx)

    def run() -> dict[str, Any]:
        repo = project_sources.repo_of(body.get("repo"))
        ctx.runner.repos.forget()
        there = next((f for f in _mine(ctx) if f["key"] == repo.lower()), None)
        if there:
            return {"there": there["key"], "detail": said(ctx, ProjectError("have", repo=repo, path=there["path"]))}
        root, parent = _new_folder(ctx, body)
        name = projects.folder_name(body.get("name") or repo.split("/")[1])
        return _clone_view(ctx, ctx.clones.start(repo, parent / name, root))
    done = await _run(ctx, run)
    return private(done, 409 if "there" in done else 202)


@router.post("/clones/{id_}/{what}")
async def clone_end(request: Request, id_: str, what: str, ctx: AppContext = CTX):
    """`cancel` one, or `forget` one that ended."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if what not in ("cancel", "forget"):
        raise HTTPException(404, ctx.t["cp_err_gone"])
    found = await _run(ctx, ctx.clones.get, id_)
    if what == "cancel":
        await asyncio.to_thread(found.stop, "cancelled")
    else:
        ctx.clones.forget(id_)
    return private(_clone_view(ctx, found))


def cloned(ctx: AppContext, done: project_sources.Clone) -> str:
    """A whole clone goes on the list. It runs in the clone's thread."""
    key = projects.add(ctx.settings, done.target, _known(ctx))
    ctx.runner.repos.forget()
    return key


# ------------------------------------------------------------------ on GitHub

def _standing(ctx: AppContext, key: str) -> tuple[dict[str, Any], dict[str, Any]]:
    folder = _one(ctx, key)
    if not projects.is_local(key):
        raise ProjectError("has_origin", repo=key)
    found = project_sources.standing(Path(folder["path"]))
    if any(f.get("kind") == "copy" and f["key"].startswith(key + "@") for f in ctx.chat_folders()):
        found["why"] = found["why"] or "copies"
    return folder, found


def _stops(ctx: AppContext, found: dict[str, Any]) -> str:
    names = [*found["keys"], *found["old_keys"]]
    shown = ", ".join(names[:6]) + (f" (+{len(names) - 6})" if len(names) > 6 else "")
    return (ctx.t.get("cp_err_" + found["why"]) or ctx.t["wb_err_" + found["why"]]).format(repo=found.get("repo") or "origin", names=shown)


@router.get("/publish")
async def publish_look(key: str = Query("", max_length=300), ctx: AppContext = CTX):
    """What the page says before he presses: the account, the name, what would go and what stops it."""
    folder, found = await _run(ctx, _standing, ctx, key)
    text = _stops(ctx, found) if found["why"] else ""
    try:
        account = "" if found["why"] else await ctx.pulls.me()
    except PullError as exc:
        found["why"], text, account = "account", refusal(ctx, exc).detail, ""
    return private({**{k: found[k] for k in ("why", "branch", "commits", "changed")}, "text": text, "account": account,
                    "name": projects.slug(Path(folder["path"]).name) or "project"})


@router.post("/publish")
async def publish(request: Request, ctx: AppContext = CTX):
    """{key, name, public}: his folder as a repository of his account. Private unless `public` is exactly true."""
    body = await sent(request, ctx)
    key, name = str(body.get("key") or ""), str(body.get("name") or "").strip()
    if projects.slug(name) != name.lower() or not name:
        raise HTTPException(400, ctx.t["cp_err_repo_name"])
    async with _publishing:
        folder, found = await _run(ctx, _standing, ctx, key)
        if found["why"]:
            raise HTTPException(409, _stops(ctx, found))
        path = Path(folder["path"])
        await _run(ctx, _quiet, ctx, path)
        try:
            repo = await ctx.pulls.create_repo(name, body.get("public") is not True)
        except PullError as exc:
            raise refusal(ctx, exc) from exc
        _log.info("A project was published on GitHub (%s)", "public" if body.get("public") is True else "private")

        def go() -> dict[str, Any]:
            wrong = project_sources.send(actions, path, repo)
            sent_to = projects.repo_at(path) == repo.lower()             # it has its address, whatever the push said
            if sent_to:
                _rekey(ctx, key, repo.lower())
            return {"key": repo.lower() if sent_to else key, "url": f"https://github.com/{repo}", "problem": ctx.t["cp_half"].format(why=said(ctx, wrong)) if wrong else ""}
        return private(await _run(ctx, go), 201)


@router.post("/link")
async def link(request: Request, ctx: AppContext = CTX):
    """He, or an agent, gave a project of this computer an address on GitHub: from his press on, Huo knows it by it."""
    body = await sent(request, ctx)
    key = str(body.get("key") or "")

    def go() -> str:
        folder = _one(ctx, key)
        repo = projects.repo_at(folder["path"]) if projects.is_local(key) else ""
        if not repo:
            raise ProjectError("asked", 400)
        other = next((f for f in _mine(ctx) if f["key"] == repo and not projects._same(f["path"], folder["path"])), None)
        if other:
            raise ProjectError("have", repo=repo, path=other["path"])
        _quiet(ctx, Path(folder["path"]))
        _rekey(ctx, key, repo)
        return repo
    return private({"key": await _run(ctx, go)})


def _quiet(ctx: AppContext, path: Path) -> None:
    busy = at_work(ctx, path)
    if busy is not None:
        raise WorkbenchError("at_work", 409, busy)


def _rekey(ctx: AppContext, old: str, new: str) -> None:
    """Its open conversations end their agents, which hold the old key; each goes on with its next message."""
    for chat in ctx.agent_chats.open_chats():
        if (getattr(chat, "folder_key", "") or getattr(chat, "_notes_folder", ("",))[0]) == old:
            ctx.agent_chats.close(chat.id)
    projects.rekey(ctx.settings.data_dir, ctx.notes, old, new)
    try:
        ctx.mcp.rekey(old, new)
    except McpError as exc:
        _log.warning("The MCP servers of a project that is on GitHub now keep its old name (%s)", exc.key)
    ctx.runner.repos.forget()


# ------------------------------------------------------------------ up to date

@router.post("/update")
async def update(request: Request, ctx: AppContext = CTX):
    """GitHub's commits, now: only forward, and only with nothing of his in the way."""
    body = await sent(request, ctx)
    key = str(body.get("key") or "")

    def go() -> int:
        folder = _one(ctx, key)
        if _is_home(ctx, folder["path"]):
            raise ProjectError("follow", 409)
        n = brought(ctx, folder, main_only=False)
        ctx.following.note(key, n)
        return n
    n = await _run(ctx, go)
    return private({"n": n, "text": _came(ctx, n)})


def brought(ctx: AppContext, folder: dict[str, Any], *, main_only: bool = True) -> int:
    path = Path(folder["path"])
    return project_sources.bring(actions, path, folder["key"], lambda: at_work(ctx, path), main_only=main_only)


def tick(ctx: AppContext) -> None:
    """Each minute: the next of the projects he told to follow GitHub."""
    follow = {key for key, row in projects.rows(ctx.settings.data_dir).items() if row["follow"]}
    if follow:
        ctx.following.tick([f for f in _mine(ctx) if f["key"] in follow and not _is_home(ctx, f["path"])])
