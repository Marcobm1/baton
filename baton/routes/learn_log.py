"""LE-26: his readings, ``/learn/readings`` (``learn_log.py`` says what is asked of the agent and what is checked).

Registered before ``learn.router``: ``/learn/{subject_id}`` would answer it. Every action is
a form that ends in a redirect, so it all works without scripts; ``static/learn-log.js`` only asks
``/state`` while something is being written and draws the page again when it is there.

- ``GET /learn/readings`` is the log with the box to give something new; ``?url=`` fills it in.
- ``POST /learn/readings`` takes an address, a PDF or a text. One he already has opens that reading.
- ``POST /learn/readings/paper/{id}`` opens one of ``papers.yml`` to say its status or write a note.
- ``GET /learn/readings/{id}`` is one reading; its POSTs explain it (again), set its status, keep his
  note, ask about it, note a suggestion for later and take it out of the log.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from markupsafe import Markup, escape

from ..learn_correct import clean
from ..learn_help import MAX_PICKED
from ..learn_log import (EFFORTS, MAX_NOTE, MAX_QUESTION, MAX_URL, REASONS, STATUSES, Ask, Reading, Row, desk_of, find, log_of,
                         plain_address)
from ..learn_pages import search_text
from ..learn_progress import day
from ..learn_render import web_address
from ..learn_review import today
from ..learn_source import MAX_BYTES, Source, SourceUnavailable, from_pdf, from_text
from ..learning import Course
from .deps import CTX, AppContext
from .learn import _course, _form, _renderer, _wants_json, _zone

router = APIRouter()

HOME = "/learn/readings"
FIRST = {"reading": 6, "read": 12}      # how many of a list are in sight before "See all"
MAX_QUERY = 200
QUICK = ("simpler", "opinion")
_BARE = re.compile(r"[\w-]+(?:\.[\w-]+)+(?:[/?#]|$)")          # an address pasted without its https://


def _back(path: str = HOME, *, at: str = "", **query) -> RedirectResponse:
    return RedirectResponse(path + (f"?{urlencode(query)}" if query else "") + (f"#{at}" if at else ""), status_code=303)


def _reader(ctx: AppContext):
    if ctx.learn_log is None:
        raise HTTPException(404, "The readings are off.")
    return ctx.learn_log


def _models(ctx: AppContext) -> dict[str, dict]:
    """The models Claude Code offers here, the one of the settings always among them."""
    reader = _reader(ctx)
    if not reader.on:
        return {}
    models = dict(ctx.offer_fn("claude-code", ctx.catalog_fn("claude-code"), keep=(reader.model,)))
    models.setdefault(reader.model, {"label": reader.model, "efforts": list(EFFORTS)})
    return models


def _choice(ctx: AppContext, form: Any, models: dict[str, dict]) -> dict[str, str]:
    """The model and effort he chose, or the ones of the settings."""
    reader = _reader(ctx)
    model = str(form.get("model") or "")
    model = model if model in models else reader.model
    offered = [e for e in models.get(model, {}).get("efforts") or () if e in EFFORTS]
    effort = str(form.get("effort") or "")
    if effort not in offered:
        effort = reader.effort if reader.effort in offered else (offered[-1] if offered else "")
    label = models.get(model, {}).get("label") or model
    return {"model": model, "effort": effort, "label": f"{label} ({effort})" if effort else label}


def _pickers(ctx: AppContext, models: dict[str, dict], used: Reading | None) -> dict:
    """What the two selects offer, set as the last time."""
    reader = _reader(ctx)
    model = used.model if used and used.model in models else reader.model
    effort = used.effort if used and used.effort in EFFORTS else reader.effort
    return {"models": [(value, item.get("label") or value) for value, item in models.items()], "model": model,
            "efforts": EFFORTS, "effort": effort}


async def _given(form: Any) -> Source | None:
    """The PDF or the text he gave instead of (or with) an address."""
    upload, text = form.get("pdf"), clean(str(form.get("text") or "")).strip()
    url = web_address(str(form.get("url") or "").strip()[:MAX_URL])
    if getattr(upload, "filename", ""):
        raw = await upload.read(MAX_BYTES + 1)
        return await asyncio.to_thread(from_pdf, raw, url)
    return from_text(text, url) if text else None


def _load(ctx: AppContext, course: Course) -> tuple[list[Reading], list[Row]]:
    readings = _reader(ctx).store.all()
    return readings, log_of(course, readings)


def _search(row: Row) -> str:
    return search_text(str(row.n or ""), row.title, row.who, row.year, row.summary)


def _line(ctx: AppContext, row: Row) -> dict:
    """A row of the list: what it says under the title and the mark of what is going on."""
    reader, reading = _reader(ctx), row.reading
    state = reader.state(reading)[0] if reading else ""
    details = [x for x in (row.who if len(row.who) <= 80 else row.who.split(",")[0] + " et al.", row.year) if x]
    if reading and not row.who and reading.url and row.title != plain_address(reading.url):
        details.append(urlsplit(reading.url).netloc.removeprefix("www."))
    return {"row": row, "state": state, "details": " · ".join(details), "search": _search(row), "id": reading.id if reading else 0}


def _group(lines: list[dict], status: str, words: list[str]) -> dict:
    """One list of the page. The ones to read start with what has its explanation here; the read ones, with the last he read."""
    rows = [line for line in lines if line["row"].status == status]
    if status == "reading":
        rows.sort(key=lambda line: not line["state"])
    elif status == "read":
        rows.sort(key=lambda line: (line["row"].read_on, line["row"].n or 0), reverse=True)
    for line in rows:
        line["keep"] = all(word in line["search"] for word in words)
    return {"lines": rows, "shown": sum(line["keep"] for line in rows), "first": FIRST.get(status, len(rows))}


@router.get(HOME, response_class=HTMLResponse)
async def readings(request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    query = request.query_params
    mine, rows = await asyncio.to_thread(_load, ctx, course)
    models = await asyncio.to_thread(_models, ctx)
    lines = [_line(ctx, row) for row in rows]
    text = query.get("q", "")[:MAX_QUERY].strip()
    groups = {name: _group(lines, name, search_text(text).split()) for name in STATUSES}
    failed = query.get("failed", "")
    used = max((r for r in mine if r.model), key=lambda r: r.id, default=None)
    return ctx.page(
        request, "learn_readings.html", "learn", course=course, total=len(lines),
        groups=groups, shown=sum(group["shown"] for group in groups.values()), text=text, max_query=MAX_QUERY,
        busy=next((line["id"] for line in lines if line["state"] == "working"), 0),
        pickers=_pickers(ctx, models, used) if models else None, url=web_address(query.get("url", "")[:MAX_URL]),
        failed=ctx.t[f"learn_log_why_{failed}"] if failed in (*REASONS, "nothing") else "", max_url=MAX_URL)


def _open(ctx: AppContext, course: Course, url: str, title: str, later: bool) -> Reading:
    """The reading of ``url``: the one he has, or a new one. Only noted for later, it gets no number yet."""
    reader = _reader(ctx)
    with reader.numbers:
        readings, rows = _load(ctx, course)
        row = find(rows, url) if url else None
        reading = row.reading if row else None
        if reading is None:
            status = row.status if row and (later or row.status == "read") else "pending" if later else "reading"
            reading = reader.store.add(url=url, title=row.title if row else title, status=status, paper=row.paper if row else "",
                                       summary=row.summary if row else "")
        elif not later and reading.status == "pending":
            reader.store.change(reading.id, status="reading")
        _number(reader, rows, reading, row, later)
        return reader.store.get(reading.id)


def _number(reader, rows: list[Row], reading: Reading, row: Row | None, later: bool = False) -> None:
    if reading.n is None and (row and row.n or not later):
        reader.store.change(reading.id, n=row.n if row and row.n else reader.next_number(rows))


@router.post(HOME)
async def give(request: Request, ctx: AppContext = CTX):
    form = await _form(request, ctx)
    course = await _course(ctx)
    typed = str(form.get("url") or "").strip()[:MAX_URL]
    url = web_address(f"https://{typed}" if _BARE.match(typed) else typed)
    later = str(form.get("later") or "") == "1"
    if typed and not url:
        return _back(failed="address")
    try:
        given = None if later else await _given(form)
    except SourceUnavailable as exc:
        return _back(failed=exc.reason, **({"url": url} if url else {}))
    if not url and given is None:
        return _back(failed="nothing")
    title = given.title if given else ""
    reading = await asyncio.to_thread(_open, ctx, course, url, title or plain_address(url), later)
    if later:
        return _back(at=f"r-{reading.id}")
    if given is not None or reading.state in ("", "failed"):
        await _explain(ctx, course, reading, form, given)
    return _back(f"{HOME}/{reading.id}")


@router.post(HOME + "/paper/{paper_id}")
async def keep_paper(paper_id: str, request: Request, ctx: AppContext = CTX):
    """The page of a reading of ``papers.yml``, for its status and his note, without an explanation."""
    await _form(request, ctx)
    course = await _course(ctx)

    def keep() -> Reading | None:
        reader = _reader(ctx)
        with reader.numbers:
            row = next((row for row in _load(ctx, course)[1] if row.paper == paper_id), None)
            if row is None or row.reading is not None:
                return row and row.reading
            reading = reader.store.add(url=web_address(row.web), title=row.title, status=row.status, paper=paper_id, summary=row.summary)
            _number(reader, [], reading, row, later=True)
            return reading

    reading = await asyncio.to_thread(keep)
    if reading is None:
        raise HTTPException(404, "No such reading in the library.")
    return _back(f"{HOME}/{reading.id}")


async def _explain(ctx: AppContext, course: Course, reading: Reading, form: Any, given: Source | None, again: bool = False) -> None:
    def start():
        desk = desk_of(course, _load(ctx, course)[1], ctx.lang)
        _reader(ctx).explain(reading, desk, given=given, again=again, **_choice(ctx, form, _models(ctx)))

    await asyncio.to_thread(start)


# --- one reading ------------------------------------------------------------------------

def _get(ctx: AppContext, reading_id: int) -> Reading:
    reading = _reader(ctx).store.get(reading_id)
    if reading is None:
        raise HTTPException(404, "No such reading.")
    return reading


_SUP = re.compile(r"\[\^(\d+)\]")


def _with_quotes(t: dict[str, str], html: str, evidence: list[dict], prefix: str) -> Markup:
    """Each ``[^n]`` of a drawn text as a small number: a link to that sentence in the original, or to the
    list of quotes when it was not found there or the original has no address."""
    def mark(match: re.Match) -> str:
        n = int(match.group(1))
        if not 1 <= n <= len(evidence):
            return ""
        item = evidence[n - 1]
        out = bool(item["found"] and item["url"])
        where = f'href="{escape(item["url"])}" target="_blank" rel="noopener noreferrer"' if out else f'href="#{prefix}-{n}"'
        label = t["learn_log_quote_n" if item["found"] else "learn_log_quote_missing_n"] % n
        shown = str(n) if item["found"] else f"{n}?"
        return (f'<sup class="learn-cite{"" if item["found"] else " is-missing"}"><a {where} title="{escape(item["quote"])}"'
                f' aria-label="{escape(label)}">{shown}</a></sup>')

    return Markup(_SUP.sub(mark, html))


def _written(ctx: AppContext, render, text: str, evidence: list[dict], prefix: str) -> Markup:
    return _with_quotes(ctx.t, str(render.markdown(text)), evidence, prefix)


def _connections(course: Course, rows: list[Row], reading: Reading, render) -> list[dict]:
    """Its links with other readings and with the course, as they are today: what is gone is left out."""
    numbers = {str(row.n): row for row in rows if row.n}
    out = []
    for item in reading.result.get("connections") or ():
        row = numbers.get(item["to"])
        subject, _, topic = item["to"].partition("/")
        found = course.subject(subject) if topic else None
        found = found.topic(topic) if found else None
        if row and row.reading is not None and row.reading.id == reading.id:
            continue
        if row or found:
            out.append({"url": row.url if row else f"/learn/{item['to']}", "title": row.title if row else found.title,
                        "n": row.n if row else None, "why": render.inline(item["why"])})
    return out


def _asked(ctx: AppContext, render, ask: Ask) -> dict:
    state, reason = _reader(ctx).ask_state(ask)
    evidence = ask.result.get("evidence") or []
    return {"id": ask.id, "question": ask.question, "picked": ask.picked, "state": state, "why": ctx.t.get(f"learn_log_why_{reason}", ""),
            "evidence": evidence, "html": _written(ctx, render, ask.result.get("answer") or "", evidence, f"quote-{ask.id}")}


def _panel(ctx: AppContext, course: Course, reading: Reading) -> dict:
    """LE-29: what the helper beside the text shows again: ``html``, or the address to ask later while it is answering."""
    render = _renderer(ctx, course)
    asks = [_asked(ctx, render, ask) for ask in _reader(ctx).store.asks(reading.id)]
    waits = any(ask["state"] == "working" for ask in asks)
    html = ctx.templates.env.get_template("_learn_log_asks.html").render(asks=asks, base=f"{HOME}/{reading.id}", can_ask=True)
    return {"html": html, "wait": f"{HOME}/{reading.id}/asked" if waits else ""}


def _view(ctx: AppContext, course: Course, reading: Reading) -> dict:
    reader, t, result = _reader(ctx), ctx.t, reading.result
    readings, rows = _load(ctx, course)
    render = _renderer(ctx, course)
    state, reason = reader.state(reading)
    models = _models(ctx)
    used = reading if reading.model else max((r for r in readings if r.model), key=lambda r: r.id, default=None)
    row = next((row for row in rows if row.reading is not None and row.reading.id == reading.id), None)
    paper = next((p for p in course.library.papers if row is not None and p.id == row.paper), None)
    evidence = result.get("evidence") or []
    asks = [_asked(ctx, render, ask) for ask in reader.store.asks(reading.id)]
    return {
        "reading": reading, "n": row.n if row else reading.n, "title": reading.title or plain_address(reading.url),
        "read_on": row.read_on if row and row.status == "read" else "", "web": web_address(reading.url), "state": state,
        "why": t.get(f"learn_log_why_{reason}", ""), "stage": t.get(f"learn_log_stage_{reader.stage(reading)}", ""),
        "paper": paper.id if paper else "", "record": render.markdown(paper.fields.get("record") or "") if paper else "",
        "how": render.markdown(result.get("how_to_read") or ""), "facts": [(f["label"], render.inline(f["value"]))
                                                                           for f in result.get("facts") or ()],
        "body": _written(ctx, render, result.get("body") or "", evidence, "quote"), "evidence": evidence,
        "found": sum(1 for item in evidence if item["found"]), "connections": _connections(course, rows, reading, render),
        "questions": [render.inline(q) for q in result.get("questions") or ()],
        "after": [{**item, "why": render.inline(item["why"]), "have": find(rows, item["url"]) if item["url"] else None} for item in result.get("next") or ()],
        "asks": asks, "asking": any(ask["state"] == "working" for ask in asks), "explained_on": day(reading.done_at),
        "pickers": _pickers(ctx, models, used) if models else None, "statuses": STATUSES, "quick": QUICK,
        "max_question": MAX_QUESTION, "max_note": MAX_NOTE}


@router.get(HOME + "/{reading_id:int}", response_class=HTMLResponse)
async def reading_page(reading_id: int, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    reading = await asyncio.to_thread(_get, ctx, reading_id)
    view = await asyncio.to_thread(_view, ctx, course, reading)
    failed = request.query_params.get("failed", "")
    return ctx.page(request, "learn_reading.html", "learn", course=course, max_url=MAX_URL,
                    failed=ctx.t[f"learn_log_why_{failed}"] if failed in REASONS else "", **view)


@router.get(HOME + "/{reading_id:int}/asked")
async def asked(reading_id: int, ctx: AppContext = CTX):
    """LE-29: his questions and the answers, for the helper's panel."""
    course = await _course(ctx)
    reading = await asyncio.to_thread(_get, ctx, reading_id)
    return JSONResponse(await asyncio.to_thread(_panel, ctx, course, reading), headers={"Cache-Control": "no-store"})


