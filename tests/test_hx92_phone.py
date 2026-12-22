"""HX-92: a photo straight from the phone's camera (e5), and text that runs from right to left (a4)."""

from __future__ import annotations

import base64

from baton.i18n import strings
from hx92_page import huo, new_page, shots  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401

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
