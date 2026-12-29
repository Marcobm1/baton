"""HF-18 crosses the real composer, disposable HTTP profile and streamed transcript."""

from contextlib import closing
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hf04_server import pilot_server
from hf13_browser import offline  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from hf16_fixture import LiveReplay
from hf18_fixture import TurnReplay
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def save(page, stage):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.locator(".tools:has([data-turn-action])").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        theme = "dark" if page.evaluate("document.documentElement.classList.contains('dark')") else "light"
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-turn-{stage}.png", animations="disabled")


@pytest.fixture
def workspace(chromium, tmp_path, request):  # noqa: F811
    browser, expect = chromium
    width, theme = getattr(request, "param", (1440, "dark"))
    mobile = width <= 390
    live = LiveReplay()
    turns = TurnReplay(write=True)
    dist = Path(os.environ["HF04_DIST"]).resolve(strict=True)
    with pilot_server(tmp_path, dist, live=live, turns=turns) as base, closing(browser.new_context(
        viewport={"width": width, "height": 640 if width == 320 else 844 if mobile else 900},
        has_touch=mobile, is_mobile=mobile, locale="en-US", color_scheme=theme,
        service_workers="block", reduced_motion="reduce",
    )) as context:
        errors = []
        posts = []

        def observe(req):
            if req.method == "POST" and req.url in (base + "/api/pilot-turns/pilot-a",
                                                    base + "/api/pilot-turns/pilot-a/local"):
                posts.append((urlsplit(req.url).path, req.post_data_json))
            elif req.method != "GET" or not req.url.startswith(base + "/"):
                errors.append((req.method, urlsplit(req.url).path))

        context.on("request", observe)
        context.on("weberror", lambda error: errors.append(str(error.error)))
        page = context.new_page()
        page.set_default_timeout(10000)
        if width == 320:
            page.add_init_script('if(window===top)localStorage.setItem("huo-client:appearance:v1",'
                                 'JSON.stringify({palette:"huo",ui:"xl",chat:"xl"}))')
        yield page, expect, base, live, turns, posts
        assert not errors


def enter(page, expect, base):
    page.goto(base + "#chat/pilot-a")
    expect(page.locator('[data-turn="main"]')).to_be_visible()
    expect(composer(page)).to_be_visible()


def send(page, expect, text, action="Send message"):
    field = composer(page)
    fill_draft(field, text)
    button(page.locator(".dock .tools"), action).click()
    expect_draft(field, "")


@pytest.mark.parametrize("workspace", [(w, theme) for w in (390, 1440)
                                       for theme in ("light", "dark")] + [(320, "dark")], indirect=True)
def test_send_queue_steer_stop_resume_and_advance(workspace):
    page, expect, base, live, turns, posts = workspace
    enter(page, expect, base)
    field = composer(page)
    fill_draft(field, "First message")
    field.press("Control+Enter")
    expect_draft(field, "")
    expect(button(page, "Stop reply")).to_be_enabled()
    expect(page.get_by_text("First message", exact=True)).to_have_count(1)
    send(page, expect, "Queued for later", "Queue message")
    expect(page.locator(".turn-queue")).to_contain_text("Queued for later")
    expect(button(page, "Stop reply")).to_be_in_viewport(ratio=0.95)
    save(page, "queue")
    button(page, "Steer now").click()
    send(page, expect, "Focus on the header", "Steer now")
    expect(page.get_by_text("Focus on the header", exact=True)).to_be_visible()
    button(page, "Stop reply").click()
    expect(button(page, "Resume reply")).to_be_enabled()
    save(page, "stopped")
    button(page, "Resume reply").press("Enter")
    expect(button(page, "Stop reply")).to_be_enabled()
    turns.finish("pilot-a", "Finished the first reply")
    # Stop holds the queue even when the interrupted answer resumes.
    expect(button(page, "Stop reply")).to_have_count(0)
    button(page, "Send now").click()
    expect(button(page, "Stop reply")).to_be_enabled()
    expect(page.locator(".turn-queue")).to_have_count(0)
    expect(page.get_by_text("Queued for later", exact=True)).to_have_count(1)
    turns.finish("pilot-a", "Finished the second reply")
    expect(page.get_by_text("Finished the second reply", exact=True)).to_be_visible()
    expect(button(page, "Stop reply")).to_have_count(0)
    assert [entry["action"] for entry in turns.accepted] == ["send", "queue", "steer", "stop", "resume", "now"]
    assert [body for _, body in posts] == turns.accepted


