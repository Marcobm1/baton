"""HX-59: Huo's own notices on a device, the PC awake while a chat works, the sound and the icon's count."""

from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from baton import web_push
from baton.notify import Notifier
from baton.notify_preferences import NotificationPreferences
from baton.web_push import WebPush, b64, unb64
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _say, _start, browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401

FCM = "https://fcm.googleapis.com/fcm/send/"


class Browser:
    """A browser's side: its keys, and what it reads in a message."""

    def __init__(self, name="uno"):
        self.key, self.secret, self.endpoint = ec.generate_private_key(ec.SECP256R1()), b"0123456789abcdef", FCM + name
        self.public = self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)

    @property
    def subscription(self):
        return {"endpoint": self.endpoint, "keys": {"p256dh": b64(self.public), "auth": b64(self.secret)}}

    def read(self, body: bytes) -> dict:
        import hashlib
        import hmac
        salt, size, theirs, text = body[:16], body[20], body[21:86], body[86:]
        assert size == 65
        digest = lambda key, data: hmac.new(key, data, hashlib.sha256).digest()  # noqa: E731
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
        secret = digest(salt, digest(digest(self.secret, shared), b"WebPush: info\x00" + self.public + theirs + b"\x01"))
        plain = AESGCM(digest(secret, b"Content-Encoding: aes128gcm\x00\x01")[:16]).decrypt(digest(secret, b"Content-Encoding: nonce\x00\x01")[:12], text, None)
        assert plain.endswith(b"\x02")
        return json.loads(plain[:-1])


class Service:
    """A push service: keeps what arrives and answers what it is told."""

    def __init__(self):
        self.got, self.code = [], 201

    def client(self):
        def answer(request: httpx.Request) -> httpx.Response:
            self.got.append(request)
            return httpx.Response(self.code)
        return httpx.Client(transport=httpx.MockTransport(answer))


@pytest.fixture
def push(tmp_path):
    service, seal = Service(), {"now": "a"}
    made = WebPush(tmp_path, lambda: seal["now"], client_factory=service.client)
    made.service, made.seal_now = service, seal
    return made


