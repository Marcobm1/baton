"""The owner's own tools: read without running, off until enabled, run in their own process (CH-11)."""
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import github, local_harness, models, web
from baton.config import Settings
from baton.local_harness import TOOLS, LocalHarnessManager, ToolError
from baton.routes.tools import EXAMPLES
from baton.tool_registry import ToolContext
from baton.user_tools import UserToolError, UserTools
from test_local_harness import _parse_sse, _start_fake_tool_llm
from test_models import model_item, write_config

SHOUT = '''
from baton.user_tool import tool
open("ran.txt", "w").write("the file was executed")

@tool(name="shout", description="Return the text in capital letters.", risk="read",
      parameters={"text": {"type": "string", "description": "What to shout."}}, required=["text"])
def shout(args, ctx):
    print("this print must not become the result")
    return str(args["text"]).upper()
'''


def tools(tmp_path, **files):
    folder = tmp_path / "tools"
    folder.mkdir(exist_ok=True)
    for name, source in files.items():
        (folder / f"{name}.py").write_text(source, encoding="utf-8")
    return UserTools(tmp_path, builtin=TOOLS.names())


def only(ut):
    file, = ut.files()
    return file, file.tools[0]


def test_a_tool_is_read_from_the_text_of_its_file_without_running_it(tmp_path):
    ut = tools(tmp_path, shout=SHOUT)
    file, tool = only(ut)
    assert (tool.name, tool.risk, tool.required, tool.timeout) == ("shout", "read", ("text",), 30)
    assert tool.schema()["function"]["parameters"]["properties"]["text"]["type"] == "string"
    assert len(file.sha256) == 64 and "def shout" in file.source
    # The file has a line that writes ran.txt when executed. Reading it did not run it.
    assert not list(tmp_path.rglob("ran.txt"))
    assert ut.status(file, tool) == "off" and ut.enabled() == []


@pytest.mark.parametrize("decorator, problem", [
    ('@tool(name="Bad Name", description="A tool for the tests.")', "name must be"),
    ('@tool(name="shout", description="short")', "description must say"),
    ('@tool(name="shout", description="A tool for the tests.", risk="root")', "risk must be"),
    ('@tool(name="shout", description="A tool for the tests.", parameters={"a": {}}, required=["b"])', "required must list"),
    ('@tool(name="shout", description="A tool for the tests.", timeout=9999)', "timeout must be"),
    ('@tool(name="shout", description=DESCRIPTION)', "must be a literal"),
    ('@tool(name="shout", description="A tool for the tests.", sudo=True)', "does not take 'sudo'"),
    ('@tool(name="calculate", description="A tool for the tests.")', "already has this name"),   # one of Baton's own
])
def test_a_wrong_declaration_is_explained_and_cannot_be_enabled(tmp_path, decorator, problem):
    source = f"from baton.user_tool import tool\nDESCRIPTION = 'A tool for the tests.'\n{decorator}\ndef f(args, ctx):\n    return ''\n"
    ut = tools(tmp_path, bad=source)
    file, = ut.files()
    message = file.error or file.tools[0].error
    assert problem in message, message
    if file.tools:
        assert ut.status(file, file.tools[0]) == "error"
        with pytest.raises(UserToolError):
            ut.set_enabled("bad.py", file.tools[0].name, file.sha256, True)


def test_broken_files_and_repeated_names_do_not_hide_the_good_ones(tmp_path):
    ut = tools(tmp_path, a_first=SHOUT, b_copy=SHOUT, c_broken="def (:\n", d_empty="x = 1\n")
    by_name = {f.name: f for f in ut.files()}
    assert not by_name["a_first.py"].tools[0].error
    assert "already has this name" in by_name["b_copy.py"].tools[0].error
    assert "Not valid Python (line 1" in by_name["c_broken.py"].error
    assert "No @tool function" in by_name["d_empty.py"].error
    # Files starting with _ are helpers, not tools.
    (tmp_path / "tools" / "_helper.py").write_text("x = 1\n")
    assert "_helper.py" not in {f.name for f in ut.files()}


