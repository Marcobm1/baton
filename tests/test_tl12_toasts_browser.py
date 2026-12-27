"""TL-12 in a real browser, with a fake clock: a toast shown while the page is hidden is
still there when it becomes visible, three stack, hover pauses; Undo after Later, Dismiss
and Mark all seen puts the row back; "2m ago" turns into "3m ago" at the minute.
Runs in CI's browser job; skipped where Playwright's Chromium is missing."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_task_rows import _task

BASE = "http://testserver"
PR = "https://github.com/u/demo/pull/7"
# The page's visibility, driven by the test: Playwright pages are always visible.
HIDDEN = """
window.__hidden = false;
Object.defineProperty(document, "hidden", {configurable: true, get: () => window.__hidden});
Object.defineProperty(document, "visibilityState", {configurable: true,
  get: () => window.__hidden ? "hidden" : "visible"});
window.__setHidden = (h) => { window.__hidden = h; document.dispatchEvent(new Event("visibilitychange")); };
window.EventSource = undefined;
"""


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="en", self_update=False))
    now = time.time()
    app.state.ctx.store.save_many([
        _task("openpr", title="Add the login page", status="done", finished_at=now - 125, pr_url=PR),
        _task("broken", title="Fix the footer", status="failed", finished_at=now - 100),
    ])
    return serve_from(TestClient(app))


def _page(browser, served, width=1200):
    context = browser.new_context(viewport={"width": width, "height": 800})
    context.add_init_script(HIDDEN)
    context.route(f"{BASE}/**", served)
    page = context.new_page()
    page.clock.install()
    return context, page


def _show_tasks_with_paused_clock(page):
    page.emulate_media(reduced_motion="reduce")
    assert page.goto(BASE + "/tasks").ok
    # Only run_for advances the countdown, even on a busy browser worker.
    page.clock.pause_at(page.evaluate("new Date(Date.now() + 60_000).toISOString()"))


def test_a_toast_waits_while_hidden_and_three_stack(chromium, served):  # noqa: F811
    browser, expect = chromium
    context, page = _page(browser, served)
    try:
        _show_tasks_with_paused_clock(page)
        toasts = page.locator("[data-notify]")
        page.evaluate("__setHidden(true)")
        page.evaluate('BatonNotify.toast("Merged", {kind: "ok"})')
        page.clock.run_for(60_000)                    # a minute in a hidden tab: nothing counted
        expect(toasts).to_have_count(1)
        page.evaluate("__setHidden(false)")
        page.clock.run_for(3_000)
        expect(toasts).to_have_text("Merged")         # seen now, still there
        page.clock.run_for(2_000)
        expect(toasts).to_have_count(0)               # 4.5 s of visible time, then gone

        # Up to three stacked; a fourth pushes out the oldest; the same text replaces itself.
        for text in ("one", "two", "three", "four", "four"):
            page.evaluate("t => BatonNotify.toast(t)", text)
        expect(toasts).to_have_count(3)
        expect(toasts.nth(0)).to_have_text("two")
        expect(toasts.nth(2)).to_have_text("four")

        # A bottom-anchored stack would slide the oldest out from under a still
        # pointer if the newer ones expired. Keep all three in place together.
        first = toasts.first
        first.hover()
        assert first.evaluate("el => el.matches(':hover')")
        before = first.bounding_box()
        page.clock.run_for(10_000)
        expect(toasts).to_have_text(["two", "three", "four"])
        assert first.bounding_box() == before
        page.mouse.move(5, 5)
        page.clock.run_for(5_000)
        expect(toasts).to_have_count(0)
        # The kind "error" no longer exists; an unknown kind is information, never a crash.
        page.evaluate('BatonNotify.toast("odd", {kind: "error"})')
        expect(page.locator(".notify-info")).to_have_text("odd")
    finally:
        context.close()


def test_leaving_the_stack_resumes_only_the_time_left(chromium, served):  # noqa: F811
    browser, expect = chromium
    context, page = _page(browser, served)
    try:
        _show_tasks_with_paused_clock(page)
        toasts = page.locator("[data-notify]")
        page.evaluate('BatonNotify.toast("First")')
        page.clock.run_for(3_000)
        page.evaluate('BatonNotify.toast("Second")')
        toasts.last.hover()
        page.clock.run_for(10_000)
        expect(toasts).to_have_text(["First", "Second"])
        page.mouse.move(5, 5)
        page.clock.run_for(1_499)
        expect(toasts).to_have_count(2)
        page.clock.run_for(1)
        expect(toasts).to_have_text(["Second"])
        page.clock.run_for(3_000)
        expect(toasts).to_have_count(0)
    finally:
        context.close()


@pytest.mark.parametrize("width", [390, 1200, 1440])
def test_undo_after_later_dismiss_and_mark_all_seen(chromium, served, width):  # noqa: F811
    browser, expect = chromium
    context, page = _page(browser, served, width)
    try:
        assert page.goto(BASE + "/tasks").ok
        menu = page.locator("#snooze-menu")
        row = page.locator('[data-snooze-key="openpr:pr"]')
        toast = page.locator("[data-notify]")

        row.locator("[data-snooze-open]").click()
        menu.locator('[data-snooze-for="change"]').click()
        expect(row).to_be_hidden()
        expect(toast).to_contain_text("Snoozed until something changes")
        toast.get_by_role("button", name="Undo").click()
        expect(row).to_be_visible()
        expect(toast).to_have_count(0)
        assert page.evaluate("localStorage.getItem('baton-needs-snooze')") == "{}"

        broken = page.locator('[data-snooze-key="broken:failed"]')
        broken.locator("[data-snooze-open]").click()
        menu.locator('[data-snooze-for="dismiss"]').click()
        expect(broken).to_be_hidden()
        expect(toast).to_contain_text("Dismissed")
        toast.get_by_role("button", name="Undo").click()
        expect(broken).to_be_visible()

        # Mark all seen: the "new for you" bar goes, Undo brings it and the badge back.
        bar = page.locator("[data-needs-bar]")
        badge = page.locator("[data-needs-badge=tasks]").first
        expect(bar).to_be_visible()
        page.locator("[data-needs-mark-all]").click()
        expect(bar).to_be_hidden()
        expect(toast).to_contain_text("Marked as seen")
        toast.get_by_role("button", name="Undo").click()
        expect(bar).to_be_visible()
        expect(badge).to_have_text("1")
        assert page.evaluate("localStorage.getItem('baton-needs-seen')") == "[]"
    finally:
        context.close()


def test_relative_time_ticks_at_the_minute_and_title_keeps_the_count(chromium, served):  # noqa: F811
    browser, expect = chromium
    context, page = _page(browser, served)
    try:
        assert page.goto(BASE + "/tasks/broken").ok
        assert page.title().startswith("(1) Fix the footer")   # failed: no "Your turn"
        assert page.goto(BASE + "/tasks/openpr").ok
        assert page.title().startswith("Your turn · Add the login page")   # opened: seen, no count
        assert page.goto(BASE + "/tasks").ok
        when = page.locator('[data-snooze-key="openpr:pr"] time[data-ago]')
        expect(when).to_have_text("2m ago")
        page.clock.run_for(56_000)
        expect(when).to_have_text("3m ago")
        page.clock.run_for(60_000)
        expect(when).to_have_text("4m ago")
    finally:
        context.close()
