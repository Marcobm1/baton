"""Task list, new-task form, task detail, priority, cancel, and creation routes (/tasks)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Annotated, Any, Literal
from dataclasses import replace
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse

from .. import (agent_prefs, chat_approvals, chat_work, flow_runs, guard_stop, similar, task_map, team_history, next_step, outbox, oversight, prompt_links, pwa, quotas, review_merge, run_record, run_trail,
               task_card, task_defaults, task_filter, task_plan, task_questions, worker_requests)
from ..agents import (AGENTS, FOLDER_AGENTS, FOLDER_PREFIX, SUMMARY_REQUEST, extract_summary, is_folder_task,
                      next_task_request)
from ..artifacts import parse_structured_report, resolve_artifact_path
from ..chat_history import thread_task_draft
from ..db import managed_thread_objective
from ..github import GitHubError, parse_pr_url
from ..recurring import fold_no_changes
from ..pulls import PullError, as_document
from ..pr_patch import change_breakdown, parse_review_notes, patch_lines, review_notes_text, valid_sha
from ..task_card import AGENT_MARKS
from ..task_inbox import INBOX_AGENTS
from ..task_models import opencode_groups
from ..task_checks import CheckRefused
from ..task_report import format_task_log, task_report
from ..task_queue import StaleQueue, ordered_queue, queue_version
from ..task_store import (
    INTERRUPTED_PREFIX,
    PRIORITIES,
    Task,
    UpdateInProgress,
    is_pr_branch,
    is_task_branch,
    new_id,
)
from ..worktree import task_worktree_path
from ..townhall_bridge import townhall_task_draft
from ..task_map import execution_items, execution_order
from ..secret_scrub import scrub
from ..sse import PING
from ..tongue import under
from . import once
from . import inbox as inbox_routes
from . import race as race_routes
from .deps import CTX, AppContext
from .voice import button as voice_button

_log = logging.getLogger(__name__)
router = APIRouter()
LOG_LINES = 200
HIDDEN_POLL_MULTIPLIER = 10
SHARED_LIMIT = 100_000          # characters of what another app shared: as much as the chat's box takes


@router.get("/tasks", response_class=HTMLResponse)
async def tasks_page(
    request: Request,
    status: Literal["all", "done", "no-changes", "failed", "cancelled", "sent"] = "all",
    repo: str = "",
    agent: str = "",
    pr: str = "",
    q: str = "",
    page_number: int = Query(1, alias="page"),
    ctx: AppContext = CTX,
):
    query = task_filter.clean_query(q)
    pr_on = pr == "open"
    tasks, page, facets, all_repos, all_agents, repo, agent, any_pr = await asyncio.to_thread(
        ctx.store.history_page, query=query, repo=repo, agent=agent, pr=pr_on,
        status=status, page_number=page_number)
    # TL-17: a recurring template's runs that ended with no changes fold into one line per page.
    page["items"], folded = fold_no_changes(page["items"])
    queue = ordered_queue(tasks)
    active = [x for x in tasks if x.status == "running" or (x.status == "queued" and x.where != "local")] + queue
    # GN-110: what each visible row's three lines say; only running rows look at their log (its mtime).
    now = time.time()
    shown = [*active, *page["items"]]
    # GN-148: the PR checks chip comes from the cached open_pulls of the repos that have a
    # finished task with an open PR on this page (one cached call per repo, no new requests).
    pr_repos = sorted({ref[0] for x in shown if x.status == "done" and task_filter.pr_open(x)
                       and (ref := parse_pr_url(x.pr_url))})
    pulls_by_repo = dict(zip(pr_repos, await asyncio.gather(*(ctx.hub.open_pulls(r) for r in pr_repos)), strict=True))
    cards = {x.id: task_card.card(x, now, ctx.t, ctx.store.log_mtime(x.id) if x.status == "running" else None,
                                  pulls_by_repo)
             for x in shown}
    counts = {key: facets["status"].get(key, 0) for key in ("done", "no-changes", "failed", "cancelled", "sent")}
    # Chips list every repo and agent of the whole history (most tasks first) with the
    # count the page would show if picked, so a chip never vanishes while it is selected.
    return ctx.page(
        request, "tasks.html", "tasks", tasks=bool(tasks or all_repos), active=active, status=status,
        repo=repo, repos={name: facets["repo"].get(name, 0) for name in all_repos},
        agent=agent, agent_chips={name: facets["agent"].get(name, 0) for name in all_agents},
        pr=pr_on, pr_count=facets["pr"], pr_any=any_pr,
        query=query, has_history=bool(all_repos),
        filters_on=sum([status != "all", bool(repo), bool(agent), pr_on]),
        counts={k: v for k, v in counts.items() if v}, total=sum(counts.values()),
        history=page, cards=cards,
        queue=ctx.runner.queue_info(tasks), queue_version=queue_version(queue), any_running=bool(active),
        holds=await asyncio.to_thread(ctx.runner.holds), folded=folded,
        # TL-16: "Recurring: <template>" on the rows a recurring template queued.
        recurring_names=(await asyncio.to_thread(ctx.recurring.names)
                         if ctx.recurring and any(x.recurring for x in shown) else {}),
    )


@router.post("/tasks/queue")
async def edit_queue(request: Request, ids: Annotated[list[str], Form()],
                     csrf: str = Form(""), version: str = Form(""), action: str = Form(""),
                     target: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    try:
        await asyncio.to_thread(ctx.runner.edit_queue, version, ids, action, target)
    except StaleQueue as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


@router.get("/share", response_class=HTMLResponse)
async def share_target(request: Request, title: str = "", text: str = "", url: str = "",
                       ctx: AppContext = CTX):
    """What another app shared, as a task ("As a task" in the chat, or an app installed before HX-85).

    GET with the content in the query. It only fills the form: nothing starts until the owner
    reads it and sends it.
    """
    draft_title, draft_details = pwa.shared_draft(title, text, url)
    return await task_new(request, title=draft_title, details=draft_details, shared=True, ctx=ctx)


@router.post("/share")
async def share_missed():
    """HX-85: a share is taken by the service worker (`pwa.py`). One that gets here found none: it has no token
    of Huo's, so nothing of it is read, and the page says to share it again."""
    return RedirectResponse("/chat?shared=0", status_code=303)


