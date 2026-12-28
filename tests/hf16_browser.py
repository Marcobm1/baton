"""HF-16. Drive real loopback event streams from a Python-only replay log."""

from contextlib import closing
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hf04_server import pilot_server
from hf13_browser import offline  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from hf16_fixture import LiveReplay
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


@pytest.fixture
def workspace(chromium, tmp_path, request):  # noqa: F811
    browser, expect = chromium
    width, theme = getattr(request, "param", (1440, "dark"))
    mobile = width == 390
    live = LiveReplay()
    dist = Path(os.environ["HF04_DIST"]).resolve(strict=True)
    with pilot_server(tmp_path, dist, live=live) as base, closing(browser.new_context(
        viewport={"width": width, "height": 844 if mobile else 900}, has_touch=mobile, is_mobile=mobile,
        locale="en-US", color_scheme=theme, service_workers="block", reduced_motion="reduce",
    )) as context:
        errors = []
        calls = []

        def observe(req):
            if req.method != "GET" or not req.url.startswith(base + "/"):
                errors.append((req.method, urlsplit(req.url).path))
            calls.append(urlsplit(req.url).path)

        context.on("request", observe)
        context.on("weberror", lambda exc: errors.append(str(exc.error)))
        page = context.new_page()
        page.set_default_timeout(10000)
        yield live, page, expect, base, calls
        assert not errors


def _open(page, expect, base, thread="pilot-a"):
    page.goto(base + "#chat/" + thread)
    expect(composer(page)).to_be_visible()
    expect(page.locator("[data-workspace-live]")).to_have_attribute("data-workspace-live", "connected")


def _save(page, name):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        theme = "dark" if page.evaluate("document.documentElement.classList.contains('dark')") else "light"
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-live-{name}.png", animations="disabled")


@pytest.mark.parametrize("workspace", [(w, theme) for w in (390, 1440)
                                       for theme in ("light", "dark")], indirect=True)
def test_resume_gap_correction_idle_and_new_turn(workspace):
    live, page, expect, base, calls = workspace
    _open(page, expect, base)
    field = composer(page)
    fill_draft(field, "Keep this draft")
    field.evaluate("e => window.savedField = e")
    live.wait_active("workspace", 1)
    chat = live.start("pilot-a")
    live.wait_active(chat, 1)
    live.emit(chat, "text", text="First **part**", copies=2)
    partial = page.locator(".live-preview")
    expect(partial).to_have_text("First part")
    live.drop(chat)
    live.wait_active(chat, 0)
    live.emit(chat, "text", text=" of the reply")
    expect(partial).to_have_text("First part of the reply", timeout=10000)
    assert live.cursors(chat) == [0, 1]
    assert live.last_ids(chat) == [None, "0"]
    live.emit(chat, "text", text=" recovered", skip=True)
    live.emit(chat, "text", text=" twice")
    expect(partial).to_have_text("First part of the reply recovered twice", timeout=10000)
    assert live.cursors(chat) == [0, 1, 2]
    live.emit(chat, "text", undo=5, text="once.")
    expect(partial).to_have_text("First part of the reply recovered once.")
    expect(partial).to_be_in_viewport(ratio=0.95)
    expect(partial.locator("strong")).to_have_text("part")
    for selector in ("[data-workspace-live]", ".live-state"):
        dot = page.locator(selector + " .size-2")
        assert dot.evaluate("e => getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)'")
    page.wait_for_function("""() => document.querySelector('.live-state').getBoundingClientRect().bottom
        <= document.querySelector('.dock').getBoundingClientRect().top""")
    _save(page, "progress")
    live.finish(chat)
    live.wait_active(chat, 0)
    expect(page.locator("[data-live-turn]")).to_have_count(0)
    expect(page.locator("article .body").last).to_contain_text("First part of the reply recovered once.")
    expect(page.locator("article .body strong").filter(has_text="part")).to_have_count(1)
    expect(page.locator(".conversation")).to_have_attribute("data-loaded-count", "49")
    expect_draft(field, "Keep this draft")
    assert field.evaluate("e => e === window.savedField")
    _save(page, "committed")
    assert live.peak(chat) == 1
    live.resume(chat)
    live.wait_active(chat, 1)
    assert live.cursors(chat)[-1] == 6
    live.emit(chat, "text", text="Second answer.")
    expect(partial).to_have_text("Second answer.")
    live.finish(chat)
    expect(page.locator("article .body").last).to_have_text("Second answer.")
    expect(page.locator(".conversation")).to_have_attribute("data-message-count", "1250")
    assert calls.count("/api/workspace/events") == 1


