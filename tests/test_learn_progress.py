"""LE-04: checks graded in the page, the topic quiz and study progress (docs/learning.md).

Content comes from docs/learning-example only (copies in tmp_path when a test edits
it); progress goes to each test's own data folder."""

from __future__ import annotations

import html
import json
import os
import re
import sqlite3
from pathlib import Path

import pytest

from baton import db
from baton.learn_progress import ProgressStore, grade, parse_choice
from baton.learning import load_course
from learn_places import places
from test_learn_pages import EN, ES, EXAMPLE, PART1, PART2, SUBJECT, TOPIC, TOPIC_DIR, course_copy, edit, main_of, make_client  # noqa: F401

CHECK1 = "what-a-list-stores"      # single, answer 2, in part 1
CHECK2 = "which-are-copies"        # multi, answer [2, 3], in part 2
EXPLAIN1 = "Each number is an object of its own"
EXPLAIN2 = "build a new list"
QUIZ_EXPLAIN = ("Assignment never copies", "The copy is shallow")


def token(client) -> str:
    return re.search(r'<meta name="huo-csrf" content="([^"]+)"', client.get("/learn").text).group(1)


def send_check(client, qid: str, chosen, csrf: str | None = None, **headers):
    """Answer a check with ``chosen`` YAML indices, sent as the places the page drew them at (LE-18)."""
    csrf = token(client) if csrf is None else csrf
    return client.post(f"{TOPIC}/check/{qid}", json={"chosen": places(client, qid, chosen)},
                       headers={"X-Baton-CSRF": csrf, **headers})


def data_dir(client) -> Path:
    return client.app.state.ctx.settings.data_dir


def store(client) -> ProgressStore:
    return ProgressStore(data_dir(client))


# --- grading --------------------------------------------------------------------------

def test_grading_rules():
    topic = load_course(EXAMPLE).subjects[0].topics[0]
    single, multi = topic.parts[0].checks[0], topic.parts[1].checks[0]
    assert parse_choice(single, ["2"]) == [2] and grade(single, [2]) and not grade(single, [1])
    assert parse_choice(multi, [3, "2", 3]) == [2, 3] and grade(multi, [3, 2])
    assert not grade(multi, [2]) and not grade(multi, [1, 2, 3])
    for bad in ([], [0], [4], ["x"], [True], None, [1, 2]):
        with pytest.raises(ValueError):
            parse_choice(single, bad)
    with pytest.raises(ValueError):
        parse_choice(multi, [])


# --- checks in a part -------------------------------------------------------------------

def test_the_page_has_no_answer_and_no_explanation_before_an_answer(tmp_path):
    client = make_client(tmp_path)
    for url, explain in ((PART1, EXPLAIN1), (PART2, EXPLAIN2)):
        page = client.get(url).text
        body = main_of(page)
        assert explain not in page
        assert EN["learn_check_answer"] not in body and EN["learn_check_right"] not in body
        assert "data-answer" not in page and "is-answer" not in body
    part1, part2 = main_of(client.get(PART1).text), main_of(client.get(PART2).text)
    assert f'action="{TOPIC}/check/{CHECK1}" data-learn-check' in part1
    assert part1.count('type="radio"') == 3 and part2.count('type="checkbox"') == 3
    assert f'<button type="submit">{EN["learn_check_submit"]}</button>' in part1


