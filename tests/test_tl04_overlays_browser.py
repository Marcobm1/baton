"""TL-04 in a real browser: overlays that move, and dialogs as sheets on a phone.

With motion allowed a <dialog> fades and scales in (a transition on opacity and
transform), is still drawn while it fades out, and on a 390 px phone sits at the bottom,
full width. The "Later" menu fades (it does not move) and the phone "More" sheet slides up.
Under reduced motion nothing moves. On a desktop Ctrl+K stays a centred card. Runs in
CI's browser job; skipped where Playwright's Chromium is missing."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)

BASE = "http://testserver"

OPEN = """() => {
  const d = document.getElementById("workspace-jump");
  d.showModal();
  return d.getAnimations().map((a) => a.transitionProperty).sort();
}"""
CLOSE = """() => {
  const d = document.getElementById("workspace-jump");
  d.close();
  return getComputedStyle(d).display;
}"""
MENU = """() => {
  const m = document.getElementById("snooze-menu");
  m.hidden = false;
  const opening = m.getAnimations().map((a) => a.transitionProperty).sort();
  m.hidden = true;
  return {opening, closing: getComputedStyle(m).display, taps: getComputedStyle(m).pointerEvents};
}"""
MORE = """() => {
  const more = document.querySelector("[data-tab-more]");
  more.open = true;
  return more.querySelector(".tab-more-sheet").getAnimations().map((a) => a.animationName);
}"""


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False))
    return serve_from(TestClient(app))


def _page(browser, served, width: int, motion: str):
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 844}, is_mobile=phone, has_touch=phone,
                                  reduced_motion=motion)
    context.add_init_script("window.EventSource = undefined")
    context.route(f"{BASE}/**", served)
    page = context.new_page()
    assert page.goto(BASE + "/tasks").ok
    return context, page


def test_a_dialog_moves_in_and_out_and_is_a_sheet_on_a_phone(chromium, served):  # noqa: F811
    browser, expect = chromium
    context, page = _page(browser, served, 390, "no-preference")
    try:
        moving = page.evaluate(OPEN)
        assert {"opacity", "transform"} <= set(moving), moving
        dialog = page.locator("#workspace-jump")
        expect(dialog).to_have_css("opacity", "1")
        box = dialog.bounding_box()
        assert box["x"] == 0 and box["width"] == 390, box
        assert abs(box["y"] + box["height"] - 844) < 1, box
        # Square at the bottom, round at the top (its id rule must not win back the card shape).
        expect(dialog).to_have_css("border-bottom-left-radius", "0px")
        assert dialog.evaluate("d => getComputedStyle(d).borderTopLeftRadius") != "0px"
        # Still drawn while it fades out, then gone.
        assert page.evaluate(CLOSE) != "none"
        expect(dialog).to_have_css("display", "none")

        menu = page.evaluate(MENU)
        assert menu["opening"] == ["opacity"], menu   # a fade only: the choices stay put under a finger
        assert menu["closing"] != "none" and menu["taps"] == "none", menu
        expect(page.locator("#snooze-menu")).to_have_css("display", "none")

        assert page.evaluate(MORE) == ["huo-sheet-up"]
    finally:
        context.close()


def test_nothing_moves_under_reduced_motion(chromium, served):  # noqa: F811
    browser, _ = chromium
    context, page = _page(browser, served, 390, "reduce")
    try:
        assert page.evaluate(OPEN) == []
        assert page.evaluate(CLOSE) == "none"
        menu = page.evaluate(MENU)
        assert menu["opening"] == [] and menu["closing"] == "none", menu
        assert page.evaluate(MORE) == []
    finally:
        context.close()


def test_ctrl_k_stays_a_centred_card_on_a_desktop(chromium, served):  # noqa: F811
    browser, expect = chromium
    context, page = _page(browser, served, 1280, "reduce")
    try:
        page.evaluate(OPEN)
        box = page.locator("#workspace-jump").bounding_box()
        assert box["width"] < 600 and abs(box["x"] + box["width"] / 2 - 640) < 1, box
        assert box["y"] + box["height"] < 844 - 100, box
    finally:
        context.close()
