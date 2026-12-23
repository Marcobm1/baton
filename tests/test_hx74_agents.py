"""HX-74: the version of each agent and its update, on or off, its models, and what comes first.

No real CLI runs and no registry is asked: the programs are small Python scripts of the test and
npm's answers come from a transport of the test."""

from __future__ import annotations

import os
import sys
import time
from types import SimpleNamespace

import httpx
import pytest

from baton import agent_prefs, agent_updates, next_step, runner, task_defaults, task_models, web
from baton.agent_updates import AgentUpdates, Plan, UpdateRefused
from baton.chat_claude import ClaudeChat
from baton.chat_codex import CodexChat
from baton.chat_settings import SettingsError
from baton.routes import agent_tools
from baton.task_store import Task
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401

FETCH = agent_updates.fetch_latest      # conftest puts an empty answer in its place
CSRF = "x-baton-csrf"
SECRET = "sk-ant-api03-" + "a" * 60


# ------------------------------------------------------------------ versions

def test_a_version_is_read_and_compared_as_a_version():
    for said, version in (("2.1.355 (Claude Code)", "2.1.355"), ("codex-cli 0.171.0", "0.171.0"), ("\x1b[1mv2.4.1\x1b[0m\n", "2.4.1"),
                          ("agy 1.2.3-rc.1", "1.2.3-rc.1"), ("command not found", ""), ("", "")):
        assert agent_updates.version_in(said) == version
    newer = agent_updates.newer
    assert newer("2.1.355", "2.1.330") and newer("0.10.0", "0.9.9") and newer("2.0.0", "2.0.0-rc.1") and newer("2.0.0-rc.10", "2.0.0-rc.9")
    # What npm has under the old name of OpenCode is older than what is here: nothing is said.
    assert not newer("1.19.6", "2.4.1") and not newer("2.4.1", "2.4.1") and not newer("", "1.0.0") and not newer("9.9.9", "")
    assert agent_updates.package_of("opencode", "2.4.1") == "@opencode/cli" and agent_updates.package_of("opencode", "1.19.6") == "opencode-ai"
    assert agent_updates.package_of("gemini", "1.0.0") == ""


def test_the_last_version_is_asked_without_anything_of_his(monkeypatch):
    asked, answer = [], {"now": httpx.Response(200, json={"version": "2.1.355"})}

    def reply(request):
        asked.append(request)
        if isinstance(answer["now"], Exception):
            raise answer["now"]
        return answer["now"]
    real = httpx.Client
    monkeypatch.setattr(agent_updates.httpx, "Client", lambda **kw: real(**kw, transport=httpx.MockTransport(reply)))
    assert FETCH("@anthropic-ai/claude-code") == "2.1.355"
    one = asked[0]
    assert str(one.url) == "https://registry.npmjs.org/@anthropic-ai/claude-code/latest" and one.headers["user-agent"] == "Huo"
    assert not {"authorization", "cookie"} & set(one.headers) and one.extensions["timeout"]["read"] <= 5
    for bad in (httpx.Response(302, headers={"location": "https://elsewhere.example/"}), httpx.Response(500), httpx.Response(200, text="<html>"),
                httpx.Response(200, json={"version": "1.0.0; rm -rf"}), httpx.Response(200, json=[]), httpx.ReadTimeout("slow")):
        answer["now"] = bad
        assert FETCH("@openai/codex") == ""
    assert len(asked) == 7                      # none was followed elsewhere


# ------------------------------------------------------------- how it is updated

def _npm_global(root, package, word, exe):
    """A global npm folder as it is on Windows."""
    folder = root / "node_modules" / package
    for file in (root / f"{word}.cmd", folder / "package.json", root / "node_modules" / exe):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("{}", encoding="utf-8")
    return str(root / "node_modules" / exe)


