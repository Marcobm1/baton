"""HX-04 in a real browser: the Work tab, from the timeline to one task's changes and log."""

from __future__ import annotations

import subprocess
import time

import pytest

from baton.task_store import Task, TaskStore
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=folder, check=True,
                   capture_output=True)


@pytest.mark.parametrize("width", [1440, 390])
def test_the_work_tab_reads_everything_and_starts_nothing(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    store = TaskStore(history.data_dir)
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch",
                                folder_label="scratch", title="Avisos duplicados")["id"]
    history.append_message(tid, "user", "Salen dos avisos.")
    now = time.time()
    store.save(Task("t-old", "u/lector", "Primer intento", "", "codex", "local", now - 900, status="failed", branch="baton/t-old",
                    message="Se quedó sin tiempo.", finished_at=now - 700, chat_thread_id=tid))
    store.save(Task("t-new", "u/lector", "Un <b>aviso</b> por tarea", "Que salga uno.", "codex", "local", now - 60, status="done",
                    summary="Quité la segunda llamada.\n\n<img src=x onerror=window.bad=1>", branch="baton/t-new",
                    base="main", start_from="baton/t-old", finished_at=now - 5, chat_thread_id=tid))
    store.log_path("t-new").parent.mkdir(parents=True, exist_ok=True)
    store.log_path("t-new").write_text("primera línea\nsegunda línea\n", encoding="utf-8")
    folder = store.dir.resolve() / "worktrees" / "lector-t-new"
    folder.mkdir(parents=True)
    git(folder, "init", "-q", "-b", "main")
    (folder / "avisos.py").write_text("manda()\nmanda()\n", encoding="utf-8")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "inicio")
    git(folder, "switch", "-qc", "baton/t-new")
    (folder / "avisos.py").write_text("manda()\n", encoding="utf-8")
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        faults, writes = [], []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.on("request", lambda r: writes.append(r.url) if r.method != "GET" else None)
        page.goto(f"{base}/chat?agent=codex&thread={tid}")
        page.wait_for_function("window.HuoPanel")
        page.evaluate("window.HuoPanel.open('work')")
        rows = page.locator(".wk-item")
        expect(rows).to_have_count(2)
        expect(rows.first).to_contain_text("Un <b>aviso</b> por tarea")
        expect(rows.first).to_contain_text("Primer intento")          # the run it goes on from
        rows.first.click()
        view = page.locator(".wk-view")
        expect(view).to_contain_text("Quité la segunda llamada.")
        assert page.evaluate("window.bad") is None
        tab = page.locator(".wk-tab")
        tab.nth(1).click()
        name = view.locator(".wb-fold", has_text="avisos.py")
        name.click()
        expect(view.locator(".wb-row.is-del .wb-text")).to_have_text("manda()")
        page.keyboard.press("Escape") if width > 1100 else None
        tab.nth(3).click()
        expect(view.locator(".wk-log")).to_contain_text("segunda línea")
        tab.nth(1).click()
        expect(view.locator(".wb-row.is-del")).to_have_count(1)       # still open, as he left it
        # The keyboard moves between the views; the earlier run keeps its own words.
        tab.nth(1).press("ArrowLeft")
        view.locator(".wk-link", has_text="Primer intento").click()
        expect(view).to_contain_text("Se quedó sin tiempo.")
        page.locator(".wk-head .wb-icon").click()
        expect(page.locator(".wk-head h2")).to_have_text("Un <b>aviso</b> por tarea")
        page.locator(".wk-head .wb-icon").click()
        expect(rows).to_have_count(2)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        # A worker's card and the floating card open the same place.
        if width > 1360:
            page.evaluate("window.HuoPanel.open()")
            page.locator("[data-panel-toggle]").click()
            side = page.locator("[data-thread-card]")
            if side.is_hidden():
                page.locator("[data-card-toggle]").click()
            side.locator(".tc-row", has_text="Primer intento").click()
            expect(page.locator(".wk-head h2")).to_have_text("Primer intento")
        assert [u for u in writes if "/seen" not in u and "/read" not in u] == [] and not faults
        assert len(store.recent(10)) == 2
    finally:
        context.close()
