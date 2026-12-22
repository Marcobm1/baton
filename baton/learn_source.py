"""Learn section (LE-26): the text of something he is going to read, from its address or a PDF.

Huo downloads the document itself and hands the whole text to the reader
(``learn_log``). The agent never opens an address: a page it opened could tell it to
open another one, and Claude Code's own fetch tool gives a small model's summary of the
page, not its text, so no quote could be checked against it.

- **Which addresses**: ``local_harness.validate_public_url`` (http and https, public
  hosts only), checked again at each redirect.
- **arXiv**: any address of a paper reads its HTML version, or the PDF when there is none.
- **What is kept of a page**: the text of ``<article>`` or ``<main>`` when the page has one
  that holds most of it, with headings, lists, table rows and formulas (their LaTeX), and
  its links apart. Menus, footers, forms and scripts are dropped.
- **PDF**: the text page by page, each with a ``[page n]`` line, so a quote knows its page.

``Source.url_of(quote)`` is the address of a sentence inside the original: a text
fragment (``#:~:text=``) on a page, ``#page=n`` in a PDF.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import quote, urldefrag, urljoin, urlsplit

import httpx

from .local_harness import ToolError, _default_http_client, validate_public_url

MAX_BYTES = 30 * 1024 * 1024    # of a download or an uploaded PDF
MAX_CHARS = 400_000             # of a document's text (about 100,000 tokens: a paper has 40,000 to 200,000 characters)
MIN_CHARS = 400                 # under this a page is a cookie wall, a login or an empty shell
MAX_PAGES = 400
MAX_LINKS = 400
TIMEOUT = 30.0
REDIRECTS = 5
REASONS = ("address", "blocked", "missing", "empty", "format", "too_big", "pdf", "unreachable")

_ARXIV = re.compile(r"/(?:abs|html|pdf)/((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7})(?:v\d+)?)(?:\.pdf)?/?$", re.I)
_PAGE = re.compile(r"^\[page (\d+)\]$", re.M)


def _arxiv(host: str | None, path: str) -> re.Match | None:
    host = host or ""
    return _ARXIV.search(path) if host == "arxiv.org" or host.endswith(".arxiv.org") else None


class SourceUnavailable(RuntimeError):
    """The document could not be read. ``reason`` is one of ``REASONS``."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(detail or reason)
        self.reason = reason if reason in REASONS else "unreachable"


@dataclass
class Source:
    url: str                    # the address he gave, or "" for a text or a PDF of his
    title: str
    text: str
    kind: str = "page"          # page | pdf | text
    read_from: str = ""         # the address the text came from, when it is another one (arXiv's HTML)
    total: int = 0              # characters before the cut
    links: list[tuple[str, str]] = field(default_factory=list)      # (text, address), in order

    @property
    def cut(self) -> bool:
        return self.total > len(self.text)

    def page_of(self, words: str) -> int | None:
        """The PDF page ``words`` is on (compared like ``fold``)."""
        found = self._where(words)
        if found is None:
            return None
        marks = [m for m in _PAGE.finditer(self.text) if m.start() <= found]
        return int(marks[-1].group(1)) if marks else None

    def _where(self, words: str) -> int | None:
        parts = [re.escape(word) for word in words.split()]
        found = re.search(r"\s+".join(parts), self.text, re.I) if parts else None
        return found.start() if found else None

    def url_of(self, words: str) -> str:
        """Where ``words`` is in the original, for a link. "" when he gave no address."""
        base = self.read_from or self.url
        if not base:
            return ""
        base = urldefrag(base).url
        if self.kind == "pdf":
            page = self.page_of(words)
            return f"{base}#page={page}" if page else base
        return f"{base}#:~:text={text_fragment(words)}"


def text_fragment(words: str) -> str:
    """``words`` as the value of ``#:~:text=``: whole when short, else its first and last words."""
    # A formula or a mark of ours is not on the page as written: the piece before it is enough to land there.
    plain = re.split(r"\$[^$]*\$|\||\[\d+(?:,\s*\d+)*\]", " ".join(words.split()))
    pieces = max(plain, key=len).strip(" ,.;:()[]\"'").split()

    def encoded(some: list[str]) -> str:
        return quote(" ".join(some), safe="").replace("-", "%2D")      # "-" separates the fragment's own parts

    return encoded(pieces) if len(pieces) <= 8 else f"{encoded(pieces[:4])},{encoded(pieces[-4:])}"


