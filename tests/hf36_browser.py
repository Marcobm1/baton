"""HF-36. Local settings and a separate, optional device rehearsal."""

from contextlib import closing
import json
import os
from pathlib import Path

import pytest

from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf33_browser import button, options, portable
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


def fits(page, name):
    overflow = page.evaluate("""() => [...document.querySelectorAll(
        'html,.settings-page,.st-nav,.st-sections,[data-settings-section],.st-body,' +
        '[data-workspace-area=preferences],.st-key,.st-line,.st-levels,.st-toggle,.st-edit,' +
        '.options,.st-actions,.st-device,.st-pad,.swatches,.modes,.model-settings,.account-page'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>[el.className,el.scrollWidth,el.clientWidth])""")
    assert not overflow
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"settings-{name}.png", animations="disabled")


def section(page, key):
    return page.locator(f'[data-settings-section="{key}"]')


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_portable_settings_search_and_device_lifecycle(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        requests = []
        context.on("request", lambda r: requests.append(r.url) if r.url.startswith("http") else None)
        portable(page, "settings/keybindings")
        expect(page.locator(".keys")).to_contain_text("Ctrl+K")
        nav = section(page, "shortcuts")
        nav.press("Home")
        expect(section(page, "appearance")).to_be_focused()
        expect(nav).to_have_attribute("aria-current", "page")
        page.keyboard.press("End")
        expect(section(page, "access")).to_be_focused()
        page.keyboard.press("ArrowUp")
        expect(section(page, "accounts")).to_be_focused()
        search = page.get_by_role("combobox", name="Buscar ajustes")
        search.fill("perro verde")
        expect(page.locator(".st-empty")).to_be_visible()
        search.press("Escape")
        expect(search).to_have_value("")
        search.fill("mas contraste")
        search.press("Enter")
        expect(page.get_by_role("switch", name="Más contraste")).to_be_focused()
        expect(page.get_by_role("switch", name="Más contraste")).not_to_be_checked()
        fits(page, f"{width}-{theme}-look")
        search.fill("acceso")
        search.press("ArrowDown")
        expect(search).to_have_attribute("aria-activedescendant", "st-result-1")
        fits(page, f"{width}-{theme}-search")
        search.press("Enter")
        expect(page.locator('[data-pref="pair"]')).to_be_visible()
        expect(page.locator('[data-device="d1"] button')).to_have_count(0)
        expect(page.locator(".st-levels [role=radio]").first).to_have_attribute("aria-checked", "true")
        fits(page, f"{width}-{theme}-devices")
        pair = button(page, "Solicitar vinculación")
        pair.tap() if width == 390 else pair.press("Enter")
        expect(page.locator("[data-pending]")).to_contain_text("Solo lectura")
        button(page, "Avanzar 5 min").click()
        expect(page.locator("[data-notice]")).to_contain_text("caducado")
        expect(page.locator("[data-device]")).to_have_count(3)
        page.locator(".st-levels label").last.click()
        pair.click()
        expect(page.locator("[data-pending]")).to_contain_text("Acceso completo")
        button(page, "Cancelar vinculación").click()
        pair.click()
        button(page, "Aprobar vinculación").click()
        device = page.locator('[data-device="d6"]')
        expect(device).to_contain_text("Solo lectura")
        device.get_by_role("button").click()
        expect(page.locator("[data-cancel]")).to_be_focused()
        page.keyboard.press("Escape")
        expect(device.get_by_role("button")).to_be_focused()
        device.get_by_role("button").click()
        fits(page, f"{width}-{theme}-revoke")
        button(page, "Revocar acceso").click()
        expect(device).to_have_count(0)
        expect(page.locator("[data-device]")).to_have_count(3)
        page.go_back()
        expect(page.locator(".settings-page .options")).to_be_visible()
        assert not requests


@pytest.mark.parametrize("width,theme", [(320, "dark"), (820, "light"), (1920, "dark")])
def test_large_type_forced_colors_and_local_window_choices(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme, "en-US"))) as context:
        page = context.new_page()
        page.emulate_media(forced_colors="active")
        portable(page, "settings/window")
        expect(page.locator('[data-pref="compact"]')).to_be_visible()
        page.evaluate("document.documentElement.style.fontSize='21px'")
        nav = page.locator(".st-nav")
        content = page.locator(".st-body")
        if width == 320:
            assert 0 <= content.bounding_box()["y"] - nav.bounding_box()["y"] - nav.bounding_box()["height"] <= 24
        fits(page, f"{width}-window")
        side = page.get_by_role("switch", name="Conversation sidebar")
        if width == 320:
            expect(side).to_have_count(0)
            expect(page.locator('[data-pref="peek"]')).to_have_count(0)
        else:
            side.click()
            expect(page.locator("[data-sidebar-control] button")).to_have_accessible_name("Show conversations")
            side.click()
            expect(page.locator("[data-sidebar-control] button")).to_have_accessible_name("Hide conversations")
        compact = page.get_by_role("switch", name="Compact rows")
        compact.click()
        expect(compact).to_be_checked()
        motion = page.get_by_role("switch", name="Reduce motion")
        motion.click()
        expect(page.locator("html")).to_have_attribute("data-still", "yes")
        page.reload()
        expect(motion).to_be_checked()
        expect(compact).to_be_checked()
        page.evaluate("document.documentElement.style.fontSize='21px'")
        for key in ["shortcuts", "models", "appearance", "access", "accounts"]:
            section(page, key).click()
            expect(page.locator(".settings-page")).to_have_attribute("data-settings-view", key)
            if key == "access":
                expect(page.locator("[data-device]")).to_have_count(3)
            fits(page, f"{width}-{key}")


