"""UX-03. Check the browser layout and keyboard route on both sides of the layout switch."""

from contextlib import closing

import pytest

from test_chat_layout_browser import chromium, pytestmark  # noqa: F401
from test_hx145_picker import CHIP, workspace  # noqa: F401


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_model_menu_layout_and_keyboard(chromium, workspace, width, theme):  # noqa: F811
    browser, expect = chromium
    mobile = width < 600
    with closing(browser.new_page(viewport={"width": width, "height": 900}, color_scheme=theme,
                                  reduced_motion="reduce", has_touch=mobile, is_mobile=mobile)) as page:
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        assert page.goto(workspace + "/chat?agent=codex").ok
        greeting = page.locator("[data-empty]")
        expect(greeting).to_be_visible()
        page.locator(CHIP).click()
        expect(greeting).to_have_css("visibility", "visible" if mobile else "hidden")
        pop = page.locator("[data-cc-popover]")
        assert not errors
        pop.locator(".cc-pop-star").first.click()
        fav = pop.locator('[data-provider="fav"]')
        expect(fav).to_be_visible()
        page.evaluate("document.fonts.ready")
        assert pop.evaluate("""el => {
            const rect = el.getBoundingClientRect();
            return rect.left >= 0 && rect.right <= innerWidth && rect.top >= 0 && el.scrollWidth <= el.clientWidth;
        }""")
        if not mobile:
            assert pop.evaluate("""el => {
                const box = cls => el.querySelector(cls).getBoundingClientRect();
                const rail = box('.cc-providers'), models = box('.cc-pop-body'), effort = box('.cc-pop-foot');
                return rail.right <= models.left && models.right <= effort.left && effort.width > 100;
            }""")
            expect(pop.locator(".cc-pop-star").last).to_have_css("opacity", "1")
            search = pop.locator(".cc-pop-search")
            search.press("ArrowRight")
            expect(pop.locator(".cc-pop-foot:not(.is-inline) .cc-pop-tab.is-active")).to_be_focused()
            page.keyboard.press("ArrowDown")
            expect(pop.locator(".cc-pop-tab:focus")).to_have_attribute("aria-pressed", "false")
            page.keyboard.press("ArrowLeft")
            expect(search).to_be_focused()
        fav.click()
        expect(pop.locator(".cc-pop-opt:visible")).to_have_count(1)
        pop.locator('[data-provider="codex"]').click()
        expect(pop.locator(".cc-pop-opt:visible")).to_have_count(2)
        page.keyboard.press("Escape")
        expect(page.locator(CHIP)).to_be_focused()
        expect(greeting).to_be_visible()
        assert not errors