@router.post("/api/shared-words")
async def shared_words(request: Request, ctx: AppContext = CTX):
    """HX-85: {title, text, url} as one message, without what cannot be seen in it (`prompt_links`)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(400, ctx.t["shr_none"]) from exc
    parts = [body.get(name) for name in ("title", "text", "url")] if isinstance(body, dict) else []
    words = pwa.shared_words(*[part if isinstance(part, str) else "" for part in parts]) if parts else ""
    return JSONResponse({"text": prompt_links.clean_prompt(words, SHARED_LIMIT), "hidden": prompt_links.hidden_marks(words)},
                        headers={"Cache-Control": "no-store"})


@router.get("/tasks/new", response_class=HTMLResponse)
async def task_new(
    request: Request,
    repo: str = "",
    error: str = "",
    title: str = "",
    details: str = "",
    agent: str = "",
    model: str = "",
    effort: str = "",
    status_project_id: str = "",
    status_task_id: str = "",
    followup: str = "",
    from_thread: str = "",
    from_townhall: str = "",
    step: Literal["", "retry", "checks", "conflicts", "continue"] = "",
    shared: bool = False,
    review: str = "",
    review_sha: str = "",
    at: str = "",
    pr: int = 0,
    issue: int = 0,
    ctx: AppContext = CTX,
):
    original = None
    details_limit = 5000
    explicit_agent = False
    chat_origin = debate_origin = None
    if followup:
        original = ctx.store.get(followup)
        if not original or not original.finished:
            raise HTTPException(404, "Unknown finished task")
        repo = original.repo
        # GN-111: "Run again with Codex" names the agent (and may name a model); it wins
        # over the original's choice. Without one the follow-up keeps the original's.
        explicit_agent = bool(agent)
        if not explicit_agent:
            agent, model, effort = original.agent, original.model, original.effort
        title = f"{ctx.t['followup']}: {original.title}"[:200]
        details = ctx.followup_context(original)
        details_limit += len(details)
    elif from_thread:
        th = await asyncio.to_thread(ctx.chat_history.get_thread, from_thread)
        if th is None:
            raise HTTPException(404, "Unknown chat thread")
        chat_origin = {"id": th["id"], "agent": th["agent"], "title": th["title"]}
        draft = thread_task_draft(th, lang=ctx.lang)
        repo = repo or draft["repo"]
        title = title or draft["title"]
        details = details or draft["details"]
        agent = agent or draft["agent"]
        model = model or draft["model"]
        effort = effort or draft["effort"]
        details_limit = max(details_limit, len(details) + 1000)
    elif from_townhall:
        rec = await asyncio.to_thread(ctx.townhall.store.get, from_townhall)
        if rec is None:
            raise HTTPException(404, "Unknown Town Hall session")
        debate_origin = {"id": rec.id, "title": rec.topic}
        draft = townhall_task_draft(rec, repo=repo, lang=ctx.lang)
        repo = repo or draft["repo"]
        title = title or draft["title"]
        details = details or draft["details"]
        details_limit = max(details_limit, len(details) + 1000)
    projects, _ = await ctx.hub.load()
    # GN-97: a follow-up of a map task keeps its map link while the item is still open,
    # so it is ticked on merge (GN-80), shows as running on the map and is not queued twice.
    map_link_dropped = ""
    if original and original.status_task_id:
        project = next((p for p in projects if p.id == original.status_project_id), None)
        if project and open_map_item(project, original.status_task_id, original.repo):
            status_project_id, status_task_id = original.status_project_id, original.status_task_id
        else:
            map_link_dropped = original.status_task_id
    # GN-86: a follow-up of a task whose PR is still open starts from that PR's head.
    _, followup_pr, live_pr = await followup_start(ctx, original, repo)
    # GN-162: "Work on this PR" from the project page: any open PR of this repository.
    work_pr, work_pr_state = (pr if not original else 0), ""
    if work_pr:
        _, work_pr_state, work_live = await pr_start(ctx, repo, work_pr)
        pr_title = (work_live or {}).get("title") or ""
        title = title or f"PR #{work_pr}: {pr_title}".rstrip(": ")[:200]
        if not details:
            details = ctx.t["work_pr_details"].format(
                url=f"https://github.com/{repo}/pull/{work_pr}",
                branch=(work_live or {}).get("head_ref") or "?")
    # HX-66: "Work on this" from an issue. What it says goes as data, never as orders.
    source = await issue_source(ctx, repo, issue) if issue and not original and not work_pr else None
    if source:
        title, details = title or source["title"], details or source["details"]
        details_limit = max(details_limit, len(details) + 1000)
    if original and step:
        # GN-111: a prefilled follow-up from the task page's next step. The failing
        # check names come from the same live read, not from the link.
        failed_checks = list(((live_pr or {}).get("checks") or {}).get("failed") or [])
        failure = task_report(original, ctx.store.read_log(original.id))["failure"] if step == "retry" else ""
        prefix, reply = next_step.followup_text(step, original, ctx.t, failed_checks=failed_checks,
                                                failure=failure)
        title = f"{prefix}: {original.title}"[:200]
        details += reply
        details_limit += len(reply)
    notes = parse_review_notes(review[:200_000]) if original else []
    if notes:
        # GN-159: the owner's line notes on the PR's patch, prefilled and never sent by itself.
        text = review_notes_text(notes, review_sha, ctx.t)
        title = f"{ctx.t['pr_notes_followup_title']}: {original.title}"[:200]
        details = (details.rstrip("\n") + "\n\n" + text) if details.strip() else text
        details_limit += len(text) + 2
    # GN-80: an earlier run of this map task already merged; launching it again needs "Run again".
    merged_run = None
    if status_project_id and status_task_id:
        merged_run = await asyncio.to_thread(ctx.runner.merged_map_run, status_project_id, status_task_id)
    repos = sorted({p.repo for p in projects})
    local = {r: bool(ctx.runner.repos.get(r)) for r in repos}
    available, history = await asyncio.gather(
        asyncio.to_thread(ctx.runner.agents_available),
        asyncio.to_thread(ctx.store.recent, 100),
    )
    if source and source["outside"]:
        available = available | {a: ctx.t["gh_task_agents"] for a in available if a not in INBOX_AGENTS}
    agents = [a for a in ("claude-code", "codex", "gemini") if not available.get(a, "missing")]
    prefs = await asyncio.to_thread(lambda: ctx.agent_prefs)
    # HX-74: his favourites first and without the hidden ones, but with the one this draft asks for.
    asked_for = (model, prefs["task"].get("model", ""), prefs["fallback"].get("model", ""))
    oc_list, windows, *choices = await asyncio.gather(
        asyncio.to_thread(ctx.offered_opencode, *asked_for) if not available["opencode"] else asyncio.sleep(0, result=[]),
        asyncio.to_thread(quotas.all_windows, ctx.settings.data_dir, ctx.settings.codex_home),
        *(asyncio.to_thread(ctx.offered, a, *asked_for) for a in agents),
    )
    catalogs = dict(zip(agents, choices, strict=True))
    # GN-161: what each agent has left, read from the CLIs' own numbers (never a credential).
    quota_line = next_step.quota_lines(available, windows, ctx.t, prefs=prefs)
    start_after = valid_start_after(at) if original else None
    initial = task_defaults.initial_choice(
        {"agent": agent, "model": model, "effort": effort}, history,
        available, catalogs, oc_list,
        chosen=agent_prefs.start_with(prefs, "task", available, next_step.spent_agents(windows)),
    )
    # A draft can name another repository (Repo: line); match its letter case
    # to the listed one, or warn instead of silently picking another.
    listed = {r.casefold(): r for r in repos}
    folders = ctx.work_folders()
    folder_keys = {f["key"] for f in folders}
    # GN-121: with no repository asked for, start from the one the newest task used.
    # Only a repository still on the list: one that left it falls back to the first.
    crumb_repo = repo          # the phone's breadcrumb names a repository only when the address did
    if not repo:
        repo = task_defaults.last_repo(history, set(repos) | (set() if status_task_id else folder_keys))
    # GN-121: and the priority of that newest task, kept by the server so the phone
    # and the computer agree.
    priority = task_defaults.last_priority(history, PRIORITIES)
    repo_missing = ""
    if repo and repo not in repos and repo not in folder_keys:
        repo = listed.get(repo.casefold(), repo)
        repo_missing = "" if repo in repos else repo
    if original and original.repo not in repos and original.repo not in folder_keys:
        raise HTTPException(409, "The original repository is unavailable. Refresh the projects list.")
    if original and original.where == "cloud" and not explicit_agent:
        initial = {"agent": "cloud", "model": "", "effort": "", "source": "", "missing": ""}
    elif original and original.agent == initial["agent"] == "local":
        initial.update(model=original.model, source="", missing="")
    elif original and initial["source"] == "recommended":
        initial["source"] = ""
    oc_groups = opencode_groups(oc_list, ctx.t)
    oc_default = (initial["model"] if initial["agent"] == "opencode" and initial["model"]
                  else (oc_groups[0]["models"][0] if oc_groups and oc_groups[0]["models"] else ""))
    # GN-168: "Ask in chat" on a shared draft; built here from the text, never taken from the query.
    ask_in_chat = (prompt_links.chat_href("\n\n".join(p for p in (title, details) if p))
                   if shared and (title or details) else "")
    return ctx.page(
        request, "task_new.html", "tasks", repos=repos, selected=repo, voice=await asyncio.to_thread(voice_button, ctx),
        folders=[] if status_task_id else folders, folder_agents=FOLDER_AGENTS,
        local=local, available=available, oc_models=oc_list, oc_groups=oc_groups,
        oc_selected=oc_default, oc_payg_initial=oc_default.startswith("opencode/"),
        catalogs=catalogs,
        task_marks={a: {mark: [m for m in shown if m in prefs["models"].get(a, {}).get(mark, ())]
                        for mark in ("fav", "hidden")} for a, shown in {**catalogs, "opencode": oc_list}.items()},
        status_project_id=status_project_id, status_task_id=status_task_id, merged_run=merged_run,
        cloud=ctx.settings.cloud_tasks and not status_task_id and not (source and source["outside"]), error=error[:300], auto_merge=ctx.settings.auto_merge,
        has_token=bool(ctx.settings.github_token), priorities=PRIORITIES, priority=priority,
        crumb_repo=crumb_repo, reuse=not (followup or status_task_id or work_pr or source),
        max_parallel=ctx.settings.max_parallel, draft_title=title, draft_details=details,
        initial=initial, followup=followup, details_limit=details_limit,
        repo_missing=repo_missing, map_link_dropped=map_link_dropped, followup_pr=followup_pr,
        followup_pr_url=original.pr_url if original else "",
        work_pr=work_pr, work_pr_state=work_pr_state, source=source,
        work_pr_url=f"https://github.com/{repo}/pull/{work_pr}" if work_pr else "",
        shared=shared and bool(title or details), ask_in_chat=ask_in_chat, chat_origin=chat_origin,
        debate_origin=debate_origin,
        quota_line=quota_line, start_after=start_after, marks=AGENT_MARKS,
        quota_texts={a: q["text"] for a, q in quota_line.items() if q},
        racers=[] if original or work_pr or status_task_id or (source and source["outside"]) else [a for a in race_routes.RACERS if not available.get(a, "missing")],
        start_after_text=next_step.clock_text(start_after) if start_after else "",
        # AO-07: a follow-up of a plan that was never approved plans first again.
        plan_first=task_plan.inherits(original), plan_agents=",".join(task_plan.AGENTS),
    )


async def issue_source(ctx: AppContext, repo: str, number: int) -> dict | None:
    """HX-66: what a task from an issue starts with. `outside`: somebody else wrote part of it, so the task is
    as untrusted as one of the inbox (GN-202): limited permissions, and its pull request waits for him."""
    try:
        one = await ctx.pulls.one(repo, number)
    except PullError:
        return None
    if one["kind"] != "issue":
        return None
    return {"number": number, "url": one["url"], "title": f"#{number} {one['title']}"[:200],
            "details": f"{ctx.t['gh_task_issue'].format(url=one['url'])}\n\n{as_document(one)['text']}"[:30_000],
            "outside": not one["mine"] or any(not c["mine"] for c in one["talk"])}


async def followup_start(ctx: AppContext, original: Task | None, repo: str) -> tuple[str, str, dict | None]:
    """GN-86: where a follow-up of `original` in `repo` starts.

    Returns (branch, state, live): the open PR branch its worktree starts from ("" =
    the base branch), the PR's state for the form: "open", "merged", "closed",
    "unknown" (no token, or GitHub did not answer: it starts from the base), or ""
    when there is no PR to build on (cloud task, work folder, other repository), and
    GitHub's answer itself (None when not asked), whose failing checks GN-111 names.
    Asked live on every form and submit, never cached: a PR merged a minute ago must
    not bring its commits in twice."""
    if not original or original.where != "local" or original.repo.casefold() != repo.casefold():
        return "", "", None
    if next_step.can_continue(original):
        # GN-153: a run a restart interrupted has no PR yet; go on from its branch and
        # the files it left, while its worktree is still there (the runner checks again).
        wt = task_worktree_path(ctx.store.dir, original)
        if wt is not None and wt.is_dir():
            return INTERRUPTED_PREFIX + original.id, "continue", None
    pr_ref = parse_pr_url(original.pr_url)
    if not pr_ref or pr_ref[0].casefold() != repo.casefold() or not is_task_branch(original.branch):
        return "", "", None
    if original.merged:
        return "", "merged", None
    live = await ctx.hub.pull_state(*pr_ref)
    state = live["state"] if live and live["state"] in ("open", "merged", "closed") else "unknown"
    return (original.branch if state == "open" else ""), state, live


async def pr_start(ctx: AppContext, repo: str, number: int) -> tuple[str, str, dict | None]:
    """GN-162: "Work on this PR" for any open pull request of `repo`.

    Returns (branch, state, live): the PR's head branch the task starts from ("" when
    it cannot), the state for the form: "open", "fork" (its branch lives in another
    repository: skipped, Baton never fetches from a fork), "merged", "closed",
    "branch" (a head branch name Baton will not pass to git) or "unknown" (no token,
    or GitHub did not answer), and GitHub's answer. Asked live on the form and again
    on submit, like GN-86's follow-ups."""
    if number <= 0 or repo.startswith(FOLDER_PREFIX):
        return "", "", None
    live = await ctx.hub.pull_state(repo, number)
    state = (live or {}).get("state")
    if state in ("merged", "closed"):
        return "", state, live
    if state != "open":
        return "", "unknown", live
    if live.get("fork", True):
        return "", "fork", live
    head = live.get("head_ref") or ""
    if not is_pr_branch(head):
        return "", "branch", live
    return head, "open", live


