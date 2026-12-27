"""Local model chat relay and ACP Agents chat routes (/chat, /api/agents, /api/chat)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

from ..agent_chat import (
    CHAT_AGENTS, CONTAINER_CONFIRM_AGENTS, EFFORTS, MAX_PROMPT_CHARS, MODES, WEB_SWITCH_MODES, ChatError,
    helpers_running, is_abliterated,
)
from ..chat_context import CompactError
from ..chat_continue import ContinueError
from ..chat_fork import ForkError
from ..chat_notify import viewing
from ..chat_documents import DocumentError, from_page, read_document, save_for_agent, seen_path
from ..learn_pages import part_for_chat
from .. import agent_prefs, aide_looks, aides, next_step, prompt_links, chat_approvals, chat_rules, chat_compare, chat_context, chat_continue, chat_files, chat_fork, chat_fresh, chat_given, chat_handover, chat_helpers, chat_limit, chat_list, chat_mentions, chat_questions, chat_quota, chat_resend, chat_reviewed, chat_stash, chat_steps, chat_workers, db, goal_check, outside, own_settings, projects, pull_watch, quotas, snooze, strain, worker_requests
from .. import chat_goal, marks, step_output
from ..chat_goal import GoalError, turns as goal_turns, with_rules as goal_rules
from ..agents import AGENTS, repo_key
from .. import chat_work
from ..chat_history import BY, HOOK, MAX_LISTED, TIMER, VALID_AGENTS, sent_meta
from ..chat_kept import AFTER_RESTART, CUT, WENT_ON, Said, unsaved, waiting as kept_waiting, writing
from ..chat_limit import LimitError
from ..chat_plan import normalize as normalize_plan
from ..background import secret_values
from ..chat_queue import QueueError
from ..local_harness import ToolError, run_harness_stream
from ..models import ModelError, chat_payload, validate_image_data_url
from ..chat_settings import SettingsError
from ..workbench import WorkbenchError
from ..sandbox import is_local_opencode_model, setup_text
from ..task_models import readable_model_name
from ..sse import PING
from ..tongue import under
from . import once
from . import shift_left as shift_left_routes
from .deps import CTX, AppContext
from . import workers as workers_routes
from .model_lists import groups
from .pulls import brought, usual_agent
from .voice import button as voice_button
from .workbench import here

router = APIRouter()
_SERVER_METAS = frozenset({*chat_continue.METAS, chat_reviewed.NOTE_META, WENT_ON, CUT, pull_watch.META, outside.STARTED, chat_handover.MOVED})   # only the server writes them
_log = logging.getLogger(__name__)

_MIME_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}

def _agent_error(ctx: AppContext,
                 exc: ChatError | QueueError | CompactError | GoalError | SettingsError | LimitError | ContinueError
                 | ForkError,
                 status: int = 409) -> HTTPException:
    text = ctx.t.get(exc.key, exc.key)
    return HTTPException(status, f"{text} {exc.detail}".strip())


def _get_chat(ctx: AppContext, chat_id: str):
    chat = ctx.agent_chats.get(chat_id)
    if chat is None:
        raise HTTPException(404, ctx.t["ag_closed"])
    return chat


def _attach_thread(chat, thread_id: str) -> None:
    chat._thread_id = thread_id
    chat._persisted_seq = 0
    chat._persist_lock = threading.Lock()


def _set_asks(ctx: AppContext, chat, thread: dict | None, level: str) -> None:
    """HX-62: what a conversation asks him when its agent starts: what he had allowed in it, in this
    same place, or what he chose for new ones. An agent without that level asks everything."""
    chat.restore_goal((thread or {}).get("goal_kept"))             # HX-92
    saved = chat_rules.kept(str((thread or {}).get("asks") or ""), chat.mode)
    if saved:
        chat.restore_asks(saved)
    level = level or (str(saved.get("level") or "") if saved else own_settings.get(ctx.settings.data_dir, "chat_asks"))
    if level in chat.levels() and level != chat.level:
        try:
            chat.set_level(level)
        except SettingsError as exc:
            chat.emit("notice", key=exc.key)
    if getattr(chat, "_thread_id", "") and (level or saved):
        _keep_asks(ctx, chat)


def _keep_asks(ctx: AppContext, chat) -> None:
    tid = getattr(chat, "_thread_id", "")
    if tid:
        # HX-78: one that asks everything is written down too when that is not what a new one does, or when
        # another agent started it: opened again, it would take what he chose for new ones.
        data = ctx.settings.data_dir
        always = own_settings.get(data, "chat_asks") != "each" or bool(outside.started_by(data, tid)) or ctx.chat_history.has_meta(tid, outside.STARTED)
        chat_rules.keep(lambda text: ctx.chat_history.set_asks(tid, text), chat, always=always)


def _chat_payload(chat) -> dict:
    info = dict(chat.info())
    tid = getattr(chat, "_thread_id", "")
    if tid:
        info["thread_id"] = tid
    # Messages waiting for the running turn (CH-02), so a reload shows them again.
    info["queue"] = chat.queue_state()
    info["plan"] = list(getattr(chat, "plan", []))   # the agent's current plan (CH-03)
    # How full its context is and whether it can compact (CH-04).
    info["context"] = chat.context_state()
    info["cache"] = chat.cache_state()                # TL-20: whether its prompt cache may be cold
    info["goal"] = chat.goal_state()                 # a goal that keeps the agent going (CH-05)
    # GN-193, GN-200: the container (Confirm or All permissions) reaches only its
    # provider, GitHub and the package registries ("allowlist") unless the owner
    # turned on the chat's "Open web" switch.
    info["open_web"] = bool(getattr(chat, "open_web", False))
    info["fast"] = bool(getattr(chat, "fast", False))      # HX-74
    if hasattr(chat, "asks_state"):
        info["asks"] = chat.asks_state()             # HX-62: what it asks him, and what it no longer does
    info["egress"] = "allowlist" if getattr(chat, "egress_route", None) is not None else ""
    return info


def _sync_agent_thread(ctx: AppContext, chat, *, force_partial: bool = False) -> bool:
    """Persist completed assistant turns from `chat.events` into SQLite once. False when his own
    message is still being saved: what came after it waits for the next call."""
    tid = getattr(chat, "_thread_id", "")
    lock = getattr(chat, "_persist_lock", None)
    if not tid or lock is None:
        return True
    with lock:
        start = int(getattr(chat, "_persisted_seq", 0))
        events = list(getattr(chat, "events", []))
        if start >= len(events):
            return True
        # Update resumable session_id if the CLI has reported one (Claude Code / Codex).
        sid = str(getattr(chat, "session_id", "") or "")
        if sid and chat.agent in ("claude-code", "codex"):
            ctx.chat_history.update_session(tid, sid)

        said = Said()
        last_persisted = start
        plan = None          # the latest plan seen, saved once at the end
        errored = False      # a turn ended in an error and nobody wrote after it (GN-114)
        cache = None         # TL-20: the last answer's prompt cache, saved once at the end

        def flush(meta: str = "", over: bool = False) -> None:
            """Save what the agent has said so far in this turn as one message."""
            done = said.take(over)
            if done:
                ctx.chat_history.append_message(
                    tid, "assistant", done["text"], reasoning=done["thought"], meta=meta, tools=done["tools"])

        early = False
        for idx in range(start, len(events)):
            ev = events[idx]
            kind = ev.get("type")
            said.add(ev)
            if kind == "user":
                if not ev.get("queued") and unsaved(chat, idx):
                    early = True
                    break
                errored = False
                if ev.get("queued"):
                    # A queued message is saved when it is delivered, not when it was
                    # written. One steered into a running turn splits that turn's text.
                    flush()
                    # A goal's automatic message is saved as "<n>/<max>", and the answer to a
                    # step as the step's name; the page words both.
                    meta = "goal-continue" if ev.get("goal") == "continue" else ""
                    if ev.get("step") in chat_steps.OUTCOMES:
                        meta = f"step-{ev['step']}:{ev.get('step_id') or ''}"
                    if ev.get("by"):                    # HX-78
                        meta = outside.by_meta(str(ev["by"]))
                    if ev.get("sched"):                 # HX-79
                        meta = sent_meta(ev["sched"])
                    ctx.chat_history.append_message(
                        tid, "user", str(ev.get("note") or ev.get("text") or ""), meta=meta, files=ev.get("files"))
                # Other user turns are already saved on POST /prompt; advance marker.
                last_persisted = idx + 1
            elif kind == "plan":
                plan = ev.get("entries")
            elif kind == "compacted":
                # A line in the saved history, so a reload shows where the context was compacted.
                flush()
                ctx.chat_history.append_message(
                    tid, "system", f"{int(ev.get('before') or 0)} {int(ev.get('after') or 0)}", meta="compacted")
                last_persisted = idx + 1
            elif kind == "goal" and (ev.get("state") != "ended" or ev.get("quiet")):
                ctx.chat_history.set_goal(tid, chat_goal.keep(ev))      # HX-92: what he can go on with
            elif kind == "goal":
                ctx.chat_history.set_goal(tid, chat_goal.keep(ev))
                # Why a goal ended, as "<reason> <detail>". It can end in the middle of a
                # turn (the owner wrote): what the agent had said so far is saved first.
                flush()
                ctx.chat_history.append_message(
                    tid, "system", f"{ev.get('reason') or ''} {ev.get('detail') or ''}".strip(), meta="goal-end")
                last_persisted = idx + 1
            elif kind == "mode":
                # The permission mode changed, with a new session (GN-46): "<before> <after>".
                flush()
                ctx.chat_history.append_message(
                    tid, "system", f"{ev.get('before') or ''} {ev.get('mode') or ''}", meta="mode")
                last_persisted = idx + 1
            elif kind == "open_web":
                # Confirm's "Open web" switch changed, with a new container (GN-193): "on" or "off".
                flush()
                ctx.chat_history.append_message(tid, "system", "on" if ev.get("on") else "off", meta="open-web")
                last_persisted = idx + 1
            elif kind == "settings":
                # The model or effort changed between turns (GN-46): "<model> <effort>", plus
                # the full name the agent gave an alias ("opus" → "claude-opus-5-5").
                flush()
                line = f"{ev.get('model') or ''} {ev.get('effort') or ''} {ev.get('resolved') or ''}".strip()
                ctx.chat_history.append_message(tid, "system", line, meta="settings")
                last_persisted = idx + 1
            elif kind == "worker_request" and ev.get("id"):
                # AO-08: where the agent asked for a worker, so a reload draws its card after the answer.
                flush()
                ctx.chat_history.append_message(tid, "system", str(ev.get("what") or ""),
                                                meta=f"{worker_requests.META}:{ev['id']}")
                last_persisted = idx + 1
            elif kind == "shift_left" and ev.get("id"):
                # SL: where the agent proposed a shift-left rule, so a reload draws its card.
                flush()
                ctx.chat_history.append_message(tid, "system", str(ev.get("rule") or ev["id"]),
                                                meta=f"shift-left:{ev['id']}")
                last_persisted = idx + 1
            elif kind in ("done", "error", "closed"):
                if kind == "error":
                    errored = True
                if kind == "done" and ev.get("cache_ttl"):
                    cache = ev
                flush(str(ev.get("reason") or "") if kind == "done" else "", over=True)
                if kind == "error" and ev.get("limit"):
                    # The usage-limit card (GN-116) comes back after a reload; the CLI's line is its text.
                    ctx.chat_history.append_message(tid, "system", str(ev.get("text") or "")[:500], meta="usage-limit")
                last_persisted = idx + 1

        if force_partial and not early and (said.text or said.thought or said.tools):
            flush(over=True)
            last_persisted = len(events)

        if plan is not None:
            ctx.chat_history.set_plan(tid, plan)
        if errored:
            ctx.chat_history.set_failed(tid, True)
        if cache is not None:
            ctx.chat_history.set_cache(tid, cache.get("cache_used"), cache.get("cache_ttl"), cache.get("cache_at"))
        chat._persisted_seq = last_persisted
        return not early


def _load_thread(ctx: AppContext, thread_id: str) -> dict | None:
    """A saved thread, plus the live conversation behind it when its agent still runs.

    A reload, or the same thread opened on the phone, used to show the saved
    history only and lose the running agent (and now its queue). `live.after`
    is where the page continues reading events: everything before it is
    already in the saved messages, so nothing is drawn twice.
    """
    chat = ctx.agent_chats.for_thread(thread_id)
    if chat is not None:
        _sync_agent_thread(ctx, chat)
    thread = ctx.chat_history.get_thread(thread_id, debate_limit=chat_work.MAX_ITEMS)
    if thread is not None and chat is not None:
        thread["live"] = {**_chat_payload(chat), "after": int(getattr(chat, "_persisted_seq", 0))}
    elif thread is not None:
        # HX-76: its agent is closed. What waits in it, and whether it is about to go on after a restart.
        thread["waiting"] = [{"id": q["id"], "text": q.get("note") or q["text"], "attachments": q.get("attachments") or 0,
                              "step": (q.get("flags") or {}).get("step", "")} for q in kept_waiting(ctx.settings.data_dir, thread_id)]
        thread["going_on"] = ctx.chat_keeper is not None and ctx.chat_keeper.going_on(thread_id)
    if thread is not None and repo_key(thread.get("folder_key") or "") != (thread.get("folder_key") or ""):
        # HX-39: its copy, for a page drawn before it was made; false when he deleted it.
        copy = next((c for c in ctx.chat_folders() if c["key"] == thread["folder_key"]), None)
        thread["copy"] = {k: copy[k] for k in ("key", "label", "branch", "fork")} if copy else False
    if thread is not None:
        if plan := chat_work.pending_copy(thread):
            thread["pending_copy"] = json.loads(plan)
        # TL-20: the cold-cache figures, from the live agent when it knows them, else from
        # the last answer saved with the thread (its agent is closed after 30 idle minutes).
        live = thread.get("live", {}).get("cache") or {}
        saved = thread.get("cache") or {}
        thread["cache"] = live if live.get("ttl") else chat_context.cache_view(
            saved.get("used"), saved.get("at"), saved.get("ttl"))
    return thread


def _live_state(ctx: AppContext, thread_id: str) -> str:
    """What the conversation's agent is at: "approval" or "question" (it waits for him), "running" (a
    turn), "waiting" (its turn is over and a subagent of its goes on: HX-104), else ""."""
    return _agent_state(ctx.agent_chats.for_thread(thread_id))


def _agent_state(chat: Any) -> str:
    if chat is None:
        return ""
    if chat.pending:            # HX-58: a question with its options is not an approval
        return "question" if set(chat.pending) <= set(getattr(chat, "_questions", {}) or {}) else "approval"
    return "running" if chat.busy else "waiting" if helpers_running(chat) else ""


def turn_since(chat: Any) -> float:
    """When the turn that is running began, from what the chat has said; 0 when it does not say."""
    began = 0.0
    for event in reversed(getattr(chat, "events", None) or []):
        if event["type"] in ("done", "closed"):
            break
        if event["type"] == "user" or event.get("key") == "ag_helper_woke":
            began = event.get("ts") or 0.0
    return began


def _going_on(ctx: AppContext) -> dict[str, str]:
    """HX-104: what goes on for a conversation whose agent is still: the checks of the pull request
    it follows, or a task it started."""
    return {**dict.fromkeys(pull_watch.checking(ctx.settings.data_dir), "checks"), **dict.fromkeys(ctx.store.chats_with_work(), "tasks")}


def _list_threads(ctx: AppContext, *, limit: int = 60, snoozed: bool | None = False,
                  done: bool | None = False, aided: bool = False) -> list[dict]:
    """A single list for the inbox or a helper."""
    threads = ctx.chat_history.list_threads(limit=limit, snoozed=snoozed, done=done, aided=aided)
    _add_states(ctx, threads)
    return threads


def _add_states(ctx: AppContext, threads: list[dict]) -> None:
    """Read marks and ongoing work once for all sections of this response (GN-114, HX-142).

    `state` is what its live agent is at (`_live_state`), "limit" or "failed" (its last turn
    ended so and nobody wrote since), "waiting" (nobody is asked anything, and something it
    started goes on: `waits` says what) or "".
    Only agent threads can be live on the server; a local model's turn lives in the page.
    """
    if not threads:
        return
    starters, going = outside.starters(ctx.settings.data_dir), _going_on(ctx)
    seen = marks.seen(ctx.settings.data_dir)
    for thread in threads:
        thread["seen"] = round(seen.at("chat:" + thread["id"]), 3)      # HX-127: on any of his devices
        if thread["id"] in starters:
            thread["by"] = starters[thread["id"]]         # HX-78: another agent asked for it
        live = ctx.agent_chats.for_thread(thread["id"])
        at = _agent_state(live)
        if waits := "helpers" if at == "waiting" else "" if at else going.get(thread["id"], ""):
            thread["waits"] = waits
        thread["state"] = at or ("limit" if thread["limited"] else "failed" if thread.get("failed") else "waiting" if waits else "")
        thread["at_work"] = bool(live is not None and getattr(live, "alive", True) and getattr(live, "busy", False))      # a turn of its own, not only a subagent
        if thread["at_work"] and (since := turn_since(live)):
            thread["since"] = since                         # HX-95: the row counts it
        elif waits and thread.get("answered_at"):
            thread["since"] = thread["answered_at"]         # HX-104: since its last answer
        goal = getattr(live, "goal", None) or {}
        if goal.get("state") == "active":
            thread["goal"] = f"{goal.get('used', 0)}/{goal.get('max', 0)}"


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "A JSON object is needed.")
    return body


@router.get("/chat", response_class=HTMLResponse)
async def chat_page(
    request: Request,
    model: str = "",
    error: str = "",
    agent: Literal["local", "opencode", "gemini", "claude-code", "codex"] | None = None,
    thread: str = "",
    folder: str = "",
    approval: str = "",
    prompt: str = "",
    learn: str = "",
    about: str = "",
    aide: str = "",
    proposal: str = "",
    ctx: AppContext = CTX,
):
    # GN-168: a link only fills the composer (cleaned, capped); nothing is sent from here.
    linked_prompt, linked_hidden = prompt_links.clean_prompt(prompt), prompt_links.hidden_marks(prompt)
    # LE-08: "Ask about this part" names a part; the text and the attached part are built
    # here from the loaded course, never taken from the address. Still nothing is sent.
    linked_docs: list[dict] = []
    if learn and ctx.learning is not None and ctx.learning.enabled:
        found = part_for_chat(await asyncio.to_thread(ctx.learning.get), learn[:300], ctx.t)
        if found:
            linked_prompt = linked_prompt or found[0]
            linked_docs = [found[1]]
            folder = folder or "scratch"     # an empty folder: nothing there to change
    if about:                                # HX-66: an issue or a pull request he wants to work on
        said, linked_docs, its_folder = await brought(ctx, about[:200])
        linked_prompt, folder = linked_prompt or said, folder or its_folder
        agent = agent or await asyncio.to_thread(usual_agent, ctx)
    # Set by /approvals/... when the question in the inbox was already answered or expired (GN-83).
    approval = approval if approval in (chat_approvals.ANSWERED, chat_approvals.EXPIRED) else ""
    active_thread = await asyncio.to_thread(_load_thread, ctx, thread) if thread else None
    prefs = await asyncio.to_thread(lambda: ctx.agent_prefs)
    kept = await asyncio.to_thread(projects.rows, ctx.settings.data_dir)
    # HX-68: what the project starts with goes before what every new chat starts with.
    own_start = kept.get(repo_key(folder).lower(), {}).get("start") or {} if folder and not active_thread else {}
    if of_aide := await asyncio.to_thread(aides.get, ctx.settings.data_dir, aide) if aide and not active_thread else None:
        # HX-108: one of his helpers: with what it has, where it works.
        folder, own_start = folder or of_aide.folder_key, {"agent": of_aide.agent, "model": of_aide.model, "effort": of_aide.effort}
    # HX-110: what it proposed goes in the box, for him to read and send.
    proposed = await asyncio.to_thread(aide_looks.one, ctx.settings.data_dir, of_aide.id, proposal) if of_aide else None
    linked_prompt = proposed.ask if proposed else linked_prompt
    start, instead = ({}, "") if agent or active_thread or model else await _start_with(ctx, prefs, own_start)
    agent = agent or start.get("agent")
    if of_aide and start.get("agent") == of_aide.agent:
        start = {}          # the page has the helper's own; the next one without a helper starts as usual
    if agent is None:
        if active_thread and active_thread["agent"] in VALID_AGENTS:
            agent = active_thread["agent"]
        elif folder or "shared" in request.query_params:       # HX-68, HX-85: a folder, and any file, are for an agent
            usable = [a for a, why in (await asyncio.to_thread(_agent_availability, ctx)).items() if not why]
            agent = await asyncio.to_thread(usual_agent, ctx)
            agent = agent if agent in usable or not usable else usable[0]
        else:
            agent = "local"
    if not model and active_thread and active_thread["agent"] == "local" and active_thread["model"]:
        model = active_thread["model"]

    is_agent = agent in ("opencode", "gemini", "claude-code", "codex")
    # HX-74: an agent he opens by hand stays, with the model he chose for it if it is that one.
    start = start or (prefs["chat"] if prefs["chat"].get("agent") == agent else {})
    # HX-74: a hidden model still shows in the conversation that uses it, and where a link names it.
    in_use = [m for m in (active_thread["model"] if active_thread and active_thread["agent"] == agent else "", model,
                          start.get("model"), of_aide.model if of_aide and of_aide.agent == agent else "") if m]
    view: dict = {"models": [], "groups": [], "config": {"path": ""}}
    selected = ""
    local_folders: list = []
    oc: dict = {"available": False, "groups": [], "folders": [], "sandbox_ready": False, "sessions": [], "model_labels": {}}
    # The first page needs the same totals and put-off conversations as a live refresh.
    initial = asyncio.to_thread(_whole_list, ctx, kept=kept)
    if not is_agent:
        list_first, view, local_folders = await asyncio.gather(
            initial,
            asyncio.to_thread(ctx.models.overview, ctx.lang),
            asyncio.to_thread(ctx.folder_choices),
        )
        ids = [m["id"] for m in view["models"]]
        running = [m["id"] for m in view["models"] if m["status"] in ("running", "external")]
        selected = model if model in ids else (running[0] if running else (ids[0] if ids else ""))
    elif agent in prefs["off"] and not (active_thread and active_thread["agent"] == agent):
        # HX-74: he turned it off. A conversation it already has goes on.
        list_first, oc["off"] = await initial, True
    elif agent == "opencode" and ctx.find_opencode_fn():
        list_first, _, folders, setup, confirm_setup, active_families = await asyncio.gather(
            initial,
            asyncio.to_thread(ctx.opencode_models_fn),
            asyncio.to_thread(ctx.folder_choices),
            asyncio.to_thread(ctx.agent_chats.sandbox_setup),
            # Confirm in the container with a cloud model also needs the sign-in (GN-179).
            asyncio.to_thread(ctx.agent_chats.confirm_setup, "opencode"),
            asyncio.to_thread(ctx.models.active_families),
        )
        listed = await asyncio.to_thread(groups, ctx, agent, *in_use, families=active_families)
        oc = {"available": True, "groups": listed["groups"], "model_labels": listed["labels"],
              "fav": listed["fav"], "new": listed["new"], "folders": folders, "sandbox_ready": not setup, "sandbox_setup": setup_text(ctx.t, setup),
              "confirm_setup": setup_text(ctx.t, confirm_setup), "sessions": []}
    elif agent in ("gemini", "claude-code", "codex"):
        finder = {"gemini": ctx.find_agy_fn, "claude-code": ctx.find_claude_fn, "codex": ctx.find_codex_fn}[agent]
        if finder():
            # A provider switch can paint the draft while Docker checks its volume.
            # Only the display is deferred. Starting a turn still verifies the mode.
            pending = (request.query_params.get("switch") == "1" and not active_thread
                       and not of_aide and own_start.get("mode") != "full")
            probes = [] if pending else [asyncio.to_thread(ctx.agent_chats.sandbox_setup, agent)]
            list_first, listed, folders, sessions, *results = await asyncio.gather(
                initial,
                asyncio.to_thread(groups, ctx, agent, *in_use),
                asyncio.to_thread(ctx.folder_choices),
                asyncio.to_thread(ctx.agent_chats.sessions, agent),
                *probes,
            )
            setup = results[0] if results else None
            oc = {
                "available": True,
                "folders": folders,
                "groups": listed["groups"], "model_labels": listed["labels"], "efforts": listed["efforts"], "fav": listed["fav"], "fast": listed["fast"], "new": listed["new"],
                "sandbox_ready": setup == [], "sandbox_pending": pending,
                "sandbox_setup": ctx.t["ac_sandbox_wait"] if pending else setup_text(ctx.t, setup),
                "sessions": sessions,
            }
        else:
            list_first = await initial
    else:
        list_first = await initial
    container_confirm = agent in CONTAINER_CONFIRM_AGENTS   # GN-180: "On this computer" is a third mode
    can_chat = bool(
        oc["available"] and oc["folders"] and (agent == "opencode" or oc["groups"])
    ) if is_agent else bool(view["models"])
    alt_agents: list[dict[str, str]] = []
    if not can_chat:
        has_folders = bool(
            local_folders if agent == "local"
            else (oc["folders"] if oc["available"] else await asyncio.to_thread(ctx.folder_choices))
        )
        if agent != "local" and ctx.models.has_configured():
            alt_agents.append({"id": "local", "label": ctx.t["ag_local"]})
        if has_folders:
            for ag_id, label_key, finder in (
                ("claude-code", "ag_claude", ctx.find_claude_fn),
                ("codex", "ag_codex", ctx.find_codex_fn),
                ("gemini", "ag_gemini", ctx.find_agy_fn),
                ("opencode", "ag_opencode", ctx.find_opencode_fn),
            ):
                if ag_id != agent and ag_id not in prefs["off"] and finder():
                    alt_agents.append({"id": ag_id, "label": ctx.t[label_key]})
    chat_js = _chat_strings(ctx.t, ctx.lang, agent)
    own = await asyncio.to_thread(own_settings.everything, ctx.settings.data_dir)
    chat_js |= {"asks_default": own["chat_asks"]}     # HX-62
    if own["chat_enter"] == "line":
        chat_js["kbd_hint"] = ctx.t["chat_kbd_hint_line"]
    chat_js |= {"steers": own["chat_busy"] == "steer", "sent_on": ctx.t["more_sent_on"], "sent_open": ctx.t["more_sent_open"]}
    chat_js["vis"] = under(ctx.t, "vis_") | {"off": not own["chat_visuals"]}      # HX-63
    for part in ("read", "save", "fresh", "outbox", "cd"):
        chat_js[part] = under(ctx.t, part + "_")
    chat_js["ls"] = _ls_words(ctx.t)
    more = under(ctx.t, "more_") | {"steers": chat_js["steers"], "suggests": own["chat_suggest"]}
    # AO-13: the named checks a goal may end on, by chat folder (names only).
    goal_checks = await asyncio.to_thread(
        goal_check.checks_by_folder, ctx.settings.data_dir, [f["key"] for f in oc["folders"]]
    ) if is_agent and oc["available"] else {}
    return ctx.page(
        request, "chat.html", "chat", view=view, selected=selected, error=error[:300],
        agent=agent, oc=oc, efforts=EFFORTS, threads=list_first["threads"], active_thread=active_thread, list_first=list_first,
        starts=({"model": start["model"], "effort": start["effort"], "note": ctx.t["agp_instead"].format(
            agent=AGENTS[instead], other=" · ".join(filter(None, (AGENTS[agent], readable_model_name(start["model"]))))) if instead else ""}
                if start else None),
        aide=of_aide.short() if of_aide and is_agent else None, proposal=proposed.id if proposed else "",
        selected_folder=folder,
        chosen_here=bool(start or of_aide) and not request.query_params.get("agent") and not active_thread, linked_prompt=linked_prompt, linked_hidden=linked_hidden, linked_model=model[:200] if is_agent else "", linked_docs=linked_docs, local_folders=local_folders, alt_agents=alt_agents, chat_js=chat_js, find_strings=under(ctx.t, "find_"),
        voice=await asyncio.to_thread(voice_button, ctx), own_enter=own["chat_enter"], own_compact=own["chat_compact"], own_changes=own["chat_changes"], more_strings=more, shared_strings=under(ctx.t, "shr_"), keys_strings=under(ctx.t, "keys_"),
        wb_strings=under(ctx.t, "wb_", 0), pull_strings=under(ctx.t, "pw_"),
        approval=approval, container_confirm=container_confirm, goal_checks=goal_checks,
        disk=os.name, terminal_ready=ctx.terminal_ready, editor_ready=is_agent and await asyncio.to_thread(here, request),
        card_strings={key: text for key, text in under(ctx.t, "cw_", 0).items() if not key.startswith("cw_scope")}
        | {key: ctx.t[key] for key in ("wb_cmd_terminal", "wb_editor_pick", "wb_git_commit", "wb_changes",
                                      "chat_pull_open", "chat_pull_closed", "chat_pull_draft", "chat_pull_merged")},
    )


# HX-112: how a helper stands, as its page says it, for its row in the list.
_AIDE_WORDS = ("needs_1", "needs_n", "working_1", "working_n", "proposed_1", "proposed_n", "looking", "quiet")


def _ls_words(t: Mapping[str, str]) -> dict:
    """HX-91, HX-112: what the list says of his groups, his projects and his helpers."""
    return under(t, "ls_") | {"icons": chat_list.ICONS} | {"aide_" + k: t["hp_" + k] for k in _AIDE_WORDS}


# HX-126: the words of the chat that its list uses too, for the pages that have the list and no chat (static/thread-list.js).
_LIST_WORDS = (
    "archive", "archived_done", "archived_empty", "archived_tag", "bulk", "bulk_archived", "bulk_delete", "bulk_n", "bulk_select", "bulk_stop",
    "bulk_sure", "by_start", "clear_search", "copy_all", "copy_branch", "copy_id", "copy_link", "copy_menu", "del", "delete_failed", "deleted", "error",
    "gl_merged", "gl_messages", "gl_you", "group_away", "group_earlier", "group_needs", "group_pinned", "group_today", "group_yesterday", "history_empty",
    "history_empty_hint", "lang", "mark_unread", "name_again", "name_none", "new_here", "new_in", "new_window", "older", "only_off", "only_this",
    "open_project", "pin", "pin_project", "place_failed", "project_settings", "projects", "pull_closed", "pull_draft", "pull_merged", "pull_open", "rename",
    "rename_failed", "rename_label", "repeat_menu", "row_menu", "search_empty", "sn_cancel", "sn_day", "sn_done", "sn_hour", "sn_menu", "sn_ok", "sn_pick",
    "sn_title", "sn_tomorrow", "sn_tonight", "sn_wake", "state_approval", "state_failed", "state_limit", "state_question", "state_running", "state_unread",
    "state_waiting", "time_day", "time_hour", "time_min", "time_now", "unarchive", "undo", "unpin", "untitled", "waits_checks", "waits_helpers", "waits_tasks",
    "word_approval", "word_back", "word_done", "word_draft", "word_failed", "word_limit", "word_question", "word_running", "word_waiting")


def list_words(t: Mapping[str, str], lang: str) -> dict:
    """The words of the list by itself. A chat has them among its own."""
    said = _chat_strings(t, lang, "local")
    return {key: said[key] for key in _LIST_WORDS if key in said} | {
        "ls": _ls_words(t), "ans": {"copy_path": t["ans_copy_path"]}, "recent": t["keys_recent"],
        **{key: t[key] for key in ("wreq_also_cancel", "wreq_also_cancel_one", "wreq_cancel", "wreq_delete", "wreq_delete_title")}}


async def _start_with(ctx: AppContext, prefs: dict, own: dict | None = None) -> tuple[dict, str]:
    """HX-74: what he said a new chat starts with, and the agent without quota it stands in for. `own`: what its
    project starts with (HX-68); when that agent cannot be used now, it is as in any other place."""
    mine = {key: own.get(key, "") for key in ("agent", "model", "effort")} if own and own.get("agent") else {}
    if not mine and not prefs["chat"]:
        return {}, ""

    def read() -> tuple[dict, str]:
        spent = next_step.spent_agents(quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home)) if prefs["fallback"] else set()
        usable = _agent_availability(ctx)
        found = agent_prefs.start_with({**prefs, "chat": mine}, "chat", usable, spent) if mine else ({}, "")
        return found if found[0] else agent_prefs.start_with(prefs, "chat", usable, spent)
    return await asyncio.to_thread(read)


def composer_profile(ctx: AppContext, agent: str) -> dict:
    """Only the provider-specific controls of a fresh chat. No account or container checks."""
    find = {"gemini": ctx.find_agy_fn, "codex": ctx.find_codex_fn, "claude-code": ctx.find_claude_fn,
            "opencode": ctx.find_opencode_fn}
    if agent not in find or agent in ctx.agent_prefs["off"] or not find[agent]():
        raise HTTPException(409, ctx.t["agm_no_offered"])
    start = ctx.agent_prefs["chat"]
    sessions = []
    for s in ctx.agent_chats.sessions(agent):
        place = s.get("place") or "host"
        label = " · ".join((s["title"] or s["session_id"][:12], s["folder_label"],
                           ctx.t["ag_place_container" if place == "container" else "ag_place_host"]))
        sessions.append({"id": s["session_id"], "folder": s["folder_key"], "place": place,
                         "label": label, "model": s["model"], "effort": s["effort"]})
    return {"agent": agent, "sessions": sessions, "start": start if start.get("agent") == agent else None,
            "strings": _composer_strings(ctx.t, agent)}


def _composer_strings(t: dict[str, str], agent: str) -> dict:
    suffix = {"opencode": "", "gemini": "_gemini", "claude-code": "_claude", "codex": "_codex"}[agent]
    return {"starting": t["ag_starting" + suffix], "confirm_help": t["ag_confirm_help" + suffix],
            "ideas_help": t["ag_empty" + suffix], "setup_wait": t["ac_sandbox_wait"], "setup_failed": t["ac_sandbox_failed"],
            "asks_levels": {mode: chat_rules.levels_for(agent, mode) for mode in MODES}}


def _chat_strings(t: dict[str, str], lang: str, agent: str) -> dict:
    """Single i18n payload shared by the unified /chat component (local & agents)."""
    base: dict = {
        "linked_prompt_note": t["linked_prompt_note"], "aide_proposed": t["hp_start_note"], "helpers_coming": t["hp_c_coming"],   # GN-168, HX-110, HX-120
        "stop": t["chat_stop"], "send": t["chat_send"], "reasoning": t["chat_reasoning"],
        "thinking": t["chat_thinking"], "writing": t["chat_writing"], "stopped": t["chat_stopped"],
        "error": t["chat_error"], "model_new": t["agm_new"], "copy": t["chat_copy"], "copied": t["chat_copied"],
        "said_outside": t["chat_said_outside"], "code_run": t["chat_code_run"], "code_run_all": t["chat_code_run_all"], "table_copy": t["chat_table_copy"],
        "table_as_table": t["chat_table_as_table"], "table_as_csv": t["chat_table_as_csv"], "table_name": t["chat_table_name"],  # HX-55
        "table_as_picture": t["chat_table_as_picture"], "table_as_chat": t["chat_table_as_chat"],
        "code_wrap": t["chat_code_wrap"], "code_show_all": t["chat_code_show_all"],  # TL-02
        "regenerate": t["chat_regenerate"], "edit": t["chat_edit"],
        "history_empty": t["chat_history_empty"], "history_empty_hint": t["chat_history_empty_hint"],
        "search_empty": t["chat_search_empty"], "clear_search": t["chat_clear_search"],
        "untitled": t["chat_untitled"], "new_chat": t["chat_new"],
        "by_start": t["chat_by_start"], "by_msg": t["chat_by_msg"],                     # HX-78
        **{k: t["chat_" + k] for k in ("by_timer", "by_hook", "by_flow", "repeat_menu")}, "later": under(t, "chat_later_"),        # HX-79
        "ans": under(t, "ans_"), "ag_cut_next": t["ans_cut_next"],                # HX-88
        "rename": t["chat_rename"], "del": t["chat_delete"],
        "projects": t["cp_title"], "project_add": t["cp_add"], "project_settings": t["cp_settings_one"],       # HX-68
        # GN-115: delete with Undo, rename in place, Quote, fold long messages, send/queue/stop.
        **{key: t["chat_" + key] for key in (
            "deleted", "undo", "delete_failed", "rename_failed", "quote", "show_more", "show_less",
            "queue", "rename_label")},
        # GN-114: time and state in the conversation list.
        **{key: t["chat_" + key] for key in (
            "group_today", "group_yesterday", "group_earlier", "state_running", "state_approval",
            "state_failed", "state_unread", "state_waiting", "waits_helpers", "waits_tasks", "waits_checks", "mark_unread", "word_running", "word_waiting", "word_done", "word_approval", "word_failed", "pull_open", "pull_draft", "pull_merged", "pull_closed",
            "name_again", "name_none", "sn_hour", "sn_tonight", "sn_tomorrow", "sn_day", "sn_done", "sn_pick", "sn_title", "sn_ok", "sn_cancel", "sn_menu", "sn_wake", "bulk", "bulk_n", "bulk_delete", "bulk_sure", "bulk_archived", "bulk_stop", "bulk_select", "gl_you", "gl_merged",
            "gl_messages", "new_in", "new_here", "new_window", "pin_project", "open_project", "only_this", "only_off", "copy_menu", "copy_link", "copy_branch", "copy_all", "copy_id", "group_away", "word_question", "word_limit", "word_draft", "word_back", "state_question", "state_limit",
            "group_needs", "group_pinned", "pin", "unpin", "archive", "unarchive", "archived_done", "place_failed",
            "older", "archived_empty", "archived_tag", "row_menu", "time_now", "time_min", "time_hour", "time_day")},
        "perm_title": t["ag_perm_title"], "deny_note": t["ag_deny_note"], "deny_send": t["ag_deny_send"],
        "img_refused": t["img_refused"], "img_max": t["img_max"], "img_open": t["img_open"], "file_max": t["file_max"], "file_cut": t["file_cut"], "retry": t["file_again"], "img_too_big": t["img_too_big"], "img_broken": t["img_broken"], "allow": t["ag_allow"], "deny": t["ag_deny"],
        # Step for you (CH-06), on both chats.
        **{key: t[key] for key in (
            "step_title", "step_where", "step_copy", "step_copied", "step_copy_failed", "step_done", "step_skip",
            "step_note", "step_state_done", "step_state_skipped", "step_state_timeout", "step_state_cancelled",
            "step_msg_done", "step_msg_skipped", "step_waiting")},
        "expires": t["ag_perm_expires"], "allowed": t["ag_allowed"], "denied": t["ag_denied"],
        "timeout": t["ag_timeout"], "cancelled": t["ag_cancelled"], "expired": t["ag_expired"],
        "answered": t["ag_already_answered"],
        # GN-163: the question card.
        **{"q_" + key: t["ag_q_" + key] for key in (
            "title", "of", "multi", "other", "other_label", "next", "back", "send", "send_one", "skip",
            "expires", "replied", "skipped", "timeout", "attach")},
        "input": t["ag_input"], "output": t["ag_output"], "tall": t["ag_tall"], "whole": t["ag_whole"], "command": t["ag_command"],
        "st_pending": t["ag_st_pending"], "st_in_progress": t["ag_st_in_progress"],
        "st_completed": t["ag_st_completed"], "st_failed": t["ag_st_failed"],
        "grp_read": t["ag_grp_read"], "grp_search": t["ag_grp_search"], "grp_steps": t["ag_grp_steps"],
        "grp_read_one": t["ag_grp_read_one"], "grp_search_one": t["ag_grp_search_one"],
        # GN-165: the fold of a finished turn.
        **{"turn_" + key: t["ag_turn_" + key] for key in ("worked", "working", "steps", "step_one", "files", "file_one")},
        "kinds": {k: t["ag_kind_" + k] for k in (
            "read", "edit", "delete", "move", "search", "execute", "think", "fetch", "utility", "other")},
        "lbl_agent": t["ag_agent"], "lbl_model": t["chat_model"], "lbl_effort": t["chat_effort"],
        "lbl_folder": t["ag_folder"], "locked": t["chat_locked"], "filter_models": t["chat_filter_models"],
        "thinking_s": t["chat_thinking_s"], "thought_for": t["chat_thought_for"],
        "draft_scope": t["agm_draft_scope"], "perm_keys": t["ag_perm_keys"],
        **{"diff_" + k: t["ag_diff_" + k] for k in ("unchanged", "prev", "next", "view", "location")},
        "kbd_hint": t["chat_kbd_hint"], "lang": lang,
        "agent_labels": dict(AGENTS),     # GN-166: the links between a chat and the one that carries it on
        "plan": t["ag_plan"], "plan_of": t["ag_plan_of"], "plan_done": t["ag_plan_done"],
        "plan_clear": t["plan_clear"], "plan_clear_busy": t["plan_clear_busy"],
        "plan_clear_failed": t["plan_clear_failed"],
        "doc_reading": t["doc_reading"], "doc_cut": t["doc_cut"], "doc_pages": t["doc_pages"],
        "doc_of_context": t["doc_of_context"], "doc_tokens": t["doc_tokens"], "doc_err_broken": t["doc_err_broken"],
        "doc_too_much": t["doc_too_much"], "remove": t["tm_unlink"],
        "paste_insert": t["chat_paste_insert"], "paste_as_doc": t["chat_paste_as_doc"],   # TL-11
        "max_prompt_chars": MAX_PROMPT_CHARS,
        "notes": t["notes_nav"], "notes_off": t["notes_off"], "notes_review": t["notes_review"],
        "notes_profile": t["notes_profile"], "notes_no_profile": t["notes_no_profile"], "notes_given": t["notes_given"],
        "notes_include": t["notes_include"], "notes_open": t["notes_open"], "notes_global": t["notes_global"],
        "notes_here": t["notes_here"], "notes_chars": t["notes_chars"], "notes_proposed": t["notes_proposed"],
        "notes_keep_global": t["notes_keep_global"], "notes_keep_here": t["notes_keep_here"], "notes_keep_aide": t["notes_keep_aide"], "aide_open": t["hp_open"],
        "notes_discard": t["notes_discard"], "notes_kept": t["notes_kept"],
        **shift_left_routes.strings(t),   # SL: the button's message and the cards
    }
    if agent in ("opencode", "gemini", "claude-code", "codex"):
        base.update({
            **_composer_strings(t, agent), "fixed": t["ag_fixed"], "plan": t["ag_plan"],
            "done_reason": t["ag_done_reason"], "closed": t["ag_closed"],
            "ag_effort_missing": t["ag_effort_missing"], "ag_resumed": t["ag_resumed"],
            "web_agent_on": t["wb_web_agent_on"], "web_agent_off": t["wb_web_agent_off"],
            **under(t, "mcp_n_", 0),       # HX-69
            "full_off": t["ag_full_off"], "full_help": t["ag_full_help"],
            "full_off_agent": t["ag_full_off_agent"], "full_help_agent": t["ag_full_help_agent"],
            "full_local_only": t["ag_full_local_only"], "full_abliterated": t["ag_full_abliterated"],
            "full_badge": t["ag_full_badge"], "confirm_label": t["ag_confirm"], "full_label": t["ag_full"],
            "host_label": t["ag_host"], "host_help": t["ag_host_help"],
            # GN-193: Confirm's "Open web" switch.
            **{"open_web_" + key: t["ag_open_web_" + key] for key in (
                "label", "state_on", "state_off", "desc_on", "desc_off", "on", "off")},
            "confirm_host_hint": t["ag_confirm_host_hint"], "mode_changed_host": t["ag_mode_changed_host"],
            "lbl_mode": t["ag_mode"], "lbl_resume": t["ag_resume"],
            "queue_title": t["ag_queue_title"], "queue_held": t["ag_queue_held"],
            "queue_now": t["ag_queue_now"], "queue_edit": t["chat_edit"], "queue_remove": t["ag_queue_remove"],
            "queue_add": t["ag_queue_add"], "queue_images": t["ag_queue_images"],
            "ag_work_folder": t["ag_work_folder"], "ag_asks_no": t["ag_asks_no"], "unasked": t["ag_unasked"],
            **{key: t["ag_" + key] for key in (       # HX-62
                "asks_title", "asks_place", "asks_each", "asks_each_about", "asks_edits", "asks_edits_about", "asks_auto", "asks_auto_about",
                "asks_short_edits", "asks_short_auto", "asks_rules", "asks_forget", "always_title", "always_edits", "always_command",
                "always_program", "always_program_hint", "always_site", "always_search", "always_tool")},
            **{key: t[key] for key in ("agm_fast_now", "agm_normal_now", "agm_fast_pause", "agm_fast_no", "agm_err_fast")},      # HX-74
            "settings_changing": t["ag_settings_changing"], "settings_failed": t["ag_settings_failed_line"],
            "settings_changed": t["ag_settings_changed"], "settings_effort_default": t["ag_settings_effort_default"],
            "mode_changing": t["ag_mode_changing"], "mode_failed": t["ag_mode_failed"],
            "mode_changed_full": t["ag_mode_changed_full"], "mode_changed_confirm": t["ag_mode_changed_confirm"],
            "mode_switch_help": t["ag_mode_switch_help"],
            "ctx_label": t["chat_ctx_label"], "ctx_compact": t["ctx_compact"], "ctx_compact_go": t["ctx_compact_go"],
            "ctx_compact_help": t["ctx_compact_help"], "ctx_offer": t["ctx_offer"], "ctx_card": {k: t["ctx_" + k] for k in ("window", "cached", "fresh", "answer", "free", "used", "own_at")},
            "ctx_compacting": t["ctx_compacting"], "ctx_compacted": t["ctx_compacted"],
            "ctx_compacted_to": t["ctx_compacted_to"], "ctx_compact_failed": t["ctx_compact_failed"],
            # TL-20: the cold-cache chip and the quota chip.
            **{key: t[key] for key in (
                "cold_text", "cold_compact", "cold_keep", "cold_help", "cold_ttl_long", "cold_ttl_short",
                "qchip_left", "qchip_used", "qchip_resets", "qchip_read", "qchip_title", "quota_exhausted")},
            "qchip_kinds": {kind: t["short_" + kind] for kind in ("5h", "week", "month")},
            "cold_from": chat_context.COLD_FROM,
            # GN-116: the usage-limit card.
            **{key: t[key] for key in (
                "limit_title", "limit_resets", "limit_unknown", "limit_send", "limit_scheduled",
                "limit_cancel", "limit_switch", "limit_left", "limit_state_sent", "limit_state_skipped",
                "limit_state_failed", "limit_state_cancelled", "limit_loading", "limit_continue", "limit_review")},
            # HX-76: a conversation that goes on after a restart or a limit.
            **{key: t[key] for key in (
                "kept_restart", "kept_limit", "kept_soon", "kept_cut", "kept_go",
                "kept_why_off", "kept_why_often", "kept_why_session", "kept_why_folder", "kept_why_container", "kept_why_failed")},
            # GN-166: "Continue in…" and "Compact first, then send".
            **{key: t[key] for key in (
                "cont_menu", "cont_title", "cont_loading", "cont_none", "cont_no_reading", "cont_help",
                "cont_from", "cont_to", "cont_first", "cont_all", "cont_reviewed", "rev_first", "rev_note", "rev_moved", "ctx_send_title", "ctx_send_compact", "ctx_send_anyway",
                "ctx_send_cancel", "ctx_send_help")},
            # GN-164: "Fork from here" and "Ask aside".
            **{key: t[key] for key in (
                "rw_btn", "turn_changes", "rw_title", "rw_body", "rw_only", "rw_files", "rw_back", "rw_removed", "rw_kept", "rw_same",
                "rw_cancel", "rw_loading", "rw_more", "rw_done", "rw_done_files", "rw_done_one", "rw_undone", "rw_link", "rw_first",
                "fork_btn", "fork_btn_title", "fork_from", "fork_to", "fork_first", "fork_native", "ag_forked", "ag_helper_woke",
                "aside_menu", "aside_title", "aside_help", "aside_placeholder", "aside_send", "aside_add",
                "aside_close", "aside_starting", "aside_quote", "aside_declined", "aside_err_none")},
            **{key: t["wb_" + key] for key in ("cmp_btn", "cmp_from", "cmp_see")},     # HX-06
            **under(t, "wb_h_", 3),                # HX-61
            **{key: t[key] for key in (
                "goal", "goal_chip_off", "goal_chip_on", "goal_off", "goal_off_desc", "goal_turns_one", "goal_turns",
                "goal_help", "goal_count", "goal_end_btn", "goal_continue", "goal_err_busy",
                "goal_end_done", "goal_end_blocked", "goal_end_cap", "goal_end_message", "goal_end_stopped",
                "goal_end_ended", "goal_end_approval", "goal_end_quota", "goal_end_error", "goal_end_closed",
                "goal_end_step", "goal_paused", "goal_stopped", "goal_pause", "goal_go_on", "goal_whole",      # HX-92
                # AO-13: a goal that ends on a named check.
                "goal_check_title", "goal_check_none", "goal_check_help", "goal_chip_check", "goal_check_running",
                "goal_check_waiting", "goal_check_pass", "goal_check_fail", "goal_check_error",
                "goal_end_met", "goal_end_claimed", "goal_end_same_output", "goal_end_no_change")},
            # Workers launched from the chat (CH-07).
            **{key: t[key] for key in (
                "worker_btn", "worker_btn_help", "worker_form_title", "worker_where_repo", "worker_where_folder",
                "worker_f_title", "worker_f_details", "worker_f_agent", "worker_f_model", "worker_f_effort",
                "worker_f_default", "worker_f_context", "worker_launch", "worker_close", "worker_look", "worker_open_task",
                "worker_open_pr", "worker_merged", "worker_result", "worker_give", "worker_give_help",
                "worker_given", "worker_no_result", "worker_gone")},
            # A worker the agent asks for (AO-08), and "Also cancel N workers".
            **{key: t[key] for key in (
                "wreq_label", "wreq_role", "wreq_who", "wreq_perm", "wreq_suggested", "wreq_approve",
                "wreq_change", "wreq_deny", "wreq_give", "wreq_note_ph", "wreq_send_change", "wreq_cancel",
                "wreq_via_telegram", "wreq_also_cancel", "wreq_also_cancel_one", "wreq_stop_title", "wreq_stop",
                "wreq_delete_title", "wreq_delete")},
        })
    else:
        base.update({
            "ctx_label": t["chat_ctx_label"],
            "presets": {
                "coder": t["chat_sys_coder"],
                "tutor": t["chat_sys_tutor"],
                "reviewer": t["chat_sys_reviewer"],
            },
            "off": t["chat_off"], "loading": t["chat_loading"], "busy": t["chat_busy"], "start": t["m_start"],
            "lh_off": t["lh_off"], "lh_on": t["lh_on"],
            "lh_help_tools": t["lh_help_tools"], "lh_help_safety": t["lh_help_safety"],
            "lh_warn": t["lh_warn"], "lh_warn_folder": t["lh_warn_folder"],
            "lh_warn_abliterated": t["lh_warn_abliterated"],
            # The local AI's own folder and its internet switch.
            **{key: t[key] for key in ("lh_warn_local_ai", "lh_web", "lh_web_off", "lh_web_on")},
            "lh_running_tools": t["lh_running_tools"], "lh_waiting_perm": t["lh_waiting_perm"],
            "lh_rounds": t["lh_rounds"],
            "lbl_mode": t["lh_mode"], "lbl_preset": t["chat_preset"],
            # See the loop (CH-12).
            **under(t, "loop", 0),
            # Messages while the model works (CH-13).
            "queue_title": t["lh_queue_title"], "queue_held": t["lh_queue_held"], "queue_now": t["ag_queue_now"],
            "queue_now_help": t["lh_queue_now_help"], "queue_edit": t["chat_edit"],
            "queue_remove": t["ag_queue_remove"], "queue_add": t["ag_queue_add"], "queue_images": t["ag_queue_images"],
            "queue_steering": t["lh_queue_steering"], "queue_full": t["lh_queue_full"],
        })
    return base


# ------------------------------------------------------- Persistent threads API

@router.get("/api/chat-threads")
async def chat_threads_list(q: str = "", limit: int = Query(60, ge=1, le=MAX_LISTED), archived: bool = False, done: int = Query(0, ge=0, le=MAX_LISTED),
                            within: Annotated[list[str] | None, Query(alias="in", max_length=60)] = None, ctx: AppContext = CTX):
    """The saved conversations. `total` counts all of this view, `archived` the put-away ones,
    so the page can say how many it is not showing (HX-10, HX-11). `done` is how many of those that are done it wants,
    and `in` the projects it shows, all of them without it (HX-91)."""
    data = await asyncio.to_thread(_whole_list, ctx, q, limit, archived, done, tuple(within or ()))
    # Match the order of Jinja's tojson. The browser compares the two lists before replacing any rows.
    return Response(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                    media_type="application/json")


def _strain(ctx: AppContext) -> list[dict]:
    """HX-91: what is over its limit on this computer."""
    return strain.warning(ctx.machines.recent_samples("local", hours=.2, limit=5), time.time()) if own_settings.get(ctx.settings.data_dir, "chat_strain") else []


def _list_facts(ctx: AppContext) -> dict:
    """HX-91: what the list is drawn with besides its conversations."""
    data = ctx.settings.data_dir
    waits = aide_looks.counts(data)
    return {"groups": chat_list.groups(data), "aides": [a.short() | {"proposed": waits.get(a.id, 0), "looking": a.id in ctx.looks.now} for a in aides.every(data)], "project_order": chat_list.projects(data),
            "moments": snooze.chosen(own_settings.get(data, "chat_snooze")), "strain": _strain(ctx)}


def _whole_list(ctx: AppContext, q: str = "", limit: int = 60, archived: bool = False, done: int = 0,
                folders: tuple[str, ...] = (), *, kept: dict | None = None) -> dict:
    data, plain = ctx.settings.data_dir, not q.strip() and not archived
    listed = ctx.chat_history.list_threads
    threads = listed(limit=limit, query=q, archived=archived, snoozed=None if archived else False,
                     done=None if archived else False, folders=folders)
    away = listed(limit=MAX_LISTED, snoozed=True, folders=folders) if plain else []
    counts = ctx.chat_history.count_threads(folders)
    over = listed(limit=max(done, chat_list.LIVE), done=True, folders=folders) if plain and counts["done"] else []
    _add_states(ctx, [*threads, *away, *over])
    # One that works or asks is not away, nor done, whatever he said before.
    at_work = [t for t in (*away, *over) if t["state"] in ("approval", "question", "running") or t.get("waits") == "helpers"]
    away = [t for t in away if t not in at_work]
    over = [t for t in over if t not in at_work]
    back_from_done = sum(t["done"] for t in at_work)
    return {"threads": [*at_work, *threads], "snoozed": away, "archived": counts["archived"],
            **_list_facts(ctx),
            "done": over[:done], "done_n": max(0, counts["done"] - back_from_done), "pinned_projects": projects.pinned(data),
            "projects": projects.dressed(kept if kept is not None else projects.rows(data)),      # HX-68
            "total": counts["archived"] if archived else counts["kept"] - len(away) + back_from_done}


@router.get("/api/chat-threads/{thread_id}/card")
async def chat_thread_card(thread_id: str, ctx: AppContext = CTX):
    """HX-58: what a glance at a conversation shows, asked when the pointer rests on its row."""
    said = await asyncio.to_thread(ctx.chat_history.last_words, thread_id)
    pulls = [{"title": t.title, "url": t.pr_url, "merged": t.merged} for t in await asyncio.to_thread(ctx.store.for_thread, thread_id) if t.pr_url]
    return JSONResponse({"said": said, "pulls": pulls[:3]})


@router.post("/api/chat-threads")
async def chat_threads_create(request: Request, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    agent = str(body.get("agent") or "local")
    if agent not in VALID_AGENTS:
        raise HTTPException(400, "Unknown agent")
    thread = await asyncio.to_thread(
        ctx.chat_history.create_thread,
        agent=agent,
        model=str(body.get("model") or ""),
        effort=str(body.get("effort") or ""),
        folder_key=str(body.get("folder_key") or ""),
        folder_label=str(body.get("folder_label") or ""),
        mode=str(body.get("mode") or "confirm"),
        session_id=str(body.get("session_id") or ""),
        title=str(body.get("title") or ""),
    )
    return JSONResponse(thread, status_code=201)


@router.get("/api/chat-threads/{thread_id}")
async def chat_threads_get(thread_id: str, ctx: AppContext = CTX):
    thread = await asyncio.to_thread(_load_thread, ctx, thread_id)
    if thread is None:
        raise HTTPException(404, "Unknown thread")
    return JSONResponse(thread)


@router.post("/api/chat-threads/{thread_id}/messages")
async def chat_threads_messages(request: Request, thread_id: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    if isinstance(body.get("replace"), list):
        if any(isinstance(m, dict) and (m.get("meta") in _SERVER_METAS or str(m.get("meta") or "").startswith((BY, TIMER, HOOK))) for m in body["replace"]):
            raise HTTPException(400, "The links between chats are written by the server.")
        updated = await asyncio.to_thread(
            ctx.chat_history.replace_messages,
            thread_id,
            body["replace"],
            model=str(body["model"]) if "model" in body else None,
            effort=str(body["effort"]) if "effort" in body else None,
        )
        if updated is None:
            raise HTTPException(404, "Unknown thread")
        if isinstance(body.get("plan"), list):
            # A local model's plan lives in the page; it is saved with the messages.
            await asyncio.to_thread(ctx.chat_history.set_plan, thread_id, body["plan"])
            updated["plan"] = normalize_plan(body["plan"])
        return JSONResponse(updated)
    role = str(body.get("role") or "")
    content = str(body.get("content") or "")
    reasoning = str(body.get("reasoning") or "")
    meta = str(body.get("meta") or "")
    tools = body.get("tools") if isinstance(body.get("tools"), list) else None
    if role not in ("user", "assistant", "system") or (
        not content.strip() and not reasoning.strip() and not tools
    ):
        raise HTTPException(400, "Valid role and content are required.")
    if meta.startswith((chat_workers.LAUNCH + ":", chat_workers.RESULT + ":", worker_requests.META + ":",
                        "shift-left:")):
        # Only the server writes a worker's lines (CH-07): one written here would
        # stand in for the real result, which is then never saved.
        raise HTTPException(400, "A worker's lines are written by the server.")
    if meta in _SERVER_METAS or meta.startswith((BY, TIMER, HOOK)):
        # The links between a chat and the one that carries it on (GN-166), and the handoff he
        # reviewed (HX-09): one written here could point a new chat's first message at any
        # other conversation, or stand in for a text he never saw.
        raise HTTPException(400, "The links between chats are written by the server.")
    if meta in chat_fork.METAS:
        # A fork's links and the session it forks (GN-164): the same, and one written here
        # could make a fork start from any saved session.
        raise HTTPException(400, "The links between chats are written by the server.")
    msg = await asyncio.to_thread(
        ctx.chat_history.append_message, thread_id, role, content,
        reasoning=reasoning, meta=meta, tools=tools,
    )
    if msg is None:
        raise HTTPException(404, "Unknown thread")
    return JSONResponse(msg, status_code=201)


@router.get("/api/chat-threads/{thread_id}/document")
async def chat_threads_document(thread_id: str, ctx: AppContext = CTX):
    """HX-53: what was said in it, as a document to attach to another conversation."""
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    doc = await asyncio.to_thread(chat_mentions.as_document, thread) if thread else None
    if doc is None:
        raise HTTPException(404, ctx.t["mention_empty"] if thread else "Unknown chat thread")
    return JSONResponse(doc.info(), headers={"Cache-Control": "no-store"})


@router.get("/api/chat-threads/{thread_id}/continue")
async def chat_threads_continue_targets(thread_id: str, ctx: AppContext = CTX):
    """GN-166: the agents this chat can be carried on with, most quota left first."""
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    if thread is None:
        raise HTTPException(404, "Unknown thread")

    def ranked() -> list[dict]:
        windows = quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home)
        return _name_models(chat_continue.targets(thread["agent"], thread.get("folder_key") or "",
                                                  _agent_availability(ctx), windows, ctx.agent_prefs))

    return JSONResponse({"targets": await asyncio.to_thread(ranked)})


@router.post("/api/chat-threads/{thread_id}/continue")
async def chat_threads_continue(request: Request, thread_id: str, ctx: AppContext = CTX):
    """GN-166: "Continue in…": a new thread for another agent in the same folder, linked
    both ways. Nothing is sent: the owner's first message there carries the conversation, or,
    with `note`, only the handoff he reviewed (HX-09)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    target = str(body.get("agent") or "")
    # HX-74: only the box of the new chat is set to it; what is sent is checked again there.
    model = str(body.get("model") or "") if agent_prefs.is_model(target, body.get("model") or "") else ""
    source, folder = await _continue_source(ctx, thread_id, target)
    reviewed = None
    if "note" in body:
        # HX-09: only what he read goes. `stamp` is the preview he confirmed; when the folder
        # or the text differ now, he gets the new preview instead of a new chat.
        reviewed = await _reviewed_payload(ctx, source, folder, body.get("note"))
        if str(body.get("stamp") or "") != reviewed["stamp"]:
            raise HTTPException(409, {"message": ctx.t["rev_err_moved"], **reviewed["view"]})
    title = source.get("title") or ""

    def make() -> dict:
        history = ctx.chat_history
        created = history.create_thread(agent=target, folder_key=source["folder_key"],
                                        folder_label=source.get("folder_label") or "", title=title)
        history.append_message(created["id"], "system", chat_continue.link_text(source["agent"], source["id"], title),
                               meta=chat_continue.FROM_META)
        if reviewed:
            history.append_message(created["id"], "system", chat_reviewed.pack(reviewed["note"], reviewed["facts"]),
                                   meta=chat_reviewed.NOTE_META)
        history.append_message(source["id"], "system", chat_continue.link_text(target, created["id"], title),
                               meta=chat_continue.TO_META)
        chat_list.along(ctx.settings.data_dir, created["id"], source["id"])
        with_model = f"&model={quote(model, safe='')}" if model else ""
        return {"thread": created["id"], "agent": target, "href": f"/chat?agent={target}&thread={created['id']}{with_model}"}

    # A second press with the same request id opens the chat the first one made.
    once = str(body.get("request") or "")[:80]
    key = f"{thread_id}:{target}:{once}" if once else ""
    return JSONResponse(await asyncio.to_thread(ctx.continue_once.run, key, make), status_code=201)


