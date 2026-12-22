"""Project overview and detail routes (/, /p/...)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from uuid import uuid4
from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse

from .. import chat_approvals, ranking_view, similar, task_map
from ..github import GitHubError
from ..project_detail import finished_items, summary_headline
from ..task_store import Task, UpdateInProgress, new_id, queue_key
from ..sse import PING
from .deps import CTX, AppContext

router = APIRouter()
_log = logging.getLogger(__name__)


def owner_snooze_key(pid: str, titles: list[str]) -> str:
    """What "Later" puts off for a project's "Your turn" item (GN-155).

    A short hash of the project and its owner actions: a new or finished action
    changes the key, so the item comes back by itself."""
    digest = hashlib.sha1("\n".join([pid, *titles]).encode("utf-8")).hexdigest()[:12]
    return f"owner:{digest}"


def _active_tasks_for(repo: str, ctx: AppContext):
    tasks = ctx.store.for_repo(repo)
    active = sorted(
        (task for task in tasks if task.status in ("running", "queued")),
        key=lambda task: (task.status == "queued", queue_key(task)),
    )
    return tasks, active


def _bound_active(active, pid: str) -> set[str]:
    """Checklist IDs with a queued or running run of this project: what /map/chain reuses."""
    return {t.status_task_id for t in active if t.status_project_id == pid and t.status_task_id}


def _map_payload(p, ctx: AppContext, check_merges: bool = True) -> dict:
    parsed = task_map.parse_status_map(p.status.source, owner_tag=p.status.owner_tag,
                                       archived=p.status.archived_ids)
    active = ctx.store.map_activity(p.id, p.repo)
    running = task_map.match_running_tasks(parsed.tasks, active)
    unchecked = {item.id for item in parsed.tasks if not item.owner and not item.done}
    history = ctx.store.for_project(p.id)
    latest = ctx.store.latest_map_runs(history, p.id)
    merged = []
    unchecked_merges = False  # an open PR that may have been merged by hand
    for run in history:
        if run.status_task_id in unchecked and latest.get(run.status_task_id) == run.id:
            if check_merges:
                ctx.runner.refresh_map_merge(run)
            elif run.status == "done" and not run.merged and run.pr_url:
                unchecked_merges = True
            if run.merged:
                merged.append(run.status_task_id)
    return {
        "pid": p.id,
        "name": p.status.name,
        "repo": p.repo,
        "path": p.path,
        "branch": p.branch,
        "sha": p.status_sha,
        "enabled": parsed.enabled,
        "can_write": bool(ctx.settings.github_token),
        "owner_tag": p.status.owner_tag,
        "groups": [g.to_dict() for g in parsed.groups],
        "tasks": [t.to_dict() for t in parsed.tasks],
        "transitive_edges": [list(edge) for edge in task_map.transitive_edges(parsed.tasks)],
        "problems": parsed.problems,
        "running": running,
        "queue_after": task_map.queue_after(parsed.tasks, _bound_active(active, p.id)),
        "merged_items": merged,
        "merge_checks_pending": unchecked_merges,
        "similar": [list(pair) for pair in similar.pairs(parsed.tasks, similar.apart(ctx.store.dir, p.id))],
        "next_markdown": task_map.next_markdown(p.status.source),
        "provisional_details": ctx.t["provisional_details"],
        "from_project_fmt": ctx.t["from_project"],
    }


@router.get("/", response_class=HTMLResponse)
async def projects_page(
    request: Request,
    refresh: int = 0,
    status: Literal["all", "active", "planned", "paused", "done"] = "all",
    ctx: AppContext = CTX,
):
    projects, errors = await ctx.hub.load(force=bool(refresh))
    all_groups = {k: [p for p in projects if p.status.status == k]
                  for k in ("active", "planned", "paused", "done")}
    status_counts = {k: len(v) for k, v in all_groups.items()}
    groups = all_groups if status == "all" else {status: all_groups[status]}

    all_tasks = await asyncio.to_thread(ctx.store.project_overview)
    running = {x.repo for x in all_tasks if x.status in ("queued", "running")}
    running_tasks: dict[str, object] = {}
    latest_tasks: dict[str, object] = {}
    for t in all_tasks:
        rk = t.repo.casefold()
        if t.status in ("running", "queued"):
            prev = running_tasks.get(rk)
            if prev is None or (prev.status == "queued" and t.status == "running"):
                running_tasks[rk] = t
        elif t.finished and rk not in latest_tasks:
            latest_tasks[rk] = t

    # Chat approvals first (GN-83): an agent is stopped until they are answered, and
    # each one is denied by itself after 10 minutes.
    # A question with options from Claude (GN-163) is listed the same way, as "question".
    attention: list[dict] = [{
        "kind": item["kind"],
        "project": item["agent_label"],
        "label": item["title"] or item["folder"],
        "count": 1,
        "href": item["href"],
        "waiting": item["waiting"],
        "remaining": max(0, int(item["expires"] - time.time())),
        "folder": item["folder"],
    } for item in chat_approvals.pending(ctx.agent_chats.open_chats())]
    for p in projects:
        actions = p.status.sections.owner_actions
        if actions:
            attention.append({
                "kind": "owner",
                "project": p.status.name,
                "label": actions[0].display_title,
                "count": len(actions),
                "href": f"/p/{p.id}?tab=next#owner-actions",
                "snooze_key": owner_snooze_key(p.id, [a.display_title for a in actions]),
            })
    seen_repos: set[str] = set()
    for task in all_tasks:
        if task.status == "queued" and task.message.startswith("Waiting at an owner checkpoint"):
            attention.append({"kind": "owner", "project": task.repo.split("/")[-1],
                              "label": task.title, "count": 1, "href": f"/tasks/{task.id}",
                              "snooze_key": f"{task.id}:checkpoint"})
    for t in all_tasks:
        rk = t.repo.casefold()
        if rk in seen_repos:
            continue
        if t.status == "failed":
            seen_repos.add(rk)
            attention.append({
                "kind": "failed",
                "project": t.repo.split("/")[-1],
                "label": t.title,
                "count": 1,
                "href": f"/tasks/{t.id}",
                "snooze_key": f"{t.id}:failed",
            })
        elif t.status == "done" and t.pr_url and not t.merged and not t.pr_closed:
            seen_repos.add(rk)
            attention.append({
                "kind": "open_pr",
                "project": t.repo.split("/")[-1],
                "label": t.title,
                "count": 1,
                "href": f"/tasks/{t.id}",
                "snooze_key": f"{t.id}:pr",
            })
        elif t.status == "done":
            seen_repos.add(rk)

    return ctx.page(
        request, "projects.html", "projects",
        groups=groups, status_filter=status, status_counts=status_counts,
        count=len(projects), errors=errors, no_token=not ctx.settings.github_token,
        running=running, running_tasks=running_tasks, latest_tasks=latest_tasks,
        attention=attention,
    )


@router.get("/p/{pid:path}", response_class=HTMLResponse)
async def project(request: Request, pid: str, tab: Literal["next", "map", "done", "notes"] = "map",
                  page_number: int = Query(1, alias="page"), ctx: AppContext = CTX):
    projects, _ = await ctx.hub.load()
    for p in projects:
        if p.id == pid:
            content = p.status.sections
            # No GitHub calls on the first paint: the page asks for merge checks afterwards.
            (tasks, active), map_data, queue, pulls = await asyncio.gather(
                asyncio.to_thread(_active_tasks_for, p.repo, ctx),
                asyncio.to_thread(_map_payload, p, ctx, False) if tab == "map" else asyncio.sleep(0, result=None),
                asyncio.to_thread(ctx.runner.queue_info),
                ctx.hub.open_pulls(p.repo),
            )
            finished = finished_items(content, tasks)
            return ctx.page(
                request, "project.html", "projects", p=p, content=content, tab=tab,
                upcoming=content.upcoming, checked=sum(item.checked for item in content.checklist),
                finished=finished, done_page=ranking_view.paginate(finished, page_number, 10),
                notes=len(content.blockers) + len(content.decisions) + len(content.log),
                active=active, queue=queue, pulls=pulls,
                summary_headline=summary_headline, map_data=map_data,
            )
    raise HTTPException(404, "Unknown project")


@router.get("/api/projects/{pid:path}/map")
async def api_project_map(pid: str, refresh: int = 0, ctx: AppContext = CTX):
    projects, _ = await ctx.hub.load(force=bool(refresh))
    proj = next((p for p in projects if p.id == pid), None)
    if proj is None:
        raise HTTPException(404, "Unknown project")
    return JSONResponse(await asyncio.to_thread(_map_payload, proj, ctx))


@router.post("/api/projects/{pid:path}/map/chain")
async def map_chain(request: Request, pid: str, target: str, sha: str, confirm: bool = False,
                    run_again: bool = False, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    projects, _ = await ctx.hub.load()
    project = next((p for p in projects if p.id == pid), None)
    if project is None:
        raise HTTPException(404, "Unknown project")
    if sha != project.status_sha:
        raise HTTPException(409, "The checklist changed. Reload and preview again.")
    try:
        items = task_map.execution_items(project.status.source, project.status.owner_tag,
                                         project.status.archived_ids)
        order = task_map.execution_order(items, target)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    history = await asyncio.to_thread(ctx.store.for_project, pid)
    latest = ctx.store.latest_map_runs(history, pid)
    active = {t.status_task_id: t for t in history if t.status_project_id == pid and t.status in ("queued", "running")}
    destinations = {p.repo.casefold(): p for p in projects}
    available = await asyncio.to_thread(ctx.runner.agents_available)
    tasks, preview, ancestors = [], [], {}
    checkpoint = None
    for item in order:
        parents = list(dict.fromkeys(r for dep in item.deps for r in ancestors[dep]))
        if item.done:
            ancestors[item.id] = parents
            continue
        if item.owner:
            checkpoint = f"{item.id} {item.title}"
            break
        if item.id in active:
            run = active[item.id]
            ancestors[item.id] = [*parents, *run.predecessor_runs, run.id]
            preview.append({"title": f"[{item.id}] {item.title}", "repo": run.repo, "agent": run.agent,
                            "model": run.model, "effort": run.effort, "existing": run.id})
            continue
        repo = (item.repo or project.repo).casefold()
        dest = destinations.get(repo)
        if not dest or not ctx.runner.repos.get(dest.repo):
            raise HTTPException(409, f"{item.id}: local repository unavailable.")
        rec = item.recommended
        agent = rec.get("agent") or next((a for a in ("codex", "claude-code", "gemini")
                                           if available.get(a) == ""), "")
        model, effort = rec.get("model", ""), rec.get("effort", "")
        if agent == "local":
            model = model or ctx.runner.local_model
        if not agent or available.get(agent, "unknown"):
            raise HTTPException(409, f"{item.id}: local agent unavailable.")
        if agent == "opencode":
            if model not in await asyncio.to_thread(ctx.opencode_models_fn):
                raise HTTPException(409, f"{item.id}: unavailable OpenCode model.")
        elif agent != "local" and (model or effort):
            options = await asyncio.to_thread(ctx.catalog_fn, agent)
            if model not in options or (effort and effort not in options[model]["efforts"]):
                raise HTTPException(409, f"{item.id}: unavailable model or effort.")
        title = f"[{item.id}] {item.title}"
        run = new_id(title) + "-" + uuid4().hex[:12]
        ancestors[item.id] = [*parents, run]
        details = [f"Checklist: {project.repo}/{project.path} [{item.id}]", item.desc]
        details.extend(f"- [{'x' if sub.done else ' '}] {sub.text}" for sub in item.subs)
        tasks.append(Task(id=run, repo=dest.repo, title=title, details="\n".join(details),
                          agent=agent, model=model, effort=effort, where="local", created_at=time.time(),
                          branch=f"baton/{run}", base=dest.branch, status_project_id=pid,
                          status_task_id=item.id, predecessor_runs=parents))
        step = {"title": title, "repo": dest.repo, "agent": agent, "model": model, "effort": effort}
        # GN-80: an earlier run already merged this item's work; the dialog asks to "Run again".
        merged = await asyncio.to_thread(ctx.runner.merged_map_run, pid, item.id)
        if merged:
            step["merged"] = merged.pr_url
        preview.append(step)
    previous = {key: latest.get(key, "") for key in ancestors if not items[key].done}
    plan = {"tasks": preview, "checkpoint": checkpoint, "sha": sha, "previous": previous}
    if confirm:
        try:
            confirmed = await request.json()
        except ValueError as exc:
            raise HTTPException(400, "Missing confirmed plan.") from exc
        if confirmed != plan:
            raise HTTPException(409, "Execution plan changed. Preview again.")
        again = next((step for step in preview if step.get("merged")), None)
        if again and not run_again:
            raise HTTPException(409, ctx.t["map_run_merged"].format(item=again["title"], pr=again["merged"]))
        try:
            source = await asyncio.to_thread(ctx.hub.map_source, pid)
        except (GitHubError, httpx.HTTPError) as exc:
            raise HTTPException(502, "Could not verify the current project checklist.") from exc
        if source != project.status.source:
            raise HTTPException(409, "The checklist changed. Reload and preview again.")
        try:
            await asyncio.to_thread(ctx.runner.submit_batch, tasks, previous)
        except UpdateInProgress as exc:
            raise HTTPException(503, ctx.t["update_testing"]) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
    return plan


@router.get("/api/projects/{pid:path}/map/stream")
async def api_project_map_stream(request: Request, pid: str, ctx: AppContext = CTX):
    projects, _ = await ctx.hub.load()
    proj = next((p for p in projects if p.id == pid), None)
    if proj is None:
        raise HTTPException(404, "Unknown project")

    async def stream():
        last_sha, last_running = None, None
        current = proj
        last_sent = time.monotonic()
        while not await request.is_disconnected():
            sha = current.status_sha
            if sha != last_sha:
                parsed = task_map.parse_status_map(current.status.source, owner_tag=current.status.owner_tag,
                                                   archived=current.status.archived_ids)
            active = await asyncio.to_thread(ctx.store.map_activity, current.id, current.repo)
            running = task_map.match_running_tasks(parsed.tasks, active)
            if sha != last_sha or running != last_running:
                offers = task_map.queue_after(parsed.tasks, _bound_active(active, current.id))
                event = {"sha": sha, "running": running, "queue_after": offers}
                yield f"event: status\ndata: {json.dumps(event)}\n\n"
                last_sha, last_running = sha, running
                last_sent = time.monotonic()
            elif time.monotonic() - last_sent >= ctx.task_sse_keepalive:
                yield PING
                last_sent = time.monotonic()
            await asyncio.sleep(max(0.02, ctx.task_sse_poll))
            try:
                projects, _ = await ctx.hub.load()
            except Exception as exc:
                _log.warning("Task map stream project refresh failed (%s)", type(exc).__name__)
            else:
                current = next((p for p in projects if p.id == pid), current)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/api/projects/{pid:path}/map/enable")
async def api_project_map_enable(request: Request, pid: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if not ctx.settings.github_token:
        raise HTTPException(400, "GITHUB_TOKEN is required to save map edits.")
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(400, "Invalid JSON payload.") from exc
    if not isinstance(body, dict):
        raise HTTPException(400, "Invalid JSON payload.")
    sha = str(body.get("sha") or "").strip()
    if not sha:
        raise HTTPException(400, "Missing STATUS.md sha.")

    projects, _ = await ctx.hub.load()
    proj = next((p for p in projects if p.id == pid), None)
    if proj is None:
        raise HTTPException(404, "Unknown project")

    parsed = task_map.parse_status_map(proj.status.source, owner_tag=proj.status.owner_tag,
                                       archived=proj.status.archived_ids)
    new_source = task_map.apply_map_to_source(
        proj.status.source, parsed.groups, parsed.tasks, owner_tag=proj.status.owner_tag
    )
    try:
        await ctx.hub.save_task_map(proj, new_source, sha, "Enable task map in STATUS.md")
    except ValueError as exc:
        fresh_projects, _ = await ctx.hub.load(force=True)
        fresh = next((p for p in fresh_projects if p.id == pid), None)
        payload = None
        if fresh is not None:
            payload = await asyncio.to_thread(_map_payload, fresh, ctx)
        return JSONResponse({"detail": str(exc), "conflict": True, "map": payload}, status_code=409)
    except (GitHubError, httpx.RequestError) as exc:
        raise HTTPException(502, str(exc)) from exc
    return JSONResponse(await asyncio.to_thread(_map_payload, proj, ctx))


@router.post("/api/projects/{pid:path}/map/apart")
async def api_project_map_apart(request: Request, pid: str, ctx: AppContext = CTX):
    """HX-08: two tasks that look alike are not the same one. Only Huo's own note of it; STATUS.md
    is not touched."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    a, b = (str(body.get(k) or "") for k in ("a", "b")) if isinstance(body, dict) else ("", "")
    projects, _ = await ctx.hub.load()
    proj = next((p for p in projects if p.id == pid), None)
    if proj is None or proj.status is None:
        raise HTTPException(404, "Unknown project")
    known = {t.id for t in task_map.parse_status_map(proj.status.source, owner_tag=proj.status.owner_tag).tasks}
    if a == b or not {a, b} <= known:
        raise HTTPException(400, "Two tasks of this map are needed.")
    await asyncio.to_thread(similar.set_apart, ctx.store.dir, pid, a, b)
    return JSONResponse({"ok": True})


