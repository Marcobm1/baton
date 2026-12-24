"""HX-94: letters in the list of what the side panel opens, its tabs in his order, and what an update stops."""
from __future__ import annotations

import os
import time

import pytest

from baton import restart_continue
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_chat_mode_switch import env  # noqa: F401
from test_hx20_workbench import site  # noqa: F401
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401
from test_hx95_update import NEW, Updater

SHOTS = os.environ.get("HUO_SHOTS", "")


def _look(page, name):
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, f"{name}.png"))


def _open(browser, base, width, mode="dark"):
    page = browser.new_page(viewport={"width": width, "height": 820}, color_scheme=mode)
    page.goto(base + "/chat?agent=opencode")
    page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
    page.locator("[data-panel-toggle]").click()
    return page


@browser_only
def test_a_letter_opens_one_and_the_arrows_go_through_them(chromium, site):  # noqa: F811
    browser, expect = chromium
    page = _open(browser, site[0], 1440)
    page.get_by_role("button", name="Open another tab").click()
    rows = page.locator(".wb-start-row")
    letters = rows.locator("kbd").all_text_contents()
    assert len(letters) == rows.count() == len(set(letters))
    _look(page, "panel-letters")
    page.keyboard.press("ArrowDown")
    expect(rows.first).to_be_focused()
    page.keyboard.press("ArrowUp")
    expect(rows.last).to_be_focused()
    page.keyboard.press("f")
    expect(page.get_by_role("tab", name="Files")).to_have_attribute("aria-selected", "true")
    expect(page.get_by_role("tab", name="Files")).to_be_focused()
    page.locator(".wb-search").fill("d")                                       # writing is writing
    expect(page.get_by_role("tab", name="Files")).to_have_attribute("aria-selected", "true")
    page.close()


@browser_only
def test_the_tabs_stay_in_his_order(chromium, site):  # noqa: F811
    browser, expect = chromium
    page = _open(browser, site[0], 1440)
    for letter in "FC":
        page.get_by_role("button", name="Open another tab").click()
        page.keyboard.press(letter.lower())
    names = page.locator(".wb-tab-name span")
    expect(names).to_have_text(["Changes", "Files", "Context"])
    one, last = page.get_by_role("tab", name="Changes").bounding_box(), page.get_by_role("tab", name="Context").bounding_box()
    page.mouse.move(one["x"] + 20, one["y"] + 10)
    page.mouse.down()
    page.mouse.move(last["x"] + last["width"] - 4, last["y"] + 10, steps=12)
    _look(page, "panel-carried")
    page.mouse.up()
    expect(names).to_have_text(["Files", "Context", "Changes"])
    expect(page.get_by_role("tab", name="Context")).to_have_attribute("aria-selected", "true")       # carrying it did not open it
    page.get_by_role("tab", name="Changes").click()                            # and a press still does
    expect(page.get_by_role("tab", name="Changes")).to_have_attribute("aria-selected", "true")
    page.get_by_role("tab", name="Changes").click(button="right")
    expect(page.get_by_role("menuitem", name="Move to the right")).to_have_count(0)
    page.get_by_role("menuitem", name="Move to the left").click()
    expect(names).to_have_text(["Files", "Changes", "Context"])
    expect(page.get_by_role("tab", name="Changes")).to_be_focused()
    page.reload()
    expect(names).to_have_text(["Files", "Changes", "Context"]) if page.locator(".wb-tab").count() else None
    assert page.evaluate("Object.values(localStorage).some(v => v === JSON.stringify(['files', 'changes', 'context']))")
    page.close()


# ------------------------------------------------------------------ what an update stops

def test_it_names_what_works_now_and_what_becomes_of_it(huo):  # noqa: F811
    app, client, headers = huo
    app.state.ctx.updater = app.state.ctx.update_view.updater = Updater(pending=NEW, reason="testing", took=1500.0, since=time.time())
    assert client.get("/api/update").json()["stops"] == []
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    assert client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "write a.txt x"}).status_code == 202
    _wait(lambda: bool(chat.pending))
    said = client.get("/api/update").json()["stops"]
    assert [(one["name"], one["goes_on"]) for one in said] == [("write a.txt x", True)] and f"thread={chat._thread_id}" in said[0]["href"]
    restart_continue.set_enabled(app.state.ctx.store.dir, False)
    assert client.get("/api/update").json()["stops"][0]["goes_on"] is False
    app.state.ctx.updater = app.state.ctx.update_view.updater = Updater()      # nothing to put in: nothing stops
    assert client.get("/api/update").json()["stops"] == []


@browser_only
@pytest.mark.parametrize(("width", "mode"), [(1440, "dark"), (390, "light")])
def test_the_card_of_the_update_says_it(chromium, huo, width, mode):  # noqa: F811
    browser, expect = chromium
    app, client, headers = huo
    app.state.ctx.updater = app.state.ctx.update_view.updater = Updater(pending=NEW, reason="asked", took=1500.0)
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "write a.txt x"})
    _wait(lambda: bool(chat.pending))
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 820}, color_scheme=mode)
        page.goto(base + "/chat?agent=claude-code")
        if width < 960:
            page.locator(".sidebar-toggle").click()
        page.locator(".lk-foot [data-update-spot]" if width < 960 else ".rail [data-update-spot]").click()
        card = page.locator("#up-card")
        expect(card.locator(".up-notes").first.locator("li")).to_have_text(["write a.txt xgoes on by itself"])
        page.wait_for_timeout(100)
        _look(page, f"update-stops-{width}")
        page.close()
