"""HX-66: the page of pull requests and issues, and what it and the chat's panel ask (`baton/pulls.py`)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .. import workbench
from ..agent_chat import CHAT_AGENTS
from ..github import GitHubError, parse_pr_url
from ..pr_patch import valid_sha
from ..pulls import PullError, as_document
from ..secret_scrub import scrub
from .deps import CTX, AppContext

_log = logging.getLogger(__name__)
router = APIRouter()
ONE = "/api/pulls/{owner}/{name}/{number}"


def private(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


def refusal(ctx: AppContext, exc: PullError) -> HTTPException:
    name = "gh_mg_" + exc.key[6:] if exc.key.startswith("merge_") else "gh_err_" + exc.key
    return HTTPException(exc.status, ctx.t[name].format(**exc.words).strip())


async def sent(request: Request, ctx: AppContext) -> dict[str, Any]:
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["gh_err_asked"])
    return body


def clone_of(ctx: AppContext, repo: str) -> str:
    """The key of his own folder of this repository, "" without one."""
    return next((key for key, path in ctx.runner.repos.all().items() if key.lower() == repo.lower() and path.is_dir()), "")


def _around(ctx: AppContext, one: dict[str, Any]) -> dict[str, Any]:
    """What Huo knows of it: his folder of the repository and the task that opened it."""
    ref = (one["repo"].lower(), one["number"])
    found = next((t for t in ctx.store.for_repo(one["repo"]) if (r := parse_pr_url(t.pr_url)) and (r[0].lower(), r[1]) == ref), None) if one["kind"] == "pr" else None
    return {"folder": clone_of(ctx, one["repo"]), "task": {"id": found.id, "title": found.title} if found else None}


async def view(ctx: AppContext, owner: str, name: str, number: int, fresh: bool = False) -> dict[str, Any]:
    one = await ctx.pulls.one(f"{owner}/{name}", number, fresh)
    return {**one, **await asyncio.to_thread(_around, ctx, one)}


# ------------------------------------------------------------------ the page

@router.get("/pulls", response_class=HTMLResponse)
async def pulls_page(request: Request, ctx: AppContext = CTX):
    return ctx.page(request, "pulls.html", "pulls", kind="pr", wb_strings={k: v for k, v in ctx.t.items() if k.startswith("wb_")})


@router.get("/issues", response_class=HTMLResponse)
async def issues_page(request: Request, ctx: AppContext = CTX):
    return ctx.page(request, "pulls.html", "pulls", kind="issue", wb_strings={k: v for k, v in ctx.t.items() if k.startswith("wb_")})


@router.get("/api/pulls/words")
async def words(ctx: AppContext = CTX):
    """The texts of `pulls.js`, apart from the chat's page, which seldom needs them. Its address has the build."""
    return JSONResponse({k[3:]: v for k, v in ctx.t.items() if k.startswith("gh_") and not k.startswith("gh_err_")},
                        headers={"Cache-Control": "private, max-age=86400"})


# ------------------------------------------------------------------ reading

@router.get("/api/pulls/list")
async def pulls_list(kind: Literal["pr", "issue"] = "pr", state: str = Query("open", max_length=20), whose: str = Query("all", max_length=20),
                     what: str = Query("", max_length=20), repo: str = Query("", max_length=150), q: str = Query("", max_length=300),
                     after: str = Query("", max_length=200), fresh: bool = False, ctx: AppContext = CTX):
    try:
        return private(await ctx.pulls.list(kind, state, whose, what, repo, q, after, fresh))
    except PullError as exc:
        raise refusal(ctx, exc) from exc


@router.get("/api/pulls/repos")
async def pulls_repos(ctx: AppContext = CTX):
    try:
        return private({"repos": await ctx.pulls.repos()})
    except PullError as exc:
        raise refusal(ctx, exc) from exc


@router.get(ONE)
async def pull_one(owner: str, name: str, number: int, fresh: bool = False, ctx: AppContext = CTX):
    try:
        return private(await view(ctx, owner, name, number, fresh))
    except PullError as exc:
        raise refusal(ctx, exc) from exc


async def _files(ctx: AppContext, owner: str, name: str, number: int, sha: str) -> dict[str, Any]:
    if not valid_sha(sha):
        raise HTTPException(400, ctx.t["gh_err_asked"])
    one = await ctx.pulls.one(f"{owner}/{name}", number)
    if one["kind"] != "pr":
        raise PullError("gone", 404)
    got = await ctx.hub.pull_files(one["repo"], number, sha)
    if got["error"]:
        raise PullError("unreached", 502)
    return got


