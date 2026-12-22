"""HX-75: one settings page with a search box; the language at once; and Huo's log, programs, disk and charts."""

from __future__ import annotations

import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from types import SimpleNamespace

import psutil
import pytest
from fastapi.testclient import TestClient

from baton import diagnostics, own_settings, watchdog, web
from baton.config import Settings
from baton.i18n import STRINGS, strings
from baton.routes import settings as page_routes
from test_chat import csrf_of


@pytest.fixture
def app(tmp_path):
    return web.create_app(Settings(data_dir=tmp_path, self_update=False))


@pytest.fixture
def client(app):
    return TestClient(app)


def _api(client):
    return {"X-Baton-CSRF": csrf_of(client.get("/settings").text)}


# ---------------------------------------------------------------- the page

def test_every_setting_is_in_its_section_and_search_finds_it(client):
    page = client.get("/settings").text
    panels = dict(re.findall(r'data-panel="(\w+)"(.*?)(?=data-panel=|<script id="st-strings")', page, re.S))
    assert list(panels) == [key for key, _, _ in page_routes.SECTIONS]
    for row, section, name, _ in page_routes.rows():
        if row in ("agent-guard", "self-update", "brought", "own-updates_when", "own-updates_tell", "keep-awake", "own-awake_pulls"):
            continue                                    # they depend on the computer
        assert f'id="{row}"' in panels[section], row
        assert name in STRINGS["en"] and name in STRINGS["es"], name
    for key, one in own_settings.SETTINGS.items():
        assert one.group not in ("chats", "computer") or f'id="own-{key}"' in page, key
    found = client.get("/api/workspace-search?q=language").json()["settings"]
    assert found[0] == {"title": "Language", "section": "General", "href": "/settings#language"}
    # The name goes before the explanation, and all the words count.
    assert [one["href"] for one in client.get("/api/workspace-search?q=conversation width").json()["settings"]] == ["/settings#look-wide"]
    assert client.get("/api/workspace-search?q=zzzz").json()["settings"] == []


def test_the_machines_page_keeps_the_computers_and_sends_to_the_settings(client):
    page = client.get("/machines").text
    assert 'data-machine-id="local"' in page and 'action="/machines/add"' in page and 'href="/settings"' in page
    assert 'id="notify"' not in page and 'id="self-update"' not in page and "own-chat_names" not in page


def test_an_answer_drawn_at_a_form_opens_its_section(client):
    token = csrf_of(client.get("/settings").text)
    wrong = client.post("/machines/api-tokens/add", data={"csrf": token, "name": " "})
    assert wrong.status_code == 400 and 'data-open="access"' in wrong.text
    saved = client.post("/machines/own", data={"csrf": token, "key": "chat_tidy", "value": "30"}, follow_redirects=False)
    assert saved.headers["location"] == "/settings?own=chat_tidy#own-chat_tidy"
    assert "data-open" not in client.get("/settings").text


# ------------------------------------------------------------ the language

def test_the_language_changes_at_once_everywhere_and_stays(app, client, tmp_path):
    token = csrf_of(client.get("/settings").text)
    assert '<html lang="en"' in client.get("/").text
    done = client.post("/settings/language", data={"csrf": token, "language": "es"}, follow_redirects=False)
    assert done.headers["location"] == "/settings?language=saved#language"
    page = client.get("/settings").text
    assert '<html lang="es"' in page and "Buscar un ajuste" in page and '<option value="es" lang="es" selected>' in page
    ctx = app.state.ctx
    assert ctx.settings.lang == "es" and ctx.notifier.lang == "es" and ctx.t["save"] == strings("es")["save"]
    assert ctx.guard_watch.t["save"] == strings("es")["save"]
    assert "Tareas" in client.get("/tasks").text and strings("es")["agv_check"] in page and strings("en")["agv_check"] not in page
    # After a restart it goes before the one of .env, and the watchdog reads the same.
    again = web.create_app(Settings(data_dir=tmp_path, self_update=False, lang="en"))
    assert '<html lang="es"' in TestClient(again).get("/").text and watchdog._language(tmp_path) == "es"
    assert client.post("/settings/language", data={"csrf": token, "language": "xx"}).status_code == 400
    assert client.post("/settings/language", data={"csrf": "no", "language": "en"}).status_code == 403


