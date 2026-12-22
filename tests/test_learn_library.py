"""LE-03: glossary popovers and the library pages (docs/learning.md), from docs/learning-example only.

Edited courses are copies of the example in tmp_path; no test reads any other course folder."""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

import pytest
from markupsafe import Markup

from baton import github
from baton.learn_pages import Filters, citations, library_rows, library_url, search_text, topic_resources
from baton.learn_render import PartRenderer, value_html, web_address
from baton.learning import load_course
from test_learn_pages import EN, EXAMPLE, PART1, PART2, SUBJECT, TOPIC, TOPIC_DIR, edit, main_of, make_client

LIB = "/learn/library"


@pytest.fixture(autouse=True)
def _no_projects(monkeypatch):
    async def load(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", load)


@pytest.fixture
def course_copy(tmp_path) -> Path:
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    return root


def terms_json(page: str) -> dict:
    m = re.search(r'<script type="application/json" id="learn-terms">(.*?)</script>', page, re.S)
    assert m, "no glossary data in the page"
    return json.loads(m.group(1))


def append(root, rel: str, text: str) -> None:
    path = root / rel
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def row_titles(page: str, visible_only: bool = True) -> list[str]:
    rows = re.findall(r'<li class="learn-lib-row"[^>]*?(\shidden)?>\s*<a class="learn-lib-title" href="[^"]*"[^>]*>([^<]*)</a>',
                      main_of(page))
    return [html.unescape(title) for hidden, title in rows if not (visible_only and hidden)]


# --- popovers: the terms a page sends ------------------------------------------------

def test_a_part_sends_only_the_terms_it_shows(tmp_path):
    page = make_client(tmp_path, EXAMPLE, "es").get(PART1).text
    data = terms_json(page)
    assert set(data["terms"]) == {"reference", "mutable"}          # not shallow-copy, which part 2 uses
    ref = data["terms"]["reference"]
    assert ref == {"name": "reference", "other": "referencia", "url": "/learn/library/glossary/reference",
                   "def": "What a name or a list slot holds in Python, the address of an object rather than "
                          "the object itself.",
                   "see": [{"name": "mutable", "url": "/learn/library/glossary/mutable"}]}
    assert data["terms"]["mutable"]["other"] == ""                 # same name in both languages: shown once
    assert data["lang"] == ["en", "es"]                            # the example course is in English
    assert data["t"] == {"close": "Cerrar", "related": "Relacionados", "open": "Ver en el glosario",
                         "add": "Añadir al repaso", "added": "En tu repaso", "notice": "«%s» añadido al repaso",
                         "failed": "No se pudo añadir. Inténtalo de nuevo."}
    assert data["add"] == "/learn/review/add-term"                 # LE-14: "Add to review" on the card
    assert '<script src="/static/learn.js?v=' in page
    assert set(terms_json(make_client(tmp_path, EXAMPLE).get(PART2).text)["terms"]) == {"shallow-copy"}
    # Exercises, the reading check and the quiz send theirs too; a page without terms sends nothing.
    client = make_client(tmp_path)
    assert set(terms_json(client.get(f"{TOPIC}/phase/exercises").text)["terms"]) == {"reference"}
    assert set(terms_json(client.get(f"{TOPIC}/phase/reading-check").text)["terms"]) == {"shallow-copy"}
    assert 'id="learn-terms"' not in client.get(TOPIC).text


def test_a_big_glossary_does_not_travel_with_every_part(tmp_path, course_copy):
    extra = "".join(f"\nterm-{n}:\n  es: término {n}\n  en: term {n}\n  def: Definition number {n}.\n"
                    for n in range(300))
    append(course_copy, "library/glossary.yml", extra)
    course = load_course(course_copy)
    assert not course.problems and len(course.library.glossary) == 303
    page = make_client(tmp_path, course_copy).get(PART1).text
    assert set(terms_json(page)["terms"]) == {"reference", "mutable"}
    assert "Definition number" not in page


def test_glossary_text_cannot_break_out_of_the_data(tmp_path, course_copy):
    edit(course_copy, "library/glossary.yml", "  def: An object that can change",
         "  def: </script><script>alert(1)</script> <b>An object that can change")
    page = make_client(tmp_path, course_copy).get(PART1).text
    assert "<script>alert(1)" not in page and "<b>An object" not in page
    assert terms_json(page)["terms"]["mutable"]["def"].startswith("</script><script>alert(1)</script> <b>An object")


def test_a_term_is_a_link_to_its_entry_until_the_script_makes_it_a_button(tmp_path):
    body = main_of(make_client(tmp_path).get(PART1).text)
    assert ('<a class="learn-ref learn-ref-term" href="/learn/library/glossary/reference" '
            'data-term="reference">reference</a>') in body
    # The script adds role, aria-haspopup and aria-expanded; the server never sends them.
    assert 'role="button"' not in body and "aria-haspopup" not in body


# --- [[kind:id]] -----------------------------------------------------------------------

def test_library_references_link_to_their_entry():
    assert library_url("", "mutable") == "/learn/library/glossary/mutable"
    assert library_url("paper", "x") == "/learn/library/papers/x"
    assert library_url("video", "x") == "/learn/library/videos/x"
    assert library_url("tool", "x") == "/learn/library/tools/x"
    assert library_url("book", "x") == library_url("course", "x") == "/learn/library/resources/x"
    render = PartRenderer(load_course(EXAMPLE), EN)
    out = render.markdown("[[paper:numpy-array-programming]], [[book:fluent-python|the book]], [[tool:nope]]")
    assert ('<a class="learn-ref learn-ref-entry" href="/learn/library/papers/numpy-array-programming" '
            'data-ref="paper:numpy-array-programming">Array programming with NumPy</a>') in out
    assert 'href="/learn/library/resources/fluent-python" data-ref="book:fluent-python">the book</a>' in out
    assert '<span class="learn-ref learn-ref-entry is-missing" data-ref="tool:nope">nope</span>' in out
    assert render.used_terms == {}                                 # entries are not glossary terms


def test_a_link_inside_the_shown_text_is_not_nested():
    out = PartRenderer(load_course(EXAMPLE), EN).markdown("[[mutable|see [this](https://example.com)]]")
    assert out.count("<a ") == 1 and "see [this](https://example.com)</a>" in out


# --- library pages ----------------------------------------------------------------------

def test_library_routes_answer_before_the_subject_routes(tmp_path):
    client = make_client(tmp_path)
    response = client.get(LIB, follow_redirects=False)
    assert response.status_code == 307 and response.headers["location"] == f"{LIB}/glossary"
    for kind in ("glossary", "papers", "videos", "tools", "resources"):
        assert client.get(f"{LIB}/{kind}").status_code == 200, kind
    for url in (f"{LIB}/books", f"{LIB}/glossary/nope", f"{LIB}/papers/nope", f"{LIB}/papers/fluent-python",
                f"{LIB}/resources/python-docs"):
        assert client.get(url).status_code == 404, url
    assert make_client(tmp_path, None).get(f"{LIB}/glossary").status_code == 404     # Learn is off


def test_learn_navigation_links_the_library_and_its_tabs_have_counts(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    nav = client.get("/learn").text
    assert '<a href="/learn/library/glossary" data-learn-section="library">' in nav
    page = client.get(f"{LIB}/glossary").text
    assert 'data-learn-section="library" aria-current="true"' in page
    assert 'href="/learn/library/resources">Otros recursos <span class="learn-lib-n">1</span>' in page


def test_glossary_is_alphabetical_and_searchable_in_both_languages(tmp_path, course_copy):
    append(course_copy, "library/glossary.yml",
           "\nattention:\n  es: atención\n  en: attention\n  def: Where a model looks.\n")
    client = make_client(tmp_path, course_copy)
    page = client.get(f"{LIB}/glossary").text
    assert row_titles(page) == ["attention", "mutable", "reference", "shallow copy"]
    body = main_of(page)
    assert '<a class="learn-lib-title" href="/learn/library/glossary/shallow-copy" lang="en">shallow copy</a>' in body
    assert '<span class="learn-lib-other" lang="es">copia superficial</span>' in body
    assert "A new container holding the same references as the old one." in body
    assert 'aria-current="page">Glossary <span class="learn-lib-n">4</span>' in body
    # By the Spanish name, the English name, without accents, several words.
    assert row_titles(client.get(f"{LIB}/glossary?q=copia").text) == ["shallow copy"]
    assert row_titles(client.get(f"{LIB}/glossary?q=SHALLOW").text) == ["shallow copy"]
    assert row_titles(client.get(f"{LIB}/glossary?q=atencion").text) == ["attention"]
    assert row_titles(client.get(f"{LIB}/glossary?q=copia+super").text) == ["shallow copy"]
    filtered = client.get(f"{LIB}/glossary?q=copia").text
    assert row_titles(filtered, visible_only=False) == ["attention", "mutable", "reference", "shallow copy"]
    assert "1 of 4" in filtered and 'value="copia"' in filtered
    nothing = client.get(f"{LIB}/glossary?q=zzz").text
    assert "Nothing matches." in nothing and "0 of 4" in nothing
    # The definition is not searched: "container" is only in shallow-copy's.
    assert row_titles(client.get(f"{LIB}/glossary?q=container").text) == []


PAPERS = """
- id: policy-one
  title: A policy paper
  authors: Someone
  kind: policy
  status: read
  challenge_day: 2
- id: technical-two
  title: A technical paper
  kind: technical
  status: reading
  challenge_day: 10
- id: no-fields
  title: A paper with nothing else
"""


def test_paper_filters_are_the_fields_that_exist(tmp_path, course_copy):
    append(course_copy, "library/papers.yml", PAPERS)
    client = make_client(tmp_path, course_copy, "es")
    page = client.get(f"{LIB}/papers").text
    form = main_of(page)[main_of(page).index("<form"):main_of(page).index("</form>")]
    assert re.findall(r'<select name="([a-z_]+)">', form) == ["kind", "status", "challenge_day"]
    assert '<option value="technical">Técnico</option><option value="policy">Política</option>' in form
    assert ('<option value="read">Leído</option><option value="reading">Leyendo</option>'
            '<option value="pending">Pendiente</option>') in form
    assert ('<option value="yes">Cualquier día</option><option value="2">Día 2</option>'
            '<option value="10">Día 10</option>') in form                    # numeric order, not "10" < "2"
    assert "Técnico · Pendiente" in main_of(page)                             # the row's quiet line
    assert row_titles(client.get(f"{LIB}/papers?kind=policy").text) == ["A policy paper"]
    assert row_titles(client.get(f"{LIB}/papers?status=reading").text) == ["A technical paper"]
    assert row_titles(client.get(f"{LIB}/papers?challenge_day=yes").text) == ["A policy paper", "A technical paper"]
    assert row_titles(client.get(f"{LIB}/papers?challenge_day=10").text) == ["A technical paper"]
    assert row_titles(client.get(f"{LIB}/papers?kind=technical&status=pending").text) == ["Array programming with NumPy"]
    assert row_titles(client.get(f"{LIB}/papers?q=someone").text) == ["A policy paper"]       # authors are searched
    # Each row carries what the script filters on.
    assert 'data-f-kind="policy" data-f-status="read" data-f-challenge_day="2"' in page


def test_resource_kinds_filter_and_lists_without_filters(tmp_path, course_copy):
    append(course_copy, "library/resources.yml",
           "- id: data-club\n  kind: community\n  title: Data club\n- id: odd\n  kind: zine\n  title: An odd zine\n")
    client = make_client(tmp_path, course_copy, "es")
    page = client.get(f"{LIB}/resources").text
    assert re.findall(r'<option value="([a-z]+)">([^<]+)</option>', page) == [
        ("book", "Libro"), ("community", "Comunidad"), ("zine", "zine")]       # unknown kinds as written
    assert row_titles(client.get(f"{LIB}/resources?kind=community").text) == ["Data club"]
    assert "<select" not in client.get(f"{LIB}/tools").text                   # tools: text filter only
    assert '<input type="search" name="q"' in client.get(f"{LIB}/tools").text


def test_an_empty_list_says_so_in_one_line(tmp_path, course_copy):
    (course_copy / "library" / "videos.yml").write_text("[]\n", encoding="utf-8")
    edit(course_copy, f"{TOPIC_DIR}/01-what-a-list-holds.md", "[[video:names-and-values]]", "a video")
    edit(course_copy, f"{TOPIC_DIR}/topic.yml", "  - video:names-and-values\n", "")
    assert not load_course(course_copy).problems
    body = main_of(make_client(tmp_path, course_copy, "es").get(f"{LIB}/videos").text)
    assert '<p class="learn-meta learn-lib-empty">Aún no hay vídeos.</p>' in body
    assert "<form" not in body and "learn-lib-row" not in body
    assert 'aria-current="page">Vídeos <span class="learn-lib-n">0</span>' in body


# --- one entry ----------------------------------------------------------------------------

def fields_of(page: str) -> dict[str, str]:
    body = main_of(page)
    return {html.unescape(dt): dd for dt, dd in re.findall(r"<div><dt>([^<]*)</dt><dd[^>]*>(.*?)</dd></div>", body, re.S)}


def test_an_entry_shows_every_field_and_who_cites_it(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    tool = client.get(f"{LIB}/tools/python-docs").text
    fields = fields_of(tool)
    assert "<h1>Python tutorial, data structures</h1>" in main_of(tool)
    assert list(fields) == ["Id", "Enlace", "Qué es", "Comprobado el"]       # in file order
    assert fields["Enlace"] == ('<a href="https://docs.python.org/3/tutorial/datastructures.html" '
                                'rel="noopener noreferrer">https://docs.python.org/3/tutorial/datastructures.html</a>')
    assert fields["Comprobado el"] == "2026-12"
    body = main_of(tool)
    cited = body[body.index('<ul class="learn-cited">'):]
    assert f'<a href="{TOPIC}">Lists: names, objects and copies</a>' in cited
    assert '<span class="learn-meta">Python basics</span>' in cited
    assert f'<li><a href="{PART1}">What a list holds</a></li>' in cited

    paper = fields_of(client.get(f"{LIB}/papers/numpy-array-programming").text)
    assert paper["Tipo"] == "Técnico" and paper["Estado"] == "Pendiente" and paper["Año"] == "2020"
    assert paper["Palabras clave"] == "array" and paper["Etiquetas"] == "python"

    book = client.get(f"{LIB}/resources/fluent-python").text
    assert '<p class="learn-meta">Libro</p>' in main_of(book)
    assert f'<a href="{SUBJECT}">Python basics</a>\n      <span class="learn-meta">Libro de la asignatura</span>' in book


def test_a_glossary_entry(tmp_path):
    page = make_client(tmp_path, EXAMPLE, "es").get(f"{LIB}/glossary/shallow-copy").text
    body = main_of(page)
    assert '<h1 lang="en">shallow copy</h1>' in body and '<p class="learn-lead" lang="es">copia superficial</p>' in body
    fields = fields_of(page)
    assert list(fields) == ["Español", "Inglés", "Definición", "Relacionados", "Nota"]
    assert fields["Relacionados"] == '<a href="/learn/library/glossary/mutable">mutable</a>'
    assert '<dd lang="es">copia superficial</dd>' in body
    cited = body[body.index('<ul class="learn-cited">'):]
    for title, url in (("Copies", PART2), ("Comprobación de lectura", f"{TOPIC}/phase/reading-check"),
                       ("Test", f"{TOPIC}/phase/quiz")):
        assert f'<li><a href="{url}">{title}</a></li>' in cited, title
    assert "Ningún tema" not in main_of(make_client(tmp_path, EXAMPLE, "es").get(f"{LIB}/glossary/mutable").text)


def test_a_field_nobody_named_yet_is_a_plain_row(tmp_path, course_copy):
    tools = course_copy / "library/tools.yml"
    tools.write_text(tools.read_text(encoding="utf-8").replace("- id: python-docs\n", "- id: python-docs\n  mood: calm\n"),
                     encoding="utf-8")
    fields = fields_of(make_client(tmp_path, course_copy, "es").get(f"{LIB}/tools/python-docs").text)
    assert fields["mood"] == "calm"


def test_an_entry_nobody_cites_says_so(tmp_path, course_copy):
    append(course_copy, "library/tools.yml", "- id: lonely\n  title: Lonely tool\n")
    body = main_of(make_client(tmp_path, course_copy).get(f"{LIB}/tools/lonely").text)
    assert '<p class="learn-meta">No topic cites it yet.</p>' in body


def test_two_resources_may_share_an_id(tmp_path, course_copy):
    append(course_copy, "library/resources.yml", "- id: fluent-python\n  kind: course\n  title: Fluent Python, the course\n")
    assert not load_course(course_copy).problems
    body = main_of(make_client(tmp_path, course_copy).get(f"{LIB}/resources/fluent-python").text)
    assert body.count('<article class="learn-entry">') == 2 and "Fluent Python, the course" in body


# --- escaping and links -----------------------------------------------------------------------

def test_content_text_is_escaped_and_only_web_addresses_are_links(tmp_path, course_copy):
    append(course_copy, "library/tools.yml",
           '- id: nasty\n  title: "<script>alert(1)</script>"\n  url: https://example.com/a?b=1&c=2\n'
           '  link: "javascript:alert(2)"\n  other: "data:text/html,<b>x</b>"\n  site: http://example.org\n'
           '  docs:\n    - {title: "<i>Guide</i>", url: "https://example.com/g"}\n    - {title: Bad, url: "javascript:x"}\n')
    client = make_client(tmp_path, course_copy)
    for url in (f"{LIB}/tools", f"{LIB}/tools/nasty"):
        page = client.get(url).text
        assert "<script>alert(1)" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page, url
        assert 'href="javascript:' not in page and 'href="data:' not in page, url
    fields = fields_of(client.get(f"{LIB}/tools/nasty").text)
    assert fields["Link"] == ('<a href="https://example.com/a?b=1&amp;c=2" rel="noopener noreferrer">'
                              "https://example.com/a?b=1&amp;c=2</a>")
    assert fields["link"] == "javascript:alert(2)"
    assert fields["other"] == "data:text/html,&lt;b&gt;x&lt;/b&gt;"
    assert fields["site"] == '<a href="http://example.org" rel="noopener noreferrer">http://example.org</a>'
    assert '<a href="https://example.com/g" rel="noopener noreferrer">&lt;i&gt;Guide&lt;/i&gt;</a>' in fields["docs"]
    assert "<li>title: Bad; url: javascript:x</li>" in fields["docs"]


def test_value_html():
    assert web_address("https://a.b/c") == "https://a.b/c" and web_address(" http://a.b ") == "http://a.b"
    for bad in ("javascript:alert(1)", "JAVASCRIPT:x", "ftp://a.b", "https://a.b/ c", "see https://a.b", 'https://a"b',
                "//a.b", "", None, 3):
        assert web_address(bad) == "", bad
    assert value_html("<b>") == Markup("&lt;b&gt;")
    assert value_html(["python", "numpy"]) == Markup("python, numpy")
    assert value_html([{"en": "self-attention", "es": "autoatención"}, {"en": "array", "es": "array"}]) == Markup(
        "self-attention (autoatención), array")
    assert value_html(["a" * 61, "b"]) == Markup(f'<ul class="learn-value-list"><li>{"a" * 61}</li><li>b</li></ul>')
    assert value_html(["https://a.b", "x"]) == Markup(
        '<ul class="learn-value-list"><li><a href="https://a.b" rel="noopener noreferrer">https://a.b</a></li><li>x</li></ul>')
    assert value_html({"a": "<1>", "b": 2}) == Markup("a: &lt;1&gt;; b: 2")
    assert value_html(True) == Markup("true") and value_html(None) == Markup("")


# --- the topic's resources ---------------------------------------------------------------------

def test_a_topic_lists_its_resources_and_what_its_parts_cite(tmp_path, course_copy):
    edit(course_copy, f"{TOPIC_DIR}/topic.yml", "  - paper:numpy-array-programming\n", "")
    append(course_copy, "library/tools.yml", "- id: cited-only\n  title: Cited only in an exercise\n")
    append(course_copy, f"{TOPIC_DIR}/exercises/01-shopping-list.md", "\nSee [[tool:cited-only]].\n")
    course = load_course(course_copy)
    assert not course.problems
    topic = course.subjects[0].topics[0]
    assert [f"{r.kind}:{e.id}" for r, e in topic_resources(course, topic)] == [
        "tool:python-docs", "video:names-and-values", "book:fluent-python",          # topic.yml first
        "paper:numpy-array-programming", "tool:cited-only"]                          # then what the text cites
    body = main_of(make_client(tmp_path, course_copy).get(TOPIC).text)
    aside = body[body.index('<aside class="learn-resources"'):]
    assert '<a href="/learn/library/papers/numpy-array-programming">Array programming with NumPy</a>' in aside
    assert '<a href="/learn/library/tools/cited-only">Cited only in an exercise</a>' in aside
    assert "Harris et al." in aside


# --- pieces ------------------------------------------------------------------------------------

def test_search_text_and_filters_fold_case_and_accents():
    assert search_text("Atención", ["Árbol", {"en": "x"}], None, 3) == "atencion arbol x 3"
    rows = library_rows(load_course(EXAMPLE), "glossary")
    assert [r.id for r in Filters("COPIA").apply(rows)] == ["shallow-copy"]
    assert [r.id for r in Filters("  ").apply(rows)] == [r.id for r in rows]


def test_citations_index():
    course = load_course(EXAMPLE)
    cited = citations(course, {"reading-check": "R", "exercises": "E", "quiz": "Q"})
    reference = cited[("", "reference")]
    assert [c.url for c in reference] == [TOPIC]
    assert reference[0].places == [("What a list holds", PART1), ("E", f"{TOPIC}/phase/exercises"),
                                   ("Q", f"{TOPIC}/phase/quiz")]
    book = cited[("book", "fluent-python")]
    assert book[0].book_of_subject and book[0].url == SUBJECT and book[1].url == TOPIC and book[1].places == []


def test_a_subject_folder_named_like_a_library_page_is_a_problem(course_copy):
    edit(course_copy, "course.yml", "  - 02-statistics", "  - library")
    (course_copy / "subjects" / "02-statistics").rename(course_copy / "subjects" / "library")
    assert any("'library' is a name the Learn pages use" in str(p) for p in load_course(course_copy).problems)


def test_no_library_page_contains_a_rubric(tmp_path):
    client = make_client(tmp_path)
    for url in (f"{LIB}/glossary", f"{LIB}/glossary/reference", f"{LIB}/glossary/shallow-copy", f"{LIB}/tools",
                f"{LIB}/papers/numpy-array-programming", f"{LIB}/resources/fluent-python"):
        page = client.get(url).text
        assert "corrector only" not in page and ".rubric" not in page, url


# --- priorities and Highlights view ------------------------------------------------------------

def test_invalid_library_priority_is_reported(course_copy):
    append(course_copy, "library/resources.yml",
           "- id: bad-prio\n  kind: course\n  title: Bad\n  priority: urgent\n")
    problems = [str(p) for p in load_course(course_copy).problems]
    assert any("'priority' must be one of high, medium, low" in p for p in problems), problems


def test_library_highlights_and_priority_sections(tmp_path, course_copy):
    append(course_copy, "library/resources.yml",
           "- id: interp-course\n"
           "  kind: course\n"
           "  title: Mechanistic Interpretability\n"
           "  url: https://cs221m.github.io\n"
           "  what: Causal methods and SAEs.\n"
           "  topics: Interpretabilidad\n"
           "  status: Tras asignatura 4\n"
           "  priority: high\n"
           "- id: blog-later\n"
           "  kind: site\n"
           "  title: Research Blog\n"
           "  priority: medium\n"
           "- id: old-incident\n"
           "  kind: incident\n"
           "  title: Old Incident\n"
           "  priority: low\n")
    assert not load_course(course_copy).problems
    client = make_client(tmp_path, course_copy, "es")

    # Top nav links directly to /learn/library when highlights exist, and /learn/library renders Highlights (200).
    home = client.get("/learn").text
    assert '<a href="/learn/library" data-learn-section="library">' in home
    hi_resp = client.get(LIB, follow_redirects=False)
    assert hi_resp.status_code == 200
    hi = main_of(hi_resp.text)
    assert 'aria-current="page">Destacados <span class="learn-lib-n">2</span>' in hi
    assert row_titles(hi_resp.text) == ["Mechanistic Interpretability", "Research Blog"]
    assert "Causal methods and SAEs." in hi
    assert "Tras asignatura 4" in hi
    assert 'href="https://cs221m.github.io" rel="noopener noreferrer">Web ↗</a>' in hi
    assert 'data-learn-group="high"' in hi and 'data-learn-group="medium"' in hi
    assert 'data-learn-group="low"' not in hi

    # Resources list groups high & medium openly, and folds low + unset (fluent-python + old-incident) in <details>.
    res = client.get(f"{LIB}/resources").text
    res_main = main_of(res)
    assert 'data-learn-group="high"' in res_main and 'data-learn-group="medium"' in res_main
    assert '<details class="learn-lib-group learn-lib-archive" data-learn-group="low">' in res_main
    assert '<option value="high">Prioritario</option><option value="medium">Más adelante</option><option value="low">Referencia</option>' in res_main

    # Filtering by kind or searching by `what`/`topics` opens the archive when it holds matches.
    inc = client.get(f"{LIB}/resources?kind=incident").text
    assert '<details class="learn-lib-group learn-lib-archive" data-learn-group="low" open>' in main_of(inc)
    assert row_titles(inc) == ["Old Incident"]
    assert row_titles(client.get(f"{LIB}/resources?q=interpretabilidad").text) == ["Mechanistic Interpretability"]
    assert row_titles(client.get(f"{LIB}/resources?q=causal").text) == ["Mechanistic Interpretability"]
    assert row_titles(client.get(f"{LIB}/resources?priority=high").text) == ["Mechanistic Interpretability"]

    # Entry page translates the priority field.
    entry_fields = fields_of(client.get(f"{LIB}/resources/interp-course").text)
    assert entry_fields["Prioridad"] == "Prioritario"

