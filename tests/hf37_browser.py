"""HF-37. Reported figures, price overrides and ratings in the isolated pilot."""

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
        'html,.us-root,.us-root nav,.us-scroll,.us-body,.us-root [data-slot=table-container],'+
        '.us-between,.us-controls,.us-summary,.us-window,.us-windows,.us-line,.us-trend,'+
        '.us-dialog,.us-fields,.us-grades,.us-root button,.us-dialog button,.us-root td,.us-job'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.className)""")
    assert not overflow
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"usage-{name}.png", animations="disabled")


def select(page, name):
    return page.get_by_role("combobox", name=name, exact=True)


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_reported_totals_missing_periods_and_reset(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme), offline=True)) as context:
        page = context.new_page()
        forbidden = []
        context.on("request", lambda r: forbidden.append(r.url) if r.url.startswith("http") else None)
        page.on("pageerror", lambda exc: forbidden.append(str(exc)))
        portable(page, "usage")
        plot = page.locator("[data-usage-plot]")
        expect(plot.locator('path[fill="none"]')).to_have_count(3)
        low = page.locator('[data-quota="claude-code"] [data-window="short"]')
        expect(low).to_contain_text("Queda un 5 %")
        expect(low).to_contain_text("18:35 UTC")
        expect(page.locator('[data-quota="claude-code"] [data-window="week"]')).to_contain_text("Reinicio pendiente")
        expect(page.locator('[data-quota="opencode"]')).to_contain_text("Nuevo periodo")
        expect(page.locator('[data-quota="gemini"]')).to_contain_text("Sin datos")
        expect(page.locator('[data-quota="gemini"] [role=img]')).to_have_count(0)
        expect(page.locator(".us-trend tbody tr")).to_have_count(7)
        fits(page, f"{width}-{theme}-overview")
        plot.tap() if width == 390 else plot.hover()
        expect(plot.locator("div").first).to_contain_text("Total")
        select(page, "Periodo").select_option("14")
        select(page, "Métrica").select_option("cost")
        expect(plot.locator('path[fill="none"]')).to_have_count(2)
        page.locator(".us-history summary").press("Enter")
        expect(page.locator(".us-history tbody tr")).to_have_count(14)
        expect(page.locator(".us-history")).not_to_contain_text("OpenCode")
        fits(page, f"{width}-{theme}-history")
        select(page, "Proveedor").select_option("opencode")
        expect(page.locator(".us-empty")).to_contain_text("No hay datos")
        expect(plot).to_have_count(0)
        select(page, "Proveedor").select_option("gemini")
        select(page, "Métrica").select_option("tokens")
        expect(plot).to_have_count(0)
        button(page, "Modelos").press("Enter")
        expect(select(page, "Periodo")).to_have_value("14")
        button(page, "Ranking").click()
        expect(page.locator(".us-job")).to_have_count(6)
        page.go_back()
        expect(page.locator(".us-inventory")).to_be_visible()
        assert not forbidden


@pytest.mark.parametrize("width,theme", [(320, "dark"), (820, "light"), (1920, "dark")])
def test_large_type_forced_colors_and_local_models(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme, "en-US"))) as context:
        page = context.new_page()
        page.emulate_media(forced_colors="active")
        portable(page, "quotas")
        page.evaluate("document.documentElement.style.fontSize='21px'")
        expect(page.locator(".us-windows")).to_contain_text("5% left")
        fits(page, f"{width}-windows")
        button(page, "Models").click()
        expect(page.locator("[data-model-row]")).to_have_count(11)
        fits(page, f"{width}-inventory")
        button(page, "Edit price · Astra").click()
        expect(page.get_by_role("dialog")).to_be_visible()
        fits(page, f"{width}-editor")
        page.keyboard.press("Escape")
        expect(button(page, "Edit price · Astra")).to_be_focused()
        select(page, "Provider").select_option("local")
        expect(page.locator("[data-model-row]")).to_have_count(2)
        expect(page.locator('[data-model-row="ember:32b"]')).to_contain_text("Not loaded")
        expect(page.locator(".us-inventory button")).to_have_count(0)
        page.get_by_role("searchbox", name="Search models").fill("7b")
        expect(page.locator("[data-model-row]")).to_have_count(1)
        button(page, "Ranking").click()
        expect(page.locator(".us-job")).to_have_count(6)
        fits(page, f"{width}-ranking")
        page.locator('[data-job="j1"]').click()
        expect(page.get_by_role("dialog")).to_contain_text("Evidence")
        fits(page, f"{width}-grade")


def set_price(page, value):
    fields = page.get_by_role("dialog").locator("input")
    fields.first.fill(value)
    fields.last.fill(value)


def test_portable_prices_never_change_reported_cost_and_reset(chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(390, "light"), offline=True)) as context:
        page = context.new_page()
        portable(page, "models")
        astra = page.locator('[data-model-row="Astra"]')
        reported = astra.locator('[data-label="Coste registrado"]')
        estimate = astra.locator('[data-label="Estimación"]')
        expect(reported).to_contain_text("3,11")
        button(page, "Editar precio · Astra").tap()
        set_price(page, "1,12345")
        expect(button(page, "Guardar")).to_be_disabled()
        set_price(page, "10,0")
        button(page, "Guardar").tap()
        expect(estimate).to_contain_text("7,69")
        expect(reported).to_contain_text("3,11")
        button(page, "Editar precio · Astra").click()
        button(page, "Quitar precio personalizado").click()
        expect(estimate).to_have_text("—")
        expect(reported).to_contain_text("3,11")
        button(page, "Editar precio · Astra").click()
        set_price(page, "0")
        button(page, "Guardar").click()
        expect(estimate).to_contain_text("0,00")
        page.reload()
        expect(estimate).to_have_text("—")


def test_palette_opens_ranking_and_filters_both_lists(chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(locale="en-US"), offline=True)) as context:
        page = context.new_page()
        portable(page, "quotas")
        button(page, "Quick switch").click()
        search = page.locator('[data-command-palette] [data-slot="autocomplete-input"]')
        search.fill("Ranking")
        search.press("Enter")
        select(page, "Origin").select_option("delegation")
        expect(page.locator("[data-score-row]")).to_have_count(3)
        expect(page.locator("[data-job]")).to_have_count(3)
        expect(page.locator('[data-score-row="Astra"]')).to_contain_text("9.3")
        page.locator('[data-job="j5"]').press("Enter")
        expect(button(page, "Save")).to_be_disabled()
        for label in ["Fulfillment", "Correctness", "Ready to use"]:
            select(page, label).select_option("8")
        page.get_by_role("dialog").locator("textarea").fill("<b>local</b>")
        button(page, "Save").click()
        local = page.locator('[data-score-row="Ember 7B"]')
        expect(local.locator('[data-label="Your score"]')).to_have_text("8.0")
        expect(local.locator('[data-label="Combined"]')).to_have_text("—")
        page.locator('[data-job="j5"]').click()
        expect(page.get_by_role("dialog").locator("textarea")).to_have_value("<b>local</b>")
        page.keyboard.press("Escape")
        select(page, "Origin").select_option("task")
        expect(local).to_have_count(0)
        expect(page.locator('[data-job="j5"]')).to_have_count(0)


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, usage=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def test_tabs_share_ratings_and_reject_stale_edits(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        a, b = context.new_page(), context.new_page()
        signed_in(a, base, ctx)
        writes = []
        for page in [a, b]:
            page.on("request", lambda r: writes.append(r.post_data_json) if r.url.endswith("/pilot/api/usage")
                    and r.method == "POST" and r.post_data_json["action"] != "read" else None)
            page.goto(base + "/pilot/#ranking")
            page.locator('[data-job="j1"]').click()
        select(a, "Correctness").select_option("4")
        button(a, "Save").click()
        expect(b.get_by_role("dialog").get_by_role("alert")).to_contain_text("Another tab")
        expect(button(b, "Save")).to_be_disabled()
        button(b, "Cancel").click()
        b.locator('[data-job="j1"]').click()
        expect(select(b, "Correctness")).to_have_value("4")
        context.clear_cookies()
        button(b, "Save").click()
        expect(b.locator("[data-job]")).to_have_count(0)
        expect(b.get_by_role("dialog")).to_have_count(0)
        assert [row["revision"] for row in writes] == [0, 1]


def test_price_conflict_refresh_never_resubmits(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        writes = []

        def intercept(route):
            row = route.request.post_data_json
            if row["action"] == "price":
                writes.append(row)
                return route.continue_(post_data=json.dumps({**row, "revision": 1}))
            return route.continue_()

        page.route("**/pilot/api/usage", intercept)
        page.goto(base + "/pilot/#models")
        button(page, "Edit price · Astra").click()
        set_price(page, "3.25")
        button(page, "Save").click()
        expect(page.get_by_role("dialog").get_by_role("alert")).to_contain_text("Another tab")
        button(page, "Cancel").click()
        button(page, "Retry").click()
        expect(page.locator('[data-model-row="Astra"] [data-label="Estimate"]')).to_have_text("—")
        assert len(writes) == 1


def test_disabled_grant_cannot_open_reports(tmp_path, released, chromium):  # noqa: F811
    browser, expect = chromium
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*released)
    with chat_site(app) as base, closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, app.state.ctx)
        calls = []
        page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/pilot/api/usage") else None)
        page.goto(base + "/pilot/#models")
        expect(page.locator("h1")).to_have_text("This item is unavailable.")
        expect(page.locator(".us-root")).to_have_count(0)
        assert not calls