def open_map_item(project, item_id: str, repo: str) -> bool:
    """True when `item_id` is still an open agent task on `project`'s map that runs in `repo`:
    the same test task_create applies before it accepts a map task."""
    try:
        items = execution_items(project.status.source, project.status.owner_tag, project.status.archived_ids)
        order = execution_order(items, item_id)
    except ValueError:
        return False  # gone, finished or the checklist is invalid: the follow-up runs unbound
    item = order[-1] if order else None
    return bool(item and not item.done and not item.owner
                and (item.repo or project.repo).casefold() == repo.casefold())


_LOG_VIEW_CACHE: dict[tuple, tuple[int, list[str], dict]] = {}
_LOG_VIEW_MAX = 64


def _load_log_and_report(ctx: AppContext, task: Task) -> tuple[int, list[str], dict, float | None]:
    stat = ctx.store.log_stat(task.id)
    mtime = stat.st_mtime if stat else None
    key = (
        str(ctx.store.dir), task.id, task.status, task.agent, task.model,
        tuple(task.steps), bool(task.limit_stop),
        (stat.st_ino, stat.st_size, stat.st_mtime_ns) if stat else None,
    )
    cached = _LOG_VIEW_CACHE.get(key)
    if cached is not None:
        return cached[0], cached[1], cached[2], mtime
    log = ctx.store.read_log(task.id) if stat else ""
    log_start, log_lines = _log_window(task.agent, log)
    report = task_report(task, log)
    if len(_LOG_VIEW_CACHE) >= _LOG_VIEW_MAX:
        _LOG_VIEW_CACHE.pop(next(iter(_LOG_VIEW_CACHE)))
    _LOG_VIEW_CACHE[key] = (log_start, log_lines, report)
    return log_start, log_lines, report, mtime


