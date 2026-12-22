"""HX-57: a model names each new conversation, and again when he asks."""

from __future__ import annotations

import pytest

from baton import chat_history, chat_titles, own_settings
from baton.chat_history import ChatHistory
from baton.plain_report import QueueEntry, RewriteError
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _say, _start, browser_only, chromium, huo  # noqa: F401

HAIKU, SONNET = QueueEntry("claude-code", "claude-haiku-5-5"), QueueEntry("claude-code", "claude-sonnet-5-5")
LUNA, LOCAL = QueueEntry("codex", "gpt-6-luna"), QueueEntry("opencode", "local-qwen/qwen3.8-27b")


def namer(tmp_path, runner, queue=(SONNET, HAIKU, LUNA, LOCAL), skip=lambda e: ""):
    return chat_titles.Namer(ChatHistory(tmp_path), tmp_path, lambda: list(queue), skip, runner)


def test_only_a_name_is_taken_from_an_answer():
    for said, name in (("Arreglar el inicio de sesión", "Arreglar el inicio de sesión"), ('"Login fix."\n', "Login fix"),
                       ("**Título: Cookies en móvil**", "Cookies en móvil"), ("```\nBúsqueda\n```", "Búsqueda"),
                       ("", ""), ("x", ""), ("I cannot name this conversation because it holds nothing that I can read here", "")):
        assert chat_titles.tidy(said) == name


def test_the_agent_that_is_there_goes_first_and_a_local_chat_stays_here(tmp_path):
    one = namer(tmp_path, None)
    assert one.models("claude-code")[:2] == [HAIKU, SONNET] and one.models("codex")[:2] == [LUNA, HAIKU]
    assert one.models("local") == [LOCAL]
    assert namer(tmp_path, None, skip=lambda e: "quota" if e is HAIKU else "").models("claude-code")[0] == SONNET


def test_it_reads_how_it_began_and_hides_keys(tmp_path):
    said = [{"role": "user", "content": "clave sk-ant-api03-" + "a" * 60}, {"role": "system", "content": "x"},
            {"role": "assistant", "content": "b" * 9000}, {"role": "user", "content": "y ahora otra cosa"}, {"role": "assistant", "content": "vale"}]
    text = chat_titles.material(said)
    assert "a" * 60 not in text and len(text) < 3000 and "otra cosa" not in text
    assert "otra cosa" in chat_titles.material(said, again=True)
    assert chat_titles.material([{"role": "user", "content": " "}]) == ""


def test_one_he_wrote_is_never_touched(tmp_path):
    history = ChatHistory(tmp_path)
    ask = lambda title="": history.create_thread(agent="codex", title=title)["id"]  # noqa: E731
    new, given = ask(), ask("Un enlace")
    history.append_message(new, "user", "hola, mira esto")
    assert history.name_thread(new, "Cookies") and history.get_thread(new)["title"] == "Cookies"
    assert not history.name_thread(new, "Otro") and history.name_thread(new, "Otro", asked=True)
    history.rename_thread(new, "Mío")
    assert not history.name_thread(new, "Otro") and not history.name_thread(given, "Otro")
    assert history.titled_by(new) == "owner" and history.titled_by("nope") is None


def test_a_name_given_while_a_message_is_saved_stays(tmp_path, monkeypatch):
    history = ChatHistory(tmp_path)
    tid = history.create_thread(agent="claude-code", folder_key="scratch", folder_label="scratch", title="")["id"]
    history.append_message(tid, "user", "hola")

    def between(files):                                        # the row was read; nothing is written yet
        history.name_thread(tid, "Un saludo")
        return ""
    monkeypatch.setattr(chat_history.chat_files, "to_db", between)
    history.append_message(tid, "user", "sigue")
    assert history.get_thread(tid)["title"] == "Un saludo"


def test_the_first_answer_names_it_once(huo):  # noqa: F811
    app, client, headers = huo
    asked = []

    def runner(entry, text, **how):
        asked.append((entry, text))
        if len(asked) == 1:
            raise RewriteError("busy")
        return "Cookies en móvil"
    app.state.ctx.namer.runner = runner
    cid = _start(huo, "claude-code")
    tid = app.state.agent_chats.get(cid)._thread_id
    _say(huo, cid, "Al entrar desde el móvil me echa")
    title = lambda: client.get(f"/api/chat-threads/{tid}").json()["title"]  # noqa: E731
    _wait(lambda: title() == "Cookies en móvil")
    assert len(asked) == 2 and "me echa" in asked[1][1]
    _say(huo, cid, "sigue")
    assert len(asked) == 2

    app.state.ctx.namer.runner = lambda *a, **k: "Sesión en iPhone"
    assert client.post(f"/api/chat-threads/{tid}/name").status_code == 403
    assert client.post(f"/api/chat-threads/{tid}/name", headers=headers).json()["title"] == "Sesión en iPhone" == title()
    app.state.ctx.namer.runner = lambda *a, **k: ""
    assert client.post(f"/api/chat-threads/{tid}/name", headers=headers).status_code == 503 and title() == "Sesión en iPhone"
    assert client.post("/api/chat-threads/nope/name", headers=headers).status_code == 404


def test_he_can_turn_it_off(huo):  # noqa: F811
    app, client, headers = huo
    data = {"csrf": headers["X-Baton-CSRF"], "key": "chat_names"}
    assert "Name new conversations" in client.get("/machines").text and own_settings.get(app.state.ctx.settings.data_dir, "chat_names")
    assert "Saved" in client.post("/machines/own", data=data).text                     # a switch that is off sends nothing
    assert not own_settings.get(app.state.ctx.settings.data_dir, "chat_names")
    assert client.post("/machines/own", data={**data, "key": "nope"}).status_code == 400
    assert client.post("/machines/own", data={**data, "value": "x"}).status_code == 400
    assert client.post("/machines/own", data={**data, "csrf": "no"}).status_code == 403
    asked = []
    app.state.ctx.namer.runner = lambda *a, **k: asked.append(1) or "x"
    _say(huo, _start(huo, "claude-code"), "hola")
    assert not asked


@browser_only
def test_the_name_shows_by_itself_in_the_list_and_the_header(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    app.state.ctx.namer.runner = lambda *a, **k: "Cookies en móvil"
    cid = _start(huo, "claude-code")
    tid = app.state.agent_chats.get(cid)._thread_id
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1280, "height": 820})
        page.set_default_timeout(10000)
        try:
            page.goto(base + f"/chat?agent=claude-code&thread={tid}")
            page.locator("[data-text]").fill("Al entrar desde el móvil me echa")
            page.locator("[data-send]").click()
            expect(page.locator(".thread-title").first).to_have_text("Cookies en móvil")
            expect(page.locator("[data-chat-title]")).to_have_text("Cookies en móvil")
            app.state.ctx.namer.runner = lambda *a, **k: "Sesión en iPhone"
            page.locator(".thread-act").first.click()
            page.get_by_role("menuitem", name="Another name").click()
            expect(page.locator(".thread-title").first).to_have_text("Sesión en iPhone")
            expect(page.locator("[data-chat-title]")).to_have_text("Sesión en iPhone")
            app.state.ctx.chat_history.rename_thread(tid, "Desde el móvil")          # another device
            expect(page.locator(".thread-title").first).to_have_text("Desde el móvil")
        finally:
            page.close()


@pytest.fixture(autouse=True)
def _no_real_models(monkeypatch):
    monkeypatch.setattr("baton.plain_report.run_model", lambda *a, **k: "")
