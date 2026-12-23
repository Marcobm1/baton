"""HX-120 in the browser: the helpers an agent recommends are cards, and one press creates the one he likes."""

from __future__ import annotations

import json

import pytest

from baton import aides
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make
from test_hx91_pages import desk  # noqa: F401
from test_hx108_pages import picture

pytestmark = browser_only
EN, ES = STRINGS["en"], STRINGS["es"]
SOME = [
    {"name": "PR reviewer", "picture": "owl", "project": "scratch", "why": "You have two pull requests open, one with failing checks, and nobody else reads them.",
     "job": "Review each open pull request of this project against the code around it.\nTell me what can break, with the file and the line, the worst first.\nSay what no test covers.\nWhether you would merge it, in one sentence.\nDo not comment, approve or merge without me.",
     "by_itself": {"days": ["mon", "tue", "wed", "thu", "fri"], "at": ["09:00"], "does": "look"}},
    {"name": "Docs keeper", "picture": "bear", "project": "scratch", "why": "The guide still names a screen that is gone.", "job": "Compare the docs with the code.", "by_itself": None},
    {"name": "Night watch", "picture": "raccoon", "project": "somewhere/else", "why": "It is the project you use most.", "job": "Read what changed today and tell me in five lines.",
     "by_itself": {"days": ["mon", "wed"], "at": ["21:30"], "does": "talk", "say": "What changed today?"}},
]


def answer(*some, before="These would help you the most:"):
    return f"{before}\n\n```huo-helpers\n{json.dumps(list(some))}\n```"


def talk(huo, text):  # noqa: F811
    history = huo[0].state.ctx.chat_history
    tid = make(history, "Ayudantes", said="Recommend me some helpers")
    history.append_message(tid, "assistant", text)
    return tid


def card(page, name):
    return page.locator(".hp-card", has=page.get_by_role("heading", name=name))


@pytest.mark.parametrize("width, scheme", [(1440, "light"), (390, "dark")])
def test_he_asks_and_creates_one_from_its_card(desk, huo, width, scheme):  # noqa: F811
    ctx = huo[0].state.ctx
    folder = next(f["path"] for f in ctx.chat_folders() if f["key"] == "scratch")
    (folder / ".helpers.txt").write_text(answer(*SOME), encoding="utf-8")
    page, expect = desk(width, "/helpers", color_scheme=scheme)
    page.get_by_role("link", name=EN["hp_c_ask"], exact=True).click()
    words = page.locator("[data-text]")
    expect(words).to_have_value(EN["hp_c_ask_text"])                             # it waits in the box: he sends it
    page.locator('[data-mode][value="host"]').evaluate("e => { e.checked = true; e.dispatchEvent(new Event('change', {bubbles: true})); }")
    page.locator("[data-send]").click()
    expect(page.locator(".hp-card")).to_have_count(3)
    one = card(page, "PR reviewer")
    expect(one).to_contain_text(SOME[0]["why"])
    expect(one).to_contain_text(EN["hp_c_look"])
    expect(page.locator("[data-log]")).not_to_contain_text("huo-helpers")
    expect(page.locator(".linked-prompt-note")).to_have_count(0)                  # it said that nothing had been sent
    assert not one.get_by_role("checkbox").is_checked() and aides.every(ctx.settings.data_dir) == []
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    picture(page, f"cards-{width}")
    one.scroll_into_view_if_needed()
    picture(page, f"cards-top-{width}")
    one.get_by_role("checkbox").check()
    one.get_by_role("button", name=f"{EN['hp_c_create']}: PR reviewer").click()
    expect(one.get_by_role("status")).to_have_text(EN["hp_c_made"])
    expect(one.get_by_role("link", name=EN["hp_page"])).to_be_focused()
    made, = aides.every(ctx.settings.data_dir)
    assert (made.name, made.asks, [r.look for r in ctx.recurring.of_aide(made.id)]) == ("PR reviewer", "each", [True])
    picture(page, f"cards-made-{width}")
    page.reload()
    expect(card(page, "PR reviewer").get_by_role("status")).to_have_text(EN["hp_c_made"])
    expect(card(page, "Docs keeper").get_by_role("button", name=EN["hp_c_create"])).to_be_visible()
    card(page, "PR reviewer").get_by_role("link", name=EN["hp_page"]).click()
    expect(page.get_by_role("heading", name="PR reviewer")).to_be_visible()


