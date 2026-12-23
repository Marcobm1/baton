"""LE-09: the review queue, spaced repetition in Leitner boxes (docs/learning.md#review-queue-le-09-2026-12-13).

Content comes from docs/learning-example only (copies in tmp_path when a test edits
it). Time comes from ``ctx.learn_clock``, which the tests move; "today" is a day in
the time zone saved with the notification settings."""

from __future__ import annotations

import html
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from baton import db
from baton.learn_review import INTERVALS, LEARNED, ReviewStore, question_terms, questions
from baton.learning import load_course
from baton.notify_preferences import NotificationPreferences
from learn_places import places
from test_learn_pages import EN, ES, EXAMPLE, PART1, TOPIC, TOPIC_DIR, course_copy, edit, main_of, make_client  # noqa: F401
from test_learn_progress import CHECK1, CHECK2, EXPLAIN1, quiz_post, send_check, store, token

SUBJECT_ID, TOPIC_ID = "01-python-basics", "01-lists"
MADRID = ZoneInfo("Europe/Madrid")


def at(day: int | date, hour: int = 10, minute: int = 0, zone: ZoneInfo = MADRID) -> float:
    """A moment on ``day`` (a date, or a day of December 2026), in ``zone`` (his time zone by default)."""
    day = day if isinstance(day, date) else date(2026, 12, day)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone).timestamp()


class Clock:
    def __init__(self, now: float):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def set(self, day: int | date, hour: int = 10, minute: int = 0) -> None:
        self.now = at(day, hour, minute)


def client_at(tmp_path: Path, day: int = 1, folder: Path = EXAMPLE, lang: str = "en"):
    client = make_client(tmp_path, folder, lang)
    clock = Clock(at(day))
    client.app.state.ctx.learn_clock = clock
    return client, clock


def reviews(client) -> ReviewStore:
    ctx = client.app.state.ctx
    return ReviewStore(ctx.settings.data_dir, clock=ctx.learn_clock, zone=ctx.notifier.preferences.quiet_zone)


def course(client):
    return client.app.state.ctx.learning.get()


def due(client) -> list[str]:
    queue = reviews(client).queue(course(client))
    return ([f"question:{d.card.item}" for d in queue.questions] + [f"term:{d.card.item}" for d in queue.terms])


def due_questions(client) -> list[str]:
    return [item for item in due(client) if item.startswith("question:")]


def card(client, item: str, kind: str = "question"):
    where = ("", "") if kind == "term" else (SUBJECT_ID, TOPIC_ID)
    return reviews(client).card(kind, *where, item)


def review(client, question: str, choice: str):
    return client.post("/learn/review/question", follow_redirects=False,
                       data={"csrf": token(client), "subject": SUBJECT_ID, "topic": TOPIC_ID, "question": question,
                             "choice": places(client, question, choice)})


def review_term(client, term: str, knew: bool):
    return client.post("/learn/review/term", data={"csrf": token(client), "term": term, "knew": "1" if knew else "0"},
                       follow_redirects=False)


# --- what a question names ------------------------------------------------------------------

def test_a_question_names_its_quiz_terms_and_the_terms_in_its_text():
    found = questions(load_course(EXAMPLE))
    example = load_course(EXAMPLE)
    check = found[(SUBJECT_ID, TOPIC_ID, CHECK1)]
    assert not check.in_quiz and check.part.id == "01-what-a-list-holds"
    assert question_terms(example, check.question) == ["reference"]        # [[reference]] in an option
    quiz = found[(SUBJECT_ID, TOPIC_ID, "alias-append")]
    assert quiz.in_quiz and quiz.part.id == "01-what-a-list-holds"
    assert question_terms(example, quiz.question) == ["reference", "mutable"]
    assert question_terms(example, found[(SUBJECT_ID, TOPIC_ID, CHECK2)].question) == []


# --- LE-11: the terms of a check ------------------------------------------------------------

def name_terms(folder: Path) -> None:
    """Give the second part's check, which has no ``[[id]]`` in its text, a ``terms`` list."""
    edit(folder, f"{TOPIC_DIR}/02-copies.md", "answer: [2, 3]", "answer: [2, 3]\nterms: [shallow-copy, mutable]")


def test_a_missed_check_brings_the_terms_it_names(tmp_path, course_copy):  # noqa: F811
    name_terms(course_copy)
    client, clock = client_at(tmp_path, folder=course_copy)
    found = questions(course(client))[(SUBJECT_ID, TOPIC_ID, CHECK2)]
    assert question_terms(course(client), found.question) == ["shallow-copy", "mutable"]
    send_check(client, CHECK2, [2, 3])                      # right: nothing to review
    clock.set(2)
    assert due(client) == []
    send_check(client, CHECK2, [1])
    clock.set(3)
    assert due(client)[0] == f"question:{CHECK2}"
    assert set(due(client)[1:]) == {"term:shallow-copy", "term:mutable"}


