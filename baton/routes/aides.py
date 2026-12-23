"""HX-108: the page of his helpers (`baton/aides.py`, docs/helpers.md).

`static/aides.js` draws it from what these addresses say. Every change needs the page's token. The agent, the model and the
project of a helper are looked at when it is saved, with the same rules as a scheduled message. What it does by itself (HX-109)
is one: this page writes it with less to choose, and Tasks > Scheduled shows it with the others. What it proposes when it looks
around (HX-110, `looks.py`) waits here for him: a proposal starts nothing by itself.
"""

from __future__ import annotations

import asyncio
import textwrap
import time
from dataclasses import replace
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from .. import aide_looks, aide_starts, aides, recurring as rc, recurring_when as when
from ..agent_chat import CHAT_AGENTS, EFFORTS
from ..agents import AGENTS
from ..aides import Aide, AideError
from ..chat_history import MAX_LISTED
from ..chat_notes import MAX_NOTE_CHARS, NoteError
from ..prompt_links import chat_href
from ..task_models import readable_model_name
from ..task_store import UpdateInProgress
from . import chat as chats
from . import looks
from . import recurring as scheduled
from .deps import CTX, AppContext
from .flows import asks_words, usable_agents
from .notes import _note_error
from .pulls import private, sent, usual_agent
from .tasks import Refused

router = APIRouter()
PAGE, API = "/helpers", "/api/aides"
SHOWN = 12              # of those that are done; the rest are a number, and in the list of conversations
BY_HAND = 7             # "Now" of a week, over the times he chose: that number is the most of a week
OPENS = set(rc.WAKES)


def refusal(ctx: AppContext, exc: AideError) -> HTTPException:
    return HTTPException(exc.status, ctx.t["hp_err_" + exc.key].format(n=aides.MOST, name=aides.MAX_NAME, job=aides.MAX_JOB, some=aides.MOST_SKILLS, skill=aides.MAX_SKILL, skills=aides.MAX_SKILLS))


def _view(ctx: AppContext, aide: Aide, labels: dict[str, str], asks: dict[str, str]) -> dict[str, Any]:
    return aide.view() | {"agent_name": AGENTS.get(aide.agent, aide.agent), "model_name": readable_model_name(aide.model) if aide.model else "",
                          "effort_name": (ctx.t.get("chat_effort_" + aide.effort) or ctx.t.get("ag_effort_" + aide.effort, aide.effort)) if aide.effort else "",
                          "folder": labels.get(aide.folder_key, aide.folder_key.split("/")[-1]), "gone": aide.folder_key not in labels, "asks_name": asks.get(aide.asks, ""),
                          "href": f"/chat?aide={aide.id}"}


def _row(thread: dict[str, Any], now: float) -> dict[str, Any]:
    keys = ("id", "agent", "title", "state", "waits", "since", "updated_at", "answered_at", "folder_label", "pull")
    return {k: thread.get(k) for k in keys} | {"stands": aides.stands(thread, now), "away": thread["snoozed_until"] if thread["snoozed_until"] > now else 0,
                                              "href": f"/chat?agent={quote(thread['agent'])}&thread={quote(thread['id'])}"}


def _memory(ctx: AppContext, aide: Aide) -> dict[str, Any]:
    note = ctx.notes.read(aide.scope)
    return {"text": note.text.strip(), "sha256": note.sha256, "accepted": note.accepted, "path": str(ctx.notes.path(aide.scope)), "most": MAX_NOTE_CHARS}


def _times(ctx: AppContext, aide: Aide) -> list[dict[str, Any]]:
    """What it does by itself, as the page of Scheduled says it."""
    svc = ctx.recurring
    if svc is None:
        return []
    rows = scheduled._rows(ctx, svc, svc.of_aide(aide.id), svc.zone(), svc.clock())
    return [{"id": x.id, "title": x.title, "text": x.details, "on": x.enabled, "starts": x.opened or rc.DAYS, "days": x.weekdays, "at": x.at.split(" "), "cap": x.weekly_cap,
             "look": x.look, "when": r["when"], "next": r["next"], "bad": r["bad"], "held": r["busy"] or r["week"] >= x.weekly_cap,
             # What went well is in its work already.
             "last": r["last"] if r["bad"] or x.note_kind not in ("", rc.QUEUED, rc.SENDING) else ""} for r in rows for x in [r["tpl"]]]