def test_the_watchdog_falls_back_to_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("BATON_LANG", "es")
    assert watchdog._language(tmp_path / "none") == "es"
    monkeypatch.delenv("BATON_LANG")
    web.create_app(Settings(data_dir=tmp_path, self_update=False))
    assert watchdog._language(tmp_path) == "en"


# ----------------------------------------------------------------- the log

KEY = "ghp_" + "a1B2" * 9
LINES = f"""2026-12-22 10:00:00 INFO: Started
2026-12-22 10:00:01 INFO:     127.0.0.1:52000 - "GET /api/machines HTTP/1.1" 200 OK
2026-12-22 10:00:02 WARNING: The quota of Codex timed out
2026-12-22 10:00:03 ERROR: Exception in the minute tick
Traceback (most recent call last):
  File "{{home}}/baton/web.py", line 7, in tick
ValueError: {KEY}
2026-12-22 10:00:04 INFO: After it
"""


def test_the_log_comes_latest_first_whole_and_without_secrets(tmp_path):
    assert diagnostics.log_lines(tmp_path) == {"entries": [], "size": 0, "more": False}
    (tmp_path / "baton.log").write_text(LINES.replace("{home}", str(diagnostics.Path.home())), encoding="utf-8")
    entries = diagnostics.log_lines(tmp_path)["entries"]
    assert [one["at"][-2:] for one in entries] == ["04", "03", "02", "00"]          # what the page asks for is left out
    assert entries[1]["level"] == "bad" and entries[1]["text"].count("\n") == 3 and KEY not in entries[1]["text"] and "~/baton/web.py" in entries[1]["text"]
    assert [one["level"] for one in diagnostics.log_lines(tmp_path, level="warn")["entries"]] == ["bad", "warn"]
    assert [one["level"] for one in diagnostics.log_lines(tmp_path, level="bad")["entries"]] == ["bad"]
    assert len(diagnostics.log_lines(tmp_path, find="/api/machines")["entries"]) == 1          # he looks for it: there it is
    # A word of the traceback finds the whole of it, and the search does not say what a hidden key was.
    assert diagnostics.log_lines(tmp_path, find="traceback")["entries"][0]["level"] == "bad"
    assert diagnostics.log_lines(tmp_path, find=KEY[:12])["entries"] == []


def test_a_long_log_is_read_from_its_end(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostics, "READ", 4000)
    (tmp_path / "baton.log").write_text("".join(f"2026-12-22 10:00:00 INFO: line {i}\n" for i in range(900)), encoding="utf-8")
    got = diagnostics.log_lines(tmp_path, limit=20)
    assert got["entries"][0]["text"] == "line 899" and len(got["entries"]) == 20 and got["more"]
    assert all(one["text"].startswith("line ") for one in got["entries"])


def test_the_log_and_the_rest_need_the_session(tmp_path):
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, self_update=False, access_key="k" * 24)))
    for path in ("log", "programs", "storage"):
        assert client.get("/api/settings/" + path, follow_redirects=False).status_code in (401, 303), path


# ------------------------------------------------------------- the programs

def test_the_programs_are_told_by_whose_they_are_and_only_a_lost_one_ends(app, client):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        app.state.ctx.runner._procs["t-1"] = other
        got = client.get("/api/settings/programs").json()
        mine = {one["pid"]: one for one in got["mine"]}
        assert mine[other.pid]["kind"] == "task" and mine[other.pid]["href"] == "/tasks/t-1" and mine[child.pid]["kind"] == "other"
        assert got["huo"]["memory"] > 0 and len(got["top"]) <= 6
        head = _api(client)
        end = lambda pid, since: client.post("/api/settings/programs/end", json={"pid": pid, "since": since}, headers=head)      # noqa: E731
        assert end(other.pid, mine[other.pid]["since"]).status_code == 409                # a task owns it
        assert end(child.pid, mine[child.pid]["since"] - 60).status_code == 409           # the number was another program's
        assert end(psutil.Process().ppid(), 0).status_code == 409                         # Huo did not open it
        assert client.post("/api/settings/programs/end", json={"pid": child.pid, "since": mine[child.pid]["since"]}).status_code == 403
        assert child.poll() is None
        assert end(child.pid, mine[child.pid]["since"]).status_code == 200
        assert child.wait(10) is not None and other.poll() is None
    finally:
        for proc in (child, other):
            proc.kill()
            proc.wait()


