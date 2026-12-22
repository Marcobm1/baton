"""LE-20: today's session, a few questions with an end (docs/learning.md#todays-session-le-20-2026-12-22).

Content comes from docs/learning-example only (copies in tmp_path when a test needs
more questions). Time comes from ``ctx.learn_clock``."""

from __future__ import annotations

import html
import json
import re
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from baton import db
from baton.learn_progress import ProgressStore, continue_unit, course_progress
from baton.learn_review import questions
from baton.learn_session import BEHIND, REVIEWS, SIZE, Item, SessionStore, answer_section, pick
from baton.learning import load_course
from learn_places import places
from test_learn_pages import EN, ES, EXAMPLE, PART1, PART2, TOPIC, TOPIC_DIR, course_copy, edit, main_of  # noqa: F401
from test_learn_progress import CHECK1, CHECK2, EXPLAIN1, EXPLAIN2, mark, send_check, store, token
from test_learn_review import SUBJECT_ID, TOPIC_ID, _reload, card, client_at, course, due, reviews

URL = "/learn/session"
TITLES = {"theory": "Theory", "reading-check": "Reading check", "exercises": "Exercises", "quiz": "Quiz"}


def more_checks(root, part: str, prefix: str, count: int, topic: str = TOPIC_DIR) -> None:
    """``count`` more checks (answer 1) at the end of a part, each closing a section of its own."""
    path = root / topic / f"{part}.md"
    text = path.read_text(encoding="utf-8")
    for n in range(1, count + 1):
        text += (f"\n## Section {prefix}{n}\n\nSome text about {prefix}{n}.\n\n```check\nid: {prefix}-{n}\ntype: single\n"
                 f"prompt: Question {prefix} {n}?\noptions:\n  - Right {n}\n  - Wrong {n}\nanswer: 1\n"
                 f"explain: Because {prefix} {n}.\n```\n")
    path.write_text(text, encoding="utf-8")


def second_topic(root) -> None:
    """A second active topic in the same subject, with two checks and nothing else."""
    folder = root / "subjects" / SUBJECT_ID / "02-loops"
    folder.mkdir()
    (folder / "topic.yml").write_text("title: Loops\nsummary: Loops.\nstatus: active\nparts:\n  - 01-for.md\n", encoding="utf-8")
    (folder / "01-for.md").write_text("---\ntitle: For\nsummary: Loops.\nminutes: 10\n---\n", encoding="utf-8")
    edit(root, f"subjects/{SUBJECT_ID}/subject.yml", "  - 01-lists", "  - 01-lists\n  - 02-loops")
    more_checks(root, "01-for", "loop", 2, f"subjects/{SUBJECT_ID}/02-loops")


def sessions(client) -> SessionStore:
    ctx = client.app.state.ctx
    return SessionStore(ctx.settings.data_dir, clock=ctx.learn_clock, zone=ctx.notifier.preferences.quiet_zone)


def next_items(client) -> list[Item]:
    snap = store(client).snapshot()
    found = continue_unit(course(client), snap, course_progress(course(client), snap, TITLES))
    return pick(course(client), snap, reviews(client).queue(course(client)), found[0] if found else None)


def start(client):
    return client.post(f"{URL}/start", data={"csrf": token(client)}, follow_redirects=False)


def answer(client, n: int, session: int = 1, **fields):
    """One answer; ``choice`` is in YAML indices, sent as the places the page draws them at (LE-18)."""
    if "choice" in fields:
        item = sessions(client).get(session).items[n]
        fields["choice"] = places(client, item.item, fields["choice"])
    return client.post(f"{URL}/answer", data={"csrf": token(client), "session": session, "n": n, **fields},
                       follow_redirects=False)


def page(client, url: str = URL) -> str:
    return html.unescape(main_of(client.get(url).text))


# --- what it asks ----------------------------------------------------------------------------

def test_with_nothing_studied_it_asks_the_checks_in_order_and_never_a_quiz_question(tmp_path):
    client, _ = client_at(tmp_path)
    assert [(i.item, i.why) for i in next_items(client)] == [(CHECK1, "new"), (CHECK2, "new")]


