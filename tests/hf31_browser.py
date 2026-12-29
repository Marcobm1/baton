"""HF-31. Dense task lists, sample queue, recorded outputs and revision-bound writes."""

from contextlib import closing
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


def row(page, key):
    return page.locator(f'[data-task-row="{key}"]')


def sample(page, route="tasks"):
    page.goto((Path(os.environ["HF04_DIST"]).resolve() / "Huo.html").as_uri() + "#" + route)


def fits(page, name):
    overflow = page.evaluate("""() => [...document.querySelectorAll(
        'html,.tk-root,.tk-list,.tk-detail,.tk-detail article,.tk-row,.tk-top,.tk-filter,.tk-pages,.tk-actions,.tk-dialog'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.className)""")
    assert not overflow
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"tasks-{name}.png", animations="disabled")


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_history_details_and_queue(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda _: errors.append("page"))
        page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        sample(page)
        tabs = page.locator(".tk-top .tk-tabs button")
        expect(tabs.first).to_contain_text("381")
        expect(tabs.last).to_contain_text("13")
        expect(page.locator(".tk-row")).to_have_count(20)
        expect(page.locator(".tk-pages")).to_contain_text("Página 1 de 20")
        name = f"{width}-{theme}"
        fits(page, name)
        if width == 1440:
            assert page.evaluate("""() => {
              const header=document.querySelector('.tk-columns');
              const cells=document.querySelector('.tk-row').children;
              return header.clientWidth>1100 && [...header.children].every((c,i)=>
                Math.abs(c.getBoundingClientRect().x-cells[i].getBoundingClientRect().x)<1);
            }""")
        button(page, "Última página").click()
        expect(page.locator(".tk-row")).to_have_count(1)
        row(page, "h-380").locator(".tk-open").press("Enter")
        expect(page.locator(".tk-detail header")).to_contain_text("#1")
        page.keyboard.press("Escape")
        expect(row(page, "h-380").locator(".tk-open")).to_be_focused()
        button(page, "Primera página").click()
        button(page, "Página siguiente").click()
        expect(page.locator(".tk-pages")).to_contain_text("Página 2 de 20")
        page.get_by_placeholder("Buscar tareas").fill("posicion")
        expect(page.locator(".tk-row").first).to_contain_text("posición")
        button(page, "Quitar filtros").click()
        button(page, "Estado: Todos los estados").click()
        page.get_by_role("menuitemradio", name="Error").click()
        expect(page.locator(".tk-pages")).to_contain_text("Página 1 de 4")
        expect(page.get_by_role("menuitemradio", name="Error")).to_be_hidden()
        row(page, "h-1").locator(".tk-open").click()
        expect(page.locator(".tk-pane")).to_be_visible(visible=width == 1440)
        button(page, "Salida").click()
        expect(page.locator(".tk-detail pre")).to_contain_text("390 px")
        button(page, "Archivos").click()
        button(page, "Informe de comprobaciones").click()
        expect(page.locator(".tk-detail pre")).to_contain_text("#380")
        button(page, "Reproducción").click()
        button(page, "Paso siguiente").click()
        expect(page.locator(".tk-detail")).to_contain_text("Paso 2 de 5")
        page.locator(".tk-controls input").press("End")
        expect(page.locator(".tk-detail pre")).to_contain_text("390 px")
        fits(page, name + "-replay")
        button(page, "Volver a tareas").click()
        expect(button(page, "Estado: Error")).to_be_visible()
        tabs.last.click()
        expect(page.locator(".tk-row")).to_have_count(13)
        assert page.locator(".tk-open").evaluate_all(
            "(buttons)=>new Set(buttons.map(b=>b.getBoundingClientRect().x)).size") == 1
        fits(page, name + "-queue")
        notes = row(page, "pilot-notes")
        button(notes, "Bajar").click()
        expect(page.locator(".tk-row").nth(1)).to_have_attribute("data-task-row", "pilot-notes")
        notes.locator(".tk-open").press("Alt+ArrowUp")
        expect(button(notes, "Subir")).to_be_disabled()
        if width == 1440:
            notes.locator(".tk-grip").drag_to(row(page, "q-3"))
            expect(page.locator(".tk-row").nth(3)).to_have_attribute("data-task-row", "pilot-notes")
        page.get_by_placeholder("Buscar tareas").fill("Atlas")
        expect(button(notes, "Bajar")).to_be_disabled()
        button(page, "Quitar filtros").click()
        button(page, "Nueva tarea").click()
        dialog = page.locator(".tk-dialog")
        title = dialog.locator("input").first
        title.fill("x" * 121)
        expect(button(dialog, "Añadir a la cola")).to_be_disabled()
        title.fill("  Revisar panel  ")
        dialog.locator("textarea").fill("<b>texto</b>\nSegunda línea")
        button(dialog, "Proyecto: Atlas").click()
        page.get_by_role("menuitemradio", name="Beacon").click()
        fits(page, name + "-new")
        button(dialog, "Añadir a la cola").click()
        expect(page.locator(".tk-detail h2")).to_have_text("Revisar panel")
        expect(page.locator(".tk-detail")).to_contain_text("<b>texto</b>")
        expect(page.locator(".tk-detail")).to_contain_text("Beacon")
        button(page, "Volver a tareas").click()
        expect(tabs.last).to_contain_text("14")
        expect(page.locator(".tk-row").last).to_have_attribute("data-task-row", "new-1")
        assert not errors


