"""HX-81 in a browser: a shortcut changed on /settings is the one the chat reads; F6; and the new keys."""

from __future__ import annotations

import re

import pytest

from test_chat_browser import chromium  # noqa: F401
from test_hx10_pin_archive import server  # noqa: F401
from test_hx37_keys_browser import _threads


@pytest.fixture
def tab(chromium, server):  # noqa: F811
    browser, _ = chromium
    context = browser.new_context(viewport={"width": 1400, "height": 860})
    page = context.new_page()
    page.faults = []
    page.on("pageerror", lambda e: page.faults.append(str(e)))
    yield page
    context.close()


def test_he_changes_one_and_the_chat_reads_the_new_one(chromium, server, tab):  # noqa: F811
    _, expect = chromium
    base, history = server
    _threads(history, 2)
    tab.goto(f"{base}/settings#key-list")
    row = tab.locator("#key-list")
    expect(row).to_be_in_viewport()
    row.get_by_role("button", name="Cambiar").click()
    waiting = row.locator(".is-waiting")
    expect(waiting).to_be_focused()
    tab.keyboard.press("x")                                  # a letter alone is for writing
    expect(waiting).to_contain_text("Con Ctrl o Alt")
    tab.keyboard.press("Escape")
    expect(row.locator("kbd")).to_have_text(["Ctrl", "B"])
    row.get_by_role("button", name="Cambiar").click()
    tab.keyboard.press("Control+Shift+KeyM")                 # it was of another
    expect(tab.locator(".notify")).to_contain_text("Modelo y esfuerzo")
    expect(row.locator("kbd")).to_have_text(["Ctrl", "Shift", "M"])
    expect(tab.locator("#key-model")).to_contain_text("Sin teclas")
    tab.goto(f"{base}/chat?agent=codex")
    expect(tab.locator(".thread-item").first).to_be_visible()
    tab.keyboard.press("Control+KeyB")
    expect(tab.locator(".thread-item").first).to_be_visible()
    tab.keyboard.press("Control+Shift+KeyM")
    expect(tab.locator(".thread-item").first).to_be_hidden()
    tab.keyboard.press("Control+/")
    said = {r.locator("dt").text_content(): "+".join(r.locator("kbd").all_text_contents()) for r in tab.locator(".keys-dialog dl > div").all()}
    assert said["Mostrar u ocultar la lista"] == "Ctrl+Shift+M" and "Modelo y esfuerzo" not in said
    tab.locator(".keys-dialog a").click()
    tab.wait_for_url("**/settings#s-keys")
    tab.get_by_role("button", name="Todos como vienen").click()
    expect(tab.locator("#key-list kbd")).to_have_text(["Ctrl", "B"])
    expect(tab.locator("[data-keys-reset]")).to_be_hidden()
    assert tab.faults == []


def test_the_keys_of_the_open_conversation(chromium, server, tab):  # noqa: F811
    _, expect = chromium
    base, history = server
    first, second, third = _threads(history, 3)
    tab.goto(f"{base}/chat?agent=codex&thread={first}")
    tab.locator(".msg-user").wait_for()
    tab.keyboard.press("Alt+3")
    tab.wait_for_url(re.compile(third))
    tab.keyboard.press("Control+Shift+KeyP")
    expect(tab.locator(f'[data-thread-id="{third}"] .thread-pin, .thread-group[data-group="pinned"]').first).to_be_visible()
    tab.keyboard.press("F2")
    expect(tab.locator(".rename-input")).to_be_focused()
    tab.keyboard.press("Escape")
    tab.keyboard.press("Control+Shift+KeyS")
    expect(tab.locator(f'[data-thread-id="{third}"]')).to_have_count(0)
    tab.keyboard.press("Control+KeyZ")
    expect(tab.locator(f'[data-thread-id="{third}"]')).to_have_count(1)
    assert tab.faults == []


def test_f6_goes_from_one_part_to_the_next(chromium, server, tab):  # noqa: F811
    _, expect = chromium
    base, history = server
    first = _threads(history, 2)[0]
    tab.goto(f"{base}/chat?agent=codex&thread={first}")
    tab.locator(".msg-user").wait_for()
    text = tab.locator("[data-text]")
    text.focus()
    tab.keyboard.press("Shift+F6")
    expect(tab.locator("[data-log]")).to_be_focused()
    tab.keyboard.press("Shift+F6")
    expect(tab.locator('.thread-link[aria-current="page"]')).to_be_focused()
    tab.keyboard.press("F6")
    tab.keyboard.press("F6")
    expect(text).to_be_focused()
    tab.goto(f"{base}/tasks")
    tab.keyboard.press("F6")
    expect(tab.locator('.rail a[aria-current="page"]')).to_be_focused()          # HX-126: the places, his conversations, the page
    tab.keyboard.press("F6")
    assert tab.evaluate("document.activeElement.closest('.chat-sidebar') !== null")
    tab.keyboard.press("F6")
    expect(tab.locator("main")).to_be_focused()
    tab.keyboard.press("Control+Comma")
    tab.wait_for_url("**/settings")
    assert tab.faults == []


def test_the_list_drawn_again_keeps_the_row_he_is_on(chromium, server, tab):  # noqa: F811
    _, expect = chromium
    base, history = server
    first = _threads(history, 2)[0]
    tab.goto(f"{base}/chat?agent=codex&thread={first}")
    mine = tab.locator(f'.thread-item[data-thread-id="{first}"] .thread-link')
    expect(tab.locator(".thread-item")).to_have_count(2)
    mine.focus()
    late = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch", title="Nueva")["id"]
    history.append_message(late, "user", "x")
    tab.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
    expect(tab.locator(".thread-item")).to_have_count(3)
    expect(mine).to_be_focused()
    assert tab.faults == []


def test_enter_can_start_a_line(chromium, server, tab):  # noqa: F811
    _, expect = chromium
    base, _history = server
    tab.goto(f"{base}/settings#own-chat_enter")
    tab.get_by_label("Enter en el mensaje").select_option("line")
    tab.wait_for_url("**own=chat_enter**")
    tab.goto(f"{base}/chat?agent=codex")
    text = tab.locator("[data-text]")
    text.fill("uno")
    text.press("End")
    text.press("Enter")
    tab.keyboard.type("dos")
    expect(text).to_have_value("uno\ndos")
    expect(tab.locator("[data-status-text]")).to_contain_text("Ctrl+Intro enviar")
    with tab.expect_request(lambda r: r.method == "POST" and "/api/agents" in r.url):
        text.press("Control+Enter")
    assert tab.faults == []
