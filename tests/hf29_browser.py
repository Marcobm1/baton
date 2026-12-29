"""HF-29. Project navigation, dependency editing and disposable repository controls."""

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
    app, preview = rehearsal(tmp_path, projects=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def options(width=1440, theme="dark"):
    return dict(viewport={"width": width, "height": 844 if width < 500 else 900},
                has_touch=width < 500, is_mobile=width < 500, reduced_motion="reduce",
                locale="en-US", color_scheme=theme, service_workers="block")


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def tab(page, name):
    page.locator(f'[data-project-tab="{name}"]').click()


def project(page, name):
    page.locator(f'[data-project-row="{name}"]').press("Enter")


def sample(page):
    page.goto((Path(os.environ["HF04_DIST"]).resolve() / "Huo.html").as_uri() + "#projects")


def fits(page, name):
    assert page.evaluate("""() => [...document.querySelectorAll(
        'html,.projects-pane,.pj-map,.pj-level,.pj-tabs,.pj-trail,.pj-tools,.pj-inspector,.pj-settings,.pj-key'
    )].every(el=>el.scrollWidth <= el.clientWidth+1)""")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"projects-{name}.png", animations="disabled")


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_offline_map_status_and_focus(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda _: errors.append("page"))
        page.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        sample(page)
        name = f"{width}-{theme}"
        find = page.get_by_role("textbox", name="Find projects")
        find.fill("beacon")
        expect(page.locator("[data-project-row]")).to_have_count(1)
        find.press("Escape")
        button(page, "Pin Beacon").press("Enter")
        expect(page.locator("[data-project-row]").first).to_have_attribute("data-project-row", "Beacon")
        button(page, "Unpin Beacon").press("Enter")
        fits(page, name + "-home")
        project(page, "Atlas")
        expect(page.locator("[data-project-back]")).to_be_focused()
        fits(page, name + "-overview")
        tab(page, "map")
        expect(page.locator(".pj-graph > svg path")).to_have_count(8)
        fits(page, name + "-graph")
        blocked = page.locator('[data-step="RL-01"]')
        blocked.tap() if width == 390 else blocked.press("Enter")
        panel = page.locator(".pj-inspector")
        expect(panel).to_contain_text("Review visual snapshots")
        expect(button(panel, "Prepare draft")).to_have_count(0)
        fits(page, name + "-details")
        panel.locator(".pj-dep").first.click()
        expect(panel.locator("#pj-selected")).to_have_text("WS-03")
        button(panel, "Prepare draft").click()
        expect(panel.locator("textarea")).to_have_value(
            "[WS-03] Compare keyboard navigation\nCompare the tab order on desktop and mobile."
            "\n- [x] Check the search field\n- [ ] Check the return shortcut")
        button(panel, "Mark complete").click()
        if width == 390:
            page.keyboard.press("Escape")
            expect(page.locator("[data-inspector-sheet]")).to_have_count(0)
            expect(blocked).to_be_focused()
        expect(blocked).to_have_attribute("data-state", "pjBlocked")
        page.locator('[data-step="WS-04"]').click()
        expect(button(panel, "Prepare draft")).to_have_count(0)
        button(panel, "Mark complete").click()
        if width == 390:
            button(panel, "Close").click()
        expect(blocked).to_have_attribute("data-state", "pjReady")
        button(page, "Task list").click()
        expect(page.locator(".pj-group table")).to_have_count(2)
        fits(page, name + "-table")
        button(page, "STATUS.md").click()
        expect(page.locator(".pj-status pre")).to_contain_text("[x] [WS-04] (Owner)")
        button(page, "Check STATUS.md").click()
        expect(page.locator(".pj-status [role=status]")).to_have_text("Dependencies verified")
        button(page, "View map").click()
        expect(blocked).to_have_attribute("data-state", "pjReady")
        tab(page, "done")
        page.locator('[data-step="WS-01"]').click()
        button(panel, "View task").click()
        expect(page.locator("h1")).to_have_text("Align the workspace")
        page.go_back()
        expect(page.locator('[data-step="WS-04"]')).to_be_visible()
        assert not errors


def test_cycle_edit_add_and_local_scope(chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options())) as context:
        page = context.new_page()
        sample(page)
        project(page, "Atlas")
        tab(page, "map")
        button(page, "Edit task").click()
        page.get_by_role("checkbox", name="RL-03", exact=False).check()
        button(page, "Save").click()
        expect(page.locator(".pj-editor [role=alert]")).to_contain_text("cycle")
        button(page, "Cancel").click()
        button(page, "Add task").click()
        page.get_by_label("Task title").fill("Check new map layout")
        button(page, "Save").click()
        expect(page.locator('[data-step="WS-05"]')).to_contain_text("Check new map layout")
        page.locator("[data-project-back]").click()
        project(page, "Beacon")
        tab(page, "map")
        expect(page.locator('[data-step="AR-02"]')).to_be_visible()
        expect(page.locator('[data-step="WS-05"]')).to_have_count(0)
        page.go_back()
        page.go_back()
        project(page, "Atlas")
        tab(page, "map")
        expect(page.locator('[data-step="WS-05"]')).to_be_visible()
        page.reload()
        expect(page.locator('[data-step="WS-03"]')).to_be_visible()
        expect(page.locator('[data-step="WS-05"]')).to_have_count(0)


@pytest.mark.parametrize("width", [320, 820, 1920])
def test_large_text_fit(chromium, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width), contrast="more")) as context:
        page = context.new_page()
        page.add_init_script('if(window===top)localStorage.setItem("huo-client:appearance:v1",'
                             'JSON.stringify({palette:"huo",ui:"xl",chat:"xl"}))')
        sample(page)
        project(page, "Atlas")
        for section in ("overview", "map", "repository"):
            tab(page, section)
            if section == "repository":
                expect(button(page, "Create key")).to_be_visible()
            fits(page, f"xl-{width}-{section}")


