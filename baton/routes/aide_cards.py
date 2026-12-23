"""HX-120: the helpers an agent recommends in the chat (`baton/aide_cards.py`, docs/helpers.md).

`brief` is what goes with his message when he asks for them. The page sends the block of the answer here to know what each card
says, and again, with the card he pressed, to create it: what is made comes from the text of the answer and from what he changed
on the card, with the same rules as the form of the page.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from collections.abc import Awaitable
from dataclasses import replace
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from .. import aide_cards as cards, aide_looks, aides
from ..agent_chat import CHAT_AGENTS
from ..agents import AGENTS
from ..aides import Aide, AideError
from ..github import Project
from . import aides as page
from . import recurring as scheduled
from .deps import CTX, AppContext
from .flows import asks_words
from .pulls import private, sent, usual_agent
from .tasks import Refused

_log = logging.getLogger(__name__)
router = APIRouter()
API = "/api/aide-cards"
PATIENCE = 6.0                  # seconds for what GitHub says; without it he is answered with what is known here
MONTH = 30 * 86400
_late: set[asyncio.Task[Any]] = set()


# ------------------------------------------------------------------ what goes with his message

async def _soon(name: str, work: Awaitable[Any]) -> Any:
    """What `work` finds, or None when it takes long or fails. What takes long goes on: the next time it is there."""
    task = asyncio.ensure_future(work)
    _late.add(task)
    task.add_done_callback(_late.discard)
    done, _ = await asyncio.wait({task}, timeout=PATIENCE)
    if not done:
        task.add_done_callback(lambda t: t.cancelled() or t.exception())        # it is asked, so that nobody complains later
        _log.info("Helpers are recommended without %s: it takes long", name)
        return None
    try:
        return task.result()
    except Exception as exc:
        _log.info("Helpers are recommended without %s (%s)", name, type(exc).__name__)
        return None


def _here(ctx: AppContext) -> tuple[list[dict[str, str]], Counter[str], list[tuple[Aide, int]]]:
    """His folders, how much he has used each one lately, and the helpers he has."""
    svc = ctx.recurring
    return scheduled._folders(ctx), Counter(ctx.chat_history.used(time.time() - MONTH)), [(a, sum(x.enabled for x in svc.of_aide(a.id)) if svc is not None else 0) for a in aides.every(ctx.settings.data_dir)]


def _facts(repo: str, project: Project | None, open_now: Counter[tuple[str, str]], more: bool) -> tuple[str, ...]:
    """What Huo knows of one: what its STATUS.md says, and how many things are open. Never the text of what is open."""
    out = []
    if project is not None:
        s = project.status
        out += [cards.said(s.summary, 160), f"{s.status}, {s.priority} priority", f"next: {cards.said(s.next_task, 110)}" if s.next_task else "", f"{s.tasks_left} tasks left" if s.tasks_left > 0 else "",
                f"{len(s.sections.blockers)} blockers" if s.sections.blockers else ""]
    key = repo.casefold()
    for what, name in (("pr", "pull requests open"), ("failed", "of them with failing checks"), ("issue", "issues open")):
        if n := open_now[key, what]:
            out.append(f"{'at least ' if more else ''}{n} {name}")
    return tuple(out)


async def brief(ctx: AppContext, agent: str) -> str:
    """What the agent gets under his words (`aide_cards.block`)."""
    (folders, talks, own), projects, pulls, issues = await asyncio.gather(
        asyncio.to_thread(_here, ctx), _soon("the projects", ctx.hub.load()), _soon("the pull requests", ctx.pulls.list("pr")), _soon("the issues", ctx.pulls.list("issue")))
    known: dict[str, Project] = {}
    for p in projects[0] if projects else ():
        if p.repo.casefold() not in known or p.path.casefold() == "status.md":          # the one of the whole repository, over one of a part
            known[p.repo.casefold()] = p
    open_now: Counter[tuple[str, str]] = Counter()
    for one in [*(pulls or {}).get("items", ()), *(issues or {}).get("items", ())]:
        open_now[one["repo"].casefold(), one["kind"]] += 1
        open_now[one["repo"].casefold(), "failed"] += one["kind"] == "pr" and one["checks"] == "failed"
    more = any((said or {}).get("next") for said in (pulls, issues))
    places = []
    for f in folders:
        repo = f["key"] if aides.is_repo(f["key"]) else ""
        places.append(cards.Place(f["key"], f["label"], ("on GitHub" if repo else "only on this computer", *_facts(repo, known.get(repo.casefold()) if repo else None, open_now, more)), talks[f["key"]]))
    return cards.block(places, own, reads=agent in aide_looks.READERS)


# ------------------------------------------------------------------ the cards

def _who(ctx: AppContext, thread: dict[str, str]) -> tuple[str, str]:
    """The agent that recommended it does it, with the model he usually has for it. OpenCode has none of its own, so it is that of the conversation."""
    agent = thread["agent"] if thread["agent"] in CHAT_AGENTS else usual_agent(ctx)
    return agent, thread["model"] if agent == thread["agent"] == "opencode" else ""


def _view(ctx: AppContext, card: cards.Card, labels: dict[str, str], agent: str, made: Aide | None) -> dict[str, Any]:
    plan = card.by_itself
    one = Aide(id="0" * 12, name=card.name, icon=card.icon, job=card.job, agent=agent, model="", effort="", folder_key=card.project or "-", asks="each", created_at=0)
    when = ""
    if plan and (plan["starts"] == "days" or one.repo):
        plan = _usable(ctx, plan, agent)
        when = scheduled.when_text(page.by_itself(ctx, one, plan), "UTC", ctx.t)
    return {"hash": card.hash, "name": card.name, "icon": card.icon, "why": card.why, "job": card.job, "skills": card.skills, "folder": card.project, "folder_label": labels.get(card.project, ""),
            "when": when, "does": (("look" if plan["look"] else "say") if plan["starts"] == "days" else "opened") if when else "", "say": plan["text"] if when else "",
            "made": {"id": made.id, "name": made.name, "icon": made.icon} if made else None}


def _usable(ctx: AppContext, plan: dict[str, Any], agent: str) -> dict[str, Any]:
    """Only some agents can look without changing anything: with another one it is a conversation. And that begins with some words."""
    look = plan["look"] and agent in aide_looks.READERS
    return plan | {"look": look, "text": plan["text"] or ("" if look else ctx.t["hp_t_text_ph"])}


def _read(ctx: AppContext, body: dict[str, Any]) -> tuple[list[cards.Card], dict[str, str], dict[str, str]]:
    labels = {f["key"]: f["label"] for f in scheduled._folders(ctx)}
    thread = ctx.chat_history.who(str(body.get("thread") or ""))
    found = cards.read(str(body.get("text") or ""), labels)
    if thread is None or found is None:
        raise AideError("cards", 404) if thread is None else AideError("unread", 422)
    return found, labels, thread


@router.post(API)
async def cards_read(request: Request, ctx: AppContext = CTX):
    """{thread, text}: what the block of an answer proposes, and which of them he created already. It changes nothing."""
    body = await sent(request, ctx)

    def look() -> dict[str, Any]:
        found, labels, thread = _read(ctx, body)
        agent, _ = _who(ctx, thread)
        made = aides.made(ctx.settings.data_dir, thread["id"])
        return {"cards": [_view(ctx, c, labels, agent, made.get(c.hash)) for c in found], "projects": [{"key": k, "label": v} for k, v in labels.items()], "agent": AGENTS.get(agent, agent),
                "asks": asks_words(ctx)["each"], "most": {"name": aides.MAX_NAME, "job": aides.MAX_JOB}, "texts": {k[3:]: ctx.t[k] for k in _WORDS}}
    try:
        return private(await asyncio.to_thread(look))
    except AideError as exc:
        raise page.refusal(ctx, exc) from exc


_WORDS = ("hp_c_title", "hp_c_create", "hp_c_change", "hp_c_made", "hp_c_undo", "hp_c_pick", "hp_c_look", "hp_c_say", "hp_c_opened", "hp_c_asks", "hp_whole", "hp_less",
          "hp_page", "hp_chat", "hp_f_name", "hp_f_job", "hp_f_project", "hp_skills")


@router.post(API + "/make")
async def cards_make(request: Request, ctx: AppContext = CTX):
    """{thread, text, hash, name, job, folder, alone}: create that one. `alone`: with its schedule, because he turned it on. Pressed twice, it is the same one."""
    body = await sent(request, ctx)
    text = lambda key: str(body.get(key) or "")  # noqa: E731
    try:
        found, _, thread = await asyncio.to_thread(_read, ctx, body)
        card = next((c for c in found if c.hash == text("hash")), None)
        if card is None:
            raise AideError("cards", 404)
        made = (await asyncio.to_thread(aides.made, ctx.settings.data_dir, thread["id"])).get(card.hash)
        if made is None:
            fields = aides.said({"name": body.get("name", card.name), "icon": card.icon, "job": body.get("job", card.job), "skills": list(card.skills)})
            agent, model = _who(ctx, thread)
            _, agent, model, effort, folder = await scheduled._conversation(ctx, "", text("folder") or card.project, agent, model, "", model, "each")
            fields |= {"agent": agent, "model": model, "effort": effort, "folder_key": folder, "asks": "each"}
            made = await asyncio.to_thread(_make, ctx, fields, f"{thread['id']}:{card.hash}", card.by_itself if body.get("alone") is True else None)
    except AideError as exc:
        raise page.refusal(ctx, exc) from exc
    except Refused as exc:
        raise HTTPException(400, ctx.t.get(str(exc), str(exc))) from exc
    except ValueError as exc:
        raise page.refusal_of_time(ctx, exc) from exc
    return private({"made": {"id": made.id, "name": made.name, "icon": made.icon}})


def _make(ctx: AppContext, fields: dict[str, str], origin: str, plan: dict[str, Any] | None) -> Aide:
    """The helper with its schedule, or neither of them."""
    data, svc = ctx.settings.data_dir, scheduled._service(ctx) if plan else None
    row = page.by_itself(ctx, Aide(id="0" * 12, created_at=0, **fields), _usable(ctx, plan, fields["agent"])) if plan else None
    aide_id = aides.save(data, fields, origin=origin)
    if svc is not None and row is not None:
        try:
            svc.save(replace(row, aide_id=aide_id))
        except ValueError:
            aides.drop(data, ctx.notes, aide_id)
            raise
    return aides.get(data, aide_id)
