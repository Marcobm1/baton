"""HX-134: a helper he has, changed from the chat (`baton/aide_changes.py`, docs/helpers.md).

`given` is what goes with his message when he asks for helpers, or to change one. The page asks `routes/aide_cards.py` what the block of
an answer says, and sends here the card he pressed: what changes comes from the text of the answer and from what he left ticked, with the
rules of the form of the page.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import asdict, replace
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from .. import aide_cards as cards, aide_changes as changes, aide_looks, aides
from ..agents import AGENTS
from ..aides import Aide, AideError
from ..recurring import Template
from . import aide_cards as made
from . import aides as page
from . import recurring as scheduled
from .deps import CTX, AppContext
from .flows import asks_words
from .pulls import private, sent

router = APIRouter()
API = made.API + "/change"


# ------------------------------------------------------------------ what goes with his message

async def given(ctx: AppContext, chat: Any, words: str) -> str:
    """What the agent gets under his words: to recommend helpers, to change one, or nothing."""
    if cards.asked(words):
        return await made.brief(ctx, chat.agent)
    return await asyncio.to_thread(_brief, ctx, chat.agent, getattr(chat, "_thread_id", ""), words)


def _brief(ctx: AppContext, agent: str, thread_id: str, words: str) -> str:
    own = aides.every(ctx.settings.data_dir)
    here = _here(ctx, thread_id) if own else ""
    which = changes.meant(words, own, here)
    return changes.block(_now(ctx, [a for a in own if a.id in which]), here=here if here in which else "", reads=agent in aide_looks.READERS) if which else ""


def _here(ctx: AppContext, thread_id: str) -> str:
    return its.id if (its := aides.of(ctx.settings.data_dir, thread_id)) else ""


def _now(ctx: AppContext, own: Iterable[Aide]) -> list[changes.Now]:
    svc, labels = ctx.recurring, {f["key"]: f["label"] for f in scheduled._folders(ctx)}
    return [changes.Now(a, labels.get(a.folder_key, a.folder_key), tuple((r.id, f"{_when(ctx, r)}: {'looks and proposes' if r.look else 'begins a conversation'}{f' ({cards.said(r.details, 200)})' if r.details else ''}")
                                                                         for r in (svc.of_aide(a.id) if svc is not None else []))) for a in own]


def _when(ctx: AppContext, row: Template) -> str:
    return scheduled.when_text(row, "UTC", ctx.t)


# ------------------------------------------------------------------ the cards

def found(ctx: AppContext, thread_id: str, text: str) -> tuple[list[changes.Change], bool]:
    """What the block of an answer changes, and whether his words asked for hours. Only where he had asked for a change: the agent may have read who knows what."""
    own, here = aides.every(ctx.settings.data_dir), _here(ctx, thread_id)
    some = changes.read(text, _now(ctx, own))
    if not some:
        return [], False
    before = ctx.chat_history.asked_before(thread_id, text.strip()[:400], changes.BACK)
    if not any(changes.meant(words, own, here) or cards.asked(words) for words in before):
        raise AideError("unasked", 403)
    return some, changes.timed(before, own, here)


def views(ctx: AppContext, thread_id: str, text: str, labels: dict[str, str]) -> list[dict[str, Any]]:
    some, on = found(ctx, thread_id, text)
    its, asks = {a.id: a for a in aides.every(ctx.settings.data_dir)}, asks_words(ctx)
    done = changes.done(ctx.settings.data_dir, thread_id)
    # What is done is not a change any more, so it is said from what was kept of it.
    raws = [changes.digest(raw) for raw in changes.raws(text)]
    out = [_view(ctx, c, its[c.aide_id], labels, asks, on) for c in some if c.hash not in done] + [_done(its[done[card]], card, labels) for card in raws if done.get(card) in its]
    if raws and not out:                        # the helper is gone, or it says what is so already
        raise AideError("unread", 422)
    return out


def _done(aide: Aide, card: str, labels: dict[str, str]) -> dict[str, Any]:
    return {"hash": card, "aide": {"id": aide.id, "name": aide.name, "icon": aide.icon}, "folder_label": labels.get(aide.folder_key, aide.folder_key), "why": "", "parts": [], "done": True}


def _view(ctx: AppContext, one: changes.Change, aide: Aide, labels: dict[str, str], asks: dict[str, str], on: bool) -> dict[str, Any]:
    t, rows, has = ctx.t, {r.id: r for r in (ctx.recurring.of_aide(aide.id) if ctx.recurring is not None else [])}, {s["name"].casefold(): s["text"] for s in aide.skills}
    parts = [{"key": "job", "on": True, "title": t["hp_g_job"], "text": one.job, "was": aide.job}] if one.job else []
    parts += [{"key": f"skill:{n}", "on": True, "title": t["hp_g_skill_over" if s["name"].casefold() in has else "hp_g_skill"].format(name=s["name"]), "text": s["text"], "was": has.get(s["name"].casefold(), "")}
              for n, s in enumerate(one.skills)]
    for n, plan in enumerate(one.by_itself):
        if plan["starts"] != "days" and not aide.repo:
            continue
        its = made._plan(ctx, aide, n, plan)
        says = " ".join(filter(None, (t["hp_c_look"], its["say"]))) if its["does"] == "look" else t["hp_c_opened" if its["does"] == "opened" else "hp_c_say"].format(text=its["say"])
        parts.append({"key": f"plan:{n}", "on": on, "title": its["when"], "says": says, "instead": t["hp_g_instead"].format(when=_when(ctx, rows[plan["instead"]])) if plan["instead"] in rows else ""})
    parts += [{"key": f"without:{n}", "on": True, "title": t["hp_g_stop"].format(what=_when(ctx, rows[x])) if x in rows else t["hp_g_lose"].format(name=x)} for n, x in enumerate(one.without)]
    return _done(aide, one.hash, labels) | {"why": one.why, "parts": parts, "done": False, "timed": on and bool(one.by_itself), "who": t["hp_c_asks"].format(agent=AGENTS.get(aide.agent, aide.agent), what=asks.get(aide.asks, ""))}


# ------------------------------------------------------------------ the press

@router.post(API)
async def change(request: Request, ctx: AppContext = CTX):
    """{thread, text, hash, parts}: change that helper. `parts`: the keys of what was ticked. Pressed twice, it is done once."""
    body = await sent(request, ctx)
    try:
        return private({"done": await asyncio.to_thread(_change, ctx, body)})
    except AideError as exc:
        raise page.refusal(ctx, exc) from exc
    except ValueError as exc:
        raise page.refusal_of_time(ctx, exc) from exc


@router.post(API + "/undo")
async def undo(request: Request, ctx: AppContext = CTX):
    """{thread, hash}: as it was, if it has not changed since."""
    body = await sent(request, ctx)
    try:
        await asyncio.to_thread(_undo, ctx, str(body.get("thread") or ""), str(body.get("hash") or ""))
    except AideError as exc:
        raise page.refusal(ctx, exc) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(409, ctx.t["hp_err_since"]) from exc
    return private({"done": False})


def _mine(row: Template) -> dict[str, Any]:
    """What he can see and change of one of them: whether it is as it was left."""
    return {k: v for k, v in asdict(row).items() if k in ("id", "weekdays", "at", "details", "opened", "look", "weekly_cap", "enabled")} | {"weekdays": list(row.weekdays)}


def _change(ctx: AppContext, body: dict[str, Any]) -> bool:
    data, thread_id, card, svc = ctx.settings.data_dir, str(body.get("thread") or ""), str(body.get("hash") or ""), ctx.recurring
    if card in changes.done(data, thread_id):
        return True
    ticked = {str(x) for x in body["parts"]} if isinstance(body.get("parts"), list) else set()
    one = next((c for c in found(ctx, thread_id, str(body.get("text") or ""))[0] if c.hash == card), None) if ctx.chat_history.who(thread_id) else None
    if one is None or not ticked:
        raise AideError("cards", 404) if one is None else AideError("nothing")
    aide = aides.get(data, one.aide_id)
    lost = [x for n, x in enumerate(one.without) if f"without:{n}" in ticked]
    skills = {s["name"].casefold(): s for s in aide.skills if s["name"].casefold() not in {x.casefold() for x in lost}}
    skills |= {s["name"].casefold(): s for n, s in enumerate(one.skills) if f"skill:{n}" in ticked}
    fields = aides.said({"name": aide.name, "icon": aide.icon, "job": one.job if "job" in ticked else aide.job, "skills": list(skills.values())})
    fields |= {"agent": aide.agent, "model": aide.model, "effort": aide.effort, "folder_key": aide.folder_key, "asks": aide.asks}
    rows = {r.id: r for r in (svc.of_aide(aide.id) if svc is not None else [])}
    plans = [(rows.get(p["instead"]), p) for n, p in enumerate(one.by_itself) if f"plan:{n}" in ticked]
    if plans:
        scheduled._service(ctx)
    new = [(was, replace(page.by_itself(ctx, aide, made._usable(ctx, plan, aide.agent), was), enabled=True)) for was, plan in plans]
    gone = [rows[x] for x in lost if x in rows]
    saved: list[tuple[Template | None, Template]] = []
    try:
        for was, row in new:
            svc.save(row)
            saved.append((was, row))
        aides.save(data, fields, aide.id)
    except ValueError:                          # all of it or nothing
        for was, row in saved:
            svc.save(was) if was else svc.delete(row.id)
        raise
    for row in gone:
        svc.delete(row.id)
    changes.keep(data, thread_id, card, aide.id, {"job": aide.job, "skills": list(aide.skills), "rows": [asdict(r) for r in [*(was for was, _ in new if was), *gone]]},
                 {"job": fields["job"], "skills": list(aides.get(data, aide.id).skills), "rows": [_mine(row) for _, row in new], "gone": [r.id for r in gone]})
    return True


def _undo(ctx: AppContext, thread_id: str, card: str) -> None:
    data, svc = ctx.settings.data_dir, ctx.recurring
    kept = changes.kept(data, thread_id, card)
    aide = aides.get(data, kept[0]) if kept else None
    if aide is None:
        raise AideError("gone" if kept else "cards", 404)
    _, before, after = kept
    rows = {r.id: r for r in (svc.of_aide(aide.id) if svc is not None else [])}
    if aide.job != after["job"] or list(aide.skills) != after["skills"] or any(r["id"] not in rows or _mine(rows[r["id"]]) != r for r in after["rows"]):
        raise AideError("since", 409)
    back = [Template(**(r | {"weekdays": tuple(r["weekdays"])})) for r in before["rows"]]
    aides.save(data, {k: getattr(aide, k) for k in ("name", "icon", "agent", "model", "effort", "folder_key", "asks")} | aides.said({"name": aide.name, "icon": aide.icon, "job": before["job"], "skills": before["skills"]}), aide.id)
    for row in back:
        svc.save(row)
    for row in after["rows"]:
        if row["id"] not in {r.id for r in back}:
            svc.delete(row["id"])
    changes.forget(data, thread_id, card)
