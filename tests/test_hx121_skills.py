"""HX-121: the skills of a helper: how it does a part of its job, as texts he read, that go whole with each of its conversations."""

from __future__ import annotations

import json
import re

import pytest

from baton import aide_cards as cards, aide_starts, aides, chat_skills, db
from baton.aides import AideError
from baton.chat_notes import Notes
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx91_pages import desk  # noqa: F401
from test_hx108_aides import API, FIELDS, begin, new, went
from test_hx108_pages import picture
from test_hx120_cards import ONE, said
from test_hx120_pages import card, talk

EN = STRINGS["en"]
TWO = [{"name": "Reading a change", "text": "1. Read it whole.\n2. Say what breaks."}, {"name": "Tone", "text": "Short."}]
BODY = {"name": "Revisor", "job": "Review.", "folder": "scratch", "agent": "claude-code", "model": "", "effort": "", "asks": "each"}


def test_they_are_kept_and_go_after_the_job_and_before_what_it_remembers(tmp_path):
    one = aides.save(tmp_path, FIELDS | aides.said(FIELDS | {"skills": TWO}))
    aide, notes = aides.get(tmp_path, one), Notes(tmp_path)
    assert list(aide.skills) == TWO and aide.view()["skills"] == tuple(TWO)
    notes.save(aide.scope, "- He likes tables.")
    text = aides.block(aide, notes.read(aide.scope))
    order = ["Review the open pull requests.", "Your skills for this job", "## Reading a change\n\n1. Read it whole.\n2. Say what breaks.", "## Tone", "He likes tables."]
    assert [text.index(x) for x in order] == sorted(text.index(x) for x in order)
    assert "Your skills" not in aides.block(aides.get(tmp_path, new(tmp_path, name="Otro")), notes.read("aide:x"))


def test_a_page_that_does_not_speak_of_them_leaves_them(tmp_path):
    one = aides.save(tmp_path, FIELDS | aides.said(FIELDS | {"skills": TWO}))
    aides.save(tmp_path, FIELDS | aides.said(FIELDS), one)
    assert len(aides.get(tmp_path, one).skills) == 2
    aides.save(tmp_path, FIELDS | aides.said(FIELDS | {"skills": []}), one)
    assert aides.get(tmp_path, one).skills == ()


@pytest.mark.parametrize("skills, key", [
    ("x", "asked"), (["x"], "asked"), ([{"name": "", "text": "a"}], "skill"), ([{"name": "a", "text": " "}], "skill"), ([{"name": "a"}], "skill"), ([{"name": "a" * 61, "text": "b"}], "skill_long"),
    ([{"name": "a", "text": "b" * (aides.MAX_SKILL + 1)}], "skill_long"), ([{"name": "a", "text": "b" * aides.MAX_SKILL}] * 3, "skill_long"), ([{"name": "a", "text": "b"}] * 7, "skills")])
def test_what_is_refused(skills, key):
    with pytest.raises(AideError) as no:
        aides.said(FIELDS | {"skills": skills})
    assert no.value.key == key and EN["hp_err_" + key]


def test_what_cannot_be_seen_in_one_does_not_stay():
    assert json.loads(aides.said(FIELDS | {"skills": [{"name": "a", "text": "do\u200b this\u202e\r\nnow"}]})["skills"])[0]["text"] == "do this\nnow"


def test_its_agent_gets_them_and_the_context_tab_says_so(huo):  # noqa: F811
    _app, client, headers = huo
    made = client.post(API, headers=headers, json=BODY | {"skills": TWO}).json()
    assert made["aides"][0]["skills"] == TWO
    given = client.get("/api/workbench/context", params={"agent": "claude-code", "folder": "scratch", "aide": made["id"]})
    text = went(huo, begin(huo, made["id"]).json()["id"])["text"]
    assert "## Reading a change" in text and text.index("Review.") < text.index("## Reading a change") < text.index("hola")
    assert [p["id"] for p in given.json()["pieces"] if p["id"] in ("job", "skills", "memory")] == ["job", "skills", "memory"]


def test_a_card_brings_its_own_and_he_creates_it_with_them(huo):  # noqa: F811
    app, client, headers = huo
    from test_hx58_list import make
    tid = make(app.state.ctx.chat_history, "Ayudantes")
    text = said(ONE | {"skills": [*TWO, {"name": "", "text": "x"}, "no", {"name": "Long", "text": "y" * 9000}, {"name": "Fourth", "text": "z"}]})
    got, = client.post("/api/aide-cards", headers=headers, json={"thread": tid, "text": text}).json()["cards"]
    assert [s["name"] for s in got["skills"]] == ["Reading a change", "Tone", "Long"] and len(got["skills"][2]["text"]) == cards.MAX_SKILL
    assert client.post("/api/aide-cards/make", headers=headers, json={"thread": tid, "text": text, "hash": got["hash"]}).status_code == 200
    assert list(aides.every(app.state.ctx.settings.data_dir)[0].skills) == got["skills"]
    assert cards.read(said(ONE | {"skills": "all"}), [])[0].skills == () and '"skills"' in cards.block([cards.Place("a/b", "a/b")])


