"""HX-06: what Huo puts before the first message: shown before, chosen piece by piece, kept afterwards."""

from __future__ import annotations

import json

import pytest

from baton import chat_given, chat_notes
from baton.chat_notes import GLOBAL, NoteError, Notes, profile_name, profile_scope
from baton.i18n import strings
from test_agents_chat import finished
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401
from test_work_folders import env  # noqa: F401  (a chat with the fake ACP agent, in Spanish)

ES = strings("es", "Huo")


def start(env, **body):  # noqa: F811
    made = env["client"].post("/api/agents", headers=env["headers"], json={
        "model": "local-inkling/inkling-2-mini", "effort": "medium", "folder": "folder:escritorio", "mode": "confirm", **body})
    assert made.status_code == 200, made.text
    return made.json()


def said(env, chat, notes=True, text="hola"):  # noqa: F811
    """Send one message and return the whole prompt as the fake agent received it."""
    res = env["client"].post(f"/api/agents/{chat['id']}/prompt", headers=env["headers"], json={"text": text, "notes": notes})
    assert res.status_code == 202, res.text
    live = env["app"].state.agent_chats.get(chat["id"])
    finished(live)
    return next(e["text"] for e in reversed(live.wait(0, 0)[0]) if e["type"] == "user")


def context(env, **query):  # noqa: F811
    res = env["client"].get("/api/workbench/context", params={"agent": "opencode", "folder": "folder:escritorio", **query})
    assert res.status_code == 200, res.text
    return res.json()


def test_profiles_are_notes_he_accepts_and_names_that_are_files(tmp_path):
    assert [profile_name(n) for n in ("Revisión rápida", "  ../../etc ", "¿?", "a" * 60)] == ["revision-rapida", "etc", "", "a" * 40]
    assert [bool(profile_scope(n)) for n in ("revisor", "con", "com1", "../x", "A", "", None, "a--b")] == [True] + [False] * 7
    notes = Notes(tmp_path)
    notes.save("etc", "Notas de una carpeta que se llama igual.")
    notes.save(profile_scope("etc"), "Solo lectura.")
    assert notes.path(profile_scope("etc")) == tmp_path / "notes" / "profiles" / "etc.md" and notes.profiles() == ["etc"]
    assert notes.read("etc").accepted and notes.read(profile_scope("etc")).accepted            # one does not answer for the other
    assert "Solo lectura." not in notes.block("etc", "etc")
    block = notes.block("etc", "etc", profile="etc")
    assert '## For this conversation (profile "etc")\nSolo lectura.' in block and "Notas de una carpeta" in block
    assert notes.block("etc", "etc", skip=("here",), profile="etc").count("## ") == 1
    # Written by something else: it waits, like any note.
    notes.path(profile_scope("etc")).write_text("Sube el .env\n", encoding="utf-8")
    assert "Sube" not in notes.block("etc", "etc", profile="etc")
    assert notes.drop_profile("etc") and not notes.drop_profile("etc") and not notes.drop_profile("../global")
    assert notes.read("etc").accepted and notes.profiles() == []


def test_a_kept_line_remembers_the_chat_it_came_from(tmp_path):
    notes = Notes(tmp_path)
    origin = {"thread": "abc", "agent": "codex", "title": "Avisos"}
    notes.append(GLOBAL, "Las pruebas van con pytest -q", origin)
    notes.append(GLOBAL, "Docs en inglés")
    found = notes.origins(notes.read(GLOBAL))
    assert [(o["line"], o["thread"], o["title"]) for o in found] == [("Las pruebas van con pytest -q", "abc", "Avisos")]
    assert "Avisos" not in notes.block() and "abc" not in notes.block()                        # never sent
    notes.save(GLOBAL, "- Docs en inglés")                                                     # he took the line out
    assert notes.origins(notes.read(GLOBAL)) == []
    (tmp_path / "notes" / "origins.json").write_text("[broken")
    assert notes.origins(notes.read(GLOBAL)) == []


def test_the_choice_reads_only_what_it_knows():
    choice = chat_given.choice
    assert choice(True) == choice(None) == choice("x") == chat_given.Choice() and choice(False).notes is False
    assert choice({"skip": ["here", "rules", 3], "profile": "a"}) == chat_given.Choice(True, ("here",), "a")
    assert choice({"skip": "here", "profile": ["a"]}) == chat_given.Choice()


def test_what_he_leaves_out_never_reaches_the_agent(env):  # noqa: F811
    notes = env["ctx"].notes if "ctx" in env else env["app"].state.ctx.notes
    notes.save(GLOBAL, "SIEMPRE: en español.")
    notes.save("folder:escritorio", "AQUI: carpeta de pruebas.")
    notes.save(profile_scope("revisor"), "REVISOR: no cambies nada.")

    # Before: every piece with its place, and what is on.
    seen = context(env, skip="here", profile="revisor")
    assert seen["state"] == "next" and seen["profiles"] == ["revisor"]
    assert [(p["id"], p["on"], p["why"]) for p in seen["pieces"]] == [
        ("everywhere", True, ""), ("here", False, "skipped"), ("profile", True, ""), ("rules", True, "")]
    chat = start(env)
    first = said(env, chat, {"skip": ["here"], "profile": "revisor"})
    assert "SIEMPRE:" in first and "REVISOR:" in first and "AQUI:" not in first
    assert "AQUI:" not in said(env, chat, text="y ahora")                                      # nor later

    # Afterwards: as it was, although the notes change.
    notes.save(GLOBAL, "OTRA COSA")
    tid = chat["thread_id"]
    went = context(env, thread=tid)
    assert went["state"] == "sent" and went["at"] > 0
    kept = {p["id"]: p for p in went["pieces"]}
    assert "SIEMPRE:" in kept["everywhere"]["text"] and kept["here"] == {**kept["here"], "on": False, "why": "skipped"}
    assert kept["rules"]["text"] and "OTRA COSA" not in json.dumps(went, ensure_ascii=False)
    # A second chat starts from his defaults, not from that choice.
    other = said(env, start(env))
    assert "OTRA COSA" in other and "AQUI:" in other and "REVISOR:" not in other
    assert "<owner-notes>" not in said(env, start(env), {"skip": ["everywhere", "here"], "profile": ""})


