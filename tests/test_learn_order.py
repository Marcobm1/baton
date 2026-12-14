"""LE-18: the options of checks and quiz questions shown shuffled, in a stable order.

Content comes from docs/learning-example (copies in tmp_path when a test edits it);
each test has its own data folder, so its own salt."""

from __future__ import annotations

import re
import shutil
import sqlite3

import pytest

from baton import db
from baton.__main__ import main
from baton.learn_order import SALT_KEY, OptionOrder, install_salt
from baton.learn_progress import ProgressStore
from baton.learn_render import PartRenderer
from baton.learning import Question, bare_ordinals, load_course, names_position, option_mentions, order_dependent
from learn_places import find_question, places
from test_learn_pages import EN, EXAMPLE, PART1, PART2, TOPIC, TOPIC_DIR, course_copy, edit, main_of, make_client  # noqa: F401
from test_learn_progress import CHECK1, CHECK2, EXPLAIN1, quiz_post, send_check, token

SUBJECT_ID, TOPIC_ID = "01-python-basics", "01-lists"
PART1_FILE = f"{TOPIC_DIR}/01-what-a-list-holds.md"
QUIZ_FILE = f"{TOPIC_DIR}/quiz.yml"


def question(n: int = 8, *, qid: str = "q", shuffle: bool = True) -> Question:
    return Question(qid, "single", "Which?", [f"option text {i}" for i in range(1, n + 1)], [2], "Because.", 1,
                    shuffle=shuffle)


def shown_texts(page: str, qid: str) -> list[str]:
    """The option texts of one question, in the order the page draws them."""
    section = page[page.index(f'id="check-{qid}"'):]
    section = section[:section.index("</section>")]
    return [re.sub(r"<[^>]+>", "", t) for t in re.findall(r'<span class="learn-option-text">(.*?)</span>', section)]


def plain(text: str) -> str:
    """An option as the page shows it: Markdown code and references reduced to their text."""
    text = re.sub(r"\[\[([^|\]]+)(?:\|([^\]]+))?\]\]", lambda m: m.group(2) or m.group(1), text)
    return text.replace("`", "")


# --- the order --------------------------------------------------------------------------------

def test_the_order_is_stable_for_one_install_and_differs_between_installs(tmp_path):
    q = question(8)
    first = OptionOrder(salt="one").order("s", "t", q)
    assert sorted(first) == list(range(1, 9))
    assert OptionOrder(salt="one").order("s", "t", q) == first           # every load, every instance
    assert OptionOrder(salt="two").order("s", "t", q) != first           # another install: another order
    # Keyed by where the question is: the same id in another topic is ordered on its own.
    assert OptionOrder(salt="one").order("s", "other", q) != first
    # A fixed typo in an option keeps the order: the key is the option's number, not its text.
    edited = question(8)
    edited.options[0] = "option text one, fixed"
    assert OptionOrder(salt="one").order("s", "t", edited) == first
    # From the database: the salt is made once and kept.
    data = tmp_path / "data"
    from_db = OptionOrder(data).order("s", "t", q)
    assert OptionOrder(data).order("s", "t", q) == from_db
    assert install_salt(data) == install_salt(data)
    assert db.meta_value(data, SALT_KEY) == install_salt(data) and len(install_salt(data)) == 64


def test_the_options_are_actually_shuffled_across_questions():
    # Over many questions the right answer (written 2nd) lands in every place, not mostly in 2.
    order = OptionOrder(salt="spread")
    places_of_2 = [order.order("s", "t", question(4, qid=f"q{i}")).index(2) + 1 for i in range(400)]
    counts = [places_of_2.count(p) for p in (1, 2, 3, 4)]
    assert all(60 <= c <= 140 for c in counts), counts


def test_positions_map_back_to_yaml_indices():
    q = question(5)
    order = OptionOrder(salt="map")
    shown = order.order("s", "t", q)
    for place, yaml_index in enumerate(shown, 1):
        assert order.original("s", "t", q, [place]) == [yaml_index]
    assert order.original("s", "t", q, [1, 3]) == sorted([shown[0], shown[2]])


def test_shuffle_false_keeps_the_written_order():
    q = question(8, shuffle=False)
    order = OptionOrder(salt="any")
    assert order.order("s", "t", q) == list(range(1, 9))
    assert order.original("s", "t", q, [2]) == [2]


