"""LE-13: seen and demonstrated (docs/learn-redesign.md, "Progress: seen and demonstrated").

The rule is tested on its pure functions first, then on docs/learning-example through
the pages that show it: home, the subject page and the reading outline."""

from __future__ import annotations

import html
import re

import pytest

from baton import learn_mastery
from baton.learn_correct import Submissions
from baton.learn_mastery import (TopicEvidence, corrected_keys, quiz_passed, subject_score, topic_evidence,
                                 topic_score)
from baton.learning import load_course
from test_learn_pages import EN, ES, EXAMPLE, PART1, SUBJECT, TOPIC, TOPIC_DIR, course_copy, edit, main_of, make_client  # noqa: F401
from test_learn_progress import data_dir, store
from test_learn_review import client_at

S, T = "01-python-basics", "01-lists"
EXERCISE = "01-shopping-list"
CHECK1, CHECK2 = "what-a-list-stores", "which-are-copies"
FULL = dict(parts=2, checks=2, reading_check=True, exercises=1, quiz=True)


def done(**more) -> TopicEvidence:
    """A topic with all four phases, everything demonstrated, then ``more`` on top."""
    base = dict(FULL, parts_read=2, checks_right=2, reading_check_corrected=True, exercises_corrected=1,
                quiz_best=(2, 2))
    return TopicEvidence(**{**base, **more})


# --- the rule, as pure functions ---------------------------------------------------------------

def test_a_topic_is_100_points_theory_40_and_20_for_each_other_phase():
    empty = topic_score(TopicEvidence(**FULL))
    assert (empty.demonstrated, empty.seen) == (0, 0)
    assert empty.weights == {"theory": 40, "reading-check": 20, "exercises": 20, "quiz": 20}
    assert topic_score(done()).demonstrated == 100
    # Theory by the share of its check questions right: 1 of 2 is 20 of its 40.
    assert topic_score(TopicEvidence(**FULL, checks_right=1)).demonstrated == 20
    assert topic_score(TopicEvidence(**FULL, reading_check_corrected=True)).demonstrated == 20
    assert topic_score(TopicEvidence(**FULL, exercises_corrected=1)).demonstrated == 20
    assert topic_score(TopicEvidence(**FULL, quiz_best=(2, 2))).demonstrated == 20


def test_a_topic_with_no_exercise_gives_its_points_to_the_others_in_proportion():
    score = topic_score(done(exercises=0, exercises_corrected=0))
    assert score.shares["exercises"] is None
    assert score.weights == {"theory": 50, "reading-check": 25, "exercises": 0, "quiz": 25}
    assert score.demonstrated == 100
    # Only the theory demonstrated: 40 of the 80 points left, so half.
    assert topic_score(TopicEvidence(**dict(FULL, exercises=0), checks_right=2)).demonstrated == 50


def test_a_topic_with_no_quiz_gives_its_points_to_the_others_in_proportion():
    score = topic_score(done(quiz=False, quiz_best=None))
    assert score.weights == {"theory": 50, "reading-check": 25, "exercises": 25, "quiz": 0}
    assert score.demonstrated == 100
    assert topic_score(TopicEvidence(**dict(FULL, quiz=False), reading_check_corrected=True)).demonstrated == 25


def test_theory_with_no_check_question_has_nothing_to_demonstrate_and_a_bare_topic_is_zero():
    score = topic_score(TopicEvidence(parts=2, parts_read=2, reading_check=True, reading_check_corrected=True))
    assert score.shares["theory"] is None and score.demonstrated == 100 and score.seen == 100
    nothing = topic_score(TopicEvidence(parts=3, parts_read=1))
    assert nothing.demonstrated == 0 and round(nothing.seen, 2) == 33.33


@pytest.mark.parametrize("best, passed", [((79, 100), False), ((80, 100), True), ((4, 5), True), ((3, 4), False),
                                          ((0, 0), False), (None, False)])
