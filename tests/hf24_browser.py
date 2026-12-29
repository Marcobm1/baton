"""HF-24. Inspect one patch at a time in a signed-in test profile or offline."""

from contextlib import closing
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, review=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, app.state.hf24_advance


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def capture(page, theme, name):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.locator(".rv").evaluate("el=>el.scrollWidth <= el.clientWidth")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-review-{name}.png",
                        animations="disabled")


def open_review(page, base, ctx):
    signed_in(page, base, ctx)
    page.goto(base + "/pilot/#changes/task")
    page.locator(".rv-cell").first.wait_for()


@pytest.mark.parametrize("width,theme", [(w, theme) for w in (390, 1440) for theme in ("light", "dark")])
def test_review_files_lazily_and_annotate(workspace, chromium, width, theme):  # noqa: F811
    base, ctx, _ = workspace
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
            if "/pilot/api/review/" in request.url:
                seen.append((request.method, urlsplit(request.url).path.rsplit("/", 1)[1]))

        page.on("request", record)
        page.on("pageerror", lambda error: errors.append(str(error)))
        open_review(page, base, ctx)
        expect(page.locator(".rv-move").first).to_contain_text("1 / 100")
        assert seen == [("GET", "list"), ("GET", "patch")]
        expect(page.locator(".rv-hunk")).to_have_count(2)
        capture(page, theme, "task")
        if phone:
            button(page, "Changed files").tap()
        else:
            resize = page.get_by_role("separator", name="Resize changed files")
            initial = int(resize.get_attribute("aria-valuenow"))
            resize.press("ArrowLeft")
            expect(resize).to_have_attribute("aria-valuenow", str(initial + 16))
        marker = page.get_by_role("treeitem", name="src/atlas.ts", exact=True)
        expect(marker).to_have_attribute("aria-selected", "true")
        button(page, "Collapse all folders").click()
        expect(marker).to_have_count(0)
        button(page, "Expand all folders").click()
        expect(marker).to_be_visible()
        capture(page, theme, "tree")
        assert len(seen) == 2
        marker.press("Home")
        page.keyboard.press("ArrowRight")
        expect(marker).to_be_focused()
        marker.press("Enter")
        expect(page.locator(".rv-body")).to_be_visible()
        expect(page.locator(".rv-cell[data-kind=remove]")).to_have_count(3)
        button(page, "Hide whitespace changes").click()
        expect(page.locator(".rv-cell[data-kind=remove]")).to_have_count(2)
        button(page, "Show whitespace changes").click()
        if not phone:
            button(page, "Split diff view").click()
            expect(page.locator(".rv-body")).to_have_attribute("data-split", "true")
            capture(page, theme, "split")
            button(page, "Stacked diff view").click()
        button(page, "Next change").click()
        active = page.locator(".rv-ln:focus")
        first = active.get_attribute("data-row")
        page.keyboard.press("Alt+ArrowDown")
        assert active.get_attribute("data-row") != first
        button(page, "Previous change").click()
        expect(active).to_have_attribute("data-row", first)
        page.keyboard.press("Enter")
        draft = page.locator(".rv textarea")
        expect(draft).to_be_focused()
        draft.fill("Check the threshold before release.")
        capture(page, theme, "note")
        draft.press("Control+Enter")
        expect(page.locator("[data-diff-comment-annotation]")).to_have_text("Check the threshold before release.")
        button(page, "Next file").click()
        expect(page.locator(".rv-body")).to_have_attribute("aria-label", "docs/guide.md")
        expect(page.locator("[data-diff-comment-annotation]")).to_have_count(0)
        button(page, "Previous file").click()
        expect(page.locator("[data-diff-comment-annotation]")).to_have_count(1)
        assert seen.count(("GET", "patch")) == 2
        button(page, "Last turn").click()
        expect(page.locator(".rv-move").first).to_contain_text("1 / 3")
        expect(page.locator(".rv-body")).to_be_visible()
        expect(page.locator("[data-diff-comment-annotation]")).to_have_count(0)
        button(page, "Task").click()
        expect(page.locator("[data-diff-comment-annotation]")).to_have_count(1)
        button(page, "Delete comment").focus()
        page.keyboard.press("Enter")
        expect(page.locator("[data-diff-comment-annotation]")).to_have_count(0)
        assert seen.count(("GET", "patch")) == 3
        assert all(method == "GET" for method, _ in seen)
        assert not errors


