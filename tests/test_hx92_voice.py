"""HX-92: which microphone dictation listens to, and the names each project has for it."""
import re

from baton import db, own_settings, projects, voice
from hx92_page import shots
from test_chat_browser import chromium  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx64_voice import _have, _listens, _wav, browser_only, ear, mic, site, small  # noqa: F401
from test_hx68_projects import NEW, his, place, repo_of  # noqa: F401
from test_hx25_composer_menu import huo  # noqa: F401


def test_the_words_of_the_project_go_before_his_own(ear, tmp_path):  # noqa: F811
    one = ear()
    assert one.write(_wav(), "preflight, STATUS.md").endswith("algo. preflight, STATUS.md")
    own_settings.put(tmp_path, "voice_words", "Huo")
    assert one.write(_wav(), "preflight").endswith("algo. preflight, Huo") and one.write(_wav()).endswith("algo. Huo")


def test_they_are_one_line_and_an_older_list_of_projects_gets_them(tmp_path):
    assert projects.words("  Huo,\n\x1b preflight \t ") == "Huo, preflight" and projects.words(None) == ""
    assert len(projects.words("a " * 900)) <= projects.MAX_WORDS
    with db.connect(tmp_path) as conn:                              # as HX-68 left it
        conn.execute("ALTER TABLE own_projects DROP COLUMN words")
        conn.execute("INSERT INTO own_projects (key, name) VALUES ('ana/web', 'La web')")
        db._migrate_schema(conn)
    assert projects.rows(tmp_path)["ana/web"]["words"] == ""


def _hears(monkeypatch):
    """Dictation that answers with the names it was given (here `httpx` is the pretend GitHub's)."""
    _listens(monkeypatch)
    monkeypatch.setattr(voice.Voice, "warm", lambda self: None)
    monkeypatch.setattr(voice.Voice, "write", lambda self, _sound, more="": f"Hola, algo. {more}".strip())


def test_the_page_says_the_project_and_huo_knows_its_words(place, monkeypatch):  # noqa: F811
    app, client, headers, root, _disk = place
    ctx = app.state.ctx
    _hears(monkeypatch)
    repo_of(root / "web", "ana/web")
    ctx.runner.repos.forget()
    copy = client.post("/api/workbench/copies", headers=headers, json={"folder": "ana/web"}).json()["key"]
    assert copy.startswith("ana/web@") and client.get(NEW).json()["voice"] is True
    assert client.post(NEW, json={"key": "ana/web", "words": "x"}).status_code == 403
    assert client.post(NEW, headers=headers, json={"key": "ana/web", "words": " preflight,  STATUS.md\n"}).json()["project"]["words"] == "preflight, STATUS.md"
    token = {"x-baton-csrf": re.search(r'name="huo-csrf" content="([^"]+)"', client.get("/settings").text).group(1)}
    hear = lambda project: client.post("/api/voice/words", params={"project": project}, content=_wav(), headers=token).json()["text"]  # noqa: E731
    assert hear("ana/web") == "Hola, algo. preflight, STATUS.md"
    assert hear(copy) == "Hola, algo. preflight, STATUS.md"          # a copy of it is it
    assert {hear(other) for other in ("scratch", "../x", "", "x" * 5000)} == {"Hola, algo."}
    assert client.post("/api/voice/words", params={"project": "ana/web"}, content=_wav()).status_code == 403


# ------------------------------------------------------------------ the page

