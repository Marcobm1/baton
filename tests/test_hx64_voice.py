"""HX-64: dictation: the model of speech on the disk, the program that listens, and the microphone of the page."""
import hashlib
import os
import re
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from baton import own_settings, voice, web
from baton.config import Settings
from test_chat_browser import chromium  # noqa: F401
from test_chat_layout_browser import chat_site
from test_queue import _web

browser_only = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
FAKE = str(Path(__file__).with_name("fake_llama_voice.py"))


def _wav(seconds=1.0, rate=voice.RATE, channels=1):
    body = b"\x01\x00" * int(seconds * rate) * channels
    return b"RIFF" + struct.pack("<I", 36 + len(body)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * 2 * channels, 2 * channels, 16) + b"data" + struct.pack("<I", len(body)) + body


@pytest.fixture
def small(monkeypatch):
    """A model of a few bytes instead of 1 GB."""
    pieces = {"ear.gguf": b"ear" * 700_000, "mind.gguf": b"mind" * 10}
    files = tuple((name, len(body), hashlib.sha256(body).hexdigest()) for name, body in pieces.items())
    monkeypatch.setitem(voice.MODELS, "small", voice.Speech("Small one", "who/what", "c0", files, 2000))
    return pieces


def _listens(monkeypatch, way="ok"):
    monkeypatch.setattr(voice.Voice, "server", lambda self: sys.executable)
    monkeypatch.setattr(voice.Voice, "command", lambda self, key, card, port: [sys.executable, FAKE, str(port), way, "-ngl", "99" if card else "0"])


def _have(data, pieces):
    (data / voice.FOLDER).mkdir(parents=True, exist_ok=True)
    for name, body in pieces.items():
        (data / voice.FOLDER / name).write_bytes(body)


@pytest.fixture
def ear(tmp_path, monkeypatch, small):
    made = []

    def make(way="ok", gpus=None):
        _listens(monkeypatch, way)
        _have(tmp_path, small)
        made.append(voice.Voice(tmp_path, lambda: gpus or []))
        return made[-1]
    yield make
    for one in made:
        one.close()


# ------------------------------------------------------------------ the model

