"""Opt-in rendered check of GN-108 (BATON_VISUAL_SMOKE=1): typing in a chat on a phone.

On a touch screen Enter adds a line and only the send button sends; with a keyboard Enter
sends and Shift+Enter adds a line. While the composer has focus the phone tab bar steps
aside, so the header and the composer fit above the keyboard.
"""
import os

import pytest

import test_chat_browser as visual
import test_local_queue_browser as local
from test_chat_browser import ARTIFACTS

chromium = visual.chromium
chat_server = visual.chat_server      # the agents chat, with a fake Gemini
queue_server = local.queue_server     # the local chat, with a fake model server

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)


def _context(browser, layout, theme="light"):
    phone = layout == "phone"
    return browser.new_context(viewport={"width": 360 if phone else 1280, "height": 740 if phone else 900},
                               is_mobile=phone, has_touch=phone, color_scheme=theme, reduced_motion="reduce")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_phone_enter_adds_a_line_and_send_button_sends(chromium, chat_server, theme):
    browser, expect = chromium
    url, _ = chat_server
    context = _context(browser, "phone", theme)
    try:
        page = context.new_page()
        assert page.goto(url).ok
        composer, send = page.locator("[data-text]"), page.locator("[data-send]")
        expect(composer).to_have_attribute("enterkeyhint", "enter")
        expect(page.locator(".tab-bar")).to_be_visible()          # not typing: the tab bar is there

        composer.click()
        composer.fill("first line")
        composer.press("Enter")
        composer.press_sequentially("second line")
        expect(composer).to_have_value("first line\nsecond line")
        expect(page.locator(".msg-user")).to_have_count(0)        # Enter did not send

        # Typing: the tab bar steps aside; header and composer both stay on screen.
        expect(page.locator(".tab-bar")).to_be_hidden()
        expect(page.locator(".mobile-top")).to_be_in_viewport(ratio=1)
        expect(composer).to_be_in_viewport(ratio=1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"composer-typing-360-{theme}.png", animations="disabled")

        send.click()                                              # the button sends
        expect(page.locator(".msg-user")).to_have_count(1)
        expect(page.locator(".msg-user .msg-body")).to_contain_text("second line")
        expect(composer).to_have_value("")
        # Sending kept the field focused: no keyboard flicker, no tab bar jumping under the finger.
        assert page.evaluate("document.activeElement === document.querySelector('[data-text]')")
        expect(page.locator(".tab-bar")).to_be_hidden()

        page.locator(".mobile-loc").click()                       # leaving the field brings the tab bar back
        expect(page.locator(".tab-bar")).to_be_visible()
    finally:
        context.close()


def test_phone_ctrl_enter_still_sends_from_a_keyboard(chromium, chat_server):
    browser, expect = chromium
    url, _ = chat_server
    context = _context(browser, "phone")
    try:
        page = context.new_page()
        assert page.goto(url).ok
        composer = page.locator("[data-text]")
        composer.fill("sent with Ctrl+Enter")
        composer.press("Control+Enter")
        expect(page.locator(".msg-user")).to_have_count(1)
    finally:
        context.close()


def test_desktop_enter_sends_and_shift_enter_adds_a_line(chromium, chat_server):
    browser, expect = chromium
    url, _ = chat_server
    context = _context(browser, "desktop")
    try:
        page = context.new_page()
        assert page.goto(url).ok
        composer = page.locator("[data-text]")
        expect(composer).to_have_attribute("enterkeyhint", "send")
        composer.fill("one")
        composer.press("Shift+Enter")
        composer.press_sequentially("two")
        expect(composer).to_have_value("one\ntwo")
        expect(page.locator(".msg-user")).to_have_count(0)
        composer.press("Enter")
        expect(page.locator(".msg-user")).to_have_count(1)
        expect(composer).to_have_value("")
    finally:
        context.close()


@pytest.mark.parametrize("layout", ["phone", "desktop"])
def test_local_chat_follows_the_same_rule(chromium, queue_server, layout):
    browser, expect = chromium
    base, _ = queue_server
    context = _context(browser, layout)
    try:
        page = context.new_page()
        page.add_init_script("localStorage.setItem('baton-chat-agent', 'local');")
        assert page.goto(f"{base}/chat?agent=local").ok
        composer = page.locator("[data-text]")
        expect(composer).to_have_attribute("enterkeyhint", "enter" if layout == "phone" else "send")
        composer.fill("hello")
        composer.press("Enter")
        if layout == "phone":
            expect(composer).to_have_value("hello\n")
            expect(page.locator(".msg-user")).to_have_count(0)
            page.locator("[data-send]").click()
        expect(page.locator(".msg-user")).to_have_count(1)
        expect(page.locator(".msg-assistant .msg-body").last).to_have_text("answer to: hello", timeout=15_000)
    finally:
        context.close()
