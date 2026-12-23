"""LE-26: his readings (docs/learning.md#readings-le-26-2026-12-22).

Content comes from docs/learning-example only. No test downloads anything or starts a real
agent: tests/conftest.py hides Claude Code, and these tests inject ``run``, ``find`` and ``get``."""

from __future__ import annotations

import html
import io
import json
import re
import subprocess

import httpx
import pytest

from baton import db, learn_log, learn_source
from baton.config import Settings
from baton.learn_log import (COVER_SCHEMA, MAX_NOTE, MAX_QUESTION, QUOTA_FLOOR, REASONS, SCHEMA, LogReader, ReadingUnavailable, Reply,
                             command, log_of, next_number, read_stream)
from baton.learn_log import run_claude as real_run_claude      # the original, before conftest replaces it
from baton.learn_source import Source, SourceUnavailable, address_key, fetch, from_pdf, from_text, read_page, text_fragment
from baton.learning import load_course
from test_learn_pages import EN, ES, course_copy, main_of, make_client  # noqa: F401
from test_learn_progress import token

HOME = "/learn/readings"
PAPER = "https://arxiv.org/abs/2601.00001"
KEPT = "The trap kept 52% of the attackers for more than ten minutes."
TEXT = ("# A study of traps\n\nWe built a trap and watched who came.\n" + KEPT + "\nThe baseline kept 14%, with the same rule.\n"
        + "Nothing else changed between the two runs of the experiment. " * 160)      # long enough not to be a cover page
BODY = ("## The question\n\nDoes a trap that tells one story hold people longer? It kept 52% of them [^1], against 14% [^2].\n\n"
        "## A critical reading\n\nThe rule was **theirs** [^3], see [the code](https://example.org/code) and "
        "[this](https://evil.example/x). " + "It holds for this attacker and no other. " * 5)
RESULT = {
    "title": "A study of traps", "summary": "A trap with one story kept 52% of the attackers [^1].",
    "facts": [{"label": "What it is", "value": "An experiment."}, {"label": "Conflicts", "value": "None stated."}],
    "how_to_read": "Start with section 3. About 40 minutes.", "body": BODY,
    "evidence": [{"doc": 1, "quote": KEPT}, {"doc": 1, "quote": "The baseline kept 14%"}, {"doc": 1, "quote": "The rule was chosen by a committee"}],
    "connections": [{"to": "1", "why": "Same tool."}, {"to": "01-python-basics/01-lists", "why": "The lists it uses."},
                    {"to": "77", "why": "Not in the log."}],
    "questions": ["Why would another rule change the result?"],
    "next": [{"title": "The follow-up", "url": "https://example.org/next", "why": "Repeats it."},
             {"title": "Made up", "url": "https://nowhere.example/y", "why": "?"}],
    "warning": "",
}
ANSWER = {"answer": "It means they stayed [^1].", "evidence": [{"doc": 1, "quote": KEPT}]}


def source(url: str = PAPER, text: str = TEXT, **kw) -> Source:
    return Source(url, kw.pop("title", "A study"), text, total=len(text),
                  links=kw.pop("links", [("the code", "https://example.org/code"), ("next", "https://example.org/next")]), **kw)


class Fake:
    """Stands in for Claude Code and for the download; records what each got."""

    def __init__(self, *replies, pages: dict | None = None):
        self.replies, self.pages = list(replies) or [RESULT], pages
        self.calls: list[tuple[str, str, dict, dict]] = []
        self.got: list[str] = []

    def run(self, system, user, schema, **kwargs) -> Reply:
        self.calls.append((system, user, schema, kwargs))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return Reply(json.loads(json.dumps(reply)))

    def get(self, url: str) -> Source:
        self.got.append(url)
        page = (self.pages or {}).get(url, source(url) if self.pages is None else SourceUnavailable("missing"))
        if isinstance(page, Exception):
            raise page
        return page


def with_reader(client, *replies, pages=None, quota=None, found=True, model="opus", background=False, **kw) -> Fake:
    fake = Fake(*replies, pages=pages)
    ctx = client.app.state.ctx
    ctx.catalog_fn = lambda agent: {"opus": {"label": "Opus 5.6", "efforts": ["low", "medium", "high", "max"]},
                                    "haiku": {"label": "Haiku 5.5", "efforts": ["low", "medium"]}}
    ctx.offer_fn = lambda agent, catalog, keep=(): catalog
    ctx.learn_log = LogReader(ctx.settings.data_dir, model=model, effort="high", run=fake.run, get=fake.get, background=background,
                              find=lambda: "claude" if found else None, quota_left=lambda model: quota, **kw)
    return fake


def post(client, path: str, csrf: str | None = None, **data):
    files = data.pop("files", None)
    return client.post(path, data={"csrf": token(client) if csrf is None else csrf, **data}, files=files, follow_redirects=False)


def give(client, url: str = PAPER, **data):
    return post(client, HOME, url=url, **data)


def store(client):
    return client.app.state.ctx.learn_log.store


# --- what a page, a PDF and an address give ------------------------------------------------

PAGE = """<html><head><title> On   traps </title><style>x{}</style></head><body><nav><a href="/menu">Menu</a></nav>
<article><h1>On traps</h1><p>First <b>words</b> of the text &amp; more.</p><script>alert(1)</script>
<p>As <a href="/paper.pdf">the report</a> says, <math alttext="x^2"><mi>x</mi></math> grows.</p>
<table><tr><th>Trap</th><th>Kept</th></tr><tr><td>story</td><td>52%</td></tr></table><ul><li>one</li></ul>FILLER</article>
<footer>All rights reserved</footer></body></html>""".replace("FILLER", "<p>" + "Plain words that fill the page. " * 30 + "</p>")


def test_a_page_gives_its_text_its_tables_its_formulas_and_its_links():
    title, text, links = read_page(PAGE, "https://site.example/post")
    assert title == "On traps" and text.startswith("# On traps\n\nFirst words of the text & more.")
    assert "As the report says, $x^2$ grows." in text and "| story | 52%" in text and "- one" in text
    assert "Menu" not in text and "alert" not in text and "rights" not in text and "x{}" not in text
    assert links == [("the report", "https://site.example/paper.pdf")]
    # A tag left open inside something dropped does not swallow the page.
    assert "after" in read_page("<body><nav><div><p>menu</nav><p>after</p></body>", "https://x.example/")[1]