@pytest.fixture
def hub(small):
    """Hugging Face, with what it was asked for and a way to go wrong."""
    class Hub(BaseHTTPRequestHandler):
        asked, wrong = [], ""

        def do_GET(self):
            body = small[self.path.rsplit("/", 1)[1]]
            start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            Hub.asked.append((self.path, start))
            if Hub.wrong == "gone":
                self.send_error(404)
                return
            body = (body[:-1] + b"!" if Hub.wrong == "changed" else body)[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[:len(body) // 2] if Hub.wrong == "cut" else body)

        def log_message(self, *_):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Hub.address = f"http://127.0.0.1:{server.server_port}"
    yield Hub
    server.shutdown()
    server.server_close()


def _got(models, key="small"):
    models.start(key)
    until = time.monotonic() + 20
    while models.now and time.monotonic() < until:
        time.sleep(.01)
    return models.there(key)


def test_a_model_is_got_once_goes_on_where_it_was_cut_and_is_checked(tmp_path, small, hub):
    models = voice.Downloads(tmp_path / "voice")
    models.hub = hub.address
    hub.wrong = "cut"
    assert not _got(models) and models.why == "network"
    part = tmp_path / "voice" / "ear.gguf.part"
    had = part.stat().st_size
    assert 0 < had < len(small["ear.gguf"])
    hub.wrong = ""
    assert _got(models) and models.why == ""
    assert ("/who/what/resolve/c0/ear.gguf", had) in hub.asked and not part.exists()
    assert (tmp_path / "voice" / "ear.gguf").read_bytes() == small["ear.gguf"]
    before = len(hub.asked)
    assert _got(models) and len(hub.asked) == before                # it is here
    models.remove("small")
    assert list((tmp_path / "voice").iterdir()) == []
    # Another file than the one Huo knows is thrown away, whole.
    hub.wrong = "changed"
    assert not _got(models) and models.why == "changed" and list((tmp_path / "voice").iterdir()) == []
    hub.wrong = "gone"
    assert not _got(models) and models.why == "network"


def test_no_model_without_room_on_the_disk(tmp_path, small, monkeypatch):
    monkeypatch.setattr(voice.shutil, "disk_usage", lambda _path: type("Disk", (), {"free": 1024 ** 3})())
    with pytest.raises(voice.VoiceError, match="disk"):
        voice.Downloads(tmp_path / "voice").start("small")


def test_every_known_model_is_one_exact_file():
    for model in voice.MODELS.values():
        assert re.fullmatch(r"[0-9a-f]{40}", model.commit) and model.repo.startswith("ggml-org/")
        assert all(re.fullmatch(r"[0-9a-f]{64}", digest) and size > 10 ** 8 for _, size, digest in model.files)


# ------------------------------------------------------------------ what listens

def test_only_a_recording_of_the_page_gets_in():
    assert voice.check_wav(_wav(2)) == 2
    whole = _wav(1)
    for wrong in (b"", b"RIFF", whole[:-2], whole + b"\0\0", _wav(1, rate=44100), _wav(1, channels=2), b"OggS" + whole[4:]):
        with pytest.raises(voice.VoiceError, match="sound"):
            voice.check_wav(wrong)
    with pytest.raises(voice.VoiceError, match="long"):
        voice.check_wav(_wav(voice.MAX_SECONDS + 2))


def test_the_words_the_language_and_his_own_terms(ear, tmp_path):
    one = ear()
    assert one.write(_wav()) == "Hola, he oído algo." and one.write(_wav(.1)) == ""
    server = one._proc
    own_settings.put(tmp_path, "voice_language", "es")
    own_settings.put(tmp_path, "voice_words", "  Huo,   Tailscale ")
    assert one.write(_wav()) == "Hola, he oído algo. Spanish Huo, Tailscale"
    assert one._proc is server                                      # the same one, warm
    assert not list((tmp_path / "voice").glob("*.wav"))
    # After a while with nothing said, the memory is for something else; the next one starts it again.
    one.tidy()
    assert one._proc is server
    one._used -= voice.IDLE + 1
    one.tidy()
    assert one._proc is None and server.poll() is not None
    assert one.write(_wav()).startswith("Hola")
    one.close()
    assert one._proc is None


def test_the_card_only_when_it_fits_and_without_it_when_it_does_not_start(ear, tmp_path):
    room = [{"vram_total_mib": 16000.0, "vram_used_mib": 1000.0}]
    full = [{"vram_total_mib": 16000.0, "vram_used_mib": 14500.0}]
    for gpus, card in ((room, True), (full, False), (None, False)):
        one = ear(gpus=gpus)
        one.warm()
        assert one._runs == ("small", card)
        one.close()
    one = ear("no-card", room)
    one.warm()
    assert one._runs == ("small", False) and one.write(_wav()).startswith("Hola")
    own_settings.put(tmp_path, "voice_where", "card")               # his word: it says so instead
    with pytest.raises(voice.VoiceError, match="start"):
        one.warm()


def test_without_the_program_or_the_model_it_says_what_is_missing(tmp_path, monkeypatch, small):
    monkeypatch.setattr(voice.shutil, "which", lambda _name: None)
    one = voice.Voice(tmp_path, lambda: [])
    assert one.state()["on"] is False
    with pytest.raises(voice.VoiceError, match="server"):
        one.warm()
    _listens(monkeypatch)
    assert (one.state()["on"], one.state()["ready"]) == (True, False)
    with pytest.raises(voice.VoiceError, match="model"):
        one.write(_wav())


def test_the_addresses(tmp_path, monkeypatch, small, hub):
    _listens(monkeypatch)
    client = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    ctx = client.app.state.ctx
    ctx.voice.models.hub = hub.address
    token = {"x-baton-csrf": re.search(r'name="huo-csrf" content="([^"]+)"', client.get("/settings").text).group(1)}
    for path in ("/warm", "/words", "/models/small/download"):
        assert client.post("/api/voice" + path, content=_wav()).status_code == 403
    assert client.post("/api/voice/words", content=_wav(), headers=token).json()["detail"]["why"] == "model"
    assert client.post("/api/voice/models/other/download", headers=token).status_code == 404
    assert client.post("/api/voice/models/small/run", headers=token).status_code == 404
    assert client.post("/api/voice/models/small/download", headers=token).status_code == 200
    until = time.monotonic() + 20
    while not client.get("/api/voice").json()["ready"] and time.monotonic() < until:
        time.sleep(.02)
    assert client.post("/api/voice/warm", headers=token).json() == {"ok": True}
    assert client.post("/api/voice/words", content=_wav(), headers=token).json() == {"text": "Hola, he oído algo."}
    assert client.post("/api/voice/words", content=b"x" * (voice.MAX_WAV + 1), headers=token).status_code == 413
    assert client.post("/api/voice/models/small/remove", headers=token).json()["ready"] is False
    assert ctx.voice._proc is None
    client.post("/machines/own", data={"csrf": token["x-baton-csrf"], "key": "voice_on", "value": "off"})
    assert "data-voice=" not in client.get("/tasks/new").text


# ------------------------------------------------------------------ the page

@pytest.fixture
def mic(chromium):  # noqa: F811
    """A browser whose microphone gives a beep each second, and that asks nobody."""
    browser, expect = chromium
    own = browser.browser_type.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
    yield own, expect
    own.close()


@pytest.fixture
def site(tmp_path, monkeypatch, small):
    _listens(monkeypatch)
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "catalog", lambda agent: {"gpt-6.2-astra": {"label": "Astra", "efforts": ["low"]}} if agent == "codex" else {})
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es", chat_scratch=str(tmp_path / "scratch")))
    with chat_site(app) as base:
        yield base, app.state.ctx, small
    app.state.ctx.voice.close()


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_dictates_into_the_message(mic, site, width):
    browser, expect = mic
    base, ctx, small = site  # noqa: F811
    _have(ctx.settings.data_dir, small)
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500, permissions=["microphone"])
    try:
        page, faults, sent = context.new_page(), [], []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.on("request", lambda r: sent.append(r.url) if r.method == "POST" else None)
        page.goto(f"{base}/chat?agent=codex")
        box, button, composer = page.locator("[data-text]"), page.locator(".composer .voice-btn"), page.locator(".composer")
        expect(button).to_have_attribute("aria-label", "Dictar")
        box.fill("Mira esto: y dime")
        box.evaluate("b => b.setSelectionRange(10, 10)")
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(composer).to_have_class(re.compile("is-dictating"))
        page.wait_for_function("[...document.querySelectorAll('.voice-bars i')].some(i => parseFloat(i.style.getPropertyValue('--loud')) > 0)")     # it hears
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        button.click()
        expect(box).to_have_value("Mira esto: Hola, he oído algo. y dime")
        expect(button).to_have_attribute("aria-pressed", "false")
        expect(page.locator(".voice-live")).to_have_count(0)
        assert not [u for u in sent if u.endswith("/prompt")]                        # nothing is sent by itself
        # Escape throws it away: nobody hears it.
        asked = len([u for u in sent if u.endswith("/voice/words")])
        button.click()
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        page.keyboard.press("Escape")
        expect(page.locator(".voice-live")).to_have_count(0)
        expect(box).to_have_value("Mira esto: Hola, he oído algo. y dime")
        assert len([u for u in sent if u.endswith("/voice/words")]) == asked
        # The keys: a press starts it and another ends it; held down, it lasts as long as they do.
        box.fill("")
        page.keyboard.press("Control+Shift+KeyD")
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        page.keyboard.press("Control+Shift+KeyD")
        expect(box).to_have_value("Hola, he oído algo.")
        page.keyboard.down("Control")
        page.keyboard.down("Shift")
        page.keyboard.down("KeyD")
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        page.keyboard.up("KeyD")
        expect(box).to_have_value("Hola, he oído algo. Hola, he oído algo.")
        assert faults == []
    finally:
        context.close()


