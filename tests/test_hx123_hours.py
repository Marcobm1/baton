"""HX-123: he asks for the skills and the hours of the helpers too, and they are made with them: when he asks for it, what a card may bring and what is ticked."""

from __future__ import annotations

import pytest

from baton import aide_cards as cards, aides
from baton.aide_cards import hours, read, wants_hours
from baton.i18n import STRINGS
from test_hx25_composer_menu import huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make
from test_hx120_cards import ONE, TWO, said, talk  # noqa: F401

EN, ES = STRINGS["en"], STRINGS["es"]
EACH = {"days": ["mon"], "at": ["09:00"], "does": "talk", "say": "One."}
MORE = [EACH, {"days": ["sun"], "at": ["20:00", "8:00"], "does": "look"}, EACH, {"when": "checks_failed", "say": "Look at it."}, {"days": ["tue"], "at": ["10:00"], "say": "Four."}]


# ------------------------------------------------------------------ whether he asks for it

@pytest.mark.parametrize("text", [
    "Recomiéndame un par de helpers, con habilidades y horas", "recomiendame ayudantes y tambien sus habilidades y horas porfa", "¿Qué ayudantes me irían bien y a qué horas?", "un ayudante con horario", "que estén programados",
    "prográmalos también", "un ayudante que mire las PR cada mañana", "que revise todos los días", "a las 9 estaría bien", "mejor 08:30", "que trabaje solo", "que trabajen por su cuenta", "uno que se lance cada vez que falle algo",
    "no sé qué horas les irían bien", "sin habilidades pero con horas", "recommend me helpers with skills and hours", "a helper with a schedule", "schedule them", "every weekday please", "one that works by itself", "at 9am",
    "each time a pull request opens", "and when they run", ES["hp_f_help_text"], EN["hp_f_help_text"]])
def test_he_asks_that_they_work_by_themselves(text):
    assert hours(text) is True


@pytest.mark.parametrize("text, told", [
    ("sin horario", False), ("no quiero que trabajen solos", False), ("no les pongas horas ni horario", False), ("without a schedule", False), ("I don't want them to work by themselves", False), ("not every day", False),
    ("", None), (ES["hp_c_ask_text"], None), (EN["hp_c_ask_text"], None), ("pierdo muchas horas con las PR, recomiéndame un ayudante", None), ("trabajo 9 horas al día, ¿qué ayudantes me irían bien?", None),
    ("un ayudante que programe en Python", None), ("I waste hours on reviews, recommend a helper", None), ("con habilidades", None), ("```\nevery day at 9\n``` explain", None)])
def test_and_when_he_does_not_or_says_no(text, told):
    assert hours(text) is told


def test_the_last_that_he_says_of_it_counts_back_to_where_he_asked():
    ask = "Recomiéndame ayudantes con horas"
    assert wants_hours(["para la web", ask]) and wants_hours(["a las 8", "Recomiéndame ayudantes"])
    assert not wants_hours(["mejor sin horario", ask]) and not wants_hours([]) and not wants_hours(["Recomiéndame otro ayudante", ask])


# ------------------------------------------------------------------ what a card may bring

def test_up_to_three_things_each_once_and_what_is_not_understood_is_left_out():
    one, = read(said(ONE | {"by_itself": ["daily", *MORE]}), [])
    assert [(p["starts"], p["at"], p["look"]) for p in one.by_itself] == [("days", ["09:00"], False), ("days", ["08:00", "20:00"], True), ("checks", [], False)] and len(one.by_itself) == cards.PLANS
    assert read(said(ONE | {"by_itself": []}), [])[0].by_itself == ()


def test_the_agent_is_told_that_what_he_asks_for_goes_on_every_card():
    text = cards.block([cards.Place("a/b", "a/b")])
    assert "If he asks for skills, every helper has at least one." in text and '"by_itself": [{' in text and "up to 3, one for each" in text


# ------------------------------------------------------------------ what is ticked, and what is made