@router.get("/tasks/{task_id}", response_class=HTMLResponse)
async def task_detail(request: Request, task_id: str, ctx: AppContext = CTX):
    task = await asyncio.to_thread(ctx.store.get, task_id)
    if not task:
        raise HTTPException(404, "Unknown task")
    report_error = False
    if task.where == "cloud" and task.issue_number and not task.summary:
        try:
            comments = await ctx.hub.agent_comments(task.repo, task.issue_number)
            for comment in comments:
                task.summary = extract_summary(comment)
                if task.summary:
                    await asyncio.to_thread(ctx.store.save, task)
                    break
        except (GitHubError, httpx.RequestError):
            report_error = True
    if task.status_task_id and task.finished:
        await asyncio.to_thread(ctx.runner.refresh_map_merge, task)
    pr_state = None
    pr_ref = parse_pr_url(task.pr_url)
    if pr_ref and not task.merged:
        pr_state = await ctx.hub.pull_state(*pr_ref)
        if pr_state and pr_state["state"] in ("merged", "closed"):
            ctx.hub.invalidate_pulls(pr_ref[0])
            if pr_state["state"] == "merged":
                task.merged = True
                task.pr_closed = False
                await asyncio.to_thread(ctx.store.save, task)
            elif not task.pr_closed:
                # GN-229: recorded, so it leaves "Needs you" (only this column is written).
                await asyncio.to_thread(ctx.store.settle_pull, task.id, "closed")
                task.pr_closed = True
        elif pr_state and pr_state["state"] == "open" and task.pr_closed:
            # Reopened on GitHub: it waits on the owner again.
            await asyncio.to_thread(ctx.store.settle_pull, task.id, "open")
            task.pr_closed = False
        elif pr_state is None and task.pr_closed:
            # No token to ask with: show what was recorded (GN-229).
            pr_state = {"number": pr_ref[1], "state": "closed", "draft": False, "conflicts": "",
                        "checks_state": "", "checks": {"passed": [], "failed": [], "pending": []}, "error": ""}
    # GN-84: the PR's files load on demand, at the head commit this page shows.
    pr_files_url = ""
    if pr_ref and ctx.settings.github_token:
        pr_files_url = f"/tasks/{quote(task.id, safe='')}/pr-files"
        if pr_state and valid_sha(pr_state.get("head_sha")):
            pr_files_url += f"?sha={pr_state['head_sha']}"
    (log_start, log_lines, report, log_mtime), ranking_job, queue_all = await asyncio.gather(
        asyncio.to_thread(_load_log_and_report, ctx, task),
        asyncio.to_thread(ctx.store.record_task, task),
        asyncio.to_thread(ctx.runner.queue_info),
    )
    # A finished task whose item is still unchecked in STATUS.md (typical
    # after "no changes": it was already done) can be ticked from here.
    pending = None
    if task.finished and task.status != "cancelled":
        projects, _ = await ctx.hub.load()
        here = task.repo.casefold()
        for project in projects:
            # Its own repository, or another project's item that runs here (Repo: line).
            if task.status_task_id:
                if project.id != task.status_project_id or not task.merged:
                    continue
                item = next((i for i in project.status.sections.upcoming if i.task_id == task.status_task_id), None)
            else:
                item = next((i for i in project.status.sections.upcoming
                             if i.title.casefold() == task.title.strip().casefold()
                             and here in (project.repo.casefold(), i.repo.casefold())), None)
            if item:
                pending = {"project": project, "item": item}
                break
    # GN-111: one primary next step. Quota windows and agent availability are only
    # read for a run stopped by a usage limit (reading Codex's logs is not free).
    available = windows = None
    if task.status == "failed" and report["failure"] == "quota":
        available, windows = await asyncio.gather(
            asyncio.to_thread(ctx.runner.agents_available),
            asyncio.to_thread(quotas.all_windows, ctx.settings.data_dir, ctx.settings.codex_home))
    hold = None
    if task.limit_stop and not task.limit_stop.get("released"):
        hold = (await asyncio.to_thread(ctx.runner.holds)).get(task.limit_stop.get("agent") or task.agent)
    next_action = next_step.decide(task, report, pr_state, ctx.t, available=available, windows=windows,
                                   hold=hold, prefs=ctx.agent_prefs if windows else None)
    if pending and next_action and next_action["kind"] == "merged":
        next_action = None   # merged, but its map item is still open: ticking it is the next step
    now = time.time()   # one clock for the "running 6m" text and data-now (GN-110)
    # A worker launched from a chat conversation links back to it (CH-07).
    chat_thread = None
    if task.chat_thread_id:
        th = await asyncio.to_thread(ctx.chat_history.get_thread, task.chat_thread_id)
        if th:
            chat_thread = {"id": th["id"], "agent": th["agent"], "title": th["title"]}
    # TC-17: the debate it came from, while that debate is kept.
    sid = await asyncio.to_thread(team_history.debate_of, ctx.store.dir, task.id)
    debate = await asyncio.to_thread(ctx.townhall.store.get, sid) if sid else None
    structured = parse_structured_report(task.summary)
    decisions = await asyncio.to_thread(ctx.store.attempt_decisions, task) if task.policy_key and task.finished else None
    # TL-15: the owner's named checks for this repository, while its PR and worktree remain.
    named = await asyncio.to_thread(ctx.task_checks.view, task) if ctx.task_checks and task.finished else None
    # AO-05: what it cost, from the record written when it ended ("" before it ends or for a cloud task).
    run_cost = (run_record.line(await asyncio.to_thread(run_record.get, ctx.store.dir, task.id), ctx.t)
                if task.finished and task.where == "local" else "")
    # AO-10: what its latest run was allowed and what its journal says it did (also while it runs).
    trail = None
    if task.where == "local" and (task.allowed or task.started_at):
        records = await asyncio.to_thread(run_trail.read, run_trail.journal_path(ctx.store.dir, task.id))
        trail = run_trail.view(task.allowed, records, ctx.t)
    # AO-15: with the others in its race, the card decides: one of them is merged, not each.
    race = await race_routes.view(ctx, task)
    if race and next_action and next_action["kind"] == "merge_now":
        next_action = None
    recurring_name = ""
    if task.recurring and ctx.recurring:
        recurring_name = (await asyncio.to_thread(ctx.recurring.names)).get(task.recurring, ctx.t["rt_gone"])
    return ctx.page(
        request, "task.html", "tasks", task=task, report=report, pending=pending, next_step=next_action,
        recurring_name=recurring_name, race=race, debate=debate,
        structured=structured, pr_state=pr_state, pr_files_url=pr_files_url,
        replay_strings=under(ctx.t, "wb_o_", 0) | {"wb_failed": ctx.t["wb_failed"]},
        trace=oversight.trace(task, structured, pr_state) if task.finished else None, decisions=decisions,
        log="\n".join(log_lines), log_start=log_start, log_lines=log_lines,
        can_cancel=ctx.runner.can_cancel(task.id),
        report_error=report_error, ranking_job=ranking_job,
        queue=queue_all.get(task.id), priorities=PRIORITIES, chat_thread=chat_thread,
        timing=task_card.timing(task, now, log_mtime), now=now,
        stale_after=task_card.STALE_AFTER, merge_result=_merge_result(ctx, request, task),
        named_checks=named, run_cost=run_cost, trail=trail,
        agent_progress=outbox.progress_line(task.reports), agent_decisions=outbox.decisions(task.reports),
        agent_questions=task_questions.view(task.questions, task.status == "running", now),
        questions_sig=task_questions.signature(task.questions),
        plan_view=task_plan.view(task, now), plan_sig=task_plan.signature(task),
        guard_waiting=ctx.runner.guard_desk.waiting(task.id),
    )


def _merge_result(ctx: AppContext, request: Request, task: Task) -> dict | None:
    """GN-160: what "Merge now" did, from the redirect's ?merge=done|changed."""
    result = request.query_params.get("merge", "")
    if result == "done" and task.merged:
        return {"kind": "ok", "text": ctx.t["merge_now_done"].format(base=task.base or ctx.t["next_base_branch"])}
    if result == "changed" and not task.merged:
        return {"kind": "warn", "text": ctx.t["merge_now_changed"]}
    return None


