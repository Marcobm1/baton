"""HF-09. Run the pinned command palette against disposable, read-only data."""

from contextlib import closing
import os
from pathlib import Path

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls, viewport  # noqa: F401
from hf13_helpers import composer, expect_draft, expect_selection, fill_draft, select_draft
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _open(page, expect, query):
    page.get_by_role("button", name="Quick switch", exact=True).press("Enter")
    dialog = page.locator("[data-command-palette]")
    field = dialog.locator('[data-slot="autocomplete-input"]')
    expect(field).to_be_focused()
    field.fill(query)
    return dialog, field


def _area(page, expect, name):
    expect(page.locator("[data-workspace-area]:focus-within")).to_have_attribute("data-workspace-area", name)


def test_scopes_and_native_history(controls):  # noqa: F811
    page, expect, base, phone = controls
    requests = []
    page.on("request", lambda r: requests.append(r.url) if "/api/" in r.url else None)
    page.goto(base + "/chat?agent=codex&thread=pilot-a")
    draft = composer(page)
    fill_draft(draft, "Keep selection and draft")
    select_draft(draft, 5, 14)
    original = page.evaluate("history.length")
    assert not any(url.endswith("/api/pilot-resources") for url in requests)
    dialog, field = _open(page, expect, "> tas")
    option = dialog.get_by_role("option")
    expect(option).to_have_count(1)
    field.press("Enter")
    expect(field).to_have_value("")
    expect(option.last).to_contain_text("Prepare release notes")
    _capture(page, "tasks")
    if phone:
        dialog.get_by_role("button", name="Back", exact=True).tap()
    else:
        field.press("Backspace")
    expect(field).to_have_value("> tas")
    field.press("Enter")
    expect(field).to_have_value("")
    field.press("Escape")
    expect(field).to_have_value("> tas")
    field.fill("align workspace")
    expect(option.first).to_contain_text("Align the workspace")
    field.press("Enter")
    expect(dialog).to_be_hidden()
    heading = page.locator("h1")
    expect(heading).to_have_text("Align the workspace")
    _area(page, expect, "tasks")
    assert page.evaluate("history.length") == original + 1
    page.get_by_role("button", name="Open conversation").click()
    expect_draft(draft, "Keep selection and draft")
    page.go_back()
    expect(heading).to_have_text("Align the workspace")
    page.go_back()
    expect_draft(draft, "Keep selection and draft")
    expect_selection(draft, 5, 14)
    page.go_forward()
    expect(heading).to_have_text("Align the workspace")
    page.get_by_role("button", name="Tasks", exact=True).click()
    expect(page.locator(".resource-row")).to_have_count(2)
    if not phone:
        expect(page.get_by_role("button", name="Forward")).to_be_disabled()
    dialog, field = _open(page, expect, "shortcuts.ts")
    expect(option.first).to_contain_text("src/shortcuts.ts")
    field.press("Enter")
    expect(page.locator("pre")).to_contain_text("Ctrl+K")
    page.reload()
    expect(heading).to_have_text("src/shortcuts.ts")
    expect(page.locator("pre")).to_contain_text("Ctrl+K")
    assert requests.count(base + "/api/pilot-resources") == 2


def test_focus_and_composition(controls):  # noqa: F811
    page, expect, base, phone = controls
    page.goto(base + "#chat")
    draft = composer(page)
    draft.focus()
    draft.press("Shift+F6")
    _area(page, expect, "conversation")
    page.keyboard.press("F6")
    expect(draft).to_be_focused()
    draft.press("F6")
    _area(page, expect, "conversation" if phone else "sidebar")
    page.keyboard.press("Shift+F6")
    expect(draft).to_be_focused()
    for flag in ("repeat", "isComposing"):
        draft.evaluate("""(e,flag)=>e.dispatchEvent(new KeyboardEvent('keydown',
            {key:'F6',bubbles:true,[flag]:true}))""", flag)
        expect(draft).to_be_focused()
    draft.press("Control+k")
    expect(page.locator("[data-command-palette]")).to_have_count(0)
    dialog, field = _open(page, expect, "release")
    expect(dialog.get_by_role("option").first).to_contain_text("Release notes")
    field.press("F6")
    expect(field).to_be_focused()
    before = page.evaluate("history.length")
    for flag in ("repeat", "isComposing"):
        field.evaluate("""(e,flag)=>e.dispatchEvent(new KeyboardEvent('keydown',
          {key:'Enter',code:'Enter',cancelable:true,bubbles:true,[flag]:true}))""", flag)
    field.dispatch_event("compositionstart")
    field.press("Enter")
    field.dispatch_event("compositionend")
    expect(field).to_be_focused()
    assert page.evaluate("history.length") == before
    field.press("Enter")
    expect(dialog).to_be_hidden()
    expect(page.locator("h1")).to_have_text("Release notes")
    expect(draft).to_be_focused()
    assert page.evaluate("history.length") == before + 1
    dialog, field = _open(page, expect, "> focus previous")
    field.press("Enter")
    expect(dialog).to_be_hidden()
    _area(page, expect, "conversation")


