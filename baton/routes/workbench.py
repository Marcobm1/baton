"""HX-20: the chat's side panel asks here for the folder's changes and files.

The page names a folder by its key, one of `ctx.chat_folders()`; a path of the disk never
comes from it. Only the `POST` ones write (HX-21: commit, push, pull, pull request; HX-65: switch,
make and delete a branch), and every answer is for the owner's session (the read-only tokens have their own short list of paths).
"""

from __future__ import annotations

import asyncio
import logging
import threading
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse

from .. import branches, chat_commands, chat_files, chat_mentions, chat_skills, elsewhere, file_views, git_actions, same_computer, text_search, workbench
from ..agent_chat import CHAT_AGENTS, helpers_running
from ..agents import repo_key
from ..chat_history import text_pattern
from ..commit_writer import MAX_BODY, Writer, style_of
from ..github import GitHubError
from ..workbench import WorkbenchError
from .deps import CTX, AppContext

log = logging.getLogger(__name__)
router = APIRouter()
names = workbench.Names()
inside_files = text_search.TextSearch(names)
actions = git_actions.Actions()

FOLDER = Query("", max_length=300)
PATH = Query("", max_length=1000)
SCOPES = ("working", "branch", "turn", "commit")
ATTACHED = "attached:"


async def folder_of(ctx: AppContext, key: str) -> Path:
    """The folder behind a key of the page, links resolved as for the agent that works in it."""
    folders = {f["key"]: f["path"] for f in await asyncio.to_thread(ctx.chat_folders)}
    path = folders.get(key)
    if path is None or not Path(path).is_dir():
        raise HTTPException(404, ctx.t["wb_err_folder"])
    return Path(path)


async def answer(ctx: AppContext, fn: Callable[..., Any], *args: Any) -> Any:
    """Run a reader off the event loop; its error becomes the page's text."""
    try:
        return await asyncio.to_thread(fn, *args)
    except WorkbenchError as exc:
        raise HTTPException(exc.status, ctx.t.get("wb_err_" + exc.key, exc.key)) from exc


def here(request: Request) -> bool:
    return same_computer.is_here(request.client.host if request.client else "", request.headers.get("x-forwarded-for", ""))


async def to_read(ctx: AppContext, request: Request, key: str, path: str) -> tuple[Path, str]:
    """HX-92: (folder, path in it) of a file the panel only reads: one of a folder, one that went with a
    message (`attached:<chat>`), or one outside that he opened by hand (`outside:<ticket>`, here only)."""
    if key.startswith(ATTACHED):
        found = await asyncio.to_thread(chat_files.find, ctx.settings.data_dir, f"{key.removeprefix(ATTACHED)}/{path}")
        if found is None:
            raise HTTPException(404, ctx.t["wb_err_gone"])
        return found[0].parent, found[0].name
    if key.startswith(elsewhere.PREFIX):
        if not here(request):
            raise HTTPException(404, ctx.t["wb_err_folder"])
        real = await answer(ctx, ctx.elsewhere.file, key, path)
        return real.parent, real.name
    return await folder_of(ctx, key), path


def private(data: Any) -> JSONResponse:
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@dataclass
class Compared:
    """What Changes compares: `at` is the turn, the commit, or the branch or commit he chose as the
    other side (HX-65); without it, the latest turn and the main branch."""

    scope: str = "working"
    thread: str = ""
    at: str = Query("", max_length=300)
    exact: bool = False
    committed: bool = False


COMPARED = Depends(Compared)


async def _pair(ctx: AppContext, folder: Path, asked: Compared) -> tuple[str, str, dict[str, Any]]:
    """(base, to, what the answer adds) for the readers. No base: they work it out."""
    if asked.scope not in SCOPES:
        raise HTTPException(400, ctx.t["wb_err_path"])
    if asked.scope == "turn":
        if asked.at and not asked.at.isdecimal():
            raise HTTPException(404, ctx.t["wb_err_turn"])
        pair = await asyncio.to_thread(ctx.checkpoints.pair, asked.thread, int(asked.at or 0)) if asked.thread else None
        if pair is None:
            raise HTTPException(404, ctx.t["wb_err_turn"])
        return *pair, {}
    if asked.scope == "commit":
        found = await answer(ctx, branches.commit, folder, asked.at)
        return found["base"], found["sha"], {"commit": found}
    if asked.scope == "branch" and workbench.is_repo(folder):
        base, to, name = await answer(ctx, lambda: branches.against(folder, asked.at, exact=asked.exact, committed=asked.committed))
        return base, to, {"base": name}
    return "", "", {}