def test_without_a_salt_the_order_refuses_rather_than_falling_back(tmp_path):
    with pytest.raises(ValueError):
        OptionOrder()
    blocked = tmp_path / "not-a-folder"
    blocked.write_text("a file where the data folder should be", encoding="utf-8")
    with pytest.raises((RuntimeError, OSError, sqlite3.Error)):
        OptionOrder(blocked).order("s", "t", question(3))


# --- the page ----------------------------------------------------------------------------------

def test_the_page_draws_the_shown_order_and_never_the_answer_or_the_yaml_index(tmp_path):
    client = make_client(tmp_path)
    subject, topic, check = find_question(client, CHECK1)
    order = client.app.state.ctx.learn_order.order(subject, topic, check)
    page = main_of(client.get(PART1).text)
    assert main_of(client.get(PART1).text) == page                                  # the same order every load
    assert shown_texts(page, CHECK1) == [plain(check.options[n - 1]) for n in order]
    # Each option names its place only: 1, 2, 3 in the order drawn, whatever its YAML index.
    section = page[page.index(f'id="check-{CHECK1}"'):page.index("</section>", page.index(f'id="check-{CHECK1}"'))]
    assert re.findall(r'value="(\d+)"', section) == ["1", "2", "3"]
    assert re.findall(r'id="q-what-a-list-stores-(\d+)"', section) == ["1", "2", "3"]
    # No answer, no explanation, no mark of the right one, and nothing of the salt.
    assert EXPLAIN1 not in page and "is-answer" not in page and "data-answer" not in page
    assert install_salt(client.app.state.ctx.settings.data_dir) not in client.get(PART1).text
    # The quiz and the review queue draw the same question in the same way.
    quiz_post(client, "start")
    quiz = main_of(client.get(f"{TOPIC}/phase/quiz?attempt=1").text)
    _, _, quiz_q = find_question(client, "alias-append")
    quiz_order = client.app.state.ctx.learn_order.order(subject, topic, quiz_q)
    assert shown_texts(quiz, "alias-append") == [plain(quiz_q.options[n - 1]) for n in quiz_order]
    assert "Assignment never copies" not in quiz


def test_an_answer_is_graded_and_stored_by_its_yaml_index(tmp_path):
    client = make_client(tmp_path)
    subject, topic, check = find_question(client, CHECK1)
    order = client.app.state.ctx.learn_order.order(subject, topic, check)
    right_place = order.index(2) + 1                          # where answer: 2 is drawn
    csrf = token(client)
    r = client.post(f"{TOPIC}/check/{CHECK1}", json={"chosen": [right_place]}, headers={"X-Baton-CSRF": csrf})
    assert r.json()["correct"] is True
    # The graded block marks the right option (by its text) as his and as the answer.
    graded = r.json()["html"]
    row = graded[graded.index('<li class="is-answer is-chosen">'):]
    assert "reference" in row[:row.index("</li>")]
    assert shown_texts(graded, CHECK1) == [plain(check.options[n - 1]) for n in order]
    # Any other place is a wrong option, stored with its own YAML index.
    wrong_place = next(p for p in (1, 2, 3) if p != right_place)
    r = client.post(f"{TOPIC}/check/{CHECK1}", json={"chosen": [wrong_place]}, headers={"X-Baton-CSRF": csrf})
    assert r.json()["correct"] is False
    # Without scripts, the form field means the same.
    r = client.post(f"{TOPIC}/check/{CHECK1}", data={"csrf": csrf, "choice": str(right_place)}, follow_redirects=False)
    assert EN["learn_check_right"] in client.get(r.headers["location"]).text
    rows = ProgressStore(client.app.state.ctx.settings.data_dir).export()["answers"]
    assert [(a["chosen"], a["correct"]) for a in rows] == [([2], True), ([order[wrong_place - 1]], False), ([2], True)]
    # Multi: the places of YAML 2 and 3 are right, together only.
    assert send_check(client, CHECK2, [2, 3]).json()["correct"] is True
    assert send_check(client, CHECK2, [1, 2, 3]).json()["correct"] is False


