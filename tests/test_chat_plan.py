"""CH-03: every agent's plan arrives in one shape, is shown in the panel and is saved with the thread."""
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import chat_plan, db, github, local_harness, models, plan_mcp, web
from baton.chat_history import ChatHistory
from baton.config import Settings
from baton.local_harness import LocalHarnessManager, ToolError
from baton.tool_registry import ToolContext
from test_agents_phase2 import _events, _make_app, _wait
from test_local_harness import _parse_sse, _start_fake_tool_llm
from test_models import model_item, write_config
from test_work_folders import env  # noqa: F401  (a chat with the fake ACP agent)

PLAN = [{"content": "Read the code", "status": "completed"},
        {"content": "Write the fix", "status": "in_progress"},
        {"content": "Run the tests", "status": "pending"}]


def test_every_agents_list_becomes_the_same_plan():
    assert chat_plan.normalize([
        {"content": "Read the code", "priority": "high", "status": "completed"},      # ACP
        {"step": "Write   the\nfix", "status": "inProgress"},                         # Codex
        {"subject": "Run the tests", "status": "pending", "id": 3},                   # Claude Code
        {"content": "Odd", "status": "blocked"}, {"content": ""}, "not an item", {"status": "pending"},
    ]) == PLAN[:2] + [{"content": "Run the tests", "status": "pending", "id": "3"}, {"content": "Odd", "status": "pending"}]
    assert chat_plan.normalize(None) == [] and chat_plan.normalize("x") == []
    long = chat_plan.normalize([{"content": "x" * 900, "status": "done"}] * 80)
    assert len(long) == chat_plan.MAX_ENTRIES and len(long[0]["content"]) == chat_plan.MAX_CONTENT
    assert long[0]["status"] == "completed"