@router.get("/api/workbench/editor")
async def editor_path(request: Request, folder: str = FOLDER, path: str = Query("", max_length=1000), ctx: AppContext = CTX):
    """HX-40: where a file (or the folder) is on this disk, for the link that opens it in his
    editor. Only for a browser on this computer: anywhere else the path is of no use."""
    if not here(request):
        raise HTTPException(404, ctx.t["wb_err_folder"])
    where = await folder_of(ctx, folder)
    return private({"path": str(await answer(ctx, workbench.inside, where, path) if path else where)})


@router.get("/api/workbench/path")
async def folder_path(folder: str = FOLDER, ctx: AppContext = CTX):
    """HX-88: where the folder of a conversation is, to copy it."""
    return private({"path": str(await folder_of(ctx, folder))})


@router.get("/api/workbench/changes")
async def changes(folder: str = FOLDER, asked: Compared = COMPARED, spaces: bool = True, ctx: AppContext = CTX):
    path = await folder_of(ctx, folder)
    base, to, more = await _pair(ctx, path, asked)
    if asked.scope == "branch" and asked.at:
        more["main"] = await answer(ctx, workbench.main_branch, path)          # to go back to it
    return private({**await answer(ctx, lambda: workbench.changes(path, asked.scope, base, to, spaces=spaces)), **more})


@router.get("/api/workbench/git-lines")
async def git_lines_new(folder: str = FOLDER, ctx: AppContext = CTX):
    """GN-235: what is new there and would make git run a program. Asked at the end of each turn."""
    return private(await answer(ctx, ctx.git_lines.look, await folder_of(ctx, folder)))


@router.post("/api/workbench/git-lines")
async def git_lines_answer(request: Request, ctx: AppContext = CTX):
    """GN-235: what is new in the git config goes, or it is his. Only what the page showed."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["wb_err_path"])
    path = await folder_of(ctx, str(body.get("folder") or ""))
    if not isinstance(body.get("mine"), bool):
        raise HTTPException(400, ctx.t["wb_err_path"])
    await answer(ctx, lambda: ctx.git_lines.answer(path, str(body.get("stamp") or ""), mine=body["mine"]))
    asyncio.get_running_loop().run_in_executor(None, ctx.runner.dispatch)       # its tasks waited for this
    return private({"ok": True})


@router.get("/api/workbench/patch")
async def patch(folder: str = FOLDER, path: str = PATH, asked: Compared = COMPARED, spaces: bool = True, ctx: AppContext = CTX):
    where = await folder_of(ctx, folder)
    base, to, _more = await _pair(ctx, where, asked)
    return private(await answer(ctx, lambda: workbench.patch(where, path, asked.scope, base, to, spaces=spaces)))


@router.get("/api/workbench/turns")
async def turns(thread: str = Query("", max_length=100), ctx: AppContext = CTX):
    """HX-65: the turns of a conversation, to see what each one changed."""
    found = await asyncio.to_thread(ctx.chat_history.get_thread, thread) if thread else None
    return private({"turns": await asyncio.to_thread(ctx.checkpoints.listed, found) if found else []})


@router.get("/api/workbench/files")
async def files(folder: str = FOLDER, path: str = PATH, ctx: AppContext = CTX):
    where = await folder_of(ctx, folder)
    return private(await answer(ctx, workbench.list_dir, where, path))


@router.get("/api/workbench/search")
async def search(folder: str = FOLDER, q: str = Query("", max_length=200), folders: bool = False,
                 ctx: AppContext = CTX):
    where = await folder_of(ctx, folder)
    return private({"files": await answer(ctx, names.search, where, q, 40, folders)})


@router.get("/api/workbench/find")
async def find(request: Request, folder: str = FOLDER, q: str = Query("", max_length=200), case: bool = False, word: bool = False,
               regex: bool = False, only: str = Query("", max_length=300), skip: str = Query("", max_length=300), ctx: AppContext = CTX):
    """HX-72: `q` inside the files. It stops when the page that asked goes: he typed something else."""
    where, stop = await folder_of(ctx, folder), threading.Event()
    job = asyncio.create_task(answer(ctx, lambda: inside_files.run(where, q, case=case, word=word, regex=regex, only=only, skip=skip, stop=stop)))
    left = asyncio.create_task(_left(request))
    try:
        await asyncio.wait({job, left}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        stop.set()
        left.cancel()
    return private(await job)


async def _left(request: Request) -> None:
    """Until the page that asked is gone. `is_disconnected()` never says so behind the app's own middleware."""
    while (await request.receive())["type"] != "http.disconnect":
        continue


