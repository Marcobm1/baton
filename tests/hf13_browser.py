"""HF-13 exercises the real editor, with only local, synthetic submissions."""

from base64 import b64decode
from contextlib import closing
import os
from pathlib import Path

import pytest

from hf04_browser import origin  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def _paste(field, text):
    field.focus()
    field.evaluate("""(e,text)=>{
        const data = new DataTransfer();
        data.setData("text/plain",text);
        data.setData("text/html",'<img src="https://invalid.test/image" onerror="alert(1)">');
        e.dispatchEvent(new ClipboardEvent("paste",{clipboardData:data,bubbles:true,cancelable:true}));
    }""", text)


def _attach(page):
    page.locator('.dock input[type="file"]').set_input_files(
        {"name": "local-notes.txt", "mimeType": "text/plain", "buffer": b"private attachment"},
    )


def _options(page):
    _button(page, "Draft options").click()


def _enable(page):
    _options(page)
    page.get_by_role("checkbox", name="Remember text on this device for 7 days").check()
    page.keyboard.press("Escape")


@pytest.fixture
def offline(chromium, request):  # noqa: F811
    browser, expect = chromium
    width, height, theme = getattr(request, "param", (1440, 900, "dark"))
    sample = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, locale="en-US", service_workers="block", color_scheme=theme,
                                     viewport={"width": width, "height": height}, is_mobile=width <= 390,
                                     has_touch=width <= 390, reduced_motion="reduce")) as context:
        errors = []
        context.on("request", lambda r: errors.append(r.url) if r.url.split("#")[0] != sample else None)
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if "Content Security Policy" in msg.text else None)
        page.goto(sample+"#chat/pilot-empty")
        expect(composer(page)).to_be_visible()
        yield page, expect
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert not errors


@pytest.mark.parametrize("offline", [(w, h, theme) for w, h in ((390, 844), (1440, 900), (1920, 1032))
                                     for theme in ("light", "dark")], indirect=True)
def test_rich_paste_reference_and_promotion(offline):
    page, expect = offline
    field = composer(page)
    send = _button(page, "Add to sample chat in this tab")
    expect(send).to_be_disabled()
    field.evaluate("e=>window.original=e")
    _paste(field, "Check **navigation**\r\nand at least one path")
    expect(field.locator("strong")).to_contain_text("navigation")
    expect(field.locator("img")).to_have_count(0)
    _options(page)
    _button(page, "docs/navigation.md").click()
    expect(field.locator("[data-composer-mention]")).to_have_text("@docs/navigation.md")
    _attach(page)
    expect(page.locator(".draft-files")).to_contain_text("local-notes.txt")
    expect(page.locator(".dock")).to_have_attribute("data-draft-state", "new")
    assert send.evaluate("e=>e.getBoundingClientRect().right<=innerWidth")
    send.click()
    expect(page.locator(".dock")).to_have_attribute("data-draft-state", "saved")
    assert field.evaluate("e=>e===window.original")
    expect_draft(field, "")
    expect(page.locator(".draft-files")).to_have_count(0)
    assert page.locator("article .body").text_content() == (
        "Check **navigation**\nand at least one path @docs/navigation.md \n[local-notes.txt]"
    )
    field.press("Control+z")
    expect_draft(field, "")
    _options(page)
    _button(page, "Quote last message").click()
    fill_draft(field, "Review it")
    field.press("Control+Enter")
    expect(page.locator("article")).to_have_count(2)
    assert page.locator("article .body").last.text_content().startswith("> Check **navigation**\n> and")
    assert field.evaluate("e=>e===window.original")
    assert not page.evaluate("Object.keys(localStorage).some(k=>k.includes(':draft:'))")


