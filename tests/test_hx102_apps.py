"""HX-102: where the two apps are, and what the look at every page of that night found."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx95_update_browser import SHELL, WIDTHS, _look


@browser_only
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width,height", WIDTHS)
def test_the_two_apps_are_in_settings(chromium, huo, width, height, theme):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme, has_touch=width < 500, is_mobile=width < 500)
        page = context.new_page()
        page.goto(base + "/settings#apps")
        row = page.locator("#apps")
        expect(row).to_be_visible()
        for name, address in (("Windows", "/releases/tag/desktop"), ("Android", "/releases?q=android&expanded=true")):      # the second one has no release until his key
            link = row.get_by_role("link", name=name)
            expect(link).to_have_attribute("href", "https://github.com/Marcobm1/baton" + address)
            box = link.bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["height"] >= (44 if width < 500 else 24)
        _look(page, f"apps-{theme}-{width}")
        context.close()


@browser_only
def test_inside_an_app_only_the_other_is_offered(chromium, huo):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        page = browser.new_page()
        page.add_init_script(SHELL)
        page.goto(base + "/settings#apps")
        for shell, other in (("desktop", "android"), ("android", "desktop")):
            page.evaluate("shell => HuoShell.run({ data: JSON.stringify({ shell, version: '1', os: 'x', update: {} }) })", shell)
            expect(page.locator(f"[data-app-of={shell}]")).to_be_hidden()
            expect(page.locator(f"[data-app-of={other}]")).to_be_visible()
        page.close()


def test_an_address_with_nothing_is_told_in_his_language(tmp_path):
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, self_update=False, lang="es")))
    for path, said in (("/no-such-page", "Se borró o se movió, o la dirección no es correcta."), ("/learn", "La sección Aprender está apagada: falta BATON_LEARNING_DIR.")):
        r = client.get(path, headers={"accept": "text/html"})
        assert r.status_code == 404 and "<h1>Aquí no hay nada</h1>" in r.text and said in r.text and 'href="/">Proyectos</a>' in r.text
    r = client.post("/self-update", data={"csrf": "old"}, headers={"accept": "text/html"})
    assert r.status_code == 403 and "El permiso de esta página ha caducado; recárgala." in r.text and "No se ha podido hacer" in r.text
    assert client.get("/no-such-page").json() == {"detail": "Not Found"}                 # a program gets what it always got


@browser_only
def test_the_title_of_a_chat_with_nothing_under_it_is_in_line_with_its_buttons(chromium, tmp_path):  # noqa: F811
    browser, _ = chromium
    with chat_site(web.create_app(Settings(data_dir=tmp_path, self_update=False))) as base:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(base + "/chat")
        middle = lambda what: page.locator(what).evaluate("e => { const r = e.getBoundingClientRect(); return r.top + r.height / 2; }")  # noqa: E731
        assert abs(middle("[data-chat-title]") - middle(".chat-topbar .sidebar-toggle")) < 1.5
        assert page.evaluate("document.querySelector('.chat-setup .empty-body').scrollWidth <= document.querySelector('.chat-setup .empty-body').clientWidth")
        page.close()


@browser_only
def test_the_workflows_to_begin_from_do_not_wait_for_the_models(chromium, huo):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        page, held = browser.new_page(), []
        page.route("**/api/workflows/options", lambda route: held.append(route))              # the first list of models of an agent takes seconds
        page.goto(base + "/tasks/workflows")
        expect(page.locator(".fl-examples li button")).to_have_count(3)
        for route in held:
            route.abort()
        page.close()
