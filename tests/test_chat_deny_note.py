"""GN-167: a denial can carry the owner's note to Claude; the other agents ignore it."""
import threading

from baton import chat_claude
from baton.agent_chat import Permission


class Sent:
    def __init__(self):
        self.messages = []

    def send(self, msg):
        self.messages.append(msg)


def make_chat():
    chat = chat_claude.ClaudeChat.__new__(chat_claude.ClaudeChat)
    chat.cond = threading.Condition()
    chat.pending, chat._perm_inputs, chat.events = {}, {}, []
    chat.client = Sent()
    chat.last_active = 0.0
    chat.emit = lambda *a, **k: None
    chat.pending["p"] = Permission(id="p", rpc_id="r", allow="allow", deny="deny", expires=1e12)
    return chat


def reply(chat):
    return chat.client.messages[-1]["response"]["response"]


def test_the_note_travels_with_the_denial():
    chat = make_chat()
    assert chat.answer("p", False, note="  use\nthe  tmp folder  ")
    assert reply(chat) == {"behavior": "deny", "message": "Denied by user. The user's note: use the tmp folder"}


def test_no_note_keeps_the_old_message_and_allow_ignores_it():
    chat = make_chat()
    chat.answer("p", False)
    assert reply(chat)["message"] == "Denied by user."
    chat = make_chat()
    chat.answer("p", True, note="ignored")
    assert reply(chat)["behavior"] == "allow"


def test_a_timeout_does_not_carry_a_note_and_a_long_note_is_cut():
    chat = make_chat()
    chat.answer("p", False, "timeout", note="x")
    assert reply(chat)["message"] == "Timed out waiting for approval."
    chat = make_chat()
    chat.answer("p", False, note="y" * 900)
    assert len(reply(chat)["message"]) < 560