def test_a_check_is_graded_on_the_server_and_shows_the_explanation(tmp_path):
    client = make_client(tmp_path)
    r = send_check(client, CHECK1, [2])
    assert r.status_code == 200 and r.json()["correct"] is True
    graded = r.json()["html"]
    assert graded.startswith(f'<section class="learn-check is-graded is-right" id="check-{CHECK1}"')
    assert EXPLAIN1 in graded and EN["learn_check_right"] in graded
    assert f'href="{PART1}#check-{CHECK1}" data-learn-again>{EN["learn_check_again"]}</a>' in graded
    # The right option and his own are named in words, not only by colour.
    right = graded[graded.index('<li class="is-answer is-chosen">'):]
    assert EN["learn_check_answer"] in right[:right.index("</li>")]
    # The explanation's glossary terms come with it, for their popovers.
    wrong = send_check(client, CHECK1, [1]).json()
    assert wrong["correct"] is False and EN["learn_check_wrong"] in wrong["html"]
    assert '<li class="is-chosen is-wrong">' in wrong["html"]
    assert "reference" in wrong["terms"]["terms"]
    # Multi: all the right options and nothing else.
    assert send_check(client, CHECK2, [3, 2]).json()["correct"] is True
    assert send_check(client, CHECK2, [2]).json()["correct"] is False
    rows = store(client).export()["answers"]
    assert [(a["question"], a["chosen"], a["correct"], a["attempt"]) for a in rows] == [
        (CHECK1, [2], True, None), (CHECK1, [1], False, None), (CHECK2, [2, 3], True, None),
        (CHECK2, [2], False, None)]


def test_bad_answers_are_refused_and_nothing_is_stored(tmp_path):
    client = make_client(tmp_path)
    for chosen in ([], [9], [1, 2], ["a"], None):
        r = send_check(client, CHECK1, chosen)
        assert r.status_code == 400 and r.json()["error"] == EN["learn_check_choose"]
    assert send_check(client, "no-such-check", [1]).status_code == 404
    assert send_check(client, "alias-append", [2]).status_code == 404       # a quiz question is not a check
    assert store(client).export()["answers"] == []


