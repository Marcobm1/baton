"""HF-35. Exercise the portable reader and an opt-in, shared learning rehearsal."""

from contextlib import closing
import json
import os
from pathlib import Path

import pytest

from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf33_browser import button, options, portable
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


def fits(page, name):
    overflow = page.evaluate("""() => [...document.querySelectorAll(
        'html,.ln-root,.ln-scroll,.ln-split,.ln-quiz,.ln-reader,.ln-group,.ln-library,' +
        '.ln-progress,.ln-side,.ln-code,.ln-actions,.ln-root nav,.ln-row,.ln-add,.ln-prose'
    )].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>[el.className,el.scrollWidth,el.clientWidth])""")
    assert not overflow
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"learn-{name}.png", animations="disabled")


def tab(page, key):
    return page.locator(f'[data-learn-tab="{key}"]')


def answer(page, lesson, choice):
    page.locator(f'[data-question="{lesson}"] label').nth(choice).click()
    button(page, "Comprobar respuesta").click()


@pytest.mark.parametrize("width,theme", [(390, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_portable_lesson_progress_review_and_practice(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        requests = []
        context.on("request", lambda r: requests.append(r.url) if r.url.startswith("http") else None)
        if width == 390:
            portable(page, "projects")
            button(page, "Ver conversaciones").tap()
            page.locator(".places-trigger").tap()
            page.get_by_role("menuitem", name="Aprender").tap()
        else:
            portable(page, "learn")
        start = button(page, "Empezar lección")
        expect(start).to_be_visible()
        fits(page, f"{width}-{theme}-home")
        start.press("Enter")
        expect(page.locator(".ln-reader h2")).to_be_focused()
        page.keyboard.press("ArrowRight")
        expect(page.locator('[data-question="copies"]')).to_be_visible()
        page.keyboard.press("ArrowLeft")
        frame = page.frame_locator(".ln-widget iframe")
        frame.locator("summary").nth(1).click()
        expect(frame.locator("details[open] b")).to_have_text("3 kg")
        expect(frame.locator("script,a,form")).to_have_count(0)
        widget = page.locator(".ln-widget iframe")
        expect(widget).to_have_attribute("sandbox", "")
        expect(widget).to_have_attribute("referrerpolicy", "no-referrer")
        assert widget.evaluate("el=>el.contentDocument===null")
        fits(page, f"{width}-{theme}-lesson")
        button(page, "Modo concentración").press("Enter")
        expect(page.locator(".ln-side")).to_have_count(0)
        page.keyboard.press("Escape")
        button(page, "Dame una pista").click()
        expect(page.locator(".ln-tutor [role=status] p")).to_be_visible()
        note = page.get_by_role("textbox", name="Mis notas")
        note.fill("Índice inicial")
        note.press("ArrowLeft")
        note.press("Control+Enter")
        expect(page.locator(".ln-note [role=status]")).to_have_text("Guardado")
        button(page, "Marcar como leída").click()
        tab(page, "home").click()
        totals = page.locator(".ln-side progress")
        expect(totals.nth(0)).to_have_attribute("value", "1")
        expect(totals.nth(1)).to_have_attribute("value", "0")
        tab(page, "library").click()
        page.locator(".ln-library").get_by_role("searchbox").fill("indice INICIAL")
        expect(page.locator(".ln-library .ln-row")).to_have_count(1)
        page.locator('[data-lesson="lists"]').click()
        expect(note).to_have_value("Índice inicial")
        answer(page, "lists", 0)
        expect(page.locator('[data-correct="false"]')).to_be_visible()
        button(page, "Volver a intentar").click()
        expect(button(page, "Comprobar respuesta")).to_be_disabled()
        expect(tab(page, "review").locator("small")).to_have_text("2")
        tab(page, "review").click()
        answer(page, "mean", 0)
        button(page, "Siguiente pregunta").press("Enter")
        answer(page, "lists", 1)
        fits(page, f"{width}-{theme}-review")
        button(page, "Terminar repaso").press("Enter")
        expect(totals.nth(1)).to_have_attribute("value", "2")
        expect(tab(page, "review").locator("small")).to_have_count(0)
        portable(page, "learn/practice")
        code = page.get_by_role("textbox", name="Cuerpo de la función")
        code.fill("returnitems + [item]")
        code.press("Control+Enter")
        expect(page.locator('[data-correct="false"]')).to_be_visible()
        code.fill("return items + [item]")
        button(page, "Comprobar código").click()
        expect(page.locator('[data-correct="true"]')).to_be_visible()
        fits(page, f"{width}-{theme}-python")
        assert not requests


@pytest.mark.parametrize("width,theme", [(320, "dark"), (820, "light"), (1920, "dark")])
def test_large_text_and_readings_are_plain_text(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme, "en-US"))) as context:
        page = context.new_page()
        page.emulate_media(forced_colors="active")
        portable(page, "learn/lists")
        expect(page.locator(".ln-widget")).to_be_visible()
        page.evaluate("document.documentElement.style.fontSize='21px'")
        fits(page, f"{width}-contrast")
        tab(page, "readings").click()
        button(page, "Add reading").click()
        form = page.locator(".ln-add")
        title = form.locator("input")
        expect(title).to_be_focused()
        title.fill("X" * 101)
        body = "<b>Read</b>" + "y" * 1989
        form.locator("textarea").fill(body)
        expect(button(form, "Add reading")).to_be_disabled()
        title.press("Escape")
        expect(button(page, "Add reading")).to_be_focused()
        button(page, "Add reading").click()
        expect(form.locator("textarea")).to_have_value(body)
        title.fill("X" * 100)
        button(form, "Add reading").click()
        expect(page.locator(".ln-prose")).to_have_text(body)
        expect(page.locator(".ln-prose b")).to_have_count(0)
        fits(page, f"{width}-paper")
        button(page, "Mark as read").click()
        expect(button(page, "Move to unread")).to_be_visible()
        tab(page, "readings").click()
        expect(page.locator('.ln-log section').last.locator('[data-reading="p3"]')).to_be_visible()
        fits(page, f"{width}-readings")
        tab(page, "library").click()
        page.locator(".ln-library").get_by_role("searchbox").fill("<b>")
        expect(page.locator(".ln-library .ln-row")).to_have_count(1)
        fits(page, f"{width}-library")


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, learning=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def test_rehearsal_resolves_note_conflicts_explicitly(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        a, b = context.new_page(), context.new_page()
        signed_in(a, base, ctx)
        posts = []

        def track(req):
            if req.method == "POST" and req.url.startswith(base + "/pilot/api/"):
                posts.append((req.url, req.post_data_json["action"]))

        context.on("request", track)
        a.goto(base + "/pilot/#learn/lists")
        b.goto(base + "/pilot/#learn/lists")
        first = a.get_by_role("textbox", name="My notes")
        second = b.get_by_role("textbox", name="My notes")
        a.frame_locator(".ln-widget iframe").locator("summary").first.click(timeout=5000)
        expect(a.frame_locator(".ln-widget iframe").locator("details[open] b")).to_have_text("8 kg")
        second.fill("A second idea")
        first.fill("Original")
        button(a, "Save note").click()
        expect(b.locator(".ln-note [role=alert]")).to_contain_text("This note changed")
        expect(second).to_have_value("A second idea")
        button(b, "Keep my draft").click()
        button(b, "Save note").press("Enter")
        expect(first).to_have_value("A second idea")
        first.fill("Discard this")
        second.fill("Final")
        second.press("Control+Enter")
        button(a, "Load saved note").click()
        expect(first).to_have_value("Final")
        button(a, "Mark as read").click()
        expect(button(a, "Mark as read")).to_have_count(0)
        b.reload()
        expect(second).to_have_value("Final")
        assert [action for _, action in posts if action != "read"] == ["note", "note", "note", "mark"]
        assert all(url == base + "/pilot/api/learning" for url, _ in posts)


def test_failed_write_refreshes_without_replaying(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx = workspace
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        writes = []

        def intercept(route):
            data = route.request.post_data_json
            if data["action"] == "reading":
                writes.append(data)
                if len(writes) == 1:
                    return route.continue_(post_data=json.dumps({**data, "revision": 1}))
            return route.continue_()

        page.route("**/pilot/api/learning", intercept)
        page.goto(base + "/pilot/#learn/p2")
        note = page.get_by_role("textbox", name="My notes")
        note.fill("Retry this")
        button(page, "Save note").click()
        retry = page.locator(".ln-alert button")
        expect(page.locator(".ln-alert")).to_contain_text("Progress changed")
        expect(retry).to_be_enabled()
        expect(note).to_have_value("Retry this")
        retry.press("Enter")
        expect(button(page, "Save note")).to_be_enabled()
        assert len(writes) == 1
        button(page, "Save note").click()
        expect(page.locator(".ln-note [role=status]")).to_have_text("Saved")
        page.reload()
        expect(note).to_have_value("Retry this")
        assert len(writes) == 2 and writes[0] == writes[1]