def start(client, headers, agent, model, **more):
    r = client.post("/api/agents", json={"agent": agent, "model": model, "effort": "low", "folder": "scratch",
                                         "mode": "confirm", **more}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def ask(client, headers, app, cid, text):
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": text}, headers=headers).status_code == 202
    chat = app.state.agent_chats.get(cid)
    _wait(lambda: not chat.busy)
    return chat


def test_an_acp_plan_fills_the_panel_and_is_saved_with_the_thread(env):  # noqa: F811
    client, app, headers = env["client"], env["app"], env["headers"]
    made = start(client, headers, "opencode", "local-inkling/inkling-2-mini")
    chat = ask(client, headers, app, made["id"], "plan")
    assert chat.plan == PLAN
    events = _events(client, made["id"])
    assert [e["entries"] for e in events if e["type"] == "plan"] == [PLAN]
    info = client.get(f"/api/agents/{made['id']}").json()
    assert info["plan"] == PLAN
    # Saved with the thread, and offered to a page that reloads while the agent lives.
    thread = client.get(f"/api/chat-threads/{info['thread_id']}").json()
    assert thread["plan"] == PLAN and thread["live"]["plan"] == PLAN
    # The list of threads does not carry every plan.
    assert all("plan" not in t for t in client.get("/api/chat-threads").json()["threads"])

    ask(client, headers, app, made["id"], "plan more")
    later = [e["entries"] for e in _events(client, made["id"]) if e["type"] == "plan"]
    assert len(later) == 2 and [e["status"] for e in later[-1]] == ["completed", "completed", "in_progress"]
    # The same plan sent again is not announced again.
    ask(client, headers, app, made["id"], "plan more")
    assert len([e for e in _events(client, made["id"]) if e["type"] == "plan"]) == 2
    assert client.get(f"/api/chat-threads/{info['thread_id']}").json()["plan"] == later[-1]
    # The page has the panel above the composer and no longer writes the plan as a grey line.
    page = client.get(f"/chat?agent=opencode&thread={info['thread_id']}").text
    assert 'class="cc-plan" data-plan hidden' in page and '"plan_of": "{done} de {total}"' in page


def test_geminis_own_steps_tool_fills_the_panel_too(env):  # noqa: F811
    client, app, headers = env["client"], env["app"], env["headers"]
    made = start(client, headers, "opencode", "local-inkling/inkling-2-mini")
    chat = ask(client, headers, app, made["id"], "steps")
    assert chat.plan == PLAN                                       # `title` and `done` translated
    events = _events(client, made["id"])
    assert not [e for e in events if e["type"] == "tool"]          # shown in the panel, not as a row
    assert len([e for e in events if e["type"] == "plan"]) == 1
    # Any other tool call is still a row.
    ask(client, headers, app, made["id"], "read nota.txt")
    assert [e for e in _events(client, made["id"]) if e["type"] == "tool"]


def test_codex_reports_its_plan_with_turn_plan_updated(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        made = start(client, headers, "codex", "gpt-6.2-sol")
        chat = ask(client, headers, app, made["id"], "plan")
        assert chat.plan == PLAN                                   # `step` and `inProgress` translated
        tid = client.get(f"/api/agents/{made['id']}").json()["thread_id"]
        _events(client, made["id"])
        assert client.get(f"/api/chat-threads/{tid}").json()["plan"] == PLAN


def test_codex_gets_a_plan_tool_from_baton_and_its_calls_fill_the_panel(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        made = start(client, headers, "codex", "gpt-6.2-sol")
        # The fake starts the server Baton configured, as Codex does, and calls its one tool.
        chat = ask(client, headers, app, made["id"], "plan tool")
        events = _events(client, made["id"])
        assert "".join(e["text"] for e in events if e["type"] == "text") == "Planned with update_plan."
        assert chat.plan == PLAN
        assert not [e for e in events if e["type"] == "tool"]          # the panel, not a row
        assert not [e for e in events if e["type"] == "permission"]    # a read-only tool: nothing to ask
        tid = client.get(f"/api/agents/{made['id']}").json()["thread_id"]
        sid = chat.session_id
        assert client.get(f"/api/chat-threads/{tid}").json()["plan"] == PLAN
        client.post(f"/api/agents/{made['id']}/close", headers=headers)
        # A resumed thread gets the tool again.
        again = start(client, headers, "codex", "gpt-6.2-sol", resume=sid, thread_id=tid)
        ask(client, headers, app, again["id"], "plan tool")
        assert "Planned with update_plan." in "".join(
            e["text"] for e in _events(client, again["id"]) if e["type"] == "text")


def test_the_plan_server_speaks_mcp_and_does_nothing_else():
    def call(method, params=None, number=1):
        return plan_mcp.answer({"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}})

    hello = call("initialize", {"protocolVersion": "2025-03-26"})["result"]
    assert hello["protocolVersion"] == "2025-03-26" and hello["capabilities"] == {"tools": {}}
    tool, = call("tools/list")["result"]["tools"]
    assert tool["name"] == "update_plan" and tool["inputSchema"]["required"] == ["steps"]
    # Declared read-only, which is why Codex runs it without asking (seen on the PC, 2026-11-29).
    assert tool["annotations"] == {"readOnlyHint": True, "destructiveHint": False,
                                   "idempotentHint": True, "openWorldHint": False}
    good = call("tools/call", {"name": "update_plan", "arguments": {"steps": [{"step": "a", "status": "pending"}]}})
    assert good["result"] == {"content": [{"type": "text", "text": "Plan shown to the owner."}], "isError": False}
    assert call("tools/call", {"name": "update_plan", "arguments": {"steps": []}})["result"]["isError"] is True
    assert call("tools/call", {"name": "run_command", "arguments": {"command": "x"}})["result"]["isError"] is True
    assert call("resources/list")["error"]["code"] == -32601
    assert call("ping")["result"] == {}
    assert plan_mcp.answer({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    # Standard library only, and nothing that touches files, the network or other processes.
    source = Path(plan_mcp.__file__).read_text(encoding="utf-8")
    imports = {line.split()[1].split(".")[0] for line in source.splitlines() if line.startswith(("import ", "from "))}
    assert imports == {"__future__", "json", "sys", "typing"}
    assert not any(word in source for word in ("open(", "subprocess", "socket", "os.environ"))


def test_claude_code_builds_its_plan_from_list_tool_calls(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_ENABLE_TODO_TOOLS", raising=False)     # Baton must set it, not the machine
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        made = start(client, headers, "claude-code", "claude-sonnet-4-6")
        # The fake, like the real CLI, only has the list tools when Baton asks for them.
        chat = ask(client, headers, app, made["id"], "plan")
        assert [(e["content"], e["status"], e["id"]) for e in chat.plan] == [
            ("Read the code", "completed", "1"), ("Write the fix", "in_progress", "2"), ("Run the tests", "pending", "3")]
        events = _events(client, made["id"])
        # The list calls feed the panel; they are not drawn as tool rows.
        assert not [e for e in events if e["type"] == "tool"]
        assert [e for e in events if e["type"] == "plan"][-1]["entries"] == chat.plan
        assert "".join(e["text"] for e in events if e["type"] == "text") == "Planned."
        tid = client.get(f"/api/agents/{made['id']}").json()["thread_id"]
        sid = chat.session_id
        assert client.post(f"/api/agents/{made['id']}/close", headers=headers).status_code == 200

        # The conversation is taken up again: the saved plan is back, and updates by id still land.
        again = start(client, headers, "claude-code", "claude-sonnet-4-6", resume=sid, thread_id=tid)
        resumed = app.state.agent_chats.get(again["id"])
        assert [e["content"] for e in resumed.plan] == ["Read the code", "Write the fix", "Run the tests"]
        assert client.get(f"/api/agents/{again['id']}").json()["plan"] == resumed.plan
        ask(client, headers, app, again["id"], "plan more")
        assert [(e["content"], e["status"]) for e in resumed.plan] == [
            ("Read the code", "completed"), ("Write the fix", "completed")]       # the third was deleted
        _events(client, again["id"])
        assert len(client.get(f"/api/chat-threads/{tid}").json()["plan"]) == 2


def test_claude_list_calls_never_wait_for_the_owner_and_old_todowrite_still_works():
    seen = []

    class Chat(chat_plan.PlanState):
        def emit(self, kind, **data):
            seen.append((kind, data))

    chat = Chat()
    chat._plan_init()
    assert chat.claude_plan_call("c1", "Read", {"file_path": "x"}) is False        # an ordinary tool
    assert chat.claude_plan_result("c1", {"task": {"id": "9"}}) is False
    assert chat.claude_plan_call("c2", "TodoWrite", {"todos": [
        {"content": "One", "status": "in_progress", "activeForm": "Doing one"}, {"content": "Two", "status": "pending"}]})
    assert chat.plan == [{"content": "One", "status": "in_progress"}, {"content": "Two", "status": "pending"}]
    # A task whose creation failed, or came back without an id, is not listed.
    chat._plan_init()
    chat.claude_plan_call("c3", "TaskCreate", {"subject": "Never made"})
    assert chat.claude_plan_result("c3", {"task": {"id": "1"}}, failed=True) and chat.plan == []
    chat.claude_plan_call("c4", "TaskCreate", {"subject": "No id"})
    assert chat.claude_plan_result("c4", None) and chat.plan == []
    chat.claude_plan_call("c5", "TaskUpdate", {"taskId": "77", "status": "completed"})   # unknown id: ignored
    assert chat.plan == []
    assert {"TaskCreate", "TaskUpdate", "TodoWrite"} <= chat_plan.CLAUDE_PLAN_TOOLS


def test_a_local_model_shows_its_plan_with_update_plan(tmp_path, monkeypatch):
    manager = LocalHarnessManager()
    run = manager.create(model_id="m", model_name="M")
    ctx = ToolContext(run=run, manager=manager)
    tool = local_harness.TOOLS.get("update_plan")
    assert tool.risk == "read" and tool.confirm is None and not tool.needs_workspace
    said = tool.handler({"steps": [{"step": "Read the code", "status": "completed"},
                                   {"step": "Write the fix", "status": "in_progress"},
                                   {"step": "Run the tests", "status": "pending"}]}, ctx)
    assert said == "Plan shown to the owner: 1 of 3 steps completed." and run.plan == PLAN
    with pytest.raises(ToolError, match="at least one step"):
        tool.handler({"steps": "read the code"}, ctx)
    assert "update_plan" in local_harness.harness_system_prompt()

    def llm_script(call_num, body):
        if call_num == 1:
            assert "update_plan" in [t["function"]["name"] for t in body["tools"]]
            steps = '{"steps": [{"step": "Read the code", "status": "in_progress"}, {"step": "Run the tests", "status": "pending"}]}'
            return [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                     "function": {"name": "update_plan", "arguments": steps}}]}}]}]
        return [{"choices": [{"delta": {"content": "En ello."}}]}]

    server, port, _recorded = _start_fake_tool_llm(llm_script)
    try:
        async def no_projects(self, force=False):
            return [], []
        monkeypatch.setattr(github.Hub, "load", no_projects)
        monkeypatch.setattr(models, "_is_llama_server", lambda proc: True)
        write_config(tmp_path, [model_item(tmp_path, "qwen", port=port)])
        app = web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False))
        with TestClient(app) as client:
            headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
            resp = client.post("/api/chat/qwen/harness", headers=headers,
                               json={"messages": [{"role": "user", "content": "arregla el fallo"}]})
            events = _parse_sse(resp.text)
            plan, = [e["entries"] for e in events if e.get("type") == "plan"]
            assert [e["status"] for e in plan] == ["in_progress", "pending"]
            # The page keeps a local chat, so the page saves the plan with the messages.
            tid = client.post("/api/chat-threads", json={"agent": "local", "model": "qwen", "effort": ""}, headers=headers).json()["id"]
            saved = client.post(f"/api/chat-threads/{tid}/messages", headers=headers, json={
                "replace": [{"role": "user", "content": "arregla el fallo"}, {"role": "assistant", "content": "En ello."}],
                "plan": plan + [{"content": "<b>x</b>", "status": "nonsense"}]}).json()
            assert saved["plan"][-1] == {"content": "<b>x</b>", "status": "pending"}     # stored as data, status checked
            assert client.get(f"/api/chat-threads/{tid}").json()["plan"] == saved["plan"]
            assert 'class="cc-plan" data-plan hidden' in client.get("/chat").text
    finally:
        server.shutdown()


def test_a_database_from_before_gets_the_plan_column(tmp_path):
    history = ChatHistory(tmp_path)
    tid = history.create_thread(agent="codex", model="m", effort="", folder_key="scratch", folder_label="s",
                                mode="confirm", session_id="")["id"]
    path = db.db_path(tmp_path)
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE chat_threads DROP COLUMN plan")       # as it was before CH-03
    db._initialized.clear()
    assert history.get_thread(tid)["plan"] == []
    assert history.set_plan(tid, PLAN) and history.get_thread(tid)["plan"] == PLAN
    assert history.set_plan(tid, []) and history.get_thread(tid)["plan"] == []
    assert history.set_plan("missing", PLAN) is False
