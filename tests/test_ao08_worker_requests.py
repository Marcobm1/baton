"""AO-08: an agent in a chat asks for a worker; the owner approves (page, Needs you, Telegram)."""

from __future__ import annotations

import json
import sys
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from baton import github, web, worker_requests
from baton.config import Settings
from baton.routes import workers as workers_routes
from baton.task_store import Task
from baton.telegram_approvals import ANSWERED_HERE, UNKNOWN, TelegramApprovals
from baton.web import create_app
from test_agents_chat import FAKE_ACP, MODELS, wait

BLOCK = """Two pieces would go faster apart.

```worker-request
id: tests-login
what: Write the tests for the login form
role: tester
instructions: Add tests under tests/ for the login form.
Run them with pytest -q.
```

I will go on with the form meanwhile."""


class FakeChat:
    """What `answered` reads of a chat: its thread, agent, mode, and an emit."""

    def __init__(self, thread_id, agent="codex", mode="full"):
        self._thread_id, self.agent, self.mode, self.read_only = thread_id, agent, mode, False
        self.events = []

    def emit(self, event_type, /, **data):
        self.events.append({"type": event_type, **data})


@pytest.fixture
def env(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "opencode_models", lambda: MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    app = create_app(Settings(
        data_dir=tmp_path / "data", lang="en", self_update=False, sandbox_image="",
        chat_scratch=str(tmp_path / "scratch"), work_folders=[("Desk", str(desktop))]))
    app.state.agent_chats.command = lambda: [sys.executable, str(FAKE_ACP)]
    ctx = app.state.ctx
    ctx.runner.agents_available = lambda: {a: "" for a in ("claude-code", "codex", "gemini", "opencode", "local")}
    ctx.catalog_fn = lambda agent: {"gpt-6.2-astra": {"label": "Astra", "efforts": ["low", "medium"]}}
    ctx.runner._agent_cmd = lambda task, wt: [sys.executable, "-c", "import time; time.sleep(60)"]
    with TestClient(app) as client:
        page = client.get("/chat?agent=codex").text
        csrf = page.split('data-csrf="')[1].split('"')[0]
        yield {"client": client, "app": app, "ctx": ctx, "desktop": desktop,
               "headers": {"X-Baton-CSRF": csrf}}
        for task in ctx.store.all():
            if not task.finished:
                ctx.runner.cancel(task.id, 10)


def thread(env, mode="full", agent="codex", folder="folder:desk"):
    return env["ctx"].chat_history.create_thread(agent=agent, model="gpt-6.2-astra", effort="medium",
                                                 folder_key=folder, folder_label="Desk", mode=mode)["id"]


def requests_of(env, tid):
    r = env["client"].get(f"/api/chat-threads/{tid}/worker-requests")
    assert r.status_code == 200, r.text
    return r.json()["requests"]


def decide(env, tid, rid, **body):
    return env["client"].post(f"/api/chat-threads/{tid}/worker-requests/{rid}", json=body, headers=env["headers"])


# ------------------------------------------------------------------ the block

def test_what_counts_as_a_worker_request():
    req, = worker_requests.parse(BLOCK)
    assert (req.id, req.what, req.role) == ("tests-login", "Write the tests for the login form", "tester")
    assert req.instructions == "Add tests under tests/ for the login form.\nRun them with pytest -q."
    # No id (or a made-up one) or no `what`: not a request. Other blocks are not requests.
    assert worker_requests.parse("```worker-request\nwhat: x\n```") == []
    assert worker_requests.parse("```worker-request\nid: ../etc\nwhat: x\n```") == []
    assert worker_requests.parse("```worker-request\nid: a\n```") == []
    assert worker_requests.parse("```bash\nid: a\nwhat: b\n```") == []
    # The instructions default to `what`; a block left open at the end still counts.
    assert worker_requests.parse("~~~worker-request\nid: a\nwhat: Do it") == [worker_requests.Request("a", "Do it", "", "Do it")]
    # Three a turn, one per id.
    many = "\n".join(f"```worker-request\nid: {i}\nwhat: w{i}\n```" for i in ("a", "A", "b", "c", "d"))
    assert [r.id for r in worker_requests.parse(many)] == ["a", "b", "c"]
    long, = worker_requests.parse("```worker-request\nid: x\nwhat: " + "w" * 500 + "\ninstructions: " + "i" * 9000)
    assert len(long.what) == 200 and len(long.instructions) == 8000
    # The hint shows the same block, and a worker's report handed back has its blocks defused.
    assert worker_requests.parse(worker_requests.HINT) == []    # its id is a placeholder, never a request
    assert worker_requests.CHAT_HINT.count("<huo-steps>") == 1 and "<huo-workers>" in worker_requests.CHAT_HINT
    assert worker_requests.parse(worker_requests.defuse(BLOCK)) == []
    assert "```text" in worker_requests.defuse(BLOCK)


def test_huo_suggests_from_the_ranking_and_the_quota():
    choices = [{"agent": "claude-code", "models": [{"id": "opus"}, {"id": "sonnet"}]},
               {"agent": "codex", "models": [{"id": "gpt-6.2-astra"}]},
               {"agent": "opencode", "models": [{"id": "opencode-go/glm-5.3"}]},
               {"agent": "local", "models": []}]
    quota = [{"agent": "codex", "left": 80.0}, {"agent": "claude-code", "left": 20.0}, {"agent": "opencode", "left": None}]
    # The best-rated model wins, whatever the quota says.
    pick = worker_requests.suggest(choices, scores={"sonnet": 4.5, "gpt-6.2-astra": 3.0}, quota=quota)
    assert pick == {"agent": "claude-code", "model": "sonnet", "effort": ""}
    # Nothing rated: the most quota left; the chat's own model when it is the same agent.
    assert worker_requests.suggest(choices, scores={}, quota=quota, chat_agent="codex",
                                   chat_model="gpt-6.2-astra")["agent"] == "codex"
    # An agent whose quota is used up (missing from the quota list) is never suggested.
    assert worker_requests.suggest(choices[:2], scores={"opus": 5.0}, quota=[{"agent": "codex", "left": 5.0}]) == {
        "agent": "codex", "model": "", "effort": ""}
    # A chat in Confirm only gets the reviewed agents.
    narrow = worker_requests.within(choices, True)
    assert [c["agent"] for c in narrow] == ["opencode", "local"]
    assert worker_requests.confined("confirm") and worker_requests.confined("host") and not worker_requests.confined("full")
    assert worker_requests.suggest([], scores={}, quota=quota) is None


# ------------------------------------------------------------------ the card and Approve

def test_a_fake_answer_gives_one_card_and_a_repeated_id_one_task(env):
    ctx, client = env["ctx"], env["client"]
    tid = thread(env)
    chat = FakeChat(tid)
    rows = workers_routes.answered(ctx, chat, BLOCK)
    assert [r["rid"] for r in rows] == ["tests-login"]
    assert [e["type"] for e in chat.events] == ["worker_request"]      # the page draws its card
    card, = requests_of(env, tid)
    assert card["state"] == "open" and card["what"] == "Write the tests for the login form"
    assert "Run them with pytest -q." in card["instructions"]
    # In a work folder only the three agents that need no review, each with its real permissions.
    assert [c["agent"] for c in card["choices"]] == ["claude-code", "codex", "gemini"]
    assert all("All permissions" in c["permissions"] and "no undo" in c["permissions"] for c in card["choices"])
    assert card["suggested"]["agent"] in ("claude-code", "codex", "gemini")
    # It waits in Needs you.
    needs = client.get("/api/needs").json()
    key = f"chat-{tid}:worker-tests-login"
    assert key in needs["keys"] and any(i["key"] == key and f"thread={tid}" in i["href"] for i in needs["items"])

    # The same answer again (a reload, a resent turn): still one request.
    assert workers_routes.answered(ctx, FakeChat(tid), BLOCK) == []
    assert len(requests_of(env, tid)) == 1

    made = decide(env, tid, "tests-login", action="approve", agent="codex", model="gpt-6.2-astra")
    assert made.status_code == 200, made.text
    task_id = made.json()["task_id"]
    task = ctx.store.get(task_id)
    assert (task.chat_thread_id, task.agent, task.model, task.repo) == (tid, "codex", "gpt-6.2-astra", "folder:desk")
    assert task.title == "Write the tests for the login form"
    assert task.details.startswith("Role: tester\n\nAdd tests under tests/")
    assert made.json()["request"]["state"] == "approved" and made.json()["request"]["task_url"] == f"/tasks/{task_id}"
    # A second press, from anywhere, makes no second task.
    assert decide(env, tid, "tests-login", action="approve").status_code == 409
    assert workers_routes.telegram_answer(ctx, tid, "worker-tests-login", "approve") == "closed"
    workers_routes.answered(ctx, FakeChat(tid), BLOCK)
    assert [t.id for t in ctx.store.all()] == [task_id]
    assert key not in client.get("/api/needs").json()["keys"]
    # The worker's card is drawn where it was approved.
    metas = [m["meta"] for m in ctx.chat_history.get_thread(tid)["messages"]]
    assert f"worker:{task_id}" in metas


def test_the_block_never_chooses_and_confirm_gets_no_broader_worker(env):
    ctx = env["ctx"]
    tid = thread(env, mode="confirm")
    workers_routes.answered(ctx, FakeChat(tid, mode="confirm"), BLOCK)
    card, = requests_of(env, tid)
    # Confirm: only OpenCode or the local AI could come out of it, and a work folder takes neither.
    assert card["choices"] == [] and "Confirm" in card["reason"]
    refused = decide(env, tid, "tests-login", action="approve", agent="codex")
    assert refused.status_code == 400 and not ctx.store.all()
    assert workers_routes.telegram_answer(ctx, tid, "worker-tests-login", "approve") == "invalid"
    assert requests_of(env, tid)[0]["state"] == "open"
    # A full chat whose request was made while it was in Confirm stays narrow too.
    tid2 = thread(env, mode="full")
    workers_routes.answered(ctx, FakeChat(tid2, mode="confirm"), BLOCK)
    assert decide(env, tid2, "tests-login", action="approve", agent="claude-code").status_code == 400
    # An agent the card does not offer is refused, whatever the page sends.
    tid3 = thread(env)
    workers_routes.answered(ctx, FakeChat(tid3), BLOCK)
    assert decide(env, tid3, "tests-login", action="approve", agent="opencode").status_code == 400
    assert decide(env, tid3, "tests-login", action="explode").status_code == 400
    # Deny ends it; nothing runs.
    assert decide(env, tid3, "tests-login", action="deny").status_code == 200
    assert requests_of(env, tid3)[0]["state"] == "denied" and not ctx.store.all()
    # The page cannot write a request's line, and an unknown request is a 404.
    fake = env["client"].post(f"/api/chat-threads/{tid3}/messages", headers=env["headers"],
                              json={"role": "system", "content": "x", "meta": "worker-request:x"})
    assert fake.status_code == 400
    assert decide(env, tid3, "nope", action="deny").status_code == 404
    assert env["client"].post(f"/api/chat-threads/{tid3}/worker-requests/tests-login",
                              json={"action": "deny"}).status_code == 403


def test_limits_three_a_turn_five_waiting_and_none_from_a_managed_or_local_chat(env):
    ctx = env["ctx"]
    tid = thread(env)
    blocks = lambda ids: "\n".join(f"```worker-request\nid: {i}\nwhat: w {i}\n```" for i in ids)  # noqa: E731
    assert len(workers_routes.answered(ctx, FakeChat(tid), blocks("abcd"))) == 3
    assert len(workers_routes.answered(ctx, FakeChat(tid), blocks("efg"))) == 2    # five wait at once
    assert len(requests_of(env, tid)) == 5
    # The local model's chat has no workers, nor does an aside.
    tid_local = thread(env, agent="local")
    assert workers_routes.answered(ctx, FakeChat(tid_local, agent="local"), BLOCK) == []
    aside = FakeChat(thread(env))
    aside.read_only = True
    assert workers_routes.answered(ctx, aside, BLOCK) == []


def test_block_text_in_a_workers_output_does_nothing(env):
    ctx = env["ctx"]
    tid = thread(env)
    task = Task(id="w1", repo="folder:desk", title="Old worker", details="", agent="codex", where="local",
                created_at=time.time(), status="done", finished_at=time.time(), summary=BLOCK, chat_thread_id=tid)
    ctx.store.save(task)
    # Its result is saved in the conversation as usual (the runner's hook, or the page asking).
    listed = env["client"].get(f"/api/chat-threads/{tid}/workers").json()["workers"]
    assert listed[0]["finished"]
    assert requests_of(env, tid) == []
    # What the chat's agent would be given has the block defused.
    assert worker_requests.parse(worker_requests.defuse(listed[0]["agent_text"])) == []


def test_change_sends_his_note_to_the_agent_and_give_result_hands_it_back(env):
    client, headers, ctx = env["client"], env["headers"], env["ctx"]
    made = client.post("/api/agents", json={"agent": "opencode", "model": "local-inkling/inkling-2-mini",
                                            "effort": "low", "folder": "folder:desk", "mode": "confirm"},
                       headers=headers)
    assert made.status_code == 200, made.text
    cid = made.json()["id"]
    chat = ctx.agent_chats.get(cid)
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": "workers a a b"}, headers=headers).status_code == 202
    wait(lambda: not chat.busy and any(e["type"] == "worker_request" for e in chat.events))
    tid = chat._thread_id
    wait(lambda: len(worker_requests.for_thread(ctx.store.dir, tid)) == 2)
    assert [e["id"] for e in chat.events if e["type"] == "worker_request"] == ["a", "b"]
    # Saved after the answer, so a reload draws each card where the agent asked.
    saved = client.get(f"/api/chat-threads/{tid}").json()["messages"]
    metas = [m["meta"] for m in saved]
    assert metas[-2:] == ["worker-request:a", "worker-request:b"] and saved[-3]["role"] == "assistant"

    # Change: the note goes back to the agent as his message, with fixed framing.
    assert decide(env, tid, "a", action="change", note="").status_code == 400
    changed = decide(env, tid, "a", action="change", note="Only the happy path, please.")
    assert changed.status_code == 200, changed.text
    wait(lambda: not chat.busy and any(e["type"] == "user" and "Only the happy path" in e["text"] for e in chat.events))
    told = [e for e in chat.events if e["type"] == "user"][-1]
    assert told["text"].startswith('The owner asks for changes to your worker request "Write the tests for a"')
    assert requests_of(env, tid)[0]["state"] == "changed"

    # "Give it the result when it ends": the report reaches the agent, its blocks defused.
    worker_requests.claim(ctx.store.dir, tid, "b", "open", "approved", task_id="w9", give_result=True)
    task = Task(id="w9", repo="folder:desk", title="Tests b", details="", agent="codex", where="local",
                created_at=time.time(), status="done", finished_at=time.time(), summary="All green.\n\n" + BLOCK,
                chat_thread_id=tid)
    ctx.store.save(task)
    assert workers_routes.hand_back(ctx, task)
    wait(lambda: any(e["type"] == "user" and "Report from the worker" in e["text"] for e in chat.events))
    report = [e for e in chat.events if e["type"] == "user" and "Report from the worker" in e["text"]][-1]
    assert "All green." in report["text"] and worker_requests.parse(report["text"]) == []
    assert report["note"] == "Worker result: Tests b"
    # Without the box ticked nothing is handed back.
    worker_requests.claim(ctx.store.dir, tid, "a", "changed", "approved", task_id="w8")
    assert not workers_routes.hand_back(ctx, Task(id="w8", repo="folder:desk", title="x", details="", agent="codex",
                                                  where="local", created_at=1, status="done", chat_thread_id=tid))


# ------------------------------------------------------------------ Stop and delete

def test_stop_with_two_running_workers_cancels_two(env):
    client, headers, ctx = env["client"], env["headers"], env["ctx"]
    made = client.post("/api/agents", json={"agent": "opencode", "model": "local-inkling/inkling-2-mini",
                                            "effort": "low", "folder": "folder:desk", "mode": "confirm"},
                       headers=headers)
    cid = made.json()["id"]
    chat = ctx.agent_chats.get(cid)
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": "hola"}, headers=headers).status_code == 202
    wait(lambda: not chat.busy)
    tid = chat._thread_id
    for title in ("Uno", "Dos"):
        r = client.post(f"/api/chat-threads/{tid}/workers", headers=headers,
                        json={"title": title, "details": "x", "agent": "codex", "model": "gpt-6.2-astra"})
        assert r.status_code == 201, r.text
    wait(lambda: any(t.status == "running" for t in ctx.store.for_thread(tid)))
    # Plain Stop leaves them running; with the box ticked it cancels both.
    assert client.post(f"/api/agents/{cid}/cancel", headers=headers).json()["workers_cancelled"] == 0
    assert all(not t.finished for t in ctx.store.for_thread(tid))
    stopped = client.post(f"/api/agents/{cid}/cancel?workers=1", headers=headers).json()
    assert stopped["workers_cancelled"] == 2
    wait(lambda: all(t.status == "cancelled" for t in ctx.store.for_thread(tid)))


def test_delete_can_cancel_the_workers_and_ends_its_requests(env):
    client, headers, ctx = env["client"], env["headers"], env["ctx"]
    tid = thread(env)
    workers_routes.answered(ctx, FakeChat(tid), BLOCK)
    r = client.post(f"/api/chat-threads/{tid}/workers", headers=headers,
                    json={"title": "Uno", "details": "x", "agent": "codex", "model": "gpt-6.2-astra"})
    assert r.status_code == 201
    gone = client.delete(f"/api/chat-threads/{tid}?workers=1", headers=headers)
    assert gone.status_code == 200 and gone.json()["workers_cancelled"] == 1
    assert worker_requests.for_thread(ctx.store.dir, tid) == []
    assert f"chat-{tid}:worker-tests-login" not in client.get("/api/needs").json()["keys"]


# ------------------------------------------------------------------ Telegram

TOKEN, OWNER = "123:abc", "777"


def _press(data, chat=OWNER):
    return {"callback_query": {"id": "cb", "data": data, "from": {"id": int(chat)},
                               "message": {"message_id": 42, "chat": {"id": int(chat)}, "text": "W"}}}


def test_telegram_approve_and_deny_are_bound_to_one_request():
    decided = []

    def handler(request):
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    approvals = TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat=lambda _c: None,
                                  on_worker=lambda tid, rid, action: decided.append((tid, rid, action)) or "ok",
                                  client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
                                  run_async=lambda job: job())
    [[approve, deny]] = approvals.worker_buttons("th1", "worker-tests-login")["inline_keyboard"]
    assert approve["text"].endswith("Approve") and deny["text"].endswith("Deny")
    assert approve["callback_data"].startswith("w:") and len(approve["callback_data"]) <= 64
    approvals.question_sent("th1", "worker-tests-login", 42, "W")
    sent = []
    with httpx.Client(transport=httpx.MockTransport(
            lambda r: sent.append(json.loads(r.content.decode())) or httpx.Response(200, json={"ok": True}))) as client:
        # Another kind's prefix, another chat, and a replay are refused.
        assert approvals.handle_update(client, _press("p:" + approve["callback_data"][2:])) == UNKNOWN
        assert approvals.handle_update(client, _press(approve["callback_data"], chat="999")) == "ignored"
        assert approvals.handle_update(client, _press(approve["callback_data"])) == ANSWERED_HERE
        assert approvals.handle_update(client, _press(deny["callback_data"])) == UNKNOWN   # burnt with it
    assert decided == [("th1", "worker-tests-login", "approve")]
    assert any("Approved" in str(body.get("text", "")) for body in sent)
    assert approvals.waiting() == 0
    # Without the hook there are no buttons.
    assert TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat=lambda _c: None).worker_buttons("t", "w") is None


def test_the_telegram_message_names_the_worker_and_its_permissions(env):
    notifier = env["ctx"].notifier
    info = {"thread_id": "th1", "agent": "codex", "rid": "a", "what": "Write the tests", "role": "tester",
            "instructions": "Add tests.", "folder": "Desk", "who": "Codex · Astra",
            "permissions": "All permissions, no questions, in Desk itself.", "reason": ""}
    title, body = notifier.format_worker_request(info, buttons=True)
    assert "Worker request" in title and "Codex" in title
    assert "Huo suggests: Codex · Astra" in body and "All permissions" in body and "Add tests." in body
    assert "to change it, write a note at" in body
    _, plain = notifier.format_worker_request({**info, "who": "", "reason": "No agent here."}, buttons=False)
    assert "No agent here." in plain and "Decide at" in plain
