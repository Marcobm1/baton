"""HX-02: the same destinations across full-page chat, Learn and the shell."""
import pytest

from baton import github, web
from baton.config import Settings
import test_chat_layout_browser as layout
from test_learn_pages import EXAMPLE

chromium = layout.chromium
pytestmark = layout.pytestmark


@pytest.fixture(params=[False, True])
def spaces(request, tmp_path, monkeypatch):
    async def load(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", load)
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "catalog", lambda agent: {"astra": {"label": "Astra", "efforts": ["low"]}}
                        if agent == "codex" else {})
    settings = Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                        learning_dir=str(EXAMPLE) if request.param else "",
                        chat_scratch=str(tmp_path / "scratch"))
    app = web.create_app(settings)
    monkeypatch.setattr(app.state.ctx.models, "overview", lambda lang: {"models": []})
    with layout.chat_site(app) as base:
        yield base, request.param


@pytest.mark.parametrize("width", [360, 1280])
def test_spaces_and_return_to_draft(chromium, spaces, width):
    browser, expect = chromium
    base, learn = spaces
    page = browser.new_page(viewport={"width": width, "height": 720})
    try:
        assert page.goto(base + "/chat?agent=codex").ok
        draft = page.locator("[data-text]")
        draft.fill("Keep this draft")
        switch, picker = page.locator('[popovertarget="space-picker"]:visible'), page.locator("#space-picker")
        if width < 960:
            page.locator(".sidebar-toggle").click()        # on a phone the spaces are at the foot of the list
            switch.focus()
            page.keyboard.press("Enter")
            expect(picker).to_be_visible()
            expect(picker.locator('a[href="/learn"]')).to_have_count(int(learn))
            page.keyboard.press("Escape")
            expect(picker).to_be_hidden()
            expect(switch).to_be_focused()
            switch.click()
            picker.locator('a[href="/tasks"]').click()
        else:                                              # HX-126: the rail of every other page
            expect(page.locator('.rail > a[href="/learn"]')).to_have_count(int(learn))
            page.locator('.rail a[href="/tasks"]').click()
        expect(page).to_have_url(base + "/tasks")
        menu = page.locator("#side-nav" if width > 900 else ".tab-bar")
        expect(menu.locator('a[href="/tasks"]')).to_have_attribute("aria-current", "page")
        expect(menu.locator('a[href="/machines"]')).to_be_hidden()
        if width > 900:
            menu.locator('[popovertarget="rail-more"]').focus()
            page.keyboard.press("Enter")
        else:
            menu.locator("[data-tab-more] summary").click()
        for link in ("quotas", "machines", "ranking", "models", "tasks/recurring"):
            expect(menu.locator(f'a[href="/{link}"]')).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.go_back()
        expect(draft).to_have_value("Keep this draft")
        assert page.goto(base + "/tasks/recurring").ok
        recurring = menu.locator('a[href="/tasks/recurring"]')
        expect(recurring).to_have_attribute("aria-current", "page")
        if width > 900:
            expect(menu.locator("[data-here]")).to_be_visible()          # it is in "More", and that says so
            menu.locator('[popovertarget="rail-more"]').click()
            expect(recurring).to_be_in_viewport(ratio=1)
        if learn:
            assert page.goto(base + "/learn").ok
            switch.click()
            expect(picker.locator('a[href="/learn"]')).to_have_attribute("aria-current", "page")
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        page.close()
