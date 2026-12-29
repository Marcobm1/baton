"""HF-32. Helper scope, explicit proposals, narrow controls and cross-tab recovery."""

from contextlib import closing
import json
import os
from pathlib import Path

import pytest

from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


def options(width=1440, theme="dark", locale="es-ES"):
    return dict(viewport={"width": width, "height": 844 if width < 500 else 900},
                has_touch=width < 500, is_mobile=width < 500, reduced_motion="reduce",
                locale=locale, color_scheme=theme, service_workers="block")


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def tab(page, key):
    return page.locator(f'[data-helper-tab="{key}"]')


def switch(page, name):
    return page.get_by_role("switch", name=name, exact=True)


def row(page, key):
    return page.locator(f'[data-subagent-panel-row="{key}"] button')


def sample(page, route="helpers"):
    page.goto((Path(os.environ["HF04_DIST"]).resolve() / "Huo.html").as_uri() + "#" + route)


def fits(page, name):
    overflow = page.evaluate("""() => [...document.querySelectorAll(
        'html,.hp-root,.hp-list,.hp-heading,.hp-split,.hp-scroll,.hp-page,.hp-note,.hp-body,'+
        '.hp-tabs,.hp-choice,.hp-actions,.hp-skill,.hp-aside,.hp-notice,.hp-toggle,.hp-link'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.className)""")
    assert not overflow
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"helpers-{name}.png", animations="disabled")


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_portable_helpers(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda _: errors.append("page"))
        page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        sample(page, "projects")
        if width < 500:
            button(page, "Ver conversaciones").tap()
            page.locator(".places-trigger").tap()
            page.get_by_role("menuitem", name="Ayudantes").tap()
        else:
            page.locator("h1").press("Alt+h")
        expect(row(page, "reviewer")).to_be_visible()
        name = f"{width}-{theme}"
        fits(page, name + "-list")
        search = page.get_by_placeholder("Buscar ayudante")
        search.fill("documentacion")
        expect(row(page, "reviewer")).to_have_count(0)
        search.press("Escape")
        row(page, "reviewer").click()
        proposal = page.locator("[data-helper-proposal]")
        expect(button(proposal, "Aceptar propuesta")).to_be_visible()
        fits(page, name + "-home")
        button(proposal, "Descartar").click()
        button(proposal, "Bandeja").click()
        expect(page.locator(".ib-detail")).to_contain_text("Descartada")
        button(page.locator(".ib-detail"), "Deshacer").click()
        button(page, "Ver revisor").click()
        expect(button(proposal, "Aceptar propuesta")).to_be_visible()
        button(page, "Guardar en memoria").click()
        tab(page, "home").press("ArrowRight")
        expect(tab(page, "memory")).to_be_focused()
        expect(page.locator("[data-helper-note=suggestion]")).to_contain_text("390")
        note = page.locator("#hp-new")
        note.fill("x" * 401)
        expect(button(page, "Guardar nota")).to_be_disabled()
        note.fill("<b>Revisar el foco</b>")
        note.press("Enter")
        kept = page.locator("[data-helper-note=reviewer-1]")
        expect(kept).to_contain_text("<b>Revisar el foco</b>")
        expect(kept.locator("b")).to_have_count(0)
        fits(page, name + "-memory")
        button(kept, "Quitar nota").click()
        button(page.locator(".hp-body [role=status]"), "Deshacer").click()
        expect(kept).to_be_visible()
        note.fill("Borrador de Atlas")
        tab(page, "skills").click()
        switch(page, "Foco del teclado").press("Space")
        expect(switch(page, "Foco del teclado")).to_be_checked()
        alerts = switch(page, "Avisos en la aplicación")
        expect(alerts).not_to_be_checked()
        expect(button(page, "Probar aviso")).to_have_count(0)
        alerts.click()
        button(page, "Probar aviso").click()
        expect(page.locator(".hp-notice")).to_contain_text("diseño")
        fits(page, name + "-skills")
        tab(page, "shift").click()
        button(page, "Descartar").click()
        expect(page.locator("[data-helper-decision=shift]")).to_contain_text("Descartada")
        button(page, "Deshacer").click()
        fits(page, name + "-shift")
        button(page, "Guardar en memoria").click()
        tab(page, "memory").click()
        expect(page.locator("[data-helper-note=shift]")).to_contain_text("Escape")
        expect(note).to_have_value("Borrador de Atlas")
        if width < 500:
            button(page, "Volver a ayudantes").press("Escape")
            expect(row(page, "reviewer")).to_be_focused()
        row(page, "writer").click()
        expect(page.locator("[data-helper-decision=suggestion]")).to_contain_text("versión")
        expect(alerts).not_to_be_checked()
        expect(proposal).to_have_count(0)
        tab(page, "memory").click()
        expect(note).to_have_value("")
        expect(page.locator("[data-helper-note]")).to_have_count(0)
        tab(page, "skills").click()
        expect(switch(page, "Revisión de enlaces")).not_to_be_checked()
        expect(switch(page, "Foco del teclado")).to_have_count(0)
        sample(page, "helpers/reviewer-memory")
        expect(note).to_have_value("Borrador de Atlas")
        expect(kept).to_be_visible()
        assert not errors


