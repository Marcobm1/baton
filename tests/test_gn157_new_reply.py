"""GN-157: a "New reply" dot in the chat list and "Mark unread" in the row.

The list tells the page when each chat was last answered (`answered_at`); the page keeps,
per device in localStorage, when it last showed each chat. The dot logic runs in the browser,
so here: the server field, the strings in both languages, and the wiring in the script.
"""

from __future__ import annotations

from pathlib import Path

from baton import i18n
from baton.chat_history import ChatHistory

ROOT = Path(__file__).resolve().parents[1]


def test_the_list_carries_the_time_of_the_last_answer(tmp_path: Path):
    h = ChatHistory(tmp_path)
    t = h.create_thread(agent="codex")
    h.append_message(t["id"], "user", "hello")
    assert h.list_threads()[0]["answered_at"] is None      # nobody answered yet
    h.append_message(t["id"], "assistant", "hi")
    answered = h.list_threads()[0]["answered_at"]
    assert answered and h.list_threads(query="codex")[0]["answered_at"] == answered
    h.append_message(t["id"], "user", "and again")          # the owner writing is not an answer
    assert h.list_threads()[0]["answered_at"] == answered


def test_the_strings_exist_in_both_languages_and_reach_the_page():
    for lang in ("en", "es"):
        assert i18n.STRINGS[lang]["chat_state_unread"]
        assert i18n.STRINGS[lang]["chat_mark_unread"]
    routes = (ROOT / "baton" / "routes" / "chat.py").read_text(encoding="utf-8")
    assert '"state_unread", "mark_unread"' in routes
    for name in ("agents-chat.js", "chat.js"):
        src = (ROOT / "baton" / "static" / name).read_text(encoding="utf-8")
        assert "labels: BC.listLabels(T)" in src
    common = (ROOT / "baton" / "static" / "chat-common.js").read_text(encoding="utf-8")
    assert "stateUnread: T.state_unread" in common and "markUnread: T.mark_unread" in common


def test_the_dot_is_per_device_and_yields_to_the_other_states():
    js = (ROOT / "baton" / "static" / "chat-common.js").read_text(encoding="utf-8")
    assert 'SEEN_KEY = "baton-chat-seen"' in js           # localStorage, not the server
    assert "if (!state && (isUnread(th, seenMap) || (th.back && th.id !== activeId))) state = \"unread\"" in js
    assert "seen[th.id] = -1" in js                       # Mark unread
    assert "th.answered_at" in js
    css = (ROOT / "baton" / "static" / "chat.css").read_text(encoding="utf-8")
    assert '.thread-dot[data-state="unread"]' in css
