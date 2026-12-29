"""HF-23. Real file handlers on temporary Atlas, plus an independent offline sample."""

from contextlib import closing
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, files=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, app.state.hf23_root, preview


def shot(page, name, theme):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.locator(".file-workspace").evaluate("row=>row.scrollWidth<=row.clientWidth")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-files-{name}.png",
                        animations="disabled")


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def tree(page, name):
    return page.get_by_role("treeitem", name=name, exact=True)


def files(page, base, ctx):
    signed_in(page, base, ctx)
    page.goto(base + "/pilot/#files")
    tree(page, "docs").wait_for()


@pytest.mark.parametrize("width,theme", [(w, theme) for w in (390, 1440) for theme in ("light", "dark")])
def test_explore_search_navigate_and_save(workspace, chromium, width, theme):  # noqa: F811
    base, ctx, root, _ = workspace
    browser, expect = chromium
    phone = width == 390
    seen, errors = [], []
    with closing(browser.new_context(
        viewport={"width": width, "height": 844 if phone else 900}, color_scheme=theme,
        is_mobile=phone, has_touch=phone, locale="en-US", service_workers="block", reduced_motion="reduce",
    )) as context:
        page = context.new_page()

        def record(request):
            if not request.url.startswith(base + "/"):
                errors.append("Unexpected origin")
            if "/pilot/api/files/" in request.url:
                seen.append((request.method, urlsplit(request.url).path.rsplit("/", 1)[1]))

        page.on("request", record)
        page.on("pageerror", lambda error: errors.append(str(error)))
        files(page, base, ctx)
        assert seen == [("GET", "tree")]
        tree(page, "docs").press("ArrowRight")
        guide = tree(page, "navigation.md")
        expect(guide).to_be_visible()
        assert seen == [("GET", "tree")] * 2
        if not phone:
            resize = page.get_by_role("separator", name="Resize file explorer")
            width_before = int(resize.get_attribute("aria-valuenow"))
            resize.press("ArrowLeft")
            expect(resize).to_have_attribute("aria-valuenow", str(width_before + 16))
        tree(page, "src").click()
        expect(tree(page, "atlas.ts")).to_be_visible()
        if phone:
            shot(page, "tree", theme)
        guide.press("Enter")
        editor = page.locator(".file-editor textarea")
        expect(editor).to_have_value((root / "docs/navigation.md").read_text("utf8"))
        expect(editor).to_be_focused()
        assert seen.count(("GET", "read")) == 1
        assert editor.evaluate("el=>el.scrollWidth <= el.clientWidth")
        shot(page, "after", theme)
        editor.press("Control+End")
        editor.press("Enter")
        editor.press("Enter")
        editor.press_sequentially("## Keyboard shortcuts")
        button(page, "Preview").click()
        expect(page.get_by_role("heading", name="Keyboard shortcuts")).to_be_visible()
        shot(page, "preview", theme)
        button(page, "Source").click()
        if phone:
            button(page, "Show file explorer").click()
        search = page.get_by_role("searchbox", name="Search files")
        search.fill("Waypoint 180")
        hit = page.locator(".file-hit")
        expect(hit).to_have_count(1)
        expect(hit).to_contain_text("docs/long.md")
        shot(page, "search", theme)
        search.press("ArrowDown")
        expect(hit).to_be_focused()
        hit.press("Enter")
        expect(editor).to_have_attribute("aria-label", "docs/long.md")
        expect(editor).to_be_focused()
        assert editor.evaluate("e=>e.value.slice(e.selectionStart,e.selectionEnd)") == "Waypoint 180"
        offset = editor.evaluate("e=>e.scrollTop")
        assert offset > 0
        shot(page, "editor", theme)
        page.go_back()
        expect(editor).to_have_attribute("aria-label", "docs/navigation.md")
        expect(editor).to_have_value((root / "docs/navigation.md").read_text("utf8") + "\n\n## Keyboard shortcuts")
        assert "shortcuts" not in page.url and "docs" not in page.url
        editor.press("Control+s")
        expect(page.locator(".file-status")).to_contain_text("Saved")
        assert seen.count(("POST", "save")) == 1
        assert (root / "docs/navigation.md").read_text("utf8").endswith("## Keyboard shortcuts")
        page.go_forward()
        expect(editor).to_have_attribute("aria-label", "docs/long.md")
        assert abs(editor.evaluate("e=>e.scrollTop") - offset) <= 1
        assert seen.count(("GET", "read")) == 2
        assert seen.count(("GET", "search")) == 1
        if phone:
            button(page, "Show file explorer").click()
        button(page, "Clear search").click()
        tree(page, "atlas.ts").click()
        expect(editor).to_have_attribute("aria-label", "src/atlas.ts")
        button(page, "Preview").click()
        expect(page.locator(".file-code")).to_contain_text("export function release")
        assert page.locator(".file-code").evaluate("el=>el.scrollWidth <= el.clientWidth")
        shot(page, "code", theme)
        if phone:
            button(page, "Show file explorer").click()
        tree(page, "guide.md").click()
        expect(editor).to_have_attribute("aria-label", "docs/guide.md")
        button(page, "Preview").click()
        expect(page.locator(".file-markdown table")).to_contain_text("160")
        shot(page, "guide", theme)
        assert not errors


