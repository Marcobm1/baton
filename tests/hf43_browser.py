"""Run the owner's actual isolated login, review panel, client choice and rollback."""

from contextlib import closing
from urllib.parse import urlsplit

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import capture, released  # noqa: F401
from hf42_browser import review_states
from hf43_owner import owner_app
from hf43_run import local_site, open_review
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


@pytest.mark.parametrize("width,theme", [(w, t) for w in (390, 1440) for t in ("dark", "light")])
def test_review_and_return_without_losing_the_tab(chromium, tmp_path, released, width, theme):  # noqa: F811
    app, preview = owner_app(tmp_path, *released)
    browser, expect = chromium
    ctx = app.state.ctx
    phone = width == 390
    with local_site(app) as base, closing(browser.new_context(
        viewport={"width": width, "height": 844 if phone else 900}, color_scheme=theme,
        is_mobile=phone, has_touch=phone, locale="es-ES", service_workers="block", reduced_motion="reduce",
    )) as context:
        errors, writes = [], []

        def observe(request):
            if not request.url.startswith(base + "/"):
                errors.append("Unexpected origin")
            if request.method != "GET":
                writes.append(urlsplit(request.url).path)
            if "Only in my notes" in request.url + (request.post_data or ""):
                errors.append("Review leaked")

        context.on("request", observe)
        context.on("weberror", lambda error: errors.append(str(error.error)))
        # Do not change the system clipboard. Exercise the manual copy fallback.
        context.add_init_script("Object.defineProperty(navigator,'clipboard',{value:undefined})")
        panel = open_review(context, base, ctx)
        expect(panel.locator("[data-state]")).to_have_text(ctx.t["owner_off"])
        assert preview.active is None
        panel.evaluate("document.fonts.ready")
        capture(panel, "review", theme)
        panel.locator("#thread").select_option("pilot-b")
        expect(panel.locator("#classic")).to_have_attribute("href", "/chat?thread=pilot-b")
        with context.expect_page() as before:
            panel.locator("#classic").press("Enter")
        classic = before.value
        expect(classic.locator("[data-chat-title]")).to_contain_text("Release notes")
        expect(classic.locator('a[href^="/pilot/"]')).to_have_count(0)
        expect(classic.locator("[data-log] .msg-assistant").last).to_contain_text("Readers can switch")
        capture(classic, "before", theme)
        classic.close()
        panel.locator("#thread").press("Tab")
        expect(panel.locator("button.primary")).to_be_focused()
        with context.expect_page() as opened:
            panel.keyboard.press("Enter")
        pilot = opened.value
        expect(pilot.locator(".timeline")).to_contain_text("Readers can switch")
        assert pilot.evaluate("!window.opener")
        assert preview.active is not None
        pilot.locator("[data-diagram] img").evaluate("async img => await img.decode()")
        capture(pilot, "after", theme)
        pilot.locator("[data-classic-chat]").press("Enter")
        expect(pilot.locator("[data-chat-title]")).to_contain_text("Release notes")
        assert "thread=pilot-b" in pilot.url
        pilot.go_back()
        expect(pilot.locator(".timeline")).to_contain_text("Readers can switch")
        fill_draft(composer(pilot), "Unsent draft")

        panel.bring_to_front()
        expect(panel.locator("[data-state]")).to_have_text(ctx.t["owner_active"])
        panel.locator("input[type=checkbox]").last.check()
        panel.locator("#notes").fill("Only in my notes")
        panel.locator("#decision").select_option(index=1)
        panel.locator("#copy").press("Enter")
        expect(panel.locator("#manual")).to_be_visible()
        report = panel.locator("#manual").input_value()
        assert "Only in my notes" in report and "[x]" in report and ctx.t["owner_issues"] in report
        assert ctx.csrf_token not in report and ctx.access_key not in report
        panel.locator("summary").press("Enter")
        panel.locator("#stop button").press("Enter")
        expect(panel.locator("[data-state]")).to_have_text(ctx.t["owner_off"])
        assert preview.active is None
        expect(panel.locator("#notes")).to_have_value("Only in my notes")
        pilot.bring_to_front()
        expect_draft(composer(pilot), "Unsent draft")
        old_link = context.new_page()
        old_link.goto(base + "/pilot/?thread=pilot-b")
        expect(old_link.locator("[data-chat-title]")).to_contain_text("Release notes")
        assert urlsplit(old_link.url).path == "/chat"
        assert set(writes) <= {"/review/start", "/review/stop", "/api/workspace/marks"}
        assert writes.count("/review/start") == writes.count("/review/stop") == 1
        assert not errors


@pytest.mark.parametrize("width,theme", [(w, t) for w in (390, 1440) for t in ("dark", "light")])
def test_owner_can_open_the_four_review_views(chromium, tmp_path, released, width, theme):  # noqa: F811
    app, preview = owner_app(tmp_path, *released)
    browser, expect = chromium
    ctx = app.state.ctx
    with local_site(app) as base, closing(browser.new_context(
        viewport={"width": width, "height": 844 if width == 390 else 900}, color_scheme=theme,
        is_mobile=width == 390, has_touch=width == 390, locale="es-ES",
        service_workers="block", reduced_motion="reduce",
    )) as context:
        panel = open_review(context, base, ctx)
        with context.expect_page() as opened:
            panel.locator("button.primary").click()
        pilot = opened.value
        expect(pilot.locator(".timeline")).to_contain_text("All 160 maps passed")
        review_states(pilot, base, ctx.t, expect, width, theme, "owner")
        assert preview.active is not None