def test_each_order_follows_how_it_was_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_updates, "_npm", lambda windows: ["node", "npm-cli.js"])
    plan = lambda agent, exe, version="": agent_updates.plan(agent, exe, version, windows=True)  # noqa: E731
    home = "C:/Users/x"
    claude = plan("claude-code", home + "/.local/bin/claude.exe")
    assert claude.argv == (home + "/.local/bin/claude.exe", "update") and claude.shown == "claude update" and not claude.replaces
    codex = _npm_global(tmp_path / "npm", "@openai/codex", "codex", "@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x/bin/codex.exe")
    by_npm = plan("codex", codex, "0.171.0")
    assert by_npm.how == "npm" and by_npm.argv[:4] == ("node", "npm-cli.js", "install", "-g") and by_npm.argv[-1] == "@openai/codex@latest"
    assert by_npm.argv[by_npm.argv.index("--prefix") + 1] == str(tmp_path / "npm") and by_npm.replaces == str(tmp_path / "npm/node_modules/@openai/codex")
    assert by_npm.shown == "npm install -g @openai/codex@latest"
    alone = plan("codex", home + "/.codex/packages/standalone/current/bin/codex.exe")
    assert alone.argv[1:] == ("update",) and alone.env == {"CODEX_HOME": home + "/.codex"}
    opencode = _npm_global(tmp_path / "oc", "@opencode/cli", "opencode", "@opencode/cli/bin/opencode.exe")
    assert plan("opencode", opencode, "2.4.1").argv[-1] == "@opencode/cli@latest" and plan("opencode", opencode, "1.19.6").how == "other"
    assert plan("opencode", home + "/.opencode/bin/opencode.exe", "2.4.1").shown == "opencode upgrade"
    # winget updates what it installed; agy also updates itself, and says so when nothing changed.
    winget = "/AppData/Local/Microsoft/WinGet/Packages/"
    by_winget = plan("claude-code", home + winget + "Anthropic.ClaudeCode_x/claude.exe")
    assert not by_winget.argv and by_winget.shown == "winget upgrade --id Anthropic.ClaudeCode --exact"
    agy = plan("gemini", home + winget + "Google.AntigravityCLI_x/agy.exe")
    assert agy.argv[1:] == ("update",) and "winget" in agy.also and agy.env == {"AGY_CLI_DISABLE_AUTO_UPDATE": None}
    # What nobody can say how it came is his to update.
    project = tmp_path / "work/node_modules/@openai/codex/bin/codex.exe"
    for agent, exe in (("codex", str(project)), ("claude-code", home + "/.vscode/extensions/anthropic.claude-code-1/x/claude.exe"), ("gemini", "D:/tools/agy.exe")):
        assert plan(agent, exe).argv == ()


class Proc:
    def __init__(self, name, exe, *parents, pid=4):
        self.pid, self.info, self._parents = pid, {"pid": pid, "name": name, "exe": exe}, parents

    def name(self):
        if self.info["name"] is None:
            raise agent_updates.psutil.AccessDenied(self.pid)
        return self.info["name"]

    def parents(self):
        if self._parents == ("denied",):
            raise agent_updates.psutil.AccessDenied(self.pid)
        return list(self._parents)


def test_it_says_which_program_has_that_installation_open(tmp_path, monkeypatch):
    folder = tmp_path / "npm/node_modules/@openai/codex"
    exe = str(folder / "node_modules/@openai/codex-win32-x64/codex.exe")
    beside, desktop = str(folder) + "-win32-x64/bin/codex.exe", "C:/Program Files/WindowsApps/OpenAI.Codex_1/codex.exe"
    here = []
    monkeypatch.setattr(agent_updates.psutil, "process_iter", lambda attrs: iter(here) if attrs == ["pid", "name", "exe"] else pytest.fail(attrs))
    look = lambda *procs: (here.clear(), here.extend(procs), agent_updates.held_open(str(folder), "codex"))[2]  # noqa: E731
    node, cmd, other = Proc("node.exe", "C:/node.exe"), Proc("cmd.exe", "C:/cmd.exe"), Proc("OtherApp.exe", "C:/OtherApp.exe")
    assert look(node, other, Proc("codex.exe", desktop, other)) == []                    # the desktop app has a program of its own
    assert look(Proc("codex.exe", exe, node, cmd, other)) == [{"name": "OtherApp", "own": False}]
    assert look(Proc("codex.exe", beside, Proc(None, None), other)) == [{"name": "OtherApp", "own": False}]
    assert look(Proc("codex.exe", exe, node, Proc("python.exe", "C:/python.exe", pid=os.getpid()))) == [{"name": "", "own": True}]
    # One whose place or parents Windows does not say may be this one.
    assert look(Proc("codex.exe", None, "denied")) == [{"name": "codex", "own": False}] and look(Proc("svchost.exe", None)) == []


# ------------------------------------------------------------------- the update

@pytest.fixture
def tool(tmp_path, monkeypatch):
    """One agent whose program is a script of the test: `state` holds its version."""
    state, script = tmp_path / "version.txt", tmp_path / "tool.py"
    state.write_text("2.1.330", encoding="utf-8")
    script.write_text(
        "import os, pathlib, sys, time\n"
        "state, does = pathlib.Path(sys.argv[1]), sys.argv[2]\n"
        "print('\\x1b[32mDownloading 10 %\\rDownloading 100 %\\x1b[0m')\n"
        f"print('token {SECRET}')\n"
        "print('leaked', [k for k in os.environ if k.startswith('BATON_') or k in ('GITHUB_TOKEN', 'ANTHROPIC_API_KEY')], flush=True)\n"
        "if does == 'fail':\n    print('npm error code EBUSY\\nnpm error path C:/x\\nnpm error EBUSY: resource busy or locked\\nnpm error A complete log of this run'); sys.exit(1)\n"
        "if does == 'slow':\n    time.sleep(60)\n"
        "if does != 'same':\n    state.write_text(does)\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_x")
    monkeypatch.setenv("BATON_ACCESS_KEY", "x")
    monkeypatch.setattr(agent_updates, "read_version", lambda exe: state.read_text(encoding="utf-8"))
    monkeypatch.setattr(agent_updates, "WAIT_EVERY", .02)
    monkeypatch.setattr(agent_updates, "CLOSING", .05)
    does = {"now": "2.1.355", "replaces": ""}
    monkeypatch.setattr(agent_updates, "plan", lambda agent, exe, version="": Plan(
        "own", (sys.executable, str(script), str(state), does["now"]), "claude update", replaces=does["replaces"]))
    told = []
    updates = AgentUpdates(tmp_path / "data", {a: lambda: str(script) for a in agent_updates.WORDS},
                           prepare=lambda agent: told.append(("prepare", agent)), updated=lambda agent, ran: told.append(("updated", agent, ran)))
    yield SimpleNamespace(updates=updates, does=does, told=told, state=state,
                          ended=lambda agent="claude-code": _wait(lambda: (updates.known(agent)["update"] or {}).get("ended")) or updates.known(agent)["update"])


