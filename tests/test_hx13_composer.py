"""HX-13: a composer of one row on a phone once the chat has started, the effort beside the
model, and the actions of older answers out of the way."""

from __future__ import annotations

import pytest

from test_chat_layout_browser import chromium, pytestmark, server  # noqa: F401


def _chat(history):
    tid = history.create_thread(agent="codex", folder_key="scratch", title="Una charla")["id"]
    for n in (1, 2):
        history.append_message(tid, "user", f"pregunta {n}")
        history.append_message(tid, "assistant", f"respuesta {n}")
    return tid


def _open(browser, base, path, width, touch):
    context = browser.new_context(viewport={"width": width, "height": 780}, has_touch=touch, is_mobile=touch)
    page = context.new_page()
    page.set_default_timeout(5000)
    assert page.goto(base + path).ok
    return context, page


def _rows(page):
    """How many rows the visible controls of the composer take."""
    tops = page.locator("[data-form] :is(.cc-chip, .cc-send):visible").evaluate_all(
        "els => els.map(e => { const r = e.getBoundingClientRect(); return r.top + r.height / 2; })")
    return len({round(t / 12) for t in tops})


@pytest.mark.parametrize("width", [360, 390])
def test_phone_composer_is_one_row_and_says_the_folder_under_the_title(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    context, page = _open(browser, base, f"/chat?agent=codex&thread={_chat(history)}", width, True)
    try:
        chip = '[data-cc-chip="{}"]'.format
        expect(page.locator(".msg-assistant")).to_have_count(2)
        assert _rows(page) == 1
        expect(page.locator(chip("mode"))).to_be_in_viewport(ratio=1)          # permissions never fold away
        expect(page.locator(chip("agent"))).to_be_hidden()
        expect(page.locator("[data-chat-folder-badge]")).to_be_visible()
        assert page.locator("[data-form]").evaluate("e => e.offsetHeight") < 150
        options = page.locator("[data-chat-options]")
        expect(options).to_have_accessible_name("Opciones")
        options.tap()
        expect(page.locator(chip("agent"))).to_be_visible()
        expect(page.locator(chip("folder"))).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        # Every action of an answer can be hit with a finger, and has a name without its word.
        for act in page.locator(".msg-act:visible").all():
            box = act.bounding_box()
            assert box["width"] >= 44 and box["height"] >= 44
        expect(page.locator("[data-msg-copy]").first).to_have_accessible_name("Copiar")
    finally:
        context.close()


@pytest.mark.parametrize("width", [320, 360, 390])
def test_a_new_chat_on_a_phone_shows_agent_and_folder(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    context, page = _open(browser, server[0], "/chat?agent=codex", width, True)
    try:
        for name in ("agent", "model", "mode"):
            expect(page.locator(f'[data-cc-chip="{name}"]')).to_be_in_viewport(ratio=1)
        expect(page.locator("[data-empty-folder]")).to_be_in_viewport(ratio=1)     # the folder is in the question (HX-15)
        assert _rows(page) == (2 if width < 360 else 1)
        name = page.locator('[data-cc-chip="model"] .cc-chip-label')
        name.evaluate("el => el.textContent = 'GPT-6.2 Sol'")
        assert name.evaluate("el => el.clientWidth >= el.scrollWidth")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        context.close()


def test_older_answers_show_their_actions_only_when_pointed_at(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    context, page = _open(browser, base, f"/chat?agent=codex&thread={_chat(history)}", 1280, False)
    try:
        first, last = page.locator(".msg-assistant").first, page.locator(".msg-assistant").last
        expect(last.locator("[data-msg-copy]")).to_have_css("opacity", "1")
        page.mouse.move(5, 5)
        expect(first.locator("[data-msg-copy]")).to_have_css("opacity", "0")
        first.hover()
        expect(first.locator("[data-msg-copy]")).to_have_css("opacity", "1")
        page.mouse.move(5, 5)
        first.locator("[data-msg-copy]").focus()                   # and from the keyboard
        expect(first.locator("[data-msg-copy]")).to_have_css("opacity", "1")
    finally:
        context.close()
