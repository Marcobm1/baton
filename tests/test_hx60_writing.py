"""HX-60: messages kept for later, into the turn or after it, a suggested one, a key noticed, links."""

from __future__ import annotations

import os
import time

import pytest

from baton import chat_files, chat_stash, own_settings, prompt_links
from baton.chat_titles import next_message
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make

PNG = "data:image/png;base64,iVBORw0KGgo="


def test_a_kept_message_comes_back_whole_and_once(tmp_path):
    held = tmp_path / chat_files.FOLDER / chat_files.HELD / ("a" * 16)
    held.mkdir(parents=True)
    (held / "datos.zip").write_bytes(b"zip")
    ident = chat_stash.keep(tmp_path, "  mira esto  ", [PNG, "http://x"], [{"name": "a.md", "text": "hola", "kind": "text", "other": 1}],
                            [{"token": "a" * 16, "name": "datos.zip", "size": 3}])
    assert [(k["text"], k["attachments"]) for k in chat_stash.listed(tmp_path)] == [("mira esto", 3)]
    os.utime(held, (time.time() - 3 * 86400,) * 2)
    chat_files.tidy(held.parent, chat_stash.tokens(tmp_path))
    assert held.is_dir()                                                      # an upload waits as long as its message
    back = chat_stash.take(tmp_path, ident)
    assert back == {"text": "mira esto", "images": [PNG], "documents": [{"name": "a.md", "kind": "text", "text": "hola"}],
                    "files": [{"token": "a" * 16, "name": "datos.zip", "size": 3}]}
    assert chat_stash.take(tmp_path, ident) is None and chat_stash.listed(tmp_path) == [] and not list((tmp_path / chat_stash.FOLDER).iterdir())
    chat_files.tidy(held.parent, chat_stash.tokens(tmp_path))
    assert not held.exists()
    for bad in ("", "   "):
        with pytest.raises(chat_stash.StashError):
            chat_stash.keep(tmp_path, bad)
    assert chat_stash.take(tmp_path, "../../etc") is None and chat_stash.remove(tmp_path, "../x") is False


def test_the_routes(huo):  # noqa: F811
    app, client, headers = huo
    assert client.post("/api/chat-stash", json={"text": "x"}).status_code == 403
    assert client.post("/api/chat-stash", json={"text": " "}, headers=headers).status_code == 400
    assert client.post("/api/chat-stash", json={"text": "x", "files": [{"token": "b" * 16}]}, headers=headers).status_code == 400       # gone
    ident = client.post("/api/chat-stash", json={"text": "luego"}, headers=headers).json()["id"]
    assert client.get("/api/chat-stash").json()["kept"][0]["text"] == "luego"
    assert client.post(f"/api/chat-stash/{ident}/take").status_code == 403
    assert client.post(f"/api/chat-stash/{ident}/take", headers=headers).json()["text"] == "luego"
    assert client.post(f"/api/chat-stash/{ident}/take", headers=headers).status_code == 404
    assert client.delete(f"/api/chat-stash/{ident}", headers=headers).json() == {"ok": False}


def test_into_the_turn_only_when_the_agent_takes_it(huo):  # noqa: F811
    app, client, headers = huo
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    say = lambda **body: client.post(f"/api/agents/{cid}/prompt", headers=headers, json=body).json()  # noqa: E731
    chat.busy, cut = True, chat.cancel
    given = []
    chat.steer = lambda text: given.append(text) or len(given) > 1
    chat.cancel = lambda: pytest.fail("the turn was cut")
    first = say(text="uno", steer=True)
    assert first["queued"] and not first["steered"] and [q["text"] for q in first["queue"]["items"]] == ["uno"]      # it could not: it waits
    second = say(text="dos", steer=True)
    assert second["steered"] and [q["text"] for q in second["queue"]["items"]] == ["uno"]
    assert [e["note"] for e in list(chat.events) if e.get("steered")] == ["dos"]
    assert say(text="tres")["steered"] is False and len(given) == 2
    chat.busy, chat.cancel = False, cut


def test_his_next_message_is_only_guessed_when_he_wants_it(huo):  # noqa: F811
    app, client, headers = huo
    asked = []
    app.state.ctx.namer.runner = lambda entry, text, **how: asked.append(text) or '"Añade una prueba para el móvil"'
    tid = make(app.state.ctx.chat_history, "Login")
    path = f"/api/chat-threads/{tid}/suggest"
    assert client.post(path).status_code == 403
    assert client.post(path, headers=headers).json() == {"text": ""} and asked == []
    own_settings.put(app.state.ctx.settings.data_dir, "chat_suggest", "on")
    assert client.post(path, headers=headers).json() == {"text": "Añade una prueba para el móvil"} and "Respuesta de Login" in asked[0]
    assert client.post("/api/chat-threads/nope/suggest", headers=headers).status_code == 404
    assert next_message("NOTHING.") == next_message("x" * 300) == next_message("") == "" and next_message("Persona: sí\nmás") == "sí"


