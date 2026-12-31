"""Town Hall routes mounted inside Huo (/townhall, /townhall/{id}, /api/townhall/*)."""

from __future__ import annotations

import asyncio
import json
import logging
import math
from contextlib import closing, suppress
from dataclasses import replace
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from townhall import Participant, SessionConfig, render_markdown
from townhall.scheduler import check_schedule

from .. import aides, chat_debate, chat_work, quotas, secret_scrub, team_history
from ..chat_history import VALID_AGENTS
from ..db import managed_thread_objective
from ..workflow_bridge import DEFAULT_QUOTA_MAX_AGE
from ..task_store import UpdateInProgress
from ..task_card import AGENT_MARKS
from ..task_models import opencode_groups, readable_model_name
from ..townhall_bridge import (
    DEFAULT_GUEST_POOL,
    DEFAULT_TURN_TIMEOUT_SECONDS,
    MAX_DEBATE_SECONDS,
    MAX_PARTICIPANTS,
    MAX_TURN_TIMEOUT_SECONDS,
    MIN_PARTICIPANTS,
    MIN_TURN_TIMEOUT_SECONDS,
    PROVIDER_LABELS,
    VALID_PROVIDERS,
    build_core_participants,
    build_participants,
    build_schedule_spec,
    clamp_debate_limit,
    clamp_turn_timeout,
    format_provider_quotas,
    pick_strong_model,
    resolve_moderator_id,
    short_time,
)
from ..sse import PING
from ..tongue import under
from . import once
from .deps import CTX, AppContext

router = APIRouter()
_log = logging.getLogger(__name__)
CATALOG_TTL = 30
SESSION_PAGE = 6
OBJECTIVE_PAGE = 8