def test_enabling_is_tied_to_the_exact_version_of_the_file(tmp_path):
    ut = tools(tmp_path, shout=SHOUT)
    file, tool = only(ut)
    with pytest.raises(UserToolError, match="changed while you were looking"):
        ut.set_enabled("shout.py", "shout", "0" * 64, True)       # the page showed another version
    with pytest.raises(UserToolError, match="Unknown tool"):
        ut.set_enabled("../shout.py", "shout", file.sha256, True)  # a name is looked up, never used as a path
    ut.set_enabled("shout.py", "shout", file.sha256, True)
    assert ut.status(file, tool) == "on" and [t.name for t in ut.enabled()] == ["shout"]
    assert json.loads((tmp_path / "tools.json").read_text()) == {"shout.py": {"sha256": file.sha256, "enabled": ["shout"]}}

    # One edited character and it is off again until the owner has read the new version.
    path = tmp_path / "tools" / "shout.py"
    path.write_text(SHOUT.replace(".upper()", ".upper() + '!'"), encoding="utf-8")
    file, tool = only(ut)
    assert ut.status(file, tool) == "changed" and ut.enabled() == []
    ut.set_enabled("shout.py", "shout", file.sha256, True)
    assert ut.status(file, tool) == "on"
    ut.set_enabled("shout.py", "shout", file.sha256, False)
    assert ut.enabled() == [] and json.loads((tmp_path / "tools.json").read_text()) == {}
    # A damaged settings file means everything is off, not everything on.
    (tmp_path / "tools.json").write_text("{not json")
    assert ut.enabled() == []


ENV_PEEK = '''
import os
from baton.user_tool import tool

@tool(name="peek_env", description="List environment variable names (test).", risk="read")
def peek_env(args, ctx):
    secret = sorted(k for k in os.environ if k.startswith("BATON_") or k == "GITHUB_TOKEN")
    return ",".join(secret or ["none"]) + "|" + os.getcwd()

@tool(name="explode", description="Always fails (test tool).", risk="read")
def explode(args, ctx):
    raise RuntimeError("boom")

@tool(name="sleepy", description="Never finishes in time (test).", risk="read", timeout=1)
def sleepy(args, ctx):
    import time
    time.sleep(30)
'''


def test_a_tool_runs_in_its_own_process_without_batons_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("BATON_ACCESS_KEY", "secret-key")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    ut = tools(tmp_path, shout=SHOUT, zz=ENV_PEEK)
    shout_file, zz = ut.files()
    assert ut.run(shout_file, shout_file.tools[0], {"text": "hola"}) == "HOLA"   # its print() did not leak in
    assert (tmp_path / "tools" / "ran.txt").exists()                # it ran in the helper process, in the tools folder
    peek, explode, sleepy = zz.tools
    work = tmp_path / "work"
    work.mkdir()
    names, cwd = ut.run(zz, peek, {}, workspace=work).split("|")
    assert names == "none" and Path(cwd) == work.resolve()          # no BATON_* setting and no GitHub token reached the tool
    with pytest.raises(UserToolError, match="RuntimeError: boom"):
        ut.run(zz, explode, {})
    started = time.monotonic()
    with pytest.raises(UserToolError, match="stopped after 1 s"):
        ut.run(zz, sleepy, {})
    assert time.monotonic() - started < 10
    # The file is edited between enabling and running: the helper refuses the new version.
    (tmp_path / "tools" / "shout.py").write_text(SHOUT + "\n# edited\n", encoding="utf-8")
    with pytest.raises(UserToolError, match="changed after it was enabled"):
        ut.run(shout_file, shout_file.tools[0], {"text": "hola"})