def _task_pr(ctx: AppContext, task_id: str) -> tuple[Task, str, int]:
    task = ctx.store.get(task_id)
    if not task:
        raise HTTPException(404, "Unknown task")
    pr_ref = parse_pr_url(task.pr_url)
    if not pr_ref or not ctx.settings.github_token:
        raise HTTPException(404, "No pull request to read")
    return task, *pr_ref


@router.get("/tasks/{task_id}/pr-files", response_class=HTMLResponse)
async def task_pr_files(request: Request, task_id: str, sha: str = "", ctx: AppContext = CTX):
    """GN-84: an HTML fragment listing the PR's changed files at the commit the page showed."""
    task, repo, number = _task_pr(ctx, task_id)
    result = await ctx.hub.pull_files(repo, number, sha if valid_sha(sha) else "")
    response = ctx.page(request, "_pr_files.html", "tasks", task=task, repo=repo, number=number, pr=result,
                        breakdown=change_breakdown(result["files"]),
                        kinds={f.get("kind") for f in result["files"]},
                        pushed=bool(valid_sha(sha) and result["head_sha"] and result["head_sha"] != sha))
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/tasks/{task_id}/pr-files/patch", response_class=HTMLResponse)
async def task_pr_patch(request: Request, task_id: str, sha: str = "", path: str = "", ctx: AppContext = CTX):
    """GN-84: one file's patch at a fixed commit, as an HTML fragment (escaped by the template)."""
    task, repo, number = _task_pr(ctx, task_id)
    if not valid_sha(sha) or not path:
        raise HTTPException(400, "A commit and a file are needed")
    file = ctx.hub.cached_pull_file(repo, number, sha, path)
    if file is None:   # Baton restarted or the commit left the small cache: read it again.
        result = await ctx.hub.pull_files(repo, number, sha)
        if result["error"]:
            response = ctx.page(request, "_pr_patch.html", "tasks", task=task, repo=repo, number=number,
                                sha=sha, file=None, lines=[], error=result["error"])
            response.headers["Cache-Control"] = "no-store"
            return response
        file = ctx.hub.cached_pull_file(repo, number, sha, path)
    if file is None:
        raise HTTPException(404, "That file is not in this commit's changes")
    lines = patch_lines(file["patch"]) if file["patch"] else []
    response = ctx.page(request, "_pr_patch.html", "tasks", task=task, repo=repo, number=number,
                        sha=sha, file=file, lines=lines, error="")
    response.headers["Cache-Control"] = "private, max-age=3600"   # a commit's diff never changes
    return response


@router.get("/tasks/{task_id}/failed-logs", response_class=HTMLResponse)
async def task_failed_logs(request: Request, task_id: str, sha: str = "", ctx: AppContext = CTX):
    """TL-22: the end of each failed job's log at the commit the page showed, as an HTML
    fragment, read only when the owner asks: the same 80 lines the fix round reads
    (GitHub masks the repository's secrets; `scrub` hides other key-shaped text)."""
    task, repo, _number = _task_pr(ctx, task_id)
    if not valid_sha(sha):
        raise HTTPException(400, "A commit is needed")
    jobs: list[dict[str, str]] = []
    error = ""
    try:
        jobs = await asyncio.to_thread(ctx.hub.failed_logs, repo, sha)
    except (GitHubError, httpx.HTTPError) as exc:
        _log.warning("Could not read the failed job logs of %s@%s: %s", repo, sha[:7], type(exc).__name__)
        error = str(exc)[:200] if isinstance(exc, GitHubError) else type(exc).__name__
    jobs = [{"job": str(j.get("job") or "job")[:100], "tail": scrub(str(j.get("tail") or ""))}
            for j in jobs]
    response = ctx.page(request, "_failed_logs.html", "tasks", task=task, jobs=jobs, error=error)
    response.headers["Cache-Control"] = "no-store"   # a re-run brings a new log
    return response


@router.get("/api/recent-tasks")
async def recent_tasks(repo: str = "", ctx: AppContext = CTX):
    """GN-121: the newest local tasks of `repo`, for "Reuse a recent task" in New task.

    Read only. Fetched when the owner opens the list or changes the repository, so
    the form page never carries every repository's task text."""
    items = (task_defaults.recent_for_repo(await asyncio.to_thread(ctx.store.for_repo, repo, limit=40), repo)
             if repo else [])
    return JSONResponse({"tasks": items}, headers={"Cache-Control": "no-store"})


@router.get("/api/similar-tasks")
async def similar_tasks(repo: str = "", title: str = "", skip: str = "", ctx: AppContext = CTX):
    """HX-08: what is already on the project's map or in Tasks and looks like this title. Read
    only, and asked while he writes a new task; it stops nothing."""
    if not repo or not title.strip() or len(title) > 200:
        return JSONResponse({"tasks": []}, headers={"Cache-Control": "no-store"})
    projects, _ = await ctx.hub.load()
    known: list[similar.Known] = []
    for p in projects:
        if p.repo != repo or p.status is None:
            continue
        parsed = task_map.parse_status_map(p.status.source, owner_tag=p.status.owner_tag)
        known += [similar.Known(t.id, t.title, t.done, f"/p/{quote(p.id)}?tab=map#{quote(t.id)}") for t in parsed.tasks if t.id != skip]
        known += [replace(one, url=f"/p/{quote(p.id)}?tab=done") for one in similar.finished(p.status.archive) if one.ref != skip]
    for task in await asyncio.to_thread(ctx.store.for_repo, repo, limit=40):
        # Those that are on their way; an old failed run of the same task is not a copy of it.
        if not (skip and task.status_task_id == skip) and (task.status in ("queued", "running") or (task.pr_url and not task.merged)):
            known.append(similar.Known("", task.title, False, f"/tasks/{quote(task.id)}"))
    found = similar.like(title, known)
    return JSONResponse({"tasks": [{"id": one.ref, "title": one.title, "done": one.done, "url": one.url} for one in found]},
                        headers={"Cache-Control": "no-store"})


async def needs_items(ctx: AppContext) -> list[dict[str, Any]]:
    """Everything that waits on him, in the order he should see it."""
    items = task_card.next_for_you(await asyncio.to_thread(ctx.store.maybe_waiting_on_owner), limit=50)
    # HX-12: a chat that asks for a permission or an answer; it expires, so it goes first.
    items = chat_approvals.needs_items(
        ctx.agent_chats.open_chats(), ctx.chat_history.titles,
        {"approval": ctx.t["needs_ask_approval"], "question": ctx.t["needs_ask_question"]}) + items
    # AO-08: a worker a chat's agent asked for waits on him too.
    items += await asyncio.to_thread(worker_requests.needs_items, ctx.store.dir, ctx.t["wreq_needs"])
    return items + await asyncio.to_thread(flow_runs.needs_items, ctx.flows, ctx.t)     # HX-80


@router.get("/api/needs")
async def needs_you(ctx: AppContext = CTX):
    """GN-156: what waits on the owner, for the badge, the page title and the toast.

    Read only and small: the badge's keys plus each item's title and link, and how many things are
    new in the inbox (HX-127). The page polls it every 30 s while visible (static/needs-you.js)."""
    items = await needs_items(ctx)
    return JSONResponse({"keys": [x["key"] for x in items], "items": items, "inbox": await asyncio.to_thread(inbox_routes.fresh, ctx)},
                        headers={"Cache-Control": "no-store"})


@router.get("/api/tasks/{task_id}/artifacts/{filename}")
async def task_artifact(task_id: str, filename: str, ctx: AppContext = CTX):
    """Serve a validated local raster image artifact for a task (authenticated via middleware)."""
    if not ctx.store.get(task_id):
        raise HTTPException(404, "Unknown task")
    resolved = resolve_artifact_path(ctx.store.dir, task_id, filename)
    if resolved is None:
        raise HTTPException(404, "Unknown artifact")
    path, mime = resolved
    return FileResponse(
        path,
        media_type=mime,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; img-src 'self'; sandbox",
            "Cache-Control": "private, max-age=3600",
        },
    )


