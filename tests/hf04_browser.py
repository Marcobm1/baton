"""Cross-repository acceptance run. Pass a reviewed pilot build via HF04_DIST.

Keep this explicit. Huo's normal CI and self-update never build or execute another checkout.
"""

from contextlib import closing
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hf04_export import palette_css, pilot_strings
from hf04_server import pilot_server
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


@pytest.fixture
def origin(tmp_path):
    dist = Path(os.environ["HF04_DIST"]).resolve(strict=True)
    catalogue = json.loads((dist.parent / "src/catalogue.json").read_text(encoding="utf-8"))
    assert catalogue == pilot_strings()
    assert (dist.parent / "src/looks.css").read_text(encoding="utf-8") == palette_css()
    assert (dist / "assets/huo.svg").read_text(encoding="utf-8") == Path("baton/static/huo-icon.svg").read_text(encoding="utf-8")
    with pilot_server(tmp_path, dist) as base:
        yield base


@pytest.mark.parametrize("width,height", [(390, 844), (1440, 900), (1920, 1032)])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_switch_read_only(origin, chromium, width, height, theme):  # noqa: F811
    browser, expect = chromium
    phone = width == 390
    actions, errors = [], []
    missing = False
    allowed = {"/", "/assets/appearance.js", "/assets/client.js", "/assets/client.css", "/assets/huo.svg", "/assets/diagram.html",
               "/api/chat-threads", "/api/chat-threads/pilot-a", "/api/chat-threads/pilot-b",
               "/api/chat-threads/pilot-empty", "/api/chat-threads?q=navigation", "/api/pilot-details/pilot-a"}
    allowed.update(f"/api/chat-threads/pilot-{key}/card" for key in ("a", "b", "empty"))

    def isolate(route):
        req = route.request
        parsed = urlsplit(req.url)
        path = parsed.path + ("?" + parsed.query if parsed.query else "")
        if req.url != origin + path or req.method != "GET" or path not in allowed:
            errors.append((req.method, path))
            route.abort()
        elif missing and path.endswith("/pilot-b"):
            route.fulfill(status=404, json={"detail": "Unknown thread"})
        else:
            actions.append(path)
            route.continue_()

    with closing(browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme,
                                     locale="es-ES", is_mobile=phone, has_touch=phone, service_workers="block")) as context:
        context.route("**/*", isolate)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if "Content Security Policy" in msg.text else None)
        page.on("websocket", lambda socket: errors.append("unexpected websocket"))
        page.add_init_script("window.addEventListener('securitypolicyviolation', e => console.error('Content Security Policy', e.violatedDirective))")
        page.goto(origin+"#chat")
        timeline = page.locator(".timeline")
        field = page.get_by_role("textbox", name="Escribe un borrador")
        articles = page.locator("article")

        def select(thread):
            if phone:
                page.get_by_role("button", name="Ver conversaciones").tap()
            row = page.locator(f'[data-sidebar-row="{thread}"]')
            if phone:
                row.tap()
            else:
                row.press("Enter")

        def capture(name):
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            if folder := os.environ.get("HF04_OUTPUT"):
                output = Path(folder)
                output.mkdir(exist_ok=True, parents=True)
                page.screenshot(path=output / f"{width}-{theme}-{name}.png", animations="disabled")

        expect(page.locator(".conversation")).to_have_attribute("data-loaded-count", "48")
        newest = page.locator('article[data-message-id="1248"]')
        expect(newest).to_be_in_viewport()
        assert 0 < articles.count() < 48
        expect(field).to_be_in_viewport(ratio=1)
        expect(page.locator('[data-slot="composer-shell"]')).to_be_visible()
        expect(page.locator("header").get_by_role("button", name="Detalles", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.classList.contains('dark')") == (theme == "dark")
        assert page.locator("form").count() == 0
        # The reply footer now contains a timestamp and copy action. Both must fit
        # inside the message lane and above the composer.
        expect(newest.locator("time")).to_be_visible()
        assert newest.evaluate("""article => {
            const box = article.getBoundingClientRect();
            const tool = article.querySelector(".copy").getBoundingClientRect();
            return tool.left >= box.left && tool.right <= box.right &&
              tool.bottom <= document.querySelector(".dock").getBoundingClientRect().top;
        }""")
        capture("chat")
        page.get_by_role("button", name="Detalles", exact=True).press("Enter")
        expect(page.locator("aside")).to_contain_text("Atlas")
        capture("details")
        if phone:
            page.keyboard.press("Escape")
        else:
            page.get_by_role("button", name="Detalles", exact=True).press("Enter")
        expect(page.locator("aside")).to_be_hidden()

        field.fill("Keep A")
        field.press("Enter")
        field.press_sequentially("line two")
        field.evaluate("e => e.setSelectionRange(1,4)")
        timeline.evaluate("e => e.scrollTop = 323")
        expect(page.locator(".jump")).to_be_visible()
        expect(page.locator('article[data-message-id="1204"]')).to_be_in_viewport()
        marker = timeline.evaluate("e=>e.scrollTop")
        select("pilot-b")
        expect(articles).to_have_count(2)
        expect(field).to_have_value("")
        field.fill("Keep B")
        select("pilot-a")
        expect(page.locator(".conversation")).to_have_attribute("data-loaded-count", "48")
        expect(field).to_have_value("Keep A\nline two")
        page.wait_for_function("top => Math.abs(document.querySelector('.timeline').scrollTop - top) <= 1", arg=marker)
        assert field.evaluate("e => [e.selectionStart,e.selectionEnd]") == [1, 4]
        select("pilot-empty")
        expect(page.locator(".conversation")).to_contain_text("Aún no hay mensajes")
        expect(field).to_have_value("")
        missing = True
        select("pilot-b")
        expect(page.get_by_role("status")).to_contain_text("No se encontró la conversación.")
        assert field.count() == 0
        missing = False
        page.get_by_role("button", name="Reintentar").press("Enter")
        expect(field).to_have_value("Keep B")
        if phone:
            page.get_by_role("button", name="Ver conversaciones").tap()
        search = page.get_by_role("searchbox")
        search.fill("navigation")
        expect(page.locator("[data-sidebar-row]")).to_have_count(1)
        search.fill("")
        capture("history")
        page.get_by_role("button", name="English").click()
        expect(page.get_by_role("searchbox", name="Search conversations")).to_be_visible()
        if phone:
            page.keyboard.press("Escape")
        expect(page.locator("textarea")).to_have_value("Keep B")
        assert actions.count("/") == 1
        assert actions.count("/api/chat-threads") == 1
        assert page.evaluate("performance.getEntriesByType('navigation').length") == 1
        assert not errors, errors


def test_standalone_has_no_network_or_saved_drafts(chromium):  # noqa: F811
    browser, expect = chromium
    sample = Path(os.environ["HF04_DIST"]).resolve(strict=True) / "Huo.html"
    with closing(browser.new_context(offline=True, locale="en-US", service_workers="block")) as context:
        page = context.new_page()
        forbidden = []
        page.on("pageerror", lambda error: forbidden.append(str(error)))
        page.on("request", lambda r: forbidden.append(r.url) if r.url.split("#")[0] != sample.as_uri() else None)
        page.goto(sample.as_uri()+"#chat")
        expect(page.get_by_role("textbox", name="Draft a message")).to_be_visible()
        expect(page.locator(".conversation")).to_have_attribute("data-loaded-count", "16")
        expect(page.locator('article[data-message-id="1216"]')).to_be_in_viewport()
        providers = page.locator("[data-sidebar-row] [data-provider-mark]").evaluate_all(
            "icons => icons.filter(el=>el.getBoundingClientRect().width > 0).map(el=>el.dataset.providerMark)",
        )
        assert set(providers) == {"codex", "claude-code", "gemini", "opencode"}
        page.locator("textarea").fill("Offline")
        page.locator('[data-sidebar-row="pilot-b"]').press("Enter")
        expect(page.locator("article")).to_have_count(2)
        page.locator('[data-sidebar-row="pilot-a"]').press("Enter")
        expect(page.locator("textarea")).to_have_value("Offline")
        page.reload()
        expect(page.locator("textarea")).to_have_value("")
        assert not forbidden, forbidden


def _glass(page):
    return page.locator('[data-slot="composer-shell"]').evaluate(
        "e => getComputedStyle(e, '::before').backdropFilter",
    )


@pytest.mark.parametrize("width,height", [(390, 844), (1440, 900)])
def test_appearance_without_reflow(origin, chromium, width, height):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark",
                                     locale="es-ES", is_mobile=width == 390, has_touch=width == 390)) as context:
        page = context.new_page()
        page.goto(origin+"#chat")
        field = page.locator("textarea")
        field.fill("A saved position")
        page.evaluate("document.fonts.ready")
        assert page.evaluate("""() => [...document.fonts].some(f =>
            f.family.includes('Inter Variable') && f.status === 'loaded')""")
        root = page.locator("html")
        expect(root).to_have_attribute("data-look", "neutral")
        expect(page.locator("body")).to_have_css("background-color", "rgb(0, 0, 0)")
        assert _glass(page) == "blur(16px) saturate(1.08)"
        if width == 390:
            page.get_by_role("button", name="Ver conversaciones").tap()
        nav = page.locator("[data-app-sidebar]")
        expect(nav).to_have_css("background-color", "rgb(0, 0, 0)")
        shell = page.locator('[data-slot="composer-shell"]')
        if width == 1440:
            expect(nav).to_have_css("width", "256px")
            expect(shell).to_have_css("width", "736px")
            expect(page.locator("header")).to_have_css("height", "40px")
            expect(shell).to_have_css("height", "112px")
            expect(page.locator("[data-sidebar-row]").first).to_have_css("height", "78px")
            bounds = shell.bounding_box()
            assert bounds["y"] + bounds["height"] == height - 20
            lane = page.locator(".timeline").evaluate("e => e.clientWidth")
            assert bounds["x"] == 256 + (lane - 736) / 2
        trigger = page.get_by_role("button", name="Apariencia")
        trigger.press("Enter")
        settings = page.get_by_role("dialog", name="Apariencia")
        expect(settings).to_be_visible()
        # Compare settled geometry. The original dialog animates in before the palette changes.
        expect(settings).not_to_have_attribute("data-starting-style", "")
        settings.evaluate("async el => Promise.allSettled(el.getAnimations().map(a => a.finished))")
        before = [item.bounding_box() for item in (shell, field, nav, settings)]
        choice = settings.get_by_role("radio", name="Neutra")
        choice.focus()
        page.keyboard.press("ArrowRight")
        expect(root).to_have_attribute("data-look", "huo")
        for palette, name in (("huo", "Huo"), ("mono", "Mono"), ("mist", "Niebla"), ("plum", "Ciruela")):
            button = settings.get_by_role("radio", name=name, exact=True)
            button.tap() if width == 390 else button.click()
            expect(root).to_have_attribute("data-look", palette)
            assert [item.bounding_box() for item in (shell, field, nav, settings)] == before
        settings.get_by_role("radio", name="Claro").check()
        assert _glass(page) == "blur(12px) saturate(1.14)"
        settings.get_by_label("Paleta nocturna").select_option("mist")
        settings.get_by_role("radio", name="Sistema").check()
        expect(root).to_have_attribute("data-look", "mist")
        page.emulate_media(color_scheme="light")
        expect(root).to_have_attribute("data-look", "plum")
        settings.get_by_label("Interfaz").select_option("xl")
        settings.get_by_label("Texto del chat").select_option("xl")
        settings.get_by_label("Ancho del chat").select_option("l")
        settings.get_by_label("Fondos opacos").check()
        assert _glass(page) == "none"
        settings.get_by_label("Fondos opacos").uncheck()
        settings.get_by_label("Más contraste").check()
        assert _glass(page) == "none"
        assert settings.evaluate("d => d.scrollWidth <= d.clientWidth")
        page.keyboard.press("Escape")
        expect(settings).to_be_hidden()
        expect(trigger).to_be_focused()
        if width == 390:
            page.keyboard.press("Escape")
        expect(field).to_have_value("A saved position")
        expect(field).to_be_in_viewport(ratio=1)
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.reload()
        expect(field).to_have_value("")
        expect(root).to_have_attribute("data-ui", "xl")
        expect(root).to_have_attribute("data-look", "plum")
        assert page.locator("article").first.evaluate("n => parseFloat(getComputedStyle(n).fontSize)") > 20
        assert _glass(page) == "none"
        assert page.evaluate("Object.keys(localStorage)") == ["huo-client:appearance:v1"]
        assert "saved position" not in page.evaluate("JSON.stringify(localStorage)")


