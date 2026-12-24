"""HX-134: he says in the chat how one of his helpers should change: when that is, what the agent gets, what is read of its answer, what a press does and how it is undone."""

from __future__ import annotations

import json

import pytest

from baton import aide_changes as changes, aides
from baton.aide_changes import Now, block, meant, read, timed
from baton.i18n import STRINGS
from test_hx25_composer_menu import huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make
from test_hx108_aides import JOB, begin, new, went

EN = STRINGS["en"]
API = "/api/aide-cards"
SKILL = {"name": "How to read a change", "text": "1. The description.\n2. The code around it."}
WEEK = {"days": ["mon", "tue", "wed", "thu", "fri"], "at": ["09:00"], "does": "talk", "say": "Which one is the most urgent?"}
ASKED = "Ponle a mi ayudante Revisor una habilidad y que mire cada mañana a las 9"


def said(*some):
    return "```huo-helpers\n" + json.dumps(list(some)) + "\n```"


@pytest.fixture
def three(tmp_path):
    return [aides.get(tmp_path, new(tmp_path, **more)) for more in ({}, {"name": "Night reader"}, {"name": "Docs"})]


# ------------------------------------------------------------------ when he asks for it

@pytest.mark.parametrize("text, which", [
    (ASKED, "0"), ("mejora mis ayudantes", "012"), ("cambia el encargo de Revisor", "0"), ("dile a Docs que trabaje cada lunes", "2"), ("make Night reader look every morning", "1"), ("change my helper Docs", "2"),
    ("add a skill to Revisor and to Docs", "02"), ("quítale el horario a Revisor", "0"), ("actualiza night reader", "1"), ("teach my helpers to be brief", "012")])
def test_he_asks_to_change_one(three, text, which):
    assert meant(text, three) == [three[int(i)].id for i in which]


@pytest.mark.parametrize("text", [
    "", "hola", "¿Qué hace Revisor?", "update the docs", "actualiza docs", "add a helper function in utils.py", "change my helper function to return None", "pon una habilidad nueva en el juego", "every morning I drink coffee",
    "```\ncambia mis ayudantes\n``` explain this"])
def test_and_when_he_speaks_of_something_else(three, text):
    assert meant(text, three) == [] and meant(ASKED, []) == []


def test_in_a_conversation_of_one_he_does_not_have_to_name_it(three):
    here = three[2].id
    for text in ("hazlo cada mañana a las 9", "añádete una habilidad para leer tablas", "cambia tu encargo", "add a skill for tables", "sin horario, mejor"):
        assert meant(text, three, here) == [here] and meant(text, three) == []
    for lang in STRINGS.values():               # what the page of the helper puts in the box
        assert meant(lang["hp_f_talk_text"], three, here) == [here] and not timed([lang["hp_f_talk_text"]], three, here)
    assert meant("arregla el enlace roto", three, here) == [] and meant("hazlo cada mañana", three, "gone") == []


def test_the_hours_are_asked_for_in_his_last_words_of_it(three):
    assert timed(["mejor a las 8", ASKED], three) and not timed(["sin horario", ASKED], three) and not timed(["cambia el encargo de Revisor", ASKED], three) and not timed([], three)


# ------------------------------------------------------------------ what the agent gets, and what it answers

def test_it_gets_the_helper_whole_and_how_to_answer(three, monkeypatch):
    from dataclasses import replace
    one = replace(three[0], skills=(SKILL, {"name": "Long", "text": "x" * 90}))
    monkeypatch.setattr(changes, "ROOM", 100)
    text = block([Now(one, "marco/web", (("abc", "Every day · 09:00: begins a conversation (Hi)"),)), Now(three[1], "scratch")], here=one.id)
    for part in (f"## Revisor [id: {one.id}], project marco/web", JOB, SKILL["text"], '- "Long" (too long to show: leave it as it is)', "- [id: abc] Every day · 09:00", "It has no skills.", "It does nothing by itself.",
                 f"You are the one with the id {one.id}.", '"does" is "look"', "are not changed from here"):
        assert part in text
    assert text.startswith("<huo-helpers>") and text.endswith("</huo-helpers>") and "You are the one" not in block([Now(one, "x")]) and 'always "talk"' in block([Now(one, "x")], reads=False)


