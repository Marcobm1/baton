"""HX-83: starting over in a conversation, one that is taken up again, reading aloud with a bar, and an answer as a file."""

from __future__ import annotations

import base64

import pytest

from baton import chat_continue, chat_fork, chat_fresh, chat_handover, file_views
from baton.workbench import WorkbenchError
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only, server  # noqa: F401
from test_chat_mode_switch import _say, _start, _switch, env  # noqa: F401
from test_hx25_composer_menu import _say as _tell, _start as _begin, huo  # noqa: F401
from test_hx45_hands_browser import _chat
from test_local_queue_browser import queue_server  # noqa: F401


# ------------------------------------------------------------------ what goes to the agent

def _said(*words):
    return [{"role": "system", "content": "fresh", "meta": "fresh"} if w == "|" else {"role": role, "content": w, "meta": ""}
            for n, w in enumerate(words) for role in [("user", "assistant")[n % 2]]]


def test_what_was_before_the_line_goes_nowhere():
    talk = _said("alfa", "beta", "|", "gamma", "delta")
    for text in (chat_handover.transcript(talk, "host", "confirm"), chat_handover.reopened(talk, "x"), chat_handover.handoff(talk, "Codex", "x"),
                 chat_handover.forked(talk, "x"), chat_handover.left_copy(talk, "x")):
        assert "gamma" in text and "alfa" not in text and "beta" not in text
    assert chat_handover.reopened(talk[:3], "x") == "" and chat_fresh.since(talk[:2]) == talk[:2]
    assert chat_fresh.waiting({"messages": talk[:3]}) and not chat_fresh.waiting({"messages": talk}) and not chat_fresh.waiting(None)
    assert chat_fresh.worth({"messages": talk}) and not chat_fresh.worth({"messages": talk[:3]})
    with pytest.raises(chat_continue.ContinueError, match="cont_err_empty"):
        chat_continue.check({"agent": "codex", "folder_key": "scratch", "messages": talk[:3]}, "gemini", ("codex", "gemini"))
    assert [m["content"] for m in chat_fork.copied(talk, 4)][2] == "fresh"               # the line goes with a copy


def test_one_that_is_taken_up_again_remembers(env):  # noqa: F811
    """OpenCode and Gemini keep no session: until now they began again knowing nothing, and nobody said so."""
    chats, client, headers = env["chats"], env["client"], env["headers"]
    cid = _start(env)["id"]
    _say(env, cid, "Mi color es el verde")
    tid = chats.get(cid)._thread_id
    client.post(f"/api/agents/{cid}/close", headers=headers)
    again = _start(env, thread_id=tid)["id"]
    prompt = _say(env, again, "¿Qué color?")
    assert "<earlier-conversation>" in prompt and "Mi color es el verde" in prompt and "goes on after a pause" in prompt
    assert "earlier-conversation" not in _say(env, again, "otra").split("(previous")[0]            # once
    # He starts over: the agent ends, the messages stay, and nothing of them goes.
    assert client.post(f"/api/chat-threads/{tid}/fresh").status_code == 403
    assert client.post("/api/chat-threads/nope/fresh", headers=headers).status_code == 404
    assert client.post(f"/api/chat-threads/{tid}/fresh", headers=headers).json() == {"ok": True}
    assert client.post(f"/api/chat-threads/{tid}/fresh", headers=headers).status_code == 200        # twice is one line
    thread = client.get(f"/api/chat-threads/{tid}").json()
    assert [m["meta"] for m in thread["messages"]].count("fresh") == 1 and thread["messages"][0]["content"] == "Mi color es el verde"
    assert chats.for_thread(tid) is None and thread["session_id"] == "" and thread["plan"] == []
    new = _start(env, thread_id=tid)["id"]
    prompt = _say(env, new, "hola")
    assert "verde" not in prompt and "earlier-conversation" not in prompt
    # Nor when its place changes afterwards.
    assert _switch(env, new, "confirm").status_code in (200, 403)
    carried = getattr(chats.for_thread(tid), "_carry", "")
    assert "verde" not in carried