def test_an_update_runs_his_order_and_the_version_is_read_again(tool):
    tool.updates.update("claude-code")
    run = tool.ended()
    assert (run["state"], run["before"], run["after"]) == ("done", "2.1.330", "2.1.355") and tool.updates.known("claude-code")["version"] == "2.1.355"
    assert tool.told == [("prepare", "claude-code"), ("updated", "claude-code", True)] and not tool.updates.running()
    # What it said, without colours, without what a bar wrote over, without keys, and without Huo's own in its environment.
    assert run["tail"].startswith("Downloading 100 %") and SECRET not in run["tail"] and "leaked []" in run["tail"]


def test_a_failure_a_long_one_and_one_that_changes_nothing_are_said(tool, monkeypatch):
    tool.does["now"] = "fail"
    tool.updates.update("claude-code")
    assert tool.ended()["state"] == "failed" and tool.ended()["reason"] == "npm error EBUSY: resource busy or locked"
    tool.updates._latest["@anthropic-ai/claude-code"] = {"version": "2.1.355", "at": time.time(), "ok": True}
    tool.does["now"] = "same"
    tool.updates.update("claude-code")
    _wait(lambda: tool.updates.known("claude-code")["update"]["state"] == "same")
    assert tool.updates.known("claude-code")["quiet"]          # its own channel has not got it: no more of that version
    monkeypatch.setattr(agent_updates, "UPDATE_LIMIT", 1)
    tool.does["now"] = "slow"
    tool.updates.update("claude-code")
    _wait(lambda: tool.updates.known("claude-code")["update"]["state"] == "stopped")


def test_it_waits_only_if_he_says_so_and_one_goes_at_a_time(tool):
    work = [{"kind": "task", "name": "Índice", "href": "/tasks/t1"}]
    tool.updates.blocked = lambda agent: list(work)
    with pytest.raises(UpdateRefused) as refused:
        tool.updates.update("claude-code")
    assert refused.value.key == "agv_err_busy" and refused.value.why == work and tool.updates.known("claude-code")["update"] is None
    tool.updates.update("codex", wait=True)
    _wait(lambda: tool.updates.known("codex")["update"]["why"] == work)
    # Its next tasks wait (Local AI runs on Codex), its open chats do not, and Huo may restart.
    assert tool.updates.holds("codex") and tool.updates.holds("local") and not tool.updates.holds("gemini")
    assert not tool.updates.at_work("codex") and not tool.updates.running()
    assert tool.updates.withdraw("codex")
    _wait(lambda: tool.updates.known("codex")["update"] is None)
    assert tool.told == [("updated", "codex", False)] and tool.state.read_text() == "2.1.330"
    tool.updates.update("codex", wait=True)
    work.clear()
    assert tool.ended("codex")["state"] == "done"
    tool.updates._runs["codex"]["state"] = "running"
    with pytest.raises(UpdateRefused) as refused:
        tool.updates.update("claude-code")
    assert refused.value.why == [{"kind": "update", "name": "codex", "href": ""}] and tool.updates.running() and not tool.updates.withdraw("codex")


def test_nothing_is_written_over_a_program_that_is_open(tool, monkeypatch):
    found = [{"name": "OtherApp", "own": False}]
    monkeypatch.setattr(agent_updates, "held_open", lambda folder, word: list(found) if (folder, word) == ("npm/codex", "codex") else pytest.fail(folder))
    tool.updates.update("claude-code")                  # it puts the new version beside the old one: nobody is asked
    tool.ended()
    tool.does.update(now="9.9.9", replaces="npm/codex")
    for wait in (False, True):                          # it may stay open for days: that is not waited for
        with pytest.raises(UpdateRefused) as refused:
            tool.updates.update("codex", wait=wait)
        assert refused.value.key == "agv_err_open" and refused.value.why == [{"kind": "program", "name": "OtherApp", "href": ""}]
    found[:] = [{"name": "", "own": True}]              # Huo's own: its quiet chats are closed first
    tool.updates.prepare = lambda agent: found.clear()
    tool.updates.update("codex")
    assert tool.ended("codex")["state"] == "done"
    found[:] = [{"name": "", "own": True}]
    tool.does["now"], tool.updates.prepare = "10.0.0", lambda agent: found.append({"name": "OtherApp", "own": False})
    tool.updates.update("codex")
    _wait(lambda: tool.updates.known("codex")["update"]["state"] == "open")
    assert tool.state.read_text() == "9.9.9"            # nothing ran