def _proposed(ctx: AppContext, aide: Aide) -> dict[str, Any]:
    """HX-110: what it proposes, what he dismissed, and how its last look went."""
    kept, look = aide_looks.every(ctx.settings.data_dir, aide.id), ctx.looks.now.get(aide.id)
    return {"open": [p.view() for p in kept if p.state == aide_looks.OPEN], "dismissed": [{"id": p.id, "title": p.title} for p in kept if p.state == aide_looks.DISMISSED],
            "since": look.since if look else 0, "at": aide.looked_at, "wrong": ctx.t.get(aide.look_note, aide.look_note), "can": aide.agent in aide_looks.READERS}


def _all(ctx: AppContext, one: str = "") -> dict[str, Any]:
    """His helpers with how each one stands, and all of `one`."""
    ctx.looks.settle()
    now, own = time.time(), aides.every(ctx.settings.data_dir)
    if not own:
        return {"aides": [], "one": None}
    asks, labels = asks_words(ctx), {f["key"]: f["label"] for f in scheduled._folders(ctx)}
    threads: dict[str, list[dict[str, Any]]] = {a.id: [] for a in own}
    for thread in chats._list_threads(ctx, limit=MAX_LISTED, snoozed=None, done=None, aided=True):
        threads.setdefault(thread["aide_id"], []).append(thread)
    waits = aide_looks.counts(ctx.settings.data_dir)
    out: dict[str, Any] = {"aides": [_view(ctx, a, labels, asks) | aides.count(threads[a.id], now) | {"proposed": waits.get(a.id, 0), "looking": a.id in ctx.looks.now} for a in own],
                           "one": None}
    if aide := next((a for a in own if a.id == one), None):
        rows = [_row(t, now) for t in threads[aide.id]]
        rows.sort(key=lambda r: -r["updated_at"])
        ended = [r for r in rows if r["stands"] == aides.DONE]
        out["one"] = {"id": aide.id, "work": [*(r for r in rows if r["stands"] != aides.DONE), *ended[:SHOWN]], "more": max(0, len(ended) - SHOWN), "memory": _memory(ctx, aide),
                      "times": _times(ctx, aide), "proposals": _proposed(ctx, aide)}
    return out


def _texts(ctx: AppContext) -> dict[str, str]:
    """The words of the page, and of its tab in the panel of the chat (HX-112)."""
    return ({k[3:]: v for k, v in ctx.t.items() if k.startswith("hp_")} | {k[5:]: v for k, v in ctx.t.items() if k.startswith(("chat_waits_", "chat_pull_"))}
            | {k[3:]: ctx.t[k] for k in ("rt_days", "rt_time", "rt_more_times", "rt_less_time", "rt_run_now", "rt_turn_on", "rt_turn_off", "rt_cap", *(f"rt_day_{d}" for d in range(7)))})


def _ask(ctx: AppContext) -> str:
    """HX-120: a new conversation with the agent he starts them with, and the question in the box."""
    his = ctx.agent_prefs["chat"].get("agent", "")
    return chat_href(ctx.t["hp_c_ask_text"], agent=his if his in CHAT_AGENTS else usual_agent(ctx))


@router.get(PAGE, response_class=HTMLResponse)
async def aides_page(request: Request, id: str = "", ctx: AppContext = CTX):
    return ctx.page(request, "aides.html", "helpers", first=await asyncio.to_thread(_all, ctx, id), ask=await asyncio.to_thread(_ask, ctx), icons=aides.FACES, starts=aide_starts.every(ctx.lang), most={"name": aides.MAX_NAME, "job": aides.MAX_JOB, "skill_name": aides.MAX_SKILL_NAME, "skill": aides.MAX_SKILL, "skills": aides.MOST_SKILLS, "all": aides.MAX_SKILLS},
                    texts=_texts(ctx))


@router.get(API)
async def aides_all(id: str = "", words: bool = False, ctx: AppContext = CTX):
    return private(await asyncio.to_thread(_all, ctx, id) | ({"texts": _texts(ctx)} if words else {}))


