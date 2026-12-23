"""HX-45: selecting in an answer, typing anywhere, what he sent before, and reading aloud."""

from __future__ import annotations

import pytest

from test_chat_layout_browser import chromium, pytestmark, server  # noqa: F401

# A device with three voices: one of its own per language, and one whose text would leave it.
VOICES = """
window.said = []; window.cut = 0;
const voices = [{name: 'Far', lang: 'es-ES', localService: false, default: true}, {name: 'Near', lang: 'es-ES', localService: true}, {name: 'Zira', lang: 'en-US', localService: true}];
window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
Object.defineProperty(window, 'speechSynthesis', {value: {getVoices: () => window.none ? voices.slice(0, 1) : voices, cancel() { window.cut++; }, speak(one) { said.push(one); },
  addEventListener() {}, removeEventListener() {}}});
"""


def _chat(browser, server, *messages, width=1280):  # noqa: F811
    base, history = server
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch", title="Manos")["id"]
    for n, text in enumerate(messages):
        history.append_message(tid, "assistant" if n % 2 else "user", text)
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    page = context.new_page()
    page.add_init_script(VOICES)
    page.faults = []
    page.on("pageerror", lambda e: page.faults.append(str(e)))
    page.goto(f"{base}/chat?agent=codex&thread={tid}")
    return context, page


def test_what_he_selects_can_be_quoted_or_heard(chromium, server):  # noqa: F811
    browser, expect = chromium
    context, page = _chat(browser, server, "hola", "La primera frase del texto. **Segunda** parte.\n\n```python\nx = 1\n```")
    try:
        bar, text = page.locator(".pick-bar"), page.locator(".msg-assistant .msg-body strong")
        expect(bar).to_be_hidden()
        text.dblclick()
        expect(bar).to_be_visible()
        place, word = bar.bounding_box(), text.bounding_box()
        assert place["y"] + place["height"] <= word["y"] or place["y"] >= word["y"] + word["height"]
        expect(bar.get_by_role("button", name="Preguntar aparte")).to_be_visible()
        bar.get_by_role("button", name="Leer").click()
        page.wait_for_function("said.length === 1")
        assert page.evaluate("said[0].text") == "Segunda" and page.evaluate("said[0].voice.localService") is True
        expect(bar).to_be_hidden()
        text.dblclick()
        bar.get_by_role("button", name="Citar").click()
        expect(page.locator("[data-text]")).to_have_value("> Segunda\n\n")
        page.locator("[data-text]").fill("")
        page.locator(".msg-user .msg-body").dblclick()                      # his own words: nothing to do with them
        page.wait_for_timeout(200)
        expect(bar).to_be_hidden()
        text.dblclick()
        expect(bar).to_be_visible()
        page.keyboard.press("Escape")
        expect(bar).to_be_hidden()
        assert page.faults == []
    finally:
        context.close()


def test_typing_and_pasting_anywhere_go_to_the_box(chromium, server):  # noqa: F811
    browser, expect = chromium
    context, page = _chat(browser, server, "hola", "Vale")
    try:
        box = page.locator("[data-text]")
        page.locator(".msg-assistant .msg-body").click()
        page.evaluate("document.activeElement.blur()")
        page.keyboard.type("ya va")
        expect(box).to_have_value("ya va")
        box.fill("")
        page.evaluate("document.activeElement.blur()")
        page.evaluate("navigator.clipboard.writeText('pegado')")
        page.keyboard.press("Control+v")
        expect(box).to_have_value("pegado")
        box.fill("")
        # Not from another field, nor the key that lists the keys.
        page.locator("[data-thread-search], .chat-sidebar input[type=search]").first.fill("x")
        page.keyboard.type("yz")
        expect(box).to_have_value("")
        page.evaluate("document.activeElement.blur()")
        page.keyboard.press("?")
        expect(page.locator(".keys-dialog")).to_be_visible()
        page.keyboard.type("abc")
        expect(box).to_have_value("")
        assert page.faults == []
    finally:
        context.close()


def test_the_arrow_brings_back_what_he_sent(chromium, server):  # noqa: F811
    browser, expect = chromium
    context, page = _chat(browser, server, "uno", "a", "dos\nlíneas", "b", "tres", "c")
    try:
        box = page.locator("[data-text]")
        box.focus()
        for key, value in (("ArrowUp", "tres"), ("ArrowUp", "dos\nlíneas"), ("ArrowUp", "uno"), ("ArrowUp", "uno"), ("ArrowDown", "dos\nlíneas"),
                           ("ArrowDown", "tres"), ("ArrowDown", ""), ("ArrowDown", "")):
            page.keyboard.press(key)
            expect(box).to_have_value(value)
        page.keyboard.press("ArrowUp")
        page.keyboard.type(" más")                                          # now it is his: the arrows move in it
        page.keyboard.press("ArrowUp")
        expect(box).to_have_value("tres más")
        assert page.faults == []
    finally:
        context.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_an_answer_is_read_with_a_voice_of_the_device(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    spanish = "## Título\n\nEsta es la respuesta, y no lleva el código.\n\n```python\nsecreto = 1\n```\n\n- una cosa\n- " + "palabra " * 60
    context, page = _chat(browser, server, "hola", spanish, "and", "This is the answer, and it is in English.", width=width)
    try:
        read = page.locator("[data-msg-read]")
        read.first.click()
        page.wait_for_function("said.length > 4")
        said = page.evaluate("said.map(u => u.text)")
        assert said[:3] == ["Título", "Esta es la respuesta, y no lleva el código.", "una cosa"] and "secreto" not in " ".join(said)
        assert max(map(len, said)) <= 220 and page.evaluate("new Set(said.map(u => u.voice.name)).size === 1 && said[0].voice.name === 'Near'")
        expect(read.first).to_have_attribute("aria-label", "Parar la lectura")
        page.evaluate("said.length = 0")
        read.nth(1).click()                                                 # another answer: the first one stops
        page.wait_for_function("said.length === 1")
        assert page.evaluate("said[0].voice.name") == "Zira"
        expect(read.first).to_have_attribute("aria-label", "Leer en voz alta")
        page.evaluate("said[0].onend()")
        expect(read.nth(1)).to_have_attribute("aria-label", "Leer en voz alta")
        page.evaluate("window.none = true; said.length = 0")
        read.first.click()                                                  # only a voice that sends the text away
        expect(page.locator(".notify")).to_contain_text("no tiene una voz propia")
        assert page.evaluate("said.length") == 0
        expect(read.first).to_have_attribute("aria-label", "Leer en voz alta")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and page.faults == []
    finally:
        context.close()
