"""HF-17 exercises the fork against disposable, permission-checked decisions."""

from contextlib import closing
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from hf04_server import pilot_server
from hf13_browser import offline  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from hf16_fixture import LiveReplay
from hf17_fixture import DecisionReplay
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def _save(page, stage):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        theme = "dark" if page.evaluate("document.documentElement.classList.contains('dark')") else "light"
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-review-{stage}.png", animations="disabled")


@pytest.fixture
def review(chromium, tmp_path, request):  # noqa: F811
    browser, expect = chromium
    width, theme = getattr(request, "param", (1440, "dark"))
    mobile = width <= 390
    live = LiveReplay()
    decisions = DecisionReplay(write=True)
    dist = Path(os.environ["HF04_DIST"]).resolve(strict=True)
    with pilot_server(tmp_path, dist, live=live, decisions=decisions) as base, closing(browser.new_context(
        viewport={"width": width, "height": 620 if width == 320 else 844 if mobile else 900},
        has_touch=mobile, is_mobile=mobile, locale="en-US", color_scheme=theme,
        service_workers="block", reduced_motion="reduce",
    )) as context:
        errors = []
        posts = []

        def observe(req):
            if req.method == "POST" and req.url == base + "/api/pilot-decisions/pilot-a":
                posts.append(req.post_data_json)
            elif req.method != "GET" or not req.url.startswith(base + "/"):
                errors.append((req.method, urlsplit(req.url).path))

        context.on("request", observe)
        context.on("weberror", lambda exc: errors.append(str(exc.error)))
        page = context.new_page()
        page.set_default_timeout(10000)
        if width == 320:
            page.add_init_script('if(window===top)localStorage.setItem("huo-client:appearance:v1",'
                                 'JSON.stringify({palette:"huo",ui:"xl",chat:"xl"}))')
        chat = live.start("pilot-a")
        live.emit(chat, "text", text="First part of a reply.")
        decisions.seed("pilot-a", ["permission", "question", "plan", "worker"])
        yield page, expect, base, live, chat, decisions, posts
        assert not errors


def _open(page, expect, base):
    page.goto(base + "#chat/pilot-a")
    expect(page.locator(".live-preview")).to_contain_text("First part of a reply.")
    expect(page.locator(".review-count")).to_have_text("1/4")


@pytest.mark.parametrize("review", [(w, theme) for w in (390, 1440)
                                    for theme in ("light", "dark")] + [(320, "dark")], indirect=True)
def test_all_decisions_keep_draft_and_stop_available(review):
    page, expect, base, live, chat, decisions, posts = review
    _open(page, expect, base)
    field = composer(page)
    fill_draft(field, "Draft to keep")
    bar = page.locator(".review-bar")
    stop = _button(page, "Stop reply")
    expect(stop).to_be_in_viewport(ratio=0.95)
    for stage in ("permission", "question", "plan", "worker"):
        card = page.locator(f'[data-request="{stage}"]')
        expect(card).to_be_visible()
        expect(bar).to_be_in_viewport(ratio=0.95)
        assert page.locator(".review-scroll").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        _save(page, stage)
        _button(page, "Next request").press("Enter")
    _button(page, "Review requests").click()
    expect(_button(page, "Deny")).to_be_hidden()
    _button(page, "Review requests").click()
    _button(page, "Allow once").press("Enter")
    expect(_button(page, "Submit answer")).to_be_disabled()
    _button(page, "Phone").press("Space")
    _button(page, "Next request").click()
    _button(page, "Previous request").click()
    expect(_button(page, "Phone")).to_have_attribute("aria-pressed", "true")
    _button(page, "Submit answer").click()
    _button(page, "Request changes").click()
    page.get_by_role("textbox", name="Request changes").fill("Include the narrow view.")
    _button(page, "Request changes").click()
    model = page.get_by_role("combobox", name="Worker model")
    model.select_option(index=1)
    expect(page.locator(".review-share input")).not_to_be_checked()
    _button(page, "Assign worker").click()
    expect(page.locator("[data-request]")).to_have_count(0)
    assert [entry["payload"] for entry in decisions.accepted] == [
        {"allow": True}, {"answers": [{"choices": ["Phone"], "other": ""}]},
        {"action": "change", "round": 2, "note": "Include the narrow view."},
        {"action": "approve", "agent": "local", "model": "ollama/local", "effort": "", "give_result": False},
    ]
    assert posts == decisions.accepted
    expect_draft(field, "Draft to keep")
    expect(stop).to_be_in_viewport(ratio=0.95)
    stop.click()
    expect(page.locator(".review-notice")).to_contain_text("Reply stopped")
    expect(page.locator(".live-preview")).to_have_count(0)
    expect(page.get_by_text("First part of a reply.", exact=True)).to_be_visible()
    expect_draft(field, "Draft to keep")
    assert decisions.accepted[-1]["kind"] == "cancel"