def _log_window(agent: str, raw: str) -> tuple[int, list[str]]:
    lines = format_task_log(agent, raw).splitlines()
    return max(0, len(lines) - LOG_LINES), lines[-LOG_LINES:]


def _log_patch(previous: tuple[int, list[str]] | None, current: tuple[int, list[str]]) -> dict:
    """Keep the shared prefix at matching line numbers, then replace the suffix."""
    start, lines = current
    kept = 0
    if previous is not None:
        old_start, old_lines = previous
        if start >= old_start:
            for old, new in zip(old_lines[start - old_start:], lines, strict=False):
                if old != new:
                    break
                kept += 1
    return {"start": start, "from": start + kept, "lines": lines[kept:]}


def _read_live_log(ctx: AppContext, task: Task) -> tuple[tuple[int, list[str]], str]:
    raw = ctx.store.read_log(task.id)
    return _log_window(task.agent, raw), task_report(task, raw)["progress"] or ""


def _task_snapshot(ctx: AppContext, task: Task, mtime: float | None, progress: str) -> dict:
    return {
        "status": task.status,
        "status_label": ctx.t.get(f"st_{task.status}", task.status),
        "finished": task.finished,
        "last_step": task.steps[-1] if task.steps else "",
        # GN-110: the page ticks "running 6m · last step 3m ago" itself from these two times.
        "started_at": task.started_at,
        "activity_at": task_card.last_activity(task, mtime, time.time())
        if task.status == "running" else None,
        # AO-03: what the agent said with `baton say` comes before a "Progress:" line in its log.
        "progress": outbox.progress_line(task.reports) or progress,
        "agent_decisions": outbox.decisions(task.reports),
        # AO-04: the page reloads when a question is asked or settled.
        "questions_sig": task_questions.signature(task.questions),
        # AO-07: the page reloads when a plan arrives or is decided.
        "plan_sig": task_plan.signature(task),
        "steps": list(task.steps),
        "can_cancel": ctx.runner.can_cancel(task.id),
    }


@router.get("/api/tasks/{task_id}/events")
async def task_events(request: Request, task_id: str, hidden: bool = False, ctx: AppContext = CTX):
    """Stream task metadata and changes to the rendered log window."""
    initial = ctx.store.get(task_id)
    if not initial:
        raise HTTPException(404, "Unknown task")

    async def stream():
        last_snapshot = last_window = log_version = last_changes = None
        progress = ""
        last_sent = time.monotonic()
        poll = max(0.02, ctx.task_sse_poll) * (HIDDEN_POLL_MULTIPLIER if hidden else 1)
        keepalive = max(poll, ctx.task_sse_keepalive)
        while True:
            task = await asyncio.to_thread(ctx.store.get, task_id)
            if task is None:
                yield 'event: done\ndata: {"status": "deleted"}\n\n'
                return
            stat = await asyncio.to_thread(ctx.store.log_stat, task_id)
            version = (task.agent, stat.st_ino, stat.st_size, stat.st_mtime_ns) if stat else (task.agent,)
            update = {}
            if version != log_version or (last_snapshot and task.status != last_snapshot["status"]):
                window, progress = await asyncio.to_thread(_read_live_log, ctx, task)
                if window != last_window:
                    update["log_patch"] = _log_patch(last_window, window)
                    last_window = window
                log_version = version
            snapshot = await asyncio.to_thread(_task_snapshot, ctx, task, stat.st_mtime if stat else None, progress)
            if snapshot != last_snapshot:
                update.update(snapshot)
                last_snapshot = snapshot
            # TL-21: changes so far, only for a running local task in the worktree Huo
            # derives, and only while the page is in front (a hidden tab is not watching).
            if task.status == "running" and not hidden and not is_folder_task(task):
                wt = task_worktree_path(ctx.store.dir, task)
                if wt is not None:
                    changes = await asyncio.to_thread(ctx.live_changes.get, task.id, wt)
                    if changes is not None and changes != last_changes:
                        update["changes"] = changes
                        last_changes = changes
            if update:
                yield f"event: update\ndata: {json.dumps(update, ensure_ascii=False)}\n\n"
                last_sent = time.monotonic()
            if task.status not in ("queued", "running"):
                ctx.live_changes.forget(task.id)
                yield f"event: done\ndata: {json.dumps({'status': task.status})}\n\n"
                return
            if await request.is_disconnected():
                return
            if time.monotonic() - last_sent >= keepalive:
                yield PING
                last_sent = time.monotonic()
            await asyncio.sleep(poll)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/tasks/{task_id}/priority")
