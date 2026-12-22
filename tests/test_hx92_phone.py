"""HX-92: a photo straight from the phone's camera (e5), and text that runs from right to left (a4)."""

from __future__ import annotations

import base64

from baton.i18n import strings
from hx92_page import huo, new_page, shots  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium  # noqa: F401

EN = strings("en")
DOT = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


@browser_only
def test_the_phone_goes_straight_to_its_camera(chromium, huo):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        page = new_page(browser, base, "/chat?agent=claude-code", has_touch=True, is_mobile=True)
        page.set_viewport_size({"width": 390, "height": 844})
        photo = page.locator("[data-photo]")
        expect(photo).to_be_hidden()                             # with the rest of the options
        page.locator("[data-chat-options]").tap()
        expect(photo).to_be_visible()
        assert photo.bounding_box()["height"] >= 44 and page.locator("[data-photo-input]").get_attribute("capture") == "environment"
        model, send = page.locator('[data-cc-chip="model"]').bounding_box(), page.locator("[data-send]").bounding_box()
        assert model["x"] + model["width"] <= send["x"], "the model's name runs under Send"
        shots(page, "phone-photo")
        with page.expect_file_chooser() as asked:
            photo.tap()
        asked.value.set_files({"name": "IMG_1.png", "mimeType": "image/png", "buffer": DOT})
        expect(page.locator("[data-attach-bar] img")).to_have_count(1)
        assert not page.errors
        desk = new_page(browser, base, "/chat?agent=claude-code")
        desk.locator("[data-chat-options]").click()
        expect(desk.locator("[data-more-ways]")).to_be_visible()
        expect(desk.locator("[data-photo]")).to_be_hidden()


@browser_only
def test_each_paragraph_runs_the_way_it_is_written(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    history = app.state.ctx.chat_history
    history.append_message(chat._thread_id, "user", "תקן את README בבקשה.\nAnd say what you changed.")
    history.append_message(chat._thread_id, "assistant", "שלום, תיקנתי את README.\n\nThe rest is as it was.\n\n- שורה אחת\n\nAnd this:\n\n- One line\n\n```\nx = 1\n```")
    # On which side of its box each piece begins.
    side = """(root) => { const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), out = {}; let node;
      while ((node = walk.nextNode())) { if (!node.data.trim()) continue; const range = document.createRange(), box = node.parentElement.getBoundingClientRect();
        range.setStart(node, 0); range.setEnd(node, 1); const at = range.getBoundingClientRect(); out[node.data.trim().slice(0, 8)] = box.right - at.right < at.left - box.left ? "right" : "left"; }
      return out; }"""
    with chat_site(app) as base:
        page = new_page(browser, base, f"/chat?agent=claude-code&thread={chat._thread_id}")
        answer, sent, box = page.locator(".msg-assistant .msg-body").last, page.locator(".msg-user .msg-body").last, page.locator("[data-text]")
        expect(answer).to_contain_text("One line")
        assert answer.evaluate(side).items() >= {"שלום, תי": "right", "The rest": "left", "שורה אחת": "right", "One line": "left", "x = 1": "left"}.items()
        assert answer.locator("ul").evaluate_all("all => all.map(e => getComputedStyle(e).direction)") == ["rtl", "ltr"]           # the marks too
        assert "right" in sent.evaluate(side).values()
        box.fill("שלום")
        assert box.evaluate("e => getComputedStyle(e).direction") == "rtl"
        shots(page, "right-to-left")
        box.fill("Hello")
        assert box.evaluate("e => getComputedStyle(e).direction") == "ltr" and not page.errors