@pytest.mark.parametrize("workspace", [(390, "dark"), (1440, "light")], indirect=True)
def test_restart_replaces_the_session_and_recovers_committed_text(workspace):
    live, page, expect, base, _ = workspace
    chat = live.start("pilot-b")
    _open(page, expect, base, "pilot-b")
    live.wait_active(chat, 1)
    fill_draft(composer(page), "Unsent")
    live.emit(chat, "text", text="Already committed")
    live.finish(chat)
    expect(page.locator("article").last).to_contain_text("Already committed")
    live.resume(chat)
    live.wait_active(chat, 1)
    live.emit(chat, "text", text="Partial before restart")
    expect(page.locator(".live-preview")).to_have_text("Partial before restart")
    new = live.restart(chat)
    live.wait_active(new, 1)
    live.emit(new, "text", text="After restart")
    expect(page.locator(".live-preview")).to_have_text("After restart")
    expect(page.locator(".thread")).not_to_contain_text("Partial before restart")
    expect(page.locator("article").last).to_contain_text("Already committed")
    assert live.cursors(new) == [0]
    assert live.active(chat) == 0
    live.restart(new, active=False)
    expect(page.locator(".live-state")).to_contain_text("before this reply was saved", timeout=10000)
    expect(page.locator(".live-preview")).to_have_count(0)
    expect(page.locator("article").last).to_contain_text("Already committed")
    expect_draft(composer(page), "Unsent")
    _save(page, "interrupted")


def test_delayed_snapshot_does_not_cross_a_switch(workspace):
    live, page, expect, base, _ = workspace
    page.add_init_script("""{
      const original=window.fetch;
      window.fetch=async (url,options)=>{
        if (!window.hold || url!=="/api/chat-threads/pilot-a") return original(url,options);
        const response=await original(url,{...options,signal:undefined});
        await new Promise(resolve=>window.release=resolve);
        return response;
      };
    }""")
    _open(page, expect, base)
    chat = live.start("pilot-a")
    live.wait_active(chat, 1)
    live.emit(chat, "text", text="Only on A")
    expect(page.locator(".live-preview")).to_have_text("Only on A")
    fill_draft(composer(page), "Draft A")
    page.evaluate("window.hold=true")
    live.invalidate("chats")
    page.wait_for_function("() => typeof window.release === 'function'")
    page.locator('[data-sidebar-row="pilot-b"]').press("Enter")
    live.wait_active(chat, 0)
    second = live.start("pilot-b")
    live.wait_active(second, 1)
    live.emit(second, "text", text="Only on B")
    expect(page.locator(".live-preview")).to_have_text("Only on B")
    fill_draft(composer(page), "Draft B")
    live.finish(chat)
    page.evaluate("window.hold=false;window.release()")
    live.emit(second, "text", text=", still here")
    expect(page.locator(".live-preview")).to_have_text("Only on B, still here")
    expect(page.locator(".thread")).not_to_contain_text("Only on A")
    expect_draft(composer(page), "Draft B")
    page.go_back()
    live.wait_active(second, 0)
    expect(page.locator("article").last).to_contain_text("Only on A")
    expect_draft(composer(page), "Draft A")
    assert live.cursors(chat) == [0]


def _visibility(page, hidden):
    page.evaluate("""hidden=>{
        Object.defineProperty(document,"hidden",{configurable:true,value:hidden});
        document.dispatchEvent(new Event('visibilitychange'));
    }""", hidden)


