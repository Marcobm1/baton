"""Learn section pages (LE-02): /learn, a subject, a topic, its parts and phases.

The course comes from ``ctx.learning`` (``learn_pages.CourseCache``), already parsed
by ``baton/learning.py``; ``learn_render.PartRenderer`` turns it into HTML. No route
here reads a file from the content folder, so nothing in it (a rubric above all)
can be served by naming it in a URL: every page is built from the loaded objects,
and a rubric is only ever a path on an ``Exercise`` that no template uses.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from ..learn_pages import FIRST_PROBLEMS, PHASES, continue_topic, neighbours, steps, usable, written_parts
from ..learn_render import PartRenderer
from ..learning import Course, Entry, Subject, Topic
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


def _resources(course: Course, topic: Topic) -> list[dict]:
    """``resources`` of topic.yml are always ``kind:id`` library entries (the loader checks it)."""
    out = []
    for ref in topic.resources:
        found = course.library.find(ref.kind, ref.id)
        if isinstance(found, Entry):
            who = found.fields.get("authors") or found.fields.get("author") or ""
            out.append({"kind": ref.kind, "title": found.title, "url": found.url,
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
        parts_total=len(written_parts(topic)), resources=_resources(course, topic),
        render=PartRenderer(course, t), **extra)


@router.get("/learn", response_class=HTMLResponse)
async def learn_home(request: Request, ctx: AppContext = CTX):
    course = await _course(ctx)
    return ctx.page(
        request, "learn.html", "learn", course=course, usable=usable(course),
        problems=course.problems[:FIRST_PROBLEMS], more=max(0, len(course.problems) - FIRST_PROBLEMS),
        next_topic=continue_topic(course))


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
