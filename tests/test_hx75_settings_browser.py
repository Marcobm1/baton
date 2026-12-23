"""HX-75 in a browser: sections, search, addresses that point to one row, the choices of this device, and the log."""

from __future__ import annotations

import pytest

from baton import web
from baton.config import Settings
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401


@pytest.fixture
def site(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path, self_update=False))
    (tmp_path / "baton.log").write_text("2026-12-22 10:00:00 INFO: Started\n2026-12-22 10:00:02 WARNING: Codex timed out\n", encoding="utf-8")
    with chat_site(app) as base:
        yield base


def _open(browser, base, path, width):
    tab = browser.new_page(viewport={"width": width, "height": 800})
    tab.errors = []
    tab.on("pageerror", lambda e: tab.errors.append(str(e)))
    tab.goto(base + path)
    return tab


@browser_only
def test_one_section_at_a_time_and_a_setting_found_by_its_words(chromium, site):  # noqa: F811
    browser, expect = chromium
    tab = _open(browser, site, "/settings", 1280)
    try:
        expect(tab.locator("#s-general")).to_be_visible()
        expect(tab.locator("#s-look")).to_be_hidden()
        tab.get_by_role("navigation", name="Settings").get_by_role("link", name="Storage").click()
        expect(tab.locator("#s-storage")).to_be_visible()
        expect(tab.locator("#s-general")).to_be_hidden()
        expect(tab.locator("[data-disk-line]")).to_contain_text("free of")
        tab.go_back()
        expect(tab.locator("#s-general")).to_be_visible()
        search = tab.get_by_role("searchbox", name="Search settings")
        search.fill("suggest")
        expect(tab.locator("[data-st-found] a").first).to_contain_text("Conversations")
        search.press("Enter")
        expect(tab.locator("#own-chat_suggest")).to_be_in_viewport()
        search.fill("zzzz")
        expect(tab.get_by_text("No setting has those words.")).to_be_visible()
        search.press("Escape")
        expect(tab.locator("[data-st-sections]")).to_be_visible()
        # An address somebody kept from when they were on the machines page.
        tab.goto(site + "/machines#self-update")
        tab.wait_for_url("**/settings#self-update")
        expect(tab.locator("#self-update")).to_be_in_viewport()
        # And from Ctrl+K, on any page.
        tab.goto(site + "/tasks")
        tab.keyboard.press("Control+k")
        tab.locator("#workspace-jump input").fill("compact")
        tab.locator("#jump-list [role=option]", has_text="Settings").first.click()
        tab.wait_for_url("**/settings#**")
        assert tab.errors == []
    finally:
        tab.close()


@browser_only
def test_on_the_phone_first_the_list_and_back_to_it(chromium, site):  # noqa: F811
    browser, expect = chromium
    tab = _open(browser, site, "/settings", 390)
    try:
        expect(tab.locator("#s-general")).to_be_hidden()
        tab.locator("[data-st-to=look]").click()
        expect(tab.locator("#s-look")).to_be_visible()
        expect(tab.locator(".st-nav")).to_be_hidden()
        assert tab.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        tab.locator("[data-st-back]").click()
        expect(tab.locator(".st-nav")).to_be_visible()
        expect(tab.locator("#s-look")).to_be_hidden()
        tab.go_back()
        expect(tab.locator("#s-look")).to_be_visible()
        assert tab.errors == []
    finally:
        tab.close()


@browser_only
def test_what_he_chooses_for_this_device_is_there_before_the_page_is_drawn(chromium, site):  # noqa: F811
    browser, expect = chromium
    tab = _open(browser, site, "/settings#s-look", 1280)
    size = lambda what: tab.evaluate("w => parseFloat(getComputedStyle(document.querySelector(w)).fontSize)", what)      # noqa: E731
    try:
        page, talk, code = size("html"), size(".st-sample .msg-body"), size(".st-sample pre")
        tab.get_by_role("group", name="Text of the conversation").get_by_role("button", name="Largest").click()
        assert size(".st-sample .msg-body") > talk and size("html") == page
        tab.get_by_role("group", name="Text of the code").get_by_role("button", name="Large", exact=True).click()
        assert size(".st-sample pre") > code
        tab.get_by_role("group", name="Size of the pages").get_by_role("button", name="Small").click()
        assert size("html") < page
        tab.get_by_role("group", name="Colours", exact=True).get_by_role("button", name="Black and white").click()
        tab.get_by_role("group", name="Width of the conversation").get_by_role("button", name="Wide").click()
        tab.goto(site + "/tasks")                                   # any page
        assert tab.evaluate("({...document.documentElement.dataset})").items() >= {"typeChat": "xl", "typeCode": "l", "typeUi": "s", "typeWide": "l", "look": "mono"}.items()
        tab.goto(site + "/settings#look-chat")
        expect(tab.get_by_role("group", name="Text of the conversation").get_by_role("button", name="Largest")).to_have_attribute("aria-pressed", "true")
        tab.get_by_role("button", name="Go back to the usual sizes").click()
        assert size("html") == page and tab.evaluate("localStorage.getItem('baton-type')") == "{}"
        # Something else in its place does no harm.
        tab.evaluate("localStorage.setItem('baton-type', 'null')")
        tab.reload()
        tab.evaluate("localStorage.setItem('baton-type', '{\"ui\": 7, \"chat\": \"<b>\"}')")
        tab.reload()
        assert size("html") == page and tab.errors == []
    finally:
        tab.close()


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_the_log_is_filtered_and_the_programs_are_listed(chromium, site, width):  # noqa: F811
    browser, expect = chromium
    tab = _open(browser, site, "/settings#log", width)
    try:
        lines = tab.locator("[data-log-lines] li")
        expect(lines).to_have_count(2)
        expect(lines.first).to_contain_text("Codex timed out")
        tab.get_by_role("button", name="Warnings").click()
        expect(lines).to_have_count(1)
        tab.locator("[data-log-find]").fill("nothing like it")
        expect(tab.get_by_text("Nothing in the log like that.")).to_be_visible()
        expect(tab.locator("[data-programs-huo]")).to_contain_text("of memory")
        expect(tab.locator("[data-programs-top] li").first).to_be_visible()
        assert tab.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and tab.errors == []
    finally:
        tab.close()


@browser_only
def test_the_language_is_changed_with_one_choice(chromium, site):  # noqa: F811
    browser, expect = chromium
    tab = _open(browser, site, "/settings", 1280)
    try:
        tab.get_by_label("Language", exact=True).select_option("es")
        tab.wait_for_url("**/settings?language=saved#language")
        expect(tab.get_by_role("heading", name="Ajustes", exact=True).first).to_be_visible()
        expect(tab.locator("#language .mach-ok")).to_be_visible()
    finally:
        tab.close()
