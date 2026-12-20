"""CH-06: a step the agent hands the owner. A card with Copy, Done and Skip; nothing runs it."""
import json
import re
import threading
import time

import pytest
from fastapi.testclient import TestClient

from baton import chat_steps, github, local_harness, models, web, worker_requests
from baton.chat_claude import claude_chat_command
from baton.config import Settings
from baton.local_harness import LocalHarnessManager
from baton.tool_registry import Tool, ToolContext, ToolRegistry
from test_agents_phase2 import _events, _make_app, _wait
from test_chat_plan import ask, start
from test_local_harness import _parse_sse, _start_fake_tool_llm
from test_models import model_item, write_config
from test_work_folders import env  # noqa: F401  (a chat with the fake ACP agent)

MODEL = "local-inkling/inkling-2-mini"
BLOCK = """Before I go on:

```step-for-you
what: Sign in to the GitHub CLI
why: The push needs your account,
  and I must not handle credentials.
where: C:\\IA\\pruebas-opencode
run: gh auth login
gh auth status
```

Then tell me."""


def texts(events):
    return "".join(e["text"] for e in events if e["type"] == "text")


def users(events):
    return [e for e in events if e["type"] == "user"]


# ------------------------------------------------------------------ the block

def test_what_counts_as_a_step_and_what_it_says():
    step, = chat_steps.parse(BLOCK)
    assert step.what == "Sign in to the GitHub CLI"
    assert step.why == "The push needs your account, and I must not handle credentials."   # lines joined
    assert step.where == "C:\\IA\\pruebas-opencode"
    assert step.run == "gh auth login\ngh auth status"          # `run` comes last and keeps its lines
    # Decorated keys, a longer or tilde fence, a one-line command in backticks.
    decorated = "````Step-For-You\n**What**: Open the router page\n- run: `ssh admin@192.168.1.1`\n````"
    assert chat_steps.parse(decorated) == [chat_steps.Step("Open the router page", run="ssh admin@192.168.1.1")]
    assert chat_steps.parse("~~~step-for-you\nwhat: x y\n~~~") == [chat_steps.Step("x y")]
    # The answer ended without closing the block: it still counts.
    assert chat_steps.parse("Do this:\n```step-for-you\nwhat: Approve the login") == [chat_steps.Step("Approve the login")]
    # Without `what` it is not a step; other code blocks are not steps either.
    assert chat_steps.parse("```step-for-you\nrun: rm -rf /\n```") == []
    assert chat_steps.parse("```bash\nwhat: no\n```\n```python\nprint(1)\n```") == []
    assert chat_steps.parse("") == [] and chat_steps.parse(None) == []
    # A text that only talks about the block is not one.
    assert chat_steps.parse("I would write a step-for-you block here.") == []
    # Limits: five steps per answer, and each field cut to its length.
    many = "\n".join(f"```step-for-you\nwhat: step {i}\n```" for i in range(8))
    assert [s.what for s in chat_steps.parse(many)] == [f"step {i}" for i in range(5)]
    long, = chat_steps.parse("```step-for-you\nwhat: " + "w" * 500 + "\nrun: " + "r" * 9000 + "\n```")
    assert len(long.what) == 200 and len(long.run) == 4000
    # The hint every agent gets shows this same block.
    assert chat_steps.parse(chat_steps.HINT)[0].what == "<the step, in a few words>"


def test_what_the_agent_hears_back_is_fixed_text():
    assert chat_steps.answer_text("done", "Sign in") == "Done: Sign in"
    assert chat_steps.answer_text("skipped", "  Sign\n in ") == (
        "Skipped: Sign in. Go on without it if you can, or say what is blocked.")
    assert chat_steps.answer_text("done", "") == "Done: the step"
    with pytest.raises(ValueError):
        chat_steps.answer_text("run", "x")


# --------------------------------------------------------------- the agents