@pytest.mark.parametrize("url", ["https://arxiv.org/abs/2601.00001v2", "http://www.arxiv.org/pdf/2601.00001", PAPER + "/",
                                 "https://arxiv.org/html/2601.00001v1", "https://export.arxiv.org/pdf/2601.00001.pdf"])
def test_one_paper_is_one_reading_whatever_its_address(url):
    assert address_key(url) == address_key(PAPER) == "arxiv:2601.00001"


def test_other_addresses_are_compared_without_what_does_not_matter():
    assert address_key("https://www.site.example/a/?utm_source=x") == address_key("http://site.example/a")
    assert address_key("https://site.example/a?id=1") != address_key("https://site.example/a?id=2")
    assert address_key("https://notarxiv.org/abs/2601.00001") != address_key(PAPER)


def test_a_quote_becomes_an_address_inside_the_original():
    assert text_fragment("It kept 52% of them") == "It%20kept%2052%25%20of%20them"
    assert text_fragment("one two three four five six seven eight nine") == "one%20two%20three%20four,six%20seven%20eight%20nine"
    assert text_fragment("(a well-known trap)") == "a%20well%2Dknown%20trap"      # "-" separates the parts of a fragment
    assert source().url_of(KEPT).startswith(PAPER + "#:~:text=The%20trap%20kept%2052%25,")
    pdf = Source("https://x.example/a.pdf", "", "[page 1]\nintro\n\n[page 2]\nthe  trap\nkept them", kind="pdf")
    assert pdf.url_of("The trap kept") == "https://x.example/a.pdf#page=2"
    assert pdf.url_of("not there") == "https://x.example/a.pdf"
    assert from_text(TEXT).url_of(KEPT) == ""                                    # his own text has no address


def web(pages: dict, seen: list | None = None):
    def answer(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(str(request.url))
        return pages.get(str(request.url), httpx.Response(404))

    return lambda timeout: httpx.Client(transport=httpx.MockTransport(answer))


def public(host, *a, **kw):
    return [(2, 1, 6, "", ("93.184.216.34", 443))]


def html_page(text: str) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=text)


def test_a_paper_is_read_from_its_html_or_else_from_its_pdf(monkeypatch):
    seen: list[str] = []
    page = fetch(PAPER, client=web({"https://arxiv.org/html/2601.00001": html_page(PAGE)}, seen), resolve=public)
    assert (page.url, page.read_from, page.kind) == (PAPER, "https://arxiv.org/html/2601.00001", "page")
    monkeypatch.setattr(learn_source, "read_pdf", lambda raw: ("T", TEXT))
    seen.clear()
    pdf = fetch(PAPER, client=web({"https://arxiv.org/pdf/2601.00001": httpx.Response(200, content=b"%PDF-1.7 x")}, seen), resolve=public)
    assert pdf.kind == "pdf" and seen == ["https://arxiv.org/html/2601.00001", "https://arxiv.org/pdf/2601.00001"]


def test_what_cannot_be_read_says_why():
    def reason(url, pages=None, resolve=public):
        with pytest.raises(SourceUnavailable) as caught:
            fetch(url, client=web(pages or {}), resolve=resolve)
        return caught.value.reason

    site = "https://site.example/a"
    assert reason(site) == "missing"
    assert reason(site, {site: httpx.Response(403)}) == "blocked"
    assert reason(site, {site: html_page("<p>Accept cookies</p>")}) == "empty"
    assert reason(site, {site: httpx.Response(200, headers={"content-type": "image/png"}, content=b"x")}) == "format"
    # Nothing inside his network, also not after a redirect.
    inside = [(2, 1, 6, "", ("192.168.1.1", 443))]
    assert reason(site, resolve=lambda *a, **kw: inside) == "address" and reason("file:///etc/passwd") == "address"
    moved = {site: httpx.Response(302, headers={"location": "http://127.0.0.1:8787/"})}
    assert reason(site, moved, lambda host, *a, **kw: [(2, 1, 6, "", ("127.0.0.1", 80))] if host == "127.0.0.1" else public(host)) == "address"
    assert reason(site, {site: httpx.Response(302, headers={"location": site})}) == "unreachable"


def pdf_of(words: str) -> bytes:
    """A real one-page PDF, small enough to write by hand."""
    stream = b"BT /F1 12 Tf 20 700 Td 14 TL " + b" ".join(b"(" + line.encode() + b") Tj T*" for line in words.split("\n")) + b" ET"
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
             b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, places = io.BytesIO(b""), []
    out.write(b"%PDF-1.4\n")
    for n, part in enumerate(parts, 1):
        places.append(out.tell())
        out.write(b"%d 0 obj%s endobj\n" % (n, part))
    start = out.tell()
    out.write(b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in places))
    out.write(b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start)
    return out.getvalue()


def test_a_pdf_gives_its_text_by_pages():
    given = from_pdf(pdf_of("\n".join(["The trap kept them."] * 30)), "https://x.example/a.pdf")
    assert given.kind == "pdf" and given.text.startswith("[page 1]\nThe trap kept them.")
    assert given.url_of("The trap kept them.") == "https://x.example/a.pdf#page=1"
    for raw, reason in ((b"not a pdf", "format"), (b"%PDF-1.4 broken", "pdf"), (pdf_of("Scanned"), "pdf")):
        with pytest.raises(SourceUnavailable) as caught:
            from_pdf(raw)
        assert caught.value.reason == reason
    with pytest.raises(SourceUnavailable):
        from_text("too short")


# --- the log ------------------------------------------------------------------------------

