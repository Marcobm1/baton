"""Learn section (LE-02): turn the parsed course into HTML. No routes, no file reads.

``baton/learning.py`` has already read and cut every part into blocks: ``Markdown``
runs (still source text) and the parsed ``check``, ``widget`` and ``python run``
blocks between them. This module renders those blocks and nothing else; it never
parses the content folder again.

Markdown renders with markdown-it, CommonMark plus tables, raw HTML **off**
(docs/learning.md#security). The only extensions are the ones the format names:

- ``[[id]]`` and ``[[kind:id]]`` references,
- the five GitHub alerts (``> [!IMPORTANT]`` ...) as callouts.

Each later task replaces exactly one method of ``PartRenderer`` (the seams):

- ``reference``   LE-03 (built): a glossary term is a link to its library entry that
                  ``static/learn.js`` turns into a popover; ``[[kind:id]]`` links to the entry
- ``check``       LE-04 (built): a form graded on the server; the quiz draws its
                  questions with the same ``question_form`` and ``question_graded``
- ``widget``      LE-05 (built): an ``<iframe sandbox="allow-scripts">`` whose
                  file ``routes/learn.py`` serves through ``learn_widgets``
- ``python_run``  LE-07 (built): the code with Copy and Run; ``run_result`` draws what a
                  run printed. The block names itself by position and hash, never by code
- ``python_check``  LE-22 (built): the box where he writes, with Check and the hints;
                  ``code_report`` draws how his tests went. Its tests, the hints he has not
                  asked for and its explanation are never in what this draws before he passes

LE-14, reading: every ``h2`` gets an id (``section_id``: ``s-`` and a slug of its
text, unique on the page) and a part's sections are noted in ``sections``, for the
stop's "read that section again" list and for the position kept inside a part
(``learn_reading``). A code block has a header row with its language and a Copy
button (``static/learn.js`` copies the code; without scripts the button is hidden).
A check in a part is titled "Question n of m" among the part's checks.
A check never has its answer or explanation in the page before he answers.

LE-18: ``question_form`` and ``question_graded`` draw the options in the order
``learn_order.OptionOrder`` gives (shuffled, stable, unless ``shuffle: false``). An
option's ``value`` is the place it is drawn at, never its YAML index; the route maps it
back with the same order. Without an ``order`` (or a topic) the options keep the YAML
order, which only drawing outside a topic page does. An ``explain`` that names an option
by its place ("la segunda opción") would be wrong once shuffled, so ``explain_text``
puts that option's text there ("la opción «...»"); ``baton learn check`` warns about it.

A page sends only the glossary terms it shows (``term_data``), not the whole
glossary: the renderer notes each term as ``reference`` draws it, and the template
writes them as JSON after the content.

``value_html`` draws any library field (LE-03): text escaped, a value that is an
``http``/``https`` address as a link with ``rel="noopener noreferrer"``, lists and
mappings as written. Nothing from the content reaches the page unescaped.
"""

from __future__ import annotations

import datetime
import re
import unicodedata
from typing import Any
from urllib.parse import quote

from markdown_it import MarkdownIt
from markupsafe import Markup, escape

from . import maths
from .learn_pages import library_url, term_language, term_names
from .learn_order import OptionOrder
from .learn_progress import Answer, day
from .learn_code import MAX_CODE, Fault, Report, Tried
from .learn_run import Limits, RunResult, code_hash, run_blocks
from .learn_widgets import clamp_height, widget_url
from .learning import (REFERENCE, Course, Exercise, Markdown, Part, PythonCheck, PythonRun, Question, Reference, Term,
                       Topic, Widget, option_mentions)

# The five GitHub alerts and what each one means in the content (docs/learning.md).
ALERTS = ("note", "tip", "important", "warning", "caution")
_ALERT_LINE = re.compile(r"\[!(note|tip|important|warning|caution)\][ \t]*(?:\n|$)", re.I)
_TARGET = re.compile(r"(?:([a-z0-9-]+):)?([a-z0-9-]+)")
_WEB_ADDRESS = re.compile(r"https?://[^\s<>\"']+", re.I)


# --- markdown-it extensions ----------------------------------------------------

def _references_rule(state, silent: bool) -> bool:
    """``[[target]]`` / ``[[target|text]]`` (``\\|`` inside tables) as one ``learn_ref`` token.

    Runs before markdown-it's own link rule, so ``[[`` is never read as a link.
    Code spans come first in the source order, so ``arr[[0, 2]]`` in backticks or
    in a fenced block never reaches this rule."""
    if not state.src.startswith("[[", state.pos):
        return False
    m = REFERENCE.match(state.src, state.pos)
    target = _TARGET.fullmatch(m.group(1).strip()) if m else None
    if not target:
        return False
    if not silent:
        token = state.push("learn_ref", "", 0)
        token.meta = {"ref": Reference(target.group(1) or "", target.group(2), (m.group(2) or "").strip())}
    state.pos = m.end()
    return True


