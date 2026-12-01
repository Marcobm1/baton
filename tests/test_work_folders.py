"""Folders outside any repository where the owner lets agents work (BATON_WORK_FOLDERS)."""
import shutil
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import folder_changes, github, runner as runner_mod, web
from baton.config import Settings, parse_work_folders, work_folder_slug
from baton.i18n import strings
from baton.runner import LocalRepos, Runner
from baton.task_store import Task, TaskStore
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
    # The debate forms (session and schedule) never offer a work folder. The
    # orchestration form does on purpose (HU-03): its work runs under a mandate
    # through the policy bridge, and its lead only gets a list of file names.
    debate = page.split('id="orchestrations"')[0] + page.split('id="orchestrations"')[1].split("</section>", 1)[1]
    assert "folder:escritorio" not in debate and 'value="scratch"' in debate
    assert 'value="folder:escritorio"' in page.split('id="orchestrations"')[1].split("</section>", 1)[0]


# ---------------------------------------------------------------- tasks (GN-63)
def folder_runner(tmp_path, desktop, script, **kw):
    """A runner whose agent is a small Python script, and whose git must never run."""
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos("", ""), timeout=kw.pop("timeout", 60), local_model="", local_provider="ollama",
               git_name="B", git_email="b@x", open_pr=lambda *a: pytest.fail("a folder task opened a pull request"),
               folders=lambda: {"folder:escritorio": desktop, "folder:gone": tmp_path / "missing"})
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", script]

    def no_git(*a, **k):
        raise AssertionError(f"git was run for a folder task: {a}")
    r._git = r._write_git = no_git
    return store, r


def folder_task(tid, agent="codex", repo="folder:escritorio"):
    return Task(id=tid, repo=repo, title="Ordena", details="", agent=agent, where="local", created_at=time.time())


def ended(store, tid):
    wait(lambda: store.get(tid).finished)
    return store.get(tid)