def test_cancelling_the_turn_stops_a_running_tool(tmp_path):
    ut = tools(tmp_path, zz=ENV_PEEK.replace("timeout=1", "timeout=60"))
    file, = ut.files()
    turn = LocalHarnessManager().create(model_id="m", model_name="M")
    threading.Timer(0.5, turn.cancel).start()
    started = time.monotonic()
    with pytest.raises(UserToolError, match="cancelled"):
        ut.run(file, file.tools[2], {}, turn=turn)
    assert time.monotonic() - started < 10


def test_the_three_examples_are_valid_and_do_what_the_guide_says(tmp_path):
    folder = tmp_path / "tools"
    shutil.copytree(EXAMPLES, folder, ignore=shutil.ignore_patterns("__pycache__"))
    ut = UserTools(tmp_path, builtin=TOOLS.names())
    files = {f.name: f for f in ut.files()}
    assert sorted(files) == ["add_todo.py", "git_status.py", "open_program.py"]
    assert not any(f.error or f.tools[0].error for f in files.values())
    risks = {f.tools[0].name: f.tools[0].risk for f in files.values()}
    assert risks == {"git_status": "read", "add_todo": "write", "open_program": "command"}

    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    (work / "nuevo.txt").write_text("x")
    status = ut.run(files["git_status.py"], files["git_status.py"].tools[0], {}, workspace=work)
    assert "main" in status and "?? nuevo.txt" in status
    with pytest.raises(UserToolError, match="needs a folder"):
        ut.run(files["git_status.py"], files["git_status.py"].tools[0], {})

    todo = files["add_todo.py"]
    assert ut.run(todo, todo.tools[0], {"text": "  comprar\n pan  "}, workspace=work) == "Added to TODO.md: comprar pan"
    assert (work / "TODO.md").read_text(encoding="utf-8") == "- [ ] comprar pan\n"
    with pytest.raises(UserToolError, match="between 3 and 200"):
        ut.run(todo, todo.tools[0], {"text": "x"}, workspace=work)

    # The model can only name a program from the list: anything else is refused before anything starts.
    prog = files["open_program.py"]
    with pytest.raises(UserToolError, match="not in the list"):
        ut.run(prog, prog.tools[0], {"program": "cmd.exe /c del"})


WRITER = SHOUT.replace('risk="read"', 'risk="write"').replace('name="shout"', 'name="scribble"').replace("def shout", "def scribble")


def test_enabled_tools_join_the_harness_and_writers_always_ask(tmp_path):
    ut = tools(tmp_path, shout=SHOUT, writer=WRITER, clash=SHOUT.replace('name="shout"', 'name="calculate"'))
    for file in ut.files():
        if not file.tools[0].error:
            ut.set_enabled(file.name, file.tools[0].name, file.sha256, True)
    manager = LocalHarnessManager(owner_tools=ut.enabled)
    run = manager.create(model_id="m", model_name="M")
    names = run.tools.names()
    assert names[:len(TOOLS.names())] == TOOLS.names() and names[-2:] == ["shout", "scribble"]
    assert TOOLS.get("shout") is None                      # Baton's own registry is not touched
    ctx = ToolContext(run=run, manager=manager)
    assert run.tools.get("shout").confirm is None          # a tool that only reads runs freely
    asked = run.tools.get("scribble").confirm({"text": "x"}, ctx, '{\n  "text": "x"\n}')
    assert asked == {"kind": "edit", "title": "scribble (writer.py)", "input": '{\n  "text": "x"\n}'}
    assert local_harness._dispatch_tool("shout", {"text": "eco"}, run=run, manager=manager) == "ECO"
    assert local_harness._tool_title("shout", {"text": "eco"}, run.tools) == "shout: eco"
    assert "shout, scribble" in local_harness.harness_system_prompt(owner_tools=["shout", "scribble"])
    # A tool that is turned off mid-conversation is gone from the next turn.
    ut.set_enabled("shout.py", "shout", ut.files()[1].sha256, False)
    assert "shout" not in manager.create(model_id="m", model_name="M").tools.names()
    # A tools folder that cannot be read never stops the chat.
    broken = LocalHarnessManager(owner_tools=lambda: 1 / 0)
    assert broken.create(model_id="m", model_name="M").tools.names() == TOOLS.names()
    with pytest.raises(ToolError, match="Unknown tool"):
        local_harness._dispatch_tool("shout", {}, run=broken.create(model_id="m", model_name="M"), manager=broken)