def test_the_log_joins_the_library_and_the_table_and_the_numbers_go_on(tmp_path, course_copy):  # noqa: F811
    client = make_client(tmp_path, course_copy)
    with_reader(client)
    course = load_course(course_copy)
    assert [(r.n, r.paper, r.status) for r in log_of(course, [])] == [(1, "numpy-array-programming", "pending")]
    assert next_number([]) == 1
    assert give(client).headers["location"] == f"{HOME}/1"
    [new, old] = log_of(course, store(client).all())
    assert (new.n, new.title, new.status, new.url) == (2, "A study of traps", "reading", f"{HOME}/1") and old.n == 1
    # Written in papers.yml later, with the same address: still one reading.
    with (course_copy / "library" / "papers.yml").open("a", encoding="utf-8") as file:
        file.write("- id: traps\n  n: 9\n  title: Traps\n  authors: Doe\n  year: 2026\n  url: https://arxiv.org/pdf/2601.00001v3\n"
                   "  kind: technical\n  status: read\n  summary: One line.\n- id: only-cited\n  title: Cited\n  authors: Roe\n  year: 2020\n"
                   "  url: https://example.org/cited\n  kind: technical\n")
    course = load_course(course_copy)
    assert not course.problems
    rows = log_of(course, store(client).all())
    assert [(r.n, r.paper) for r in rows] == [(9, "traps"), (1, "numpy-array-programming")] and rows[0].reading.id == 1


def test_the_list_says_when_he_read_one_and_why_he_noted_another(tmp_path, course_copy):  # noqa: F811
    with (course_copy / "library" / "papers.yml").open("a", encoding="utf-8") as file:
        file.write("- {id: done, n: 7, title: Done, authors: Doe, year: 2026, status: read, read_on: '2026-11-06'}\n"
                   "- {id: half, n: 8, title: Half, authors: Doe, year: 2026, status: reading, read_on: '2026-11-07'}\n"
                   "- {id: later, title: Later, authors: Roe, year: 2026, status: pending, why: It repeats the first one}\n")
    page = main_of(make_client(tmp_path, course_copy).get(HOME).text)
    assert EN["learn_log_read_on"] % "2026-11-06" in page and "2026-11-07" not in page      # not finished yet
    assert '<p class="learn-lib-blurb">It repeats the first one</p>' in page


def _course_with(course_copy, *entries):                                          # noqa: F811
    with (course_copy / "library" / "papers.yml").open("a", encoding="utf-8") as file:
        file.writelines("- " + json.dumps({"authors": "Doe", "year": 2026} | entry) + "\n" for entry in entries)


def _lists(page: str) -> dict[str, list[str]]:
    """The numbers in each list of the page, in order; the ones behind "See all" with a "+", the hidden ones left out."""
    out = {}
    for part in page.split('data-learn-group="')[1:]:
        rows = re.findall(r'<li class="learn-lib-row learn-log-row"( data-more)? data-search="[^"]*"(?: id="[^"]*")?( hidden)?>\s*<span[^>]*>([^<]+)<', part)
        out[part.split('"')[0]] = [n + ("+" if more else "") for more, hidden, n in rows if not hidden]
    return out


def test_what_is_ready_goes_first_and_what_he_has_read_goes_apart(tmp_path, course_copy):  # noqa: F811
    _course_with(course_copy, *({"id": f"half-{n}", "n": n, "title": f"Half {n}", "status": "reading"} for n in range(10, 18)),
                 {"id": "old", "n": 30, "title": "Old one", "status": "read", "read_on": "2026-11-01"},
                 {"id": "new", "n": 20, "title": "New one", "status": "read", "read_on": "2026-12-01"})
    client = make_client(tmp_path, course_copy)
    with_reader(client)
    give(client, "https://arxiv.org/abs/2601.00001")
    store(client).change(1, n=2)                                                # explained here, with the lowest number
    page = main_of(client.get(HOME).text)
    assert _lists(page) == {"reading": ["2", "17", "16", "15", "14", "13", "12+", "11+", "10+"], "pending": ["1"], "read": ["20", "30"]}
    assert EN["learn_log_all"] % 9 in page and page.count("learn-log-more") == 1 and " has-read" in page
    assert page.index('data-learn-group="reading"') < page.index('data-learn-group="pending"') < page.index('data-learn-group="read"')

    found = main_of(client.get(HOME, params={"q": "  ONE new "}).text)           # without scripts too, and after Back
    assert _lists(found) == {"reading": [], "pending": [], "read": ["20"]} and EN["learn_shown"] % (1, 12) in found
    assert 'value="ONE new"' in found and re.search(r'data-learn-none>', found) is None
    assert re.search(r'data-learn-none>', main_of(client.get(HOME, params={"q": "nobody"}).text))
    assert re.search(r'data-learn-group="pending" open>', main_of(client.get(HOME, params={"q": "numpy"}).text))


def test_an_address_is_a_title_only_until_its_text_is_here(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client, ReadingUnavailable("failed"))
    address = "https://www.example.org/blog/2026-traps/#overview"
    post(client, HOME, url=address, later="1")
    page = main_of(client.get(HOME).text)
    assert ">example.org/blog/2026-traps</a>" in page and '<span>example.org</span>' not in page      # said once
    assert "<h1>example.org/blog/2026-traps</h1>" in client.get(f"{HOME}/1").text
    fake.pages = {address: SourceUnavailable("missing")}
    post(client, f"{HOME}/1/explain")
    assert store(client).get(1).title == "example.org/blog/2026-traps"
    fake.pages = {address: source(address)}
    post(client, f"{HOME}/1/explain")
    kept = store(client).get(1)
    assert kept.state == "failed" and kept.title == source(address).title and fake.calls      # its name, though nothing was written


def test_a_paper_of_the_library_keeps_its_number_and_its_page_offers_the_explanation(tmp_path):
    client = make_client(tmp_path)
    entry = "/learn/library/papers/numpy-array-programming"
    assert EN["learn_log_explain"] not in main_of(client.get(entry).text)      # no agent on this computer
    with_reader(client)
    url = re.search(r'name="url" value="([^"]+)"', main_of(client.get(entry).text)).group(1)
    give(client, html.unescape(url))
    [kept] = store(client).all()
    assert (kept.n, kept.paper, kept.status) == (1, "numpy-array-programming", "reading")
    assert f'href="{HOME}/1"' in main_of(client.get(entry).text)
    assert main_of(client.get(HOME).text).count('class="learn-lib-row learn-log-row"') == 1