@router.get(HOME + "/{reading_id:int}/state")
async def reading_state(reading_id: int, ctx: AppContext = CTX):
    """What the script asks while something is being written: whether it still is, and what is going on."""
    reading = await asyncio.to_thread(_get, ctx, reading_id)
    reader = _reader(ctx)
    return JSONResponse({"busy": reader.state(reading)[0] == "working",
                         "stage": ctx.t.get(f"learn_log_stage_{reader.stage(reading)}", "")}, headers={"Cache-Control": "no-store"})


@router.post(HOME + "/{reading_id:int}/explain")
async def explain(reading_id: int, request: Request, ctx: AppContext = CTX):
    """Explain it, or explain it again: with a PDF or a text of his, the text already read, or a new download."""
    form = await _form(request, ctx)
    course = await _course(ctx)
    reading = await asyncio.to_thread(_get, ctx, reading_id)
    try:
        given = await _given(form)
    except SourceUnavailable as exc:
        return _back(f"{HOME}/{reading_id}", failed=exc.reason)
    kept = bool(await asyncio.to_thread(_reader(ctx).store.texts, reading_id))
    if given is None and not reading.url and not kept:
        return _back(f"{HOME}/{reading_id}", failed="empty")
    reading = await asyncio.to_thread(_started, ctx, course, reading)
    await _explain(ctx, course, reading, form, given, again=kept and (not reading.url or str(form.get("fresh") or "") != "1"))
    return _back(f"{HOME}/{reading_id}")


