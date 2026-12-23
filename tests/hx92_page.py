"""HX-92: what its browser checks share. With HX92_SHOTS=<folder>, a picture of each new thing, wide and on a phone, light and dark."""

from __future__ import annotations

import os
from pathlib import Path

from test_hx25_composer_menu import huo  # noqa: F401  (its app, with an English page)


def new_page(browser, base, path, **context):
    where = browser.new_context(viewport={"width": 1440, "height": 900}, **context)
    page = where.new_page()
    page.set_default_timeout(8000)
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    assert page.goto(base + path).ok
    page.locator("[data-oc-folder]").evaluate("e => { if (!e.disabled) { e.value = 'scratch'; e.dispatchEvent(new Event('change', {bubbles: true})); } }")
    page.locator('[data-mode][value="host"]').evaluate("e => { e.checked = true; e.dispatchEvent(new Event('change', {bubbles: true})); }")      # there is no container here
    return page


def fits(page):
    """Nothing makes a phone's page wider than its screen."""
    was = page.viewport_size
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    page.set_viewport_size(was)


def shots(page, name):
    fits(page)
    folder = os.environ.get("HX92_SHOTS", "")
    if not folder:
        return
    was = page.viewport_size
    for width, height in ((1440, 900), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            page.wait_for_timeout(250)
            page.screenshot(path=str(Path(folder) / f"{name}-{width}-{scheme}.png"))
    page.emulate_media(color_scheme="light")
    page.set_viewport_size(was)