@router.post("/api/projects/{pid:path}/map")
async def api_project_map_save(request: Request, pid: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if not ctx.settings.github_token:
        raise HTTPException(400, "GITHUB_TOKEN is required to save map edits.")
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(400, "Invalid JSON payload.") from exc
    if not isinstance(body, dict):
        raise HTTPException(400, "Invalid JSON payload.")

    sha = str(body.get("sha") or "").strip()
    if not sha:
        raise HTTPException(400, "Missing STATUS.md sha.")
    raw_msg = " ".join(str(body.get("message") or "").split()).strip()
    commit_msg = f"Update task map: {raw_msg[:100]}" if raw_msg else "Update task map in STATUS.md"

    projects, _ = await ctx.hub.load()
    proj = next((p for p in projects if p.id == pid), None)
    if proj is None:
        raise HTTPException(404, "Unknown project")

    archived = proj.status.archived_ids
    stored = task_map.parse_status_map(proj.status.source, owner_tag=proj.status.owner_tag, archived=archived)
    existing_titles = {t.id: t.title for t in stored.tasks}
    try:
        if "next_markdown" in body:
            if not isinstance(body["next_markdown"], str):
                raise ValueError("Expected Markdown text.")
            if not stored.enabled:
                raise ValueError("Enable the task map before editing Markdown.")
            local = task_map.parse_status_map(body["next_markdown"], owner_tag=proj.status.owner_tag,
                                              strict=True, existing_titles=existing_titles,
                                              archived=archived)
            groups, tasks = local.groups, local.tasks
        else:
            groups, tasks = task_map.validate_map_payload(body.get("groups"), body.get("tasks"),
                                                         existing_titles=existing_titles, archived=archived)
            local = task_map.TaskMap(groups=groups, tasks=tasks, enabled=True)
        base = body.get("base")
        if base is not None and not isinstance(base, dict):
            raise ValueError("Invalid base map.")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    async def conflict(detail):
        payload = None
        if proj is not None:
            payload = await asyncio.to_thread(_map_payload, proj, ctx)
        return JSONResponse({"detail": detail, "conflict": True, "map": payload}, status_code=409)

    merged_changes = False
    for attempt in range(2):
        # A following batch may have been edited on top of an in-flight save.
        # Its base still describes what the user actually saw.
        if base is not None and sha == proj.status_sha:
            archived = proj.status.archived_ids
            remote = task_map.parse_status_map(proj.status.source, owner_tag=proj.status.owner_tag,
                                               archived=archived)
            current = remote.to_dict()
            if attempt or any(base.get(key) != current[key] for key in ("groups", "tasks")):
                try:
                    original = task_map.TaskMap(*task_map.validate_map_payload(
                        base.get("groups"), base.get("tasks"), existing_titles=existing_titles,
                        archived=archived,
                    ))
                    merged = task_map.merge_task_maps(original, local, remote, archived)
                except ValueError as exc:
                    return await conflict(str(exc))
                merged_changes = True
                groups, tasks = merged.groups, merged.tasks
                if groups == remote.groups and tasks == remote.tasks:
                    break
        new_source = task_map.apply_map_to_source(
            proj.status.source, groups, tasks, owner_tag=proj.status.owner_tag
        )
        try:
            await ctx.hub.save_task_map(proj, new_source, sha, commit_msg)
            break
        except ValueError as exc:
            fresh_projects, _ = await ctx.hub.load(force=True)
            proj = next((p for p in fresh_projects if p.id == pid), None)
            if attempt or base is None or proj is None:
                return await conflict(str(exc))
            sha = proj.status_sha
        except (GitHubError, httpx.RequestError) as exc:
            raise HTTPException(502, str(exc)) from exc
    return JSONResponse(dict(await asyncio.to_thread(_map_payload, proj, ctx), merged=merged_changes))


@router.post("/p/{pid:path}/done")
async def owner_done(request: Request, pid: str, line: int = Form(...), sha: str = Form(...),
                     csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    projects, _ = await ctx.hub.load()
    proj = next((p for p in projects if p.id == pid), None)
    if proj is None:
        raise HTTPException(404, "Unknown project")
    try:
        await ctx.hub.complete_owner_action(proj, line, sha)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (GitHubError, httpx.RequestError) as exc:
        raise HTTPException(502, str(exc)) from exc
    return RedirectResponse(f"/p/{quote(pid)}", status_code=303)


@router.post("/p/{pid:path}/check")
async def item_done(request: Request, pid: str, line: int = Form(...), sha: str = Form(...),
                    csrf: str = Form(""), back: str = Form(""), ctx: AppContext = CTX):
    """Mark an agent task in STATUS.md as done (it was already done, or a
    task ended without changes because there was nothing left to do)."""
    ctx.check_post(request, csrf)
    projects, _ = await ctx.hub.load()
    proj = next((p for p in projects if p.id == pid), None)
    if proj is None:
        raise HTTPException(404, "Unknown project")
    try:
        await ctx.hub.complete_item(proj, line, sha)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (GitHubError, httpx.RequestError) as exc:
        raise HTTPException(502, str(exc)) from exc
    target = back if back.startswith("/") and not back.startswith("//") else f"/p/{quote(pid)}"
    return RedirectResponse(target, status_code=303)