def test_the_registry_is_asked_once_in_hours_and_never_waited_for(tool, monkeypatch):
    asked, answer = [], {"now": "2.1.355"}
    monkeypatch.setattr(agent_updates, "fetch_latest", lambda package: asked.append(package) or answer["now"])
    ready = lambda: not tool.updates.known("claude-code")["checking"]  # noqa: E731
    assert tool.updates.known("claude-code")["version"] == ""           # a page gets what there is
    for _ in range(3):
        tool.updates.look(("claude-code",))
        _wait(ready)
    known = tool.updates.known("claude-code")
    assert asked == ["@anthropic-ai/claude-code"] and known["new"] and not known["quiet"] and known["can_update"]
    tool.updates.hush("claude-code", "2.1.355")
    assert tool.updates.known("claude-code")["quiet"]
    # Kept over a restart; "Check again" asks at once, but not twice in the same breath.
    again = AgentUpdates(tool.updates.data_dir, tool.updates.finders)
    again.look(("claude-code",))
    _wait(lambda: again.known("claude-code")["version"])
    _wait(lambda: not again.known("claude-code")["checking"])
    assert len(asked) == 1 and again.known("claude-code")["quiet"]
    tool.updates._latest["@anthropic-ai/claude-code"]["at"] -= 60
    answer["now"] = ""
    for _ in range(2):
        tool.updates.look(("claude-code",), force=True)
        _wait(ready)
    known = tool.updates.known("claude-code")
    assert len(asked) == 2 and known["latest"] == "2.1.355" and not known["answered"]      # no answer: what it said before


# --------------------------------------------------------------------- the app

@pytest.fixture
def page(huo, tmp_path, monkeypatch):  # noqa: F811
    """The app with a Claude Code of 2.1.330, whose update brings Opus 5.6."""
    app, client, headers = huo
    state = tmp_path / "claude.txt"
    state.write_text("2.1.330", encoding="utf-8")
    efforts = ["low", "high"]

    def catalog(agent):
        if agent == "codex":
            return {"gpt-6.2-sol": {"label": "GPT-6.2 Sol", "efforts": efforts, "fast": True}, "gpt-6-luna": {"label": "Luna", "efforts": efforts}}
        new = state.read_text() != "2.1.330"
        return {"opus": {"label": "Opus 5.6" if new else "Opus 5.5", "efforts": efforts, "fast": True}, "haiku": {"label": "Haiku 5.5", "efforts": []}} if agent == "claude-code" else {}
    monkeypatch.setattr(web, "catalog", catalog)
    monkeypatch.setattr(runner, "catalog", catalog)     # the queue reads this PC's own Claude Code otherwise
    monkeypatch.setattr(web, "find_agy", lambda: None)
    monkeypatch.setattr(web, "find_opencode", lambda: None)
    for name, found in (("find_claude", "claude"), ("find_codex", "codex"), ("find_agy", None), ("find_opencode", None)):
        monkeypatch.setattr(runner, name, lambda found=found: found)       # the queue looks for them itself
    monkeypatch.setattr(agent_tools, "renew", lambda agent: None)
    monkeypatch.setattr(agent_updates, "read_version", lambda exe: state.read_text() if exe == "claude" else "0.171.0")
    monkeypatch.setattr(agent_updates, "fetch_latest", lambda package: {"@anthropic-ai/claude-code": "2.1.355", "@openai/codex": "0.171.0"}[package])
    script = tmp_path / "up.py"
    script.write_text("import pathlib, sys, time\nprint('Checking', flush=True)\ntime.sleep(.4)\npathlib.Path(sys.argv[1]).write_text('2.1.355')\n", encoding="utf-8")
    monkeypatch.setattr(agent_updates, "plan", lambda agent, exe, version="": Plan("own", (sys.executable, str(script), str(state)), WORD[agent]))
    monkeypatch.setattr(agent_updates, "WAIT_EVERY", .05)
    yield SimpleNamespace(app=app, client=client, headers=headers, state=state, ctx=app.state.ctx, data=app.state.ctx.settings.data_dir)


WORD = {"claude-code": "claude update", "codex": "npm install -g @openai/codex@latest", "gemini": "", "opencode": ""}


def _versions(page):
    _wait(lambda: not any(a["checking"] for a in page.client.get("/api/agent-versions").json()["agents"]))
    return {a["agent"]: a for a in page.client.get("/api/agent-versions").json()["agents"]}


