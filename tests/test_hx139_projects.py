"""HX-139: Projects has the projects. What waits and what ended is in the inbox, and what was chosen in its dialog is in Settings."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from baton import github
from baton.i18n import strings
from baton.status import parse
from test_chat_browser import chromium as chromium
from test_queue import _web
from test_queue_edits_browser import _serve

STATUS = """---
name: {name}
status: active
priority: {priority}
next: Add dark mode to the reports
updated: 2026-12-24
---
## Next
{mine}- [ ] Add dark mode to the reports
"""


def _projects(tmp_path, monkeypatch, lang="en"):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang=lang).app
    mine = {"App": "- [ ] (Marco) Check the release on the phone and say whether the letters are large enough\n- [ ] (Marco) Choose a name\n", "Site": "- [ ] (Marco) Renew the domain\n", "Notes": ""}
    priorities = {"App": "high", "Site": "medium", "Notes": "low"}
    found = [github.Project(f"x/{name.lower()}", f"x/{name.lower()}", "STATUS.md", "main", False, f"https://github.com/x/{name.lower()}", None,
                            parse(STATUS.format(name=name, priority=priorities[name], mine=text), owner_tag="(Marco)")) for name, text in mine.items()]

    async def load(self, force=False):
        return found, []
    monkeypatch.setattr(github.Hub, "load", load)
    # Enter on a single match navigates to the project, which also loads its open PRs.
    monkeypatch.setattr(github.Hub, "open_pulls", AsyncMock(return_value=[]))
    return app


def test_each_project_says_what_waits_for_him(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    page = TestClient(_projects(tmp_path, monkeypatch)).get("/").text
    t = strings("en")
    assert page.count('class="project-yours small"') == 2
    first = page.partition('href="/p/x/app?tab=next#owner-actions"')[2]
    assert first.index(f"{t['your_turn']} (2)") < first.index("Check the release on the phone") < first.index("Renew the domain")
    assert not any(gone in page for gone in ("daily", "attn-", "Needs attention"))


def test_what_only_the_blocks_used_is_gone():
    root = Path(github.__file__).parent
    assert not (root / "static" / "daily.js").exists() and "/api/workspace/activity" not in (root / "routes" / "workspace.py").read_text(encoding="utf-8")
    for name in ("static/style.css", "static/pages-frame.css", "static/daily.css", "static/needs-you.js", "templates/projects.html"):
        text = (root / name).read_text(encoding="utf-8")
        assert ".attn-" not in text and "attn_" not in text and "#daily" not in text, name
    # Before the first paint a page puts the same choices that Settings writes.
    names = [text.partition('["ui", ')[2].partition("]")[0] for text in ((root / "templates" / "base.html").read_text(encoding="utf-8"), (root / "static" / "theme.js").read_text(encoding="utf-8"))]
    assert names[0] == names[1] and '"cards", "recall"' in names[0]


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Browser checks")
@pytest.mark.parametrize("width,theme", [(390, "dark"), (1440, "light")])
def test_the_page_and_the_two_choices_in_settings(chromium, tmp_path, monkeypatch, width, theme):
    server, worker, sock = _serve(_projects(tmp_path, monkeypatch, "es"))
    browser, expect = chromium
    context = browser.new_context(viewport={"width": width, "height": 860}, color_scheme=theme, is_mobile=width < 500, has_touch=width < 500)
    url, shots = f"http://127.0.0.1:{sock.getsockname()[1]}", os.environ.get("HX139_SHOTS")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        yours = page.locator(".project-yours")
        expect(yours).to_have_count(2)
        expect(yours.first).to_contain_text("Te toca (2)")
        fits = "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        assert page.evaluate(fits)
        if shots:
            page.screenshot(path=f"{shots}/projects-{width}.png")
        # What he had chosen in the dialog that is gone comes with him, once.
        page.evaluate("""() => { localStorage.setItem('huo-compact', '1'); localStorage.setItem('huo-remember', '1');
            localStorage.setItem('huo-recent', JSON.stringify([{title: 'App', href: '/p/x/app'}])); }""")
        page.goto(url + "/settings#look-recall")
        for key, value in (("cards", "s"), ("recall", "yes")):
            expect(page.locator(f"[data-type-key={key}][data-type-value={value}]")).to_have_attribute("aria-pressed", "true")
        assert page.evaluate("[localStorage.getItem('huo-compact'), localStorage.getItem('huo-remember'), !!localStorage.getItem('huo-recent')]") == [None, None, True]
        if shots:
            page.locator("#look-recall").scroll_into_view_if_needed()
            page.screenshot(path=f"{shots}/settings-{width}.png")
        page.goto(url)
        expect(page.locator(".project-yours-what").first).to_be_hidden()
        expect(yours.first).to_be_visible()
        if shots:
            page.screenshot(path=f"{shots}/compact-{width}.png")
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        page.keyboard.press("Control+k")
        expect(page.locator("#jump-list a").first).to_contain_text("App")
        # He turns them off: what was kept goes too.
        page.goto(url + "/settings#look-recall")
        page.locator("[data-type-key=recall][data-type-value='']").click()
        page.locator("[data-type-key=cards][data-type-value='']").click()
        assert page.evaluate("localStorage.getItem('huo-recent')") is None
        page.goto(url)
        expect(page.locator(".project-yours-what").first).to_be_visible()
        assert not errors and page.evaluate(fits)
        yours.first.click()
        expect(page).to_have_url(url + "/p/x/app?tab=next#owner-actions")
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=5)
        sock.close()
