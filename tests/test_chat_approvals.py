"""GN-83: pending chat approvals in the projects page's "Needs attention" box.

Against the fake ACP agent: a write in Confirm mode waits for the owner. The
inbox lists it (agent, waiting time, link); the link and the answer check it
again, so an answered or expired question says so instead of failing.
"""
import time
from html import unescape
from urllib.parse import parse_qs, urlparse

from baton import chat_approvals
from test_agents_chat import ES, create, env, finished, pending_permission, say, stream  # noqa: F401


def inbox(env) -> str:  # noqa: F811
    return env["client"].get("/").text


def approval_links(page: str) -> list[str]:
    return [unescape(part.split('"', 1)[0]) for part in page.split('href="')[1:]
            if part.startswith("/approvals/")]


def test_a_pending_approval_is_listed_with_agent_waiting_time_and_link(env):  # noqa: F811
    assert "attn-approval" not in inbox(env)
    cid = create(env).json()["id"]
    chat = say(env, cid, "write a.txt listed")
    perm = pending_permission(chat)

    page = inbox(env)
    assert ES["needs_attention"] in page and "attn-approval" in page
    assert ES["attn_approval"] in page and "<strong>OpenCode</strong>" in page
    assert ES["attn_waiting"].format(time="&lt;1m") in page
    assert 'data-remaining="' in page and ES["attn_left"] in page
    [link] = approval_links(page)
    assert link.startswith(f"/approvals/{cid}/{perm['id']}?")
    thread = chat._thread_id
    assert parse_qs(urlparse(link).query) == {"agent": ["opencode"], "thread": [thread]}

    # What the inbox reads: the question's title, folder and how long it has waited.
    [item] = chat_approvals.pending(env["chats"].open_chats(), now=time.time() + 125)
    assert item["agent_label"] == "OpenCode" and item["id"] == perm["id"]
    assert item["title"] == perm["title"] and item["folder"] == chat.folder_label
    assert 125 <= item["waiting"] < 130

    # Opened while it still waits: straight to the thread, where its buttons are.
    r = env["client"].get(link, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/chat?agent=opencode&thread={thread}"
    env["client"].post(f"/api/agents/{cid}/permission", json={"id": perm["id"], "allow": False},
                       headers=env["headers"])
    finished(chat)


def test_an_answered_approval_leaves_the_inbox_and_says_already_answered(env):  # noqa: F811
    client, headers = env["client"], env["headers"]
    cid = create(env).json()["id"]
    chat = say(env, cid, "write b.txt answered")
    perm = pending_permission(chat)
    [link] = approval_links(inbox(env))

    assert client.post(f"/api/agents/{cid}/permission", json={"id": perm["id"], "allow": True},
                       headers=headers).status_code == 200
    finished(chat)
    assert "attn-approval" not in inbox(env)
    assert chat_approvals.state(chat, perm["id"]) == chat_approvals.ANSWERED

    # A second answer (another device, a stale page) is told it was already answered.
    again = client.post(f"/api/agents/{cid}/permission", json={"id": perm["id"], "allow": False},
                        headers=headers)
    assert again.status_code == 409 and again.json()["detail"] == ES["ag_already_answered"]
    # So is the old link from the inbox: the thread, with a notice.
    r = client.get(link, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == f"/chat?agent=opencode&thread={chat._thread_id}&approval=answered"
    page = client.get(r.headers["location"]).text
    assert 'data-approval-notice="answered"' in page and ES["ag_approval_answered"] in page


def test_an_expired_approval_leaves_the_inbox_and_says_expired(env):  # noqa: F811
    env["chats"].permission_timeout = 0.3
    client, headers = env["client"], env["headers"]
    cid = create(env).json()["id"]
    chat = say(env, cid, "write late.txt expired")
    perm = next(e for e in stream(env, cid) if e["type"] == "permission")
    finished(chat)                                    # denied by its timer
    assert "attn-approval" not in inbox(env)
    assert chat_approvals.state(chat, perm["id"]) == chat_approvals.EXPIRED

    r = client.post(f"/api/agents/{cid}/permission", json={"id": perm["id"], "allow": True}, headers=headers)
    assert r.status_code == 404 and r.json()["detail"] == ES["ag_expired"]
    link = f"/approvals/{cid}/{perm['id']}?agent=opencode&thread={chat._thread_id}"
    r = client.get(link, follow_redirects=False)
    assert r.headers["location"].endswith("&approval=expired")
    page = client.get(r.headers["location"]).text
    assert ES["ag_approval_expired"] in page


def test_a_closed_conversation_s_approval_is_expired(env):  # noqa: F811
    client, headers = env["client"], env["headers"]
    cid = create(env).json()["id"]
    chat = say(env, cid, "write c.txt closed")
    perm = pending_permission(chat)
    thread = chat._thread_id
    assert client.post(f"/api/agents/{cid}/close", headers=headers).status_code == 200
    assert "attn-approval" not in inbox(env)

    # The conversation is gone: the link's own agent and thread say where to go.
    r = client.get(f"/approvals/{cid}/{perm['id']}?agent=opencode&thread={thread}", follow_redirects=False)
    assert r.headers["location"] == f"/chat?agent=opencode&thread={thread}&approval=expired"
    # A made-up agent goes nowhere outside the chat page, and an unknown notice is ignored.
    r = client.get(f"/approvals/{cid}/{perm['id']}?agent=evil&thread=x", follow_redirects=False)
    assert r.headers["location"] == "/chat?approval=expired"
    assert "data-approval-notice" not in client.get("/chat?approval=<b>").text
