"""LE-24 in a real browser: the helper on a phone (380 px) and a PC (1280 px), Paper and Night.

A bottom sheet that keeps the focus on a phone; on a PC a panel beside the text that never
covers it, at any width. A question goes with the section on the screen and the text he had
selected; a quote takes him to its sentence; "I still don't see it" opens it from a missed
check. The agent is a fake (tests/test_learn_help.py). Runs in CI's browser job (GN-212);
skipped where Chromium is missing."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_help import QUOTE, REPLY, with_helper
from test_learn_pages import ES, EXAMPLE, PART1
from test_learn_reading_browser import BASE, _box, _context, _fits, _focus_in, _sweep

PANEL = "#learn-help"


@pytest.fixture
def helped(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    client = TestClient(web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False,
                                                learning_dir=str(EXAMPLE))))
    return client, with_helper(client)


def _open(page) -> bool:
    return page.evaluate("document.getElementById('learn-help').open")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_asking_without_leaving_the_part(chromium, helped, width, scheme):  # noqa: F811
    browser, expect = chromium
    client, agent = helped
    phone = width < 900
    opener = ".learn-readbar [data-learn-help-open]" if phone else ".learn-help-open"
    context = _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", serve_from(client))
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        assert page.goto(BASE + PART1).ok
        assert not page.locator(PANEL).is_visible() and page.locator(opener).is_visible() and _fits(page)
        assert _box(page, opener)["height"] >= 44

        # Open: on a phone the title has the focus (no keyboard over the text); on a PC, the field.
        page.evaluate("document.getElementById('s-two-names-one-list').scrollIntoView()")
        page.click(opener)
        assert _open(page) and page.evaluate("document.activeElement.id") == ("learn-help-title" if phone else "learn-help-question")
        expect(page.locator(".learn-help-lead")).to_be_visible()
        expect(page.locator("[data-learn-help-where] b")).to_have_text("Two names, one list")
        _sweep(page, "helper, empty")
        small = page.evaluate(f"[...document.querySelectorAll('{PANEL} button')].filter(b => b.offsetParent && b.offsetHeight < 44).length")
        assert small == 0
        if phone:
            for _ in range(12):
                page.keyboard.press("Tab")
                assert _focus_in(page, PANEL) or page.evaluate("document.activeElement === document.body")
        else:
            text, panel = _box(page, ".learn-part"), _box(page, PANEL)
            assert text["x"] + text["width"] <= panel["x"], (text, panel)

        # A question: Enter on a PC, the button on a phone. It goes with the section on the screen.
        page.fill("#learn-help-question", "¿b es una copia?")
        if phone:
            page.click(".learn-help-send")
        else:
            page.press("#learn-help-question", "Enter")
        expect(page.locator(".learn-help-item")).to_have_count(1)
        assert "Section: Two names, one list\n¿b es una copia?" in agent.calls[0][1]
        assert page.input_value("#learn-help-question") == "" and not page.locator(".learn-help-lead").is_visible()
        expect(page.locator(".learn-help-item .learn-prose strong")).to_have_text("same")
        assert _fits(page)
        page.mouse.move(0, 0)                             # off the button: its hover is a color-mix SWEEP cannot read
        page.wait_for_timeout(300)
        _sweep(page, "helper, answered")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"learn-help-{width}-{scheme}.png")

        # The quote goes to its sentence. On a phone the sheet gets out of the way.
        page.click(".learn-help-quote a")
        found = page.locator(".learn-part .learn-help-found")
        expect(found).to_have_count(1)
        assert QUOTE in " ".join(found.inner_text().split()) and _open(page) is not phone
        spot = found.bounding_box()
        assert 0 <= spot["y"] and spot["y"] + spot["height"] <= 860, spot

        # Escape closes it and gives the focus back.
        if not _open(page):
            page.click(opener)
        page.keyboard.press("Escape")
        assert not _open(page)
        page.wait_for_function("document.activeElement.hasAttribute('data-learn-help-open')")

        # From a check he missed: his question goes with it, and nothing before he answers.
        assert page.locator("[data-learn-help-check]").count() == 0
        form = page.locator("form[data-learn-check]").first
        form.locator("label", has_text="Inside the list").click()
        form.locator("button[type=submit]").first.click()
        still = page.locator("[data-learn-help-check]")
        expect(still).to_have_text(ES["learn_help_open_check"])
        again = page.locator("[data-learn-again]")
        assert abs(_box(page, "[data-learn-help-check]")["y"] - again.bounding_box()["y"]) <= 1      # one row
        still.click()
        expect(page.locator("[data-learn-help-where] b")).to_have_text("The mechanism")      # the check's own section
        expect(page.locator("[data-learn-help-about]")).to_contain_text(ES["learn_help_about"])
        page.click(".learn-help-send")
        expect(page.locator(".learn-help-item")).to_have_count(2)
        assert "Section: The mechanism" in agent.calls[1][1]
        assert "<GRADED>" in agent.calls[1][1] and "They chose: Inside the list" in agent.calls[1][1]
        assert not page.locator("[data-learn-help-about]").is_visible()      # the next question is about something else
        assert not errors, errors
    finally:
        context.close()


def test_the_panel_never_covers_the_text_at_any_pc_width(chromium, helped):  # noqa: F811
    browser, _ = chromium
    client, _ = helped
    context = _context(browser, 1280)
    try:
        context.route(f"{BASE}/**", serve_from(client))
        page = context.new_page()
        assert page.goto(BASE + PART1).ok
        for width in (900, 1024, 1056, 1199, 1200, 1280, 1366, 1440, 1536, 1920):
            page.set_viewport_size({"width": width, "height": 860})
            before = _box(page, ".learn-part")
            page.click(".learn-help-open")
            text, panel = _box(page, ".learn-part"), _box(page, PANEL)
            assert text["x"] >= 0 and text["x"] + text["width"] <= panel["x"] and panel["x"] + panel["width"] <= width, (width, text, panel)
            assert panel["y"] + panel["height"] == 840, (width, panel)      # down to the bottom, with what he said above the form
            assert panel["width"] >= 298 and abs(text["width"] - before["width"]) <= 1, (width, before, text)      # no reflow
            page.click("[data-learn-help-close]")
    finally:
        context.close()


def test_the_text_he_selected_goes_with_the_question_and_can_be_removed(chromium, helped):  # noqa: F811
    browser, expect = chromium
    client, agent = helped
    context = _context(browser, 1280)
    try:
        context.route(f"{BASE}/**", serve_from(client))
        page = context.new_page()
        assert page.goto(BASE + PART1).ok
        select = """() => { const p = [...document.querySelectorAll('.learn-part p')].find(p => p.textContent.includes('Each one points'));
            const r = document.createRange(); r.selectNodeContents(p); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }"""
        about = page.locator("[data-learn-help-about]")
        page.evaluate(select)
        page.wait_for_timeout(50)
        page.click(".learn-help-open")
        expect(about).to_contain_text("A list stores a row of")
        page.click(".learn-help-drop")
        assert not about.is_visible()
        # A term still opens while the panel is on the rail: next to it, over nothing it needs.
        page.click(".learn-part a[data-term=mutable]")
        pop = page.locator("#learn-pop")
        assert pop.is_visible() and "is-docked" not in pop.get_attribute("class")
        page.click("#learn-pop .learn-pop-close")
        page.click("[data-learn-help-close]")
        page.evaluate(select)
        page.wait_for_timeout(50)
        page.click(".learn-help-open")
        page.click("button[value=example]")
        expect(page.locator(".learn-help-item blockquote")).to_contain_text("A list stores a row of")
        assert "<PICKED>\nA list stores a row of" in agent.calls[0][1] and ES["learn_help_say_example"] in agent.calls[0][1]
    finally:
        context.close()


def test_a_failure_says_why_and_keeps_what_he_wrote(chromium, helped):  # noqa: F811
    browser, expect = chromium
    client, _ = helped
    with_helper(client, "not a reply")
    context = _context(browser, 380)
    try:
        context.route(f"{BASE}/**", serve_from(client))
        page = context.new_page()
        assert page.goto(BASE + PART1).ok
        page.click(".learn-readbar [data-learn-help-open]")
        page.fill("#learn-help-question", "¿Por qué?")
        page.click(".learn-help-send")
        expect(page.locator(".learn-help-status")).to_have_text(ES["learn_help_why_failed"])
        assert page.input_value("#learn-help-question") == "¿Por qué?" and page.locator(".learn-help-send").is_enabled()
        with_helper(client, REPLY)
        page.click(".learn-help-send")
        expect(page.locator(".learn-help-item")).to_have_count(1)
        assert page.locator(".learn-help-status").inner_text() == ""
    finally:
        context.close()


def test_without_scripts_the_helper_is_a_form_at_the_end(chromium, helped):  # noqa: F811
    browser, _ = chromium
    client, _ = helped
    context = browser.new_context(viewport={"width": 380, "height": 860}, java_script_enabled=False)
    try:
        context.route(f"{BASE}/**", serve_from(client))
        page = context.new_page()
        assert page.goto(BASE + PART1).ok
        assert page.locator(PANEL).is_visible() and not page.locator(".learn-help-open").is_visible()
        page.fill("#learn-help-question", "¿b es una copia?")
        page.click(".learn-help-send")
        assert page.locator(".learn-help-item").count() == 1
    finally:
        context.close()