@pytest.mark.parametrize("width", [320, 820, 1920])
def test_large_text_and_contrast(chromium, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width))) as context:
        page = context.new_page()
        sample(page, "tasks/queue")
        expect(row(page, "pilot-notes")).to_be_visible()
        page.evaluate("document.documentElement.style.fontSize='21px'")
        page.emulate_media(forced_colors="active")
        fits(page, f"contrast-{width}")
        row(page, "pilot-notes").locator(".tk-open").click()
        expect(page.locator(".tk-detail")).to_be_visible()
        fits(page, f"contrast-detail-{width}")


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, tasks=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def test_retries_are_confirmed_once_across_tabs(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        calls = []
        context.on("request", lambda req: calls.append(req.post_data_json["action"])
                   if req.url == base + "/pilot/api/tasks" else None)
        a, b = context.new_page(), context.new_page()
        signed_in(a, base, ctx)
        for page in [a, b]:
            page.goto(base + "/pilot/#tasks/h-1")
            button(page, "Retry task").click()
            expect(page.locator(".tk-dialog")).to_be_visible()
        assert set(calls) == {"read"}
        button(a.locator(".tk-dialog"), "Retry task").click()
        expect(button(a, "Original task")).to_be_visible()
        button(b.locator(".tk-dialog"), "View queued retry").click()
        expect(b.locator(".tk-detail header")).to_contain_text("Position 14 of 14")
        button(a, "Back to tasks").click()
        button(row(a, "retry-1"), "Move up").click()
        expect(b.locator(".tk-detail header")).to_contain_text("Position 13 of 14")
        b.reload()
        expect(b.locator(".tk-detail header")).to_contain_text("Position 13 of 14")
        assert [x for x in calls if x != "read"] == ["retry", "move"]


def test_lost_create_reply_is_reconciled_without_reposting(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        writes = []

        def lost_reply(route):
            if route.request.post_data_json["action"] != "create":
                return route.continue_()
            writes.append("create")
            response = route.fetch()
            assert response.status == 200
            route.abort()

        page.route("**/pilot/api/tasks", lost_reply)
        page.goto(base + "/pilot/#tasks")
        button(page, "New task").click()
        page.locator(".tk-dialog input").first.fill("Keep this request")
        button(page, "Add to queue").click()
        button(page, "Open task").click()
        expect(page.locator(".tk-detail h2")).to_have_text("Keep this request")
        expect(page.locator(".tk-detail header")).to_contain_text("Position 14 of 14")
        assert writes == ["create"]
