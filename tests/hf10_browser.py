"""HF-10. Exercise the independent web pilot with invented workspace and worker data."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls  # noqa: F401
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


@pytest.fixture(params=[(390, 844), (1440, 900), (1920, 1032)], ids=["touch", "desktop", "wide"])
def viewport(request):
    return request.param


def _button(parent, name):
    return parent.get_by_role("button", name=name, exact=True)


def _click(control, phone):
    if phone:
        control.tap()
    else:
        control.click()


def _open(page, expect, phone):
    _click(_button(page, "Details"), phone)
    card = page.locator("[data-thread-details-card]")
    expect(card.locator('[data-pull="42"]')).to_be_visible()
    return card


def test_card_beyond_the_preview_and_worker_ownership(controls):  # noqa: F811
    page, expect, base, phone = controls
    requests = []
    page.on("request", lambda r: requests.append(r.url) if "/api/pilot-details/" in r.url else None)
    page.goto(base + "#chat")
    field = page.locator("textarea")
    field.fill("Keep this draft")
    field.evaluate("e=>e.setSelectionRange(5,9)")
    timeline = page.locator(".timeline")
    timeline.evaluate("e=>e.scrollTop=510")
    page.wait_for_function("() => document.querySelector('.jump') !== null")
    assert not requests
    card = _open(page, expect, phone)
    expect(card).to_have_attribute("data-density", "full")
    expect(card).to_contain_text("Atlas")
    expect(card).to_contain_text("layout")
    expect(card).to_contain_text("All checks passed")
    expect(card.locator("[data-pull]")).to_have_count(1)
    expect(card.locator("[data-view-changes]")).to_contain_text("+158")
    expect(card.locator("[data-worker]")).to_have_count(5)
    expect(page.get_by_role("dialog")).to_have_count(int(phone))
    _capture(page, "card")
    _click(_button(card, "Show 3 more"), phone)
    expect(card.locator("[data-pull]")).to_have_count(4)
    expect(card.locator('[data-pull="44"]')).to_contain_text("Checks failed")
    fourth = card.locator('[data-pull="45"]')
    expect(fourth).to_contain_text("Checks pending")
    _capture(page, "pulls")
    if phone:
        fourth.tap()
    else:
        fourth.press("Enter")
    pane = page.get_by_role("tabpanel")
    expect(pane.locator('[data-pull-detail="45"]')).to_contain_text("Checks pending")
    _click(_button(pane, "Back to agents"), phone)
    _click(card.locator('[data-worker="pilot-review"]'), phone)
    expect(pane).to_contain_text("Aligned the conversation")
    expect(pane.locator("[data-pull]")).to_contain_text("#42")
    _capture(page, "completed")
    if page.viewport_size["width"] == 1920:
        expect(card).to_be_visible()
        assert card.bounding_box()["x"] + card.bounding_box()["width"] <= pane.bounding_box()["x"]
    else:
        _click(_button(pane, "Back to agents"), phone)
    _click(card.locator('[data-worker="pilot-access"]'), phone)
    expect(pane).to_contain_text("Waiting for approval")
    expect(pane).to_contain_text("Approve the updated mobile snapshots?")
    expect(pane.locator("[data-pull],[data-checks]")).to_have_count(0)
    expect(pane.get_by_role("button", name="Approve")).to_have_count(0)
    expect(page.get_by_role("tab")).to_have_count(3)
    _capture(page, "waiting")
    tab = page.get_by_role("tab", name="Review visual snapshots")
    expect(tab).to_be_focused()
    tab.press("ArrowLeft")
    expect(pane).to_contain_text("#42")
    expect(pane.locator(".worker-decision")).to_have_count(0)
    page.keyboard.press("End")
    expect(pane.locator(".worker-decision")).to_be_visible()
    page.keyboard.press("Delete")
    expect(page.get_by_role("tab")).to_have_count(2)
    expect(pane).to_contain_text("#42")
    _click(_button(page.locator(".child-panel"), "Collapse panel"), phone)
    expect(pane).to_be_hidden()
    expect(field).to_have_value("Keep this draft")
    assert field.evaluate("e=>[e.selectionStart,e.selectionEnd]") == [5, 9]
    expect(field).to_be_focused()
    if not phone:
        # When the child collapses, there is room for the card again.
        expect(card).to_be_visible()
        _button(page, "Details").click()
    expect(card).to_be_hidden()
    page.wait_for_function("() => Math.abs(document.querySelector('.timeline').scrollTop-510)<2")
    _click(_button(page, "Show panel"), phone)
    expect(pane).to_contain_text("#42")
    expect(page.get_by_role("tab")).to_have_count(2)
    # A new read is allowed on reopening a collapsed inspector, never for a tab switch.
    assert 1 <= len(requests) <= 2 and set(requests) == {base + "/api/pilot-details/pilot-a"}


def test_density_and_panel_reflow(origin, chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")) as context:
        page = context.new_page()
        page.goto(origin + "#chat")
        field = page.locator("textarea")
        field.fill("Keep the parent")
        card = _open(page, expect, False)
        for height, density in ((360, "compact"), (250, "essential"), (900, "full")):
            page.set_viewport_size({"width": 1440, "height": height})
            expect(card).to_have_attribute("data-density", density)
            expect(card).to_contain_text("layout")
            expect(card.locator('[data-pull="42"]')).to_be_visible()
            if density == "essential":
                expect(card).not_to_contain_text("Atlas")
                _button(card, "Previous agents").press("Enter")
                expect(page.get_by_role("tabpanel").locator("[data-worker]")).to_have_count(5)
                _button(page, "Back to agents").click()
        _button(card, "Previous agents").click()
        expect(card.locator("[data-worker]")).to_have_count(0)
        _button(card, "Open in panel").click()
        pane = page.get_by_role("tabpanel")
        expect(pane.locator("[data-worker]")).to_have_count(5)
        expect(page.get_by_role("tab")).to_have_count(1)
        _button(page, "Maximize panel").click()
        expect(page.locator(".thread[inert]")).to_have_count(1)
        assert page.locator(".child-panel").bounding_box()["width"] == page.locator("main").bounding_box()["width"]
        page.keyboard.press("Escape")
        expect(page.locator(".thread[inert]")).to_have_count(0)
        expect(page.locator(".child-panel")).to_have_css("width", "540px")
        _button(pane, "Back to agents").click()
        card.locator("[data-view-changes]").click()
        expect(pane).to_contain_text("+158")
        expect(pane.locator(".panel-list button")).to_have_count(4)
        pane.locator(".panel-list button").first.press("Enter")
        expect(pane).to_contain_text("#42")
        page.set_viewport_size({"width": 900, "height": 760})
        dialog = page.get_by_role("dialog", name="Workspace panel")
        expect(dialog).to_contain_text("#42")
        expect(dialog.get_by_role("tab")).to_have_count(3)
        expect(_button(dialog, "Maximize panel")).to_have_count(0)
        page.set_viewport_size({"width": 1440, "height": 900})
        expect(dialog).to_be_hidden()
        expect(pane).to_contain_text("#42")
        expect(field).to_have_value("Keep the parent")
        active = page.get_by_role("tab", selected=True)
        active.press("Home")
        expect(pane.locator("[data-worker]")).to_have_count(5)
        for remaining in (2, 1, 0):
            active.press("Delete")
            expect(page.get_by_role("tab")).to_have_count(remaining)
        expect(_button(page, "Show panel")).to_have_count(0)
        expect(field).to_be_focused()
        # At 984 available pixels the child fits inline, but the card requires a sheet.
        page.set_viewport_size({"width": 1240, "height": 900})
        expect(dialog).to_be_visible()
        dialog.locator('[data-worker="pilot-review"]').click()
        expect(pane).to_contain_text("#42")
        expect(dialog).to_be_hidden()
        _button(page.locator(".child-panel"), "Collapse panel").click()
        expect(field).to_be_focused()
        expect(dialog).to_be_hidden()


def test_retry_and_late_details_never_cross_parents(origin, chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": 1920, "height": 1032}, locale="en-US")) as context:
        page = context.new_page()
        page.add_init_script("""
          const original = window.fetch;
          let attempts = 0;
          window.fetch = async (url, options) => {
            if (!String(url).endsWith('/api/pilot-details/pilot-a')) return original(url, options);
            if (++attempts === 1) return Response.json({id:'pilot-b',workers:[],pulls:[],added:0,removed:0});
            if (attempts === 2) {
              const data = await (await original(url)).json();
              await new Promise(resolve => { window.release = resolve; });
              window.cancelled = options.signal.aborted;
              return Response.json(data);
            }
            return original(url, options);
          };
        """)
        page.goto(origin + "#chat")
        _button(page, "Details").click()
        card = page.locator("[data-thread-details-card]")
        expect(card).to_contain_text("Could not load details.")
        _button(card, "Retry").click()
        page.wait_for_function("() => typeof window.release === 'function'")
        page.evaluate("location.hash='chat/pilot-b'")
        expect(card).to_contain_text("Prepare release notes")
        page.evaluate("release()")
        page.wait_for_function("() => window.cancelled")
        expect(card.locator("[data-pull]")).to_have_count(0)
        expect(card).to_contain_text("No changes")
        page.evaluate("location.hash='chat/pilot-a'")
        card.locator('[data-worker="pilot-review"]').click()
        expect(page.get_by_role("tabpanel")).to_contain_text("#42")
        page.evaluate("location.hash='chat/pilot-empty'")
        expect(card).to_contain_text("No related agents")
        expect(page.get_by_role("tab")).to_have_count(0)
        expect(page.locator("main [data-pull],main [data-worker]")).to_have_count(0)
        expect(_button(page, "Show panel")).to_have_count(0)


def test_portable_details_without_network(chromium):  # noqa: F811
    browser, expect = chromium
    sample = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, locale="es-ES", service_workers="block",
                                     viewport={"width": 320, "height": 600}, has_touch=True, is_mobile=True)) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: errors.append(r.url) if r.url.split("#")[0] != sample else None)
        page.add_init_script("""localStorage.setItem('huo-client:appearance:v1',
            JSON.stringify({ui:'xl',contrast:'more'}))""")
        page.goto(sample + "#chat")
        expect(page.locator("html")).to_have_attribute("data-ui", "xl")
        field = page.locator("textarea")
        field.fill("Sin conexión")
        _button(page, "Detalles").tap()
        opener = _button(page, "Abrir en el panel")
        expect(opener).to_be_visible()
        assert opener.bounding_box()["width"] >= 44
        _button(page, "Ver 3 más").tap()
        page.locator('[data-pull="45"]').tap()
        expect(page.locator('[data-pull-detail="45"]')).to_be_visible()
        _button(page, "Volver a los agentes").tap()
        page.locator('[data-worker="pilot-review"]').tap()
        _button(page, "Volver a los agentes").tap()
        page.locator('[data-worker="pilot-access"]').tap()
        expect(page.get_by_role("tabpanel")).to_contain_text("Pendiente de aprobación")
        expect(page.get_by_role("tab")).to_have_count(3)
        page.wait_for_function("""() => {
            const active = document.querySelector('[data-active-tab=true]').getBoundingClientRect();
            const strip = document.querySelector('[data-right-panel-tab-list]').getBoundingClientRect();
            return active.left >= strip.left - 1 && active.right <= strip.right + 1;
        }""")
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(field).to_have_value("Sin conexión")
        assert not errors
