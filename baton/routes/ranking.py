"""Model ranking leaderboard and human review routes (/ranking)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import delivery, evidence, quotas, ranking_view, run_record
from ..flaky import MAX_FLAKES, FlakyLog
from ..ranking import CRITERIA, historical_score
from .deps import CTX, AppContext

router = APIRouter()


@router.get("/ranking", response_class=HTMLResponse)
def ranking_page(request: Request, origin: Literal["all", "delegation", "task"] = "all",
                 view: Literal["agent", "human", "combined"] = "agent", saved: int = 0,
                 tab: Literal["all", "pending"] = "all", model: str | None = None,
                 real: int = 0, page_number: int = Query(1, alias="page"),
                 ctx: AppContext = CTX):
    models, jobs = ctx.ranking.overview(origin)
    if real:
        models, jobs = ranking_view.without_estimates(models, jobs)
    rows = ranking_view.leaderboard(models, jobs, view)
    if model is not None and model not in {r["model"] for r in rows}:
        model = None
    listed = ranking_view.job_list(jobs, tab, model)
    return ctx.page(
        request, "ranking.html", "ranking", models=models, rows=rows, origin=origin,
        view=view, saved=bool(saved), tab=tab, model=model, real=bool(real),
        selected_label=ranking_view.model_label(model or ""),
        stats=ranking_view.summary(rows, jobs, view),
        pending_count=len(ranking_view.job_list(jobs, "pending", model)),
        jobs=ranking_view.paginate(listed, page_number, ranking_view.PER_PAGE_JOBS),
        costs=run_record.by_agent(ctx.store.dir),   # AO-05: what tasks cost, per agent and model
    )


@router.get("/ranking/evidence", response_class=HTMLResponse)
def agent_evidence(request: Request, group: Literal["full", "review"] = "review",
                   repo: str = "", topic: str = "", ctx: AppContext = CTX):
    runs = ctx.store.evidence_history()
    repos = sorted({r.repo for r in runs})
    if topic and topic not in {*evidence.TOPICS, "other"}:
        raise HTTPException(422, "Unknown specialty")
    rows, check, pick = evidence.compare(runs, group, repo, topic)
    windows = quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home)
    return ctx.page(
        request, "evidence.html", "ranking", rows=rows, check=check, pick=pick,
        repo=repo, repos=sorted(set(repos) | ({repo} if repo else set())), group=group,
        topic=topic, windows=[(w, evidence.forecast(w)) for w in windows
                             if (w["provider"] == "opencode") == (group == "review")],
    )


@router.get("/ranking/delivery", response_class=HTMLResponse)
def delivery_page(request: Request, repo: str = "", ctx: AppContext = CTX):
    """AO-06: per agent and model, how often the work held up (derived, no new data)."""
    flaky_ids = {f.get("task_id") for f in FlakyLog(ctx.store.dir).latest(MAX_FLAKES) if f.get("task_id")}
    items = ctx.store.delivery_history(flaky_ids)
    repos = sorted({d.repo for d in items})
    if repo and repo not in repos:
        repo = ""
    return ctx.page(request, "delivery.html", "ranking", rows=delivery.table(items, repo),
                    repo=repo, repos=repos, min_runs=delivery.MIN_RUNS)


@router.get("/ranking/{job}", response_class=HTMLResponse)
def delegation_page(request: Request, job: int,
                    origin: Literal["all", "delegation", "task"] = "all",
                    view: Literal["agent", "human", "combined"] = "agent",
                    ctx: AppContext = CTX):
    details, reviews = ctx.ranking.detail(job)
    if details is None:
        raise HTTPException(404, "Unknown delegation")
    return ctx.page(
        request, "delegation.html", "ranking", job=details, reviews=reviews,
        criteria=CRITERIA, estimate=historical_score(details), origin=origin, view=view,
    )


@router.post("/ranking/{job}")
def human_review(request: Request, job: int, csrf: str = Form(""),
                 fulfillment: int = Form(..., ge=1, le=10),
                 correctness: int = Form(..., ge=1, le=10), rework: int = Form(..., ge=1, le=10),
                 comment: str = Form("", max_length=500),
                 origin: Literal["all", "delegation", "task"] = Form("all"),
                 view: Literal["agent", "human", "combined"] = Form("agent"),
                 back: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    try:
        ctx.ranking.review(job, "human", fulfillment, correctness, rework, comment)
    except KeyError as exc:
        raise HTTPException(404, "Unknown delegation") from exc
    # Back to the list (same filter, view and page), with a one-time confirmation.
    if back.startswith("/ranking?") or back == "/ranking":
        sep = "&" if "?" in back else "?"
        return RedirectResponse(f"{back}{sep}saved=1#jobs", status_code=303)
    return RedirectResponse(f"/ranking?origin={origin}&view={view}&saved=1", status_code=303)