def test_reviews_come_first_with_a_place_for_a_term_and_new_checks_fill_it(tmp_path, course_copy):  # noqa: F811
    more_checks(course_copy, "02-copies", "extra", 6)
    client, clock = client_at(tmp_path, 1, course_copy)
    for name in ("extra-1", "extra-2", "extra-3"):
        send_check(client, name, [2])
    send_check(client, CHECK1, [1])                     # names the term "reference"
    clock.set(2)
    assert len(due(client)) == 5
    items = next_items(client)
    assert len(items) == SIZE
    assert [i.why for i in items] == ["review"] * REVIEWS + ["new"] * (SIZE - REVIEWS)
    assert [i.kind for i in items[:REVIEWS]] == ["question", "question", "term"]
    assert [i.item for i in items[REVIEWS:]] == [CHECK2, "extra-4"]


def test_far_behind_it_takes_one_more_review_and_still_leaves_something_new(tmp_path, course_copy):  # noqa: F811
    more_checks(course_copy, "02-copies", "extra", BEHIND + 3)
    client, clock = client_at(tmp_path, 1, course_copy)
    for n in range(1, BEHIND + 2):
        send_check(client, f"extra-{n}", [2])
    clock.set(2)
    assert len(due(client)) == BEHIND + 1
    assert [i.why for i in next_items(client)] == ["review"] * (REVIEWS + 1) + ["new"]


def test_with_nothing_new_left_it_is_all_review_and_with_nothing_at_all_it_is_empty(tmp_path, course_copy):  # noqa: F811
    more_checks(course_copy, "02-copies", "extra", 5)
    client, clock = client_at(tmp_path, 1, course_copy)
    for name in ("extra-1", "extra-2", "extra-3", "extra-4", "extra-5"):
        send_check(client, name, [2])
    send_check(client, CHECK1, [2])
    send_check(client, CHECK2, [2, 3])
    assert next_items(client) == []
    clock.set(2)
    assert [i.why for i in next_items(client)] == ["review"] * SIZE


def test_new_checks_start_where_continue_is_and_skip_what_cannot_start(tmp_path, course_copy):  # noqa: F811
    second_topic(course_copy)
    client, _ = client_at(tmp_path, 1, course_copy)
    assert [i.item for i in next_items(client)] == [CHECK1, CHECK2, "loop-1", "loop-2"]
    # He is on the second topic: its questions come first, the earlier topic's after.
    store(client).record_answer(SUBJECT_ID, "02-loops", "loop-1", [1], True)
    assert [i.item for i in next_items(client)] == ["loop-2", CHECK1, CHECK2]
    edit(course_copy, f"{TOPIC_DIR}/topic.yml", "status: active", "status: planned")
    assert [i.item for i in pick(load_course(course_copy), store(client).snapshot(),
                                 reviews(client).queue(course(client)), None)] == ["loop-2"]


# --- one session, start to end ------------------------------------------------------------------

