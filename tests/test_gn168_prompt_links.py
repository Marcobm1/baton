"""GN-168: prompt links into chat and "Ask in chat" from Telegram failures and the share target."""

import html
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from baton import github, prompt_links
from baton.config import Settings
from baton.notify import Notifier
from baton.web import create_app
from test_notify_report import _task


@pytest.fixture
def client(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    return TestClient(create_app(Settings(data_dir=tmp_path, self_update=False, lang="en")),
                      follow_redirects=False)


def test_clean_prompt_drops_controls_and_caps():
    assert prompt_links.clean_prompt("  hi\x00 there\x07\r\nbye ") == "hi there\nbye"
    assert len(prompt_links.clean_prompt("x" * 5000)) == prompt_links.PROMPT_LIMIT


def test_href_keeps_only_known_agents_and_never_a_mode():
    href = prompt_links.chat_href("why?", agent="evil", folder="baton", base="https://h.test/")
    q = parse_qs(urlsplit(href).query)
    assert href.startswith("https://h.test/chat?")
    assert "agent" not in q and q["folder"] == ["baton"] and q["prompt"] == ["why?"]
    assert "mode" not in q


def test_chat_page_hands_the_cleaned_prompt_to_the_page_and_sends_nothing(client):
    r = client.get("/chat", params={"agent": "local", "prompt": "Explain\x00 this" + "!" * 5000})
    assert r.status_code == 200
    boot = re.search(r'id="chat-bootstrap"[^>]*>(.*?)</script>', r.text, re.S).group(1)
    assert '"linked_prompt"' in boot and "\u0000" not in boot and "\x00" not in boot
    assert "Explain this" in boot
    assert "Filled from a link" in r.text          # the note text reaches the page strings
    assert '"linked_prompt":""' in client.get("/chat").text.replace(": ", ":")


def test_telegram_failure_gets_ask_in_chat_only_with_a_public_address():
    task = _task(status="failed", summary="", pr_url="", message="Tests failed <3>")
    text = Notifier(lang="en", public_url="https://pc.ts.net/").format_task_html(task)
    href = html.unescape(re.search(r'<a href="([^"]+)">Ask in chat</a>', text).group(1))
    q = parse_qs(urlsplit(href).query)
    assert href.startswith("https://pc.ts.net/chat?") and "Tests failed <3>" in q["prompt"][0]
    assert len(q["prompt"][0]) <= prompt_links.TELEGRAM_LIMIT
    assert "Ask in chat" not in Notifier(lang="en").format_task_html(task)
    assert "Ask in chat" not in Notifier(lang="en", public_url="https://pc.ts.net").format_task_html(_task())


def test_share_target_offers_ask_in_chat_and_the_query_cannot_forge_it(client):
    r = client.get("/share", params={"title": "Crash", "text": "on save"})
    assert 'class="ask-in-chat" href="/chat?prompt=Crash' in r.text
    assert "ask-in-chat" not in client.get("/share").text
    assert "ask-in-chat" not in client.get("/tasks/new", params={"ask_in_chat": "javascript:x"}).text
