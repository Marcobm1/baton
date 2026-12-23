"""HX-111 in the browser: he begins from one of the six, changes it and saves it, and choosing one saves nothing."""

from __future__ import annotations

import pytest

from baton import aide_starts, aides
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx91_pages import desk  # noqa: F401
from test_hx108_aides import new
from test_hx108_pages import picture

pytestmark = browser_only
EN = STRINGS["en"]
STARTS = {one["id"]: one for one in aide_starts.every("en")}
WIDE = "Math.max(...[document.documentElement, ...document.querySelectorAll('.fl-runs, .hp-starts, .hp-begin, .fl-edit')].map(n => n.scrollWidth - n.clientWidth))"


def test_he_begins_from_one_and_nothing_is_saved_until_he_says(desk, huo):  # noqa: F811
    data = huo[0].state.ctx.settings.data_dir
    page, expect = desk(path="/helpers")
    cards = page.locator(".hp-starts a")
    expect(cards).to_have_count(6)
    cards.filter(has_text=STARTS["ci"]["name"]).press("Enter")
    name, job = page.get_by_label(EN["hp_f_name"], exact=True), page.get_by_label(EN["hp_f_job"])
    expect(name).to_have_value(STARTS["ci"]["name"])
    expect(job).to_have_value(STARTS["ci"]["job"])
    expect(page.get_by_role("radio", name=EN["hp_i_activity"])).to_be_checked()
    expect(page.locator('.hp-begin [aria-pressed="true"]')).to_have_text(STARTS["ci"]["name"])
    assert not aides.every(data)
    # He has written nothing yet, so leaving asks nothing, and "back" is the page he came from.
    page.go_back()
    expect(cards).to_have_count(6)
    page.go_forward()
    expect(name).to_have_value(STARTS["ci"]["name"])
    name.fill("Vigilante")
    page.get_by_role("button", name=EN["hp_save"]).click()
    expect(page.get_by_role("heading", name="Vigilante")).to_be_visible()
    one, = aides.every(data)
    assert (one.name, one.icon, one.job) == ("Vigilante", "activity", STARTS["ci"]["job"])


def test_another_one_changes_only_what_he_has_not_written(desk, huo):  # noqa: F811
    new(huo[0].state.ctx.settings.data_dir)
    page, expect = desk(path="/helpers?edit=new")
    expect(page.locator(".hp-starts")).to_have_count(0)                      # the cards are for whoever has none
    begin = page.locator(".hp-begin")
    name, job = page.get_by_label(EN["hp_f_name"], exact=True), page.get_by_label(EN["hp_f_job"])
    begin.get_by_role("button", name=STARTS["pr"]["name"]).click()
    expect(name).to_have_value(STARTS["pr"]["name"])
    job.fill("Look only at the ones of the login.")
    begin.get_by_role("button", name=STARTS["docs"]["name"]).click()
    expect(name).to_have_value(STARTS["docs"]["name"])
    expect(job).to_have_value("Look only at the ones of the login.")
    expect(page.get_by_role("radio", name=EN["hp_i_book"])).to_be_checked()
    expect(begin.locator('[aria-pressed="true"]')).to_have_text(STARTS["docs"]["name"])
    job.fill("")                                                             # emptied, it is filled again
    begin.get_by_role("button", name=STARTS["deps"]["name"]).click()
    expect(job).to_have_value(STARTS["deps"]["job"])
    page.goto(page.url.split("/helpers")[0] + f"/helpers?id={aides.every(huo[0].state.ctx.settings.data_dir)[0].id}&edit=1")
    expect(job).to_be_visible()
    expect(begin).to_have_count(0)                                           # the one he has is his already


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_they_fit_on_a_phone_and_on_a_desk(desk, huo, width, theme):  # noqa: F811
    page, expect = desk(width, "/helpers", f"localStorage.setItem('baton-theme', '{theme}')")
    cards = page.locator(".hp-starts a")
    expect(cards).to_have_count(6)
    assert page.evaluate(WIDE) <= 0
    assert min(page.evaluate("[...document.querySelectorAll('.hp-starts a')].map(n => n.offsetHeight)")) >= 44
    picture(page, f"starts-{theme}-{width}")
    cards.first.click()
    expect(page.locator(".hp-begin")).to_be_visible()
    assert page.evaluate(WIDE) <= 0
    assert width > 700 or min(page.evaluate("[...document.querySelectorAll('.hp-begin button')].map(n => n.offsetHeight)")) >= 44
    picture(page, f"begin-{theme}-{width}")
