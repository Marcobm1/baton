"""LE-14 in a real browser: reading a part on a phone (380 px) and a PC (1280 px), Paper and Night.

The bar and its read line, the term as a bottom sheet that keeps the focus (or as a
card in the side rail on a PC), "Aa" sizes, focus mode, Copy, the stop, the three
columns, the position offered (never jumped to), notes and "Add to review". Nothing
scrolls sideways at 320 px, and every text keeps 4.5:1. Uses a copy of
docs/learning-example with a long part added (a wide table, long code, many
sections). Runs in CI's browser job (GN-212); skipped where Chromium is missing."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from baton.learn_reading import ReadingStore
from baton.learn_review import ReviewStore
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import ES, EXAMPLE, PART1, PART2, TOPIC, TOPIC_DIR
from test_learn_shell_browser import GROUND, SWEEP

BASE = "http://testserver"
SUBJECT_ID, TOPIC_ID, PART1_ID = "01-python-basics", "01-lists", "01-what-a-list-holds"

# Part 1 grows long: many sections, a wide table and a long code line, like a real part.
LONG = "".join(f"""

## Section {n}

{"A paragraph that goes on for a while so the part is long enough to scroll through. " * 6}

| Operation | What it returns | Copies? | Shares nested lists? | Typical use | Cost |
|---|---|---|---|---|---|
| `b = a` | the same list under a second name, nothing new is built | no | yes | passing a list around | O(1) |

