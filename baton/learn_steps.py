"""Learn section (LE-21): a part read by its sections, each a step of a few minutes.

A part of 40 minutes was one step, and "Continue" asked for all of it. Its ``##`` sections take
about 5, so they are the steps: the reading outline lists them with their minutes and a mark on the
ones he has read, home names the next one, and between two of them he can leave it there.

The content does not change: the sections, their ids and how long each one is come from the text the
page draws (``PartRenderer.outline``), and its minutes are its share of the part's. A part with less
than two sections has no steps and is read as before.

**A section read is a mark of place, never progress.** The page marks it when its end has been on the
screen and he spent some time in it (``static/learn.js``); the rings and the parts read know nothing of it.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from markupsafe import Markup, escape

from .learn_render import PartRenderer
from .learning import Course, Part, Topic

FEWEST = 2                                       # sections: with one, the part is already the step
_HEADING = re.compile(r'<h2 id="(s-[^"]+)">')
_NO_STRINGS: dict[str, str] = defaultdict(str)   # the words of the page (Copy, Run) are not text he reads


@dataclass(frozen=True)
class Step:
    id: str
    title: str
    minutes: int | None                          # its share of the part's; None when the part gives none


@dataclass(frozen=True)
class Next:
    """Where "Continue" goes inside a part."""
    step: Step | None                            # None: every section is read, what is left is the stop
    was: bool                                    # he was in it already
    minutes: int | None                          # of what he has not read
    anchor: str                                  # "" for the start of the page


def sections_of(course: Course, topic: Topic, part: Part) -> tuple[list[Step], dict[str, str]]:
    """The sections of ``part`` in order, and the one each check closes (``""`` before the first). The ids are
    the ones its page gives, so it is drawn once with the same renderer; the result is kept with the loaded course."""
    kept = course._derived.setdefault("part_sections", {})
    if part.file not in kept:
        titles, sizes, where = PartRenderer(course, _NO_STRINGS, topic=topic).outline(part)
        total = sum(sizes.values()) or 1
        kept[part.file] = [
            Step(id_, title, max(1, round(part.minutes * sizes[id_] / total)) if part.minutes else None)
            for id_, title in titles.items()], where
    return kept[part.file]


def steps_of(course: Course, topic: Topic, part: Part) -> list[Step]:
    found, _ = sections_of(course, topic, part)
    return found if len(found) >= FEWEST else []


def left(steps: Iterable[Step], read: set[str]) -> int | None:
    """Minutes of the sections he has not read. ``None`` when the part gives none."""
    minutes = [s.minutes for s in steps if s.id not in read]
    return sum(m for m in minutes if m) or None


def next_of(steps: list[Step], read: set[str], section: str) -> Next | None:
    """The section he goes on with: the one he was in, or the first one after it that he has not read,
    or the first one he skipped. ``section`` or a mark that the text no longer has counts for nothing."""
    if not steps:
        return None
    ids = [s.id for s in steps]
    at = ids.index(section) if section in ids else 0
    step = next((s for s in [*steps[at:], *steps[:at]] if s.id not in read), None)
    if step is None:
        return Next(None, False, None, "learn-stop")
    was = step.id == section
    # At the very start he begins with what is written before the first section.
    begun = was or section in ids or any(id_ in read for id_ in ids)
    return Next(step, was, left(steps, read), step.id if begun else "")


def with_breaks(html: Markup, steps: list[Step], t: dict[str, str]) -> Markup:
    """The drawn part with a quiet line between one section and the next: what is left, and "Leave it here"."""
    if not steps:
        return html
    after = {step.id: (before.id, left(steps[n:], set())) for n, (before, step) in enumerate(zip(steps, steps[1:], strict=False), 1)}

    def line(match: re.Match) -> str:
        if match[1] not in after:
            return match[0]
        before, minutes = after[match[1]]
        said = f"<span>{escape(t['learn_step_left'] % minutes)}</span>" if minutes else ""
        return (f'<p class="learn-step-end">{said}<a href="/learn" data-learn-leave="{match[1]}" data-learn-left="{before}">'
                f"{escape(t['learn_step_leave'])}</a></p>\n{match[0]}")

    return Markup(_HEADING.sub(line, str(html)))