def test_a_folder_task_works_in_the_folder_itself_and_records_what_changed(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    (desktop / "nota.txt").write_text("hola\n", encoding="utf-8")
    (desktop / "viejo.txt").write_text("x", encoding="utf-8")
    (desktop / "node_modules").mkdir()
    script = ("import os; seen = os.getcwd() + '|' + ','.join(sorted(os.listdir('.'))); open('seen.txt','w').write(seen); "
              "open('nota.txt','a').write('mas texto\\n'); os.remove('viejo.txt'); "
              "open('node_modules/ruido.js','w').write('x'); "
              "print('BATON_SUMMARY_BEGIN\\nSummary: ordenado.\\nBATON_SUMMARY_END')")
    store, r = folder_runner(tmp_path, desktop, script)
    r.submit(folder_task("f1"))
    done = ended(store, "f1")
    assert done.status == "done", done.message
    assert done.message == ("Done in the folder itself: no branch or pull request. "
                            "Files changed: 1 created, 1 modified, 1 deleted.")
    assert done.summary == "Summary: ordenado."
    # Never treated as a worktree: no clean-up code can be handed this path.
    assert done.worktree == "" and done.branch == "" and not done.pr_url
    cwd, listing = (desktop / "seen.txt").read_text().split("|")
    assert Path(cwd) == desktop.resolve()
    assert listing == "node_modules,nota.txt,viejo.txt"       # Baton put nothing of its own in the folder
    log = store.read_log("f1")
    assert "no repository: changes cannot be undone" in log
    assert "   + seen.txt" in log and "   ~ nota.txt" in log and "   - viejo.txt" in log
    assert "ruido.js" not in log                              # noisy folders are not listed


def test_a_folder_task_that_changes_no_file_says_so(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    store, r = folder_runner(tmp_path, desktop, "print('nada')")
    r.submit(folder_task("f2", agent="claude-code"))
    done = ended(store, "f2")
    assert done.status == "no-changes" and done.message.endswith("Files changed: none.")


def test_cancelling_a_folder_task_stops_the_agent_and_leaves_the_folder_alone(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    (desktop / "nota.txt").write_text("hola\n", encoding="utf-8")
    script = "import time; open('a-medias.txt','w').write('x'); time.sleep(60)"
    store, r = folder_runner(tmp_path, desktop, script)
    r.submit(folder_task("f3"))
    wait(lambda: (desktop / "a-medias.txt").exists())
    assert r.cancel("f3")
    done = ended(store, "f3")
    assert done.status == "cancelled"
    assert "stays in the folder" in done.message and "1 created, 0 modified, 0 deleted" in done.message
    # The folder and everything in it are still there, including the half-done work.
    assert sorted(p.name for p in desktop.iterdir()) == ["a-medias.txt", "nota.txt"]


def test_a_folder_task_refuses_agents_that_need_a_review_and_missing_folders(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    store, r = folder_runner(tmp_path, desktop, "open('x.txt','w').write('x')")
    r.submit(folder_task("f4", agent="opencode"))
    assert ended(store, "f4").status == "failed" and "Only Claude Code, Codex and Gemini" in store.get("f4").message
    r.submit(folder_task("f5", repo="folder:gone"))
    assert ended(store, "f5").status == "failed" and "BATON_WORK_FOLDERS" in store.get("f5").message
    r.submit(folder_task("f6", agent="local"))
    assert ended(store, "f6").status == "failed"
    assert list(desktop.iterdir()) == []                      # none of them ran


def test_the_folder_prompt_and_command_fit_a_folder_without_git(tmp_path, monkeypatch):
    monkeypatch.setattr(runner_mod, "find_codex", lambda: "codex")
    monkeypatch.setattr(runner_mod, "find_claude", lambda: "claude")
    monkeypatch.setattr(runner_mod, "find_agy", lambda: "agy")
    r = Runner(TaskStore(tmp_path / "data"), LocalRepos("", ""), timeout=60, local_model="", local_provider="ollama",
               git_name="B", git_email="b@x", open_pr=lambda *a: "", folders=lambda: {"folder:escritorio": tmp_path})
    task = folder_task("p1")
    prompt = r._folder_prompt(task)
    assert str(tmp_path) in prompt and "nothing\nhere can be undone" in prompt and "Task: Ordena" in prompt
    instructions = prompt.replace(str(tmp_path), "", 1)
    for word in ("STATUS.md", "pull request", "worktree", ".baton-artifacts"):
        assert word not in instructions
    # Codex refuses to start outside a repository unless told it is on purpose.
    assert "--skip-git-repo-check" in r._agent_cmd(task, tmp_path)
    repo_task = Task(id="p2", repo="x/demo", title="T", details="", agent="codex", where="local", created_at=0)
    monkeypatch.setattr(r, "_prompt", lambda t: "repo prompt")
    assert "--skip-git-repo-check" not in r._agent_cmd(repo_task, tmp_path)
    # Gemini takes the prompt as an argument: it must be the folder one.
    gemini = r._agent_cmd(folder_task("p3", agent="gemini"), tmp_path)
    assert "not a git repository" in gemini[2]


def test_a_listing_that_could_not_finish_is_not_compared(tmp_path):
    for n in range(5):
        (tmp_path / f"f{n}.txt").write_text("x")
    partial = folder_changes.snapshot(tmp_path, max_files=3)
    assert not partial.complete
    # Two partial pictures would differ by accident, so nothing is claimed.
    changes = folder_changes.changes_since(partial, tmp_path)
    headline, lines = folder_changes.describe(changes)
    assert not changes.complete and headline.startswith("not recorded") and len(lines) == 1
    # The same when the folder grows past the limit while the agent works.
    whole = folder_changes.snapshot(tmp_path)
    assert whole.complete and whole.files == 5
    assert not folder_changes.changes_since(whole, tmp_path, max_files=3).complete


def test_the_record_follows_folders_and_stays_small(tmp_path, monkeypatch):
    (tmp_path / "docs" / "viejo").mkdir(parents=True)
    (tmp_path / "docs" / "a.txt").write_text("a")
    (tmp_path / "docs" / "viejo" / "b.txt").write_text("b")
    (tmp_path / "docs" / "viejo" / "c.txt").write_text("c")
    (tmp_path / "igual").mkdir()
    (tmp_path / "igual" / "d.txt").write_text("d")
    # A Unity project: its caches are rebuilt by Unity and are not listed.
    for name in ("Assets", "ProjectSettings", "Library"):
        (tmp_path / "juego" / name).mkdir(parents=True)
    (tmp_path / "juego" / "Library" / "cache.bin").write_text("x")
    (tmp_path / "juego" / "Assets" / "nivel.unity").write_text("x")
    # A folder that merely happens to be called Library is listed.
    (tmp_path / "Library").mkdir()
    (tmp_path / "Library" / "libro.txt").write_text("x")
    before = folder_changes.snapshot(tmp_path)
    assert before.complete and before.files == 6
    assert folder_changes.changes_since(before, tmp_path).any is False

    shutil.rmtree(tmp_path / "docs" / "viejo")                 # a whole folder goes away
    (tmp_path / "docs" / "a.txt").write_text("a, y mas")
    (tmp_path / "nueva" / "dentro").mkdir(parents=True)
    (tmp_path / "nueva" / "dentro" / "e.txt").write_text("e")
    (tmp_path / "juego" / "Library" / "otra.bin").write_text("x")
    (tmp_path / "Library" / "libro2.txt").write_text("x")
    changes = folder_changes.changes_since(before, tmp_path)
    assert changes.created == ["Library/libro2.txt", "nueva/dentro/e.txt"]
    assert changes.modified == ["docs/a.txt"]
    assert changes.deleted == ["docs/viejo/b.txt", "docs/viejo/c.txt"]
    assert folder_changes.describe(changes)[0] == "2 created, 1 modified, 2 deleted"

    # Thousands of new files: every one is counted, a few are kept and fewer are written.
    monkeypatch.setattr(folder_changes, "MAX_KEPT", 300)
    (tmp_path / "muchos").mkdir()
    for n in range(450):
        (tmp_path / "muchos" / f"{n:04}.txt").write_text("")
    many = folder_changes.changes_since(before, tmp_path)
    assert many.counts["created"] == 452 and len(many.created) == 300
    headline, lines = folder_changes.describe(many)
    assert headline == "452 created, 1 modified, 2 deleted"
    assert len(lines) == folder_changes.MAX_LISTED + 2 and lines[-1] == "   … and 255 more"


def test_the_task_form_offers_the_folder_and_the_server_checks_everything(env):
    client, runner = env["client"], env["app"].state.ctx.runner
    runner.agents_available = lambda: {a: "" for a in ("claude-code", "codex", "gemini", "opencode", "local")}
    runner._agent_cmd = lambda task, wt: [sys.executable, "-c", "open('hecho.txt','w').write('x')"]
    page = client.get("/tasks/new").text
    assert '<option value="folder:escritorio"' in page and "folder:no-existe" not in page
    assert "sin rama, sin PR y sin deshacer" in page          # said before sending, not after
    csrf = page.split('name="csrf" value="')[1].split('"')[0]

    def send(**form):
        data = {"repo": "folder:escritorio", "where": "local:codex", "title": "Crea hecho.txt", "csrf": csrf, **form}
        return client.post("/tasks", data=data, follow_redirects=False)

    assert send(repo="folder:no-existe").status_code == 400
    assert send(repo=str(env["desktop"])).status_code == 400  # a path is never accepted, only a key
    assert send(where="cloud").status_code == 400
    assert send(status_project_id="x/demo", status_task_id="GN-1").status_code == 400
    refused = send(where="local:opencode", oc_model=MODELS[0])
    assert refused.status_code == 303 and "error=" in refused.headers["location"]
    assert not (env["desktop"] / "hecho.txt").exists()

    created = send()
    assert created.status_code == 303, created.text
    tid = created.headers["location"].rsplit("/", 1)[1]
    store = env["app"].state.ctx.store
    done = ended(store, tid)
    assert (done.status, done.repo, done.branch, done.base) == ("done", "folder:escritorio", "", "")
    assert (env["desktop"] / "hecho.txt").exists()
    # The task pages name the folder, not its key.
    detail = client.get(f"/tasks/{tid}").text
    assert "Escritorio ·" in detail and "folder:escritorio ·" not in detail
    assert "1 created, 0 modified, 0 deleted" in detail
    assert "Escritorio" in client.get("/tasks").text
