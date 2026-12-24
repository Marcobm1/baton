"""LE-22 in a real browser: the box where he writes, on a phone and on a PC, in Paper and Night.

The container is ``Here`` (test_le22_his_code.py): the real tests of the example, run by this Python."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from baton.learn_run import LearnRunner
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_le22_his_code import PART, Here
from test_learn_pages import ES, EXAMPLE
from test_learn_run_browser import BASE, _check
from test_learn_shell_browser import GROUND


@pytest.fixture
def opened(chromium, tmp_path, monkeypatch, request):  # noqa: F811
    async def no_projects(self, force=False):
        return [], []

    width, scheme = request.param
    monkeypatch.setattr(github.Hub, "load", no_projects)
    settings = Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(EXAMPLE))
    client = TestClient(web.create_app(settings))
    client.app.state.ctx.learn_runner = LearnRunner(settings.data_dir, sandbox=Here())
    browser, expect = chromium
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 860}, is_mobile=phone, has_touch=phone, color_scheme=scheme,
                                  reduced_motion="reduce")
    context.route(f"{BASE}/**", serve_from(client))
    page, errors = context.new_page(), []
    page.on("pageerror", lambda err: errors.append(str(err)))
    assert page.goto(BASE + PART).ok
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == GROUND[scheme]
    yield page, expect, client, f"{width}-{scheme}"
    assert errors == []
    context.close()


@pytest.mark.parametrize("opened", [(390, "light"), (390, "dark"), (1440, "light"), (1440, "dark")], indirect=True)
def test_he_writes_checks_asks_for_a_hint_and_solves_it(opened):
    page, expect, client, where = opened
    block = page.locator("[data-learn-try]")
    box, go, out = block.locator("textarea"), block.locator("[data-learn-run-go]"), block.locator(".learn-run-result")
    expect(go).to_be_visible()
    expect(go).to_have_text(ES["learn_code_check"])
    expect(block.locator("[data-learn-try-restart]")).to_be_hidden()          # nothing of his yet
    assert go.bounding_box()["height"] >= 44
    phone = where.startswith("390")
    expect(block.locator(".learn-try-keys")).to_be_visible(visible=phone)
    assert page.evaluate("e => parseFloat(getComputedStyle(e).fontSize)", box.element_handle()) >= (16 if phone else 13)

    go.click()
    expect(out.locator(".learn-run-status")).to_have_text(ES["learn_code_right"] % (2, 3))
    expect(out).to_contain_text("with_item(mine, 3)")
    block.scroll_into_view_if_needed()
    _check(page, f"wrong {where}")
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    block.screenshot(path=ARTIFACTS / f"le22-wrong-{where}.png")

    block.locator("[data-learn-hint]").click()
    expect(block.locator("[data-learn-hints] li")).to_have_count(1)
    expect(block.locator("[data-learn-hint]")).to_have_text(ES["learn_code_hint"] % (2, 3))

    # Enter keeps the indent and adds one after a colon.
    box.fill("")
    box.press_sequentially("def with_item(items, item):\nreturn items + [item]")
    assert box.input_value() == "def with_item(items, item):\n    return items + [item]"
    box.press("Control+Enter")
    expect(out.locator(".learn-run-status")).to_have_text(ES["learn_code_passed"] % (3, 3))
    expect(block.locator("[data-learn-try-done]")).to_be_visible()
    out.locator("summary").click()
    expect(out.locator("dd")).to_have_count(3)
    block.scroll_into_view_if_needed()
    _check(page, f"right {where}")
    block.screenshot(path=ARTIFACTS / f"le22-right-{where}.png")

    page.reload()
    expect(box).to_have_value("def with_item(items, item):\n    return items + [item]")
    expect(block.locator("[data-learn-try-done]")).to_be_visible()
    again = block.locator("[data-learn-try-restart]")
    again.click()
    assert "items.append(item)" in box.input_value()
    expect(again).to_have_text(ES["learn_code_back"])
    again.click()
    assert "items + [item]" in box.input_value()


@pytest.mark.parametrize("opened", [(390, "light"), (1440, "light")], indirect=True)
def test_the_keys_of_the_box(opened):
    page, expect, client, where = opened
    block = page.locator("[data-learn-try]")
    box = block.locator("textarea")
    text = lambda: box.input_value()  # noqa: E731
    box.fill("a\nb\n\nc")
    page.evaluate("e => e.setSelectionRange(0, 3)", box.element_handle())
    box.press("Tab")
    assert text() == "    a\n    b\n\nc"
    box.press("Shift+Tab")
    assert text() == "a\nb\n\nc"
    box.press("Control+z")
    assert text() == "    a\n    b\n\nc"                                    # what the box writes is undone as what he writes

    box.fill("if x:")
    box.press("End")
    box.press("Enter")
    assert text() == "if x:\n    "
    box.press("Backspace")
    assert text() == "if x:\n"
    if where.startswith("390"):
        keys = block.locator(".learn-try-keys")
        keys.get_by_role("button", name=ES["learn_code_indent"]).click()
        keys.get_by_role("button", name="[", exact=True).click()
        assert text() == "if x:\n    ["
        assert page.evaluate("document.activeElement.matches('[data-learn-try-code]')")
        keys.get_by_role("button", name=ES["learn_code_outdent"]).click()
        assert text() == "if x:\n["

    # The way out with the keyboard: Escape, then Tab.
    before = text()
    box.press("Escape")
    with page.expect_response(lambda reply: reply.url.endswith("/keep")):      # left without checking, it is kept
        box.press("Tab")
    assert text() == before and not page.evaluate("document.activeElement.matches('[data-learn-try-code]')")
    kept = client.app.state.ctx.learn_code.of_part("01-python-basics", "01-lists", "02-copies")["with-item"]
    assert (kept.code, kept.tries) == (before.strip("\n"), 0)

    # Who goes through the page with Tab goes through the box too: it is his indent only once he is at work in it.
    here = "document.activeElement.matches('[data-learn-try-code]')"
    before = text()
    for key, back in (("Tab", "Shift+Tab"), ("Shift+Tab", "Tab")):
        page.evaluate("document.activeElement.blur()")
        page.evaluate("e => e.focus()", box.element_handle())
        page.keyboard.press(key)
        assert text() == before and not page.evaluate(here), key
        page.keyboard.press(back)
        assert text() == before and page.evaluate(here), key
    box.click()
    page.keyboard.press("Tab")
    assert text() != before
