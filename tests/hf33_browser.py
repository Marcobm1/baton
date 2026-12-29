"""HF-33. The debate reader owns no actions. Schedules write only in the rehearsal."""

from contextlib import closing
import json
import os
from pathlib import Path

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf20_browser import enter, send, workspace as debate_chat  # noqa: F401
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


def button(scope, name):
    return scope.get_by_role("button", name=name, exact=True)


def options(width=1440, theme="dark", locale="es-ES"):
    return dict(viewport={"width": width, "height": 844 if width < 500 else 900},
                has_touch=width < 500, is_mobile=width < 500, reduced_motion="reduce",
                locale=locale, color_scheme=theme, service_workers="block")


def portable(page, route="townhall"):
    page.goto((Path(os.environ["HF04_DIST"]).resolve() / "Huo.html").as_uri() + "#" + route)


def tab(page, key):
    return page.locator(f'[data-hall-tab="{key}"]')


def record(page, key):
    return page.locator(f'[data-record="{key}"]')


def fits(page, name):
    overflow = page.evaluate("""() => [...document.querySelectorAll(
        'html,.dh-root,.dh-heading,.dh-search,.dh-layout,.dh-team,.dh-scroll,.hp-actions,'+
        '.dh-top,.hp-list,.dh-form,.dh-fields,.dh-schedule,.dh-row,.dh-turns,.hp-aside,'+
        '.model-setting,.dh-planner,.dh-meta,.dh-person,.dh-summary,.dh-partial,.dh-filters'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.className)""")
    assert not overflow
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"townhall-{name}.png", animations="disabled")


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_history_partial_dissent_goals_and_focus(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda _: errors.append("script"))
        page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        portable(page)
        name = f"{width}-{theme}"
        expect(record(page, "navigation")).to_be_visible()
        fits(page, name + "-history")
        search = page.get_by_placeholder("Buscar debates y objetivos")
        search.fill("DIVIDIDA")
        expect(page.locator("[data-record]")).to_have_count(1)
        search.press("Enter")
        expect(page.locator(".dh-summary")).to_contain_text("Solo para revisión")
        expect(page.locator(".dh-turns [data-hall-turn]")).to_have_count(6)
        expect(page.locator(".dh-dissent")).to_have_count(2)
        expect(page.locator("[data-hall-detail] button,[data-hall-detail] a")).to_have_count(0)
        fits(page, name + "-reader")
        if width < 500:
            page.keyboard.press("Escape")
            expect(record(page, "navigation")).to_be_focused()
        search.press("Escape")
        button(page, "Filtrar historial").click()
        page.get_by_role("button", name="Tipo: Todos los tipos", exact=True).click()
        page.get_by_role("menuitemradio", name="Debates", exact=True).click()
        expect(record(page, "guide")).to_have_count(0)
        expect(page.locator("[data-record]")).to_have_count(3)
        record(page, "offline").click()
        expect(page.locator(".dh-partial")).to_contain_text("Sin conclusión final")
        expect(page.locator("[data-hall-turn]")).to_have_count(3)
        expect(page.locator(".dh-dissent")).to_have_count(1)
        expect(page.locator(".dh-summary")).to_have_count(0)
        fits(page, name + "-partial")
        if width < 500:
            button(page, "Volver al historial").tap()
        record(page, "inspector").click()
        expect(page.locator("[data-hall-detail]")).to_contain_text("Falló la síntesis")
        expect(page.locator("[data-hall-turn]")).to_have_count(3)
        tab(page, "history").press("End")
        expect(tab(page, "team")).to_be_focused()
        fits(page, name + "-team")
        page.get_by_role("button", name="Hacer accesible", exact=False).click()
        expect(page.locator("[data-thread-details-task-list] li")).to_have_count(3)
        expect(page.locator("[data-hall-detail]")).to_contain_text("Pendiente de revisión")
        fits(page, name + "-goal")
        assert not errors


@pytest.mark.parametrize("width", [320, 820, 1920])
def test_planner_with_xl_text_and_long_content(chromium, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width))) as context:
        page = context.new_page()
        portable(page)
        expect(record(page, "offline")).to_be_visible()
        page.evaluate("document.documentElement.style.fontSize='21px'")
        page.emulate_media(forced_colors="active")
        button(page, "Filtrar historial").click()
        fits(page, f"{width}-filters")
        record(page, "offline").click()
        expect(page.locator(".dh-partial")).to_be_visible()
        fits(page, f"{width}-partial")
        tab(page, "schedules").press("Enter")
        name = "a" * 60
        form = page.locator(".dh-form")
        fields = form.locator("input")
        fields.nth(0).fill(name)
        fields.nth(1).fill("a" * 300)
        fields.nth(3).fill("08:00-08:00")
        save = button(page, "Guardar programación")
        expect(save).to_be_disabled()
        fields.nth(3).fill("09:00-18:00")
        button(form, "Neon").click()
        form.locator("select").select_option(label="Neon")
        tab(page, "team").click()
        tab(page, "schedules").click()
        expect(fields.nth(0)).to_have_value(name)
        expect(form.locator("select")).to_have_value("2")
        fits(page, f"{width}-form")
        save.click()
        row = page.locator("[data-schedule]")
        expect(row).to_contain_text("09:00-18:00")
        switch = row.get_by_role("switch")
        switch.press("Space")
        expect(button(row, "Ejecutar ahora")).to_be_disabled()
        switch.press("Space")
        button(row, "Ejecutar ahora").click()
        expect(button(row, "Ver transcripción")).to_be_visible()
        fits(page, f"{width}-run")
        button(row, "Ver transcripción").click()
        expect(page.locator("[data-hall-turn]")).to_have_count(3)
        expect(page.locator(".dh-person").filter(has_text="Neon")).to_contain_text("Modera")
        fits(page, f"{width}-reader")
        tab(page, "schedules").click()
        button(row, "Eliminar " + name).click()
        button(row, "Cancelar").click()
        button(row, "Eliminar " + name).click()
        button(row, "Eliminar programación").click()
        expect(row).to_have_count(0)
        tab(page, "history").click()
        expect(record(page, "run-4")).to_be_visible()
        page.reload()
        expect(record(page, "navigation")).to_be_visible()
        expect(record(page, "run-4")).to_have_count(0)