def test_remap_capture_conflict_reload_and_reset(chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        portable(page, "settings/shortcuts")
        edit = button(page, "Change shortcut · Projects")
        edit.press("Enter")
        field = page.get_by_role("combobox", name="Key combination")
        field.press("Alt+c")
        expect(page.locator(".st-edit [role=alert]")).to_contain_text("Chat")
        expect(button(page, "Apply shortcut")).to_be_disabled()
        field.press("Control+s")
        expect(page.locator(".st-edit [role=alert]")).to_contain_text("unavailable")
        field.press("Alt+m")
        button(page, "Apply shortcut").click()
        expect(edit).to_have_text("Alt+M")
        page.reload()
        expect(edit).to_have_text("Alt+M")
        page.keyboard.press("Alt+p")
        expect(edit).to_be_visible()
        page.keyboard.press("Alt+m")
        expect(page.locator("h1")).to_have_text("Projects")
        page.keyboard.press("Alt+s")
        expect(page.locator(".settings-page")).to_be_visible()
        section(page, "shortcuts").click()
        button(page, "Change shortcut · Quick switch").click()
        field.select_option("Alt+K")
        button(page, "Apply shortcut").click()
        page.keyboard.press("Alt+k")
        expect(page.locator("[data-command-palette]")).to_be_visible()
        page.keyboard.press("Escape")
        button(page, "Reset shortcuts").click()
        expect(edit).to_have_text("Alt+P")
        expect(button(page, "Quick switch")).to_have_attribute("aria-keyshortcuts", "Control+K Meta+K")


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, access=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, preview


def test_rehearsal_consumes_once_and_lost_access_hides_devices(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx, _ = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        a, b = context.new_page(), context.new_page()
        signed_in(a, base, ctx)
        posts = []

        def track(req):
            if req.method == "POST" and req.url.startswith(base + "/pilot/api/"):
                posts.append((req.url, req.post_data_json["action"]))

        context.on("request", track)
        for page in [a, b]:
            page.goto(base + "/pilot/#settings/devices")
            expect(page.locator("[data-device]")).to_have_count(3)
        button(a, "Request pairing").click()
        expect(b.locator("[data-pending]")).to_contain_text("Read only")
        button(b, "Approve pairing").click()
        expect(a.locator('[data-device="d4"]')).to_contain_text("Read only")
        expect(a.locator("[data-pending]")).to_have_count(0)
        a.locator('[data-device="d4"] button').click()
        button(a, "Revoke access").click()
        expect(b.locator('[data-device="d4"]')).to_have_count(0)
        b.reload()
        expect(b.locator("[data-device]")).to_have_count(3)
        context.clear_cookies()
        button(b, "Request pairing").click()
        expect(b.locator("[data-device]")).to_have_count(0)
        expect(b.locator("[data-pending]")).to_have_count(0)
        expect(b.locator(".preview-notice")).to_be_visible()
        assert [action for _, action in posts if action != "read"] == ["pair", "accept", "revoke", "pair"]
        assert all(url == base + "/pilot/api/access" for url, _ in posts)


def test_stale_revoke_cannot_replay_on_refresh(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx, _ = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        writes = []

        def intercept(route):
            data = route.request.post_data_json
            if data["action"] == "revoke":
                writes.append(data)
                return route.continue_(post_data=json.dumps({**data, "revision": 1}))
            return route.continue_()

        page.route("**/pilot/api/access", intercept)
        page.goto(base + "/pilot/#settings/access")
        page.locator('[data-device="d2"] button').click()
        button(page, "Revoke access").click()
        expect(page.locator(".st-body [role=alert]")).to_contain_text("list changed")
        button(page, "Retry").click()
        expect(page.locator('[data-device="d2"]')).to_be_visible()
        expect(page.locator(".st-confirm")).to_have_count(0)
        assert writes == [{"action": "revoke", "revision": 0, "id": "d2"}]


def test_no_grant_hides_section_and_search_results(tmp_path, released, chromium):  # noqa: F811
    browser, expect = chromium
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*released)
    with chat_site(app) as base, closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, app.state.ctx)
        calls = []
        page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/pilot/api/access") else None)
        page.goto(base + "/pilot/#settings/access")
        expect(page.locator(".settings-page")).to_be_visible()
        expect(section(page, "access")).to_have_count(0)
        expect(page.locator("[data-device]")).to_have_count(0)
        page.locator(".st-find input").fill("Pair device")
        expect(page.locator(".st-empty")).to_be_visible()
        assert not calls