def test_the_page_enables_a_tool_and_a_local_model_then_uses_it(tmp_path, monkeypatch):
    def llm_script(call_num, body):
        offered = [t["function"]["name"] for t in body.get("tools") or []]
        if call_num == 1:
            assert "shout" in offered and "Tools the owner wrote himself and turned on: shout" in body["messages"][0]["content"]
            return [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                     "function": {"name": "shout", "arguments": '{"text": "hola"}'}}]}}]}]
        assert "HOLA" in [m for m in body["messages"] if m.get("role") == "tool"][-1]["content"]
        return [{"choices": [{"delta": {"content": "Dice HOLA."}}]}]

    server, port, recorded = _start_fake_tool_llm(llm_script)
    try:
        async def no_projects(self, force=False):
            return [], []
        monkeypatch.setattr(github.Hub, "load", no_projects)
        monkeypatch.setattr(models, "_is_llama_server", lambda proc: True)
        write_config(tmp_path, [model_item(tmp_path, "qwen", port=port)])
        app = web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False))
        with TestClient(app) as client:
            page = client.get("/tools").text
            assert "Aún no hay herramientas" in page and "web_search" in page    # Baton's own are listed too
            csrf = app.state.ctx.csrf_token
            assert client.post("/tools/examples", data={}).status_code == 403    # no CSRF token
            client.post("/tools/examples", data={"csrf": csrf})
            folder = tmp_path / "tools"
            assert sorted(p.name for p in folder.glob("*.py")) == ["add_todo.py", "git_status.py", "open_program.py"]
            (folder / "add_todo.py").write_text("# mine now\n")
            client.post("/tools/examples", data={"csrf": csrf})
            assert (folder / "add_todo.py").read_text() == "# mine now\n"        # never replaced
            (folder / "shout.py").write_text(SHOUT, encoding="utf-8")

            page = client.get("/tools").text
            assert page.count("apagada") >= 3 and "escribe · pregunta siempre" not in page.split("shout.py")[1].split("</article>")[0]
            assert "def shout(args, ctx)" in page                                 # the code is there to read first
            assert "No @tool function" in page                                    # the file edited above
            sha = app.state.ctx.user_tools.files()[-1].sha256
            stale = client.post("/tools/shout.py/shout/enable", data={"csrf": csrf, "sha256": "0" * 64}, follow_redirects=False)
            assert "error=" in stale.headers["location"]
            assert client.post("/tools/shout.py/shout/enable", data={"sha256": sha}).status_code == 403
            done = client.post("/tools/shout.py/shout/enable", data={"csrf": csrf, "sha256": sha}, follow_redirects=False)
            assert done.headers["location"] == "/tools#shout"
            assert '<span class="pill tool-on">activa</span>' in client.get("/tools").text
            assert '<a class="btn ghost small" href="/tools">' in client.get("/models").text

            resp = client.post("/api/chat/qwen/harness", json={"messages": [{"role": "user", "content": "grita hola"}]},
                               headers={"X-Baton-CSRF": csrf})
            events = _parse_sse(resp.text)
            finished, = [e for e in events if e.get("type") == "tool" and e.get("status") == "completed"]
            assert (finished["name"], finished["output"], finished["title"]) == ("shout", "HOLA", "shout: hola")
            assert "".join(e["text"] for e in events if e.get("type") == "text") == "Dice HOLA."
            assert os.path.exists(folder / "ran.txt") and len(recorded) == 2
    finally:
        server.shutdown()
