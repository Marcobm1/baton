"""Project actions and focus follow the repository through live updates."""

import pytest
from fastapi.testclient import TestClient

from baton import github
from baton.config import Settings
from baton.status import parse
from baton.web import create_app
from test_chat_browser import chromium  # noqa: F401


@pytest.mark.parametrize("width", [320, 1280])
def test_project_details_follow_the_project(tmp_path, monkeypatch, chromium, width):  # noqa: F811
    projects = [
        github.Project(
            slug, slug, "STATUS.md", "main", False, f"https://github.com/{slug}", None,
            parse(f"---\nname: {slug}\nstatus: active\npriority: high\n---\n## Next\n- [ ] Ship it\n"),
        )
        for slug in ("demo/one", "demo/two")
    ]

    async def load(self, force=False):
        return projects, []

    monkeypatch.setattr(github.Hub, "load", load)
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="es", self_update=False)))

    def serve(route):
        response = client.get(route.request.url)
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type", "text/plain"))

    browser, expect = chromium
    context = browser.new_context(viewport={"width": width, "height": 800})
    try:
        context.route("http://testserver/**", serve)
        page = context.new_page()
        page.add_init_script("window.EventSource = undefined")
        assert page.goto("http://testserver/").ok
        details = page.locator('details[data-project-id="demo/one"]')
        action = details.locator(".c-actions a").last
        expect(action).to_be_hidden()
        summary = details.locator("summary")
        summary.press("Enter")
        expect(action).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        projects.reverse()
        assert page.evaluate("window.BatonLive.refresh()")
        expect(page.locator(".c-name").first).to_have_text("demo/two")
        expect(summary).to_be_focused()
        expect(action).to_be_visible()
        expect(page.locator("details.project-details[open]")).to_have_count(1)
        summary.press("Space")
        expect(action).to_be_hidden()
    finally:
        context.close()