def test_the_quiz_counts_from_80_percent(best, passed):
    assert quiz_passed(best) is passed
    assert topic_score(TopicEvidence(quiz=True, quiz_best=best)).demonstrated == (100 if passed else 0)


def test_quiz_at_79_and_at_80_percent_in_a_full_topic():
    assert topic_score(done(quiz_best=(79, 100))).demonstrated == 80
    assert topic_score(done(quiz_best=(80, 100))).demonstrated == 100


def test_a_subject_with_only_planned_topics_is_zero():
    score = subject_score([None, None])
    assert (score.demonstrated, score.seen, score.with_content, score.topics) == (0, 0, 0, 2)
    assert subject_score([]).demonstrated == 0
    assert subject_score([None], count_planned=False).demonstrated == 0


def test_a_subject_is_the_mean_of_its_topics_counting_planned_ones_as_zero(monkeypatch):
    half = topic_score(TopicEvidence(**FULL, checks_right=2, reading_check_corrected=True,
                                     exercises_corrected=1, parts_read=1))           # 80 demonstrated, 50 seen
    score = subject_score([half, None, topic_score(done())])
    assert (score.demonstrated, score.seen, score.with_content, score.topics) == (60, 50, 2, 3)
    assert subject_score([half, None, topic_score(done())], count_planned=False).demonstrated == 90
    # One named constant decides it, read when the function runs (Marco may change it).
    assert learn_mastery.COUNT_PLANNED_TOPICS is True
    monkeypatch.setattr(learn_mastery, "COUNT_PLANNED_TOPICS", False)
    assert subject_score([half, None]).demonstrated == 80 and subject_score([half, None]).seen == 50


def test_shown_rounds_down_so_100_means_everything():
    assert [learn_mastery.shown(v) for v in (0, 19.999, 66.6667, 99.9, 100)] == [0, 19, 66, 99, 100]


# --- from the stored rows ------------------------------------------------------------------------

def _evidence(client):
    topic = load_course(EXAMPLE).subjects[0].topics[0]
    subs = Submissions(data_dir(client)).all()
    return topic_evidence(topic, store(client).snapshot(), corrected_keys(subs))


def test_a_corrected_reading_check_counts_and_one_waiting_does_not(tmp_path):
    client = make_client(tmp_path)
    subs = Submissions(data_dir(client))
    first = subs.add(S, T, "reading-check", "reading-check", "my answer")
    found = _evidence(client)
    assert found.reading_check and not found.reading_check_corrected
    assert topic_score(found).demonstrated == 0
    # Marked as done by hand is not a correction either.
    store(client).set_mark(S, T, "reading-check", "reading-check")
    assert not _evidence(client).reading_check_corrected
    subs.corrected(first.id, "**Partial** ...", "Claude Code")
    found = _evidence(client)
    assert found.reading_check_corrected and topic_score(found).demonstrated == 20
    # An exercise: the same, by the share of exercises with a correction.
    ex = subs.add(S, T, "exercise", EXERCISE, "", code="print(1)")
    subs.corrected(ex.id, "ok", "Claude Code")
    assert topic_score(_evidence(client)).demonstrated == 40


def test_checks_count_by_their_latest_answer_and_the_quiz_by_its_best_finished_attempt(tmp_path):
    client = make_client(tmp_path)
    progress = store(client)
    progress.record_answer(S, T, CHECK1, [2], True, at=1000)
    progress.record_answer(S, T, CHECK1, [1], False, at=2000)       # then wrong: it no longer counts
    progress.record_answer(S, T, CHECK2, [2, 3], True, at=3000)
    found = _evidence(client)
    assert (found.checks, found.checks_right) == (2, 1)
    quiz = [q.id for q in load_course(EXAMPLE).subjects[0].topics[0].quiz]
    attempt = progress.start_quiz(S, T, quiz)
    for qid in quiz:
        attempt = progress.answer_quiz(attempt, qid, [1], qid == quiz[0], set(quiz))
    assert _evidence(client).quiz_best == (1, 2)
    attempt = progress.start_quiz(S, T, quiz)
    for qid in quiz:
        attempt = progress.answer_quiz(attempt, qid, [1], True, set(quiz))
    progress.start_quiz(S, T, quiz)                                    # an open attempt changes nothing
    found = _evidence(client)
    assert found.quiz_best == (2, 2)
    assert topic_score(found).demonstrated == 20 + 20                  # half the theory, the quiz