def _alerts_rule(state) -> None:
    """``> [!NOTE]`` on the first line of a quote: mark the quote and drop that line.

    Runs after the block parser and before inline parsing, so only the inline
    token's source text has to change."""
    tokens = state.tokens
    open_quotes: list = []
    for i, token in enumerate(tokens):
        if token.type == "blockquote_open":
            open_quotes.append(token)
            if i + 2 < len(tokens) and tokens[i + 1].type == "paragraph_open" and tokens[i + 2].type == "inline":
                inline = tokens[i + 2]
                m = _ALERT_LINE.match(inline.content)
                if m:
                    token.meta = {"alert": m.group(1).lower()}
                    inline.content = inline.content[m.end():]
                    if not inline.content.strip():
                        tokens[i + 1].hidden = tokens[i + 3].hidden = True
        elif token.type == "blockquote_close" and open_quotes:
            opening = open_quotes.pop()
            if opening.meta.get("alert"):
                token.meta = {"alert": opening.meta["alert"]}


def _no_second_h1(state) -> None:
    """``#`` becomes ``h2``: the page's own ``h1`` is the part or exercise title.

    The rest keep their level, because parts are written with ``##`` as their top
    level (the front matter ``title`` plays the ``#``)."""
    for token in state.tokens:
        if token.type in ("heading_open", "heading_close") and token.tag == "h1":
            token.tag = "h2"


_URL_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.I)
_SECTION = re.compile(r'<h2 id="(s-[^"]+)">')     # LE-20: where a section starts in a drawn part
_TAG = re.compile(r"<[^>]+>")


def _build_markdown() -> MarkdownIt:
    md = maths.enable(MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable("table"))
    md.inline.ruler.before("link", "learn_ref", _references_rule)
    md.core.ruler.after("block", "learn_alerts", _alerts_rule)
    md.core.ruler.after("block", "learn_headings", _no_second_h1)

    def renderer(env) -> PartRenderer:
        return env["learn"]

    def learn_ref(self, tokens, idx, options, env):
        return renderer(env).reference(tokens[idx].meta["ref"])

    def blockquote_open(self, tokens, idx, options, env):
        kind = tokens[idx].meta.get("alert") if tokens[idx].meta else None
        if not kind:
            return "<blockquote>\n"
        label = escape(renderer(env).t[f"learn_alert_{kind}"])
        return f'<aside class="learn-callout learn-callout-{kind}" role="note">\n<p class="learn-callout-title">{label}</p>\n'

    def blockquote_close(self, tokens, idx, options, env):
        return "</aside>\n" if tokens[idx].meta and tokens[idx].meta.get("alert") else "</blockquote>\n"

    def heading_open(self, tokens, idx, options, env):
        token = tokens[idx]
        if token.tag == "h2" and idx + 1 < len(tokens) and tokens[idx + 1].type == "inline":
            text = self.renderInlineAsText(tokens[idx + 1].children or [], options, env)
            token.attrSet("id", renderer(env).section_id(text))
        return self.renderToken(tokens, idx, options, env)

    def fence(self, tokens, idx, options, env):
        token = tokens[idx]
        lang = (token.info or "").strip().split(" ")[0] if token.info else ""
        return renderer(env).code_block(token.content, lang)

    def code_block(self, tokens, idx, options, env):
        return renderer(env).code_block(tokens[idx].content, "")

    def table_open(self, tokens, idx, options, env):
        # The box scrolls sideways on a phone instead of the whole page.
        return '<div class="learn-table">\n<table>\n'

    def table_close(self, tokens, idx, options, env):
        return "</table>\n</div>\n"

    def image(self, tokens, idx, options, env):
        # No automatic request to another site while studying: an image is a link to it.
        token = tokens[idx]
        alt = self.renderInlineAsText(token.children or [], options, env) or token.attrGet("src") or ""
        return f'<a href="{escape(token.attrGet("src") or "")}" rel="noopener noreferrer">{escape(alt)}</a>'

    def link_open(self, tokens, idx, options, env):
        token = tokens[idx]
        if _URL_SCHEME.match(token.attrGet("href") or ""):
            token.attrSet("rel", "noopener noreferrer")
        return self.renderToken(tokens, idx, options, env)

    for name, rule in (("learn_ref", learn_ref), ("heading_open", heading_open), ("fence", fence),
                       ("code_block", code_block), ("blockquote_open", blockquote_open),
                       ("blockquote_close", blockquote_close), ("table_open", table_open),
                       ("table_close", table_close), ("image", image), ("link_open", link_open)):
        md.add_render_rule(name, rule)
    return md


_MD = _build_markdown()


# --- the renderer --------------------------------------------------------------

