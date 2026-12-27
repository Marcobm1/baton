"""UX-05: keyboard, touch and available width across Huo's work areas."""

from contextlib import closing
import time

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401
from test_chat_layout_browser import pytestmark  # noqa: F401
from test_hx73_usage import Logs, said
from test_hx79_scheduled import chat
from test_hx127_inbox import fill
from test_learn_pages import EXAMPLE, PART1
from test_paper_night_browser import BASE


@pytest.fixture
def daily(tmp_path, monkeypatch):
    async def nothing(self, *args, **kwargs):
        return [], []

    monkeypatch.setattr(github.Hub, "load", nothing)
    for name in ("find_agy", "find_claude", "find_codex", "find_opencode"):
        monkeypatch.setattr(web, name, lambda: None)
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  chat_scratch=str(tmp_path / "scratch"), learning_dir=str(EXAMPLE)))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    ids = fill(ctx)
    ctx.recurring.save(chat(title="Resumen semanal", details="¿Qué sigue?", thread_id=ids["answer"]))
    logs = Logs(tmp_path)
    logs.claude().write_text(said("row", input=1000, output=500), encoding="utf-8")
    logs.read()
    ctx.usage_at = time.time()
    with TestClient(app) as client:
        yield serve_from(client)


def _open(browser, daily, width, *, large=False):
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 844}, is_mobile=phone, has_touch=phone,
                                  color_scheme="light", service_workers="block", reduced_motion="reduce")
    context.add_init_script("window.EventSource = undefined")
    if large:
        context.add_init_script("""if (window.top === window) {
            localStorage.setItem("baton-type", JSON.stringify({ui:"xl"}));
            localStorage.setItem("huo-side-width","460");
        }""")
    context.route(BASE + "/**", daily)
    return context


PAGES = {
    "setup": ("/chat?agent=gemini", ".chat-setup"),
    "inbox": ("/inbox", ".ib-list"),
    "scheduled": ("/tasks/recurring", ".recurring-row"),
    "plan": ("/tasks/recurring?new=1#recurring-form", "#recurring-form"),
    "workflow": ("/tasks/workflows", ".fl-examples button"),
    "helpers": ("/helpers", ".hp-box .fl-list a"),
    "settings": ("/settings#s-look", "#s-look"),
    "settings-nav": ("/settings", ".st-nav"),
    "usage": ("/quotas#usage", "#usage"),
    "reader": (PART1, ".learn-read-text"),
    "search": ("/inbox", "#workspace-jump"),
}

# Target the visible control (e.g. the switch, not its small drawing or a hidden native checkbox).
CONTROLS = {
    "setup": ".chat-setup .btn, .chat-setup select, .agent-wrong .agent-icon",
    "inbox": ".ib-icon, .ib-row",
    "scheduled": ".rt-more > summary, .rt-switch, .rt-chat, .page-tabs a",
    "plan": ".rt-form input[name=title], .rt-form select, .rt-choice span, .recurring-days label",
    "workflow": ".fl-examples button, .page-tabs a, .fl-parent",
    "helpers": ".hp-box .fl-list a, .hp-home .hp-acts .btn, [data-new-aide]",
    "settings": ".st-choice button, [data-st-back]",
    "settings-nav": "[data-st-to], [data-st-search]",
    "usage": ".us-seg a, .us-pick summary",
    "reader": ".learn-aa-button, .learn-search-button, .learn-step-end a",
    "search": ".jump-head button, #jump-list [role=option]",
}


def _visit(page, name):
    url, key = PAGES[name]
    assert page.goto(BASE + url).ok
    if name == "search":
        page.keyboard.press("Control+k")
    page.locator(key).first.wait_for(timeout=5000)
    page.evaluate("document.fonts.ready")