def test_failed_send_ime_retry_and_file_ownership(offline):
    page, expect = offline
    field = composer(page)
    fill_draft(field, "Review")
    field.press("Shift+Enter")
    field.press_sequentially("line 2")
    _attach(page)
    field.dispatch_event("compositionstart")
    field.evaluate("""e=>e.dispatchEvent(new KeyboardEvent('keydown',
      {key:'Enter',isComposing:true,ctrlKey:true,keyCode:229,bubbles:true}))""")
    field.dispatch_event("compositionend")
    expect(page.locator("article")).to_have_count(0)
    expect_draft(field, "Review\nline 2")
    _enable(page)
    page.locator('[data-sidebar-row="pilot-b"]').press("Enter")
    expect(page.locator("article")).to_have_count(2)
    expect(page.locator(".draft-files")).to_have_count(0)
    page.locator('[data-sidebar-row="pilot-empty"]').press("Enter")
    expect(page.locator(".draft-files")).to_contain_text("local-notes.txt")
    page.evaluate("""() => {window.read=File.prototype.text; File.prototype.text=async()=>{throw Error("disk")}}""")
    field.press("Control+Enter")
    expect(page.get_by_role("alert")).to_contain_text("Could not add")
    expect_draft(field, "Review\nline 2")
    expect(page.locator(".draft-files")).to_contain_text("local-notes.txt")
    page.evaluate("() => {File.prototype.text=window.read}")
    field.press("Control+Enter")
    expect(page.locator("article")).to_have_count(1)
    expect_draft(field, "")
    page.locator('[data-sidebar-row="pilot-b"]').press("Enter")
    expect(page.locator("article")).to_have_count(2)
    page.locator('[data-sidebar-row="pilot-empty"]').press("Enter")
    expect(page.locator("article .body")).to_contain_text("local-notes.txt")
    page.reload()
    expect_draft(field, "")
    expect(page.locator("article")).to_have_count(0)


@pytest.mark.parametrize("offline", [(390, 844, "light"), (1440, 900, "dark")], indirect=True)
def test_plain_fallback_and_paste_files(offline):
    page, expect = offline
    field = composer(page)
    source = 'Use @"docs/file name.md" and **bold** text'
    _paste(field, source)
    plain = page.locator("textarea")
    toggle = page.get_by_role("checkbox", name="Plain text editor")
    # Switching editors closes the popover and removes the checkbox. Check
    # the editor immediately and the saved toggle state on the next open.
    _options(page)
    expect(toggle).to_be_checked(checked=False)
    toggle.click()
    expect(toggle).to_be_hidden()
    expect(field).to_have_count(0)
    expect(plain).to_have_value(source)
    plain.press("End")
    _paste(plain, "\nnext")
    expect(plain).to_have_value(source + "\nnext")
    _options(page)
    expect(toggle).to_be_checked()
    toggle.click()
    expect(toggle).to_be_hidden()
    expect(plain).to_have_count(0)
    expect(field.locator("strong")).to_contain_text("bold")
    expect_draft(field, source.replace("**", "") + "\nnext")
    _options(page)
    expect(toggle).to_be_checked(checked=False)
    page.keyboard.press("Escape")
    expect(toggle).to_be_hidden()
    for kind in ("paste", "drop"):
        field.evaluate("""(e,kind)=>{
            const data=new DataTransfer();
            data.items.add(new File(['file'], kind+'.txt'));
            const init={clipboardData:data,dataTransfer:data,bubbles:true,cancelable:true};
            e.dispatchEvent(kind==='drop'?new DragEvent(kind,init):new ClipboardEvent(kind,init));
        }""", kind)
        expect(page.locator(".draft-files")).to_contain_text(kind+".txt")
    _button(page, "Remove paste.txt").click()
    expect(page.locator(".draft-files")).to_have_text("drop.txt")
    if page.viewport_size["width"] == 390:
        _options(page)
    _button(page, "Clear draft").click()
    expect_draft(field, "")
    expect(page.locator(".draft-files")).to_have_count(0)


