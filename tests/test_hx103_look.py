"""HX-103: the pages once they have data, on a phone and on a computer, in a real browser."""

from __future__ import annotations

import re
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import quotas
from test_ao06_delivery import _fixture, _save
from test_chat_layout_browser import chat_site
from test_gn228_subagents import _app
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401
from test_hx95_update_browser import WIDTHS, _look
from test_orchestration import approve, confirm, create, make_app

LONG = "Rewrite the login redirect so that a phone that comes back from a notice lands where it was going"


@pytest.fixture
def site(tmp_path, monkeypatch):
    app, _, store = _app(tmp_path, monkeypatch, lang="es")
    _fixture(store)
    now = time.time()
    _save(store, "queued", now, 0, status="queued", priority="low", start_after=now + 7200)
    _save(store, "open", 9000, 9600, agent="opencode", model="", pr_url="https://github.com/x/demo/pull/2")
    store.save(replace(_save(store, "long", 9000, 9600), title=LONG))
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: [])
    with chat_site(app) as base:
        yield base


def _page(browser, width, height, theme="light"):
    return browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme, has_touch=width < 500, is_mobile=width < 500).new_page()


@browser_only
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width,height", WIDTHS)
def test_no_page_with_data_is_wider_than_the_screen(chromium, site, width, height, theme):  # noqa: F811
    browser, expect = chromium
    page = _page(browser, width, height, theme)
    for path in ("/ranking", "/ranking/delivery", "/ranking/evidence", "/tasks", "/tasks/a", "/tasks/queued", "/tasks/long"):
        assert page.goto(site + path).status == 200, path
        # A phone zooms out until everything fits: innerWidth grows with the page, so the width asked for is the one to compare with.
        assert page.evaluate("document.documentElement.scrollWidth") <= width, path
        _look(page, f"{path.strip('/').replace('/', '-')}-{theme}-{width}")
    page.goto(site + "/ranking/delivery")
    cell = page.locator("#delivery tbody td").nth(1)
    label = cell.evaluate("e => getComputedStyle(e, '::before').content")
    assert (label == '"Tareas"') is (width < 500)                                             # its column's name is beside it: the row of names is gone
    expect(page.locator("#delivery thead")).to_be_visible(visible=width > 500)
    page.context.close()


@browser_only
def test_what_a_finger_presses_and_what_the_bar_says(chromium, site):  # noqa: F811
    browser, _ = chromium
    page = _page(browser, 390, 820)
    page.goto(site + "/tasks/queued")
    assert page.locator(".cancel-form button.danger").bounding_box()["height"] >= 44
    page.goto(site + "/tasks")
    assert page.locator("a.task-line2-text").first.bounding_box()["height"] >= 40
    pale = page.locator(".pill.prio-low").evaluate("e => getComputedStyle(e).opacity")
    assert pale == "1"
    page.goto(site + "/tasks/long")
    parent = page.locator(".mobile-loc-parent")
    assert parent.evaluate("e => e.scrollWidth <= e.clientWidth"), parent.inner_text()        # a long title no longer leaves one letter of the project
    page.context.close()


def test_no_check_of_the_width_grows_with_the_page():
    """With is_mobile, innerWidth is as wide as what is in the page: "it fits" was always true. clientWidth stays."""
    blind = re.compile(r"scrollWidth *(?:<=?|>=?|-) *(?:window\.)?inner" + "Width")
    assert [one.name for one in Path(__file__).parent.glob("*.py") if blind.search(one.read_text(encoding="utf-8"))] == []


def test_an_objective_says_the_time_of_his_clock_and_whose_quota(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch, lang="es")
    ctx, client = app.state.ctx, TestClient(app, follow_redirects=False)
    begun = int(time.time())
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    approve(client, ctx, oid)
    page = client.get(f"/townhall/orchestrations/{oid}").text
    here = {time.strftime("%H:%M:%S", time.localtime(at)) for at in range(begun, int(time.time()) + 1)}
    said = re.findall(r">\d+ · (\d\d:\d\d:\d\d)<", page)
    assert len(said) >= 5 and set(said) <= here                                                # not the UTC of the journal's file
    until = {time.strftime("%Y-%m-%d %H:%M", time.localtime(at + 8 * 3600)) for at in (begun, time.time())}
    assert any(f"hasta {one}" in page for one in until) and "UTC" not in page
    assert "Cuota de Claude Code, %" in page and "quota_percent" not in page
    assert "Detalles · intentos: 1<" in page