@pytest.mark.parametrize("width", [390, 1440])
def test_project_settings_are_scoped(workspace, chromium, width):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(width))) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        errors, writes = [], []

        def observe(request):
            if request.method == "POST":
                if request.url == base + "/pilot/api/projects":
                    writes.append(request.post_data_json)
                else:
                    errors.append("unexpected write")

        page.on("request", observe)
        page.on("pageerror", lambda _: errors.append("page"))
        page.on("console", lambda msg: errors.append("log") if "DEMO_" in msg.text or "demo-" in msg.text else None)
        field = composer(page)
        fill_draft(field, "Keep my unsent draft")
        # Navigation shortcuts stay out of an active editor.
        button(page, "Quick switch").press("Alt+p")
        project(page, "Atlas")
        tab(page, "repository")
        settings = page.locator(".pj-settings")
        expect(button(page, "Create key")).to_be_visible()
        fits(page, f"settings-{width}")
        controls = settings.locator("select")
        controls.nth(0).select_option("claude-code")
        controls.nth(1).select_option("high")
        controls.nth(2).select_option("copy")
        button(page, "Save").click()
        expect(settings.get_by_role("status")).to_have_text("Changes saved")
        button(page, "Create key").click()
        key = page.locator('[data-key-name="DEMO_MAP"]')
        expect(key).to_contain_text("v1")
        button(key, "Rotate key DEMO_MAP").click()
        button(key, "Confirm").click()
        expect(key).to_contain_text("v2")
        page.locator("[data-project-back]").click()
        project(page, "Beacon")
        tab(page, "repository")
        expect(settings).to_contain_text("No project keys")
        expect(controls.first).to_have_value("")
        expect(key).to_have_count(0)
        page.locator("[data-project-back]").click()
        project(page, "Atlas")
        tab(page, "repository")
        expect(controls.first).to_have_value("claude-code")
        expect(controls.nth(2)).to_have_value("copy")
        expect(key).to_contain_text("v2")
        tab(page, "overview")
        page.locator('[data-project-thread="pilot-empty"]').click()
        expect(page.locator(".dock")).to_contain_text("Opus")
        assert "DEMO_MAP" not in page.locator("body").inner_text()
        assert "DEMO_MAP" not in page.evaluate("JSON.stringify([localStorage,sessionStorage])")
        page.go_back()
        page.locator('[data-project-thread="pilot-a"]').click()
        expect_draft(composer(page), "Keep my unsent draft")
        page.go_back()
        tab(page, "repository")
        button(key, "Delete key DEMO_MAP").click()
        button(key, "Cancel").click()
        expect(key).to_contain_text("v2")
        button(key, "Delete key DEMO_MAP").click()
        button(key, "Confirm").click()
        expect(key).to_have_count(0)
        assert [r["action"] for r in writes] == ["read", "defaults", "create", "rotate", "read", "read", "read", "remove"]
        assert not any("value" in r for r in writes)
        assert not errors


def test_concurrent_settings_require_explicit_reload(workspace, chromium):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options())) as context:
        one = context.new_page()
        signed_in(one, base, ctx)
        two = context.new_page()
        for page in (one, two):
            page.goto(base + "/pilot/#p/sample/atlas?tab=repository")
            expect(button(page, "Create key")).to_be_visible()
        button(one, "Create key").click()
        expect(one.locator("[data-key-name]")).to_contain_text("v1")
        button(two, "Create key").click()
        expect(two.locator(".pj-settings [role=alert]")).to_contain_text("changed elsewhere")
        button(two, "Reload settings").click()
        expect(two.locator("[data-key-name]")).to_contain_text("v1")
        expect(two.locator("[data-key-name]")).to_have_count(1)


@pytest.mark.parametrize("width", [390, 1440])
def test_only_explicit_review_can_open_an_empty_draft(chromium, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width))) as context:
        page = context.new_page()
        writes = []
        page.on("request", lambda r: writes.append("write") if r.method != "GET" else None)
        sample(page)
        project(page, "Atlas")
        tab(page, "map")
        page.locator('[data-step="WS-03"]').click()
        button(page, "Prepare draft").click()
        text = page.locator(".pj-draft textarea").input_value()
        button(page, "Open draft in chat").click()
        # The rich editor renders Markdown checklists as accessible checkboxes.
        lines = text.splitlines()
        expect(composer(page).locator("p")).to_have_text([*lines[:2], lines[2][6:], lines[3][6:]])
        checks = composer(page).get_by_role("checkbox")
        expect(checks).to_have_count(2)
        expect(checks.first).to_be_checked()
        expect(checks.last).not_to_be_checked()
        assert composer(page).locator("li[data-checked]").evaluate_all("""items => items.every(item => {
            const box = item.querySelector("input").getBoundingClientRect();
            const text = item.querySelector("p").getBoundingClientRect();
            return text.left > box.right && box.bottom > text.top && box.top < text.bottom;
        })""")
        assert page.url.endswith("#chat/pilot-empty") and "WS-03" not in page.url
        fill_draft(composer(page), "A different draft")
        page.go_back()
        page.locator('[data-step="WS-03"]').click()
        button(page, "Prepare draft").click()
        button(page, "Open draft in chat").click()
        expect(page.locator(".pj-draft [role=alert]")).to_contain_text("already has work")
        if width == 390:
            button(page.locator(".pj-inspector"), "Close").click()
        tab(page, "overview")
        page.locator('[data-project-thread="pilot-empty"]').click()
        expect_draft(composer(page), "A different draft")
        assert not writes
