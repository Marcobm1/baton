"""TL-03: every answer names the build that served it, and the page names the build
that drew it, so a page left open across a self-update can offer "New version · Reload".
The browser behaviour is in test_tl03_build_browser.py."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings

ROOT = Path(__file__).resolve().parents[1]
LIVE_JS = (ROOT / "baton" / "static" / "live.js").read_text(encoding="utf-8")
LOADER_JS = (ROOT / "baton" / "static" / "review-loader.js").read_text(encoding="utf-8")


def _client(tmp_path, monkeypatch, lang="en"):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    return TestClient(web.create_app(Settings(data_dir=tmp_path / "data", lang=lang, self_update=False)))


def test_build_id_is_the_short_commit_and_the_static_version():
    assert web.build_id("0123456789abcdef0123456789abcdef01234567", "abc123def0") == "0123456-abc123def0"
    # No git checkout (or something odd in its place): a fixed word, never raw text in a header.
    assert web.build_id("", "abc123def0") == "dev-abc123def0"
    assert web.build_id("not a sha\r\nX: 1", "abc123def0") == "dev-abc123def0"


def test_the_page_meta_equals_the_header(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    r = c.get("/tasks")
    meta = re.search(r'<meta name="huo-build" content="([^"]+)" data-label="New version · Reload"', r.text)
    assert meta, "no huo-build meta"
    assert r.headers["x-huo-build"] == meta[1]
    assert re.fullmatch(r"([0-9a-f]{7}|dev)-[0-9a-f]{10}", meta[1])
    # Static files and /healthz carry the same id; X-Huo stays (GN-118).
    for path in ("/static/live.js", "/healthz"):
        answer = c.get(path)
        assert answer.headers["x-huo-build"] == meta[1], path
        assert answer.headers["x-huo"] == "1", path


def test_the_pill_text_is_translated(tmp_path, monkeypatch):
    html = _client(tmp_path, monkeypatch, lang="es").get("/tasks").text
    assert 'data-label="Nueva versión · Recargar"' in html


def test_live_js_compares_builds_and_never_reloads_over_unsent_text():
    assert 'meta[name="huo-build"]' in LIVE_JS and 'get("X-Huo-Build")' in LIVE_JS
    # Every way Huo answers is checked: page fetches, the live refresh and /healthz probes.
    assert LIVE_JS.count("noteBuild(response);") == 3
    # The automatic reload is guarded by build in sessionStorage and by unsent text.
    reload_once = LIVE_JS[LIVE_JS.index("function reloadOnce()"):]
    reload_once = reload_once[:reload_once.index("\n  }\n")]
    assert "unsentText()" in reload_once and "sessionStorage" in reload_once
    assert reload_once.index("unsentText()") < reload_once.index("location.reload()")
    assert "reloadOnce: reloadOnce" in LIVE_JS


def test_review_loader_says_reload_to_update_when_the_build_moved():
    assert "build.outdated()" in LOADER_JS and "reloadOnce()" in LOADER_JS
    assert '"Reload to update"' in LOADER_JS and '"Recarga para actualizar"' in LOADER_JS