async def _continue_source(ctx: AppContext, thread_id: str, target: str) -> tuple[dict, dict]:
    """(the saved chat, its folder) when `target` can carry it on; an HTTP error when not."""
    source = await asyncio.to_thread(_load_thread, ctx, thread_id)
    try:
        chat_continue.check(source, target, CHAT_AGENTS)
    except ContinueError as exc:
        raise _agent_error(ctx, exc, 404 if exc.key == "cont_err_thread" else 400) from exc
    source = source or {}           # check() refused a missing one
    if (await asyncio.to_thread(_agent_availability, ctx)).get(target):
        raise HTTPException(409, ctx.t["cont_err_missing"])
    folder = await _chat_folder(ctx, source["folder_key"])
    if folder is None:
        raise HTTPException(409, ctx.t["ag_err_folder"])
    return source, folder


async def _chat_folder(ctx: AppContext, key: str) -> dict | None:
    return next((f for f in await asyncio.to_thread(ctx.chat_folders) if f["key"] == key), None)


async def _reviewed_payload(ctx: AppContext, source: dict, folder: dict, note: Any) -> dict:
    """The exact block the next agent would read, with its stamp (HX-09)."""
    try:
        text = chat_reviewed.check_note(note)
    except ContinueError as exc:
        # `text` is the note with the secret masked, for him to read again.
        raise HTTPException(422, {"message": ctx.t[exc.key], "text": exc.detail}) from exc
    seen = await asyncio.to_thread(chat_reviewed.facts, folder["path"])
    payload = chat_reviewed.block(text, AGENTS.get(source["agent"], source["agent"]), folder["label"], seen)
    stamp = chat_reviewed.stamp(payload)
    return {"note": text, "facts": seen, "stamp": stamp, "view": {"payload": payload, "stamp": stamp}}


