"""LE-14: the reading screen of a part (docs/learn-redesign.md), without a browser.

The bar, the stop, the outline, the rail and the bottom bar as the server draws them;
his notes and his position inside a part (stored, checked like every other write,
exported); "Add to review" on a term; numbered questions and code blocks with Copy.
Content comes from docs/learning-example only; the browser half is
tests/test_learn_reading_browser.py."""

from __future__ import annotations

import html
import json
import re

import pytest

from baton.learn_reading import MAX_NOTE, ReadingStore, valid_position
from baton.learn_review import ReviewStore
from test_learn_pages import EN, ES, EXAMPLE, PART1, PART2, SUBJECT, TOPIC, course_copy, main_of, make_client  # noqa: F401
from test_learn_progress import data_dir, mark, token
from test_learn_review import client_at

PART1_ID, PART2_ID = "01-what-a-list-holds", "02-copies"
SUBJECT_ID, TOPIC_ID = "01-python-basics", "01-lists"


def top_of(page: str) -> str:
    return page[page.index('<header class="learn-top is-reading">'):page.index("</header>")]


def stop_of(page: str) -> str:
    body = main_of(page)
    return body[body.index('<section class="learn-stop"'):body.index("</section>", body.index('<section class="learn-stop"'))]


def reading(client) -> ReadingStore:
    return ReadingStore(data_dir(client))


# --- the bar ---------------------------------------------------------------------------------

@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_reading_bar_has_where_he_is_aa_focus_and_the_read_line(tmp_path, lang):
    t = EN if lang == "en" else ES
    page = make_client(tmp_path, EXAMPLE, lang).get(PART1).text
    top = top_of(page)
    # Phone: back to the topic, "topic · part 1 of 2", "Aa". PC: "Aprender", where he is, focus mode, back to Huo.
    assert f'<a class="learn-read-back" href="{TOPIC}" aria-label="{t["learn_back_topic"]}"' in top
    where = f'Lists: names, objects and copies · {t["learn_part_n_of"] % (1, 2)}'
    assert f'<p class="learn-read-where">{where}</p>' in top
    crumbs = top[top.index('<nav class="learn-crumbs"'):top.index("</nav>", top.index('<nav class="learn-crumbs"'))]
    assert f'aria-label="{t["learn_where"]}"' in crumbs
    assert f'<a href="{SUBJECT}">Python basics</a>' in crumbs and f'<a href="{TOPIC}">' in crumbs
    assert f'<span aria-current="page">{t["learn_part_of"] % (1, 2)}</span>' in crumbs
    assert top.count("data-learn-focus ") == 2                     # in the bar (PC) and in "Aa" (phone)
    assert f'>{t["learn_focus"]}</button>' in top and f'aria-label="{t["learn_focus_leave"]}"' in top
    assert re.search(r'<div class="learn-readline" role="progressbar" aria-label="%s" aria-valuemin="0" '
                     r'aria-valuemax="100"\s+aria-valuenow="0"><span></span></div>' % re.escape(t["learn_read_share"]), top)
    # The four sections are not in the reading bar; the bottom bar has Previous, the outline and Next.
    assert "data-learn-section" not in top
    bar = page[page.index('<nav class="learn-readbar"'):]
    bar = bar[:bar.index("</nav>")]
    assert re.findall(r'<a href="([^"]+)">', bar) == [TOPIC, "#learn-outline", PART2]
    assert f'>{t["learn_topic_index"]}</a>' in bar


@pytest.mark.parametrize("lang", ["en", "es"])
def test_aa_has_the_three_reading_sizes_on_every_learn_page(tmp_path, lang):
    t = EN if lang == "en" else ES
    client = make_client(tmp_path, EXAMPLE, lang)
    for path in ("/learn", TOPIC, PART1, "/learn/review"):
        page = client.get(path).text
        assert f'<p class="learn-aa-title" id="learn-size-title">{t["learn_size"]}</p>' in page, path
        for key in ("s", "m", "l"):
            assert re.search(r'data-reading-size="%s" aria-pressed="%s"\s+aria-label="%s"'
                             % (key, "true" if key == "m" else "false", t["learn_size_" + key]), page), (path, key)
    # Focus mode is offered on a part only.
    assert "data-learn-focus" not in client.get(TOPIC).text


