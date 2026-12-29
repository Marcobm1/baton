"""PRs and issues use the signed-in rehearsal with synthetic repository data only."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


def button(scope, name):
    return scope.get_by_role("button", name=name, exact=True)


def capture(page, theme, name):
    assert page.evaluate("""() => [...document.querySelectorAll(
        'html,.pr-page,.pr-reader,.pr-browser,.pr-content,.pr-rows,.pr-body,.pr-dialog,.pr-editor,nav')]
        .every(el=>el.scrollWidth <= el.clientWidth+1)""")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-pr-{name}.png",
                        animations="disabled")


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, pulls=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state


@pytest.mark.parametrize("width,theme", [(w, t) for w in (390, 1440) for t in ("dark", "light")])
def test_pull_workspace(workspace, chromium, width, theme):  # noqa: F811
    base, state = workspace
    browser, expect = chromium
    phone = width == 390
    actions, errors = [], []
    with closing(browser.new_context(
        viewport={"width": width, "height": 844 if phone else 900}, color_scheme=theme,
        is_mobile=phone, has_touch=phone, locale="en-US", service_workers="block", reduced_motion="reduce",
    )) as context:
        page = context.new_page()

        def record(request):
            if not request.url.startswith(base + "/"):
                errors.append("Unexpected origin")
            if request.method == "POST" and "/pilot/api/pulls/" in request.url:
                actions.append((request.url.rsplit("/", 1)[-1], request.post_data_json["sha"]))

        page.on("request", record)
        page.on("pageerror", lambda error: errors.append(str(error)))
        signed_in(page, base, state.ctx)
        fill_draft(composer(page), "Keep this message")
        button(page, "Quick switch").press("Enter")
        field = page.locator('[data-command-palette] [data-slot="autocomplete-input"]')
        field.fill("> pull requests")
        field.press("Enter")
        reader = page.locator(".pr-reader")
        dialog = page.get_by_role("dialog")

        def select(number):
            if phone and reader.is_visible():
                button(reader, "Back to list").press("Enter")
            page.locator(f'[data-item="{number}"] button').press("Enter")
            expect(reader.locator(f'[data-detail="{number}"]')).to_have_attribute("aria-busy", "false")

        expect(page.locator("[data-item]")).to_have_count(7)
        button(page, "Closed").click()
        expect(page.locator("[data-item]")).to_have_count(2)
        button(page, "All").click()
        search = page.locator(".pr-search input")
        search.fill("missing")
        expect(page.locator(".pr-rows")).to_have_text("No matches")
        search.fill("#44")
        expect(page.locator("[data-item]")).to_have_count(1)
        search.fill("")
        expect(page.locator("[data-item]")).to_have_count(7)
        if not phone:
            expect(reader.locator('[data-detail="46"]')).to_be_visible()
        capture(page, theme, "list")
        select(44)
        expect(button(reader, "Merge")).to_be_disabled()
        button(reader, "Checks 1").click()
        expect(reader.locator("li")).to_contain_text("Failed")
        capture(page, theme, "checks")
        select(45)
        expect(button(reader, "Watch")).to_be_disabled()
        expect(button(reader, "Merge")).to_be_disabled()
        select(47)
        expect(reader).to_contain_text("Resolve the conflicts")
        expect(button(reader, "Merge")).to_be_disabled()
        select(48)
        expect(reader).to_contain_text("permission")
        button(reader, "Reviews 0").click()
        expect(reader.locator("textarea")).to_have_count(0)
        select(46)
        button(reader, "Watch").click()
        expect(button(reader, "Stop watching")).to_be_enabled()
        button(reader, "Stop watching").click()
        expect(button(reader, "Watch")).to_be_enabled()
        button(reader, "Comments 1").click()
        draft = reader.locator("textarea")
        draft.fill("One local note")
        select(44)
        select(46)
        expect(draft).to_have_value("One local note")
        draft.press("Control+Enter")
        expect(button(reader, "Comments 2")).to_be_visible()
        expect(draft).to_have_value("")
        button(reader, "Reviews 1").click()
        draft.fill("Check the labels at half size")
        reader.locator("select").select_option("changes")
        button(reader, "Submit review").click()
        expect(button(reader, "Reviews 2")).to_be_visible()
        expect(button(reader, "Merge")).to_be_disabled()
        reader.locator("select").select_option("approve")
        capture(page, theme, "review")
        button(reader, "Submit review").click()
        expect(button(reader, "Merge")).to_be_enabled()
        button(reader, "Merge").click()
        expect(dialog).to_be_visible()
        sha = dialog.locator("code").inner_text()
        assert len(sha) == 40
        capture(page, theme, "merge")
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        assert [a for a, _ in actions] == ["watch", "watch", "comment", "review", "review"]
        if theme == "dark":
            draft.fill("Recheck this before approving")
            reader.locator("select").select_option("approve")
        button(reader, "Merge").click()
        expect(dialog.locator("code")).to_have_text(sha)
        if theme == "dark":
            state.hf26_advance(46)
        button(dialog, "Confirm merge").click()
        if theme == "dark":
            expect(reader.get_by_role("alert")).to_contain_text("version or permissions changed")
            button(reader, "Refresh").click()
            expect(reader).to_contain_text("Previous version")
            expect(draft).to_have_value("Recheck this before approving")
            expect(button(reader, "Submit review")).to_be_disabled()
            expect(button(reader, "Merge")).to_be_disabled()
        else:
            expect(reader).to_contain_text("Merged")
            expect(button(reader, "Merge")).to_have_count(0)
        assert actions[5:] == [("merge", sha)]
        if phone:
            button(reader, "Back to list").press("Enter")
            expect(page.locator('[data-item="46"] button')).to_be_focused()
        button(page, "Issues").click()
        select(51)
        expect(button(reader, "Merge")).to_have_count(0)
        expect(reader.locator("nav button")).to_have_count(2)
        button(reader, "Comments 1").click()
        expect(reader).to_contain_text("<b>focus</b>")
        expect(reader.locator("article b")).to_have_count(0)
        draft.fill("Test with a keyboard")
        button(reader, "Comment").click()
        expect(button(reader, "Comments 2")).to_be_visible()
        capture(page, theme, "issue")
        select(52)
        button(reader, "Link chat").click()
        dialog.locator('button[aria-pressed]').first.click()
        button(dialog, "Save link").click()
        button(reader, "Open linked chat").click()
        expect_draft(composer(page), "Keep this message")
        button(page, "Details").click()
        linked = page.locator('[data-linked="52"]')
        expect(linked).to_be_visible()
        capture(page, theme, "linked")
        # Expanded worker PRs keep their own detail panel and appear only once.
        expect(page.locator('[data-linked="44"]')).to_be_visible()
        button(page, "Show 3 more").click()
        expect(page.locator('[data-pull="44"]')).to_be_visible()
        expect(page.locator('[data-linked="44"]')).to_have_count(0)
        linked.press("Enter")
        expect(reader.locator('[data-detail="52"]')).to_be_visible()
        assert actions[6:] == [("comment", ""), ("link", "")]
        assert not errors


@pytest.mark.parametrize("width,theme", [(320, "light"), (390, "dark"), (1440, "light"), (1440, "dark")])
def test_spanish_portable_without_network(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    url = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(
        viewport={"width": width, "height": 844 if width < 500 else 900}, color_scheme=theme,
        is_mobile=width < 500, has_touch=width < 500, locale="es-ES", reduced_motion="reduce",
        service_workers="block", offline=True,
    )) as context:
        errors = []
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None)
        if width == 320:
            page.add_init_script("""localStorage.setItem('huo-client:appearance:v1',
                JSON.stringify({ui:'xl',contrast:'more'}))""")
        page.goto(url + "#pulls")
        expect(page.locator("[data-item]")).to_have_count(7)
        if width >= 500:
            expect(page.locator('[data-detail="46"]')).to_be_visible()
        capture(page, theme, "offline")
        row = page.locator('[data-item="46"] button')
        if width < 500:
            row.tap()
        else:
            row.press("Enter")
        reader = page.locator(".pr-reader")
        number = reader.locator("h2 span")
        expect(number).to_have_text("#46")
        # React can emit separate text nodes for the hash and number on one line.
        assert number.evaluate("""async e=>{
            await document.fonts.ready
            const range = document.createRange()
            range.selectNodeContents(e)
            return new Set([...range.getClientRects()].map(rect=>rect.top)).size === 1
        }""")
        capture(page, theme, "overview")
        button(reader, "Comentarios 1").click()
        reader.locator("textarea").fill("Revisar el mapa")
        button(reader, "Comentar").click()
        expect(button(reader, "Comentarios 2")).to_be_visible()
        button(reader, "Fusionar").click()
        button(page.get_by_role("dialog"), "Confirmar fusión").click()
        expect(reader).to_contain_text("Fusionada")
        page.reload()
        expect(button(reader, "Comentarios 1")).to_be_visible()
        expect(button(reader, "Fusionar")).to_be_enabled()
        assert not errors