@browser_only
def test_send_ends_it_and_what_fails_is_not_lost(mic, site):
    browser, expect = mic
    base, ctx, small = site  # noqa: F811
    context = browser.new_context(viewport={"width": 1280, "height": 860}, permissions=["microphone"])
    try:
        page = context.new_page()
        page.goto(f"{base}/chat?agent=codex")
        button, box = page.locator(".composer .voice-btn"), page.locator("[data-text]")
        button.click()                                              # with no model it says where to get one
        expect(page.locator(".notify")).to_contain_text("necesita un modelo de voz")
        expect(page.locator(".voice-live")).to_have_count(0)
        _have(ctx.settings.data_dir, small)
        own_settings.put(ctx.settings.data_dir, "voice_words", "fail")
        button.click()
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        button.click()
        expect(page.locator(".notify-bad")).to_contain_text("No se ha podido escribir")
        own_settings.put(ctx.settings.data_dir, "voice_words", "")
        page.get_by_role("button", name="Reintentar").click()
        expect(box).to_have_value("Hola, he oído algo.")
        # Send, while he speaks.
        page.evaluate("document.querySelector('[data-form]').addEventListener('submit', e => { window.went = document.querySelector('[data-text]').value; e.preventDefault(); e.stopImmediatePropagation(); })")
        button.click()
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        page.locator("[data-send]").click()
        page.wait_for_function("window.went")
        assert page.evaluate("window.went") == "Hola, he oído algo. Hola, he oído algo."
        # In New task too.
        page.goto(f"{base}/tasks/new")
        page.locator(".task-compose .voice-btn").click()
        expect(page.locator(".voice-live time")).to_have_text("0:01")
        page.locator(".task-compose .voice-btn").click()
        expect(page.locator("[name=details]")).to_have_value("Hola, he oído algo.")
    finally:
        context.close()


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_the_models_of_the_settings(chromium, site, hub, width):  # noqa: F811
    browser, expect = chromium
    base, ctx, _small = site
    ctx.voice.models.hub = hub.address
    context = browser.new_context(viewport={"width": width, "height": 860})
    try:
        page = context.new_page()
        page.goto(f"{base}/settings#voice-models")
        rows = page.locator(".voice-model")
        expect(rows).to_have_count(2)
        hub.wrong = "changed"
        rows.first.get_by_role("button", name="Descargar").click()
        expect(page.locator(".voice-why")).to_contain_text("no es el archivo que Huo esperaba")
        hub.wrong = ""
        rows.first.get_by_role("button", name="Descargar").click()
        expect(rows.first).to_contain_text("En uso")
        expect(page.locator(".voice-why")).to_have_text("")
        page.locator("#own-voice_words input[name=value]").fill("Huo, Tailscale")
        page.locator("#own-voice_words input[name=value]").press("Enter")
        page.wait_for_url("**own=voice_words*")
        assert own_settings.get(ctx.settings.data_dir, "voice_words") == "Huo, Tailscale"
        rows.first.get_by_role("button", name="Quitar").click()
        expect(rows.first.get_by_role("button", name="Descargar")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        context.close()