def test_save_conflict_close_confirmation_and_rollback(workspace, chromium):  # noqa: F811
    base, ctx, root, release = workspace
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US", color_scheme="dark", service_workers="block")) as context:
        page = context.new_page()
        files(page, base, ctx)
        tree(page, "src").click()
        tree(page, "atlas.ts").click()
        field = page.locator(".file-source textarea")
        expect(field).to_have_attribute("aria-label", "src/atlas.ts")
        field.fill("export const local = true;")
        target = root / "src/atlas.ts"
        target.write_text("external edit", encoding="utf-8")
        button(page, "Save").click()
        expect(page.get_by_role("alert")).to_contain_text("changed on disk")
        expect(button(page, "Save")).to_be_disabled()
        expect(field).to_have_value("export const local = true;")
        shot(page, "conflict", "dark")
        button(page, "Close tab src/atlas.ts").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible()
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        expect(field).to_have_value("export const local = true;")
        page.locator(".file-notice button").click()
        button(page, "Discard changes").click()
        expect(field).to_have_value("external edit")
        field.fill("pending revision")
        release.rollback()
        field.press("Control+s")
        expect(page.locator(".preview-notice")).to_contain_text("preview or session changed")
        expect(field).to_have_value("pending revision")
        assert target.read_text("utf-8") == "external edit"
        with context.expect_page() as reopened:
            button(page, "Reopen preview").click()
        expect(reopened.value.locator("[data-chat-root]")).to_be_visible()
        expect(field).to_have_value("pending revision")


def test_read_limits_and_reopen_from_chat(workspace, chromium):  # noqa: F811
    base, ctx, _, _ = workspace
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US", color_scheme="light", service_workers="block")) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        page.locator('[data-file-target="src/atlas.ts#L2"]').last.click()
        button(page, "Open in Files").click()
        field = page.locator(".file-source textarea")
        expect(field).to_have_attribute("aria-label", "src/atlas.ts")
        assert "ready" in field.evaluate("e=>e.value.slice(e.selectionStart,e.selectionEnd)")
        field.fill("still editing")
        tree(page, "data").click()
        tree(page, "sample.bin").click()
        expect(page.locator(".file-editor")).to_contain_text("No text preview")
        expect(button(page, "Save")).to_have_count(0)
        tree(page, "large.txt").click()
        expect(page.get_by_role("alert")).to_contain_text("Partial preview")
        expect(field).not_to_be_editable()
        assert field.evaluate("e=>e.value.length") == 400_000
        expect(button(page, "Save")).to_have_count(0)
        page.get_by_role("tab", name="large.txt").press("Home")
        expect(field).to_have_value("still editing")
        page.get_by_role("tab", name="atlas.ts").press("Delete")
        button(page, "Discard changes").click()
        expect(page.get_by_role("tab", name="atlas.ts")).to_have_count(0)
        expect(page.get_by_role("tab", name="sample.bin")).to_be_focused()


def test_portable_sample_never_sends_an_edit(chromium):  # noqa: F811
    browser, expect = chromium
    sample = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, locale="es-ES", service_workers="block",
                                     viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)) as context:
        page = context.new_page()
        forbidden = []
        page.on("pageerror", lambda exc: forbidden.append(str(exc)))
        page.on("request", lambda r: forbidden.append(r.url) if r.url.split("#")[0] != sample else None)
        page.goto(sample + "#files")
        tree(page, "docs").tap()
        tree(page, "navigation.md").tap()
        field = page.locator(".file-editor textarea")
        field.fill("# Mi borrador")
        button(page, "Guardar").tap()
        expect(page.locator(".file-status")).to_contain_text("Guardado en esta pestaña")
        button(page, "Vista previa").tap()
        expect(page.get_by_role("heading", name="Mi borrador")).to_be_visible()
        expect(page.locator(".file-workspace")).to_be_visible()
        button(page, "Cerrar pestaña docs/navigation.md").tap()
        tree(page, "navigation.md").tap()
        expect(field).to_have_value("# Mi borrador")
        page.reload()
        expect(field).not_to_have_value("# Mi borrador")
        expect(field).to_have_value("# Navigation\n\nUse the project list to open a conversation. Go back to return to the same project.")
        assert not forbidden
