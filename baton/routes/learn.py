"""Learn section pages: /learn, a subject, a topic, its parts and phases (LE-02), the library (LE-03).

The course comes from ``ctx.learning`` (``learn_pages.CourseCache``), already parsed
by ``baton/learning.py``; ``learn_render.PartRenderer`` turns it into HTML. No route
here reads a file from the content folder, so nothing in it (a rubric above all)
can be served by naming it in a URL: every page is built from the loaded objects,
and a rubric is only ever a path on an ``Exercise`` that no template uses. The one
file that is served as it is, a widget (LE-05), goes through
``learn_widgets.read_widget``: only a ``src`` a part names, inside its topic folder.

The library routes come before the subject routes: FastAPI tries routes in order,
and ``/learn/{subject_id}`` would otherwise answer ``/learn/library``. The loader
reports a subject folder named ``library`` or ``review``.

Progress (LE-04) lives in Baton's SQLite through ``learn_progress.ProgressStore``.
Every request that changes it is a POST that passes ``ctx.check_post`` (the form
token, or the ``X-Baton-CSRF`` header for the script, and the Origin check), like
the rest of Baton. Forms work without scripts: each POST answers with a redirect
(303) to the page that shows the result. Answers are graded here, never in the
browser.

Answers to the reading check and the exercises (LE-08) are stored and corrected by
``learn_correct.Corrector`` (``ctx.learn_corrector``). The rubric is read there, for
the agent only: no route here returns it, before or after a correction.

The review queue (LE-09) is ``learn_review.ReviewStore``: ``/learn/review`` and its
two POSTs come before the subject routes, like the library. Every Learn time comes
from ``ctx.learn_clock``; "today" is a day in his time zone (``_zone``).

LE-12: the overview is built by ``learn_home`` (the continue card, the subject rings)
and ``learn_time`` (study time this week). ``POST /learn/study-time`` takes the active
seconds a study page reports, with the ``X-Baton-CSRF`` header like the checks.

LE-13: every ring and progress line (home, the subject page, the reading outline)
takes its numbers from ``learn_mastery``: demonstrated (checks right, the reading
check and the exercises corrected, the quiz at 80 %) and seen (parts read).

LE-14: a part is the reading screen, ``learn_part.html``. His notes on a part and
where he was inside it are ``learn_reading.ReadingStore``; both POSTs pass
``ctx.check_post`` like every other write, and both are in the progress export.
"Yes, next part" at the stop is the mark form with ``go=next``: the part is marked
read and the reply goes to the next step, which the server works out (never an
address the form sends). "Add to review" on a term's card is ``POST
/learn/review/add-term``.

LE-07: a ``python run`` block runs through ``learn_run.LearnRunner`` (``ctx.learn_runner``)
in a Docker container with no network. The POST names the block (part, position, hash of
its code) and never carries code; ``learn_run`` reads it from disk and refuses a hash that
does not match. It passes ``ctx.check_post`` like every write. Building the image is its
own POST, only when he presses the button.

LE-22: a ``python check`` block is the one place where the page sends code: his, for a block that exists,
to the same container (``learn_code``). ``POST .../code/{part}/{id}`` runs it with the block's tests,
``.../keep`` keeps what he has written and ``.../hint`` gives the next hint.

LE-18: the options of a question are drawn shuffled (``learn_order.OptionOrder``,
``ctx.learn_order``) and an option is sent as the place he saw it at. ``_chosen`` is the
one way back: it checks those places (``parse_choice``) and maps them to YAML indices,
which is what is graded and stored. Every renderer that draws a question gets the same
order (``_renderer``).

LE-20: today's session has its own routes in ``learn_session.py``, registered before
these; the card that offers it on ``/learn`` is built here (``_session_card``).

LE-24: ``POST /learn/.../help/{part}`` asks the helper (``learn_help.Helper``, ``ctx.learn_helper``)
about the part he is reading and answers with its panel drawn again. ``_help_page`` is what
the helper gets to know: the part, the checks without an answer (prompts only) and the
exercises without an attempt (statements only); no rubric and no answer he has not seen.

LE-15: ``GET /learn/search.json`` is the quick search's index (``learn_search``): topics,
parts, both names of each glossary term and the papers, from the loaded course only.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from markupsafe import Markup, escape

from ..learn_correct import MAX_FIELD, Submissions, clean
from ..learn_help import MAX_PICKED, MAX_QUESTION, HelpUnavailable, Page, part_text, sections_text
from ..learn_home import continue_card, current_topic, subject_numbers, subject_path, subject_ring
from ..learn_order import OptionOrder
from ..learn_log import log_of
from ..learn_mastery import (COUNT_PLANNED_TOPICS, course_evidence, course_scores, shown,
                             topic_evidence, topic_score)
from ..learn_pages import (FILTER_FIELDS, FIRST_PROBLEMS, LIBRARY_KINDS, PHASES, Filters, citations,
                           filter_options, kind_entries, library_groups, library_rows, library_url,
                           neighbours, steps, term_language, term_names, topic_resources, usable,
                           written_parts)
from ..learn_reading import MAX_NOTE, ReadingStore, valid_position, valid_sections
from ..learn_progress import (Attempt, ProgressStore, Snapshot, continue_unit,
                              course_progress, grade, parse_choice, topic_progress)
from ..learn_progress import day
from ..learn_render import PartRenderer, value_html, web_address
from ..learn_review import INTERVALS, Card, Found, ReviewStore
from ..learn_run import Refused, Status, block_ref, state_key
from .. import learn_code
from ..learn_review import questions as all_questions
from ..learn_search import SearchIndex
from ..learn_session import SessionStore, pick
from ..learn_steps import Next, next_of, steps_of, with_breaks
from ..learn_time import StudyTime, minutes
from ..learn_widgets import WIDGET_HEADERS, widget_stat
from ..learning import Course, Entry, Exercise, Part, Question, Reference, Subject, Term, Topic
from .deps import CTX, AppContext

router = APIRouter()


def _require_learn(ctx: AppContext):
    cache = ctx.learning
    if cache is None or not cache.enabled:
        raise HTTPException(404, ctx.t["err_learn_off"])
    return cache


async def _course(ctx: AppContext) -> Course:
    cache = _require_learn(ctx)
    return await asyncio.to_thread(cache.get)


def _subject(course: Course, subject_id: str) -> Subject:
    subject = course.subject(subject_id)
    if subject is None:
        raise HTTPException(404, "No such subject.")
    return subject


def _topic(course: Course, subject_id: str, topic_id: str) -> tuple[Subject, Topic]:
    subject = _subject(course, subject_id)
    topic = subject.topic(topic_id)
    if topic is None:
        raise HTTPException(404, "No such topic.")
    return subject, topic


def _phase_titles(t: dict[str, str]) -> dict[str, str]:
    return {"theory": t["learn_phase_theory"], "reading-check": t["learn_phase_reading"],
            "exercises": t["learn_phase_exercises"], "quiz": t["learn_phase_quiz"]}


def _phases(topic: Topic, all_steps, t: dict[str, str]) -> list[dict]:
    """The four phases in order, each with its first step's address (None when it has none)."""
    titles = _phase_titles(t)
    out = []
    for phase in PHASES:
        first = next((s for s in all_steps if s.phase == phase), None)
        count = {"theory": len(written_parts(topic)), "reading-check": 1 if topic.reading_check else 0,
                 "exercises": len(topic.exercises), "quiz": len(topic.quiz)}[phase]
        out.append({"key": phase, "title": titles[phase], "url": first.url if first else "", "count": count})
    return out


def kind_label(t: dict[str, str], kind: str) -> str:
    """A resource kind in the UI language when Baton knows it (book, course...), else as written."""
    return t.get(f"learn_kind_{kind}", kind)


def _resources(course: Course, topic: Topic, t: dict[str, str]) -> list[dict]:
    """The topic's library entries: topic.yml ``resources``, then what its text cites."""
    out = []
    for ref, found in topic_resources(course, topic):
        who = found.fields.get("authors") or found.fields.get("author") or ""
        out.append({"kind": kind_label(t, ref.kind), "title": found.title, "url": library_url(ref.kind, ref.id),
                    "who": who if isinstance(who, str) else ""})
    return out