_DEMO_MODELS: dict[str, list[dict[str, str]]] = {
    "claude-code": [
        {"id": "claude-opus-4-6", "label": "Claude Opus 4.6"},
        {"id": "claude-sonnet-4-6", "label": "Claude Sonnet 4.6"},
    ],
    "codex": [
        {"id": "gpt-5.6-astra", "label": "GPT 5.6 Astra"},
        {"id": "gpt-5.6-mini", "label": "GPT 5.6 Mini"},
    ],
    "gemini": [
        {"id": "gemini-4-neon", "label": "Gemini 4 Neon"},
        {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash"},
    ],
    "opencode": [
        {"id": m, "label": readable_model_name(m)} for m in DEFAULT_GUEST_POOL
    ],
}


def _debate_folders(ctx: AppContext) -> list[dict]:
    """Folders a Town Hall may read: the chat's, without the owner's work folders.
    A debate lets several models read freely, and a work folder can be a whole Desktop.
    A chat's copy (HX-39) is of that chat: a debate reads the repository."""
    return [f for f in ctx.chat_folders() if f.get("kind") not in ("folder", "copy")]


def _resolve_folder(ctx: AppContext, folder_key: str) -> tuple[str, str]:
    """Resolve an allowlisted folder key (`owner/repo` or `scratch`) to `(key, path_str)`."""
    key = (folder_key or "").strip()
    if not key:
        return "", ""
    for item in _debate_folders(ctx):
        if item["key"] == key:
            p: Path = item["path"]
            return key, str(p) if p.is_dir() else ""
    raise HTTPException(400, "Unknown workspace folder.")


def _folder_key_for_workspace(ctx: AppContext, workspace: str) -> str:
    if not workspace:
        return ""
    try:
        target = Path(workspace).resolve()
    except OSError:
        return ""
    for item in _debate_folders(ctx):
        try:
            if Path(item["path"]).resolve() == target:
                return item["key"]
        except OSError:
            continue
    return ""


def _ends(ctx: AppContext, sid: str) -> str:
    """TC-14: until when the debate runs, and the synthesis at the latest. "" when Huo is not running it."""
    active = ctx.townhall.get_active(sid)
    if active is None or active.done or not active.ends_by:
        return ""
    # Up to the whole minute: "14:05" is said of what can last until 14:05:00, not until 14:05:50.
    at, by = (time.strftime("%H:%M", time.localtime(math.ceil(moment / 60) * 60)) for moment in (active.closes_at, active.ends_by))
    return ctx.t["th_limits_live" if active.closes_at else "th_limits_live_none"].format(at=at, by=by)


def _folder_names(ctx: AppContext) -> dict[str, str]:
    """The folders a debate may have read, by their path, as `owner/repo`."""
    out: dict[str, str] = {}
    for item in _debate_folders(ctx):
        with suppress(OSError):
            out[str(Path(item["path"]).resolve())] = item["key"]
        out[str(item["path"])] = item["key"]
    return out


def _filter_guest_pool(pool: Iterable[str], exclude_models: Iterable[str]) -> list[str]:
    """Remove excluded/duplicate models (case-insensitive) while preserving order."""
    excluded = {m.strip().lower() for m in exclude_models if m and m.strip()}
    seen: set[str] = set()
    out: list[str] = []
    for raw in pool:
        m = (raw or "").strip()
        if not m:
            continue
        low = m.lower()
        if low in excluded or low in seen:
            continue
        seen.add(low)
        out.append(m)
    return out


def _recent_turn_times(store) -> dict[str, float]:
    """Bound the read to 100 turns. Older stores do not distinguish demos."""
    with closing(store._connect()) as db:
        rows = db.execute(
            "SELECT model, duration_seconds, error FROM turns ORDER BY id DESC LIMIT 100"
        ).fetchall()
    result = {}
    for model, seconds, error in rows:
        if seconds > 0 and not error:
            result.setdefault(model, round(seconds, 2))
    return result


async def _catalog(ctx: AppContext, *, cached: bool):
    entry = ctx.townhall_catalog
    if cached and entry and time.monotonic() - entry[0] < CATALOG_TTL:
        return entry
    available = await asyncio.to_thread(ctx.runner.agents_available)
    cli_agents = [a for a in ("claude-code", "codex", "gemini") if not available.get(a, "missing")]
    marks, oc_list, *cats = await asyncio.gather(
        asyncio.to_thread(lambda: ctx.agent_prefs["models"]),
        asyncio.to_thread(ctx.offered_opencode) if not available.get("opencode") else asyncio.sleep(0, result=[]),
        *(asyncio.to_thread(ctx.offered, a) for a in cli_agents),
    )
    entry = (time.monotonic(), available, oc_list, dict(zip(cli_agents, cats, strict=True)), marks)
    ctx.townhall_catalog = entry
    return entry


async def _load_model_choices(ctx: AppContext, *, cached: bool = False) -> dict[str, Any]:
    # Only the display catalog is cached. Quotas always come from the latest local readings.
    catalog, quota_views = await asyncio.gather(
        _catalog(ctx, cached=cached),
        asyncio.to_thread(quotas.all_windows, ctx.settings.data_dir, ctx.settings.codex_home),
        return_exceptions=True,
    )
    errors = []
    if isinstance(catalog, Exception):
        if not cached:
            raise catalog
        _log.warning("Town Hall catalog unavailable (%s)", type(catalog).__name__)
        errors.append(ctx.t["th_catalog_error"])
        catalog = (time.monotonic(), dict.fromkeys(VALID_PROVIDERS, "missing"), [], {}, {})
    if isinstance(quota_views, Exception):
        _log.warning("Town Hall quota readings unavailable (%s)", type(quota_views).__name__)
        errors.append(ctx.t["th_quota_error"])
        quota_views = []
    loaded, available, oc_list, catalogs, marks = catalog
    excluded = ctx.settings.townhall_guest_exclude
    go_models = _filter_guest_pool([m for m in oc_list if m.startswith("opencode-go/")], excluded)
    guest_all = _filter_guest_pool(oc_list, excluded)
    guest_pool = go_models or guest_all or _filter_guest_pool(DEFAULT_GUEST_POOL, excluded)
    quota_map = format_provider_quotas(quota_views)

    for item in quota_map.values():
        item["stale"] = item["age_s"] > DEFAULT_QUOTA_MAX_AGE
        minutes = int(item["age_s"] // 60)
        if item["summary"]:
            label = ctx.t["th_stale_quota"] if item["stale"] else ctx.t["th_quota_age"]
            item["summary"] += " · " + label % minutes

    families: list[dict[str, Any]] = []
    for fid in VALID_PROVIDERS:
        is_avail = not available.get(fid, "missing")
        if fid == "opencode":
            models = [{"id": m, "label": readable_model_name(m)} for m in oc_list]
        else:
            cat = catalogs.get(fid, {})
            models = [
                {"id": mid, "label": readable_model_name(mid, meta.get("label", "")),
                 "efforts": meta.get("efforts", [])}
                for mid, meta in cat.items()
            ]
        for model in models:
            model["fav"] = model["id"] in marks.get(fid, {}).get("fav", ())
            model["metered"] = chat_debate.metered(fid, model["id"])
        families.append({
            "id": fid,
            "label": PROVIDER_LABELS[fid],
            "available": is_avail,
            "quota": quota_map.get(fid, {"summary": "", "min_left": None, "exhausted": False}),
            "models": models,
            "demo_models": _DEMO_MODELS[fid],
        })

    return {
        "available": available,
        "catalog_age": int(time.monotonic() - loaded),
        "errors": errors,
        "catalogs": catalogs,
        "families": families,
        "quotas": quota_map,
        "oc_models": guest_all,
        "oc_groups": opencode_groups(oc_list, ctx.t),
        "go_models": go_models,
        "default_guest_pool": guest_pool,
        "defaults": {
            "gemini": pick_strong_model(catalogs.get("gemini", {}), ("neon", "pro", "3.8")),
            "codex": pick_strong_model(catalogs.get("codex", {}), ("astra", "5.6", "codex")),
            "claude": pick_strong_model(catalogs.get("claude-code", {}), ("opus", "sonnet")),
        },
    }


def _with_efforts(ctx: AppContext, people: list[Participant], efforts: list[str], catalogs: dict) -> list[Participant]:
    """Accept an explicit level only for the exact provider and model that offered it."""
    if len(people) != len(efforts):
        raise HTTPException(400, ctx.t["fm_changed"])
    for person, level in zip(people, efforts, strict=True):
        if not level:
            continue
        model = catalogs.get(person.provider, {}).get(person.model, {})
        if not level.isascii() or not level.isalpha() or len(level) > 12 or level not in (model.get("efforts") or ()):
            raise HTTPException(409, ctx.t["fm_changed"])
    return [replace(p, effort=level) for p, level in zip(people, efforts, strict=True)]


async def _parse_participants(
    ctx: AppContext,
    providers: list[str],
    models: list[str],
    efforts: list[str] | None,
    *,
    legacy_models: dict[str, str] | None = None,
    use_demo: bool = False,
    allow_legacy_fallback: bool = False,
) -> list[Participant]:
    """Validate 2–4 dynamic participant rows, with optional fallback for legacy form callers."""
    if providers or models:
        if len(providers) != len(models):
            raise HTTPException(400, "Mismatched participant family and model fields.")
        try:
            participants = build_participants(list(zip(providers, models, strict=True)))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if len({(p.provider, p.model) for p in participants}) != len(participants):
            raise HTTPException(400, ctx.t["cd_changed"])
        if not efforts or not any(efforts):
            return participants
        if use_demo:
            raise HTTPException(400, ctx.t["fm_changed"])
        _, _, _, catalogs, _ = await _catalog(ctx, cached=True)
        return _with_efforts(ctx, participants, efforts, catalogs)
    if allow_legacy_fallback:
        leg = legacy_models or {}
        return build_core_participants(
            gemini_model=(leg.get("gemini") or "").strip() or ("gemini-4-neon" if use_demo else ""),
            codex_model=(leg.get("codex") or "").strip() or ("gpt-5.6-astra" if use_demo else ""),
            claude_model=(leg.get("claude") or "").strip() or ("claude-opus" if use_demo else ""),
        )
    raise HTTPException(400, f"Choose between {MIN_PARTICIPANTS} and {MAX_PARTICIPANTS} participants.")


async def _resolve_guest_pool(
    ctx: AppContext,
    guest_scope: str,
    *,
    use_demo: bool = False,
    exclude_models: Iterable[str] = (),
) -> list[str]:
    if guest_scope == "none":
        return []
    combined_exclude = [*exclude_models, *ctx.settings.townhall_guest_exclude]
    if use_demo:
        return _filter_guest_pool(DEFAULT_GUEST_POOL, combined_exclude)
    oc_models = (
        await asyncio.to_thread(ctx.opencode_models_fn)
        if not (await asyncio.to_thread(ctx.runner.agents_available)).get("opencode")
        else []
    )
    if guest_scope == "go":
        raw_pool = [m for m in oc_models if m.startswith("opencode-go/")]
    else:
        raw_pool = list(oc_models)
    base_pool = raw_pool or list(DEFAULT_GUEST_POOL)
    return _filter_guest_pool(base_pool, combined_exclude)


async def render_townhall(
    request: Request,
    ctx: AppContext,
    *,
    status_code: int = 200,
    orch_error: str = "",
    orch_form: dict[str, str] | None = None,
) -> HTMLResponse:
    def page_number(key: str) -> int:
        value = request.query_params.get(key, "1")
        if not value.isascii() or not value.isdecimal() or len(value) > 7 or int(value) < 1:
            raise HTTPException(400, "Invalid page")
        return int(value)

    sp, op = page_number("sp"), page_number("op")
    # HX-04: opened from a conversation, both forms start with it. A refused objective keeps what he wrote.
    thread_id = (orch_form or {}).get("from_thread") or request.query_params.get("from_thread", "")
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id) if thread_id else None
    if thread_id and thread is None and orch_form is None:
        raise HTTPException(404, "Unknown chat thread")
    chat_origin = {"id": thread["id"], "agent": thread["agent"], "title": thread["title"]} if thread else None
    chat_draft = chat_work.draft(thread, ctx.lang) if thread else None
    folders = _debate_folders(ctx)
    orch = ctx.orchestration
    # One extra row detects a next page without counting the entire history.
    choices, sessions, schedules, objectives, orch_workspaces, timings = await asyncio.gather(
        _load_model_choices(ctx, cached=True),
        asyncio.to_thread(ctx.townhall.store.list_sessions, limit=SESSION_PAGE + 1, offset=(sp - 1) * SESSION_PAGE),
        asyncio.to_thread(ctx.townhall.store.list_schedules),
        asyncio.to_thread(orch.list_objectives, OBJECTIVE_PAGE + 1, (op - 1) * OBJECTIVE_PAGE)
        if orch else asyncio.sleep(0, result=[]),
        asyncio.to_thread(orch.workspaces) if orch else asyncio.sleep(0, result=[]),
        asyncio.to_thread(_recent_turn_times, ctx.townhall.store),
    )
    picker_i18n = {
        "team": under(ctx.t, "team_"),
        "metered": ctx.t["cd_cost"], "duplicate": ctx.t["cd_changed"],
        "details": ctx.t["details"],
        "moderator": ctx.t["th_moderator"],
        "timings": timings,
        "choose_family": ctx.t["th_choose_family"],
        "choose_model": ctx.t["th_choose_model"],
        "choose_family_first": ctx.t["th_choose_family_first"],
        "no_models": ctx.t["th_no_models"],
        "not_installed": ctx.t["th_not_installed"],
        "quota_low": ctx.t["th_quota_low"],
        "remove_model": ctx.t["th_remove_model"],
        "add_model": ctx.t["th_add_model"],
        "moderator_pick": ctx.t["th_moderator_pick"],
        "slot_label": ctx.t["th_slot_label"],
        "statuses": {st: ctx.t["th_st_" + st] for st in ("completed", "failed", "cancelled", "interrupted", "running")},
        "status_error": ctx.t["th_status_error"],
        "status_updated": ctx.t["th_status_updated"],
    }
    return ctx.page(
        request,
        "townhall.html",
        "townhall",
        status_code=status_code,
        folders=folders,
        sessions=sessions[:SESSION_PAGE],
        sp=sp, op=op, more_sessions=len(sessions) > SESSION_PAGE, more_objectives=len(objectives) > OBJECTIVE_PAGE,
        catalog_age=choices["catalog_age"], choice_errors=choices["errors"],
        schedules=schedules,
        available=choices["available"],
        catalogs=choices["catalogs"],
        families=choices["families"],
        picker_i18n=picker_i18n,
        min_participants=MIN_PARTICIPANTS,
        max_participants=MAX_PARTICIPANTS,
        turn_timeout_min=MIN_TURN_TIMEOUT_SECONDS,
        turn_timeout_max=MAX_TURN_TIMEOUT_SECONDS,
        turn_timeout_default=DEFAULT_TURN_TIMEOUT_SECONDS,
        limits=ctx.t["th_limits_none"].format(turn=short_time(DEFAULT_TURN_TIMEOUT_SECONDS)),
        debate_seconds_max=MAX_DEBATE_SECONDS,
        defaults=choices["defaults"],
        go_count=len(choices["go_models"]),
        oc_count=len(choices["oc_models"]),
        active_count=ctx.townhall.active_count(),
        objectives=objectives[:OBJECTIVE_PAGE],
        orch_workspaces=orch_workspaces,
        orch_enabled=orch is not None,
        orch_error=orch_error,
        orch_form=orch_form or ({"goal": chat_draft["goal"], "workspace": chat_draft["folder"]} if chat_draft else {}),
        chat_origin=chat_origin, chat_draft=chat_draft,
    )


@router.get("/townhall", response_class=HTMLResponse)
async def townhall_page(request: Request, ctx: AppContext = CTX):
    return await render_townhall(request, ctx)


@once.post(router, "/townhall")
async def townhall_create(
    request: Request,
    csrf: str = Form(""),
    topic: str = Form(""),
    desired_output: str = Form("", max_length=500),
    folder: str = Form(""),
    mode: str = Form("council"),
    rounds: int = Form(1),
    max_turns: int = Form(6),
    max_seconds: float = Form(0.0),
    turn_timeout_seconds: float = Form(DEFAULT_TURN_TIMEOUT_SECONDS),
    moderator: str = Form("0"),
    participant_provider: Annotated[list[str] | None, Form()] = None,
    participant_model: Annotated[list[str] | None, Form()] = None,
    participant_effort: Annotated[list[str] | None, Form()] = None,
    gemini_model: str = Form(""),
    codex_model: str = Form(""),
    claude_model: str = Form(""),
    guest_scope: str = Form("go"),
    demo_mode: str = Form(""),
    from_thread: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    topic_clean = topic.strip()
    if not topic_clean:
        raise HTTPException(400, "Topic is required.")
    if desired_output.strip():
        topic_clean += "\n\n" + desired_output.strip()
    _, ws_path = _resolve_folder(ctx, folder)
    use_demo = demo_mode == "1"

    legacy_present = bool(gemini_model.strip() or codex_model.strip() or claude_model.strip())
    participants = await _parse_participants(
        ctx, participant_provider or [], participant_model or [], participant_effort,
        legacy_models={"gemini": gemini_model, "codex": codex_model, "claude": claude_model},
        use_demo=use_demo,
        allow_legacy_fallback=use_demo or legacy_present,
    )
    guest_pool = await _resolve_guest_pool(
        ctx,
        guest_scope,
        use_demo=use_demo,
        exclude_models=[p.model for p in participants],
    )

    cfg = SessionConfig(
        topic=topic_clean,
        participants=participants,
        mode="open_floor" if mode == "open_floor" else "council",
        workspace=ws_path,
        guest_pool=guest_pool,
        debate_rounds=max(0, min(3, int(rounds))),
        max_turns=max(2, min(30, int(max_turns))),
        max_duration_seconds=clamp_debate_limit(max_seconds),
        turn_timeout_seconds=clamp_turn_timeout(turn_timeout_seconds),
        moderator_id=resolve_moderator_id(moderator, participants),
        language=ctx.lang,
        isolate_workspace=not use_demo,
    )
    sid = _start_debate(ctx, cfg, demo=use_demo)
    await asyncio.to_thread(chat_work.link, ctx.store.dir, from_thread, chat_work.DEBATE, sid)
    return RedirectResponse(f"/townhall/{sid}", status_code=303)


def _start_debate(ctx: AppContext, cfg: SessionConfig, *, demo: bool = False) -> str:
    try:
        return ctx.townhall.start_session(cfg, demo=demo)
    except UpdateInProgress as exc:
        # GN-91: no session starts while a self-update holds the queue.
        raise HTTPException(503, ctx.t["update_moving"]) from exc


def _source(ctx: AppContext, thread_id: str) -> dict | None:
    if not thread_id:
        return None
    thread = ctx.chat_history.get_thread(thread_id)
    if thread is None:
        raise HTTPException(404, ctx.t["cd_gone"])
    if managed_thread_objective(ctx.store.dir, thread_id):
        raise HTTPException(409, ctx.t["cd_managed"])
    return thread


@router.post("/api/chat-debates/prepare")
async def prepare_debate(request: Request, body: chat_debate.Prepare, ctx: AppContext = CTX):
    """Keep the text out of URLs and request logs. No model is asked to parse it."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if secret_scrub.known(body.words):
        raise HTTPException(400, ctx.t["more_key"])
    return await _debate_choices(ctx, body.thread, body.words)


@router.get("/api/chat-debates/choices")
async def debate_choices(thread: str = "", ctx: AppContext = CTX):
    """Opening the menu with no question is read-only, just like opening the full form."""
    return await _debate_choices(ctx, thread, "")


async def _debate_choices(ctx: AppContext, source: str, words: str):
    thread = await asyncio.to_thread(_source, ctx, source)
    choices, places = await asyncio.gather(_load_model_choices(ctx, cached=True), asyncio.to_thread(_debate_folders, ctx))
    families = [{"id": f["id"], "label": f["label"], "available": f["available"],
                 "quota": {k: f["quota"].get(k) for k in ("summary", "exhausted", "min_left", "stale")},
                 "models": [{"id": m["id"], "label": m["label"], "metered": m["metered"],
                             "fav": m["fav"], "efforts": m.get("efforts", [])}
                            for m in f["models"]]} for f in choices["families"]]
    folders = [{"key": f["key"], "label": f["label"]} for f in places]
    draft = chat_debate.unpack(words, families)
    return JSONResponse({**draft, "families": families, "folders": folders, "errors": choices["errors"],
                         "context": chat_work.draft(thread, ctx.lang)["topic"] if thread and any(
                             m["role"] in ("user", "assistant") for m in thread["messages"]) else ""},
                        headers={"Cache-Control": "private, no-store"})


def _debate_origin(ctx: AppContext, body: chat_debate.Start, sid: str, folder_label: str) -> None:
    # A debate can be the first thing in the conversation. Do not start a chat agent or give
    # the participants its workspace, permissions, history, credentials or pending attachments.
    thread = body.thread
    if not thread:
        saved = ctx.chat_history.create_thread(agent=body.agent, model=body.chat_model, effort=body.chat_effort,
                                               folder_key=body.chat_folder, folder_label=folder_label, aide_id=body.aide,
                                               title=body.topic.strip().splitlines()[0][:90])
        thread = saved["id"]
        if body.chat_copy:
            ctx.chat_history.append_message(thread, "system", body.chat_copy.model_dump_json(), meta=chat_work.COPY_PLAN)
    if not chat_work.link(ctx.store.dir, thread, chat_work.DEBATE, sid):
        _log.warning("The chat was deleted while linking its debate")


@router.post("/api/chat-debates")
async def start_chat_debate(request: Request, body: chat_debate.Start, ctx: AppContext = CTX):
    """The same admission gate and durable link as the full form, with a JSON receipt for the chat."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if secret_scrub.known(body.topic):
        raise HTTPException(400, ctx.t["more_key"])
    data = ctx.store.dir
    ignore = {"once", "confirm_cost"}
    if body.thread:
        ignore.update({"chat_folder", "chat_model", "chat_effort", "aide", "chat_copy"})
    # Preserve pre-UX-03 receipts when all participants use their default.
    exclude = dict.fromkeys(ignore, True)
    if not any(person.effort for person in body.people):
        exclude["people"] = {"__all__": {"effort"}}
    key = once.message_key("chat-debate:" + body.model_dump_json(exclude=exclude), body.once)
    async with once.alone(key):
        prior = await asyncio.to_thread(once.kept, data, key)
        if prior:
            sid = prior.rsplit("/", 1)[-1]
        else:
            source = await asyncio.to_thread(_source, ctx, body.thread)
            if body.agent not in VALID_AGENTS or source and source["agent"] != body.agent:
                raise HTTPException(400, ctx.t["cd_gone"])
            if not source and body.aide and not await asyncio.to_thread(aides.get, ctx.settings.data_dir, body.aide):
                raise HTTPException(409, ctx.t["hp_err_gone"])
            if body.chat_copy and (source or not body.chat_folder or body.agent == "local"):
                raise HTTPException(400, ctx.t["cd_folder"])
            label = ""
            if not source and body.chat_folder:
                folders = await asyncio.to_thread(ctx.chat_folders)
                place = next((f for f in folders if f["key"] == body.chat_folder), None)
                if not place or body.chat_copy and (place.get("kind") or body.chat_folder == "scratch"):
                    raise HTTPException(400, ctx.t["cd_folder"])
                label = place["label"]
            _, workspace = await asyncio.to_thread(_resolve_folder, ctx, body.folder)
            if body.folder and not workspace:
                raise HTTPException(400, ctx.t["cd_folder"])
            if not body.topic.strip() or body.moderator >= len(body.people):
                raise HTTPException(400, ctx.t["cd_missing"])
            choices = await _load_model_choices(ctx, cached=True)
            available = {(f["id"], m["id"]) for f in choices["families"] if f["available"] for m in f["models"]}
            pairs = [(person.provider, person.model) for person in body.people]
            if len(set(pairs)) != len(pairs) or not set(pairs) <= available:
                raise HTTPException(409, ctx.t["cd_changed"])
            if not body.confirm_cost and any(chat_debate.metered(*pair) for pair in pairs):
                raise HTTPException(409, ctx.t["cd_metered"])
            people = _with_efforts(ctx, build_participants(pairs), [p.effort for p in body.people], choices["catalogs"])
            cfg = SessionConfig(topic=body.topic.strip(), participants=people, mode=body.mode, workspace=workspace,
                                guest_pool=[], debate_rounds=body.rounds, max_turns=body.turns,
                                turn_timeout_seconds=DEFAULT_TURN_TIMEOUT_SECONDS,
                                moderator_id=people[body.moderator].id, language=ctx.lang, isolate_workspace=True)
            sid = _start_debate(ctx, cfg)
            # Keep the receipt before linking. A lost response must never pay for the same debate twice.
            await asyncio.to_thread(once.keep, data, key, f"/townhall/{sid}")
            await asyncio.to_thread(_debate_origin, ctx, body, sid, label)
        origin = await asyncio.to_thread(chat_work.origin, data, chat_work.DEBATE, sid)
    return JSONResponse({"id": sid, "origin": origin, "url": f"/townhall/{sid}"}, headers={"Cache-Control": "private, no-store"})


@router.get("/townhall/history", response_class=HTMLResponse)
async def townhall_history(request: Request, ctx: AppContext = CTX):
    """TC-17: debates and objectives in one list, newest first, with what he looks for."""
    f = team_history.Filters.read(request.query_params)
    path, orch = ctx.townhall.store.db_path, ctx.orchestration
    room = f.page * team_history.PAGE + 1

    def read() -> tuple[list[dict], list[str]]:
        names = _folder_names(ctx)
        found = team_history.debates(path, f, room, names) if f.kind != "objective" else []
        if orch and f.kind != "debate":
            found = sorted(found + team_history.objectives(orch, f, room), key=lambda i: i["at"], reverse=True)
        shown = found[room - 1 - team_history.PAGE:room]
        tasks = team_history.tasks_of(ctx.store.dir, ctx.store, [i["id"] for i in shown if i["kind"] == "debate"])
        for item in shown:
            item["tasks"] = tasks.get(item["id"], [])
        return shown, team_history.projects(path, names, orch)

    items, projects = await asyncio.to_thread(read)
    return ctx.page(
        request, "townhall_history.html", "townhall", f=f, items=items[:team_history.PAGE],
        more=len(items) > team_history.PAGE, projects=projects, kinds=team_history.KINDS if orch else (),
        agents=team_history.AGENTS, results=(*team_history.RESULTS, team_history.OPEN), marks=AGENT_MARKS,
        names=PROVIDER_LABELS,
    )


@router.get("/townhall/{session_id}.md")
async def townhall_markdown(session_id: str, ctx: AppContext = CTX):
    rec = await asyncio.to_thread(ctx.townhall.store.get, session_id)
    if rec is None:
        raise HTTPException(404, "Town Hall session not found.")
    return PlainTextResponse(render_markdown(rec), media_type="text/markdown; charset=utf-8")


@router.get("/townhall/{session_id}", response_class=HTMLResponse)
async def townhall_detail(request: Request, session_id: str, ctx: AppContext = CTX):
    rec = await asyncio.to_thread(ctx.townhall.store.get, session_id)
    if rec is None:
        raise HTTPException(404, "Town Hall session not found.")
    folder_key = _folder_key_for_workspace(ctx, rec.workspace)
    repo_key = folder_key if "/" in folder_key else ""
    recovery = None
    if rec.status == "interrupted" and (not rec.workspace or folder_key):
        recovery = await asyncio.to_thread(ctx.townhall.recovery.read, rec)
    transcript_turns = [
        t for t in rec.turns
        if t.phase != "vote_guest" and not (t.phase == "synthesis" and rec.conclusion is not None)
    ]
    live_i18n = {
        "connecting": ctx.t["th_live_connecting"],
        "connected": ctx.t["th_live_connected"],
        "reconnecting": ctx.t["th_live_reconnecting"],
        "thinking": ctx.t["th_live_thinking"],
        "storage_error": ctx.t["th_storage_error"],
        "restored": ctx.t["th_restored"],
        "unread": ctx.t["th_unread"],
        "result": ctx.t["th_show_result"],
    }
    people = {p.id: n % 6 + 1 for n, p in enumerate(rec.participants)}      # the tone of each speaker
    marks = {p.id: AGENT_MARKS[p.provider] for p in rec.participants if p.provider in ("claude-code", "codex", "gemini", "opencode")}
    talk_i18n = {"people": people, "marks": marks, "copy": ctx.t["chat_copy"], "whole": ctx.t["th_whole"], "less": ctx.t["th_less"],
                 "thinking": ctx.t["th_live_thinking"],
                 **{f"phase_{k}": ctx.t[f"th_part_{k}"] for k in ("independent", "debate", "open_floor", "synthesis")}}
    return ctx.page(
        request,
        "townhall_detail.html",
        "townhall",
        session=rec,
        recovery=recovery,
        transcript_turns=transcript_turns,
        folder_key=folder_key,
        ends=_ends(ctx, session_id) if rec.status == "running" else "",
        came_out=(await asyncio.to_thread(team_history.tasks_of, ctx.store.dir, ctx.store, [session_id])).get(session_id, []),
        repo_key=repo_key,
        live_i18n=live_i18n,
        people=people,
        marks=marks,
        model_names={p.id: readable_model_name(p.model) for p in rec.participants},
        talk_i18n=talk_i18n,
        chat_origin=await asyncio.to_thread(chat_work.origin, ctx.store.dir, chat_work.DEBATE, session_id),
    )


@router.post("/townhall/{session_id}/resume")
async def townhall_resume(
    request: Request, session_id: str, csrf: str = Form(""), approved: str = Form(""),
    interrupted_at: float = Form(...), ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    if approved != "1":
        raise HTTPException(400, ctx.t["th_resume_approve"])
    allowed = {str(f["path"].resolve()) for f in _debate_folders(ctx) if f["path"].is_dir()}
    try:
        await asyncio.to_thread(ctx.townhall.resume_session, session_id, interrupted_at,
                                approved=True, workspaces=allowed)
    except UpdateInProgress as exc:
        raise HTTPException(503, ctx.t["update_moving"]) from exc
    except ValueError as exc:
        raise HTTPException(409, ctx.t["th_resume_stale"]) from exc
    return RedirectResponse(f"/townhall/{session_id}", status_code=303)


@router.post("/townhall/{session_id}/retry-synthesis")
async def townhall_retry_synthesis(
    request: Request, session_id: str, csrf: str = Form(""), approved: str = Form(""),
    expected_turns: int = Form(...), ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    if approved != "1":
        raise HTTPException(400, ctx.t["th_retry_approve"])
    try:
        await asyncio.to_thread(ctx.townhall.retry_synthesis, session_id, expected_turns, approved=True)
    except UpdateInProgress as exc:
        raise HTTPException(503, ctx.t["update_moving"]) from exc
    except ValueError as exc:
        raise HTTPException(409, ctx.t["th_retry_stale"]) from exc
    return RedirectResponse(f"/townhall/{session_id}", status_code=303)


@router.post("/townhall/{session_id}/cancel")
async def townhall_cancel(
    request: Request,
    session_id: str,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    ctx.townhall.cancel_session(session_id)
    return RedirectResponse(f"/townhall/{session_id}", status_code=303)


@router.post("/townhall/schedules")
async def townhall_schedule_create(
    request: Request,
    csrf: str = Form(""),
    name: str = Form(""),
    topic: str = Form(""),
    folder: str = Form(""),
    mode: str = Form("council"),
    interval_hours: float = Form(168.0),
    allowed_hours: str = Form(""),
    max_seconds: float = Form(0.0),
    turn_timeout_seconds: float = Form(DEFAULT_TURN_TIMEOUT_SECONDS),
    moderator: str = Form("0"),
    participant_provider: Annotated[list[str] | None, Form()] = None,
    participant_model: Annotated[list[str] | None, Form()] = None,
    participant_effort: Annotated[list[str] | None, Form()] = None,
    guest_scope: str = Form("go"),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    if not name.strip() or not topic.strip():
        raise HTTPException(400, "Schedule name and topic are required.")
    _, ws_path = _resolve_folder(ctx, folder)
    if participant_provider or participant_model:
        participants = await _parse_participants(ctx, participant_provider or [], participant_model or [], participant_effort)
        guest_pool = await _resolve_guest_pool(
            ctx, guest_scope, exclude_models=[p.model for p in participants]
        )
    else:
        choices = await _load_model_choices(ctx)
        participants = build_core_participants(
            gemini_model=choices["defaults"]["gemini"],
            codex_model=choices["defaults"]["codex"],
            claude_model=choices["defaults"]["claude"],
        )
        guest_pool = (
            []
            if guest_scope == "none"
            else _filter_guest_pool(choices["default_guest_pool"], [p.model for p in participants])
        )
    spec = build_schedule_spec(
        name=name.strip(),
        topic=topic.strip(),
        participants=participants,
        workspace=ws_path,
        guest_pool=guest_pool,
        mode=mode,
        max_duration_seconds=max_seconds,
        turn_timeout_seconds=turn_timeout_seconds,
        moderator_id=resolve_moderator_id(moderator, participants),
        interval_hours=interval_hours,
        allowed_hours=allowed_hours,
        language=ctx.lang,
    )
    try:
        check_schedule(spec)          # e.g. hours written so that it would never run
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    await asyncio.to_thread(ctx.townhall.store.save_schedule, spec)
    return RedirectResponse("/townhall", status_code=303)


@router.post("/townhall/schedules/{schedule_id}/toggle")
async def townhall_schedule_toggle(
    request: Request,
    schedule_id: str,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    spec = await asyncio.to_thread(ctx.townhall.store.get_schedule, schedule_id)
    if spec is not None:
        await asyncio.to_thread(ctx.townhall.store.set_schedule_enabled, spec.id, not spec.enabled)
    return RedirectResponse("/townhall", status_code=303)


@router.post("/townhall/schedules/{schedule_id}/run")
async def townhall_schedule_run(
    request: Request,
    schedule_id: str,
    csrf: str = Form(""),
    demo_mode: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    try:
        sid = ctx.townhall.trigger_schedule_now(schedule_id, demo=(demo_mode == "1"))
    except UpdateInProgress as exc:
        raise HTTPException(503, ctx.t["update_moving"]) from exc
    return RedirectResponse(f"/townhall/{sid}" if sid else "/townhall", status_code=303)


@router.post("/townhall/schedules/{schedule_id}/delete")
async def townhall_schedule_delete(
    request: Request,
    schedule_id: str,
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    await asyncio.to_thread(ctx.townhall.store.delete_schedule, schedule_id)
    return RedirectResponse("/townhall", status_code=303)


@router.get("/api/townhall")
async def api_townhall_list(ctx: AppContext = CTX):
    sessions = await asyncio.to_thread(ctx.townhall.store.list_sessions, limit=50)
    schedules = [s.to_dict() for s in await asyncio.to_thread(ctx.townhall.store.list_schedules)]
    return JSONResponse({"sessions": sessions, "schedules": schedules})


@router.get("/api/townhall/status")
async def api_townhall_status(ids: str, ctx: AppContext = CTX):
    keys = list(dict.fromkeys(ids.split(",")))
    if len(keys) > 50 or any(not key or len(key) > 128 for key in keys):
        raise HTTPException(400, "Invalid session IDs")
    statuses = await asyncio.to_thread(ctx.townhall.store.session_statuses, keys)
    return JSONResponse({"statuses": statuses}, headers={"Cache-Control": "no-store"})


@router.get("/api/townhall/{session_id}")
async def api_townhall_detail(session_id: str, ctx: AppContext = CTX):
    rec = await asyncio.to_thread(ctx.townhall.store.get, session_id)
    if rec is None:
        raise HTTPException(404, "Town Hall session not found.")
    return JSONResponse(rec.to_dict())


@router.get("/api/townhall/{session_id}/events")
async def api_townhall_events(
    session_id: str,
    request: Request,
    after: int = 0,
    ctx: AppContext = CTX,
):
    start_idx = max(0, int(after))
    raw_last = (request.headers.get("last-event-id") or "").strip()
    if raw_last.isdigit():
        start_idx = max(start_idx, int(raw_last))

    async def _stream():
        active = ctx.townhall.get_active(session_id)
        if active is None:
            rec = await asyncio.to_thread(ctx.townhall.store.get, session_id)
            ev = {
                "type": f"session_{rec.status}" if rec else "session_failed",
                "session_id": session_id,
                "payload": {},
            }
            yield f"data: {json.dumps(ev)}\n\n"
            return

        # A position past the end (a stale Last-Event-ID) would wait for events that never come.
        idx = min(start_idx, len(active.events))
        last_sent = time.monotonic()
        while True:
            if await request.is_disconnected():
                return

            def _wait_batch(cur_idx: int):
                with active.cond:
                    if cur_idx >= len(active.events) and not active.done:
                        active.cond.wait(timeout=1.0)
                    return list(active.events[cur_idx:]), len(active.events), active.done

            batch, new_idx, done = await asyncio.to_thread(_wait_batch, idx)
            if batch:
                for offset, ev in enumerate(batch):
                    seq = idx + offset + 1
                    yield f"id: {seq}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                idx = new_idx
                last_sent = time.monotonic()
            else:
                idx = max(idx, new_idx)
                if not done and (time.monotonic() - last_sent) >= 10.0:
                    yield PING
                    last_sent = time.monotonic()
            if done and idx >= len(active.events):
                return

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
