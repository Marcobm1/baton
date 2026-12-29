"""Signed-in HF-22 rehearsal. Only the test process can enable or roll back the client."""

from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import parse_qs, urlsplit

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_package import pack
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


@pytest.fixture(scope="module")
def released(tmp_path_factory):
    if folder := os.environ.get("HF22_PACKAGE"):
        return Path(folder), os.environ["HF22_DIGEST"]
    dist = Path(os.environ["HF04_DIST"]).resolve(strict=True)
    package = tmp_path_factory.mktemp("hf22") / "release"
    revision = subprocess.check_output(["git", "-C", str(dist.parent), "rev-parse", "HEAD"], text=True).strip()
    digest = pack(dist, package, revision=revision, lockfile=dist.parent / "package-lock.json")
    return package, digest


@pytest.fixture
def workspace(tmp_path, released):
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, preview


def signed_in(page, base, ctx):
    page.goto(base + "/pilot/?thread=pilot-a")
    assert urlsplit(page.url).path == "/login"
    page.locator("#access-key").fill(ctx.access_key)
    page.locator("#access-key").press("Enter")
    composer(page).wait_for()
    assert urlsplit(page.url).path == "/pilot/"


def capture(page, name, theme):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-integrated-{name}.png",
                        animations="disabled")


@pytest.mark.parametrize("width,theme", [(w, theme) for w in (390, 1440) for theme in ("light", "dark")])
def test_signed_in_navigation_and_fallback(workspace, chromium, width, theme):  # noqa: F811
    base, ctx, preview = workspace
    browser, expect = chromium
    phone = width == 390
    seen, errors = [], []
    with closing(browser.new_context(
        viewport={"width": width, "height": 844 if phone else 900}, color_scheme=theme,
        is_mobile=phone, has_touch=phone, locale="en-US", service_workers="block", reduced_motion="reduce",
    )) as context:
        def record(request):
            if not request.url.startswith(base + "/"):
                errors.append("Unexpected origin")
            seen.append((request.method, urlsplit(request.url).path, request.resource_type))

        context.on("request", record)
        context.on("weberror", lambda error: errors.append(str(error.error)))
        page = context.new_page()
        page.on("websocket", lambda socket: errors.append("Unexpected socket"))
        signed_in(page, base, ctx)
        expect(page.locator("main header")).to_contain_text("Layout and keyboard navigation")
        expect(page.locator(".timeline")).to_contain_text("All 160 maps passed")
        assert not any(path.startswith("/static/chat") or path.endswith("diagram.html") for _, path, _ in seen)
        if not phone:
            assert page.locator(".places-trigger img").evaluate("img => img.complete && img.naturalWidth > 0")
            expect(page.locator(".classic-label")).to_be_visible()
        capture(page, "pilot", theme)

        def get(label):
            return page.get_by_role("button", name=label, exact=True)

        get("Details").click()
        expect(page.locator('[data-worker="pilot-access"]')).to_be_visible()
        page.keyboard.press("Escape")
        documents = sum(kind == "document" for _, _, kind in seen)
        for key in ["b", "a"]:
            if phone:
                get("Show conversations").click()
            page.locator(f'[data-sidebar-row="pilot-{key}"]').press("Enter")
            expect(page.locator(".timeline")).to_contain_text(
                "All 160 maps passed" if key == "a" else "Readers can switch conversations")
        assert sum(kind == "document" and not path.endswith("diagram.html") for _, path, kind in seen) == documents
        assert [(verb, path) for verb, path, _ in seen if verb != "GET"] == [("POST", "/login")]
        get("Open classic chat").press("Enter")
        expect(page.locator("[data-chat-root]")).to_be_visible()
        expect(page.locator("[data-chat-title]")).to_contain_text("Layout and keyboard navigation")
        expect(page.locator("[data-log] .msg-assistant").last).to_contain_text("All 160 maps passed")
        assert urlsplit(page.url).path == "/chat"
        assert parse_qs(urlsplit(page.url).query)["thread"] == ["pilot-a"]
        expect(page.locator("#root .timeline")).to_have_count(0)
        capture(page, "classic", theme)
        page.locator("[data-chat-menu] > summary").click()
        link = page.get_by_role("menuitem", name="Try the chat preview")
        expect(link).to_have_attribute("href", "/pilot/?thread=pilot-a")
        expect(link).to_have_attribute("target", "_blank")
        page.keyboard.press("Escape")
        page.go_back()
        expect(composer(page)).to_be_visible()
        expect(page.locator(".timeline")).to_contain_text("All 160 maps passed")
        assert urlsplit(page.url).fragment == "chat/pilot-a"
        preview.rollback()
        page.reload()
        expect(page.locator("[data-chat-root]")).to_be_visible()
        assert urlsplit(page.url).path == "/chat"
        expect(page.locator('a[href^="/pilot/"]')).to_have_count(0)
        assert not errors


def test_a_stale_tab_keeps_its_draft_and_local_attachment(workspace, chromium):  # noqa: F811
    base, ctx, preview = workspace
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US", service_workers="block")) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        field = composer(page)
        fill_draft(field, "Private draft")
        page.locator('.dock input[type=file]').first.set_input_files(
            {"name": "local.txt", "mimeType": "text/plain", "buffer": b"private"})
        expect(page.locator(".draft-files")).to_contain_text("local.txt")
        preview.rollback()
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        notice = page.locator(".preview-notice")
        expect(notice).to_contain_text("preview or session changed")
        with context.expect_page() as opened:
            notice.get_by_role("button", name="Reopen preview").click()
        fallback = opened.value
        expect(fallback.locator("[data-chat-root]")).to_be_visible()
        assert urlsplit(fallback.url).path == "/chat"
        assert parse_qs(urlsplit(fallback.url).query)["thread"] == ["pilot-a"]
        fallback.close()
        expect_draft(field, "Private draft")
        expect(page.locator(".draft-files")).to_contain_text("local.txt")
        capture(page, "protected", "light")


def test_script_failure_has_an_authenticated_escape_link(workspace, chromium):  # noqa: F811
    base, ctx, _ = workspace
    browser, expect = chromium
    with closing(browser.new_context(java_script_enabled=False, service_workers="block")) as context:
        page = context.new_page()
        page.goto(base + "/pilot/?thread=pilot-b")
        page.locator("#access-key").fill(ctx.access_key)
        page.locator("#access-key").press("Enter")
        link = page.get_by_role("link", name="Open classic chat")
        expect(link).to_be_visible()
        expect(link).to_have_attribute("href", "/chat?thread=pilot-b")
        link.click()
        expect(page.locator("[data-chat-root]")).to_be_attached()
        assert urlsplit(page.url).path == "/chat"


def test_measure_manually(workspace, chromium):  # noqa: F811
    if not (report := os.environ.get("HF22_MEASURE")):
        pytest.skip("Set HF22_MEASURE to the local JSON output path to record timing samples")
    from hf22_measure import measure
    base, ctx, _ = workspace
    browser, _ = chromium
    with closing(browser.new_context(service_workers="block")) as context:
        signed_in(context.new_page(), base, ctx)
        cookies = {c["name"]: c["value"] for c in context.cookies(base) if c["httpOnly"]}
    data = measure(browser, base, cookies)
    Path(report).write_text(json.dumps(data, indent=2), encoding="utf-8")