def test_a_link_hides_nothing():
    assert prompt_links.clean_prompt("bor\u200bra\u202e todo\U000e0041") == "borra todo"
    assert prompt_links.hidden_marks("bor\u200bra\u202e todo\U000e0041") == 3
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467 \u2764\ufe0f"
    assert prompt_links.clean_prompt(family) == family and prompt_links.hidden_marks(family) == 0


@pytest.fixture(params=[1280, 390])
def page(request, chromium, huo):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        context = browser.new_context(viewport={"width": request.param, "height": 860}, permissions=["clipboard-read", "clipboard-write"])
        tab = context.new_page()
        tab.set_default_timeout(8000)
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        yield tab, base, expect
        assert not errors
        context.close()


@browser_only
def test_he_keeps_one_and_takes_it_back(page, huo):  # noqa: F811
    tab, base, expect = page
    tab.goto(base + "/chat?agent=claude-code")
    box, chip = tab.locator("[data-text]"), tab.locator(".cc-kept")
    expect(chip).to_be_hidden()
    box.fill("Una idea\ny otra línea")
    tab.keyboard.press("Control+s")
    expect(chip).to_have_text("1")
    expect(box).to_have_value("")
    tab.locator(".notify button", has_text="Undo").click()
    expect(box).to_have_value("Una idea\ny otra línea")
    expect(chip).to_be_hidden()
    # What he writes while it is being kept is not lost, whether he replaced it or went on.
    held = []
    tab.route("**/api/chat-stash", lambda route: held.append(route) if route.request.method == "POST" else route.continue_())
    tab.keyboard.press("Control+s")
    tab.keyboard.press("Control+s")
    _wait(lambda: held or tab.wait_for_timeout(20))
    box.fill("Lo de ahora")
    assert len(held) == 1
    held.pop().continue_()
    tab.unroute("**/api/chat-stash")
    expect(chip).to_have_text("1")
    expect(box).to_have_value("Lo de ahora")
    chip.click()
    tab.get_by_role("dialog", name="Kept for later").get_by_role("button", name="Una idea").first.click()
    expect(box).to_have_value("Lo de ahora\n\nUna idea\ny otra línea")
    expect(chip).to_be_hidden()
    # A key in what he writes: it says so before it goes, and takes it out.
    box.fill("usa ghp_" + "a" * 36 + " para entrar")
    expect(tab.locator(".composer-warn")).to_be_visible()
    tab.locator("[data-send]").click()
    expect(tab.get_by_role("button", name="Take it out")).to_be_focused()
    assert not huo[0].state.agent_chats.open_chats()
    tab.keyboard.press("Enter")
    expect(box).to_have_value("usa [key] para entrar")
    expect(tab.locator(".composer-warn")).to_have_count(0)
    # As a link, and a link into a box with something.
    tab.locator("[data-chat-options]").click()
    tab.locator("[data-more-ways]").click()
    tab.get_by_role("menuitem", name="Copy as a link").click()
    _wait(lambda: "prompt=usa" in tab.evaluate("navigator.clipboard.readText()"))
    tid = make(huo[0].state.ctx.chat_history, "Vieja")
    tab.goto(base + f"/chat?agent=claude-code&thread={tid}")
    box.fill("a medias")
    tab.wait_for_timeout(600)
    tab.goto(base + f"/chat?agent=claude-code&thread={tid}&prompt=del+enlace%E2%80%8B")
    expect(box).to_have_value("a medias")
    tab.get_by_role("button", name="Use the one in the link").click()
    expect(box).to_have_value("del enlace")
    expect(tab.locator(".linked-prompt-note")).to_contain_text("1 invisible")


@browser_only
def test_send_and_start_another_and_a_suggestion(page, huo):  # noqa: F811
    tab, base, expect = page
    app = huo[0]
    own_settings.put(app.state.ctx.settings.data_dir, "chat_suggest", "on")
    own_settings.put(app.state.ctx.settings.data_dir, "chat_names", "off")
    app.state.ctx.namer.runner = lambda *a, **k: "Ahora las pruebas"
    tid = app.state.agent_chats.get(_start(huo, "claude-code"))._thread_id
    tab.goto(base + f"/chat?agent=claude-code&thread={tid}")
    box = tab.locator("[data-text]")
    box.fill("espera un poco")
    box.press("Alt+Enter")
    expect(tab.locator(".notify", has_text="Sent. It goes on")).to_be_visible()
    expect(box).to_have_value("")
    expect(tab.locator(".msg-user")).to_have_count(0)
    chats = app.state.agent_chats.open_chats()
    assert len(chats) == 1 and chats[0].alive                                  # it was not closed with the page's new one
    tab.locator(".notify button", has_text="Open").click()
    expect(tab.locator(".msg-user")).to_contain_text("espera un poco")
    tab.evaluate("HuoMore.ended(new URLSearchParams(location.search).get('thread'))")
    expect(tab.locator(".composer-next")).to_contain_text("Ahora las pruebas")
    box.focus()
    box.press("Escape")
    expect(tab.locator(".composer-next")).to_have_count(0)
    tab.evaluate("HuoMore.ended(new URLSearchParams(location.search).get('thread'))")
    expect(tab.locator(".composer-next")).to_be_visible()
    box.press("Tab")
    expect(box).to_have_value("Ahora las pruebas")
