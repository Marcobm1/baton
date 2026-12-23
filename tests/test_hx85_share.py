"""HX-85: pictures and files that another app shares, in the message of a conversation or as a task."""
import os
import re
from urllib.parse import parse_qs, urlsplit

import pytest

from baton import pwa
from test_chat_layout_browser import chromium, server  # noqa: F401
from test_hx36_find import _thread
from test_queue import _web

browser_only = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")

SHARE = """([title, text, url, files]) => {
  const form = document.createElement('form'), input = document.createElement('input'), all = new DataTransfer();
  Object.assign(form, { method: 'post', enctype: 'multipart/form-data', action: '/share' });
  for (const [name, value] of Object.entries({ title, text, url })) form.append(Object.assign(document.createElement('input'), { name, value }));
  for (const [name, type, body] of files) all.items.add(new File([type.startsWith('image/') ? Uint8Array.from(atob(body), c => c.charCodeAt(0)) : body], name, { type }));
  Object.assign(input, { type: 'file', name: 'files', multiple: true, files: all.files });
  form.append(input);
  document.body.append(form);
  form.submit();
}"""
DOT = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def test_each_thing_that_was_said_is_there_once():
    assert pwa.shared_words("A page", "Look at this https://x.test/1", "https://x.test/1") == "A page\n\nLook at this https://x.test/1"
    assert pwa.shared_words("", " \x00only words ", "") == "only words" and pwa.shared_words("", "", "") == ""


def test_the_words_come_back_clean_and_only_to_the_page(tmp_path, monkeypatch):
    client = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    token = re.search(r'name="huo-csrf" content="([^"]+)"', client.get("/settings").text).group(1)
    body = {"title": "Un\u200b error", "text": "a" * 200_000, "url": 7}
    assert client.post("/api/shared-words", json=body).status_code == 403
    got = client.post("/api/shared-words", json=body, headers={"x-baton-csrf": token}).json()
    assert got["hidden"] == 1 and got["text"].startswith("Un error\n\naaa") and len(got["text"]) == 100_000
    for odd in ([], "x", {"title": None}):
        assert client.post("/api/shared-words", json=odd, headers={"x-baton-csrf": token}).json() == {"text": "", "hidden": 0}
    assert client.post("/api/shared-words", content=b"{", headers={"x-baton-csrf": token}).status_code == 400


def test_a_share_that_no_worker_took_is_not_read(tmp_path, monkeypatch):
    client = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    answer = client.post("/share", data={"title": "x"}, files={"files": ("a.txt", b"secret")}, follow_redirects=False)
    assert (answer.status_code, answer.headers["location"]) == (303, "/chat?shared=0")
    page = client.get("/chat?shared=0").text
    assert "chat-shared.js" in page and "Share it again" in page
    assert "chat-shared.js" not in client.get("/chat").text


def _page(browser, base, width):
    """A page that the worker already looks after, as the installed app is."""
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    page, faults = context.new_page(), []
    page.on("pageerror", lambda e: faults.append(str(e)))
    page.goto(f"{base}/settings")
    page.evaluate("navigator.serviceWorker.ready.then(() => true)")
    page.reload()
    page.wait_for_function("navigator.serviceWorker.controller !== null")
    return context, page, faults


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_files_of_another_app_go_to_a_message_and_to_another_conversation(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    _thread(history, "La otra", "hola")
    there = _thread(history, "El fallo del guardado", "no guarda")
    context, page, faults = _page(browser, base, width)
    try:
        page.evaluate(SHARE, ["Error al guardar", "Sale\u200b esto", "https://x.test/9", [["shot.png", "image/png", DOT], ["log.txt", "text/plain", "one line"]]])
        note, box = page.locator(".shared-note"), page.locator("[data-text]")
        expect(note).to_contain_text("Compartido desde otra app")
        expect(note).to_contain_text("1 caracteres")
        expect(box).to_have_value("Error al guardar\n\nSale esto\n\nhttps://x.test/9")
        expect(page.locator(".attach-thumb")).to_have_count(1)
        expect(page.locator(".attach-doc")).to_contain_text("tokens")                # it was read
        assert page.locator(".msg").count() == 0 and "shared" not in page.url        # nothing is sent, nor asked for again
        assert page.get_by_role("button", name="Como tarea").count() == 0            # a task takes no files
        # He leaves it here, and then sends it to another one, with the list's own search.
        other = page.get_by_role("button", name="Ponerlo en otra conversación")
        other.click()
        expect(page.locator(".shared-pick")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator(".shared-pick")).to_have_count(0)
        expect(page.locator(".attach-thumb")).to_have_count(1)
        other.click()
        page.locator("[data-thread-search]").fill("guardado")
        expect(page.locator(".thread-item")).to_have_count(1)
        page.locator(".thread-item .thread-link").click()
        page.wait_for_url(f"**thread={there}*")
        expect(page.locator(".attach-thumb")).to_have_count(1)
        expect(page.locator(".attach-doc")).to_contain_text("log.txt")
        expect(page.locator("[data-text]")).to_have_value("Error al guardar\n\nSale esto\n\nhttps://x.test/9")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
        assert page.evaluate("caches.keys().then(k => k.length)") == 0
        page.wait_for_function("fetch('/api/chat-stash').then(r => r.json()).then(j => !j.kept.length)")      # it was only on its way
        page.goto(f"{base}/chat?agent=codex")
        expect(page.locator("[data-text]")).to_have_value("")                        # it is not in both
    finally:
        context.close()


@browser_only
def test_words_alone_can_be_a_task_and_a_worker_gives_them_once(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    _thread(history, "La de siempre", "hola")
    context, page, faults = _page(browser, base, 1280)
    try:
        page.evaluate(SHARE, ["Un artículo", "", "https://x.test/a", []])
        expect(page.locator("[data-text]")).to_have_value("Un artículo\n\nhttps://x.test/a")
        page.goto(f"{base}/chat?shared=1")
        expect(page.locator(".shared-note")).to_have_text("No ha llegado nada de la otra app. Compártelo otra vez.")
        page.evaluate(SHARE, ["Un artículo", "", "https://x.test/a", []])
        page.get_by_role("button", name="Como tarea").click()
        page.wait_for_url("**/share?*")
        assert parse_qs(urlsplit(page.url).query) == {"title": ["Un artículo"], "url": ["https://x.test/a"]}
        expect(page.locator("[name=title]")).to_have_value("Un artículo")
        assert faults == []
    finally:
        context.close()


@browser_only
def test_what_a_link_brings_is_not_lost_nor_put_in_the_last_conversation(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    _thread(history, "La de siempre", "hola")
    context, page, _faults = _page(browser, base, 1280)
    try:
        page.evaluate("localStorage.setItem('baton-chat-agent', 'claude-code')")
        page.goto(f"{base}/chat?prompt=Mira%20esto&folder=scratch")             # the last agent he used here is another
        page.wait_for_url("**agent=claude-code*")
        assert parse_qs(urlsplit(page.url).query) == {"prompt": ["Mira esto"], "folder": ["scratch"], "agent": ["claude-code"]}
        # What is shared waits for an agent that can be used.
        page.evaluate(SHARE, ["Hola", "", "", []])
        expect(page.locator("[data-text]")).to_have_value("Hola")
        page.goto(f"{base}/chat?agent=claude-code&shared=1")
        expect(page.locator("main a[href='/chat?agent=codex&shared=1']").first).to_be_visible()
    finally:
        context.close()