def test_each_agent_is_told_how_to_hand_over_a_step(env, tmp_path, monkeypatch):  # noqa: F811
    # ACP (Gemini, OpenCode): no system prompt, so at the end of the first message, once.
    client, app, headers = env["client"], env["app"], env["headers"]
    made = start(client, headers, "opencode", MODEL)
    cid = made["id"]
    ask(client, headers, app, cid, "hola")
    ask(client, headers, app, cid, "hints")
    events = _events(client, cid)
    assert "hints: 1" in texts(events)
    # The owner's message is shown and saved as he wrote it, without the block.
    assert users(events)[0]["note"] == "hola" and "<huo-steps>" in users(events)[0]["text"]
    assert "<huo-steps>" not in users(events)[1]["text"]
    tid = client.get(f"/api/agents/{cid}").json()["thread_id"]
    assert "<huo-steps>" not in json.dumps(client.get(f"/api/chat-threads/{tid}").json())
    # Taken up again later, an ACP agent starts a new session that knows nothing: told again, once.
    client.post(f"/api/agents/{cid}/close", headers=headers)
    again = start(client, headers, "opencode", MODEL, thread_id=tid)
    ask(client, headers, app, again["id"], "hints")
    assert "hints: 1" in texts(_events(client, again["id"]))

    # Claude Code: appended to its system prompt, in confirm and in full mode. Codex: its developer instructions.
    for mode in ("confirm", "full"):
        cmd = claude_chat_command("claude-sonnet-4-6", "high", binary="/usr/bin/claude", mode=mode)
        assert cmd[cmd.index("--append-system-prompt") + 1] == worker_requests.CHAT_HINT
    # (The fakes only know the block when Baton told them.)
    app2, scratch = _make_app(tmp_path / "b", monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app2) as c2:
        h2 = {"X-Baton-CSRF": app2.state.ctx.csrf_token}
        for agent, model in (("claude-code", "claude-sonnet-4-6"), ("codex", "gpt-6.2-sol")):
            cid2 = start(c2, h2, agent, model)["id"]
            ask(c2, h2, app2, cid2, "step Sign in")
            events = _events(c2, cid2)
            assert "```step-for-you\nwhat: Sign in" in texts(events), agent
            assert users(events)[0]["text"] == "step Sign in"        # nothing added to the message


def test_done_and_skip_reach_the_agent_as_his_message_and_are_saved(env):  # noqa: F811
    client, app, headers = env["client"], env["app"], env["headers"]
    cid = start(client, headers, "opencode", MODEL)["id"]
    chat = ask(client, headers, app, cid, "step Sign in to the GitHub CLI")
    assert "```step-for-you\nwhat: Sign in to the GitHub CLI" in texts(_events(client, cid))
    _events(client, cid)

    r = client.post(f"/api/agents/{cid}/prompt", headers=headers,
                    json={"step": {"id": "1x2y3z", "outcome": "done", "what": "Sign in to the GitHub CLI"}})
    assert r.status_code == 202 and r.json()["queued"] is False
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    answer = users(events)[-1]
    # The agent gets fixed text; the page gets the step's name and how it was answered.
    assert answer["text"] == "Done: Sign in to the GitHub CLI" and answer["note"] == "Sign in to the GitHub CLI"
    assert (answer["step"], answer["step_id"]) == ("done", "1x2y3z")
    assert "turn 2: Done: Sign in to the GitHub CLI" in texts(events)

    # Skip while the agent is working: it waits in the queue like any message of his.
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": "run echo uno"}, headers=headers).status_code == 202
    _wait(lambda: chat.pending)
    queued = client.post(f"/api/agents/{cid}/prompt", headers=headers,
                         json={"step": {"id": "1x2y3z-2", "outcome": "skipped", "what": "Sign in"}}).json()
    assert queued["queued"] is True
    assert queued["queue"]["items"][0]["step"] == "skipped" and queued["queue"]["items"][0]["text"] == "Sign in"
    # It never answers the approval that is waiting.
    assert chat.pending
    client.post(f"/api/agents/{cid}/permission", json={"id": next(iter(chat.pending)), "allow": False}, headers=headers)
    _wait(lambda: not chat.busy and not chat.queue)
    events = _events(client, cid)
    assert users(events)[-1]["text"].startswith("Skipped: Sign in. Go on without it")

    tid = client.get(f"/api/agents/{cid}").json()["thread_id"]
    saved = [(m["role"], m["meta"], m["content"]) for m in client.get(f"/api/chat-threads/{tid}").json()["messages"]
             if m["role"] == "user"]
    assert saved == [("user", "", "step Sign in to the GitHub CLI"),
                     ("user", "step-done:1x2y3z", "Sign in to the GitHub CLI"),
                     ("user", "", "run echo uno"),
                     ("user", "step-skipped:1x2y3z-2", "Sign in")]