# --- on the pages ------------------------------------------------------------------------------------

def _ring_label(page: str) -> str:
    return html.unescape(re.search(r'class="learn-ring[^"]*"[^>]*role="img" aria-label="([^"]+)"', page).group(1))


def test_home_ring_is_demonstrated_and_names_both_numbers(tmp_path):
    client = make_client(tmp_path, EXAMPLE, "es")
    progress = store(client)
    progress.set_mark(S, T, "part", "01-what-a-list-holds")
    progress.record_answer(S, T, CHECK1, [2], True)
    home = main_of(client.get("/learn").text)
    assert '<span class="learn-ring-n">20 %</span>' in home
    assert _ring_label(home) == ES["learn_ring_label"] % (20, 50)
    assert 'class="learn-ring-seen"' in home and 'class="learn-ring-arc"' in home
    card = home[home.index('<li class="learn-subject">'):]
    assert ES["learn_topics_content"] % (1, 1) in card
    assert '<li class="learn-topic-seg" title="Lists: names, objects and copies"><span style="width: 20.0%">' in card


def test_subject_page_has_the_ring_legend_goal_what_counts_and_the_path(tmp_path):
    client, clock = client_at(tmp_path, day=14, lang="es")
    progress = store(client)
    progress.set_mark(S, T, "part", "01-what-a-list-holds")
    progress.record_answer(S, T, CHECK1, [2], True)
    progress.record_answer(S, T, CHECK2, [1], False, at=clock.now)    # a miss: due for review tomorrow
    Submissions(data_dir(client)).add(S, T, "reading-check", "reading-check", "waiting")
    assert "learn-path-due" not in main_of(client.get(SUBJECT).text)
    clock.now += 24 * 3600
    body = html.unescape(main_of(client.get(SUBJECT).text))
    # The 112 px ring, its word, and both numbers in its name.
    assert 'class="learn-ring is-big" style="width: 112px; height: 112px"' in body
    assert _ring_label(body) == ES["learn_ring_label"] % (20, 50)
    assert f'<span class="learn-ring-word">{ES["learn_mastery_word"]}</span>' in body
    legend = body[body.index('<ul class="learn-legend">'):body.index("</ul>")]
    assert ES["learn_legend_demonstrated"] in legend and ES["learn_legend_seen"] in legend
    assert '<span class="learn-legend-n">20 %</span>' in legend and '<span class="learn-legend-n">50 %</span>' in legend
    assert ES["learn_topics_content"] % (1, 1) in legend
    assert ES["learn_what_counts"] in body and ES["learn_what_counts_planned"] in body
    assert ES["learn_counts_demonstrated"] in body and ES["learn_counts_seen"] in body
    # The path: the current topic is a card with its four phases, each a link (nothing is locked).
    current = body[body.index('<li class="learn-path-item is-current" aria-current="step">'):]
    current = current[:current.index('class="learn-path-due"')]
    assert ES["learn_topic_line"] % (20, 50) in current
    assert current.count('<li class="learn-path-phase') == 4
    for href in (PART1, f"{TOPIC}/phase/reading-check", f"{TOPIC}/phase/exercises", f"{TOPIC}/phase/quiz"):
        assert f'<a href="{href}">' in current
    assert ES["learn_read_n"] % (1, 2) + " · " + ES["learn_checks_right"] % (1, 2) in current
    assert ES["learn_rc_waiting"] in current and ES["learn_corrected_n"] % (0, 1) in current
    assert ES["learn_quiz_not_taken"] + " · " + ES["learn_quiz_counts"] in current
    assert '<span class="learn-path-bar" aria-hidden="true"><span style="width: 50.0%"></span></span>' in current
    assert f'<a class="learn-path-due" href="/learn/review">{ES["learn_due_one"]}</a>' in body
    assert body.index("learn-mastery") < body.index("learn-goal") < body.index("learn-counts") < body.index("learn-path")


