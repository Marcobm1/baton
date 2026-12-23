"""HX-109 in the browser: he schedules a helper from its page, and what it does by itself is there with its switch."""

from __future__ import annotations

import pytest

from baton import db, recurring as rc
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx91_pages import desk  # noqa: F401
from test_hx108_aides import new
from test_hx108_pages import own, picture

pytestmark = browser_only
EN = STRINGS["en"]
LOOK = "document.dispatchEvent(new Event('visibilitychange'))"
OPENED = {"id": "0000beef", "title": "Review it", "details": "Review it. Say what is risky and why.", "timing": rc.OPENED, "opened": "pr", "repo": "marco/web", "weekly_cap": 12}


def add(ctx, one, **more):
    ctx.recurring.save(rc.Template(**{"id": "a1b2c3d4", "title": "Look at what is open", "details": "Look at what is open", "repo": "", "base": "", "agent": "claude-code", "kind": rc.CHAT,
                                      "folder": "scratch", "aide_id": one, "at": "08:30", **more}))


def test_he_schedules_one_and_what_he_writes_stays(desk, huo):  # noqa: F811
    ctx = huo[0].state.ctx
    one = new(ctx.settings.data_dir)
    page, expect = desk(path=f"/helpers?id={one}")
    box = page.locator(".hp-times")
    expect(box).to_contain_text(EN["hp_times_none"])
    box.get_by_role("button", name=EN["hp_time_add"]).click()
    words = box.get_by_label(EN["hp_t_text"])
    expect(words).to_be_focused()
    expect(box.get_by_label(EN["hp_t_starts"])).to_have_count(0)             # its project is on no GitHub
    words.fill("Look at what is open and tell me what needs me.")
    box.get_by_role("button", name=EN["rt_more_times"]).click()
    hours = box.get_by_label(EN["rt_time"], exact=True)
    expect(hours).to_have_count(2)
    expect(hours.nth(1)).to_be_focused()
    hours.nth(1).fill("18:15")
    box.get_by_label(EN["rt_day_4"]).uncheck()
    picture(page, "times-form")
    own(huo, one, "PR 7")                                                    # a look at the server does not touch what he writes
    page.evaluate(LOOK)
    expect(page.locator(".hp-rows")).to_contain_text("PR 7")
    expect(words).to_have_value("Look at what is open and tell me what needs me.")
    page.once("dialog", lambda ask: ask.dismiss())                           # nor does he lose it without knowing
    page.get_by_role("link", name=EN["hp_new"]).click()
    expect(words).to_be_visible()
    box.get_by_role("button", name=EN["hp_save"]).click()
    expect(box.get_by_role("listitem")).to_contain_text("Mon, Tue, Wed, Thu · 09:00, 18:15")
    expect(box.get_by_role("button", name=EN["hp_time_add"])).to_be_visible()
    saved, = ctx.recurring.of_aide(one)
    assert (saved.at, saved.weekdays, saved.enabled) == ("09:00 18:15", (0, 1, 2, 3), True)


def test_its_switch_its_menu_and_the_way_from_scheduled(desk, huo):  # noqa: F811
    ctx = huo[0].state.ctx
    one = new(ctx.settings.data_dir, folder_key="marco/web")
    add(ctx, one)
    add(ctx, one, **OPENED)
    page, expect = desk(path=f"/helpers?id={one}")
    box = page.locator(".hp-times")
    switch = box.get_by_role("switch", name="Look at what is open")
    expect(switch).to_be_checked()
    switch.press("Space")
    expect(switch).not_to_be_checked()
    expect(switch).to_be_focused()                                           # the row was drawn again under the keyboard
    assert not ctx.recurring.get("a1b2c3d4").enabled
    more = box.get_by_role("button", name=f"{EN['hp_more']}: Review it")
    more.click()
    expect(page.get_by_role("menuitem", name=EN["rt_run_now"])).to_have_count(0)            # there is nothing to review without one
    page.get_by_role("menuitem", name=EN["hp_edit"]).click()
    expect(box.get_by_label(EN["hp_t_starts"])).to_have_value("pr")
    expect(box.get_by_label(EN["rt_cap"])).to_have_value("12")
    picture(page, "times-opened")
    box.get_by_role("button", name=EN["hp_cancel"]).click()
    expect(more).to_be_focused()
    # From Scheduled, its row leads here with the form open.
    page.goto(page.url.split("/helpers")[0] + "/tasks/recurring")
    line = page.locator("#tpl-a1b2c3d4")
    expect(line.get_by_role("link", name="Revisor")).to_be_visible()
    picture(page, "scheduled")
    line.locator("summary").first.click()
    line.get_by_role("link", name=EN["rt_edit_link"]).click()
    expect(box.get_by_label(EN["hp_t_text"])).to_have_value("Look at what is open")
    assert "when=" not in page.url
    box.get_by_role("button", name=EN["hp_cancel"]).click()
    box.get_by_role("button", name=f"{EN['hp_more']}: Look at what is open").click()
    page.get_by_role("menuitem", name=EN["hp_delete"]).click()
    expect(box.get_by_role("listitem")).to_have_count(1)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [390, 1440])
def test_it_fits(desk, huo, width, theme):  # noqa: F811
    ctx = huo[0].state.ctx
    one = new(ctx.settings.data_dir, folder_key="marco/web")
    add(ctx, one, title="Look at what is open and tell me what needs me today")
    add(ctx, one, **OPENED, enabled=False)
    with db.connect(ctx.settings.data_dir) as conn:
        ctx.recurring._record(conn, "0000beef", rc.PAUSED, reason="rt_why_folder")
    own(huo, one, "PR 7", "PR 8")
    page, expect = desk(width, path=f"/helpers?id={one}", before=f"localStorage.setItem('huo-theme', '{theme}')", color_scheme=theme)
    box = page.locator(".hp-times")
    expect(box.get_by_role("listitem")).to_have_count(2)
    expect(box.locator(".is-bad")).to_contain_text(EN["rt_why_folder"])
    picture(page, f"times-{theme}-{width}")
    fits = """() => [document.documentElement, ...document.querySelectorAll('.hp-times, .hp-times *')].filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX === 'visible' && e.clientWidth)
        .map(e => e.className || e.tagName).slice(0, 5)"""
    assert page.evaluate(fits) == []
    if width == 390:
        small = "() => [...document.querySelectorAll('.hp-times button')].filter(b => b.offsetHeight < 44).map(b => b.dataset.key || b.textContent)"
        assert page.evaluate(small) == []
    box.get_by_role("button", name=EN["hp_time_add"]).click()
    expect(box.get_by_label(EN["hp_t_starts"])).to_be_visible()
    picture(page, f"times-form-{theme}-{width}")
    assert page.evaluate(fits) == []
