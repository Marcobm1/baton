"""Opt-in browser checks of the /settings worktree forms without JavaScript."""

import os

import pytest

import test_chat_browser as visual
from baton.config import Settings
from baton.web import create_app
from test_queue_edits_browser import _serve

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium


@pytest.mark.parametrize(("width", "theme", "lang"), [
    (360, "light", "es"), (360, "dark", "en"), (1280, "light", "en"), (1280, "dark", "es"),
])
def test_worktree_cleanup_card_without_scripts(chromium, tmp_path, monkeypatch, width, theme, lang):
    app = create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.machines, "list_machines", lambda: [])
    cleaned = False

    def clean():
        nonlocal cleaned
        cleaned = True
        return 2

    monkeypatch.setattr(ctx.worktree_cleanup, "preview", lambda days: (0, 0) if cleaned else (2, 1024 * 1024))
    monkeypatch.setattr(ctx.worktree_cleanup, "clean_now", clean)
    browser, expect = chromium
    server, worker, sock = _serve(app)
    mobile = width == 360
    context = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=theme,
                                  is_mobile=mobile, has_touch=mobile, java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/settings")
        card = page.locator("#worktrees")
        expect(card.get_by_role("heading")).to_have_text("Disco y worktrees" if lang == "es" else "Disk and worktrees")
        expect(card.locator(".worktree-preview strong")).to_have_text(
            "Se pueden eliminar 2 worktrees" if lang == "es" else "2 worktrees can be removed",
        )
        expect(card.locator(".worktree-preview")).to_contain_text("1.0 MiB")
        settings = page.locator("#worktrees-daily")                 # HX-48: a row of its own; without scripts it has its Save
        enabled = settings.get_by_role("switch")
        days = settings.get_by_role("spinbutton")
        expect(enabled).not_to_be_checked()
        expect(days).to_have_value("7")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert card.evaluate("card => card.scrollWidth <= card.clientWidth")
        if mobile:
            for control in [*settings.locator(".set-switch, input[type=number], button").all(), card.get_by_role("button")]:
                assert control.bounding_box()["height"] >= 44

        visual.ARTIFACTS.mkdir(exist_ok=True)
        card.screenshot(path=visual.ARTIFACTS / f"worktrees-{width}-{theme}.png",
                        style=".mobile-top, .tab-bar { visibility: hidden; }")
        enabled.check()
        days.fill("9")
        settings.get_by_role("button").click()
        expect(enabled).to_be_checked()
        expect(days).to_have_value("9")
        expect(card.get_by_role("status")).to_contain_text(
            "Ajustes de limpieza de worktrees guardados." if lang == "es" else "Worktree cleanup settings saved.",
        )
        button = card.get_by_role("button")
        button.click()
        expect(button).to_be_disabled()
        expect(card.get_by_role("status")).to_contain_text(
            "Worktrees eliminados: 2." if lang == "es" else "2 worktrees removed.",
        )
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()


@pytest.mark.parametrize("width", [360, 1280])
def test_a_switch_is_saved_when_it_is_pressed(chromium, tmp_path, width):
    """HX-48: with scripts there is no Save beside a switch, and the page comes back at its row."""
    app = create_app(Settings(data_dir=tmp_path, lang="en", self_update=False))
    browser, expect = chromium
    server, worker, sock = _serve(app)
    context = browser.new_context(viewport={"width": width, "height": 700}, is_mobile=width == 360, has_touch=width == 360)
    try:
        page = context.new_page()
        faults = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/settings#restart-continue")
        row = page.locator("#restart-continue")
        switch = row.get_by_role("switch", name="Go on with interrupted tasks and chats after a restart")
        expect(switch).to_be_checked()
        expect(row.locator("[data-save]")).to_be_hidden()
        switch.click()
        page.wait_for_url("**/settings?continue=saved#restart-continue")
        expect(switch).not_to_be_checked()
        expect(row.get_by_role("status")).to_be_visible()
        expect(row).to_be_in_viewport()
        # The days beside it are saved with it, and a number out of range is not.
        page.evaluate("location.hash = 'worktrees-daily'")          # HX-75: it is in another section
        days = page.get_by_role("spinbutton", name="Keep for (days)")
        days.fill("0")
        days.press("Tab")
        assert "cleanup=saved" not in page.url
        days.fill("9")
        days.press("Tab")
        page.wait_for_url("**/settings?cleanup=saved#worktrees")
        expect(days).to_have_value("9")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