def test_a_phase_the_topic_lacks_is_dashed_on_the_path_and_a_full_one_is_filled(tmp_path, course_copy):  # noqa: F811
    edit(course_copy, f"{TOPIC_DIR}/topic.yml", "quiz: quiz.yml\n", "")
    client = make_client(tmp_path, course_copy)
    progress = store(client)
    progress.record_answer(S, T, CHECK1, [2], True)
    progress.record_answer(S, T, CHECK2, [2, 3], True)
    body = html.unescape(main_of(client.get(SUBJECT).text))
    phases = re.findall(r'<li class="learn-path-phase([^"]*)">', body)
    assert phases == [" is-full", "", "", " is-none"]
    assert f'<span class="learn-path-phase-name">{EN["learn_phase_quiz"]}</span>' in body
    # No quiz: theory is 50 of 100 points, all of them demonstrated.
    assert EN["learn_topic_line"] % (50, 0) in body


def test_a_finished_topic_is_not_current_and_its_circle_says_so(tmp_path):
    client = make_client(tmp_path)
    progress, subs = store(client), Submissions(data_dir(client))
    for part in ("01-what-a-list-holds", "02-copies"):
        progress.set_mark(S, T, "part", part)
    progress.record_answer(S, T, CHECK1, [2], True)
    progress.record_answer(S, T, CHECK2, [2, 3], True)
    for kind, item in (("reading-check", "reading-check"), ("exercise", EXERCISE)):
        subs.corrected(subs.add(S, T, kind, item, "x").id, "ok", "Claude Code")
        progress.set_mark(S, T, kind, item)
    quiz = [q.id for q in load_course(EXAMPLE).subjects[0].topics[0].quiz]
    attempt = progress.start_quiz(S, T, quiz)
    for qid in quiz:
        attempt = progress.answer_quiz(attempt, qid, [1], True, set(quiz))
    body = main_of(client.get(SUBJECT).text)
    assert '<li class="learn-path-item is-complete">' in body and "is-current" not in body
    assert EN["learn_topic_line"] % (100, 100) in html.unescape(body)
    assert '<span class="learn-ring-n">100%</span>' in main_of(client.get("/learn").text)


def test_the_outline_shows_both_numbers_from_the_same_rule(tmp_path):
    client = make_client(tmp_path)
    progress = store(client)
    progress.set_mark(S, T, "part", "01-what-a-list-holds")
    progress.record_answer(S, T, CHECK1, [2], True)
    page = html.unescape(main_of(client.get(PART1).text))
    outline = page[page.index('<nav class="learn-outline"'):]
    assert f'<p class="learn-outline-line">{EN["learn_topic_line"] % (20, 50)}</p>' in outline
    assert '<span class="is-seen" style="width: 50%"></span><span style="width: 20%"></span>' in outline


def test_every_subject_page_string_is_in_both_languages():
    keys = ["learn_ring_label", "learn_mastery_word", "learn_legend_demonstrated", "learn_legend_seen",
            "learn_topic_line", "learn_subject_n_of", "learn_back_home", "learn_what_counts",
            "learn_counts_demonstrated", "learn_counts_missing", "learn_counts_seen", "learn_what_counts_planned", "learn_what_counts_written", "learn_path",
            "learn_no_content", "learn_checks_right", "learn_rc_corrected", "learn_rc_waiting", "learn_rc_not_sent",
            "learn_corrected_n", "learn_quiz_not_taken", "learn_quiz_counts", "learn_due_one", "learn_due_n"]
    for key in keys:
        assert EN.get(key) and ES.get(key) and EN[key] != ES[key], key