@router.get("/api/workbench/said")
async def said(folder: str = FOLDER, name: Annotated[list[str], Query(max_length=60)] = [], ctx: AppContext = CTX):  # noqa: B006
    """HX-55: which of the names in an answer are files of the folder, and where."""
    where = await folder_of(ctx, folder)

    def look() -> dict[str, Any]:
        found = {n: names.said(where, n) for n in dict.fromkeys(n[:500] for n in name)}
        return {n: f for n, f in found.items() if f}
    return private({"found": await answer(ctx, look)})


@router.get("/api/workbench/mentions")
async def mentions(folder: str = FOLDER, q: str = Query("", max_length=200), ctx: AppContext = CTX):
    """HX-53: the conversations and the other folders whose name has `q`, for the "@" menu."""
    await folder_of(ctx, folder)
    pattern = text_pattern(q.strip())
    threads = await asyncio.to_thread(ctx.chat_history.list_threads, limit=300)
    chats = [{"id": t["id"], "title": t["title"], "about": t["folder_label"] or t["folder_key"] or t["agent"]}
             for t in threads if t["title"] and t["msg_count"] and pattern.search(t["title"])]
    known = [{"name": str(f["label"]), "path": str(f["path"])} for f in await asyncio.to_thread(ctx.chat_folders)
             if f["key"] != folder and f.get("kind") != "copy" and pattern.search(str(f["label"]))]
    return private({"chats": chats[:chat_mentions.LISTED], "folders": known[:chat_mentions.LISTED] if q.strip() else []})


@router.get("/api/workbench/pulls")
async def pulls(folder: str = FOLDER, q: str = Query("", max_length=100), ctx: AppContext = CTX):
    """HX-53: the open pull requests of the folder's repository, for the "#" menu."""
    await folder_of(ctx, folder)
    repo = repo_key(folder)
    found = await ctx.hub.open_pulls(repo) if repo.count("/") == 1 else []      # his own folders have no repository
    return private({"pulls": chat_mentions.pulls(found, repo, q)})


@router.get("/api/workbench/commands")
async def commands(folder: str = FOLDER, agent: str = Query("", max_length=40), ctx: AppContext = CTX):
    """HX-25: the commands and skills this agent last said it has in this folder."""
    if agent not in CHAT_AGENTS:
        raise HTTPException(404, ctx.t["wb_err_path"])
    await folder_of(ctx, folder)
    found = await asyncio.to_thread(chat_commands.kept, ctx.settings.data_dir, agent, folder)
    return private({"sign": "$" if agent == "codex" else "/", "commands": found})


@router.get("/api/workbench/skills")
async def skills(folder: str = FOLDER, q: str = Query("", max_length=80), name: str = Query("", max_length=80), ctx: AppContext = CTX):
    """HX-92: the skills whose name has `q`, for ":" in the message box; with `name`, what that one says."""
    where = await folder_of(ctx, folder)
    if not name:
        return private({"skills": await asyncio.to_thread(chat_skills.listed, where, q.strip())})
    text = await asyncio.to_thread(chat_skills.text, where, name)
    if not text:
        raise HTTPException(404, ctx.t["wb_err_skill"])
    return private({"text": text})