def test_the_two_buttons_of_the_page_are_together(desk, huo):  # noqa: F811
    from test_hx108_aides import new
    new(huo[0].state.ctx.settings.data_dir)
    page, expect = desk(1440, "/helpers")
    ask, fresh = (page.get_by_role("link", name=EN[k], exact=True) for k in ("hp_c_ask", "hp_new"))
    expect(ask).to_be_visible()
    a, b = ask.bounding_box(), fresh.bounding_box()
    assert 0 < b["x"] - a["x"] - a["width"] < 24 and abs(a["y"] - b["y"]) < 2


def test_he_changes_one_with_the_keyboard_before_he_creates_it(desk, huo):  # noqa: F811
    data = huo[0].state.ctx.settings.data_dir
    page, expect = desk(path=f"/chat?agent=claude-code&thread={talk(huo, answer(*SOME))}")
    one = card(page, "Docs keeper")
    one.get_by_role("button", name=EN["hp_c_change"]).press("Enter")
    name = page.locator(".hp-card").nth(1).get_by_label(EN["hp_f_name"])
    expect(name).to_be_focused()
    picture(page, "cards-change")
    name.fill("Guides")
    box = page.locator(".hp-card").nth(1)
    box.get_by_label(EN["hp_f_job"]).fill("Read the guides.\nChange nothing.")
    box.get_by_role("button", name=EN["hp_c_undo"]).press("Enter")
    expect(card(page, "Docs keeper")).to_be_visible()
    one.get_by_role("button", name=EN["hp_c_change"]).press("Enter")
    name.fill("Guides")
    box.get_by_label(EN["hp_f_job"]).fill("Read the guides.\nChange nothing.")
    box.get_by_role("button", name=EN["hp_c_create"]).press("Enter")
    expect(card(page, "Guides").get_by_role("status")).to_be_visible()
    made, = aides.every(data)
    assert (made.name, made.job) == ("Guides", "Read the guides.\nChange nothing.")


def test_one_of_a_project_that_is_not_his_asks_which(desk, huo):  # noqa: F811
    page, expect = desk(path=f"/chat?agent=claude-code&thread={talk(huo, answer(*SOME))}")
    one = card(page, "Night watch")
    one.get_by_role("button", name=EN["hp_c_create"]).click()
    expect(one.get_by_role("alert")).to_have_text(EN["hp_c_pick"])
    one.get_by_role("combobox", name=EN["hp_f_project"]).select_option("scratch")
    one.get_by_role("button", name=EN["hp_c_create"]).click()
    expect(one.get_by_role("status")).to_be_visible()
    assert aides.every(huo[0].state.ctx.settings.data_dir)[0].folder_key == "scratch"


def test_a_name_he_has_already_is_said_on_the_card(desk, huo):  # noqa: F811
    from test_hx108_aides import new
    new(huo[0].state.ctx.settings.data_dir, name="docs keeper")
    page, expect = desk(path=f"/chat?agent=claude-code&thread={talk(huo, answer(*SOME))}")
    one = card(page, "Docs keeper")
    one.get_by_role("button", name=EN["hp_c_create"]).click()
    expect(one.get_by_role("alert")).to_have_text(EN["hp_err_taken"])
    expect(one.get_by_role("button", name=EN["hp_c_create"])).to_be_enabled()


def test_what_cannot_be_read_is_shown_as_it_came(desk, huo):  # noqa: F811
    page, expect = desk(path=f"/chat?agent=claude-code&thread={talk(huo, 'Here:' + chr(10) * 2 + '```huo-helpers' + chr(10) + '[{oh no' + chr(10) + '```')}")
    expect(page.locator(".hp-cards")).to_contain_text(EN["hp_err_unread"])
    expect(page.locator(".hp-c-raw")).to_have_text("[{oh no")


def test_a_block_that_is_arriving_is_hidden_and_waits(desk):  # noqa: F811
    page, _ = desk()
    split = "([text, final]) => BatonChat.splitHelpers(text, final)"
    half = "Two:\n\n```huo-helpers\n[{\"name\": \"A\""
    assert page.evaluate(split, [half, False]) == {"text": "Two:", "blocks": [], "open": True}
    assert page.evaluate(split, [half, True]) == {"text": "Two:", "blocks": ['[{"name": "A"'], "open": False}
    assert page.evaluate(split, ["a\n```huo-helpers\n[]\n```\nb\n```js\n1\n```", False]) == {"text": "a\nb\n```js\n1\n```", "blocks": ["[]"], "open": False}