def test_helpers_local_and_rejected_launch(workspace):
    page, expect, base, live, turns, posts = workspace
    enter(page, expect, base)
    button(page, "Helpers").click()
    send(page, expect, "Verify the choice", "Ask a helper")
    expect(button(page, "Stop helper")).to_be_enabled()
    expect(button(page, "Stop reply")).to_have_count(0)
    button(page, "Stop helper").click()
    expect(button(page, "Stop helper")).to_have_count(0)
    turns.fail_next = True
    field = composer(page)
    fill_draft(field, "Preserve this on failure")
    button(page, "Send message").click()
    expect(page.locator(".review-notice")).to_contain_text("Launch failed")
    expect_draft(field, "Preserve this on failure")
    button(page, "Send with").click()
    button(page, "Local model").click()
    button(page, "Send message").click()
    expect(button(page, "Stop reply")).to_be_enabled()
    expect_draft(field, "")
    assert posts[-1][0].endswith("/local")
    assert turns.accepted[-1]["target"] == "local"
    expect(button(page, "Steer now")).to_have_count(0)


def test_branch_history_and_draft_are_isolated(workspace):
    page, expect, base, live, turns, posts = workspace
    enter(page, expect, base)
    send(page, expect, "Point to rewind")
    turns.finish("pilot-a", "The last reply")
    expect(page.get_by_text("The last reply", exact=True)).to_be_visible()
    fill_draft(composer(page), "Original draft")
    for action, keeps in [("Fork conversation", True), ("Rewind before last message", False), ("Hand off", False)]:
        button(page, "Conversation actions").click()
        button(page, action).click()
        if action == "Hand off":
            page.get_by_label("Reviewed handoff note").fill("Only pass this note")
        button(page, "Create version").click()
        expect(page.locator('[data-turn="main"]')).to_have_count(0)
        expect_draft(composer(page), "")
        expect(page.get_by_text("Point to rewind", exact=True)).to_have_count(int(keeps))
        expect(page.get_by_text("The last reply", exact=True)).to_have_count(int(keeps))
        if action == "Hand off":
            expect(page.get_by_text("Only pass this note", exact=True)).to_be_visible()
            expect(page.locator("article")).to_have_count(1)
        button(page, "Conversation actions").click()
        page.get_by_label("Conversation version").select_option("main")
        expect(page.locator('[data-turn="main"]')).to_be_visible()
        expect_draft(composer(page), "Original draft")
        expect(page.get_by_text("The last reply", exact=True)).to_be_visible()
    assert [d["action"] for d in turns.accepted] == ["send", "fork", "switch", "rewind", "switch", "handoff", "switch"]


