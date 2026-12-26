"""HX-04 in a real browser: the ways on from a conversation, and the way back to its place."""

from __future__ import annotations

import pytest

from baton import chat_workers
from baton.task_store import Task, TaskStore
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401


@pytest.mark.parametrize("width", [1440, 390])
def test_a_task_goes_back_to_where_the_chat_started_it(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    store = TaskStore(history.data_dir)
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch",
                                folder_label="scratch", title="Avisos duplicados")["id"]
    for i in range(12):
        history.append_message(tid, "user", f"Pregunta {i}")
        history.append_message(tid, "assistant", f"Respuesta {i}\n\n" + "Una frase del texto. " * 60)
        if i == 4:
            store.save(Task("t-aviso", "u/lector", "Un aviso por tarea", "", "codex", "local", 1.0, status="done",
                                summary="Hecho.", finished_at=2.0, chat_thread_id=tid))
            history.append_message(tid, "system", "Un aviso por tarea", meta=chat_workers.launch_meta("t-aviso"))
            history.append_message(tid, "system", "Hecho.", meta=chat_workers.result_meta("t-aviso"))
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        posts: list[str] = []
        page.on("request", lambda r: posts.append(r.url) if r.method != "GET" else None)
        page.goto(f"{base}/tasks/t-aviso")
        page.locator("[data-chat-origin]").click()
        card = page.locator('.worker-card:not(.is-result)[data-worker="t-aviso"]')
        expect(card).to_be_in_viewport(ratio=1)
        page.wait_for_timeout(700)
        expect(card).to_be_in_viewport(ratio=1)
        assert "#" not in page.url          # a reload opens at the end, as always

        page.locator("[data-chat-menu] summary").click()
        ways = page.locator("[data-to-task]")
        assert ways.evaluate_all("els => els.map(e => e.getAttribute('href'))") == [
            f"/tasks/new?from_thread={tid}", f"/townhall?from_thread={tid}#council", f"/townhall?from_thread={tid}#orchestrator"]
        if width > 1360:
            page.keyboard.press("Escape")
            side = page.locator("[data-thread-card]")
            if side.is_hidden():
                page.locator("[data-card-toggle]").click()
            expect(side.get_by_role("button", name="Un aviso por tarea")).to_be_visible()
            side.locator('a[href*="#council"]').click()
        else:
            ways.nth(1).click()
        # HX-143: the chat now offers a quick start and keeps the original full form.
        page.locator("[data-debate-advanced]").click()
        topic = page.locator("#th-topic")
        expect(topic).to_be_visible()
        assert topic.input_value().startswith("Avisos duplicados") and "Pregunta 11" in topic.input_value()
        expect(page.locator("[data-th-form] .from-chat").first).to_contain_text("Avisos duplicados")
        # Looking at all of it started nothing: only that he has seen it is said (HX-127).
        assert [u for u in posts if not u.endswith(("/seen", "/read", "/api/workspace/marks"))] == [] and not faults
    finally:
        context.close()