def test_the_page_only_names_an_agent_and_needs_his_key(page):
    post = page.client.post
    for path in ("/api/agent-versions/check", "/api/agent-versions/claude-code/update", "/api/agent-versions/claude-code/withdraw",
                 "/api/agent-versions/claude-code/quiet", "/api/agent-models", "/api/agents/x/speed"):
        assert post(path, json={}).status_code == 403
    assert post("/machines/agents", data={"agent": "codex"}).status_code == 403 and post("/machines/agent-start", data={"key": "chat"}).status_code == 403
    now = _versions(page)
    claude = now["claude-code"]
    assert claude["new"] and "2.1.355" in claude["notice"] and claude["command"] == "claude update" and now["codex"]["kind"] == "ok" and not now["codex"]["notice"]
    assert now["gemini"]["kind"] == "missing"
    assert post("/api/agent-versions/rm/update", json={}, headers=page.headers).status_code == 404
    assert post("/api/agent-versions/gemini/update", json={}, headers=page.headers).status_code == 409
    assert post("/api/agent-versions/claude-code/update", json={"argv": ["rm"], "command": "rm"}, headers=page.headers).status_code == 202
    _wait(lambda: _versions(page)["claude-code"]["version"] == "2.1.355")
    _wait(lambda: _versions(page)["claude-code"]["update"]["state"] == "done")
    assert "2.1.330 → 2.1.355" in _versions(page)["claude-code"]["update"]["text"] and not _versions(page)["claude-code"]["notice"]
    text = page.client.get("/settings").text
    assert 'data-agent-row="claude-code"' in text and "2.1.355" in text


def test_a_task_or_a_turn_of_that_agent_is_in_the_way(page, monkeypatch):
    queue, chats = page.ctx.runner, page.app.state.agent_chats
    queue._active["t1"] = Task(id="t1", repo="a/b", title="Índice", details="", agent="opencode", where="local", created_at=1.0)
    got = page.client.post("/api/agent-versions/claude-code/update", json={}, headers=page.headers)
    assert got.status_code == 409 and got.json()["why"] == [{"text": "the task “Índice”", "href": "/tasks/t1"}]         # Claude Code reviews it
    assert agent_tools.at_work(page.ctx, "codex") == []
    queue._active.clear()
    made = page.client.post("/api/agents", headers=page.headers, json={"agent": "claude-code", "model": "opus", "folder": "scratch", "mode": "host"}).json()
    chat = chats.get(made["id"])
    chat.busy = True
    assert [w["kind"] for w in agent_tools.at_work(page.ctx, "claude-code")] == ["chat"]
    chat.isolated = True                                # in a container it is another program
    assert agent_tools.at_work(page.ctx, "claude-code") == []
    chat.isolated = chat.busy = False
    chats.let_go("codex")
    assert chats.get(made["id"]) is not None
    chats.let_go("claude-code")
    assert chats.get(made["id"]) is None                # a quiet one is closed; its next message opens it again
    monkeypatch.setattr(page.ctx.agent_versions, "_runs", {"claude-code": {"state": "running"}})
    refused = page.client.post("/api/agents", headers=page.headers, json={"agent": "claude-code", "model": "opus", "folder": "scratch", "mode": "host"})
    assert refused.status_code == 409 and "being updated" in refused.json()["detail"] and not queue.reserve_update()


def test_a_task_waits_while_its_agent_is_updated(page, monkeypatch):
    started = []
    queue = page.ctx.runner
    monkeypatch.setattr(queue, "_run", lambda task: started.append(task.id))
    monkeypatch.setattr(queue, "_look_at_git_lines", lambda tasks: set())
    monkeypatch.setattr(page.ctx.agent_versions, "_runs", {"codex": {"state": "waiting"}})
    queue.submit(Task(id="t1", repo="a/b", title="x", details="", agent="codex", where="local", created_at=1.0))
    queue.submit(Task(id="t2", repo="a/c", title="x", details="", agent="claude-code", where="local", created_at=2.0))
    _wait(lambda: started)
    assert started == ["t2"]
    page.ctx.agent_versions._runs.clear()
    queue.dispatch()
    _wait(lambda: started == ["t2", "t1"])


def test_an_agent_turned_off_takes_nothing_new_and_what_it_has_goes_on(page):
    body = {"agent": "codex", "model": "gpt-6.2-sol", "folder": "scratch", "mode": "host"}
    old = page.client.post("/api/agents", headers=page.headers, json=body).json()
    flip = lambda on: page.client.post("/machines/agents", data={"agent": "codex", "csrf": page.headers["X-Baton-CSRF"], **({"enabled": "true"} if on else {})}, follow_redirects=False)  # noqa: E731
    assert flip(False).status_code == 303
    assert page.ctx.runner.agents_available()["codex"] == agent_prefs.OFF
    for path in ("/chat?agent=claude-code", "/tasks/new", "/tasks/recurring"):
        text = page.client.get(path).text
        assert 'value="codex"' not in text and 'value="local:codex"' not in text, path
    assert "turned off" in page.client.get("/chat?agent=codex").text
    assert page.client.post("/api/agents", headers=page.headers, json=body).status_code == 409
    assert "codex" not in [c["agent"] for c in page.client.get("/api/chat-compares/form").json()["choices"]]
    # Its conversation opens, writes and starts again.
    assert "data-agents" in page.client.get(f"/chat?agent=codex&thread={old['thread_id']}").text
    page.app.state.agent_chats.close(old["id"])
    assert page.client.post("/api/agents", headers=page.headers, json={**body, "thread_id": old["thread_id"]}).status_code == 200
    flip(True)
    assert page.ctx.runner.agents_available()["codex"] == ""


