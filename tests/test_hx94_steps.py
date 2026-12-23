"""HX-94: the pictures a tool answers with, and the whole of an output that the page cuts."""
from __future__ import annotations

import base64
import os
import struct
import zlib

import pytest

from baton import chat_files, chat_helpers, step_output
from baton.agent_chat import AgentChat
from baton.chat_codex import CodexChat
from baton.chat_history import clean_tools
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401


def png(width=320, height=180, colour=(200, 90, 50)) -> bytes:
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes(colour) * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b"")


def block(raw, kind="image/png"):
    return {"type": "image", "data": base64.b64encode(raw).decode(), "mimeType": kind}


def test_only_pictures_and_each_once(tmp_path):
    folder, one, two = tmp_path / "chat1", png(), png(colour=(1, 2, 3))
    kept = step_output.pictures(folder, [block(one), {"type": "content", "content": block(two)}, block(one), block(b"<html>"), {"type": "text", "text": "x"}, block(two, "image/svg+xml"), None])
    assert len(kept) == 2 and all(step_output.ours(at) and (tmp_path / at).is_file() for at in kept)
    assert step_output.pictures(folder, [block(png(colour=(n, 0, 0))) for n in range(9)]) and len(step_output.pictures(folder, [block(png(colour=(n, 0, 0))) for n in range(9)])) == step_output.MAX_PICTURES
    assert step_output.pictures(None, [block(one)]) == [] and step_output.pictures(folder, "text") == []
    assert not any(step_output.ours(at) for at in ("../tool_0123456789abcdef.png", "a/b/tool_0123456789abcdef.png", "a/tool_0123456789abcdef.svg", "a/doc_1_x.txt", 3, None))


def test_the_whole_of_what_is_cut(tmp_path):
    folder, long = tmp_path / "chat1", "á line\n" * 9000
    step = {"kind": "execute", "title": "npm test"}
    step_output.add(folder, step, long)
    assert len(step["output"]) < 21_000 and (tmp_path / step["whole"]).read_text(encoding="utf-8") == long
    step_output.add(folder, step, "short")                                             # the same step answers again
    assert step["output"] == "short" and "whole" not in step
    assert step_output.whole(folder, long, {"kind": "read"}) == ""                     # a file of his is already there
    assert step_output.whole(folder, long, {"kind": "execute", "title": "cat .env"}) == "" and step_output.whole(None, long, step) == ""
    saved = clean_tools([{"id": "a", "title": "npm test", "output": long, "whole": "chat1/out_0123456789abcdef.txt", "pictures": ["chat1/tool_0123456789abcdef.png", "../x"]},
                         {"id": "b", "title": "cat .env", "output": "K=1", "pictures": ["chat1/tool_0123456789abcdef.png"]}])
    assert saved[0]["whole"] and saved[0]["pictures"] == ["chat1/tool_0123456789abcdef.png"]
    assert saved[0]["output"].endswith("á line\n") and len(saved[0]["output"]) < 4100  # its end too: that is where a test says what failed
    assert set(saved[1]) == {"id", "title"}


def test_codex_and_the_others_bring_them_too(tmp_path):
    codex = CodexChat(id="c", folder=tmp_path, folder_label="x", model="m", effort="low")
    codex.upload_dir = tmp_path / "up" / "c"
    (tmp_path / "shot.png").write_bytes(png())
    (tmp_path / "notes.txt").write_text("not a picture", encoding="utf-8")
    seen = codex._codex_step({"id": "1", "type": "mcpToolCall", "server": "scene", "tool": "render", "status": "completed", "result": {"content": [block(png()), {"type": "text", "text": "ok"}]}}, "item/completed", {})
    assert len(seen["pictures"]) == 1 and seen["output"] == "ok"
    looked = codex._codex_step({"id": "2", "type": "imageView", "path": "shot.png"}, "item/completed", {})
    assert looked["pictures"] == seen["pictures"] and (looked["kind"], looked["title"]) == ("read", "shot.png")
    for path in ("notes.txt", "../other.png", "gone.png"):
        assert "pictures" not in codex._codex_step({"id": path, "type": "imageView", "path": path}, "item/completed", {})
    made = codex._codex_step({"id": "3", "type": "imageGeneration", "status": "completed", "revisedPrompt": "A red box", "result": block(png())["data"]}, "item/completed", {})
    assert made["title"] == "A red box" and made["pictures"] == seen["pictures"]
    acp = AgentChat(id="g", folder=tmp_path, folder_label="x", model="m", effort="low", agent="gemini")
    acp.upload_dir = tmp_path / "up" / "g"
    step = acp._tool({"toolCallId": "1", "title": "Render", "status": "completed", "content": [{"type": "content", "content": block(png())}, {"type": "content", "content": {"type": "text", "text": "done"}}]})
    assert step["pictures"][0].startswith("g/tool_") and step["output"] == "done"


