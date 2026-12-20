"""TL-18: nothing that looks like a secret leaves for Telegram or the webhook.

Every sample is invented and built by joining pieces, so no token-shaped string
sits in the repository for a secret scanner to flag.
"""

from __future__ import annotations

import json

import httpx
import pytest

from baton.notify import Notifier
from baton.secret_scrub import HIDDEN, scrub

_ALNUM = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8s9T0"

SECRET_SAMPLES = {
    "github classic": "gh" + "p_" + _ALNUM[:36],
    "github oauth": "gh" + "o_" + _ALNUM[:36],
    "github fine-grained": "github" + "_pat_" + "11ABCDEFG0" + "_" + _ALNUM,
    "anthropic": "sk" + "-ant-api03-" + _ALNUM,
    "openai": "sk" + "-proj-" + _ALNUM,
    "aws": "AK" + "IA" + "ABCDEFGHIJ234567",
    "slack bot": "xo" + "xb-" + "1234567890-" + _ALNUM[:24],
    "slack user": "xo" + "xp-" + "1234567890-" + _ALNUM[:24],
    "tailscale": "ts" + "key-auth-" + "kAbCdEf1CNTRL-" + _ALNUM[:20],
    "jwt": "ey" + "JhbGciOiJIUzI1NiJ9." + "ey" + "JzdWIiOiIxMjM0NTY3ODkwIn0." + "dozjgNryP4J3jVmNHl0w5N",
}

PEM = ("-----BEGIN " + "RSA PRIVATE KEY-----\n" + "MIIEpAIBAAKCAQEA" + _ALNUM + "\n"
       + _ALNUM + "\n-----END " + "RSA PRIVATE KEY-----")


@pytest.mark.parametrize("name", sorted(SECRET_SAMPLES))
def test_each_token_shape_is_hidden(name):
    secret = SECRET_SAMPLES[name]
    out = scrub(f"The agent ran: curl -s {secret} && echo done")
    assert secret not in out
    assert out == f"The agent ran: curl -s {HIDDEN} && echo done"


@pytest.mark.parametrize(("text", "expected"), [
    ("Authorization: Bearer abcdefgh.ijklmnop", "Authorization: Bearer " + HIDDEN),
    ("curl -H 'Authorization: Basic dXNlcjpwYXNzd29yZA=='", "curl -H 'Authorization: Basic " + HIDDEN + "'"),
    ("header Bearer 9f8e7d6c5b4a3f2e", "header Bearer " + HIDDEN),
    ("GITHUB_TOKEN=abc123def456", "GITHUB_TOKEN=" + HIDDEN),
    ("export OPENAI_API_KEY='my secret value'", "export OPENAI_API_KEY=" + HIDDEN),
    ('DB_PASSWORD="hunter22"', "DB_PASSWORD=" + HIDDEN),
    ("client_secret=xyz789&next=1", "client_secret=" + HIDDEN + "&next=1"),
    ("SECRET_KEY=&quot;s3cr3t&quot; in HTML", "SECRET_KEY=" + HIDDEN + " in HTML"),
    ("GH_TOKEN=" + SECRET_SAMPLES["github classic"], "GH_TOKEN=" + HIDDEN),
])
def test_headers_and_assignments_keep_the_name(text, expected):
    assert scrub(text) == expected


def test_pem_block_is_hidden_whole():
    out = scrub(f"Found:\n{PEM}\nend of file")
    assert out == f"Found:\n{HIDDEN}\nend of file"


@pytest.mark.parametrize("text", [
    "",
    "Task finished: tests pass, PR https://github.com/Marcobm1/baton/pull/401",
    "baton/20261220-083844-tl-18-nothing-secret-leaves-fo-4efd3c91edfb",
    "Run the task-runner-with-a-long-hyphenated-name-here again",
    "The bearer tokens are stored by the CLI, not by Baton.",
    "max_tokens=4096 and keep_alive=true",
    "Basic authentication is off",
    "Password: unchanged; token rotation is next.",
    "<b>Done</b> <a href=\"https://example.com/x\">link</a>",
])
def test_plain_text_is_left_unchanged(text):
    assert scrub(text) == text


def test_send_sync_scrubs_title_body_html_and_webhook():
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append({"url": str(request.url), "json": json.loads(request.content.decode("utf-8"))})
        return httpx.Response(200, json={"ok": True})

    notifier = Notifier(
        telegram_bot_token="123:bot-token",
        telegram_chat_id="42",
        webhook_url="https://ntfy.example/topic",
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    key = SECRET_SAMPLES["anthropic"]
    ok, _ = notifier.send_sync(f"Approve {key}?", f"ANTHROPIC_API_KEY={key} claude -p hi",
                               telegram_html=f"<b>Approve</b> <code>{key}</code>")
    assert ok
    sent = json.dumps(calls)
    assert key not in sent
    telegram = next(c["json"] for c in calls if "api.telegram.org" in c["url"])
    webhook = next(c["json"] for c in calls if c["url"].startswith("https://ntfy.example"))
    assert telegram["text"] == f"<b>Approve</b> <code>{HIDDEN}</code>"
    assert webhook["title"] == f"Approve {HIDDEN}?"
    assert webhook["message"] == f"ANTHROPIC_API_KEY={HIDDEN} claude -p hi"

    calls.clear()
    notifier.send_sync("Plain", f"token used: {key}")
    telegram = next(c["json"] for c in calls if "api.telegram.org" in c["url"])
    assert telegram["text"] == f"Plain\ntoken used: {HIDDEN}"
