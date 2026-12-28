"""HF-06: exercise the shared controls in the isolated read-only client."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf04_browser import origin  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


@pytest.fixture(params=[(390, 844), (1440, 900)], ids=["touch", "desktop"])
def viewport(request):
    return request.param


@pytest.fixture(params=["light", "dark"])
def controls(request, origin, chromium, viewport):  # noqa: F811
    browser, expect = chromium
    width, height = viewport
    phone = width == 390
    errors = []
    allowed = {origin + path for path in (
        "/", "/assets/appearance.js", "/assets/client.js", "/assets/client.css", "/assets/huo.svg", "/assets/diagram.html",
        "/api/chat-threads", "/api/chat-threads/pilot-a", "/api/chat-threads/pilot-b",
        "/api/chat-threads/pilot-empty", "/api/chat-threads/pilot-done", "/api/chat-threads/pilot-archive",
        "/api/chat-threads?done=1000", "/api/chat-threads?archived=true", "/api/chat-threads?q=navigation",
        "/api/chat-threads?q=checksum", "/api/chat-threads?q=focus", "/api/pilot-resources",
        "/chat?agent=codex&thread=pilot-a", "/tasks/pilot-review", "/p/sample/atlas",
        "/api/pilot-details/pilot-a", "/api/pilot-details/pilot-b", "/api/pilot-details/pilot-empty",
        "/chat/pilot-archive", "/chat/unknown", "/files/pilot-guide", "/settings", "/workbench",
    )}
    allowed.update(origin + f"/api/chat-threads/pilot-{key}/card" for key in ("a", "b", "empty", "done", "archive"))

    allowed.update(origin + f"/api/agent-models?agent={agent}&composer=1"
                   for agent in ("codex", "claude-code", "gemini", "opencode"))

    allowed.update(origin + f"/api/pilot-accounts?agent={agent}&target={target}"
                   for agent in ("codex", "claude-code", "gemini") for target in ("pc", "sandbox"))

    def local_read(route):
        req = route.request
        if req.method == "GET" and req.url in allowed:
            route.continue_()
        else:
            errors.append(f"Unexpected {req.method} request")
            route.abort()

    with closing(browser.new_context(viewport={"width": width, "height": height}, locale="en-US",
                                     color_scheme=request.param, is_mobile=phone, has_touch=phone,
                                     service_workers="block")) as context:
        context.route("**/*", local_read)
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if "Content Security Policy" in msg.text else None)
        page.add_init_script("window.addEventListener('securitypolicyviolation', e => console.error('Content Security Policy', e.violatedDirective))")
        page.on("websocket", lambda socket: errors.append("Unexpected websocket"))
        yield page, expect, origin, phone
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert not errors, errors


def _capture(page, name):
    if folder := os.environ.get("HF04_OUTPUT"):
        output = Path(folder)
        output.mkdir(exist_ok=True, parents=True)
        mode = "dark" if page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") else "light"
        width = page.viewport_size["width"]
        page.screenshot(path=output / f"{width}-{mode}-controls-{name}.png", animations="disabled")


def _blur(page):
    return "blur(16px)" if page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") else "blur(12px)"


def test_switch_shortcut_and_focus(controls):
    page, expect, base, phone = controls
    page.goto(base+"#chat")
    switch = page.get_by_role("button", name="Quick switch", exact=True)
    dialog = page.get_by_role("dialog", name="Quick switch")
    field = dialog.locator('[data-slot="autocomplete-input"]')
    draft = composer(page)
    fill_draft(draft, "Stay here")
    draft.press("Control+k")
    expect(dialog).to_be_hidden()
    expect(draft).to_be_focused()
    expect_draft(draft, "Stay here")

    switch.press("Enter")
    expect(field).to_be_focused()
    expect(dialog).to_have_css("width", "358px" if phone else "576px")
    assert dialog.evaluate("el => getComputedStyle(el).backdropFilter").startswith(_blur(page))
    options = dialog.get_by_role("option")
    expect(dialog.locator('[data-results="chat"]').get_by_role("option")).to_have_count(3)
    expect(options.first).to_have_css("height", "44px" if phone else "32px")
    _capture(page, "quick")
    field.press("ArrowDown")
    expect(options.nth(1)).to_have_attribute("data-highlighted", "")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(switch).to_be_focused()
    page.keyboard.press("Control+k")
    expect(field).to_be_focused()
    field.fill("missing thread")
    expect(options).to_have_count(0)
    expect(dialog.locator('[data-slot="autocomplete-empty"]')).to_have_text("No results")
    field.fill("release")
    expect(options).to_have_count(2)
    expect(options.first).to_contain_text("Release notes")
    expect(options.last).to_contain_text("Prepare release notes")
    field.press("Enter")
    expect(dialog).to_be_hidden()
    expect(page.locator("article")).to_have_count(2)
    expect(page.locator("h1")).to_have_text("Release notes")
    # Wait for the palette to focus the new composer. The heading can render
    # first, letting focus move between Playwright targeting the button and sending Enter.
    expect(draft).to_be_focused()
    switch.press("Enter")
    expect(field).to_be_focused()
    field.fill("Astra")
    field.press("Enter")
    expect(dialog).to_be_hidden()
    expect(draft).to_be_focused()
    expect_draft(draft, "Stay here")


def test_nested_filter_and_model_popover(controls):
    page, expect, base, phone = controls
    page.goto(base+"#chat")
    expect(composer(page)).to_be_visible()
    if not phone:
        details = page.get_by_role("button", name="Details", exact=True)
        assert not details.get_attribute("title")
        details.hover()
        tooltip = page.locator('[data-slot="tooltip-popup"]')
        expect(tooltip).to_be_visible()
        expect(tooltip).to_have_text("Details")
        page.mouse.move(0, 0)
        expect(tooltip).to_be_hidden()

    model = page.get_by_role("button", name="Model details")
    if phone:
        model.tap()
    else:
        model.press("Enter")
    popup = page.get_by_role("dialog", name="Model details")
    expect(popup).to_contain_text("Astra")
    expect(popup).to_have_css("backdrop-filter", _blur(page))
    _capture(page, "model")
    page.keyboard.press("Escape")
    expect(popup).to_be_hidden()

    sheet = page.get_by_role("dialog", name="Conversations", exact=True)
    if phone:
        page.get_by_role("button", name="Show conversations").tap()
        expect(sheet).to_be_visible()
    search = page.get_by_role("searchbox", name="Search conversations")
    search.press("Control+k")
    expect(page.get_by_role("dialog", name="Quick switch")).to_be_hidden()
    expect(search).to_be_focused()
    search.fill("navigation")
    expect(page.locator("[data-sidebar-row]")).to_have_count(1)
    page.get_by_role("button", name="Clear search").press("Enter")
    expect(search).to_be_focused()
    expect(search).to_have_value("")
    trigger = page.get_by_role("button", name="Filter conversations")
    trigger.press("Enter")
    current = page.get_by_role("menuitemradio", name="All conversations")
    expect(current).to_be_checked()
    expect(page.get_by_role("menu")).to_have_css("backdrop-filter", _blur(page))
    expect(current).to_have_css("height", "44px" if phone else "28px")
    _capture(page, "filter")
    assert current.evaluate("""item => {
        const box = item.getBoundingClientRect();
        const tick = item.querySelector("svg").getBoundingClientRect();
        return tick.left > box.left + box.width / 2 && Math.abs(tick.y + tick.height/2 - box.y - box.height/2) < 1;
    }""")
    expect(page.get_by_role("menuitemradio", name="With messages")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_be_hidden()
    expect(trigger).to_be_focused()
    if phone:
        expect(sheet).to_be_visible()
        trigger.tap()
    else:
        trigger.click()
    empty = page.get_by_role("menuitemradio", name="Empty conversations")
    if phone:
        empty.tap()
    else:
        empty.click()
    expect(page.locator("[data-sidebar-row]")).to_have_count(1)
    expect(page.locator('[data-sidebar-row="pilot-empty"]')).to_be_visible()
    expect(page.get_by_role("menu")).to_be_hidden()
    if phone:
        page.keyboard.press("Escape")
        expect(sheet).to_be_hidden()
        expect(page.get_by_role("button", name="Show conversations")).to_be_focused()
    page.keyboard.press("Control+k")
    expect(page.locator('[data-results="chat"]').get_by_role("option")).to_have_count(3)


def test_long_rtl_title_and_reduced_motion(controls):
    page, expect, base, phone = controls
    title = "مراجعة التغييرات " * 24 + "Atlas"

    def long_title(route):
        response = route.fetch()
        data = response.json()
        next(row for row in data["threads"] if row["id"] == "pilot-a")["title"] = title
        route.fulfill(response=response, json=data)

    page.context.route(base + "/api/chat-threads", long_title)
    page.emulate_media(reduced_motion="reduce")
    page.goto(base+"#chat")
    heading = page.locator("h1")
    expect(heading).to_have_accessible_name(title)
    page.evaluate("document.fonts.ready")
    assert heading.evaluate("""heading => {
        const nodes = [heading, ...heading.querySelectorAll("*")];
        return nodes.some(n => getComputedStyle(n).direction === "rtl")
            && nodes.some(n => n.scrollWidth > n.clientWidth && getComputedStyle(n).textOverflow === "ellipsis");
    }""")
    switch = page.get_by_role("button", name="Quick switch", exact=True)
    expect(switch).to_be_in_viewport(ratio=1)
    if phone:
        switch.tap()
    else:
        switch.click()
    dialog = page.get_by_role("dialog", name="Quick switch")
    expect(dialog).to_be_visible()
    assert dialog.evaluate("""node => {
        const css = getComputedStyle(node);
        return [css.animationDuration, css.transitionDuration].every(d => d.split(",").every(x => parseFloat(x) === 0));
    }""")
    expect(dialog.get_by_role("option").filter(has_text=title)).to_have_count(1)
    assert dialog.evaluate("node => node.scrollWidth <= node.clientWidth")


def test_controlled_loading_and_accessibility(controls):
    page, expect, base, phone = controls
    pending = []
    url = base + "/api/chat-threads"
    page.route(url, lambda route: pending.append(route))
    with page.expect_request(url):
        page.goto(base+"#chat")
    status = page.get_by_role("status")
    expect(status).to_have_text("Loading…")
    spinner = status.locator("svg")
    expect(spinner).to_have_css("animation-name", "spin")
    expect(spinner).to_have_css("animation-play-state", "running")
    # Commands and settings work even while the history index is pending.
    quick = page.get_by_role("button", name="Quick switch")
    expect(quick).to_be_enabled()
    quick.press("Enter")
    dialog = page.get_by_role("dialog", name="Quick switch")
    expect(dialog.get_by_role("option", name="Settings")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(page.get_by_role("button", name="Details", exact=True)).to_be_disabled()
    page.emulate_media(reduced_motion="reduce")
    expect(spinner).to_have_css("animation-name", "none")
    _capture(page, "loading")
    (route,) = pending
    route.continue_()
    expect(composer(page)).to_be_visible()
    expect(spinner).to_have_count(0)
    expect(page.get_by_role("button", name="Quick switch")).to_be_enabled()
    if phone:
        page.get_by_role("button", name="Show conversations").tap()
    page.get_by_role("button", name="Appearance").press("Enter")
    panel = page.get_by_role("dialog", name="Appearance")
    expect(panel).to_be_visible()
    _capture(page, "appearance")
    assert page.locator("button:has(svg)").evaluate_all("""buttons => buttons.every(b =>
        b.innerText.trim() || b.getAttribute('aria-label')?.trim())""")
    panel.get_by_label("Solid backgrounds").check()
    expect(panel).to_have_css("backdrop-filter", "none")
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    if phone:
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
    page.get_by_role("button", name="Quick switch").press("Enter")
    expect(page.get_by_role("dialog", name="Quick switch")).to_have_css("backdrop-filter", "none")