def test_a_session_that_could_be_opened_again_is_left(huo):  # noqa: F811
    app, client, headers = huo
    chats, history = app.state.agent_chats, app.state.ctx.chat_history
    cid = _begin(huo, "claude-code")
    _tell(huo, cid, "uno")
    tid = chats.get(cid)._thread_id
    client.get(f"/api/chat-threads/{tid}")
    was = history.get_thread(tid)["session_id"]
    assert was
    chats.get(cid).cond.acquire()
    chats.get(cid).cond.release()
    assert client.post(f"/api/chat-threads/{tid}/fresh", headers=headers).status_code == 200
    made = client.post("/api/agents", headers=headers, json={"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low", "folder": "scratch", "mode": "host", "thread_id": tid}).json()
    new = chats.get(made["id"])
    assert not new._carry if hasattr(new, "_carry") else True
    assert new._notes_sent is False                                         # his notes go again: it is a first message
    assert client.get("/api/workbench/context", params={"agent": "claude-code", "folder": "scratch", "thread": tid}).json()["state"] == "next"
    _tell(huo, made["id"], "dos")
    client.get(f"/api/chat-threads/{tid}")
    assert history.get_thread(tid)["session_id"] not in ("", was)


def test_an_answer_becomes_a_file_of_the_folder(huo, tmp_path):  # noqa: F811
    _app, client, headers = huo
    body = {"folder": "scratch", "path": "docs/plans/one.md", "text": "# Plan\r\n\nuno\n"}
    assert client.post("/api/workbench/new", json=body).status_code == 403
    assert client.post("/api/workbench/new", json={**body, "text": 3}, headers=headers).status_code == 400
    assert client.post("/api/workbench/new", json=body, headers=headers).json() == {"path": "docs/plans/one.md", "size": 12}
    assert (tmp_path / "scratch/docs/plans/one.md").read_bytes() == b"# Plan\n\nuno\n"
    again = client.post("/api/workbench/new", json={**body, "text": "otro"}, headers=headers)
    assert again.status_code == 409 and "already" in again.json()["detail"] and b"otro" not in (tmp_path / "scratch/docs/plans/one.md").read_bytes()
    for path in ("../out.md", "/etc/x", ".git/hooks/pre-commit", ".env", "a/../../b.md", "c:/x.md", "", "src/main.py/x.md"):
        assert client.post("/api/workbench/new", json={**body, "path": path}, headers=headers).status_code in (400, 403, 409), path
    with pytest.raises(WorkbenchError, match="long"):
        file_views.create(tmp_path, "big.md", "x" * (file_views.MAX_SAVE + 1))
    assert not (tmp_path / "big.md").exists() and not (tmp_path / "out.md").exists()


# ------------------------------------------------------------------ the page