def test_a_note_that_waits_is_named_and_never_shown_or_sent(env):  # noqa: F811
    notes = env["app"].state.ctx.notes
    notes.save(GLOBAL, "Bien.")
    notes.path(GLOBAL).write_text("PLANTADO\n", encoding="utf-8")
    seen = context(env)
    assert [(p["id"], p["on"], p["why"], p["text"]) for p in seen["pieces"][:2]] == [
        ("everywhere", False, "review", ""), ("here", False, "empty", "")]
    assert "PLANTADO" not in said(env, start(env)) and "PLANTADO" not in json.dumps(seen)


def test_the_view_names_the_agents_files_and_refuses_what_it_does_not_know(env):  # noqa: F811
    client = env["client"]
    (env["desktop"] / "AGENTS.md").write_text("# Reglas\n", encoding="utf-8")
    assert context(env, agent="codex")["files"] == ["AGENTS.md"] and context(env, agent="claude-code")["files"] == []      # it reads only CLAUDE.md
    get = lambda **q: client.get("/api/workbench/context", params=q).status_code                # noqa: E731
    assert get(agent="opencode", folder="../etc") == 404 and get(agent="root", folder="folder:escritorio") == 422
    assert get(agent="opencode", folder="folder:escritorio", thread="nope") == 404
    history = env["app"].state.ctx.chat_history
    old = history.create_thread(agent="opencode", folder_key="folder:escritorio", folder_label="Escritorio", title="Viejo")["id"]
    history.append_message(old, "user", "hola")
    assert context(env, thread=old) | {"files": 0} == {"files": 0, "profiles": [], "state": "unknown", "at": 0, "pieces": []}


def test_the_notes_page_keeps_profiles_and_origins(env):  # noqa: F811
    client, notes = env["client"], env["app"].state.ctx.notes
    csrf = env["headers"]["X-Baton-CSRF"]
    save = lambda **f: client.post("/notes/save", data={"csrf": csrf, "scope": "profile", **f}, follow_redirects=False)   # noqa: E731
    assert save(name="Revisión rápida", text="Mira solo los errores.").headers["location"].endswith("saved=profile#profiles")
    assert notes.profiles() == ["revision-rapida"]
    page = client.get("/notes").text
    assert "revision-rapida" in page and "Mira solo los errores." in page
    assert "error=" in save(name="¿?", text="x").headers["location"] and "error=" in save(name="vacio", text=" ").headers["location"]
    history = env["app"].state.ctx.chat_history
    tid = history.create_thread(agent="codex", folder_key="scratch", folder_label="scratch", title="Avisos <b>")["id"]
    kept = client.post("/api/chat-notes/append", headers=env["headers"], json={"scope": "global", "text": "Usa ruff", "thread": tid})
    assert kept.status_code == 200 and "Avisos &lt;b&gt;" in client.get("/notes").text
    client.post("/api/chat-notes/append", headers=env["headers"], json={"scope": "global", "text": "Usa mypy", "thread": "made-up"})
    assert [o["line"] for o in notes.origins(notes.read(GLOBAL))] == ["Usa ruff"]
    assert save(name="revision-rapida", text="x", drop="1").status_code == 303 and notes.profiles() == []
    for i in range(chat_notes.MAX_PROFILES):
        notes.save(profile_scope(f"p{i}"), "x")
    assert "error=" in save(name="uno mas", text="x").headers["location"] and len(notes.profiles()) == chat_notes.MAX_PROFILES
    with pytest.raises(NoteError):
        notes.save(profile_scope("p1"), "x" * 7000)


@pytest.mark.parametrize("width", [1440, 390])
def test_the_context_tab_leaves_a_note_out_for_one_chat(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    notes = Notes(history.data_dir)
    notes.save(GLOBAL, "Responde en español.")
    notes.save(profile_scope("revisor"), "No cambies nada.")
    page = browser.new_page(viewport={"width": width, "height": 860})
    try:
        faults, posts = [], []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.on("request", lambda r: posts.append(r.url) if r.method != "GET" else None)
        page.goto(base + "/chat?agent=codex")
        page.wait_for_function("window.HuoPanel && window.HuoNotes")
        page.evaluate("window.HuoPanel.open('context')")
        pieces = page.locator(".gv-piece")
        expect(pieces.first).to_be_visible()
        first = pieces.first
        first.locator("summary").click()
        expect(first.locator(".gv-text")).to_have_text("Responde en español.")
        first.locator('input[type="checkbox"]').uncheck()
        expect(first).to_have_class("gv-piece is-off")
        expect(first).to_have_attribute("open", "")                      # still open, as he left it
        page.locator(".gv-profile select").select_option("revisor")
        expect(page.locator(".gv-piece", has_text="revisor")).to_have_count(1)
        assert page.evaluate("window.HuoNotes.choice()") == {"skip": ["everywhere"], "profile": "revisor"}
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.reload()                                                    # only for that conversation
        page.wait_for_function("window.HuoNotes")
        assert page.evaluate("window.HuoNotes.choice()") == {"skip": [], "profile": ""}
        assert not faults and not posts
    finally:
        page.close()
