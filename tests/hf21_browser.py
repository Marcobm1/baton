"""HF-21. Keep tasks, helpers and versions in the owning conversation."""

import os
from pathlib import Path

import pytest

from hf13_browser import offline  # noqa: F401
from hf13_helpers import composer, expect_draft, expect_selection, fill_draft, select_draft
from hf18_browser import button, enter, send, workspace  # noqa: F401
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def capture(page, name):
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.locator(".worker-reading,.worker-footer,.agent-index,.child-panel").evaluate_all(
        "items=>items.every(e=>e.scrollWidth<=e.clientWidth+1)")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        theme = "dark" if page.evaluate("document.documentElement.classList.contains('dark')") else "light"
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-lineage-{name}.png", animations="disabled")


@pytest.mark.parametrize("offline", [(w, h, theme) for w, h in ((390, 844), (1440, 900))
                                     for theme in ("light", "dark")], indirect=True)
def test_waiting_agent_with_report_and_tab_navigation(offline):  # noqa: F811
    page, expect = offline
    page.evaluate("location.hash='chat/pilot-a'")
    expect(page.locator("main header")).to_contain_text("Layout and keyboard navigation")
    field = composer(page)
    fill_draft(field, "Keep this draft")
    select_draft(field, 5, 9)
    button(page, "Details").click()
    card = page.locator("[data-thread-details-card]")
    button(card, "Agent list options").click()
    button(page, "Waiting only").click()
    expect(card.locator("[data-worker]")).to_have_count(1)
    card.locator('[data-worker="pilot-access"]').click()
    panel = page.get_by_role("tabpanel")
    expect(panel.locator('[data-execution="waiting"]')).to_be_visible()
    expect(panel.locator('[data-report="available"]')).to_have_text("Report available")
    expect(panel.locator(".worker-decision")).to_contain_text("Approve the updated mobile snapshots?")
    expect(panel.locator('[data-speaker="assistant"]')).to_contain_text("larger text")
    expect(button(panel, "Approve")).to_have_count(0)
    capture(page, "waiting")
    button(page, "Open related conversation").click()
    search = panel.get_by_role("searchbox", name="Find an agent or version")
    expect(panel.locator("[data-worker]")).to_have_count(5)
    expect(panel.locator("section").first).to_contain_text("Needs your input")
    capture(page, "index")
    search.fill("no matches")
    expect(panel).to_contain_text("No matching agents or versions")
    search.fill("gemini")
    expect(panel.locator("[data-worker]")).to_have_count(1)
    panel.locator('[data-worker="pilot-keys"]').press("Enter")
    expect(panel).to_contain_text("Restored keyboard focus")
    expect(panel.locator('[data-execution="done"]')).to_be_visible()
    expect(panel.locator(".worker-decision")).to_have_count(0)
    add = button(page, "Open related conversation")
    expect(add).to_be_in_viewport(ratio=0.95)
    page.get_by_role("tab", selected=True).press("ArrowLeft")
    expect(search).to_have_value("gemini")
    page.get_by_role("tab", selected=True).press("Home")
    expect(panel.locator(".worker-decision")).to_be_visible()
    button(page.locator(".child-panel"), "Collapse panel").click()
    expect(field).to_be_focused()
    expect_draft(field, "Keep this draft")
    expect_selection(field, 5, 9)


def launch_helper(page, expect, text):
    button(page, "Helpers").click()
    send(page, expect, text, "Ask a helper")
    link = page.locator(".lineage-link").filter(has_text=text)
    expect(link).to_be_enabled()
    return link


@pytest.mark.parametrize("workspace", [(390, "light"), (1440, "dark")], indirect=True)
def test_live_helper_can_report_failure_without_completing_parent(workspace):  # noqa: F811
    page, expect, base, _, turns, posts = workspace
    enter(page, expect, base)
    send(page, expect, "An unrelated parent task")
    link = launch_helper(page, expect, "Compare both paths")
    fill_draft(composer(page), "Keep typing")
    link.click()
    panel = page.get_by_role("tabpanel")
    expect(panel.locator('[data-execution="running"]')).to_be_visible()
    expect(panel).to_contain_text("Report pending")
    expect(panel).not_to_contain_text("An unrelated parent task")
    expect(panel.locator(".worker-model [data-provider-mark]")).to_have_count(0)
    ident = page.locator(".child-panel").get_attribute("data-side-chat-pane")
    turns.finish_helper("pilot-a", ident, "failed", "One path could not be read.")
    expect(panel.locator('[data-execution="failed"]')).to_be_visible()
    expect(panel.locator('[data-report="available"]')).to_be_visible()
    expect(panel).to_contain_text("One path could not be read.")
    expect(button(panel, "Stop helper")).to_have_count(0)
    capture(page, "failed")
    button(page.locator(".child-panel"), "Collapse panel").click()
    expect_draft(composer(page), "Keep typing")
    expect(button(page, "Stop reply")).to_be_enabled()
    assert [body["action"] for _, body in posts] == ["send", "helper"]