def test_relaunch_conflict_and_local_only(origin, chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(locale="en-US")) as context:
        page = context.new_page()
        page.goto(origin+"#chat/pilot-a")
        field = composer(page)
        expect(page.locator(".sample-send")).to_have_count(0)
        fill_draft(field, "saved")
        _enable(page)
        _attach(page)
        fill_draft(field, "relaunch")
        page.evaluate("dispatchEvent(new PageTransitionEvent('pagehide'))")
        assert "local-notes" not in page.evaluate("JSON.stringify(localStorage)")
        page.close()
        first, second = context.new_page(), context.new_page()
        for tab in (first, second):
            tab.goto(origin+"#chat/pilot-a")
            expect_draft(composer(tab), "relaunch")
            expect(tab.locator(".draft-files")).to_have_count(0)
            expect(tab.locator(".draft-note")).to_contain_text("Draft restored")
        _attach(second)
        fill_draft(composer(first), "first edit")
        first.evaluate("dispatchEvent(new PageTransitionEvent('pagehide'))")
        expect(second.locator(".draft-note")).to_contain_text("Another tab")
        fill_draft(composer(second), "second edit")
        _button(second, "Save mine").click()
        expect(first.locator(".draft-note")).to_contain_text("Another tab")
        expect_draft(composer(first), "first edit")
        _button(first, "Use other version").click()
        expect_draft(composer(first), "second edit")
        expect(second.locator(".draft-files")).to_contain_text("local-notes.txt")
        _button(first, "Clear draft").click()
        expect(second.locator(".draft-note")).to_contain_text("Another tab")
        _button(second, "Use other version").click()
        expect_draft(composer(second), "")
        expect(second.locator(".draft-files")).to_contain_text("local-notes.txt")
        first.reload()
        expect_draft(composer(first), "")


@pytest.mark.parametrize("offline", [(320, 620, "light"), (390, 844, "dark"), (1440, 900, "light")], indirect=True)
def test_reference_keyboard_touch_and_growth(offline):
    page, expect = offline
    width = page.viewport_size["width"]
    if width == 320:
        page.evaluate("""localStorage.setItem("huo-client:appearance:v1",
            JSON.stringify({ui:"xl",contrast:"more"}))""")
    page.goto(page.url.split("#")[0]+"#chat/pilot-a")
    page.reload()
    field = composer(page)
    expect(page.locator("article").last).to_contain_text("All 160 maps passed")
    field.press_sequentially("See @")
    options = page.locator("#draft-paths")
    expect(options.get_by_role("option")).to_have_count(2)
    if width <= 390:
        options.get_by_role("option", name="src/shortcuts.ts").tap()
    else:
        field.press("Escape")
        expect(options).to_have_count(0)
        field.press("Backspace")
        field.press_sequentially("@")
        expect(options).to_be_visible()
        field.press("ArrowDown")
        field.press("Enter")
    expect(field.locator("[data-composer-mention]")).to_have_text("@src/shortcuts.ts")
    _paste(field, "\n- First\n- Second\n- Third")
    _attach(page)
    expect(field.locator("li")).to_have_count(3)
    page.wait_for_function("""() => {
        const last=[...document.querySelectorAll('article .body')].at(-1);
        return last.getBoundingClientRect().bottom<=document.querySelector('.dock').getBoundingClientRect().top;
    }""")
    assert page.locator(".tools").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    _options(page)
    expect(page.get_by_role("checkbox", name="Plain text editor")).to_be_in_viewport()
    page.keyboard.press("Escape")
    assert page.locator(".dock").evaluate("e=>e.getBoundingClientRect().bottom<=innerHeight+1")


def test_slow_attachment_never_commits_a_newer_draft(offline):
    page, expect = offline
    field = composer(page)
    fill_draft(field, "Before")
    _attach(page)
    page.evaluate("""() => {File.prototype.text=()=>new Promise(resolve=>{window.finishRead=resolve})}""")
    field.press("Control+Enter")
    page.wait_for_function("() => typeof window.finishRead==='function'")
    fill_draft(field, "After")
    page.evaluate("window.finishRead('sample')")
    expect(page.get_by_role("alert")).to_contain_text("Could not add")
    expect(page.locator("article")).to_have_count(0)
    expect_draft(field, "After")
    expect(page.locator(".draft-files")).to_contain_text("local-notes.txt")