def ask(huo, *words, text="", metas=()):  # noqa: F811
    history = huo[0].state.ctx.chat_history
    tid = make(history, "Ayudantes", said=words[0])
    for i, more in enumerate(words[1:], 1):
        history.append_message(tid, "user", more, meta=dict(metas).get(i, ""))
    if text:
        history.append_message(tid, "assistant", "Here.\n\n" + text)
    return tid


def test_it_comes_ticked_only_when_his_words_asked_for_it(huo, talk):  # noqa: F811
    history, text = huo[0].state.ctx.chat_history, said(ONE).split("\n\n")[1]
    block = text.removeprefix("```huo-helpers\n").removesuffix("\n```")
    on = lambda tid: talk(thread=tid, text=block).json()["on"]  # noqa: E731
    assert on(ask(huo, "Recomiéndame ayudantes, con horas", text=text)) is True and on(ask(huo, "Recomiéndame ayudantes", text=text)) is False
    assert on(ask(huo, "Recomiéndame ayudantes con horas")) is True                          # the answer is still being written
    assert on(ask(huo, "Recomiéndame ayudantes", "a las 9", text=text, metas=[(1, "by:Codex")])) is False      # another agent's words
    later = ask(huo, "Recomiéndame ayudantes", text=text)
    history.append_message(later, "user", "¿Y cada cuánto miras el correo, cada día?")        # what he writes after it does not change it
    assert on(later) is False


def test_it_is_made_with_the_skills_and_with_what_was_ticked_at_the_hour_he_wrote(huo, talk):  # noqa: F811
    ctx = huo[0].state.ctx
    text = said(ONE | {"skills": [{"name": "Reading", "text": "The worst first."}], "by_itself": MORE})
    card, = talk(text=text).json()["cards"]
    assert [(p["n"], p["when"], p["does"]) for p in card["plans"]] == [(0, "Mon · 09:00", "say"), (1, "Sun · 08:00, 20:00", "look")]        # its project is not on GitHub: the third is not offered
    assert talk("/make", text=text, hash=card["hash"], plans=[{"n": 1, "at": ["21:15"]}, {"n": 0}, {"n": 0, "at": ["07:30", "18:00"]}]).status_code == 200
    one, = aides.every(ctx.settings.data_dir)
    assert one.skills[0]["name"] == "Reading" and one.asks == "each"
    assert sorted((r.weekdays, r.at, r.look, r.enabled) for r in ctx.recurring.of_aide(one.id)) == [((0,), "07:30 18:00", False, True), ((6,), "21:15", True, True)]


def test_none_ticked_is_a_helper_that_waits_for_him(huo, talk):  # noqa: F811
    which = talk().json()["cards"][0]["hash"]
    assert talk("/make", hash=which, plans=[]).status_code == 200
    ctx = huo[0].state.ctx
    assert ctx.recurring.of_aide(aides.every(ctx.settings.data_dir)[0].id) == []


@pytest.mark.parametrize("plans, status", [([{"n": 0, "at": ["25:00"]}], 400), ([{"n": 0, "at": []}], 400), ([{"n": 0, "at": [""]}], 400), ([{"n": 5}], 404), ([{"n": -1}], 404), ([{"n": True}], 404), (["0"], 404)])
def test_what_cannot_be_kept_makes_nothing(huo, talk, plans, status):  # noqa: F811
    which = talk().json()["cards"][0]["hash"]
    assert talk("/make", hash=which, plans=plans).status_code == status and aides.every(huo[0].state.ctx.settings.data_dir) == []


def test_when_the_second_cannot_be_kept_the_first_goes_too(huo, talk, monkeypatch):  # noqa: F811
    ctx = huo[0].state.ctx
    text, save, kept = said(ONE | {"by_itself": MORE}, TWO), ctx.recurring.save, []

    def once(row):
        if kept:
            raise ValueError("rt_too_many")
        kept.append(save(row))
    monkeypatch.setattr(ctx.recurring, "save", once)
    no = talk("/make", text=text, hash=talk(text=text).json()["cards"][0]["hash"], plans=[{"n": 0}, {"n": 1}])
    assert no.status_code == 400 and len(kept) == 1 and ctx.recurring.list() == [] and aides.every(ctx.settings.data_dir) == []