def test_terms_given_to_a_check_he_already_missed_leave_its_card_where_it_was(tmp_path, course_copy):  # noqa: F811
    client, clock = client_at(tmp_path, folder=course_copy)
    send_check(client, CHECK2, [1])
    clock.set(2)
    review(client, CHECK2, ["2", "3"])                      # right: one box on, back on the 5th
    before = card(client, CHECK2)
    assert (before.box, before.due) == (1, "2026-12-05") and due(client) == []
    name_terms(course_copy)
    client.app.state.ctx.learning.check_every = 0           # read the changed file now
    assert set(due(client)) == {"term:shallow-copy", "term:mutable"}
    after = card(client, CHECK2)
    assert (after.box, after.due) == (1, "2026-12-05")


# --- the boxes ------------------------------------------------------------------------------

def test_a_miss_comes_back_after_longer_and_longer_waits_then_leaves_the_queue(tmp_path):
    client, clock = client_at(tmp_path)
    assert due(client) == []
    send_check(client, CHECK1, [1])                 # a miss in the part, on 1 December
    assert due(client) == []                        # not today: tomorrow
    assert card(client, CHECK1).due == "2026-12-02" and card(client, "reference", "term").due == "2026-12-02"
    day = date(2026, 12, 2)
    for box in range(LEARNED):
        clock.set(day - timedelta(days=1), 23, 59)
        assert f"question:{CHECK1}" not in due(client), box
        clock.set(day, 0, 1)                        # due from his midnight
        assert due(client)[0] == f"question:{CHECK1}", box
        assert review(client, CHECK1, "2").status_code == 303
        assert card(client, CHECK1).box == box + 1
        if box + 1 < LEARNED:
            day += timedelta(days=INTERVALS[box + 1])
            assert card(client, CHECK1).due == day.isoformat()
    assert card(client, CHECK1).learned and card(client, CHECK1).due == ""
    clock.now += 400 * 86400
    assert f"question:{CHECK1}" not in due(client)
    # The intervals, read from the stored days: LE-09's, then 90 and 180 (LE-23).
    rows = reviews(client).export()["review_log"]
    days = [datetime.fromisoformat(r["reviewed_at"]).astimezone(MADRID).date() for r in rows if r["item"] == CHECK1]
    assert [(b - a).days for a, b in zip(days, days[1:], strict=False)] == [3, 7, 16, 35, 90, 180]


def test_a_card_that_left_when_35_days_was_the_last_box_waits_in_the_90_day_one(tmp_path):
    """LE-23: until then a card right in the 35-day box was stored as box 5 with no day."""
    client, clock = client_at(tmp_path)
    send_check(client, CHECK1, [1])
    due(client)
    data = client.app.state.ctx.settings.data_dir
    with db.connect(data) as conn:
        conn.execute("UPDATE learn_reviews SET box = 5, due = '', reviewed_at = ?", (at(1, 23, 30),))
    clock.set(20)
    assert due(client) == []
    kept = card(client, CHECK1)
    assert kept.box == 5 and not kept.learned and kept.due == "2027-03-01"       # 1 December + 90 days
    clock.set(date(2027, 3, 1))
    assert set(due(client)) == {f"question:{CHECK1}", "term:reference"}
    review(client, CHECK1, "2")
    assert card(client, CHECK1).due == "2027-08-28"                              # + 180


def test_a_miss_in_a_review_sends_it_and_its_terms_back_to_one_day(tmp_path):
    client, clock = client_at(tmp_path)
    send_check(client, CHECK1, [1])
    clock.set(2)
    review(client, CHECK1, "2")                      # right: box 1, back in 3 days
    review_term(client, "reference", True)
    assert card(client, CHECK1).due == card(client, "reference", "term").due == "2026-12-05"
    clock.set(5)
    review(client, CHECK1, "1")                      # wrong
    assert card(client, CHECK1).box == 0 and card(client, CHECK1).due == "2026-12-06"
    term = card(client, "reference", "term")
    assert term.box == 0 and term.due == "2026-12-05"     # already due: it stays in today's review
    assert due(client) == ["term:reference"]
    review_term(client, "reference", True)
    assert card(client, "reference", "term").due == "2026-12-08"
    clock.set(6)
    assert due(client) == [f"question:{CHECK1}"]