def _started(ctx: AppContext, course: Course, reading: Reading) -> Reading:
    """One he had noted for later, now that he begins it: a number, and no longer pending."""
    reader = _reader(ctx)
    with reader.numbers:
        rows = _load(ctx, course)[1]
        row = next((row for row in rows if row.reading is not None and row.reading.id == reading.id), None)
        _number(reader, rows, reading, row)
        if reading.status == "pending":
            reader.store.change(reading.id, status="reading")
    return reader.store.get(reading.id)


@router.post(HOME + "/{reading_id:int}/status")
async def set_status(reading_id: int, request: Request, ctx: AppContext = CTX):
    form = await _form(request, ctx)
    course = await _course(ctx)
    status = str(form.get("status") or "")
    if status not in STATUSES:
        raise HTTPException(400, "No such status.")
    reading = await asyncio.to_thread(_get, ctx, reading_id)
    read_on = (reading.read_on or today(ctx.learn_clock(), _zone(ctx)).isoformat()) if status == "read" else ""

    def keep():
        if status != "pending":
            _started(ctx, course, reading)
        _reader(ctx).store.change(reading_id, status=status, read_on=read_on)

    await asyncio.to_thread(keep)
    return _back(f"{HOME}/{reading_id}")


@router.post(HOME + "/{reading_id:int}/note")
async def set_note(reading_id: int, request: Request, ctx: AppContext = CTX):
    form = await _form(request, ctx)
    text = clean(str(form.get("note") or ""))
    if len(text) > MAX_NOTE:
        raise HTTPException(413, f"A note takes at most {MAX_NOTE} characters.")
    await asyncio.to_thread(_get, ctx, reading_id)
    await asyncio.to_thread(_reader(ctx).store.change, reading_id, note=text)
    return _back(f"{HOME}/{reading_id}", at="note")