@router.get(API + "/options")
async def aides_options(ctx: AppContext = CTX):
    """What the form offers: the projects, and the agents with their models. `usual`: the agent a new one begins with (HX-111)."""
    folders, agents = await asyncio.gather(asyncio.to_thread(scheduled._folders, ctx), usable_agents(ctx))
    efforts = {e: ctx.t.get("chat_effort_" + e) or ctx.t.get("ag_effort_" + e, e) for e in EFFORTS}
    his = [ctx.agent_prefs["chat"].get("agent", ""), await asyncio.to_thread(usual_agent, ctx)]
    usual = next((a for a in his if a in {one["id"] for one in agents}), "")
    return private({"projects": folders, "agents": agents, "usual": usual, "asks": asks_words(ctx), "efforts": efforts, "names": {m: readable_model_name(m) for a in agents for m in a["models"]}})


@router.post(API)
async def aides_save(request: Request, ctx: AppContext = CTX):
    """{id, name, icon, job, skills, folder, agent, model, effort, asks}: a new one without `id`. Saving starts nothing."""
    body = await sent(request, ctx)
    text = lambda key: str(body.get(key) or "")  # noqa: E731
    try:
        fields = aides.said(body)
        _, agent, model, effort, folder = await scheduled._conversation(ctx, "", text("folder"), text("agent"), text("model"), text("effort"), text("model"), text("asks") or "each")
        aide_id = await asyncio.to_thread(aides.save, ctx.settings.data_dir, fields | {"agent": agent, "model": model, "effort": effort, "folder_key": folder, "asks": text("asks") or "each"}, text("id"))
    except AideError as exc:
        raise refusal(ctx, exc) from exc
    except Refused as exc:
        raise HTTPException(400, ctx.t.get(str(exc), str(exc))) from exc
    return private({"id": aide_id} | await asyncio.to_thread(_all, ctx, aide_id))


@router.post(API + "/{aide_id}/memory")
async def aides_memory(request: Request, aide_id: str, ctx: AppContext = CTX):
    """{text, was}: what it remembers, as he leaves it. `was`: the file he read; if it is another one by now, nothing is written over it."""
    body = await sent(request, ctx)

    def write() -> dict[str, Any]:
        aide = aides.get(ctx.settings.data_dir, aide_id)
        if aide is None:
            raise AideError("gone", 404)
        if ctx.notes.read(aide.scope).sha256 != str(body.get("was") or ""):
            raise AideError("moved", 409)
        ctx.notes.save(aide.scope, body.get("text"))
        return _memory(ctx, aide)
    try:
        return private({"memory": await asyncio.to_thread(write)})
    except AideError as exc:
        raise refusal(ctx, exc) from exc
    except NoteError as exc:
        raise HTTPException(400, _note_error(ctx, exc)) from exc


def by_itself(ctx: AppContext, aide: Aide, body: dict[str, Any], was: rc.Template | None = None) -> rc.Template:
    """The row of Scheduled for {id, text, look, starts, days, at, cap}. Who does it and how free are the helper's."""
    some, starts = lambda key: [str(x) for x in body[key]] if isinstance(body.get(key), list) else [], body.get("starts")
    if starts in OPENS and not aide.repo:
        raise AideError("repo")
    words, look = str(body.get("text") or "").replace("\r\n", "\n").strip(), body.get("look") is True
    if look and (starts in OPENS or aide.agent not in aide_looks.READERS):
        raise AideError("asked" if starts in OPENS else "reader")
    first = textwrap.shorten(words.split("\n")[0], 60, placeholder="…") or ctx.t["hp_t_look"] * look
    one = rc.Template(id=was.id if was else rc.new_template_id(), title=first or "?", details=words, repo=aide.repo if starts in OPENS else "", base="", agent=aide.agent, model=aide.model,
                      effort=aide.effort, folder=aide.folder_key, asks=aide.asks, aide_id=aide.id, look=look, kind=rc.CHAT, enabled=was.enabled if was else True,
                      **({"timing": rc.OPENED, "opened": starts, "weekly_cap": rc.parse_cap(str(body.get("cap") or ""), rc.MAX_CHAT_CAP)} if starts in OPENS else
                         {"weekdays": rc.parse_weekdays(some("days")), "at": when.parse_times(some("at"))}))
    return one if starts in OPENS else replace(one, weekly_cap=when.a_week(one) + BY_HAND)


def refusal_of_time(ctx: AppContext, exc: ValueError) -> HTTPException:
    return HTTPException(400, ctx.t.get(str(exc), str(exc) if isinstance(exc, rc.Refused) else ctx.t["rt_invalid"]))


