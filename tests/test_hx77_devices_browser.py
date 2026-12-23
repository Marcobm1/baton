"""HX-77 in two browsers: the PC shows the code, the phone comes in with it, and the PC signs it out."""

from __future__ import annotations

import pytest

from baton import reach, web
from baton.config import Settings
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401

KEY = "k" * 24
PHONE = "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Mobile Safari/537.36"


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_a_phone_comes_in_by_itself_and_goes(chromium, tmp_path, monkeypatch, width):  # noqa: F811
    browser, expect = chromium
    monkeypatch.setattr(reach, "program", lambda: None)
    app = web.create_app(Settings(data_dir=tmp_path, self_update=False, access_key=KEY))
    with chat_site(app) as base:
        app.state.ctx.reach.public_url = base                    # the phone of this test opens this same address
        pc, phone = browser.new_context(viewport={"width": width, "height": 844}), browser.new_context(viewport={"width": 390, "height": 844}, user_agent=PHONE)
        try:
            page, small = pc.new_page(), phone.new_page()
            faults: list[str] = []
            for one in (page, small):
                one.on("pageerror", lambda e: faults.append(str(e)))
            page.goto(base + "/login")
            page.get_by_label("Access key").fill(KEY)
            page.keyboard.press("Enter")
            page.wait_for_url(base + "/")
            page.goto(base + "/settings#s-access")
            expect(page.locator("[data-device]")).to_have_count(1)
            with page.expect_response("**/api/devices/offer") as offered:
                page.get_by_role("button", name="Add a phone").click()
            expect(page.get_by_role("img", name="QR code that opens")).to_be_visible()
            expect(page.get_by_role("timer")).to_contain_text("Works once")
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            url = offered.value.json()["url"]
            small.goto(url)
            expect(small.locator("[data-pair-none]")).to_be_hidden()
            assert small.url == base + "/pair"                      # the code is out of the address
            small.get_by_role("button", name="Open Huo").click()
            small.wait_for_url(base + "/")
            row = page.locator("[data-device]", has_text="Chrome · Android")
            expect(row).to_be_visible(timeout=10_000)
            expect(page.locator("[data-device-offer]")).to_be_hidden()
            row.get_by_role("button", name="Change its name").click()
            page.locator("[data-device-list] input").fill("My phone")
            page.keyboard.press("Enter")
            row = page.locator("[data-device]", has_text="My phone")
            expect(row).to_be_visible()
            row.get_by_role("button", name="Sign out").click()
            row.get_by_role("button", name="Sign out").click()
            expect(page.locator("[data-device]")).to_have_count(1)
            small.goto(base + "/tasks")
            small.wait_for_url("**/login?**")
            small.goto(base + "/pair")
            expect(small.locator("[data-pair-none]")).to_be_visible()
            assert faults == []
        finally:
            pc.close()
            phone.close()
