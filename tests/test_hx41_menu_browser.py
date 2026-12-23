"""HX-41: the chat's ⋯ menu in groups, and notices that leave the message box free."""

from __future__ import annotations

import pytest

from test_chat_layout_browser import chromium, pytestmark, server  # noqa: F401


@pytest.mark.parametrize("width,height", [(1280, 800), (390, 700), (360, 560)])
def test_the_menu_fits_and_a_notice_covers_no_control(chromium, server, width, height):  # noqa: F811
    browser, expect = chromium
    base, history = server
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch", title="Una conversación")["id"]
    history.append_message(tid, "user", "hola")
    context = browser.new_context(viewport={"width": width, "height": height}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        page.goto(f"{base}/chat?agent=codex&thread={tid}")
        page.locator("[data-chat-menu] summary").click()
        seen = page.evaluate("""() => {
            const menu = document.querySelector('.chat-menu-pop'), box = menu.getBoundingClientRect();
            const items = [...menu.querySelectorAll('.chat-menu-item')].filter(e => e.getClientRects().length);
            return {inside: box.left >= 0 && box.right <= document.documentElement.clientWidth && box.bottom <= innerHeight,
                    wide: menu.scrollWidth <= menu.clientWidth, icons: items.every(e => e.querySelector(':scope > .icon')),
                    oneLine: items.every(e => e.offsetHeight <= 46), low: Math.min(...items.map(e => e.offsetHeight)),
                    empty: [...menu.querySelectorAll('.chat-menu-group')].filter(g => g.getClientRects().length && ![...g.querySelectorAll('.chat-menu-item')].some(e => e.getClientRects().length)).length};
        }""")
        assert seen["inside"] and seen["wide"] and seen["icons"] and seen["oneLine"] and seen["empty"] == 0, seen
        assert seen["low"] >= (44 if width < 900 else 32)
        page.keyboard.press("Escape")
        page.evaluate("BatonNotify.toast('Conversación archivada.', {kind: 'info', action: {label: 'Deshacer', onClick() {}}})")
        notice = page.locator(".notify")
        expect(notice).to_be_visible()
        page.wait_for_timeout(300)
        clear = page.evaluate("""() => {
            const n = document.querySelector('.notify').getBoundingClientRect();
            return ['.chat-topbar', '[data-form]'].map(s => document.querySelector(s).getBoundingClientRect()).every(b => n.bottom <= b.top + 1 || n.top >= b.bottom - 1);
        }""")
        assert clear and page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        context.close()