@router.get("/api/workbench/file")
async def file(request: Request, folder: str = FOLDER, path: str = PATH, whole: bool = False, ctx: AppContext = CTX):
    where, path = await to_read(ctx, request, folder, path)
    got = await answer(ctx, workbench.read_file, where, path, whole)
    return private({**got, "mark": ""} if folder.startswith((ATTACHED, elsewhere.PREFIX)) else got)       # no mark, no editing


@router.post("/api/workbench/outside")
async def outside_file(request: Request, ctx: AppContext = CTX):
    """HX-92: a file outside the folder, to read. {path} -> its whole path, to show him; {ask} -> he said
    yes to that one, and the page gets the ticket for it."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if not here(request):
        raise HTTPException(403, ctx.t["wb_err_not_here"])
    try:
        body = await request.json()
    except ValueError:
        body = None
    said = body if isinstance(body, dict) else {}
    if isinstance(said.get("ask"), str):
        return private(await answer(ctx, ctx.elsewhere.open, said["ask"]))
    if not isinstance(said.get("path"), str):
        raise HTTPException(400, ctx.t["wb_err_full_path"])
    return private(await answer(ctx, ctx.elsewhere.ask, said["path"]))


@router.post("/api/workbench/file")
async def file_save(request: Request, ctx: AppContext = CTX):
    """HX-56: a file he edited in the panel, saved only over the one he saw."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not all(isinstance(body.get(k), str) for k in ("folder", "path", "text", "mark")) or not body["mark"]:
        raise HTTPException(400, ctx.t["wb_err_path"])
    where = await folder_of(ctx, body["folder"])
    return private(await answer(ctx, file_views.write, where, body["path"], body["text"], body["mark"]))


