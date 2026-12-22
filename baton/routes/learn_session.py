"""LE-20: today's session, ``/learn/session`` (``learn_session.py`` says what it asks and why).

Registered before ``learn.router``: ``/learn/{subject_id}`` would answer it. Every
step is a form or a link, so it works without scripts, and only a POST starts a
session or stores an answer:

- ``POST /learn/session/start`` opens today's session (or the one left open today).
- ``GET /learn/session`` shows it: the question to answer; with ``?after=n`` the
  answer just given, graded; the result once nothing is left; and before starting,
  what it has. ``?s=<id>`` names a session, so one begun before midnight can be ended.
- ``POST /learn/session/answer`` stores one answer: ``choice``, ``unknown`` ("I don't
  know") or ``knew`` (a term, marked by him). A second submit keeps the first.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup, escape

from ..learn_pages import library_url, term_names
from ..learn_progress import continue_unit, course_progress, grade
from ..learn_reminder import Waiting
from ..learn_review import questions
from ..learn_session import Item, Section, Session, answer_section, pick
from ..learning import Course
from .deps import CTX, AppContext
from .learn import (_chosen, _course, _form, _phase_titles, _renderer, _review_title, _reviews, _sessions, _store,
                    review_when, session_week)

router = APIRouter()


def _number(raw: Any) -> int | None:
    text = str(raw or "")
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 12 else None


def _url(session: Session, **query) -> str:
    return "/learn/session?" + urlencode({"s": session.id, **query})


def _next_items(ctx: AppContext, course: Course) -> list[Item]:
    """What a session that starts now asks."""
    snap = _store(ctx).snapshot()
    found = continue_unit(course, snap, course_progress(course, snap, _phase_titles(ctx.t)))
    return pick(course, snap, _reviews(ctx).queue(course), found[0] if found else None)


def waiting(ctx: AppContext) -> Waiting | None:
    """LE-19: what the daily message says there is to do; ``None`` when today's session is done or has nothing."""
    course = ctx.learning.get() if ctx.learning is not None else None
    if course is None:
        return None
    session = _sessions(ctx).current(course)
    if session is not None:
        shown = session.shown(course)
        done = sum(1 for _, item in shown if item.answered)
        return Waiting(place=done + 1, total=len(shown)) if session.pending(course) else None
    items = _next_items(ctx, course)
    reviews = sum(1 for item in items if item.why == "review")
    return Waiting(reviews=reviews, new=len(items) - reviews) if items else None


def _section(course: Course, item: Item) -> Section | None:
    """Where the answer of a question is: the section its check closes, or the part a quiz question names."""
    found = questions(course)[(item.subject, item.topic, item.item)]
    return answer_section(course, found.topic, found.part, found.question) if found.part is not None else None


def _read_link(t: dict[str, str], section: Section | None) -> str:
    if section is None:
        return ""
    text = (t["learn_session_read_min"] % (section.title, section.minutes) if section.minutes
            else t["learn_session_read"] % section.title)
    return f'<p class="learn-session-read"><a href="{escape(section.url)}">{escape(text)}</a></p>\n'


def _tag(ctx: AppContext, course: Course, item: Item) -> str:
    """Why it is asked: a review, or a question that comes before its text."""
    if item.why == "review":
        return ctx.t["learn_review"]
    found = questions(course)[(item.subject, item.topic, item.item)]
    read = _store(ctx).topic_snapshot(item.subject, item.topic).mark(found.topic, "part", found.part.id)
    return "" if read else ctx.t["learn_session_before"]


def _graded(ctx: AppContext, course: Course, render, session: Session, item: Item) -> Markup:
    t = ctx.t
    found = questions(course)[(item.subject, item.topic, item.item)]
    render.topic = found.topic
    when = ""
    if item.why == "review" or not item.correct:
        card = _reviews(ctx).card("question", item.subject, item.topic, item.item)
        when = f'<p class="learn-review-when">{escape(review_when(t, card))}</p>\n' if card is not None else ""
    read = _read_link(t, _section(course, item)) if item.why == "new" or not item.correct else ""
    label = t["learn_next"] if session.pending(course) else t["learn_session_see"]
    after = (f'{when}{read}<p class="learn-check-actions"><a class="btn" href="{escape(_url(session))}"'
             f' data-learn-next>{escape(label)}</a></p>\n')
    return Markup(render.question_graded(found.question, item.chosen or [], bool(item.correct),
                                         title=_review_title(t, found), after=after))