@pytest.mark.parametrize("review", [(390, "light"), (1440, "dark")], indirect=True)
def test_stop_from_covering_worker_panel_during_pending_approval(review):
    page, expect, base, live, chat, decisions, posts = review
    page.add_init_script("""{
      const original=window.fetch;
      window.fetch=async(...args)=>{
        if (args[1]?.method==="POST" && JSON.parse(args[1].body).kind==="permission")
          await new Promise(resolve=>window.releaseApproval=resolve);
        return original(...args);
      };
    }""")
    _open(page, expect, base)
    _button(page, "Allow once").click()
    expect(_button(page, "Deny")).to_be_disabled()
    _button(page, "Details").click()
    page.locator('[data-worker="pilot-review"]').click()
    expect(page.get_by_role("tabpanel")).to_contain_text("Aligned the conversation")
    if page.viewport_size["width"] == 1440:
        _button(page, "Maximize panel").click()
    expect(page.locator(".parent-review")).to_contain_text("Review requests")
    stop = _button(page, "Stop parent reply")
    expect(stop).to_be_in_viewport(ratio=0.95)
    _save(page, "parent")
    stop.click()
    expect(page.locator(".parent-review")).to_contain_text("Reply stopped")
    with page.expect_response(lambda r: r.request.method == "POST" and r.status == 409):
        page.evaluate("window.releaseApproval()")
    page.locator(".parent-review button").first.click()
    expect(page.locator(".review-notice")).to_contain_text("Reply stopped")
    expect(page.locator("[data-request]")).to_have_count(0)
    expect(page.get_by_text("First part of a reply.", exact=True)).to_be_visible()
    assert [d["kind"] for d in posts] == ["cancel", "permission"]
    assert [d["kind"] for d in decisions.accepted] == ["cancel"]


def test_revoking_write_access_updates_buttons_without_losing_the_prompt(review):
    page, expect, base, live, chat, decisions, posts = review
    _open(page, expect, base)
    decisions.write = False
    _button(page, "Allow once").click()
    expect(page.locator(".review-notice")).to_contain_text("This device cannot make that change.")
    expect(page.locator(".review-readonly")).to_have_text("Read only")
    expect(_button(page, "Deny")).to_be_disabled()
    expect(_button(page, "Stop reply")).to_have_count(0)
    _button(page, "Goal").click()
    expect(_button(page, "Pause goal")).to_be_disabled()
    _button(page, "Permissions").click()
    expect(page.get_by_role("combobox", name="When to ask")).to_be_disabled()
    page.evaluate("location.hash='#chat/pilot-b'")
    expect(page.locator("[data-review]")).to_have_count(0)
    page.evaluate("location.hash='#chat/pilot-a'")
    expect(page.locator(".review-readonly")).to_be_visible()
    assert not decisions.accepted and len(posts) == 1


def test_goal_and_mode_do_not_implicitly_stop_a_reply(review):
    page, expect, base, live, chat, decisions, posts = review
    _open(page, expect, base)
    _button(page, "Goal").click()
    _button(page, "Pause goal").click()
    _button(page, "Resume goal").click()
    _button(page, "End goal").click()
    expect(_button(page, "Goal")).to_have_count(0)
    expect(_button(page, "Stop reply")).to_be_enabled()
    _button(page, "Permissions").click()
    mode = page.get_by_role("combobox", name="Execution mode")
    levels = page.get_by_role("combobox", name="When to ask")
    expect(mode).to_be_disabled()
    levels.select_option("edits")
    _button(page, "Apply change").click()
    expect(_button(page, "Apply change")).to_be_disabled()
    expect(page.locator(".review-notice")).to_have_text("Decision saved")
    live.finish(chat)
    expect(mode).to_be_enabled()
    mode.select_option("host")
    expect(page.locator(".review-risk")).to_contain_text("outside the project")
    assert len(posts) == 4
    _button(page, "Apply change").click()
    expect(levels.locator('[value="auto"]')).to_have_count(1)
    assert [d["payload"] for d in decisions.accepted] == [
        {"action": "pause"}, {"action": "resume"}, {"action": "stop"}, {"level": "edits"}, {"mode": "host"},
    ]


