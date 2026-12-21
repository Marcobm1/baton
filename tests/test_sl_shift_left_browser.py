"""Opt-in rendered check of SL shift-left cards in /chat and /notes (BATON_VISUAL_SMOKE=1)."""
import os

import pytest

from baton import shift_left
from test_chat_browser import ARTIFACTS, contrast_failures
import test_chat_workers_browser as workers_visual

chromium = workers_visual.chromium
worker_server = workers_visual.worker_server

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

ANSWER = """He añadido la comprobación.

SHIFT-LEFT: check | tests/test_lint.py | Ruff runs in the test suite, so a lint error fails pytest
SHIFT-LEFT: global | ~/.claude/CLAUDE.md | Run ruff check before saying a Python task is finished
SHIFT-LEFT: nota | global | Marco wants answers in Spanish"""


@pytest.mark.parametrize("layout,width,height", [("desktop", 1280, 900), ("mobile", 390, 844)])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_cards_show_the_rule_and_the_diff_and_apply_writes_it(chromium, worker_server, layout, width, height, theme):
    browser, expect = chromium
    base, tid, ctx, _desktop = worker_server
    home = shift_left.default_home()
    (home / ".claude").mkdir(exist_ok=True)
    claude = home / ".claude" / "CLAUDE.md"
    claude.write_text("# Mine\n", encoding="utf-8")
    history = ctx.chat_history
    history.append_message(tid, "user", "Te dije que pasaras ruff. Shift left.")
    history.append_message(tid, "assistant", ANSWER)
    rows = ctx.shift_left.record(shift_left.parse(ANSWER), source="chat", ref=tid, agent="codex")
    for row in rows:
        history.append_message(tid, "system", row["rule"], meta=f"shift-left:{row['id']}")
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert page.goto(f"{base}/chat?agent=codex&thread={tid}").ok
        page.locator("[data-chat-options]").click()
        expect(page.locator("[data-shift-left]")).to_be_visible()
        cards = page.locator(".sl-card")
        expect(cards).to_have_count(3)
        # The lines are cards, not text of the answer.
        expect(page.locator(".msg-assistant").last).not_to_contain_text("SHIFT-LEFT")
        expect(page.locator(".msg-assistant").last).to_contain_text("He añadido la comprobación.")
        expect(cards.nth(0)).to_contain_text("Aplicada por el agente")
        glob = cards.nth(1)
        expect(glob.locator(".sl-diff")).to_contain_text("+- Run ruff check before saying a Python task is finished")
        expect(cards.nth(2).locator(".note-proposal textarea")).to_have_value("Marco wants answers in Spanish")
        ARTIFACTS.mkdir(exist_ok=True)
        glob.scroll_into_view_if_needed()
        page.screenshot(path=ARTIFACTS / f"shift-left-chat-{layout}-{theme}.png", animations="disabled")
        failures = contrast_failures(page, "shift-left")
        assert claude.read_text(encoding="utf-8") == "# Mine\n"                  # nothing without a click
        glob.get_by_role("button", name="Retocar").click()
        expect(glob.locator(".sl-edit-rule")).to_be_visible()
        glob.get_by_role("button", name="Aplicar").click()
        expect(glob.locator(".sl-state")).to_have_text("Aplicada")
        assert "- Run ruff check before saying a Python task is finished" in claude.read_text(encoding="utf-8")
        # /notes lists them; the written rule is no longer a card.
        assert page.goto(f"{base}/notes").ok
        expect(page.locator(".sl-row")).to_have_count(3)
        expect(page.locator(".sl-list .note-proposal, .sl-list [data-sl-card]")).to_have_count(1)
        page.locator("#shift-left").scroll_into_view_if_needed()
        page.screenshot(path=ARTIFACTS / f"shift-left-notes-{layout}-{theme}.png", animations="disabled")
        assert not failures, failures
    finally:
        context.close()