def test_favourites_first_hidden_away_and_his_own(page):
    mark = lambda model, what, on=True, agent="claude-code": page.client.post(  # noqa: E731
        "/api/agent-models", headers=page.headers, json={"agent": agent, "model": model, "what": what, "on": on}).status_code
    listed = lambda **q: page.client.get("/api/agent-models", params={"agent": "claude-code", **q}).json()  # noqa: E731
    shown = lambda **q: [m for g in listed(**q)["groups"] for m in g["models"]]  # noqa: E731
    assert mark("haiku", "fav") == 200 and shown() == ["haiku", "opus"] and listed()["groups"][0]["tab"] == "fav"
    assert mark("claude-opus-5-7", "own") == 200 and shown() == ["haiku", "opus", "claude-opus-5-7"]
    assert mark("claude-opus-5-7", "own") == 409 and mark("two words", "own") == 400 and mark("--flag", "own") == 400 and mark("x", "other") == 400
    assert mark("glm-6", "own", agent="opencode") == 400                 # OpenCode's are provider/model
    assert mark("opus", "hidden") == 200 and shown() == ["haiku", "claude-opus-5-7"] and shown(keep="opus") == ["haiku", "opus", "claude-opus-5-7"]
    assert [r["id"] for r in listed()["all"]] == ["haiku", "claude-opus-5-7", "opus"]
    # The lists for new work follow; a conversation with the hidden one keeps it, and it can still be named.
    assert '"opus"' not in page.client.get("/tasks/new").text.split('id="task-catalogs"')[1].split("</script>")[0]
    old = page.client.post("/api/agents", headers=page.headers, json={"agent": "claude-code", "model": "opus", "folder": "scratch", "mode": "host"}).json()
    assert '<option value="opus"' in page.client.get(f"/chat?agent=claude-code&thread={old['thread_id']}").text
    assert '<option value="opus"' not in page.client.get("/chat?agent=claude-code").text
    assert page.ctx.runner.model_choices().count("opus") == 1                 # only his own, not the hidden one
    assert mark("claude-opus-5-7", "own", False) == 200 and mark("haiku", "hidden") == 200 and shown() == ["opus", "haiku"]      # all hidden: all shown


def test_what_is_first_and_who_takes_over_without_quota(page, monkeypatch):
    csrf = page.headers["X-Baton-CSRF"]
    choose = lambda key, choice, effort="": page.client.post("/machines/agent-start", follow_redirects=False,  # noqa: E731
                                                             data={"key": key, "choice": choice, "effort": effort, "csrf": csrf}).status_code
    assert choose("chat", "claude-code|haiku", "high") == 303 and choose("fallback", "codex|gpt-6-luna", "low") == 303
    assert choose("chat", "claude-code|nope") == 400 and choose("other", "codex|") == 400 and choose("chat", "rm|") == 404
    kept = page.ctx.agent_prefs
    assert kept["chat"] == {"agent": "claude-code", "model": "haiku", "effort": ""}            # haiku has no efforts
    assert '"model": "haiku", "note": ""' in page.client.get("/chat").text and 'data-agent="claude-code"' in page.client.get("/chat").text
    assert 'data-agent="codex"' in page.client.get("/chat?agent=codex").text                   # one he opens by hand stays
    spent = [{"provider": "claude", "kind": "5h", "left": 0.0, "verdict": "exhausted", "resets_in_s": 60, "resets_at": time.time() + 60, "age_s": 1},
             {"provider": "codex", "kind": "5h", "left": 50.0, "verdict": "ok", "resets_in_s": 60, "resets_at": time.time() + 60, "age_s": 1}]
    from baton import quotas
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: spent)
    text = page.client.get("/chat").text
    assert 'data-agent="codex"' in text and "Claude Code has no quota left, so this starts with Codex · GPT 6 Luna, as you chose." in text
    # The card offers it first and by its model. Nothing moves by itself.
    others = page.client.get("/api/chat-limit?agent=claude-code").json()["others"]
    assert others[0] == {"agent": "codex", "left": 50.0, "fallback": True, "model": "gpt-6-luna", "effort": "low", "label": "Codex", "model_label": "GPT 6 Luna"}
    choose("task", "claude-code|opus", "high")
    text = page.client.get("/tasks/new").text
    assert "as you chose" in text and 'value="local:codex" checked' in text