@router.get(ONE + "/files")
async def pull_files(owner: str, name: str, number: int, sha: str = "", ctx: AppContext = CTX):
    """What it changes at one commit, without the lines: each file brings its own when it opens (GN-84)."""
    try:
        got = await _files(ctx, owner, name, number, sha)
    except PullError as exc:
        raise refusal(ctx, exc) from exc
    kinds = {"added": "new", "removed": "deleted"}
    return private({"sha": got["sha"], "more": got["capped"], "files": [
        {"path": f["path"], "from": f["previous_path"], "kind": kinds.get(f["status"], "modified"), "ins": f["additions"], "del": f["deletions"],
         "group": f["kind"]} for f in got["files"]]})


@router.get(ONE + "/patch")
async def pull_patch(owner: str, name: str, number: int, sha: str = "", path: str = Query("", max_length=1000), ctx: AppContext = CTX):
    try:
        found = ctx.hub.cached_pull_file(f"{owner}/{name}", number, sha, path)
        if found is None:
            await _files(ctx, owner, name, number, sha)
            found = ctx.hub.cached_pull_file(f"{owner}/{name}", number, sha, path)
        if found is None:
            raise PullError("gone", 404)
    except PullError as exc:
        raise refusal(ctx, exc) from exc
    if not found["patch"]:
        return private({"rows": [], "binary": False, "cut": found["missing"] == "too_large", "why": found["missing"]})
    return private(workbench.patch_rows(found["patch"]))


@router.get(ONE + "/logs")
async def pull_logs(owner: str, name: str, number: int, sha: str = "", ctx: AppContext = CTX):
    """The end of each failed job's log, as on a task's page (TL-22)."""
    try:
        one = await ctx.pulls.one(f"{owner}/{name}", number)
        if one["kind"] != "pr" or sha != one["sha"]:
            raise PullError("moved", 409)
        logs = await asyncio.to_thread(ctx.hub.failed_logs, one["repo"], sha)
    except PullError as exc:
        raise refusal(ctx, exc) from exc
    except (GitHubError, httpx.HTTPError) as exc:
        _log.warning("The logs of a pull request could not be read (%s)", type(exc).__name__)
        raise refusal(ctx, PullError("unreached", 502)) from exc
    return private({"logs": [{"job": x["job"], "tail": scrub(x["tail"])} for x in logs]})


async def brought(ctx: AppContext, about: str) -> tuple[str, list[dict[str, str]], str]:
    """"Work on this" (`/chat?about=owner/repo#12`): the message, the issue or the pull request as a document,
    and his folder of the repository. Read from GitHub here: nothing of it comes in the address."""
    repo, _, number = about.partition("#")
    if repo.count("/") != 1 or not number.isdecimal():
        return "", [], ""
    try:
        one = await view(ctx, *repo.split("/"), int(number))
    except PullError as exc:
        _log.info("What a chat was opened with could not be read (%s)", exc.key)
        return "", [], ""
    text = ctx.t["gh_ask_" + one["kind"]].format(what=f"{one['repo']}#{one['number']}", url=one["url"], branch=one.get("head", ""))
    return text, [as_document(one)], one["folder"]


def usual_agent(ctx: AppContext) -> str:
    """The agent of his latest conversation in a folder, for a page that opens one for him."""
    return next((t["agent"] for t in ctx.chat_history.list_threads(limit=30) if t["agent"] in CHAT_AGENTS), "claude-code")


# ------------------------------------------------------------------ his presses

@router.post(ONE + "/do/{action}")
async def pull_do(request: Request, owner: str, name: str, number: int, action: str, ctx: AppContext = CTX):
    """One change, and the pull request or issue as it is afterwards."""
    body = await sent(request, ctx)
    try:
        said = await ctx.pulls.act(f"{owner}/{name}", number, action, body)
    except PullError as exc:
        raise refusal(ctx, exc) from exc
    try:
        now = await view(ctx, owner, name, number, fresh=True)
    except PullError as exc:                    # it is done: only the new look at it failed
        _log.info("A changed pull request could not be read again (%s)", exc.key)
        now = None
    return private({"done": action, "said": said, "one": now})


@router.post("/api/pulls/{owner}/{name}/issues")
async def issue_new(request: Request, owner: str, name: str, ctx: AppContext = CTX):
    body = await sent(request, ctx)
    try:
        return private({"repo": f"{owner}/{name}", "number": await ctx.pulls.create(f"{owner}/{name}", body)}, 201)
    except PullError as exc:
        raise refusal(ctx, exc) from exc