def test_the_reading_size_and_focus_mode_are_set_before_the_first_paint(tmp_path):
    page = make_client(tmp_path).get(PART1).text
    head = page[:page.index("</head>")]
    first_sheet = head.index('rel="stylesheet"')
    assert head.index('localStorage.getItem("baton-learn-size")') < first_sheet
    assert head.index('sessionStorage.getItem("baton-learn-focus")') < first_sheet
    assert 'd.dataset.readingSize = size' in head and 'd.classList.add("learn-focus")' in head
    # Huo's other pages do not read them.
    assert "baton-learn-size" not in make_client(tmp_path).get("/tasks").text


# --- the text, the stop and the outline -----------------------------------------------------------

def test_sections_get_ids_and_the_stop_lists_them(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    page = client.get(PART1).text
    article = main_of(page)
    assert '<h2 id="s-the-mechanism">The mechanism</h2>' in article
    assert '<h2 id="s-two-names-one-list">Two names, one list</h2>' in article
    stop = stop_of(page)
    assert '<h2 id="learn-stop-title">Parada</h2>' in stop
    assert f'<p class="learn-stop-ask">{html.escape(ES["learn_stop_ask"])}</p>' in stop
    assert '<p class="learn-stop-summary">A list does not hold its values.' in stop
    assert f'<summary>{ES["learn_stop_not_yet"]}</summary>' in stop
    assert re.findall(r'<li><a href="(#[^"]+)">([^<]+)</a></li>', stop) == [
        ("#learn-part-top", ES["learn_stop_from_start"]), ("#s-the-mechanism", "The mechanism"),
        ("#s-two-names-one-list", "Two names, one list")]
    assert 'id="learn-part-top"' in article
    # A part with no sections offers only the beginning.
    stop2 = stop_of(client.get(PART2).text)
    assert re.findall(r'<li><a href="(#[^"]+)">', stop2) == ["#learn-part-top"]


def test_section_ids_are_unique_and_plain(tmp_path, course_copy):  # noqa: F811
    rel = "subjects/01-python-basics/01-lists/02-copies.md"
    path = course_copy / rel
    path.write_text(path.read_text(encoding="utf-8") + "\n## Copias\n\nUno.\n\n## Copias\n\nDos.\n\n## ¿Qué `copia`?\n\nTres.\n",
                    encoding="utf-8")
    page = main_of(make_client(tmp_path, course_copy).get(PART2).text)
    article = page[page.index("<article"):page.index("</article>")]
    assert re.findall(r'<h2 id="([^"]+)">', article) == ["s-copias", "s-copias-2", "s-que-copia"]


def test_yes_next_part_marks_the_part_read_and_goes_on(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    stop = stop_of(client.get(PART1).text)
    assert '<input type="hidden" name="go" value="next">' in stop
    assert f'<button type="submit">{ES["learn_stop_yes"]}</button>' in stop
    r = client.post(f"{TOPIC}/mark", data={"csrf": token(client), "kind": "part", "item": PART1_ID, "done": "1",
                                           "go": "next"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == PART2
    # Read now: the date, the undo, and a plain link on.
    stop = stop_of(client.get(PART1).text)
    assert ES["learn_read_on"].split("%")[0] in stop and ES["learn_mark_unread"] in stop
    assert f'<a class="btn learn-stop-go" href="{PART2}">{ES["learn_stop_go"] % "Copies"}</a>' in stop
    # The last part goes on to the reading check, and says so.
    stop2 = stop_of(client.get(PART2).text)
    assert f'<button type="submit">{ES["learn_stop_yes_go"] % ES["learn_phase_reading"]}</button>' in stop2
    r = client.post(f"{TOPIC}/mark", data={"csrf": token(client), "kind": "part", "item": PART2_ID, "done": "1",
                                           "go": "next"}, follow_redirects=False)
    assert r.headers["location"] == f"{TOPIC}/phase/reading-check"
    # Only "next": the form cannot send him anywhere else.
    r = client.post(f"{TOPIC}/mark", data={"csrf": token(client), "kind": "part", "item": PART1_ID, "done": "1",
                                           "go": "https://evil.example"}, follow_redirects=False)
    assert r.headers["location"] == f"{PART1}#learn-stop"


def test_the_outline_has_the_phases_and_a_dot_per_part(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    mark(client, "part", PART2_ID)
    page = main_of(client.get(PART1).text)
    outline = page[page.index('<nav class="learn-outline"'):]
    outline = outline[:outline.index("</nav>")]
    assert f'aria-label="{ES["learn_topic_index"]}"' in outline
    # LE-13: both numbers from learn_mastery: one part of two read, nothing demonstrated yet.
    assert f'<p class="learn-outline-line">{ES["learn_topic_line"] % (0, 50)}</p>' in outline
    assert '<span class="is-seen" style="width: 50%"></span><span style="width: 0%"></span>' in outline
    assert re.findall(r'<li class="learn-outline-phase[^"]*"', outline) == ['<li class="learn-outline-phase"'] * 4
    assert '<li class="learn-outline-phase" aria-current="step">' in outline      # Theory
    assert f'<a href="{PART1}" aria-current="page"><span class="learn-dot" aria-hidden="true"></span>' in outline
    assert (f'<li class="is-read"><a href="{PART2}"><span class="learn-dot" aria-hidden="true"></span><span>Copies</span>'
            f'<span class="learn-sr"> · {ES["learn_read"]}</span>') in outline
    # The text comes first in the page, then the rail, then the outline.
    assert page.index('<article') < page.index('<div class="learn-rail">') < page.index('<nav class="learn-outline"')


def test_the_rail_has_the_terms_resources_notes_and_ask(tmp_path):
    page = main_of(make_client(tmp_path, EXAMPLE, "es").get(PART1).text)
    rail = page[page.index('<div class="learn-rail">'):page.index('<nav class="learn-outline"')]
    assert f'<h2 id="learn-terms-title">{ES["learn_terms_part"]}</h2>' in rail
    assert re.findall(r'class="learn-ref learn-ref-term learn-pill" href="([^"]+)" data-term="([^"]+)">([^<]+)<', rail) == [
        ("/learn/library/glossary/reference", "reference", "reference"),
        ("/learn/library/glossary/mutable", "mutable", "mutable")]
    assert "data-learn-term-slot" in rail
    assert '<aside class="learn-resources"' in rail
    assert f'<label class="learn-rail-title" for="learn-notes-text">{ES["learn_notes"]}</label>' in rail
    assert f'action="{TOPIC}/note/{PART1_ID}"' in rail and f'maxlength="{MAX_NOTE}"' in rail
    assert re.search(r'<p class="learn-ask"><a class="btn ghost small" href="/chat\?[^"]+">%s</a>' % ES["learn_ask"], rail)


def test_questions_are_numbered_in_their_part_and_code_has_copy(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    article = main_of(client.get(PART1).text)
    assert f'<p class="learn-check-title">{ES["learn_quiz_question"] % (1, 1)} ' in article
    head = f'<div class="learn-code-head"><span class="learn-code-lang">python</span><button type="button" ' \
           f'class="learn-code-copy" data-learn-copy>{ES["learn_copy"]}</button></div>'
    assert article.count(head) == 1
    assert '<pre><code class="language-python">numbers = [10, 20, 30]' in article
    # LE-07: the python run block has Run (shown once the sandbox is ready) next to Copy.
    run_head = (f'<div class="learn-code-head"><span class="learn-code-lang">python</span>'
                f'<span class="learn-run-actions"><button type="button" class="learn-run-go" data-learn-run-go hidden>'
                f'{ES["learn_run"]}</button><button type="button" class="learn-code-copy" data-learn-copy>'
                f'{ES["learn_copy"]}</button></span></div>')
    assert article.count(run_head) == 1
    # The graded reply keeps the number.
    r = client.post(f"{TOPIC}/check/what-a-list-stores", json={"chosen": [2]}, headers={"X-Baton-CSRF": token(client)})
    assert f'{ES["learn_quiz_question"] % (1, 1)} ' in r.json()["html"]


# --- his notes -----------------------------------------------------------------------------------

def test_notes_are_saved_with_a_form_or_by_script_and_shown_again(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    r = client.post(f"{TOPIC}/note/{PART1_ID}", data={"csrf": token(client), "text": "Una lista guarda\r\nreferencias <b>"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"{PART1}#learn-notes"
    assert reading(client).note(SUBJECT_ID, TOPIC_ID, PART1_ID).text == "Una lista guarda\nreferencias <b>"
    page = client.get(PART1).text
    assert ">Una lista guarda\nreferencias &lt;b&gt;</textarea>" in page
    r = client.post(f"{TOPIC}/note/{PART1_ID}", json={"text": "Otra nota"}, headers={"X-Baton-CSRF": token(client)})
    assert r.status_code == 200 and r.json()["saved"] is True and r.json()["updated_at"]
    assert reading(client).note(SUBJECT_ID, TOPIC_ID, PART1_ID).text == "Otra nota"
    # Each part has its own; an empty text removes it.
    assert reading(client).note(SUBJECT_ID, TOPIC_ID, PART2_ID) is None
    client.post(f"{TOPIC}/note/{PART1_ID}", json={"text": "  \n "}, headers={"X-Baton-CSRF": token(client)})
    assert reading(client).note(SUBJECT_ID, TOPIC_ID, PART1_ID) is None
    # Too long, an unknown part, a text that is not text.
    long = client.post(f"{TOPIC}/note/{PART1_ID}", json={"text": "x" * (MAX_NOTE + 1)},
                       headers={"X-Baton-CSRF": token(client)})
    assert long.status_code == 413
    assert client.post(f"{TOPIC}/note/03-nope", json={"text": "x"}, headers={"X-Baton-CSRF": token(client)}).status_code == 404
    assert client.post(f"{TOPIC}/note/{PART1_ID}", json={"text": 3}, headers={"X-Baton-CSRF": token(client)}).status_code == 400


def _writes(client, csrf: str) -> dict:
    return {
        "note-form": lambda **h: client.post(f"{TOPIC}/note/{PART1_ID}", data={"csrf": csrf, "text": "nota"},
                                             headers=h, follow_redirects=False),
        "note-json": lambda **h: client.post(f"{TOPIC}/note/{PART1_ID}", json={"text": "nota"},
                                             headers={"X-Baton-CSRF": csrf, **h}),
        "position": lambda **h: client.post(f"{TOPIC}/position/{PART1_ID}", json={"section": "s-the-mechanism",
                                                                                   "ratio": 0.5},
                                            headers={"X-Baton-CSRF": csrf, **h}),
        "add-term": lambda **h: client.post("/learn/review/add-term", json={"term": "reference"},
                                            headers={"X-Baton-CSRF": csrf, **h}),
    }


@pytest.mark.parametrize("name", ["note-form", "note-json", "position", "add-term"])
def test_every_reading_write_needs_the_token_and_the_same_origin(tmp_path, name):
    client = make_client(tmp_path)
    good = token(client)

    def nothing_stored():
        exported = client.get("/learn/progress.json").json()
        return not exported["notes"] and not exported["positions"] and not exported["reviews"]

    assert _writes(client, "wrong")[name]().status_code == 403
    assert _writes(client, good)[name](origin="https://evil.example").status_code == 403
    assert nothing_stored()
    assert _writes(client, good)[name]().status_code in (200, 303)
    assert not nothing_stored()


# --- where he was -----------------------------------------------------------------------------------

def test_valid_position():
    assert valid_position("s-the-mechanism", 0.25) == ("s-the-mechanism", 0.25)
    assert valid_position("", 0) == ("", 0.0) and valid_position("", 1) == ("", 1.0)
    assert valid_position("s-a", 0.123456) == ("s-a", 0.1235)
    for section, ratio in (("x", 0.5), ("s-A", 0.5), ("s-a b", 0.5), (None, 0.5), ("s-" + "a" * 101, 0.5),
                           ("", -0.1), ("", 1.5), ("", True), ("", "0.5"), ("", None), ("", float("nan"))):
        assert valid_position(section, ratio) is None, (section, ratio)


def test_the_position_is_kept_per_part_and_offered_on_the_page(tmp_path):
    client = make_client(tmp_path)
    page = main_of(client.get(PART1).text)
    assert f'data-position-url="{TOPIC}/position/{PART1_ID}"' in page and "data-position-section" not in page
    r = client.post(f"{TOPIC}/position/{PART1_ID}", json={"section": "s-two-names-one-list", "ratio": 0.4},
                    headers={"X-Baton-CSRF": token(client)})
    assert r.status_code == 200
    page = main_of(client.get(PART1).text)
    assert 'data-position-section="s-two-names-one-list" data-position-ratio="0.4"' in page
    assert f'data-msg-resume-at="{html.escape(EN["learn_resume_at"])}"' in page
    assert "data-position-section" not in main_of(client.get(PART2).text)
    # Sent again, it replaces the last one.
    client.post(f"{TOPIC}/position/{PART1_ID}", json={"section": "", "ratio": 0.1}, headers={"X-Baton-CSRF": token(client)})
    assert reading(client).position(SUBJECT_ID, TOPIC_ID, PART1_ID).section == ""
    for bad in ({"section": "x", "ratio": 0.5}, {"section": "", "ratio": 2}, {"ratio": 0.5}, []):
        r = client.post(f"{TOPIC}/position/{PART1_ID}", json=bad, headers={"X-Baton-CSRF": token(client)})
        assert r.status_code == 400, bad
    assert client.post(f"{TOPIC}/position/03-nope", json={"section": "", "ratio": 0.5},
                       headers={"X-Baton-CSRF": token(client)}).status_code == 404


def test_notes_and_positions_are_in_the_progress_export(tmp_path):
    client = make_client(tmp_path)
    client.post(f"{TOPIC}/note/{PART2_ID}", json={"text": "copia superficial"}, headers={"X-Baton-CSRF": token(client)})
    client.post(f"{TOPIC}/position/{PART2_ID}", json={"section": "", "ratio": 0.75}, headers={"X-Baton-CSRF": token(client)})
    data = client.get("/learn/progress.json").json()
    assert [(n["subject"], n["topic"], n["part"], n["text"]) for n in data["notes"]] == [
        (SUBJECT_ID, TOPIC_ID, PART2_ID, "copia superficial")]
    assert data["notes"][0]["updated_at"]
    assert [(p["part"], p["section"], p["ratio"]) for p in data["positions"]] == [(PART2_ID, "", 0.75)] and data["sections"] == []
    json.dumps(data)


# --- "Add to review" on a term ------------------------------------------------------------------------

def test_add_to_review_puts_the_term_in_box_0_for_tomorrow(tmp_path):
    client, clock = client_at(tmp_path, day=1)
    ctx = client.app.state.ctx
    store = ReviewStore(ctx.settings.data_dir, clock=ctx.learn_clock, zone=ctx.notifier.preferences.quiet_zone)
    r = client.post("/learn/review/add-term", json={"term": "mutable"}, headers={"X-Baton-CSRF": token(client)})
    assert r.status_code == 200 and r.json() == {"term": "mutable", "due": "2026-12-02"}
    card = store.card("term", "", "", "mutable")
    assert card.box == 0 and card.due == "2026-12-02"
    # Asked again: nothing changes. Unknown terms and bodies are refused.
    clock.now += 3600
    again = client.post("/learn/review/add-term", json={"term": "mutable"}, headers={"X-Baton-CSRF": token(client)})
    assert again.json()["due"] == "2026-12-02" and store.card("term", "", "", "mutable").missed_at == card.missed_at
    assert client.post("/learn/review/add-term", json={"term": "nope"},
                       headers={"X-Baton-CSRF": token(client)}).status_code == 404
    assert client.post("/learn/review/add-term", json={"term": 1},
                       headers={"X-Baton-CSRF": token(client)}).status_code == 400
    # Tomorrow it is in the review.
    clock.now += 24 * 3600
    assert "mutable" in [d.card.item for d in store.queue(ctx.learning.get()).terms]


def test_every_reading_string_is_in_both_languages():
    keys = [k for k in EN if k.startswith(("learn_stop", "learn_size", "learn_focus", "learn_notes", "learn_resume",
                                           "learn_add_review", "learn_in_review", "learn_notice",
                                           "learn_search"))]
    keys += ["learn_copy", "learn_see_glossary", "learn_read_share", "learn_back_topic", "learn_topic_index",
             "learn_where", "learn_terms_part", "learn_topic_line"]
    assert len(keys) > 25
    for key in keys:
        assert EN.get(key) and ES.get(key) and EN[key] != ES[key], key


# --- LE-16: the continue card -----------------------------------------------------------------

@pytest.mark.parametrize("lang", ["en", "es"])
def test_home_says_the_section_he_was_in(tmp_path, lang, course_copy):  # noqa: F811
    t = EN if lang == "en" else ES
    client = make_client(tmp_path, course_copy, lang)
    def phase_line():
        home = html.unescape(main_of(client.get("/learn").text))
        return re.search(r'<p class="learn-continue-phase">(.*?)</p>', home)[1]
    heads = re.findall(r'<h2 id="(s-[^"]+)">(.*?)</h2>', html.unescape(client.get(PART1).text))
    section, text = heads[1][0], re.sub("<[^>]+>", "", heads[1][1])
    store = reading(client)
    phase = phase_line()                                                    # LE-21: the first section
    assert phase.startswith(t["learn_step_next"] % heads[0][1] + " · ")
    store.save_position(SUBJECT_ID, TOPIC_ID, PART1_ID, section, 0.4)
    assert phase_line().startswith(t["learn_step_at"] % text + " · ")       # as the part itself says it
    store.save_position(SUBJECT_ID, TOPIC_ID, PART1_ID, "s-gone-since", 0.4)
    assert phase_line() == phase                                            # the text no longer has it
    store.save_position(SUBJECT_ID, TOPIC_ID, PART1_ID, "", 0.1)
    assert phase_line() == phase                                            # before the first heading
    store.save_position(SUBJECT_ID, TOPIC_ID, PART2_ID, section, 0.4)
    assert phase_line() == phase                                            # another part's
