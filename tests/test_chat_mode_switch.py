"""Confirm <-> All permissions in a running conversation (GN-46).

The agent runs on this computer in one mode and in its container in the other,
so the switch is a new session that gets the conversation so far. Here the
container is the fake ACP agent behind an injected sandbox command, as in
test_sandbox.py.
"""

import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import agent_chat, chat_handover, github, web
from baton.config import Settings
from baton.i18n import strings
from baton.web import create_app

FAKE_ACP = Path(__file__).with_name("fake_acp_agent.py")
MODELS = ["opencode-go/glm-5.3", "local-inkling/inkling-2-mini", "local-test/inkling-abliterated"]
EN = strings("en")


@pytest.fixture
def env(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "opencode_models", lambda: MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    scratch, desk = tmp_path / "scratch", tmp_path / "Desktop"
    desk.mkdir()
    app = create_app(Settings(data_dir=tmp_path / "data", lang="en", self_update=False,
                              chat_scratch=str(scratch), work_folders=[("Desk", str(desk))]))
    chats = app.state.agent_chats
    chats.command = lambda: [sys.executable, str(FAKE_ACP)]
    containers: list[Path] = []

    def fake_sandbox(folder: Path, cname: str, cfg_json: str) -> list[str]:
        containers.append(folder)
        return [sys.executable, str(FAKE_ACP), "--allow-edit"]

    chats.sandbox_command = fake_sandbox
    with TestClient(app) as client:
        page = client.get("/chat?agent=opencode").text
        headers = {"X-Baton-CSRF": page.split('data-csrf="')[1].split('"')[0]}
        yield {"client": client, "chats": chats, "app": app, "headers": headers,
               "containers": containers, "scratch": scratch}


def _start(env, **body):
    data = {"agent": "opencode", "model": "local-inkling/inkling-2-mini", "effort": "low",
            "folder": "scratch", "mode": "host", **body}
    r = env["client"].post("/api/agents", json=data, headers=env["headers"])
    assert r.status_code == 200, r.text
    return r.json()


def _say(env, cid, text):
    r = env["client"].post(f"/api/agents/{cid}/prompt", json={"text": text}, headers=env["headers"])
    assert r.status_code == 202, r.text
    chat = env["chats"].get(cid)
    deadline = time.time() + 15
    while time.time() < deadline and chat.busy:
        time.sleep(0.02)
    start = max(i for i, e in enumerate(chat.events) if e["type"] == "user")
    return "".join(e.get("text", "") for e in chat.events[start + 1:] if e["type"] == "text")


def _switch(env, cid, mode):
    return env["client"].post(f"/api/agents/{cid}/mode", json={"mode": mode}, headers=env["headers"])


def test_switching_starts_a_new_session_that_gets_the_conversation(env):
    first = _start(env)
    tid = first["thread_id"]
    _say(env, first["id"], "remember the word lighthouse")

    r = _switch(env, first["id"], "full")
    assert r.status_code == 200, r.text
    info = r.json()
    # A new session in the container, on the same thread; the old one is gone.
    assert info["mode"] == "full" and info["isolated"] is True and info["thread_id"] == tid
    assert info["id"] != first["id"] and env["chats"].get(first["id"]) is None
    assert len(env["containers"]) == 1

    # The next message carries what was said before, once.
    reply = _say(env, info["id"], "which word?")
    assert "<earlier-conversation>" in reply and "[Owner]\nremember the word lighthouse" in reply
    assert "inside an isolated Docker container" in reply
    # (The fake repeats the previous message too; this one arrives as typed.)
    assert _say(env, info["id"], "and now?").startswith("turn 2: and now? (previous:")

    # Saved: the line where it changed, the new mode, and the owner's words as he typed them.
    thread = env["app"].state.ctx.chat_history.get_thread(tid)
    assert thread["mode"] == "full"
    assert [(m["meta"], m["content"]) for m in thread["messages"] if m["role"] == "system"] == [("mode", "host full")]
    assert [m["content"] for m in thread["messages"] if m["role"] == "user"] == [
        "remember the word lighthouse", "which word?", "and now?"]

    # And back to "On this computer" (Confirm would be the container since GN-179).
    back = _switch(env, info["id"], "host").json()
    assert back["mode"] == "host" and back["isolated"] is False
    assert "[Owner]\nwhich word?" in _say(env, back["id"], "still there?")


def test_a_switch_is_refused_with_the_same_rules_as_a_start(env, monkeypatch):
    # Not during a turn.
    info = _start(env)
    chat = env["chats"].get(info["id"])
    with chat.cond:
        chat.busy = True
    r = _switch(env, info["id"], "full")
    assert r.status_code == 409 and r.json()["detail"] == EN["ag_settings_busy"]
    with chat.cond:
        chat.busy = False

    # Never an abliterated model, and OpenCode only with local models.
    abl = _start(env, model="local-test/inkling-abliterated")
    assert _switch(env, abl["id"], "full").json()["detail"] == EN["ag_full_abliterated"]
    go = _start(env, model="opencode-go/glm-5.3")
    assert _switch(env, go["id"], "full").json()["detail"] == EN["ag_full_local_only"]

    # Not in a work folder: All permissions would get the whole folder.
    desk = _start(env, folder="folder:desk")
    assert _switch(env, desk["id"], "full").json()["detail"] == EN["ag_full_folder"]

    # Without the container, what is missing, and the conversation goes on as it was.
    env["chats"].sandbox_command = None
    monkeypatch.setattr(agent_chat, "sandbox_setup", lambda agent, image, **_kw: [{"step": "start", "command": ""}])
    r = _switch(env, info["id"], "full")
    assert r.status_code == 403 and r.json()["detail"] == EN["ag_setup_start"]
    assert env["chats"].get(info["id"]) is chat and chat.mode == "host"
    assert not env["containers"]


def test_the_handover_keeps_the_latest_and_leaves_out_the_rest():
    messages = [{"role": "user", "content": f"message {i} " + "x" * 3000} for i in range(30)]
    messages += [{"role": "system", "content": "confirm full", "meta": "mode"},
                 {"role": "assistant", "content": "y" * 9000}]
    text = chat_handover.transcript(messages, "confirm", "full")
    assert text.startswith("<earlier-conversation>") and text.endswith("</earlier-conversation>")
    assert "message 29" in text and "message 1 " not in text and "were left out" in text
    assert "message 0 " in text                            # what he asked for first always goes (HX-92)
    assert "confirm full" not in text                      # Baton's own lines stay out
    assert "characters left out" in text                   # one long answer, cut in the middle
    assert len(text) < chat_handover.MAX_TOTAL_CHARS + 6000
    assert chat_handover.transcript([{"role": "system", "content": "x"}], "confirm", "full") == ""


def test_the_page_offers_the_mode_between_turns():
    js = (Path(__file__).parents[1] / "baton" / "static" / "agents-chat.js").read_text(encoding="utf-8")
    assert '"/mode"' in js and 'm.meta === "mode"' in js
    # The keyboard shortcut never moves a running conversation to another place: a click in the menu
    # does. In a running one it only changes what it asks (HX-62).
    assert "asks.choose(levels[next % levels.length]); return; }\n      if (chat) return;" in js
    assert os.path.exists(Path(__file__).parents[1] / "baton" / "chat_handover.py")