def test_only_what_is_not_so_already_is_a_change(three):
    from dataclasses import replace
    one = replace(three[0], skills=(SKILL,))
    own = [Now(one, "x", (("abc", "Every day"), ("def", "On Friday"))), Now(three[1], "x")]
    got, = read(said({"helper": one.id, "why": "Bet\u200bter.", "job": "New\u202e job", "name": "Other", "asks": "full", "skills": [SKILL, {"name": "how to READ a change", "text": "Other"}, {"name": "Big", "text": "x" * 12001}, {"name": "", "text": "a"}],
                      "by_itself": [WEEK | {"instead_of": "abc"}, WEEK, WEEK | {"at": ["8:00"], "instead_of": "abc"}, "daily"], "without": ["abc", "def", "nothing", "How to read a change", 7]}), own)
    assert (got.aide_id, got.why, got.job, [s["name"] for s in got.skills]) == (one.id, "Better.", "New job", ["how to READ a change"])
    assert [(p["at"], p["instead"]) for p in got.by_itself] == [(["09:00"], "abc"), (["08:00"], "")] and got.without == ("def", "How to read a change")
    for same in ({"helper": one.id, "job": one.job, "skills": [SKILL], "by_itself": [], "without": []}, {"helper": "0" * 12, "job": "New"}, {"helper": one.id, "job": "x" * 4001}, {"name": "A new one", "job": "Do it"}):
        assert read(said(same), own) == []
    assert [c.aide_id for c in read(said({"helper": "night READER", "job": "By its name"}, {"helper": one.id, "job": "1"}, {"helper": one.id, "job": "2"}), own)] == [three[1].id, one.id]
    assert read("nothing", own) == []


def test_a_change_is_no_card_of_a_new_one():
    from baton.aide_cards import read as cards
    assert cards(said({"helper": "abc", "name": "X", "job": "Y"}), []) == [] and [c.name for c in cards(said({"helper": "abc", "job": "Y"}, {"name": "X", "job": "Y"}), [])] == ["X"]


# ------------------------------------------------------------------ in a conversation

def test_it_goes_with_his_words_and_not_with_those_of_others(huo):  # noqa: F811
    data = huo[0].state.ctx.settings.data_dir
    one = new(data)
    cid = begin(huo).json()["id"]
    assert f"[id: {one}]" in went(huo, cid, ASKED)["text"] and "<huo-helpers>" not in went(huo, cid, "gracias")["text"]
    its = begin(huo, one).json()["id"]
    assert "You are the one with the id" in went(huo, its, "hazlo cada mañana a las 9")["text"]
    assert "[key: scratch]" in went(huo, cid, "Recomiéndame un par de ayudantes")["text"]


@pytest.fixture
def talk(huo):  # noqa: F811
    """A helper with a skill and an hour, and an answer that changes all of it."""
    app, client, headers = huo
    ctx = app.state.ctx
    one = new(ctx.settings.data_dir, skills=json.dumps([SKILL]), asks="full")
    assert client.post(f"/api/aides/{one}/times", headers=headers, json={"text": "Old words", "starts": "days", "days": ["0"], "at": ["07:00"]}).status_code == 200
    row, = ctx.recurring.of_aide(one)
    text = said({"helper": one, "why": "It reads better.", "job": "Read them all.", "skills": [{"name": "Tables", "text": "By rows."}], "by_itself": [WEEK | {"instead_of": row.id}, {"days": ["sun"], "at": ["20:00"], "say": "The week."}],
                 "without": [SKILL["name"]]})
    tid = make(ctx.chat_history, "Cambios", said=ASKED)
    ctx.chat_history.append_message(tid, "assistant", text)

    def go(path="", **body):
        return client.post(API + path, headers=headers, json={"thread": tid, "text": text} | body)
    go.one, go.row, go.thread, go.text = one, row, tid, text
    return go


def test_the_card_says_each_change_and_does_none(huo, talk):  # noqa: F811
    ctx = huo[0].state.ctx
    got = talk().json()
    one, = got["changes"]
    assert got["cards"] == [] and all(got["texts"].values()) and one["aide"] == {"id": talk.one, "name": "Revisor", "icon": "owl"} and (one["done"], one["timed"]) == (False, True)
    assert [(p["key"], p["on"], p["title"]) for p in one["parts"]] == [("job", True, "New job"), ("skill:0", True, "New skill: Tables"), ("plan:0", True, "Monday to Friday · 09:00"), ("plan:1", True, "Sun · 20:00"),
                                                                        ("without:0", True, "Loses the skill: How to read a change")]
    assert (one["parts"][0]["text"], one["parts"][0]["was"], one["parts"][2]["instead"]) == ("Read them all.", JOB, "Instead of: Mon · 07:00") and one["who"].startswith("Claude Code")
    aide = aides.get(ctx.settings.data_dir, talk.one)
    assert aide.job == JOB and ctx.recurring.of_aide(talk.one) == [talk.row]


