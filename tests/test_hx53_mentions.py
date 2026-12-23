"""HX-53: another conversation, a pull request, a folder or a dropped file in the message."""

from __future__ import annotations

import pytest

from baton import chat_mentions
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401


def thread(*said, **more):
    return {"agent": "claude-code", "title": "Arreglar el inicio", "folder_label": "lector",
            "messages": [{"role": r, "content": c, "created_at": 1_766_000_000 + n} for n, (r, c) in enumerate(said)], **more}


def test_a_conversation_as_a_document():
    doc = chat_mentions.as_document(thread(("user", "Falla al entrar"), ("system", "a card"), ("assistant", "Era la **cookie**."),
                                           ("assistant", "  ")))
    assert doc.name == "Arreglar el inicio.md" and not doc.truncated
    assert "A conversation with Claude Code in lector" in doc.text and "a card" not in doc.text
    assert doc.text.index("## Owner") < doc.text.index("Falla al entrar") < doc.text.index("## Claude Code") < doc.text.index("cookie")
    assert chat_mentions.as_document(thread()) is None and chat_mentions.as_document(thread(("system", "x"))) is None
    assert chat_mentions.as_document(thread(("user", "x"), title="../../etc/pass: <b>")).name.count("/") == 0


def test_a_long_one_keeps_its_first_request_and_its_end():
    said = [("user", "LA PRIMERA"), *[("assistant" if n % 2 else "user", f"m{n} " + "x" * 9000) for n in range(40)], ("user", "LA ULTIMA")]
    doc = chat_mentions.as_document(thread(*said))
    assert doc.truncated and len(doc.text) <= chat_mentions.MAX_DOC_CHARS
    assert "LA PRIMERA" in doc.text and "LA ULTIMA" in doc.text and "m39 " in doc.text and "m0 " not in doc.text
    assert "messages are not here]" in doc.text
    one = chat_mentions.as_document(thread(("user", "a" * 9000), ("assistant", "b" * 200_000 + "FIN")))
    assert len(one.text) <= chat_mentions.MAX_DOC_CHARS and one.text.endswith("FIN") and one.text.count("a") < 6100


def test_pull_requests_by_number_and_by_words():
    found = [{"number": n, "title": t, "checks": "passed"} for n, t in ((7, "Fix the login"), (71, "Dark mode"), (12, "Login page"))]
    ask = lambda q: [p["number"] for p in chat_mentions.pulls(found, "u/demo", q)]  # noqa: E731
    assert ask("") == [71, 12, 7] and ask("7") == [71, 7] and ask("login") == [12, 7] and ask("page LOGIN") == [12] and ask("zz") == []
    assert chat_mentions.pulls(found, "u/demo", "71")[0]["url"] == "https://github.com/u/demo/pull/71"


def _chat(app, title, *said):
    ctx = app.state.ctx
    made = ctx.chat_history.create_thread(agent="codex", folder_key="scratch", folder_label="scratch", title=title)
    for role, text in said:
        ctx.chat_history.append_message(made["id"], role, text)
    return made["id"]


def test_what_the_menus_are_given(huo, monkeypatch):  # noqa: F811
    app, client = huo[0], huo[1]
    tid = _chat(app, "Búsqueda en el texto", ("user", "¿FTS5?"), ("assistant", "Sí."))
    _chat(app, "Vacía")
    ask = lambda q="", **more: client.get("/api/workbench/mentions", params={"folder": "scratch", "q": q, **more})  # noqa: E731
    assert [c["id"] for c in ask("busqueda").json()["chats"]] == [tid] and ask("vac").json()["chats"] == []
    assert ask("nothing").json() == {"chats": [], "folders": []}
    assert ask(folder="/etc").status_code == 404
    doc = client.get(f"/api/chat-threads/{tid}/document")
    assert doc.status_code == 200 and "¿FTS5?" in doc.json()["text"] and doc.json()["name"] == "Búsqueda en el texto.md"
    assert client.get("/api/chat-threads/nope/document").status_code == 404
    app.state.ctx.hub.settings.github_token = "t"               # with one, his own folder is not asked for
    pulls = client.get("/api/workbench/pulls", params={"folder": "scratch"})
    assert pulls.status_code == 200 and pulls.json() == {"pulls": []}


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_he_brings_a_conversation_a_pull_request_and_a_file(chromium, huo, monkeypatch, width):  # noqa: F811
    from test_chat_layout_browser import chat_site
    browser, expect = chromium
    app = huo[0]
    tid = _chat(app, "Búsqueda en el texto", ("user", "¿FTS5?"), ("assistant", "Sí."))

    async def pulls(repo):
        return [{"number": 12, "title": "Login page", "checks": "passed"}]
    monkeypatch.setattr(app.state.ctx.hub, "open_pulls", pulls)
    monkeypatch.setattr("baton.routes.workbench.repo_key", lambda folder: "u/demo")
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 820})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            assert page.goto(base + "/chat?agent=claude-code").ok
            page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
            box, menu, bar = page.locator("[data-text]"), page.locator("#composer-menu"), page.locator("[data-attach-bar]")
            box.click()
            page.keyboard.type("lee @busq")
            row = menu.get_by_role("option", name="Búsqueda en el texto")
            expect(row).to_contain_text("Conversation")
            row.click()
            expect(box).to_have_value("lee «Búsqueda en el texto» ")
            expect(bar).to_contain_text("Búsqueda en el texto.md")
            page.keyboard.type("y #lo")
            menu.get_by_role("option").first.click()
            expect(box).to_have_value("lee «Búsqueda en el texto» y #12 (Login page) https://github.com/u/demo/pull/12 ")
            page.keyboard.type("#zz")
            expect(menu).to_be_hidden()
            # A link to a conversation pasted in an empty message, and one dragged from the list.
            page.locator(".attach-rm").click()
            box.fill("")
            drop = """([type, value, file]) => { const d = new DataTransfer(); if (file) d.items.add(new File(['hola'], 'nota.txt', {type: 'text/plain'})); else d.setData(type, value);
                const root = document.querySelector('[data-chat-root]');
                root.dispatchEvent(new DragEvent('dragenter', {bubbles: true, cancelable: true, dataTransfer: d}));
                const lit = root.classList.contains('is-dropping');
                root.dispatchEvent(new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: d})); return lit && !root.classList.contains('is-dropping'); }"""
            assert page.evaluate(drop, ["text/uri-list", f"{base}/chat?agent=codex&thread={tid}", False])
            expect(bar).to_contain_text("Búsqueda en el texto.md")
            assert page.evaluate(drop, ["", "", True])
            expect(bar).to_contain_text("nota.txt")
            page.evaluate(drop, ["text/uri-list", "https://example.com/chat?thread=x", False])
            expect(bar.locator(".attach-doc")).to_have_count(2)
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and not errors
        finally:
            page.close()
