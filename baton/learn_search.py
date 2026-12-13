"""Learn's quick search (LE-15, docs/learn-redesign.md "Also approved"): the index it searches.

The palette (``static/learn-search.js``, opened with Ctrl+K or the search button) asks
``GET /learn/search.json`` once per page, the first time it opens, and searches that list
in the browser as he types: with a few hundred rows, matching every key press in
JavaScript takes well under a millisecond, and no request waits on the network.

The index is built here from the course already loaded (``learn_pages.CourseCache``),
never from the files, and holds only what the palette shows or matches:

- topics and parts with content (planned ones have no page);
- glossary terms, both names (the course's language first) and nothing else, so a
  definition does not make every term match a common word;
- readings: the library's papers, with authors and year.

Each row is ``[group, title, other, detail, url, text]``: ``other`` is a term's second
name, ``detail`` the quiet line under the title, and ``text`` the folded text it matches
(``learn_pages.search_text``: lower case, no accents), so "atencion" finds "Atención".
Nothing a page would not show goes in: no rubric path, no file name, no answer.

The body is built once per loaded course and kept with an ETag; the route answers
``304 Not Modified`` when the browser already has it.
"""

from __future__ import annotations

import hashlib
import json
import threading

from .learn_pages import search_text, term_language, term_names, topic_url, written_parts
from .learning import Course, Topic

# The order of the groups in the palette, and the list each kind of row belongs to.
GROUPS = ("topics", "parts", "terms", "papers")


def _authors(fields: dict) -> str:
    who = fields.get("authors") or fields.get("author") or ""
    if isinstance(who, list):
        who = ", ".join(str(x) for x in who if x)
    return who if isinstance(who, str) else ""


def build(course: Course) -> dict:
    """The index of ``course``: the groups, the languages of a term's two names, and the rows."""
    rows: list[list] = []
    for subject in course.subjects:
        for topic in subject.topics:
            if not isinstance(topic, Topic):          # a planned topic has no page
                continue
            base = topic_url(topic)
            rows.append([0, topic.title, "", subject.title, base,
                         search_text(topic.title, topic.summary, subject.title)])
            for part in written_parts(topic):
                rows.append([1, part.title, "", f"{topic.title} · {subject.title}", f"{base}/{part.id}",
                             search_text(part.title, part.summary, topic.title)])
    for term in sorted(course.library.glossary.values(), key=lambda x: term_names(x, course.language)[0].casefold()):
        name, other = term_names(term, course.language)
        rows.append([2, name, other, "", f"/learn/library/glossary/{term.id}", search_text(name, other, term.id)])
    for paper in course.library.papers:
        year = paper.fields.get("year")
        who = _authors(paper.fields)
        detail = " · ".join(x for x in (who, "" if year in (None, "") else str(year)) if x)
        rows.append([3, paper.title, "", detail, f"/learn/library/papers/{paper.id}",
                     search_text(paper.title, who, year)])
    return {"groups": list(GROUPS), "lang": list(term_language(course.language)), "rows": rows}


class SearchIndex:
    """The JSON body and its ETag, built again only when the loaded course is another object.

    ``CourseCache`` hands back the same ``Course`` until a file changes, so ``is`` tells
    a changed course apart without comparing its contents."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._course: Course | None = None
        self._body = b""
        self._etag = ""

    def get(self, course: Course) -> tuple[bytes, str]:
        with self._lock:
            if self._course is not course:
                body = json.dumps(build(course), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                self._body = body
                self._etag = '"' + hashlib.sha256(body).hexdigest()[:20] + '"'
                self._course = course
            return self._body, self._etag