```python
very_long_line_{n} = [value * 2 for value in range(1000) if value % 3 == 0 and value % 5 == 0]  # keeps going past any phone
```
""" for n in range(1, 7))


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    part = root / TOPIC_DIR / "01-what-a-list-holds.md"
    part.write_text(part.read_text(encoding="utf-8") + LONG, encoding="utf-8")
    settings = Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(root))
    return serve_from(TestClient(web.create_app(settings))), settings.data_dir


def _context(browser, width: int, scheme: str = "light", motion: str = "reduce"):
    phone = width < 900
    return browser.new_context(viewport={"width": width, "height": 860}, is_mobile=phone, has_touch=phone,
                               color_scheme=scheme, reduced_motion=motion)


def _fits(page) -> bool:
    # clientWidth, not innerWidth: on a phone a wider page widens the layout viewport itself.
    # A page that has just come may still be settling (seen once on GitHub, never in 88 tries here): it gets two seconds.
    wide = page.evaluate("""async () => {
        const root = document.documentElement, until = performance.now() + 2000;
        while (root.scrollWidth > root.clientWidth && performance.now() < until) await new Promise(r => setTimeout(r, 50));
        return root.scrollWidth <= root.clientWidth ? [] : [...document.querySelectorAll("body *")].filter(e => e.getBoundingClientRect().right > root.clientWidth + 1)
            .slice(0, 5).map(e => e.outerHTML.slice(0, 120));
    }""")
    if wide:
        print("wider than the page:", *wide, sep="\n  ")
    return not wide


def _sweep(page, where: str) -> None:
    result = page.evaluate(SWEEP)
    assert not result["failing"], (where, result["failing"])


def _focus_in(page, selector: str) -> bool:
    return page.evaluate("(s) => !!document.activeElement && !!document.activeElement.closest(s)", selector)


def _box(page, selector: str) -> dict:
    return page.locator(selector).first.bounding_box()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_reading_a_part(chromium, served, width, scheme):  # noqa: F811
    browser, expect = chromium
    handler, data_dir = served
    phone = width < 900
    context = _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        assert page.goto(BASE + PART1).ok
        assert page.evaluate("getComputedStyle(document.body).backgroundColor") == GROUND[scheme]
        assert _fits(page)
        _sweep(page, "part")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"learn-reading-{width}-{scheme}.png")

        # The bar: on a phone back, where and "Aa"; on a PC "Aprender", where, "Aa", focus mode, back to Huo.
        visible = {name: page.locator(sel).first.is_visible() for name, sel in (
            ("back", ".learn-read-back"), ("where", ".learn-read-where"), ("brand", ".learn-top .learn-brand"),
            ("crumbs", ".learn-crumbs"), ("focus", ".learn-focus-button"), ("huo", ".learn-to-huo"),
            ("readbar", ".learn-readbar"), ("pager", ".learn-pager"), ("sections", ".learn-nav"))}
        assert visible == {"back": phone, "where": phone, "brand": not phone, "crumbs": not phone, "focus": not phone,
                           "huo": not phone, "readbar": phone, "pager": not phone, "sections": False}, visible
        if phone:
            assert abs(_box(page, ".learn-readbar")["y"] + _box(page, ".learn-readbar")["height"] - 860) <= 1
            heights = page.locator(".learn-readbar a").evaluate_all("els => els.map(e => e.offsetHeight)")
            assert min(heights) >= 44, heights

        # The read line grows as he scrolls, and says so.
        line = page.locator(".learn-readline")
        assert _box(page, ".learn-readline")["height"] == 3
        before = int(line.get_attribute("aria-valuenow"))
        page.mouse.wheel(0, 2500)
        page.wait_for_timeout(200)
        after = int(line.get_attribute("aria-valuenow"))
        assert 0 <= before < after <= 100, (before, after)
        page.evaluate("window.scrollTo(0, 0)")

        # Columns: phone, one after the other; PC, outline | text (up to 700) | rail.
        text, rail, outline = _box(page, ".learn-read-text"), _box(page, ".learn-rail"), _box(page, ".learn-outline")
        if phone:
            assert text["y"] + text["height"] <= rail["y"] + 1 <= outline["y"] + 1, (text, rail, outline)
        else:
            assert outline["x"] + outline["width"] <= text["x"] and text["x"] + text["width"] <= rail["x"], (outline, text, rail)
            assert text["width"] <= 700 and 230 <= outline["width"] <= 280 and 230 <= rail["width"] <= 290
            assert page.evaluate("parseFloat(getComputedStyle(document.querySelector('.learn-part p')).fontSize)") == 20

        # Tables and code scroll inside their own box; widgets keep their sandbox.
        boxes = page.evaluate("""() => [...document.querySelectorAll('.learn-table, .learn-codeblock pre')]
            .map(e => [getComputedStyle(e).overflowX, e.scrollWidth > e.clientWidth])""")
        assert boxes and all(o == "auto" for o, _ in boxes) and any(wide for _, wide in boxes)
        assert page.locator("iframe.learn-widget-frame").get_attribute("sandbox") == "allow-scripts"

        # A term: a bottom sheet on a phone (focus kept inside), the rail's card on a PC.
        term = page.locator(".learn-part a.learn-ref-term").first
        term.click()
        pop = page.locator("#learn-pop")
        expect(pop).to_be_visible()
        assert _focus_in(page, "#learn-pop")
        _sweep(page, "term")
        if phone:
            box = _box(page, "#learn-pop")
            assert box["x"] == 0 and abs(box["width"] - width) <= 1 and abs(box["y"] + box["height"] - 860) <= 1
            assert pop.get_attribute("aria-modal") == "true"
            for _ in range(7):                     # Tab and Shift+Tab go round the sheet
                page.keyboard.press("Tab")
                assert _focus_in(page, "#learn-pop")
            page.keyboard.press("Shift+Tab")
            assert _focus_in(page, "#learn-pop")
            page.screenshot(path=ARTIFACTS / f"learn-reading-sheet-{scheme}.png")
            # A tap outside closes it and gives the focus back to the term.
            page.mouse.click(width // 2, 120)
            expect(pop).to_be_hidden()
            page.wait_for_function("document.activeElement.matches('.learn-part a.learn-ref-term')", timeout=2000)
            term.click()
        else:
            assert page.evaluate("document.getElementById('learn-pop').parentElement.matches('[data-learn-term-slot]')")
            assert _box(page, "#learn-pop")["x"] >= rail["x"] - 1
            # A pill opens the same card.
            page.locator(".learn-rail a.learn-pill", has_text="mutable").click()
            expect(page.locator(".learn-pop-title")).to_have_text("mutable")
            page.screenshot(path=ARTIFACTS / f"learn-reading-card-{scheme}.png")
        # "Add to review": the term waits for tomorrow; the card says so (LE-15: and a short notice).
        page.locator(".learn-pop-add").click()
        expect(page.locator(".learn-pop-added")).to_have_text(ES["learn_in_review"])
        expect(page.locator("[data-learn-notice]")).to_contain_text(ES["learn_notice_added"].split("%s")[1])
        assert ReviewStore(data_dir, zone="Europe/Madrid").card("term", "", "", page.locator(
            "[aria-expanded=true][data-term]").first.get_attribute("data-term")) is not None
        page.keyboard.press("Escape")
        expect(pop).to_be_hidden()
        assert page.evaluate("document.activeElement.matches('a.learn-ref-term')")

        # "Aa": three sizes, kept and set before the first paint.
        page.locator(".learn-aa-button").click()
        _sweep(page, "Aa")
        page.locator('.learn-aa-sizes [data-reading-size="l"]').click()
        expect(page.locator(".learn-aa-panel")).to_be_visible()        # a size keeps the panel open
        size = page.evaluate("parseFloat(getComputedStyle(document.querySelector('.learn-part p')).fontSize)")
        assert size == (20 if phone else 22)
        page.keyboard.press("Escape")
        page.reload()
        assert page.evaluate("document.documentElement.dataset.readingSize") == "l"
        expect(page.locator('.learn-aa-sizes [data-reading-size="l"]')).to_have_attribute("aria-pressed", "true")
        page.locator(".learn-aa-button").click()
        page.locator('.learn-aa-sizes [data-reading-size="m"]').click()
        page.keyboard.press("Escape")

        # Focus mode: only the text and the read line; Escape leaves it.
        if phone:
            page.locator(".learn-aa-button").click()
            page.locator(".learn-aa-focus").click()
        else:
            page.locator(".learn-focus-button").click()
        assert page.evaluate("document.documentElement.classList.contains('learn-focus')")
        for hidden in (".learn-outline", ".learn-rail", ".learn-readbar", ".learn-top-in", ".learn-pager"):
            expect(page.locator(hidden).first).to_be_hidden()
        expect(page.locator(".learn-readline")).to_be_visible()
        expect(page.locator(".learn-part")).to_be_visible()
        assert _fits(page)
        _sweep(page, "focus mode")
        page.screenshot(path=ARTIFACTS / f"learn-reading-focus-{width}-{scheme}.png")
        page.keyboard.press("Escape")
        assert not page.evaluate("document.documentElement.classList.contains('learn-focus')")
        expect(page.locator(".learn-outline")).to_be_visible()

        # Copy: the block's code goes to the clipboard, and notify.js says so. http://testserver is
        # not a secure context, so notify.js copies through a selected text area: catch that.
        page.evaluate("""() => { window.__copied = null; const copy = document.execCommand.bind(document);
            document.execCommand = (cmd) => cmd === 'copy' ? (window.__copied = document.activeElement.value, true) : copy(cmd); }""")
        page.locator(".learn-code-copy").first.click()
        expect(page.locator("[data-notify]")).to_contain_text(ES["notify_copied"])
        assert page.evaluate("window.__copied") == ("numbers = [10, 20, 30]\n"
                                                    "grid = [[0, 0]]      # a list holding one list; [[0, 0]] here is Python, not a link\n")

        # Notes: kept in the background and there again after a reload.
        notes = page.locator("#learn-notes-text")
        notes.fill("Una lista guarda referencias.")
        page.locator(".learn-notes button[type=submit]").click()        # LE-15: the notice says it
        expect(page.locator("[data-learn-notice]")).to_have_text(ES["learn_notice_saved"], timeout=5000)
        assert ReadingStore(data_dir).note(SUBJECT_ID, TOPIC_ID, PART1_ID).text == "Una lista guarda referencias."
        page.reload()
        expect(page.locator("#learn-notes-text")).to_have_value("Una lista guarda referencias.")

        # The stop: "Not yet" lists the sections; one takes him there.
        page.locator(".learn-stop-back summary").click()
        _sweep(page, "stop open")
        page.locator(".learn-stop-back a", has_text="Section 3").click()
        page.wait_for_timeout(200)
        head = page.evaluate("document.getElementById('s-section-3').getBoundingClientRect().top")
        assert 0 <= head <= 140, head
        # "Yes, next part": read, and on to part 2; the outline shows it read.
        page.locator(".learn-stop").get_by_role("button", name=ES["learn_stop_yes"]).click()
        expect(page.locator("h1")).to_have_text("Copies")      # the proxy follows the redirect itself
        expect(page.locator(f'.learn-outline li.is-read a[href="{PART1}"]')).to_have_count(1)
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("width", [380, 1280])
def test_the_position_is_offered_never_jumped_to(chromium, served, width):  # noqa: F811
    browser, expect = chromium
    handler, data_dir = served
    context = _context(browser, width)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        page.goto(BASE + PART1)
        assert page.locator(".learn-resume").count() == 0            # nothing kept yet
        page.mouse.move(width // 2, 400)
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(2200)                                  # sent after a quiet moment
        kept = ReadingStore(data_dir).position(SUBJECT_ID, TOPIC_ID, PART1_ID)
        assert kept is not None and kept.section.startswith("s-"), kept
        # Back later: the page opens at the top and offers the place; it does not jump.
        page.goto(BASE + TOPIC)
        page.goto(BASE + PART1)
        offer = page.locator(".learn-resume")
        expect(offer).to_be_visible()
        assert page.evaluate("scrollY") == 0
        title = page.evaluate(f"document.getElementById('{kept.section}').textContent")
        expect(offer).to_contain_text(title)
        _sweep(page, "offer")
        page.screenshot(path=ARTIFACTS / f"learn-reading-offer-{width}.png")
        offer.get_by_role("button", name=ES["learn_resume_go"]).click()
        expect(offer).to_have_count(0)
        assert abs(page.evaluate("scrollY") - 3000) < 400, page.evaluate("scrollY")
        # Opened from a link to a section: it stays at that section and only offers.
        page.goto(BASE + TOPIC)
        page.goto(BASE + PART1 + "#s-the-mechanism")
        expect(page.locator(".learn-resume")).to_be_visible()
        head = page.evaluate("document.getElementById('s-the-mechanism').getBoundingClientRect().top")
        assert 0 <= head <= 140, head
        # Merely opening the part and leaving keeps the old place.
        page.goto(BASE + TOPIC)
        assert ReadingStore(data_dir).position(SUBJECT_ID, TOPIC_ID, PART1_ID).section == kept.section
    finally:
        context.close()


def test_three_columns_wrap_below_1200_and_focus_mode_stays_for_the_tab(chromium, served):  # noqa: F811
    browser, expect = chromium
    handler, _ = served
    context = _context(browser, 1000)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        page.goto(BASE + PART1)
        text, rail, outline = _box(page, ".learn-read-text"), _box(page, ".learn-rail"), _box(page, ".learn-outline")
        assert outline["x"] + outline["width"] <= text["x"]               # the outline beside the text
        assert rail["y"] >= text["y"] + text["height"] - 1                # the rail under it
        assert _fits(page)
        # Focus mode is kept for the next part in this tab, before the first paint.
        page.locator(".learn-focus-button").click()
        page.goto(BASE + PART2)
        assert page.evaluate("document.documentElement.classList.contains('learn-focus')")
        expect(page.locator(".learn-focus-button")).to_have_attribute("aria-pressed", "true")
        page.locator("[data-learn-focus-exit]").click()
        assert not page.evaluate("document.documentElement.classList.contains('learn-focus')")
    finally:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_nothing_scrolls_sideways_at_320_px(chromium, served, scheme):  # noqa: F811
    browser, expect = chromium
    handler, _ = served
    context = _context(browser, 320, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        for path in (PART1, PART2):
            assert page.goto(BASE + path).ok
            assert _fits(page), path
        page.locator(".learn-part a.learn-ref-term").first.click()
        expect(page.locator("#learn-pop")).to_be_visible()
        assert _fits(page)
        page.keyboard.press("Escape")
        page.locator(".learn-aa-button").click()
        assert _fits(page)
    finally:
        context.close()


def test_motion_only_when_asked_for(chromium, served):  # noqa: F811
    browser, expect = chromium
    handler, _ = served
    for motion, name in (("no-preference", "learn-sheet-up"), ("reduce", "none")):
        context = _context(browser, 380, motion=motion)
        try:
            context.route(f"{BASE}/**", handler)
            page = context.new_page()
            page.goto(BASE + PART1)
            page.locator(".learn-part a.learn-ref-term").first.click()
            expect(page.locator("#learn-pop")).to_be_visible()
            assert page.evaluate("getComputedStyle(document.getElementById('learn-pop')).animationName") == name
        finally:
            context.close()
