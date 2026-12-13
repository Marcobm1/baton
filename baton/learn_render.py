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
- ``check``       LE-04, graded inline questions (the quiz uses it too)
- ``widget``      LE-05, the sandboxed frame
- ``python_run``  LE-07, runnable code

Until then a check shows its prompt and options (never its answer or explanation),
a widget is a titled placeholder and ``python run`` is ordinary code.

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
from typing import Any

from markdown_it import MarkdownIt
from markupsafe import Markup, escape

from .learn_pages import library_url, term_language, term_names
from .learning import REFERENCE, Course, Exercise, Markdown, Part, PythonRun, Question, Reference, Term, Widget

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


def _build_markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable("table")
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
        if re.match(r"[a-z][a-z0-9+.-]*:", token.attrGet("href") or "", re.I):
            token.attrSet("rel", "noopener noreferrer")
        return self.renderToken(tokens, idx, options, env)

    for name, rule in (("learn_ref", learn_ref), ("blockquote_open", blockquote_open),
                       ("blockquote_close", blockquote_close), ("table_open", table_open),
                       ("table_close", table_close), ("image", image), ("link_open", link_open)):
        md.add_render_rule(name, rule)
    return md


_MD = _build_markdown()


# --- the renderer --------------------------------------------------------------

class PartRenderer:
    """Renders parts, statements and questions of one course into safe HTML.

    ``t`` is the page's UI strings (``i18n.strings``); content is shown as written."""

    def __init__(self, course: Course, t: dict[str, str]):
        self.course = course
        self.t = t
        self.used_terms: dict[str, Term] = {}     # glossary terms drawn so far, for ``term_data``

    # whole things ---------------------------------------------------------------

    def part(self, part: Part) -> Markup:
        return Markup("".join(self.block(block) for block in part.blocks))

    def statement(self, exercise: Exercise) -> Markup:
        """An exercise or reading check: its statement only. The rubric is never read here."""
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
        raise TypeError(f"unknown block {type(block).__name__}")

    def markdown(self, text: str) -> Markup:
        return Markup(_MD.render(text, {"learn": self}))

    def inline(self, text: str) -> Markup:
        return Markup(_MD.renderInline(text, {"learn": self}))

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
        return {"lang": [first_lang, second_lang], "terms": terms,
                "t": {"close": self.t["learn_close"], "related": self.t["learn_related"],
                      "open": self.t["learn_open_entry"]}}

    def check(self, question: Question) -> str:
        """LE-04 replaces this with a graded question. Never sends ``answer`` or ``explain``."""
        options = "".join(f"<li>{self.inline(option)}</li>" for option in question.options)
        hint = self.t["learn_check_multi"] if question.type == "multi" else self.t["learn_check_single"]
        return (f'<section class="learn-check" data-question="{escape(question.id)}">\n'
                f'<p class="learn-check-title">{escape(self.t["learn_check"])}'
                f' <span class="learn-check-type">{escape(hint)}</span></p>\n'
                f'<div class="learn-check-prompt">{self.inline(question.prompt)}</div>\n'
                f'<ol class="learn-check-options">{options}</ol>\n</section>\n')

    def widget(self, widget: Widget) -> str:
        """LE-05 replaces this with the sandboxed frame."""
        return (f'<figure class="learn-widget" data-widget="{escape(widget.src)}">\n'
                f"<figcaption>{escape(widget.title)}</figcaption>\n"
                f'<p class="learn-widget-later">{escape(self.t["learn_widget_later"])}</p>\n</figure>\n')

    def python_run(self, block: PythonRun) -> str:
        """LE-07 replaces this with runnable code; for now it is ordinary Python code."""
        return f'<pre class="learn-code"><code class="language-python">{escape(block.code)}</code></pre>\n'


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