def test_the_fallback_adds_nobody_and_a_task_s_own_recommendation_wins():
    prefs = {"fallback": {"agent": "gemini", "model": "", "effort": ""}, "task": {"agent": "claude-code", "model": "opus", "effort": "high"}}
    here = {"claude-code": "", "codex": "", "gemini": "", "opencode": "missing"}
    windows = [{"provider": "codex", "left": 90.0, "verdict": "ok"}, {"provider": "gemini", "left": 20.0, "verdict": "ok"}]
    assert [a["agent"] for a in next_step.rank_agents("claude-code", here, windows, prefs)] == ["gemini", "codex"]
    assert [a["agent"] for a in next_step.rank_agents("claude-code", here, windows)] == ["codex", "gemini"]
    for gone in ({**here, "gemini": "off"}, here):
        used = windows if gone is not here else [windows[0], {"provider": "gemini", "left": 0.0, "verdict": "exhausted"}]
        assert [a["agent"] for a in next_step.rank_agents("claude-code", gone, used, prefs)] == ["codex"]
    start = agent_prefs.start_with
    assert start(prefs, "task", here) == (prefs["task"], "") and start(prefs, "task", {**here, "claude-code": "off"}) == ({}, "")
    assert start(prefs, "task", here, {"claude-code"}) == (prefs["fallback"], "claude-code") and start(prefs, "task", here, {"claude-code", "gemini"}) == (prefs["task"], "")
    catalogs = {"claude-code": {"opus": {"efforts": ["high"]}}, "codex": {"sol": {"efforts": []}}}
    asked = task_defaults.initial_choice({"agent": "codex", "model": "sol"}, [], here, catalogs, [], chosen=(prefs["task"], ""))
    mine = task_defaults.initial_choice({}, [], here, catalogs, [], chosen=(prefs["task"], ""))
    assert asked["source"] == "recommended" and asked["agent"] == "codex" and (mine["source"], mine["model"], mine["effort"]) == ("chosen", "opus", "high")


def test_a_broken_preference_is_as_if_never_chosen(tmp_path):
    from baton import db
    for raw in ("[]", "{", '{"off": ["rm"], "models": {"codex": {"fav": ["a b", 3]}, "x": {}}, "chat": {"agent": "x"}}'):
        db.set_meta_value(tmp_path, agent_prefs.KEY, raw)
        kept = agent_prefs.load(tmp_path)
        assert kept["off"] == [] and kept["chat"] == {} and not kept["models"].get("codex", {}).get("fav")


# --------------------------------------------------------------------- speed

class Client:
    def __init__(self, models=()):
        self.asked, self.models = [], list(models)

    def control_request(self, kind, body, timeout):
        self.asked.append((kind, body))
        return {}

    def request(self, method, params, timeout=None):
        self.asked.append((method, params))
        return {"data": self.models} if method == "model/list" else {}


def test_speed_is_off_until_he_says_and_each_agent_is_told_in_its_way(tmp_path):
    claude = ClaudeChat(id="c", folder=tmp_path, folder_label="x", model="opus", effort="default")
    claude.client = Client()
    assert claude.fast is False
    claude.change_speed(True)
    assert claude.fast and claude.client.asked == [("apply_flag_settings", {"settings": {"fastMode": True}})]
    claude._say_speed({"fast_mode_state": "off", "fast_mode_disabled_reason": "extra_usage_disabled"})
    claude._say_speed({"fast_mode_state": "off"})
    said = [e for e in claude.events if e["type"] == "notice"]
    assert [e["key"] for e in said] == ["agm_fast_now", "agm_fast_no"] and said[1]["reason"] == "extra usage disabled"
    claude.busy = True
    with pytest.raises(SettingsError, match="ag_settings_busy"):
        claude.change_speed(False)
    codex = CodexChat(id="c", folder=tmp_path, folder_label="x", model="sol", effort="default")
    codex.client = Client([{"id": "sol", "serviceTiers": [{"id": "ultrafast"}, {"id": "priority"}]}, {"id": "old", "additionalSpeedTiers": ["fast"]}, {"id": "luna"}])
    codex.change_speed(True)
    assert codex._tier == "priority" and codex._fast_tier("old") == "fast"
    codex.change_speed(False)
    assert codex._tier == "default"                     # said, because leaving it out keeps the one before
    codex.model = "luna"
    with pytest.raises(SettingsError, match="agm_err_fast"):
        codex.change_speed(True)
    assert not codex.fast and codex._tier == "default"


def test_only_a_model_that_lists_it_is_offered_faster(page):
    assert task_models._codex_fast({"service_tiers": [{"id": "priority"}]}) and task_models._codex_fast({"additional_speed_tiers": ["fast"]})
    assert not task_models._codex_fast({}) and not task_models._codex_fast({"service_tiers": [{"id": "ultrafast"}]})
    body = {"agent": "codex", "model": "gpt-6-luna", "folder": "scratch", "mode": "host"}
    chat = page.client.post("/api/agents", headers=page.headers, json=body).json()
    assert chat["fast"] is False and page.client.post(f"/api/agents/{chat['id']}/speed", json={"fast": True}, headers=page.headers).status_code == 400
    assert page.client.get("/api/agent-models?agent=codex").json()["fast"] == ["gpt-6.2-sol"]


# -------------------------------------------------------------------- browser

