"""What a conversation with Claude Code takes from his own settings and from its folder (baton/claude_own.py)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from baton import chat_claude, claude_own
from baton.agent_chat import AcpError
from baton.chat_claude import ClaudeChat, claude_chat_command
from baton.chat_settings import SettingsError
from baton.sandbox import sandbox_agent_docker_command
from test_agents_phase2 import FAKE_CLAUDE

RULES = ["Bash(git push origin main)", "WebSearch", "Read(~/notes/**)", "Read", 7, ""]


@pytest.fixture
def his(tmp_path, monkeypatch):
    home = tmp_path / "his"
    home.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    (home / "settings.json").write_text(json.dumps({"permissions": {"allow": RULES, "deny": ["Bash(rm *)"]}, "env": {"KEY": "x"}}), encoding="utf-8")
    return home


@pytest.fixture
def opened(tmp_path, monkeypatch):
    """(open(mode), what was asked of the program)."""
    asked: list[tuple[str, dict]] = []
    real = chat_claude._ClaudeProcess.control_request
    def heard(self, subtype, fields=None, *a, **k):
        asked.append((subtype, fields or {}))
        return real(self, subtype, fields, *a, **k)
    monkeypatch.setattr(chat_claude._ClaudeProcess, "control_request", heard)
    chats = []
    def start(mode="host", *flags):
        chat = ClaudeChat(id="c", folder=tmp_path, folder_label="x", model="", effort="default", mode=mode, isolated=mode != "host")
        chats.append(chat)
        chat.start([sys.executable, str(FAKE_CLAUDE), *flags], dict(os.environ))
        return chat
    yield start, asked
    for chat in chats:
        chat.close()


def rules(asked) -> list[list[str]]:
    return [f["settings"]["permissions"]["ask"] for sub, f in asked if sub == "apply_flag_settings" and "permissions" in f["settings"]]


def after(cmd: list[str], flag: str) -> str:
    assert cmd.count(flag) == 1
    return cmd[cmd.index(flag) + 1]


def test_the_folder_gives_instructions_and_never_settings(tmp_path):
    for mode in ("host", "confirm", "full"):
        cmd = claude_chat_command("opus", "high", "s1", binary="claude", mode=mode, isolated=mode != "host")
        # "project" and "local" are the folder's: its hooks, its key helper, its address for the requests.
        assert after(cmd, "--setting-sources") == ("user" if mode == "host" else "") and after(cmd, "--add-dir") == "."
        assert cmd[cmd.index("--add-dir") + 2].startswith("--")        # it takes every word up to the next option
    docker = sandbox_agent_docker_command("claude-code", tmp_path, "image", ["claude"], container_name="c")
    assert f"{next(iter(claude_own.ENV))}=1" in docker


def test_what_his_settings_allow(his, monkeypatch, caplog):
    assert claude_own.allowed() == ["Bash(git push origin main)", "WebSearch"]                # each file of the folder is not asked for
    for text in ("{", "[]", '{"permissions": []}', '{"permissions": {"allow": "Bash"}}', "{}"):
        (his / "settings.json").write_text(text, encoding="utf-8")
        assert claude_own.allowed() == [], text
    (his / "settings.json").unlink()
    caplog.clear()
    assert claude_own.allowed() == [] and not caplog.records


def test_ask_me_everything_means_what_they_allow_too(his, opened):
    start, asked = opened
    chat = start()
    assert rules(asked) == [["Bash(git push origin main)", "WebSearch"]]
    assert [sub for sub, _ in asked][:2] == ["initialize", "apply_flag_settings"]              # before any message
    chat.set_level("edits")
    assert len(rules(asked)) == 1                                                             # that one is only Huo's
    chat.set_level("auto")
    assert rules(asked)[1:] == [[]]                                                           # the reviewer goes with his settings
    chat.set_level("each")
    assert rules(asked)[2:] == [["Bash(git push origin main)", "WebSearch"]]


def test_his_settings_say_nothing_in_a_container_or_when_there_are_none(his, opened):
    start, asked = opened
    start("confirm")
    (his / "settings.json").unlink()
    start().set_level("auto")
    assert rules(asked) == []


def test_one_that_does_not_take_them_does_not_open(his, opened, monkeypatch):
    start, _asked = opened
    real = chat_claude._ClaudeProcess.control_request
    def refuses(self, subtype, fields=None, *a, **k):
        if subtype == "apply_flag_settings":
            raise AcpError("unknown request")
        return real(self, subtype, fields, *a, **k)
    monkeypatch.setattr(chat_claude._ClaudeProcess, "control_request", refuses)
    with pytest.raises(AcpError):
        start()
    monkeypatch.setattr(claude_own, "allowed", lambda: [])
    chat = start()
    chat._his_allowed = ["WebSearch"]
    with pytest.raises(SettingsError):
        chat.set_level("auto")
    assert chat.level == "each"


def test_the_context_tab_names_what_it_really_reads(tmp_path):
    from baton.chat_given import own_files
    for name in ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md"):
        Path(tmp_path / name).write_text("x", encoding="utf-8")
    assert own_files(tmp_path, "claude-code") == ["CLAUDE.md"] and own_files(tmp_path, "codex") == ["AGENTS.md"]