class PartRenderer:
    """Renders parts, statements and questions of one course into safe HTML.

    ``t`` is the page's UI strings (``i18n.strings``); content is shown as written."""

    def __init__(self, course: Course, t: dict[str, str], *, topic: Topic | None = None, csrf: str = "",
                 graded: dict[str, Answer] | None = None, order: OptionOrder | None = None,
                 tried: dict[str, Tried] | None = None):
        self.course = course
        self.t = t
        self.topic = topic                        # where checks send their answer (LE-04)
        self.csrf = csrf
        self.graded = graded or {}                # question id -> the answer to show graded (no-script reply)
        self.tried = tried or {}                  # LE-22: python check id -> what he wrote and how it went
        self.order = order                        # LE-18: the shown order of a question's options
        self.used_terms: dict[str, Term] = {}     # glossary terms drawn so far, for ``term_data``
        self.sections: list[tuple[str, str]] = []  # LE-14: (id, text) of the h2 of the last part drawn
        self.helper = False                       # LE-24: the page has the helper; a missed check offers it
        self._ids: set[str] = set()               # section ids given on this page
        self._part: Part | None = None

    # whole things ---------------------------------------------------------------

    def _lang_key(self) -> tuple[str, ...]:
        t = self.t
        return (t.get("learn_copy", ""), t.get("learn_alert_note", ""), t.get("learn_run_button", ""))

    def part(self, part: Part) -> Markup:
        self._part = part
        self.sections = []
        try:
            # Static blocks (Markdown, Widget, PythonRun) depend only on the loaded course and
            # UI language; Question checks remain per-request (csrf, graded state, option order),
            # and so does the code he writes (LE-22).
            if type(self) is PartRenderer and not self._ids:
                topic_key = (self.topic.subject, self.topic.id) if self.topic is not None else None
                cache_key = ("part_static", part.file, topic_key, self._lang_key())
                cached = self.course._derived.get(cache_key)
                if cached is None:
                    probe = PartRenderer(self.course, self.t, topic=self.topic)
                    probe._part = part
                    slots: list[str | None] = [
                        None if isinstance(block, (Question, PythonCheck)) else probe.block(block)
                        for block in part.blocks
                    ]
                    cached = (slots, tuple(probe.sections), frozenset(probe._ids), dict(probe.used_terms))
                    self.course._derived[cache_key] = cached
                slots, sections, ids, terms = cached
                self.sections = list(sections)
                self._ids.update(ids)
                self.used_terms.update(terms)
                return Markup("".join(
                    self.block(block) if slot is None else slot
                    for slot, block in zip(slots, part.blocks, strict=True)
                ))
            return Markup("".join(self.block(block) for block in part.blocks))
        finally:
            self._part = None

    def outline(self, part: Part) -> tuple[dict[str, str], dict[str, int], dict[str, str]]:
        """LE-20: which section each check of ``part`` closes, with the ids its page gives.

        ``(section id -> title, section id -> characters of text, check id -> section id)``;
        ``""`` stands for what comes before the first heading. Use a renderer of its own."""
        self._part, self.sections = part, []
        sizes, where, current = {"": 0}, {}, ""
        try:
            for block in part.blocks:
                if isinstance(block, Question):
                    where[block.id] = current
                    continue
                if isinstance(block, PythonCheck):
                    sizes[current] += len(block.prompt)
                    continue
                before, *rest = _SECTION.split(self.block(block))
                sizes[current] += len(_TAG.sub("", before))
                for current, text in zip(rest[::2], rest[1::2], strict=True):
                    sizes[current] = len(_TAG.sub("", text))
        finally:
            self._part = None
        return dict(self.sections), sizes, where

    def statement(self, exercise: Exercise) -> Markup:
        """An exercise or reading check: its statement only. The rubric is never read here."""
        if type(self) is PartRenderer and not self._ids:
            cache_key = ("statement_static", exercise.file, self._lang_key())
            cached = self.course._derived.get(cache_key)
            if cached is None:
                probe = PartRenderer(self.course, self.t, topic=self.topic)
                html = probe.markdown(exercise.body)
                cached = (html, frozenset(probe._ids), dict(probe.used_terms))
                self.course._derived[cache_key] = cached
            html, ids, terms = cached
            self._ids.update(ids)
            self.used_terms.update(terms)
            return html
        return self.markdown(exercise.body)

    def block(self, block) -> str:
        if isinstance(block, Markdown):
            return self.markdown(block.text)
        if isinstance(block, Question):
            return self.check(block)
        if isinstance(block, Widget):
            return self.widget(block)
        if isinstance(block, PythonRun):
            return self.python_run(block)
        if isinstance(block, PythonCheck):
            return self.python_check(block)
        raise TypeError(f"unknown block {type(block).__name__}")

    def markdown(self, text: str) -> Markup:
        return Markup(_MD.render(text, {"learn": self}))

    def inline(self, text: str) -> Markup:
        return Markup(_MD.renderInline(text, {"learn": self}))

    # LE-14: sections and code blocks ---------------------------------------------

    def section_id(self, text: str) -> str:
        """The id of an ``h2``: ``s-`` and its text folded to a slug, unique on this page.

        Noted in ``sections`` when a part is being drawn."""
        folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
        slug = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:80].strip("-") or "section"
        found, n = f"s-{slug}", 2
        while found in self._ids:
            found, n = f"s-{slug}-{n}", n + 1
        self._ids.add(found)
        if self._part is not None:
            self.sections.append((found, text))
        return found

    def code_block(self, code: str, lang: str, pre_class: str = "") -> str:
        """A block of code: a header row with its language and Copy, then the code, which keeps
        its lines and scrolls sideways inside its own box."""
        shown = escape(lang)
        attr = f' class="language-{shown}"' if lang else ""
        pre = f' class="{pre_class}"' if pre_class else ""
        return (f'<div class="learn-codeblock">\n<div class="learn-code-head">'
                f'<span class="learn-code-lang">{shown}</span>'
                f'<button type="button" class="learn-code-copy" data-learn-copy>{escape(self.t["learn_copy"])}</button>'
                f'</div>\n<pre{pre}><code{attr}>{escape(code)}</code></pre>\n</div>\n')

    # names ----------------------------------------------------------------------

    def term_name(self, term: Term) -> str:
        """A glossary term in the course's language (``language: es`` shows ``es``)."""
        return term_names(term, self.course.language)[0]

    def reference_text(self, ref: Reference) -> str:
        """What ``[[...]]`` shows: its own text, else the entry's name, else the id."""
        if ref.text:
            return ref.text
        found = self.course.library.find(ref.kind, ref.id)
        if isinstance(found, Term):
            return self.term_name(found)
        if found is not None:
            return found.title or ref.id
        return ref.id

    # the seams ------------------------------------------------------------------

    def reference(self, ref: Reference) -> str:
        """LE-03: a glossary term opens a popover, a library entry is a link to its page.

        Both are plain links to the entry's library page, so they work without
        scripts; ``static/learn.js`` makes a term a button that opens the popover
        from ``term_data``. A target the library does not have (``baton learn
        check`` reports it) stays marked text."""
        # [[id|text]]: the text is inline Markdown (it may be code); a name from the library is plain.
        shown = self.inline(ref.text) if ref.text else escape(self.reference_text(ref))
        if "<a " in shown:
            shown = escape(ref.text)       # a link inside a link is not valid HTML: show the text as written
        found = self.course.library.find(ref.kind, ref.id)
        kind = "term" if not ref.kind else "entry"
        if found is None:
            return f'<span class="learn-ref learn-ref-{kind} is-missing" data-ref="{escape(ref.target)}">{shown}</span>'
        href = escape(library_url(ref.kind, ref.id))
        if isinstance(found, Term):
            self.used_terms.setdefault(found.id, found)
            return f'<a class="learn-ref learn-ref-term" href="{href}" data-term="{escape(found.id)}">{shown}</a>'
        return f'<a class="learn-ref learn-ref-entry" href="{href}" data-ref="{escape(ref.target)}">{shown}</a>'

    def term_data(self) -> dict:
        """What the popovers need, for the terms this page drew only (``|tojson`` in the template).

        Plain text; ``static/learn.js`` puts it in the page with ``textContent``."""
        language = self.course.language
        first_lang, second_lang = term_language(language)
        glossary = self.course.library.glossary
        terms = {}
        for term in self.used_terms.values():
            name, other = term_names(term, language)
            see = [{"name": term_names(glossary[s], language)[0], "url": library_url("", s)}
                   for s in term.see if s in glossary]
            terms[term.id] = {"name": name, "other": other, "def": term.definition, "see": see,
                              "url": library_url("", term.id)}
        # LE-14: the card links to the glossary and can add the term to the review queue.
        # LE-15: once added, the card says "In your review" and a short notice says it happened.
        return {"lang": [first_lang, second_lang], "terms": terms, "add": "/learn/review/add-term",
                "t": {"close": self.t["learn_close"], "related": self.t["learn_related"],
                      "open": self.t["learn_see_glossary"], "add": self.t["learn_add_review"],
                      "added": self.t["learn_in_review"], "notice": self.t["learn_notice_added"],
                      "failed": self.t["learn_add_review_failed"]}}

    def check(self, question: Question) -> str:
        """LE-04: a check in a part, answered and graded in the page.

        Before an answer the page has the prompt and the options only; the answer
        and the explanation come back from the server once he answers
        (``routes/learn.py``). The form works without scripts (the reply is the
        part again, with this check graded); ``static/learn.js`` sends it in the
        background and swaps in the graded block. "Try again" brings the form back."""
        base = f"/learn/{self.topic.subject}/{self.topic.id}" if self.topic else ""
        title = self.t["learn_check"]
        checks = [q.id for q in self._part.checks] if self._part else []
        if question.id in checks:            # LE-14: "Question n of m" among the part's checks
            title = self.t["learn_quiz_question"] % (checks.index(question.id) + 1, len(checks))
        shown = self.graded.get(question.id)
        if shown is not None:
            again = f"{base}/{self._part.id}#check-{question.id}" if base and self._part else ""
            return self.question_graded(question, shown.chosen, shown.correct, title=title, again=again,
                                        still="" if shown.correct else self._still(question, base))
        return self.question_form(question, action=f"{base}/check/{question.id}" if base else "",
                                  title=title, script=True)

    def _still(self, question: Question, base: str) -> str:
        """LE-24: "I still don't see it" under a missed check: the helper opens with this question."""
        if not (self.helper and base and self._part):
            return ""
        qid = escape(question.id)
        return (f'<a class="btn ghost small" href="{base}/{self._part.id}?help={qid}#learn-help"'
                f' data-learn-help-check="{qid}">{escape(self.t["learn_help_open_check"])}</a>')

    def check_in(self, part: Part, question: Question) -> str:
        """``check`` for a question of ``part`` drawn on its own (the reply to an answer sent by script)."""
        self._part = part
        try:
            return self.check(question)
        finally:
            self._part = None

    def shown_order(self, question: Question) -> list[int]:
        """LE-18: the YAML indices of ``question``'s options in the order this page draws them."""
        if self.order is None or self.topic is None:
            return list(range(1, len(question.options) + 1))
        return self.order.order(self.topic.subject, self.topic.id, question)

    def explain_text(self, question: Question) -> str:
        """LE-18: ``explain`` with each option named by its place ("the second option", "opción 2")
        given by its text instead, when the options are drawn shuffled. Source Markdown, for ``inline``."""
        text = question.explain
        if not question.shuffle or self.order is None or self.topic is None:
            return text
        out, last = [], 0
        for mention in option_mentions(text, len(question.options)):
            if mention.index is None:
                continue
            word = "opción" if mention.spanish else "option"
            if text[mention.start].isupper():
                word = word.capitalize()
            option = question.options[mention.index - 1].strip()
            quoted = f"«{option}»" if mention.spanish else f"“{option}”"
            out.append(f"{text[last:mention.start]}{word} {quoted}")
            last = mention.end
        return "".join(out) + text[last:]

    def _type_hint(self, question: Question) -> str:
        return self.t["learn_check_multi"] if question.type == "multi" else self.t["learn_check_single"]

    def _head(self, question: Question, title: str) -> str:
        return (f'<p class="learn-check-title">{escape(title)}'
                f' <span class="learn-check-type">{escape(self._type_hint(question))}</span></p>\n'
                f'<div class="learn-check-prompt" id="check-{escape(question.id)}-prompt">{self.inline(question.prompt)}</div>\n')

    def question_form(self, question: Question, *, action: str, title: str, hidden: dict[str, Any] | None = None,
                      script: bool = False, unknown: bool = False) -> str:
        """A question to answer: prompt, options as radio buttons or checkboxes, and a submit button.

        Never has ``answer`` or ``explain``. ``hidden`` adds form fields (the quiz's attempt).
        LE-18: each option's ``value`` and ``id`` carry the place it is drawn at (1, 2...),
        never its YAML index, which would tell the written order. LE-20: ``unknown`` adds
        "I don't know" after the submit button (so Enter still checks the answer)."""
        qid = escape(question.id)
        kind = "checkbox" if question.type == "multi" else "radio"
        required = " required" if kind == "radio" else ""
        options = "".join(
            f'<li><label class="learn-option" for="q-{qid}-{n}">'
            f'<input type="{kind}" id="q-{qid}-{n}" name="choice" value="{n}"{required}>'
            f'<span class="learn-option-text">{self.inline(question.options[index - 1])}</span></label></li>'
            for n, index in enumerate(self.shown_order(question), 1))
        fields = {"csrf": self.csrf, **(hidden or {})}
        inputs = "".join(f'<input type="hidden" name="{escape(k)}" value="{escape(v)}">' for k, v in fields.items())
        messages = (f' data-learn-check data-msg-choose="{escape(self.t["learn_check_choose"])}"'
                    f' data-msg-failed="{escape(self.t["learn_check_failed"])}"') if script else ""
        skip = (f'<button type="submit" class="btn ghost" name="unknown" value="1" formnovalidate>'
                f'{escape(self.t["learn_session_unknown"])}</button>') if unknown else ""
        return (f'<section class="learn-check" id="check-{qid}" data-question="{qid}">\n'
                f'<form class="learn-check-form" method="post" action="{escape(action)}"{messages}>{inputs}\n'
                f'{self._head(question, title)}'
                f'<fieldset class="learn-check-fieldset" aria-labelledby="check-{qid}-prompt">\n'
                f'<ol class="learn-check-options">{options}</ol>\n</fieldset>\n'
                f'<p class="learn-check-actions"><button type="submit">{escape(self.t["learn_check_submit"])}</button>{skip}'
                f'<span class="learn-check-error" role="alert" hidden></span></p>\n'
                f'</form>\n</section>\n')

    def question_graded(self, question: Question, chosen: list[int], correct: bool, *, title: str,
                        again: str = "", still: str = "", after: str = "") -> str:
        """A question after an answer: his options, the right ones, the verdict and the explanation.

        ``again`` is the address of "Try again" (a check), ``still`` the link next to it that
        opens the helper (LE-24) and ``after`` HTML that follows (the quiz's next step). Each mark is a word, not only a colour. ``chosen``
        and the answer are YAML indices (as stored); the rows follow the same shown order
        as the form (LE-18). LE-20: no option chosen is "I don't know", a miss with nothing to
        correct, so its verdict only points at the answer."""
        qid = escape(question.id)
        kind = "checkbox" if question.type == "multi" else "radio"
        rows = []
        for n in self.shown_order(question):
            option = question.options[n - 1]
            is_answer, is_chosen = n in question.answer, n in chosen
            classes = " ".join(c for c, on in (("is-answer", is_answer), ("is-chosen", is_chosen),
                                               ("is-wrong", is_chosen and not is_answer)) if on)
            tags = ""
            if is_answer:
                tags += f'<span class="learn-tag learn-tag-answer">{escape(self.t["learn_check_answer"])}</span>'
            if is_chosen:
                tags += f'<span class="learn-tag learn-tag-yours">{escape(self.t["learn_check_yours"])}</span>'
            rows.append(f'<li class="{classes}"><span class="learn-option">'
                        f'<input type="{kind}" disabled{" checked" if is_chosen else ""} aria-hidden="true" tabindex="-1">'
                        f'<span class="learn-option-text">{self.inline(option)}</span>{tags}</span></li>')
        verdict = self.t["learn_check_right"] if correct else self.t["learn_check_wrong"]
        state = "is-right" if correct else "is-wrong"
        if not correct and not chosen:
            verdict, state = self.t["learn_session_answer"], "is-open"
        again_html = (f'<p class="learn-check-actions"><a class="btn ghost small" href="{escape(again)}"'
                      f' data-learn-again>{escape(self.t["learn_check_again"])}</a>{still}</p>\n') if again else ""
        return (f'<section class="learn-check is-graded {state}" id="check-{qid}" data-question="{qid}">\n'
                f'{self._head(question, title)}'
                f'<ol class="learn-check-options">{"".join(rows)}</ol>\n'
                f'<div class="learn-check-result">\n'
                f'<p class="learn-verdict {state}" tabindex="-1">{escape(verdict)}</p>\n'
                f'<div class="learn-explain">{self.inline(self.explain_text(question))}</div>\n</div>\n'
                f'{again_html}{after}</section>\n')

    def widget(self, widget: Widget) -> str:
        """LE-05: the widget in a sandboxed frame (docs/learning.md#security).

        ``sandbox="allow-scripts"`` and nothing else: no ``allow-same-origin`` (the
        frame gets an opaque origin, so it cannot read Huo's cookies or storage, or
        call its API as him), no forms, popups or top navigation. The file comes
        with its own CSP (``learn_widgets.WIDGET_HEADERS``) that blocks every request.

        The frame has no ``src`` here: ``static/learn.js`` sets it with
        ``?theme=light|dark``, the theme the page shows, and resizes the frame when
        the widget reports its height (``{type: "learn-widget-height", height}``,
        only from this frame, clamped). Without scripts the ``<noscript>`` frame
        loads the same file without a theme (the widget follows the system's)."""
        title = escape(widget.title)
        caption = f'<figcaption class="learn-widget-title">{title}</figcaption>\n'
        if self.topic is None:      # a part drawn outside its topic page: nowhere to load it from
            return f'<figure class="learn-widget">\n{caption}</figure>\n'
        url = escape(widget_url(self.topic, widget))
        frame = (f'<iframe class="learn-widget-frame" sandbox="allow-scripts" title="{title}" loading="lazy"'
                 f' referrerpolicy="no-referrer" height="{clamp_height(widget.height)}"')
        return (f'<figure class="learn-widget">\n{caption}'
                f'{frame} data-learn-widget data-src="{url}"></iframe>\n'
                f'<noscript>{frame} src="{url}"></iframe></noscript>\n'
                f'</figure>\n')

    def python_run(self, block: PythonRun) -> str:
        """LE-07: the code with Copy and, when the page can run it, Run.

        The block names itself by position and hash (``data-run-url``, ``data-run-sha``);
        the code never travels back to the server. ``static/learn.js`` asks whether the
        sandbox is ready (``data-run-status``): if it is, Run shows; if not, the reason
        shows and Copy stays. Without scripts there is no Run, only the code."""
        index = next((n for n, b in enumerate(run_blocks(self._part), 1) if b is block), 0) if self._part else 0
        if self.topic is None or not index:
            return self.code_block(block.code, "python", pre_class="learn-code")
        base = f"/learn/{quote(self.topic.subject)}/{quote(self.topic.id)}/run"
        t = self.t
        run = (f'<button type="button" class="learn-run-go" data-learn-run-go hidden>{escape(t["learn_run"])}</button>')
        copy = f'<button type="button" class="learn-code-copy" data-learn-copy>{escape(t["learn_copy"])}</button>'
        return (f'<div class="learn-codeblock learn-run" data-learn-run'
                f' data-run-url="{escape(base)}/{quote(self._part.id)}/{index}" data-run-sha="{code_hash(block.code)}"'
                f' data-run-status="{escape(base)}/status" data-msg-running="{escape(t["learn_run_running"])}"'
                f' data-msg-failed="{escape(t["learn_run_failed"])}" data-msg-build="{escape(t["learn_run_build"])}">\n'
                f'<div class="learn-code-head"><span class="learn-code-lang">python</span>'
                f'<span class="learn-run-actions">{run}{copy}</span></div>\n'
                f'<pre class="learn-code"><code class="language-python">{escape(block.code)}</code></pre>\n'
                f'<p class="learn-run-note" data-learn-run-note hidden></p>\n'
                f'<div class="learn-run-out" data-learn-run-out aria-live="polite"></div>\n'
                f'</div>\n')

    def run_result(self, result: RunResult, limits: Limits) -> str:
        """LE-07: what a run printed, under its block. The output is plain text, escaped
        here; the status says how it ended (exit status, time limit, output cut)."""
        t = self.t
        if result.timed_out:
            state, head = "is-stopped", t["learn_run_timeout"] % _seconds(limits.seconds)
        elif result.exit_code is None:
            state, head = "is-stopped", t["learn_run_stopped"]
        else:
            state = "is-ok" if result.exit_code == 0 else "is-error"
            head = t["learn_run_exit"] % (result.exit_code, _seconds(result.seconds))
        body = (f'<pre class="learn-run-output"><code>{escape(result.output)}</code></pre>\n' if result.output
                else f'<p class="learn-run-empty">{escape(t["learn_run_no_output"])}</p>\n')
        cut = (f'<p class="learn-run-cut">{escape(t["learn_run_truncated"] % (limits.output_bytes // 1024))}</p>\n'
               if result.truncated else "")
        return (f'<div class="learn-run-result {state}" data-learn-run-result>\n'
                f'<p class="learn-run-status">{escape(head)}</p>\n{body}{cut}</div>\n')


    # LE-22: code he writes ---------------------------------------------------------

    def python_check(self, block: PythonCheck) -> str:
        """The statement and the box, with what he left in it. ``static/learn.js`` treats it as one more
        runnable block (whether the sandbox is ready, one at a time); ``static/learn-code.js`` is the box.
        Without scripts there is the statement and the code, and no Check."""
        t, tried = self.t, self.tried.get(block.id) or Tried()
        ask = f'<div class="learn-try-ask">{self.inline(block.prompt)}</div>\n'
        if self.topic is None or self._part is None:
            return ask + self.code_block(block.start, "python", pre_class="learn-code")
        code = tried.code or block.start
        base = f"/learn/{quote(self.topic.subject)}/{quote(self.topic.id)}"
        url = f"{base}/code/{quote(self._part.id)}/{quote(block.id)}"
        done = escape(t["learn_code_done"] % day(tried.passed_at)) if tried.passed_at else ""
        keys = "".join(f'<button type="button" data-learn-key="{escape(key)}" aria-label="{escape(name)}">{escape(mark)}</button>'
                       for key, mark, name in ((">", "⇥", t["learn_code_indent"]), ("<", "⇤", t["learn_code_outdent"]),
                                               *((c, c, c) for c in ":()[]{}'\"=_#")))
        hint = (f'<button type="button" class="learn-run-build" data-learn-hint{"" if tried.hints < len(block.hints) else " hidden"}>'
                f'{escape(self.hint_label(block, tried.hints))}</button>') if block.hints else ""
        return (f'<div class="learn-codeblock learn-run learn-try" id="code-{escape(block.id)}" data-learn-run data-learn-try'
                f' data-run-url="{escape(url)}" data-run-sha="{block.sha}" data-run-status="{escape(base)}/run/status"'
                f' data-msg-running="{escape(t["learn_code_running"])}" data-msg-failed="{escape(t["learn_run_failed"])}"'
                f' data-msg-build="{escape(t["learn_run_build"])}" data-msg-not-kept="{escape(t["learn_code_not_kept"])}"'
                f' data-msg-restart="{escape(t["learn_code_restart"])}" data-msg-back="{escape(t["learn_code_back"])}">\n'
                f'<div class="learn-code-head"><span class="learn-code-lang">{escape(t["learn_code_title"])}</span>'
                f'<span class="learn-try-done" data-learn-try-done{"" if done else " hidden"}>{done}</span></div>\n{ask}'
                f'<textarea class="learn-try-code" data-learn-try-code aria-label="{escape(t["learn_code_label"])}"'
                f' title="{escape(t["learn_code_help"])}" rows="{min(24, code.count(chr(10)) + 2)}" maxlength="{MAX_CODE}"'
                f' spellcheck="false" autocapitalize="off" autocomplete="off" autocorrect="off" wrap="off"'
                f' data-start="{escape(block.start)}">\n{escape(code)}</textarea>\n'
                f'<div class="learn-try-keys" role="toolbar" aria-label="{escape(t["learn_code_keys"])}">{keys}</div>\n'
                f'<div class="learn-try-foot"><button type="button" class="learn-run-go" data-learn-run-go hidden>'
                f'{escape(t["learn_code_check"])}</button>{hint}'
                f'<button type="button" class="learn-code-copy" data-learn-try-restart hidden>{escape(t["learn_code_restart"])}</button></div>\n'
                f'<ol class="learn-try-hints" data-learn-hints>{self.code_hints(block, tried.hints)}</ol>\n'
                f'<p class="learn-run-note" data-learn-run-note hidden></p>\n'
                f'<div class="learn-run-out" data-learn-run-out aria-live="polite"></div>\n'
                f'</div>\n')

    def hint_label(self, block: PythonCheck, asked: int) -> str:
        return self.t["learn_code_hint"] % (min(asked + 1, len(block.hints)), len(block.hints))

    def code_hints(self, block: PythonCheck, asked: int) -> str:
        """The hints he has asked for, and no other."""
        return "".join(f"<li>{self.inline(hint)}</li>" for hint in block.hints[:asked])

    def code_report(self, block: PythonCheck, report: Report, limits: Limits) -> str:
        """How his code did. Before it passes, of the tests only the first that fails is here."""
        t = self.t

        def row(name: str, text: str) -> str:
            return f'<dt>{escape(t[name])}</dt><dd><pre><code>{escape(text)}</code></pre></dd>'

        def fault(error: Fault) -> str:
            at = f'<dt>{escape(t["learn_code_line"] % error.line)}</dt><dd><pre><code>{escape(error.code)}</code></pre></dd>' if error.line else ""
            return row("learn_code_raised", f"{error.type}: {error.text}" if error.text else error.type) + at

        def wanted(test) -> str:
            return t["learn_code_raises"] % test.want if test.kind == "raises" else test.want

        if report.passed:
            tests = "".join(f'<dt>{n}</dt><dd><pre><code>{escape(test.call.strip() or t["learn_code_itself"])}\n→ {escape(wanted(test))}</code></pre></dd>'
                            for n, test in enumerate(block.tests, 1))
            explain = f'<div class="learn-try-explain">{self.inline(block.explain)}</div>\n' if block.explain else ""
            return (f'<div class="learn-run-result is-ok" data-learn-run-result>\n<p class="learn-run-status">'
                    f'{escape(t["learn_code_passed"] % (report.right, report.total))}</p>\n{explain}'
                    f'<details class="learn-try-tests"><summary>{escape(t["learn_code_tests"])}</summary><dl class="learn-try-facts">{tests}</dl></details>\n</div>\n')
        head, rows, note = t["learn_code_right"] % (report.right, report.total), "", ""
        if report.broken:
            head = t["learn_code_broken"]
        elif report.stopped:
            head = {"time": t["learn_code_time"] % _seconds(limits.seconds), "output": t["learn_run_stopped"]}.get(
                report.stopped, t["learn_code_died"])
        elif report.error:
            head, rows = t["learn_code_error"], fault(report.error)
        if report.failed and not report.error:
            failed = report.failed
            rows = row("learn_code_called", failed.test.call) if failed.test.call else ""
            if failed.error:
                rows += fault(failed.error)
            elif not report.stopped:
                rows += row("learn_code_printed" if failed.test.kind == "prints" else "learn_code_got", failed.got)
            rows += row("learn_code_want", wanted(failed.test))
            note = f'<div class="learn-try-explain">{self.inline(failed.test.note)}</div>\n' if failed.test.note else ""
        said = report.said if not (report.failed and report.failed.test.kind == "prints" and not report.failed.error) else ""
        printed = (f'<p class="learn-try-said">{escape(t["learn_code_said"])}</p>\n<pre class="learn-run-output"><code>{escape(said)}</code></pre>\n'
                   if said.strip() else "")
        facts = f'<dl class="learn-try-facts">{rows}</dl>\n' if rows else ""
        return (f'<div class="learn-run-result {"is-stopped" if report.stopped else "is-error"}" data-learn-run-result>\n'
                f'<p class="learn-run-status">{escape(head)}</p>\n{facts}{note}{printed}</div>\n')


