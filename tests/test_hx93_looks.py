"""HX-93: a device that only looks: it reads conversations, tasks and quotas, and the server refuses the rest."""

from __future__ import annotations

import re

import pytest

from baton import devices, web
from baton.config import Settings
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401
from test_hx77_devices import KEY, PHONE, URL, _browser, _head, _in, _pair, app  # noqa: F401


def _code(client, looks=True):
    return client.post("/api/devices/offer", headers=_head(client), json={"looks": looks}).json()["url"].split("#")[1]


@pytest.fixture
def pair(app):  # noqa: F811
    """(the one he is in with, one that only looks)."""
    mine, other = _in(app), _browser(app, PHONE)
    assert _pair(other, _code(mine)).status_code == 303
    return mine, other


def _all(routes):
    for one in routes:
        if hasattr(one, "original_router"):
            yield from _all(one.original_router.routes)
        elif getattr(one, "methods", None):
            yield one


def test_whatever_changes_something_is_refused_to_it(app, pair):  # noqa: F811
    """Every order of Huo, also the ones that will be written later: only reading and leaving are allowed."""
    _, other = pair
    asked = 0
    for route in _all(app.routes):
        for method in route.methods - {"GET", "HEAD"}:
            path = re.sub(r"\{[^}]+\}", "x", route.path)
            if path in ("/logout", "/login", "/pair", "/api/machines/heartbeat") or path.startswith("/api/hooks/"):       # these ask for a secret of their own
                continue
            asked += 1
            answer = other.request(method, path, headers={"x-baton-csrf": "x"})
            assert answer.status_code in (401, 403), (method, path, answer.status_code)
            if answer.status_code == 403:
                assert "only looks" in answer.json()["detail"], (method, path)
    assert asked > 200


def test_it_reads_and_does_not_see_what_is_of_the_computer(pair):
    mine, other = pair
    for path in ("/", "/chat", "/tasks", "/quotas", "/api/chat-threads", "/api/tasks", "/api/quotas", "/healthz"):
        assert other.get(path).status_code == 200, path
    for path in ("/settings", "/Settings/", "/notes", "/tools", "/tasks/new", "/share", "/api/settings/log", "/api/settings/programs", "/api/devices", "/api/devices/reach",
                 "/api/mcp-servers", "/api/terminals", "/api/terminals/events?of=x:0", "/api/web/servers", "/api/workbench/file?folder=x&path=y", "/api/outside/folders",
                 "/api/chat-projects/browse", "/openapi.json"):
        assert other.get(path).status_code in (403, 404), path
        assert "only looks" in other.get(path).text or other.get(path).status_code == 404, path
    page = other.get("/settings", headers={"accept": "text/html"})
    assert page.status_code == 403 and "<html" in page.text and "This device only looks" in page.text
    assert mine.get("/settings").status_code == 200


def test_the_page_of_the_chat_has_no_box_to_write_in(pair):
    _, other = pair
    page = other.get("/chat?agent=claude-code").text
    assert "data-looks" in page and "This device only looks" in page and "data-form" not in page and "workbench-loader.js" not in page


def test_he_sees_which_one_it_is_and_signs_it_out(pair):
    mine, other = pair
    listed = mine.get("/api/devices").json()["devices"]
    one = next(each for each in listed if not each["mine"])
    assert one["looks"] and not next(each for each in listed if each["mine"])["looks"] and "only looks" in mine.get("/settings").text
    assert mine.delete(f"/api/devices/{one['id']}", headers=_head(mine)).status_code == 200 and other.get("/api/tasks").status_code == 401


def test_it_can_leave_and_come_back_as_more_only_with_another_code(app, pair):  # noqa: F811
    mine, other = pair
    # A code of the same kind changes nothing; one for everything makes it another device.
    before = {one["id"] for one in mine.get("/api/devices").json()["devices"]}
    _pair(other, _code(mine))
    assert {one["id"] for one in mine.get("/api/devices").json()["devices"]} == before
    _pair(other, _code(mine, looks=False))
    assert other.get("/settings").status_code == 200 and not any(one["looks"] for one in mine.get("/api/devices").json()["devices"])
    third = _browser(app, PHONE)
    _pair(third, _code(mine))
    token = re.search(r'name="csrf" value="([^"]+)"', third.get("/").text)[1]
    assert third.post("/logout", data={"csrf": token}).headers["location"] == "/login" and third.get("/api/tasks").status_code == 401


