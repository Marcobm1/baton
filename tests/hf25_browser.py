"""HF-25. Git is scoped to the rehearsal, never the active installation."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, git=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, app.state.hf25_root


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def capture(page, theme, step):
    assert page.evaluate("""() => [...document.querySelectorAll('html,.git-page,.git-strip,.git-dialog')]
        .every(el=>el.scrollWidth <= el.clientWidth+1)""")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-git-{step}.png",
                        animations="disabled")


@pytest.mark.parametrize("width,theme", [(w, theme) for w in (390, 1440) for theme in ("light", "dark")])
def test_git_workspace(workspace, chromium, width, theme):  # noqa: F811
    base, ctx, root = workspace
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
            if request.method == "POST" and request.url.endswith("/pilot/api/git"):
                actions.append(request.post_data_json["action"])

        page.on("request", record)
        page.on("pageerror", lambda error: errors.append(str(error)))
        signed_in(page, base, ctx)
        fill_draft(composer(page), "Keep this message")
        trigger = page.locator(".git-strip .git-trigger")
        expect(trigger).to_contain_text("layout")
        trigger.press("Enter")
        expect(page.get_by_role("searchbox", name="Search branches")).to_be_focused()
        expect(page.locator(".git-ref").filter(has_text="main")).to_be_disabled()
        capture(page, theme, "picker")
        page.keyboard.press("Escape")
        expect(trigger).to_be_focused()
        button(page, "Git workspace").click()
        button(page, "New worktree").click()
        dialog = page.get_by_role("dialog")
        name = dialog.get_by_role("textbox")
        name.fill("../outside")
        expect(button(dialog, "New worktree")).to_be_disabled()
        name.fill("work/legend")
        dialog.locator("select").select_option("main")
        capture(page, theme, "create")
        assert not actions
        button(dialog, "New worktree").click()
        check = button(page, "Check maps")
        expect(check).to_be_disabled()
        button(page, "Set up worktree").click()
        button(dialog, "Cancel").click()
        assert actions == ["copy"]
        button(page, "Set up worktree").click()
        button(dialog, "Simulate").click()
        expect(button(page, "Retry")).to_be_visible()
        expect(check).to_be_disabled()
        capture(page, theme, "failed")
        button(page, "Retry").click()
        button(dialog, "Simulate").click()
        expect(check).to_be_enabled()
        check.click()
        button(dialog, "Simulate").click()
        expect(page.locator(".git-count span")).to_have_text("1")
        assert actions == ["copy", "setup", "setup", "script"]
        button(page, "Remove worktree").click()
        button(dialog, "Remove worktree").click()
        expect(page.locator(".git-page .git-trigger")).to_contain_text("layout")
        assert not (root / "atlas-copy").exists()

        button(page, "Commit").click()
        dialog.get_by_role("checkbox", name="src/atlas.ts").click()
        dialog.get_by_role("textbox").fill("Update guide")
        capture(page, theme, "commit")
        button(dialog, "Commit").click()
        expect(page.locator(".git-line")).to_have_count(2)
        expect(page.locator(".git-line").first).to_contain_text("src/atlas.ts")
        expect(page.locator(".git-line").last).to_contain_text("Update guide")
        button(page, "Work folder").click()
        expect(page.locator(".git-line")).to_contain_text("no Git repository")
        expect(page.locator(".git-toolbar")).to_have_count(0)
        button(page, "Beacon").click()
        branch = page.locator(".git-page .git-trigger")
        expect(branch).to_contain_text("arrivals")
        branch.click()
        page.get_by_role("searchbox", name="Search branches").fill("gate seven")
        button(page, "New branch").click()
        expect(dialog.get_by_role("textbox")).to_have_value("gate-seven")
        button(dialog, "Create branch").click()
        expect(branch).to_contain_text("gate-seven")
        branch.click()
        page.get_by_role("searchbox", name="Search branches").fill("MAIN")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        button(dialog, "Switch branch").click()
        expect(branch).to_contain_text("main")
        assert actions == ["copy", "setup", "setup", "script", "remove", "commit", "create", "switch"]
        page.goto(base + "/pilot/#chat/pilot-a")
        expect_draft(composer(page), "Keep this message")
        expect(trigger).to_contain_text("layout")
        assert not errors


def test_git_stale_selection_needs_review(workspace, chromium):  # noqa: F811
    base, ctx, root = workspace
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US")) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        button(page, "Git workspace").click()
        button(page, "Commit").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("textbox").fill("Keep my draft")
        (root / "atlas/docs/guide.md").write_text("Edited after opening the dialog", encoding="utf-8")
        button(dialog, "Commit").click()
        expect(page.locator(".git-error")).to_contain_text("Git changed")
        button(page, "Refresh Git status").click()
        button(page, "Beacon").click()
        expect(page.locator(".git-trigger")).to_contain_text("arrivals")
        button(page, "Atlas").click()
        button(page, "Commit").click()
        expect(dialog.get_by_role("textbox")).to_have_value("Keep my draft")
        expect(dialog.get_by_role("checkbox", name="Include all files")).not_to_be_checked()
        expect(button(dialog, "Commit")).to_be_disabled()
        page.keyboard.press("Escape")


def test_portable_git_stays_offline(chromium):  # noqa: F811
    browser, expect = chromium
    url = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, locale="es-ES", viewport={"width": 390, "height": 844},
                                     is_mobile=True, has_touch=True)) as context:
        page = context.new_page()
        errors = []
        page.on("request", lambda r: errors.append("External request") if r.url.startswith("http") else None)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url + "#git/atlas")
        button(page, "Nueva copia aislada").tap()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("textbox").fill("mapa")
        button(dialog, "Nueva copia aislada").tap()
        button(page, "Preparar copia").tap()
        button(dialog, "Simular").tap()
        expect(button(page, "Reintentar")).to_be_visible()
        button(page, "Copia local").tap()
        expect(page.locator(".git-trigger")).to_contain_text("layout")
        expect(page.locator(".git-heading small")).to_have_text("2")
        assert not errors