def test_terms_are_marked_by_him_and_move_on_their_own(tmp_path):
    client, clock = client_at(tmp_path)
    quiz_post(client, "start")
    quiz_post(client, "answer", attempt="1", question="alias-append", choice="1")       # names reference, mutable
    clock.set(2)
    assert due(client) == ["question:alias-append", "term:reference", "term:mutable"]
    review_term(client, "reference", True)
    review_term(client, "mutable", False)
    assert card(client, "reference", "term").due == "2026-12-05"
    assert card(client, "mutable", "term").box == 0 and card(client, "mutable", "term").due == "2026-12-03"
    assert due(client) == ["question:alias-append"]


def test_only_a_review_moves_a_card_on_and_a_later_miss_anywhere_resets_it(tmp_path):
    client, clock = client_at(tmp_path)
    send_check(client, CHECK1, [1])
    send_check(client, CHECK1, [2])                  # "Try again", right: still due tomorrow
    assert card(client, CHECK1).box == 0 and card(client, CHECK1).due == "2026-12-02"
    clock.set(2)
    review(client, CHECK1, "2")
    assert card(client, CHECK1).box == 1
    clock.set(3)
    send_check(client, CHECK1, [3])                  # missed again in the part
    assert card(client, CHECK1).box == 0 and card(client, CHECK1).due == "2026-12-04"


def test_a_card_not_due_is_not_reviewed_and_nothing_is_stored(tmp_path):
    client, clock = client_at(tmp_path)
    send_check(client, CHECK1, [1])
    r = review(client, CHECK1, "2")                  # due tomorrow, not today
    assert r.status_code == 303 and r.headers["location"] == "/learn/review"
    assert review_term(client, "reference", True).status_code == 303
    assert reviews(client).export()["review_log"] == []
    assert card(client, CHECK1).box == 0
    clock.set(2)
    review(client, CHECK1, "2")
    review(client, CHECK1, "2")                      # a second submit (Back): no longer due
    assert card(client, CHECK1).box == 1 and len(reviews(client).export()["review_log"]) == 1
    # Bad values: 404 for what does not exist, nothing stored for a bad choice.
    assert review(client, "no-such", "1").status_code == 404
    assert review_term(client, "no-such", True).status_code == 404
    clock.set(5)
    assert review(client, CHECK1, "9").headers["location"] == "/learn/review"
    assert len(reviews(client).export()["review_log"]) == 1


def test_misses_from_before_the_queue_existed_come_in(tmp_path):
    client, _ = client_at(tmp_path, day=3)
    store(client).record_answer(SUBJECT_ID, TOPIC_ID, CHECK2, [1], False, at=at(1))
    store(client).record_answer(SUBJECT_ID, TOPIC_ID, "gone-question", [1], False, at=at(1))
    assert due(client) == [f"question:{CHECK2}"]      # due on the 2nd, so overdue today; the unknown id is skipped
    assert card(client, "gone-question") is None


# --- his time zone ----------------------------------------------------------------------------

def test_today_is_a_day_in_his_time_zone(tmp_path):
    client, clock = client_at(tmp_path)
    # 23:30 in Madrid on 1 December is 22:30 UTC the same day but already the 2nd in Tokyo.
    clock.now = at(1, 23, 30)
    send_check(client, CHECK1, [1])
    assert card(client, CHECK1).due == "2026-12-02"
    clock.now = at(2, 0, 30)                          # his midnight has passed
    assert f"question:{CHECK1}" in due(client)
    # With Tokyo saved as his zone, the same miss would be on the 2nd: due on the 3rd.
    other = tmp_path / "tokyo"
    other.mkdir()
    client2, clock2 = client_at(other)
    client2.app.state.ctx.notifier.set_preferences(NotificationPreferences(quiet_zone="Asia/Tokyo"))
    clock2.now = at(1, 23, 30)
    send_check(client2, CHECK1, [1])
    assert card(client2, CHECK1).due == "2026-12-03"
    clock2.now = at(2, 15, 0)                        # 23:00 on the 2nd in Tokyo
    assert due(client2) == []
    clock2.now = at(3, 0, 30, ZoneInfo("Asia/Tokyo"))
    assert f"question:{CHECK1}" in due(client2)


# --- the content changes ------------------------------------------------------------------------

def _reload(client) -> None:
    client.app.state.ctx.learning._checked = 0