def test_a_session_from_the_home_to_its_end(tmp_path):
    client, clock = client_at(tmp_path)
    home = page(client, "/learn")
    assert EN["learn_session"] in home and EN["learn_session_size"] % (2, 2) in home
    assert EN["learn_session_new"] % (2, "Lists: names, objects and copies") in home
    assert home.index("learn-session-card") < home.index("learn-continue-card")
    # Looking at it starts nothing.
    assert EN["learn_session_size"] % (2, 2) in page(client) and sessions(client).get(1) is None

    assert start(client).headers["location"] == f"{URL}?s=1"
    first = page(client)
    assert EN["learn_quiz_question"] % (1, 2) in first and EN["learn_session_before"] in first
    assert "where are the three numbers?" in first and EN["learn_session_unknown"] in first
    assert EXPLAIN1 not in first and "is-answer" not in first          # no answer before his attempt
    assert first.index(EN["learn_check_submit"]) < first.index('name="unknown"')     # Enter checks the answer

    shown = answer(client, 0, choice="1")
    assert shown.headers["location"] == f"{URL}?s=1&after=0"
    graded = page(client, shown.headers["location"])
    assert EN["learn_check_wrong"] in graded and EXPLAIN1 in graded and EN["learn_review_tomorrow"] in graded
    assert f'href="{PART1}#s-the-mechanism"' in graded and "The mechanism" in graded and EN["learn_next"] in graded
    assert EN["learn_session_at"] % (2, 2) in page(client, "/learn")

    graded = page(client, answer(client, 1, choice=["2", "3"]).headers["location"])
    assert EN["learn_check_right"] in graded and EXPLAIN2 in graded and EN["learn_session_see"] in graded
    assert EN["learn_review_tomorrow"] not in graded

    end = page(client, f"{URL}?s=1")
    assert EN["learn_session_done"] in end and EN["learn_session_score"] % (1, 2) in end
    assert EN["learn_session_day"] in end and EN["learn_session_back"] in end
    assert "where are the three numbers?" in end and "a list of its own" not in end
    assert EN["learn_session_more"] not in end                           # nothing else to ask today
    home = page(client, "/learn")
    assert EN["learn_session_score"] % (1, 2) in home and EN["learn_session_size"] % (2, 2) not in home

    # What it stored: the answers of the part, and the miss back tomorrow.
    snap = store(client).snapshot()
    assert snap.last[(SUBJECT_ID, TOPIC_ID, CHECK1)].correct is False
    assert snap.last[(SUBJECT_ID, TOPIC_ID, CHECK2)].chosen == [2, 3]
    assert card(client, CHECK1).due == "2026-12-02" and card(client, CHECK2) is None
    clock.set(2)
    assert [(i.item, i.why) for i in next_items(client)] == [(CHECK1, "review"), ("reference", "review")]


def test_i_do_not_know_is_a_miss_without_a_guess(tmp_path):
    client, clock = client_at(tmp_path)
    start(client)
    graded = page(client, answer(client, 0, unknown="1").headers["location"])
    assert EN["learn_session_answer"] in graded and EXPLAIN1 in graded and EN["learn_check_wrong"] not in graded
    assert EN["learn_check_yours"] not in graded and "is-open" in graded
    kept = store(client).snapshot().last[(SUBJECT_ID, TOPIC_ID, CHECK1)]
    assert (kept.chosen, kept.correct) == ([], False) and card(client, CHECK1).box == 0
    # In a review too: the card goes back to box 0.
    clock.set(2)
    start(client)
    answer(client, 0, session=2, unknown="1")
    assert card(client, CHECK1).due == "2026-12-03" and reviews(client).last_review(
        "question", SUBJECT_ID, TOPIC_ID, CHECK1) == ([], False)


def test_reviews_and_terms_in_a_session_move_their_cards(tmp_path):
    client, clock = client_at(tmp_path)
    send_check(client, CHECK1, [1])
    send_check(client, CHECK2, [2, 3])
    clock.set(2)
    assert EN["learn_session_due"] % 2 in page(client, "/learn")
    start(client)
    assert EN["learn_review"] in page(client)
    graded = page(client, answer(client, 0, choice="2").headers["location"])
    assert EN["learn_review_in_days"] % 3 in graded and "s-the-mechanism" not in graded
    term = page(client)
    assert EN["learn_review_recall"] in term and f'action="{URL}/answer"' in term
    assert answer(client, 1, knew="0").headers["location"] == f"{URL}?s=1"
    end = page(client)
    assert EN["learn_session_score"] % (1, 2) in end and "/learn/library/glossary/reference" in end
    assert card(client, CHECK1).box == 1 and card(client, "reference", "term").due == "2026-12-03"
    # A review never counts as an answer of the topic (LE-09).
    assert store(client).snapshot().last[(SUBJECT_ID, TOPIC_ID, CHECK1)].correct is False


