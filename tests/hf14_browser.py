"""HF-14. Pick models in the offline sample and exercise the read-only catalogue over loopback."""

import pytest

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls, viewport  # noqa: F401
from hf13_browser import _attach, _button, offline  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _activate(button, phone=False):
    if phone:
        button.tap()
    else:
        button.press("Enter")


def _open(page, phone=False):
    _activate(_button(page, "Model details"), phone)
    return page.get_by_role("dialog", name="Model details", exact=True)


def _provider(dialog, agent):
    return dialog.locator(f'[data-provider-id="{agent}"]')


def _model(dialog, model):
    return dialog.locator(f'[data-model-id="{model}"]')


def _draft(page):
    field = composer(page)
    fill_draft(field, "Check the map")
    _attach(page)
    return field.element_handle()


def _intact(page, expect, original):
    field = composer(page)
    expect_draft(field, "Check the map")
    assert field.evaluate("(node, original) => node === original", original)
    expect(page.locator(".draft-files")).to_contain_text("local-notes.txt")


@pytest.mark.parametrize("offline", [(w, h, theme) for w, h in ((390, 844), (1440, 900), (1920, 1032))
                                     for theme in ("light", "dark")], indirect=True)
def test_four_providers_with_one_draft(offline):  # noqa: F811
    page, expect = offline
    phone = page.viewport_size["width"] == 390
    original = _draft(page)
    trigger = _button(page, "Model details")
    expect(trigger).to_contain_text("Neon")
    for agent, model, label, effort, fast in (
        ("codex", "Astra", "Astra", "xhigh", True),
        ("claude-code", "Opus", "Opus", "max", True),
        ("gemini", "Neon", "Neon", "medium", False),
        ("opencode", "opencode-go/orbit", "Orbit", "", False),
    ):
        dialog = _open(page, phone)
        _activate(_provider(dialog, agent), phone)
        row = _model(dialog, model)
        _activate(row, phone)
        expect(row).to_have_attribute("aria-pressed", "true")
        if effort:
            choice = dialog.locator(f'[data-effort="{effort}"]')
            _activate(choice, phone)
            expect(choice).to_have_attribute("aria-checked", "true")
        else:
            expect(dialog.locator('[data-effort]:not([data-effort=""])')).to_have_count(0)
        speed = dialog.locator('[data-speed="fast"]')
        if fast:
            _activate(dialog.locator('[data-speed="standard"]'), phone)
            _activate(speed, phone)
            expect(speed).to_have_attribute("aria-checked", "true")
        else:
            expect(speed).to_have_count(0)
        if agent == "codex":
            expect(_model(dialog, "Astra-preview")).to_be_disabled()
            expect(dialog).to_be_in_viewport(ratio=1)
            _capture(page, "models")
        _activate(_button(dialog, "Apply"), phone)
        expect(dialog).to_be_hidden()
        expect(trigger).to_contain_text(label)
        _intact(page, expect, original)
        expect(page.locator("article")).to_have_count(0)

    # Prove the attachment is still usable, then check the first turn started a session.
    _activate(_button(page, "Add to sample chat in this tab"), phone)
    expect(page.locator("article .body")).to_have_text("Check the map\n[local-notes.txt]")
    dialog = _open(page, phone)
    _activate(_provider(dialog, "local"), phone)
    _activate(_model(dialog, "ember:7b"), phone)
    _activate(_button(dialog, "Apply"), phone)
    _activate(_button(page, "Change model"), phone)
    expect(trigger).to_contain_text("Ember 7B")


def test_keyboard_search_preview_and_escape(offline):  # noqa: F811
    page, expect = offline
    original = _draft(page)
    trigger = _button(page, "Model details")
    dialog = _open(page)
    search = dialog.get_by_role("searchbox", name="Search models")
    search.fill("astra")
    expect(_model(dialog, "Astra-preview")).to_be_disabled()
    search.press("ArrowDown")
    search.press("Enter")
    expect(_model(dialog, "Astra-mini")).to_have_attribute("aria-pressed", "true")
    expect(dialog.locator("[data-speed=fast]")).to_have_count(0)
    search.press("ArrowUp")
    search.press("Enter")
    expect(_model(dialog, "Astra")).to_have_attribute("aria-pressed", "true")
    search.press("Escape")
    expect(dialog).to_be_hidden()
    expect(trigger).to_be_focused()
    expect(trigger).to_contain_text("Neon")
    _intact(page, expect, original)


