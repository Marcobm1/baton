"""HF-34. Separate schedule views and a fixed clock shared by the demo and loopback."""

from contextlib import closing
import json
import os
from pathlib import Path

import pytest

from hf14_workspace_browser import _choose
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf33_browser import button, options, portable
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


def fits(page, name):
    overflow = page.evaluate("""() => [...document.querySelectorAll(
        'html,.sc-root,.sc-layout,.sc-entries li,.sc-feed li,.sc-top,.sc-line,.sc-fields,'+
        '.sc-editor,.sc-editor label,.sc-model,.sc-controls,.sc-description,.sc-feed'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>[el.className,el.scrollWidth,el.clientWidth])""")
    assert not overflow
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"automations-{name}.png", animations="disabled")


def when(page, local):
    date, time = local.split("T")
    page.locator("input[type=date]").fill(date)
    page.locator("input[type=time]").fill(time)


def edit(page, name, detail):
    page.locator("#sc-name").fill(name)
    page.locator(".sc-editor input").nth(1).fill(detail)


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_separate_pages_share_the_clock_and_keep_local_times(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        posts = []
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        portable(page, "recurring")
        expect(page.locator(".sc-entries")).to_contain_text("Atlas")
        expect(page.locator(".sc-entries")).not_to_contain_text("Release")
        fits(page, f"{width}-{theme}-task")
        if width == 390:
            button(page, "Nueva programación").tap()
            expect(page.locator("#sc-name")).to_be_focused()
        edit(page, "Diseño", "<b>Revisar el foco</b>")
        for invalid in ("2026-03-29T02:30", "2026-10-25T02:30", "2026-03-28T09:00"):
            when(page, invalid)
            expect(button(page, "Programar")).to_be_disabled()
            expect(page.locator("#sc-preview")).to_contain_text("hora local")
        when(page, "2026-03-28T09:30")
        expect(page.locator("#sc-preview")).to_contain_text("08:30 UTC")
        fits(page, f"{width}-{theme}-editor")
        button(page, "Programar").press("Enter")
        expect(page.locator("#sc-list")).to_be_focused()
        expect(page.locator(".sc-entries li")).to_have_count(2)
        expect(page.locator(".sc-entries b")).to_have_count(0)
        button(page, "Avanzar una hora").press("Enter")
        expect(page.locator('[data-outcome="missed"]')).to_contain_text("Diseño")
        expect(page.locator('[data-outcome="done"]')).to_contain_text("Atlas")
        expect(page.locator(".sc-entries")).to_contain_text("10:00")
        fits(page, f"{width}-{theme}-late")
        portable(page, "reminders")
        expect(page.locator(".sc-entries li")).to_have_count(1)
        expect(page.locator(".sc-feed")).to_contain_text("Demo")
        button(page, "Cancelar programación").click()
        button(page, "Mantener").press("Enter")
        button(page, "Cancelar programación").click()
        button(page, "Confirmar cancelación").press("Enter")
        expect(page.locator('[data-outcome="cancelled"]')).to_contain_text("Demo")
        button(page, "Avanzar 24 horas").click()
        expect(page.locator(".sc-feed li")).to_have_count(2)
        expect(button(page, "Ejecutar ahora")).to_have_count(0)
        fits(page, f"{width}-{theme}-cancelled")
        if width == 390:
            button(page, "Ver conversaciones").tap()
            page.locator(".places-trigger").tap()
            page.get_by_role("menuitem", name="Flujos de trabajo").tap()
        else:
            portable(page, "workflows")
        expect(page.locator(".sc-hook")).to_contain_text("Fallida")
        fits(page, f"{width}-{theme}-workflow")
        button(page, "Reintentar").press("Enter")
        expect(page.locator(".sc-hook")).to_contain_text("Resuelto")
        expect(page.locator('[data-run="r1"]')).to_contain_text("Reintentada")
        expect(button(page, "Reintentar")).to_have_count(0)
        first = page.locator("[data-run]").first
        first.locator("summary").click()
        expect(first).to_contain_text("Inspeccionar cambios")
        first.press("j")
        expect(page.locator("[data-run]").nth(1)).to_be_focused()
        page.keyboard.press("k")
        expect(first).to_be_focused()
        fits(page, f"{width}-{theme}-recovered")
        assert posts == []


@pytest.mark.parametrize("width", [320, 820, 1920])
def test_schedule_large_text_and_picker(chromium, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, "dark", "en-US"))) as context:
        page = context.new_page()
        portable(page, "recurring")
        if width == 320:
            _choose(page, expect, "Scheduled tasks", "local", "ember:7b", "Ember 7B")
        else:
            _choose(page, expect, "Scheduled tasks", "opencode", "opencode-go/orbit", "Orbit")
        page.evaluate("document.documentElement.style.fontSize='21px'")
        page.emulate_media(forced_colors="active")
        edit(page, "m" * 60, "w" * 240)
        button(page, "Schedule").click()
        row = page.locator(".sc-entries li").first
        expect(row).to_contain_text("ember:7b" if width == 320 else "opencode-go/orbit")
        button(row, "Run now").click()
        expect(page.locator(".sc-feed")).to_contain_text("m" * 60)
        button(row, "Cancel schedule").click()
        fits(page, f"{width}-xl")


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, automations=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def test_rehearsal_refresh_retry_and_duplicate_prevention(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        a, b = context.new_page(), context.new_page()
        signed_in(a, base, ctx)
        posts = []

        def track(req):
            if req.method == "POST" and req.url.startswith(base + "/pilot/api/"):
                posts.append((req.url, req.post_data_json["action"]))

        context.on("request", track)
        a.goto(base + "/pilot/#workflows")
        b.goto(base + "/pilot/#workflows")
        edit(b, "Other tab", "Draft")
        button(a, "Retry").click()
        expect(b.locator(".sc-hook")).to_contain_text("Recovered")
        expect(b.locator("#sc-name")).to_have_value("Other tab")
        expect(button(b, "Retry")).to_have_count(0)
        a.locator(".sc-editor select").first.select_option("checks")
        edit(a, "Night", "Check the layout")
        when(a, "2026-03-28T09:30")
        button(a, "Schedule").click()
        expect(b.locator(".sc-entries")).to_contain_text("Night")
        button(b, "Advance one hour").click()
        expect(a.locator('[data-outcome="missed"]')).to_contain_text("Night")
        button(a, "Advance 24 hours").click()
        expect(b.locator(".sc-clock time")).to_have_attribute("datetime", "2026-03-29T09:00Z")
        a.reload()
        expect(a.locator("[data-run]")).to_have_count(6)
        expect(a.locator(".sc-hook")).to_contain_text("Recovered")
        assert all(url == base + "/pilot/api/automations" for url, _ in posts)
        assert [action for _, action in posts if action != "read"] == ["retry", "create", "advance", "advance"]


def test_chat_reminder_and_stale_write_preserve_the_draft(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        writes = []

        def intercept(route):
            data = route.request.post_data_json
            if data["action"] == "create":
                writes.append(data["plan"])
                if len(writes) == 1:
                    return route.continue_(post_data=json.dumps({**data, "revision": 1}))
            return route.continue_()

        page.route("**/pilot/api/automations", intercept)
        button(page, "Details").click()
        button(page, "Chat reminders").click()
        expect(page).to_have_url(base + "/pilot/#reminders")
        edit(page, "Tomorrow", "Review the report")
        button(page, "Open demo chat").click()
        expect(page).to_have_url(base + "/pilot/?thread=pilot-a#chat/pilot-a")
        page.go_back()
        expect(page.locator("#sc-name")).to_have_value("Tomorrow")
        button(page, "Schedule").click()
        expect(page.locator(".sc-alert")).to_contain_text("changed")
        expect(button(page, "Schedule")).to_be_disabled()
        button(page, "Retry").click()
        expect(page.locator("#sc-name")).to_have_value("Tomorrow")
        assert len(writes) == 1
        button(page, "Schedule").click()
        expect(page.locator(".sc-entries li")).to_have_count(2)
        assert writes[0] == writes[1]
        assert writes[0]["target"] == "chat" and writes[0]["cadence"] == "once"
