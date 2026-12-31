"""HF-07. Run with the isolated client and disposable conversation fixtures."""

import pytest

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


@pytest.fixture(params=[(390, 844), (1440, 900), (1920, 1032)])
def viewport(request):
    return request.param


def _button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def test_projects_are_home_and_chat_is_lazy(controls):  # noqa: F811
    page, expect, base, phone = controls
    reads = []
    page.on("request", lambda r: reads.append(r.url) if "/api/" in r.url else None)
    page.goto(base)
    width = page.viewport_size["width"]
    home = page.locator('[data-project-row="Atlas"]')
    expect(home).to_be_visible()
    expect(page.locator("h1")).to_have_text("Projects")
    expect(home.locator("[data-slot=project-monogram]")).to_have_text("AS")
    assert reads == [base + "/api/chat-threads"]
    assert home.bounding_box()["width"] == width - (0 if phone else 256) - 16
    _capture(page, "home")
    home.press("Enter")
    expect(page.locator("[data-project-back]")).to_be_focused()
    expect(page.locator("[data-project-thread]")).to_have_count(3)
    page.keyboard.press("Escape")
    expect(home).to_be_focused()
    home.tap() if phone else home.click()
    row = page.locator('[data-project-thread="pilot-b"]')
    row.tap() if phone else row.press("Enter")
    draft = composer(page)
    fill_draft(draft, "Stay with Release notes")
    expect(page.locator("h1")).to_have_text("Release notes")
    assert reads == [base + "/api/chat-threads", base + "/api/chat-threads/pilot-b"]
    draft.press("Alt+p")
    draft.press("Control+b")
    expect(draft).to_be_focused()
    if phone:
        _button(page, "Show conversations").tap()
    else:
        _button(page, "Back").click()
        expect(row).to_be_visible()
        _button(page, "Forward").click()
        expect_draft(draft, "Stay with Release notes")
        _button(page, "Atlas").click()
        expect(row).to_be_visible()
        expect(_button(page, "Forward")).to_be_disabled()
        _button(page, "Back").click()
    trigger = _button(page, "Switch workspace")
    trigger.tap() if phone else trigger.press("Enter")
    menu = page.get_by_role("menu")
    expect(menu).to_be_visible()
    expect(menu.get_by_role("menuitem", name="Tasks", exact=True)).to_be_enabled()
    expect(menu.get_by_role("menuitem", name="Inbox", exact=True)).to_be_disabled()
    projects = menu.get_by_role("menuitem", name="Projects", exact=True)
    expect(projects).to_have_attribute("aria-keyshortcuts", "Alt+P")
    _capture(page, "places")
    projects.tap() if phone else projects.press("Enter")
    expect(home).to_be_visible()
    expect(menu).to_be_hidden()
    if phone:
        expect(page.get_by_role("dialog")).to_have_count(0)
    home.focus()
    home.evaluate("""e => e.dispatchEvent(new KeyboardEvent('keydown', {
        altKey:true, code:'KeyC', key:'c', isComposing:true, bubbles:true
    }))""")
    expect(home).to_be_visible()
    home.press("Alt+c")
    expect_draft(draft, "Stay with Release notes")
    _button(page, "Quick switch").press("Alt+p")
    expect(home).to_be_visible()


