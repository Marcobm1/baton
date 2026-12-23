"""HX-110 in the browser: a helper looks around, and he starts, dismisses or brings back what it proposes."""

from __future__ import annotations

import json

import pytest

from baton import aide_looks as al, aides, recurring as rc
from baton.aide_looks import Proposal
from baton.i18n import STRINGS
from test_agents_phase2 import _wait
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx91_pages import desk  # noqa: F401
from test_hx108_aides import new
from test_hx108_pages import own, picture

pytestmark = browser_only
EN = STRINGS["en"]
LOOK = "document.dispatchEvent(new Event('visibilitychange'))"
SOME = [
    Proposal("Fix the two checks that fail on #554", "They have been red since this morning, and nobody has looked at them.", "Look at why the checks of #554 fail and fix it.", "https://github.com/marco/web/pull/554"),
    Proposal("Bring the installation guide up to date", "It still says that Node 20 is needed.", "Go through docs/install.md against package.json and correct what is old.\nShow me the change before you commit."),
    Proposal("Write the test that is missing for the login", "The last change of the session has none.", "Write a test for the session that lasts 30 days."),
]


def saying(ctx, answer):
    folder = next(f["path"] for f in ctx.chat_folders() if f["key"] == "scratch")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".look.json").write_text(json.dumps(answer), encoding="utf-8")


def test_he_asks_it_to_look_and_begins_one(desk, huo):  # noqa: F811
    ctx = huo[0].state.ctx
    one = new(ctx.settings.data_dir)
    saying(ctx, [{"title": p.title, "why": p.why, "ask": p.ask, "link": ""} for p in SOME])
    page, expect = desk(path=f"/helpers?id={one}")
    box = page.locator(".hp-props")
    expect(box).to_contain_text(EN["hp_props_none"])
    picture(page, "props-none")
    box.get_by_role("button", name=EN["hp_look"]).click()
    here = box.get_by_role("button", name=EN["hp_look_here"])                # there is no container: it says so, and it is his to say
    expect(here).to_be_visible()
    picture(page, "props-place")
    here.click()
    expect(box.get_by_role("status")).to_contain_text(EN["hp_looking"])
    page.evaluate(LOOK)
    expect(box.get_by_role("listitem")).to_have_count(3, timeout=20_000)
    expect(page.locator(".fl-list")).to_contain_text(EN["hp_proposed_n"].replace("{n}", "3"))
    box.get_by_role("link", name=f"{EN['hp_start']}: {SOME[1].title}").click()
    words = page.locator("[data-text]")
    expect(words).to_have_value(SOME[1].ask)
    expect(page.locator(".linked-prompt-note")).to_contain_text(EN["hp_start_note"])
    picture(page, "props-start")
    assert len([p for p in al.every(ctx.settings.data_dir, one) if p.state == al.OPEN]) == 3               # looking at it begins nothing
    page.locator('[data-mode][value="host"]').evaluate("e => { e.checked = true; e.dispatchEvent(new Event('change', {bubbles: true})); }")
    words.press("Enter")
    _wait(lambda: any(p.state == al.STARTED for p in al.every(ctx.settings.data_dir, one)))
    _wait(lambda: ctx.chat_history.list_threads(aided=True))
    assert [p.title for p in al.every(ctx.settings.data_dir, one) if p.state == al.STARTED] == [SOME[1].title]
    page.goto(page.url.split("/chat")[0] + f"/helpers?id={one}")
    expect(box.get_by_role("listitem")).to_have_count(2)