def test_an_answer_stored_before_le18_still_reads_by_its_yaml_index(tmp_path):
    # Rows written before LE-18 hold YAML indices, as new ones do: the graded block shows
    # them on the right options, wherever those are drawn now.
    client = make_client(tmp_path)
    ProgressStore(client.app.state.ctx.settings.data_dir).record_answer(SUBJECT_ID, TOPIC_ID, CHECK1, [1], False)
    page = main_of(client.get(f"{PART1}?checked={CHECK1}").text)
    section = page[page.index(f'id="check-{CHECK1}"'):]
    rows = re.findall(r'<li class="([^"]*)">.*?<span class="learn-option-text">(.*?)</span>', section[:section.index("</ol>")])
    _, _, check = find_question(client, CHECK1)
    marks = {re.sub(r"<[^>]+>", "", text): classes for classes, text in rows}
    assert marks[plain(check.options[0])] == "is-chosen is-wrong"
    assert marks[plain(check.options[1])] == "is-answer"


def test_a_quiz_answer_and_a_review_map_back_too(tmp_path):
    client = make_client(tmp_path)
    quiz_post(client, "start")
    quiz_post(client, "answer", attempt="1", question="alias-append", choice="2")       # YAML 2: right
    quiz_post(client, "answer", attempt="1", question="shallow-nested", choice="1")     # YAML 1: wrong
    answers = ProgressStore(client.app.state.ctx.settings.data_dir).export()["answers"]
    assert [(a["question"], a["chosen"], a["correct"]) for a in answers] == [
        ("alias-append", [2], True), ("shallow-nested", [1], False)]
    assert places(client, "alias-append", "2") in ("1", "2", "3")


def test_shuffle_false_draws_the_written_order_on_the_page(tmp_path, course_copy):  # noqa: F811
    edit(course_copy, PART1_FILE, "type: single\n", "type: single\nshuffle: false\n")
    client = make_client(tmp_path, course_copy)
    _, _, check = find_question(client, CHECK1)
    assert check.shuffle is False
    page = main_of(client.get(PART1).text)
    assert shown_texts(page, CHECK1) == [plain(o) for o in check.options]
    r = client.post(f"{TOPIC}/check/{CHECK1}", json={"chosen": [2]}, headers={"X-Baton-CSRF": token(client)})
    assert r.json()["correct"] is True


# --- baton learn check -------------------------------------------------------------------------

def test_shuffle_must_be_true_or_false(course_copy):  # noqa: F811
    edit(course_copy, PART1_FILE, "type: single\n", "type: single\nshuffle: \"no\"\n")
    problems = [str(p) for p in load_course(course_copy).problems]
    assert any("'shuffle' must be true or false" in p for p in problems), problems


def test_order_dependent_options_warn_until_the_key_says_what_to_do(course_copy):  # noqa: F811
    edit(course_copy, QUIZ_FILE, "      - Python raises an error.\n",
         "      - Python raises an error.\n      - None of the above.\n")
    course = load_course(course_copy)
    assert course.problems == []
    warnings = [str(w) for w in course.warnings]
    assert len(warnings) == 1 and "'alias-append'" in warnings[0] and "depend on their order" in warnings[0]
    assert warnings[0].startswith(f"{QUIZ_FILE}:")
    for value in ("false", "true"):
        copy = course_copy.parent / f"course-{value}"
        shutil.copytree(course_copy, copy)
        edit(copy, QUIZ_FILE, "    type: single\n    prompt: \"`b = a`", f"    type: single\n    shuffle: {value}\n"
                                                                         "    prompt: \"`b = a`")
        assert load_course(copy).warnings == []


def test_an_explanation_naming_an_option_by_position_warns_and_shows_its_text(tmp_path, course_copy):  # noqa: F811
    edit(course_copy, PART1_FILE, "  The list holds references.",
         "  Option 2 is right, and the first option is a common guess: the list holds references.")
    warnings = [str(w) for w in load_course(course_copy).warnings]
    assert len(warnings) == 1 and "'Option 2'" in warnings[0] and "shows that option's text" in warnings[0]
    # The page puts each option's text where the explanation names its place.
    client = make_client(tmp_path, course_copy)
    explain = send_check(client, CHECK1, [2]).json()["html"]
    explain = explain[explain.index('<div class="learn-explain">'):]
    explain = explain[:explain.index("</div>")]
    assert "Option 2" not in explain and "first option" not in explain
    assert "Option “In three separate objects; the list holds a" in explain
    assert "the option “Inside the list, one after the other.” is a common guess" in explain
    # With the written order kept, "option 2" is still true: no warning, no change.
    edit(course_copy, PART1_FILE, "type: single\n", "type: single\nshuffle: false\n")
    assert load_course(course_copy).warnings == []


