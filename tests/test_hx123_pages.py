"""HX-123 in the browser: he asks for hours and the card comes with them ticked, he changes one, and the form sends what he wrote to the chat."""

from __future__ import annotations

import pytest

from baton import aides
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make
from test_hx91_pages import desk  # noqa: F401
from test_hx108_pages import picture
from test_hx120_pages import SOME, answer, card

pytestmark = browser_only
EN = STRINGS["en"]
FULL = SOME[0] | {"skills": [{"name": "How to read a change", "text": "1. The description.\n2. The code around it.\n3. The tests."}],
                  "by_itself": [SOME[0]["by_itself"] | {"say": "Which one is the most urgent?"}, {"days": ["fri"], "at": ["17:30"], "does": "talk", "say": "What was left without a review this week?"}]}


def talk(huo, asked):  # noqa: F811
    history = huo[0].state.ctx.chat_history
    tid = make(history, "Ayudantes", said=asked)
    history.append_message(tid, "assistant", answer(FULL, SOME[1]))
    return tid


@pytest.mark.parametrize("width, scheme", [(1440, "light"), (390, "dark")])
def test_he_asked_for_hours_so_they_are_ticked_and_he_changes_one(desk, huo, width, scheme):  # noqa: F811
    ctx = huo[0].state.ctx
    page, expect = desk(width, f"/chat?agent=claude-code&thread={talk(huo, 'Recommend me a couple of helpers, with their skills and hours')}", color_scheme=scheme)
    one = card(page, "PR reviewer")
    boxes = one.get_by_role("group", name=EN["hp_times"]).get_by_role("checkbox")
    expect(boxes).to_have_count(2)
    assert [boxes.nth(i).is_checked() for i in range(2)] == [True, True]
    expect(one).to_contain_text(EN["hp_c_on"])
    expect(one).to_contain_text("How to read a change")
    expect(card(page, "Docs keeper").get_by_role("checkbox")).to_have_count(0)
    assert aides.every(ctx.settings.data_dir) == [] and page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    one.scroll_into_view_if_needed()
    picture(page, f"hours-{width}")
    one.get_by_role("button", name=EN["hp_c_change"]).press("Enter")
    box = page.locator(".hp-card").first
    hours = box.get_by_label(f"{EN['hp_c_at']}: Monday to Friday")
    expect(hours).to_have_value("09:00")
    assert hours.bounding_box()["width"] > 90                                   # the rule of the boxes to tick made it 16 px
    hours.fill("08:15")
    box.get_by_role("checkbox").nth(1).uncheck()
    hours.scroll_into_view_if_needed()
    picture(page, f"hours-change-{width}")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    box.get_by_role("button", name=EN["hp_c_create"]).click()
    expect(card(page, "PR reviewer").get_by_role("status")).to_have_text(EN["hp_c_made"])
    made, = aides.every(ctx.settings.data_dir)
    assert made.skills[0]["name"] == "How to read a change" and [(r.at, r.look, r.enabled) for r in ctx.recurring.of_aide(made.id)] == [("08:15", True, True)]


def test_when_he_did_not_ask_none_is_ticked_and_nothing_says_he_did(desk, huo):  # noqa: F811
    page, expect = desk(path=f"/chat?agent=claude-code&thread={talk(huo, 'Recommend me a couple of helpers')}")
    one = card(page, "PR reviewer")
    expect(one.get_by_role("checkbox")).to_have_count(2)
    assert one.locator("input:checked").count() == 0 and EN["hp_c_on"] not in one.inner_text()
    one.get_by_role("checkbox").first.check()
    one.get_by_role("button", name=EN["hp_c_change"]).click()
    box = page.locator(".hp-card").first
    box.get_by_label(EN["hp_c_at"]).first.fill("07:00")
    box.get_by_role("button", name=EN["hp_c_undo"]).click()                      # the hour is again that of the card, and what he ticked stays
    expect(one).to_contain_text("Monday to Friday · 09:00")
    assert one.locator("input:checked").count() == 1


@pytest.mark.parametrize("width, scheme", [(1440, "light"), (390, "dark")])
def test_from_the_form_what_he_wrote_goes_to_the_chat(desk, width, scheme):  # noqa: F811
    page, expect = desk(width, "/helpers?edit=new", color_scheme=scheme)
    asked = []
    page.on("dialog", lambda d: (asked.append(d.type), d.accept()))
    go = page.get_by_role("link", name=EN["hp_f_help"])
    faces = page.locator(".hp-begin .hp-face")
    expect(faces).to_have_count(6)
    assert {faces.nth(i).bounding_box()["width"] for i in range(faces.count())} == {20}      # they came at their whole size, 192 px
    picture(page, f"form-{width}")
    page.get_by_label(EN["hp_f_job"]).fill("Read my pull requests.\nTell me which ones can wait.")
    go.scroll_into_view_if_needed()
    picture(page, f"form-help-{width}")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    go.click()
    expect(page.locator("[data-text]")).to_have_value(f"{EN['hp_f_help_text']}\n\nRead my pull requests.\nTell me which ones can wait.")
    assert asked == []                                                          # it goes with him: there is nothing to lose


def test_the_form_asks_before_it_loses_the_rest_and_a_long_job_needs_no_help(desk):  # noqa: F811
    page, expect = desk(path="/helpers?edit=new")
    asked = []
    page.on("dialog", lambda d: (asked.append(d.type), d.dismiss()))
    go, job = page.get_by_role("link", name=EN["hp_f_help"]), page.get_by_label(EN["hp_f_job"])
    job.fill("x" * 2000)
    expect(go).to_be_hidden()
    job.fill("Short.")
    expect(go).to_be_visible()
    page.get_by_label(EN["hp_f_name"]).fill("Mine")
    go.click(no_wait_after=True)
    page.wait_for_timeout(300)
    assert asked == ["beforeunload"] and "/helpers" in page.url
    expect(job).to_have_value("Short.")
