"""Opt-in rendered check of AO-08 worker requests in /chat (BATON_VISUAL_SMOKE=1)."""
import os

import pytest

from baton import worker_requests
from test_ao08_worker_requests import BLOCK
from test_chat_browser import ARTIFACTS, contrast_failures
import test_chat_workers_browser as workers_visual

chromium = workers_visual.chromium
worker_server = workers_visual.worker_server

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)


@pytest.mark.parametrize("layout,width,height", [("desktop", 1280, 900), ("mobile", 390, 844)])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_request_card_shows_the_worker_and_approve_launches_it(chromium, worker_server, layout, width, height, theme):
    browser, expect = chromium
    base, tid, ctx, _desktop = worker_server
    history = ctx.chat_history
    history.update_mode(tid, "full")        # a chat in Confirm would get no worker in a work folder
    # The agent's answer with the block, and the request Huo saved when the turn ended.
    history.append_message(tid, "user", "¿Y las pruebas?")
    history.append_message(tid, "assistant", BLOCK)
    worker_requests.record(ctx.store.dir, tid, worker_requests.parse(BLOCK), confined=False)
    history.append_message(tid, "system", "Write the tests for the login form", meta="worker-request:tests-login")
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert page.goto(f"{base}/chat?agent=codex&thread={tid}").ok
        card = page.locator(".wreq-card")
        expect(card).to_have_count(1)
        expect(card).to_contain_text("Petición de worker")
        expect(card).to_contain_text("Run them with pytest -q.")          # the full instructions
        expect(card.locator(".wreq-perm")).to_contain_text("Todos los permisos")
        expect(card.locator("select option").first).to_contain_text("(sugerido)")
        # The block itself is not shown as text in the answer.
        expect(page.locator(".msg-assistant").last).not_to_contain_text("id: tests-login")
        expect(page.locator(".msg-assistant").last).to_contain_text("I will go on with the form meanwhile.")
        ARTIFACTS.mkdir(exist_ok=True)
        card.scroll_into_view_if_needed()
        page.screenshot(path=ARTIFACTS / f"worker-request-{layout}-{theme}.png", animations="disabled")
        failures = contrast_failures(page, "request")
        # Change opens a note box; Approve launches the worker and the card says so.
        card.get_by_role("button", name="Cambiar").click()
        expect(card.locator(".wreq-note")).to_be_visible()
        card.locator("select").select_option("codex|gpt-6.2-astra")
        card.get_by_role("button", name="Aprobar").click()
        expect(card.locator(".worker-state")).to_have_text("aprobada")
        expect(card.get_by_role("link", name="Ver tarea")).to_be_visible()
        expect(page.locator(".worker-card:not(.is-result):not(.wreq-card)")).to_have_count(1)
        task, = ctx.store.for_thread(tid)
        assert (task.agent, task.model) == ("codex", "gpt-6.2-astra")
        # A reload draws the request card once, already answered.
        page.reload()
        expect(page.locator(".wreq-card")).to_have_count(1)
        expect(page.locator(".wreq-card .worker-state")).to_have_text("aprobada")
        assert not failures, failures
    finally:
        context.close()