def test_what_he_dismisses_goes_and_can_come_back_with_the_keyboard(desk, huo):  # noqa: F811
    data = huo[0].state.ctx.settings.data_dir
    one = new(data)
    al.take(data, one, SOME)
    page, expect = desk(path=f"/helpers?id={one}")
    box = page.locator(".hp-props")
    expect(box.get_by_role("link", name="#554", exact=True)).to_have_attribute("href", SOME[0].link)
    box.get_by_role("button", name=f"{EN['hp_dismiss']}: {SOME[0].title}").press("Enter")
    expect(box.get_by_role("listitem")).to_have_count(2)
    expect(box.get_by_role("button", name=f"{EN['hp_dismiss']}: {SOME[1].title}")).to_be_focused()         # the next one, not the top of the page
    page.get_by_role("button", name=EN["tm_undo"], exact=True).click()
    expect(box.get_by_role("listitem")).to_have_count(3)
    box.get_by_role("button", name=f"{EN['hp_dismiss']}: {SOME[2].title}").click()
    fold = box.get_by_role("button", name=EN["hp_dismissed_n"].replace("{n}", "1"))
    fold.press("Enter")
    expect(fold).to_have_attribute("aria-expanded", "true")
    expect(fold).to_be_focused()
    box.get_by_role("button", name=f"{EN['hp_bring_back']}: {SOME[2].title}").click()
    expect(fold).to_have_count(0)
    expect(box.get_by_role("listitem")).to_have_count(3)


def test_he_gives_it_a_time_to_look(desk, huo):  # noqa: F811
    ctx = huo[0].state.ctx
    one = new(ctx.settings.data_dir, folder_key="marco/web")
    page, expect = desk(path=f"/helpers?id={one}")
    box = page.locator(".hp-times")
    box.get_by_role("button", name=EN["hp_time_add"]).click()
    box.get_by_label(EN["hp_t_starts"]).select_option("pr")
    does = box.get_by_label(EN["hp_t_does"])
    does.select_option("look")
    expect(box.get_by_label(EN["hp_t_starts"])).to_be_hidden()               # it looks at an hour, not at one that is opened
    expect(box.get_by_label(EN["hp_t_focus"])).to_have_value("")
    expect(box.get_by_label(EN["rt_time"], exact=True)).to_be_visible()
    picture(page, "props-time")
    box.get_by_role("button", name=EN["hp_save"]).click()
    expect(box.get_by_role("listitem")).to_contain_text(EN["hp_t_look"])
    saved, = ctx.recurring.of_aide(one)
    assert (saved.look, saved.details, saved.timing) == (True, "", rc.DAYS)


def test_who_cannot_look_says_it_and_offers_nothing(desk, huo):  # noqa: F811
    one = aides.save(huo[0].state.ctx.settings.data_dir, {"name": "Gema", "icon": "book", "job": "Docs.", "agent": "gemini", "model": "", "effort": "", "folder_key": "scratch", "asks": "each"})
    page, expect = desk(path=f"/helpers?id={one}")
    expect(page.locator(".hp-props")).to_contain_text(EN["hp_err_reader"])
    expect(page.get_by_role("button", name=EN["hp_look"])).to_have_count(0)
    page.locator(".hp-times").get_by_role("button", name=EN["hp_time_add"]).click()
    expect(page.locator(".hp-times").get_by_label(EN["hp_t_text"])).to_be_focused()
    expect(page.locator(".hp-times").get_by_label(EN["hp_t_does"])).to_have_count(0)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [390, 1440])
def test_it_fits(desk, huo, width, theme):  # noqa: F811
    data = huo[0].state.ctx.settings.data_dir
    one = new(data)
    al.take(data, one, [*SOME, Proposal("Quitar lo viejo", "Sobra.", "Quítalo.")])
    al.decide(data, one, al.every(data, one)[-1].id, al.DISMISSED)
    own(huo, one, "PR 7")
    page, expect = desk(width, path=f"/helpers?id={one}", before=f"localStorage.setItem('huo-theme', '{theme}')", color_scheme=theme)
    box = page.locator(".hp-props")
    expect(box.get_by_role("listitem")).to_have_count(3)
    picture(page, f"props-{theme}-{width}")
    fits = """() => [document.documentElement, ...document.querySelectorAll('.hp-props, .hp-props *')].filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX === 'visible' && e.clientWidth)
        .map(e => e.className || e.tagName)"""
    assert page.evaluate(fits) == []
    if width == 390:
        assert page.evaluate("() => [...document.querySelectorAll('.hp-props :is(button, .btn)')].filter(e => e.getBoundingClientRect().height < 43).map(e => e.textContent)") == []
