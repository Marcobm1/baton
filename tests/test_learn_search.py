"""LE-15: Learn's quick search (the index the palette searches) and the short notices' markup.

Content comes from docs/learning-example only; ``big_course`` adds as many glossary terms
and papers as Marco's course has (242 and 133) to a copy of it."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from baton.learn_search import GROUPS, SearchIndex, build
from baton.learning import load_course
from test_learn_pages import EN, ES, EXAMPLE, PART1, SUBJECT, TOPIC, course_copy, make_client  # noqa: F401

PAGES = ["/learn", SUBJECT, TOPIC, PART1, f"{TOPIC}/phase/quiz", "/learn/review", "/learn/library/glossary",
         "/learn/library/glossary/mutable"]
TERMS, PAPERS = 242, 133


def grow(root: Path, terms: int = TERMS, papers: int = PAPERS) -> None:
    """Add generated glossary terms and papers, some with accents, to a course copy."""
    glossary = root / "library" / "glossary.yml"
    extra = "".join(f"\ngen-term-{n}:\n  es: atención {n}\n  en: attention {n}\n  def: Generated term {n}.\n"
                    for n in range(terms - 3))
    glossary.write_text(glossary.read_text(encoding="utf-8") + extra, encoding="utf-8")
    papers_file = root / "library" / "papers.yml"
    extra = "".join(f"- id: gen-paper-{n}\n  n: {n + 2}\n  title: Generated reading {n} on attention\n"
                    f"  authors: Pérez et al.\n  year: {2000 + n % 25}\n  kind: technical\n  status: pending\n"
                    for n in range(papers - 1))
    papers_file.write_text(papers_file.read_text(encoding="utf-8").rstrip("\n") + "\n" + extra, encoding="utf-8")


@pytest.fixture
def big_course(course_copy):  # noqa: F811
    grow(course_copy)
    return course_copy


def _rows(index: dict, group: str) -> list[list]:
    return [row for row in index["rows"] if index["groups"][row[0]] == group]


def test_the_index_holds_topics_parts_both_names_of_each_term_and_the_papers():
    course = load_course(str(EXAMPLE))
    index = build(course)
    assert index["groups"] == list(GROUPS) == ["topics", "parts", "terms", "papers"]
    assert index["lang"] == ["en", "es"]                     # the course is in English
    topics = _rows(index, "topics")
    assert [r[4] for r in topics] == [TOPIC]                 # planned topics have no page
    assert topics[0][1] == "Lists: names, objects and copies" and topics[0][3] == "Python basics"
    parts = _rows(index, "parts")
    assert [r[4] for r in parts] == [PART1, f"{TOPIC}/02-copies"]
    assert parts[0][3] == "Lists: names, objects and copies · Python basics"
    terms = {r[1]: r for r in _rows(index, "terms")}
    assert set(terms) == {"reference", "mutable", "shallow copy"}
    shallow = terms["shallow copy"]
    assert shallow[2] == "copia superficial" and shallow[4] == "/learn/library/glossary/shallow-copy"
    assert "copia superficial" in shallow[5] and "shallow copy" in shallow[5]
    assert terms["mutable"][2] == ""                         # the same in both languages: said once
    (paper,) = _rows(index, "papers")
    assert paper[1] == "Array programming with NumPy" and paper[3] == "Harris et al. · 2020"
    assert paper[4] == "/learn/library/papers/numpy-array-programming"
    # Only what a page shows: no definitions, no file names, no rubric.
    body = json.dumps(index)
    for hidden in ("rubric", ".md", ".yml", "What a name or a list slot holds", str(EXAMPLE)):
        assert hidden.lower() not in body.lower(), hidden


def test_the_text_it_matches_is_folded_like_the_library_filter(big_course):
    index = build(load_course(str(big_course)))
    row = next(r for r in index["rows"] if r[1] == "attention 7")
    assert row[2] == "atención 7" and "atencion 7" in row[5] and row[5] == row[5].lower()


def test_the_route_answers_json_with_an_etag_and_304_when_unchanged(tmp_path):
    client = make_client(tmp_path)
    first = client.get("/learn/search.json")
    assert first.status_code == 200 and first.headers["content-type"].startswith("application/json")
    assert first.headers["cache-control"] == "private, no-cache" and first.headers["etag"].startswith('"')
    assert first.json() == build(load_course(str(EXAMPLE)))
    again = client.get("/learn/search.json", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and again.content == b""
    assert client.get("/learn/search.json", headers={"If-None-Match": '"old"'}).status_code == 200
    # It is not a subject id, and with Learn off there is nothing.
    assert make_client(tmp_path, None).get("/learn/search.json").status_code == 404


def test_the_index_is_built_again_only_for_another_course(big_course):
    index = SearchIndex()
    one = load_course(str(EXAMPLE))
    body, tag = index.get(one)
    assert index.get(one) == (body, tag) and index.get(one)[0] is body
    other_body, other_tag = index.get(load_course(str(big_course)))
    assert other_tag != tag and len(other_body) > len(body)


def test_marco_sized_course_builds_fast_and_stays_small(big_course):
    course = load_course(str(big_course))
    assert len(course.library.glossary) == TERMS and len(course.library.papers) == PAPERS
    started = time.perf_counter()
    body, _ = SearchIndex().get(course)
    took = time.perf_counter() - started
    rows = json.loads(body)["rows"]
    assert len(rows) == 1 + 2 + TERMS + PAPERS
    assert took < 0.5, took                  # built once per loaded course
    assert len(body) < 80_000, len(body)     # sent once per page, then a 304


@pytest.mark.parametrize("lang", ["en", "es"])
def test_every_learn_page_has_the_search_and_the_notice_region(tmp_path, lang):
    t = EN if lang == "en" else ES
    client = make_client(tmp_path, EXAMPLE, lang)
    for path in PAGES:
        page = client.get(path).text
        top = page[page.index('<header class="learn-top'):page.index("</header>")]
        # The phone's button, hidden until the script runs (nothing to open without it).
        assert 'data-learn-search-open hidden aria-haspopup="dialog"' in top, path
        assert f'aria-label="{t["learn_search"]}"' in top
        assert '<dialog class="learn-search" id="learn-search"' in page and 'role="combobox"' in page
        assert f'placeholder="{t["learn_search_hint"]}"' in page and 'role="listbox"' in page
        for key in ("topics", "parts", "terms", "papers"):
            assert f'data-group-{key}="{t["learn_search_" + key]}"' in page
        assert '<div class="learn-notice" data-learn-notice role="status" aria-live="polite" aria-atomic="true"></div>' in page
        assert "/static/learn-search.js?v=" in page
    # Huo's own pages keep Huo's search and have no Learn search.
    tasks = client.get("/tasks").text
    assert 'id="workspace-jump"' in tasks and "learn-search" not in tasks


def test_notes_and_review_say_so_through_the_notice(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    page = client.get(PART1).text
    assert f'data-msg-saved="{ES["learn_notice_saved"]}"' in page
    data = json.loads(page.split('<script type="application/json" id="learn-terms">')[1].split("</script>")[0])
    assert data["t"]["added"] == ES["learn_in_review"] and data["t"]["notice"] == ES["learn_notice_added"]
    assert "%s" in ES["learn_notice_added"] and "%s" in EN["learn_notice_added"]