def test_a_press_changes_what_is_ticked_once_and_undo_puts_it_back(huo, talk):  # noqa: F811
    ctx = huo[0].state.ctx
    data, svc = ctx.settings.data_dir, ctx.recurring
    was, card = aides.get(data, talk.one), talk().json()["changes"][0]["hash"]
    parts = ["job", "skill:0", "plan:0", "plan:1", "without:0"]
    assert [talk("/change", hash=card, parts=parts).json() for _ in range(2)] == [{"done": True}] * 2
    now = aides.get(data, talk.one)
    assert (now.job, [s["name"] for s in now.skills]) == ("Read them all.", ["Tables"]) and (now.name, now.asks, now.agent, now.folder_key) == (was.name, "full", was.agent, was.folder_key)
    rows = svc.of_aide(talk.one)
    assert sorted((r.at, r.details, r.id == talk.row.id) for r in rows) == [("09:00", WEEK["say"], True), ("20:00", "The week.", False)] and {r.asks for r in rows} == {"full"}
    shown, = talk().json()["changes"]
    assert shown["done"] and shown["parts"] == []
    assert talk("/change/undo", hash=card).json() == {"done": False}
    assert aides.get(data, talk.one) == was and [(r.id, r.at, r.weekdays, r.details) for r in svc.of_aide(talk.one)] == [(talk.row.id, "07:00", (0,), "Old words")]
    assert talk("/change/undo", hash=card).status_code == 404 and not talk().json()["changes"][0]["done"]


def test_only_what_he_left_ticked(huo, talk):  # noqa: F811
    ctx = huo[0].state.ctx
    card = talk().json()["changes"][0]["hash"]
    no = talk("/change", hash=card, parts=[])
    assert no.status_code == 400 and no.json()["detail"] == EN["hp_err_nothing"]
    assert talk("/change", hash=card, parts=["skill:0", "nothing:9"]).status_code == 200
    now = aides.get(ctx.settings.data_dir, talk.one)
    assert now.job == JOB and [s["name"] for s in now.skills] == [SKILL["name"], "Tables"] and ctx.recurring.of_aide(talk.one)[0].at == "07:00"


def test_what_he_changed_later_is_not_undone(huo, talk):  # noqa: F811
    ctx = huo[0].state.ctx
    card = talk().json()["changes"][0]["hash"]
    assert talk("/change", hash=card, parts=["job", "plan:0"]).status_code == 200
    ctx.recurring.set_enabled(talk.row.id, False)
    no = talk("/change/undo", hash=card)
    assert no.status_code == 409 and no.json()["detail"] == EN["hp_err_since"] and aides.get(ctx.settings.data_dir, talk.one).job == "Read them all."


def test_all_of_it_or_nothing(huo, talk, monkeypatch):  # noqa: F811
    ctx = huo[0].state.ctx
    card, save = talk().json()["changes"][0]["hash"], ctx.recurring.save
    monkeypatch.setattr(ctx.recurring, "save", lambda row: save(row) if row.id == talk.row.id else (_ for _ in ()).throw(ValueError("rt_too_many")))
    no = talk("/change", hash=card, parts=["job", "plan:0", "plan:1"])
    assert no.status_code == 400 and no.json()["detail"] == EN["rt_too_many"]
    assert aides.get(ctx.settings.data_dir, talk.one).job == JOB and [r.at for r in ctx.recurring.of_aide(talk.one)] == ["07:00"] and changes.done(ctx.settings.data_dir, talk.thread) == {}


def test_where_he_did_not_ask_there_is_no_card_nor_press(huo, talk):  # noqa: F811
    ctx = huo[0].state.ctx
    card, other = talk().json()["changes"][0]["hash"], make(ctx.chat_history, "Otra", said="Lee esta página")
    for no in (talk(thread=other), talk("/change", thread=other, hash=card, parts=["job"])):
        assert no.status_code == 403 and no.json()["detail"] == EN["hp_err_unasked"]
    assert aides.get(ctx.settings.data_dir, talk.one).job == JOB


def test_one_that_is_gone_and_the_token(huo, talk):  # noqa: F811
    ctx = huo[0].state.ctx
    card = talk().json()["changes"][0]["hash"]
    talk("/change", hash=card, parts=["job"])
    aides.drop(ctx.settings.data_dir, ctx.notes, talk.one)
    assert changes.done(ctx.settings.data_dir, talk.thread) == {} and talk().status_code == 422 and talk("/change", hash=card, parts=["job"]).status_code == 404
    for path in ("/change", "/change/undo"):
        assert huo[1].post(API + path, json={"thread": talk.thread, "text": talk.text, "hash": card}).status_code == 403
