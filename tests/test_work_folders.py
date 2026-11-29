"""Folders outside any repository where the owner lets agents work (BATON_WORK_FOLDERS)."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings, parse_work_folders, work_folder_slug
from baton.i18n import strings
from baton.web import create_app
from test_agents_chat import FAKE_ACP, MODELS, finished, wait

ES = strings("es", "Huo")


def test_the_setting_is_a_list_of_named_folders():
    assert parse_work_folders("") == []
    assert parse_work_folders(r"Escritorio=C:\Users\me\Desktop; Docs = D:\Docs ;") == [
        ("Escritorio", r"C:\Users\me\Desktop"), ("Docs", r"D:\Docs")]
    # A bare path is named after its last part, also when the path itself has an "=".
    assert parse_work_folders("/home/me/Desktop") == [("Desktop", "/home/me/Desktop")]
    assert parse_work_folders(r"C:\a=b\Desktop") == [("Desktop", r"C:\a=b\Desktop")]
    # Two names that give the same key: the first one stays.
    assert parse_work_folders("Mi PC=/a;mi pc=/b") == [("Mi PC", "/a")]
    assert work_folder_slug("Mi Escritorio (PC)") == "mi-escritorio-pc"


@pytest.fixture
def env(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "opencode_models", lambda: MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    (desktop / "nota.txt").write_text("hola\n", encoding="utf-8")
    app = create_app(Settings(
        data_dir=tmp_path / "data", lang="es", self_update=False, sandbox_image="",
        chat_scratch=str(tmp_path / "scratch"),
        work_folders=[("Escritorio", str(desktop)), ("No existe", str(tmp_path / "missing"))]))
    app.state.agent_chats.command = lambda: [sys.executable, str(FAKE_ACP)]
    with TestClient(app) as client:
        page = client.get("/chat?agent=opencode").text
        yield {"client": client, "app": app, "desktop": desktop, "page": page,
               "headers": {"X-Baton-CSRF": page.split('data-csrf="')[1].split('"')[0]}}


def start(env, **body):
    data = {"agent": "opencode", "model": "local-inkling/inkling-2-mini", "effort": "low",
            "folder": "folder:escritorio", "mode": "confirm", **body}
    return env["client"].post("/api/agents", json=data, headers=env["headers"])


def test_the_chat_offers_the_folder_and_works_in_it_with_approvals(env):
    assert 'value="folder:escritorio"' in env["page"] and f"Escritorio ({env['desktop']})" in env["page"]
    assert "folder:no-existe" not in env["page"]              # a folder that is not there is not offered
    keys = [f["key"] for f in env["app"].state.ctx.chat_folders()]
    assert keys == ["folder:escritorio", "scratch"]

    created = start(env)
    assert created.status_code == 200, created.text
    cid = created.json()["id"]
    chat = env["app"].state.agent_chats.get(cid)
    # The fake agent refuses to start anywhere but the folder it was given.
    assert Path(chat.folder) == env["desktop"].resolve()
    # Said once at the start: nothing here can be undone from Baton.
    assert [e["key"] for e in chat.events if e["type"] == "notice"] == ["ag_work_folder"]
    assert "Huo no puede deshacer" in ES["ag_work_folder"]

    # Reading is free, as in a repository...
    r = env["client"].post(f"/api/agents/{cid}/prompt", json={"text": "read nota.txt"}, headers=env["headers"])
    assert r.status_code == 202
    finished(chat)
    assert "The file says: hola" in "".join(e["text"] for e in chat.events if e["type"] == "text")
    # ...and a write waits for the owner.
    env["client"].post(f"/api/agents/{cid}/prompt", json={"text": "write nuevo.txt x"}, headers=env["headers"])
    wait(lambda: bool(chat.pending))
    assert not (env["desktop"] / "nuevo.txt").exists()
    env["client"].post(f"/api/agents/{cid}/cancel", headers=env["headers"])
    finished(chat)
    assert not (env["desktop"] / "nuevo.txt").exists()

    # The browser cannot name a path: only a key from the list.
    assert start(env, folder=str(env["desktop"])).status_code == 400
    assert start(env, folder="folder:no-existe").status_code == 400


def test_all_permissions_is_refused_in_a_work_folder(env):
    refused = start(env, mode="full")
    assert refused.status_code == 403


def test_a_town_hall_does_not_read_work_folders(env):
    page = env["client"].get("/townhall").text
    assert "folder:escritorio" not in page and 'value="scratch"' in page