async def task_priority(request: Request, task_id: str, csrf: str = Form(""),
                        priority: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    if not ctx.store.get(task_id):
        raise HTTPException(404, "Unknown task")
    if priority not in PRIORITIES:
        raise HTTPException(400, "Unknown priority")
    if not ctx.runner.set_priority(task_id, priority):
        raise HTTPException(409, "Only a queued task can change its priority.")
    return RedirectResponse(f"/tasks/{quote(task_id)}", status_code=303)


@router.post("/tasks/{task_id}/cancel")
async def task_cancel(request: Request, task_id: str, csrf: str = Form(""),
                      ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    if not ctx.store.get(task_id):
        raise HTTPException(404, "Unknown task")
    # Killing the agent and removing the worktree block for a few seconds:
    # do it in a thread so the other pages keep answering.
    if not await asyncio.to_thread(ctx.runner.cancel, task_id):
        raise HTTPException(409, "This task is not queued or running on this computer, or is already finishing.")
    return RedirectResponse(f"/tasks/{quote(task_id)}", status_code=303)


_ANSWER_REFUSED = {
    task_questions.UNKNOWN: (404, "Unknown question"),
    task_questions.CLOSED: (409, "This question was already answered or timed out."),
    task_questions.GONE: (409, "This task is no longer running here: the answer cannot reach its agent."),
    task_questions.INVALID: (400, "Choose one of the options or write an answer."),
    task_questions.FAILED: (409, "The answer could not be written to the task's folder; see the log."),
}


@router.post("/tasks/{task_id}/questions/{question_id}")
async def task_question_answer(request: Request, task_id: str, question_id: str, csrf: str = Form(""),
                               choice: str = Form(""), text: str = Form(""), ctx: AppContext = CTX):
    """AO-04: answer one question a running task's agent asked with `baton ask`.

    The answer is only text written back to that task's outbox: it changes no
    permission and starts nothing. A button sends one of the agent's options
    (`choice`); the text box sends his own words (`text`)."""
    ctx.check_post(request, csrf)
    if not ctx.store.get(task_id):
        raise HTTPException(404, "Unknown task")
    free = not choice
    result = await asyncio.to_thread(task_questions.answer, task_id, question_id, choice or text,
                                     free=free, via="page")
    if result != task_questions.OK:
        code, message = _ANSWER_REFUSED.get(result, (409, "The answer was not taken."))
        raise HTTPException(code, message)
    return RedirectResponse(f"/tasks/{quote(task_id)}", status_code=303)


_PLAN_REFUSED = {
    task_plan.GONE: (409, "No plan of this task waits here any more."),
    task_plan.CLOSED: (409, "This plan was already decided, or a newer one waits."),
    task_plan.INVALID: (400, "Write what should change."),
    task_plan.LIMIT: (409, "No more changes: approve the plan or cancel the task."),
}


@router.post("/tasks/{task_id}/plan")
async def task_plan_decide(request: Request, task_id: str, csrf: str = Form(""), action: str = Form(""),
                           round: int = Form(0), note: str = Form(""), ctx: AppContext = CTX):
    """AO-07: Approve, Change (with a note: the agent plans again) or Cancel a waiting plan.

    Bound to one round, so an old page can never approve a newer plan."""
    ctx.check_post(request, csrf)
    if not ctx.store.get(task_id):
        raise HTTPException(404, "Unknown task")
    if action not in task_plan.ACTIONS:
        raise HTTPException(400, "Unknown action")
    result = await asyncio.to_thread(ctx.runner.plan_decide, task_id, round, action, note, via="page")
    if result != task_plan.OK:
        code, message = _PLAN_REFUSED.get(result, (409, "The decision was not taken."))
        raise HTTPException(code, message)
    return RedirectResponse(f"/tasks/{quote(task_id)}", status_code=303)


@router.post("/tasks/{task_id}/guard")
async def task_guard_decide(request: Request, task_id: str, csrf: str = Form(""), action: str = Form(""),
                            ctx: AppContext = CTX):
    """AO-14: Continue (once) or Cancel a task agent-guard stopped."""
    ctx.check_post(request, csrf)
    if not ctx.store.get(task_id):
        raise HTTPException(404, "Unknown task")
    if action not in guard_stop.ACTIONS:
        raise HTTPException(400, "Unknown action")
    result = await asyncio.to_thread(ctx.runner.guard_decide, task_id, action, via="page")
    if result != guard_stop.OK:
        raise HTTPException(409, "This task no longer waits for an answer.")
    return RedirectResponse(f"/tasks/{quote(task_id)}", status_code=303)


@router.post("/tasks/{task_id}/retry")
async def task_retry_limit(request: Request, task_id: str, csrf: str = Form(""), ctx: AppContext = CTX):
    """GN-226: one click on a run stopped by a usage limit queues it again, same agent."""
    ctx.check_post(request, csrf)
    if not ctx.store.get(task_id):
        raise HTTPException(404, "Unknown task")
    try:
        new = await asyncio.to_thread(ctx.runner.retry_limit_stop, task_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except UpdateInProgress as exc:
        raise HTTPException(503, ctx.t["update_moving"]) from exc
    if new is None:
        raise HTTPException(409, "Only a run stopped by a usage limit, not retried yet, can be retried here.")
    return RedirectResponse(f"/tasks/{quote(new.id)}", status_code=303)


@router.post("/tasks/queue/resume")
async def queue_resume(request: Request, csrf: str = Form(""), agent: str = Form(""), ctx: AppContext = CTX):
    """GN-226: "Resume now": end an agent's usage-limit hold before its reset time."""
    ctx.check_post(request, csrf)
    if agent not in AGENTS:
        raise HTTPException(400, "Unknown agent")
    if not await asyncio.to_thread(ctx.runner.resume, agent):
        raise HTTPException(409, "This agent's queue is not on hold.")
    return RedirectResponse("/tasks", status_code=303)


@router.post("/tasks/{task_id}/merge")
async def task_merge(request: Request, task_id: str, csrf: str = Form(""), sha: str = Form(""),
                     ctx: AppContext = CTX):
    """GN-160: "Merge now" from the task page, at the head commit the page showed.

    The PR is read again first: if it no longer qualifies (a new push, a check
    turned red, a review now required...) nothing is merged. GitHub itself then
    merges only while the head is still `sha` (the SHA guard)."""
    ctx.check_post(request, csrf)
    task, repo, number = _task_pr(ctx, task_id)
    if not valid_sha(sha):
        raise HTTPException(400, "A commit is needed")
    back = f"/tasks/{quote(task.id, safe='')}"
    pr_state = await ctx.hub.pull_state(repo, number)
    if not next_step.can_merge_now(task, pr_state) or (pr_state or {}).get("head_sha") != sha:
        return RedirectResponse(back + "?merge=changed", status_code=303)
    try:
        await asyncio.to_thread(review_merge.merge_now, ctx.runner, task, number, sha)
    except GitHubError:   # logged in the task log by merge_now; the page says reload
        return RedirectResponse(back + "?merge=changed", status_code=303)
    finally:
        ctx.hub.invalidate_pulls(repo)
    return RedirectResponse(back + "?merge=done", status_code=303)


@router.post("/tasks/{task_id}/checks")
async def task_check(request: Request, task_id: str, csrf: str = Form(""), name: str = Form(""),
                     ctx: AppContext = CTX):
    """TL-15: run one of the owner's named checks in the task's worktree.

    Only the check's name comes from the page; what it runs is read from his
    `named-checks.json` now. It runs in the background: the page reloads until
    the result is there."""
    ctx.check_post(request, csrf)
    task = await asyncio.to_thread(ctx.store.get, task_id)
    if not task:
        raise HTTPException(404, "Unknown task")
    try:
        await asyncio.to_thread(ctx.task_checks.start, task, name)
    except CheckRefused as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return RedirectResponse(f"/tasks/{quote(task.id, safe='')}#named-checks", status_code=303)


class Refused(ValueError):
    """A local task that cannot start as asked; the message says why, for the owner."""


async def local_choice(ctx: AppContext, repo: str, agent: str, model: str, effort: str,
                       oc_model: str = "", original: Task | None = None) -> tuple[str, str]:
    """Check that `agent` can take a local task in `repo` with this model and
    effort, and return the model and effort to save. Shared by the task form
    and by workers launched from the chat (CH-07), so both follow one set of rules."""
    reason = (await asyncio.to_thread(ctx.runner.agents_available)).get(agent, "unknown agent")
    if reason:
        raise Refused(reason)
    if repo.startswith(FOLDER_PREFIX):
        if agent not in FOLDER_AGENTS:
            raise Refused(ctx.t["folder_agents_only"])
    elif not ctx.runner.repos.get(repo):
        raise Refused("There is no local clone of this repository on this computer.")
    if agent in ("codex", "claude-code", "gemini") and (model or effort):
        options = await asyncio.to_thread(ctx.catalog_fn, agent)
        if model not in options or (effort and effort not in options[model]["efforts"]):
            raise Refused(ctx.t["invalid_model"])
        return model, effort
    if agent == "opencode":
        # Only a model OpenCode itself lists is accepted.
        if oc_model not in await asyncio.to_thread(ctx.opencode_models_fn):
            raise Refused("Choose one of the models OpenCode lists.")
        return oc_model, ""
    if agent == "local":
        return (original.model if original and original.agent == agent else ""), ""
    return model, effort


def valid_start_after(raw: str, now: float | None = None) -> float | None:
    """GN-161: the unix time a task must wait for, or None when `raw` is not a time from
    now to the horizon of a weekly window (a stale or made-up value is ignored, never trusted)."""
    now = time.time() if now is None else now
    try:
        at = float(raw)
    except (TypeError, ValueError):
        return None
    return at if now < at <= now + next_step.MAX_RUN_AT_S else None


async def _origin_thread(ctx: AppContext, thread_id: str) -> str:
    """The conversation a task is linked to, or "": one deleted meanwhile, or one a Town Hall
    objective manages (its work is that objective's), never stops the task."""
    if not thread_id or not await asyncio.to_thread(ctx.chat_history.get_thread, thread_id):
        return ""
    return "" if await asyncio.to_thread(managed_thread_objective, ctx.store.dir, thread_id) else thread_id


@once.post(router, "/tasks")
async def task_create(
    request: Request,
    repo: str = Form(...),
    where: str = Form(...),
    title: str = Form(...),
    details: str = Form(""),
    oc_model: str = Form(""),
    csrf: str = Form(""),
    model: str = Form(""),
    effort: str = Form(""),
    priority: str = Form("normal"),
    status_project_id: str = Form(""),
    status_task_id: str = Form(""),
    followup: str = Form(""),
    run_again: str = Form(""),
    start_after: str = Form(""),
    pr: int = Form(0),
    issue: int = Form(0),
    plan_first: str = Form(""),
    from_thread: str = Form(""),
    from_townhall: str = Form(""),
    racer: Annotated[list[str] | None, Form()] = None,
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    if priority not in PRIORITIES:
        raise HTTPException(400, "Unknown priority")
    projects, _ = await ctx.hub.load()
    by_repo = {p.repo: p for p in projects}
    # A work folder is chosen by its key; the path never comes from the browser.
    in_folder = repo.startswith(FOLDER_PREFIX)
    if in_folder:
        if repo not in {f["key"] for f in ctx.work_folders()}:
            raise HTTPException(400, "Unknown work folder")
        if where == "cloud" or status_project_id or status_task_id:
            raise HTTPException(400, "A work folder only takes local tasks that are not on a project map.")
    elif repo not in by_repo:
        raise HTTPException(400, "Unknown repository")
    original = None
    details_limit = 5000
    if followup:
        details = details.replace("\r\n", "\n")
        original = ctx.store.get(followup)
        if not original or not original.finished:
            raise HTTPException(400, "Unknown finished task")
        details_limit += len(ctx.followup_context(original))
    # HX-04: the conversation it came from. A follow-up stays in the one of its original.
    thread_id = await _origin_thread(ctx, original.chat_thread_id if original else from_thread)
    rec = await asyncio.to_thread(ctx.townhall.store.get, from_townhall) if from_townhall else None
    debate = from_townhall if rec else ""
    if rec:                     # as much as the form let him send: a long debate ends with its action plan
        details_limit = max(details_limit, len(townhall_task_draft(rec, repo=repo, lang=ctx.lang)["details"]) + 1000)
    start_from = ""
    if original and not in_folder and where != "cloud":
        start_from, _, _ = await followup_start(ctx, original, repo)
    pr_refusal = ""
    if pr and not original:
        if in_folder or where == "cloud" or status_task_id:
            raise HTTPException(400, "Work on a PR is a local task in its repository.")
        # GN-162: read again on submit; a PR closed, merged or moved to a fork meanwhile
        # is not worked on (never silently from the base branch instead).
        start_from, pr_state, _ = await pr_start(ctx, repo, pr)
        if not start_from:
            pr_refusal = ctx.t["work_pr_" + pr_state] % f"https://github.com/{repo}/pull/{pr}"
    source = None
    if issue and not original and not pr and not in_folder:       # read again: it says who wrote it
        source = await issue_source(ctx, repo, issue)
        if source is None:
            raise HTTPException(409, ctx.t["gh_err_unreached"])
        details_limit = max(details_limit, len(source["details"]) + 1000)
    title, details = title.strip()[:200], details.strip()[:details_limit]
    if not title:
        raise HTTPException(400, "A title is needed")

    if status_project_id or status_task_id:
        project = next((p for p in projects if p.id == status_project_id), None)
        if not project or where == "cloud":
            raise HTTPException(400, "Map tasks require a tracked project and local runner.")
        try:
            items = execution_items(project.status.source, project.status.owner_tag,
                                    project.status.archived_ids)
            order = execution_order(items, status_task_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if not order or order[-1].owner or (order[-1].repo or project.repo).casefold() != repo.casefold():
            raise HTTPException(409, "Checklist item is complete, owner-only, or belongs to another repository.")
        if not run_again:
            merged = await asyncio.to_thread(ctx.runner.merged_map_run, status_project_id, status_task_id)
            if merged:
                raise HTTPException(409, ctx.t["map_run_merged"].format(item=status_task_id, pr=merged.pr_url))

    def back(msg: str):
        if status_task_id:
            raise HTTPException(409, msg)
        origin = f"&from_thread={quote(thread_id)}" if thread_id and not original else ""
        origin += f"&from_townhall={quote(debate)}" if debate and not origin else ""
        origin += f"&issue={issue}" if source else ""
        return RedirectResponse(f"/tasks/new?repo={quote(repo)}&error={quote(msg)}{origin}",
                                status_code=303)

    if pr_refusal:
        return back(pr_refusal)
    # AO-15: the other agents that get this same task, each in its own copy.
    against = race_routes.picks(racer)
    if against and (in_folder or where == "cloud" or original or pr or status_task_id or plan_first):
        return back(ctx.t["race_err_where"])
    if len(against) > race_routes.MAX_EXTRA or any(a not in race_routes.RACERS for a, _ in against):
        return back(ctx.t["race_err_who"])

    if source and source["outside"] and (where.removeprefix("local:") not in INBOX_AGENTS or against):
        return back(ctx.t["gh_task_agents"])

    if where == "cloud":
        if not ctx.settings.cloud_tasks:
            raise HTTPException(400, "Cloud tasks are turned off")
        body = (f"@claude {details or title}\n\n---\n"
                "Task created from Baton. Follow this repository's AGENTS.md / CLAUDE.md, "
                "open a pull request with the change, and update STATUS.md in it. "
                f"{next_task_request(await asyncio.to_thread(ctx.runner.model_choices), owner_tag=ctx.settings.owner_tag)} "
                f"Post your report in a comment on this issue. {SUMMARY_REQUEST}")
        try:
            issue = await ctx.hub.create_issue(repo, title, body)
        except GitHubError as exc:
            return back(str(exc))
        task = Task(id=new_id(title), repo=repo, title=title, details=details,
                    agent="claude-code", where="cloud", created_at=time.time(),
                    status="sent", issue_url=issue["url"], issue_number=issue["number"],
                    message="Sent to GitHub Actions.", chat_thread_id=thread_id)
        ctx.store.save(task)
        await asyncio.to_thread(chat_work.adopt, ctx.chat_history, task)
        if debate:
            await asyncio.to_thread(team_history.link, ctx.store.dir, debate, [task.id])
        return RedirectResponse(f"/tasks/{task.id}", status_code=303)

    agent = where.removeprefix("local:")
    if not where.startswith("local:") or agent not in AGENTS:
        raise HTTPException(400, "Unknown destination")
    if plan_first and (in_folder or agent not in task_plan.AGENTS):
        return back(ctx.t["plan_first_refused"])
    try:
        model, effort = await local_choice(ctx, repo, agent, model, effort, oc_model, original)
        others = [(a, *await local_choice(ctx, repo, a, "" if a == "opencode" else m, "", m)) for a, m in against]
    except Refused as exc:
        return back(str(exc))
    if len({(agent, model), *((a, m) for a, m, _ in others)}) != 1 + len(others):
        return back(ctx.t["race_err_same"])
    task_id = new_id(title)
    if status_task_id:
        task_id += "-" + uuid4().hex[:12]
    task = Task(id=task_id, repo=repo, title=title, details=details, agent=agent,
                where="local", created_at=time.time(),
                # In a repository it always ends in a PR; a work folder has no branch at all.
                branch="" if in_folder else f"baton/{task_id}",
                base="" if in_folder else by_repo[repo].branch, model=model, effort=effort,
                priority=priority, status_task_id=status_task_id, status_project_id=status_project_id,
                start_from=start_from, start_after=valid_start_after(start_after),
                plan_first=bool(plan_first) and not (source and source["outside"]), chat_thread_id=thread_id,
                issue_url=source["url"] if source else "", untrusted=bool(source and source["outside"]))
    # Queued; it starts now if its repository and a slot are free.
    try:
        batch = await asyncio.to_thread(race_routes.siblings, ctx, task, others) if others else [task]
        await asyncio.to_thread(ctx.runner.submit_batch, batch)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except UpdateInProgress as exc:
        raise HTTPException(503, ctx.t["update_moving"]) from exc
    for one in batch:
        await asyncio.to_thread(chat_work.adopt, ctx.chat_history, one)
    if debate:
        await asyncio.to_thread(team_history.link, ctx.store.dir, debate, [one.id for one in batch])
    return RedirectResponse(f"/tasks/{task.id}", status_code=303)