def test_device_choices_before_react(origin, chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(color_scheme="dark", locale="en-US")) as context:
        page = context.new_page()
        page.add_init_script("""localStorage.setItem('baton-theme','light');
            localStorage.setItem('baton-look','');
            localStorage.setItem('baton-look-dark','mono');
            localStorage.setItem('baton-type',JSON.stringify({ui:'l',font:'own',still:'yes',recall:'off'}));""")
        page.route("**/assets/client.js", lambda route: route.abort())
        page.goto(origin+"#chat")
        assert page.locator("textarea").count() == 0
        root = page.locator("html")
        expect(root).to_have_attribute("data-look", "huo")
        expect(root).to_have_attribute("data-ui", "l")
        expect(root).to_have_attribute("data-still", "yes")
        expect(page.locator("body")).to_have_css("background-color", "rgb(251, 248, 241)")
        previous = page.evaluate("JSON.stringify(localStorage)")
        page.unroute("**/assets/client.js")
        page.reload()
        expect(page.locator("textarea")).to_be_visible()
        assert page.evaluate("JSON.stringify(localStorage)") == previous
        page.emulate_media(contrast="more")
        assert _glass(page) == "none"
        page.emulate_media(contrast="no-preference", forced_colors="active")
        assert _glass(page) == "none"


def test_storage_unavailable(origin, chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US")) as context:
        page = context.new_page()
        page.add_init_script("""Object.defineProperty(window, 'localStorage', {
            get() { throw new DOMException('Denied', 'SecurityError') }
        })""")
        # Keep the conversation loading while the appearance dialog reports denied storage.
        pending = []
        detail = origin + "/api/chat-threads/pilot-a"
        page.route(detail, lambda route: pending.append(route))
        with page.expect_request(detail):
            page.goto(origin+"#chat")
        expect(page.locator("main").get_by_role("status")).to_have_text("Loading…")
        page.get_by_role("button", name="Appearance").click()
        settings = page.get_by_role("dialog", name="Appearance")
        expect(settings.get_by_role("status")).to_have_text("Changes apply to this tab only.")
        settings.get_by_role("radio", name="Mist").check()
        expect(page.locator("html")).to_have_attribute("data-look", "mist")
        page.keyboard.press("Escape")
        expect(settings).to_be_hidden()
        (route,) = pending
        route.continue_()
        expect(page.locator("textarea")).to_be_visible()
        expect(page.locator("html")).to_have_attribute("data-look", "mist")