def test_only_the_first_answer_counts_and_bad_ones_change_nothing(tmp_path):
    client, _ = client_at(tmp_path)
    start(client)
    answer(client, 0, choice="2")
    answer(client, 0, choice="1")
    answer(client, 0, unknown="1")
    assert sessions(client).get(1).items[0].chosen == [2] and card(client, CHECK1) is None
    assert len(store(client).export()["answers"]) == 1
    assert answer(client, 1).headers["location"] == f"{URL}?s=1"              # nothing chosen: the question again
    assert answer(client, 1, choice="9").headers["location"] == f"{URL}?s=1"
    assert not sessions(client).get(1).items[1].answered
    for fields in ({"session": 7, "n": 0}, {"session": 1, "n": 9}, {"session": "x", "n": 0}, {"session": 1, "n": "-1"}):
        assert client.post(f"{URL}/answer", data={"csrf": token(client), "unknown": "1", **fields}).status_code == 404
    for bad in ("?s=9", "?s=x", "?after=1", "?s=1&after=99", "?s=1&after=x"):
        assert client.get(URL + bad).status_code == 200, bad


def test_two_presses_start_one_session_and_two_submits_store_one_answer(tmp_path):
    client, _ = client_at(tmp_path)
    where, items = sessions(client), next_items(client)
    with ThreadPoolExecutor(4) as pool:
        ids = {s.id for s in pool.map(lambda _: where.start(course(client), items), range(4))}
        kept = list(pool.map(lambda n: where.answer(course(client), 1, 0, [n % 3 + 1], False), range(4)))
    assert ids == {1} and sorted(kept) == [False, False, False, True]


# --- days -------------------------------------------------------------------------------------------

def test_a_missed_day_costs_nothing_and_an_open_session_ends_across_midnight(tmp_path):
    client, clock = client_at(tmp_path, 7)              # 7 December 2026, a Monday
    start(client)
    clock.set(7, 23, 58)
    answer(client, 0, choice="2")
    clock.set(8, 0, 5)
    # The page he had open goes on; the home offers a new one, with what is left.
    assert EN["learn_quiz_question"] % (2, 2) in page(client, f"{URL}?s=1")
    assert EN["learn_session_size_one"] in page(client, "/learn")
    answer(client, 1, choice=["2", "3"])
    assert sessions(client).get(1).finished and sessions(client).get(1).day == "2026-12-07"
    clock.set(10)
    home = page(client, "/learn")
    assert "learn-session-card" not in home             # all answered, nothing due: no card, no reproach
    assert [day.isoformat() for day, done in sessions(client).week() if done] == ["2026-12-07"]
    clock.set(14)
    assert not any(done for _, done in sessions(client).week())
    assert sessions(client).week()[0][0] == date(2026, 12, 14)


def test_a_session_does_not_move_continue(tmp_path, course_copy):  # noqa: F811
    second_topic(course_copy)
    client, clock = client_at(tmp_path, 1, course_copy)
    mark(client, "part", "01-what-a-list-holds")
    clock.set(1, 11)
    start(client)
    assert [i.item for i in sessions(client).get(1).items] == [CHECK1, CHECK2, "loop-1", "loop-2"]
    for n in range(4):
        answer(client, n, unknown="1")
    assert f'<a class="learn-continue" href="{PART2}">' in page(client, "/learn")
    assert "Lists" in page(client, "/learn").split('class="learn-continue-card"')[1].split("</section>")[0]


def test_what_leaves_the_content_is_skipped(tmp_path, course_copy):  # noqa: F811
    client, _ = client_at(tmp_path, 1, course_copy)
    start(client)
    edit(course_copy, f"{TOPIC_DIR}/01-what-a-list-holds.md", f"id: {CHECK1}", "id: another-question")
    _reload(client)
    shown = page(client)
    assert EN["learn_quiz_question"] % (1, 1) in shown and "a list of its own" in shown
    assert answer(client, 0, unknown="1").headers["location"] == f"{URL}?s=1"
    assert not sessions(client).get(1).items[0].answered
    answer(client, 1, unknown="1")
    assert sessions(client).get(1).finished and EN["learn_session_score"] % (0, 1) in page(client, f"{URL}?s=1")


# --- where the answer is ----------------------------------------------------------------------------

