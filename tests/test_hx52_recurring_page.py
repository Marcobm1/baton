"""HX-52: a recurring template is a row with its switch, and its form is the new task's. Since HX-79 the form is on the
page only when it is asked for ("New", Edit, or nothing there yet)."""

from __future__ import annotations

import os
import re

import pytest

import test_chat_browser as visual
from baton import recurring as rc
from test_queue_edits_browser import _serve
from test_tl16_recurring import _app, template

chromium = visual.chromium


def test_the_switch_says_how_it_is_and_the_form_waits_to_be_asked_for(tmp_path, monkeypatch):
    client, ctx = _app(tmp_path, monkeypatch, "en")
    page = client.get("/tasks/recurring").text
    assert 'id="recurring-form"' in page                                # nothing yet: the form is the page
    ctx.recurring.save(template(id="a1b2c3d4", title="<b>Uno</b>"))
    ctx.recurring.save(template(id="b1b2c3d4", weekdays=tuple(range(7)), enabled=False))
    page = client.get("/tasks/recurring").text
    assert re.findall(r'role="switch" aria-checked="(\w+)"', page) == ["true", "false"]
    assert 'aria-label="On: &lt;b&gt;Uno&lt;/b&gt;"' in page and "<b>Uno" not in page and "Every day" in page
    assert 'id="recurring-form"' not in page and 'href="/tasks/recurring?new=1#recurring-form"' in page
    for asked in ("new=1", "edit=a1b2c3d4", "error=x"):
        assert 'id="recurring-form"' in client.get(f"/tasks/recurring?{asked}").text


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
@pytest.mark.parametrize("width", [390, 1280])
def test_days_agent_and_switch_without_scripts(chromium, tmp_path, monkeypatch, width):  # noqa: F811
    client, ctx = _app(tmp_path, monkeypatch, "en")
    ctx.recurring.save(template(id="a1b2c3d4"))
    server, worker, sock = _serve(client.app)
    browser, expect = chromium
    context = browser.new_context(viewport={"width": width, "height": 900}, java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/tasks/recurring?edit=a1b2c3d4")
        days = page.locator(".recurring-days label")
        expect(days).to_have_count(7)
        tops = {round(days.nth(n).bounding_box()["y"]) for n in range(7)}
        assert len(tops) == 1                                               # one row, also on a phone
        days.nth(6).click()
        page.locator("button[type=submit]", has_text="Save").click()
        expect(page.locator("#recurring-list")).to_contain_text("Sun")
        assert 6 in ctx.recurring.get("a1b2c3d4").weekdays
        page.get_by_role("switch").click()
        expect(page.get_by_role("switch")).to_have_attribute("aria-checked", "false")
        assert not ctx.recurring.get("a1b2c3d4").enabled
        assert ctx.recurring.list()[0].weekly_cap == rc.DEFAULT_CAP
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
