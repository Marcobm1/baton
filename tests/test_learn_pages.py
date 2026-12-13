"""LE-02: the Learn pages (docs/learning.md#pages), rendered from docs/learning-example only.

Failing or edited courses are copies of the example in tmp_path; no test reads any
other course folder."""

from __future__ import annotations

import html
import os
import re
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from baton.i18n import strings
from baton.learn_pages import CourseCache, steps
from baton.learn_progress import Snapshot, continue_unit, course_progress
from baton.learn_render import ALERTS, PartRenderer
from baton.learning import Markdown, PythonRun, Question, Reference, Widget, load_course

EXAMPLE = Path(__file__).resolve().parents[1] / "docs" / "learning-example"
SUBJECT = "/learn/01-python-basics"
TOPIC = f"{SUBJECT}/01-lists"
PART1 = f"{TOPIC}/01-what-a-list-holds"
PART2 = f"{TOPIC}/02-copies"
TOPIC_DIR = "subjects/01-python-basics/01-lists"
EN = strings("en", "Huo")
ES = strings("es", "Huo")


@pytest.fixture(autouse=True)
def _no_projects(monkeypatch):
    async def load(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", load)


def make_client(tmp_path: Path, folder: Path | str | None = EXAMPLE, lang: str = "en") -> TestClient:
    data = tmp_path / f"data-{lang}"
    data.mkdir(exist_ok=True)
    settings = Settings(data_dir=data, lang=lang, self_update=False,
                        learning_dir=str(folder) if folder is not None else "")
    return TestClient(web.create_app(settings))


@pytest.fixture
def course_copy(tmp_path) -> Path:
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    return root


def edit(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {rel}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def main_of(page: str) -> str:
    return page[page.index("<main>"):page.index("</main>")]


def nav_of(page: str) -> str:
    return page[page.index('<nav id="side-nav"'):page.index("</nav>", page.index('<nav id="side-nav"'))]


# --- the navigation entry --------------------------------------------------------

def test_no_learn_entry_and_no_pages_when_the_setting_is_unset(tmp_path):
    client = make_client(tmp_path, None)
    page = client.get("/").text
    assert 'href="/learn"' not in page
    assert client.get("/learn").status_code == 404
    assert client.get(PART1).status_code == 404


@pytest.mark.parametrize("lang, label", [("en", "Learn"), ("es", "Aprender")])
def test_learn_entry_in_the_sidebar_and_the_more_sheet(tmp_path, lang, label):
    client = make_client(tmp_path, EXAMPLE, lang)
    page = client.get("/tasks").text
    assert f'href="/learn" title="{label}"' in nav_of(page)
    sheet = page[page.index('id="tab-more-sheet"'):]
    assert 'href="/learn"' in sheet[:sheet.index("</div>")]
    # LE-12: inside /learn, Learn's own header replaces Huo's navigation.
    learn = client.get("/learn").text
    assert '<nav id="side-nav"' not in learn and 'class="tab-bar"' not in learn
    assert '<a class="learn-brand" href="/learn">' in learn and f"<span>{label}</span></a>" in learn


def test_a_folder_that_does_not_load_has_no_entry_but_the_page_says_why(tmp_path):
    empty = tmp_path / "not-a-course"
    empty.mkdir()
    client = make_client(tmp_path, empty)
    assert 'href="/learn"' not in nav_of(client.get("/").text)
    response = client.get("/learn")
    assert response.status_code == 200
    body = html.unescape(main_of(response.text))
    assert EN["learn_unreadable"] in body
    assert "course.yml: file not found" in body
    assert "baton learn check" in body


def test_a_missing_folder_says_so_instead_of_failing(tmp_path):
    client = make_client(tmp_path, tmp_path / "nowhere")
    response = client.get("/learn")
    assert response.status_code == 200
    assert "not a folder" in html.unescape(response.text)


def test_broken_course_yml_shows_the_yaml_problem(tmp_path, course_copy):
    (course_copy / "course.yml").write_text("title: [unclosed\n", encoding="utf-8")
    body = html.unescape(make_client(tmp_path, course_copy).get("/learn").text)
    assert EN["learn_unreadable"] in body and "YAML does not load" in body


def test_problems_in_one_part_show_the_first_ones_and_the_rest_still_works(tmp_path, course_copy):
    edit(course_copy, f"{TOPIC_DIR}/02-copies.md", "answer: [2, 3]", "answer: [2, 9]")
    for n in range(7):
        edit(course_copy, f"{TOPIC_DIR}/01-what-a-list-holds.md", "[[mutable]]", f"[[missing-{n}]] [[mutable]]")
    client = make_client(tmp_path, course_copy)
    assert 'href="/learn"' in nav_of(client.get("/").text)
    body = html.unescape(main_of(client.get("/learn").text))
    assert EN["learn_problems"] in body
    assert body.count('<li><code>') == 5                     # the first five problems
    assert "and 3 more" in body                              # of eight
    assert "Python basics" in body                           # what loaded is shown
    assert client.get(PART1).status_code == 200


# --- overview, subject, topic ------------------------------------------------------

def test_overview_lists_subjects_topics_status_and_where_to_continue(tmp_path):
    body = main_of(make_client(tmp_path, EXAMPLE, "es").get("/learn").text)
    assert '<h1 class="learn-sr">Example course</h1>' in body
    # Nothing studied yet: "Start" leads to the first part (LE-04 makes it the next step).
    card = body[body.index('class="learn-continue-card"'):body.index("</section>")]
    assert f'<a class="learn-continue" href="{PART1}">{ES["learn_start"]}</a>' in card
    assert ES["learn_home_start"] in card and "Lists: names, objects and copies" in card
    assert f'<a class="learn-subject-link" href="{SUBJECT}">Python basics</a>' in body
    assert '<a class="learn-subject-link" href="/learn/02-statistics">Statistics for data</a>' in body
    assert f'learn-status-planned">{ES["learn_subject_planned"]}<' in body
    assert f'learn-status-active">{ES["learn_subject_active"]}<' in body
    # LE-12: the planned subject cannot start: a muted card, a dash, no segments and no topic links.
    stats = body[body.index('<li class="learn-subject is-off">'):]
    assert 'class="learn-ring is-off"' in stats and "learn-topic-segs" not in stats
    assert ES["learn_topics_content"] % (0, 1) in stats and 'href="/learn/02-statistics/' not in body


def _continue(course):
    titles = {"reading-check": "R", "exercises": "E", "quiz": "Q"}
    return continue_unit(course, Snapshot(), course_progress(course, Snapshot(), titles))


def test_continue_skips_planned_and_done_topics(course_copy):
    for status in ("planned", "done"):
        edit(course_copy, f"{TOPIC_DIR}/topic.yml", "status: active", f"status: {status}")
        assert _continue(load_course(course_copy)) is None
        edit(course_copy, f"{TOPIC_DIR}/topic.yml", f"status: {status}", "status: active")
    topic, unit = _continue(load_course(EXAMPLE))
    assert (topic.id, unit.kind, unit.id) == ("01-lists", "part", "01-what-a-list-holds")


def test_subject_page(tmp_path):
    client = make_client(tmp_path, EXAMPLE)
    body = html.unescape(main_of(client.get(SUBJECT).text))
    assert '<h1 class="learn-subject-h1">Python basics</h1>' in body
    assert EN["learn_subject_n_of"] % (1, 2) in body
    assert '<p class="learn-goal">Read and write small Python programs' in body
    assert ('<a class="learn-ref learn-ref-entry" href="/learn/library/resources/fluent-python" '
            'data-ref="book:fluent-python">Fluent Python (2nd ed.)</a>') in body
    assert f'{EN["learn_closes_when"]}: The lists exercise is done and corrected.' in body
    assert f'<a class="learn-path-title" href="{TOPIC}">Lists: names, objects and copies</a>' in body
    stats = html.unescape(main_of(client.get("/learn/02-statistics").text))
    assert '<a href="/learn/01-python-basics">Python basics</a>' in stats          # requires
    assert EN["learn_subject_n_of"] % (2, 2) + " · " + EN["learn_subject_planned"] in stats
    planned = stats[stats.index('<li class="learn-path-item is-planned">'):]
    assert '<p class="learn-path-title">Mean, median and spread</p>' in planned and EN["learn_no_content"] in planned
    assert client.get("/learn/03-nothing").status_code == 404


def test_topic_page_shows_the_four_phases_in_order(tmp_path):
    body = main_of(make_client(tmp_path, EXAMPLE, "es").get(TOPIC).text)
    phases = re.findall(r'<li class="learn-phase[^"]*"[^>]*>\s*<span class="learn-phase-n" aria-hidden="true">(\d)</span>'
                        r'\s*<span class="learn-phase-body">\s*<a href="([^"]+)">([^<]+)</a>', body)
    assert phases == [
        ("1", PART1, ES["learn_phase_theory"]),
        ("2", f"{TOPIC}/phase/reading-check", ES["learn_phase_reading"]),
        ("3", f"{TOPIC}/phase/exercises", ES["learn_phase_exercises"]),
        ("4", f"{TOPIC}/phase/quiz", ES["learn_phase_quiz"]),
    ]
    parts = body[body.index('class="learn-part-list"'):]
    assert parts.index(f'href="{PART1}">What a list holds') < parts.index(f'href="{PART2}">Copies')
    assert f'<a class="btn" href="{PART1}">{ES["learn_start"]}</a>' in body


def test_a_missing_phase_is_listed_greyed_and_has_no_page(tmp_path, course_copy):
    edit(course_copy, f"{TOPIC_DIR}/topic.yml", "quiz: quiz.yml\n", "")
    client = make_client(tmp_path, course_copy)
    body = main_of(client.get(TOPIC).text)
    assert re.search(r'<li class="learn-phase is-empty">.*?<span>Quiz</span>.*?None yet', body, re.S)
    assert client.get(f"{TOPIC}/phase/quiz").status_code == 404
    assert client.get(f"{TOPIC}/phase/nothing").status_code == 404


def test_steps_follow_the_study_order():
    topic = load_course(EXAMPLE).subjects[0].topics[0]
    titles = {"reading-check": "R", "exercises": "E", "quiz": "Q"}
    assert [(s.phase, s.key, s.number) for s in steps(topic, titles)] == [
        ("theory", "01-what-a-list-holds", 1), ("theory", "02-copies", 2),
        ("reading-check", "reading-check", 0), ("exercises", "exercises", 0), ("quiz", "quiz", 0)]


# --- a part ---------------------------------------------------------------------

def test_part_page_header_navigation_and_stop(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    page = client.get(PART1).text
    body = main_of(page)
    assert "Parte 1 de 2 · 15 min" in body
    assert "<h1>What a list holds</h1>" in body
    assert '<p class="learn-lead">A list does not hold its values.' in body
    # LE-14: the topic outline marks Theory as the current phase (tests/test_learn_reading.py).
    assert '<li class="learn-outline-phase" aria-current="step">' in body
    stop = body[body.index('class="learn-stop"'):]
    assert ES["learn_stop_label"] in stop and ES["learn_stop_ask"] in stop
    pager = body[body.index('class="learn-pager"'):]
    assert f'href="{TOPIC}"><span class="learn-pager-dir">← Anterior</span>' in pager
    assert f'href="{PART2}" rel="next"' in pager
    assert f'<a class="learn-read-back" href="{TOPIC}" aria-label="{ES["learn_back_topic"]}"' in page
    second = main_of(client.get(PART2).text)
    assert f'href="{PART1}" rel="prev"' in second and f'href="{TOPIC}/phase/reading-check" rel="next"' in second
    quiz = main_of(client.get(f"{TOPIC}/phase/quiz").text)
    assert f'href="{TOPIC}/phase/exercises" rel="prev"' in quiz
    assert f'href="{SUBJECT}"><span class="learn-pager-dir">Siguiente →' in quiz     # the end: back to the subject
    assert client.get(f"{TOPIC}/03-nothing").status_code == 404


def test_part_never_refreshes_itself(tmp_path):
    # Every other page reloads every 5 minutes; a long read must not jump.
    assert 'http-equiv="refresh"' not in make_client(tmp_path).get(PART1).text


def test_part_content_renders(tmp_path):
    body = main_of(make_client(tmp_path, EXAMPLE, "es").get(PART1).text)
    article = body[body.index('<article class="learn-prose learn-part"'):body.index("</article>")]
    assert '<h2 id="s-the-mechanism">The mechanism</h2>' in article     # ## stays h2 under the page's h1
    assert ('<a class="learn-ref learn-ref-term" href="/learn/library/glossary/reference" '
            'data-term="reference">references</a>') in article
    assert 'href="/learn/library/glossary/mutable" data-term="mutable">mutable</a>' in article
    assert ('<a class="learn-ref learn-ref-entry" href="/learn/library/videos/names-and-values" '
            'data-ref="video:names-and-values">Facts and myths about Python names and values</a>') in article
    # [[...]] in code is code.
    assert "grid = [[0, 0]]      # a list holding one list" in article
    assert "<code>grid = [[0, 0]]</code>" in article
    assert '<aside class="learn-callout learn-callout-important" role="note">' in article
    assert f'<p class="learn-callout-title">{ES["learn_alert_important"]}</p>' in article
    assert "[!IMPORTANT]" not in article
    # The check: prompt and options, never the answer's explanation.
    assert '<section class="learn-check" id="check-what-a-list-stores" data-question="what-a-list-stores">' in article
    assert '<span class="learn-option-text">Inside the list, one after the other.</span>' in article
    assert "Each number is an object of its own" not in body
    # The widget is a sandboxed frame (LE-05, tests/test_learn_widgets.py); python run is code with Run
    # (LE-07, tests/test_learn_run.py).
    assert '<figcaption class="learn-widget-title">A list is a row of references</figcaption>' in article
    assert 'sandbox="allow-scripts"' in article
    assert '<pre class="learn-code"><code class="language-python">a = [1, 2, 3]' in article
    # LE-14: every code block has a head row with its language and Copy.
    assert article.count('<div class="learn-code-head"><span class="learn-code-lang">python</span>') == 2


def test_table_scrolls_in_its_own_box_and_pipes_in_references_work(tmp_path):
    body = main_of(make_client(tmp_path).get(PART2).text)
    assert '<div class="learn-table">\n<table>' in body
    assert ('<td>a <a class="learn-ref learn-ref-term" href="/learn/library/glossary/shallow-copy" '
            'data-term="shallow-copy">shallow copy</a>') in body


def test_quiz_and_statements_show_no_answers(tmp_path):
    client = make_client(tmp_path)
    quiz = main_of(client.get(f"{TOPIC}/phase/quiz").text)
    # LE-04: the quiz starts with a button; its questions come one at a time (test_learn_progress.py).
    assert "/quiz/start" in quiz and "2 questions" in quiz
    assert "Assignment never copies" not in quiz and "The copy is shallow" not in quiz   # explain
    assert "data-answer" not in quiz and "correct" not in quiz
    reading = html.unescape(main_of(client.get(f"{TOPIC}/phase/reading-check").text))
    assert "Answer in your own words, without looking at the theory." in reading
    assert '<p class="learn-meta">Explanation</p>' in reading
    exercises = html.unescape(main_of(client.get(f"{TOPIC}/phase/exercises").text))
    assert "<h2>Shopping list</h2>" in exercises
    assert "Code · File: <code>shopping.py</code>" in exercises
    assert "<li>The script</li><li>Its output</li>" in exercises
    assert 'data-term="reference">reference</a>' in exercises


def test_resources_come_after_the_content(tmp_path):
    body = main_of(make_client(tmp_path, EXAMPLE, "es").get(PART1).text)
    aside = body[body.index('<aside class="learn-resources"'):]
    assert body.index("</article>") < body.index('<aside class="learn-resources"')
    # LE-03: each resource links to its library page (which has the web address and who cites it).
    assert ('<span class="learn-resource-kind">Herramienta</span>\n      '
            '<a href="/learn/library/tools/python-docs">Python tutorial, data structures</a>') in aside
    assert ('<span class="learn-resource-kind">Libro</span>\n      '
            '<a href="/learn/library/resources/fluent-python">Fluent Python (2nd ed.)</a>') in aside


# --- raw HTML is off ------------------------------------------------------------------

def test_raw_html_in_content_is_shown_as_text(tmp_path, course_copy):
    edit(course_copy, f"{TOPIC_DIR}/01-what-a-list-holds.md", "## The mechanism",
         '<script>alert(1)</script>\n\n<img src="https://example.com/x.png" onerror="alert(2)">\n\n'
         "![a picture](https://example.com/y.png)\n\n[bad](javascript:alert(3))\n\n## The mechanism")
    body = main_of(make_client(tmp_path, course_copy).get(PART1).text)
    assert "<script>alert(1)" not in body and "&lt;script&gt;alert(1)&lt;/script&gt;" in body
    assert "<img" not in body                                   # no request to another site while studying
    assert '<a href="https://example.com/y.png" rel="noopener noreferrer">a picture</a>' in body
    assert 'href="javascript:' not in body


# --- rubrics are never served -------------------------------------------------------

RUBRIC_MARK = "corrector only"


def _rubric_urls() -> list[str]:
    names = ["01-shopping-list.rubric", "01-shopping-list.rubric.md", "reading-check.rubric",
             "reading-check.rubric.md", "READING-CHECK.RUBRIC.MD", "reading-check.rubric.md%00",
             "exercises/01-shopping-list.rubric.md", "exercises%2F01-shopping-list.rubric.md",
             "..%2F01-lists%2Freading-check.rubric.md", "%2e%2e/01-lists/reading-check.rubric.md",
             "reading-check%2Erubric%2Emd", "reading-check.rubric.md%20"]
    urls = []
    for name in names:
        urls += [f"{TOPIC}/{name}", f"{TOPIC}/phase/{name}", f"{TOPIC}/exercises/{name}", f"{TOPIC}/phase/exercises/{name}",
                 f"{SUBJECT}/{name}", f"/learn/{name}", f"/static/{name}", f"{TOPIC}/widgets/{name}",
                 f"/learn/{TOPIC_DIR.split('/', 1)[1]}/{name}", f"/learn/{TOPIC_DIR}/{name}",
                 f"{TOPIC}/{name.replace('.rubric', '')}?rubric=1", f"{TOPIC}/phase/exercises?file={name}"]
    urls += ["/learn/subjects/01-python-basics/01-lists/exercises/01-shopping-list.rubric.md",
             "/docs/learning-example/subjects/01-python-basics/01-lists/reading-check.rubric.md",
             "/static/../docs/learning-example/subjects/01-python-basics/01-lists/reading-check.rubric.md",
             f"{TOPIC}/phase/reading-check", f"{TOPIC}/phase/exercises", f"{TOPIC}/phase/quiz"]
    return urls


def test_rubric_text_is_never_served_whatever_the_url(tmp_path):
    rubrics = list((EXAMPLE / TOPIC_DIR).rglob("*.rubric.md"))
    assert len(rubrics) == 2 and all(RUBRIC_MARK in r.read_text(encoding="utf-8") for r in rubrics)
    lines = {line.strip("-0123456789. ").strip() for r in rubrics for line in r.read_text(encoding="utf-8").splitlines()}
    lines = {line for line in lines if len(line) > 25 and not line.startswith("#")}
    client = make_client(tmp_path)
    for url in _rubric_urls():
        response = client.get(url)
        body = html.unescape(response.text)
        assert RUBRIC_MARK not in body, url
        for line in lines:
            assert line not in body, (url, line)


def test_no_learn_page_contains_a_rubric(tmp_path):
    client = make_client(tmp_path)
    urls = ["/learn", SUBJECT, "/learn/02-statistics", TOPIC, PART1, PART2,
            f"{TOPIC}/phase/reading-check", f"{TOPIC}/phase/exercises", f"{TOPIC}/phase/quiz"]
    for url in urls:
        response = client.get(url)
        assert response.status_code == 200, url
        assert RUBRIC_MARK not in response.text and ".rubric" not in response.text, url


# --- the renderer and its seams ------------------------------------------------------

def _renderer(t=EN) -> PartRenderer:
    return PartRenderer(load_course(EXAMPLE), t)


def test_the_five_callouts_and_their_meanings():
    render = _renderer(ES)
    labels = {"note": "Dato al margen", "tip": "Hábito", "important": "Idea clave", "warning": "Dónde falla",
              "caution": "Confusión común"}
    assert set(labels) == set(ALERTS)
    for kind, label in labels.items():
        out = render.markdown(f"> [!{kind.upper()}]\n> Body of {kind}.")
        assert f'<aside class="learn-callout learn-callout-{kind}" role="note">' in out
        assert f'<p class="learn-callout-title">{label}</p>' in out and f"Body of {kind}." in out
    plain = render.markdown("> A quote.\n\n> [!TIP] not alone on its line")
    assert plain.count("<blockquote>") == 2 and "learn-callout" not in plain


def test_references_in_text_tables_and_labels():
    render = _renderer()
    out = render.markdown("See [[mutable]], [[shallow-copy\\|copies]] and [[concatenate|`np.concatenate([x, y])`]].")
    assert 'data-term="mutable">mutable</a>' in out
    assert 'data-term="shallow-copy">copies</a>' in out
    # Not in the example's glossary: marked text, not a link (baton learn check reports it).
    assert ('<span class="learn-ref learn-ref-term is-missing" data-ref="concatenate">'
            '<code>np.concatenate([x, y])</code></span>') in out
    table = render.markdown("| a |\n|---|\n| [[shallow-copy\\|shallow]] `arr[[0]]` |")
    assert 'data-term="shallow-copy">shallow</a> <code>arr[[0]]</code>' in table


def test_glossary_names_follow_the_course_language():
    course = load_course(EXAMPLE)
    term = course.library.glossary["shallow-copy"]
    assert PartRenderer(course, EN).term_name(term) == "shallow copy"
    course.language = "es"
    assert PartRenderer(course, EN).term_name(term) == "copia superficial"


def test_each_later_task_replaces_one_method():
    """The seams for LE-03 (reference), LE-04 (check), LE-05 (widget) and LE-07 (python_run)."""
    class Later(PartRenderer):
        def reference(self, ref: Reference) -> str:
            return f"<REF {ref.target}>"

        def check(self, question: Question) -> str:
            return f"<CHECK {question.id}>"

        def widget(self, widget: Widget) -> str:
            return f"<WIDGET {widget.src}>"

        def python_run(self, block: PythonRun) -> str:
            return "<RUN>"

    course = load_course(EXAMPLE)
    part = course.subjects[0].topics[0].parts[0]
    kinds = {type(b) for b in part.blocks}
    assert {Markdown, Question, Widget, PythonRun} <= kinds
    out = Later(course, EN).part(part)
    assert "<REF reference>" in out and "<REF video:names-and-values>" in out
    assert "<CHECK what-a-list-stores>" in out and "<WIDGET widgets/list-boxes.html>" in out and "<RUN>" in out
    assert "learn-ref" not in out and "learn-check" not in out and "learn-widget" not in out


def test_the_web_layer_does_not_parse_content_again():
    # docs/learning.md: the pages render what baton/learning.py parsed.
    source = (Path(web.__file__).parent / "routes" / "learn.py").read_text(encoding="utf-8")
    for word in ("open(", "read_text", "yaml", "load_course", "MarkdownIt"):
        assert word not in source, word


# --- the cache ----------------------------------------------------------------------

def test_cache_reads_again_only_when_a_file_changed(course_copy):
    loads = []

    def loader(folder):
        loads.append(folder)
        return load_course(folder)

    cache = CourseCache(str(course_copy), check_every=0, loader=loader)
    first = cache.get()
    assert cache.get() is first and len(loads) == 1
    part = course_copy / TOPIC_DIR / "02-copies.md"
    part.write_text(part.read_text(encoding="utf-8").replace("title: Copies", "title: Copies, again"), encoding="utf-8")
    later = time.time() + 5
    os.utime(part, (later, later))
    second = cache.get()
    assert len(loads) == 2 and second.subjects[0].topics[0].parts[1].title == "Copies, again"


def test_cache_does_not_look_again_within_its_interval(course_copy):
    loads = []
    cache = CourseCache(str(course_copy), check_every=3600, loader=lambda f: loads.append(f) or load_course(f))
    cache.get()
    (course_copy / "course.yml").write_text("title: Changed\nlanguage: en\nsubjects: []\n", encoding="utf-8")
    cache.get()
    assert len(loads) == 1


def test_unset_cache_is_off():
    cache = CourseCache("")
    assert not cache.enabled and not cache.in_nav() and cache.get() is None