@pytest.mark.parametrize("width", [320, 820, 1920])
def test_xl_in_a_narrow_pane(chromium, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width))) as context:
        page = context.new_page()
        sample(page, "helpers/reviewer-memory")
        note = page.locator("#hp-new")
        expect(note).to_be_visible()
        page.evaluate("document.documentElement.style.fontSize='21px'")
        page.emulate_media(forced_colors="active")
        note.fill("a" * 400)
        button(page, "Guardar nota").click()
        expect(page.locator("[data-helper-note=reviewer-1]")).to_be_visible()
        fits(page, f"contrast-{width}-notes")
        tab(page, "skills").click()
        switch(page, "Revisión del contraste").click()
        expect(switch(page, "Revisión del contraste")).to_be_checked()
        fits(page, f"contrast-{width}-skills")
        tab(page, "home").click()
        expect(button(page, "Guardar en memoria")).to_be_visible()
        fits(page, f"contrast-{width}-home")


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, helpers=True, inbox=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def test_tabs_share_only_the_selected_scope(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        a, b = context.new_page(), context.new_page()
        signed_in(a, base, ctx)
        calls = []
        context.on("request", lambda req: calls.append(req.post_data_json)
                   if req.url == base + "/pilot/api/helpers" else None)
        a.goto(base + "/pilot/#helpers/reviewer")
        b.goto(base + "/pilot/#helpers/writer-memory")
        b.locator("#hp-new").fill("Writer draft")
        expect(button(a, "Keep in memory")).to_be_visible()
        assert {r["action"] for r in calls} == {"read"}
        button(a, "Keep in memory").click()
        expect(button(a.locator("[data-helper-decision=suggestion]"), "Undo")).to_be_visible()
        expect(b.locator("[data-helper-note]")).to_have_count(0)
        b.goto(base + "/pilot/#helpers/reviewer-memory")
        expect(b.locator("[data-helper-note=suggestion]")).to_be_visible()
        button(b.locator("[data-helper-note=suggestion]"), "Undo").click()
        expect(button(a, "Keep in memory")).to_be_visible()
        button(a.locator("[data-helper-proposal]"), "Dismiss").click()
        b.goto(base + "/pilot/#inbox/proposal")
        button(b.locator(".ib-detail"), "Undo").click()
        expect(button(a, "Accept proposal")).to_be_visible()
        b.goto(base + "/pilot/#helpers/writer-memory")
        expect(b.locator("#hp-new")).to_have_value("Writer draft")
        button(b, "Save note").click()
        expect(b.locator("[data-helper-note=writer-1]")).to_be_visible()
        b.reload()
        expect(b.locator("[data-helper-note=writer-1]")).to_contain_text("Writer draft")
        tab(a, "memory").click()
        expect(a.locator(".hp-body")).to_contain_text("No notes saved yet")
        assert [(r["helper"], r["action"]) for r in calls if r["action"] != "read"] == [
            ("reviewer", "decide"), ("reviewer", "decide"), ("writer", "note")]


def test_rejected_draft_is_kept_until_explicit_retry(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        attempts = []

        def intercept(route):
            if route.request.post_data_json["action"] == "note":
                attempts.append("note")
                if len(attempts) == 1:
                    # Use the real conflict response, including the pinned build headers.
                    data = route.request.post_data_json
                    return route.continue_(post_data=json.dumps({**data, "revision": 1}))
            return route.continue_()

        page.route("**/pilot/api/helpers", intercept)
        page.goto(base + "/pilot/#helpers/reviewer-memory")
        page.locator("#hp-new").fill("Keep my draft")
        button(page, "Save note").click()
        expect(page.locator(".hp-error")).to_contain_text("another tab")
        expect(page.locator("#hp-new")).to_have_value("Keep my draft")
        assert len(attempts) == 1
        button(page, "Save note").click()
        expect(page.locator("[data-helper-note=reviewer-1] p")).to_have_text("Keep my draft")
        assert len(attempts) == 2