def test_a_paper_he_read_before_gets_its_status_and_note_without_an_agent(tmp_path):
    client = make_client(tmp_path)                                             # no agent on this computer
    page = main_of(client.get("/learn/library/papers/numpy-array-programming").text)
    where = re.search(r'formaction="([^"]+)"', page).group(1)
    assert post(client, where).headers["location"] == f"{HOME}/1" == post(client, where).headers["location"]      # twice, one reading
    [kept] = store(client).all()
    assert (kept.n, kept.paper, kept.status, kept.state) == (1, "numpy-array-programming", "pending", "")
    post(client, f"{HOME}/1/status", status="read")
    assert store(client).get(1).status == "read" and store(client).get(1).n == 1
    page = main_of(client.get("/learn/library/papers/numpy-array-programming").text)
    assert f'href="{HOME}/1">{EN["learn_log_keep"]}</a>' in page and "formaction" not in page
    assert post(client, f"{HOME}/paper/nobody").status_code == 404 and post(client, where, csrf="wrong").status_code == 403


def test_what_an_earlier_log_kept_is_on_both_pages_and_not_in_the_prompt(tmp_path, course_copy):  # noqa: F811
    papers = course_copy / "library/papers.yml"
    before = papers.read_text(encoding="utf-8")
    papers.write_text(before + """  record: |
    **Result.** It kept <b>52%</b>. RECORDED-HERE

    **See:** [[paper:numpy-array-programming|1]].
""", encoding="utf-8")
    assert not load_course(course_copy).problems
    client = make_client(tmp_path, course_copy)
    fake = with_reader(client)
    page = main_of(client.get("/learn/library/papers/numpy-array-programming").text)
    section = page[page.index('id="record"'):page.index(EN["learn_cited_by"])]
    assert "<p><strong>Result.</strong> It kept &lt;b&gt;52%&lt;/b&gt;." in section and "<dt>record</dt>" not in page
    assert 'href="/learn/library/papers/numpy-array-programming"' in section and ">1</a>" in section
    post(client, f"{HOME}/paper/numpy-array-programming")
    page = main_of(client.get(f"{HOME}/1").text)
    assert '<details class="learn-log-evidence" id="record" open>' in page and "RECORDED-HERE" in page
    post(client, f"{HOME}/1/explain")
    page = main_of(client.get(f"{HOME}/1").text)
    assert '<details class="learn-log-evidence" id="record">' in page and "RECORDED-HERE" in page      # the explanation goes first
    [(system, user, _, _)] = fake.calls
    assert "RECORDED-HERE" not in system + user

    papers.write_text(before + "  record: See [[paper:nobody|7]].\n", encoding="utf-8")
    assert any("nobody" in problem.message for problem in load_course(course_copy).problems)


# --- giving one ----------------------------------------------------------------------------

def test_an_address_is_downloaded_explained_checked_and_kept(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client)
    assert give(client, "arxiv.org/abs/2601.00001").headers["location"] == f"{HOME}/1"      # without https://
    assert fake.got == [PAPER]
    [(system, user, schema, kwargs)] = fake.calls
    assert schema is SCHEMA and (kwargs["model"], kwargs["effort"]) == ("opus", "high")
    assert KEPT in user and KEPT not in system and "- the code: https://example.org/code" in user      # the document never becomes a rule
    assert "1. Array programming with NumPy (2020)" in system and "01-python-basics/01-lists: " in system

    [kept] = store(client).all()
    assert (kept.n, kept.state, kept.status, kept.title, kept.label) == (2, "ready", "reading", "A study of traps", "Opus 5.6 (high)")
    assert kept.summary == "A trap with one story kept 52% of the attackers."                       # no marks in the log
    assert [e["found"] for e in kept.result["evidence"]] == [True, True, False]
    assert [c["to"] for c in kept.result["connections"]] == ["1", "01-python-basics/01-lists"]      # 77 is nobody
    assert [n["url"] for n in kept.result["next"]] == ["https://example.org/next", ""]              # an address nobody returned is not one
    assert "[the code](https://example.org/code)" in kept.result["body"] and "evil.example" not in json.dumps(kept.result)

    page = main_of(client.get(f"{HOME}/1").text)
    assert f'{PAPER}#:~:text=The%20trap%20kept%2052%25,' in page
    assert re.search(r'<sup class="learn-cite is-missing"><a href="#quote-3"[^>]*>3\?</a></sup>', page) and 'id="quote-3" class="is-missing"' in page
    assert EN["learn_log_quotes"] % (2, 3) in page and EN["learn_log_quote_missing"] in page
    assert "<strong>theirs</strong>" in page and EN["learn_log_n"] % 2 in page and "[^" not in page
    assert 'href="/learn/library/papers/numpy-array-programming"' in page and 'href="/learn/01-python-basics/01-lists"' in page
    assert EN["learn_help_foot"] in page and "Opus 5.6 (high)" in page
    listed = main_of(client.get(HOME).text)
    assert "A study of traps" in listed and "arxiv.org" in listed and EN["learn_log_ready"] in listed


def test_the_same_document_is_not_explained_twice(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client)
    give(client)
    assert give(client, "https://arxiv.org/pdf/2601.00001v2").headers["location"] == f"{HOME}/1"
    assert len(fake.calls) == 1 and len(store(client).all()) == 1


def test_he_chooses_the_model_and_the_last_choice_stays(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client)
    page = main_of(client.get(HOME).text)
    assert '<option value="opus" selected>Opus 5.6</option>' in page and '<option value="high" selected>' in page
    give(client, model="haiku", effort="low")
    assert (fake.calls[0][3]["model"], fake.calls[0][3]["effort"]) == ("haiku", "low")
    page = main_of(client.get(HOME).text)
    assert '<option value="haiku" selected>' in page and '<option value="low" selected>' in page
    # An effort that model does not have, and a model nobody offers.
    give(client, "https://site.example/b", model="haiku", effort="max")
    give(client, "https://site.example/c", model="gpt --evil", effort="low")
    assert [(k["model"], k["effort"]) for *_, k in fake.calls[1:]] == [("haiku", "medium"), ("opus", "low")]