def test_an_answer_needs_a_real_step_and_the_pages_token(env):  # noqa: F811
    client, app, headers = env["client"], env["app"], env["headers"]
    cid = start(client, headers, "opencode", MODEL)["id"]
    good = {"id": "abc", "outcome": "done", "what": "x"}
    assert client.post(f"/api/agents/{cid}/prompt", json={"step": good}).status_code == 403
    for bad in ("done", [], {**good, "outcome": "run"}, {**good, "outcome": "allowed"}, {**good, "id": "A B"},
                {**good, "id": "x" * 40}, {**good, "id": 3}, {**good, "what": "  "}, {**good, "what": None}):
        r = client.post(f"/api/agents/{cid}/prompt", json={"step": bad}, headers=headers)
        assert r.status_code == 400, bad
    chat = app.state.agent_chats.get(cid)
    assert not chat.events and not chat.busy
    # The name is cut, and only the name reaches the agent: never anything else from the page.
    long = {"id": "abc", "outcome": "done", "what": "a " * 400, "text": "rm -rf /"}
    assert client.post(f"/api/agents/{cid}/prompt", json={"step": long}, headers=headers).status_code == 202
    _wait(lambda: not chat.busy)
    sent = users(_events(client, cid))[0]["text"]
    assert len(sent) <= len("Done: ") + 200 and "rm -rf" not in sent


def test_a_step_for_the_owner_stops_a_goal(env):  # noqa: F811
    client, app, headers = env["client"], env["app"], env["headers"]
    cid = start(client, headers, "opencode", MODEL)["id"]
    chat = app.state.agent_chats.get(cid)
    client.post(f"/api/agents/{cid}/prompt", json={"text": "step Sign in", "goal": 5}, headers=headers)
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    assert not [e for e in events if e["type"] == "user" and e.get("goal") == "continue"]
    ended, = [e for e in events if e["type"] == "goal" and e["state"] == "ended"]
    assert (ended["reason"], ended["detail"]) == ("step", "Sign in")
    page = client.get("/chat?agent=opencode").text
    assert '"step_title": "Paso para ti"' in page and '"goal_end_step"' in page


# --------------------------------------------------------------- a local model

def test_a_handoff_tool_runs_nothing_and_asks_nothing():
    tool = local_harness.TOOLS.get("step_for_you")
    assert tool.handoff and tool.risk == "read" and tool.confirm is None and not tool.needs_workspace
    assert tool.schema()["function"]["parameters"]["required"] == ["what"]
    manager = LocalHarnessManager()
    run = manager.create(model_id="m", model_name="M")
    said = {outcome: tool.handler({"what": "Sign in"}, ToolContext(run=run, manager=manager, answer=outcome))
            for outcome in ("done", "skipped", "timeout", "")}
    assert said["done"] == "The owner says the step is done: Sign in. Go on."
    assert said["skipped"].startswith("The owner skipped the step: Sign in.")
    assert said["timeout"] == said[""] and "not done" in said["timeout"]
    assert "step_for_you" in local_harness.harness_system_prompt()
    registry = ToolRegistry()
    for bad in (dict(risk="write", confirm=lambda *a: None), dict(confirm=lambda *a: None)):
        with pytest.raises(ValueError, match="handoff"):
            registry.add(Tool(name="x", description="x", handler=lambda a, c: "", handoff=True, **bad))