@browser_only
def test_he_chooses_the_microphone_and_tries_it(mic, site):  # noqa: F811
    browser, expect = mic
    base, ctx, files = site
    _have(ctx.settings.data_dir, files)
    context = browser.new_context(viewport={"width": 1440, "height": 900}, permissions=["microphone"], locale="es-ES")
    try:
        page, faults = context.new_page(), []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(f"{base}/settings#voice-mic")
        row = page.locator("[data-voice-mic]")
        pick, press, now = row.locator("select"), row.locator("button"), row.locator(".voice-mic-now")
        expect(row).to_be_visible()
        press.click()
        expect(press).to_have_text("Parar")
        expect(now).to_contain_text("Fake")
        page.wait_for_function("[...document.querySelectorAll('[data-voice-mic] .voice-bars i')].some(i => parseFloat(i.style.getPropertyValue('--loud')) > 0)")
        names = pick.locator("option").all_text_contents()
        assert names[0] == "El habitual" and len(names) >= 3 and not any("(no conectado)" in n for n in names)
        pick.select_option(label="Fake Audio Input 2")              # and it is heard at once
        expect(now).to_contain_text("Fake Audio Input 2")
        shots(page, "microphone")
        press.click()
        expect(now).to_be_hidden()
        kept = page.evaluate("JSON.parse(localStorage.getItem('huo-mic'))")
        assert kept["name"] == "Fake Audio Input 2" and kept["id"]
        # Dictation asks for that one.
        page.goto(f"{base}/chat?agent=codex")
        page.evaluate("""() => { const ask = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices); window.used = [];
          navigator.mediaDevices.getUserMedia = async what => { const media = await ask(what); window.used.push(media.getAudioTracks()[0].label); return media; }; }""")
        button, box = page.locator(".composer .voice-btn"), page.locator("[data-text]")
        button.click()
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        button.click()
        expect(box).to_have_value("Hola, he oído algo.")
        assert page.evaluate("window.used") == ["Fake Audio Input 2"] and page.locator(".notify").count() == 0
        # The browser gave it another number: its name finds it.
        page.evaluate("name => localStorage.setItem('huo-mic', JSON.stringify({id: 'other', name}))", "Fake Audio Input 1")
        page.evaluate("window.used = []")
        button.click()
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        page.keyboard.press("Escape")
        assert page.evaluate("window.used.at(-1)") == "Fake Audio Input 1" and page.locator(".notify").count() == 0
        # It is not connected: said, and the usual one listens.
        page.evaluate("localStorage.setItem('huo-mic', JSON.stringify({id: 'gone', name: 'Blue Yeti'}))")
        button.click()
        expect(page.locator(".notify")).to_contain_text("Blue Yeti no se puede usar ahora")
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        page.keyboard.press("Escape")
        page.goto(f"{base}/settings#voice-mic")
        expect(pick.locator("option:checked")).to_have_text("Blue Yeti (no conectado)")
        pick.select_option("")
        assert page.evaluate("localStorage.getItem('huo-mic')") is None and faults == []
    finally:
        context.close()


@browser_only
def test_without_leave_or_without_https_it_says_so(chromium, site):  # noqa: F811
    browser, expect = chromium
    base, _ctx, _files = site
    context = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = context.new_page()
        page.add_init_script("navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('no', 'NotAllowedError'); }")
        page.goto(f"{base}/settings#voice-mic")
        row = page.locator("[data-voice-mic]")
        row.locator("button").click()
        expect(row.locator(".voice-mic-now")).to_contain_text("bloqueado el micrófono")
        expect(row.locator("button")).to_have_text("Probar")
        page.add_init_script("Object.defineProperty(navigator, 'mediaDevices', {value: undefined})")
        page.reload()
        expect(row.locator(".voice-mic-now")).to_contain_text("https")
        expect(row.locator("select")).to_be_hidden()
    finally:
        context.close()


@browser_only
def test_he_writes_the_words_of_a_project(mic, place, monkeypatch):  # noqa: F811
    browser, expect = mic
    app, client, _headers, root, _disk = place
    ctx = app.state.ctx
    _hears(monkeypatch)
    monkeypatch.setattr(voice.Voice, "state", lambda self: {"on": True, "ready": True, "server": True, "models": [], "now": "", "why": ""})
    repo_of(root / "web", "ana/web")
    ctx.runner.repos.forget()
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": 1440, "height": 900}, permissions=["microphone"])
        try:
            page = context.new_page()
            page.goto(f"{base}/settings#projects")
            page.locator("#projects").locator("button", has_text="ana/web").first.click()
            words = page.get_by_label("Its words, for dictation")
            words.fill("preflight, STATUS.md")
            words.press("Tab")
            expect(page.locator(".cp-saved")).to_have_text("Saved")
            words.scroll_into_view_if_needed()
            shots(page, "project-words")
            assert projects.said(ctx.settings.data_dir, "ana/web") == "preflight, STATUS.md"
            page.goto(f"{base}/chat?agent=claude-code&folder=ana/web")
            page.locator("[data-oc-folder]").evaluate("e => { e.value = 'ana/web'; e.dispatchEvent(new Event('change', {bubbles: true})); }")
            button = page.locator(".composer .voice-btn")
            button.click()
            expect(page.locator(".voice-live time")).to_have_text("0:01")
            button.click()
            expect(page.locator("[data-text]")).to_have_value(re.compile("algo. preflight, STATUS.md$"))
        finally:
            context.close()