def _seconds(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


# --- library values (LE-03) ------------------------------------------------------

def web_address(value: Any) -> str:
    """``value`` when it is one ``http``/``https`` address and nothing else, else ``""``.

    Any other scheme (``javascript:``, ``data:``, ``file:``) is never a link."""
    if isinstance(value, str) and _WEB_ADDRESS.fullmatch(value.strip()):
        return value.strip()
    return ""


def _link(url: str, text: str) -> str:
    return f'<a href="{escape(url)}" rel="noopener noreferrer">{escape(text)}</a>'


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return str(value)


def _short(value: Any) -> bool:
    """A list item that reads well inline: short text (not a link), or a short ``{en, es}`` pair."""
    if isinstance(value, dict):
        return set(value) == {"en", "es"} and all(_short(v) for v in value.values())
    return not isinstance(value, (list, tuple)) and not web_address(value) and len(_scalar(value)) <= 60


def value_html(value: Any) -> Markup:
    """A library field as HTML: every piece escaped, web addresses as links.

    A list of short plain values reads as one line ("python, numpy"; keywords
    "self-attention (autoatención), array"); any other list is a bulleted list. A mapping with ``title`` and ``url`` is a link;
    ``{en, es}`` (paper keywords) reads "en (es)"; any other mapping "key: value"."""
    if value is None:
        return Markup("")
    if isinstance(value, dict):
        url = web_address(value.get("url"))
        if url and isinstance(value.get("title"), str):
            rest = {k: v for k, v in value.items() if k not in ("title", "url")}
            more = f" ({value_html(rest)})" if rest else ""
            return Markup(_link(url, value["title"]) + more)
        if set(value) == {"en", "es"}:
            en, es = _scalar(value["en"]), _scalar(value["es"])
            return Markup(escape(en) if en.casefold() == es.casefold() else f"{escape(en)} ({escape(es)})")
        return Markup("; ".join(f"{escape(_scalar(k))}: {value_html(v)}" for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        if all(_short(v) for v in value):
            return Markup(", ".join(value_html(v) for v in value))
        items = "".join(f"<li>{value_html(v)}</li>" for v in value)
        return Markup(f'<ul class="learn-value-list">{items}</ul>')
    url = web_address(value)
    if url:
        return Markup(_link(url, url))
    return Markup(escape(_scalar(value)))