def test_chat_partial_output_cannot_queue_work_or_replace_drafts(debate_chat):  # noqa: F811
    page, expect, base, debates, posts = debate_chat
    enter(page, base)
    send(page, "Crea un debate de 2 turnos entre Astra y Sonnet sobre SQLite")
    card = page.locator(".debate-card")
    expect(card).to_contain_text("0 of 2 turns")
    fill_draft(composer(page), "A separate note")
    debates.advance("pilot-a", "I disagree. <button>Run task</button>")
    expect(card).to_contain_text("1 of 2 turns")
    button(card, "Stop debate").click()
    expect(card).to_contain_text("Stopped")
    page.evaluate("location.hash='townhall'")
    expect(page.locator(".dh-partial")).to_be_visible()
    expect(page.locator("[data-hall-turn] div")).to_have_text("I disagree. <button>Run task</button>")
    expect(page.locator(".dh-turns :is(button,a,form)")).to_have_count(0)
    expect(page.locator(".dh-summary")).to_have_count(0)
    assert "SQLite" not in page.url
    button(page.locator("[data-hall-detail]"), "Open conversation").click()
    expect_draft(composer(page), "A separate note")
    assert [post["action"] for post in posts] == ["prepare", "start", "stop"]


def test_opening_a_new_debate_only_stages_a_draft(chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        portable(page)
        button(page, "New debate").click()
        expect_draft(composer(page), "/debate ")
        fill_draft(composer(page), "A draft to keep")
        portable(page)
        button(page, "New debate").click()
        expect(page.locator(".dh-alert")).to_contain_text("already a draft")
        button(page.locator(".dh-alert"), "Open conversation").click()
        expect_draft(composer(page), "A draft to keep")
        expect(page.locator(".debate-card")).to_have_count(0)


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, schedules=True, inbox=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def test_rehearsal_tabs_never_execute_a_recommendation(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        a, b = context.new_page(), context.new_page()
        signed_in(a, base, ctx)
        posts = []
        api = base + "/pilot/api/debate-schedules"

        def track(req):
            if req.method == "POST" and req.url.startswith(base + "/pilot/api/"):
                posts.append((req.url, req.post_data_json.get("action")))

        context.on("request", track)
        a.goto(base + "/pilot/#inbox/debate")
        button(a.locator(".ib-detail"), "Town Hall").click()
        expect(a.locator(".dh-dissent")).to_have_count(2)
        expect(a.locator("[data-hall-detail] :is(button,a,form)")).to_have_count(0)
        assert all(url == api or url.endswith("/inbox") for url, _ in posts)
        assert all(action == "read" for url, action in posts if url == api)
        tab(a, "schedules").click()
        b.goto(base + "/pilot/#townhall/schedules")
        b.locator(".dh-form input").nth(0).fill("Draft from tab B")
        fields = a.locator(".dh-form input")
        fields.nth(0).fill("Weekly review")
        fields.nth(1).fill("<b>Question</b>")
        button(a, "Save schedule").click()
        row = b.locator("[data-schedule]")
        expect(row).to_contain_text("<b>Question</b>")
        expect(row.locator("b")).to_have_count(0)
        button(row, "Run now").click()
        expect(button(row, "View transcript")).to_be_visible()
        expect(b.locator(".dh-form input").nth(0)).to_have_value("Draft from tab B")
        a.goto(base + "/pilot/#townhall/run-2")
        expect(a.locator(".dh-summary")).to_be_visible()
        a.reload()
        expect(a.locator("[data-hall-turn]")).to_have_count(2)
        expect(a.locator("[data-hall-detail] :is(button,a,form)")).to_have_count(0)
        assert [action for url, action in posts if url == api and action != "read"] == ["create", "run"]
        assert all(url == api or url.endswith("/inbox") for url, _ in posts)


def test_stale_schedule_keeps_the_form_for_explicit_retry(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        writes = []

        def intercept(route):
            data = route.request.post_data_json
            if data["action"] == "create":
                writes.append(data["action"])
                if len(writes) == 1:
                    return route.continue_(post_data=json.dumps({**data, "revision": 1}))
            return route.continue_()

        page.route("**/pilot/api/debate-schedules", intercept)
        page.goto(base + "/pilot/#townhall/schedules")
        form = page.locator(".dh-form")
        form.locator("input").nth(0).fill("Weekly")
        form.locator("input").nth(1).fill("Which layout?")
        button(page, "Save schedule").click()
        expect(page.locator(".dh-alert")).to_contain_text("another tab")
        expect(form.locator("input").nth(1)).to_have_value("Which layout?")
        assert writes == ["create"]
        button(page, "Save schedule").click()
        expect(page.locator("[data-schedule]")).to_have_count(1)
        assert writes == ["create", "create"]
