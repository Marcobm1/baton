"""LE-30: what ends while its page is being written is shown as it ended (docs/learning.md, "What just ended").

A row says "working" and a set in memory says who is at it. The two are looked at one after the other, and
each test here puts the end, or the beginning, exactly in between: none waits for a race to happen."""

from __future__ import annotations

import threading

import pytest

from baton.learn_log import Reply, desk_of
from baton.learning import load_course
from test_learn_log import ANSWER, HOME, RESULT, ask, give, post, store, with_reader
from test_learn_pages import EN, main_of, make_client

DONE = {"answer": "They stayed.", "evidence": []}


def between(reader, name: str, do) -> None:
    """``do`` happens once, right after the rows are read and before anybody looks who is at them."""
    real, left = getattr(reader.store, name), [do]

    def read(*args):
        rows = real(*args)
        if left:
            left.pop()()
        return rows

    setattr(reader.store, name, read)


@pytest.fixture
def being_answered(tmp_path):
    """A reading with its explanation and a question somebody is answering now."""
    client = make_client(tmp_path)
    fake = with_reader(client)
    give(client)
    reader = client.app.state.ctx.learn_log
    question = reader.store.add_ask(1, "And why?", "Opus")
    reader._asking.add(question.id)

    def ends():
        reader.store.end_ask(question.id, result=DONE)
        reader._asking.discard(question.id)

    return client, reader, fake, question, ends


def test_an_answer_that_ends_while_the_panel_asks_is_the_answer(being_answered):
    client, reader, _, _, ends = being_answered
    assert client.get(f"{HOME}/1/asked").json()["wait"]                       # still being written
    between(reader, "asks", ends)
    out = client.get(f"{HOME}/1/asked").json()
    assert out["wait"] == "" and "They stayed." in out["html"]
    assert EN["learn_log_why_interrupted"] not in out["html"] and 'name="again"' not in out["html"]


def test_sending_it_again_does_not_throw_away_an_answer_that_just_came(being_answered):
    client, reader, fake, question, ends = being_answered
    calls = len(fake.calls)
    between(reader, "asks", ends)
    assert ask(client, again=str(question.id)).status_code == 400             # there is nothing to send again
    [kept] = reader.store.asks(1)
    assert (kept.id, kept.result, len(fake.calls)) == (question.id, DONE, calls)


def test_an_explanation_that_ends_while_its_page_is_written_is_shown(tmp_path):
    client = make_client(tmp_path)
    with_reader(client)
    give(client)
    reader = client.app.state.ctx.learn_log
    result = reader.store.get(1).result

    def working():
        reader.store.change(1, state="working", result={})
        reader._busy[1] = "reading"

    def ends():
        reader.store.change(1, state="ready", reason="", result=result)
        reader._busy.pop(1)

    working()
    assert client.get(f"{HOME}/1/state").json()["busy"] is True
    between(reader, "get", ends)
    page = main_of(client.get(f"{HOME}/1").text)
    assert "<strong>theirs</strong>" in page and EN["learn_log_why_interrupted"] not in page

    working()
    between(reader, "all", ends)
    [line] = reader.all()
    assert (line.state, line.reason, line.result) == ("ready", "", result)


def test_what_was_cut_off_still_says_so(tmp_path):
    client = make_client(tmp_path)
    with_reader(client)
    give(client)
    reader = client.app.state.ctx.learn_log
    question = reader.store.add_ask(1, "And why?", "Opus")                    # Huo stopped with both half done
    reader.store.change(1, state="working")
    assert [(a.state, a.reason) for a in reader.asks(1)] == [("failed", "interrupted")]
    assert (reader.get(1).state, reader.get(1).reason) == ("ready", "interrupted")        # it had an explanation
    reader.store.change(1, result={})
    assert (reader.get(1).state, reader.all()[0].reason) == ("failed", "interrupted")
    assert reader.store.get(1).state == "working"                             # reading it changes nothing

    between(reader, "asks", lambda: reader.store.drop_ask(question.id))       # taken away in between: not listed
    assert reader.asks(1) == []
    between(reader, "get", lambda: reader.store.remove(1))
    assert reader.get(1) is None and client.get(f"{HOME}/1").status_code == 404


def test_a_question_that_has_just_begun_is_not_taken_for_a_lost_one(tmp_path):
    client = make_client(tmp_path)
    with_reader(client)
    give(client)
    reader, seen, read = client.app.state.ctx.learn_log, [], threading.Event()
    looks = threading.Thread(target=lambda: seen.extend(reader.asks(1)), daemon=True)
    add, asks = reader.store.add_ask, reader.store.asks

    def rows(reading_id):
        found = asks(reading_id)
        read.set()
        return found

    def added(*args):                        # its row is there and its mark is not: somebody looks right now
        row = add(*args)
        looks.start()
        assert read.wait(30)
        looks.join(.3)                       # it cannot say anything yet: it waits for the mark
        assert seen == []
        return row

    def answers(*args, **kwargs):            # it is being written: whoever looked has an answer by now
        looks.join(30)
        assert [a.state for a in seen] == ["working"]
        return Reply(dict(ANSWER))

    reader.store.add_ask, reader.store.asks, reader._run = added, rows, answers
    assert "It means they stayed" in ask(client, question="Why?").json()["html"]


def test_pressed_twice_it_is_asked_once(tmp_path):
    client = make_client(tmp_path)
    fake = with_reader(client, RESULT, ANSWER)
    give(client)
    reader = client.app.state.ctx.learn_log
    reader.store.add_ask(1, "And why?", "Opus")
    [lost], calls = reader.asks(1), len(fake.calls)
    desk = desk_of(load_course(client.app.state.ctx.settings.learning_dir), [], "en")
    for _ in range(2):                       # both had read it as lost before either sent it
        reader.ask_again(reader.get(1), desk, lost)
    assert len(store(client).asks(1)) == 1 and len(fake.calls) == calls + 1
    post(client, f"{HOME}/1/ask", again=lost.id)
    assert len(store(client).asks(1)) == 1
