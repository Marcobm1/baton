"""GN-180: the mode chip offers "On this computer" next to Confirm and All permissions.

The behaviour lives in the page (HTML attributes read by agents-chat.js), so the
tests check what the server renders and sends: the third radio, never
pre-selected, even when the container is not ready; work folders marked; saved
sessions marked by where they live; the strings in both languages.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from baton import db, github, web
from baton.config import Settings
from baton.i18n import strings
from baton.web import create_app
from test_agents_phase2 import CLAUDE_CATALOG, CODEX_CATALOG


@pytest.fixture()
def env(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "find_claude", lambda: "claude")
    monkeypatch.setattr(web, "find_codex", lambda: "codex")
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    monkeypatch.setattr(
        web, "catalog",
        lambda agent: CLAUDE_CATALOG if agent == "claude-code" else (CODEX_CATALOG if agent == "codex" else {}),
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    app = create_app(Settings(
        data_dir=tmp_path / "data", lang="en", self_update=False, sandbox_image="",
        agents_sandbox_image="", chat_scratch=str(scratch), work_folders=[("Desk", str(desktop))],
    ))
    for sid, place in (("sess-host", "host"), ("sess-box", "container")):
        db.save_chat_session(tmp_path / "data", session_id=sid, agent="claude-code", folder_key="scratch",
                             folder_label="scratch", model="claude-sonnet-4-6", effort="low", title=sid, place=place)
    with TestClient(app) as client:
        yield client, app


def _radio(page: str, value: str) -> str | None:
    m = re.search(r'<input type="radio" name="ag-mode" value="%s"[^>]*>' % value, page)
    return m.group(0) if m else None


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_not_ready_still_offers_this_computer_and_never_preselects_it(env, agent):
    client, _ = env
    page = client.get(f"/chat?agent={agent}").text      # no Docker image here: not ready
    host, confirm = _radio(page, "host"), _radio(page, "confirm")
    assert host is not None and "disabled" not in host and "checked" not in host
    assert confirm is not None and "checked" in confirm
    assert 'data-container-confirm="1"' in page


def test_gemini_has_the_host_row_too_since_gn179(env):
    # GN-179 moved Gemini's (and OpenCode's) Confirm into the container as well; the
    # radios themselves are checked in tests/test_gn179_confirm_container.py.
    client, _ = env
    page = client.get("/chat?agent=gemini").text
    assert 'data-container-confirm="1"' in page


def test_work_folders_and_session_places_are_marked(env):
    client, _ = env
    page = client.get("/chat?agent=claude-code").text
    assert re.search(r'<option value="folder:desk"[^>]*data-work-folder', page)
    assert not re.search(r'<option value="scratch"[^>]*data-work-folder', page)
    host_opt = re.search(r'<option value="sess-host"[^>]*>[^<]*</option>', page).group(0)
    box_opt = re.search(r'<option value="sess-box"[^>]*>[^<]*</option>', page).group(0)
    en = strings("en")
    assert 'data-place="host"' in host_opt and en["ag_place_host"] in host_opt
    assert 'data-place="container"' in box_opt and en["ag_place_container"] in box_opt


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_page_script_gets_the_host_strings(env, lang):
    t = strings(lang)
    for key in ("ag_host", "ag_host_help", "ag_host_badge", "ag_mode_changed_host", "ag_place_host", "ag_place_container"):
        assert t[key]
    client, _ = env
    page = client.get("/chat?agent=codex").text
    assert '"host_label"' in page and '"mode_changed_host"' in page