@pytest.mark.parametrize("lookup", [True, False, "quote"])
def test_lost_confirmation_reuses_the_intent_and_preserves_a_new_edit(workspace, lookup):
    page, expect, base, live, turns, posts = workspace
    page.add_init_script("""{
      const original=window.fetch;
      let first=true;
      window.fetch=async (url,options)=>{
        if (String(url).startsWith("/api/pilot-turns/")) {
          if (options.headers?.["X-Huo-Pilot-Receipt"] && !window.allowLookup) throw new TypeError("disconnected");
          if (options.method==="POST" && first) {
            first=false;
            await original(url,options);
            await new Promise(resolve=>{
              window.releasePost=resolve;
              document.documentElement.dataset.responseHeld="true";
            });
            throw new TypeError("lost confirmation");
          }
        }
        return original(url,options);
      };
    }""")
    enter(page, expect, base)
    field = composer(page)
    fill_draft(field, "Received once")
    button(page, "Send message").click()
    expect(page.locator("html")).to_have_attribute("data-response-held", "true")
    field.press("Control+Enter")
    if lookup == "quote":
        button(page, "Draft options").click()
        button(page, "Quote last message").click()
    else:
        fill_draft(field, "My new draft")
    page.evaluate("allow=>{window.allowLookup=allow;window.releasePost()}", bool(lookup))
    if not lookup:
        expect(page.locator(".review-notice")).to_contain_text("No receipt")
        page.evaluate("location.hash='#chat/pilot-b'")
        expect(page.get_by_text("My new draft", exact=True)).to_have_count(0)
        page.evaluate("location.hash='#chat/pilot-a'")
        button(page, "Retry same request").click()
    expect(button(page, "Stop reply")).to_be_enabled()
    if lookup == "quote":
        expect(button(page, "Remove Quote last message")).to_be_visible()
        expect_draft(field, "Received once")
    else:
        expect_draft(field, "My new draft")
    expect(page.locator("article").get_by_text("Received once", exact=True)).to_have_count(1)
    assert len(turns.accepted) == 1
    assert len(posts) == (1 if lookup else 2)
    assert all(body == turns.accepted[0] for _, body in posts)


def test_device_loses_access_before_delivery(workspace):
    page, expect, base, live, turns, posts = workspace
    enter(page, expect, base)
    field = composer(page)
    fill_draft(field, "Must not run")
    # Revoke while this POST is in flight. A background refresh before the
    # click would otherwise hide Send and exercise a different scenario.
    def revoke(route):
        if route.request.method == "POST":
            turns.write = False
        route.continue_()

    page.route(base + "/api/pilot-turns/pilot-a", revoke)
    with page.expect_response(lambda r: r.request.method == "POST" and r.url == base + "/api/pilot-turns/pilot-a") as result:
        button(page, "Send message").click()
    assert result.value.status == 403
    expect(page.locator(".review-notice")).to_contain_text("cannot do that")
    expect(button(page, "Send message")).to_have_count(0)
    expect_draft(field, "Must not run")
    assert len(posts) == 1 and not turns.accepted


@pytest.mark.parametrize("offline", [(390, 844, "light"), (1440, 900, "dark")], indirect=True)
def test_offline_queue_and_manual_step_are_tab_local(offline):  # noqa: F811
    page, expect = offline
    page.evaluate("location.hash='#chat/beacon'")
    button(page, "Try sending and queuing").click()
    send(page, expect, "Check the times")
    if page.viewport_size["width"] >= 1440:
        expect(page.locator('[data-sidebar-row="beacon"] .row-state.working')).to_be_visible()
    send(page, expect, "Review the table", "Queue message")
    fill_draft(composer(page), "A different draft")
    button(page, "Remove from queue").click()
    expect_draft(composer(page), "A different draft")
    expect(button(page, "Insert into draft")).to_be_visible()
    send(page, expect, "Review the headings", "Queue message")
    button(page, "Finish sample reply").click()
    expect(page.locator(".turn-queue")).to_have_count(0)
    expect(page.get_by_text("Review the headings", exact=True)).to_have_count(1)
    button(page, "Finish sample reply").click()
    expect(button(page, "Stop reply")).to_have_count(0)
    button(page, "Conversation actions").click()
    button(page, "Hand off").click()
    page.get_by_label("Reviewed handoff note").fill("Review only the heading")
    save(page, "handoff")
    button(page, "Create version").click()
    expect(page.get_by_text("Review only the heading", exact=True)).to_be_visible()
    page.reload()
    expect(button(page, "Try sending and queuing")).to_be_visible()
    expect(page.locator("[data-turn]")).to_have_count(0)