def test_each_check_knows_its_section_and_the_page_has_that_id(tmp_path, course_copy):  # noqa: F811
    more_checks(course_copy, "01-what-a-list-holds", "extra", 2)
    client, _ = client_at(tmp_path, 1, course_copy)
    found = questions(course(client))

    def section(qid):
        where = found[(SUBJECT_ID, TOPIC_ID, qid)]
        return answer_section(course(client), where.topic, where.part, where.question)

    assert section(CHECK1).url == f"{PART1}#s-the-mechanism" and section("extra-2").title == "Section extra2"
    assert 1 <= section("extra-2").minutes < section(CHECK1).minutes < 15      # its share of the part's 15
    part = client.get(PART1).text
    for qid in (CHECK1, "extra-1", "extra-2"):
        assert f'<h2 id="{section(qid).url.split("#")[1]}"' in part, qid
    # No heading above it: the part itself, and no minutes when the part gives none.
    assert (section(CHECK2).url, section(CHECK2).minutes) == (PART2, None)
    assert "learn-check" not in "".join(map(str, course(client)._derived["check_sections"].values()))


# --- the rest of the site ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["start", "answer"])
def test_every_post_needs_the_form_token_and_the_same_origin(tmp_path, path):
    client, _ = client_at(tmp_path)
    csrf = token(client)
    fields = {"session": 1, "n": 0, "unknown": "1"}
    assert client.post(f"{URL}/{path}", data={**fields, "csrf": "wrong"}).status_code == 403
    assert client.post(f"{URL}/{path}", data=fields).status_code == 403
    assert client.post(f"{URL}/{path}", data={**fields, "csrf": csrf},
                       headers={"Origin": "https://evil.example"}).status_code == 403
    assert sessions(client).get(1) is None


def test_the_page_in_spanish_and_the_time_it_counts(tmp_path):
    client, _ = client_at(tmp_path, lang="es")
    assert 'data-learn-study' not in client.get(URL).text       # the start page is not study
    start(client)
    body = page(client)
    assert 'data-learn-study="/learn/study-time"' in body
    for key in ("learn_session_before", "learn_session_unknown"):
        assert ES[key] in body, key
    assert ES["learn_quiz_question"] % (1, 2) in body
    answer(client, 0, unknown="1")
    assert ES["learn_session_answer"] in page(client, f"{URL}?after=0")


def test_sessions_are_in_the_export(tmp_path):
    client, _ = client_at(tmp_path)
    start(client)
    answer(client, 0, choice="1")
    data = json.loads(client.get("/learn/progress.json").text)
    kept = data["sessions"][0]
    assert (kept["day"], kept["finished_at"], len(kept["items"])) == ("2026-12-01", None, 2)
    assert kept["items"][0]["chosen"] == [1] and kept["items"][0]["at"].startswith("2026-12-01T")
    assert data["answers"][0]["session"] == 1


def test_off_and_reserved(tmp_path):
    client, _ = client_at(tmp_path, folder=None)
    assert client.get(URL).status_code == 404 and "learn-session" not in client.get("/").text
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    edit(root, "course.yml", "- 02-statistics", "- session")
    (root / "subjects" / "02-statistics").rename(root / "subjects" / "session")
    assert any("'session' is a name the Learn pages use" in str(p) for p in load_course(root).problems)


def test_an_older_database_gets_the_table_and_the_column(tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    with sqlite3.connect(old / db.DB_NAME) as conn:
        conn.execute("CREATE TABLE learn_answers (id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL, "
                     "topic TEXT NOT NULL, question TEXT NOT NULL, chosen TEXT NOT NULL, correct INTEGER NOT NULL, "
                     "answered_at REAL NOT NULL, attempt INTEGER)")
        conn.execute("INSERT INTO learn_answers(subject, topic, question, chosen, correct, answered_at) "
                     "VALUES ('s', 't', 'q', '[1]', 1, 5.0)")
    snap = ProgressStore(old).snapshot()
    assert snap.last[("s", "t", "q")].correct and snap.activity == {("s", "t"): 5.0}
    assert SessionStore(old).week() and SessionStore(old).get(1) is None


def test_session_strings_exist_in_both_languages():
    keys = [k for k in EN if k.startswith("learn_session")]
    assert len(keys) >= 20
    for key in keys:
        assert ES[key] and EN[key].count("%s") == ES[key].count("%s"), key
    assert not re.search(r"streak|racha", " ".join(EN[k] + ES[k] for k in keys), re.I)