# ----------------------------------------------------------- disk and charts

def test_the_disk_is_told_by_parts_and_the_database_gives_space_back(client, tmp_path):
    (tmp_path / "worktrees" / "one").mkdir(parents=True)
    (tmp_path / "worktrees" / "one" / "big.bin").write_bytes(b"x" * 300_000)
    (tmp_path / "chat-uploads").mkdir(exist_ok=True)
    (tmp_path / "chat-uploads" / "a.png").write_bytes(b"x" * 1000)
    got = client.get("/api/settings/storage").json()
    sizes = {one["key"]: one["bytes"] for one in got["parts"]}
    assert sizes["worktrees"] == 300_000 and sizes["files"] == 1000 and sizes["database"] > 0 and got["free"] > 0
    with closing(sqlite3.connect(tmp_path / "baton.sqlite3")) as conn:
        conn.execute("CREATE TABLE junk (x)")
        conn.executemany("INSERT INTO junk VALUES (?)", [("y" * 4000,)] * 400)
        conn.commit()
        conn.execute("DROP TABLE junk")
        conn.commit()
    token = csrf_of(client.get("/settings").text)
    done = client.post("/settings/compact", data={"csrf": token}, follow_redirects=False).headers["location"]
    freed = int(re.fullmatch(r"/settings\?freed=(\d+)#compact", done)[1])
    assert freed > 1_000_000 and "MB freed" in client.get(done).text


def test_a_database_in_use_says_so(client, monkeypatch):
    monkeypatch.setattr(diagnostics, "compact", lambda folder: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    token = csrf_of(client.get("/settings").text)
    assert "The database was in use" in client.post("/settings/compact", data={"csrf": token}).text


def test_a_day_is_drawn_with_its_gaps():
    now = 1_000_000.0
    samples = [{"ts": now - 86400 + i * 900 + 1, "cpu_pct": 50 if i < 48 else 100, "ram_pct": None, "gpu_pct": None, "gpu_temp_c": None} for i in range(96) if not 20 <= i < 30]
    (one,) = page_routes.chart_rows(samples, now)
    assert one["key"] == "cpu_pct" and one["now"] == "100%" and one["path"].count("M") == 2
    assert one["path"].startswith("M0.0 20.0 L2.5 20.0") and one["path"].endswith("L240.0 0.0")
    assert page_routes.chart_rows([], now) == []


def test_what_the_updates_brought_is_told_by_the_titles_of_their_pulls():
    said = ("1766000000\tMerge pull request #510 from x/y\tHX-1: a thing\n\x1e\n1765000000\tMerge branch 'a' into b\t\x1e\n1764000000\tMerge pull request #9 from x/z\t\x1e")
    updater = SimpleNamespace(running="abc", git=lambda *a: said)
    assert diagnostics.brought(updater) == [{"title": "HX-1: a thing", "number": 510, "at": 1766000000}, {"title": "Merge pull request #9 from x/z", "number": 9, "at": 1764000000}]
    assert diagnostics.brought(SimpleNamespace(running="abc")) == []


def test_the_licences_open(client):
    listed = diagnostics.licences(page_routes.STATIC)
    assert {"Lucide", "Mermaid", "xterm.js"} <= {one["name"] for one in listed}
    for one in listed:
        assert client.get(one["href"]).status_code == 200, one


def test_the_time_of_the_page_is_not_spent_on_the_programs(client):
    start = time.perf_counter()
    assert client.get("/settings").status_code == 200
    assert time.perf_counter() - start < diagnostics.SAMPLE + 4
