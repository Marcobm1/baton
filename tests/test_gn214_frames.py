"""GN-214: another site cannot show Huo in a frame; Huo's own pages can."""

from __future__ import annotations

from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401

POLICY = "frame-ancestors 'self'"


def test_every_page_says_who_may_frame_it(tmp_path):
    for key in ("", "a-long-access-key"):
        client = TestClient(web.create_app(Settings(data_dir=tmp_path, access_key=key)))
        for path in ("/login", "/tasks/none", "/quotas"):         # signed out, these two end in /login
            answer = client.get(path)
            assert answer.headers["content-security-policy"] == POLICY and answer.headers["x-frame-options"] == "SAMEORIGIN", (key, path)
    static = client.get("/static/style.css").headers
    assert "x-frame-options" not in static and "content-security-policy" not in static


def test_another_site_shows_nothing_of_huo(chromium, server):  # noqa: F811
    browser, _expect = chromium
    base, _history = server
    context = browser.new_context()
    try:
        page = context.new_page()
        for site, shown in (("http://otro.test/", False), (f"{base}/marco", True)):
            page.route(site, lambda route: route.fulfill(content_type="text/html", body=f'<iframe src="{base}/tasks" width="600" height="400"></iframe>'))
            page.goto(site)
            page.wait_for_timeout(600)
            frame = page.frames[1]
            assert (frame.url.startswith(base) and frame.locator("nav").count() > 0) is shown, (site, frame.url)
    finally:
        context.close()