def test_it_encrypts_as_the_standard_says():
    """The worked example of RFC 8291, appendix A."""
    number = int.from_bytes(unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big")
    out = web_push.encrypt(
        b"When I grow up, I want to be a watermelon",
        unb64("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"), unb64("BTBZMqHH6r4Tts7J_aSIgg"),
        private=ec.derive_private_key(number, ec.SECP256R1()), salt=unb64("DGv6ra1nlYgDCS1FRnbzlw"))
    assert b64(out) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
                        "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_only_a_known_push_service_is_ever_called(push):
    browser = Browser()
    for bad in ("http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://fcm.googleapis.com.evil.example/x", "https://fcm.googleapis.com:8443/x",
                "https://me@fcm.googleapis.com/x", "https://notify.windows.com.evil/x", "file:///etc/passwd", ""):
        with pytest.raises(ValueError):
            push.add(browser.subscription | {"endpoint": bad})
    for good in ("https://web.push.apple.com/abc", "https://wns2-par02p.notify.windows.com/w/?token=1", "https://updates.push.services.mozilla.com/wpush/v2/a"):
        assert web_push.allowed(good)
    for keys in ({}, {"p256dh": "AAAA", "auth": b64(browser.secret)}, {"p256dh": b64(b"\x04" + b"\x01" * 64), "auth": b64(browser.secret)}, {"p256dh": "ñ", "auth": "?"}):
        with pytest.raises(ValueError):
            push.add({"endpoint": browser.endpoint, "keys": keys})
    assert not push.any() and push.service.got == []


def test_a_notice_reaches_the_browser_alone_and_signed(push):
    browser = Browser()
    push.add(browser.subscription, agent="Mozilla/5.0 (Windows NT 10.0) Chrome/140 Safari/537 Edg/140")
    assert [d["name"] for d in push.devices()] == ["Edge · Windows"]
    ok, said = push.send("Arreglar el login", "Hecho", link="/chat?agent=codex&thread=x", tag="chat-x", urgent=True, ttl=90)
    assert ok and said == "Huo: ok (1)"
    request = push.service.got[0]
    assert request.headers["ttl"] == "90" and request.headers["urgency"] == "high" and len(request.headers["topic"]) == 32
    assert b"login" not in request.content and b"Hecho" not in request.content
    assert browser.read(request.content) == {"title": "Arreglar el login", "body": "Hecho", "link": "/chat?agent=codex&thread=x", "tag": "chat-x",
                                             "silent": False, "again": False, "shown": False, "asks": True}
    token, key = [part.split("=", 1)[1] for part in request.headers["authorization"].removeprefix("vapid ").split(", ")]
    head, claims, signature = token.split(".")
    said = json.loads(unb64(claims))
    assert said["aud"] == "https://fcm.googleapis.com" and time.time() < said["exp"] < time.time() + 86400 and "@" not in said["sub"]
    raw = unb64(signature)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(key)).verify(
        encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    assert WebPush(push.data_dir, lambda: "a").public_key() == push.public_key() == key          # the same after a restart
    push.send("x", "y", link="//evil.example/")
    assert browser.read(push.service.got[1].content)["link"] == "/"


def test_a_device_that_is_gone_or_signed_out_gets_nothing_more(push):
    one, two = Browser("uno"), Browser("dos")
    push.add(one.subscription)
    push.add(two.subscription, every=False)
    assert push.send("a", "b", short=True)[0] and len(push.service.got) == 1                    # only who asked for every answer
    push.service.code = 500
    assert push.send("a", "b") == (False, "Huo: Browser: 500, Browser: 500") and [d["failed"] for d in push.devices()] == [1, 1]
    push.service.code = 410
    push.send("a", "b", only=push.devices()[0]["id"])
    assert len(push.devices()) == 1
    push.seal_now["now"] = "b"                                                                   # another key, or signed out everywhere
    assert push.devices() == [] and not push.any()
    push.service.code = 201
    push.add(one.subscription, issued=time.time())
    push.clock = lambda: time.time() + 31 * 86400
    assert push.devices() == []                                                                  # a month without being seen


def test_every_notice_goes_there_too_without_its_marks(tmp_path, push):
    browser = Browser()
    note = Notifier(data_dir=tmp_path, lang="es", app_name="Huo", public_url="https://pc.example.ts.net")
    note.push = push
    assert not note.configured
    push.add(browser.subscription)
    assert note.configured and note.channels == ["Huo"]
    read = lambda: browser.read(push.service.got[-1].content)  # noqa: E731
    note.send_sync("⚠️ Huo · AVISO · PC", "Disco casi lleno\nMíralo en https://pc.example.ts.net/machines#disk\nEs C:")
    assert (read()["title"], read()["body"], read()["link"]) == ("AVISO · PC", "Disco casi lleno\nEs C:", "/machines#disk")
    note.send_sync("Huo · PR", "https://github.com/a/b/pull/3 lista\n" + "ghp_" + "a" * 36)
    assert read()["link"] == "/" and "github.com/a/b/pull/3 lista" in read()["body"] and "ghp_aaaa" not in read()["body"]
    now = datetime.now(ZoneInfo("Europe/Madrid"))  # an hour each side: "to 23:59" leaves one minute of the day out
    note.set_preferences(NotificationPreferences(
        quiet_enabled=True, quiet_zone="Europe/Madrid",
        quiet_start=f"{now - timedelta(hours=1):%H:%M}", quiet_end=f"{now + timedelta(hours=1):%H:%M}"))
    note.send_sync("Huo · x", "y")
    assert read()["silent"] is True
    note.send_sync("Huo · x", "y", approval=True)
    assert read()["silent"] is False and read()["asks"] is True
    before = len(push.service.got)
    note.send_sync("Huo · x", "y", own=False)
    assert len(push.service.got) == before


def test_a_chat_he_is_not_looking_at_says_so_at_once(huo, tmp_path):  # noqa: F811
    app = huo[0]
    note, browser, service = app.state.ctx.notifier, Browser(), Service()
    note.push._client = service.client
    note.push.add(browser.subscription)
    cid = _start(huo, "claude-code")
    tid = app.state.agent_chats.get(cid)._thread_id
    app.state.ctx.chat_history.rename_thread(tid, "Sesión en iPhone")
    _say(huo, cid, "hola")
    _wait(lambda: service.got)
    got = browser.read(service.got[0].content)
    assert got["title"] == "Sesión en iPhone" and got["body"].startswith("Claude Code · Turn finished\n") and got["tag"] == f"chat-{tid}"
    assert got["link"] == f"/chat?agent=claude-code&thread={tid}" and got["asks"] is False
    chat = app.state.agent_chats.get(cid)
    assert not app.state.agent_chats.working()
    chat.pending["p1"] = object()
    chat.emit("permission", id="p1", title="Bash", kind="execute", command="rm -rf build", expires=time.time() + 600)
    _wait(lambda: len(service.got) > 1)
    asks = browser.read(service.got[1].content)
    assert asks["body"] == "Claude Code · Asks for approval\nrm -rf build" and asks["asks"] and 500 < int(service.got[1].headers["ttl"]) <= 600
    chat.pending.clear()
    chat.viewers = 1                                                         # he has it open
    _say(huo, cid, "otra")
    time.sleep(0.4)
    sent = []
    note.send_async = lambda *a, **k: sent.append(a)
    note.notify_chat({"kind": "turn", "agent": "codex", "short": True, "text": "x"})
    assert sent == []                                                        # an ordinary answer is not for Telegram
    _wait(lambda: len(service.got) > 2)                                      # but his devices hear of it
    assert [browser.read(r.content)["body"] for r in service.got[2:]] == ["x"]
    chat.viewers = 0


def test_the_pc_stays_awake_for_a_chat_or_its_goal(huo):  # noqa: F811
    app = huo[0]
    chats = app.state.agent_chats
    chat = chats.get(_start(huo, "codex"))
    awake = app.state.ctx.keep_awake.busy
    assert not awake()
    chat.busy = True
    assert awake()
    chat.busy, chat.goal = False, {"state": "active"}
    assert awake()
    chat.goal = {"state": "ended"}
    assert not awake()
    chat.goal = None


def test_the_routes(huo):  # noqa: F811
    app, client, headers = huo
    browser, service = Browser(), Service()
    app.state.ctx.notifier.push._client = service.client
    state = client.get("/api/push").json()
    assert state["available"] and state["devices"] == [] and len(unb64(state["key"])) == 65
    body = {"subscription": browser.subscription, "every": False}
    assert client.post("/api/push", json=body).status_code == 403
    assert client.post("/api/push", json={"subscription": {"endpoint": "https://evil.example"}}, headers=headers).status_code == 400
    device = client.post("/api/push", json=body, headers=headers | {"User-Agent": "Mozilla/5.0 (iPhone) Safari/604"}).json()["device"]
    assert device["name"] == "Safari · iPhone" and device["every"] is False
    assert client.post("/api/push", json={"subscription": browser.subscription}, headers=headers).json()["device"]["every"] is False      # still here
    assert client.post(f"/api/push/{device['id']}/test", headers=headers).status_code == 200
    assert browser.read(service.got[0].content)["shown"] is True
    assert client.post("/api/push/nope/test", headers=headers).status_code == 502
    assert "endpoint" not in json.dumps(client.get("/api/push").json()) and client.delete(f"/api/push/{device['id']}").status_code == 403
    assert client.delete(f"/api/push/{device['id']}", headers=headers).json() == {"ok": True}
    page = client.get("/settings").text
    assert "data-own-notices" in page and "notices.js" in client.get("/tasks").text
    worker = client.get("/sw.js").text
    assert 'addEventListener("push"' in worker and "APP_NAME" not in worker and "caches.open" not in worker


@browser_only
def test_the_card_the_worker_and_the_sound(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": 1280, "height": 860}, permissions=["notifications"])
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        # Chromium without Google's services has no address to give: this stands in for it.
        page.add_init_script("""Object.defineProperty(Notification, 'permission', { get: () => 'granted' });      // headless says "denied"
        PushManager.prototype.subscribe = async function () {
            const key = Uint8Array.from(atob('%s'), c => c.charCodeAt(0));
            return { options: {}, toJSON: () => ({ endpoint: '%s', keys: { p256dh: '%s', auth: '%s' } }), unsubscribe: async () => true };
        };""" % (base64.b64encode(b"x").decode(), Browser().endpoint, b64(Browser().public), b64(b"0123456789abcdef")))
        page.goto(base + "/settings#own-notices")
        on = page.get_by_role("switch", name="Notices on this device")
        expect(on).to_be_enabled()
        on.click()
        expect(page.locator("[data-notice-devices] li")).to_contain_text(f"Chrome · {'Windows' if os.name == 'nt' else 'Linux'} · this one")
        expect(page.get_by_role("switch", name="Every answer")).to_be_checked()
        page.get_by_role("switch", name="Every answer").click()
        _wait(lambda: app.state.ctx.notifier.push.devices()[0]["every"] is False)
        sound = page.get_by_role("switch", name="Sound")
        sound.click()
        expect(page.locator("html")).to_have_attribute("data-rang", "done")
        # What the worker hands to a page in front is a line at the corner that opens it.
        page.evaluate("HuoNotices.arrived({title: 'Arreglar', body: 'Codex · Hecho\\nresto', link: '/quotas', asks: true})")
        expect(page.locator(".notify-info")).to_contain_text("Arreglar · Codex · Hecho")
        page.locator(".notify-info button", has_text="Open").click()
        page.wait_for_url("**/quotas")
        page.goto(base + "/settings#s-notices")
        page.locator("[data-notice-devices] button").click()
        expect(page.locator("[data-notice-devices]")).to_be_hidden()
        expect(on).not_to_be_checked()
        assert app.state.ctx.notifier.push.devices() == [] and not errors
        context.close()
