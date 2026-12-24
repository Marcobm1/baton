"""HX-95: the round button of the update, its card and what a page says to its app, in a real browser."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from baton import reach, web
from baton.config import Settings
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx95_update import NEW, OLD, Updater

SHOTS = os.environ.get("HUO_SHOTS", "")
WIDTHS = [(1440, 900), (390, 820)]


def _look(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def _updater(app, **how):
    one = Updater(**{"took": 1500.0} | how)
    one.request_manual = lambda: one.calls.append("manual")
    app.state.ctx.update_view.updater = app.state.ctx.updater = one
    return one


@browser_only
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width,height", WIDTHS)
@pytest.mark.parametrize("kind,how,tone", [
    ("testing", {"pending": NEW, "reason": "testing"}, "work"), ("asked", {"pending": NEW, "reason": "asked"}, "go"),
    ("failed", {"pending": NEW, "reason": "skipped", "failed_target": NEW}, "bad"), ("updated", {"before": OLD, "running": NEW}, "news")])
def test_the_button_says_how_the_update_goes(chromium, huo, width, height, kind, how, tone, theme):  # noqa: F811
    browser, expect = chromium
    app, _, _ = huo
    updater = _updater(app, **how | {"since": time.time() - 720})
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme, has_touch=width < 500, is_mobile=width < 500)
        page = context.new_page()
        page.add_init_script("localStorage.getItem('huo-update-read') || localStorage.setItem('huo-update-read', 'aaaaaaa')")
        page.goto(base + "/chat?agent=claude-code")
        if width < 960:
            page.locator(".sidebar-toggle").click()
        spot = page.locator(".lk-foot [data-update-spot]" if width < 960 else ".rail [data-update-spot]")
        expect(spot).to_be_visible()
        expect(spot).to_have_attribute("data-tone", tone)
        spot.click()
        card = page.locator("#up-card")
        expect(card.locator(".up-notes li")).to_have_count(8)
        box = card.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] >= 0 and box["y"] + box["height"] <= height
        expect(card.locator(".up-notes a").first).to_have_attribute("href", "https://github.com/me/huo/pull/12")
        page.wait_for_timeout(100)
        _look(page, f"update-{kind}-{theme}-{width}")
        if kind in ("asked", "failed"):
            card.locator(".up-do .btn").first.click()
            expect(card.locator(".up-do .btn").first).to_have_attribute("aria-disabled", "true")
            _wait(lambda: "manual" in updater.calls or page.wait_for_timeout(20))        # the button goes off before its request arrives
        page.keyboard.press("Escape")
        expect(card).to_be_hidden()
        expect(spot).to_be_focused() if kind != "updated" else expect(spot).to_be_hidden()        # read: it has nothing more to say
        context.close()


@browser_only
def test_there_is_no_button_while_there_is_nothing_to_say(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app, _, _ = huo
    _updater(app, before=OLD, running=NEW)
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(base + "/chat?agent=claude-code")                       # the first time here nothing is news
        expect(page.locator(".rail .theme-cycle")).to_be_visible()
        expect(page.locator(".rail [data-update-spot]")).to_be_hidden()
        page.goto(base + "/tasks")
        expect(page.locator(".rail .theme-cycle")).to_be_visible()
        expect(page.locator(".rail [data-update-spot]")).to_be_hidden()
        page.close()


@browser_only
@pytest.mark.parametrize("width,height", WIDTHS)
def test_the_other_pages_have_it_too(chromium, huo, width, height):  # noqa: F811
    browser, expect = chromium
    app, _, _ = huo
    _updater(app, pending=NEW, reason="asked")
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(base + "/tasks")
        if width < 960:
            expect(page.locator(".tab-more [data-update-dot]")).to_be_visible()
            page.locator(".tab-more > summary").click()
        spot = page.locator(".tab-update" if width < 960 else ".rail [data-update-spot]")
        expect(spot).to_be_visible()
        _look(page, f"tasks-{width}")
        spot.click()
        expect(page.locator("#up-card h3")).to_be_visible()
        _look(page, f"tasks-card-{width}")
        page.close()


@browser_only
def test_a_page_of_the_version_before_says_it_there(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app, _, _ = huo
    _updater(app)
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(base + "/chat?agent=claude-code")
        page.route("**/api/needs", lambda route: route.fulfill(status=200, headers={"X-Huo-Build": "ccccccc-1", "Content-Type": "application/json"}, body='{"keys": [], "items": []}'))
        page.evaluate("fetch('/api/needs')")
        spot = page.locator(".rail [data-update-spot]")
        expect(spot).to_have_attribute("data-tone", "go")
        assert page.locator(".stale-code").count() == 0
        page.goto(base + "/tasks")
        page.evaluate("document.querySelector('.rail').style.display = 'none'; fetch('/api/needs')")
        expect(page.locator(".stale-code")).to_be_visible()                # with no button in sight, as always
        page.close()


SHELL = """window.said = []; window.HuoShell = {
  postMessage(text) { said.push(JSON.parse(text)); }, addEventListener(kind, run) { this.run = run; },
  tell(update) { this.run({ data: JSON.stringify({ shell: 'desktop', version: '0.1.7', os: 'windows', update }) }); } };"""


@browser_only
def test_the_page_and_its_app_talk(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app, _, _ = huo
    _updater(app)
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, color_scheme="dark")
        page.add_init_script(SHELL)
        page.goto(base + "/chat?agent=claude-code")
        page.wait_for_function("said.some(x => x.do === 'viewing')")
        said = page.evaluate("said")
        look = next(x for x in said if x["do"] == "look")
        assert said[0] == {"do": "hello"} and look["dark"] is True and look["high"] == 52
        assert all(len(look[key]) == 7 and look[key][0] == "#" for key in ("bar", "ink")) and look["bar"] != look["ink"]
        assert {"do": "viewing", "link": "/chat"} in said
        page.evaluate("document.documentElement.dataset.theme = 'light'")
        page.wait_for_function("said.filter(x => x.do === 'look').length === 2 && !said.findLast(x => x.do === 'look').dark")
        page.evaluate("HuoNotices.badge(3)")
        assert {"do": "badge", "n": 3} in page.evaluate("said")

        spot, card = page.locator(".rail [data-update-spot]"), page.locator("#up-card")
        page.evaluate("HuoShell.tell({ state: 'current' })")
        expect(page.locator("html")).to_have_attribute("data-shell", "desktop")
        expect(spot).to_be_hidden()
        page.evaluate("HuoShell.tell({ state: 'available', version: '0.1.8' })")
        spot.click()
        card.locator(".up-app .btn").click()
        assert {"do": "download"} in page.evaluate("said")
        page.evaluate("HuoShell.tell({ state: 'downloading', version: '0.1.8', percent: 40 })")
        expect(card.locator(".up-app")).to_contain_text("40")
        _look(page, "app-downloading")
        page.evaluate("HuoShell.tell({ state: 'ready', version: '0.1.8' })")
        card.locator(".up-app .btn").click()
        assert {"do": "install"} in page.evaluate("said")
        page.evaluate("HuoShell.run({ data: 'not json' }); HuoShell.run({ data: JSON.stringify({ shell: '<b>', version: 1 }) })")
        assert page.evaluate("HuoApp.is") == "desktop"
        page.close()


@browser_only
def test_outside_an_app_nothing_is_said(chromium, huo):  # noqa: F811
    browser, _ = chromium
    app, _, _ = huo
    with chat_site(app) as base:
        page = browser.new_page()
        wrong = []
        page.on("pageerror", lambda error: wrong.append(str(error)))
        page.goto(base + "/chat?agent=claude-code")
        assert page.evaluate("[HuoApp.is, HuoApp.now, document.documentElement.dataset.shell || '']") == ["", None, ""] and not wrong
        assert json.loads(page.evaluate("document.getElementById('huo-update').textContent"))["now"]["state"] == "off"
        page.close()


WINDOW = ":root { --wco-high: 40px !important; --wco-right: 138px !important; }"          # what a window with its buttons in the page says


@browser_only
def test_the_top_bars_leave_room_for_the_buttons_of_a_window(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app, _, _ = huo
    _updater(app)
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        for path, last in (("/chat?agent=claude-code", ".chat-topbar .chat-menu"), ("/tasks", "main .page-head .btn >> nth=-1"), ("/settings", "main h2 >> nth=0")):
            page.goto(base + path)
            before = page.locator(last).bounding_box()
            page.add_style_tag(content=WINDOW)
            after = page.locator(last).bounding_box()
            assert after["x"] + after["width"] <= 1440 - 138 or after["y"] >= 40, path
            assert before["y"] < 60 or path == "/settings"
            _look(page, "window" + path.split("?")[0].replace("/", "-"))
        assert page.evaluate("getComputedStyle(document.querySelector('.lk-top')).webkitAppRegion || 'drag'") == "drag"
        page.goto(base + "/chat?agent=claude-code")
        page.add_style_tag(content=WINDOW)
        page.locator("[data-panel-toggle]").click()
        head = page.locator(".wb-head").bounding_box()
        assert head["x"] + head["width"] > 1400
        for one in page.locator(".wb-head > *:visible").all():
            box = one.bounding_box()
            assert box["x"] + box["width"] <= 1440 - 138
        _look(page, "window-panel")
        page.close()


@browser_only
def test_the_code_of_a_phone_can_go_to_the_app(chromium, tmp_path, monkeypatch):  # noqa: F811
    browser, expect = chromium
    monkeypatch.setattr(reach, "program", lambda: None)
    app = web.create_app(Settings(data_dir=tmp_path, self_update=False, access_key="k" * 24))
    with chat_site(app) as base:
        code = "a" * 32
        for agent in ("Mozilla/5.0 (Linux; Android 16) Chrome/140", "Mozilla/5.0 (Windows NT 10.0) Chrome/140"):        # not at an address without https
            context = browser.new_context(user_agent=agent)
            page = context.new_page()
            page.goto(f"{base}/pair#{code}")
            expect(page.locator("[data-pair] button")).to_be_visible()
            expect(page.locator("[data-pair-app]")).to_be_hidden()
            context.close()
        context = browser.new_context(user_agent="Mozilla/5.0 (Linux; Android 16) Chrome/140", ignore_https_errors=True)
        page = context.new_page()
        page.route("https://pc.example/**", lambda route: route.fulfill(response=page.request.get(base + route.request.url.split("pc.example")[1])))
        page.goto(f"https://pc.example/pair#{code}")
        link = page.locator("[data-pair-app]")
        expect(link).to_be_visible()
        href = link.get_attribute("href")
        assert href.startswith("intent://open?address=https%3A%2F%2Fpc.example&path=%2Fpair%23" + code + "#Intent;scheme=huo;")
        assert "releases%3Fq%3Dandroid" in href                      # HX-102: a page that is there also before its first release
        _look(page, "pair")
        context.close()