TEXT = "## Título\n\nEsta es la respuesta, y no lleva el código.\n\n```python\nsecreto = 1\n```\n\nCon $E = mc^2$ y **otra parte** al final.\n\n" + "Una línea más para que haya que bajar.\n\n" * 40 + "Y en `auth/session.py` 3.5 se acaba."


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_reading_aloud_has_a_bar_and_shows_where_it_is(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    context, page = _chat(browser, server, "hola", TEXT, width=width)
    here = "window.said.filter(u => u.text)"
    coloured = "n => [...CSS.highlights.get(n)].map(String).join('|')"
    try:
        page.locator("[data-msg-read]").click()
        bar = page.get_by_role("toolbar", name="Leer en voz alta")
        expect(bar).to_contain_text("Leyendo")
        page.wait_for_function("said.length > 5")
        assert page.evaluate("said.map(u => u.text)")[:3] == ["Título", "Esta es la respuesta, y no lleva el código.", "Con fórmula y otra parte al final."]
        assert page.evaluate("said.at(-1).text") == "Y en auth/session.py 3.5 se acaba."
        # What is being read, and the word.
        page.evaluate("said[1].onstart(); said[1].onboundary({name: 'word', charIndex: 11, charLength: 9})")
        assert page.evaluate(coloured, "huo-read") == "Esta es la respuesta, y no lleva el código." and page.evaluate(coloured, "huo-read-word") == "respuesta"
        page.evaluate("said[2].onstart(); said[2].onboundary({name: 'word', charIndex: 4, charLength: 7})")
        assert "mc^2" in page.evaluate(coloured, "huo-read-word")           # the formula is the word
        # It stops, and goes on from the same word.
        page.evaluate("said[1].onboundary({name: 'word', charIndex: 11, charLength: 9}); said.length = 0")
        bar.get_by_role("button", name="Pausar").click()
        expect(bar).to_contain_text("En pausa")
        assert page.evaluate(f"{here}.length") == 0
        bar.get_by_role("button", name="Seguir leyendo").click()
        assert page.evaluate("said[0].text") == "respuesta, y no lleva el código."
        # Faster, from there; the device keeps it.
        page.evaluate("said.length = 0")
        bar.get_by_role("button", name="Velocidad y voz").click()
        menu = page.get_by_role("menu")
        expect(menu).not_to_contain_text("Far")                             # its text would leave the device
        menu.get_by_text("1,5×").click()
        assert page.evaluate("[said[0].text, said[0].rate, JSON.parse(localStorage['huo-read']).speed]") == ["respuesta, y no lleva el código.", 1.5, 1.5]
        # The conversation follows it, and he can go back to it.
        page.evaluate("said.at(-1).onstart()")
        page.wait_for_function("() => { const r = [...CSS.highlights.get('huo-read')][0].getBoundingClientRect(); return r.top > 0 && r.bottom < innerHeight; }")
        page.evaluate("document.querySelector('[data-chat-scroll]').dispatchEvent(new WheelEvent('wheel')); document.querySelector('[data-chat-scroll]').scrollTop = 0")
        jump = bar.get_by_text("Ir a donde va")
        expect(jump).to_be_visible()
        jump.click()
        page.wait_for_function("document.querySelector('[data-chat-scroll]').scrollTop > 300")
        # A press on a word goes on from it.
        page.evaluate("said.length = 0; document.querySelector('[data-chat-scroll]').scrollTop = 0")
        page.locator(".msg-assistant strong").first.click(position={"x": 60, "y": 8})
        page.wait_for_function("said.length > 3")
        assert page.evaluate("said[0].text") == "parte al final."
        bar.get_by_role("button", name="Parar la lectura").click()
        expect(bar).to_have_count(0)
        assert page.evaluate("[CSS.highlights.size, document.documentElement.hasAttribute('data-reading')]") == [0, False]
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and page.faults == []
    finally:
        context.close()


@browser_only
def test_only_what_he_selected_is_read(chromium, server):  # noqa: F811
    browser, expect = chromium
    context, page = _chat(browser, server, "hola", "La primera frase del texto. **Segunda** parte.")
    try:
        page.locator(".msg-assistant strong").dblclick()
        page.locator(".pick-bar").get_by_text("Leer").click()
        page.wait_for_function("said.length === 1")
        assert page.evaluate("said[0].text") == "Segunda"
        page.evaluate("said[0].onend()")
        expect(page.locator(".read-bar")).to_have_count(0)
        assert page.faults == []
    finally:
        context.close()


@browser_only
def test_he_starts_over_from_the_page(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    cid = _begin(huo, "claude-code")
    _tell(huo, cid, "Mi color es el verde")
    chats = app.state.agent_chats
    tid = chats.get(cid)._thread_id
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 390, "height": 820})
        page.set_default_timeout(8000)
        faults = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        try:
            page.goto(f"{base}/chat?agent=claude-code&thread={tid}")
            box, bar, line = page.locator("[data-text]"), page.locator(".fresh-bar"), page.get_by_role("separator", name="New session")
            expect(page.locator(".msg-assistant")).to_have_count(1)
            for _ in range(2):
                box.fill("/clear")
                page.get_by_role("option").filter(has_text="/clear").first.click()
                expect(bar).to_contain_text("will not see what was said before")
                if not _:
                    bar.get_by_role("button", name="Stay in this session").click()
                    expect(bar).to_have_count(0)
            assert chats.for_thread(tid).id == cid                          # nothing happens until he sends
            box.fill("hola")
            page.locator("[data-send]").click()
            expect(line).to_have_count(1)
            expect(bar).to_have_count(0)
            expect(page.locator(".msg-assistant")).to_have_count(2)
            expect(page.locator(".msg-user").first).to_contain_text("verde")
            assert chats.for_thread(tid).id != cid
            page.reload()
            expect(line).to_have_count(1)
            order = page.locator("[data-log] > .msg-user, [data-log] > .fresh-line").evaluate_all("all => all.map(e => e.className.split(' ').pop())")
            assert order == ["msg-user", "fresh-line", "msg-user"]
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
        finally:
            page.close()