def _drag(page, handle, distance):
    rect = handle.bounding_box()
    x = rect["x"] + rect["width"] / 2
    y = rect["y"] + rect["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + distance, y, steps=6)
    page.mouse.up()


@pytest.mark.parametrize("viewport", [(1440, 900), (1920, 1032)])
def test_sidebar_resize_fold_restore_and_reload(controls):  # noqa: F811
    page, expect, base, _ = controls
    width = page.viewport_size["width"]
    page.emulate_media(reduced_motion="reduce")
    page.goto(base + "#chat")
    field = composer(page)
    fill_draft(field, "Keep during resize")
    rail = page.get_by_role("separator", name="Resize sidebar")
    panel = page.locator("[data-app-sidebar]")
    trigger = page.locator("[data-sidebar-control] button")
    shell = page.locator('[data-slot="composer-shell"]')
    expect(panel).to_have_count(1)
    expect(panel).to_have_css("width", "256px")
    expect(rail).to_have_attribute("aria-valuemax", str(width - 640))
    _drag(page, rail, 160)
    expect(panel).to_have_css("width", "416px")
    lane = page.locator(".timeline").evaluate("e => e.clientWidth")
    assert shell.bounding_box()["x"] == 416 + (lane - 736) / 2
    _button(page, "Details").click()
    card = page.locator("main > aside")
    expect(card).to_be_visible()
    page.wait_for_function("""() => document.querySelector('[data-slot=composer-shell]')
        .getBoundingClientRect().right <= document.querySelector('aside').getBoundingClientRect().left - 32""")
    _capture(page, "details")
    _button(page, "Details").click()
    rail.press("End")
    expect(panel).to_have_css("width", f"{width - 640}px")
    expect(page.locator("main")).to_have_css("width", "640px")
    expect(field).to_be_in_viewport(ratio=1)
    _button(page, "Details").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    # Dismissal restores composer focus on a later frame, after the sheet disappears.
    # Wait for the handoff so it cannot redirect Home away from the separator.
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(field).to_be_focused()
    rail.focus()
    expect(rail).to_be_focused()
    rail.press("Home")
    expect(panel).to_have_css("width", "208px")
    rail.press("Shift+ArrowRight")
    rail.press("ArrowRight")
    expect(rail).to_have_attribute("aria-valuenow", "248")
    expect_draft(field, "Keep during resize")
    page.reload()
    expect(panel).to_have_css("width", "248px")
    rail.dblclick()
    expect(panel).to_have_css("width", "256px")
    rail.press("Control+b")
    expect(trigger).to_be_focused()
    expect(trigger).to_have_accessible_name("Show conversations")
    expect(page.locator("[data-slot=sidebar]")).to_have_attribute("inert", "")
    expect(page.locator("main")).to_have_css("width", f"{width}px")
    assert page.locator("header nav").bounding_box()["x"] >= trigger.evaluate("e => e.getBoundingClientRect().right")
    page.reload()
    expect(trigger).to_have_accessible_name("Show conversations")
    _drag(page, page.locator('[data-slot="sidebar-restore-handle"]'), 300)
    expect(panel).to_have_css("width", "300px")
    _drag(page, rail, -285)
    expect(trigger).to_have_accessible_name("Show conversations")
    trigger.click()
    rail.press("Enter")
    expect(panel).to_have_css("width", "256px")
    page.set_viewport_size({"width": 390, "height": 844})
    _button(page, "Show conversations").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": width, "height": 900})
    expect(panel).to_have_css("width", "256px")
    expect(trigger).to_have_accessible_name("Hide conversations")


@pytest.mark.parametrize("viewport", [(1440, 900)])
def test_window_buttons_keep_their_hit_areas(controls):  # noqa: F811
    page, expect, base, _ = controls
    page.emulate_media(reduced_motion="reduce")
    page.add_init_script("""{
        const overlay = Object.assign(new EventTarget(), {
            visible: true, left: 0, right: 144,
            getTitlebarAreaRect() {return new DOMRect(this.left, 0, innerWidth-this.left-this.right, 44)}
        });
        Object.defineProperty(navigator, 'windowControlsOverlay', {value:overlay});
    }""")
    page.goto(base + "#chat")
    expect(composer(page)).to_be_visible()
    header = page.locator("header")
    expect(header).to_have_css("height", "44px")
    expect(header).to_have_css("-webkit-app-region", "drag")
    expect(page.locator(".brand")).to_have_css("-webkit-app-region", "drag")

    def hits():
        assert page.evaluate("""() => {
            const rect = navigator.windowControlsOverlay.getTitlebarAreaRect();
            const buttons = [...document.querySelectorAll('header button, .brand button, .sidebar-control button')];
            return buttons.length >= 6 && buttons.every(b => {
                const r = b.getBoundingClientRect();
                const target = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                return r.left >= rect.left && r.right <= rect.right && r.top >= 0 && r.bottom <= rect.bottom
                    && getComputedStyle(b).getPropertyValue('-webkit-app-region') === 'no-drag'
                    && (b.disabled || b.contains(target));
            });
        }""")

    hits()
    page.evaluate("""() => {
        const overlay = navigator.windowControlsOverlay;
        overlay.left = 90; overlay.right = 0;
        overlay.dispatchEvent(new Event('geometrychange'));
    }""")
    page.get_by_role("separator", name="Resize sidebar").press("Home")
    expect(page.locator("[data-app-sidebar]")).to_have_css("width", "298px")
    hits()
    _button(page, "Hide conversations").click()
    expect(page.locator("main")).to_have_css("width", "1440px")
    assert page.locator("header nav").bounding_box()["x"] >= 90 + 44
    page.evaluate("""() => {
        Object.defineProperty(document, 'fullscreenElement', {value:document.documentElement});
        document.dispatchEvent(new Event('fullscreenchange'));
    }""")
    expect(header).to_have_css("height", "40px")
    assert header.evaluate("e => getComputedStyle(e).getPropertyValue('-webkit-app-region')") != "drag"


@pytest.mark.parametrize("viewport", [(1440, 900)])
def test_storage_denied_is_visible_and_layout_still_works(controls):  # noqa: F811
    page, expect, base, _ = controls
    page.add_init_script("""Object.defineProperty(window, 'localStorage', {
        get() {throw new DOMException('unavailable','SecurityError')}
    });""")
    page.goto(base)
    panel = page.locator("[data-app-sidebar]")
    expect(panel).to_have_css("width", "256px")
    page.get_by_role("separator", name="Resize sidebar").press("ArrowLeft")
    expect(panel).to_have_css("width", "248px")
    expect(page.get_by_text("Sidebar changes apply to this tab only.")).to_be_visible()
    _button(page, "Hide conversations").click()
    expect(page.locator("[data-sidebar-control] button")).to_have_accessible_name("Show conversations")


@pytest.mark.parametrize("viewport", [(1440, 900)])
def test_bad_sidebar_preferences_and_larger_type(controls):  # noqa: F811
    page, expect, base, _ = controls
    page.add_init_script("""{
        localStorage.setItem('huo-client:sidebar-width:v1', '"900"');
        localStorage.setItem('huo-client:sidebar-open:v1', 'invalid');
        localStorage.setItem('huo-client:appearance:v1', JSON.stringify({ui:'xl', contrast:'more'}));
    }""")
    page.emulate_media(reduced_motion="reduce")
    page.goto(base)
    rail = page.get_by_role("separator", name="Resize sidebar")
    expect(rail).to_have_attribute("aria-valuenow", "256")
    rail.press("Home")
    minimum = float(rail.get_attribute("aria-valuemin"))
    assert minimum == pytest.approx(13 * page.evaluate("parseFloat(getComputedStyle(document.documentElement).fontSize)"))
    expect(page.locator("html")).to_have_attribute("data-ui", "xl")
    expect(page.locator("html")).to_have_attribute("data-contrast", "more")
    rail.press("End")
    expect(rail).to_have_attribute("aria-valuenow", "800")
    page.set_viewport_size({"width": 960, "height": 900})
    expect(rail).to_have_attribute("aria-valuenow", "320")
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(rail).to_have_attribute("aria-valuenow", "800")
    assert page.locator("[data-project-list]").evaluate("e => e.scrollWidth <= e.clientWidth")