@pytest.mark.parametrize("lang", tuple(STRINGS))
def test_each_helper_to_begin_from_knows_how(tmp_path, lang):
    for one in aide_starts.every(lang):
        kept = aides.get(tmp_path, aides.save(tmp_path, FIELDS | aides.said({k: one[k] for k in ("name", "icon", "job", "skills")})))
        assert list(kept.skills) == one["skills"] and len(one["skills"]) == 1 and len(one["skills"][0]["text"]) < 1500
    for one in aide_starts.STARTS:
        (a, en), (b, es) = one.skill["en"], one.skill["es"]
        # The same steps, with the same commands: what goes between < > is a word for him.
        said = [re.sub(r"<\w+>", "<>", " ".join(sorted(re.findall(r"`[^`]+`", t)))) for t in (en, es)]
        assert a != b and len(re.findall(r"(?m)^\d\. ", en)) == len(re.findall(r"(?m)^\d\. ", es)) == len(en.split("\n")) and said[0] == said[1]


def test_a_database_of_before_gets_the_column(tmp_path):
    import sqlite3
    new(tmp_path)
    with sqlite3.connect(tmp_path / "baton.sqlite3") as conn:
        conn.execute("ALTER TABLE aides DROP COLUMN skills")
    db._initialized.clear()
    assert aides.every(tmp_path)[0].skills == ()


# ------------------------------------------------------------------ in the browser

@browser_only
@pytest.mark.parametrize("width, scheme", [(1440, "light"), (390, "dark")])
def test_he_writes_one_and_copies_one_of_his(desk, huo, monkeypatch, tmp_path, width, scheme):  # noqa: F811
    ctx, own = huo[0].state.ctx, tmp_path / "home"
    folder = next(f["path"] for f in ctx.chat_folders() if f["key"] == "scratch")
    for place, name, text in ((own / ".claude/skills", "release-notes", "Write them for people."), (folder / ".agents/skills", "house-style", "Two spaces."), (own / ".codex/skills", "too-long", "x" * (aides.MAX_SKILL + 1))):
        (place / name).mkdir(parents=True)
        (place / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: What {name} is for\n---\n{text}\n", encoding="utf-8")
    monkeypatch.setattr(chat_skills, "home", lambda: own)
    page, expect = desk(width, "/helpers?edit=new", color_scheme=scheme)
    page.get_by_label(EN["hp_f_name"], exact=True).fill("Revisor")
    page.get_by_label(EN["hp_f_job"]).fill("Review.")
    box = page.locator(".hp-skills")
    box.get_by_role("button", name=EN["hp_s_write"]).click()
    name = box.get_by_label(EN["hp_s_name"])
    expect(name).to_be_focused()
    name.fill("Reading a change")
    box.get_by_label(EN["hp_s_text"]).fill("Read it whole.")
    box.locator("summary").click()
    box.get_by_role("button", name=EN["hp_s_take"]).click()
    find = box.get_by_role("searchbox", name=EN["hp_s_find"])
    expect(find).to_be_focused()
    expect(box.locator(".hp-found")).to_have_count(3)
    box.scroll_into_view_if_needed()
    picture(page, f"skills-find-{width}")
    box.locator(".hp-found", has_text="too-long").click()
    expect(box.get_by_role("status")).to_contain_text(str(aides.MAX_SKILL))                # it is not cut in silence
    find.fill("notes")
    expect(box.locator(".hp-found")).to_have_count(1)
    find.press("Enter")                                                                 # it does not save the form
    find.press("Tab")
    page.keyboard.press("Enter")
    expect(box.locator("summary")).to_have_count(2)
    expect(box.locator("summary").nth(1)).to_be_focused()
    expect(box.locator("textarea").nth(1)).to_have_value("Write them for people.")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    picture(page, f"skills-form-{width}")
    page.locator(".hp-edit button[type=submit]").click()
    expect(page.locator(".hp-facts")).to_contain_text("Reading a change · release-notes")
    picture(page, f"skills-home-{width}")
    aide, = aides.every(ctx.settings.data_dir)
    assert [s["name"] for s in aide.skills] == ["Reading a change", "release-notes"]
    page.goto(page.url.split("?")[0] + f"?id={aide.id}&edit=1")
    box.locator("summary").first.press("Enter")
    box.get_by_role("button", name=EN["hp_s_remove"]).first.press("Enter")
    expect(box.locator("summary")).to_be_focused()
    page.locator(".hp-edit button[type=submit]").click()
    expect(page.locator(".hp-facts")).not_to_contain_text("Reading a change")
    assert [s["name"] for s in aides.every(ctx.settings.data_dir)[0].skills] == ["release-notes"]


@browser_only
def test_the_one_to_begin_from_brings_its_own_unless_he_wrote_some(desk):  # noqa: F811
    page, expect = desk(path="/helpers?edit=new")
    first, other = aide_starts.every("en")[:2]
    names = page.locator(".hp-skills summary")
    page.get_by_role("button", name=first["name"]).click()
    expect(names).to_have_text([first["skills"][0]["name"]])
    page.get_by_role("button", name=other["name"]).click()
    expect(names).to_have_text([other["skills"][0]["name"]])
    names.click()
    page.locator(".hp-skills").get_by_label(EN["hp_s_text"]).fill("Mine.")
    page.get_by_role("button", name=first["name"]).click()
    expect(names).to_have_text([other["skills"][0]["name"]])


@browser_only
def test_a_card_shows_what_it_would_know(desk, huo):  # noqa: F811
    page, expect = desk(path=f"/chat?agent=claude-code&thread={talk(huo, said(ONE | {'skills': TWO}))}")
    one = card(page, ONE["name"])
    expect(one.locator("summary")).to_have_text([s["name"] for s in TWO])
    expect(one.get_by_text("Say what breaks.")).to_be_hidden()
    one.locator("summary").first.press("Enter")
    expect(one.get_by_text("Say what breaks.")).to_be_visible()
    picture(page, "skills-card")
