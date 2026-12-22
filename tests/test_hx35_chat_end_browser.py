"""HX-35: a chat opens at its very end, and stays there while the page finishes."""

from __future__ import annotations

import pytest

from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401

LEFT = "(() => { const s = document.querySelector('[data-chat-scroll]'); return Math.round(s.scrollHeight - s.clientHeight - s.scrollTop) })()"
GROW = "(() => { const d = document.createElement('div'); d.style.height = '%dpx'; document.querySelector('[data-log]').append(d) })()"


@pytest.mark.parametrize("width", [1280, 390])
def test_what_arrives_late_does_not_leave_the_end_out_of_sight(chromium, server, width):  # noqa: F811
    browser, _expect = chromium
    base, history = server
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch",
                                folder_label="scratch", title="Avisos")["id"]
    for n in range(14):
        history.append_message(tid, "user", f"Pregunta {n}")
        history.append_message(tid, "assistant", "Una frase del texto. " * 60)
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        page.goto(f"{base}/chat?agent=codex&thread={tid}")
        page.locator(".msg-assistant").last.wait_for()
        page.wait_for_timeout(300)
        assert page.evaluate(LEFT) <= 1
        page.evaluate(GROW % 240)                   # a card that gets its buttons
        page.wait_for_timeout(200)
        assert page.evaluate(LEFT) <= 1
        # He opens something near the end: what grows now stays below, and the page does not move.
        page.locator(".msg-user .msg-body").last.click()
        before = page.evaluate("document.querySelector('[data-chat-scroll]').scrollTop")
        page.evaluate(GROW % 240)
        page.wait_for_timeout(200)
        assert page.evaluate("document.querySelector('[data-chat-scroll]').scrollTop") == before
        assert page.evaluate(LEFT) >= 200
    finally:
        context.close()
