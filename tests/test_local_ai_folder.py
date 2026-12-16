"""The local AI's own folder (BATON_LOCAL_AI_FOLDER) and the local chat's plan.

In that folder a local model's write_file and run_command run without asking (its
commands still in the no-network container unless the owner turns internet on for
the conversation); anywhere else nothing changes. The plan the page shows goes
back to the model at each turn, and the model (or the owner) can clear it.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import github, local_harness, models, web
from baton.chat_history import ChatHistory
from baton.config import Settings
from baton.local_harness import CommandSandbox, HarnessRun, LocalHarnessManager, ToolError
from baton.sandbox import sandbox_check_docker_command
from baton.tool_registry import ToolContext
from test_local_harness import _parse_sse, _start_fake_tool_llm
from test_models import model_item, write_config

OLD_PLAN = [{"content": "Find the link", "status": "in_progress"}, {"content": "Report", "status": "pending"}]


def test_update_plan_with_an_empty_list_clears_it():
    manager = LocalHarnessManager()
    run = manager.create(model_id="m", model_name="M", plan=OLD_PLAN)
    assert run.plan == OLD_PLAN
    tool = local_harness.TOOLS.get("update_plan")
    assert tool.handler({"steps": []}, ToolContext(run=run, manager=manager)) == "Plan cleared."
    assert run.plan == []
    with pytest.raises(ToolError):      # still refused: something that is not a list of steps
        tool.handler({"steps": "x"}, ToolContext(run=run, manager=manager))


def test_the_model_is_told_the_plan_it_showed_before():
    prompt = local_harness.harness_system_prompt(plan=OLD_PLAN)
    assert "1. [in_progress] Find the link" in prompt and "2. [pending] Report" in prompt
    assert "empty list" in prompt
    assert "Your plan from earlier" not in local_harness.harness_system_prompt()


def test_full_access_needs_a_folder_and_internet_needs_full_access(tmp_path: Path):
    assert not HarnessRun(model_id="m", model_name="M", full_access=True).full_access
    assert not HarnessRun(model_id="m", model_name="M", workspace=tmp_path, open_web=True).open_web
    run = HarnessRun(model_id="m", model_name="M", workspace=tmp_path, full_access=True, open_web=True)
    assert run.full_access and run.open_web
    said = local_harness.harness_system_prompt(folder_label="IA", has_workspace=True, full_access=True)
    assert "without asking" in said and "no network" in said
    said = local_harness.harness_system_prompt(folder_label="IA", has_workspace=True, full_access=True, open_web=True)
    assert "internet access" in said
    assert "ask the user for confirmation" in local_harness.harness_system_prompt(folder_label="X", has_workspace=True)


def test_command_network_is_none_unless_internet_is_on(tmp_path: Path):
    box = CommandSandbox("img", docker_bin="docker")
    assert "--network=none" in box.argv(tmp_path, "ls", "c1")
    on = box.argv(tmp_path, "pip install x", "c2", open_web=True)
    assert "--network=bridge" in on and "--network=none" not in on
    assert not any(a.startswith("--add-host") for a in on)
    with pytest.raises(ValueError):
        sandbox_check_docker_command(tmp_path, ["ls"], container_name="c3", docker_bin="docker", network="host")


def test_saving_the_whole_list_keeps_each_messages_time(tmp_path: Path):
    h = ChatHistory(tmp_path)
    tid = h.create_thread(agent="local", model="m", effort="")["id"]
    h.replace_messages(tid, [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}])
    first = [m["created_at"] for m in h.get_thread(tid)["messages"]]
    time.sleep(0.02)
    h.replace_messages(tid, [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
                             {"role": "user", "content": "c"}])
    after = [m["created_at"] for m in h.get_thread(tid)["messages"]]
    assert after[:2] == first and after[2] > first[1]


def _app(tmp_path: Path, monkeypatch, port: int, folder: Path):
    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(models, "_is_llama_server", lambda proc: True)
    write_config(tmp_path, [model_item(tmp_path, "qwen", port=port)])
    return web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False, local_ai_folder=str(folder)))


def test_in_the_local_ai_folder_a_write_needs_no_answer(tmp_path: Path, monkeypatch):
    folder = tmp_path / "IA-local"
    folder.mkdir()

    def llm_script(call_num, body):
        if call_num == 1:
            args = json.dumps({"path": "nota.txt", "content": "hola\n"})
            return [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "w1", "type": "function",
                     "function": {"name": "write_file", "arguments": args}}]}}]}]
        return [{"choices": [{"delta": {"content": "Hecho."}}]}]

    server, port, recorded = _start_fake_tool_llm(llm_script)
    try:
        app = _app(tmp_path, monkeypatch, port, folder)
        with TestClient(app) as client:
            headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
            page = client.get("/chat").text
            assert 'value="local-ai"' in page and "data-local-ai" in page and "data-harness-web" in page
            resp = client.post("/api/chat/qwen/harness", headers=headers, json={
                "messages": [{"role": "user", "content": "escribe una nota"}],
                "folder": "local-ai", "plan": OLD_PLAN, "open_web": True})
            events = _parse_sse(resp.text)
            assert not [e for e in events if e.get("type") == "permission"]
            tool = [e for e in events if e.get("type") == "tool"][-1]     # its last state
            assert tool["name"] == "write_file" and tool["status"] == "completed" and tool["diffs"]
            assert (folder / "nota.txt").read_text(encoding="utf-8") == "hola\n"
            system = recorded[0]["messages"][0]["content"]
            assert "without asking" in system and "internet access" in system
            assert "1. [in_progress] Find the link" in system
    finally:
        server.shutdown()


def test_any_other_folder_still_asks_and_ignores_the_internet_switch(tmp_path: Path, monkeypatch):
    folder = tmp_path / "IA-local"
    folder.mkdir()
    scratch = tmp_path / "scratch"

    def llm_script(call_num, body):
        if call_num == 1:
            args = json.dumps({"path": "nota.txt", "content": "hola\n"})
            return [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "w1", "type": "function",
                     "function": {"name": "write_file", "arguments": args}}]}}]}]
        return [{"choices": [{"delta": {"content": "Vale."}}]}]

    server, port, recorded = _start_fake_tool_llm(llm_script)
    try:
        monkeypatch.setattr(local_harness, "PERMISSION_TIMEOUT", 0.3)
        app = _app(tmp_path, monkeypatch, port, folder)
        app.state.ctx.settings.chat_scratch = str(scratch)
        app.state.ctx.local_harness.permission_timeout = 0.3
        with TestClient(app) as client:
            headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
            resp = client.post("/api/chat/qwen/harness", headers=headers, json={
                "messages": [{"role": "user", "content": "escribe una nota"}],
                "folder": "scratch", "open_web": True})
            events = _parse_sse(resp.text)
            assert [e for e in events if e.get("type") == "permission"]      # asked, nobody answered
            assert not (scratch / "nota.txt").exists()
            system = recorded[0]["messages"][0]["content"]
            assert "ask the user for confirmation" in system and "internet access" not in system
    finally:
        server.shutdown()
