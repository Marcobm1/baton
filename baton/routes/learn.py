"""Learn section pages: /learn, a subject, a topic, its parts and phases (LE-02), the library (LE-03).

The course comes from ``ctx.learning`` (``learn_pages.CourseCache``), already parsed
by ``baton/learning.py``; ``learn_render.PartRenderer`` turns it into HTML. No route
here reads a file from the content folder, so nothing in it (a rubric above all)
can be served by naming it in a URL: every page is built from the loaded objects,
and a rubric is only ever a path on an ``Exercise`` that no template uses.

The library routes come before the subject routes: FastAPI tries routes in order,
and ``/learn/{subject_id}`` would otherwise answer ``/learn/library``. The loader
reports a subject folder named ``library`` or ``review``.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup, escape

from ..learn_pages import (FILTER_FIELDS, FIRST_PROBLEMS, LIBRARY_KINDS, PHASES, Filters, citations,
                           continue_topic, filter_options, kind_entries, library_rows, library_url,
                           neighbours, steps, term_language, term_names, topic_resources, usable,
                           written_parts)
from ..learn_render import PartRenderer, value_html
from ..learning import Course, Entry, Subject, Term, Topic
from .deps import CTX, AppContext

router = APIRouter()


async def _course(ctx: AppContext) -> Course:
    cache = ctx.learning
    if cache is None or not cache.enabled:
        raise HTTPException(404, "The Learn section is off: BATON_LEARNING_DIR is not set.")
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


def _topic_page(request: Request, ctx: AppContext, course: Course, subject: Subject, topic: Topic,
                view: str, current: str = "", **extra):
    t = ctx.t
    all_steps = steps(topic, _phase_titles(t))
    prev_step, next_step = neighbours(all_steps, current) if current else (None, None)
    step = next((s for s in all_steps if s.key == current), None)
    return ctx.page(
        request, "learn_topic.html", "learn", course=course, subject=subject, topic=topic, view=view,
        steps=all_steps, step=step, prev_step=prev_step, next_step=next_step,
        phases=_phases(topic, all_steps, t), current_phase=step.phase if step else "",
        parts_total=len(written_parts(topic)), resources=_resources(course, topic, t),
        render=PartRenderer(course, t), **extra)


@router.get("/learn", response_class=HTMLResponse)
async def learn_home(request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    return ctx.page(
        request, "learn.html", "learn", course=course, usable=usable(course),
        problems=course.problems[:FIRST_PROBLEMS], more=max(0, len(course.problems) - FIRST_PROBLEMS),
        next_topic=continue_topic(course), library=_library_counts(course))


# --- the library (LE-03) --------------------------------------------------------

def _library_counts(course: Course) -> list[dict]:
    counts = {"glossary": len(course.library.glossary)}
    counts.update({kind: len(kind_entries(course, kind)) for kind in LIBRARY_KINDS[1:]})
    return [{"kind": kind, "count": counts[kind], "url": f"/learn/library/{kind}"} for kind in LIBRARY_KINDS]


def _library_kind(list_name: str) -> str:
    if list_name not in LIBRARY_KINDS:
        raise HTTPException(404, "No such list in the library.")
    return list_name


def _value_label(t: dict[str, str], kind: str, name: str, value) -> str | None:
    """Papers' kind and status and a resource's kind, in the UI language; ``None`` for any other value."""
    if kind == "papers" and name in ("kind", "status") and isinstance(value, str):
        return t.get(f"learn_paper_{name}_{value}", value)
    if kind == "resources" and name == "kind" and isinstance(value, str):
        return kind_label(t, value)
    if name == "challenge_day" and value not in (None, ""):
        return t["learn_day"] % value
    return None


def _option_label(t: dict[str, str], kind: str, name: str, value: str) -> str:
    if name == "challenge_day" and value == "yes":
        return t["learn_in_challenge"]
    return _value_label(t, kind, name, value) or value


@router.get("/learn/library", response_class=HTMLResponse)
async def learn_library_home(ctx: AppContext = CTX):
    await _course(ctx)
    return RedirectResponse("/learn/library/glossary", status_code=307)


@router.get("/learn/library/{list_name}", response_class=HTMLResponse)
async def learn_library(list_name: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    kind = _library_kind(list_name)
    t = ctx.t
    rows = library_rows(course, kind)
    options = filter_options(kind, rows)
    query = request.query_params
    filters = Filters(query.get("q", "")[:200], {name: query.get(name, "") for name in options})
    shown = filters.apply(rows)
    selects = [{"name": name, "label": t.get(f"learn_filter_{name}", name), "value": filters.chosen.get(name, ""),
                "options": [(value, _option_label(t, kind, name, value)) for value in values]}
               for name, values in options.items()]
    meta = {row.id: _row_meta(t, kind, row.entry) for row in rows if row.entry is not None}
    language = course.language
    names = {row.id: term_names(row.term, language) for row in rows if row.term is not None}
    return ctx.page(
        request, "learn_library.html", "learn", course=course, kind=kind, tabs=_library_counts(course),
        rows=[(row, filters.keeps(row)) for row in rows], shown_count=len(shown), filters=filters, selects=selects,
        meta=meta, names=names, langs=term_language(language), filter_fields=FILTER_FIELDS.get(kind, ()))


def _row_meta(t: dict[str, str], kind: str, entry: Entry) -> list[str]:
    """The quiet line under a title: kind, authors, year and the paper fields the list can filter by."""
    f = entry.fields
    out = []
    if kind == "resources":
        out.append(kind_label(t, entry.kind))
    who = f.get("authors") or f.get("author")
    if isinstance(who, str) and who:
        out.append(who)
    if f.get("year") not in (None, ""):
        out.append(str(f["year"]))
    if kind == "papers":
        for name in ("kind", "status", "challenge_day"):
            label = _value_label(t, kind, name, f.get(name))
            if label:
                out.append(label)
    return out


def _entry_rows(t: dict[str, str], kind: str, entry: Entry) -> list[dict]:
    """Every field of an entry as written, in its order; known fields get a UI label."""
    rows = []
    for name, value in entry.fields.items():
        if name == "title" or value is None or value == "" or value == []:
            continue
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
    return ctx.page(request, "learn_entry.html", "learn", course=course, kind=kind, items=items,
                    langs=term_language(course.language))


# --- subjects and topics ------------------------------------------------------------

@router.get("/learn/{subject_id}", response_class=HTMLResponse)
async def learn_subject(subject_id: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    subject = _subject(course, subject_id)
    return ctx.page(request, "learn_subject.html", "learn", course=course, subject=subject,
                    render=PartRenderer(course, ctx.t))


@router.get("/learn/{subject_id}/{topic_id}", response_class=HTMLResponse)
async def learn_topic(subject_id: str, topic_id: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    subject, topic = _topic(course, subject_id, topic_id)
    return _topic_page(request, ctx, course, subject, topic, "topic")


@router.get("/learn/{subject_id}/{topic_id}/phase/{phase}", response_class=HTMLResponse)
async def learn_phase(subject_id: str, topic_id: str, phase: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    subject, topic = _topic(course, subject_id, topic_id)
    present = {"reading-check": topic.reading_check is not None, "exercises": bool(topic.exercises),
               "quiz": bool(topic.quiz)}
    if not present.get(phase):
        raise HTTPException(404, "This topic has no such phase.")
    return _topic_page(request, ctx, course, subject, topic, phase, phase)


@router.get("/learn/{subject_id}/{topic_id}/{part_id}", response_class=HTMLResponse)
async def learn_part(subject_id: str, topic_id: str, part_id: str, request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    subject, topic = _topic(course, subject_id, topic_id)
    if topic.part(part_id) is None:
        raise HTTPException(404, "No such part.")
    return _topic_page(request, ctx, course, subject, topic, "part", part_id)