@router.get("/api/chat-threads/{thread_id}/handoff")
async def chat_threads_handoff(thread_id: str, ctx: AppContext = CTX):
    """HX-09: what Baton can check about the chat's folder now, and, in a chat that waits for
    its first message with a reviewed handoff, whether the folder moved since the review."""
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    if thread is None:
        raise HTTPException(404, "Unknown thread")
    folder = await _chat_folder(ctx, thread.get("folder_key") or "")
    now = await asyncio.to_thread(chat_reviewed.facts, folder["path"] if folder else None)
    waiting = chat_reviewed.saved(thread)
    return JSONResponse({"facts": now, "moved": bool(waiting and chat_reviewed.moved(waiting["facts"], now))},
                        headers={"Cache-Control": "no-store"})


@router.post("/api/chat-threads/{thread_id}/handoff")
async def chat_threads_handoff_preview(request: Request, thread_id: str, ctx: AppContext = CTX):
    """HX-09: the exact text a reviewed handoff would put before his first message in the
    new chat. Nothing is saved or sent."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    source, folder = await _continue_source(ctx, thread_id, str(body.get("agent") or ""))
    return JSONResponse((await _reviewed_payload(ctx, source, folder, body.get("note")))["view"])


async def leave_live(ctx: AppContext, thread_id: str) -> bool:
    """End the agent of a conversation that goes on with another session. False: it works, or something waits for it."""
    live = ctx.agent_chats.for_thread(thread_id)
    if live and (live.busy or live.pending or live.queue_state()["items"]) or ctx.chat_keeper is not None and ctx.chat_keeper.going_on(thread_id):
        return False
    if live:
        await asyncio.to_thread(_sync_agent_thread, ctx, live, force_partial=True)
        live._thread_id = ""                    # whatever it still says is not of this conversation
        await asyncio.to_thread(ctx.agent_chats.close, live.id)
    return True


@router.post("/api/chat-threads/{thread_id}/fresh")
async def chat_threads_fresh(request: Request, thread_id: str, ctx: AppContext = CTX):
    """HX-83: his "/clear": the agent of this conversation ends and the next message starts a new session, that
    knows nothing of what was said. The messages stay, above a line."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if not await leave_live(ctx, thread_id):
        raise HTTPException(409, ctx.t["fresh_err_busy"])
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    if thread is None or thread["agent"] not in CHAT_AGENTS:
        raise HTTPException(404, ctx.t["fork_err_thread"])
    await asyncio.to_thread(ctx.chat_history.start_over, thread_id)
    await asyncio.to_thread(chat_given.forget, ctx.store.dir, thread_id)
    if chat_fresh.worth(thread):
        await asyncio.to_thread(ctx.chat_history.append_message, thread_id, "system", "fresh", meta=chat_fresh.META)
    return JSONResponse({"ok": True})


