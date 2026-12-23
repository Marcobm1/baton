"""HX-54: what goes with a message stays with it, and pictures open, zoom and can be marked."""

from __future__ import annotations

import asyncio
import base64
import os
import struct
import time
import zlib

import pytest

from baton import chat_files, workbench
from baton.chat_documents import DocumentError
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401
from test_agents_phase2 import _wait


def png(width=640, height=400, colour=(40, 90, 160)):
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    rows = (b"\0" + bytes(colour) * width) * height
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))


def data_url(raw):
    return "data:image/png;base64," + base64.b64encode(raw).decode()


async def parts(*chunks):
    for chunk in chunks:
        yield chunk


def test_an_upload_waits_and_an_old_one_goes(tmp_path):
    hold = lambda name, *chunks: asyncio.run(chat_files.hold(tmp_path, name, parts(*chunks)))  # noqa: E731
    got = hold("../../datos.sqlite", b"SQLite", b"\x00\x01")
    assert got["name"] == "datos.sqlite" and got["size"] == 8
    kept, = chat_files.held(tmp_path, [got["token"]])
    assert kept.read_bytes() == b"SQLite\x00\x01"
    moved, = chat_files.take([kept], tmp_path / "chat-uploads" / "c1")
    assert moved.name == "file_01_datos.sqlite" and not kept.parent.exists()
    assert chat_files.entry(moved) == {"at": "c1/file_01_datos.sqlite", "name": "datos.sqlite", "kind": "file", "size": 8}
    for bad in (["../c1"], [got["token"]], ["f" * 16], "x", ["a" * 16] * 11):
        with pytest.raises(DocumentError):
            chat_files.held(tmp_path, bad)
    with pytest.raises(DocumentError):
        hold(".env.local", b"KEY=1")
    with pytest.raises(DocumentError):
        hold("empty.bin")
    old = chat_files.held(tmp_path, [hold("a.bin", b"1")["token"]])[0].parent
    os.utime(old, (time.time() - 90_000,) * 2)
    hold("b.bin", b"1")
    assert not old.exists()


def test_a_big_one_is_refused_while_it_arrives(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_files, "MAX_FILE_BYTES", 10)
    with pytest.raises(DocumentError) as said:
        asyncio.run(chat_files.hold(tmp_path, "a.bin", parts(b"123456", b"123456")))
    assert said.value.key == "file_too_large" and not list((tmp_path / "chat-uploads" / "held").iterdir())


def test_only_what_a_message_kept_is_served(tmp_path):
    folder = tmp_path / "chat-uploads" / "c1"
    folder.mkdir(parents=True)
    (folder / "img_01.png").write_bytes(b"x")
    (folder / "file_02_page.html").write_text("<script>")
    (folder / "doc_03_a.html").write_text("<script>")
    assert chat_files.find(tmp_path, "c1/img_01.png")[1] == "image/png"
    assert chat_files.find(tmp_path, "c1/file_02_page.html")[1] == "application/octet-stream"      # never as a page of Huo
    assert chat_files.find(tmp_path, "c1/doc_03_a.html")[1].startswith("text/plain")
    for bad in ("c1/../c1/img_01.png", "../x", "c1/none.png", "held/abc", "c1", ""):
        assert chat_files.find(tmp_path, bad) is None
    assert chat_files.clean([{"at": "c1/img_01.png"}, {"at": "../x/y"}, {"at": 3}, None, "x"]) == [
        {"at": "c1/img_01.png", "name": "", "kind": "image", "size": 0}]
    assert chat_files.from_db("{no") == [] and chat_files.to_db([]) == ""


def test_a_message_keeps_its_files_until_the_conversation_is_deleted(huo):  # noqa: F811
    app, client, headers = huo
    cid = _start(huo, "claude-code")
    raw = {**headers, "Content-Type": "application/octet-stream"}
    held = client.post("/api/chat-files", params={"name": "datos.db"}, headers=raw, content=b"\x00\x01\x02").json()
    assert client.post("/api/chat-files", params={"name": "x"}, content=b"1").status_code == 403
    not_text = client.post("/api/chat-documents", headers=headers, json={"name": "a.db", "data": base64.b64encode(b"\x80\x81\x00").decode()})
    assert not_text.status_code == 400 and not_text.json()["why"] == "not_text"
    sent = client.post(f"/api/agents/{cid}/prompt", headers=headers, json={
        "text": "mira", "images": [data_url(png())], "files": [held["token"]],
        "documents": [{"name": "nota.md", "kind": "text", "text": "hola"}]})
    assert sent.status_code == 202, sent.text
    chat = app.state.agent_chats.get(cid)
    _wait(lambda: not chat.busy)
    event = next(e for e in chat.events if e["type"] == "user")
    assert "[Attached file: " in event["text"] and [f["kind"] for f in event["files"]] == ["image", "document", "file"]
    tid = chat._thread_id
    message = client.get(f"/api/chat-threads/{tid}").json()["messages"][0]
    assert [f["name"] for f in message["files"]] == ["img_01.png", "nota.md", "datos.db"]
    assert client.get("/api/chat-files/" + message["files"][0]["at"]).content == png()
    got = client.get("/api/chat-files/" + message["files"][2]["at"])
    assert got.headers["content-disposition"].startswith("attachment") and "sandbox" in got.headers["content-security-policy"]
    # Closing its agent used to delete them.
    assert client.post(f"/api/agents/{cid}/close", headers=headers).status_code == 200
    assert client.get("/api/chat-files/" + message["files"][0]["at"]).status_code == 200
    assert client.delete(f"/api/chat-threads/{tid}", headers=headers).status_code == 200
    assert client.get("/api/chat-files/" + message["files"][0]["at"]).status_code == 404


