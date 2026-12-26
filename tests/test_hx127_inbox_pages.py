"""HX-127 in the browser: a row is read, answered, dismissed or put off without leaving the inbox, and his other devices know."""

from __future__ import annotations

import json
import re
import time

import pytest
from playwright.sync_api import expect

from baton import aide_looks, chat_approvals, github, web
from baton.config import Settings
from baton.i18n import strings
from test_chat_browser import chromium  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx127_inbox import fill, talk

ES = strings("es")


@pytest.fixture
def site(tmp_path, monkeypatch):
    async def none(self, *_a, **_k):
        return [], []

    monkeypatch.setattr(github.Hub, "load", none)
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, chat_scratch=str(tmp_path / "s")))
    ctx = app.state.ctx
    ids = fill(ctx)
    with chat_site(app) as base:
        yield base, ctx, ids


@pytest.fixture
def device(chromium):  # noqa: F811
    opened = []

    def start(width: int = 1400, **more):
        context = chromium[0].new_context(viewport={"width": width, "height": 900}, service_workers="block", reduced_motion="reduce", **more)
        page = context.new_page()
        page.faults = []
        page.on("pageerror", lambda e: page.faults.append(str(e)))
        opened.append((context, page))
        return page

    yield start
    faults = [fault for _, page in opened for fault in page.faults]
    for context, _ in opened:
        context.close()
    assert faults == []


def row(page, key: str):
    return page.locator(f'.ib-row[data-ib-key="{key}"]')


def test_reading_one_takes_it_from_the_new_ones_on_every_device(site, device):
    base, _ctx, ids = site
    pc, phone = device(), device(390, is_mobile=True, has_touch=True)
    pc.goto(base + "/inbox")
    phone.goto(base + "/tasks")
    dot = phone.locator(".tab-bar [data-inbox-dot]")
    expect(dot).to_be_visible()
    one = row(pc, f"chat:{ids['answer']}")
    counter = pc.locator("[data-ib-count]")
    before = int(counter.inner_text())
    one.hover()
    one.get_by_role("button", name=ES["ib_read"]).click()
    expect(one).to_have_count(0)
    expect(counter).to_have_text(str(before - 1))
    expect(pc.get_by_text(ES["ib_read_done"])).to_be_visible()
    pc.locator(".notify-stack").get_by_role("button").first.click()                # Undo
    expect(one).to_be_visible()
    pc.get_by_role("button", name=ES["ib_read_all"]).click()
    expect(pc.locator(".ib-row")).to_have_count(1)                                 # what waits for him stays, read
    expect(row(pc, "t-pull:pr")).not_to_have_class("is-new")
    expect(pc.get_by_role("button", name=ES["ib_read_all"])).to_be_hidden()
    expect(counter).to_be_hidden()
    expect(pc.locator(".rail [data-inbox-dot]")).to_be_hidden()
    expect(dot).to_be_hidden(timeout=9000)                                         # without touching the phone
    expect(phone.locator(".tab-bar a[href='/inbox']")).to_have_attribute("aria-label", ES["ib_title"])
    pc.goto(base + "/inbox?show=all")
    again = row(pc, f"chat:{ids['answer']}")
    again.hover()
    again.get_by_role("button", name=ES["ib_unread"]).click()
    expect(dot).to_be_visible(timeout=9000)


def test_opening_what_it_says_is_reading_it(site, device):
    base, _ctx, ids = site
    page = device()
    page.goto(base + "/inbox")
    row(page, f"chat:{ids['yesterday']}").locator(".ib-title").click()
    page.wait_for_url(f"**thread={ids['yesterday']}*")
    page.goto(base + "/inbox")
    expect(row(page, f"chat:{ids['answer']}")).to_be_visible()
    expect(row(page, f"chat:{ids['yesterday']}")).to_have_count(0)
    # And the other way round: a task opened from its own page.
    page.goto(base + "/tasks/t-done")
    page.goto(base + "/inbox")
    expect(row(page, f"chat:{ids['answer']}")).to_be_visible()
    expect(row(page, "t-done:done")).to_have_count(0)