@browser_only
def test_a_local_model_starts_over_too(chromium, queue_server):  # noqa: F811
    browser, expect = chromium
    base, recorded = queue_server
    page = browser.new_page(viewport={"width": 1280, "height": 860})
    try:
        page.goto(f"{base}/chat?agent=local")
        box = page.locator("[data-text]")
        box.fill("alfa")
        box.press("Enter")
        expect(page.locator(".msg-assistant .msg-body").last).to_have_text("answer to: alfa", timeout=15_000)
        page.locator("[data-chat-options]").click()
        page.locator("[data-more-ways]").click()
        page.get_by_role("menu").get_by_text("Empezar de cero").click()
        box.fill("gamma")
        box.press("Enter")
        expect(page.locator(".msg-assistant .msg-body").last).to_have_text("answer to: gamma", timeout=15_000)
        expect(page.locator(".fresh-line")).to_have_count(1)
        sent = [m.get("content") for m in recorded[-1]["messages"] if m["role"] != "system"]
        assert sent == ["gamma"]
        page.wait_for_function("/thread=/.test(location.search)")
        page.wait_for_timeout(400)
        page.reload()
        expect(page.locator(".fresh-line")).to_have_count(1)
        expect(page.locator(".msg-user")).to_have_count(2)
    finally:
        page.close()


@browser_only
def test_an_answer_and_a_table_leave_the_page(chromium, huo, tmp_path):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    history = app.state.ctx.chat_history
    tid = history.create_thread(agent="claude-code", model="claude-sonnet-4-6", effort="low", folder_key="scratch", title="Plan")["id"]
    history.append_message(tid, "user", "un plan")
    history.append_message(tid, "assistant", "# Plan de año: ¡ya!\n\n1. Uno\n\n| Té | Precio |\n| --- | --- |\n| Sencha | 8,50 € |\n| Oolong | 12 € |")
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": 1280, "height": 860}, accept_downloads=True)
        context.grant_permissions(["clipboard-read", "clipboard-write"])
        page = context.new_page()
        page.set_default_timeout(8000)
        try:
            page.goto(f"{base}/chat?agent=claude-code&thread={tid}")
            save = page.locator("[data-msg-save]")
            save.click()
            with page.expect_download() as got:
                page.get_by_role("menu").get_by_text("Download as Markdown").click()
            assert got.value.suggested_filename == "plan-de-ano-ya.md"
            save.click()
            page.get_by_role("menu").get_by_text("Save in the folder").click()
            field = page.get_by_role("textbox", name="File")
            expect(field).to_have_value("plan-de-ano-ya.md")
            field.fill("src/main.py")
            page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
            expect(page.get_by_role("alert").filter(has_text="already a file")).to_be_visible()
            field.fill("docs/plan.md")
            field.press("Enter")
            expect(page.locator(".notify")).to_contain_text("docs/plan.md")
            assert (tmp_path / "scratch/docs/plan.md").read_text(encoding="utf-8").startswith("# Plan de año")
            # The table, for a chat and as a picture.
            page.locator("[data-table-copy]").click()
            page.get_by_role("menu").get_by_text("For a chat").click()
            page.wait_for_function("navigator.clipboard.readText().then(t => t.startsWith('*Sencha*'))")
            assert page.evaluate("navigator.clipboard.readText()").replace("\r", "") == "*Sencha*\nPrecio: 8,50 €\n\n*Oolong*\nPrecio: 12 €"
            page.locator("[data-table-copy]").click()
            page.get_by_role("menu").get_by_text("As a picture").click()
            raw = page.evaluate("""async () => { for (let n = 0; n < 80; n++) {
                const [one] = await navigator.clipboard.read(), blob = one?.types.includes("image/png") && await one.getType("image/png").catch(() => null);
                if (blob) return new Promise(done => { const r = new FileReader(); r.onload = () => done(r.result.split(",")[1]); r.readAsDataURL(blob); });
                await new Promise(done => setTimeout(done, 50)); } return ""; }""")
            png = base64.b64decode(raw)
            assert png.startswith(b"\x89PNG") and int.from_bytes(png[16:20], "big") > 200
        finally:
            context.close()