def test_storage_denied_keeps_editor_usable(offline):
    page, expect = offline
    page.add_init_script("""Object.defineProperty(window,"localStorage",{get(){throw Error("blocked")}})""")
    page.reload()
    expect(page.locator(".draft-note")).to_contain_text("Could not save")
    fill_draft(composer(page), "Ephemeral")
    expect_draft(composer(page), "Ephemeral")


def test_native_composition_and_local_image(offline):
    page, expect = offline
    field = composer(page)
    field.focus()
    session = page.context.new_cdp_session(page)
    try:
        session.send("Input.imeSetComposition", {"text": "東京", "selectionStart": 2, "selectionEnd": 2})
        field.press("Control+Enter")
        expect(page.locator("article")).to_have_count(0)
        session.send("Input.insertText", {"text": "東京"})
    finally:
        session.detach()
    expect_draft(field, "東京")
    png = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    page.locator('.dock input[type="file"]').set_input_files(
        {"name": "map.png", "mimeType": "image/png", "buffer": png},
    )
    preview = page.locator(".draft-files img")
    expect(preview).to_be_visible()
    preview.evaluate("async e=>await e.decode()")
    assert preview.evaluate("e=>e.naturalWidth===1 && e.src.startsWith('data:image/png;base64,')")
    field.press("Control+Enter")
    expect(page.locator("article .body")).to_contain_text("東京")
    expect(page.locator("article .body")).to_contain_text("[map.png]")
    expect(page.locator(".draft-files")).to_have_count(0)


@pytest.mark.parametrize("pasted", ["two\nthree", "\nnext", "\n\nnext", "\n- first\n- second"])
def test_multiline_paste_joins_only_the_open_paragraphs(offline, pasted):
    page, expect = offline
    field = composer(page)
    fill_draft(field, "before")
    _paste(field, pasted)
    field.press("Control+Enter")
    expect(page.locator("article")).to_have_count(1)
    assert page.locator("article .body").text_content() == "before"+pasted


def test_cold_profile_reopens_only_opted_in_text(chromium, tmp_path):  # noqa: F811
    browser, expect = chromium
    sample = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    for launch in ("first", "restore", "cleared"):
        with closing(browser.browser_type.launch_persistent_context(
            tmp_path / "synthetic-profile", channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None,
            offline=True, locale="en-US", service_workers="block",
        )) as context:
            page = context.new_page()
            page.goto(sample+"#chat/pilot-empty")
            field = composer(page)
            expect(field).to_be_visible()
            if launch == "first":
                _enable(page)
                fill_draft(field, "After restart")
                _attach(page)
                page.close()
            elif launch == "restore":
                expect_draft(field, "After restart")
                expect(page.locator(".draft-files")).to_have_count(0)
                _button(page, "Clear draft").click()
            else:
                expect_draft(field, "")


def test_failed_rich_startup_recovers_to_plain(offline):
    page, expect = offline
    fill_draft(composer(page), "Recover me")
    _enable(page)
    page.add_init_script("""const set=Element.prototype.setAttribute;
        Element.prototype.setAttribute=function(k,v) {
            if (k==='data-testid' && v==='composer-editor') {
                Element.prototype.setAttribute=set;
                throw Error('Simulated mount failure');
            }
            return set.call(this,k,v);
        }""")
    page.reload()
    expect(page.get_by_role("alert")).to_contain_text("Rich editor unavailable")
    expect(page.locator("textarea")).to_have_value("Recover me")
    page.locator("textarea").press("Control+Enter")
    expect(page.locator("article .body")).to_have_text("Recover me")