@router.post(API + "/{aide_id}/times")
async def aides_time(request: Request, aide_id: str, ctx: AppContext = CTX):
    """HX-109. {id, text, look, starts, days, at, cap}: what it does by itself, and when. `starts`: "days", or what happens in
    its repository (`recurring.WAKES`). `look` (HX-110): it looks around and proposes, and `text` is what to look at, or nothing. Who does it and how free are the helper's, so they are not asked here."""
    body = await sent(request, ctx)
    svc = scheduled._service(ctx)

    def save() -> None:
        aide, which = aides.get(ctx.settings.data_dir, aide_id), str(body.get("id") or "")
        was = svc.get(which) if which else None
        if aide is None or which and (was is None or was.aide_id != aide_id):
            raise AideError("gone" if aide is None else "time", 404)
        svc.save(by_itself(ctx, aide, body, was))
    try:
        await asyncio.to_thread(save)
    except AideError as exc:
        raise refusal(ctx, exc) from exc
    except ValueError as exc:
        raise refusal_of_time(ctx, exc) from exc
    return private(await asyncio.to_thread(_all, ctx, aide_id))


@router.post(API + "/{aide_id}/times/{which}")
async def aides_time_do(request: Request, aide_id: str, which: str, ctx: AppContext = CTX):
    """{do}: "on", "off", "run" (now) or "delete"."""
    body = await sent(request, ctx)
    svc, do = scheduled._service(ctx), body.get("do")

    def act() -> None:
        found = svc.get(which)
        if found is None or found.aide_id != aide_id:
            raise AideError("time", 404)
        if do in ("on", "off"):
            svc.set_enabled(which, do == "on")
        elif do == "run":
            svc.run_now(which)
        elif do == "delete":
            svc.delete(which)
        else:
            raise AideError("asked")
    try:
        await asyncio.to_thread(act)
    except AideError as exc:
        raise refusal(ctx, exc) from exc
    except UpdateInProgress as exc:
        raise HTTPException(409, ctx.t["rt_run_updating"]) from exc
    except ValueError as exc:
        raise refusal_of_time(ctx, exc) from exc
    return private(await asyncio.to_thread(_all, ctx, aide_id))


@router.post(API + "/{aide_id}/look")
async def aides_look(request: Request, aide_id: str, ctx: AppContext = CTX):
    """HX-110. {do, here}: "now", or "stop" the one that is going. `here`: on this computer, not in its container."""
    body = await sent(request, ctx)
    try:
        if body.get("do") == "stop":
            await asyncio.to_thread(ctx.looks.drop, aide_id)
        elif body.get("do") == "now":
            await looks.begin(ctx, aide_id, here=body.get("here") is True)
        else:
            raise AideError("asked")
    except AideError as exc:
        raise refusal(ctx, exc) from exc
    return private(await asyncio.to_thread(_all, ctx, aide_id))


@router.post(API + "/{aide_id}/proposals/{which}")
async def aides_proposal(request: Request, aide_id: str, which: str, ctx: AppContext = CTX):
    """HX-110. {do}: "dismiss", or "back" to take that back. One is started by the first message of its conversation (`open_chat`)."""
    state = {"dismiss": aide_looks.DISMISSED, "back": aide_looks.OPEN}.get((await sent(request, ctx)).get("do"))
    try:
        if state is None:
            raise AideError("asked")
        if not await asyncio.to_thread(aide_looks.decide, ctx.settings.data_dir, aide_id, which, state):
            raise AideError("time", 404)
    except AideError as exc:
        raise refusal(ctx, exc) from exc
    return private(await asyncio.to_thread(_all, ctx, aide_id))


@router.post(API + "/{aide_id}/delete")
async def aides_delete(request: Request, aide_id: str, ctx: AppContext = CTX):
    """It goes with what it remembers and what it did by itself; its conversations stay in the list."""
    await sent(request, ctx)

    def drop() -> None:
        for one in ctx.recurring.of_aide(aide_id) if ctx.recurring is not None else []:
            ctx.recurring.delete(one.id)
        ctx.looks.drop(aide_id)
        aides.drop(ctx.settings.data_dir, ctx.notes, aide_id)
    try:
        await asyncio.to_thread(drop)
    except AideError as exc:
        raise refusal(ctx, exc) from exc
    return private(await asyncio.to_thread(_all, ctx))