def _store(ctx: AppContext) -> ProgressStore:
    return ProgressStore(ctx.settings.data_dir, clock=ctx.learn_clock)


def _zone(ctx: AppContext) -> str:
    """His time zone: the one saved with the notification settings (Europe/Madrid by default)."""
    return ctx.notifier.preferences.quiet_zone


def _reviews(ctx: AppContext) -> ReviewStore:
    return ReviewStore(ctx.settings.data_dir, clock=ctx.learn_clock, zone=_zone(ctx))


def _study_time(ctx: AppContext) -> StudyTime:
    return StudyTime(ctx.settings.data_dir, clock=ctx.learn_clock, zone=_zone(ctx))


def _sessions(ctx: AppContext) -> SessionStore:
    return SessionStore(ctx.settings.data_dir, clock=ctx.learn_clock, zone=_zone(ctx))


def _reading(ctx: AppContext) -> ReadingStore:
    return ReadingStore(ctx.settings.data_dir, clock=ctx.learn_clock)


def _submissions(ctx: AppContext) -> Submissions:
    return Submissions(ctx.settings.data_dir)


def _order(ctx: AppContext) -> OptionOrder:
    """LE-18: this install's option order (made here if the app was built without one)."""
    if ctx.learn_order is None:
        ctx.learn_order = OptionOrder(ctx.settings.data_dir)
    return ctx.learn_order


def _renderer(ctx: AppContext, course: Course, **kwargs) -> PartRenderer:
    """A renderer for a page that may draw questions: the page's strings, token and option order."""
    return PartRenderer(course, ctx.t, csrf=ctx.csrf_token, order=_order(ctx), **kwargs)


def _chosen(ctx: AppContext, topic: Topic, question: Question, raw: Any) -> list[int]:
    """LE-18: the places he picked (as the page drew them) as sorted YAML indices; ``ValueError``
    when they are not valid places for this question."""
    return _order(ctx).original(topic.subject, topic.id, question, parse_choice(question, raw))


def _goes_on(ctx: AppContext, course: Course, topic: Topic, part_id: str) -> Next | None:
    """LE-21: the section of this part he goes on with. ``None`` when the part is one step."""
    part = next((p for p in written_parts(topic) if p.id == part_id), None)
    if part is None:
        return None
    reading, key = _reading(ctx), (topic.subject, topic.id, part_id)
    position = reading.position(*key)
    return next_of(steps_of(course, topic, part), reading.sections(*key), position.section if position else "")


async def _snapshot(ctx: AppContext) -> Snapshot:
    return await asyncio.to_thread(_store(ctx).snapshot)


async def _topic_snapshot(ctx: AppContext, subject: str, topic: str) -> Snapshot:
    return await asyncio.to_thread(_store(ctx).topic_snapshot, subject, topic)


async def _sent_and_corrected(ctx: AppContext, subject: str = "", topic: str = "") -> tuple[set, set]:
    """``(subject, topic, kind, item)`` of the statements with an attempt sent, and of those corrected."""
    return await asyncio.to_thread(_submissions(ctx).status_keys, subject, topic)


def _topic_page(request: Request, ctx: AppContext, course: Course, subject: Subject, topic: Topic,
                view: str, current: str = "", *, snap: Snapshot, graded=None, template: str = "learn_topic.html",
                **extra):
    t = ctx.t
    all_steps = steps(topic, _phase_titles(t))
    prev_step, next_step = neighbours(all_steps, current) if current else (None, None)
    step = next((s for s in all_steps if s.key == current), None)
    progress = topic_progress(topic, snap, _phase_titles(t))
    render = extra.pop("render", None) or _renderer(ctx, course, topic=topic, graded=graded)
    return ctx.page(
        request, template, "learn", course=course, subject=subject, topic=topic, view=view,
        steps=all_steps, step=step, prev_step=prev_step, next_step=next_step,
        phases=_phases(topic, all_steps, t), current_phase=step.phase if step else "",
        parts_total=len(written_parts(topic)), resources=_resources(course, topic, t),
        progress=progress, missing=progress.missing_before(current) if current else [],
        render=render, answers=extra.pop("answers", {}), ask_url=extra.pop("ask_url", ""), **extra)


def _week_view(t: dict[str, str], week) -> dict:
    """Study time this week: the total in words and seven bars, Monday first (LE-12)."""
    most = week.most
    names = [t[f"learn_day_{n}"] for n in range(7)]
    days = [{"name": names[i], "minutes": minutes(seconds), "today": d == week.today,
             "height": round(100 * seconds / most) if most else 0} for i, (d, seconds) in enumerate(week.days)]
    total = minutes(week.total)
    hours, mins = divmod(total, 60)
    text = t["learn_time_h_min"] % (hours, mins) if hours else t["learn_minutes"] % mins
    return {"total": text, "days": days}


def session_week(ctx: AppContext) -> dict:
    """LE-20: the days of this week with a session, Monday first. Days, never a streak."""
    days = _sessions(ctx).week()
    total = sum(1 for _, done in days if done)
    text = ctx.t["learn_session_day"] if total == 1 else ctx.t["learn_session_days"] % total
    return {"text": text, "days": [done for _, done in days]}


def _session_card(ctx: AppContext, course: Course, snap: Snapshot, queue, start: Topic | None) -> dict | None:
    """LE-20: the home's first card: start today's session, go on with it, or how it went."""
    session = _sessions(ctx).current(course)
    items = pick(course, snap, queue, start)
    if session is not None:
        shown = [item for _, item in session.shown(course)]
        answered = sum(1 for item in shown if item.answered)
        if session.pending(course):
            return {"mode": "resume", "number": answered + 1, "total": len(shown)}
        return {"mode": "done", "right": sum(1 for item in shown if item.correct), "total": len(shown),
                "more": bool(items), "week": session_week(ctx)}
    if not items:
        return None
    fresh = [item for item in items if item.why == "new"]
    topic = course.subject(fresh[0].subject).topic(fresh[0].topic).title if fresh else ""
    return {"mode": "start", "count": len(items), "review": len(items) - len(fresh), "new": len(fresh), "topic": topic}