@router.post("/api/workbench/new")
async def file_new(request: Request, ctx: AppContext = CTX):
    """HX-83: an answer he keeps as a file of the folder."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not all(isinstance(body.get(k), str) for k in ("folder", "path", "text")):
        raise HTTPException(400, ctx.t["wb_err_path"])
    where = await folder_of(ctx, body["folder"])
    return JSONResponse(await answer(ctx, file_views.create, where, body["path"], body["text"]), status_code=201, headers={"Cache-Control": "no-store"})


@router.get("/api/workbench/raw")
async def raw(request: Request, folder: str = FOLDER, path: str = PATH, download: bool = False, ctx: AppContext = CTX):
    """The file as it is: a PDF, sound or video to show, or any file to keep."""
    where, path = await to_read(ctx, request, folder, path)
    target, mime = await answer(ctx, file_views.raw, where, path)
    shown = not download and mime != "application/octet-stream"
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
    if mime != "application/pdf":                  # the browser's own PDF reader does not open under one
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; media-src 'self'; sandbox"
    return FileResponse(target, media_type=mime, filename=chat_files.shown_name(target.name) if folder.startswith(ATTACHED) else target.name, headers=headers,
                        content_disposition_type="inline" if shown else "attachment")


@router.get("/api/workbench/image")
async def image(request: Request, folder: str = FOLDER, path: str = PATH, ctx: AppContext = CTX):
    where, path = await to_read(ctx, request, folder, path)
    target, mime = await answer(ctx, lambda: workbench.image(where, workbench.named(where, path)))
    return FileResponse(target, media_type=mime, headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


# ------------------------------------------------------------------ git (HX-21)

def error_text(ctx: AppContext, exc: WorkbenchError) -> str:
    text = ctx.t.get("wb_err_" + exc.key, exc.key)
    if exc.key.startswith("hook_"):
        return text.replace("{hook}", exc.detail)
    return f"{text} {exc.detail}" if exc.key in ("git", "pr") and exc.detail else text


async def _git_state(ctx: AppContext, folder: str, path: Path) -> dict[str, Any]:
    found = await answer(ctx, git_actions.state, path)
    pull = None
    if found.get("repo") and found["branch"] and not found["is_main"]:
        for p in await ctx.hub.open_pulls(found["repo"]):
            if p.get("head") == found["branch"] and not p.get("fork"):
                pull = {"number": p["number"], "url": f"https://github.com/{found['repo']}/pull/{p['number']}"}
    offer = git_actions.offer(found, pull)
    return {**found, "pull": pull, "next": offer["main"], "why": offer["why"], "can": offer["can"],
            "doing": actions.doing(path), "stoppable": actions.can_stop(path)}


@router.get("/api/workbench/git")
async def git_state(folder: str = FOLDER, ctx: AppContext = CTX):
    """What the Git button offers for this folder. Reads only."""
    return private(await _git_state(ctx, folder, await folder_of(ctx, folder)))


@router.post("/api/workbench/git")
async def git_action(request: Request, ctx: AppContext = CTX):
    """One of the button's actions, by the owner's click. The answer says what was done, also
    when a later step failed; the page that asked may be gone by then."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["wb_err_path"])
    key, action, message = str(body.get("folder") or ""), str(body.get("action") or ""), body.get("message") or ""
    paths = body.get("paths") or []
    if not isinstance(message, str) or not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        raise HTTPException(400, ctx.t["wb_err_path"])
    path = await folder_of(ctx, key)
    if action == "fetch":
        # The page asks by itself: without a connection the state is simply the last known one.
        known, reason = [], ""
        try:
            await asyncio.to_thread(git_actions.check, path, key, True)
            await asyncio.to_thread(git_actions.fetch, path, prune=body.get("prune") is True)
            known = ["fetch"]
        except WorkbenchError as exc:
            log.info("Git actions: nothing was fetched (%s)", exc.key)
            reason = exc.key
        return private({"done": known, "why": reason, "state": await _git_state(ctx, key, path)})
    if action == "stop":                                            # HX-89: what runs there now, from this page or another
        done = await answer(ctx, actions.stop, path)
        return private({"done": done.get("done", []), "said": _halted(ctx, done), "state": await _git_state(ctx, key, path)})
    title, text = body.get("title") or "", body.get("text") or ""
    if not isinstance(title, str) or not isinstance(text, str) or len(text) > MAX_BODY:
        raise HTTPException(400, ctx.t["wb_err_path"])
    if body.get("all") is True:
        paths = await answer(ctx, git_actions.every_file, path)
    plain = ctx.notifier.plain
    writer = Writer(lambda: plain.queue, plain.skip_reason, style=await asyncio.to_thread(style_of, ctx.settings.data_dir, key))
    words = {"title": " ".join(title.split())[:250], "text": text.replace("\r\n", "\n").strip()}

    def github(do: Callable[[], Any]) -> Any:
        try:
            return do()
        except (GitHubError, httpx.HTTPError) as exc:
            log.warning("Git actions: the pull request was not opened (%s)", type(exc).__name__)
            raise WorkbenchError("pr", 502, str(exc) if isinstance(exc, GitHubError) else "") from exc

    def write_pull(where: Path) -> None:
        """What he left empty of its title and its description (HX-89)."""
        words["base"] = github(lambda: ctx.hub.default_branch(git_actions.state(where)["repo"]))
        if not words["title"] or not words["text"]:
            title, text = writer.pull(where, words["base"])
            words.update(title=words["title"] or title, text=words["text"] or text)

    def open_pull(where: Path) -> dict[str, Any]:
        found, draft = git_actions.state(where), body.get("draft") is True
        made = github(lambda: ctx.hub.open_pull(found["repo"], found["branch"], words["base"], words["title"], words["text"], draft=draft))
        ctx.hub.invalidate_pulls(found["repo"])
        return {"url": made["url"], **({"not_draft": True} if draft and not made["draft"] else {})}

    if action == "pull_text":                                       # to look at it, and change it, before there is one
        def draft() -> dict[str, Any]:
            git_actions.check(path, key)
            if not git_actions.state(path).get("repo"):
                raise WorkbenchError("no_origin", 409)
            words.update(title="", text="")
            write_pull(path)
            return {"title": words["title"], "text": words["text"], "base": words["base"]}
        try:
            return private(await asyncio.to_thread(draft))
        except WorkbenchError as exc:
            raise HTTPException(exc.status, error_text(ctx, exc)) from exc

    def run() -> dict[str, Any]:
        return actions.run(path, key, action, paths=paths, message=message, branch=body.get("branch") is True,
                           write_message=writer.message, open_pull=open_pull, write_pull=write_pull)

    done = await answer(ctx, run)
    error = done.pop("error", None)
    if error is not None:
        done["detail"] = error_text(ctx, error)
        done["terminal"] = error.key.startswith("hook_")            # he can answer it there
        return JSONResponse(done, status_code=error.status, headers={"Cache-Control": "no-store"})
    return private({**done, "said": _halted(ctx, done), "state": await _git_state(ctx, key, path)})


