"""HF-28. Exercise the isolated Atlas preview and the offline file."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf28_pages import HOME, REPORTS
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401
from test_hx24_web_view import browser_here  # noqa: F401

SIZES = [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")]


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, browser=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def button(scope, text):
    return scope.get_by_role("button", name=text, exact=True)


def options(width, theme):
    return dict(viewport={"width": width, "height": 844 if width < 500 else 900},
                has_touch=width < 500, is_mobile=width < 500, reduced_motion="reduce",
                color_scheme=theme, service_workers="block")


def capture(page, theme, name):
    assert page.evaluate("""() => [...document.querySelectorAll(
        'html,header,.web-stage,.web-panel,.web-tabs,[data-surface-subheader],[data-browser-device-toolbar]'
    )].every(el=>el.scrollWidth <= el.clientWidth+1)""")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-web-{name}.png", animations="disabled")


def picked(panel, expect):
    expect(panel.locator(".web-inspect code")).to_have_text("#summary")
    expect(panel.locator(".web-inspect bdi")).to_have_text("Project overview")
    expect(panel.locator(".web-box")).to_be_visible()


@pytest.mark.parametrize("width,theme", SIZES)
def test_signed_in_preview(browser_here, workspace, chromium, width, theme):  # noqa: F811
    base, ctx = workspace
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US", **options(width, theme))) as context:
        page = context.new_page()
        requests, errors = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def observe(request):
            if not request.url.startswith(base + "/"):
                errors.append("Unexpected destination")
            if request.method == "POST" and request.url != base + "/login":
                if request.url == base + "/pilot/api/browser":
                    requests.append(request.post_data_json)
                else:
                    errors.append("Unexpected write")

        page.on("request", observe)
        signed_in(page, base, ctx)
        fill_draft(composer(page), "Unsent notes")
        panel = page.locator("[data-browser-panel]")
        opener = page.locator("[data-browser-toggle]")
        assert requests == []
        if width < 500:
            opener.tap()
        else:
            opener.press("Enter")
        expect(panel.locator("img")).to_be_visible(timeout=30000)
        expect(panel.locator("iframe")).to_have_count(0)
        expect(panel.locator("[data-preview-url-input]")).to_have_value(HOME)
        assert panel.locator("img").evaluate("img=>img.src.startsWith('data:image/jpeg;base64,')")
        assert requests[-1]["dark"] == (theme == "dark")
        capture(page, theme, "signed")
        address = panel.locator("[data-preview-url-input]")
        before = len(requests)
        for bad in ["https://example.invalid/", base + "/chat", "javascript:void(0)", "http://localhost:4173/../"]:
            address.fill(bad)
            address.press("Enter")
            expect(panel.get_by_role("alert")).to_contain_text("only opens")
            expect(address).to_have_value(HOME)
            page.keyboard.press("Escape")
            expect(panel.get_by_role("alert")).to_have_count(0)
        assert len(requests) == before
        button(panel, "Device toolbar").click()
        frame = panel.locator('.web-frame[data-width="390"][data-height="844"]')
        expect(frame).to_be_visible(timeout=30000)
        button(panel, "Select an element").click()
        target = panel.locator(".web-target")
        bounds = target.bounding_box()
        pos = {"x": bounds["width"] * 40 / 390, "y": bounds["height"] * 90 / 844}
        if width < 500:
            target.tap(position=pos)
        else:
            target.click(position=pos)
        expect(panel.locator(".web-inspect")).to_be_visible(timeout=30000)
        picked(panel, expect)
        assert abs(requests[-1]["point"]["y"] - 90) < 3
        button(panel, "Console").click()
        console = panel.get_by_role("log")
        expect(console).to_contain_text("Atlas ready")
        expect(console).to_contain_text("Sample dataset")
        capture(page, theme, "selected")
        button(panel, "Clear console").click()
        expect(console).to_contain_text("No messages")
        button(panel, "Clear selection").press("Enter")
        button(panel, "Open reports").click()
        expect(address).to_have_value(REPORTS, timeout=30000)
        expect(panel.locator(".web-box")).to_have_count(0)
        expect(button(panel, "Go back")).to_be_enabled()
        button(panel, "Close browser preview").click()
        expect(panel).to_have_count(0)
        expect(opener).to_be_focused()
        expect_draft(composer(page), "Unsent notes")
        assert all(req["thread"] == "pilot-a" and req["url"] in (HOME, REPORTS) for req in requests)
        assert not errors


@pytest.mark.parametrize("width,theme", [*SIZES, (320, "dark")])
def test_offline_preview(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(locale="es-ES", offline=True, **options(width, theme))) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None)
        if width == 320:
            page.add_init_script("""if(window===top) localStorage.setItem('huo-client:appearance:v1',
                JSON.stringify({ui:'xl',contrast:'more'}))""")
        url = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve().as_uri()
        page.goto(url + "#chat/beacon")
        expect(composer(page)).to_be_visible()
        opener = page.locator("[data-browser-toggle]")
        expect(opener).to_have_count(0)
        page.goto(url + "#chat/pilot-a")
        expect(opener).to_be_visible()
        capture(page, theme, "chat")
        opener.click()
        panel = page.locator("[data-browser-panel]")
        frame = panel.locator(".web-frame")
        guest = frame.locator("iframe")
        expect(guest).to_have_attribute("sandbox", "")
        assert guest.evaluate("el=>el.contentDocument===null && !el.hasAttribute('src')")
        expect(guest.content_frame.locator("h1")).to_have_text("Project overview")
        expect(guest.content_frame.locator("script,a,form")).to_have_count(0)
        capture(page, theme, "offline")
        address = panel.locator("[data-preview-url-input]")
        address.fill("localhost:4173/reports")
        address.press("Enter")
        expect(address).to_have_value(REPORTS)
        expect(guest.content_frame.locator("h1")).to_have_text("Reports")
        button(panel, "Atrás").press("Enter")
        expect(address).to_have_value(HOME)
        button(panel, "Adelante").press("Enter")
        expect(address).to_have_value(REPORTS)
        button(panel, "Abrir resumen").click()
        expect(address).to_have_value(HOME)
        button(panel, "Barra de dispositivos").click()
        expect(frame).to_have_attribute("data-height", "844")
        button(panel, "Girar la vista").click()
        expect(frame).to_have_attribute("data-width", "844")
        preset = panel.get_by_role("combobox")
        preset.select_option("webTablet")
        expect(frame).to_have_attribute("data-width", "820")
        preset.select_option("webDesktop")
        expect(frame).to_have_attribute("data-width", "1440")
        field = panel.get_by_label("Ancho de la vista", exact=True)
        field.fill("640")
        field.press("Enter")
        expect(frame).to_have_attribute("data-width", "640")
        capture(page, theme, "dimensions")
        button(panel, "Seleccionar un elemento").press("Enter")
        target = panel.locator(".web-target")
        expect(target).to_be_focused()
        target.press("ArrowRight")
        target.press("Enter")
        picked(panel, expect)
        page.keyboard.press("Escape")
        expect(panel.locator(".web-box")).to_have_count(0)
        page.keyboard.press("Escape")
        expect(panel).to_have_count(0)
        expect(opener).to_be_focused()
        assert not errors


def test_palette_stop_close_and_switch_while_loading(workspace, chromium):  # noqa: F811
    base, ctx = workspace
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US", **options(1440, "dark"))) as context:
        page = context.new_page()
        held, errors = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/pilot/api/browser", lambda route: held.append(route))
        signed_in(page, base, ctx)
        fill_draft(composer(page), "Survives a delayed render")
        page.locator("[data-browser-toggle]").focus()
        page.keyboard.press("Control+k")
        search = page.locator('[data-command-palette] [data-slot="autocomplete-input"]')
        search.fill("> toggle browser preview")
        with page.expect_request("**/pilot/api/browser"):
            search.press("Enter")
        panel = page.locator("[data-browser-panel]")
        button(panel, "Stop loading").click()
        expect(button(panel, "Refresh preview")).to_be_enabled()
        with page.expect_request("**/pilot/api/browser"):
            button(panel, "Refresh preview").click()
        button(panel, "Close browser preview").click()
        expect(panel).to_have_count(0)
        expect(page.locator("[data-browser-toggle]")).to_be_focused()
        expect_draft(composer(page), "Survives a delayed render")
        with page.expect_request("**/pilot/api/browser"):
            page.locator("[data-browser-toggle]").click()
        page.locator('[data-sidebar-row="pilot-b"]').click()
        expect(panel).to_have_count(0)
        for route in held:
            route.abort()
        assert len(held) == 3 and all(r.request.post_data_json["thread"] == "pilot-a" for r in held)
        page.locator('[data-sidebar-row="pilot-a"]').click()
        expect_draft(composer(page), "Survives a delayed render")
        expect(panel).to_have_count(0)
        assert not errors


def test_preview_tracks_available_space_and_drops_cross_frame_messages(chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US", offline=True, **options(1440, "dark"))) as context:
        page = context.new_page()
        url = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve().as_uri() + "#chat/pilot-a"
        page.goto(url)
        opener = page.locator("[data-browser-toggle]")
        opener.press("Enter")
        panel = page.locator("[data-browser-panel]")
        expect(panel.locator("iframe")).to_be_visible()
        guest = panel.locator("iframe")
        # No handlers accept commands from a preview, even from this frame's WindowProxy.
        page.evaluate("""() => window.dispatchEvent(new MessageEvent('message',{
          origin:'null',source:document.querySelector('.web-frame iframe').contentWindow,
          data:{action:'open',url:'https://example.invalid/',terminal:true}
        }))""")
        expect(page.locator("[data-thread-terminal-drawer]")).to_have_count(0)
        expect(panel.locator("[data-preview-url-input]")).to_have_value(HOME)
        button(panel, "Select an element").press("Enter")
        panel.locator(".web-target").press("Enter")
        picked(panel, expect)
        old = panel.locator(".web-frame").get_attribute("data-height")
        button(panel, "Console").click()
        expect(panel.get_by_role("log")).to_contain_text("Atlas ready")
        # Use the same guest and scale it when the console takes space.
        expect(panel.locator(".web-frame")).to_have_attribute("data-height", old)
        picked(panel, expect)
        button(panel, "Clear selection").press("Enter")
        button(panel, "Expand preview").click()
        expect(panel).to_have_attribute("data-maximized", "true")
        button(panel, "Restore preview").click()
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.get_by_role("dialog").locator("[data-browser-panel]")).to_be_visible()
        expect(guest).to_have_attribute("sandbox", "")
        address = panel.locator("[data-preview-url-input]")
        address.fill("ignored")
        address.press("Escape")
        expect(address).to_have_value(HOME)
        expect(panel).to_be_focused()
        page.keyboard.press("Escape")
        expect(panel).to_have_count(0)
        expect(opener).to_be_focused()