def test_a_changed_question_starts_again_and_a_removed_one_is_dropped_quietly(tmp_path, course_copy):  # noqa: F811
    client, clock = client_at(tmp_path, folder=course_copy)
    send_check(client, CHECK1, [1])
    quiz_post(client, "start")
    quiz_post(client, "answer", attempt="1", question="shallow-nested", choice="1")
    clock.set(2)
    review(client, CHECK1, "2")
    review(client, "shallow-nested", "2")
    assert card(client, CHECK1).box == card(client, "shallow-nested").box == 1
    clock.set(3)
    part = f"{TOPIC_DIR}/01-what-a-list-holds.md"
    # The explanation changes: nothing happens (he is not asked it).
    edit(course_copy, part, "Each number is an object of its own", "Every number is an object of its own")
    os.utime(course_copy / part)
    _reload(client)
    assert card(client, CHECK1).box == 1 and due_questions(client) == []
    # The prompt changes: it starts again, due today (he has not seen this version).
    edit(course_copy, part, "where are the three numbers?", "where do the three numbers live?")
    os.utime(course_copy / part)
    _reload(client)
    assert due_questions(client) == [f"question:{CHECK1}"]
    assert card(client, CHECK1).box == 0 and card(client, CHECK1).due == "2026-12-03"
    # The answer changes (options swapped): it starts again as well.
    review(client, CHECK1, "2")
    assert card(client, CHECK1).box == 1
    edit(course_copy, part, "answer: 2\nexplain: >-\n  The list holds", "answer: 3\nexplain: >-\n  The list holds")
    os.utime(course_copy / part)
    _reload(client)
    assert load_course(course_copy).problems == []
    assert card(client, CHECK1).box == 1          # not yet synced
    assert due_questions(client) == [f"question:{CHECK1}"] and card(client, CHECK1).box == 0
    # A quiz question removed from the content: not shown, not counted, no error, its row kept.
    quiz = course_copy / TOPIC_DIR / "quiz.yml"
    kept = quiz.read_text(encoding="utf-8")
    quiz.write_text(kept.split("\n  - id: shallow-nested")[0] + "\n", encoding="utf-8")
    _reload(client)
    clock.set(30)
    assert "question:shallow-nested" not in due_questions(client)
    for url in ("/learn", "/learn/review", "/learn/review?after=01-python-basics/01-lists/shallow-nested"):
        assert client.get(url).status_code == 200, url
    assert card(client, "shallow-nested").box == 1
    # It comes back unchanged: it resumes where it was.
    quiz.write_text(kept, encoding="utf-8")
    _reload(client)
    assert "question:shallow-nested" in due_questions(client) and card(client, "shallow-nested").box == 1


def test_a_term_whose_names_or_definition_changed_starts_again(tmp_path, course_copy):  # noqa: F811
    client, clock = client_at(tmp_path, folder=course_copy)
    send_check(client, CHECK1, [1])
    clock.set(2)
    review_term(client, "reference", True)
    clock.set(3)
    glossary = "library/glossary.yml"
    edit(course_copy, glossary, "  en: reference\n", "  en: object reference\n")
    _reload(client)
    assert "term:reference" in due(client) and card(client, "reference", "term").box == 0


# --- the pages ----------------------------------------------------------------------------------

def test_learn_shows_the_number_due_once_something_is_in_the_queue(tmp_path):
    client, clock = client_at(tmp_path)
    home = html.unescape(main_of(client.get("/learn").text))
    assert 'class="learn-review-card is-quiet" href="/learn/review"' in home and EN["learn_review_none"] in home
    page = main_of(client.get("/learn/review").text)
    assert EN["learn_review_none"] in page and EN["learn_review_how"] in page
    send_check(client, CHECK1, [1])
    home = html.unescape(main_of(client.get("/learn").text))
    assert 'class="learn-review-card is-quiet" href="/learn/review"' in home
    assert EN["learn_review_none"] in home and EN["learn_review_next_on"] % ("2026-12-02", 2) in home
    clock.set(2)
    home = html.unescape(main_of(client.get("/learn").text))
    assert 'class="learn-review-card" href="/learn/review"' in home
    assert EN["learn_review_due"] % 2 in home and EN["learn_review_left"] % (1, 1) in home


