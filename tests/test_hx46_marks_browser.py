"""HX-46: a mark at the edge of a long conversation for each message he sent."""

from __future__ import annotations

from test_chat_layout_browser import chromium, pytestmark, server  # noqa: F401


def _thread(history, turns):
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch", title=f"Marcas {turns}")["id"]
    for n in range(turns):
        history.append_message(tid, "user", f"Pregunta <b>{n}</b>")
        history.append_message(tid, "assistant", f"Respuesta {n}.\n\n" + "Una frase del texto. " * 120)
    return tid


def test_each_message_has_its_mark_and_a_press_goes_to_it(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    long, short = _thread(history, 30), _thread(history, 3)
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    try:
        page = context.new_page()
        faults = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(f"{base}/chat?agent=codex&thread={long}")
        marks = page.locator(".chat-marks button")
        expect(marks).to_have_count(30)
        expect(marks.nth(29)).to_have_attribute("aria-current", "true")          # it opens at its end
        assert page.locator(".chat-marks").bounding_box()["height"] <= 800 * .62
        marks.nth(4).hover()
        card = page.locator(".mark-card")
        expect(card).to_contain_text("Pregunta <b>4</b>")
        expect(card).to_contain_text("Respuesta 4. Una frase")
        marks.nth(4).click()
        page.wait_for_timeout(300)
        top = page.evaluate("document.querySelectorAll('.msg-user')[4].getBoundingClientRect().top - document.querySelector('[data-chat-scroll]').getBoundingClientRect().top")
        assert 0 <= top <= 40, top
        expect(marks.nth(4)).to_have_attribute("aria-current", "true")
        expect(page.locator(".chat-marks [aria-current]")).to_have_count(1)
        # With the keyboard: one stop, and the arrows inside.
        marks.nth(29).focus()
        page.keyboard.press("ArrowUp")
        expect(marks.nth(28)).to_be_focused()
        assert page.evaluate("[...document.querySelectorAll('.chat-marks button')].filter(b => b.tabIndex === 0).length") == 1
        page.locator(f'.thread-link[href*="{short}"]').click()                   # a short one has none
        expect(page.locator(".msg-user")).to_have_count(3)
        expect(page.locator(".chat-marks")).to_be_hidden()
        page.locator(f'.thread-link[href*="{long}"]').click()
        expect(marks).to_have_count(30)
        page.set_viewport_size({"width": 1000, "height": 800})                  # nor one without room beside its text
        assert page.evaluate("document.querySelector('[data-log]').getBoundingClientRect().left - document.querySelector('[data-chat-root]').getBoundingClientRect().left") < 44
        expect(page.locator(".chat-marks")).to_be_hidden()
        assert faults == []
    finally:
        context.close()


def test_a_phone_has_none(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    context = browser.new_context(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
    try:
        page = context.new_page()
        page.goto(f"{base}/chat?agent=codex&thread={_thread(history, 6)}")
        expect(page.locator(".msg-user")).to_have_count(6)
        expect(page.locator(".chat-marks")).to_have_count(0)
    finally:
        context.close()
