"""Date history keeps the full title line and locates hover details beside its row."""

from contextlib import closing

import pytest

from baton import chat_list, db
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401
from test_chat_layout_browser import pytestmark, server  # noqa: F401


@pytest.mark.parametrize("width", (390, 1440))
def test_thread_metadata_and_glance(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    for folder, agent, model, title in (
        ("notas", "gemini", "Gemini Neon", "Revisar el glosario"),
        ("registro", "claude-code", "Sonnet", "Actualizar la guía de bienvenida"),
        ("mapas", "codex", "Astra", "Optimizar las rutas para el nuevo mapa"),
    ):
        thread = history.create_thread(agent=agent, model=model, effort="high", folder_key="sample/" + folder,
                                       folder_label="sample/" + folder, title=title)["id"]
        history.append_message(thread, "user", "Añade dos rutas alternativas.")
        history.append_message(thread, "assistant", "He añadido dos rutas.")
    chat_list.saw(history.data_dir, thread, "sample/mapas", 42, "merged")
    phone = width < 900
    with closing(browser.new_context(viewport={"width": width, "height": 844}, has_touch=phone,
                                     is_mobile=phone, reduced_motion="reduce")) as context:
        page = context.new_page()
        page.goto(f"{base}/chat?agent=codex&thread={thread}")
        if phone:
            page.locator("[data-sidebar-toggle]:visible").first.click()
        row = page.locator(".thread-item.is-active")
        expect(row).to_be_visible()
        page.evaluate("document.fonts.ready")
        assert page.evaluate("HuoRow.id") == thread
        assert page.evaluate("HuoRow.pull.number") == 42
        assert row.evaluate("""el => {
            const rect = selector => el.querySelector(selector).getBoundingClientRect();
            const top = rect(".thread-where"), title = rect(".thread-title"), bottom = rect(".thread-meta");
            return top.bottom <= title.top && title.bottom <= bottom.top &&
                title.width >= top.width - 1 && rect(".agent-logo").left > bottom.right &&
                rect(".thread-pull").right <= rect(".agent-logo").left && el.scrollWidth <= el.clientWidth;
        }""")
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            page.screenshot(path=ARTIFACTS / "history" / f"after-{width}-{theme}.png", animations="disabled")
        if not phone:
            page.route("**/api/chat-threads/*/card", lambda r: r.fulfill(json={
                "said": {"role": "assistant", "text": "He añadido dos rutas."},
                "pulls": [{"title": "Añadir rutas locales", "merged": True, "url": "https://github.com/sample/mapas/pull/42"}],
            }))
            row.hover()
            glance = page.locator(".thread-glance")
            expect(glance).to_contain_text("#42")
            expect(glance).to_contain_text("Añadir rutas locales")
            assert glance.bounding_box()["x"] >= row.bounding_box()["x"] + row.bounding_box()["width"]
            assert glance.bounding_box()["y"] == pytest.approx(row.bounding_box()["y"], abs=1)
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                page.screenshot(path=ARTIFACTS / "history" / f"after-glance-{theme}.png", animations="disabled")
            page.keyboard.press("Escape")
            expect(glance).to_be_hidden()

            # An unrelated title edit does not invalidate the open conversation's PR details.
            page.evaluate("""() => {
                window.rows = [];
                document.addEventListener("huo:row", () => rows.push(HuoRow?.pull?.state));
            }""")
            assert history.rename_thread(thread, "Rutas")
            page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
            expect(row.locator(".thread-title")).to_have_text("Rutas")
            assert page.evaluate("rows") == []
            with db.connect(history.data_dir) as conn:
                conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("sample/mapas#42 open", thread))
            page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
            expect(row.locator(".thread-pull")).to_have_attribute("data-how", "open")
            assert page.evaluate("rows") == ["open"]
            page.mouse.move(0, 0)
            page.evaluate("document.documentElement.style.setProperty('--side-width','220px')")
            view = page.locator("[data-history-view]")
            view.select_option("compact")
            expect(row.locator(".thread-meta")).to_be_hidden()
            assert page.locator(".thread-item").evaluate_all("""rows => rows.every(el =>
                el.scrollWidth <= el.clientWidth && el.offsetHeight < 44)""")
            view.select_option("date")
            expect(row.locator(".thread-meta")).to_be_visible()
            assert page.locator(".thread-item").evaluate_all("rows => rows.every(el => el.scrollWidth <= el.clientWidth)")
            assert page.evaluate("rows") == ["open"]