def test_a_proposal_is_dismissed_and_brought_back(site, device):
    base, ctx, ids = site
    page = device()
    page.goto(base + "/inbox")
    [open_one] = aide_looks.waiting(ctx.settings.data_dir)
    mine = row(page, f"look:{open_one['id']}")
    expect(mine.get_by_role("link", name=ES["hp_start"])).to_have_attribute("href", f"/chat?aide={ids['aide']}&proposal={open_one['id']}")
    mine.get_by_role("button", name=ES["hp_dismiss"]).click()
    expect(mine).to_have_count(0)
    assert aide_looks.waiting(ctx.settings.data_dir) == []
    page.locator(".notify-stack").get_by_role("button").first.click()
    expect(mine).to_be_visible()


def test_a_permission_is_answered_without_leaving(site, device, monkeypatch):
    base, ctx, _ids = site
    thread, now = talk(ctx, "Preparar la versión", 30, agent="codex", answer=""), time.time()
    asked = {"chat_id": "c1", "id": "p1", "thread_id": thread, "kind": "approval", "agent": "codex", "agent_label": "Codex", "folder": "web", "title": "npm run build", "what": "npm run build && git tag v2",
             "whole": True, "since": now, "waiting": 1, "expires": now + 500, "href": "/chat"}
    waiting = [asked]
    monkeypatch.setattr(chat_approvals, "pending", lambda chats, now=None: list(waiting))
    page, sent = device(), []

    def answered(route):
        sent.append((route.request.post_data_json, bool(route.request.headers.get("x-baton-csrf"))))
        waiting.clear()
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True}))

    page.route("**/api/agents/c1/permission", answered)
    page.goto(base + "/inbox")
    mine = row(page, f"chat-{thread}:ask-p1")
    expect(mine).to_contain_text("npm run build && git tag v2")
    assert page.locator(".ib-row").first.get_attribute("data-ib-key") == f"chat-{thread}:ask-p1"
    mine.get_by_role("button", name=ES["ag_deny"]).click()
    expect(mine).to_have_count(0)
    assert sent == [({"id": "p1", "allow": False}, True)]
    expect(page.get_by_text(ES["ib_denied"])).to_be_visible()


def test_with_the_keyboard_it_goes_on_from_the_next_one(site, device):
    base, _ctx, ids = site
    page = device()
    page.goto(base + "/inbox")
    title = row(page, f"chat:{ids['answer']}").locator(".ib-title")
    title.focus()
    page.keyboard.press("Tab")
    read = row(page, f"chat:{ids['answer']}").get_by_role("button", name=ES["ib_read"])
    expect(read).to_be_focused()
    expect(read).to_be_visible()
    page.keyboard.press("Enter")
    expect(row(page, f"chat:{ids['answer']}")).to_have_count(0)
    expect(row(page, "t-done:done").get_by_role("button", name=ES["ib_read"])).to_be_focused()       # once more, and that one is read too
    page.keyboard.press("Enter")
    expect(row(page, "t-done:done")).to_have_count(0)


def test_what_is_put_off_folds_away_here_and_on_tasks(site, device):
    base, _ctx, _ids = site
    page = device()
    page.goto(base + "/inbox")
    mine = row(page, "t-pull:pr")
    mine.hover()
    mine.get_by_role("button", name=ES["snooze_later"]).click()
    page.locator('#snooze-menu [data-snooze-for="tomorrow"]').click()
    expect(mine).to_be_hidden()
    expect(page.locator(".snooze-fold-btn")).to_be_visible()
    page.goto(base + "/tasks")
    expect(page.locator('.task-card[data-snooze-key="t-pull:pr"]')).to_have_class(re.compile("is-snoozed"))


@pytest.mark.parametrize("width", [390, 820, 1400])
def test_it_fits(site, device, width):
    base, _ctx, _ids = site
    page = device(width, **({"is_mobile": True, "has_touch": True} if width < 900 else {}))
    page.goto(base + "/inbox?show=all")
    expect(page.locator(".ib-row").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    cut = page.evaluate("[...document.querySelectorAll('.ib-does > :not([hidden])')].filter(b => b.getBoundingClientRect().bottom > b.closest('.ib-row').getBoundingClientRect().bottom + 1).length")
    assert cut == 0