@router.post("/api/chat-threads/{thread_id}/fork")
async def chat_threads_fork(request: Request, thread_id: str, ctx: AppContext = CTX):
    """GN-164: "Fork from here": a new chat for the same agent with the conversation up to
    one answer (`message`, a saved message id; empty for the last answer), linked both
    ways. Nothing is sent: the owner's first message there starts it."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    source = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    try:
        until = chat_fork.point(source, body.get("message"), CHAT_AGENTS)
    except ForkError as exc:
        raise _agent_error(ctx, exc, 404 if exc.key == "fork_err_thread" else 400) from exc
    source = source or {}           # point() refused a missing one
    folders = {f["key"] for f in await asyncio.to_thread(ctx.chat_folders)}
    if source["folder_key"] not in folders:
        raise HTTPException(409, ctx.t["ag_err_folder"])
    live = ctx.agent_chats.for_thread(source["id"])
    session = chat_fork.native_session(source, until, bool(live and live.busy))
    title = chat_fork.title(source.get("title") or "")
    created = await asyncio.to_thread(
        ctx.chat_history.create_thread, agent=source["agent"], model=source.get("model") or "",
        effort=source.get("effort") or "", folder_key=source["folder_key"],
        folder_label=source.get("folder_label") or "", mode=source.get("mode") or "confirm", title=title,
    )
    new_id = created["id"]
    await asyncio.to_thread(ctx.chat_history.replace_messages, new_id,
                            chat_fork.copied(source.get("messages") or [], until))
    if session:
        await asyncio.to_thread(ctx.chat_history.append_message, new_id, "system", session,
                                meta=chat_fork.SESSION_META)
    await asyncio.to_thread(
        ctx.chat_history.append_message, new_id, "system",
        chat_continue.link_text(source["agent"], source["id"], source.get("title") or ""), meta=chat_fork.FROM_META)
    await asyncio.to_thread(
        ctx.chat_history.append_message, source["id"], "system",
        chat_continue.link_text(source["agent"], new_id, title), meta=chat_fork.TO_META)
    await asyncio.to_thread(chat_list.along, ctx.settings.data_dir, new_id, source["id"])
    href = f"/chat?agent={source['agent']}&thread={new_id}"
    return JSONResponse({"thread": new_id, "agent": source["agent"], "href": href, "native": bool(session)},
                        status_code=201)


async def _rewind_source(ctx: AppContext, thread_id: str, message: Any) -> tuple[dict, int, Path]:
    """HX-22: the chat, where his message is in it, and its folder."""
    source = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    try:
        at = chat_fork.before_message(source, message, CHAT_AGENTS)
    except ForkError as exc:
        raise _agent_error(ctx, exc, 404) from exc
    source = source or {}           # before_message() refused a missing one
    folder = await _chat_folder(ctx, source["folder_key"])
    if folder is None:
        raise HTTPException(409, ctx.t["ag_err_folder"])
    live = ctx.agent_chats.for_thread(source["id"])
    if live and (live.busy or live.queue_state()["items"]):
        raise HTTPException(409, ctx.t["rw_err_busy"])
    return source, at, Path(folder["path"])


def _plan_view(ctx: AppContext, plan: dict) -> dict:
    if plan.get("why"):
        return {"why": ctx.t["rw_why_" + (plan["why"] if "rw_why_" + plan["why"] in ctx.t else "git")]}
    return {k: plan[k] for k in ("back", "removed", "kept", "stamp")}


@router.get("/api/chat-threads/{thread_id}/rewind")
async def chat_threads_rewind_plan(thread_id: str, message: int, ctx: AppContext = CTX):
    """HX-22: what "Edit from here" would do to the files. Changes nothing."""
    source, _at, folder = await _rewind_source(ctx, thread_id, message)
    plan = await asyncio.to_thread(ctx.checkpoints.plan, source, message, folder)
    return JSONResponse(_plan_view(ctx, plan), headers={"Cache-Control": "no-store"})


@router.post("/api/chat-threads/{thread_id}/rewind")
async def chat_threads_rewind(request: Request, thread_id: str, ctx: AppContext = CTX):
    """HX-22: the chat goes on from before one of his messages, in a new thread with the same
    name; this one is archived with everything it had. With `stamp`, the files the agent
    changed since go back as the plan he saw said. Nothing is sent to the agent."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    source, at, folder = await _rewind_source(ctx, thread_id, body.get("message"))
    said = source["messages"][at]
    done = {"undo": "", "back": [], "removed": []}
    if body.get("stamp"):
        try:
            done = await asyncio.to_thread(ctx.checkpoints.restore, source, said["id"], folder, str(body["stamp"]))
        except WorkbenchError as exc:
            raise HTTPException(exc.status, ctx.t.get("wb_err_" + exc.key, exc.key)) from exc
    created = await asyncio.to_thread(
        ctx.chat_history.create_thread, agent=source["agent"], model=source.get("model") or "",
        effort=source.get("effort") or "", folder_key=source["folder_key"],
        folder_label=source.get("folder_label") or "", mode=source.get("mode") or "confirm",
        title=source.get("title") or "")
    await asyncio.to_thread(ctx.chat_history.replace_messages, created["id"],
                            chat_fork.copied(source["messages"], at - 1) if at else [])
    await asyncio.to_thread(
        ctx.chat_history.append_message, created["id"], "system",
        chat_continue.link_text(source["agent"], source["id"], source.get("title") or ""), meta=chat_fork.BACK_META)
    live = ctx.agent_chats.for_thread(source["id"])
    if live:
        await asyncio.to_thread(ctx.agent_chats.close, live.id)
    await asyncio.to_thread(chat_list.along, ctx.settings.data_dir, created["id"], source["id"])
    await asyncio.to_thread(ctx.chat_history.set_place, source["id"], archived=True)
    return JSONResponse({"thread": created["id"], "text": said["content"], "undo": done["undo"],
                         "files": len(done["back"]) + len(done["removed"]),
                         "href": f"/chat?agent={source['agent']}&thread={created['id']}"}, status_code=201)