def address_key(url: str) -> str:
    """The same document, whatever its address: arXiv's three pages and versions, ``www``, a final slash,
    http and https, tracking parameters. Used to know that he already has a reading."""
    parts = urlsplit((url or "").strip())
    host = (parts.hostname or "").removeprefix("www.")
    if found := _arxiv(host, parts.path):
        return "arxiv:" + re.sub(r"v\d+$", "", found.group(1).lower())
    query = "&".join(sorted(p for p in parts.query.split("&") if p and not p.lower().startswith(("utm_", "ref=", "fbclid"))))
    return host + parts.path.rstrip("/") + (f"?{query}" if query else "")


# --- a page's text ---------------------------------------------------------------------

_DROP = {"script", "style", "noscript", "svg", "iframe", "template", "nav", "footer", "form", "button", "select", "dialog",
         "head"}
_VOID = {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "track", "param"}
_LINES = {"p", "div", "section", "article", "main", "header", "aside", "li", "tr", "blockquote", "pre", "hr", "br", "ul",
          "ol", "table", "figure", "figcaption", "dl", "dt", "dd", "details", "summary"}
_HEADINGS = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "#### ", "h6": "#### "}


class _Page(HTMLParser):
    """Text, links and the main element of a page. Standard library only."""

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.title = ""
        self.chunks: list[str] = []
        self.links: list[tuple[int, str, str]] = []            # (chunk it starts at, text, address)
        self.mains: list[tuple[int, int]] = []                 # chunk ranges of <article> and <main>
        self._open_mains: list[tuple[str, int]] = []
        self._drop: list[str] = []
        self._math = 0
        self._in_title = False
        self._link: tuple[int, str] | None = None

    def handle_starttag(self, tag, attrs):
        given = dict(attrs)
        if tag == "title" and not self.title:
            self._in_title = True
            return
        if self._drop or tag in _DROP:
            if tag not in _VOID:
                self._drop.append(tag)
            return
        if tag == "math":
            self._math += 1
            if self._math == 1 and (tex := " ".join((given.get("alttext") or "").split())):
                self.chunks.append(f"${tex}$")
            return
        if self._math:
            return
        if tag in ("article", "main"):
            self._open_mains.append((tag, len(self.chunks)))
        if tag in _HEADINGS:
            self.chunks.append("\n\n" + _HEADINGS[tag])
        elif tag == "li":
            self.chunks.append("\n- ")
        elif tag in ("td", "th"):
            self.chunks.append(" | ")
        elif tag in _LINES:
            self.chunks.append("\n")
        elif tag == "a" and given.get("href"):
            self._link = (len(self.chunks), urljoin(self.base, given["href"].strip()))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
            return
        if self._drop:
            if tag in self._drop:                              # a tag left open inside does not swallow the page
                while self._drop.pop() != tag:
                    pass
            return
        if tag == "math":
            self._math = max(0, self._math - 1)
            return
        if self._math:
            return
        if tag == "a" and self._link:
            start, address = self._link
            self._link = None
            text = " ".join("".join(self.chunks[start:]).split())
            if text and address.lower().startswith(("http://", "https://")):
                self.links.append((start, text[:200], address))
        elif tag in ("article", "main"):
            for i in range(len(self._open_mains) - 1, -1, -1):
                if self._open_mains[i][0] == tag:
                    self.mains.append((self._open_mains.pop(i)[1], len(self.chunks)))
                    break
        elif tag in _HEADINGS:
            self.chunks.append("\n")
        elif tag in _LINES:
            self.chunks.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._drop and not self._math:
            self.chunks.append(data)


def _tidy(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line for line in lines if line not in ("-", "|", "#", "##", "###", "####"))).strip()


def read_page(raw: str, url: str) -> tuple[str, str, list[tuple[str, str]]]:
    """``(title, text, links)`` of an HTML page."""
    page = _Page(url)
    page.feed(raw)
    page.close()
    start, end = 0, len(page.chunks)
    sizes = [(sum(map(len, page.chunks[a:b])), a, b) for a, b in page.mains]
    whole = sum(map(len, page.chunks))
    if sizes and (best := max(sizes))[0] >= max(MIN_CHARS, whole * 0.4):
        _, start, end = best
    here, seen, links = urldefrag(url).url, set(), []
    for at, text, address in page.links:
        if start <= at < end and urldefrag(address).url != here and address not in seen:
            seen.add(address)
            links.append((text, address))
    return " ".join(page.title.split()), _tidy("".join(page.chunks[start:end])), links[:MAX_LINKS]


# --- PDF -------------------------------------------------------------------------------