@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_is_told_updates_and_has_the_new_model_at_once(chromium, page, width):  # noqa: F811
    browser, expect = chromium
    with chat_site(page.app) as base:
        tab = browser.new_page(viewport={"width": width, "height": 844})
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        try:
            tab.goto(f"{base}/chat?agent=claude-code")
            chip = tab.locator('[data-cc-chip="model"]')
            chip.click()
            line = tab.locator(".agent-notice")
            expect(line).to_contain_text("2.1.355")
            expect(tab.locator(".cc-pop-opt").first).to_contain_text("Opus 5.5")
            line.get_by_role("button", name="Update", exact=True).click()
            expect(line).to_contain_text("2.1.330 → 2.1.355")
            expect(tab.locator(".cc-pop-opt").first).to_contain_text("Opus 5.6")
            expect(chip).to_contain_text("Opus 5.6")
            # A star keeps the focus and puts it at the top.
            star = tab.locator('[data-star="haiku"]')
            star.focus()
            tab.keyboard.press("Enter")
            expect(tab.locator(".cc-pop-opt").first).to_contain_text("Haiku")
            expect(tab.locator('[data-star="haiku"]')).to_be_focused()
            expect(tab.locator('[data-star="haiku"]')).to_have_attribute("aria-pressed", "true")
            assert tab.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and errors == []
        finally:
            tab.close()


@browser_only
def test_the_line_goes_away_for_that_version_and_a_busy_agent_waits(chromium, page):  # noqa: F811
    browser, expect = chromium
    with chat_site(page.app) as base:
        tab = browser.new_page(viewport={"width": 1280, "height": 800})
        try:
            tab.goto(f"{base}/settings#agents")
            row = tab.locator('[data-agent-row="claude-code"]')
            expect(row).to_contain_text("2.1.355 is out")
            expect(tab.locator('[data-agent-row="codex"] [data-line]')).to_have_text("Up to date")
            page.ctx.runner._active["t1"] = Task(id="t1", repo="a/b", title="Índice", details="", agent="claude-code", where="local", created_at=1.0)
            row.get_by_role("button", name="Update", exact=True).click()
            expect(row.locator(".agent-update a")).to_have_attribute("href", "/tasks/t1")
            row.get_by_role("button", name="Update when it ends").click()
            expect(row.locator(".agent-update")).to_contain_text("Waiting to update")
            page.ctx.runner._active.clear()
            expect(row.locator(".agent-update")).to_contain_text("2.1.330 → 2.1.355")
            page.state.write_text("2.1.330", encoding="utf-8")
            page.ctx.agent_versions._runs.clear()
            page.ctx.agent_versions.look(force=True)
            _wait(lambda: _versions(page)["claude-code"]["version"] == "2.1.330")
            tab.goto(f"{base}/chat?agent=claude-code")
            tab.locator('[data-cc-chip="model"]').click()
            tab.get_by_role("button", name="Do not say it again for this version").click()
            expect(tab.locator(".agent-notice")).to_be_hidden()
            _wait(lambda: not _versions(page)["claude-code"]["notice"])
            assert _versions(page)["claude-code"]["new"]             # /settings still says it
        finally:
            tab.close()


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_the_models_are_chosen_and_the_first_one_is_kept(chromium, page, width):  # noqa: F811
    browser, expect = chromium
    with chat_site(page.app) as base:
        tab = browser.new_page(viewport={"width": width, "height": 844})
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        try:
            tab.goto(f"{base}/settings#s-agents")
            row = tab.locator('[data-agent-row="claude-code"]')
            row.locator("details.agent-models > summary").click()
            row.get_by_role("switch", name="Offer Haiku 5.5").press("Space")
            expect(row.locator('[data-model="haiku"]')).to_have_class("agent-model is-hidden")
            expect(row.get_by_role("switch", name="Offer Haiku 5.5")).to_be_focused()
            add = row.locator("[data-add]")
            add.fill("not a model")
            add.press("Enter")
            expect(row.get_by_role("alert")).to_contain_text("not a model name")
            add.fill("claude-opus-5-7")
            add.press("Enter")
            expect(row.locator('[data-model="claude-opus-5-7"]')).to_contain_text("yours")
            first = tab.locator("#start-chat")
            expect(first.locator('option[value="claude-code|claude-opus-5-7"]')).to_have_count(1)
            first.get_by_label("New chats start with").select_option("claude-code|opus")
            tab.wait_for_url("**/settings?start=chat#start-chat")
            expect(first.get_by_label("Effort")).to_be_visible()
            assert page.ctx.agent_prefs["chat"]["model"] == "opus" and tab.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and errors == []
            tab.goto(f"{base}/chat")
            tab.locator('[data-cc-chip="model"]').click()
            fast = tab.get_by_role("group", name="Speed").get_by_role("button", name="Fast, costs more")
            expect(fast).to_have_attribute("aria-pressed", "false")
            fast.click()
            expect(tab.locator('[data-cc-chip="model"]')).to_contain_text("Fast")
            tab.locator('[data-cc-chip="model"]').click()
            expect(tab.locator("#cc-popover")).to_contain_text("usage credits")
        finally:
            tab.close()