@router.post("/api/chat-threads/{thread_id}/rewind/undo")
async def chat_threads_rewind_undo(request: Request, thread_id: str, ctx: AppContext = CTX):
    """HX-22: back to the chat `thread_id` went back from, while nothing was written here."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    link = chat_fork.pending(thread)
    if thread is None or link is None or thread["messages"][-1].get("meta") != chat_fork.BACK_META:
        raise HTTPException(409, ctx.t["wb_err_undo"])
    if body.get("undo"):
        try:
            await asyncio.to_thread(ctx.checkpoints.undo, str(body["undo"]))
        except WorkbenchError as exc:
            raise HTTPException(exc.status, ctx.t.get("wb_err_" + exc.key, exc.key)) from exc
    await asyncio.to_thread(ctx.chat_history.set_place, link["thread"], archived=False)
    await asyncio.to_thread(ctx.chat_history.delete_thread, thread_id)
    return JSONResponse({"href": f"/chat?agent={link['agent']}&thread={link['thread']}"})


@router.patch("/api/chat-threads/{thread_id}")
async def chat_threads_rename(request: Request, thread_id: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    if "snoozed_until" in body:
        # HX-58: put off until then, or back now with 0.
        until = body["snoozed_until"]
        if isinstance(until, bool) or not isinstance(until, (int, float)) or not (until in (0, snooze.FOREVER) or time.time() < until < time.time() + 366 * 86400):
            raise HTTPException(400, ctx.t["chat_snooze_bad"])
        if not await asyncio.to_thread(lambda: ctx.chat_history.set_place(thread_id, snoozed_until=float(until))):
            raise HTTPException(404, "Unknown thread")
        return JSONResponse({"ok": True, "snoozed_until": until})
    place = {k: body[k] for k in ("pinned", "archived", "done", "stays") if k in body}
    if place:
        # HX-10: pin or archive, or undo it. HX-91: done, and never put away by itself.
        if not all(isinstance(v, bool) for v in place.values()):
            raise HTTPException(400, "These are true or false.")
        if (place.get("archived") or place.get("done")) and _live_state(ctx, thread_id):
            raise HTTPException(409, ctx.t["chat_archive_busy" if place.get("archived") else "ls_err_busy"])
        if not await asyncio.to_thread(lambda: ctx.chat_history.set_place(thread_id, **place)):
            raise HTTPException(404, "Unknown thread")
        return JSONResponse({"ok": True, **place})
    title = str(body.get("title") or "").strip()
    if not title:
        raise HTTPException(400, "Title is required.")
    ok = await asyncio.to_thread(ctx.chat_history.rename_thread, thread_id, title)
    if not ok:
        raise HTTPException(404, "Unknown thread")
    return JSONResponse({"ok": True, "title": title[:120]})


@router.post("/api/chat-threads/{thread_id}/name")
async def chat_threads_name(request: Request, thread_id: str, ctx: AppContext = CTX):
    """HX-57: another name for it, written by one of his models for short texts."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    thread = await asyncio.to_thread(_load_thread, ctx, thread_id)
    if thread is None:
        raise HTTPException(404, "Unknown thread")
    name = await asyncio.to_thread(lambda: ctx.namer.write(thread, again=True))
    if not name or not await asyncio.to_thread(lambda: ctx.chat_history.name_thread(thread_id, name, asked=True)):
        raise HTTPException(503, ctx.t["chat_name_none"])
    return JSONResponse({"ok": True, "title": name})


def _helpers(ctx: AppContext, thread_id: str) -> list[dict[str, Any]]:
    """The subagents of a conversation: those kept with it, and the live ones as they are now."""
    found = {one["id"]: one for one in chat_helpers.saved(ctx.settings.data_dir, thread_id)}
    chat = ctx.agent_chats.for_thread(thread_id)
    for ident in list(getattr(chat, "helpers", {})):
        found[ident] = chat.helper_view(ident)
    return list(found.values())


@router.get("/api/chat-threads/{thread_id}/helpers")
async def chat_helpers_list(thread_id: str, ctx: AppContext = CTX):
    """HX-61: the subagents this conversation opened, in order."""
    return JSONResponse({"helpers": await asyncio.to_thread(_helpers, ctx, thread_id), "now": time.time()}, headers={"Cache-Control": "no-store"})


@router.get("/api/chat-threads/{thread_id}/helpers/{ident}")
async def chat_helper_one(thread_id: str, ident: str, after: int = 0, ctx: AppContext = CTX):
    """What one of them was asked and has done, from step `after` on."""
    chat = ctx.agent_chats.for_thread(thread_id)
    if ident in getattr(chat, "helpers", {}):
        view, log = chat.helper_view(ident) | {"prompt": chat.helpers[ident].get("prompt", "")}, chat.helper_log(ident, after)
    else:
        found = await asyncio.to_thread(chat_helpers.saved_one, ctx.settings.data_dir, thread_id, ident)
        if found is None:
            raise HTTPException(404, ctx.t["wb_h_gone"])
        view, log = found["helper"], found["log"][max(0, after):]
    return JSONResponse({"helper": view, "log": log, "now": time.time()}, headers={"Cache-Control": "no-store"})


@router.post("/api/chat-threads/{thread_id}/helpers/{ident}/stop")
async def chat_helper_stop(request: Request, thread_id: str, ident: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = ctx.agent_chats.for_thread(thread_id)
    if ident not in getattr(chat, "helpers", {}):
        raise HTTPException(404, ctx.t["wb_h_gone"])
    if not await asyncio.to_thread(chat.stop_helper, ident):
        raise HTTPException(409, ctx.t["wb_h_no_stop"])
    return JSONResponse({"ok": True})


@router.post("/api/chat-threads/{thread_id}/suggest")
async def chat_threads_suggest(request: Request, thread_id: str, ctx: AppContext = CTX):
    """HX-60: his next message, guessed. Only when he turned it on and a page is there to show it."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if not await asyncio.to_thread(own_settings.get, ctx.settings.data_dir, "chat_suggest"):
        return JSONResponse({"text": ""})
    thread = await asyncio.to_thread(_load_thread, ctx, thread_id)
    if thread is None:
        raise HTTPException(404, "Unknown thread")
    return JSONResponse({"text": await asyncio.to_thread(ctx.namer.suggest, thread)})


@router.delete("/api/chat-threads/{thread_id}")
async def chat_threads_delete(request: Request, thread_id: str, workers: bool = False, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    # AO-08: "Also cancel N workers"; and its waiting requests' Telegram messages close.
    cancelled = await workers_routes.cancel_workers(ctx, thread_id) if workers else 0
    await workers_routes.forget_requests(ctx, thread_id)
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    folder = await _chat_folder(ctx, thread.get("folder_key") or "") if thread else None
    left = await asyncio.to_thread(step_output.folders, ctx.settings.data_dir, thread_id)
    ok = await asyncio.to_thread(ctx.chat_history.delete_thread, thread_id)
    if thread and thread["agent"] in CHAT_AGENTS:
        try:                    # HX-22: the pictures of its folder go with it
            await asyncio.to_thread(ctx.checkpoints.forget, thread_id, Path(folder["path"]) if folder else None)
        except WorkbenchError as exc:
            _log.warning("Could not remove the checkpoints of a deleted chat (%s)", exc.key)
    if not ok:
        raise HTTPException(404, "Unknown thread")
    await asyncio.to_thread(chat_files.forget, ctx.settings.data_dir, chat_files.folders_of(thread["messages"] if thread else []) + left)
    return JSONResponse({"ok": True, "workers_cancelled": cancelled})


@router.get("/api/agents/sessions")
async def agents_sessions(
    agent: Literal["claude-code", "codex"],
    ctx: AppContext = CTX,
):
    sessions = await asyncio.to_thread(ctx.agent_chats.sessions, agent)
    return JSONResponse({"sessions": sessions})


async def _check_model(ctx: AppContext, agent: str, model: str) -> None:
    """The model must be one this agent offers on this computer now."""
    if agent in ("gemini", "claude-code", "codex"):
        err_key = {"gemini": "ag_err_model_gemini", "claude-code": "ag_err_model_claude", "codex": "ag_err_model_codex"}[agent]
        if model not in await asyncio.to_thread(ctx.catalog_fn, agent):
            raise HTTPException(400, ctx.t[err_key])
    elif model not in await asyncio.to_thread(ctx.opencode_models_fn):
        raise HTTPException(400, ctx.t["ag_err_model"])


async def _check_full_model(ctx: AppContext, agent: str, model: str, *, setup: bool = False) -> list[dict]:
    """A model that may run with All permissions. Returns the local models.

    With `setup`, also what is missing for the container, step by step (GN-46),
    instead of a plain "no".
    """
    view = await asyncio.to_thread(ctx.models.overview, ctx.lang)
    local_models = view["models"]
    # Abliterated models never get All permissions, even inside Docker.
    if is_abliterated(model, local_models):
        raise HTTPException(403, ctx.t["ag_full_abliterated"])
    if setup:
        steps = await asyncio.to_thread(ctx.agent_chats.sandbox_setup, agent)
        if steps:
            raise HTTPException(403, setup_text(ctx.t, steps))
    if agent == "opencode" and not is_local_opencode_model(model):
        raise HTTPException(403, ctx.t["ag_full_local_only"])
    return local_models


async def _check_confirm_container(ctx: AppContext, agent: str, mode: str,
                                   model: str = "") -> list[dict] | None:
    """Confirm in the agent's container (GN-178, GN-179): what is missing, step by
    step, and that "On this computer" is the other choice. Never a silent switch to
    the host. For OpenCode with a local model, returns the local models, so the
    container reaches them through `host.docker.internal`."""
    if mode != "confirm" or agent not in CONTAINER_CONFIRM_AGENTS:
        return None
    steps = await asyncio.to_thread(ctx.agent_chats.confirm_setup, agent, model)
    if steps:
        raise HTTPException(403, f"{setup_text(ctx.t, steps)} {ctx.t['ag_confirm_host_hint']}")
    if agent == "opencode" and is_local_opencode_model(model):
        view = await asyncio.to_thread(ctx.models.overview, ctx.lang)
        return view["models"]
    return None


# What the owner gets a 403 for when a conversation cannot start in the chosen mode.
_MODE_REFUSALS = (
    "ag_full_off", "ag_full_off_agent", "ag_full_abliterated", "ag_full_local_only", "ag_full_hardlink",
    "ag_confirm_off_agent", "ag_confirm_hardlink",
)
# The agent, or its container's egress route (GN-193, GN-200), could not be started.
_START_FAILURES = ("ag_err_start", "ag_confirm_egress")


def _start_status(exc: ChatError) -> int:
    return 403 if exc.key in _MODE_REFUSALS else (502 if exc.key in _START_FAILURES else 409)


@router.post("/api/agents")
async def agents_create(request: Request, ctx: AppContext = CTX):
    """Start a conversation. Agent, folder, model, effort and permission
    mode are checked and fixed here, on the server, for its whole life."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    return JSONResponse(_chat_payload(await open_chat(ctx, await _json_body(request))))


async def open_chat(ctx: AppContext, body: dict, *, title: str = "") -> Any:
    """The live conversation that `body` asks for: a new one (called `title`), or a saved one with its agent again."""
    agent, model = body.get("agent", "opencode"), str(body.get("model") or "")
    effort, mode = str(body.get("effort") or "default"), str(body.get("mode") or "confirm")
    # GN-193: the chat's "Open web" switch, off unless the page sends exactly true.
    open_web = body.get("open_web") is True
    resume = str(body.get("resume") or "").strip()
    thread_id = str(body.get("thread_id") or "").strip()
    if agent not in CHAT_AGENTS:
        raise HTTPException(400, "Unknown agent")
    if mode not in MODES or effort not in EFFORTS:
        raise HTTPException(400, "Unknown permission mode or reasoning effort")
    if agent in (await asyncio.to_thread(lambda: ctx.agent_prefs))["off"]:
        # HX-74: nothing new with one he turned off; a conversation it already has goes on.
        mine = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id) if thread_id else None
        if not mine or mine["agent"] != agent:
            raise HTTPException(409, ctx.t["agv_chat_off"].format(agent=AGENTS[agent]))
    await _check_model(ctx, agent, model)
    if resume:
        if agent not in ("claude-code", "codex"):
            raise HTTPException(400, ctx.t["ag_err_resume"])
        saved = await asyncio.to_thread(ctx.agent_chats.session, agent, resume)
        if saved is None:
            raise HTTPException(400, ctx.t["ag_err_resume"])
    existing = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id) if thread_id else None
    # HX-108: the helper it is for. A saved one has its own, whatever the page says.
    aide_id = str((existing or {}).get("aide_id") or "") if existing else str(body.get("aide") or "")
    if aide_id and not existing and await asyncio.to_thread(aides.get, ctx.settings.data_dir, aide_id) is None:
        raise HTTPException(409, ctx.t["hp_err_gone"])
    if existing and existing["agent"] == agent and not resume and not chat_fork.pending(existing):
        # HX-76: it goes on with its own session, whatever the page knew of it: the agent closes after
        # half an hour of silence or a restart. Not in another place: a session lives where it was made.
        own = await asyncio.to_thread(ctx.agent_chats.session, agent, str(existing.get("session_id") or ""))
        if own is not None and str(own.get("place") or "host") == ("host" if mode == "host" else "container"):
            resume = str(existing["session_id"])
    # GN-164: a fork that waits for its first message. Its agent's own session is forked
    # when it was saved and lives where this conversation runs; otherwise the copied
    # messages go with the first message as text.
    over = chat_fresh.waiting(existing)             # HX-83: he started over, so nothing from before goes
    forking = chat_fork.pending(existing) if existing and existing["agent"] == agent and not resume and not over else None
    fork_from = ""
    if forking and forking["session"] and agent in chat_fork.NATIVE_AGENTS:
        saved_fork = await asyncio.to_thread(ctx.agent_chats.session, agent, forking["session"])
        fork_from = forking["session"] if saved_fork is not None else ""
    local_models: list[dict] | None = None
    if mode == "full":
        local_models = await _check_full_model(ctx, agent, model, setup=True)
    folders = {f["key"]: f for f in await asyncio.to_thread(ctx.chat_folders)}
    # HX-39: a conversation goes on where it was, whatever folder a page drawn before knows of. When
    # the copy it worked in is gone, and its session with it, it is in the repository and nowhere else.
    was = str((existing or {}).get("folder_key") or "") if existing and existing["agent"] == agent else ""
    moved = repo_key(was) != was and was not in folders
    put = bool(existing) and was in folders and any(m.get("meta") == chat_handover.MOVED for m in existing["messages"])     # HX-91: where he moved it
    folder = folders.get(was) if put or repo_key(was) != was and not moved else folders.get(str(body.get("folder") or ""))
    if folder is None or moved and folder["key"] != repo_key(was):
        raise HTTPException(400, ctx.t["ag_err_folder"])
    awaiting_copy = chat_work.pending_copy(existing)
    if awaiting_copy:
        # A stale tab must not silently fall back to another folder or the original checkout.
        original = folder["key"] == was and body.get("chose_original") is True
        copied = folder.get("kind") == "copy" and repo_key(folder["key"]) == was
        if not (copied or original):
            raise HTTPException(409, ctx.t["cd_wait_copy"])
    came_from = chat_handover.moved_from(existing.get("messages") or []) if put and existing else ""
    if moved or came_from:
        resume = fork_from = ""
    path = folder["path"]
    if folder["key"] == "scratch":
        path.mkdir(parents=True, exist_ok=True)
    if mode == "full" and folder.get("kind") == "folder":
        # All permissions mounts the folder writable in the container. A work folder
        # (a whole Desktop) is too much to hand over that way; Confirm asks per action.
        raise HTTPException(403, ctx.t["ag_full_folder"])
    # Confirm runs in the agent's container, except in a work folder and for a session
    # saved on this computer: those stay "On this computer" (GN-144 answers 4 and 5).
    mode = ctx.agent_chats.resolve_mode(
        agent, mode, work_folder=folder.get("kind") == "folder", resume_id=resume)
    if fork_from:
        saved_place = (await asyncio.to_thread(ctx.agent_chats.session, agent, fork_from) or {}).get("place", "host")
        if saved_place != ("host" if mode == "host" else "container"):
            fork_from = ""      # the session is in the other place: it cannot be forked from here
    confirm_models = await _check_confirm_container(ctx, agent, mode, model)
    if confirm_models is not None:
        local_models = confirm_models
    # The canonical folder (junctions and links resolved) is what the agent gets.
    path = Path(os.path.realpath(path))
    if mode != "host":      # GN-235: what its git config runs, before a confined agent has the folder
        await asyncio.to_thread(ctx.git_lines.learn, path)
    earlier = chat_files.folders_of(existing["messages"]) if existing else ()       # HX-86: what he attached before
    try:
        try:
            chat = await asyncio.to_thread(
                ctx.agent_chats.create, path, folder["label"], model, effort, mode,
                agent, local_models=local_models, folder_key=folder["key"], resume_id=resume or fork_from,
                fork=bool(fork_from), open_web=open_web, earlier=earlier,
            )
        except ChatError as exc:
            if not fork_from or exc.key != "ag_err_start":
                raise
            # The CLI could not fork its session (gone, or too old a CLI): the fork still
            # starts, with the conversation as text.
            _log.warning("Could not fork the chat session natively (%s); sending it as text", type(exc).__name__)
            fork_from = ""
            chat = await asyncio.to_thread(
                ctx.agent_chats.create, path, folder["label"], model, effort, mode,
                agent, local_models=local_models, folder_key=folder["key"], resume_id=resume,
                open_web=open_web, earlier=earlier,
            )
    except ChatError as exc:
        raise _agent_error(ctx, exc, _start_status(exc)) from exc

    if existing and existing["agent"] == agent:
        tid = existing["id"]
        # A conversation that is taken up again keeps the plan it had.
        if resume and hasattr(chat, "restore_plan"):
            chat.restore_plan(existing.get("plan"))
        if moved or awaiting_copy and folder["key"] != was:
            await asyncio.to_thread(ctx.chat_history.update_folder, tid, folder["key"], folder["label"])
    else:
        created = await asyncio.to_thread(
            ctx.chat_history.create_thread,
            agent=agent,
            model=model,
            effort=effort,
            folder_key=folder["key"],
            folder_label=folder["label"],
            mode=mode,
            session_id=resume,
            title=title,
            aide_id=aide_id,
        )
        tid = created["id"]
    if aide_id and body.get("proposal") and (not existing or not existing["messages"] or awaiting_copy):
        # HX-110: it is started now that something is said, not when he only looks.
        await asyncio.to_thread(aide_looks.decide, ctx.settings.data_dir, aide_id, str(body["proposal"]), aide_looks.STARTED)
    _attach_thread(chat, tid)
    if existing and not resume and not over:
        size, whole = await asyncio.to_thread(_handover_room, ctx), _whole_for(chat)
        before = await _before(ctx, existing, folder, as_text=bool(forking and not fork_from), whole=whole)
        said = chat_handover.left_copy(existing.get("messages") or [], folder["label"], size, whole) if moved else ""
        if not before and not forking and not said and existing["agent"] == agent:
            # HX-83: Gemini and OpenCode keep no session to open again, and one of the others can be gone.
            messages = existing.get("messages") or []
            said = (chat_handover.other_folder(messages, came_from, folder["label"], size, whole) if came_from
                    else chat_handover.reopened(messages, folder["label"], size, whole))
            began = await _before(ctx, existing, folder, as_text=False, again=True) if said else None
            said = f"{began[0]}\n\n{said}" if began and began[0] else said
        if said:
            before = (said, "conversation", "")
        if before:
            chat._carry, chat._carry_kind, chat._carry_from = before
    await asyncio.to_thread(_set_asks, ctx, chat, existing, body["asks"] if body.get("asks") in chat_rules.LEVELS else "")
    if existing and ctx.chat_keeper is not None:
        await asyncio.to_thread(ctx.chat_keeper.give_back, chat)       # HX-76: the messages that waited in it
    # The owner's notes go with the first message of a new conversation (CH-09). One
    # that is taken up again already had its start.
    chat._notes_folder = (folder["key"], folder["label"])
    chat._notes_sent = bool(resume or fork_from)
    if body.get("fast") is True and agent in ("claude-code", "codex"):
        # HX-74: chosen before the first message. The chat starts at its usual speed if it cannot.
        try:
            await asyncio.to_thread(chat.change_speed, True)
        except SettingsError as exc:
            chat.emit("notice", key="agm_err_fast")
            _log.info("Could not start a chat at the fast speed (%s)", exc.key)
    if folder.get("kind") == "folder":
        # Outside a repository there is no branch to go back to: say so once, at the start.
        chat.emit("notice", key="ag_work_folder")
    return chat