def _halted(ctx: AppContext, done: dict[str, Any]) -> str:
    """What is true of an action he stopped, "" of one that ended by itself."""
    if not done:
        return ctx.t["wb_git_halt_soon"]                            # a program that takes its time to end
    return ctx.t["wb_git_halt_" + done["halted"]] if done.get("halted") else ""


# ------------------------------------------------------------------ branches and commits (HX-65)

@router.get("/api/workbench/branches")
async def branch_list(folder: str = FOLDER, q: str = Query("", max_length=200), limit: int = branches.LISTED, both: bool = False,
                      ctx: AppContext = CTX):
    return private(await answer(ctx, branches.every, await folder_of(ctx, folder), q, limit, both))


@router.get("/api/workbench/commits")
async def commit_list(folder: str = FOLDER, ref: str = Query("", max_length=300), q: str = Query("", max_length=200),
                      skip: int = 0, limit: int = branches.COMMITS, ctx: AppContext = CTX):
    return private(await answer(ctx, branches.commits, await folder_of(ctx, folder), ref, q, skip, limit))


def at_work(ctx: AppContext, folder: Path) -> str | None:
    """The name of a conversation whose agent is working on these files now, or None: a branch that
    changes under it would mix two versions of them. A task has a folder of its own, except in a
    work folder."""
    here = Path(os.path.realpath(folder))
    for chat in ctx.agent_chats.open_chats():
        if getattr(chat, "alive", True) and (chat.busy or chat.pending or helpers_running(chat)):
            there = Path(os.path.realpath(chat.folder))
            if there.is_relative_to(here) or here.is_relative_to(there):
                thread = ctx.chat_history.get_thread(str(getattr(chat, "_thread_id", "") or ""))
                return str((thread or {}).get("title") or ctx.t["chat_untitled"])
    inside = {f["key"] for f in ctx.work_folders() if here.is_relative_to(os.path.realpath(f["path"]))}
    return next((task.title for task in ctx.store.all() if task.status == "running" and task.repo in inside), None) if inside else None


@router.post("/api/workbench/branches")
async def branch_act(request: Request, ctx: AppContext = CTX):
    """Switch, make or delete a branch, by his click. A refusal says the ways out it has: `copy`,
    work on that branch in a copy apart, and `commit`, keep what is not in a commit first."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or not all(isinstance(body.get(k, ""), str) for k in ("folder", "action", "ref", "name")):
        raise HTTPException(400, ctx.t["wb_err_path"])
    key, action, go = body.get("folder", ""), body.get("action", ""), body.get("go") is not False
    path = await folder_of(ctx, key)

    def run() -> dict[str, Any]:
        if action != "delete" and go:
            if os.path.realpath(path) == os.path.realpath(ctx.updater.root):
                raise WorkbenchError("own_home", 409)           # its pages and its updates come from these files
            busy = at_work(ctx, path)
            if busy is not None:
                raise WorkbenchError("at_work", 409, busy)
        done = branches.act(actions, path, action, ref=body.get("ref", ""), name=body.get("name", ""), go=go)
        names.forget(path)
        return done

    try:
        return private(await asyncio.to_thread(run))
    except WorkbenchError as exc:
        log.info("Branches: %s was refused (%s)", action, exc.key)
        folders = {f["key"]: f for f in await asyncio.to_thread(ctx.chat_folders)}
        ways = {"in_the_way": ["commit", "copy"], "at_work": ["copy"], "held": ["copy"], "own_home": ["copy"]}.get(exc.key, [])
        if folders.get(key, {}).get("kind") or key == "scratch":
            ways = [w for w in ways if w != "copy"]                    # only a repository of his has copies
        text = ctx.t.get("wb_err_" + exc.key, exc.key).replace("{what}", exc.detail) if exc.key != "git" else error_text(ctx, exc)
        return JSONResponse({"detail": text, "why": exc.key, "ways": ways}, status_code=exc.status, headers={"Cache-Control": "no-store"})
