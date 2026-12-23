"""LE-02 in a real browser: the Learn pages at 380 px and 1280 px (docs/learning.md#pages).

Uses a copy of docs/learning-example with one wide table and one long code line
added to a part, so a phone has something that could break the layout. Runs in
CI's browser job (GN-212); skipped where Playwright's Chromium is missing."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import EXAMPLE, PART1, PART2, SUBJECT, TOPIC, TOPIC_DIR

WIDE = """

| Operation | What it returns | Copies? | Shares nested lists? | Typical use | Cost |
|---|---|---|---|---|---|
| `b = a` | the same list under a second name, nothing new is built | no | yes | passing a list around | O(1) |
| `a.copy()` | a new list holding the same references as the old one | the outer list | yes | a list of your own | O(n) |

```python
very_long_line = [value * 2 for value in range(1000) if value % 3 == 0 and value % 5 == 0 and value % 7 == 0]  # keeps going past any phone
```
"""


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    part = root / TOPIC_DIR / "02-copies.md"
    part.write_text(part.read_text(encoding="utf-8") + WIDE, encoding="utf-8")
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(root)))
    return serve_from(TestClient(app))


def _no_sideways_scroll(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def _tab_to(page, selector: str, limit: int = 150) -> None:
    """Press Tab until ``selector`` has the focus: it is reachable by keyboard alone."""
    for _ in range(limit):
        page.keyboard.press("Tab")
        if page.evaluate("(s) => document.activeElement && document.activeElement.matches(s)", selector):
            return
    raise AssertionError(f"{selector} is not reachable with Tab")


@pytest.mark.parametrize("width", [380, 1280])
def test_learn_pages_fit_and_the_parts_work_with_the_keyboard(chromium, served, width):  # noqa: F811
    browser, expect = chromium
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 820}, is_mobile=phone, has_touch=phone,
                                  color_scheme="dark", reduced_motion="reduce")
    try:
        context.route("http://testserver/**", served)
        page = context.new_page()
        base = "http://testserver"
        for path in ("/learn", SUBJECT, TOPIC, PART1, PART2, f"{TOPIC}/phase/reading-check",
                     f"{TOPIC}/phase/exercises", f"{TOPIC}/phase/quiz"):
            assert page.goto(base + path).ok, path
            assert _no_sideways_scroll(page), (width, path)

        # The wide table and the long code line scroll inside their own boxes.
        page.goto(base + PART2)
        boxes = page.evaluate("""() => {
            const box = (el) => ({scroll: el.scrollWidth, client: el.clientWidth, overflow: getComputedStyle(el).overflowX});
            const pres = [...document.querySelectorAll('.learn-part pre')];
            return {table: box(document.querySelectorAll('.learn-table')[1]), pre: box(pres[pres.length - 1])};
        }""")
        for name in ("table", "pre"):
            assert boxes[name]["overflow"] == "auto", (name, boxes)
        if phone:
            assert boxes["table"]["scroll"] > boxes["table"]["client"], boxes
        assert boxes["pre"]["scroll"] > boxes["pre"]["client"], boxes
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"learn-part-{width}.png", full_page=True)

        # Resources: after the content on a phone, beside it on a wide screen.
        page.goto(base + PART1)
        layout = page.evaluate("""() => {
            const r = (s) => document.querySelector(s).getBoundingClientRect();
            const main = r('.learn-main'), aside = r('.learn-resources'), prose = r('.learn-part');
            return {mainBottom: main.bottom, mainRight: main.right, asideTop: aside.top, asideLeft: aside.left,
                    prose: prose.width, font: parseFloat(getComputedStyle(document.querySelector('.learn-part')).fontSize)};
        }""")
        if phone:
            assert layout["asideTop"] >= layout["mainBottom"] - 1, layout
        else:
            assert layout["asideLeft"] >= layout["mainRight"], layout
            assert layout["asideTop"] < layout["mainBottom"], layout
            # A comfortable line: at most about 80 characters of the body font.
            assert layout["prose"] <= 80 * layout["font"] * 0.6, layout
        page.screenshot(path=ARTIFACTS / f"learn-part1-{width}.png")

        # Keyboard only: Tab to "Next", Enter; then Tab to "Previous", Enter. On a phone they
        # are in the bottom bar (LE-14), on a wide screen at the end of the text.
        _tab_to(page, ".learn-readbar a:last-child" if phone else ".learn-pager-next")
        page.keyboard.press("Enter")
        page.wait_for_url(base + PART2)
        expect(page.locator("h1")).to_have_text("Copies")
        _tab_to(page, ".learn-readbar a:first-child" if phone else ".learn-pager-prev")
        page.keyboard.press("Enter")
        page.wait_for_url(base + PART1)
        expect(page.locator(".learn-stop h2")).to_have_text("Parada")

        # The overview: "Learn" is current in the navigation and Continue leads to the topic.
        page.goto(base + "/learn")
        page.screenshot(path=ARTIFACTS / f"learn-home-{width}.png", full_page=True)
        # LE-04: with nothing studied, Continue ("Empezar") leads to the first part.
        page.locator(".learn-continue").click()
        page.wait_for_url(base + PART1)
        page.goto(base + TOPIC)
        page.screenshot(path=ARTIFACTS / f"learn-topic-{width}.png", full_page=True)
    finally:
        context.close()