def _handover_room(ctx: AppContext) -> int:
    """HX-92: the characters of what was said that go to an agent that was not there."""
    return int(own_settings.get(ctx.settings.data_dir, "chat_handover")) * chat_handover.CHARS_PER_TOKEN


def _whole_for(chat: Any) -> chat_handover.Whole | None:
    """HX-92: what does not fit in a handover waits in `chat` for its first message, which leaves it where its agent
    finds what he attaches: it may read that folder and nothing else of Huo's, on this computer and in its container."""
    folder = getattr(chat, "upload_dir", None)
    if folder is None:
        return None

    def keep(text: str) -> str:
        chat._carry_whole = text
        return seen_path(chat, folder / chat_handover.WHOLE_NAME)
    return keep


def _leave_whole(chat: Any) -> list[dict[str, Any]]:
    """Write that file, and say it is one of the message's: he can open it, and it goes with the conversation."""
    text = getattr(chat, "_carry_whole", "")
    if not text:
        return []
    target = chat.upload_dir / chat_handover.WHOLE_NAME
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return [chat_files.entry(target)]
    except OSError as exc:
        _log.warning("Could not leave an earlier conversation for its agent to read (%s)", type(exc).__name__)
        return []


async def _before(ctx: AppContext, existing: dict, folder: dict, *, as_text: bool, again: bool = False,
                  whole: chat_handover.Whole | None = None) -> tuple[str, str, str] | None:
    """(text, kind, where from) of what a chat brings from another one with its first message."""
    size = await asyncio.to_thread(_handover_room, ctx)
    # GN-166: a thread made by "Continue in…" takes the other agent's conversation
    # with its first message, read now so it holds everything said up to here.
    link = (chat_continue.origin if again else chat_continue.source_link)(existing)
    source = await asyncio.to_thread(_load_thread, ctx, link["thread"]) if link else None
    reviewed = chat_reviewed.saved(existing)
    found = None
    if source:
        name, title = AGENTS.get(source["agent"], source["agent"]), str(source.get("title") or "")
        if reviewed:
            # HX-09: the handoff he reviewed goes instead, checked against the folder as it is now.
            now = await asyncio.to_thread(chat_reviewed.facts, folder["path"])
            found = (chat_reviewed.block(reviewed["note"], name, folder["label"], reviewed["facts"], now), "handoff", title)
        else:
            found = (chat_handover.handoff(source.get("messages") or [], name, folder["label"], size, whole), "conversation", title)
    if as_text:
        # GN-164: the fork's copied messages, up to the answer it was made from. HX-06: up to the
        # answer he chose between two.
        text = chat_handover.compared if chat_compare.mark(existing) else chat_handover.forked
        found = (text(chat_fork.before_link(existing), folder["label"], size, whole), "fork", str(existing.get("title") or ""))
    return found


@router.get("/api/workbench/context")
async def chat_context_view(agent: Literal["claude-code", "codex", "gemini", "opencode"], folder: str = "", thread: str = "",
                            skip: str = "", profile: str = "", include: bool = True, aide: str = "", ctx: AppContext = CTX):
    """HX-06: what Huo puts before the first message of a conversation: what went, or what would go
    now. It is only what Huo adds; the agent's own instructions are not Huo's to see."""
    place = await _chat_folder(ctx, folder)
    if place is None:
        raise HTTPException(404, ctx.t["ag_err_folder"])
    files = await asyncio.to_thread(chat_given.own_files, Path(place["path"]), agent)
    base = {"files": files, "profiles": await asyncio.to_thread(ctx.notes.profiles)}
    existing = await asyncio.to_thread(ctx.chat_history.get_thread, thread) if thread else None
    if thread and existing is None:
        raise HTTPException(404, "Unknown thread")
    waiting = chat_fork.pending(existing)
    if existing and not waiting and any(m.get("role") == "user" for m in chat_fresh.since(existing.get("messages") or [])):
        went = await asyncio.to_thread(chat_given.recorded, ctx.store.dir, thread)
        return JSONResponse({**base, "state": "sent" if went else "unknown", **(went or {"at": 0, "pieces": []})},
                            headers={"Cache-Control": "no-store"})
    chosen = chat_given.Choice(include, tuple(s for s in chat_given.SKIPPABLE if s in skip.split(",")), profile)
    pieces = await asyncio.to_thread(chat_given.notes_pieces, ctx.notes, place["key"], place["label"], chosen)
    its = await asyncio.to_thread(aides.get, ctx.settings.data_dir, existing["aide_id"] if existing else aide)
    pieces += chat_given.aide_pieces(its, await asyncio.to_thread(ctx.notes.read, its.scope)) if its else []
    said = await asyncio.to_thread(chat_given.folder_piece, Path(place["path"]), agent)
    pieces += [said] if said else []
    before = await _before(ctx, existing, place, as_text=bool(waiting), whole=lambda text: chat_handover.WHOLE_NAME) if existing and not chat_fresh.waiting(existing) else None
    if before and before[0]:
        pieces.append(chat_given.Piece(chat_given.BEFORE, before[0], True, "", before[2], before[1]))
    pieces.append(chat_given.Piece(chat_given.RULES, chat_given.rules(agent, hint=ctx.agent_chats.chat_hint()), True))
    return JSONResponse({**base, "state": "next", "at": 0, "pieces": [p.view() for p in pieces]},
                        headers={"Cache-Control": "no-store"})


@router.get("/api/agents/{chat_id}")
async def agents_info(chat_id: str, ctx: AppContext = CTX, *, resume: bool = False):
    info = _chat_payload(_get_chat(ctx, chat_id))
    if resume and (tid := info.get("thread_id")):
        info["debates"] = await asyncio.to_thread(ctx.chat_history.debate_ids, tid, chat_work.MAX_ITEMS)
    return JSONResponse(info, headers={"Cache-Control": "private, no-store"})


def _save_chat_images(data_dir: Path, chat_id: str, images: list) -> list[Path]:
    if len(images) > chat_files.MAX_IMAGES:
        raise ValueError(f"at most {chat_files.MAX_IMAGES} images per message")
    validated = [validate_image_data_url(url) for url in images]
    upload_dir = Path(data_dir) / "chat-uploads" / chat_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    existing = len(list(upload_dir.iterdir()))
    saved: list[Path] = []
    for idx, (mime, raw, _canon) in enumerate(validated, start=existing + 1):
        ext = _MIME_EXT.get(mime, ".png")
        target = upload_dir / f"img_{idx:02d}{ext}"
        target.write_bytes(raw)
        saved.append(target)
    return saved


def _document_error(ctx: AppContext, exc: DocumentError) -> HTTPException:
    text = ctx.t.get("doc_err_" + exc.key, exc.key)
    return HTTPException(400, text.replace("%s", exc.detail) if exc.detail else text)


@router.post("/api/chat-documents")
async def chat_document(request: Request, ctx: AppContext = CTX):
    """Read one file the owner wants to attach and say what a message would carry:
    its text, its size and a rough token count. Nothing is stored here."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    try:
        # Reading a PDF can take a moment: keep the other pages answering.
        doc = await asyncio.to_thread(read_document, body.get("name"), body.get("data"))
    except DocumentError as exc:
        # The reason goes too: a file that is not text can still go to an agent as it is.
        failed = _document_error(ctx, exc)
        return JSONResponse({"detail": failed.detail, "why": exc.key}, status_code=failed.status_code)
    return JSONResponse(doc.info())


@router.get("/api/chat-stash")
async def chat_stash_list(ctx: AppContext = CTX):
    """HX-60: the messages he keeps for later, the newest first."""
    return JSONResponse({"kept": await asyncio.to_thread(chat_stash.listed, ctx.settings.data_dir)}, headers={"Cache-Control": "no-store"})


@router.post("/api/chat-stash")
async def chat_stash_keep(request: Request, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    try:
        ident = await asyncio.to_thread(chat_stash.keep, ctx.settings.data_dir, body.get("text"), body.get("images"), body.get("documents"), body.get("files"))
    except DocumentError as exc:
        raise _document_error(ctx, exc) from exc
    except chat_stash.StashError as exc:
        raise HTTPException(400, ctx.t["chat_" + str(exc)]) from None
    return JSONResponse({"id": ident})


@router.post("/api/chat-stash/{ident}/take")
async def chat_stash_take(request: Request, ident: str, ctx: AppContext = CTX):
    """The whole message, for the box. It leaves the list."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    found = await asyncio.to_thread(chat_stash.take, ctx.settings.data_dir, ident)
    if found is None:
        raise HTTPException(404, ctx.t["chat_stash_gone"])
    return JSONResponse(found, headers={"Cache-Control": "no-store"})


