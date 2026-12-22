"""HX-37 in a real browser: the chat from the keyboard, its list of keys, and the same commands in Ctrl+K."""

from __future__ import annotations

import re

from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401


def _threads(history, n: int) -> list[str]:
    out = []
    for i in range(n):
        out.append(history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch", folder_label="scratch", title=f"Hilo {i}")["id"])
        history.append_message(out[-1], "user", f"Hola {i}")
    return out[::-1]                                    # as the list shows them: the latest first


def test_he_moves_between_conversations_and_opens_what_he_needs(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    first, second, third = _threads(history, 3)
    context = browser.new_context(viewport={"width": 1400, "height": 860})
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(f"{base}/chat?agent=codex&thread={first}")
        page.locator(".msg-user").wait_for()
        page.keyboard.press("Alt+ArrowUp")              # nothing above
        page.keyboard.press("Alt+ArrowDown")
        page.wait_for_url(re.compile(second))
        page.locator("[data-text]").fill("a medias")
        page.keyboard.press("Alt+ArrowDown")            # also while he writes
        page.wait_for_url(re.compile(third))
        page.keyboard.press("Alt+ArrowUp")
        page.wait_for_url(re.compile(second))
        expect(page.locator("[data-text]")).to_have_value("a medias")
        page.keyboard.press("Control+Shift+KeyM")
        expect(page.locator("[data-cc-popover]")).to_be_visible()
        page.keyboard.press("Escape")
        page.keyboard.press("Control+KeyB")
        expect(page.locator(".thread-item").first).to_be_hidden()
        page.keyboard.press("Control+KeyB")
        expect(page.locator(".thread-item").first).to_be_visible()
        page.keyboard.press("Control+KeyP")
        expect(page.locator("#workbench .wb-search")).to_be_focused()
        page.keyboard.press("Control+Shift+KeyO")
        page.wait_for_url(lambda url: "thread=" not in url)
        assert faults == []
    finally:
        context.close()


def test_the_list_of_keys_and_the_palette_say_the_same(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    _threads(history, 1)
    context = browser.new_context(viewport={"width": 1400, "height": 860})
    try:
        page = context.new_page()
        page.goto(f"{base}/chat?agent=codex")
        page.locator("[data-text]").fill("¿Qué?")
        page.locator("[data-text]").press("?")          # he is writing
        expect(page.locator(".keys-dialog")).to_have_count(0)
        page.keyboard.press("Control+/")
        dialog = page.locator(".keys-dialog")
        expect(dialog).to_be_visible()
        said = {row.locator("dt").text_content(): "+".join(row.locator("kbd").all_text_contents()) for row in dialog.locator("dl > div").all()}
        assert len(said) == dialog.locator("dl > div").count() >= 14
        address = page.url
        page.keyboard.press("Alt+ArrowDown")            # under the dialog nothing moves
        assert page.url == address
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        assert not any(key.startswith("keys_") for key in said)
        page.keyboard.press("Control+KeyK")
        page.locator("#workspace-jump input").fill(">")
        rows = {row.locator("span").first.text_content(): row.locator("small").text_content() for row in page.locator("#jump-list a").all()}
        shared = {name: keys for name, keys in rows.items() if name in said}
        assert len(shared) >= 7 and all(said[name] == keys for name, keys in shared.items()), shared
        new = next(name for name, keys in shared.items() if keys == "Ctrl+Shift+O")
        page.locator("#workspace-jump input").fill(new)
        page.keyboard.press("Enter")
        expect(page.locator("#workspace-jump")).to_be_hidden()
        page.locator("body").evaluate("() => document.activeElement.blur()")
        page.keyboard.press("?")
        expect(dialog).to_be_visible()
    finally:
        context.close()