def test_only_noted_for_later_it_costs_nothing_and_has_no_number(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client)
    assert give(client, "https://site.example/later", later="1").headers["location"] == f"{HOME}#r-1"
    [kept] = store(client).all()
    assert (kept.n, kept.status, kept.state, fake.calls, fake.got) == (None, "pending", "", [], [])
    assert EN["learn_log_explain"] in main_of(client.get(f"{HOME}/1").text)
    post(client, f"{HOME}/1/explain")
    [kept] = store(client).all()
    assert (kept.n, kept.status, kept.state) == (2, "reading", "ready")


def test_a_pdf_or_a_text_of_his_instead_of_an_address(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client)
    give(client, "", text=TEXT)
    assert fake.got == [] and KEPT in fake.calls[0][1] and "(none: they gave the text)" in fake.calls[0][1]
    page = main_of(client.get(f"{HOME}/1").text)
    assert EN["learn_log_original"] not in page and 'href="#quote-1"' in page       # its quotes lead to the list
    words = "\n".join([KEPT] * 12)
    give(client, "", files={"pdf": ("a.pdf", pdf_of(words), "application/pdf")})
    assert KEPT in fake.calls[1][1] and store(client).get(2).sources[0]["kind"] == "pdf"
    # With an address as well: the quotes have somewhere to go.
    give(client, "https://site.example/wall", text=TEXT)
    assert store(client).get(3).result["evidence"][0]["url"].startswith("https://site.example/wall#:~:text=")


@pytest.mark.parametrize("data,why", [({"url": ""}, "nothing"), ({"url": "javascript:alert(1)"}, "address"), ({"url": "a paper on traps"}, "address"), ({"url": "", "text": "short"}, "empty")])
def test_what_is_no_document_says_so_and_leaves_nothing(tmp_path, data, why):
    client = make_client(tmp_path, lang="es")
    fake = with_reader(client)
    where = post(client, HOME, **data).headers["location"]
    assert f"failed={why}" in where and ES[f"learn_log_why_{why}"] in main_of(client.get(where).text)
    assert not fake.calls and not store(client).all()


def test_a_page_that_only_announces_a_report_brings_it_along(tmp_path):
    short = source("https://lab.example/news", "We publish a report today. " * 30, links=[
        ("Careers", "https://lab.example/jobs"), ("the full report", "https://lab.example/report.pdf")])
    report = source("https://lab.example/report.pdf", TEXT, kind="pdf", links=[])
    client = make_client(tmp_path)
    fake = with_reader(client, {"read_also": [2, 2, 99, "1"]}, RESULT, pages={short.url: short, report.url: report})
    give(client, short.url)
    cover, main = fake.calls
    assert cover[2] is COVER_SCHEMA and cover[3]["search"] is False and cover[3]["effort"] == "low"
    assert "2. the full report: https://lab.example/report.pdf" in cover[1]
    assert fake.got == [short.url, report.url] and "<<<DOCUMENT 2 " in main[1] and KEPT in main[1]
    kept = store(client).get(1)
    assert [s["url"] for s in kept.sources] == [short.url, report.url]
    assert kept.result["evidence"][0]["found"] and kept.result["evidence"][0]["url"].startswith(report.url)
    # The report that cannot be read is left out; the page is explained all the same.
    with_reader(client, {"read_also": [2]}, RESULT, pages={short.url: short})
    post(client, f"{HOME}/1/explain", fresh="1")
    assert store(client).get(1).state == "ready" and len(store(client).get(1).sources) == 1


# --- when it goes wrong ----------------------------------------------------------------------

@pytest.mark.parametrize("reason", REASONS)
def test_every_reason_has_its_words_in_both_languages(reason):
    assert EN[f"learn_log_why_{reason}"] and ES[f"learn_log_why_{reason}"] != EN[f"learn_log_why_{reason}"]


def test_a_failure_is_said_and_can_be_tried_again(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client, RESULT, pages={PAPER: SourceUnavailable("blocked")})
    give(client)
    page = main_of(client.get(f"{HOME}/1").text)
    assert EN["learn_log_why_blocked"] in page and EN["learn_log_try"] in page and '<details class="learn-log-own" open>' in page
    assert EN["learn_log_failed"] in main_of(client.get(HOME).text) and not fake.calls
    post(client, f"{HOME}/1/explain", text=TEXT)
    assert store(client).get(1).state == "ready" and store(client).get(1).n == 2


def test_an_empty_reply_is_asked_for_once_more_and_a_limit_is_not(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client, {**RESULT, "body": "Sorry."}, RESULT)
    give(client)
    assert len(fake.calls) == 2 and store(client).get(1).state == "ready"
    for reply, reason in ((ReadingUnavailable("quota"), "quota"), (ReadingUnavailable("timeout"), "timeout"), (KeyError("x"), "failed")):
        fake = with_reader(client, reply)
        give(client, f"https://site.example/{reason}")
        assert len(fake.calls) == 1 and store(client).all()[-1].reason == reason


def test_a_low_quota_or_no_agent_asks_nothing(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client, quota=QUOTA_FLOOR / 2)
    give(client)
    assert (store(client).get(1).reason, fake.calls, fake.got) == ("quota", [], [])
    for off in ({"found": False}, {"model": ""}):
        with_reader(client, **off)
        page = main_of(client.get(HOME).text)
        assert EN["learn_log_off"] in page and "<textarea" not in page and 'href="/learn/readings/1"' in page
        assert client.get(f"{HOME}/1").status_code == 200