def _result(ctx: AppContext, course: Course, render, session: Session) -> dict:
    """The end: how many right, what comes back tomorrow and where to read it, the days of this week."""
    items = [item for _, item in session.shown(course)]
    misses = []
    for item in items:
        if item.correct:
            continue
        if item.kind == "term":
            term = course.library.glossary[item.item]
            misses.append({"prompt": term_names(term, course.language)[0], "read": Markup(
                f'<p class="learn-session-read"><a href="{escape(library_url("", term.id))}">'
                f'{escape(ctx.t["learn_see_glossary"])}</a></p>')})
            continue
        found = questions(course)[(item.subject, item.topic, item.item)]
        misses.append({"prompt": render.inline(found.question.prompt),
                       "read": Markup(_read_link(ctx.t, _section(course, item)))})
    return {"right": sum(1 for item in items if item.correct), "total": len(items), "misses": misses,
            "week": session_week(ctx), "more": bool(_next_items(ctx, course))}


def _view(ctx: AppContext, course: Course, wanted: int | None, after: int | None) -> dict:
    """What the page shows. Runs in a thread (it reads the database)."""
    t = ctx.t
    store = _sessions(ctx)
    session = store.get(wanted) if wanted is not None else store.current(course)
    render = _renderer(ctx, course)
    if session is None or not session.shown(course):
        return {"mode": "start", "count": len(_next_items(ctx, course)), "render": render}
    shown = session.shown(course)
    view: dict[str, Any] = {"render": render, "session": session, "total": len(shown),
                            "answered": sum(1 for _, item in shown if item.answered), "tag": ""}
    places = [n for n, _ in shown]
    if after in places and session.items[after].answered and session.items[after].kind == "question":
        item = session.items[after]
        return {**view, "mode": "graded", "number": places.index(after) + 1,
                "html": _graded(ctx, course, render, session, item)}
    pending = session.pending(course)
    if pending is None:
        return {**view, "mode": "end", "result": _result(ctx, course, render, session)}
    n, item = pending
    view |= {"number": places.index(n) + 1, "tag": _tag(ctx, course, item)}
    fields = {"session": session.id, "n": n}
    if item.kind == "term":
        return {**view, "mode": "term", "term": course.library.glossary[item.item], "fields": fields}
    found = questions(course)[(item.subject, item.topic, item.item)]
    render.topic = found.topic
    return {**view, "mode": "question", "html": Markup(render.question_form(
        found.question, action="/learn/session/answer", title=_review_title(t, found), hidden=fields, unknown=True))}


@router.get("/learn/session", response_class=HTMLResponse)
async def learn_session(request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    query = request.query_params
    view = await asyncio.to_thread(_view, ctx, course, _number(query.get("s")), _number(query.get("after")))
    return ctx.page(request, "learn_session.html", "learn", course=course, **view)


@router.post("/learn/session/start")
async def learn_session_start(request: Request, ctx: AppContext = CTX):
    await _form(request, ctx)
    course = await _course(ctx)
    session = await asyncio.to_thread(lambda: _sessions(ctx).start(course, _next_items(ctx, course)))
    return RedirectResponse(_url(session) if session else "/learn/session", status_code=303)


def _keep(ctx: AppContext, course: Course, session: Session, n: int, chosen: list[int] | None, correct: bool) -> None:
    """The answer in the session first (only one submit wins), then where it counts."""
    item = session.items[n]
    if not _sessions(ctx).answer(course, session.id, n, chosen, correct):
        return
    if item.why == "review":        # None when it was reviewed meanwhile on another page: nothing to add
        if item.kind == "term":
            _reviews(ctx).review_term(course, item.item, correct)
        else:
            _reviews(ctx).review_question(course, item.subject, item.topic, item.item, chosen or [], correct)
        return
    _store(ctx).record_answer(item.subject, item.topic, item.item, chosen or [], correct, session=session.id)
    if not correct:
        _reviews(ctx).sync(course)


@router.post("/learn/session/answer")
async def learn_session_answer(request: Request, ctx: AppContext = CTX):
    form = await _form(request, ctx)
    course = await _course(ctx)
    session_id, n = _number(form.get("session")), _number(form.get("n"))
    session = await asyncio.to_thread(_sessions(ctx).get, session_id) if session_id is not None else None
    if session is None or n is None or n >= len(session.items):
        raise HTTPException(404, "No such question in a session.")
    item = session.items[n]
    if not item.present(course):
        return RedirectResponse(_url(session), status_code=303)
    if item.kind == "term":
        await asyncio.to_thread(_keep, ctx, course, session, n, None, str(form.get("knew", "")) == "1")
        return RedirectResponse(_url(session), status_code=303)
    found = questions(course)[(item.subject, item.topic, item.item)]
    if str(form.get("unknown", "")) == "1":
        chosen, correct = [], False
    else:
        try:
            chosen = _chosen(ctx, found.topic, found.question, form.getlist("choice"))
        except ValueError:          # nothing chosen: the question again
            return RedirectResponse(_url(session), status_code=303)
        correct = grade(found.question, chosen)
    await asyncio.to_thread(_keep, ctx, course, session, n, chosen, correct)
    return RedirectResponse(_url(session, after=n), status_code=303)