@router.post(HOME + "/{reading_id:int}/ask")
async def ask(reading_id: int, request: Request, ctx: AppContext = CTX):
    """A question about it, one of the two fixed ones (``quick``), or one that got no reply (``again``); ``picked``
    is the text he had selected. JSON from the helper's panel (LE-29), or a form without scripts."""
    is_json = _wants_json(request)
    if is_json:
        ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
        try:
            form = await request.json()
        except ValueError:
            raise HTTPException(400, "The body is not JSON.") from None
        form = form if isinstance(form, dict) else {}
    else:
        form = await _form(request, ctx)
    course = await _course(ctx)
    reader = _reader(ctx)
    reading = await asyncio.to_thread(_get, ctx, reading_id)
    question, picked = clean(str(form.get("question") or "")).strip(), clean(str(form.get("picked") or "")).strip()[:MAX_PICKED]
    if str(form.get("quick") or "") in QUICK:
        question = ctx.t[f"learn_log_say_{form.get('quick')}"]
    if len(question) > MAX_QUESTION:
        raise HTTPException(413, ctx.t["learn_help_too_long"] % MAX_QUESTION)
    asks = await asyncio.to_thread(reader.store.asks, reading_id)
    lost = next((a for a in asks if str(a.id) == str(form.get("again") or "") and reader.ask_state(a)[0] == "failed"), None)
    if not reader.state(reading)[0] == "ready" or not (question or lost):
        return JSONResponse({"error": ctx.t["learn_help_empty"]}, status_code=400) if is_json else _back(f"{HOME}/{reading_id}", at="learn-help")

    def start():
        desk = desk_of(course, [], ctx.lang)
        return reader.ask_again(reading, desk, lost) if lost else reader.ask(reading, desk, question, picked)

    await asyncio.to_thread(start)
    if is_json:
        return JSONResponse(await asyncio.to_thread(_panel, ctx, course, reading), headers={"Cache-Control": "no-store"})
    return _back(f"{HOME}/{reading_id}", at="ask-last")