def test_visible_tabs_pass_ownership_and_resume_after_sleep(workspace):
    live, page, expect, base, calls = workspace
    chat = live.start("pilot-b")
    _open(page, expect, base, "pilot-b")
    live.wait_active(chat, 1)
    live.emit(chat, "text", text="While awake")
    expect(page.locator(".live-preview")).to_have_text("While awake")
    other = page.context.new_page()
    other.goto(base + "#chat/pilot-b")
    expect(other.locator(".live-state")).to_have_text("Live in another tab")
    live.invalidate("pulse")
    expect(other.locator("[data-workspace-live]")).to_have_attribute("data-workspace-live", "connected")
    assert calls.count("/api/workspace/events") == 1
    assert live.cursors(chat) == [0]
    _visibility(page, True)
    expect(other.locator(".live-preview")).to_have_text("While awake")
    assert live.cursors(chat) == [0, 0]
    _visibility(other, True)
    live.wait_active(chat, 0)
    live.wait_active("workspace", 0)
    live.emit(chat, "text", text=" and after sleep")
    _visibility(page, False)
    expect(page.locator(".live-preview")).to_have_text("While awake and after sleep")
    assert live.last_ids(chat)[-1] == "0"
    _visibility(other, False)
    expect(other.locator(".live-state")).to_have_text("Live in another tab")
    live.finish(chat)
    for tab in (page, other):
        expect(tab.locator("article").last).to_contain_text("While awake and after sleep")
        expect(tab.locator("[data-live-turn]")).to_have_count(0)
    live.wait_active(chat, 0)
    assert live.active("workspace") == 1
    page.close()
    other.close()
    live.wait_active("workspace", 0)


def test_visible_reader_keeps_older_pages_when_the_tail_moves(workspace):
    live, page, expect, base, calls = workspace
    _open(page, expect, base)
    area = page.locator(".timeline")
    page.wait_for_function("() => document.querySelector('.timeline').scrollTop > 0")
    area.evaluate("e => e.scrollTop=0")
    page.locator("[data-load-older]").click()
    conversation = page.locator(".conversation")
    expect(conversation).to_have_attribute("data-loaded-count", "148")
    area.evaluate("e => e.scrollTop=0")
    anchor = page.locator('[data-message-id="1101"]')
    expect(anchor).to_be_in_viewport()
    chat = live.start("pilot-a")
    live.wait_active(chat, 1)
    live.emit(chat, "text", text="New tail")
    live.finish(chat)
    expect(conversation).to_have_attribute("data-loaded-count", "149")
    expect(anchor).to_be_in_viewport()
    assert calls.count("/api/chat-threads/pilot-a/messages") == 1
    page.goto(base + "#chat/pilot-b")
    expect(page.locator("article").last).to_be_visible()
    page.go_back()
    expect(conversation).to_have_attribute("data-loaded-count", "149")
    expect(anchor).to_be_in_viewport()
    page.locator("[data-scroll-to-end]").click()
    newest = page.locator('article[data-message-id="10001"]')
    expect(newest).to_contain_text("New tail")
    expect(newest).to_be_in_viewport(ratio=0.95)


def test_failed_snapshot_preserves_the_editor_and_retries(workspace):
    live, page, expect, base, _ = workspace
    page.add_init_script("""{
      const original=window.fetch;
      window.fetch=(url,options)=>window.rejectHistory && url==="/api/chat-threads/pilot-b" ?
        Promise.resolve(new Response('private error detail',{status:503})) : original(url,options);
    }""")
    _open(page, expect, base, "pilot-b")
    chat = live.start("pilot-b")
    live.wait_active(chat, 1)
    live.emit(chat, "text", text="One committed response")
    expect(page.locator(".live-preview")).to_have_text("One committed response")
    fill_draft(composer(page), "Unsent")
    page.evaluate("window.rejectHistory=true")
    live.finish(chat)
    expect(page.locator(".live-state")).to_contain_text("Could not refresh")
    expect(page.locator(".thread")).not_to_contain_text("private error detail")
    expect(page.locator(".live-preview")).to_have_text("One committed response")
    expect_draft(composer(page), "Unsent")
    # Keep background invalidations failing until the retry action itself.
    page.evaluate("""document.addEventListener("click", event => {
        if (event.target.closest(".live-state button")) window.rejectHistory=false;
    }, true)""")
    page.locator(".live-state").get_by_role("button", name="Retry").click()
    expect(page.locator(".live-preview")).to_have_count(0)
    expect(page.locator("article").last).to_contain_text("One committed response")
    expect_draft(composer(page), "Unsent")
    assert live.active(chat) == 0


def test_task_invalidations_use_the_open_resource_only(workspace):
    live, page, expect, base, calls = workspace
    # The first list read enables the stream. Its ready event issues another.
    # Do not let either response satisfy the explicit chats invalidation below.
    with page.expect_response(lambda r: r.url == base + "/api/chat-threads" and calls.count("/api/chat-threads") >= 2):
        page.goto(base + "#tasks")
    expect(page.locator("[data-workspace-live]")).to_have_attribute("data-workspace-live", "connected")
    expect(page.locator(".resource-row").first).to_be_visible()
    with page.expect_response(base + "/api/chat-threads"):
        live.invalidate("chats")
    snapshot = calls.count("/api/chat-threads")
    with page.expect_response(base + "/api/pilot-resources"):
        live.invalidate("pulse")
        live.invalidate("tasks")
    assert calls.count("/api/chat-threads") == snapshot
    assert not any(path.startswith("/api/agents/") for path in calls)
    assert "/api/pilot-accounts" not in calls


