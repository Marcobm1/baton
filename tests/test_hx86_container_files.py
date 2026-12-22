"""HX-86: what he attaches reaches an agent that runs in its container."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

from baton import agent_chat, sandbox
from baton.chat_documents import own_upload, seen_path
from test_agents_phase2 import FAKE_CLAUDE, _wait
from test_gn178_confirm_container import CLAUDE, env  # noqa: F401
from test_hx60_writing import PNG


def _mounts(argv):
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--mount" and "/uploads" in argv[i + 1]]


def test_only_the_folders_of_this_conversation_and_only_to_read(tmp_path):
    one, two = tmp_path / "chat-uploads" / "aaa", tmp_path / "chat-uploads" / "bbb"
    odd = tmp_path / "a,dst=" / "ccc"          # a comma would be another option of the mount
    for argv in (
        sandbox.sandbox_agent_docker_command("claude-code", tmp_path, "img", ["claude"], container_name="c", uploads=[one, two, odd]),
        sandbox.sandbox_docker_command(tmp_path, "img", "{}", container_name="c", uploads=[one, two, odd]),
    ):
        assert _mounts(argv) == [f"type=bind,src={os.path.realpath(p)},dst=/uploads/{p.name},readonly" for p in (one, two)]
    assert _mounts(sandbox.sandbox_agent_docker_command("codex", tmp_path, "img", ["codex"], container_name="c")) == []


def test_each_side_names_the_file_in_its_own_way(tmp_path):
    for folder in ("mine", "before", "other"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.png").write_text("x")
    here = SimpleNamespace(upload_dir=tmp_path / "mine")
    inside = SimpleNamespace(upload_dir=tmp_path / "mine", uploads_seen=frozenset({"mine", "before"}))
    file = tmp_path / "mine" / "a.png"
    assert seen_path(here, file) == str(file) and own_upload(here, str(file))
    assert seen_path(inside, file) == "/uploads/mine/a.png"
    assert own_upload(inside, "/uploads/mine/a.png") and own_upload(inside, "/uploads/before/a.png")
    for no in (str(file), "/uploads/other/a.png", "/uploads/mine/../other/a.png", "/uploads/mine/..", "/uploads/mine/", "uploads/mine/a.png", "/uploads/mine/b.png", None):
        assert not own_upload(inside, no), no


def test_a_picture_reaches_the_container_and_so_do_the_earlier_ones(env, monkeypatch):  # noqa: F811
    env["ready"]()
    chats, given = env["chats"], []

    def wrap(agent, folder, chat_id, inner, *, egress=False, uploads=(), hosts=()):
        given.append([p.name for p in uploads])
        assert all(p.is_dir() for p in uploads)            # Docker would not start without them
        return [sys.executable, str(FAKE_CLAUDE), *inner[1:]], f"baton-sandbox-{chat_id}", "/workspace", None

    monkeypatch.setattr(chats, "_wrap_agent_sandbox", wrap)
    monkeypatch.setattr(agent_chat, "stop_container", lambda name: None)
    monkeypatch.setattr("baton.chat_claude.stop_container", lambda name: None, raising=False)
    made = env["start"](CLAUDE).json()
    chat = chats.get(made["id"])
    assert given == [[made["id"]]]
    sent = env["client"].post(f"/api/agents/{made['id']}/prompt", headers=env["headers"], json={"text": "look", "images": [PNG]})
    assert sent.status_code == 202, sent.text
    said = next(e for e in chat.events if e["type"] == "user")["text"]
    assert f"[Attached image: /uploads/{made['id']}/" in said and str(env["data"]) not in said
    _wait(lambda: not chat.busy)
    # Its agent starts again: a folder of its own, and the one that has the picture.
    env["client"].post(f"/api/agents/{made['id']}/close", headers=env["headers"])
    again = env["start"](CLAUDE, thread_id=chat._thread_id).json()
    assert given[-1] == [again["id"], made["id"]]
    env["client"].post(f"/api/agents/{again['id']}/close", headers=env["headers"])
    left = {p.name for p in (env["data"] / "chat-uploads").iterdir()}
    assert made["id"] in left and again["id"] not in left  # the empty one goes

    # On this computer nothing changes.
    host = env["start"](CLAUDE, mode="host").json()
    env["client"].post(f"/api/agents/{host['id']}/prompt", headers=env["headers"], json={"text": "look", "images": [PNG]})
    said = next(e for e in chats.get(host["id"]).events if e["type"] == "user")["text"]
    assert str(env["data"]) in said
