"""HX-122 in the browser: on its page he chooses what wakes a helper, and each one says what it is."""

from __future__ import annotations

import pytest

from baton import recurring as rc
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx91_pages import desk  # noqa: F401
from test_hx108_aides import new
from test_hx108_pages import picture

pytestmark = browser_only


@pytest.mark.parametrize(("lang", "width"), [("en", 1440), ("es", 390)])
def test_he_chooses_what_wakes_it(desk, huo, lang, width):  # noqa: F811
    ctx, t = huo[0].state.ctx, STRINGS[lang]
    ctx.speak(lang)
    one = new(ctx.settings.data_dir, folder_key="marco/web")
    page, expect = desk(width, f"/helpers?id={one}")
    box = page.locator(".hp-times")
    for starts, hint in (("checks", "hp_t_on_checks"), ("task", "hp_t_on_task"), ("merged", "hp_t_opened")):
        box.get_by_role("button", name=t["hp_time_add"]).click()
        box.get_by_label(t["hp_t_text"]).fill(f"Look at it: {starts}.")
        pick = box.get_by_label(t["hp_t_starts"])
        pick.focus()
        pick.select_option(label=t["hp_t_" + starts])
        expect(box).to_contain_text(t[hint])
        expect(box.get_by_label(t["rt_time"], exact=True)).to_have_count(0)
        picture(page, f"wake-{starts}-{width}")
        box.get_by_role("button", name=t["hp_save"]).click()
        expect(box.get_by_role("listitem").filter(has_text=f"Look at it: {starts}.")).to_contain_text(t["rt_when_" + starts] % "marco/web")
    picture(page, f"wakes-{width}")
    assert sorted(x.opened for x in ctx.recurring.of_aide(one)) == ["checks", "merged", "task"]
    assert all(x.timing == rc.OPENED and x.repo == "marco/web" and x.enabled for x in ctx.recurring.of_aide(one))
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