def test_without_scripts_the_form_answers_with_the_part_and_the_graded_check(tmp_path):
    client = make_client(tmp_path)
    r = client.post(f"{TOPIC}/check/{CHECK1}", data={"csrf": token(client), "choice": places(client, CHECK1, "1")},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"{PART1}?checked={CHECK1}#check-{CHECK1}"
    page = main_of(client.get(r.headers["location"]).text)
    assert EXPLAIN1 in page and EN["learn_check_wrong"] in page
    # Try again: the plain part has the form again and no explanation.
    assert EXPLAIN1 not in client.get(PART1).text
    # The multi check sends several fields with the same name.
    r = client.post(f"{TOPIC}/check/{CHECK2}", data={"csrf": token(client), "choice": places(client, CHECK2, ["2", "3"])},
                    follow_redirects=False)
    assert EN["learn_check_right"] in client.get(r.headers["location"]).text
    # Nothing chosen: back to the form, nothing stored.
    r = client.post(f"{TOPIC}/check/{CHECK2}", data={"csrf": token(client)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"{PART2}#check-{CHECK2}"
    assert len(store(client).export()["answers"]) == 2


# --- the same checks as the rest of Baton --------------------------------------------------

def _posts(client, csrf: str) -> dict:
    return {
        "check": lambda **h: client.post(f"{TOPIC}/check/{CHECK1}", data={"csrf": csrf, "choice": "2"},
                                         headers=h, follow_redirects=False),
        "check-json": lambda **h: client.post(f"{TOPIC}/check/{CHECK1}", json={"chosen": [2]},
                                              headers={"X-Baton-CSRF": csrf, **h}, follow_redirects=False),
        "mark": lambda **h: client.post(f"{TOPIC}/mark", data={"csrf": csrf, "kind": "part",
                                                              "item": "01-what-a-list-holds"},
                                        headers=h, follow_redirects=False),
        "quiz-start": lambda **h: client.post(f"{TOPIC}/quiz/start", data={"csrf": csrf}, headers=h,
                                              follow_redirects=False),
        "quiz-answer": lambda **h: client.post(f"{TOPIC}/quiz/answer", data={"csrf": csrf, "attempt": "1",
                                                                            "question": "alias-append",
                                                                            "choice": "2"},
                                               headers=h, follow_redirects=False),
    }


@pytest.mark.parametrize("name", ["check", "check-json", "mark", "quiz-start", "quiz-answer"])
def test_every_change_needs_the_form_token_and_the_same_origin(tmp_path, name):
    client = make_client(tmp_path)
    good = token(client)
    if name == "quiz-answer":
        store(client).start_quiz("01-python-basics", "01-lists", ["alias-append", "shallow-nested"])
    before = store(client).export() | {"exported_at": None}
    assert _posts(client, "wrong")[name]().status_code == 403
    assert _posts(client, "")[name]().status_code == 403
    assert _posts(client, good)[name](origin="https://evil.example").status_code == 403
    assert store(client).export() | {"exported_at": None} == before
    # Behind Tailscale Serve the browser's Origin matches X-Forwarded-Host.
    r = _posts(client, good)[name](origin="https://pc.tail.ts.net", **{"x-forwarded-host": "pc.tail.ts.net"})
    assert r.status_code in (200, 303), r.status_code


# --- marks and progress ------------------------------------------------------------------------

def mark(client, kind: str, item: str, done: str = "1"):
    return client.post(f"{TOPIC}/mark", data={"csrf": token(client), "kind": kind, "item": item, "done": done},
                       follow_redirects=False)


def test_a_part_is_marked_read_at_its_stop_and_can_be_unmarked(tmp_path):
    client = make_client(tmp_path, lang="es")
    stop = main_of(client.get(PART1).text)
    stop = stop[stop.index('class="learn-stop"'):]
    # LE-14: the stop's "Yes, next part" is this form with go=next (tests/test_learn_reading.py).
    assert f'action="{TOPIC}/mark"' in stop and f'<button type="submit">{ES["learn_stop_yes"]}</button>' in stop
    r = mark(client, "part", "01-what-a-list-holds")
    assert r.status_code == 303 and r.headers["location"] == f"{PART1}#learn-stop"
    page = main_of(client.get(PART1).text)
    assert ES["learn_read_on"].split("%")[0] in page and ES["learn_mark_unread"] in page
    topic = html.unescape(main_of(client.get(TOPIC).text))
    assert ES["learn_read_n"] % (1, 2) in topic and f'<span class="learn-read-tag">{ES["learn_read"]}</span>' in topic
    mark(client, "part", "01-what-a-list-holds", "0")
    assert ES["learn_mark_unread"] not in main_of(client.get(PART1).text)
    # Only things the topic has can be marked.
    for kind, item in (("part", "nope"), ("exercise", "nope"), ("reading-check", "x"), ("quiz", "quiz")):
        assert mark(client, kind, item).status_code == 404


def test_reading_check_and_exercises_are_marked_done(tmp_path):
    client = make_client(tmp_path)
    r = mark(client, "reading-check", "reading-check")
    assert r.headers["location"] == f"{TOPIC}/phase/reading-check#reading-check"
    assert EN["learn_mark_undone"] in client.get(f"{TOPIC}/phase/reading-check").text
    r = mark(client, "exercise", "01-shopping-list")
    assert r.headers["location"] == f"{TOPIC}/phase/exercises#01-shopping-list"
    topic = html.unescape(main_of(client.get(TOPIC).text))
    assert EN["learn_done_n"] % (1, 1) in topic and EN["learn_done"] in topic


def test_continue_is_the_next_unfinished_step_and_progress_shows_per_subject_and_topic(tmp_path):
    client = make_client(tmp_path)
    home = main_of(client.get("/learn").text)
    assert f'<a class="learn-continue" href="{PART1}">{EN["learn_start"]}</a>' in home
    assert '<span class="learn-ring-n">0%</span>' in home        # nothing studied
    mark(client, "part", "01-what-a-list-holds")
    home = main_of(client.get("/learn").text)
    card = home[home.index('class="learn-continue-card"'):home.index("</section>")]
    assert f'<a class="learn-continue" href="{PART2}">{EN["learn_continue"]}</a>' in card
    assert "Copies" in card and EN["learn_home_continue"] in card
    assert EN["learn_part_n_of"] % (2, 2) in card
    # The four phases: theory half read, the rest empty (in words for screen readers).
    assert EN["learn_phase_progress"] % ("Theory", 1, 2) in card and 'style="width: 50.0%"' in card
    # LE-13: a part read is seen, not demonstrated: the ring stays at 0 with half the parts seen.
    assert '<span class="learn-ring-n">0%</span>' in home and EN["learn_ring_label"] % (0, 50) in home
    assert EN["learn_topic_line"] % (0, 50) in main_of(client.get(SUBJECT).text)
    topic = main_of(client.get(TOPIC).text)
    assert f'<a class="btn" href="{PART2}">{EN["learn_continue"]}</a>' in topic
    # Reading in another order: continue takes the first step still open.
    mark(client, "part", "02-copies")
    mark(client, "exercise", "01-shopping-list")
    home = main_of(client.get("/learn").text)
    assert f'class="learn-continue" href="{TOPIC}/phase/reading-check"' in home
    assert EN["learn_in_phase"] % ("Reading check", 2) in home
    mark(client, "reading-check", "reading-check")
    assert f'class="learn-continue" href="{TOPIC}/phase/quiz"' in main_of(client.get("/learn").text)


def test_soft_gates_say_what_is_missing_and_never_block(tmp_path):
    client = make_client(tmp_path)
    quiz = client.get(f"{TOPIC}/phase/quiz")
    assert quiz.status_code == 200
    gate = main_of(quiz.text)
    gate = gate[gate.index('class="learn-missing"'):gate.index("</p>", gate.index('class="learn-missing"'))]
    assert EN["learn_missing"] in gate
    for url in (PART1, PART2, f"{TOPIC}/phase/reading-check", f"{TOPIC}/phase/exercises#01-shopping-list"):
        assert f'href="{url}"' in gate
    assert "/quiz/start" in quiz.text                     # it can still be taken
    assert 'class="learn-missing"' not in main_of(client.get(PART1).text)     # nothing before part 1
    part2 = main_of(client.get(PART2).text)
    assert 'class="learn-missing"' in part2 and f'href="{PART1}"' in part2
    mark(client, "part", "01-what-a-list-holds")
    assert 'class="learn-missing"' not in main_of(client.get(PART2).text)


# --- the topic quiz ------------------------------------------------------------------------------

def quiz_post(client, path: str, **fields):
    """A quiz POST; ``choice`` is in YAML indices and goes as the places the page drew them at (LE-18)."""
    if "choice" in fields and "question" in fields:
        fields["choice"] = places(client, fields["question"], fields["choice"])
    return client.post(f"{TOPIC}/quiz/{path}", data={"csrf": token(client), **fields}, follow_redirects=False)


def test_the_quiz_one_question_at_a_time_then_the_score_and_what_to_review(tmp_path):
    client = make_client(tmp_path)
    start = main_of(client.get(f"{TOPIC}/phase/quiz").text)
    assert f'<button type="submit">{EN["learn_quiz_start"]}</button>' in start
    r = quiz_post(client, "start")
    assert r.status_code == 303 and r.headers["location"] == f"{TOPIC}/phase/quiz?attempt=1"
    page = main_of(client.get(r.headers["location"]).text)
    assert EN["learn_quiz_question"] % (1, 2) in page
    assert 'data-question="alias-append"' in page and 'data-question="shallow-nested"' not in page
    assert not any(text in page for text in QUIZ_EXPLAIN)
    assert '<input type="hidden" name="attempt" value="1">' in page
    # A miss: the explanation, then the next question.
    r = quiz_post(client, "answer", attempt="1", question="alias-append", choice="1")
    assert r.headers["location"] == f"{TOPIC}/phase/quiz?attempt=1&after=alias-append#check-alias-append"
    page = main_of(client.get(r.headers["location"]).text)
    assert QUIZ_EXPLAIN[0] in page and EN["learn_check_wrong"] in page
    assert f'href="{TOPIC}/phase/quiz?attempt=1" data-learn-next>{EN["learn_quiz_next"]}</a>' in page
    # Answering it again (Back, resend) changes nothing.
    quiz_post(client, "answer", attempt="1", question="alias-append", choice="2")
    page = main_of(client.get(f"{TOPIC}/phase/quiz?attempt=1").text)
    assert EN["learn_quiz_question"] % (2, 2) in page and 'data-question="shallow-nested"' in page
    r = quiz_post(client, "answer", attempt="1", question="shallow-nested", choice="2")
    page = main_of(client.get(r.headers["location"]).text)
    assert EN["learn_check_right"] in page and EN["learn_quiz_see_score"] in page
    score = html.unescape(main_of(client.get(f"{TOPIC}/phase/quiz?attempt=1").text))
    assert EN["learn_quiz_score"] % (1, 2) in score
    misses = score[score.index('class="learn-misses"'):score.index("</ol>", score.index('class="learn-misses"'))]
    assert "<code>b = a</code>" in misses and "shallow" not in misses
    assert f'<a href="{PART1}">{EN["learn_quiz_review_part"] % "What a list holds"}</a>' in misses
    assert 'href="/learn/library/glossary/reference" data-term="reference"' in misses
    assert 'data-term="mutable"' in misses
    assert 'id="learn-terms"' in score                   # the popovers for those terms
    # The start page lists the attempt with its date and score.
    start = main_of(client.get(f"{TOPIC}/phase/quiz").text)
    assert EN["learn_quiz_again"] in start and EN["learn_quiz_score"] % (1, 2) in start
    data = store(client).export()
    assert [(a["score"], a["total"], a["questions"]) for a in data["quiz_attempts"]] == [
        (1, 2, ["alias-append", "shallow-nested"])]
    assert [(a["question"], a["correct"], a["attempt"]) for a in data["answers"]] == [
        ("alias-append", False, 1), ("shallow-nested", True, 1)]
    assert data["quiz_attempts"][0]["finished_at"] and data["quiz_attempts"][0]["started_at"]
    # The quiz unit is done; the topic page shows the best score.
    assert EN["learn_quiz_best"] % (1, 2) in main_of(client.get(TOPIC).text)


def test_an_open_attempt_is_where_the_quiz_page_resumes(tmp_path):
    client = make_client(tmp_path)
    quiz_post(client, "start")
    quiz_post(client, "answer", attempt="1", question="alias-append", choice="2")
    page = main_of(client.get(f"{TOPIC}/phase/quiz").text)
    assert EN["learn_quiz_question"] % (2, 2) in page
    # Another topic's attempt id, a wrong question or no choice: no answer stored.
    assert quiz_post(client, "answer", attempt="99", question="shallow-nested", choice="1").status_code == 404
    quiz_post(client, "answer", attempt="1", question="nope", choice="1")
    quiz_post(client, "answer", attempt="1", question="shallow-nested")
    assert len(store(client).export()["answers"]) == 1


# --- ids that change -------------------------------------------------------------------------------

def test_progress_survives_edits_and_ids_that_disappear_are_ignored(tmp_path, course_copy):  # noqa: F811
    client = make_client(tmp_path, course_copy)
    for part in ("01-what-a-list-holds", "02-copies"):
        mark(client, "part", part)
    send_check(client, CHECK2, [2, 3])
    quiz_post(client, "start")
    quiz_post(client, "answer", attempt="1", question="alias-append", choice="2")
    # Edit the text: progress stays.
    edit(course_copy, f"{TOPIC_DIR}/02-copies.md", "title: Copies", "title: Copies of lists")
    os.utime(course_copy / TOPIC_DIR / "02-copies.md")
    client.app.state.ctx.learning._checked = 0
    assert EN["learn_read_n"] % (2, 2) in html.unescape(main_of(client.get(TOPIC).text))
    # Remove part 2 and the second quiz question: they are skipped, not errors.
    edit(course_copy, f"{TOPIC_DIR}/topic.yml", "  - 02-copies.md\n", "")
    (course_copy / TOPIC_DIR / "02-copies.md").unlink()
    quiz = course_copy / TOPIC_DIR / "quiz.yml"
    quiz.write_text(quiz.read_text(encoding="utf-8").split("\n  - id: shallow-nested")[0] + "\n", encoding="utf-8")
    client.app.state.ctx.learning._checked = 0
    assert load_course(course_copy).problems == []
    for url in ("/learn", SUBJECT, TOPIC, PART1, f"{TOPIC}/phase/quiz"):
        assert client.get(url).status_code == 200, url
    topic = html.unescape(main_of(client.get(TOPIC).text))
    assert EN["learn_read_n"] % (1, 1) in topic
    # The open attempt had only the removed question left: it is finished with what remains.
    score = html.unescape(main_of(client.get(f"{TOPIC}/phase/quiz?attempt=1").text))
    assert EN["learn_quiz_score"] % (1, 1) in score
    # The export still has every stored row (it is his data).
    data = store(client).export()
    assert {m["item"] for m in data["marks"]} == {"01-what-a-list-holds", "02-copies"}
    assert {a["question"] for a in data["answers"]} == {CHECK2, "alias-append"}


# --- export, storage ---------------------------------------------------------------------------------

def test_progress_exports_as_json_from_the_page(tmp_path):
    client = make_client(tmp_path)
    assert f'href="/learn/progress.json" download>{EN["learn_export"]}</a>' in client.get("/learn").text
    mark(client, "part", "01-what-a-list-holds")
    send_check(client, CHECK1, [2])
    r = client.get("/learn/progress.json")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert re.fullmatch(r'attachment; filename="learn-progress-\d{4}-\d\d-\d\d\.json"', r.headers["content-disposition"])
    data = r.json()
    assert data["format"] == "baton-learn-progress"
    assert data["marks"][0] | {"done_at": None} == {"subject": "01-python-basics", "topic": "01-lists",
                                                     "kind": "part", "item": "01-what-a-list-holds", "done_at": None}
    assert re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", data["marks"][0]["done_at"])
    assert data["answers"][0]["chosen"] == [2] and data["answers"][0]["correct"] is True
    off = tmp_path / "off"
    off.mkdir()
    assert make_client(off, None).get("/learn/progress.json").status_code == 404


def _files(root: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*")}


def test_progress_never_touches_the_content_folder(tmp_path, course_copy):  # noqa: F811
    before = _files(course_copy)
    client = make_client(tmp_path, course_copy)
    mark(client, "part", "01-what-a-list-holds")
    send_check(client, CHECK1, [2])
    quiz_post(client, "start")
    quiz_post(client, "answer", attempt="1", question="alias-append", choice="2")
    client.get("/learn/progress.json")
    assert _files(course_copy) == before
    assert (data_dir(client) / db.DB_NAME).is_file()


def test_an_older_database_gets_the_new_tables(tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    with sqlite3.connect(old / db.DB_NAME) as conn:
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO meta VALUES ('kept', 'yes')")
    progress = ProgressStore(old)
    progress.set_mark("s", "t", "part", "p")
    assert db.meta_value(old, "kept") == "yes"
    assert list(progress.snapshot().marks) == [("s", "t", "part", "p")]
    with pytest.raises(ValueError):
        progress.set_mark("s", "t", "quiz", "q")


def test_new_strings_exist_in_both_languages():
    keys = [k for k in EN if k.startswith(("learn_check_", "learn_mark_", "learn_quiz_", "learn_read",
                                           "learn_done", "learn_missing", "learn_steps", "learn_export"))]
    assert len(keys) >= 25
    for key in keys:
        assert ES[key] and ES[key] != "" and EN[key].count("%s") == ES[key].count("%s"), key


def test_json_answers_are_never_cached(tmp_path):
    client = make_client(tmp_path)
    assert send_check(client, CHECK1, [2]).headers["cache-control"] == "no-store"
    assert json.loads(client.get("/learn/progress.json").text)["answers"]
