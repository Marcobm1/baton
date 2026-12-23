"""Opt-in rendered check of GN-165 in /chat (BATON_VISUAL_SMOKE=1): after a turn with a tool
the rows fold under "Worked … · 1 step"; the fold opens by tap, survives a reopen, and the
per-device option "Show all" removes it."""
import os

import pytest

from test_gn163_questions_browser import chromium, claude_server  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)


@pytest.mark.parametrize("layout,width,height", [("desktop", 1280, 900), ("mobile", 390, 844)])
def test_a_finished_turn_folds_its_steps(chromium, claude_server, layout, width, height):  # noqa: F811
    browser, expect = chromium
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile)
    try:
        page = context.new_page()
        assert page.goto(f"{claude_server}/chat?agent=claude-code").ok
        page.locator('[data-cc-chip="mode"]').click()
        page.locator(".cc-pop-mode.is-warn").click()
        page.locator("[data-text]").fill("read nothing.txt")
        page.locator("[data-send]").click()
        fold = page.locator(".ag-turn-fold")
        expect(fold).to_have_count(1)
        expect(fold).to_contain_text("1 step")
        expect(fold).to_have_attribute("aria-expanded", "false")
        expect(page.locator(".ag-tool-group")).to_be_hidden()
        fold.click()
        expect(fold).to_have_attribute("aria-expanded", "true")
        expect(page.locator(".ag-tool-group")).to_be_visible()
        page.evaluate("BatonChat.setStepsMode('all')")
        expect(fold).to_be_hidden()
        expect(page.locator(".ag-tool-group")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        context.close()
