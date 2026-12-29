"""HF-14. Defaults have a purpose and a lifetime, even without a Huo server."""

import pytest

from hf13_browser import _button, offline  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from hf14_browser import _activate, _model, _open, _provider
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _go(page, route):
    page.goto(page.url.split("#")[0] + "#" + route)


def _choose(page, expect, purpose, provider, model, label):
    phone = page.viewport_size["width"] <= 390
    field = _button(page, purpose)
    _activate(field, phone)
    dialog = page.get_by_role("dialog", name=purpose, exact=True)
    _activate(_provider(dialog, provider), phone)
    _activate(_model(dialog, model), phone)
    _activate(_button(dialog, "Apply"), phone)
    expect(dialog).to_be_hidden()
    expect(field).to_contain_text(label)


@pytest.mark.parametrize("offline", [(390, 844, "light"), (1440, 900, "dark")], indirect=True)
def test_independent_defaults_follow_their_page(offline):  # noqa: F811
    page, expect = offline
    _go(page, "townhall")
    _choose(page, expect, "Participant 1", "opencode", "opencode-go/orbit", "Orbit")
    expect(_button(page, "Participant 2")).to_contain_text("Opus")
    expect(_button(page, "Moderator")).to_contain_text("Astra")
    _go(page, "recurring")
    _choose(page, expect, "Scheduled tasks", "local", "ember:7b", "Ember 7B")
    _go(page, "tasks")
    _choose(page, expect, "New tasks", "gemini", "Flash", "Flash")
    expect(page.locator('[data-task-row="pilot-review"]')).to_be_visible()
    _go(page, "settings")
    _button(page, "Default models").click()
    for purpose, label in (("New tasks", "Flash"), ("Scheduled tasks", "Ember 7B"),
                           ("Participant 1", "Orbit"), ("Participant 2", "Opus"), ("Moderator", "Astra")):
        expect(_button(page, purpose)).to_contain_text(label)
    _choose(page, expect, "Moderator", "claude-code", "Sonnet", "Sonnet")
    _go(page, "townhall")
    expect(_button(page, "Moderator")).to_contain_text("Sonnet")
    page.reload()
    expect(_button(page, "Moderator")).to_contain_text("Astra")


def test_new_chat_uses_default_once_and_keeps_draft(offline):  # noqa: F811
    page, expect = offline
    _go(page, "settings/models")
    page.reload()
    _choose(page, expect, "New chats", "claude-code", "Opus", "Opus")
    _go(page, "chat/pilot-empty")
    expect(_button(page, "Model details")).to_contain_text("Opus")
    fill_draft(composer(page), "A useful example")
    _go(page, "settings/models")
    _choose(page, expect, "New chats", "codex", "Astra", "Astra")
    _go(page, "chat/pilot-empty")
    expect(_button(page, "Model details")).to_contain_text("Opus")
    expect_draft(composer(page), "A useful example")


def test_shortcuts_only_stage_available_models(offline):  # noqa: F811
    page, expect = offline
    dialog = _open(page)
    search = dialog.get_by_role("searchbox", name="Search models")
    search.press("Alt+ArrowUp")
    expect(_provider(dialog, "claude-code")).to_have_attribute("aria-pressed", "true")
    search.press("Alt+ArrowUp")
    search.press("Control+2")
    expect(_model(dialog, "Astra-mini")).to_have_attribute("aria-pressed", "true")
    search.press("Control+3")
    expect(_model(dialog, "Astra-mini")).to_have_attribute("aria-pressed", "true")
    search.press("Control+1")
    search.press("ArrowRight")
    expect(dialog.locator('[data-effort=""]')).to_be_focused()
    page.keyboard.press("h")
    expect(dialog.locator('[data-effort="high"]')).to_be_focused()
    page.keyboard.press("Space")
    page.keyboard.press("ArrowLeft")
    expect(search).to_be_focused()
    _button(dialog, "Apply").press("Enter")
    expect(_button(page, "Model details")).to_contain_text("Astra High")


def test_same_model_from_legacy_display_label_needs_no_confirmation(offline):  # noqa: F811
    page, expect = offline
    _go(page, "chat/studio")
    expect(_button(page, "Model details")).to_contain_text("Local")
    dialog = _open(page)
    expect(_model(dialog, "ollama/local")).to_have_attribute("aria-pressed", "true")
    _button(dialog, "Apply").click()
    expect(dialog).to_be_hidden()
    expect(_button(page, "Model details")).to_contain_text("Local")


@pytest.mark.parametrize("offline", [(320, 620, "dark"), (390, 844, "light"), (800, 390, "dark")], indirect=True)
def test_picker_bounds_and_empty_search(offline):  # noqa: F811
    page, expect = offline
    width, height = page.viewport_size.values()
    dialog = _open(page, width <= 390)
    search = dialog.get_by_role("searchbox", name="Search models")
    search.fill("unknown-model")
    expect(dialog.get_by_role("status")).to_have_text("No matching models")
    action = _button(dialog, "Apply")
    expect(action).to_be_disabled()
    search.fill("preview")
    expect(_model(dialog, "Astra-preview")).to_be_disabled()
    expect(action).to_be_disabled()
    _provider(dialog, "codex").click()
    expect(action).to_be_enabled()
    for element in (dialog, search, action, dialog.locator("[data-speed=fast]")):
        expect(element).to_be_in_viewport(ratio=0.99)
        box = element.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
        assert box["y"] >= 0 and box["y"] + box["height"] <= height
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