def test_new_revision_detaches_notes_and_preserves_draft(workspace, chromium):  # noqa: F811
    base, ctx, advance = workspace
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US")) as context:
        page = context.new_page()
        open_review(page, base, ctx)
        line = page.locator(".rv-cell[data-kind=add] button").first
        line.click()
        draft = page.locator(".rv textarea")
        draft.fill("Check the previous snapshot")
        draft.press("Meta+Enter")
        expect(draft).to_have_count(0)
        line.click()
        draft.fill("Keep these unsent words")
        advance("task")
        draft.press("Control+Enter")
        expect(page.locator(".rv-notes")).to_contain_text("Keep these unsent words")
        expect(page.locator(".rv-notes")).to_contain_text("Check the previous snapshot")
        expect(page.locator(".rv-note>button:first-child")).to_have_count(0)
        button(page, "Back to changes").click()
        expect(page.locator(".rv-body")).to_contain_text("release candidate 1")
        expect(page.locator("[data-diff-comment-annotation]")).to_have_count(0)
        # A stale patch request on an uncached file triggers a fresh inventory.
        advance("task")
        button(page, "Next file").click()
        expect(page.locator(".rv-body")).to_have_attribute("aria-label", "docs/guide.md")
        button(page, "Previous file").click()
        expect(page.locator(".rv-body")).to_contain_text("release candidate 2")
        button(page, "Local comments").click()
        expect(page.locator(".rv-note")).to_have_count(2)


def test_open_from_chat_and_task_and_retry(workspace, chromium):  # noqa: F811
    base, ctx, _ = workspace
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US", viewport={"width": 1440, "height": 900})) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        fill_draft(composer(page), "Unsent thread draft")
        page.route("**/pilot/api/review/patch?*", lambda route: route.fulfill(status=503, headers={
            "X-Huo-Build": page.locator('meta[name="huo-build"]').get_attribute("content"),
            "X-Huo-Pilot": page.locator('meta[name="huo-pilot"]').get_attribute("content").split(":")[-1],
        }), times=1)
        button(page, "Review changes").click()
        button(page.locator(".rv"), "Retry").click()
        expect(page.locator(".rv-body")).to_be_visible()
        expect(page.locator(".rv-move").first).to_contain_text("1 / 3")
        page.locator(".rv-ln").first.press("Enter")
        page.locator(".rv textarea").press("Escape")
        expect(page.locator(".rv textarea")).to_have_count(0)
        expect(page.locator(".rv")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator(".rv")).to_have_count(0)
        expect_draft(composer(page), "Unsent thread draft")
        expect(composer(page)).to_be_visible()
        page.goto(base + "/pilot/#tasks/pilot-review")
        button(page, "Review changes").click()
        expect(page.locator(".rv-move").first).to_contain_text("1 / 100")
        page.get_by_role("treeitem", name="data/sample.bin", exact=True).click()
        expect(page.locator(".rv-body")).to_have_count(0)
        expect(page.locator(".rv-code")).to_contain_text("Binary file")


def test_portable_review_stays_offline(chromium):  # noqa: F811
    browser, expect = chromium
    url = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, locale="es-ES", viewport={"width": 390, "height": 844},
                                     is_mobile=True, has_touch=True)) as context:
        page = context.new_page()
        errors = []
        page.on("request", lambda r: errors.append("External request") if r.url.startswith("http") else None)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url + "#changes/turn")
        expect(page.locator(".rv-move").first).to_contain_text("1 / 3")
        button(page, "Tarea").tap()
        expect(page.locator(".rv-move").first).to_contain_text("1 / 100")
        page.locator(".rv-cell[data-kind=add] button").first.tap()
        draft = page.locator(".rv textarea")
        draft.fill("Comprobar el total")
        button(page, "Archivo siguiente").tap()
        expect(page.locator(".rv-body")).to_have_attribute("aria-label", "docs/guide.md")
        button(page, "Archivo anterior").tap()
        expect(draft).to_have_value("Comprobar el total")
        assert page.url.endswith("#changes/task")
        button(page, "Último turno").tap()
        expect(page.locator(".rv-move").first).to_contain_text("1 / 3")
        expect(draft).to_have_count(0)
        page.go_back()
        expect(draft).to_have_value("Comprobar el total")
        draft.press("Control+Enter")
        expect(page.locator("[data-diff-comment-annotation] p")).to_have_text("Comprobar el total")
        button(page, "Archivo siguiente").tap()
        expect(page.locator(".rv-body")).to_have_attribute("aria-label", "docs/guide.md")
        button(page, "Comentarios locales").tap()
        page.locator(".rv-note>button").first.tap()
        expect(page.locator(".rv-body")).to_have_attribute("aria-label", "src/atlas.ts")
        expect(page.locator(".rv-cell[data-kind=add] button").first).to_be_focused()
        assert "Comprobar" not in page.url
        assert not errors
