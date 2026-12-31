"""HF-38. Inspect one synthetic machine and exercise the consent boundary."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf33_browser import button, options, portable
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


def fits(page, name):
    assert not page.evaluate("""() => [...document.querySelectorAll(
        'html,.mc-body,.mc-page,.mc-page .st-nav,.mc-body section,.mc-body td,.mc-body table,'+
        '.mc-body .mc-line,.mc-body button,.mc-page nav button,.mc-dialog,.mc-dialog button,'+
        '.mc-body .truncate,.mc-body [data-slot=settings-group],.mc-tool,.mc-body summary,.mc-meter'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.className)""")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"machine-{name}.png", animations="disabled")


def tab(page, key):
    return page.locator(f'.mc-page [data-settings-section="{key}"]')


def switch(page, name):
    return page.get_by_role("switch", name=name, exact=True)


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light"),
                                         (320, "dark"), (820, "light"), (1920, "dark")])
def test_machine_layout_and_process_tree(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme), offline=True)) as context:
        page = context.new_page()
        forbidden = []
        context.on("request", lambda r: forbidden.append(r.url) if r.url.startswith("http") else None)
        page.on("pageerror", lambda exc: forbidden.append(str(exc)))
        portable(page, "machines")
        forced = width not in (390, 1440)
        if forced:
            page.evaluate("document.documentElement.style.fontSize='21px'")
            page.emulate_media(forced_colors="active")
        rows = page.locator("[data-pid]")
        expect(rows).to_have_count(3)
        if not forced:
            colors = page.locator(".mc-body .grid-cols-3").first.locator("span").evaluate_all(
                "els => els.map(el=>getComputedStyle(el).backgroundColor)")
            assert len(set(colors)) == 3 and "rgba(0, 0, 0, 0)" not in colors
        if width == 1440:
            assert page.locator(".mc-tree thead").bounding_box()["height"] < 60
        fits(page, f"{width}-{theme}-processes")
        button(page, "60 min").click()
        page.locator(".mc-details summary").press("Enter")
        expect(page.locator(".mc-values tbody tr")).to_have_count(12)
        fits(page, f"{width}-{theme}-history")
        page.locator(".mc-details summary").press("Enter")
        button(page, "Contraer · Huo").click()
        expect(rows).to_have_count(1)
        button(page, "Inspeccionar · Huo").click()
        expect(button(page, "Detener proceso")).to_be_disabled()
        page.locator(".mc-body input").fill("614")
        expect(rows).to_have_count(1)
        button(page, "Inspeccionar · Indexer").click()
        button(page, "Detener proceso").click()
        expect(page.locator(".mc-dialog")).to_be_visible()
        fits(page, f"{width}-{theme}-stop")
        page.keyboard.press("Escape")
        expect(button(page, "Detener proceso")).to_be_focused()
        button(page, "Detener proceso").click()
        page.locator('[data-confirm="stop"]').click()
        expect(rows).to_have_count(0)
        for key in ["logs", "tools", "mcp", "storage", "updates"]:
            tab(page, key).click()
            expect(page.locator(f'[data-machine="{key}"] section').first).to_be_visible()
            if key == "logs":
                page.locator(".mc-body select").select_option("warn")
                expect(page.locator(".mc-log")).to_have_count(1)
                page.locator(".mc-body select").select_option("all")
                page.locator(".mc-body input").fill("detenido")
                expect(page.locator(".mc-log")).to_have_count(1)
            if key == "mcp":
                page.locator(".mc-tool summary").press("Enter")
            if key == "storage":
                assert page.locator(".mc-meter span").first.bounding_box()["height"] > 0
            fits(page, f"{width}-{theme}-{key}")
        expect(button(page, "Buscar actualizaciones")).to_be_disabled()
        assert not forbidden


def test_switches_require_separate_approval_and_reset_on_reload(chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(locale="en-US"), offline=True)) as context:
        page = context.new_page()
        portable(page, "tools")
        tab(page, "tools").press("ArrowDown")
        expect(tab(page, "mcp")).to_be_focused()
        tab(page, "mcp").press("Enter")
        catalog = switch(page, "Local catalog")
        expect(catalog).not_to_be_checked()
        expect(switch(page, "Remote server")).to_be_disabled()
        catalog.press("Space")
        expect(button(page, "Cancel")).to_be_focused()
        button(page, "Cancel").click()
        expect(catalog).not_to_be_checked()
        catalog.click()
        page.locator('[data-confirm="enableMcp"]').click()
        expect(catalog).to_be_checked()
        tab(page, "tools").click()
        search = switch(page, "File search")
        search.click()
        page.locator('[data-confirm="disableTool"]').click()
        expect(search).not_to_be_checked()
        expect(switch(page, "Run commands")).to_be_disabled()
        button(page, "Quick switch").click()
        field = page.locator('[data-command-palette] [data-slot="autocomplete-input"]')
        field.fill("Machines Storage")
        field.press("Enter")
        button(page, "Preview cleanup").click()
        expect(page.locator(".mc-dialog")).to_contain_text("128 MB")
        page.locator('[data-confirm="clean"]').click()
        expect(page.locator(".mc-body")).to_contain_text("Available · 256 MB")
        expect(button(page, "Preview cleanup")).to_be_disabled()
        page.reload()
        expect(button(page, "Preview cleanup")).to_be_enabled()
        tab(page, "mcp").click()
        expect(catalog).not_to_be_checked()


def test_expiry_retry_and_cross_tab_invalidation(tmp_path, released, chromium):  # noqa: F811
    browser, expect = chromium
    clock = [10]
    app, preview = rehearsal(tmp_path, machines=True, machines_clock=lambda: clock[0])
    assert preview.activate(*released)
    with chat_site(app) as base, closing(browser.new_context(**options(locale="en-US"))) as context:
        a, b = context.new_page(), context.new_page()
        signed_in(a, base, app.state.ctx)
        writes = []
        for page in [a, b]:
            page.on("request", lambda r: writes.append(r.post_data_json["action"])
                    if r.url.endswith("/pilot/api/machines") and r.method == "POST"
                    and r.post_data_json["action"] != "read" else None)
            page.goto(base + "/pilot/#machines/storage")
            expect(button(page, "Preview cleanup")).to_be_enabled()
        button(a, "Preview cleanup").click()
        expect(a.locator(".mc-dialog")).to_be_visible()
        a.keyboard.press("Escape")
        expect(button(a, "Preview cleanup")).to_be_enabled()
        button(a, "Preview cleanup").click()
        expect(a.locator(".mc-dialog")).to_be_visible()
        clock[0] += 60
        a.locator('[data-confirm="clean"]').click()
        expect(a.locator(".mc-page [role=alert]")).to_contain_text("expired")
        button(a, "Retry").click()
        expect(button(a, "Preview cleanup")).to_be_enabled()
        assert writes == ["prepare", "cancel", "prepare", "confirm"]
        for page in [a, b]:
            button(page, "Preview cleanup").click()
            expect(page.locator(".mc-dialog")).to_be_visible()
        b.locator('[data-confirm="clean"]').click()
        expect(button(b, "Preview cleanup")).to_be_disabled()
        expect(a.locator('.mc-dialog [data-confirm="clean"]')).to_be_disabled()
        button(a, "Cancel").click()
        expect(a.locator(".mc-body")).to_contain_text("Available · 256 MB")
        assert writes[4:] == ["prepare", "prepare", "confirm"]

        # Losing access between review and approval must also hide the previous snapshot.
        tab(a, "mcp").click()
        switch(a, "Local catalog").click()
        expect(a.locator(".mc-dialog")).to_be_visible()
        context.clear_cookies()
        a.locator('[data-confirm="enableMcp"]').click()
        expect(a.locator(".preview-notice")).to_be_visible()
        expect(a.locator(".mc-dialog")).to_have_count(0)
        expect(a.locator(".mc-tool")).to_have_count(0)
        assert writes[7:] == ["prepare", "confirm"]


def test_no_grant_never_probes_machine(tmp_path, released, chromium):  # noqa: F811
    browser, expect = chromium
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*released)
    with chat_site(app) as base, closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, app.state.ctx)
        calls = []
        page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/pilot/api/machines") else None)
        page.goto(base + "/pilot/#machines")
        expect(page.locator("h1")).to_have_text("This item is unavailable.")
        expect(page.locator(".mc-page")).to_have_count(0)
        assert not calls
