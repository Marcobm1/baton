"""HF-20 runs the real editor, model picker, in-memory debate and the offline build."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf04_server import pilot_server
from hf13_browser import offline  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from hf16_fixture import LiveReplay
from hf18_fixture import TurnReplay
from hf20_fixture import DebateReplay
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def button(scope, name):
    return scope.get_by_role("button", name=name, exact=True)


def send(page, text):
    field = composer(page)
    fill_draft(field, text)
    field.press("ControlOrMeta+Enter")


def save(page, name):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.locator(".debate-popup,.debate-body,.debate-card").evaluate_all(
        "els=>els.every(e=>e.scrollWidth<=e.clientWidth+1)")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        theme = "dark" if page.evaluate("document.documentElement.classList.contains('dark')") else "light"
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-debate-{name}.png", animations="disabled")


@pytest.mark.parametrize("offline", [(w, h, theme) for w, h in ((390, 844), (1440, 900))
                                     for theme in ("light", "dark")], indirect=True)
def test_missing_choices_use_picker_and_keep_result(offline):  # noqa: F811
    page, expect = offline
    send(page, "Prepare a debate between Astra and Claude about offline maps")
    form = page.locator(".debate-popup")
    expect(form.locator("textarea")).to_have_value("offline maps")
    start = button(form, "Start debate")
    expect(start).to_be_disabled()
    expect(button(form, "Participant 1")).to_contain_text("Astra")
    save(page, "review")
    button(form, "Participant 2").click()
    popup = page.locator(".model-popup")
    popup.get_by_placeholder("Search models").fill("Sonnet")
    popup.locator('[data-model-id="Sonnet"]').click()
    button(popup, "Apply").click()
    expect(start).to_be_enabled()
    page.clock.install()
    page.clock.pause_at(page.evaluate("new Date(Date.now()+60_000).toISOString()"))
    start.press("Enter")
    expect_draft(composer(page), "")
    card = page.locator(".debate-card")
    expect(card).to_contain_text("offline maps")
    button(card, "Finish simulation").press("Enter")
    page.clock.resume()
    expect(card).to_contain_text("Try both options")
    save(page, "done")
    button(card, "View debate").press("Enter")
    transcript = page.locator(".debate-transcript")
    expect(transcript.locator("section")).to_have_count(5)
    expect(transcript).to_contain_text("Conclusion")
    save(page, "transcript")
    page.keyboard.press("Escape")
    expect(transcript).to_have_count(0)
    expect(card).to_contain_text("Try both options")
    page.evaluate("location.hash='chat/guide'")
    expect(card).to_have_count(0)
    page.evaluate("location.hash='townhall'")
    page.locator(".resource-row").filter(has_text="offline maps").click()
    expect(card).to_contain_text("Try both options")


def test_decline_duplicate_send_as_message_and_explicit_menu(offline):  # noqa: F811
    page, expect = offline
    field = composer(page)
    fill_draft(field, "/deb")
    page.get_by_role("option", name="/debate Start a debate").wait_for()
    field.press("Enter")
    expect_draft(field, "/debate ")
    text = "/debate Astra, Astra: two choices"
    send(page, text)
    form = page.locator(".debate-popup")
    expect(form).to_contain_text("different model")
    expect(button(form, "Start debate")).to_be_disabled()
    page.keyboard.press("Escape")
    expect_draft(field, text)
    field.press("ControlOrMeta+Enter")
    button(form, "Send as a message").click()
    expect(page.locator(".timeline")).to_contain_text(text)
    expect(page.locator(".debate-card")).to_have_count(0)
    fill_draft(field, "How should we store offline maps?")
    button(page, "Draft options").click()
    button(page, "Start a debate").click()
    expect(form.locator("textarea")).to_have_value("How should we store offline maps?")
    page.keyboard.press("Escape")
    expect_draft(field, "How should we store offline maps?")


@pytest.fixture
def workspace(chromium, tmp_path):  # noqa: F811
    browser, expect = chromium
    live = LiveReplay()
    turns = TurnReplay(write=True)
    debates = DebateReplay(write=True)
    dist = Path(os.environ["HF04_DIST"]).resolve(strict=True)
    with pilot_server(tmp_path, dist, live=live, turns=turns, debates=debates) as base, closing(browser.new_context(
        viewport={"width": 1440, "height": 900}, locale="en-US", color_scheme="dark",
        service_workers="block", reduced_motion="reduce",
    )) as context:
        errors = []
        posts = []

        def observe(req):
            if req.method == "POST" and req.url.startswith(base + "/api/pilot-debates/"):
                posts.append(req.post_data_json)
            elif req.method != "GET" or not req.url.startswith(base + "/"):
                errors.append(req.method)

        context.on("request", observe)
        context.on("weberror", lambda error: errors.append(str(error.error)))
        page = context.new_page()
        page.set_default_timeout(10000)
        yield page, expect, base, debates, posts
        assert not errors


def enter(page, base, thread="pilot-a"):
    with page.expect_response(base + "/api/pilot-debates/" + thread):
        page.goto(base + "#chat/" + thread)
    composer(page).wait_for()
    button(page, "Draft options").click()
    button(page, "Start a debate").wait_for()
    page.keyboard.press("Escape")


def test_start_live_synthesis_retry_and_stop(workspace):
    page, expect, base, debates, posts = workspace
    enter(page, base)
    send(page, "Crea un debate de 2 turnos entre Astra y Sonnet sobre SQLite")
    card = page.locator(".debate-card")
    expect(card).to_contain_text("0 of 2 turns")
    expect_draft(composer(page), "")
    assert [r["action"] for r in posts] == ["prepare", "start"]
    assert posts[1]["topic"] == "SQLite"
    fill_draft(composer(page), "A separate note")
    debates.advance("pilot-a", "Opening statement")
    expect(card).to_contain_text("1 of 2 turns")
    debates.advance("pilot-a", "Second statement")
    expect(card).to_contain_text("Writing conclusion")
    debates.advance("pilot-a", "", fail=True)
    button(card, "Retry synthesis").click()
    expect(card).to_contain_text("Writing conclusion")
    debates.advance("pilot-a", "A short conclusion")
    expect(card).to_contain_text("A short conclusion")
    expect_draft(composer(page), "A separate note")
    button(card, "View debate").click()
    transcript = page.locator(".debate-transcript")
    expect(transcript).to_contain_text("Opening statement")
    expect(transcript).to_contain_text("Second statement")
    button(transcript, "Back to chat").click()
    send(page, "/debate Astra, Neon: Another question")
    button(card, "Stop debate").click()
    expect(card).to_contain_text("Stopped")
    page.locator(".debate-history summary").click()
    button(page, "SQLite").click()
    expect(transcript).to_contain_text("A short conclusion")
    assert [entry["action"] for entry in debates.accepted] == ["start", "retry", "start", "stop"]
    page.reload()
    expect(card).to_contain_text("Stopped")


def test_update_rejection_keeps_question(workspace):
    page, expect, base, debates, posts = workspace
    enter(page, base, "pilot-empty")
    debates.updating = True
    text = "/debate Astra, Opus: Map storage"
    send(page, text)
    expect(page.locator(".dock")).to_contain_text("Could not update the debate")
    expect_draft(composer(page), text)
    assert not debates.accepted
    assert [r["action"] for r in posts] == ["prepare", "start"]
    debates.updating = False
    composer(page).press("ControlOrMeta+Enter")
    expect(page.locator(".debate-card")).to_contain_text("Map storage")
    expect_draft(composer(page), "")
    assert len(debates.accepted) == 1


@pytest.mark.parametrize("offline", [(320, 640, "dark")], indirect=True)
def test_missing_models_defaults_and_confirm_cost(offline):  # noqa: F811
    page, expect = offline
    page.evaluate("""localStorage.setItem("huo-client:appearance:v1",
        JSON.stringify({palette:"huo",ui:"xl",chat:"xl"}))""")
    page.reload()
    composer(page).wait_for()
    send(page, "Quiero un debate entre tres modelos sobre rutas")
    form = page.locator(".debate-popup")
    expect(form.locator(".model-field")).to_have_count(3)
    button(form, "Use my models").click()
    expect(button(form, "Start debate")).to_be_disabled()
    button(form, "Remove participant 3").click()
    expect(button(form, "Start debate")).to_be_enabled()
    form.locator("summary").click()
    save(page, "xl")
    page.keyboard.press("Escape")
    send(page, "/debate Astra, ollama/local: Maps tomorrow")
    start = button(form, "Start now")
    expect(start).to_be_disabled()
    form.get_by_role("checkbox").check()
    expect(start).to_be_enabled()
    page.keyboard.press("Escape")
    expect_draft(composer(page), "/debate Astra, ollama/local: Maps tomorrow")


def test_file_never_enters_debate_and_survives_lost_reply(workspace):
    page, expect, base, debates, posts = workspace
    enter(page, base)
    page.locator(".dock input[type=file]").set_input_files(
        {"name": "local.txt", "mimeType": "text/plain", "buffer": b"private attachment"})
    send(page, "/debate Astra, Sonnet: Safe recovery")
    form = page.locator(".debate-popup")
    expect(form).to_contain_text("Attachments and quotes stay")
    assert [entry["action"] for entry in posts] == ["prepare"]

    def lose_reply(route):
        if route.request.method == "POST":
            response = route.fetch()
            assert response.status == 200
            route.abort()
        else:
            route.continue_()

    page.route(base + "/api/pilot-debates/pilot-a", lose_reply)
    button(form, "Start debate").click()
    expect(page.locator(".debate-card")).to_contain_text("Safe recovery")
    expect_draft(composer(page), "")
    expect(page.locator(".draft-files")).to_contain_text("local.txt")
    assert len(debates.accepted) == 1
    assert all("files" not in entry and "local.txt" not in str(entry) for entry in posts)


@pytest.mark.parametrize("pause", ["prepare", "start"])
def test_edit_while_waiting_for_server(workspace, pause):
    page, expect, base, debates, posts = workspace
    page.add_init_script("""{
      const original=window.fetch;
      window.fetch=async (url,options)=>{
        const result=await original(url,options);
        if(String(url).startsWith("/api/pilot-debates/") && options?.method==="POST" &&
           JSON.parse(options.body).action==="PAUSE") {
          await new Promise(resolve=>{
            window.releaseDebate=resolve;
            document.documentElement.dataset.responseHeld="true";
          });
        }
        return result;
      };
    }""".replace("PAUSE", pause))
    enter(page, base, "pilot-empty")
    send(page, "/debate Astra, Sonnet: Original question")
    expect(page.locator("html")).to_have_attribute("data-response-held", "true")
    fill_draft(composer(page), "/debate A new question")
    composer(page).press("ControlOrMeta+Enter")
    page.evaluate("window.releaseDebate()")
    expect(button(page.locator(".dock"), "Start a debate")).to_be_enabled()
    expect_draft(composer(page), "/debate A new question")
    if pause == "prepare":
        assert not debates.accepted
        assert [r["action"] for r in posts] == ["prepare"]
    else:
        expect(page.locator(".debate-card")).to_contain_text("Original question")
        assert [entry["action"] for entry in debates.accepted] == ["start"]
