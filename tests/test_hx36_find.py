"""HX-36: finding what was said: in the open conversation, in the list and in Ctrl+K."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from baton.chat_history import ChatHistory, around, text_pattern
from test_agents_phase2 import _make_app
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401


def _thread(history: ChatHistory, title: str, *said: str) -> str:
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch", folder_label="scratch", title=title)["id"]
    for n, text in enumerate(said):
        history.append_message(tid, "assistant" if n % 2 else "user", text)
    return tid


def test_a_search_finds_what_was_said_with_or_without_accents(tmp_path):
    history = ChatHistory(tmp_path)
    old = _thread(history, "Uno", "¿Y la  **Búsqueda** del `año`?", "Nada.")
    new = _thread(history, "Dos", "hola", "La busqueda del\naño que viene, y la búsqueda del año pasado 😀")
    named = _thread(history, "La búsqueda", "otra cosa")
    _thread(history, "Tres", "no")
    found = history.list_threads(query="busqueda del AÑO")
    assert [t["id"] for t in found] == [new, old]                       # the latest said first
    hit = found[0]["found"]
    assert hit["text"][hit["at"]:hit["at"] + hit["len"]] == "busqueda del año"
    assert found[1]["found"]["text"].startswith("¿Y la Búsqueda del año?")
    assert [t["id"] for t in history.list_threads(query="La búsqueda")] == [named, new, old]     # a title goes before what was said
    assert "found" not in history.list_threads(query="La búsqueda")[0] and history.list_threads(query="ño") == []
    assert len(history.list_threads(query="a", limit=1)) == 1
    history.set_place(old, archived=True)
    assert [t["archived"] for t in history.list_threads(query="busqueda del año")] == [False, True]


def test_what_he_types_is_text_and_not_a_pattern(tmp_path):
    history = ChatHistory(tmp_path)
    tid = _thread(history, "x", "Coste (total): 3.5% [a+b]*")
    assert [t["id"] for t in history.list_threads(query="(total): 3.5% [a+b]*")] == [tid]
    assert history.list_threads(query="3x5%") == [] and history.list_threads(query=".*") == []
    assert text_pattern("(a+)+$").pattern.count("\\") == 5
    cut = around("😀 " + "palabra " * 40 + "AQUÍ" + " fin" * 80, 323 - 1, 326)
    assert cut["text"][cut["at"]:cut["at"] + cut["len"]] in "AQUÍ" and cut["text"].startswith("…palabra") and cut["text"].endswith("fin…")


def test_the_list_and_the_palette_carry_it(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    client = TestClient(app)
    tid = _thread(app.state.ctx.chat_history, "Avisos", "Salen dos avisos <b>duplicados</b>")
    row = client.get("/api/chat-threads?q=duplicados").json()["threads"][0]
    assert row["id"] == tid and "duplicados" in row["found"]["text"]
    assert client.get("/api/workspace-search?q=duplicados").json()["threads"] == [{"id": tid, "agent": "codex", "title": "Avisos", "found": row["found"]}]


@pytest.mark.parametrize("width", [1280, 390])
def test_he_searches_the_list_and_lands_on_it(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    _thread(history, "Otra", "nada")
    said = ["Pregunta 0", "La **persiana** <i>azul</i> no baja."]
    for n in range(20):
        said += [f"Pregunta {n}", "Una frase del texto. " * 40]
    tid = _thread(history, "Casa", *said)
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(f"{base}/chat?agent=codex")
        if width < 500:
            page.locator("[data-sidebar-toggle]").locator("visible=true").first.click()
        page.locator("[data-thread-search]").fill("PERSIANA azul")
        expect(page.locator(".thread-item")).to_have_count(0)           # his Markdown and tags are between them
        page.locator("[data-thread-search]").fill("persiana")
        line = page.locator(".thread-found")
        expect(line).to_have_count(1)
        expect(line.locator("mark")).to_have_text("persiana")
        assert line.locator("i").count() == 0
        page.locator(".thread-item .thread-link").click()
        bar = page.locator(".chat-find")
        expect(bar.locator("[role=status]")).to_have_text("1/1")
        expect(bar.locator("input")).to_have_value("persiana")
        target = page.locator(".msg-assistant .msg-body").first
        expect(target).to_be_in_viewport()
        top = target.bounding_box()["y"]
        assert top >= bar.bounding_box()["y"] + bar.bounding_box()["height"]
        page.wait_for_timeout(700)
        assert target.bounding_box()["y"] == pytest.approx(top, abs=2)  # and it stays there
        # Across what is bold: the page's text, not the Markdown.
        bar.locator("input").fill("persiana <i>")
        page.wait_for_function("[...CSS.highlights.get('huo-find-here')][0].toString() === 'persiana <i>'")
        bar.locator("input").fill("zzz")
        expect(bar.locator("[role=status]")).to_have_text("Nada" if page.locator("html").get_attribute("lang") == "es" else "Nothing")
        bar.locator("input").press("Escape")
        expect(bar).to_be_hidden()
        assert page.evaluate("CSS.highlights.size") == 0
        # Reached from Ctrl+K, the address carries it.
        page.goto(f"{base}/chat?agent=codex&thread={tid}#find=persiana")
        expect(page.locator(".chat-find [role=status]")).to_have_text("1/1")
        assert page.url.endswith(tid)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
    finally:
        context.close()


def test_the_keys_and_what_arrives_while_it_is_open(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    tid = _thread(history, "Luz", "luz", "Luz y más LUZ.\n\n```py\nluz = 1\n```", "fin")
    context = browser.new_context(viewport={"width": 1280, "height": 860})
    try:
        page = context.new_page()
        page.goto(f"{base}/chat?agent=codex&thread={tid}")
        page.locator(".msg-assistant").wait_for()
        page.keyboard.press("Control+f")
        page.keyboard.type("luz")
        count = page.locator(".chat-find [role=status]")
        expect(count).to_have_text(re.compile("/4$"))
        first = int(count.text_content().split("/")[0])
        page.keyboard.press("Enter")
        expect(count).to_have_text(f"{first % 4 + 1}/4")
        page.keyboard.press("Shift+Enter")
        expect(count).to_have_text(f"{first}/4")
        page.evaluate("""() => { const b = document.createElement('div'); b.className = 'msg-body'; b.textContent = 'otra luz'; document.querySelector('[data-log]').append(b); }""")
        expect(count).to_have_text(f"{first}/5")                        # counted, and he stays where he was
        page.keyboard.press("Escape")
        expect(page.locator(".chat-find")).to_be_hidden()
        assert page.evaluate("document.activeElement.matches('[data-text]')")
        # From the menu, for a phone.
        page.locator("[data-chat-menu] summary").click()
        page.locator("[data-chat-find]").click()
        expect(page.locator(".chat-find input")).to_be_focused()
    finally:
        context.close()