def test_lost_receipt_then_failed_read_only_retries_the_read(review):
    page, expect, base, live, chat, decisions, posts = review
    page.add_init_script("""{
      const original=window.fetch;
      document.addEventListener("click",event=>{
        if (event.target.closest(".review-notice button")) window.rejectRead=false;
      },true);
      window.fetch=async(...args)=>{
        if (String(args[0]).startsWith("/api/pilot-decisions/")) {
          if (window.rejectRead) throw new TypeError("disconnected");
          if (args[1].method==="POST") {
            window.rejectRead=true;
            await original(...args);
            throw new TypeError("lost confirmation");
          }
        }
        return original(...args);
      };
    }""")
    _open(page, expect, base)
    _button(page, "Deny").click()
    expect(page.locator(".review-notice")).to_contain_text("Could not refresh requests.")
    expect(_button(page, "Allow once")).to_be_disabled()
    _button(page.locator(".review-notice"), "Refresh").click()
    expect(page.locator(".review-notice")).to_contain_text("No confirmation received.")
    expect(_button(page, "Phone")).to_be_enabled()
    assert len(posts) == 1 and posts == decisions.accepted


@pytest.mark.parametrize("offline", [(390, 844, "light"), (1440, 900, "dark")], indirect=True)
def test_portable_example_is_opt_in_and_tab_local(offline):  # noqa: F811
    page, expect = offline
    page.evaluate("location.hash='#chat/pilot-b'")
    _button(page, "Review sample requests").click()
    _button(page, "Next request").click()
    options = page.locator(".review-question button")
    options.first.press("Enter")
    options.last.press("Space")
    expect(page.locator('.review-question [aria-pressed=true]')).to_have_count(2)
    _button(page, "Submit answer").click()
    expect(page.locator(".review-count")).to_have_text("1/3")
    _button(page, "Stop reply").click()
    expect(page.locator(".review-notice")).to_have_text("Reply stopped")
    page.reload()
    expect(_button(page, "Review sample requests")).to_be_visible()
    expect(page.locator("[data-review]")).to_have_count(0)
    page.evaluate("location.hash='#chat/pilot-a'")
    # Hold the sample's next fragment until Stop, even on slow browser runners.
    page.evaluate("""() => {
      const schedule=window.setTimeout;
      window.setTimeout=(fn,ms,...args)=>ms===1500?0:schedule(fn,ms,...args);
    }""")
    _button(page, "Replay a disconnection").click()
    expect(page.locator(".live-preview")).to_be_visible()
    if page.viewport_size["width"] == 390:
        _button(page, "Details").tap()
        _button(page, "Stop parent reply").tap()
        page.keyboard.press("Escape")
    else:
        _button(page, "Stop reply").click()
    expect(page.locator(".live-preview")).to_have_count(0)
    expect(_button(page, "Stop reply")).to_have_count(0)
    expect(page.locator('[data-message-id="1217"] p')).to_have_text("The draft is still here.")


@pytest.mark.parametrize("offline", [(320, 640, "dark")], indirect=True)
def test_long_draft_leaves_room_for_the_last_reply_at_xl(offline):  # noqa: F811
    page, expect = offline
    page.add_init_script('if(window===top)localStorage.setItem("huo-client:appearance:v1",'
                         'JSON.stringify({palette:"huo",ui:"xl",chat:"xl"}))')
    page.goto(page.url.split("#")[0] + "#chat/pilot-b")
    page.reload()
    field = composer(page)
    draft = "Check that the last reply and Stop stay visible with a long draft. " * 18
    fill_draft(field, draft.strip())
    _button(page, "Review sample requests").click()
    expect(_button(page, "Stop reply")).to_be_in_viewport(ratio=0.95)
    expect(page.locator(".review-bar")).to_be_in_viewport(ratio=0.95)
    expect(page.locator("html")).to_have_attribute("data-ui", "xl")
    assert page.locator(".timeline").evaluate("e => e.clientHeight >= 100")
    assert page.locator(".review-bar").evaluate("e => e.scrollWidth <= e.clientWidth")
    expect_draft(field, draft.strip())
    _save(page, "long-draft")


def test_example_uses_the_selected_language(offline):  # noqa: F811
    page, expect = offline
    page.evaluate("location.hash='#chat/pilot-b'")
    _button(page, "Español").click()
    _button(page, "Revisar solicitudes de ejemplo").click()
    expect(page.locator(".review-request h3:visible")).to_have_text("Ejecutar un comando")
    _button(page, "Solicitud siguiente").click()
    expect(page.locator(".review-question")).to_contain_text("¿Qué diseño revisamos?")
    expect(page.locator(".review-question")).to_contain_text("Móvil")