def test_a_local_model_waits_for_done_or_skip_and_hears_the_answer(tmp_path, monkeypatch):
    def llm_script(call_num, body):
        tool_msgs = [m for m in body["messages"] if m.get("role") == "tool"]
        if not tool_msgs:
            return [{"choices": [{"delta": {"tool_calls": [{
                "index": 0, "id": "s1", "type": "function", "function": {"name": "step_for_you", "arguments": json.dumps(
                    {"what": "Sign in to the GitHub CLI", "why": "It needs your account.", "run": "gh auth login"})},
            }]}}]}]
        return [{"choices": [{"delta": {"content": "HEARD:" + tool_msgs[-1]["content"]}}]}]

    server, port, _ = _start_fake_tool_llm(llm_script)
    try:
        async def no_projects(self, force=False):
            return [], []

        monkeypatch.setattr(github.Hub, "load", no_projects)
        monkeypatch.setattr(models, "_is_llama_server", lambda proc: True)
        write_config(tmp_path, [model_item(tmp_path, "one", port=port)])
        app = web.create_app(Settings(data_dir=tmp_path, lang="en", self_update=False))
        manager = app.state.local_harness
        manager.notify_delay = 0

        def owner(outcome, seen):
            # The owner, on another device: answers the step once it is waiting.
            def act():
                for _ in range(400):
                    for run in list(manager._runs.values()):
                        for pid, perm in list(run._pending.items()):
                            seen.append(perm.kind)
                            # A step is never allowed or denied.
                            assert run.answer(pid, True) is False
                            assert run.answer_step(pid, "allowed") is False
                            assert run.answer_step(pid, outcome) is True
                            assert run.answer_step(pid, outcome) is False      # once
                            return
                    time.sleep(0.02)
            thread = threading.Thread(target=act, daemon=True)
            thread.start()
            return thread

        def turn(client, headers):
            resp = client.post("/api/chat/one/harness", headers=headers,
                               json={"messages": [{"role": "user", "content": "push it"}]})
            assert resp.status_code == 200
            return _parse_sse(resp.text)

        with TestClient(app) as client:
            headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
            for answer, heard in (("done", "The owner says the step is done"), ("skipped", "The owner skipped")):
                seen = []
                thread = owner(answer, seen)
                events = turn(client, headers)
                thread.join(5)
                assert seen == ["step"]
                step, = [e for e in events if e["type"] == "step"]
                assert step["step"] == {"what": "Sign in to the GitHub CLI", "why": "It needs your account.",
                                        "where": "", "run": "gh auth login"}
                assert [e["outcome"] for e in events if e["type"] == "step_done"] == [answer]
                final = [e for e in events if e["type"] == "tool" and e["name"] == "step_for_you"][-1]
                # The saved tool row carries the card and its answer, so a reload draws it answered.
                assert final["status"] == "completed" and final["step"]["outcome"] == answer
                assert not [e for e in events if e["type"] == "permission"]
                assert texts(events).startswith("HEARD:" + heard)

            # Nobody answers: the model is told the step is not done.
            manager.permission_timeout = 0.3
            events = turn(client, headers)
            assert [e["outcome"] for e in events if e["type"] == "step_done"] == ["timeout"]
            assert "HEARD:The owner did not answer in time. The step is not done" in texts(events)

            # The page's answer: with the token, Done or Skip, for a step that is waiting, once.
            run = manager.create(model_id="one", model_name="One")
            perm = run.register_permission("Step for you: x", kind="step")
            url = f"/api/chat-harness/{run.id}"
            assert client.post(f"{url}/step", json={"id": perm.id, "outcome": "done"}).status_code == 403
            assert client.post(f"{url}/step", json={"id": perm.id, "outcome": "run"}, headers=headers).status_code == 400
            assert client.post(f"{url}/permission", json={"id": perm.id, "allow": True}, headers=headers).status_code == 404
            assert client.post(f"{url}/step", json={"id": perm.id, "outcome": "done"}, headers=headers).status_code == 200
            assert client.post(f"{url}/step", json={"id": perm.id, "outcome": "done"}, headers=headers).status_code == 404
            assert perm.outcome == "done"
            approval = run.register_permission("write_file: a.txt")
            assert client.post(f"{url}/step", json={"id": approval.id, "outcome": "done"},
                               headers=headers).status_code == 404        # an approval is never "done"
            assert client.post("/api/chat-harness/nope/step", json={"id": "x", "outcome": "done"},
                               headers=headers).status_code == 404
            manager.finish(run.id)
    finally:
        server.shutdown()


def test_the_page_reads_the_block_like_the_server():
    # The page has its own reader (splitSteps in chat-common.js); both must keep the same keys and limits.
    from pathlib import Path
    js = (Path(local_harness.__file__).parent / "static" / "chat-common.js").read_text(encoding="utf-8")
    assert re.search(r'STEP_LIMITS = \{ what: 200, why: 600, where: 300, run: 4000 \}', js)
    assert chat_steps.LIMITS == {"what": 200, "why": 600, "where": 300, "run": 4000}
    assert 'step-for-you' in js and "steps.length < 5" in js and chat_steps.MAX_STEPS == 5