def test_aliases_and_unknown_thread(controls):  # noqa: F811
    page, expect, base, phone = controls
    page.goto(base + "/p/sample/atlas")
    expect(page.locator('[data-project-thread="pilot-a"]')).to_be_visible()
    page.goto(base + "/tasks/pilot-review")
    expect(page.locator("h1")).to_have_text("Align the workspace")
    page.goto(base + "/files/pilot-guide")
    expect(page.locator("pre")).to_contain_text("# Navigation")
    page.goto(base + "/settings#keybindings")
    expect(page.locator(".keys")).to_contain_text("Ctrl+K")
    if phone:
        nav = page.locator(".settings-page nav").bounding_box()
        keys = page.locator(".keys").bounding_box()
        assert 0 <= keys["y"] - (nav["y"] + nav["height"]) <= 24
    _capture(page, "shortcuts")
    page.get_by_role("button", name="Appearance", exact=True).last.click()
    expect(page.locator(".settings-page .options")).to_be_visible()
    _capture(page, "settings")
    page.goto(base + "/chat/pilot-archive")
    expect(page.locator("h1")).to_have_text("Earlier design")
    page.goto(base + "/chat/unknown")
    expect(page.get_by_role("status")).to_have_text("Conversation not found.")
    expect(composer(page)).to_have_count(0)
    page.goto(base + "/workbench")
    expect(page.locator("h1")).to_have_text("Projects")


def test_only_allowlisted_destinations_and_recovery(controls):  # noqa: F811
    page, expect, base, phone = controls
    url = base + "/api/pilot-resources"
    page.route(url, lambda route: route.fulfill(status=503, body="Unavailable"), times=1)
    page.goto(base + "#chat")
    expect(composer(page)).to_be_visible()
    dialog, field = _open(page, expect, "> delete")
    alert = dialog.get_by_role("alert")
    expect(alert).to_contain_text("Could not load tasks and files.")
    expect(dialog.get_by_role("option")).to_have_count(0)

    def fake(route):
        response = route.fetch()
        data = response.json()
        data["tasks"][0].update(title="Delete workspace", action="delete", url="https://invalid.invalid/")
        route.fulfill(response=response, json=data)

    page.route(url, fake)
    alert.get_by_role("button").click()
    expect(alert).to_be_hidden()
    expect(dialog.get_by_role("option")).to_have_count(0)
    field.fill("delete workspace")
    expect(dialog.get_by_role("option")).to_have_count(1)
    field.press("Enter")
    expect(page.locator("h1")).to_have_text("Delete workspace")
    assert page.url == base + "/#tasks/pilot-review"
    dialog, field = _open(page, expect, "atlas")
    project = dialog.locator('[data-results="projects"]').get_by_role("option")
    project.tap() if phone else project.click()
    expect(page.locator("[data-project-thread]").first).to_be_visible()
    dialog, field = _open(page, expect, "earlier design")
    expect(dialog.get_by_role("option").first).to_contain_text("Earlier design")
    field.press("Enter")
    expect(page.locator("h1")).to_have_text("Earlier design")
    dialog, field = _open(page, expect, "keyboard shortcuts")
    field.press("Enter")
    expect(page.locator(".keys")).to_be_visible()
    _area(page, expect, "settings")
    page.keyboard.press("F6")
    _area(page, expect, "preferences")


def test_spanish_sample_and_file_links_are_offline(chromium):  # noqa: F811
    browser, expect = chromium
    sample = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, locale="es-ES", service_workers="block")) as context:
        page = context.new_page()
        forbidden = []
        page.on("pageerror", lambda exc: forbidden.append(str(exc)))
        page.on("request", lambda r: forbidden.append(r.url) if r.url.split("#")[0] != sample else None)
        page.goto(sample + "#chat")
        fill_draft(composer(page), "Borrador")
        for query, title in (("atajos", "Atajos de teclado"), ("navigation.md", "docs/navigation.md")):
            page.get_by_role("button", name="Búsqueda y comandos", exact=True).click()
            field = page.locator('[data-command-palette] [data-slot="autocomplete-input"]')
            field.fill(query)
            field.press("Enter")
            expect(page.locator("h1")).to_have_text(title)
            expect(page.locator("[data-command-palette]")).to_be_hidden()
        page.go_back()
        expect(page.locator(".keys")).to_contain_text("Ctrl+K")
        page.go_back()
        expect_draft(composer(page), "Borrador")
        page.goto(sample + "#projects?project=Relay")
        page.reload()
        expect(page.locator('[data-project-thread="relay"]')).to_contain_text("Update shortcuts")
        page.goto(sample + "#tasks/pilot-review")
        expect(page.locator("h1")).to_have_text("Alinear el espacio de trabajo")
        expect(page.locator(".tk-detail h2")).to_have_text("Alinear el espacio de trabajo")
        assert not forbidden