@router.get("/learn", response_class=HTMLResponse)
async def learn_home(request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    snap, queue, week, (_, corrected) = await asyncio.gather(
        _snapshot(ctx),
        asyncio.to_thread(_reviews(ctx).queue, course),
        asyncio.to_thread(_study_time(ctx).week),
        _sent_and_corrected(ctx),
    )
    titles = _phase_titles(ctx.t)
    progress = course_progress(course, snap, titles)
    found = continue_unit(course, snap, progress)
    card = None
    if found:
        topic, unit = found
        section = await asyncio.to_thread(_goes_on, ctx, course, topic, unit.id) if unit.kind == "part" else None
        card = continue_card(_subject(course, topic.subject), topic, unit, progress[(topic.subject, topic.id)],
                             titles, section)
    scores = course_scores(course_evidence(course, snap, corrected))
    session = await asyncio.to_thread(_session_card, ctx, course, snap, queue, found[0] if found else None)
    return ctx.page(
        request, "learn.html", "learn", course=course, usable=usable(course), queue=queue, session=session,
        problems=course.problems[:FIRST_PROBLEMS], more=max(0, len(course.problems) - FIRST_PROBLEMS),
        card=card, week=_week_view(ctx.t, week),
        rings={subject.id: subject_ring(subject, scores) for subject in course.subjects})


@router.post("/learn/study-time")
async def learn_study_time(request: Request, ctx: AppContext = CTX):
    """LE-12: the active seconds a study page counted so far (``static/learn-shell.js``)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    _require_learn(ctx)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "The body is not JSON.") from None
    view = body.get("view") if isinstance(body, dict) else None
    seconds = body.get("seconds") if isinstance(body, dict) else None
    if not isinstance(seconds, int) or isinstance(seconds, bool):
        raise HTTPException(400, "seconds must be a whole number.")
    kept = await asyncio.to_thread(_study_time(ctx).record, view, seconds)
    if kept is None:
        raise HTTPException(400, "No such page view.")
    return JSONResponse({"seconds": kept}, headers={"Cache-Control": "no-store"})


@router.get("/learn/progress.json")
async def learn_progress_export(ctx: AppContext = CTX):
    """His progress as JSON, to keep or move (it is his data). Before the subject routes."""
    _require_learn(ctx)
    data, subs, reviews, study, reading, sessions, helped, readings, written = await asyncio.gather(
        asyncio.to_thread(_store(ctx).export),
        asyncio.to_thread(_submissions(ctx).all),
        asyncio.to_thread(_reviews(ctx).export),
        asyncio.to_thread(_study_time(ctx).export),
        asyncio.to_thread(_reading(ctx).export),
        asyncio.to_thread(_sessions(ctx).export),
        asyncio.to_thread(ctx.learn_helper.store.export),
        asyncio.to_thread(ctx.learn_log.store.export),
        asyncio.to_thread(ctx.learn_code.export),
    )
    data["submissions"] = [sub.export() for sub in subs]
    data.update(reviews)
    data.update(study)
    data.update(reading)
    data.update(sessions)
    data.update(helped)
    data.update(readings)
    data.update(written)
    name = f"learn-progress-{time.strftime('%Y-%m-%d')}.json"
    return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                       "Cache-Control": "no-store"})


_SEARCH = SearchIndex()


@router.get("/learn/search.json")
async def learn_search_index(request: Request, ctx: AppContext = CTX):
    """LE-15: what the quick search (Ctrl+K) matches, built from the loaded course
    (``learn_search``). Before the subject routes. ``no-cache`` makes the browser ask
    every time, and the ETag lets it keep its copy (304) while the course is unchanged."""
    course = await _course(ctx)
    body, etag = await asyncio.to_thread(_SEARCH.get, course)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if etag in [tag.strip() for tag in request.headers.get("if-none-match", "").split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


# --- the review queue (LE-09) ---------------------------------------------------------

def _review_title(t: dict[str, str], found: Found) -> str:
    """Where a question comes from: "Topic · Part" for a check, "Topic · Quiz" for the quiz."""
    where = t["learn_phase_quiz"] if found.in_quiz or found.part is None else found.part.title
    return f"{found.topic.title} · {where}"


def review_when(t: dict[str, str], card: Card) -> str:
    """When a card just reviewed comes back."""
    if card.learned:
        return t["learn_review_learned"]
    return t["learn_review_tomorrow"] if card.box == 0 else t["learn_review_in_days"] % INTERVALS[card.box]


def _review_after(t: dict[str, str], found: Found, card: Card) -> str:
    """Under a graded review: the part to read again, when it comes back, and the next card."""
    when = review_when(t, card)
    part = found.part
    back = (f'<p class="learn-miss-links"><a href="/learn/{found.topic.subject}/{found.topic.id}/{part.id}">'
            f'{escape(t["learn_quiz_review_part"] % part.title)}</a></p>\n') if part else ""
    return (f'{back}<p class="learn-review-when">{escape(when)}</p>\n'
            f'<p class="learn-check-actions"><a class="btn" href="/learn/review" data-learn-next>'
            f'{escape(t["learn_next"])}</a></p>\n')


def _review_view(ctx: AppContext, course: Course, after: str) -> dict:
    """The review page: the question just reviewed, graded, or the first card due.

    ``after`` is ``subject/topic/question``. Runs in a thread (it syncs the database)."""
    t = ctx.t
    reviews = _reviews(ctx)
    queue = reviews.queue(course)
    render = _renderer(ctx, course)
    view: dict[str, Any] = {"queue": queue, "render": render, "graded": None, "question": None, "term": None}
    key = tuple(after.split("/"))
    found = all_questions(course).get(key) if len(key) == 3 else None
    last = reviews.last_review("question", *key) if found else None
    card = reviews.card("question", *key) if last else None
    if found is not None and last is not None and card is not None:
        render.topic = found.topic
        view["graded"] = Markup(render.question_graded(found.question, last[0], last[1],
                                                       title=_review_title(t, found),
                                                       after=_review_after(t, found, card)))
        return view
    first = queue.first
    if first is not None and first.found is not None:
        found = first.found
        render.topic = found.topic
        view["question"] = Markup(render.question_form(
            found.question, action="/learn/review/question", title=_review_title(t, found),
            hidden={"subject": found.topic.subject, "topic": found.topic.id, "question": found.question.id}))
    elif first is not None:
        view["term"] = first.term
    return view


@router.get("/learn/review", response_class=HTMLResponse)
async def learn_review(request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    view = await asyncio.to_thread(_review_view, ctx, course, request.query_params.get("after", ""))
    return ctx.page(request, "learn_review.html", "learn", course=course, **view)


@router.post("/learn/review/question")
async def learn_review_question(request: Request, ctx: AppContext = CTX):
    """One review of a question due today, graded here; then the page shows it graded."""
    form = await _form(request, ctx)
    course = await _course(ctx)
    subject_id, topic_id, question_id = (str(form.get(k, "")) for k in ("subject", "topic", "question"))
    found = all_questions(course).get((subject_id, topic_id, question_id))
    if found is None:
        raise HTTPException(404, "No such question.")
    question = found.question
    try:
        chosen = _chosen(ctx, found.topic, question, form.getlist("choice"))
    except ValueError:
        return RedirectResponse("/learn/review", status_code=303)
    card = await asyncio.to_thread(_reviews(ctx).review_question, course, subject_id, topic_id, question_id,
                                   chosen, grade(question, chosen))
    if card is None:         # not due (a second submit, Back): nothing stored
        return RedirectResponse("/learn/review", status_code=303)
    after = urlencode({"after": f"{subject_id}/{topic_id}/{question_id}"})
    return RedirectResponse(f"/learn/review?{after}#check-{question_id}", status_code=303)


@router.post("/learn/review/term")
async def learn_review_term(request: Request, ctx: AppContext = CTX):
    """He marks a term card himself: ``knew`` = 1 (he recalled it) or 0."""
    form = await _form(request, ctx)
    course = await _course(ctx)
    term = str(form.get("term", ""))
    if term not in course.library.glossary:
        raise HTTPException(404, "No such term in the glossary.")
    knew = str(form.get("knew", "")) == "1"
    await asyncio.to_thread(_reviews(ctx).review_term, course, term, knew)
    return RedirectResponse("/learn/review", status_code=303)


@router.post("/learn/review/add-term")
async def learn_review_add_term(request: Request, ctx: AppContext = CTX):
    """LE-14: "Add to review" on a term's card: the script sends ``{"term": id}`` with the
    ``X-Baton-CSRF`` header. The term waits in box 0 until tomorrow, like after a miss."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    course = await _course(ctx)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "The body is not JSON.") from None
    term = body.get("term") if isinstance(body, dict) else None
    if not isinstance(term, str):
        raise HTTPException(400, "term must be a glossary id.")
    card = await asyncio.to_thread(_reviews(ctx).add_term, course, term)
    if card is None:
        raise HTTPException(404, "No such term in the glossary.")
    return JSONResponse({"term": term, "due": card.due}, headers={"Cache-Control": "no-store"})


# --- the library (LE-03) --------------------------------------------------------

def _library_counts(course: Course) -> list[dict]:
    tabs: list[dict] = []
    if course.library.has_highlights():
        tabs.append({"kind": "highlights", "count": len(library_rows(course, "highlights")), "url": "/learn/library"})
    counts = {"glossary": len(course.library.glossary)}
    counts.update({kind: len(kind_entries(course, kind)) for kind in LIBRARY_KINDS[1:]})
    tabs.extend({"kind": kind, "count": counts[kind], "url": f"/learn/library/{kind}"} for kind in LIBRARY_KINDS)
    return tabs


def _library_kind(list_name: str) -> str:
    if list_name not in LIBRARY_KINDS:
        raise HTTPException(404, "No such list in the library.")
    return list_name


def _value_label(t: dict[str, str], kind: str, name: str, value) -> str | None:
    """Papers' kind and status, priority, and a resource's kind in the UI language; ``None`` otherwise."""
    if name == "priority" and isinstance(value, str):
        return t.get(f"learn_priority_{value}", value)
    if kind == "papers" and name in ("kind", "status") and isinstance(value, str):
        return t.get(f"learn_paper_{name}_{value}", value)
    if kind in ("resources", "highlights") and name == "kind" and isinstance(value, str):
        return kind_label(t, value)
    if name == "challenge_day" and value not in (None, ""):
        return t["learn_day"] % value
    return None


def _option_label(t: dict[str, str], kind: str, name: str, value: str) -> str:
    if name == "challenge_day" and value == "yes":
        return t["learn_in_challenge"]
    return _value_label(t, kind, name, value) or value


def _short_text(value: Any, limit: int = 160) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    if len(text) <= limit:
        return text
    return text[:limit - 1].rstrip(" ,.;:-") + "…"


def _library_page(request: Request, ctx: AppContext, course: Course, kind: str, form_action: str):
    t = ctx.t
    rows = library_rows(course, kind)
    options = filter_options(kind, rows)
    query = request.query_params
    filters = Filters(query.get("q", "")[:200], {name: query.get(name, "") for name in options})
    kept_rows = [(row, filters.keeps(row)) for row in rows]
    shown_count = sum(1 for _, kept in kept_rows if kept)
    groups = library_groups(kind, kept_rows, active_filter=filters.active)
    selects = [{"name": name, "label": t.get(f"learn_filter_{name}", name), "value": filters.chosen.get(name, ""),
                "options": [(value, _option_label(t, kind, name, value)) for value in values]}
               for name, values in options.items()]
    meta = {row.key: _row_meta(t, kind, row.entry) for row in rows if row.entry is not None}
    badges = {row.key: _row_badge(t, kind, row.entry) for row in rows if row.entry is not None}
    blurbs = {row.key: _row_blurb(kind, row.entry) for row in rows if row.entry is not None}
    webs = {row.key: web_address(row.entry.url) for row in rows if row.entry is not None}
    language = course.language
    names = {row.id: term_names(row.term, language) for row in rows if row.term is not None}
    return ctx.page(
        request, "learn_library.html", "learn", course=course, kind=kind, form_action=form_action,
        tabs=_library_counts(course), rows=kept_rows, groups=groups, shown_count=shown_count,
        filters=filters, selects=selects, meta=meta, badges=badges, blurbs=blurbs, webs=webs,
        names=names, langs=term_language(language), filter_fields=FILTER_FIELDS.get(kind, ()))


@router.get("/learn/library", response_class=HTMLResponse)
async def learn_library_home(request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    if course.library.has_highlights():
        return _library_page(request, ctx, course, "highlights", "/learn/library")
    return RedirectResponse("/learn/library/glossary", status_code=307)


@router.get("/learn/library/{list_name}", response_class=HTMLResponse)
async def learn_library(list_name: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    kind = _library_kind(list_name)
    return _library_page(request, ctx, course, kind, f"/learn/library/{kind}")


def _row_badge(t: dict[str, str], kind: str, entry: Entry) -> str:
    """Kind pill on mixed lists (highlights and resources); redundant on single-kind tabs."""
    if kind in ("highlights", "resources"):
        return kind_label(t, entry.kind)
    return ""


def _row_meta(t: dict[str, str], kind: str, entry: Entry) -> list[str]:
    """The quiet line under a title: authors, year, status/topics, or paper filters."""
    f = entry.fields
    out = []
    who = f.get("authors") or f.get("author")
    if isinstance(who, str) and who:
        out.append(who)
    if f.get("year") not in (None, ""):
        out.append(str(f["year"]))
    if kind == "papers" or (kind == "highlights" and entry.kind == "paper"):
        for name in ("kind", "status", "challenge_day"):
            label = _value_label(t, "papers", name, f.get(name))
            if label:
                out.append(label)
    else:
        status = _short_text(f.get("status"), 90)
        if status:
            out.append(status)
        topics = _short_text(f.get("topics"), 90)
        if topics:
            out.append(topics)
    return out


def _row_blurb(kind: str, entry: Entry) -> str:
    """Short one-line description under a library row (``what``, or ``summary`` on highlighted papers)."""
    what = _short_text(entry.fields.get("what"), 180)
    if what:
        return what
    if kind == "highlights" and entry.kind == "paper":
        return _short_text(entry.fields.get("summary"), 180)
    return ""


def _entry_rows(t: dict[str, str], kind: str, entry: Entry) -> list[dict]:
    """Every field of an entry as written, in its order; known fields get a UI label."""
    rows = []
    for name, value in entry.fields.items():
        if name == "title" or value is None or value == "" or value == [] or (kind == "papers" and name == "record"):
            continue                                           # ``record`` has a section of its own
        label = _value_label(t, kind, name, value)
        rows.append({"name": name, "label": t.get(f"learn_field_{name}", name),
                     "html": escape(label) if label is not None else value_html(value), "lang": ""})
    return rows


def _term_rows(t: dict[str, str], course: Course, term: Term) -> list[dict]:
    """A glossary term: Spanish, English, definition, related terms, note, then any other field."""
    glossary = course.library.glossary
    rows = []
    for name, value in term.fields.items():
        if value is None or value == "" or value == []:
            continue
        if name == "see" and isinstance(value, list):
            links = [f'<a href="{escape(library_url("", s))}">{escape(term_names(glossary[s], course.language)[0])}</a>'
                     if s in glossary else str(escape(s)) for s in value]
            html = Markup(", ".join(links))
        else:
            html = value_html(value)
        rows.append({"name": name, "label": t.get(f"learn_field_{name}", name), "html": html,
                     "lang": name if name in ("es", "en") else ""})
    return rows


@router.get("/learn/library/{list_name}/{entry_id}", response_class=HTMLResponse)
async def learn_library_entry(list_name: str, entry_id: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    kind = _library_kind(list_name)
    t = ctx.t
    cited = citations(course, _phase_titles(t))
    if kind == "glossary":
        term = course.library.glossary.get(entry_id)
        if term is None:
            raise HTTPException(404, "No such term in the glossary.")
        name, other = term_names(term, course.language)
        items = [{"title": name, "other": other, "rows": _term_rows(t, course, term),
                  "cited": cited.get(("", term.id), []), "kind": ""}]
    else:
        found = [e for e in kind_entries(course, kind) if e.id == entry_id]
        if not found:
            raise HTTPException(404, "No such entry in the library.")
        # Two resources of different kinds may share an id; the page shows both.
        items = [{"title": e.title, "other": "", "rows": _entry_rows(t, kind, e), "cited": cited.get((e.kind, e.id), []),
                  "kind": kind_label(t, e.kind) if kind == "resources" else ""} for e in found]
        if kind == "papers":        # LE-26: its explanation, or the button that asks for one
            log = {row.paper: row for row in log_of(course, await asyncio.to_thread(ctx.learn_log.all)) if row.paper}
            for item, entry in zip(items, found, strict=True):
                row = log.get(entry.id)
                item["record"] = _renderer(ctx, course).markdown(entry.fields.get("record") or "")
                item["reading"], item["keep"] = row and row.reading, entry.id if row and not row.reading else ""
                item["explain"] = web_address(entry.fields.get("url")) if ctx.learn_log.on else ""
    return ctx.page(request, "learn_entry.html", "learn", course=course, kind=kind, items=items,
                    langs=term_language(course.language))


# --- subjects and topics ------------------------------------------------------------

@router.get("/learn/{subject_id}", response_class=HTMLResponse)
async def learn_subject(subject_id: str, request: Request, ctx: AppContext = CTX):
    """LE-13: the subject page (docs/learn-redesign.md, "Subject"): the ring with both numbers,
    the goal, what counts, and the path of topics with the four phases of the current one."""
    course = await _course(ctx)
    subject = _subject(course, subject_id)
    snap, (sent, corrected), queue = await asyncio.gather(
        _snapshot(ctx),
        _sent_and_corrected(ctx, subject.id),
        asyncio.to_thread(_reviews(ctx).queue, course),
    )
    titles = _phase_titles(ctx.t)
    topics = [t for t in subject.topics if isinstance(t, Topic)]
    progress = {(t.subject, t.id): topic_progress(t, snap, titles) for t in topics}
    evidence = {(t.subject, t.id): topic_evidence(t, snap, corrected) for t in topics}
    scores = {key: topic_score(ev) for key, ev in evidence.items()}
    numbers = subject_numbers(subject, scores)
    current = current_topic(subject, snap, progress)
    phase_urls = {}
    if current is not None:
        phase_urls = {p["key"]: p["url"] for p in _phases(current, steps(current, titles), ctx.t)}
    due: dict[tuple[str, str], int] = {}
    for item in queue.questions:
        if item.card.subject == subject.id:
            key = (item.card.subject, item.card.topic)
            due[key] = due.get(key, 0) + 1
    return ctx.page(request, "learn_subject.html", "learn", course=course, subject=subject,
                    render=PartRenderer(course, ctx.t), number=course.subjects.index(subject) + 1,
                    numbers=numbers, demonstrated=shown(numbers.demonstrated), seen=shown(numbers.seen),
                    count_planned=COUNT_PLANNED_TOPICS,
                    path=subject_path(subject, scores, evidence, current, due, sent, phase_urls, titles))


@router.get("/learn/{subject_id}/{topic_id}", response_class=HTMLResponse)
async def learn_topic(subject_id: str, topic_id: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    subject, topic = _topic(course, subject_id, topic_id)
    return _topic_page(request, ctx, course, subject, topic, "topic",
                       snap=await _topic_snapshot(ctx, subject.id, topic.id))


@router.get("/learn/{subject_id}/{topic_id}/phase/{phase}", response_class=HTMLResponse)
async def learn_phase(subject_id: str, topic_id: str, phase: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    subject, topic = _topic(course, subject_id, topic_id)
    present = {"reading-check": topic.reading_check is not None, "exercises": bool(topic.exercises),
               "quiz": bool(topic.quiz)}
    if not present.get(phase):
        raise HTTPException(404, "This topic has no such phase.")
    extra: dict[str, Any] = {}
    if phase in ("reading-check", "exercises"):
        # The attempts first: a correction is saved after its mark (learn_correct.py), so read the other way round,
        # or both at once, a correction that arrives in between is drawn with its step not done.
        extra["answers"] = await asyncio.to_thread(_submissions(ctx).of_topic, subject.id, topic.id)
        snap = await _topic_snapshot(ctx, subject.id, topic.id)
    elif phase == "quiz":
        render = _renderer(ctx, course, topic=topic)
        snap, extra = await asyncio.gather(
            _topic_snapshot(ctx, subject.id, topic.id),
            asyncio.to_thread(_quiz_view, ctx, topic, render, request.query_params),
        )
        extra["render"] = render
    else:
        snap = await _topic_snapshot(ctx, subject.id, topic.id)
    return _topic_page(request, ctx, course, subject, topic, phase, phase, snap=snap, **extra)


@router.get("/learn/{subject_id}/{topic_id}/widget/{src:path}")
async def learn_widget(subject_id: str, topic_id: str, src: str, request: Request, ctx: AppContext = CTX):
    """LE-05: a widget file, for the page's sandboxed frame (docs/learning.md#security).

    Only a ``src`` one of the topic's parts names, still inside the topic folder
    when served (``learn_widgets.widget_file``); every refusal is the same 404."""
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    info = await asyncio.to_thread(widget_stat, topic, src)
    if info is None:
        raise HTTPException(404, "No such widget.")
    path, etag = info
    headers = {**WIDGET_HEADERS, "ETag": etag}
    if etag in [tag.strip() for tag in request.headers.get("if-none-match", "").split(",")]:
        return Response(status_code=304, headers=headers)
    try:
        body = await asyncio.to_thread(path.read_bytes)
    except OSError:
        raise HTTPException(404, "No such widget.") from None
    return Response(body, media_type="text/html; charset=utf-8", headers=headers)


# --- runnable blocks (LE-07) -------------------------------------------------------------

_INDEX = re.compile(r"[0-9]{1,4}")
_NO_STORE = {"Cache-Control": "no-store"}


def _runner(ctx: AppContext):
    if ctx.learn_runner is None:
        raise HTTPException(404, "Runnable blocks are off.")
    return ctx.learn_runner


def _run_message(t: dict[str, str], key: str, detail: str = "") -> str:
    text = t.get(key) or t["learn_run_failed"]
    return text % (detail or "?") if "%s" in text else text


def _run_status(t: dict[str, str], status: Status) -> dict:
    message = "" if status.ready else _run_message(t, state_key(status.state), status.detail)
    if status.build_failed:
        message = f"{message} {t['learn_run_build_failed']}".strip()
    return {"ready": status.ready, "state": status.state, "message": message, "can_build": status.can_build,
            "building": status.state == "building", "build": t["learn_run_build"]}


def _refused(t: dict[str, str], exc: Refused) -> JSONResponse:
    return JSONResponse({"error": _run_message(t, exc.key, exc.detail), "state": exc.state},
                        status_code=exc.status, headers=_NO_STORE)


@router.get("/learn/{subject_id}/{topic_id}/run/status")
async def learn_run_status(subject_id: str, topic_id: str, ctx: AppContext = CTX):
    """Can this computer run the topic's blocks now, and if not, why (in his language)."""
    course = await _course(ctx)
    _topic(course, subject_id, topic_id)
    status = await asyncio.to_thread(_runner(ctx).status, course.root)
    return JSONResponse(_run_status(ctx.t, status), headers=_NO_STORE)


@router.post("/learn/{subject_id}/{topic_id}/run/build")
async def learn_run_build(subject_id: str, topic_id: str, request: Request, ctx: AppContext = CTX):
    """Build the runner image, because he pressed the button (never on a run)."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    course = await _course(ctx)
    _topic(course, subject_id, topic_id)
    try:
        status = await asyncio.to_thread(_runner(ctx).start_build, course.root)
    except Refused as exc:
        return _refused(ctx.t, exc)
    return JSONResponse(_run_status(ctx.t, status), status_code=202, headers=_NO_STORE)


@router.post("/learn/{subject_id}/{topic_id}/run/{part_id}/{index}")
async def learn_run(subject_id: str, topic_id: str, part_id: str, index: str, request: Request,
                    ctx: AppContext = CTX):
    """Run one block: ``{"sha": "<hex>"}`` names it with the position in the address.

    No code is read from the request. The answer is the result drawn by the server
    (``PartRenderer.run_result``: the output escaped) plus how it ended."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "The body is not JSON.") from None
    course = await _course(ctx)
    runner = _runner(ctx)
    try:
        ref = block_ref(subject_id, topic_id, part_id, int(index) if _INDEX.fullmatch(index) else -1,
                        body.get("sha") if isinstance(body, dict) else None)
        result = await asyncio.to_thread(runner.run, course, ref)
    except Refused as exc:
        return _refused(ctx.t, exc)
    html = PartRenderer(course, ctx.t).run_result(result, runner.limits)
    return JSONResponse({"exit": result.exit_code, "timed_out": result.timed_out, "truncated": result.truncated,
                         "seconds": round(result.seconds, 2), "html": html}, headers=_NO_STORE)


# --- code he writes (LE-22) ----------------------------------------------------------------

@router.post("/learn/{subject_id}/{topic_id}/code/{part_id}/{item}")
@router.post("/learn/{subject_id}/{topic_id}/code/{part_id}/{item}/{what}")
async def learn_his_code(subject_id: str, topic_id: str, part_id: str, item: str, request: Request,
                         what: str = "check", ctx: AppContext = CTX):
    """``{"sha", "code"}``: try his code (nothing after the id), ``keep`` it as it is, or ask for a ``hint``."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if what not in ("check", "keep", "hint"):
        raise HTTPException(404, "Not found.")
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "The body is not JSON.") from None
    body = body if isinstance(body, dict) else {}
    course, runner, store = await _course(ctx), _runner(ctx), ctx.learn_code
    where = (subject_id, topic_id, part_id, item)
    render = PartRenderer(course, ctx.t)
    try:
        topic, block = await asyncio.to_thread(learn_code.find_code, course, *where, body.get("sha"))
        if what == "hint":
            tried = await asyncio.to_thread(store.hint, where, len(block.hints))
            return JSONResponse({"html": render.code_hints(block, tried.hints), "more": tried.hints < len(block.hints),
                                 "label": render.hint_label(block, tried.hints) if block.hints else ""}, headers=_NO_STORE)
        code = learn_code.his_code(body.get("code"))
        # Kept before it runs: what he wrote is there whatever happens to the run.
        await asyncio.to_thread(store.keep, where, code)
        if what == "keep":
            return JSONResponse({"ok": True}, headers=_NO_STORE)
        report = await asyncio.to_thread(learn_code.check, runner, course, topic, part_id, block, code)
    except Refused as exc:
        return _refused(ctx.t, exc)
    tried = await asyncio.to_thread(store.tried, where, code, report.passed)
    return JSONResponse({"passed": report.passed, "html": render.code_report(block, report, runner.limits),
                         "done": ctx.t["learn_code_done"] % day(tried.passed_at) if tried.passed_at else ""}, headers=_NO_STORE)


@router.get("/learn/{subject_id}/{topic_id}/{part_id}", response_class=HTMLResponse)
async def learn_part(subject_id: str, topic_id: str, part_id: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    subject, topic = _topic(course, subject_id, topic_id)
    part = topic.part(part_id)
    if part is None:
        raise HTTPException(404, "No such part.")
    reading = _reading(ctx)
    snap, note, position, read, (_, corrected), written = await asyncio.gather(
        _topic_snapshot(ctx, subject.id, topic.id),
        asyncio.to_thread(reading.note, subject.id, topic.id, part.id),
        asyncio.to_thread(reading.position, subject.id, topic.id, part.id),
        asyncio.to_thread(reading.sections, subject.id, topic.id, part.id),
        _sent_and_corrected(ctx, subject.id, topic.id),
        asyncio.to_thread(ctx.learn_code.of_part, subject.id, topic.id, part.id),
    )
    # No-script reply to an answer: this one check is shown graded, from what was stored.
    graded = {}
    checked = request.query_params.get("checked", "")
    answer = snap.last.get((subject.id, topic.id, checked))
    if answer is not None and any(q.id == checked for q in part.checks):
        graded[checked] = answer
    # LE-08: "Ask about this part" opens a chat with the part attached (routes/chat.py builds it).
    ask = "/chat?" + urlencode({"agent": "claude-code", "learn": f"{subject.id}/{topic.id}/{part.id}"})
    # LE-13: the outline's two numbers, from the same rule as every ring.
    score = topic_score(topic_evidence(topic, snap, corrected))
    helper = await asyncio.to_thread(_help_panel, ctx, course, topic, part, snap,
                                     check=request.query_params.get("help", ""),
                                     failed=request.query_params.get("help_failed", ""))
    render = _renderer(ctx, course, topic=topic, graded=graded, tried=written)
    render.helper = helper is not None
    found = steps_of(course, topic, part)                   # LE-21
    return _topic_page(request, ctx, course, subject, topic, "part", part_id, snap=snap, render=render, ask_url=ask,
                       template="learn_part.html", note=note, position=position, part_steps=found, steps_read=read,
                       with_breaks=lambda html: with_breaks(html, found, ctx.t), max_note=MAX_NOTE, helper=helper,
                       demonstrated=shown(score.demonstrated), seen=shown(score.seen))


# --- LE-24: the helper --------------------------------------------------------------------

def _help_panel(ctx: AppContext, course: Course, topic: Topic, part: Part, snap: Snapshot, *,
                check: str = "", failed: str = "") -> dict | None:
    """What ``_learn_help.html`` draws, or ``None`` when there is no helper here.

    ``check`` is the question he asks from (only one he already answered) and ``failed``
    why the last question got no reply."""
    if ctx.learn_helper is None or not ctx.learn_helper.on:
        return None
    asked = next((q for q in part.checks if q.id == check and (topic.subject, topic.id, q.id) in snap.last), None)
    return {"exchanges": ctx.learn_helper.store.of_part(topic.subject, topic.id, part.id), "check": asked,
            "render": _renderer(ctx, course, topic=topic), "model": ctx.learn_helper.model,
            "failed": ctx.t.get(f"learn_help_why_{failed}", "") if failed else "",
            "max_question": MAX_QUESTION, "url": f"/learn/{topic.subject}/{topic.id}/help/{part.id}"}


def _help_page(ctx: AppContext, course: Course, topic: Topic, part: Part, snap: Snapshot, sent: set) -> Page:
    written = ctx.learn_code.of_part(topic.subject, topic.id, part.id) if part.codes else {}
    render = _renderer(ctx, course, topic=topic)
    where = (topic.subject, topic.id)
    drawn = "".join(render.block(block) for block in part.blocks if not isinstance(block, Question))
    titles = dict(_renderer(ctx, course, topic=topic).outline(part)[0])
    return Page(topic.subject, topic, part, part_text(part, render.reference_text), sections_text(drawn), titles,
                pending=[q for q in part.checks if (*where, q.id) not in snap.last],
                untried=[e for e in topic.exercises if (*where, "exercise", e.id) not in sent],
                unsolved=[c for c in part.codes if c.id not in written or not written[c.id].passed_at],
                language=course.language or ctx.lang, reader=course.reader)


@router.post("/learn/{subject_id}/{topic_id}/help/{part_id}")
async def learn_help(subject_id: str, topic_id: str, part_id: str, request: Request, ctx: AppContext = CTX):
    """LE-24: one question to the helper. JSON ``{"question", "quick", "section", "picked", "check"}``
    with the ``X-Baton-CSRF`` header (answered with the panel's exchanges), or a form without scripts.
    ``quick`` is one of the panel's three buttons, each a fixed question about his section."""
    is_json = _wants_json(request)
    if is_json:
        ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
        try:
            data = await request.json()
        except ValueError:
            raise HTTPException(400, "The body is not JSON.") from None
        data = data if isinstance(data, dict) else {}
    else:
        data = await _form(request, ctx)
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    part = _part_of(course, subject_id, topic_id, part_id)
    if ctx.learn_helper is None or not ctx.learn_helper.on:
        raise HTTPException(404, "There is no helper here.")
    question, picked = clean(str(data.get("question") or "")).strip(), clean(str(data.get("picked") or "")).strip()
    if len(question) > MAX_QUESTION:
        raise HTTPException(413, ctx.t["learn_help_too_long"] % MAX_QUESTION)
    if data.get("quick") in ("other", "example", "ask"):
        question = ctx.t[f"learn_help_say_{data.get('quick')}"]
    snap, (sent, _) = await asyncio.gather(_topic_snapshot(ctx, topic.subject, topic.id),
                                           _sent_and_corrected(ctx, topic.subject, topic.id))
    asked = next((q for q in part.checks if q.id == data.get("check")), None)
    answer = snap.last.get((topic.subject, topic.id, asked.id)) if asked else None
    graded = (asked, answer.chosen) if asked and answer else None     # a check he has not answered is not sent
    if not question and graded:
        question = ctx.t["learn_help_still"]
    back = f"/learn/{topic.subject}/{topic.id}/{part.id}"
    if not question:
        if is_json:
            return JSONResponse({"error": ctx.t["learn_help_empty"]}, status_code=400)
        return RedirectResponse(f"{back}#learn-help", status_code=303)

    def run():
        page = _help_page(ctx, course, topic, part, snap, sent)
        section = data.get("section")
        section = section if section in page.titles else ""
        return ctx.learn_helper.ask(page, question, section=section, picked=picked[:MAX_PICKED], graded=graded)

    failed = ""
    try:
        await asyncio.to_thread(run)
    except HelpUnavailable as exc:
        failed = exc.reason
    if is_json:
        if failed:
            return JSONResponse({"error": ctx.t[f"learn_help_why_{failed}"]}, status_code=503)
        panel = await asyncio.to_thread(_help_panel, ctx, course, topic, part, snap)
        html = ctx.templates.env.get_template("_learn_help.html").render(helper=panel)
        return JSONResponse({"html": html, "terms": panel["render"].term_data()},
                            headers={"Cache-Control": "no-store"})
    query = f"?help_failed={failed}" if failed else ""
    return RedirectResponse(f"{back}{query}#learn-help", status_code=303)


def _part_of(course: Course, subject_id: str, topic_id: str, part_id: str) -> Part:
    _, topic = _topic(course, subject_id, topic_id)
    part = topic.part(part_id)
    if part is None:
        raise HTTPException(404, "No such part.")
    return part


def _wants_json(request: Request) -> bool:
    return request.headers.get("content-type", "").split(";")[0].strip() == "application/json"


@router.post("/learn/{subject_id}/{topic_id}/note/{part_id}")
async def learn_note(subject_id: str, topic_id: str, part_id: str, request: Request, ctx: AppContext = CTX):
    """LE-14: his notes on a part. A form without scripts (answered with the part again), or
    JSON ``{"text": ...}`` with the ``X-Baton-CSRF`` header from the script."""
    is_json = _wants_json(request)
    if is_json:
        ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "The body is not JSON.") from None
        text = body.get("text") if isinstance(body, dict) else None
    else:
        text = (await _form(request, ctx)).get("text", "")
    if not isinstance(text, str):
        raise HTTPException(400, "text must be text.")
    course = await _course(ctx)
    _part_of(course, subject_id, topic_id, part_id)
    try:
        note = await asyncio.to_thread(_reading(ctx).save_note, subject_id, topic_id, part_id, text)
    except ValueError:
        raise HTTPException(413, ctx.t["learn_notes_too_long"] % MAX_NOTE) from None
    if is_json:
        return JSONResponse({"saved": True, "updated_at": note.updated if note else None},
                            headers={"Cache-Control": "no-store"})
    return RedirectResponse(f"/learn/{subject_id}/{topic_id}/{part_id}#learn-notes", status_code=303)


@router.post("/learn/{subject_id}/{topic_id}/position/{part_id}")
async def learn_position(subject_id: str, topic_id: str, part_id: str, request: Request, ctx: AppContext = CTX):
    """LE-14: where he is inside a part, ``{"section": id, "ratio": 0..1}``, sent by the page
    while he reads (``static/learn.js``) with the ``X-Baton-CSRF`` header. LE-21: ``"read"``, when
    it is there, are the sections whose end he has reached; one the part does not have is dropped."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "The body is not JSON.") from None
    found = valid_position(body.get("section"), body.get("ratio")) if isinstance(body, dict) else None
    if found is None:
        raise HTTPException(400, "section must be a section id and ratio a number from 0 to 1.")
    read = valid_sections(body.get("read", []))
    if read is None:
        raise HTTPException(400, "read must be a list of section ids.")
    course = await _course(ctx)
    part = _part_of(course, subject_id, topic_id, part_id)
    reading, key = _reading(ctx), (subject_id, topic_id, part_id)
    await asyncio.to_thread(reading.save_position, *key, *found)
    if read:
        _, topic = _topic(course, subject_id, topic_id)
        has = {step.id for step in await asyncio.to_thread(steps_of, course, topic, part)}
        await asyncio.to_thread(reading.mark_sections, *key, [one for one in read if one in has])
    return JSONResponse({"saved": True}, headers={"Cache-Control": "no-store"})


# --- progress (LE-04) --------------------------------------------------------------------

async def _form(request: Request, ctx: AppContext):
    """The posted form, after the form token and the Origin check."""
    form = await request.form()
    ctx.check_post(request, str(form.get("csrf", "")))
    return form


def _find_check(topic: Topic, question_id: str) -> tuple[Part, Question] | None:
    for part in written_parts(topic):
        for question in part.checks:
            if question.id == question_id:
                return part, question
    return None


@router.post("/learn/{subject_id}/{topic_id}/check/{question_id}")
async def learn_check(subject_id: str, topic_id: str, question_id: str, request: Request, ctx: AppContext = CTX):
    """Grade a check of a part. The script sends JSON and gets the graded block back;
    a form without scripts gets the part again with this check graded."""
    is_json = request.headers.get("content-type", "").split(";")[0].strip() == "application/json"
    if is_json:
        ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "The body is not JSON.") from None
        raw = body.get("chosen") if isinstance(body, dict) else None
    else:
        raw = (await _form(request, ctx)).getlist("choice")
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    found = _find_check(topic, question_id)
    if found is None:
        raise HTTPException(404, "No such check in this topic.")
    part, question = found
    part_url = f"/learn/{subject_id}/{topic_id}/{part.id}"
    try:
        chosen = _chosen(ctx, topic, question, raw)
    except ValueError:
        if is_json:
            return JSONResponse({"error": ctx.t["learn_check_choose"]}, status_code=400)
        return RedirectResponse(f"{part_url}#check-{question_id}", status_code=303)
    correct = grade(question, chosen)
    answer = await asyncio.to_thread(_store(ctx).record_answer, subject_id, topic_id, question.id, chosen, correct)
    if not correct:      # LE-09: into the review queue now, with the version he saw
        await asyncio.to_thread(_reviews(ctx).sync, course)
    if not is_json:
        return RedirectResponse(f"{part_url}?checked={question_id}#check-{question_id}", status_code=303)
    render = _renderer(ctx, course, topic=topic, graded={question.id: answer})
    render.helper = ctx.learn_helper is not None and ctx.learn_helper.on
    html = render.check_in(part, question)
    return JSONResponse({"correct": correct, "html": html, "terms": render.term_data()},
                        headers={"Cache-Control": "no-store"})


@router.post("/learn/{subject_id}/{topic_id}/mark")
async def learn_mark(subject_id: str, topic_id: str, request: Request, ctx: AppContext = CTX):
    """A part read at its stop, or the reading check or an exercise done (or undone)."""
    form = await _form(request, ctx)
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    kind, item = str(form.get("kind", "")), str(form.get("item", ""))
    base = f"/learn/{subject_id}/{topic_id}"
    if kind == "part" and topic.part(item):
        back = f"{base}/{item}#learn-stop"
    elif kind == "reading-check" and item == "reading-check" and topic.reading_check:
        back = f"{base}/phase/reading-check#{topic.reading_check.id}"
    elif kind == "exercise" and any(e.id == item for e in topic.exercises):
        back = f"{base}/phase/exercises#{item}"
    else:
        raise HTTPException(404, "Nothing to mark with that name.")
    done = str(form.get("done", "1")) != "0"
    await asyncio.to_thread(_store(ctx).set_mark, subject_id, topic_id, kind, item, done)
    if kind == "part" and done and str(form.get("go", "")) == "next":
        # LE-14: "Yes, next part" at the stop: on to the next step, or back to the subject after the last.
        _, following = neighbours(steps(topic, _phase_titles(ctx.t)), item)
        back = following.url if following else f"/learn/{subject_id}"
    return RedirectResponse(back, status_code=303)


# --- the topic quiz (LE-04) ------------------------------------------------------------------

def _quiz_url(topic: Topic, attempt: Attempt | None = None, after: str = "") -> str:
    url = f"/learn/{topic.subject}/{topic.id}/phase/quiz"
    if attempt is not None:
        url += f"?attempt={attempt.id}"
        if after:
            url += f"&after={after}"
    return url


@router.post("/learn/{subject_id}/{topic_id}/quiz/start")
async def learn_quiz_start(subject_id: str, topic_id: str, request: Request, ctx: AppContext = CTX):
    await _form(request, ctx)
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    if not topic.quiz:
        raise HTTPException(404, "This topic has no quiz.")
    attempt = await asyncio.to_thread(_store(ctx).start_quiz, subject_id, topic_id, [q.id for q in topic.quiz])
    return RedirectResponse(_quiz_url(topic, attempt), status_code=303)


@router.post("/learn/{subject_id}/{topic_id}/quiz/answer")
async def learn_quiz_answer(subject_id: str, topic_id: str, request: Request, ctx: AppContext = CTX):
    form = await _form(request, ctx)
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    store = _store(ctx)
    try:
        attempt_id = int(str(form.get("attempt", "")))
    except ValueError:
        raise HTTPException(400, "No attempt.") from None
    attempt = await asyncio.to_thread(store.attempt, subject_id, topic_id, attempt_id)
    if attempt is None:
        raise HTTPException(404, "No such attempt.")
    questions = {q.id: q for q in topic.quiz}
    question = questions.get(str(form.get("question", "")))
    if question is None or question.id not in attempt.questions or attempt.finished:
        return RedirectResponse(_quiz_url(topic, attempt), status_code=303)
    try:
        chosen = _chosen(ctx, topic, question, form.getlist("choice"))
    except ValueError:
        return RedirectResponse(_quiz_url(topic, attempt), status_code=303)
    correct = grade(question, chosen)
    await asyncio.to_thread(store.answer_quiz, attempt, question.id, chosen, correct, set(questions))
    if not correct:      # LE-09: into the review queue now, with the version he saw
        await asyncio.to_thread(_reviews(ctx).sync, course)
    return RedirectResponse(_quiz_url(topic, attempt, question.id) + f"#check-{question.id}", status_code=303)


def _quiz_view(ctx: AppContext, topic: Topic, render: PartRenderer, query) -> dict:
    """What the quiz page shows: the start, one question, the answer to the last one, or the score.

    Runs in a thread (it reads the database)."""
    t = ctx.t
    store = _store(ctx)
    questions = {q.id: q for q in topic.quiz}
    present = set(questions)
    attempt = None
    try:
        wanted = int(query.get("attempt", ""))
    except ValueError:
        wanted = None
    if wanted is not None:
        attempt = store.attempt(topic.subject, topic.id, wanted)
    if attempt is None and wanted is None:
        attempt = store.open_attempt(topic.subject, topic.id)
    if attempt is None:
        return {"quiz": {"mode": "start", "count": len(topic.quiz)}}
    store.settle(attempt, present)
    asked = [q for q in attempt.questions if q in present]
    after = query.get("after", "")
    if after in attempt.answers and after in present:
        answer = attempt.answers[after]
        pending = attempt.pending(present)
        label = t["learn_quiz_next"] if pending else t["learn_quiz_see_score"]
        follow = (f'<p class="learn-check-actions"><a class="btn" href="{escape(_quiz_url(topic, attempt))}"'
                  f' data-learn-next>{escape(label)}</a></p>\n')
        number = asked.index(after) + 1
        html = render.question_graded(questions[after], answer.chosen, answer.correct,
                                      title=t["learn_quiz_question"] % (number, len(asked)), after=follow)
        return {"quiz": {"mode": "answered", "html": Markup(html), "attempt": attempt}}
    if attempt.finished:
        misses = []
        for qid in asked:
            answer = attempt.answers.get(qid)
            if answer is None or answer.correct:
                continue
            question = questions[qid]
            part = topic.part(question.part) if question.part else None
            terms = [Markup(render.reference(Reference("", term))) for term in question.terms
                     if term in render.course.library.glossary]
            misses.append({"prompt": render.inline(question.prompt),
                           "part": {"title": part.title, "url": f"/learn/{topic.subject}/{topic.id}/{part.id}"}
                           if part else None, "terms": terms})
        return {"quiz": {"mode": "score", "attempt": attempt, "misses": misses}}
    pending = attempt.pending(present)
    qid = pending[0]
    html = render.question_form(questions[qid], action=f"/learn/{topic.subject}/{topic.id}/quiz/answer",
                                title=t["learn_quiz_question"] % (asked.index(qid) + 1, len(asked)),
                                hidden={"attempt": attempt.id, "question": qid})
    return {"quiz": {"mode": "question", "html": Markup(html), "attempt": attempt}}


# --- answers corrected by an agent (LE-08) ------------------------------------------------------

def _statement(topic: Topic, kind: str, item: str) -> Exercise:
    """The reading check or one exercise of ``topic``; 404 for anything else."""
    if kind == "reading-check" and item == "reading-check" and topic.reading_check:
        return topic.reading_check
    if kind == "exercise":
        found = next((e for e in topic.exercises if e.id == item), None)
        if found is not None:
            return found
    raise HTTPException(404, "No such statement in this topic.")


def _statement_page(topic: Topic, kind: str) -> str:
    phase = "reading-check" if kind == "reading-check" else "exercises"
    return f"/learn/{topic.subject}/{topic.id}/phase/{phase}"


def answers_html(ctx: AppContext, course: Course, topic: Topic, exercise: Exercise, kind: str, subs,
                 snap: Snapshot) -> str:
    """The attempts under one statement, the form for the next one and its mark (``_learn_answer.html``)."""
    render = PartRenderer(course, ctx.t, topic=topic, csrf=ctx.csrf_token)
    unit = topic_progress(topic, snap, _phase_titles(ctx.t)).unit(kind, exercise.id)
    return ctx.templates.env.get_template("_learn_answer.html").render(
        topic=topic, exercise=exercise, kind=kind, subs=subs, unit=unit, render=render)


@router.post("/learn/{subject_id}/{topic_id}/answer")
async def learn_answer(subject_id: str, topic_id: str, request: Request, ctx: AppContext = CTX):
    """A new attempt at the reading check or an exercise: stored, then sent for correction."""
    form = await _form(request, ctx)
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    kind, item = str(form.get("kind", "")), str(form.get("item", ""))
    exercise = _statement(topic, kind, item)
    fields = {name: clean(str(form.get(name, ""))) for name in ("answer", "code", "output")}
    if any(len(value) > MAX_FIELD for value in fields.values()):
        raise HTTPException(413, ctx.t["learn_answer_too_long"] % MAX_FIELD)
    if exercise.kind != "code":
        fields["code"] = fields["output"] = ""
    back = f"{_statement_page(topic, kind)}#answers-{exercise.id}"
    needed = fields["code"] if exercise.kind == "code" else fields["answer"]
    if not needed.strip() or ctx.learn_corrector is None:
        return RedirectResponse(back, status_code=303)
    await asyncio.to_thread(ctx.learn_corrector.submit, topic, exercise, kind, fields["answer"], fields["code"],
                            fields["output"], course.language or ctx.lang)
    return RedirectResponse(back, status_code=303)


@router.post("/learn/{subject_id}/{topic_id}/answer/{sub_id}/correct")
async def learn_answer_again(subject_id: str, topic_id: str, sub_id: int, request: Request, ctx: AppContext = CTX):
    """Send an attempt that waits for its correction again."""
    await _form(request, ctx)
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    sub = await asyncio.to_thread(_submissions(ctx).get, sub_id)
    if sub is None or (sub.subject, sub.topic) != (subject_id, topic_id):
        raise HTTPException(404, "No such attempt.")
    exercise = _statement(topic, sub.kind, sub.item)
    if sub.state == "waiting" and ctx.learn_corrector is not None:
        await asyncio.to_thread(ctx.learn_corrector.start, topic, exercise, sub, course.language or ctx.lang)
    return RedirectResponse(f"{_statement_page(topic, sub.kind)}#answers-{exercise.id}", status_code=303)


@router.get("/learn/{subject_id}/{topic_id}/answers/{kind}/{item}")
async def learn_answers(subject_id: str, topic_id: str, kind: str, item: str, ctx: AppContext = CTX):
    """The attempts under one statement, drawn again: the page asks while one is being corrected."""
    course = await _course(ctx)
    _, topic = _topic(course, subject_id, topic_id)
    exercise = _statement(topic, kind, item)
    subs = await asyncio.to_thread(_submissions(ctx).of_item, subject_id, topic_id, kind, exercise.id)
    return JSONResponse({"correcting": bool(subs) and subs[-1].state == "correcting",
                         "html": answers_html(ctx, course, topic, exercise, kind, subs, await _snapshot(ctx))},
                        headers={"Cache-Control": "no-store"})