def read_pdf(raw: bytes) -> tuple[str, str]:
    """``(title, text)`` of a PDF, with a ``[page n]`` line before each page."""
    # Imported here: only a PDF needs the library.
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted and not reader.decrypt(""):
            raise SourceUnavailable("pdf", "it has a password")
        pages, size = [], 0
        for n, page in enumerate(reader.pages[:MAX_PAGES], 1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"[page {n}]\n{text}")
                size += len(text)
            if size > MAX_CHARS:
                break
        title = str((reader.metadata or {}).get("/Title") or "")
    except SourceUnavailable:
        raise
    except (PyPdfError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, OSError) as exc:
        raise SourceUnavailable("pdf", type(exc).__name__) from exc
    return " ".join(title.split()), "\n\n".join(pages)


# --- the download ----------------------------------------------------------------------

def _get(url: str, client: httpx.Client, resolve: Callable | None) -> tuple[str, str, bytes, str]:
    """``(final address, content type, body, encoding)``."""
    checks = {"resolve_fn": resolve} if resolve else {}
    try:
        current = validate_public_url(url, **checks)
        for _ in range(REDIRECTS + 1):
            with client.stream("GET", current) as answer:
                if answer.status_code in (301, 302, 303, 307, 308):
                    current = validate_public_url(urljoin(current, answer.headers.get("location", "")), **checks)
                    continue
                if answer.status_code in (404, 410):
                    raise SourceUnavailable("missing", f"HTTP {answer.status_code}")
                if answer.status_code >= 400:
                    raise SourceUnavailable("blocked", f"HTTP {answer.status_code}")
                body = bytearray()
                for chunk in answer.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise SourceUnavailable("too_big")
                kind = answer.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                return current, kind, bytes(body), answer.encoding or "utf-8"
        raise SourceUnavailable("unreachable", "too many redirects")
    except ToolError as exc:
        raise SourceUnavailable("address", str(exc)) from exc
    except httpx.HTTPError as exc:
        raise SourceUnavailable("unreachable", type(exc).__name__) from exc


def _arxiv_places(url: str) -> list[str]:
    parts = urlsplit(url)
    found = _arxiv(parts.hostname, parts.path)
    return [f"https://arxiv.org/{kind}/{found.group(1)}" for kind in ("html", "pdf")] if found else []


def fetch(url: str, *, client: Callable[[float], httpx.Client] = _default_http_client, resolve: Callable | None = None) -> Source:
    """The document at ``url``, or ``SourceUnavailable``."""
    url = url.strip()
    places = _arxiv_places(url) or [url]
    with client(TIMEOUT) as http:
        for n, place in enumerate(places):
            try:
                final, kind, body, encoding = _get(place, http, resolve)
                return _read(url, final, kind, body, encoding)
            except SourceUnavailable as exc:
                if exc.reason not in ("missing", "empty") or n == len(places) - 1:
                    raise
    raise SourceUnavailable("unreachable")


def _read(url: str, final: str, kind: str, body: bytes, encoding: str) -> Source:
    links: list[tuple[str, str]] = []
    if kind == "application/pdf" or body[:5] == b"%PDF-":
        shape, (title, text) = "pdf", read_pdf(body)
    else:
        if kind and not kind.startswith("text/") and kind not in ("application/xhtml+xml", "application/xml"):
            raise SourceUnavailable("format", kind)
        try:
            raw = body.decode(encoding, errors="replace")
        except LookupError:                                    # a page that names an encoding that does not exist
            raw = body.decode("utf-8", errors="replace")
        if kind in ("text/html", "application/xhtml+xml") or "<html" in raw[:2000].lower():
            shape, (title, text, links) = "page", read_page(raw, final)
        else:
            shape, title, text = "page", "", _tidy(raw)
    return _source(url, title, text, shape, "" if final == url else final, links)


def _source(url: str, title: str, text: str, kind: str, read_from: str = "", links=()) -> Source:
    if len(text) < MIN_CHARS:
        raise SourceUnavailable("pdf" if kind == "pdf" else "empty", f"{len(text)} characters of text")
    return Source(url=url, title=title, text=text[:MAX_CHARS], kind=kind, read_from=read_from, total=len(text), links=list(links))


def from_pdf(raw: bytes, url: str = "") -> Source:
    """A PDF he uploads."""
    if len(raw) > MAX_BYTES:
        raise SourceUnavailable("too_big")
    if raw[:1024].find(b"%PDF-") < 0:
        raise SourceUnavailable("format")
    title, text = read_pdf(raw)
    return _source(url, title, text, "pdf")


def from_text(text: str, url: str = "") -> Source:
    """A text he pastes, for a page that does not let Huo in."""
    return _source(url, "", re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n").replace("\x00", "")).strip(), "text")