@pytest.mark.parametrize("offline", [(320, 620, "light"), (390, 844, "dark")], indirect=True)
def test_touch_local_rows_and_tab_favorites(offline):  # noqa: F811
    page, expect = offline
    dialog = _open(page, True)
    _provider(dialog, "local").tap()
    expect(_model(dialog, "ember:32b")).to_be_disabled()
    _model(dialog, "ember:7b").tap()
    expect(dialog.locator("[data-speed=fast]")).to_have_count(0)
    _button(dialog, "Apply").tap()
    expect(_button(page, "Model details")).to_contain_text("Ember 7B")
    _open(page, True)
    _provider(dialog, "claude-code").tap()
    favorite = dialog.locator('[data-favorite-id="Sonnet"]')
    favorite.tap()
    page.keyboard.press("Escape")
    _open(page, True)
    _provider(dialog, "favorites").tap()
    expect(_model(dialog, "Sonnet")).to_be_visible()
    expect(_model(dialog, "Opus")).to_have_count(0)
    _model(dialog, "Sonnet").tap()
    expect(dialog.locator("[data-speed=fast]")).to_have_count(0)
    _button(dialog, "Apply").tap()
    expect(_button(page, "Model details")).to_contain_text("Sonnet")
    page.reload()
    _open(page, True)
    _provider(dialog, "favorites").tap()
    expect(_model(dialog, "Astra")).to_be_visible()
    expect(_model(dialog, "Sonnet")).to_have_count(0)


def test_existing_chat_requires_confirmation(offline):  # noqa: F811
    page, expect = offline
    page.goto(page.url.split("#")[0] + "#chat/pilot-a")
    trigger = _button(page, "Model details")
    expect(trigger).to_contain_text("Astra")
    original = _draft(page)
    for action, expected in (("Cancel", "Astra"), ("Change model", "Opus")):
        dialog = _open(page)
        _provider(dialog, "claude-code").click()
        _model(dialog, "Opus").click()
        _button(dialog, "Apply").click()
        expect(_button(page, "Change model")).to_be_visible()
        _button(page, action).click()
        if action == "Cancel" and dialog.is_visible():
            page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        expect(trigger).to_contain_text(expected)
        _intact(page, expect, original)


def test_catalogue_reads_retry_and_late_reply(controls):  # noqa: F811
    page, expect, base, phone = controls
    requests = []
    page.on("request", lambda r: requests.append((r.method, r.url)) if "/api/agent-models" in r.url else None)
    # Hold a completed response past any cancellation. No sleeps or server timing assumptions.
    page.add_init_script("""
        const read = window.fetch.bind(window);
        let fail = true;
        window.fetch = async (url, options) => {
            const response = await read(url, options);
            if (response.url.endsWith('/api/agent-models?agent=codex&composer=1')) {
                const data = await response.json();
                await new Promise(resolve => window.releaseCodex = resolve);
                return Response.json(data);
            }
            if (fail && response.url.endsWith('/api/agent-models?agent=claude-code&composer=1')) {
                fail = false;
                return new Response(null, {status:503});
            }
            return response;
        };
    """)
    page.goto(base + "#chat/pilot-empty")
    original = _draft(page)
    assert not requests
    dialog = _open(page, phone)
    expect(_model(dialog, "Neon")).to_be_visible()
    _activate(_provider(dialog, "codex"), phone)
    page.wait_for_function("() => typeof window.releaseCodex === 'function'")
    _activate(_provider(dialog, "claude-code"), phone)
    expect(dialog.get_by_role("alert")).to_be_visible()
    _activate(_button(dialog, "Retry"), phone)
    _activate(_model(dialog, "Opus"), phone)
    expect(dialog.get_by_role("alert")).to_have_count(0)
    page.evaluate("""() => {
        window.releaseCodex();
        return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }""")
    expect(_model(dialog, "Opus")).to_have_attribute("aria-pressed", "true")
    expect(_model(dialog, "Astra")).to_have_count(0)
    _activate(_button(dialog, "Apply"), phone)
    expect(_button(page, "Model details")).to_contain_text("Opus")
    _intact(page, expect, original)
    # Re-opening an already visited provider reuses its own read, including the late result.
    dialog = _open(page, phone)
    _activate(_provider(dialog, "codex"), phone)
    expect(_model(dialog, "Astra")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    assert requests == [("GET", f"{base}/api/agent-models?agent={agent}&composer=1")
                        for agent in ("gemini", "codex", "claude-code", "claude-code")]