def test_the_review_page_questions_first_then_terms_as_cards(tmp_path):
    client, clock = client_at(tmp_path)
    send_check(client, CHECK1, [1])
    clock.set(2)
    page = main_of(client.get("/learn/review").text)
    # A question, as a form: no answer and no explanation before he answers.
    assert 'action="/learn/review/question"' in page and EXPLAIN1 not in page
    assert "is-answer" not in page and "data-answer" not in page and "data-learn-check" not in page
    assert html.unescape("Lists: names, objects and copies · What a list holds") in html.unescape(page)
    assert 'name="question" value="what-a-list-stores"' in page
    r = review(client, CHECK1, "1")
    assert r.headers["location"] == f"/learn/review?after={SUBJECT_ID}%2F{TOPIC_ID}%2F{CHECK1}#check-{CHECK1}"
    graded = html.unescape(main_of(client.get(r.headers["location"]).text))
    assert EXPLAIN1 in graded and EN["learn_check_wrong"] in graded and EN["learn_review_tomorrow"] in graded
    assert f'href="{PART1}"' in graded                           # read the part again
    assert 'href="/learn/review" data-learn-next' in graded
    # Today's question is done (it comes back tomorrow); the term card is next.
    page = main_of(client.get("/learn/review").text)
    assert 'class="learn-card-front" id="term-reference-front" lang="es">referencia<' in page
    back = page[page.index("<details"):page.index("</details>")]
    assert '<p class="learn-card-en" lang="en">reference</p>' in back and "address of an object" in back
    assert 'name="knew" value="1"' in back and 'name="knew" value="0"' in back
    assert review_term(client, "reference", False).headers["location"] == "/learn/review"
    assert EN["learn_review_none"] in main_of(client.get("/learn/review").text)


def test_a_right_review_says_when_it_comes_back(tmp_path):
    client, clock = client_at(tmp_path)
    send_check(client, CHECK2, [1])
    clock.set(2)
    r = review(client, CHECK2, ["2", "3"])
    graded = html.unescape(main_of(client.get(r.headers["location"]).text))
    assert EN["learn_check_right"] in graded and EN["learn_review_in_days"] % 3 in graded


def test_the_page_in_spanish(tmp_path):
    client, clock = client_at(tmp_path, lang="es")
    send_check(client, CHECK1, [1])
    clock.set(2)
    review(client, CHECK1, "2")
    page = html.unescape(main_of(client.get("/learn/review").text))
    for key in ("learn_review", "learn_review_term", "learn_review_recall", "learn_review_show",
                "learn_review_knew", "learn_review_missed"):
        assert ES[key] in page, key
    assert ES["learn_review_due"] % 1 in html.unescape(main_of(client.get("/learn").text))


def test_every_review_post_needs_the_form_token_and_the_same_origin(tmp_path):
    client, clock = client_at(tmp_path)
    send_check(client, CHECK1, [1])
    clock.set(2)
    fields = {"subject": SUBJECT_ID, "topic": TOPIC_ID, "question": CHECK1, "choice": "2"}
    for path, data in (("/learn/review/question", fields), ("/learn/review/term", {"term": "reference", "knew": "1"})):
        assert client.post(path, data={**data, "csrf": "wrong"}, follow_redirects=False).status_code == 403
        r = client.post(path, data={**data, "csrf": token(client)}, headers={"Origin": "https://evil.example"},
                        follow_redirects=False)
        assert r.status_code == 403
    assert reviews(client).export()["review_log"] == []


def test_a_review_leaves_study_progress_alone_and_is_in_the_export(tmp_path):
    client, clock = client_at(tmp_path)
    send_check(client, CHECK1, [1])
    before = store(client).export()["answers"]
    clock.set(2)
    review(client, CHECK1, "2")
    review_term(client, "reference", True)
    assert store(client).export()["answers"] == before          # learn_answers is study only
    data = client.get("/learn/progress.json").json()
    assert {(r["kind"], r["item"], r["box"]) for r in data["reviews"]} == {("question", CHECK1, 1),
                                                                         ("term", "reference", 1)}
    assert [(r["kind"], r["item"], r["chosen"], r["correct"]) for r in data["review_log"]] == [
        ("question", CHECK1, [2], True), ("term", "reference", None, True)]


def test_review_routes_answer_404_when_learn_is_off(tmp_path):
    client = make_client(tmp_path, None)
    assert client.get("/learn/review").status_code == 404


def test_an_older_database_gets_the_review_tables(tmp_path):
    import sqlite3
    old = tmp_path / "old"
    old.mkdir()
    with sqlite3.connect(old / db.DB_NAME) as conn:
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    assert ReviewStore(old).export() == {"reviews": [], "review_log": []}


def test_review_strings_exist_in_both_languages():
    keys = [k for k in EN if k.startswith("learn_review")]
    assert len(keys) >= 14
    for key in keys:
        assert ES[key] and EN[key].count("%s") == ES[key].count("%s"), key
        assert not re.search(r"[\U0001F300-\U0001FAFF]", EN[key] + ES[key]), key     # no emoji

