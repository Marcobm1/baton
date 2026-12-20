"""TL-12: toasts that wait, Undo, and a tab title that says what is happening (server half).

The browser half (a fake clock, a hidden page, Undo on Later and Mark all seen) is in
tests/test_tl12_toasts_browser.py."""
from __future__ import annotations

import re
import time
from pathlib import Path

from baton import task_card
from test_task_rows import EN, ES, _row, _task, app  # noqa: F401  (app is a fixture)

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "baton" / "static"
PR = "https://github.com/u/demo/pull/7"
KNOWN = {"ok", "bad", "info"}


def _sources():
    for path in sorted([*STATIC.glob("*.js"), *(ROOT / "baton" / "templates").glob("*.html")]):
        yield path, path.read_text(encoding="utf-8")


def test_every_toast_call_uses_a_known_kind():
    """`notify.js` knows ok, bad and info; anything else used to show as plain information."""
    calls = 0
    for path, text in _sources():
        for match in re.finditer(r"\.toast\(", text):
            calls += 1
            # The options of one call: up to its first closing "})" (none of them nest one).
            chunk = text[match.end():text.find("})", match.end()) + 2]
            for kind in re.findall(r"""\bkind\s*:\s*["']([^"']+)["']""", chunk):
                assert kind in KNOWN, f"{path.name}: toast kind {kind!r}"
    assert calls >= 10
    # forms.js passes the kind through a helper: its callers name known kinds too.
    forms = (STATIC / "forms.js").read_text(encoding="utf-8")
    assert set(re.findall(r"""\btoast\([^;]*?,\s*["'](\w+)["']\)""", forms)) <= KNOWN
    assert "error" not in re.findall(r"""kind\s*:\s*["'](\w+)""", (STATIC / "needs-you.js").read_text("utf-8"))


def test_notify_counts_visible_time_and_stacks_three():
    js = (STATIC / "notify.js").read_text(encoding="utf-8")
    assert "var MAX = 3" in js and "document.hidden" in js
    assert "mouseenter" in js and "focusin" in js and "undo: undo" in js


def test_task_page_title_says_running_or_your_turn(app):  # noqa: F811
    client, store = app("en")
    store.save_many([
        _task("run", title="Build the page", status="running", started_at=time.time() - 60),
        _task("pr", title="Open the PR", status="done", finished_at=time.time(), pr_url=PR),
        _task("plain", title="Plain one", status="done", finished_at=time.time()),
    ])
    title = lambda tid: re.search(r"<title>(.*?)</title>", client.get(f"/tasks/{tid}").text, re.S).group(1)  # noqa: E731
    assert title("run").startswith(f"{EN['th_st_running']} · Build the page · ")
    assert title("pr").startswith(f"{EN['your_turn']} · Open the PR · ")
    assert title("plain").startswith("Plain one · ")


def test_spanish_title(app):  # noqa: F811
    client, store = app("es")
    store.save(_task("pr", title="Abrir", status="done", finished_at=time.time(), pr_url=PR))
    assert f"<title>{ES['your_turn']} · Abrir · " in client.get("/tasks/pr").text


def test_rows_carry_their_age_for_the_ticking_time(app):  # noqa: F811
    client, store = app("en")
    store.save(_task("old", status="done", finished_at=time.time() - 125))
    row = _row(client.get("/tasks").text, "Task old")
    age = int(re.search(r'<time [^>]*data-ago="(\d+)"', row).group(1))
    assert 125 <= age < 140
    assert "2m ago" in row
    page = client.get("/tasks").text
    assert 'src="/static/ago.js' in page and f'data-ago="{EN["time_ago"]}"' in page
    assert 'data-needs-marked="Marked as seen"' in page and 'data-undo="Undo"' in page


def test_card_age_matches_relative_time():
    now = time.time()
    card = task_card.card(_task("x", status="done", finished_at=now - 3700), now, EN)
    assert card["when_age"] == 3700 and card["when_text"] == EN["time_ago"] % "1h"
    assert task_card.card(_task("y", status="queued", created_at=0), now, EN)["when_age"] == 0


def test_unseen_undoes_a_synced_seen(app):  # noqa: F811
    client, _store = app("en")
    page = client.get("/tasks").text
    csrf = re.search(r'<meta name="huo-csrf" content="([^"]+)"', page).group(1)
    headers = {"X-CSRF-Token": csrf}
    import hashlib
    key = hashlib.sha256(b"t:pr").hexdigest()
    assert client.post("/api/workspace/marks", json=[{"key": "t:pr", "action": "seen"}], headers=headers).status_code == 200
    assert client.get("/api/workspace/marks").json()[key]["seen"]
    assert client.post("/api/workspace/marks", json=[{"key": "t:pr", "action": "unseen"}], headers=headers).status_code == 200
    assert not client.get("/api/workspace/marks").json()[key]["seen"]