def test_spanish_explanations_get_the_option_text_and_unclear_ones_only_warn(course_copy):  # noqa: F811
    edit(course_copy, QUIZ_FILE, "    explain: Assignment never copies.",
         "    explain: La segunda opción acierta. La tercera confunde nombres con copias. Assignment never copies.")
    course = load_course(course_copy)
    warnings = [str(w) for w in course.warnings]
    # "La tercera" (the noun left out) cannot be told for sure: a warning, never a rewrite.
    assert len(warnings) == 1 and "'La tercera'" in warnings[0] and "cannot tell which" in warnings[0]
    topic = next(course.topics())
    question = next(q for q in topic.quiz if q.id == "alias-append")
    render = PartRenderer(course, EN, topic=topic, order=OptionOrder(salt="es"))
    assert render.explain_text(question) == (
        "La opción «It gets the 1 too, because both names refer to the same list.» acierta. "
        "La tercera confunde nombres con copias. Assignment never copies. `a` and `b` are two names for one list.")
    # Without a shuffled order (no order, or shuffle: false) the text stays as written.
    assert PartRenderer(course, EN, topic=topic).explain_text(question) == question.explain


@pytest.mark.parametrize("text,count,index", [
    ("la segunda opción", 3, 2), ("the last answer", 4, 4), ("opción (c)", 3, 3), ("option 7", 3, None),
    ("las opciones 1 y 2", 3, None), ("Option B", 2, 2)])
def test_option_mentions_name_the_yaml_index(text, count, index):
    assert [m.index for m in option_mentions(text, count)] == [index]


def test_bare_ordinals_only_at_the_start_of_a_sentence():
    assert bare_ordinals("Es 3. La tercera lee `::2` mal. La primera opción no.") == ["La tercera"]
    assert bare_ordinals("Se queda con la primera fila.") == []


def test_the_example_course_has_no_warnings():
    assert load_course(EXAMPLE).warnings == []


@pytest.mark.parametrize("options", [
    ["`[1]`", "All of the above"], ["x", "Todas las anteriores"], ["x", "Ninguna de las anteriores"],
    ["x", "Both A and B"], ["x", "A y B"], ["x", "A, B y C"], ["x", "Ambas, 1 y 2"], ["x", "Las opciones 1 y 2"],
    ["Less than 10", "10-100", "More than 100"], ["Menos de 10", "Entre 10 y 100", "Más de 100"]])
def test_order_dependent_options(options):
    assert order_dependent(options)


@pytest.mark.parametrize("options", [
    ["`[1, 2]`", "`[3]`"], ["Python copies a and b too", "x"], ["Ambas listas cambian", "Solo a cambia"],
    # Bare numbers are answers in his course (two counts), and a range inside the text is not an ordered list.
    ["3 y 3", "2 y 3", "1 y 3"], ["3 siempre, de 0 a 9", "Entre 2 y 4 con `stratify`"],
    ["Nothing; `b` is a copy.", "It gets the 1 too, because both names refer to the same list."]])
def test_options_that_do_not_depend_on_order(options):
    assert not order_dependent(options)


@pytest.mark.parametrize("text,found", [
    ("The option 2 is right", "option 2"), ("La opción b.", "opción b"), ("Option B shows it", "Option B"),
    ("Es la segunda opción", "segunda opción"), ("the first option", "first option"),
    ("Es la respuesta (c)", "respuesta (c)"), ("La opción A es la buena", "opción A"),
    ("La respuesta a la pregunta es sí", ""), ("La opción a elegir es otra", ""), ("Assignment never copies.", ""),
    ("`option 2` is code", "")])
def test_names_position(text, found):
    assert names_position(text) == found


def test_baton_learn_check_prints_warnings_and_still_passes(course_copy, monkeypatch, tmp_path, capsys):  # noqa: F811
    monkeypatch.setenv("BATON_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.delenv("BATON_LEARNING_DIR", raising=False)
    edit(course_copy, QUIZ_FILE, "      - Python raises an error.\n",
         "      - Python raises an error.\n      - All of the above.\n")
    assert main(["learn", "check", str(course_copy)]) == 0
    out = capsys.readouterr().out
    assert f"{QUIZ_FILE}:" in out and ": warning: quiz question 'alias-append'" in out
    assert "ok (2 subjects, 1 topics, 2 parts, 1 warning(s))" in out
