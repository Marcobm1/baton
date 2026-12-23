"""Opt-in no-JavaScript check of the notification settings on /machines (GN-117)."""

import os
from pathlib import Path

import pytest

import test_chat_browser as visual
from baton import web
from baton.config import Settings
from test_queue_edits_browser import _serve

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium
EXAMPLE = Path(__file__).resolve().parent.parent / "docs" / "learning-example"


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [360, 1280])
def test_notification_preferences_without_scripts(chromium, tmp_path, monkeypatch, width, theme, lang):
    app = web.create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False, learning_dir=str(EXAMPLE),
                                  telegram_bot_token="dummy-token", telegram_chat_id="1"))
    monkeypatch.setattr(app.state.ctx.machines, "list_machines", lambda: [])
    browser, expect = chromium
    server, worker, sock = _serve(app)
    mobile = width == 360
    context = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=theme,
                                  is_mobile=mobile, has_touch=mobile, java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/settings#notify")
        card = page.locator("#notify")
        card.locator("summary").click()
        form = card.locator("form.ntf-preferences:not(.ntf-mute)")
        mode = form.locator("#ntf-task-mode")
        expect(mode.locator("option")).to_have_text(
            ["Todos", "Solo fallos", "Desactivados"] if lang == "es" else ["All", "Failures only", "Off"],
        )
        expect(mode).to_have_value("all")
        expect(form.locator('[name="quiet_zone"]')).to_have_value("Europe/Madrid")
        mode.select_option("failures")
        form.locator('[name="quiet_enabled"]').check()
        form.locator('[name="quiet_start"]').fill("22:30")
        form.locator('[name="muted_repos"]').fill("example/repo")
        expect(form.locator('[name="learn"]')).to_be_checked()          # LE-19
        form.locator('[name="learn_at"]').fill("20:15")
        form.locator('button[type="submit"]').click()
        expect(card.locator('[role="status"]')).to_contain_text(
            "Preferencias de avisos guardadas." if lang == "es" else "Notification preferences saved.",
        )
        expect(mode).to_have_value("failures")
        expect(form.locator('[name="quiet_start"]')).to_have_value("22:30")
        expect(form.locator('[name="quiet_enabled"]')).to_be_checked()
        expect(form.locator('[name="learn_at"]')).to_have_value("20:15")
        expect(form.locator('[name="muted_repos"]')).to_have_value("example/repo")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert form.evaluate("form => form.scrollWidth <= form.clientWidth")
        if mobile:
            for control in form.locator(".ntf-field :is(input, select, textarea), .ntf-check, button").all():
                assert control.bounding_box()["height"] >= 44
        if lang == "es":
            visual.ARTIFACTS.mkdir(exist_ok=True)
            # Keep fixed navigation out of the card capture.
            card.screenshot(path=visual.ARTIFACTS / f"notifications-{width}-{theme}.png",
                            style=".mobile-top, .tab-bar { visibility: hidden; }")
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
