"""HX-144: keep reading space and the owner's pinned details, even after a resize."""

from contextlib import closing

import pytest

from test_chat_layout_browser import chat_site, chromium, pytestmark, server  # noqa: F401
from test_hx10_pin_archive import _make
from test_hx139_projects import _projects


def test_details_load_on_demand_and_remember_a_deliberate_choice(chromium, server):  # noqa: F811
    base, history = server
    browser, expect = chromium
    thread, = _make(history, "Map")
    requests = []
    with closing(browser.new_page(viewport={"width": 1440, "height": 820}, service_workers="block")) as page:
        page.on("request", lambda r: requests.append(r.url) if r.url.endswith(f"/{thread}/work") else None)
        page.goto(f"{base}/chat?agent=codex&thread={thread}")
        card = page.locator("[data-thread-card]")
        toggle = page.locator("[data-card-toggle]")
        action = card.locator('a[href^="/tasks/new"]')
        expect(page.locator("[data-chat-title]")).to_have_text("Map")
        expect(card).to_be_hidden()
        assert not requests
        toggle.press("Enter")
        expect(action).to_be_visible()
        expect(card).to_be_focused()
        assert len(requests) == 1
        expect(toggle).to_have_attribute("aria-expanded", "true")
        page.reload()
        expect(action).to_be_visible()
        panel = page.locator("[data-panel-toggle]")
        panel.click()
        expect(toggle).to_be_hidden()
        expect(card).to_be_hidden()
        panel.click()
        expect(action).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        expect(card).to_be_hidden()
        expect(toggle).to_be_hidden()
        page.set_viewport_size({"width": 1140, "height": 800})
        expect(action).to_be_visible()
        page.evaluate("document.documentElement.style.setProperty('--side-width', '460px')")
        expect(card).to_be_hidden()
        page.evaluate("document.documentElement.style.setProperty('--side-width', '380px')")
        expect(action).to_be_visible()
        # The type switcher changes rem sizes without changing the viewport.
        page.evaluate("document.documentElement.dataset.typeUi = 'xl'")
        expect(card).to_be_hidden()
        page.evaluate("delete document.documentElement.dataset.typeUi")
        expect(action).to_be_visible()
        page.evaluate("document.documentElement.style.removeProperty('--side-width')")
        expect(action).to_be_visible()
        action.press("Escape")
        expect(card).to_be_hidden()
        expect(toggle).to_be_focused()
        page.reload()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        expect(card).to_be_hidden()


@pytest.mark.parametrize("width", (320, 390, 1440))
def test_search_grouping_and_filter_use_one_row_and_keep_keyboard_order(chromium, server, width):  # noqa: F811
    base, history = server
    browser, expect = chromium
    _make(history, "Map")
    with closing(browser.new_page(viewport={"width": width, "height": 780}, has_touch=width < 960)) as page:
        page.goto(base + "/chat?agent=codex")
        if width < 960:
            page.locator(".chat-topbar [data-sidebar-toggle]").click()
        else:
            page.evaluate("document.documentElement.style.setProperty('--side-width', '220px')")
        field = page.locator("[data-thread-search]")
        group = page.locator("[data-history-view]")
        filters = page.locator("[data-list-projects]")
        field.focus()
        page.keyboard.press("Tab")
        expect(group).to_be_focused()
        group.select_option("project")
        expect(page.locator(".thread-folder").first).to_be_visible()
        page.keyboard.press("Tab")
        expect(filters).to_be_focused()
        assert page.locator(".lk-search").evaluate("""row => {
            const items = [...row.children].map(element => element.getBoundingClientRect());
            const left = items[0], right = items.at(-1);
            return items.every((r, i) => (!i || items[i-1].right <= r.left) &&
                Math.abs(r.y + r.height / 2 - left.y - left.height / 2) <= 1 &&
                r.height >= (innerWidth < 960 ? 44 : 28)) &&
                left.width > 90 && right.right <= row.getBoundingClientRect().right;
        }""")
        filters.press("Enter")
        expect(page.locator(".ls-filter")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator(".ls-filter")).to_be_hidden()


def test_large_text_keeps_the_model_and_permissions_readable_on_a_phone(chromium, server):  # noqa: F811
    base, history = server
    browser, expect = chromium
    thread, = _make(history, "Map")
    with closing(browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)) as page:
        page.add_init_script('localStorage.setItem("baton-type", JSON.stringify({ui:"xl", chat:"xl"}))')
        page.goto(f"{base}/chat?agent=codex&thread={thread}")
        name = page.locator('.cc-chip-model .cc-chip-label')
        expect(name).to_be_visible()
        page.evaluate("document.fonts.ready")
        name.evaluate("el => el.textContent = 'GPT-6.2 Sol'")
        for width in (320, 360, 390):
            page.set_viewport_size({"width": width, "height": 844})
            assert name.evaluate("el => el.clientWidth >= el.scrollWidth"), width
            for control in ('[data-cc-chip="mode"]', '[data-send]'):
                expect(page.locator(control)).to_be_in_viewport(ratio=1)


def test_project_work_sits_beside_the_name_only_if_it_fits(tmp_path, monkeypatch, chromium):  # noqa: F811
    browser, expect = chromium
    with chat_site(_projects(tmp_path, monkeypatch)) as base, closing(
        browser.new_page(viewport={"width": 1440, "height": 820})
    ) as page:
        page.goto(base + "/")
        card = page.locator(".project-card").first
        name, work = card.locator(".c-name"), card.locator(".c-next")
        expect(work).to_be_visible()
        assert name.bounding_box()["x"] + name.bounding_box()["width"] <= work.bounding_box()["x"]
        assert abs(name.bounding_box()["y"] - work.bounding_box()["y"]) < 5
        expect(card.locator(".project-yours")).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        assert work.bounding_box()["y"] > name.bounding_box()["y"]
        summary = card.locator(".project-details > summary")
        summary.press("Space")
        expect(card.locator(".project-extra")).to_be_visible()
        summary.press("Space")
        expect(card.locator(".project-extra")).to_be_hidden()