def test_stopping_from_child_tab_only_targets_that_helper(workspace):  # noqa: F811
    page, expect, base, _, turns, posts = workspace
    enter(page, expect, base)
    send(page, expect, "Parent task")
    first = launch_helper(page, expect, "First child")
    second = launch_helper(page, expect, "Second child")
    first.click()
    child = page.locator(".child-panel")
    expect(child.locator(".worker-reading")).to_contain_text("First child")
    ident = child.get_attribute("data-side-chat-pane")
    button(child, "Stop helper").click()
    expect(child.locator('[data-execution="stopped"]')).to_be_visible()
    expect(child.locator('[data-report="none"]')).to_be_visible()
    expect(first).to_have_count(0)
    expect(second).to_be_visible()
    expect(button(page.locator(".dock"), "Stop reply")).to_be_visible()
    assert [body["action"] for _, body in posts] == ["send", "helper", "helper", "stopHelper"]
    assert turns.accepted[-1]["target"] == ident
    second.click()
    expect(child.locator('[data-execution="running"]')).to_be_visible()
    expect(child.locator(".worker-reading")).not_to_contain_text("First child")


def version(page, expect, *, original=False):
    button(page, "Details").click()
    card = page.locator("[data-thread-details-card]")
    row = card.locator('[data-worker^="version-"]')
    expect(row).to_be_visible()
    # The details card yields its place to the opened tab on smaller desktops.
    if original:
        expect(card.locator('[data-worker="pilot-access"]')).to_have_count(1)
    else:
        expect(card.locator('[data-worker="pilot-access"],[data-pull]')).to_have_count(0)
    row.click()
    panel = page.get_by_role("tabpanel")
    expect(panel.locator(".lineage-origin")).to_contain_text("Codex")
    expect(panel.locator(".lineage-origin")).to_contain_text("Claude Code")
    return panel


@pytest.mark.parametrize("transport", ["server", "portable"])
def test_handoff_history_is_private_until_selected(request, transport):
    if transport == "server":
        page, expect, base, *_ = request.getfixturevalue("workspace")
        enter(page, expect, base)
    else:
        page, expect = request.getfixturevalue("offline")
        page.evaluate("location.hash='chat/beacon'")
        button(page, "Try sending and queuing").click()
    fill_draft(composer(page), "Draft for the original")
    button(page, "Conversation actions").click()
    button(page, "Hand off").click()
    page.get_by_label("Reviewed handoff note").fill("Read only the approved note")
    button(page, "Create version").click()
    expect(page.locator('[data-turn="main"]')).to_have_count(0)
    fill_draft(composer(page), "Draft for the handoff")
    panel = version(page, expect)
    expect(panel.locator('[data-execution="idle"]')).to_be_visible()
    expect(panel.locator("[data-speaker]")).to_have_count(1)
    expect(panel.locator(".worker-reading")).to_contain_text("Read only the approved note")
    expect(panel).not_to_contain_text("Draft for the original")
    expect(panel.locator("[data-report]")).to_have_count(0)
    capture(page, "handoff-" + transport)
    button(page.locator(".child-panel"), "Collapse panel").click()
    button(page, "Details").click()
    button(page, "Conversation actions").click()
    page.get_by_label("Conversation version").select_option("main")
    expect(page.locator('[data-turn="main"]')).to_be_visible()
    expect_draft(composer(page), "Draft for the original")
    expect(page.get_by_role("tab")).to_have_count(0)
    panel = version(page, expect, original=transport == "server")
    expect(panel).not_to_contain_text("Read only the approved note")
    expect(panel.locator("[data-speaker]")).to_have_count(0)
    button(panel, "Open this version").click()
    expect(page.locator('[data-turn="main"]')).to_have_count(0)
    expect(page.locator(".child-panel")).to_have_count(0)
    expect_draft(composer(page), "Draft for the handoff")