def test_what_huo_was_writing_when_it_stopped_can_be_sent_again(tmp_path):
    client = make_client(tmp_path)
    with_reader(client)
    give(client)
    store(client).change(1, state="working")
    question = store(client).add_ask(1, "And why?", "Opus")
    page = main_of(client.get(f"{HOME}/1").text)
    assert EN["learn_log_why_interrupted"] in page and "<strong>theirs</strong>" in page      # what there was is still there
    assert client.get(f"{HOME}/1/state").json() == {"busy": False, "stage": ""}
    fake = with_reader(client, ANSWER)
    post(client, f"{HOME}/1/ask", again=question.id)
    [asked] = store(client).asks(1)
    assert (asked.question, asked.state, len(fake.calls)) == ("And why?", "ready", 1)


def test_explaining_it_again_uses_the_kept_text_and_never_loses_what_there_was(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client, RESULT, {**RESULT, "summary": "Second."}, ReadingUnavailable("quota"))
    give(client)
    post(client, f"{HOME}/1/explain", model="haiku", effort="low")
    assert fake.got == [PAPER] and (store(client).get(1).summary, store(client).get(1).model) == ("Second.", "haiku")
    post(client, f"{HOME}/1/explain", model="opus", effort="high", fresh="1")
    kept = store(client).get(1)
    assert fake.got == [PAPER] * 2 and (kept.state, kept.reason, kept.summary, kept.model) == ("ready", "quota", "Second.", "haiku")
    page = html.unescape(main_of(client.get(f"{HOME}/1").text))
    assert EN["learn_log_why_quota"] in page and 'id="learn-help-question"' in page


def test_it_works_in_the_background_one_at_a_time_and_the_page_waits(tmp_path):
    import threading
    client = make_client(tmp_path)
    go, inside = threading.Event(), threading.Event()
    fake = with_reader(client, background=True)
    run = fake.run

    def slow(*args, **kwargs):
        inside.set()
        assert go.wait(20)
        return run(*args, **kwargs)

    reader = client.app.state.ctx.learn_log
    reader._run = slow
    give(client)
    assert inside.wait(20)
    give(client, "https://site.example/second")
    assert client.get(f"{HOME}/1/state").json() == {"busy": True, "stage": EN["learn_log_stage_reading"]}
    assert client.get(f"{HOME}/2/state").json()["stage"] == EN["learn_log_stage_waiting"]
    page = main_of(client.get(f"{HOME}/1").text)
    assert f'data-learn-log-state="{HOME}/1/state"' in page and EN["learn_log_remove_yes"] not in page
    assert f'data-learn-log-state="{HOME}/2/state"' in main_of(client.get(HOME).text)
    post(client, f"{HOME}/1/explain")                          # a second click changes nothing
    post(client, f"{HOME}/1/remove")                           # nor can it be taken out meanwhile
    go.set()
    for thread in threading.enumerate():
        if thread.name.startswith("learn-log-"):
            thread.join(20)
    assert [r.state for r in store(client).all()] == ["ready", "ready"] and len(fake.calls) == 2


# --- on its page ------------------------------------------------------------------------------

def test_reading_it_is_his_to_say_and_his_note_is_his(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client, RESULT, ANSWER)
    give(client)
    assert store(client).get(1).status == "reading"              # explained is not read
    post(client, f"{HOME}/1/status", status="read")
    day = store(client).get(1).read_on
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", day) and EN["learn_log_read_on"] % day in main_of(client.get(HOME).text)
    post(client, f"{HOME}/1/note", note="My own <b>words</b>")
    assert "My own &lt;b&gt;words&lt;/b&gt;" in main_of(client.get(f"{HOME}/1").text)
    post(client, f"{HOME}/1/ask", question="Is it true?")
    assert "My own" not in fake.calls[-1][1] and "My own" not in fake.calls[-1][0]      # never sent
    post(client, f"{HOME}/1/status", status="reading")
    assert store(client).get(1).read_on == ""
    assert post(client, f"{HOME}/1/status", status="skimmed").status_code == 400
    assert post(client, f"{HOME}/1/note", note="x" * (MAX_NOTE + 1)).status_code == 413


def test_a_question_is_answered_with_the_document_and_kept(tmp_path):
    client = make_client(tmp_path, lang="es")
    fake = with_reader(client, RESULT, ANSWER)
    give(client, model="haiku", effort="low")
    assert post(client, f"{HOME}/1/ask", question="¿Qué significa?").headers["location"] == f"{HOME}/1#ask-last"
    system, user, schema, kwargs = fake.calls[-1]
    assert (kwargs["model"], kwargs["effort"]) == ("haiku", "low") and KEPT in user and "<<<EXPLANATION " in user
    assert "¿Qué significa?" in user and "¿Qué significa?" not in system and "<<<BEFORE" not in user
    page = main_of(client.get(f"{HOME}/1").text)
    assert "¿Qué significa?" in page and "It means they stayed" in page and 'id="ask-last"' in page
    post(client, f"{HOME}/1/ask", quick="simpler")
    assert ES["learn_log_say_simpler"] in fake.calls[-1][1] and "Them: ¿Qué significa?\nYou: It means they stayed" in fake.calls[-1][1]
    assert post(client, f"{HOME}/1/ask", question="x" * (MAX_QUESTION + 1)).status_code == 413
    post(client, f"{HOME}/1/ask", question="   ")
    assert len(store(client).asks(1)) == 2
    out = client.get("/learn/progress.json").json()["readings"]
    assert out[0]["title"] == "A study of traps" and [q["answer"] for q in out[0]["questions"]] == ["It means they stayed[^1]."] * 2


def ask(client, csrf: str | None = None, **data):
    """As the helper's panel does: JSON, with the token in a header."""
    return client.post(f"{HOME}/1/ask", json=data, headers={"X-Baton-CSRF": token(client) if csrf is None else csrf})


