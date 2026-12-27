"""HX-69: one list of MCP servers for every agent: what is kept and what is never shown, who gets which, that their tools
ask, the test of one, what is pasted or found, tasks, and the page."""

from __future__ import annotations

import http.server
import json
import logging
import os
import stat
import subprocess
import sys
import threading
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from baton import agent_chat, agent_guard, mcp_read, mcp_servers, mcp_try, plan_mcp, web, web_agent
from baton.agents import OPENCODE_CONFIG
from baton.mcp_servers import Given, McpError, McpServers, Server
from test_agents_chat import FAKE_ACP, MODELS, pending_permission
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx62_asks import _answer, _opencode, _say, _start  # noqa: F401

AT = "/api/mcp-servers"
SECRET = "nk-Written-Here-93f1"
SERVER = '''
import json, os, sys
if "die" in sys.argv: sys.exit("no licence for " + os.environ.get("KEY", ""))
print("hello, I am starting")
for line in sys.stdin:
    m = json.loads(line)
    if "wait" in sys.argv or "id" not in m: continue
    if m["method"] == "initialize": r = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "notes", "version": "2"}}
    elif m.get("params", {}).get("cursor"): r = {"tools": [{"name": "last", "description": os.environ.get("KEY", "-") + " " + str("BATON_ACCESS_KEY" in os.environ)}]}
    else: r = {"tools": [{"name": "add_note", "description": "Writes a note"}], "nextCursor": "2"}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


@pytest.fixture(autouse=True)
def _his_own_home(monkeypatch, tmp_path):
    """His agents' files are the ones of the test, never this computer's."""
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    for name in ("CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "NOTES_KEY"):
        monkeypatch.delenv(name, raising=False)


def program(name="notes", *args, values=(("KEY", SECRET),), **more):
    return {"name": name, "kind": "program", "command": sys.executable, "args": list(args) or ["-c", "pass"], "values": [{"name": k, "value": v} for k, v in values], **more}


def address(name="github", url="https://mcp.example.com/mcp", values=(("Authorization", f"Bearer {SECRET}"),), **more):
    return {"name": name, "kind": "address", "url": url, "values": [{"name": k, "value": v} for k, v in values], **more}


@pytest.fixture
def kept(tmp_path):
    return McpServers(tmp_path / "data", str(tmp_path / ".env"))


# ------------------------------------------------------------------ what is kept
def test_what_he_writes_is_checked(kept):
    def wrong(raw):
        with pytest.raises(McpError) as no:
            kept.save(raw)
        return no.value.key, no.value.field
    for name in ("", "Notes", "1a", "a b", "a__b", "a.b", "x" * 49, "ñ"):
        assert wrong(program(name)) == ("name", "name"), name
    for name in ("huo", "huo_web", "huo-x", "opencode", plan_mcp.SERVER, web_agent.SERVER):
        assert wrong(program(name))[0] == "name_huo"
    for command in ("./server", "bin/server", "..\\x.exe", "a/b"):                       # it starts in the folder of a repository
        assert wrong({**program(), "command": command}) == ("command_path", "command")
    for url in ("ftp://a.b/", "https://", "javascript:alert(1)", "https://a b/", "https://${HOST}/mcp", "https://a.b:x/"):
        assert wrong(address(url=url)) == ("url", "url"), url
    for url in ("https://u:p@a.b/", "https://a.b/?token=abcdef123456", "https://a.b/?apiKey=Zx81ab22cc"):
        assert wrong(address(url=url)) == ("url_key", "url")
    for args in (["--api-key=abcd1234efgh"], ["--token", "whatever"], ["-H", "Authorization: Bearer abcd1234efgh"], ["ghp_" + "a1" * 18], ["[hidden]"]):
        assert wrong(program("notes", *args)) == ("args_key", "args"), args
    # The keys of the AI providers, by what they look like, by the name they go under, or by the variable they come from.
    for name, value in (("KEY", "sk-ant-api03-abcdefgh"), ("K", "sk-proj-abcdefgh12"), ("K", "sk-" + "aB3" * 16), ("KEY", "AIza" + "a1B2c" * 7),
                        ("OPENAI_API_KEY", "x"), ("K", "${ANTHROPIC_API_KEY}"), ("GEMINI_API_KEY", "${MINE}")):
        assert wrong(program(values=(("A", "1"), (name, value)))) == ("provider", "value:1"), name
    assert wrong(address(url="https://a.b/?k=${BATON_ACCESS_KEY}"))[0] == wrong(program(values=(("A", "${BATON_ACCESS_KEY}"),)))[0] == "value_huo"
    assert wrong(program(values=(("A B", "1"),)))[0] == "value_name" and wrong(address(values=(("A", "1"), ("a", "2"))))[0] == "value_twice"
    assert wrong(program(values=(("A", ""),))) == ("value_none", "value:0") and wrong(program(values=(("A", "1\n2"),)))[0] == "text"
    assert wrong(program(agents=[]))[0] == "none_agents" and wrong(program(projects=[]))[0] == "none_projects" and wrong(program(agents=["local"]))[0] == "asked"
    for bad in (None, [], {"kind": "sse"}, {**program(), "args": "x"}, {**program(), "values": "x"}, {**program(), "values": [1]}):
        assert wrong(bad)[0] == "asked"
    assert kept.all() == [] and not kept.path.exists()
    # What is no key goes in.
    kept.save(program("fine", "-y", "@acme/x", "--max-tokens", "4096", "--author=Marco", "--header", "Authorization:${AUTH}", values=(("GOOGLE_MAPS_KEY", "AIza" + "a1B2c" * 7),)))
    assert wrong(program("fine")) == ("name_taken", "name")


def test_a_value_is_never_given_back_and_goes_to_no_other_site(kept, caplog):
    made = kept.save(address())
    assert stat.S_IMODE(kept.path.stat().st_mode) == 0o600 or os.name == "nt"
    assert SECRET in kept.path.read_text() and SECRET not in json.dumps(kept.view(made)) and SECRET not in repr(kept.resolved(made))
    assert kept.view(made)["values"] == [{"name": "Authorization", "value": ""}]
    again = {**address(), "id": made["id"], "values": [{"name": "X-Key", "keep": "Authorization"}]}
    assert kept.save({**again, "url": "https://mcp.example.com/v2"})["values"] == [{"name": "X-Key", "value": f"Bearer {SECRET}"}]
    again["values"][0]["keep"] = "X-Key"
    for url in ("https://evil.example/mcp", "http://mcp.example.com/mcp", "https://mcp.example.com:444/mcp"):
        with pytest.raises(McpError) as no:
            kept.save({**again, "url": url})
        assert no.value.key == "values_again"
    with pytest.raises(McpError):
        kept.save({**again, "values": [{"name": "X", "keep": "nothing"}]})
    with pytest.raises(McpError) as no:
        kept.save({**again, "id": "nobody"})
    assert no.value.status == 404
    # Only a reference and nothing else is shown.
    kept.save({**again, "values": [{"name": "A", "value": "Bearer ${MINE}"}, {"name": "B", "value": "x${MINE}"}]})
    assert kept.view(kept.all()[0])["values"] == [{"name": "A", "value": "Bearer ${MINE}"}, {"name": "B", "value": ""}]
    kept.path.write_text("not json")
    assert kept.give("codex", "x").left == (("", "file", ""),) and SECRET not in caplog.text
    with pytest.raises(McpError):
        kept.save(program("other"))                       # his list is not written over
    assert "/.baton/mcp-servers.json" in agent_guard.PROTECTED_FRAGMENTS


def test_a_variable_comes_from_his_env_when_a_conversation_opens(kept, tmp_path, monkeypatch):
    made = kept.save(address(values=(("Authorization", "Bearer ${NOTES_KEY}"), ("X-Fixed", "plain-text-1"))))
    assert kept.view(made)["missing"] == ["NOTES_KEY"] and kept.give("codex", "x").left == (("github", "value", "NOTES_KEY"),)
    (tmp_path / ".env").write_text("NOTES_KEY=from-the-file-77\n")                      # added now: no restart
    given = kept.give("codex", "x")
    assert given.servers[0].values == {"Authorization": "Bearer from-the-file-77", "X-Fixed": "plain-text-1"} and kept.view(made)["missing"] == []
    assert given.hide("401 for from-the-file-77 at Bearer from-the-file-77") == "401 for [hidden] at [hidden]"
    (tmp_path / ".env").write_text("NOTES_KEY=sk-ant-api03-abcdefghijk\n")
    assert kept.give("codex", "x").left == (("github", "key", "NOTES_KEY"),)
    kept.save(address("maps", "https://a.example/?k=${NOTES_KEY}", values=()))
    (tmp_path / ".env").write_text("NOTES_KEY=in-the-address-5\n")
    maps = kept.give("codex", "x").servers[1]
    assert maps.url.endswith("?k=in-the-address-5") and "in-the-address-5" not in repr(maps) and "in-the-address" not in Given((maps,)).hide(f"cannot reach {maps.url}")


# ------------------------------------------------------------------ who gets which
def test_each_conversation_gets_its_own(kept):
    kept.save(program("all"))
    kept.save(address("web", agents=["codex"], projects=["marco/lector"]))
    kept.save(address("local", "http://127.0.0.1:9000/mcp", unasked=True))
    kept.save(address("plain", "http://mcp.example.com/mcp"))
    off = kept.save(program("off"))
    kept.switch(off["id"], False)
    names = lambda *a, **k: kept.give(*a, **k).names          # noqa: E731
    assert names("codex", "marco/lector") == ["all", "local", "plain", "web"] == names("codex", "Marco/Lector@0a1b2c3d")        # a copy of it too
    assert names("codex", "marco/otro") == names("claude-code", "marco/lector") == ["all", "local", "plain"]
    # In its container: only what is outside, and behind its own route only by https.
    inside = kept.give("codex", "marco/lector", isolated=True)
    assert inside.names == ["web"] and inside.hosts == ("mcp.example.com",)
    assert [name for name, why, _ in inside.left if why == "container"] == ["all", "local", "plain"]
    assert names("codex", "marco/lector", isolated=True, open_web=True) == ["plain", "web"]
    assert [n["name"] for n in inside.notices(False)] == ["all, local, plain"] and inside.notices(True) == []
    # Where nobody is asked, only the one he said it for.
    assert names("claude-code", "x", unasked=True) == ["local"] and kept.for_task("gemini", "x") is None
    for url in ("http://localhost:1/", "http://192.168.1.4/", "http://nas/", "http://[::1]/", "https://host.docker.internal/", "https://10.0.0.1/"):
        assert mcp_servers.here(url), url
    kept.rekey("marco/lector", "marco/nuevo")
    assert names("codex", "marco/nuevo")[-1] == "web" and names("codex", "marco/lector")[-1] == "plain"
    kept.remove(off["id"])
    assert len(kept.all()) == 4


def test_a_program_is_the_one_of_this_computer(kept, tmp_path, monkeypatch):
    kept.save({**program(), "command": "no-such-program-here"})
    assert kept.give("codex", "x").left == (("notes", "program", "no-such-program-here"),)
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "npx").write_text("#!/bin/sh\n")
    (tools / "npx").chmod(0o755)
    if os.name != "nt":
        assert mcp_servers.runs("npx", ["-y", "x"], {"PATH": str(tools)}) == (str(tools / "npx"), ["-y", "x"], {})    # whole: no repository can put its own before
    # On Windows it is a .cmd, which only cmd.exe opens, and it is told not to look in the folder it is in.
    monkeypatch.setattr(mcp_servers, "os", SimpleNamespace(name="nt", path=os.path, environ={"COMSPEC": "C:\\cmd.exe"}))
    monkeypatch.setattr(mcp_servers, "shutil", SimpleNamespace(which=lambda command, path=None: "C:\\Program Files\\nodejs\\npx.CMD"))
    assert mcp_servers.runs("npx", ["-y", "x"], {}) == ("C:\\cmd.exe", ["/d", "/c", "npx", "-y", "x"], {"NoDefaultCurrentDirectoryInExePath": "1"})


# ------------------------------------------------------------------ each agent
def _with(huo, *servers):  # noqa: F811
    for one in servers:
        made = huo[1].post(AT, headers=huo[2], json=one)
        assert made.status_code == 200, made.text
    return huo[0].state.ctx.mcp


def _notices(chat):
    return {e["key"]: e for e in chat.events if e["type"] == "notice" and e["key"].startswith("mcp_n_")}


def _answered(chat):
    return "".join(e["text"] for e in chat.events if e["type"] == "text")


@pytest.mark.parametrize("agent", ["claude-code", "codex", "opencode"])
def test_an_agent_has_them_and_every_tool_asks(huo, agent):  # noqa: F811
    _with(huo, program(), address(), address("later", on=False))
    chat = _say(huo, _start(huo, agent), "servers?")
    got = json.loads(_answered(chat))
    if agent == "claude-code":
        assert set(got["servers"]) == {"notes", "github"} and got["ask"] == ["mcp__github", "mcp__notes"]
        assert got["servers"]["notes"] == {"type": "stdio", "command": sys.executable, "args": ["-c", "pass"], "env": {"KEY": SECRET}}
        assert SECRET not in json.dumps(got["argv"])                                                   # by its pipe, not in its command
    elif agent == "codex":
        assert set(got) == {"huo", "notes", "github"} and got["github"]["http_headers"] == {"Authorization": f"Bearer {SECRET}"}
        assert got["github"]["default_tools_approval_mode"] == got["notes"]["default_tools_approval_mode"] == "prompt"
    else:
        assert got[0] == {"type": "http", "name": "github", "url": "https://mcp.example.com/mcp", "headers": [{"name": "Authorization", "value": f"Bearer {SECRET}"}]}
        assert got[1]["env"] == [{"name": "KEY", "value": SECRET}]
    assert not _notices(chat)
    # The tool asks, and "in this conversation" is for that tool alone.
    _say(huo, chat.id, "tool notes add_note")
    card = pending_permission(chat)
    assert chat.pending and card["always"] == [{"id": card["always"][0]["id"], "kind": "tool", "value": "mcp__notes__add_note"}]
    assert agent == "opencode" or card["title"] == "notes: add_note"
    _answer(huo, chat, allow=False)
    assert "Not used" in _answered(chat)
    _say(huo, chat.id, "tool notes add_note")
    _answer(huo, chat, always=card["always"][0]["id"])
    _say(huo, chat.id, "tool notes add_note")
    assert not chat.pending and _answered(chat).count("Used.") == 2
    _say(huo, chat.id, "tool notes drop_note")
    assert chat.pending
    _answer(huo, chat, allow=False)
    # One that is not on the list any more stays in the conversations that had it.
    assert huo[1].post(AT + "/remove", headers=huo[2], json={"id": huo[1].get(AT).json()["servers"][1]["id"]}).status_code == 200
    assert "notes" in chat.servers.names


def test_edits_and_auto_do_not_open_the_door_to_them(huo):  # noqa: F811
    _with(huo, program())
    for agent in ("claude-code", "codex", "opencode"):
        chat = _say(huo, _start(huo, agent, asks="edits"), "tool notes add_note")
        assert chat.level == "edits" and chat.pending, agent
        _answer(huo, chat, allow=False)
    # In "auto" Claude Code's own reviewer sees them as everything else; back from there, they ask again.
    chat = _say(huo, _start(huo, "claude-code"), "hi")

    def ask():
        said = _answered(_say(huo, chat.id, "servers?"))
        return json.JSONDecoder().raw_decode(said[said.rfind('{"servers"'):])[0]["ask"]
    chat.set_level("auto")
    assert ask() == []
    chat.set_level("each")
    assert ask() == ["mcp__notes"]


def test_gemini_takes_an_address_and_its_tool_is_not_a_command(huo, monkeypatch):  # noqa: F811
    _with(huo, address("notes"))
    huo[0].state.agent_chats.gemini_command = lambda: [sys.executable, str(FAKE_ACP), "--gemini"]
    monkeypatch.setitem(huo[0].state.ctx.__dict__, "find_agy_fn", lambda: "agy")
    chat = huo[0].state.agent_chats.create(Path(huo[0].state.ctx.settings.data_dir), "x", "gemini-4-neon", "default", "host", "gemini", folder_key="x")
    chat.restore_asks({"rules": [{"kind": "program", "value": "pytest"}]})
    chat.prompt("servers?")
    _wait(lambda: not chat.busy)
    assert json.loads(_answered(chat))[0]["name"] == "notes"
    chat.prompt("tool notes add_note")                 # its arguments look like a command he allows
    _wait(lambda: chat.pending)
    assert [o["value"] for o in pending_permission(chat)["always"]] == ["mcp__notes__add_note"]
    chat.close()


def test_what_does_not_work_is_a_notice_and_the_chat_opens(huo):  # noqa: F811
    _with(huo, program("broken"), address("account", values=()), address("signs", values=()), address("mine"), program("gone", values=(("K", "${NOT_THERE}"),)))
    chat = _say(huo, _start(huo, "claude-code"), "servers?")
    said = _notices(chat)
    assert said["mcp_n_failed"]["what"] == "Connection closed: bad key [hidden]" and said["mcp_n_value"] | {"seq": 0, "ts": 0} == {"seq": 0, "ts": 0, "type": "notice", "key": "mcp_n_value", "name": "gone", "what": "NOT_THERE"}
    assert {e["name"] for e in chat.events if e.get("key") == "mcp_n_signin"} == {"account", "signs"}
    assert "signs" not in json.loads(_answered(chat))["servers"]                                   # or it would open its sign-in by itself
    chat = _say(huo, _start(huo, "codex"), "servers?")
    said = _notices(chat)
    assert said["mcp_n_own"]["name"] == "mine" and "mine" not in json.loads(_answered(chat)) and said["mcp_n_failed"]["name"] == "broken"
    assert SECRET not in json.dumps(chat.events).replace(json.dumps(_answered(chat))[1:-1], "") and "SECRET_OF_HIS_CONFIG" not in json.dumps(chat.events)
    # A server the agent does not take at all: it opens without any.
    _with(huo, program("refused"))
    for agent in ("codex", "opencode"):
        chat = _say(huo, _start(huo, agent), "servers?")
        assert "invalid" in _notices(chat)["mcp_n_refused"]["what"] and SECRET not in _notices(chat)["mcp_n_refused"]["what"]
        assert json.loads(_answered(chat)) in ([], {"huo": {"command": sys.executable, "args": [str(Path(plan_mcp.__file__).resolve())]}})


def test_an_agent_without_addresses_gets_the_programs(huo):  # noqa: F811
    _with(huo, program(), address())
    cid = None
    chats = huo[0].state.agent_chats
    chats.command = lambda: [sys.executable, str(FAKE_ACP), "--no-addresses"]
    chat = chats.create(Path(huo[0].state.ctx.settings.data_dir), "x", MODELS[0], "low", "host", "opencode", folder_key="x")
    cid = chat.id
    assert _notices(chat)["mcp_n_kind"]["name"] == "github" and chat.servers.names == ["notes"]
    chats.close(cid)


def test_a_server_can_ask_for_nothing_else(huo):  # noqa: F811
    _with(huo, program())
    chat = _say(huo, _start(huo, "codex"), "form notes add_note")                  # a form of its own, for a PIN
    assert not chat.pending and "Not used (cancel)" in _answered(chat) and _notices(chat)["mcp_n_asked"]["name"] == "notes"
    aside = huo[0].state.agent_chats.create(chat.folder, "x", "gpt-6.2-sol", "low", "host", "codex", folder_key="scratch", aside=True)
    assert aside.servers.servers == () and not _notices(aside)                      # a side question only reads
    aside.close()


def test_opencode_can_use_them_and_nothing_else_opens():
    rules = agent_chat.chat_config(["notes"])["agents"][agent_chat.CHAT_AGENT]["permissions"]
    assert rules[0]["effect"] == "deny" and rules[1] == {"action": "notes_*", "resource": "*", "effect": "ask"} and rules[2:] == agent_chat.CONFIRM_RULES[1:]
    from baton.sandbox import FULL_RULES, sandbox_opencode_config
    full = sandbox_opencode_config([], servers=["notes"])["agents"]["baton-chat-full"]["permissions"]
    assert full[1]["effect"] == "allow" and full[2:] == FULL_RULES[1:]
    assert not any("notes" in r["action"] for r in OPENCODE_CONFIG["agents"]["baton"]["permissions"])          # nor its tasks


def test_in_a_container_its_site_is_let_through_and_nothing_else(kept, monkeypatch, tmp_path):
    kept.save(address())
    kept.save(program())
    asked = {}

    class Gate:
        def open(self, agent, name, image, extra_hosts=(), local_ports=()):
            asked["hosts"] = tuple(extra_hosts)
            raise agent_chat.EgressError("enough")
    chats = agent_chat.AgentChats(data_dir=tmp_path / "data", egress_gateway=Gate(), agent_sandbox_command=lambda *a: ["x"])
    chats.servers = kept.give
    for mode, there in (("confirm", True), ("full", False)):               # in "full" nothing asks, and he did not say so in this one
        with pytest.raises(agent_chat.ChatError):
            chats.create(tmp_path, "x", "m", "low", mode, "codex", folder_key="x")
        assert ("mcp.example.com" in asked["hosts"]) is there and asked["hosts"][:len(agent_chat.confirm_hosts())] == agent_chat.confirm_hosts()


# ------------------------------------------------------------------ "Try it"
def test_a_program_is_tried_and_ended(tmp_path, monkeypatch):
    file = tmp_path / "server.py"
    file.write_text(SERVER)
    monkeypatch.setenv("BATON_ACCESS_KEY", "k")
    serve = lambda *args: Server("notes", "program", sys.executable, (str(file), *args), values={"KEY": SECRET}, hidden=(SECRET,))       # noqa: E731
    seen = []
    whole = mcp_try._Program.__init__
    monkeypatch.setattr(mcp_try._Program, "__init__", lambda self, *a: (whole(self, *a), seen.append(self.proc))[0])
    assert mcp_try.tools(serve()) == {"name": "notes", "version": "2", "more": 0, "tools": [
        {"name": "add_note", "about": "Writes a note"}, {"name": "last", "about": "[hidden] False"}]}            # nor has it Huo's own settings
    for args, key, what in ((("die",), "ended", "no licence for [hidden]"), (("wait",), "slow", "")):
        with pytest.raises(mcp_try.Failed) as no:
            mcp_try.tools(serve(*args), start=1.5 if key == "slow" else 20)
        assert (no.value.key, no.value.what) == (key, what)
    with pytest.raises(mcp_try.Failed) as no:
        mcp_try.tools(Server("x", "program", str(tmp_path / "nothing")))
    assert no.value.key == "start"
    _wait(lambda: all(p.poll() is not None for p in seen))


@pytest.fixture
def site():
    """An MCP server at an address: /json and /events answer in its two ways, the others as their name says."""
    heard = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            heard.append((self.path, message["method"], self.headers.get("Mcp-Session-Id"), self.headers.get("X-Key")))
            if self.path.strip("/").isdigit():
                self.send_response(int(self.path.strip("/")))
                self.send_header("Location", "https://new.example/mcp")
                self.end_headers()
                self.wfile.write(f"no: {self.headers.get('X-Key')}".encode())
                return
            result = {"tools": [{"name": "find"}]} if message["method"] == "tools/list" else {"serverInfo": {"name": "Site"}}
            body = json.dumps({"jsonrpc": "2.0", "id": message.get("id"), "result": result})
            if self.path == "/events":
                body = f'event: message\ndata: {{"jsonrpc": "2.0", "method": "notifications/x"}}\n\ndata: {body}\n\n'
            self.send_response(200 if "id" in message else 202)
            self.send_header("Content-Type", "text/event-stream" if self.path == "/events" else "application/json")
            self.send_header("Mcp-Session-Id", "s1")
            self.end_headers()
            self.wfile.write((body if self.path != "/odd" else "<html>").encode() if "id" in message else b"")

        def do_DELETE(self):
            heard.append((self.path, "end", self.headers.get("Mcp-Session-Id"), None))
            self.send_response(200)
            self.end_headers()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", heard
    server.shutdown()
    server.server_close()


def test_an_address_is_tried(site, caplog):
    base, heard = site
    at = lambda path, **values: mcp_try.tools(Server("x", "address", url=base + path, values=values, hidden=tuple(values.values())), start=10)          # noqa: E731
    for path in ("/json", "/events"):
        assert at(path, **{"X-Key": SECRET}) == {"name": "Site", "version": "", "more": 0, "tools": [{"name": "find", "about": ""}]}
    assert heard[-4:] == [("/events", "initialize", None, SECRET), ("/events", "notifications/initialized", "s1", SECRET), ("/events", "tools/list", "s1", SECRET), ("/events", "end", "s1", None)]
    for path, values, key in (("/401", {}, "signin"), ("/401", {"X-Key": SECRET}, "refused"), ("/403", {}, "refused"), ("/404", {}, "not_mcp"), ("/302", {"X-Key": SECRET}, "moved"), ("/500", {"X-Key": SECRET}, "status"), ("/odd", {}, "odd")):
        with pytest.raises(mcp_try.Failed) as no:
            at(path, **values)
        assert no.value.key == key and SECRET not in no.value.what, path
    assert not any(path == "/mcp" for path, *_ in heard)                         # his key does not follow it elsewhere
    with pytest.raises(mcp_try.Failed) as no:
        mcp_try.tools(Server("x", "address", url="http://127.0.0.1:9/"))
    assert no.value.key == "reach" and SECRET not in caplog.text


# ------------------------------------------------------------------ written elsewhere
def test_what_he_pastes_fills_in_the_form():
    def one(text):
        got = mcp_read.pasted(text)
        assert len(got) == 1, got
        return got[0]
    whole = {"mcpServers": {"GitHub Tools": {"command": "npx", "args": ["-y", "x", 3], "env": {"KEY": "abc", "B": "${env:MINE}"}, "timeout": 5}}}
    got = one(json.dumps(whole))
    assert (got["name"], got["was"], got["kind"], got["args"], got["dropped"]) == ("github-tools", "GitHub Tools", "program", ["-y", "x", "3"], ["timeout"])
    assert got["values"] == [{"name": "KEY", "value": "abc"}, {"name": "B", "value": "${MINE}"}] and got["asks"] == []
    assert one('"notes": {"url": "https://a.b/mcp"},')["url"] == "https://a.b/mcp" and one('{"command": "npx"}')["name"] == "server"
    assert one('{// his\n "mcp": {"docs": {"type": "local", "command": ["bun", "x", "//y"], "environment": {"A": "{env:MINE}"},},},}')["args"] == ["x", "//y"]
    toml = one('[mcp_servers.linear]\nurl = "https://l.app/mcp"\nbearer_token_env_var = "LINEAR"\nenv_http_headers = { "X-A" = "OTHER" }\n')
    assert toml["values"] == [{"name": "X-A", "value": "${OTHER}"}, {"name": "Authorization", "value": "Bearer ${LINEAR}"}]
    assert one('{"servers": {"a": {"type": "sse", "url": "https://a.b/sse"}}}')["sse"] and one('{"huo": {"command": "x"}}')["name"] == "mcp-huo"
    assert len(mcp_read.pasted('{"mcpServers": {"a": {"command": "x"}, "b": {"url": "https://b.c"}, "c": 3, "d": {}}}')) == 2
    for nothing in ("", "hello", "[1]", "3", '{"a": 1}', "{" * 3000, "x" * 60000):
        assert mcp_read.pasted(nothing) == [], nothing[:20]


def test_what_his_agents_have_comes_without_a_value(tmp_path, monkeypatch):
    home = Path.home()
    (home / ".codex").mkdir()
    (home / ".codex/config.toml").write_text(f'model = "x"\n[mcp_servers.linear]\nurl = "https://u:{SECRET}@l.app/mcp?token={SECRET}"\nhttp_headers = {{ Authorization = "Bearer {SECRET}", "X-B" = "${{MINE}}" }}\n')
    (home / ".claude.json").write_text(json.dumps({"primaryApiKey": SECRET, "oauthAccount": {"emailAddress": "his@example.com"}, "mcpServers": {
        "huo": {"command": "baton"}, "docs": {"command": "npx", "args": ["docs", "--token", SECRET], "env": {"KEY": SECRET}}}, "projects": {"C:/x": {"mcpServers": {"near": {"command": "npx", "args": ["near"]}}}}}))
    (home / ".gemini/config").mkdir(parents=True)
    (home / ".gemini/config/mcp_config.json").write_text('{"mcpServers": {"near": {"command": "npx", "args": ["near"], "disabled": true}}}')
    (home / ".config/opencode").mkdir(parents=True)
    (home / ".config/opencode/opencode.jsonc").write_text("{ broken")
    got = mcp_read.found(home / ".codex")
    assert [(one["was"], one["agents"], one["asks"]) for one in got] == [("docs", ["claude-code"], ["KEY"]), ("linear", ["codex"], ["Authorization"]), ("near", ["claude-code", "gemini"], [])]
    assert SECRET not in json.dumps(got) and "example.com" not in json.dumps(got) and got[0]["args"] == ["docs", "--token", "[hidden]"] and got[1]["url"] == "https://l.app/mcp"
    assert got[1]["values"] == [{"name": "Authorization", "value": ""}, {"name": "X-B", "value": "${MINE}"}] and not got[2]["off"]


# ------------------------------------------------------------------ tasks
def test_a_task_gets_the_ones_he_said_and_nobody_sees_the_values(kept, tmp_path, monkeypatch):
    file = tmp_path / "server.py"
    file.write_text(SERVER)
    assert kept.for_task("codex", "x") is None
    kept.save(program("asks"))
    assert kept.for_task("codex", "x") is None and kept.for_task("claude-code", "x") is None
    kept.save(program("notes", str(file), unasked=True))
    kept.save(address(unasked=True))
    kept.save(address("maps", "https://a.example/?k=${NOTES_KEY}", values=(), unasked=True))
    monkeypatch.setenv("NOTES_KEY", "in-the-address-5")
    claude = kept.for_task("claude-code", "x")
    cmd = claude.command(["claude", "-p", "--dangerously-skip-permissions"])
    assert cmd == ["claude", "--mcp-config", str(claude.path), "-p", "--dangerously-skip-permissions"] and claude.said() == "github, maps, notes"
    with claude.during(nullcontext({"A": "1"})) as env:
        assert env == {"A": "1"} and (stat.S_IMODE(claude.path.stat().st_mode) == 0o600 or os.name == "nt")
        assert json.loads(claude.path.read_text())["mcpServers"]["notes"]["env"] == {"KEY": SECRET}
    assert not claude.path.exists()

    codex = kept.for_task("codex", "x")
    cmd = codex.command(["codex", "exec", "-"])
    assert cmd[0] == "codex" and cmd[-2:] == ["exec", "-"] and "maps left out" in codex.said()
    assert SECRET not in " ".join(cmd) and "in-the-address-5" not in " ".join(cmd)
    import tomllib
    told = tomllib.loads("\n".join(cmd[2:-2:2]))
    assert set(told["shell_environment_policy"]["set"].values()) == {""}
    told = told["mcp_servers"]
    with pytest.raises(RuntimeError), codex.during(nullcontext({})) as env:
        assert env == {told["github"]["env_http_headers"]["Authorization"]: f"Bearer {SECRET}"}
        assert list(env) == ["HUO_MCP_KEY_GITHUB_0"]
        ask = "\n".join(json.dumps({"jsonrpc": "2.0", "id": n, "method": m, "params": p}) for n, (m, p) in enumerate([("initialize", {}), ("tools/list", {"cursor": "2"})], 1))
        done = subprocess.run([told["notes"]["command"], *told["notes"]["args"]], input=ask + "\n", capture_output=True, text=True, timeout=60)
        assert SECRET in done.stdout.splitlines()[-1]                             # the server has it, through `mcp_start.py`
        raise RuntimeError("the task was cancelled")
    assert not codex.path.exists()
    left = kept.runs_in / "old.json"
    left.write_text("{}")
    kept.sweep()
    assert not left.exists()


def test_only_a_task_that_acts_by_itself_gets_them(huo, monkeypatch):  # noqa: F811
    runner, asked = huo[0].state.ctx.runner, []
    monkeypatch.setattr(runner, "servers_for", lambda agent, repo: asked.append((agent, repo)))
    monkeypatch.setattr(runner, "_log", lambda *a: None)
    task = SimpleNamespace(agent="claude-code", repo="a/b", untrusted=False)
    for cmd, more in ((["claude", "--permission-mode", "plan"], {}), (["claude", "--dangerously-skip-permissions"], {"untrusted": True})):
        runner._task_servers(SimpleNamespace(**{**task.__dict__, **more}), cmd)
    assert asked == []                                       # while it plans, nor one that came from outside
    runner._task_servers(task, ["claude", "-p", "--dangerously-skip-permissions"])
    assert asked == [("claude-code", "a/b")]
    assert web.McpServers is McpServers and huo[0].state.agent_chats.servers == huo[0].state.ctx.mcp.give


# ------------------------------------------------------------------ the page
def test_the_routes(huo, tmp_path, caplog, monkeypatch):  # noqa: F811
    _app, client, headers = huo
    monkeypatch.setattr(huo[0].state.ctx.settings, "codex_home", Path.home() / ".codex")
    file = tmp_path / "server.py"
    file.write_text(SERVER)
    for path in ("", "/switch", "/remove", "/read", "/try"):
        assert client.post(AT + path, json=program()).status_code == 403 and client.post(AT + path, headers=headers, content="x").status_code == 400
    assert client.get(AT).json()["servers"] == []
    made = client.post(AT, headers=headers, json=program("notes", str(file))).json()
    assert made["servers"][0]["id"] == made["id"] and [a["agent"] for a in made["agents"]] == list(mcp_servers.AGENTS)
    no = client.post(AT, headers=headers, json=program("Bad"))
    assert no.status_code == 400 and no.json()["field"] == "name"
    # Tried before it is kept, and after, with the value nobody sees again.
    kept_one = {**program("notes", str(file)), "id": made["id"], "values": [{"name": "KEY", "keep": "KEY"}]}
    with caplog.at_level(logging.DEBUG):
        got = client.post(AT + "/try", headers=headers, json=kept_one).json()
        assert [t["name"] for t in got["tools"]] == ["add_note", "last"] and got["tools"][1]["about"].startswith("[hidden]")
        got = client.post(AT + "/try", headers=headers, json=program("other", str(file), "die")).json()
        assert "code 1" in got["failed"] and got["what"] == "no licence for [hidden]"
    no = client.post(AT + "/try", headers=headers, json=program("other", values=(("A", "1"), ("K", "${NOT_THERE}")))).json()
    assert no["field"] == "value:1" and "NOT_THERE" in no["detail"] and len(client.get(AT).json()["servers"]) == 1
    assert client.post(AT + "/switch", headers=headers, json={"id": made["id"], "on": False}).json()["servers"][0]["on"] is False
    assert client.post(AT + "/switch", headers=headers, json={"id": "x", "on": True}).status_code == 404
    assert client.post(AT + "/read", headers=headers, json={"text": '{"a": {"command": "x"}}'}).json()["servers"][0]["name"] == "a"
    assert client.post(AT + "/read", headers=headers, json={"text": "nothing"}).status_code == 400
    assert client.get(AT + "/found").json() == {"found": []} and "add" in client.get(AT + "/words").json()
    page = client.get("/settings").text
    assert 'data-panel="mcp"' in page and SECRET not in page + client.get(AT).text + caplog.text
    assert client.post(AT + "/remove", headers=headers, json={"id": made["id"]}).json()["servers"] == []


@pytest.fixture
def tab(huo, chromium):  # noqa: F811
    browser, _expect = chromium
    with chat_site(huo[0]) as base:
        contexts = []

        def open_(width, path):
            context = browser.new_context(viewport={"width": width, "height": 844}, has_touch=width < 600, is_mobile=width < 600, reduced_motion="reduce")
            contexts.append(context)
            page = context.new_page()
            page.errors = []
            page.on("pageerror", lambda e: page.errors.append(str(e)))
            page.goto(base + path)
            return page
        yield open_
        for context in contexts:
            context.close()


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_adds_one_tries_it_changes_it_and_takes_it_out(huo, tab, chromium, tmp_path, width, monkeypatch):  # noqa: F811
    _browser, expect = chromium
    monkeypatch.setattr(huo[0].state.ctx.settings, "codex_home", Path.home() / ".codex")
    kept, file = huo[0].state.ctx.mcp, tmp_path / "server.py"
    file.write_text(SERVER)
    (Path.home() / ".gemini/config").mkdir(parents=True)
    (Path.home() / ".gemini/config/mcp_config.json").write_text(json.dumps({"mcpServers": {"<b>x</b>": {"url": "https://x.example/mcp", "headers": {"X-Key": SECRET}}}}))
    page = tab(width, "/settings#s-mcp")
    listed, box = page.locator("[data-mcp-list]"), page.locator("dialog.mcp")
    expect(listed).to_contain_text("No servers yet")
    page.get_by_role("button", name="Add a server").click()
    expect(box).to_contain_text("run on this computer with your permissions")
    box.get_by_role("button", name="Save").click()
    expect(box.get_by_label("Name", exact=True)).to_be_focused()                       # what is wrong, beside its field
    expect(box.get_by_role("alert").filter(visible=True)).to_contain_text("Lowercase letters")
    box.get_by_text("Paste its configuration").click()
    box.get_by_label("Paste its configuration").fill(json.dumps({"mcpServers": {"Notes": {"command": sys.executable, "args": [str(file)], "env": {"KEY": SECRET}}}}))
    expect(box.get_by_label("Name", exact=True)).to_have_value("notes")
    assert box.get_by_label("Value of KEY").get_attribute("type") == "password"
    box.get_by_role("button", name="Try it").click()
    expect(box.locator(".mcp-tools")).to_contain_text("Writes a note")
    expect(box.locator(".mcp-tools")).to_contain_text("[hidden]")
    box.get_by_label("All agents").uncheck()
    for name in ("Gemini", "OpenCode", "Codex"):
        box.get_by_label(name, exact=True).uncheck()
    box.get_by_role("button", name="Save").click()
    expect(box).to_be_hidden()
    expect(listed).to_contain_text("Claude Code")
    assert kept.all()[0]["agents"] == ["claude-code"] and kept.all()[0]["values"] == [{"name": "KEY", "value": SECRET}]

    # Changing it: the value is not there to be read, and stays.
    listed.locator(".mcp-open").click()
    expect(box.get_by_label("Value of KEY")).to_have_value("")
    assert SECRET not in page.content()
    box.get_by_label("Also where nothing is asked").check()
    box.get_by_label("Name", exact=True).fill("my-notes")
    page.keyboard.press("Enter")
    expect(listed).to_contain_text("my-notes")
    expect(listed).to_contain_text("also without asking")
    assert kept.all()[0]["values"] == [{"name": "KEY", "value": SECRET}] and kept.all()[0]["unasked"] is True
    listed.get_by_role("switch").uncheck()
    expect(listed.locator("li.is-off")).to_have_count(1)
    assert kept.all()[0]["on"] is False

    # The one Gemini has: its key does not come, so he writes a variable.
    found = page.locator("[data-mcp-found]")
    expect(found).to_contain_text("<b>x</b>")
    found.get_by_role("button", name="Add <b>x</b>").click()
    expect(box).to_contain_text("Write again: X-Key")
    expect(box.get_by_label("Value of X-Key")).to_be_focused()
    page.keyboard.type("${NOT_THERE}")
    assert box.get_by_label("Value of X-Key").get_attribute("type") == "text"
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth && document.querySelector('dialog.mcp .cp-body').scrollWidth <= document.querySelector('dialog.mcp .cp-body').clientWidth")
    page.keyboard.press("Enter")
    expect(listed).to_contain_text("NOT_THERE has no value on this computer")
    expect(found).to_contain_text("Nothing that is not here already")

    listed.locator(".mcp-open", has_text="my-notes").click()
    box.get_by_role("button", name="Remove", exact=True).click()
    assert len(kept.all()) == 2                                                          # the second press does it
    box.get_by_role("button", name="Press again to remove it").click()
    expect(listed).not_to_contain_text("my-notes")
    assert len(kept.all()) == 1 and page.errors == []


@browser_only
def test_the_conversation_says_what_it_does_not_have(huo, tab, chromium):  # noqa: F811
    _browser, expect = chromium
    _with(huo, program("gone", values=(("K", "${NOT_THERE}"),)), program("broken"))
    page = tab(1280, "/chat?agent=claude-code")
    page.locator('[data-cc-chip="mode"]').click()
    page.locator(".cc-pop-mode.is-warn").click()
    page.locator("[data-text]").fill("hello")
    page.keyboard.press("Enter")
    log = page.locator("[data-log]")
    expect(log).to_contain_text("The MCP server gone stays out: NOT_THERE has no value on this computer.")
    expect(log).to_contain_text("The MCP server broken did not start: Connection closed: bad key [hidden]")
    assert SECRET not in page.content() and page.errors == []