@router.post(HOME + "/{reading_id:int}/later/{place:int}")
async def note_for_later(reading_id: int, place: int, request: Request, ctx: AppContext = CTX):
    """A document the explanation suggests, noted as pending."""
    await _form(request, ctx)
    course = await _course(ctx)
    reading = await asyncio.to_thread(_get, ctx, reading_id)
    after = reading.result.get("next") or []
    if place >= len(after):
        raise HTTPException(404, "No such suggestion.")
    item = after[place]

    def keep():
        with _reader(ctx).numbers:
            rows = _load(ctx, course)[1]
            title = item["title"].casefold()
            if not (item["url"] and find(rows, item["url"])) and all(row.title.casefold() != title for row in rows):
                _reader(ctx).store.add(url=item["url"], title=item["title"], status="pending", summary=item["why"])

    await asyncio.to_thread(keep)
    return _back(f"{HOME}/{reading_id}", at="next")


@router.post(HOME + "/{reading_id:int}/remove")
async def remove(reading_id: int, request: Request, ctx: AppContext = CTX):
    await _form(request, ctx)
    reading = await asyncio.to_thread(_get, ctx, reading_id)
    if _reader(ctx).state(reading)[0] == "working":
        return _back(f"{HOME}/{reading_id}")
    await asyncio.to_thread(_reader(ctx).store.remove, reading_id)
    return _back()