def test_the_helper_beside_it_answers_what_he_selected_without_leaving_the_page(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client, RESULT, ANSWER, ReadingUnavailable("quota"), ANSWER)
    give(client)
    page = main_of(client.get(f"{HOME}/1").text)
    assert 'id="learn-help"' in page and EN["learn_log_help_lead"] in page and "data-learn-help-wait" not in page
    out = ask(client, question="What is this?", picked="theirs <i>stayed</i> " + "x" * 900).json()
    assert out["wait"] == "" and "It means they stayed" in out["html"] and "theirs &lt;i&gt;stayed" in out["html"]
    user = fake.calls[-1][1]
    assert re.search(r"<<<PICKED [0-9a-f]{24}\ntheirs <i>stayed</i> x+\nPICKED", user) and user.index("<<<PICKED") < user.index("<<<ASKS")
    [kept] = store(client).asks(1)
    assert len(kept.picked) == 800 and client.get("/learn/progress.json").json()["readings"][0]["questions"][0]["picked"] == kept.picked

    # One without an answer says why, and is sent again with what he had selected.
    out = ask(client, question="And this?", picked="stayed").json()
    assert html.escape(EN["learn_log_why_quota"]) in out["html"] or EN["learn_log_why_quota"] in html.unescape(out["html"])
    lost = store(client).asks(1)[-1]
    assert f'name="again" value="{lost.id}"' in out["html"]
    out = ask(client, again=str(lost.id)).json()
    assert out["html"].count("It means they stayed") == 2 and "<<<PICKED" in fake.calls[-1][1]
    assert client.get(f"{HOME}/1/asked").json() == out

    assert ask(client, question=" ").status_code == 400 and ask(client, question=["x"] * 3, quick={}).status_code < 500
    assert ask(client, question="x" * (MAX_QUESTION + 1)).status_code == 413 and ask(client, csrf="wrong", question="x").status_code == 403
    assert client.get(f"{HOME}/9/asked").status_code == 404


def test_the_page_goes_on_waiting_for_an_answer_after_a_reload(tmp_path):
    client = make_client(tmp_path)
    with_reader(client)
    give(client)
    reader = client.app.state.ctx.learn_log
    question = store(client).add_ask(1, "And why?", "Opus")
    reader._asking.add(question.id)                              # being answered now
    assert f'data-learn-help-wait="{HOME}/1/asked"' in main_of(client.get(f"{HOME}/1").text)
    out = client.get(f"{HOME}/1/asked").json()
    assert out["wait"] == f"{HOME}/1/asked" and EN["learn_help_wait"] in out["html"]
    reader._asking.clear()
    assert client.get(f"{HOME}/1/asked").json()["wait"] == ""


def test_with_nobody_to_answer_what_he_asked_stays_in_the_text(tmp_path):
    client = make_client(tmp_path)
    with_reader(client, RESULT, ANSWER)
    give(client)
    post(client, f"{HOME}/1/ask", question="Why?")
    with_reader(client, found=False)
    page = main_of(client.get(f"{HOME}/1").text)
    assert 'id="learn-help"' not in page and "learn-help-question" not in page and "learn-help.js" not in client.get(f"{HOME}/1").text
    assert EN["learn_log_asked"] in page and "It means they stayed" in page


def test_a_database_from_before_the_helper_gets_its_column(tmp_path):
    client = make_client(tmp_path)
    with_reader(client, RESULT, ANSWER)
    give(client)
    data_dir = store(client).data_dir
    with db.connect(data_dir) as conn:
        conn.execute("ALTER TABLE learn_log_asks DROP COLUMN picked")
        conn.execute("INSERT INTO learn_log_asks(reading, question, state, label, created_at) VALUES (1, 'Old one', 'ready', 'Opus', 1)")
    with db.connect(data_dir) as conn:
        db._migrate_schema(conn)
    assert [(a.question, a.picked) for a in store(client).asks(1)] == [("Old one", "")]


def test_what_to_read_next_is_noted_once(tmp_path):
    client = make_client(tmp_path)
    with_reader(client)
    give(client)
    for _ in range(2):
        assert post(client, f"{HOME}/1/later/0").headers["location"] == f"{HOME}/1#next"
        post(client, f"{HOME}/1/later/1")                          # the one without an address goes by its title
    assert [(r.title, r.status, r.n) for r in store(client).all()[1:]] == [("The follow-up", "pending", None), ("Made up", "pending", None)]
    assert EN["learn_log_have"] in main_of(client.get(f"{HOME}/1").text)
    assert post(client, f"{HOME}/1/later/9").status_code == 404


def test_taking_one_out_deletes_all_of_it(tmp_path):
    client = make_client(tmp_path)
    with_reader(client, RESULT, ANSWER)
    give(client)
    post(client, f"{HOME}/1/ask", question="Why?")
    assert post(client, f"{HOME}/1/remove").headers["location"] == HOME
    assert not store(client).all() and not store(client).asks(1) and not store(client).texts(1)
    assert client.get(f"{HOME}/1").status_code == 404 and client.get(f"{HOME}/1/state").status_code == 404


def test_nothing_happens_without_the_form_token(tmp_path):
    client = make_client(tmp_path)
    with_reader(client)
    give(client)
    before = client.get("/learn/progress.json").json()["readings"]
    for path in ("", "/1/explain", "/1/status", "/1/note", "/1/ask", "/1/later/0", "/1/remove"):
        assert post(client, HOME + path, csrf="wrong", url="https://x.example/", status="read", note="x", question="x").status_code == 403
    assert client.get("/learn/progress.json").json()["readings"] == before


@pytest.mark.parametrize("link", ["[read]({})", "![read]({})", "[re [a] ad]({})", "[re\nad]( <{}> \"t\" )", "<{}>", "[read][x]\n\n[x]: {}\n",
                                  "[read](\n{})"])
def test_only_known_addresses_become_links_however_they_are_written(tmp_path, link):
    client = make_client(tmp_path)
    where = "https://evil.example/a_(b)"
    wrote = {"body": BODY + "\n\n" + link.format(where), "how_to_read": link.format(where), "questions": [link.format(where)],
             "facts": [{"label": "Code", "value": link.format(where)}], "connections": [{"to": "1", "why": link.format(where)}],
             "next": [{"title": "T", "url": "", "why": link.format(where)}], "warning": link.format(where)}
    with_reader(client, {**RESULT, **wrote})
    give(client)
    page = main_of(client.get(f"{HOME}/1").text)
    assert 'href="https://evil' not in page and 'src="https://evil' not in page and 'href="https://example.org/code"' in page
    # The same with an address that is on the page: it stays, except as a picture.
    good = {key: json.loads(json.dumps(value).replace("evil.example/a_(b)", "example.org/next")) for key, value in wrote.items()}
    with_reader(client, {**RESULT, **good})
    post(client, f"{HOME}/1/explain")
    page = main_of(client.get(f"{HOME}/1").text)
    assert "<img" not in page and ('href="https://example.org/next"' in page) == (not link.startswith("!") and "[x]" not in link)


