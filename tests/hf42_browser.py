"""Use the signed candidate and a real disposable browser profile. No installed apps."""

from contextlib import closing
from urllib.parse import urlsplit

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import capture, released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf33_browser import options
from hf39_browser import MINIMAL, preload
from hf40_browser import RECEIPT, SEND, device, ready
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


@pytest.fixture
def desktop(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, desktop=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, preview


@pytest.fixture
def mobile(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, mobile=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, preview


@pytest.mark.parametrize("width,theme", [(w, t) for w in (390, 1440) for t in ("dark", "light")])
def test_review_the_four_states_on_the_signed_candidate(chromium, desktop, width, theme):  # noqa: F811
    base, ctx, _ = desktop
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme, "en-US"))) as context:
        page = context.new_page()
        unexpected = []
        page.on("pageerror", lambda error: unexpected.append(error.name))

        def record(request):
            if request.method != "GET" and request.url != base + "/login":
                unexpected.append("write")
            if urlsplit(request.url).netloc != urlsplit(base).netloc:
                unexpected.append("other origin")

        page.on("request", record)
        signed_in(page, base, ctx)

        review_states(page, base, ctx.t, expect, width, theme, "rc")
        assert not unexpected


def review_states(page, base, t, expect, width, theme, prefix):
    """The owner should be able to reproduce the same four views as the candidate."""
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    button(t["pilot_details"]).press("Enter")
    worker = page.locator("[data-worker=pilot-keys]")
    expect(worker).to_be_visible()
    capture(page, prefix + "-chat", theme)
    worker.press("Enter")
    expect(page.get_by_text("Restored keyboard focus", exact=False).first).to_be_visible()
    capture(page, prefix + "-worker", theme)
    page.reload()
    composer(page).wait_for()
    if width == 390:
        button(t["pilot_open"]).tap()
        page.locator(".row-tools [aria-haspopup=menu]").first.tap()
        page.get_by_role("menuitem", name=t["pilot_preview"]).tap()
    else:
        button(t["pilot_filter"]).focus()
        page.keyboard.press("Tab")
    expect(page.locator("[data-preview=pilot-a]")).to_be_visible()
    capture(page, prefix + "-history", theme)
    page.goto(base + "/pilot/?thread=pilot-empty")
    composer(page).wait_for()
    button(t["pilot_modelDetails"]).press("Enter")
    page.locator('[data-provider-id="codex"]').first.click()
    expect(page.locator('[data-model-id="Astra"]').first).to_be_visible()
    capture(page, prefix + "-picker", theme)
    page.keyboard.press("Escape")
    expect(page.locator('[data-model-id="Astra"]')).to_have_count(0)


@pytest.mark.parametrize("target", ["/", "/pilot/?thread=pilot-b"])
def test_offline_start_recovers_into_classic_on_rollback(chromium, mobile, target):  # noqa: F811
    base, ctx, preview = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device())) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        ready(page)
        writes = []
        page.on("request", lambda r: writes.append((r.method, urlsplit(r.url).path)) if r.method != "GET" else None)
        context.set_offline(True)
        page.goto(base + target)
        expect(page.locator("#retry")).to_be_visible()
        assert "All 160 maps passed" not in page.locator("body").inner_text()
        assert page.evaluate("caches.keys()") == []
        preview.rollback()
        context.set_offline(False)
        expect(page.locator("[data-chat-root]")).to_be_visible()
        expect(page.locator('a[href^="/pilot/"]')).to_have_count(0)
        assert urlsplit(page.url).path == "/chat"
        if target != "/":
            expect(page.locator("[data-chat-title]")).to_contain_text("Release notes")
            expect(page.locator("[data-log] .msg-assistant").last).to_contain_text("Readers can switch")
            capture(page, "rc-recovered", "dark")
        # Classic chat tries to mark its row read. The isolated origin blocks
        # that endpoint. In particular no message, receipt or job may replay.
        assert set(writes) <= {("POST", "/api/workspace/marks")}


def test_reactivation_drops_only_the_old_receipt(chromium, mobile, released):  # noqa: F811
    base, ctx, preview = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device())) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        ready(page)
        page.evaluate("""localStorage.setItem('huo-client:draft:v1:history:pilot-a',
            JSON.stringify({at:Date.now(),text:''}))""")
        page.reload()
        fill_draft(composer(page), "Review after the update")
        context.set_offline(True)
        page.locator(SEND).click()
        expect(page.locator('[data-mobile-delivery="waiting"]')).to_be_visible()
        key = "huo-client:mobile-receipt:v1:pilot-a"
        saved = page.evaluate("key=>JSON.parse(sessionStorage.getItem(key))", key)
        assert saved["scope"]
        page.goto("about:blank")
        preview.rollback()
        assert preview.activate(*released)
        context.set_offline(False)
        sent = []
        page.on("request", lambda r: sent.append(r.post_data) if r.url.endswith(RECEIPT) else None)
        page.goto(base + "/pilot/?thread=pilot-a")
        expect_draft(composer(page), "Review after the update")
        page.wait_for_function("key=>sessionStorage.getItem(key)===null", arg=key)
        assert not sent
        page.locator(SEND).click()
        expect(page.locator(".timeline")).to_contain_text("Review after the update")
        assert len(sent) == 1 and sent[0] != "pilot-a:" + saved["once"]


@pytest.mark.parametrize("width,theme", [(w, t) for w in (390, 1440) for t in ("dark", "light")])
def test_legacy_shell_keeps_a_background_draft_on_rollback(chromium, desktop, width, theme):  # noqa: F811
    base, ctx, preview = desktop
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme, "en-US"))) as context:
        page = context.new_page()
        preload(page, MINIMAL)
        signed_in(page, base, ctx)
        page.keyboard.press("F10")
        expect(page.locator('.win-update[data-state="legacy"]')).to_be_visible()
        page.keyboard.press("Escape")
        fill_draft(composer(page), "Keep this in A")
        page.locator('.dock input[type=file]').first.set_input_files(
            {"name": "local.txt", "mimeType": "text/plain", "buffer": b"private attachment"})
        expect(page.locator(".draft-files")).to_contain_text("local.txt")

        def select(thread):
            if width == 390:
                page.get_by_role("button", name="Show conversations", exact=True).tap()
            page.locator(f'[data-sidebar-row="pilot-{thread}"]').press("Enter")

        select("b")
        expect(page.locator(".timeline")).to_contain_text("Readers can switch")
        preview.rollback()
        page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
        notice = page.locator(".preview-notice")
        expect(notice).to_contain_text("preview or session changed")
        with context.expect_page() as opened:
            notice.get_by_role("button", name="Reopen preview").press("Enter")
        classic = opened.value
        expect(classic.locator("[data-chat-title]")).to_contain_text("Release notes")
        assert classic.evaluate("!window.opener && !document.referrer")
        classic.close()
        select("a")
        expect_draft(composer(page), "Keep this in A")
        expect(page.locator(".timeline")).to_have_count(0)
        expect(page.locator(".sample-send")).to_have_count(0)
        composer(page).focus()
        capture(page, "rc-local", theme)
        page.locator(".draft-preview").click()
        expect(page.locator(".attachment-viewer pre")).to_have_text("private attachment")
        assert "Keep this in A" not in page.evaluate("JSON.stringify(sent)")
        assert "local.txt" not in page.evaluate("JSON.stringify(sent)")
