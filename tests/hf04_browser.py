"""Cross-repository acceptance run. Pass a reviewed pilot build via HF04_DIST.

Keep this explicit. Huo's normal CI and self-update never build or execute another checkout.
"""

from contextlib import closing
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hf04_export import pilot_strings
from hf04_server import pilot_server
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


@pytest.fixture
def origin(tmp_path):
    dist = Path(os.environ["HF04_DIST"]).resolve(strict=True)
    catalogue = json.loads((dist.parent / "src/catalogue.json").read_text(encoding="utf-8"))
    assert catalogue == pilot_strings()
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
    allowed = {"/", "/assets/client.js", "/assets/client.css", "/assets/huo.svg",
               "/api/chat-threads", "/api/chat-threads/pilot-a", "/api/chat-threads/pilot-b",
               "/api/chat-threads/pilot-empty"}

    def isolate(route):
        req = route.request
        path = urlsplit(req.url).path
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
        page.goto(origin)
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
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if folder := os.environ.get("HF04_OUTPUT"):
                output = Path(folder)
                output.mkdir(exist_ok=True, parents=True)
                page.screenshot(path=output / f"{width}-{theme}-{name}.png", animations="disabled")

        expect(articles).to_have_count(48)
        expect(articles.last).to_be_in_viewport()
        expect(field).to_be_in_viewport(ratio=1)
        expect(page.locator('[data-slot="composer-shell"]')).to_be_visible()
        expect(page.locator("header [data-slot=button]").first).to_be_visible()
        assert page.evaluate("document.documentElement.classList.contains('dark')") == (theme == "dark")
        assert page.locator("form").count() == 0
        # Hidden controls must not leave a blank row below each message.
        assert articles.last.evaluate("""article => {
            const text = article.querySelector(".body").getBoundingClientRect();
            const tool = article.querySelector(".copy").getBoundingClientRect();
            return tool.top < text.bottom && tool.bottom > text.top && tool.left >= text.right;
        }""")
        capture("chat")
        page.get_by_role("button", name="Detalles").press("Enter")
        expect(page.locator("aside")).to_contain_text("Atlas")
        capture("details")
        if phone:
            page.keyboard.press("Escape")
        else:
            page.get_by_role("button", name="Detalles").press("Enter")
        expect(page.locator("aside")).to_be_hidden()

        field.fill("Keep A")
        field.press("Enter")
        field.press_sequentially("line two")
        field.evaluate("e => e.setSelectionRange(1,4)")
        marker = timeline.evaluate("e => e.scrollTop = 323")
        assert timeline.evaluate("e => e.scrollTop") == marker
        select("pilot-b")
        expect(articles).to_have_count(2)
        expect(field).to_have_value("")
        field.fill("Keep B")
        select("pilot-a")
        expect(articles).to_have_count(48)
        expect(field).to_have_value("Keep A\nline two")
        assert timeline.evaluate("e => e.scrollTop") == marker
        assert field.evaluate("e => [e.selectionStart,e.selectionEnd]") == [1, 4]
        select("pilot-empty")
        expect(timeline).to_contain_text("Aún no hay mensajes")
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
        search.fill("layout")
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


def test_standalone_has_no_network_or_storage(chromium):  # noqa: F811
    browser, expect = chromium
    sample = Path(os.environ["HF04_DIST"]).resolve(strict=True) / "Huo.html"
    with closing(browser.new_context(offline=True, locale="en-US", service_workers="block")) as context:
        page = context.new_page()
        forbidden = []
        page.on("pageerror", lambda error: forbidden.append(str(error)))
        page.on("request", lambda r: forbidden.append(r.url) if r.url != sample.as_uri() else None)
        page.goto(sample.as_uri())
        expect(page.get_by_role("textbox", name="Draft a message")).to_be_visible()
        expect(page.locator("article")).to_have_count(16)
        page.locator("textarea").fill("Offline")
        page.locator('[data-sidebar-row="pilot-b"]').press("Enter")
        expect(page.locator("article")).to_have_count(2)
        page.locator('[data-sidebar-row="pilot-a"]').press("Enter")
        expect(page.locator("textarea")).to_have_value("Offline")
        page.reload()
        expect(page.locator("textarea")).to_have_value("")
        assert not forbidden, forbidden