def test_one_that_waited_in_the_queue_keeps_them_too(huo):  # noqa: F811
    app, client, headers = huo
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    files = [{"at": "c1/img_01.png", "name": "img_01.png", "kind": "image", "size": 3}]
    chat.busy = True
    assert chat.submit("text", note="mira", attachments=1, flags={"files": files}) == "queued"
    chat.busy = False
    chat.queue_send_now(chat.queue_state()["items"][0]["id"])
    _wait(lambda: not chat.busy)
    _wait(lambda: any(m["files"] for m in client.get(f"/api/chat-threads/{chat._thread_id}").json()["messages"]))


def test_a_path_as_an_agent_writes_it(tmp_path):
    root = tmp_path / "repo"
    (root / "out").mkdir(parents=True)
    said = lambda path: workbench.named(root, path)  # noqa: E731
    assert said(f"{root}/out/a.png") == said("./out/a.png") == said("out/a.png") == said(f"file://{root}/out/a.png") == "out/a.png"
    assert said("<my%20shot.png>") == "my shot.png" and said("out\\a.png") == "out/a.png"
    for out in ("/etc/passwd", "../x.png", f"{root}-other/a.png"):
        with pytest.raises(workbench.WorkbenchError):
            workbench.inside(root, said(out))


@browser_only
def test_a_picture_in_an_answer(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    (chat.folder / "shot one.png").write_bytes(png())
    app.state.ctx.chat_history.append_message(chat._thread_id, "user", "enséñamelo")
    app.state.ctx.chat_history.append_message(chat._thread_id, "assistant", (
        "Así queda: ![La portada](<shot one.png>)\n\n![fuera](/etc/a.png)\n\n![web](https://example.com/a.png) y [un enlace](https://example.com)"))
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1200, "height": 820})
        page.set_default_timeout(8000)
        asked = []
        page.on("request", lambda r: asked.append(r.url))
        try:
            page.goto(base + f"/chat?agent=claude-code&thread={chat._thread_id}")
            answer = page.locator(".msg-assistant").last
            page.wait_for_function("document.querySelector('.md-shot img')?.naturalWidth === 640")
            expect(answer.locator(".md-shot")).to_have_count(1)
            expect(answer.locator("code")).to_have_text("/etc/a.png")
            expect(answer.get_by_role("link", name="web")).to_have_attribute("href", "https://example.com/a.png")
            assert not any("example.com" in url for url in asked)          # nothing is loaded from the web
            answer.locator(".md-shot").click()
            expect(page.locator("#artifact-lightbox")).to_contain_text("La portada")
        finally:
            page.close()


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_he_sees_zooms_and_marks_a_picture(chromium, huo, width):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    tid = app.state.agent_chats.get(_start(huo, "claude-code"))._thread_id
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 820})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            assert page.goto(base + f"/chat?agent=claude-code&thread={tid}").ok
            page.locator("[data-attach-input]").set_input_files([
                {"name": "a.png", "mimeType": "image/png", "buffer": png()}, {"name": "b.png", "mimeType": "image/png", "buffer": png(300, 900)},
                {"name": "datos.db", "mimeType": "application/octet-stream", "buffer": b"\x00\x01" * 3000}])
            thumbs = page.locator("[data-attach-bar] .shot")
            expect(thumbs).to_have_count(2)
            expect(page.locator(".attach-doc")).to_contain_text("datos.db")
            expect(page.locator(".attach-doc")).to_contain_text("6 kB")
            before = thumbs.first.locator("img").get_attribute("src")
            thumbs.first.click()
            view = page.locator("#artifact-lightbox")
            expect(view).to_contain_text("1 / 2")
            # A box on it: what goes is the marked one.
            view.get_by_role("button", name="Mark on it").click()
            view.get_by_role("button", name="Box", exact=True).click()
            where = view.locator("canvas").bounding_box()
            page.mouse.move(where["x"] + 40, where["y"] + 40)
            page.mouse.down()
            page.mouse.move(where["x"] + 160, where["y"] + 120, steps=4)
            page.mouse.up()
            view.get_by_role("button", name="Text", exact=True).click()
            page.mouse.click(where["x"] + 60, where["y"] + 150)
            page.locator(".vw-type").fill("aquí")
            page.keyboard.press("Enter")
            view.get_by_role("button", name="Use this one").click()
            expect(view).to_be_hidden()
            assert thumbs.first.locator("img").get_attribute("src") != before

            page.locator("[data-text]").fill("mira esto")
            page.locator("[data-send]").click()
            said = page.locator(".msg-user").last
            expect(said.locator(".shot")).to_have_count(2)
            expect(said).to_contain_text("datos.db")
            expect(said.locator(".msg-body")).to_have_text("mira esto")
            page.wait_for_function("document.querySelector('.msg-user .shot img').naturalWidth > 0")
            page.reload()
            said = page.locator(".msg-user").last
            expect(said.locator(".shot")).to_have_count(2)
            said.locator(".shot").first.click()
            expect(view).to_be_visible()
            page.keyboard.press("ArrowRight")
            expect(view).to_contain_text("2 / 2")
            page.keyboard.press("+")
            assert page.evaluate("document.querySelector('.vw-stage').classList.contains('is-zoomed')")
            page.keyboard.press("Escape")
            expect(view).to_be_hidden()
            assert page.evaluate("document.activeElement.classList.contains('shot')")
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and not errors
        finally:
            page.close()