def test_the_page_draws_what_the_agent_wrote_as_text(tmp_path):
    client = make_client(tmp_path)
    bad = '<img src=x onerror=alert(1)>'
    with_reader(client, {**RESULT, "title": bad, "body": bad + BODY, "how_to_read": bad, "warning": bad, "questions": [bad],
                         "facts": [{"label": bad, "value": bad}], "evidence": [{"doc": 1, "quote": bad + '" onmouseover="x'}],
                         "connections": [{"to": "1", "why": bad}], "next": [{"title": bad, "url": "", "why": bad}]})
    give(client)
    for path in (HOME, f"{HOME}/1"):
        page = main_of(client.get(path).text)
        assert "<img" not in page and '" onmouseover="' not in page


# --- the command and its reply ------------------------------------------------------------------

def test_the_agent_can_search_and_nothing_else():
    argv = command("claude", "system.md", SCHEMA, "opus", "high", search=True)
    at = argv.index("--tools")
    assert argv[at + 1] == "WebSearch" and argv[argv.index("--allowedTools") + 1] == "WebSearch"
    assert "--strict-mcp-config" in argv and argv[argv.index("--setting-sources") + 1] == "" and argv[-2:] == ["--effort", "high"]
    quiet = command("claude", "system.md", COVER_SCHEMA, "opus", "", search=False)
    assert quiet[quiet.index("--tools") + 1] == "" and "--allowedTools" not in quiet and "--effort" not in quiet


def stream(*events) -> str:
    return "\n".join(json.dumps(event) for event in events)


def test_only_what_a_search_returned_counts_as_an_address():
    out = stream({"type": "assistant", "message": {"content": "see https://made-up.example/a"}},
                 {"type": "user", "message": {"content": [{"content": 'Links: [{"url":"https://real.example/b"}]'}]}},
                 {"type": "result", "structured_output": {"a": 1}})
    reply = read_stream("noise\n" + out)
    assert reply.data == {"a": 1} and reply.found == {"https://real.example/b"}
    assert read_stream(stream({"type": "result", "is_error": True, "structured_output": {"a": 1}})) is None


def test_the_document_goes_by_stdin_and_a_failure_is_told_apart(monkeypatch):
    seen = {}

    def run(argv, **kwargs):
        seen.update(kwargs, argv=argv, rules=open(argv[argv.index("--system-prompt-file") + 1], encoding="utf-8").read())
        return subprocess.CompletedProcess(argv, seen.get("code", 0), seen.get("out", ""), "")

    monkeypatch.setattr(learn_log, "find_agent", lambda: "C:/bin/claude.exe")
    monkeypatch.setattr(learn_log.subprocess, "run", run)
    seen["out"] = stream({"type": "result", "structured_output": {"ok": True}})
    assert real_run_claude("rules", "document", SCHEMA, model="opus", effort="high").data == {"ok": True}
    assert seen["input"] == "document" and seen["rules"] == "rules" and "document" not in " ".join(seen["argv"])
    # A document that talks about rate limits is not a limit.
    for code, out, reason in ((1, "about rate limits\n" + stream({"type": "result", "result": "crash"}), "failed"),
                              (1, stream({"type": "result", "result": "You've hit your usage limit"}), "quota"), (0, "", "failed")):
        seen.update(code=code, out=out)
        with pytest.raises(ReadingUnavailable) as caught:
            real_run_claude("rules", "document", SCHEMA, model="opus", effort="high")
        assert caught.value.reason == reason


def test_an_explanation_is_about_the_document_and_what_he_works_on_goes_only_with_a_question(tmp_path, course_copy):  # noqa: F811
    """LE-29: "what it changes for your work" was asked for once, for a few readings, and came in every one."""
    path = course_copy / "course.yml"
    path.write_text(path.read_text(encoding="utf-8") + "reads_for: Traps for agents.\n", encoding="utf-8")
    client = make_client(tmp_path, course_copy)
    fake = with_reader(client, RESULT, ANSWER)
    give(client)
    post(client, f"{HOME}/1/ask", question="What does it change for my work?")
    explained, asked = (" ".join(call[0].split()) for call in fake.calls)
    assert "Traps for agents." not in explained and "Traps for agents." not in fake.calls[0][1]
    assert "no section, paragraph or advice on what it changes for their own research" in explained
    assert "What they read for: Traps for agents. Bring that up only if they ask" in asked


def test_a_text_cannot_close_its_block_and_who_reads_comes_from_the_course(tmp_path, course_copy):  # noqa: F811
    path = course_copy / "course.yml"
    path.write_text(path.read_text(encoding="utf-8") + "reader: They know Python.\n", encoding="utf-8")
    client = make_client(tmp_path, course_copy)
    fake = with_reader(client)
    give(client)
    system, user, *_ = fake.calls[0]
    assert "About them: They know Python." in system
    nonce = re.match(r"<<<DOCUMENT 1 ([0-9a-f]{24})\n", user).group(1)
    assert user.count(nonce) == 2 and "{" not in re.sub(r"<LOG>.*", "", system, flags=re.S)


def test_the_settings(monkeypatch):
    for name in ("MODEL", "EFFORT"):
        monkeypatch.delenv(f"BATON_LEARN_READ_{name}", raising=False)
    assert (Settings.from_env().learn_read_model, Settings.from_env().learn_read_effort) == ("opus", "high")
    monkeypatch.setenv("BATON_LEARN_READ_MODEL", " ")
    monkeypatch.setenv("BATON_LEARN_READ_EFFORT", "Max")
    assert (Settings.from_env().learn_read_model, Settings.from_env().learn_read_effort) == ("", "max")