@pytest.mark.parametrize("width", (390, 1440, 960, 320, 820))
def test_pane_and_controls(chromium, daily, width):  # noqa: F811
    browser, _ = chromium
    large = width in (960, 320)
    with closing(_open(browser, daily, width, large=large)) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        for name, selector in CONTROLS.items():
            _visit(page, name)
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), name
            controls = page.locator(f":is({selector}):visible")
            assert controls.count(), name
            bad = controls.evaluate_all("""items => items.filter(e => {
                const b = e.getBoundingClientRect();
                return b.right > innerWidth + 1 || b.left < -1 ||
                    (innerWidth < 900 && (b.width < 43.9 || b.height < 43.9));
            }).map(e => [e.tagName, e.className, e.offsetWidth, e.offsetHeight])""")
            assert not bad, (name, bad)
            if name == "plan" and width < 900:
                assert page.locator("#rt-form-title").bounding_box()["y"] >= page.locator(".mobile-top").bounding_box()["height"]
            if name == "reader":
                assert page.locator(".learn-part").bounding_box()["width"] <= 700
            if name == "helpers" and width == 960:
                assert page.locator(".hp-home").bounding_box()["width"] >= 350
            if name == "inbox":
                assert page.locator(".ib-row:visible").evaluate_all("""rows => rows.every((r,i) =>
                    !i || rows[i-1].getBoundingClientRect().bottom <= r.getBoundingClientRect().top + 1)""")
            if width in (390, 1440) or width == 960 and name in ("helpers", "settings", "plan"):
                for theme in ("light", "dark"):
                    page.emulate_media(color_scheme=theme)
                    page.screenshot(path=ARTIFACTS / "ux05" / f"{name}-{width}-{theme}.png", animations="disabled")
            assert not errors, name


def test_settings_responds_to_history(chromium, daily):  # noqa: F811
    browser, expect = chromium
    with closing(_open(browser, daily, 1280, large=True)) as context:
        page = context.new_page()
        _visit(page, "settings")
        nav = page.locator(".st-nav")
        expect(nav).to_be_hidden()
        page.evaluate("document.documentElement.style.setProperty('--side-width','220px')")
        expect(nav).to_be_visible()
        expect(page.locator("#s-look")).to_be_visible()


def test_escape_and_errors(chromium, daily):  # noqa: F811
    browser, expect = chromium
    with closing(_open(browser, daily, 390)) as context:
        page = context.new_page()
        for name, trigger, panel in (
            ("settings-nav", "[data-st-to=look]", "#s-look"),
            ("helpers", ".hp-box .fl-list a", ".hp-home"),
            ("scheduled", ".rt-more > summary", ".rt-more[open]"),
            ("usage", "[data-us-pick=agent] summary", ".us-pick[open]"),
            ("reader", ".learn-aa-button", "#learn-aa-panel"),
        ):
            _visit(page, name)
            button = page.locator(trigger).first
            button.focus()
            page.keyboard.press("Enter")
            expect(page.locator(panel)).to_be_visible()
            if name == "scheduled":
                page.keyboard.press("ArrowDown")
            page.keyboard.press("Escape")
            expect(page.locator(panel)).to_be_hidden()
            expect(button).to_be_focused()

        _visit(page, "settings-nav")
        page.locator("[data-st-search]").fill("color")
        hit = page.locator("[data-st-found] a").first
        hit.press("Enter")
        expect(page.locator(".st-panel.is-now .is-found")).to_be_visible()
        page.keyboard.press("Escape")
        expect(hit).to_be_focused()

        _visit(page, "usage")
        page.route("**/quotas?*", lambda r: r.fulfill(status=503))
        page.locator(".us-seg a:not([aria-current])").first.click()
        expect(page.get_by_role("alert").filter(has_text=page.locator("#usage").get_attribute("data-load-failed"))).to_be_visible()
        expect(page.locator(".us-big")).to_be_visible()
        page.locator("[data-us-pick=agent] summary").click()
        box = page.locator("[data-us-pick=agent] input[type=checkbox]").first
        with page.expect_response("**/quotas?*"):
            box.click()
        expect(box).not_to_be_checked()


@pytest.mark.parametrize("width", (390, 820))
@pytest.mark.parametrize(("name", "trigger", "dialog"), (
    ("inbox", "[data-jump]", "#workspace-jump"),
    ("reader", "[data-learn-search-open]", "#learn-search"),
))
def test_keyboard_overlay(chromium, daily, name, trigger, dialog, width):  # noqa: F811
    browser, expect = chromium
    with closing(_open(browser, daily, width)) as context:
        page = context.new_page()
        _visit(page, name)
        button = page.locator(trigger + ":visible").first
        button.press("Enter")
        sheet = page.locator(dialog)
        expect(sheet.locator("input")).to_be_focused()
        page.evaluate("""() => {
            const v = visualViewport;
            Object.defineProperties(v, {height:{configurable:true,value:360}, offsetTop:{configurable:true,value:12}});
            v.dispatchEvent(new Event('resize'));
        }""")
        box = sheet.bounding_box()
        assert 11 <= box["y"] and box["y"] + box["height"] <= 373
        if name == "inbox":
            page.route("**/api/workspace-search?*", lambda r: r.fulfill(status=503))
            sheet.locator("input").fill("missing")
            expect(sheet.locator("[role=status].is-bad")).to_be_visible()
        page.keyboard.press("Escape")
        expect(sheet).to_be_hidden()
        expect(button).to_be_focused()
