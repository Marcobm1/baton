"""HX-111: the six helpers to begin from fit the form, in the two languages, and the page gets them in his."""

from __future__ import annotations

import json
import re

import pytest

from baton import agent_prefs, aide_starts, aides
from baton.i18n import STRINGS
from test_hx25_composer_menu import huo  # noqa: F401
from test_hx108_aides import FIELDS

LANGS = tuple(STRINGS)


@pytest.mark.parametrize("lang", LANGS)
def test_each_one_can_be_saved_as_it_is(tmp_path, lang):
    found = aide_starts.every(lang)
    assert len(found) == 6 and len({s["id"] for s in found}) == len({s["name"] for s in found}) == len({s["icon"] for s in found}) == 6
    for one in found:
        kept = aides.get(tmp_path, aides.save(tmp_path, FIELDS | {k: one[k] for k in ("name", "icon", "job")}))
        assert (kept.name, kept.icon, kept.job) == (one["name"], one["icon"], one["job"])       # nothing is cut or cleaned out of it
        assert len(one["line"]) <= 70                                                          # two lines of a card on a phone


def test_the_two_languages_say_the_same_things():
    for one in aide_starts.STARTS:
        for words in (one.name, one.line, one.job):
            assert set(words) == set(LANGS) and all(w.strip() == w and w for w in words.values()) and len(set(words.values())) == len(LANGS)
        en, es = one.job["en"], one.job["es"]
        assert [len(re.findall(mark, en)) for mark in (r"\n\n", r"(?m)^- ")] == [len(re.findall(mark, es)) for mark in (r"\n\n", r"(?m)^- ")]
    assert aide_starts.STARTS[0].view("fr")["name"] == aide_starts.STARTS[0].name["en"]


@pytest.mark.parametrize("lang", LANGS)
def test_none_of_them_does_something_that_cannot_be_undone_without_him(lang):
    """What each one is not to do is said in its job: its permissions are his to choose, and the job is what the agent reads."""
    asks = {"en": r"unless I ask|wait for my word|without asking me|Do not change anything|for me to decide", "es": r"si no te lo pido|espera a que te diga|sin preguntarme|No cambies nada|lo decido yo"}
    assert all(re.search(asks[lang], one["job"]) for one in aide_starts.every(lang))


def test_the_page_gives_them_in_his_language(huo):  # noqa: F811
    _app, client, _headers = huo
    for lang in LANGS:
        client.cookies.set("huo_lang", lang)
        page = client.get("/helpers").text
        given = json.loads(re.search(r'<script id="hp-first" type="application/json">(.*?)</script>', page, re.S)[1])
        assert given["starts"] == aide_starts.every(lang)


def test_a_new_one_begins_with_the_agent_he_talks_to(huo):  # noqa: F811
    app, client, _headers = huo
    data = app.state.ctx.settings.data_dir
    offers = client.get("/api/aides/options").json()
    assert offers["usual"] in {a["id"] for a in offers["agents"]}
    agent_prefs.choose(data, "chat", "codex")
    assert client.get("/api/aides/options").json()["usual"] == "codex"
