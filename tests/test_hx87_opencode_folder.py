"""HX-87: OpenCode opens in a folder without the plugins, servers and permissions the folder has for it, and with its instructions."""

from __future__ import annotations

import os

import pytest

from baton import chat_given, delegate
from baton.agent_chat import chat_env
from baton.agents import OPENCODE_ENV
from baton.sandbox import sandbox_docker_command, sandbox_policy_docker_command
from test_hx06_context import context, env, said, start  # noqa: F401

FLAG = "OPENCODE_DISABLE_PROJECT_CONFIG=1"


def test_every_way_of_starting_it_leaves_them_out(tmp_path, monkeypatch):
    assert OPENCODE_ENV.items() <= chat_env("opencode").items() and not OPENCODE_ENV.keys() & chat_env("gemini").keys()
    assert FLAG in sandbox_docker_command(tmp_path, "image", "{}", container_name="c")
    assert FLAG in sandbox_policy_docker_command("opencode", tmp_path, ["opencode"], container_name="c", image="image", opencode_config_json="{}")
    seen = {}
    monkeypatch.setattr(delegate, "find_opencode", lambda: "opencode")
    monkeypatch.setattr(delegate.subprocess, "run", lambda *a, **how: seen.update(how["env"]) or pytest.skip("started"))
    monkeypatch.setattr(delegate, "cli_ranking", lambda: type("R", (), {"start": lambda *a: 1, "finish": lambda *a, **k: None})())
    try:
        delegate.run("m/x", "hi", cwd=tmp_path, check_model=False)
    except pytest.skip.Exception:
        pass
    assert OPENCODE_ENV.items() <= seen.items()


def test_what_it_is_told_of_the_folder(tmp_path):
    piece = lambda agent="opencode": chat_given.folder_piece(tmp_path, agent)  # noqa: E731
    assert piece() is None
    (tmp_path / "CLAUDE.md").write_text("Claude's\n", encoding="utf-8")
    assert piece().where == "CLAUDE.md" and "\n\nClaude's\n\n" in piece().text and piece().on
    (tmp_path / "AGENTS.md").write_text("  \n", encoding="utf-8")
    assert piece().where == "CLAUDE.md"                                  # an empty one says nothing
    (tmp_path / "AGENTS.md").write_bytes(b"Tests first \xff\n" + b"x" * 50_000)
    long = piece()
    assert long.where == "AGENTS.md" and "read the rest in AGENTS.md" in long.text and len(long.text) < chat_given.MAX_FOLDER + 400
    assert piece("claude-code") is None and piece("codex") is None       # they read it themselves
    out = tmp_path / "out"
    out.mkdir()
    (tmp_path / "secret").write_text("KEY", encoding="utf-8")
    os.symlink(tmp_path / "secret", out / "AGENTS.md")
    assert chat_given.folder_piece(out, "opencode") is None              # a link to somewhere else is not the folder's


def test_it_goes_once_with_his_first_message_and_the_tab_shows_it(env):  # noqa: F811
    (env["desktop"] / "AGENTS.md").write_text("Always run the tests.\n", encoding="utf-8")
    seen = context(env)
    [piece] = [p for p in seen["pieces"] if p["id"] == "folder"]
    assert seen["files"] == [] and piece["where"] == "AGENTS.md" and "Always run the tests." in piece["text"]
    chat = start(env)
    first = said(env, chat, text="hola")
    assert first.count("Always run the tests.") == 1 and first.index("Always run") < first.index("hola")
    assert "Always run the tests." not in said(env, chat, text="y ahora")
    live = env["app"].state.agent_chats.get(chat["id"])
    kept = env["app"].state.ctx.chat_history.get_thread(live._thread_id)["messages"]
    assert [m["content"] for m in kept if m["role"] == "user"] == ["hola", "y ahora"]      # what he sees is his message
