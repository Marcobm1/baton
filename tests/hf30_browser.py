"""HF-30. Notification links, pending decisions and cross-tab inbox delivery."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


def options(width=1440, theme="dark"):
    return dict(viewport={"width": width, "height": 844 if width < 500 else 900},
                has_touch=width < 500, is_mobile=width < 500, reduced_motion="reduce",
                locale="en-US", color_scheme=theme, service_workers="block")


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def row(page, key):
    return page.locator(f'[data-inbox-row="{key}"]')


def sample(page, route="inbox"):
    page.goto((Path(os.environ["HF04_DIST"]).resolve() / "Huo.html").as_uri() + "#" + route)


def fits(page, name):
    overflow = page.evaluate("""() => [...document.querySelectorAll(
        'html,.ib-root,.ib-pane,.ib-detail,.ib-tools,.ib-filters,.ib-reader,.ib-heading,.ib-summary,.ib-alert,.brand'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.className)""")
    assert not overflow
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"inbox-{name}.png", animations="disabled")


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_portable_keyboard_and_touch(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda _: errors.append("page"))
        page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        sample(page, "projects")
        button(page, "Quick switch").press("Alt+i")
        expect(page.locator("h1")).to_have_text("Inbox")
        queue = page.locator(".ib-queue")
        expect(row(page, "permission")).to_have_attribute("data-seen", "false")
        fits(page, f"{width}-{theme}-list")
        if width == 390:
            row(page, "permission").tap()
            expect(button(page, "Back to inbox")).to_be_focused()
        else:
            queue.press("Enter")
        expect(page.locator(".ib-reader code")).to_have_text("git status --short")
        expect(button(page, "Snooze for 1 hour")).to_have_count(0)
        expect(button(page, "Mark as unread")).to_be_visible()
        fits(page, f"{width}-{theme}-detail")
        button(page, "Mark as unread").click()
        expect(button(page, "Mark as read")).to_be_visible()
        expect(button(page, "Allow once")).to_be_visible()
        page.keyboard.press("Escape")
        expect(queue).to_be_focused()
        queue.press("ArrowDown")
        expect(queue).to_have_attribute("aria-activedescendant", "ib-question")
        queue.press("Enter")
        button(page, "Snooze for 1 hour").click()
        expect(row(page, "question")).to_have_count(0)
        button(page.locator(".ib-pane"), "Snoozed").click()
        row(page, "question").click()
        expect(page.locator(".ib-outcome")).to_contain_text("Snoozed until")
        button(page, "Return to inbox").click()
        button(page, "All").click()
        row(page, "proposal").click()
        button(page, "Dismiss").click()
        button(page, "Undo").click()
        expect(button(page, "Accept proposal")).to_be_visible()
        if width == 390:
            button(page, "Back to inbox").click()
        button(page, "Mark all as read").click()
        button(page, "Priority").click()
        expect(page.locator("[data-inbox-row]")).to_have_count(3)
        expect(row(page, "permission")).to_have_attribute("data-pending", "true")
        expect(page.locator(".ib-summary")).to_contain_text("Unread · 0")
        assert not errors


@pytest.mark.parametrize("width", [320, 820, 1920])
def test_large_text_and_contrast(chromium, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**(options(width) | {"locale": "es-ES", "forced_colors": "active"}))) as context:
        page = context.new_page()
        sample(page)
        expect(row(page, "proposal")).to_be_visible()
        page.evaluate("document.documentElement.style.fontSize='21px'")
        fits(page, f"{width}-large")
        button(page, "Simular un aviso").click()
        expect(page.locator("[data-inbox-alert]")).to_have_count(1)
        fits(page, f"{width}-alert")
        assert page.evaluate("""() => document.querySelector('.ib-alert').getBoundingClientRect().bottom
            <= document.querySelector('.ib-summary').getBoundingClientRect().top""")
        button(page, "Ver aviso").click()
        expect(page.locator(".ib-heading")).to_contain_text("Nueva respuesta en Atlas")
        fits(page, f"{width}-reader")


def test_keyboard_search_and_draft_survive_a_round_trip(chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options())) as context:
        page = context.new_page()
        sample(page, "chat/pilot-a")
        fill_draft(composer(page), "Unsent before the notification")
        button(page, "Quick switch").press("Control+k")
        field = page.get_by_role("dialog").locator("input").first
        field.fill("Inbox")
        page.get_by_role("option", name="Inbox", exact=False).first.click()
        queue = page.locator(".ib-queue")
        queue.press("/")
        find = page.get_by_role("searchbox", name="Filter inbox")
        expect(find).to_be_focused()
        find.fill("nothing matches")
        expect(page.locator(".ib-pane")).to_contain_text("No matching notifications")
        find.fill("working tree")
        expect(page.locator("[data-inbox-row]")).to_have_count(1)
        find.press("Enter")
        queue.press("Enter")
        button(page, "Open conversation").click()
        expect_draft(composer(page), "Unsent before the notification")
        page.go_back()
        expect(row(page, "permission")).to_have_attribute("data-seen", "true")
        expect(button(page, "Allow once")).to_be_visible()
        row(page, "task").click()
        button(page, "View task").click()
        expect(page.locator("h1")).to_have_text("Align the workspace")


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    clock = [1_800_000_000_000]
    app, preview = rehearsal(tmp_path, inbox=True, inbox_clock=lambda: clock[0])
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, clock


def tabs(context, workspace, writes):
    base, ctx, _ = workspace
    context.on("request", lambda req: writes.append(req.post_data_json["action"])
               if req.url == base + "/pilot/api/inbox" else None)
    a, b = context.new_page(), context.new_page()
    signed_in(a, base, ctx)
    button(a, "Quick switch").press("Alt+i")
    b.goto(base + "/pilot/#inbox")
    for page in [a, b]:
        row(page, "permission").wait_for()
        button(page, "All").click()
    return a, b


def test_decisions_are_explicit_and_follow_the_other_tab(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options())) as context:
        writes = []
        a, b = tabs(context, workspace, writes)
        row(a, "permission").click()
        expect(row(b, "permission")).to_have_attribute("data-seen", "true")
        assert set(writes) <= {"read", "seen"}
        button(a, "Deny").click()
        expect(b.locator(".ib-outcome")).to_have_text("Denied")
        expect(button(b, "Allow once")).to_have_count(0)
        row(b, "question").click()
        button(b, "Wide").click()
        expect(row(a, "question")).to_contain_text("Wide")
        row(a, "proposal").click()
        button(a, "Dismiss").click()
        expect(row(b, "proposal")).to_contain_text("Dismissed")
        row(b, "proposal").click()
        button(b, "Undo").click()
        expect(button(a, "Accept proposal")).to_be_visible()
        button(a, "Accept proposal").click()
        expect(row(b, "proposal")).to_contain_text("Accepted")
        assert [x for x in writes if x not in ("read", "seen")] == ["deny", "wide", "dismiss", "restore", "accept"]


def test_sleep_expiry_and_read_marks_follow_the_clock(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options())) as context:
        a, b = tabs(context, workspace, [])
        button(b, "Priority").click()
        row(a, "proposal").click()
        button(a, "Snooze for 1 hour").click()
        expect(row(b, "proposal")).to_have_count(0)
        button(b.locator(".ib-pane"), "Snoozed").click()
        expect(row(b, "proposal")).to_be_visible()
        workspace[2][0] += 3_600_001
        b.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(row(b, "proposal")).to_have_count(0)
        button(b, "Priority").click()
        expect(row(b, "proposal")).to_have_attribute("data-seen", "true")
        button(a, "Mark all as read").click()
        expect(b.locator(".ib-summary")).to_contain_text("Unread · 0")
        expect(row(b, "task")).to_have_count(0)
        expect(row(b, "question")).to_be_visible()


def visibility(page, hidden):
    page.evaluate("""hidden => {
        Object.defineProperty(document,'hidden',{configurable:true,value:hidden});
        document.dispatchEvent(new Event('visibilitychange'));
    }""", hidden)


def test_one_foreground_alert_with_no_background_action(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options())) as context:
        writes = []
        a, b = tabs(context, workspace, writes)
        for page in (a, b):
            visibility(page, True)
        button(a, "Simulate a notification").click()
        expect(row(b, "arrival")).to_be_visible()
        assert "claim" not in writes
        visibility(b, False)
        alert = b.locator("[data-inbox-alert]")
        expect(alert).to_have_count(1)
        visibility(a, False)
        expect(button(a, "Simulate a notification")).to_have_count(0)
        button(b, "View notification").click()
        expect(b.locator(".ib-heading")).to_contain_text("New reply in Atlas")
        expect(row(a, "arrival")).to_have_attribute("data-seen", "true")
        row(a, "arrival").click()
        button(a, "Mark as unread").click()
        expect(row(b, "arrival")).to_have_attribute("data-seen", "false")
        for page in (a, b):
            expect(page.locator("[data-inbox-alert]")).to_have_count(0)
        assert [x for x in writes if x != "read"] == ["notify", "claim", "seen", "unread"]


def test_deep_links_never_authorize_actions(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options())) as context:
        base, ctx, _ = workspace
        page = context.new_page()
        writes = []
        page.on("request", lambda req: writes.append(req.post_data_json["action"])
                if req.url == base + "/pilot/api/inbox" else None)
        signed_in(page, base, ctx)
        page.goto(base + "/pilot/#inbox/permission")
        expect(page.locator(".ib-reader code")).to_have_text("git status --short")
        page.goto(base + "/pilot/#inbox/permission?allow=1")
        expect(page.locator("h1")).to_have_text("This item is unavailable.")
        assert set(writes) == {"read"}