@router.delete("/api/chat-stash/{ident}")
async def chat_stash_remove(request: Request, ident: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    return JSONResponse({"ok": await asyncio.to_thread(chat_stash.remove, ctx.settings.data_dir, ident)})


@router.post("/api/chat-files")
async def chat_file_hold(request: Request, name: str = Query("", max_length=300), ctx: AppContext = CTX):
    """HX-54: any other file, as it is, until the message that takes it is sent."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        return JSONResponse(await chat_files.hold(ctx.settings.data_dir, name, request.stream()))
    except DocumentError as exc:
        raise _document_error(ctx, exc) from exc


@router.get("/api/chat-files/{chat_id}/{name}")
async def chat_file(chat_id: str, name: str, ctx: AppContext = CTX):
    """A picture or file that went with one of his messages."""
    found = await asyncio.to_thread(chat_files.find, ctx.settings.data_dir, f"{chat_id}/{name}")
    if found is None:
        raise HTTPException(404, ctx.t["doc_err_file_gone"])
    target, mime = found
    inline = mime != "application/octet-stream"
    return FileResponse(target, media_type=mime, filename=chat_files.shown_name(name),
                        content_disposition_type="inline" if inline else "attachment",
                        headers={"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy": "default-src 'none'; sandbox"})


def _attached(ctx: AppContext, body: dict) -> tuple[list, list, list[Path]]:
    """The pictures, documents and files that came with a message or an answer, checked."""
    images = body.get("images") or []
    if not isinstance(images, list):
        raise HTTPException(400, "images must be a list of base64 data URLs")
    try:
        return images, from_page(body.get("documents")), chat_files.held(ctx.settings.data_dir, body.get("files"))
    except DocumentError as exc:
        raise _document_error(ctx, exc) from exc


def _save_attached(ctx: AppContext, chat_id: str, images: list, documents: list, uploads: list[Path]) -> tuple[list[Path], list[Path], list[Path]]:
    """Beside each other in the conversation's folder; the agent gets their paths and reads them itself."""
    folder = Path(ctx.settings.data_dir) / "chat-uploads" / chat_id
    try:
        pictures = _save_chat_images(ctx.settings.data_dir, chat_id, images) if images else []
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return pictures, save_for_agent(folder, documents), chat_files.take(uploads, folder)


@router.post("/api/agents/{chat_id}/prompt")
async def agents_prompt(request: Request, chat_id: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    body = await _json_body(request)
    # HX-82: on the move the answer can be lost when the message was not. Sent again, it is the same one.
    key = once.message_key(str(getattr(chat, "_thread_id", "") or chat_id), body.get("once"))
    if not key:
        return await _prompt(ctx, chat, body)
    async with once.alone(key):
        if await asyncio.to_thread(once.kept, ctx.store.dir, key):
            return JSONResponse({**_chat_payload(chat), "queued": False, "steered": False, "again": True}, status_code=202)
        done = await _prompt(ctx, chat, body)
        await asyncio.to_thread(once.keep, ctx.store.dir, key, "/chat")
        return done


async def _prompt(ctx: AppContext, chat: Any, body: dict) -> JSONResponse:
    if body.get("step") is not None:
        return await _answer_step(ctx, chat, body.get("step"))
    outcome = await say(ctx, chat, body)
    return JSONResponse({**_chat_payload(chat), "queued": outcome in ("queued", "steered"), "steered": outcome == "steered"}, status_code=202)


async def _with_start(ctx: AppContext, chat: Any, text: str, choice: chat_given.Choice) -> tuple[str, list[chat_given.Piece], list[dict[str, Any]]]:
    """`text` with what its agent does not know yet: his notes and the folder's, with the first message of a session, and
    what was said before it, with the file that has all of that."""
    first, pieces = not getattr(chat, "_notes_sent", True), []
    if first:
        # Only what the owner saved himself is in the block; the page shows his message without it.
        key, label = getattr(chat, "_notes_folder", ("", ""))
        block = await asyncio.to_thread(ctx.notes.block, key, label, skip=choice.skip, profile=choice.profile) if choice.notes else ""
        pieces = await asyncio.to_thread(chat_given.notes_pieces, ctx.notes, key, label, choice)
        job = ""
        if aide := await asyncio.to_thread(aides.of, ctx.settings.data_dir, getattr(chat, "_thread_id", "")):
            memory = await asyncio.to_thread(ctx.notes.read, aide.scope)
            job = aides.block(aide, memory)          # HX-108: nearest to his words, after what is for every conversation
            pieces += chat_given.aide_pieces(aide, memory)
        text = "\n\n".join(filter(None, (block, job, text)))
        said = await asyncio.to_thread(chat_given.folder_piece, Path(chat.folder), chat.agent)
        if said:
            pieces.append(said)
            text = f"{said.text}\n\n{text}"
    carry, files = getattr(chat, "_carry", ""), []
    if carry:
        files = await asyncio.to_thread(_leave_whole, chat)
    if first and carry:
        pieces.append(chat_given.Piece(chat_given.BEFORE, carry, True, "", getattr(chat, "_carry_from", ""),
                                       getattr(chat, "_carry_kind", "conversation")))
    if carry:
        # A new session after a change of mode (GN-46): what was said before, once.
        text = f"{carry}\n\n{text}"
    if first and getattr(chat, "steps_in_prompt", False):
        # An ACP agent has no system prompt: how to hand the owner a step goes here (CH-06).
        text = f"{text}\n\n{getattr(chat, 'hint', worker_requests.CHAT_HINT)}"
    return text, pieces, files


async def _start_went(ctx: AppContext, chat: Any, first: bool, pieces: list[chat_given.Piece]) -> None:
    """Its agent has it: with the notes or, if the owner turned them off, without, never later."""
    chat._notes_sent, chat._carry, chat._carry_whole = True, "", ""
    tid = getattr(chat, "_thread_id", "")
    if tid and first:
        # HX-06: what went with it, as it was; his notes may change tomorrow.
        pieces.append(chat_given.Piece(chat_given.RULES, chat_given.rules(chat.agent, getattr(chat, "isolated", False), getattr(chat, "hint", worker_requests.CHAT_HINT)), True))
        await asyncio.to_thread(chat_given.record, ctx.store.dir, tid, pieces)
    elif tid and (told := next((p for p in pieces if p.id == chat_given.PROJECTS), None)):
        await asyncio.to_thread(chat_given.add, ctx.store.dir, tid, told)


async def say(ctx: AppContext, chat: Any, body: dict, *, by: str = "", sched: dict | None = None, given: str = "", telegram: int = 0) -> str:
    """Send a message and save it: "started", "queued" or "steered". `by`: another agent's name (HX-78). Its agent
    is told so, and it is no command of its own, even if it looks like one. `sched` (HX-79): the recurring template
    that sends it; `given`: what its agent gets when it is not what is shown (a call's data, in its frame).
    `telegram` (HX-128): the number of the message there, which he wrote himself; its answer goes back to it."""
    text = body.get("text")
    raw_images, documents, uploads = await asyncio.to_thread(_attached, ctx, body)
    if (not isinstance(text, str) or (not text.strip() and not raw_images and not documents and not uploads)
            or len(text) > MAX_PROMPT_CHARS):
        raise HTTPException(400, f"Write a message of up to {MAX_PROMPT_CHARS} characters.")
    clean = text.strip()
    # A goal: this message starts a loop of up to `cap` automatic "continue" messages (CH-05).
    cap = goal_turns(body.get("goal"))
    if body.get("goal") and (not cap or not clean):
        raise HTTPException(400, ctx.t["goal_err_turns" if not cap else "goal_err_text"])
    if cap and (chat.busy or chat.queue_state()["items"]):
        # Refused before anything is saved: a goal is never queued.
        raise _agent_error(ctx, GoalError("goal_err_busy"))
    # AO-13: a goal may end on one of the owner's named checks for this folder. The page
    # sends only the name; what it runs is read from his file at each run.
    check_name = body.get("goal_check") or ""
    folder_key = getattr(chat, "_notes_folder", ("", ""))[0]
    if check_name and (not cap or not isinstance(check_name, str) or check_name not in
                       await asyncio.to_thread(goal_check.checks_for, ctx.settings.data_dir, folder_key)):
        raise HTTPException(400, ctx.t["goal_err_check"])
    baseline = await asyncio.to_thread(goal_check.fingerprint, chat.folder) if check_name else None
    attached_paths, doc_paths, file_paths = await asyncio.to_thread(_save_attached, ctx, chat.id, raw_images, documents, uploads)
    refs = [f"[Attached {kind}: {seen_path(chat, p)}]" for kind, paths in (("image", attached_paths), ("document", doc_paths), ("file", file_paths))
            for p in paths]
    files = [chat_files.entry(p) for p in (*attached_paths, *doc_paths, *file_paths)]
    given_text = given or (outside.framed(by, clean) if by else clean)
    prompt_text = f"{given_text}\n\n" + "\n".join(refs) if refs else given_text
    prompt_text = prompt_text.strip()
    # HX-25: an agent's own command works only at the very start of the message, so what goes
    # before his first one (notes, an earlier conversation) waits for the next.
    command = not cap and not by and not given and chat.is_command(clean) if hasattr(chat, "is_command") else False
    if told := "" if by or given or command else worker_requests.told(clean):       # HX-92: "@model" in his own words
        prompt_text = f"{prompt_text}\n\n{told}"
    helpers = ""
    if not (by or given or sched or command or telegram):      # HX-120, HX-134: he asks which helpers would suit him, or to change one
        from . import aide_changes                         # it uses this module through the page of helpers

        if helpers := await aide_changes.given(ctx, chat, clean):
            prompt_text = f"{prompt_text}\n\n{helpers}"
    first = not getattr(chat, "_notes_sent", True) and not command
    pieces: list[chat_given.Piece] = []
    if not command:
        prompt_text, pieces, carried = await _with_start(ctx, chat, prompt_text, chat_given.choice(body.get("notes")))
        files += carried
    if helpers:
        pieces.append(chat_given.Piece(chat_given.PROJECTS, helpers, True))
    saved_note = clean or (f"[{len(attached_paths)} image(s)]" if attached_paths else "")
    if documents or file_paths:
        named = [d.name for d in documents] + [chat_files.shown_name(p.name) for p in file_paths]
        saved_note = "\n".join(filter(None, [saved_note, *(f"[{n}]" for n in named)]))
    with writing(chat):
        try:
            if cap:
                if check_name:
                    chat.goal_check = goal_check.runner(ctx.task_checks, ctx.settings.data_dir, folder_key, chat.folder)
                    chat.goal_files = lambda folder=chat.folder: goal_check.fingerprint(folder)
                chat.start_goal(goal_rules(prompt_text, cap, check_name), note=saved_note, cap=cap,
                                check=check_name, files=baseline, attached=files)
                outcome = "started"
            else:
                # Starts a turn, or waits in the conversation's queue while one is running.
                waiting = secrets.token_hex(6)
                flags = {k: v for k, v in (("files", files), ("by", by), ("sched", sched), ("tg", telegram)) if v}
                outcome = chat.submit(prompt_text, note=saved_note, attachments=len(files), flags=flags or None, item_id=waiting)
                # HX-60: into the running turn, when he asked for it and the agent takes it without being cut.
                if outcome == "queued" and body.get("steer") is True and await asyncio.to_thread(chat.queue_steer, waiting):
                    outcome = "steered"
        except (ChatError, QueueError, GoalError) as exc:
            raise _agent_error(ctx, exc) from exc
        if not command:
            await _start_went(ctx, chat, first, pieces)
        tid = getattr(chat, "_thread_id", "")
        if tid and outcome == "started":
            await asyncio.to_thread(_sync_agent_thread, ctx, chat)         # what came before it, first
            await asyncio.to_thread(
                ctx.chat_history.append_message, tid, "user", saved_note, meta="goal" if cap else outside.by_meta(by) if by else sent_meta(sched) if sched else "", files=files)
    return outcome


STEP_ID = re.compile(r"^[a-z0-9]{1,16}(?:-[0-9]{1,3})?$")


async def _answer_step(ctx: AppContext, chat: Any, step: Any) -> JSONResponse:
    """The owner pressed Done or Skip on a step the agent handed him (CH-06).

    The agent gets fixed text and the step's name, as a message of the owner's:
    nothing runs, and like any of his messages it waits in the queue while a
    turn is running and ends a goal."""
    if not isinstance(step, dict):
        raise HTTPException(400, "step must be an object")
    outcome, sid, what = step.get("outcome"), step.get("id"), step.get("what")
    if outcome not in chat_steps.OUTCOMES or not isinstance(sid, str) or not STEP_ID.match(sid) \
            or not isinstance(what, str) or not what.strip():
        raise HTTPException(400, "step needs an id, an outcome (done or skipped) and what")
    note = " ".join(what.split())[:chat_steps.LIMITS["what"]]
    with writing(chat):
        try:
            outcome_was = chat.submit(chat_steps.answer_text(outcome, note), note=note,
                                      flags={"step": outcome, "step_id": sid})
        except (ChatError, QueueError) as exc:
            raise _agent_error(ctx, exc) from exc
        tid = getattr(chat, "_thread_id", "")
        if tid and outcome_was == "started":
            await asyncio.to_thread(_sync_agent_thread, ctx, chat)
            await asyncio.to_thread(
                ctx.chat_history.append_message, tid, "user", note, meta=f"step-{outcome}:{sid}")
    return JSONResponse({**_chat_payload(chat), "queued": outcome_was == "queued"}, status_code=202)


@router.get("/api/agents/{chat_id}/events")
async def agents_events(request: Request, chat_id: str, after: int = Query(0, ge=0),
                        ctx: AppContext = CTX):
    """Server-sent events of one conversation from event `after` on. The
    stream ends once no turn is running; reconnecting (Last-Event-ID)
    continues where it stopped, so a phone that sleeps loses nothing."""
    chat = _get_chat(ctx, chat_id)
    last = request.headers.get("last-event-id", "")
    if last.isdigit():
        after = int(last) + 1

    async def stream():
        position = after
        # GN-158: while this stream is open a page is watching, so no Telegram line.
        with viewing(chat):
            while True:
                events, more = await asyncio.to_thread(chat.wait, position, 15)
                for event in events:
                    yield f"id: {event['seq']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                    if event.get("type") in ("done", "error", "closed"):
                        await asyncio.to_thread(_sync_agent_thread, ctx, chat)
                position += len(events)
                if not more and position >= len(chat.events):
                    await asyncio.to_thread(_sync_agent_thread, ctx, chat)
                    yield "event: idle\ndata: {}\n\n"
                    return
                if not events:
                    yield PING             # TL-07: a frame the page sees

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _agent_availability(ctx: AppContext) -> dict[str, str]:
    """{agent: "" when this computer can chat with it, "missing" otherwise}, for ranking where to switch."""
    finders = {"claude-code": ctx.find_claude_fn, "codex": ctx.find_codex_fn,
               "gemini": ctx.find_agy_fn, "opencode": ctx.find_opencode_fn}
    off = ctx.agent_prefs["off"]                     # HX-74: one he turned off takes nothing new
    return {agent: ("" if agent not in off and finder() else "missing") for agent, finder in finders.items()}


def _name_models(others: list[dict]) -> list[dict]:
    """HX-74: the fallback he chose may name a model: its button says which."""
    for one in others:
        if one.get("model"):
            one["model_label"] = readable_model_name(one["model"])
    return others


def _limit_card(ctx: AppContext, agent: str, text: str, chat: Any | None) -> dict:
    """The data behind the usage-limit card (GN-116). Reads quota readings and looks for the
    agents' programs: it blocks, so the route runs it in a thread."""
    windows = quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home)
    info = chat_limit.card(agent, text, windows, _agent_availability(ctx), prefs=ctx.agent_prefs)
    _name_models(info["others"])
    if chat is not None:
        # GN-166: "Continue in…" from the card stays in the chat's folder, so a work
        # folder offers only the agents that may work there.
        allowed = chat_continue.allowed_agents(getattr(chat, "_notes_folder", ("", ""))[0])
        info["others"] = [o for o in info["others"] if o["agent"] in allowed]
    waiting = chat_limit.pending(chat) if chat is not None else None
    info["scheduled"] = waiting["at"] if waiting else None
    info["auto"] = chat is not None and own_settings.get(ctx.settings.data_dir, "chat_limit")       # HX-76: Huo sends it by itself
    # Only a live conversation can send again, and only a message that can be sent as it was.
    info["can_resend"] = bool(chat is not None and chat.alive and chat_limit.last_message(chat))
    return info


@router.get("/api/chat-quota")
async def chat_quota_chip(agent: Literal["claude-code", "codex", "gemini", "opencode"],
                          model: str = Query("", max_length=200), ctx: AppContext = CTX):
    """TL-20: the quota chip beside the chat's agent and model ({"chip": null} when unknown)."""
    windows = await asyncio.to_thread(quotas.all_windows, ctx.settings.data_dir, ctx.settings.codex_home)
    return JSONResponse({"chip": chat_quota.chip(agent, model, windows)})


@router.get("/api/chat-limit")
async def chat_limit_card(agent: Literal["claude-code", "codex", "gemini", "opencode"], chat: str = "",
                          text: str = Query("", max_length=1000), ctx: AppContext = CTX):
    """What the usage-limit card shows. `chat` (the live conversation) adds whether a resend is waiting."""
    live = ctx.agent_chats.get(chat) if chat else None
    if live is not None and live.agent != agent:
        live = None
    if live is not None:
        text = chat_limit.last_limit_text(live) or text
    return JSONResponse(await asyncio.to_thread(_limit_card, ctx, agent, text, live))


@router.post("/api/agents/{chat_id}/resend")
async def agents_resend(request: Request, chat_id: str, ctx: AppContext = CTX):
    """"Send at reset": the owner's last message goes again once the limit that stopped
    this turn has reset. The reset time is worked out here, not taken from the page."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    try:
        info = await asyncio.to_thread(send_at_reset, ctx, chat)
    except LimitError as exc:
        raise _agent_error(ctx, exc) from exc
    return JSONResponse(info, status_code=202)


def send_at_reset(ctx: AppContext, chat: Any, *, on: bool = False) -> dict:
    """Wait for the limit that stopped `chat` and send then. `on`: nobody pressed anything (HX-76), so
    a turn that had got somewhere goes on from there. It blocks. LimitError says why not."""
    text = chat_limit.last_limit_text(chat)
    if text is None:
        raise LimitError("limit_err_not_limit")
    info = _limit_card(ctx, chat.agent, text, chat)
    if info["resets_at"] is None:
        raise LimitError("limit_err_time")
    tid = getattr(chat, "_thread_id", "")
    # GN-140: a copy in SQLite, so a Huo restart before the reset does not lose it. It is there before the
    # send can go off: one kept afterwards would be sent again at the next start.
    keep = (lambda: chat_resend.save(ctx, tid, chat, info["resets_at"])) if tid else None
    forget = (lambda: db.claim_chat_resend(ctx.settings.data_dir, tid)) if tid else None
    chat_limit.schedule(chat, info["resets_at"], lambda words, note: chat_resend.send(ctx, chat, words, note), keep=keep, done=forget, on=on)
    return info | {"scheduled": info["resets_at"]}


@router.post("/api/agents/{chat_id}/resend/cancel")
async def agents_resend_cancel(request: Request, chat_id: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    return JSONResponse({"cancelled": chat_limit.cancel(chat)})


@router.post("/api/agents/{chat_id}/permission")
async def agents_permission(request: Request, chat_id: str, ctx: AppContext = CTX):
    """Allow or deny one pending request. The id is looked up only among
    this conversation's pending requests and works once."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    body = await _json_body(request)
    allow = body.get("allow")
    if not isinstance(allow, bool):
        raise HTTPException(400, "allow must be true or false")
    permission_id = str(body.get("id") or "")
    if allow and permission_id in getattr(chat, "_questions", {}):
        # GN-163: a question is answered with its options, never with Allow.
        raise HTTPException(400, "This is a question: answer it with its options.")
    note = body.get("note")
    note = note.strip()[:500] if isinstance(note, str) and not allow else ""
    if allow and body.get("always"):
        # HX-62: and do not ask it again in this conversation. Only what that card offered.
        if not await asyncio.to_thread(chat.remember, permission_id, str(body["always"])) and permission_id in chat.pending:
            raise HTTPException(400, "This card does not offer that.")
        await asyncio.to_thread(_keep_asks, ctx, chat)
        if permission_id not in chat.pending:         # what he allowed answered this very card
            return JSONResponse({"ok": True})
    if not await asyncio.to_thread(lambda: chat.answer(permission_id, allow, note=note)):
        # Checked again (GN-83): answered on another device (409) or no longer pending (404).
        if chat_approvals.state(chat, permission_id) == chat_approvals.ANSWERED:
            raise HTTPException(409, ctx.t["ag_already_answered"])
        raise HTTPException(404, ctx.t["ag_expired"])
    return JSONResponse({"ok": True})


@router.post("/api/agents/{chat_id}/asks")
async def agents_asks(request: Request, chat_id: str, ctx: AppContext = CTX):
    """HX-62: `{level}` changes what the conversation asks him; `{forget}` takes back one thing he allowed."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    body = await _json_body(request)
    try:
        if body.get("forget"):
            await asyncio.to_thread(chat.forget_rule, str(body["forget"]))
        else:
            await asyncio.to_thread(chat.set_level, str(body.get("level") or ""))
    except SettingsError as exc:
        raise _agent_error(ctx, exc, 409) from exc
    await asyncio.to_thread(_keep_asks, ctx, chat)
    return JSONResponse(_chat_payload(chat))


def _answers(ctx: AppContext, chat, replies: Any) -> Any:
    """HX-62: the answers with the files of each one saved, and named as the agent finds them."""
    if not isinstance(replies, list) or len(replies) > chat_questions.MAX_QUESTIONS:
        return replies                       # refused by who reads them
    out = []
    for reply in replies:
        if not isinstance(reply, dict):
            return replies
        saved = _save_attached(ctx, chat.id, *_attached(ctx, reply))
        out.append({"choices": reply.get("choices"), "other": reply.get("other"), "attached": [seen_path(chat, p) for paths in saved for p in paths]})
    return out


@router.post("/api/agents/{chat_id}/question")
async def agents_question(request: Request, chat_id: str, ctx: AppContext = CTX):
    """Answer one question card (GN-163): `{id, answers: [{choices, other}]}`, one per
    question, or `{id, skip: true}` to not answer. Checked again like an approval."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    body = await _json_body(request)
    question_id = str(body.get("id") or "")
    if question_id not in getattr(chat, "_questions", {}):
        done = False                    # answered, expired, or not a question at all
    elif body.get("skip") is True:
        note = body.get("note")
        note = note.strip()[:500] if isinstance(note, str) else ""
        done = await asyncio.to_thread(lambda: chat.answer(question_id, False, note=note))
    else:
        try:
            done = await asyncio.to_thread(chat.reply, question_id, await asyncio.to_thread(_answers, ctx, chat, body.get("answers")))
        except chat_questions.AnswerError as exc:
            raise HTTPException(400, f"These answers do not fit the questions: {exc}.") from exc
    if not done:
        if chat_approvals.state(chat, question_id) == chat_approvals.ANSWERED:
            raise HTTPException(409, ctx.t["ag_already_answered"])
        raise HTTPException(404, ctx.t["ag_expired"])
    return JSONResponse({"ok": True})


@router.get("/approvals/{chat_id}/{permission_id}")
async def approval_open(chat_id: str, permission_id: str, agent: str = "", thread: str = "",
                        ctx: AppContext = CTX):
    """A link in "Needs attention" (GN-83): checked again when it is opened.

    Still pending: the conversation, where the question waits with its buttons.
    Otherwise the same thread with a notice saying it was already answered or
    expired. `agent` and `thread` are only used once the conversation is gone;
    a live one is trusted over them.
    """
    chat = ctx.agent_chats.get(chat_id)
    status = chat_approvals.state(chat, permission_id)
    if chat is not None:
        agent, thread = chat.agent, str(getattr(chat, "_thread_id", "") or "")
    href = chat_approvals.thread_href(agent, thread[:100]) if agent in CHAT_AGENTS else "/chat?"
    if status != chat_approvals.PENDING:
        href += ("" if href.endswith("?") else "&") + "approval=" + status
    return RedirectResponse(href.rstrip("?"), status_code=303)


@router.post("/api/agents/{chat_id}/cancel")
async def agents_cancel(request: Request, chat_id: str, workers: bool = False, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    await stop_turn(ctx, chat)
    # AO-08: "Also cancel N workers" stops the conversation's unfinished workers too.
    tid = getattr(chat, "_thread_id", "")
    await stop_for_others(ctx, tid)
    cancelled = await workers_routes.cancel_workers(ctx, tid) if workers and tid else 0
    return JSONResponse({"ok": True, "queue": chat.queue_state(), "workers_cancelled": cancelled})


async def stop_turn(ctx: AppContext, chat: Any) -> None:
    """End the turn. It also holds the queue: messages written for a turn that was stopped wait for the owner."""
    await asyncio.to_thread(chat.user_stop)
    await asyncio.to_thread(_sync_agent_thread, ctx, chat, force_partial=True)


async def stop_for_others(ctx: AppContext, thread_id: str) -> None:
    """HX-78: his Stop holds for other agents too, here and in what this conversation had started through Huo."""
    if not thread_id:
        return
    for tid in [thread_id, *await asyncio.to_thread(outside.children, ctx.settings.data_dir, thread_id)]:
        await asyncio.to_thread(ctx.chat_history.stop, tid)
        chat = ctx.agent_chats.for_thread(tid) if tid != thread_id else None
        if chat is not None and (chat.busy or chat.queue):
            await stop_turn(ctx, chat)


@router.post("/api/agents/{chat_id}/settings")
async def agents_settings(request: Request, chat_id: str, ctx: AppContext = CTX):
    """Change the model or reasoning effort between turns (GN-46). The same checks
    as at the start; the agent is asked to switch and says what is now in force."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    body = await _json_body(request)
    model = str(body.get("model") or chat.model)
    effort = str(body.get("effort") or chat.effort)
    if effort not in EFFORTS:
        raise HTTPException(400, "Unknown reasoning effort")
    if model != chat.model:
        await _check_model(ctx, chat.agent, model)
        if chat.mode == "full":
            await _check_full_model(ctx, chat.agent, model)
    try:
        result = await asyncio.to_thread(chat.change_settings, model, effort)
    except SettingsError as exc:
        status = 502 if exc.key == "ag_settings_failed" else 409
        raise _agent_error(ctx, exc, status) from exc
    if getattr(chat, "fast", False) and not (await asyncio.to_thread(ctx.catalog_fn, chat.agent)).get(chat.model, {}).get("fast"):
        await _change_speed(ctx, chat, False)       # HX-74: the new model has one speed only
    tid = getattr(chat, "_thread_id", "")
    if result["changed"] and tid:
        # A conversation that is reopened or resumed starts with what is in force now.
        await asyncio.to_thread(ctx.chat_history.update_settings, tid, chat.model, chat.effort)
        await asyncio.to_thread(_sync_agent_thread, ctx, chat)
    return JSONResponse(_chat_payload(chat))


async def _change_speed(ctx: AppContext, chat: Any, fast: bool) -> None:
    try:
        await asyncio.to_thread(chat.change_speed, fast)
    except SettingsError as exc:
        raise _agent_error(ctx, exc, 502 if exc.key == "ag_settings_failed" else 409) from exc


@router.post("/api/agents/{chat_id}/speed")
async def agents_speed(request: Request, chat_id: str, ctx: AppContext = CTX):
    """HX-74: answer sooner for more, or as usual, from the next message of this conversation on."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    fast = (await _json_body(request)).get("fast") is True
    if chat.agent not in ("claude-code", "codex") or fast and not (
            await asyncio.to_thread(ctx.catalog_fn, chat.agent)).get(chat.model, {}).get("fast"):
        raise HTTPException(400, ctx.t["agm_err_fast"])
    await _change_speed(ctx, chat, fast)
    return JSONResponse(_chat_payload(chat))


@router.post("/api/agents/{chat_id}/mode")
async def agents_mode(request: Request, chat_id: str, ctx: AppContext = CTX):
    """Switch between Confirm and All permissions between turns (GN-46).

    The agent runs on this computer in one and in its container in the other, so a
    session cannot follow: a new one starts in the other mode and gets the saved
    conversation with the next message. It is started before the old one is closed,
    so a failure leaves the conversation as it was.

    The same goes for the "Open web" switch of Confirm and All permissions (GN-193,
    GN-200, `open_web`): a running container cannot change its network, so a new
    one starts with the other one. A mode change keeps the switch as it was.
    """
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    body = await _json_body(request)
    mode = str(body.get("mode") or "")
    if mode not in MODES:
        raise HTTPException(400, "Unknown permission mode")
    was_open = bool(getattr(chat, "open_web", False))
    open_web = body.get("open_web", was_open) is True
    folder_key, folder_label = getattr(chat, "_notes_folder", ("", chat.folder_label))
    folders = {f["key"]: f for f in await asyncio.to_thread(ctx.chat_folders)}
    work_folder = (folders.get(folder_key) or {}).get("kind") == "folder"
    # In a work folder Confirm stays on this computer (GN-144 answer 4).
    mode = ctx.agent_chats.resolve_mode(chat.agent, mode, work_folder=work_folder)
    open_web = open_web and mode in WEB_SWITCH_MODES
    if mode == chat.mode and open_web == was_open:
        return JSONResponse(_chat_payload(chat))
    if chat.busy or chat.queue_state()["items"]:
        raise _agent_error(ctx, SettingsError("ag_settings_busy"))
    local_models: list[dict] | None = None
    if mode == "full":
        # The same checks as at the start: model, container, folder.
        local_models = await _check_full_model(ctx, chat.agent, chat.model, setup=True)
        if work_folder:
            raise HTTPException(403, ctx.t["ag_full_folder"])
    confirm_models = await _check_confirm_container(ctx, chat.agent, mode, chat.model)
    if confirm_models is not None:
        local_models = confirm_models
    tid = getattr(chat, "_thread_id", "")
    await asyncio.to_thread(_sync_agent_thread, ctx, chat, force_partial=True)
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, tid) if tid else None
    try:
        new = await asyncio.to_thread(
            ctx.agent_chats.create, chat.folder, folder_label, chat.model, chat.effort, mode,
            chat.agent, local_models=local_models, folder_key=folder_key, open_web=open_web,
            earlier=chat_files.folders_of((thread or {}).get("messages") or []),
        )
    except ChatError as exc:
        raise _agent_error(ctx, exc, _start_status(exc)) from exc
    await asyncio.to_thread(ctx.agent_chats.close, chat.id)
    if tid:
        _attach_thread(new, tid)
        await asyncio.to_thread(_set_asks, ctx, new, thread, "")
        if hasattr(new, "restore_plan") and thread:
            new.restore_plan(thread.get("plan"))
    # The next message carries the notes and the step format again, as a first message
    # does, and the conversation so far.
    new._notes_folder = (folder_key, folder_label)
    new._notes_sent = False
    # Before his first message there is nothing said yet: what that message was going to
    # carry (another agent's chat, a reviewed handoff) still goes with it.
    whole = _whole_for(new)
    new._carry = await asyncio.to_thread(
        chat_handover.transcript, (thread or {}).get("messages") or [], chat_handover.place(chat.mode, was_open),
        chat_handover.place(mode, open_web), _handover_room(ctx), whole)
    if not new._carry:
        new._carry = getattr(chat, "_carry", "")
        if whole is not None and getattr(chat, "_carry_whole", ""):
            new._carry = new._carry.replace(seen_path(chat, chat.upload_dir / chat_handover.WHOLE_NAME), whole(chat._carry_whole))
    if mode != chat.mode:
        new.emit("mode", before=chat.mode, mode=mode)
    if bool(getattr(new, "open_web", False)) != was_open:
        new.emit("open_web", on=bool(getattr(new, "open_web", False)))
    if tid:
        await asyncio.to_thread(ctx.chat_history.update_mode, tid, mode, str(getattr(new, "session_id", "") or ""))
        await asyncio.to_thread(_sync_agent_thread, ctx, new)
    return JSONResponse(_chat_payload(new))


@router.post("/api/agents/{chat_id}/go-on")
async def agents_go_on(request: Request, chat_id: str, ctx: AppContext = CTX):
    """HX-76: "Go on" in the line of a turn that a restart cut and Huo did not take up by itself."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    tid = getattr(chat, "_thread_id", "")
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, tid) if tid else None
    last = (thread or {}).get("messages") or []
    if not last or last[-1].get("meta") != CUT:
        raise HTTPException(409, ctx.t["kept_err_gone"])
    with writing(chat):
        try:
            outcome = chat.submit(AFTER_RESTART, note=thread.get("title") or "", flags={"after": "restart"})
        except (ChatError, QueueError) as exc:
            raise _agent_error(ctx, exc) from exc
        if outcome == "started":
            await asyncio.to_thread(_sync_agent_thread, ctx, chat)
            await asyncio.to_thread(ctx.chat_history.append_message, tid, "system", "restart", meta=WENT_ON)
            await asyncio.to_thread(ctx.chat_history.set_failed, tid, False)
    return JSONResponse(_chat_payload(chat), status_code=202)


@router.post("/api/agents/{chat_id}/restart")
async def agents_restart(request: Request, chat_id: str, ctx: AppContext = CTX):
    """HX-76: end the agent's program. The conversation, its session and what waits in it stay: the next
    message starts it again. For one that got stuck, or to read its settings anew."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    await asyncio.to_thread(_sync_agent_thread, ctx, chat, force_partial=True)
    await asyncio.to_thread(ctx.agent_chats.close, chat_id)
    return JSONResponse({"ok": True})


@router.post("/api/agents/{chat_id}/compact")
async def agents_compact(request: Request, chat_id: str, ctx: AppContext = CTX):
    """The owner's "Compact and continue": the agent summarises its own context and
    the conversation goes on in the same session. Never called without that click."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    try:
        await asyncio.to_thread(chat.compact)
    except CompactError as exc:
        raise _agent_error(ctx, exc) from exc
    return JSONResponse(_chat_payload(chat), status_code=202)


@router.post("/api/agents/{chat_id}/goal/stop")
async def agents_goal_stop(request: Request, chat_id: str, ctx: AppContext = CTX):
    """End the goal: nothing automatic is sent any more. The turn that is running goes on."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    await asyncio.to_thread(chat.clear_goal)
    await asyncio.to_thread(_sync_agent_thread, ctx, chat)
    return JSONResponse(_chat_payload(chat))


@router.post("/api/agents/threads/{thread_id}/goal/stop")
async def thread_goal_stop(request: Request, thread_id: str, ctx: AppContext = CTX):
    """HX-92: he wants no more of a goal whose agent is closed."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = ctx.agent_chats.for_thread(thread_id)
    if chat is not None:                                  # he opened it again somewhere else
        return await agents_goal_stop(request, chat.id, ctx)
    await asyncio.to_thread(ctx.chat_history.set_goal, thread_id, "")
    return JSONResponse({"goal": None})


@router.post("/api/agents/{chat_id}/goal/{action}")
async def agents_goal_pause(request: Request, chat_id: str, action: Literal["pause", "resume"], ctx: AppContext = CTX):
    """HX-92: leave the goal for later, or go on with it."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    if action == "resume" and (chat.goal or {}).get("check") and chat.goal_check is None:      # its agent started again since
        chat.goal_check = goal_check.runner(ctx.task_checks, ctx.settings.data_dir, chat._notes_folder[0], chat.folder)
        chat.goal_files = lambda folder=chat.folder: goal_check.fingerprint(folder)
    try:
        if action == "pause":
            await asyncio.to_thread(chat.pause_goal)
        else:
            # Its agent may have started again since, and know nothing: the message takes what his would.
            first, mark = not getattr(chat, "_notes_sent", True), "\0"
            around, pieces, carried = await _with_start(ctx, chat, mark, chat_given.Choice())
            if await asyncio.to_thread(chat.resume_goal, lambda text: around.replace(mark, text), carried):
                await _start_went(ctx, chat, first, pieces)
    except (GoalError, ChatError) as exc:
        raise _agent_error(ctx, exc) from exc
    await asyncio.to_thread(_sync_agent_thread, ctx, chat)
    return JSONResponse(_chat_payload(chat))


@router.post("/api/agents/{chat_id}/queue/{item_id}/{action}")
async def agents_queue(request: Request, chat_id: str, item_id: str, action: str, ctx: AppContext = CTX):
    """Act on one message waiting in the queue: `send` it now or `remove` it.

    `remove` returns the text, so the page can put it back in the composer to edit.
    """
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    if action not in ("send", "remove"):
        raise HTTPException(404, "Unknown queue action.")
    try:
        if action == "send":
            result = {"outcome": await asyncio.to_thread(chat.queue_send_now, item_id)}
        else:
            item = await asyncio.to_thread(chat.queue_remove, item_id)
            result = {"outcome": "removed", "text": item["note"], "attachments": item["attachments"]}
    except (ChatError, QueueError) as exc:
        raise _agent_error(ctx, exc) from exc
    return JSONResponse({**_chat_payload(chat), **result})


@router.post("/api/agents/{chat_id}/aside")
async def agents_aside(request: Request, chat_id: str, ctx: AppContext = CTX):
    """GN-164: "Ask aside": a read-only, throwaway fork of this conversation's session for a
    quick question, even while a turn runs. It is never saved: closing it deletes it."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    main = _get_chat(ctx, chat_id)
    try:
        session = chat_fork.check_aside(main)
    except ForkError as exc:
        raise _agent_error(ctx, exc, 400) from exc
    try:
        aside = await asyncio.to_thread(
            ctx.agent_chats.create, main.folder, main.folder_label, main.model, main.effort, main.mode,
            main.agent, folder_key=main.folder_key, resume_id=session, aside=True,
        )
    except ChatError as exc:
        status = 403 if exc.key in _MODE_REFUSALS else (502 if exc.key == "ag_err_start" else 409)
        raise _agent_error(ctx, exc, status) from exc
    aside._notes_sent = True        # the owner's notes went with the main conversation
    aside._aside_of = main.id
    return JSONResponse({**_chat_payload(aside), "aside_of": main.id}, status_code=201)


@router.post("/api/agents/{chat_id}/close")
async def agents_close(request: Request, chat_id: str, ctx: AppContext = CTX):
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    chat = _get_chat(ctx, chat_id)
    await asyncio.to_thread(_sync_agent_thread, ctx, chat, force_partial=True)
    await asyncio.to_thread(ctx.agent_chats.close, chat_id)
    # HX-54: what went with its messages stays with the saved conversation.
    await asyncio.to_thread(chat_files.forget, ctx.settings.data_dir, [chat.id])
    # Its side questions (GN-164) end with it.
    for other in ctx.agent_chats.open_chats():
        if getattr(other, "_aside_of", "") == chat_id:
            await asyncio.to_thread(ctx.agent_chats.close, other.id)
            await asyncio.to_thread(chat_files.forget, ctx.settings.data_dir, [other.id])
    return JSONResponse({"ok": True})


@router.post("/api/chat/{model_id}")
async def chat_api(request: Request, model_id: str, ctx: AppContext = CTX):
    """Relay a chat to a local model and stream its answer back (server-sent
    events), so the chat works from any device that can open Baton."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        payload = chat_payload(await request.json())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        port = await asyncio.to_thread(ctx.models.chat_port, model_id)
    except ModelError as exc:
        raise HTTPException(404 if exc.key == "m_err_unknown" else 409, exc.text(ctx.t)) from exc
    # No read timeout: a long answer can take minutes. Closing the browser's
    # request (Stop) closes this stream, and llama-server stops generating.
    client = httpx.AsyncClient(timeout=httpx.Timeout(None, connect=5.0))
    try:
        upstream = await client.send(client.build_request(
            "POST", f"http://127.0.0.1:{port}/v1/chat/completions", json=payload), stream=True)
    except httpx.HTTPError as exc:
        await client.aclose()
        raise HTTPException(502, f"The model did not answer: {exc}") from exc

    async def relay():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(relay(), status_code=upstream.status_code, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/api/chat/{model_id}/harness")
async def chat_harness_api(request: Request, model_id: str, ctx: AppContext = CTX):
    """Run an opt-in tool-calling harness turn against a local llama-server model.

    Streams reasoning, answer text, tool calls, and interactive Allow/Deny
    permission requests over SSE. Workspace tools are enabled only when `folder`
    matches an allowlisted key from `ctx.chat_folders()`.
    """
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    try:
        payload = chat_payload(body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        port, model_name, abliterated = await asyncio.to_thread(ctx.models.chat_model_info, model_id)
    except ModelError as exc:
        raise HTTPException(404 if exc.key == "m_err_unknown" else 409, exc.text(ctx.t)) from exc

    folder_key = str(body.get("folder") or "").strip()
    workspace: Path | None = None
    folder_label = ""
    full_access = False
    if folder_key:
        folders = {f["key"]: f for f in await asyncio.to_thread(ctx.chat_folders)}
        folder = folders.get(folder_key)
        if folder is None:
            raise HTTPException(400, ctx.t["ag_err_folder"])
        path = folder["path"]
        if folder["key"] == "scratch":
            path.mkdir(parents=True, exist_ok=True)
        workspace = Path(os.path.realpath(path))
        folder_label = folder["label"]
        # Only the local AI's own folder, from the server's list: never the page's say-so.
        full_access = folder.get("kind") == "local-ai"

    try:
        run = ctx.local_harness.create(
            model_id=model_id,
            model_name=model_name,
            abliterated=abliterated,
            workspace=workspace,
            folder_label=folder_label,
            # The plan the page shows, so the model can keep it true (it starts each turn without it).
            plan=normalize_plan(body.get("plan")),
            full_access=full_access,
            open_web=full_access and body.get("open_web") is True,
        )
    except ToolError as exc:
        raise HTTPException(429, str(exc)) from exc

    stream = run_harness_stream(
        port=port,
        payload=payload,
        run=run,
        manager=ctx.local_harness,
        is_disconnected=request.is_disconnected,
        # See the loop (CH-12): each round described as it happens, Baton's secrets masked.
        trace=body.get("trace") is True,
        secrets=secret_values(ctx.settings) if body.get("trace") is True else (),
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/chat-harness/{run_id}/permission")
async def chat_harness_permission(request: Request, run_id: str, ctx: AppContext = CTX):
    """Allow or deny one pending tool permission for a local harness run (one-shot)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    run = ctx.local_harness.get(run_id)
    if run is None:
        raise HTTPException(404, ctx.t["ag_expired"])
    body = await _json_body(request)
    allow = body.get("allow")
    if not isinstance(allow, bool):
        raise HTTPException(400, "allow must be true or false")
    if not await asyncio.to_thread(run.answer, str(body.get("id") or ""), allow):
        raise HTTPException(404, ctx.t["ag_expired"])
    return JSONResponse({"ok": True})


@router.post("/api/chat-harness/{run_id}/step")
async def chat_harness_step(request: Request, run_id: str, ctx: AppContext = CTX):
    """Done or Skip on a step a local model handed the owner (CH-06). Nothing runs."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    run = ctx.local_harness.get(run_id)
    if run is None:
        raise HTTPException(404, ctx.t["ag_expired"])
    body = await _json_body(request)
    outcome = body.get("outcome")
    if outcome not in chat_steps.OUTCOMES:
        raise HTTPException(400, "outcome must be done or skipped")
    if not await asyncio.to_thread(run.answer_step, str(body.get("id") or ""), outcome):
        raise HTTPException(404, ctx.t["ag_expired"])
    return JSONResponse({"ok": True})


QUEUE_ITEM_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


@router.post("/api/chat-harness/{run_id}/steer")
async def chat_harness_steer(request: Request, run_id: str, ctx: AppContext = CTX):
    """"Send now" while a local model works (CH-13): the running loop reads the
    message before it next asks the model. 409 once the turn is over: the page
    then sends it as the next message."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    item_id, text = body.get("id"), body.get("text")
    if not isinstance(item_id, str) or not QUEUE_ITEM_ID.match(item_id):
        raise HTTPException(400, "id is required")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_PROMPT_CHARS:
        raise HTTPException(400, f"Write a message of up to {MAX_PROMPT_CHARS} characters.")
    run = ctx.local_harness.get(run_id)
    if run is None or not run.steer(item_id, text.strip()):
        raise HTTPException(409, ctx.t["lh_steer_late"])
    return JSONResponse({"ok": True}, status_code=202)


@router.post("/api/chat-harness/{run_id}/cancel")
async def chat_harness_cancel(request: Request, run_id: str, ctx: AppContext = CTX):
    """Cancel an active local harness run (unblocks permissions and stops any command)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    run = ctx.local_harness.get(run_id)
    if run is not None:
        await asyncio.to_thread(run.cancel)
    return JSONResponse({"ok": True})

