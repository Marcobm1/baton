"""HX-107: what he changes in Settings stays as he left it. In a file of its own: a page whose requests are held has no
cache, and the tests of "back" in `test_hx91_pages.py` need it."""

from __future__ import annotations

from baton import own_settings
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx91_pages import desk  # noqa: F401

pytestmark = browser_only
EN = STRINGS["en"]


def test_of_two_changes_on_their_way_the_last_one_stays(desk, huo):  # noqa: F811
    """The first one takes long to arrive: it must not write over the second (HX-107)."""
    page, expect = desk(path="/settings#s-chats")
    own, held = page.locator("#own-chat_snooze"), []
    lines, said = own.locator(".st-moment"), own.get_by_role("status")
    page.route("**/api/chat-snooze", lambda route: route.continue_() if held else held.append(route))
    with page.expect_request("**/api/chat-snooze"):
        lines.nth(1).get_by_label(EN["ls_m_at"]).fill("07:15")
        lines.nth(1).get_by_label(EN["ls_m_at"]).blur()
    lines.nth(2).get_by_role("button", name=EN["ls_m_out"]).click()
    expect(lines).to_have_count(3)
    late = held[0].request.post_data
    with page.expect_response(lambda got: got.request.post_data == late):
        held[0].continue_()
    expect(said).to_have_text(EN["ls_m_saved"])
    assert own_settings.get(huo[0].state.ctx.settings.data_dir, "chat_snooze").split() == "in 60 day 0 07:15 week 1 09:00".split()