def test_a_list_that_is_lost_does_not_make_it_more(app, pair):  # noqa: F811
    _, other = pair
    app.state.ctx.devices._all.clear()
    assert other.get("/api/tasks").status_code == 200 and other.get("/settings").status_code == 403


def test_what_may_be_looked_at_is_told_by_address():
    assert devices.may_look("GET", "/api/webby") and devices.may_look("HEAD", "/tasks/t1") and not devices.may_look("GET", "/API/Terminals/x")
    assert not devices.may_look("DELETE", "/logout") and not devices.may_look("OPTIONS", "/") and devices.may_look("POST", "/logout")
    assert not devices.only_looks(devices.new_id()) and devices.only_looks(devices.new_id(True)) and devices.new_id(True).isalnum()


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_adds_one_that_only_looks_and_it_reads(chromium, tmp_path, monkeypatch, width):  # noqa: F811
    browser, expect = chromium
    from baton import reach
    monkeypatch.setattr(reach, "program", lambda: None)
    site = web.create_app(Settings(data_dir=tmp_path, self_update=False, access_key=KEY, public_url=URL))
    thread = site.state.ctx.chat_history.create_thread(agent="claude-code", model="m", effort="low", folder_key="x", title="La de antes")
    site.state.ctx.chat_history.append_message(thread["id"], "user", "¿Qué hora es?")
    site.state.ctx.chat_history.append_message(thread["id"], "assistant", "Las cuatro.")
    other = site.state.ctx.chat_history.create_thread(agent="claude-code", model="m", effort="low", folder_key="x", title="La otra")
    site.state.ctx.chat_history.append_message(other["id"], "assistant", "Mañana.")
    with chat_site(site) as base:
        first, second = browser.new_context(viewport={"width": 1280, "height": 900}), browser.new_context(viewport={"width": width, "height": 844})
        errors = []
        try:
            page = first.new_page()
            page.goto(f"{base}/login")
            page.locator("input[type=password]").fill(KEY)
            page.keyboard.press("Enter")
            page.wait_for_url(f"{base}/")
            page.goto(f"{base}/settings#sessions")
            page.locator("[data-device-add]").click()
            only = page.get_by_role("checkbox", name="Only to look")
            expect(only).not_to_be_checked()
            with page.expect_response(lambda r: r.url.endswith("/api/devices/offer") and r.request.method == "POST") as again:
                only.focus()
                page.keyboard.press("Space")
            expect(only).to_be_checked()
            expect(only).to_be_focused()
            phone = second.new_page()
            phone.on("pageerror", lambda e: errors.append(str(e)))
            phone.goto(f"{base}/pair#{again.value.json()['url'].split('#')[1]}")
            phone.locator("form button[type=submit]").click()
            phone.wait_for_url(f"{base}/")
            expect(page.locator("[data-device-list]")).to_contain_text("only looks")
            phone.goto(f"{base}/chat?agent=claude-code&thread={thread['id']}")
            expect(phone.locator("[data-saved-log]")).to_contain_text("Las cuatro.")
            expect(phone.get_by_role("textbox", name="Message")).to_have_count(0)
            assert phone.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            rows = phone.locator("[data-thread-list] .thread-item")          # the list too, though there is no box to start it
            expect(rows).to_have_count(2)
            if width < 960:
                phone.locator("[data-sidebar-toggle]:visible").first.click()
            expect(phone.locator("[data-sidebar-new]")).to_be_hidden()
            rows.filter(has_text="La otra").locator("a").click()
            expect(phone.locator("[data-saved-log]")).to_contain_text("Mañana.")
            phone.goto(f"{base}/tasks")
            expect(phone.locator('a[href^="/tasks/new"]:visible')).to_have_count(0)
            assert errors == []
        finally:
            first.close()
            second.close()
