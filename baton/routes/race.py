"""AO-15: the race card of a task page, the choice, and queuing the runs (`baton/race.py`)."""

from __future__ import annotations

import asyncio
import copy
import time
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import next_step, race, review_merge, run_record, task_card
from ..github import GitHubError, parse_pr_url
from ..pr_patch import valid_sha
from ..agents import AGENTS, REVIEWED_AGENTS
from ..task_store import Task
from .deps import CTX, AppContext

router = APIRouter()
RACERS = ("claude-code", "codex", "gemini", "opencode")
MAX_EXTRA = 2


def label(ctx: AppContext, agent: str, model: str) -> str:
    name = AGENTS.get(agent, agent)
    if not model:
        return name
    known = ctx.catalog_fn(agent).get(model) if agent in ("claude-code", "codex", "gemini") else None
    return f"{name} · {(known or {}).get('label') or model}"


def picks(raw: list[str] | None) -> list[tuple[str, str]]:
    """The other runners the form asks for: "agent:model" each, "" for none."""
    out = []
    for one in raw or []:
        agent, _, model = str(one).strip().partition(":")
        if agent:
            out.append((agent, model))
    return out


def siblings(ctx: AppContext, first: Task, others: list[tuple[str, str, str]]) -> list[Task]:
    """`first` and one task per other runner, in one race: the same work, each on its own branch."""
    first.race_id = race.create(ctx.store.dir)
    out = [first]
    for n, (agent, model, effort) in enumerate(others, 1):
        one = copy.deepcopy(first)
        one.id = f"{first.id}-{n + 1}"
        one.agent, one.model, one.effort, one.branch = agent, model, effort, f"baton/{one.id}"
        one.created_at += n / 1000
        out.append(one)
    return out


async def view(ctx: AppContext, task: Task) -> dict[str, Any] | None:
    """What the card shows, with each pull request read now."""
    if not task.race_id:
        return None
    one = await asyncio.to_thread(race.get, ctx.store.dir, task.race_id)
    if one is None:
        return None
    tasks = race.runners(await asyncio.to_thread(ctx.store.for_race, task.race_id))
    states = await asyncio.gather(*(_pull(ctx, t) for t in tasks))
    scores = one.verdict.get("scores") or {}
    chosen = next((t for t in tasks if t.id == one.chosen), None) or next((t for t in tasks if t.merged), None)
    rows = []
    for each, pull in zip(tasks, states, strict=True):
        record = await asyncio.to_thread(run_record.get, ctx.store.dir, each.id) if each.finished else None
        took = task_card.timing(each, time.time(), None).get("took") or ""
        rows.append({
            "id": each.id, "here": each.id == task.id, "label": await asyncio.to_thread(label, ctx, each.agent, each.model),
            "status": each.status, "agent": each.agent, "reviewed": each.agent in REVIEWED_AGENTS, "size": each.diff_stat or None, "checks": (pull or {}).get("checks_state") or "",
            "conflicts": (pull or {}).get("conflicts") == "conflicting", "spent": run_record.line(record, ctx.t) or took,
            "pr_url": each.pr_url, "number": (parse_pr_url(each.pr_url) or ("", 0))[1], "score": scores.get(each.id),
            "best": bool(scores) and one.verdict.get("winner") == each.id, "merged": each.merged, "closed": each.pr_closed,
            "sha": (pull or {}).get("head_sha", "") if chosen is None and next_step.can_merge_now(each, pull) else "",
        })
    judging = ctx.race_judge.now.get(one.id) if ctx.race_judge else None
    return {
        "id": one.id, "rows": rows, "done": sum(t.finished for t in tasks), "all": len(tasks),
        "no_judge": {t.agent for t in tasks} >= set(race.JUDGES),
        "judging": judging.label if judging else "", "judge": one.judge.get("label", ""), "verdict": one.verdict,
        "best": next((r["label"] for r in rows if r["best"]), ""), "chosen": chosen.id if chosen else "",
        "chosen_label": next((r["label"] for r in rows if chosen and r["id"] == chosen.id), ""),
        "left": [r["id"] for r in rows if chosen and r["id"] != chosen.id and r["pr_url"] and not r["closed"] and not r["merged"]],
    }


async def _pull(ctx: AppContext, task: Task) -> dict[str, Any] | None:
    ref = parse_pr_url(task.pr_url)
    return await ctx.hub.pull_state(*ref) if ref and not task.merged and not task.pr_closed else None


async def _race(ctx: AppContext, race_id: str) -> tuple[race.Race, list[Task]]:
    one = await asyncio.to_thread(race.get, ctx.store.dir, race_id)
    if one is None:
        raise HTTPException(404, "Unknown race")
    return one, race.runners(await asyncio.to_thread(ctx.store.for_race, race_id))


@router.post("/races/{race_id}/choose")
async def choose(request: Request, race_id: str, task: str = Form(...), sha: str = Form(""), csrf: str = Form(""),
                 ctx: AppContext = CTX):
    """He picks one: it is merged with the rules of "Merge now" (GN-160), unless it is merged
    already, and the open pull requests of the others are closed with a line that says why."""
    ctx.check_post(request, csrf)
    one, tasks = await _race(ctx, race_id)
    winner = next((t for t in tasks if t.id == task), None)
    if winner is None:
        raise HTTPException(404, "Unknown task")
    back = f"/tasks/{quote(winner.id, safe='')}"
    if not race.ended(tasks) or any(t.merged and t.id != winner.id for t in tasks):
        return RedirectResponse(back + "?merge=changed", status_code=303)
    if not winner.merged:
        ref = parse_pr_url(winner.pr_url)
        if ref is None or not valid_sha(sha):
            raise HTTPException(400, "A commit is needed")
        pull = await ctx.hub.pull_state(*ref)
        if not next_step.can_merge_now(winner, pull) or (pull or {}).get("head_sha") != sha:
            return RedirectResponse(back + "?merge=changed", status_code=303)
        try:
            await asyncio.to_thread(review_merge.merge_now, ctx.runner, winner, ref[1], sha)
        except GitHubError:
            return RedirectResponse(back + "?merge=changed", status_code=303)
        finally:
            ctx.hub.invalidate_pulls(ref[0])

    def close(loser: Task, why: str) -> None:
        repo, number = parse_pr_url(loser.pr_url)
        ctx.hub.close_pull(repo, number)
        try:
            ctx.hub.comment(repo, number, why)
        except GitHubError:
            pass                                        # it is closed; the line is an extra
    await asyncio.to_thread(race.settle, ctx.store.dir, one, winner, tasks, ctx.store, close)
    ctx.hub.invalidate_pulls(winner.repo)
    return RedirectResponse(back + "?merge=done", status_code=303)


@router.post("/races/{race_id}/judge")
async def judge(request: Request, race_id: str, task: str = Form(""), here: str = Form(""), csrf: str = Form(""),
                ctx: AppContext = CTX):
    """Ask again for a judge that could not judge; `here`, on this computer instead of its container."""
    ctx.check_post(request, csrf)
    _one, tasks = await _race(ctx, race_id)
    await asyncio.to_thread(ctx.race_judge.again, race_id, here=bool(here))
    back = task if any(t.id == task for t in tasks) else tasks[0].id
    return RedirectResponse(f"/tasks/{quote(back, safe='')}#race", status_code=303)