def test_they_live_as_long_as_what_shows_them(huo):  # noqa: F811
    app, client, headers = huo
    data = app.state.ctx.settings.data_dir
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    (chat.folder / "scene.png").write_bytes(png())
    assert client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "render scene.png"}).status_code == 202
    _wait(lambda: not chat.busy)
    step = next(e for e in reversed(chat.events) if e["type"] == "tool")
    assert len(step["pictures"]) == 1 and step["whole"]                                # what said it was a picture and was not is left out
    got = client.get("/api/chat-files/" + step["pictures"][0])
    assert got.content == png() and got.headers["content-type"] == "image/png" and "sandbox" in got.headers["content-security-policy"]
    text = client.get("/api/chat-files/" + step["whole"])
    assert text.text.endswith("frame 2999 drawn\n") and text.headers["content-type"].startswith("text/plain")
    tid = chat._thread_id
    app.state.agent_chats.close(cid)
    chat_files.forget(data, [cid])                                                     # its agent closed: the conversation still shows them
    assert client.get("/api/chat-files/" + step["whole"]).status_code == 200
    assert client.get(f"/api/chat-threads/{tid}").json()["messages"][-1]["tools"][0]["pictures"] == step["pictures"]
    assert client.delete(f"/api/chat-threads/{tid}", headers=headers).status_code == 200
    assert client.get("/api/chat-files/" + step["whole"]).status_code == 404 and not (data / "chat-uploads" / cid).exists()


def test_those_of_a_subagent_go_with_the_conversation_too(tmp_path):
    at = "chat1/tool_0123456789abcdef.png"
    chat = type("Chat", (), {"helpers": {"h": {}}, "helper_view": lambda self, i: {"started": 1.0}, "helper_log": lambda self, i: [{"type": "tool", "pictures": [at]}]})()
    folder = tmp_path / "chat-uploads" / "chat1"
    folder.mkdir(parents=True)
    (folder / at.split("/")[1]).write_bytes(png())
    assert not step_output.used(tmp_path, folder)
    chat_helpers.save(tmp_path, "t1", chat, "h")
    assert step_output.used(tmp_path, folder) and step_output.folders(tmp_path, "t1") == ["chat1"]


@browser_only
@pytest.mark.parametrize(("width", "mode"), [(1440, "dark"), (390, "light")])
def test_the_step_shows_them(chromium, huo, width, mode):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    (chat.folder / "scene.png").write_bytes(png())
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 820}, color_scheme=mode)
        page.goto(base + f"/chat?agent=claude-code&thread={chat._thread_id}" if chat._thread_id else base + "/chat?agent=claude-code")
        page.locator("[data-composer] textarea, textarea").first.fill("render scene.png")
        page.keyboard.press("Enter")
        expect(page.locator(".msg-assistant").last).to_contain_text("Rendered.")
        page.locator(".ag-turn-fold").click()
        step = page.locator(".ag-tool").last
        expect(step).to_have_attribute("open", "")                                     # what it drew is seen without looking for it
        picture = step.locator(".msg-imgs img")
        expect(picture).to_have_count(1)
        page.wait_for_function("i => i.complete && i.naturalWidth === 320", arg=picture.element_handle())
        given, said = step.locator(".ag-block pre").nth(1).bounding_box(), step.locator(".ag-block pre").last.bounding_box()
        assert given["width"] == said["width"]                                         # the link is over the box, not at its side
        if os.environ.get("HUO_SHOTS"):
            page.screenshot(path=os.path.join(os.environ["HUO_SHOTS"], f"step-{width}.png"))
        picture.click()
        expect(page.locator("#artifact-lightbox")).to_be_visible()
        page.keyboard.press("Escape")
        step.get_by_role("link", name="See it whole").click()
        expect(page.locator("[data-workbench]")).to_contain_text("frame 2999 drawn")
        page.close()