@pytest.mark.parametrize("offline", [(390, 844, "light"), (1440, 900, "dark")], indirect=True)
def test_portable_replay_is_opt_in_and_tab_local(offline):  # noqa: F811
    page, expect = offline
    page.goto(page.url.split("#")[0] + "#chat/pilot-a")
    field = composer(page)
    fill_draft(field, "Keep this")
    play = page.get_by_role("button", name="Replay a disconnection")
    expect(play).to_be_in_viewport()
    if page.viewport_size["width"] == 390:
        play.tap()
    else:
        play.press("Enter")
    final = "The draft is still here. The connection is back and this reply is saved once."
    row = page.locator('[data-message-id="1217"]')
    expect(row).to_contain_text(final, timeout=15000)
    expect(row).to_be_in_viewport(ratio=0.95)
    expect(page.locator(".live-preview")).to_have_count(0)
    expect_draft(field, "Keep this")
    page.get_by_role("button", name="Add to sample chat in this tab").click()
    expect(page.locator('[data-message-id="1218"]')).to_contain_text("Keep this")
    page.reload()
    expect(play).to_be_visible()
    expect(row).to_have_count(0)


@pytest.mark.parametrize("workspace", [(390, "light"), (1440, "dark")], indirect=True)
def test_stream_grows_above_the_composer_unless_reading_earlier(workspace):
    live, page, expect, base, _ = workspace
    _open(page, expect, base)
    chat = live.start("pilot-a")
    live.wait_active(chat, 1)
    for count in (1, 8, 24):
        live.emit(chat, "text", text="\n\n".join([f"Paragraph {count}."] * count) + "\n\n")
        expect(page.locator(".live-preview")).to_contain_text(f"Paragraph {count}.")
        page.wait_for_function("""() => {
          const status=document.querySelector('.live-state');
          const t=document.querySelector('.timeline');
          return status.getBoundingClientRect().bottom<=document.querySelector('.dock').getBoundingClientRect().top
            && t.scrollHeight-t.scrollTop-t.clientHeight<=1;
        }""")
    page.locator(".timeline").evaluate("e => e.scrollTop=0")
    expect(page.locator("[data-scroll-to-end]")).to_be_visible()
    live.emit(chat, "text", text="One more line.")
    expect(page.locator(".live-preview")).to_contain_text("One more line.")
    expect(page.locator("[data-load-older]")).to_be_in_viewport()
    live.finish(chat)
    expect(page.locator(".conversation")).to_have_attribute("data-message-count", "1249")
    expect(page.locator("[data-load-older]")).to_be_in_viewport()


def test_late_older_page_prepends_without_replacing_a_new_reply(workspace):
    live, page, expect, base, _ = workspace
    page.add_init_script("""{
      const original=window.fetch;
      window.fetch=async (url,options)=>{
        const result=await original(url,options);
        if (typeof url==="string" && url.includes("/messages?before=")) {
          await new Promise(resolve=>window.releasePage=resolve);
        }
        return result;
      };
    }""")
    _open(page, expect, base)
    chat = live.start("pilot-a")
    live.wait_active(chat, 1)
    page.wait_for_function("() => document.querySelector('.timeline').scrollTop > 0")
    page.locator(".timeline").evaluate("e => e.scrollTop=0")
    page.locator("[data-load-older]").click()
    page.wait_for_function("() => typeof window.releasePage === 'function'")
    live.emit(chat, "text", text="Newer than the pending page")
    live.finish(chat)
    area = page.locator(".conversation")
    expect(area).to_have_attribute("data-loaded-count", "49")
    page.evaluate("window.releasePage()")
    expect(area).to_have_attribute("data-loaded-count", "149")
    page.locator("[data-scroll-to-end]").click()
    expect(page.locator('[data-message-id="10001"]')).to_contain_text("Newer than the pending page")
    expect(page.locator('[data-message-id="10001"]')).to_be_in_viewport()
