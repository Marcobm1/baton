"""HX-68: projects from the page: add, clone, create, publish, what each one has of its own, and up to date."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from baton import agent_prefs, chat_copies, git_actions, own_settings, project_sources, projects
from baton.worktree import LocalRepos
from fake_github import ME, FakeGitHub
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx21_git_actions import _git, his  # noqa: F401
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make

NEW = "/api/chat-projects"


class Hub(FakeGitHub):
    """One that makes repositories too: each is a folder of this disk, where "github.com" of git goes."""

    def __init__(self, disk: Path, *items):
        super().__init__(*items)
        self.disk, self.public = disk, False

    def rest(self, method, path, body):
        if path == "/user":
            return httpx.Response(200, json={"login": ME})
        if (method, path) == ("POST", "/user/repos"):
            self.done.append((method, path, body))
            where = self.disk / ME / f"{body['name']}.git"
            if where.exists():
                return httpx.Response(422, json={"message": "Repository creation failed.", "errors": [{"message": "name already exists on this account"}]})
            bare(where)
            return httpx.Response(201, json={"full_name": f"{ME}/{body['name']}", "private": body["private"] and not self.public})
        return super().rest(method, path, body)


def bare(where: Path) -> Path:
    where.mkdir(parents=True)
    _git(where, "init", "-q", "--bare", "-b", "main")
    return where


@pytest.fixture
def place(huo, tmp_path, monkeypatch, his):  # noqa: F811
    """(app, client, headers, his root, the disk behind github.com). No git of these tests reaches the network."""
    app, client, headers = huo
    root, disk = tmp_path / "code", tmp_path / "github"
    root.mkdir()
    disk.mkdir()
    his.write_text(his.read_text(encoding="utf-8") + f'[url "{disk.as_uri()}/"]\n\tinsteadOf = https://github.com/\n', encoding="utf-8")
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.settings, "local_root", str(root))
    monkeypatch.setattr(ctx.settings, "github_token", "t")
    monkeypatch.setattr(ctx.runner.repos, "root", root)
    ctx.runner.repos.forget()
    ctx.clones.protocol = "file"
    # Git says the folder behind the address; Huo's own check of where a push goes has to see the address.
    named = git_actions._remote_repo
    monkeypatch.setattr(git_actions, "_remote_repo", lambda url: named(url.replace(f"{disk.as_uri()}/", "https://github.com/")))
    app.state.hub = Hub(disk).use(monkeypatch)
    return app, client, headers, root, disk


def repo_of(folder: Path, origin: str = "") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    _git(folder, "init", "-q", "-b", "main")
    (folder / "app.py").write_text("one\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", "start")
    if origin:
        _git(folder, "remote", "add", "origin", f"https://github.com/{origin}.git")
    return folder


def on_github(disk: Path, repo: str, **files: str) -> Path:
    """A repository of the invented GitHub with one commit."""
    where, work = bare(disk / f"{repo}.git"), disk / f"work-{repo.replace('/', '-')}"
    repo_of(work, repo)
    for name, text in files.items():
        (work / name).write_text(text, encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "files", "--allow-empty")
    _git(work, "push", "-q", "-u", "origin", "main")
    assert where.is_dir()
    return work


def keys(app) -> dict[str, dict]:
    return {f["key"]: f for f in app.state.ctx.chat_folders()}


# ------------------------------------------------------------------ adding a folder

def test_a_folder_is_added_only_from_inside_his(place, tmp_path):
    app, client, headers, root, _disk = place
    (root / "group/notes").mkdir(parents=True)
    repo_of(root / "group/web", "ana/web")
    (tmp_path / "secret").mkdir()
    os.symlink(tmp_path / "secret", root / "way-out")
    os.symlink(root / "group/notes", root / "way-in")
    look = lambda **q: client.get(NEW + "/browse", params={"root": "root", **q})  # noqa: E731
    seen = look().json()
    assert [f["name"] for f in seen["folders"]] == ["group", "way-in"] and not seen["here"]["can"]
    inside = look(path="group").json()
    assert [(f["name"], f["git"], f["repo"]) for f in inside["folders"]] == [("notes", False, ""), ("web", True, "ana/web")] and inside["here"]["can"]
    add = lambda path, root="root", **more: client.post(NEW + "/add", headers=headers, json={"root": root, "path": path, **more})  # noqa: E731
    for bad in ("..", "../secret", "group/../../secret", "way-out", "/etc", "group\\web", "group/web/.git"):
        assert add(bad).status_code in (403, 404) and look(path=bad).status_code in (403, 404), bad
    assert add("nothing").status_code == 404 == add("group", root="etc").status_code and add("").status_code == 403
    assert client.post(NEW + "/add", json={"root": "root", "path": "group/web"}).status_code == 403          # without the page's token
    assert add("group/web").json() == {"key": "ana/web"} and add("group/notes").json() == {"key": "_local/notes"}
    assert add("way-in").json() == {"key": "_local/notes"}                                       # the same folder by another name
    found = keys(app)
    assert found["ana/web"]["path"] == root / "group/web" and app.state.ctx.runner.repos.get("ana/web") == root / "group/web"
    assert found["_local/notes"]["kind"] == "plain" and "_local/notes" not in app.state.ctx.runner.repos.all()
    assert add("group/notes", git=True).json()["key"] == "_local/notes" and not (root / "group/notes/.git").exists()      # it was there already
    repo_of(root / "other-web", "ana/web")
    app.state.ctx.runner.repos.forget()
    assert add("other-web").status_code == 409                                                  # one folder for each repository
    # The folder becomes a way out later: it is as if it were not there.
    (root / "group/notes").rmdir()
    os.symlink(tmp_path / "secret", root / "group/notes")
    assert "_local/notes" not in keys(app)


def test_taking_out_deletes_nothing_and_a_conversation_in_it_goes_on(place):
    app, client, headers, root, _disk = place
    repo_of(root / "web", "ana/web")
    app.state.ctx.runner.repos.forget()
    change = lambda **what: client.post(NEW, headers=headers, json={"key": "ana/web", **what})  # noqa: E731
    assert change(hidden=True).json()["project"]["hidden"] and (root / "web/app.py").exists()
    assert keys(app)["ana/web"]["hidden"] and app.state.ctx.folder_choices()[-1]["key"] == "ana/web"
    page = client.get("/chat?agent=claude-code").text
    assert re.search(r'<option value="ana/web"[^>]* hidden', page)
    made = client.post("/api/agents", headers=headers, json={"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low", "folder": "ana/web", "mode": "host"})
    assert made.status_code == 200
    assert client.post(NEW + "/add", headers=headers, json={"root": "root", "path": "web"}).json() == {"key": "ana/web"} and not keys(app)["ana/web"].get("hidden")
    assert change(key="x/y", hidden=True).status_code == 404 and change(hidden="yes").status_code == 400 == change().status_code


# ------------------------------------------------------------------ cloning

def cloned(client, id_):
    one = lambda: next(c for c in client.get(NEW + "/clones").json()["clones"] if c["id"] == id_)  # noqa: E731
    _wait(lambda: one()["state"] != "running")
    return one()


def test_a_look_that_began_before_a_clone_came_is_not_kept(tmp_path):
    repos = LocalRepos(str(tmp_path), "")
    look = repos._scan

    def slow():
        found = look()
        repos._scan = look
        (tmp_path / "web/.git").mkdir(parents=True)                    # it comes while another thread was looking
        (tmp_path / "web/.git/config").write_text('[remote "origin"]\n\turl = https://github.com/ana/web.git\n', encoding="utf-8")
        repos.forget()
        return found
    repos._scan = slow
    assert repos.all() == {} and repos.all() == {"ana/web": tmp_path / "web"}
    assert repos._cache is not None


def test_only_an_address_of_github_is_an_address():
    assert [project_sources.repo_of(t) for t in ("ana/web", " https://github.com/ana/web.git ", "https://github.com/Ana/web/", "ana/.github")] == ["ana/web", "ana/web", "Ana/web", "ana/.github"]
    for bad in ("", "web", "--upload-pack=x/y", "-x/y", "ana/-web", "ana/..", "ana/.git", "ext::sh -c x/y", "file:///ana/web", "git@github.com:ana/web", "ssh://git@github.com/ana/web", "http://github.com/ana/web",
                "https://token@github.com/ana/web", "https://github.com.evil.com/ana/web", "https://github.com/ana/web/tree/main", "https://github.com/ana/web?x=1", "ana/web\n--config=x", "ana/web web", "https://gitlab.com/ana/web", None, 3):
        with pytest.raises(projects.ProjectError):
            project_sources.repo_of(bad)


def test_a_clone_runs_nothing_and_goes_on_the_list_when_it_is_whole(place, tmp_path, his, monkeypatch):  # noqa: F811
    app, client, headers, root, disk = place
    work = on_github(disk, "ana/web", **{".gitattributes": "*.bin filter=lfs\n", ".gitmodules": '[submodule "x"]\n\tpath = x\n\turl = https://github.com/ana/none.git\n'})
    ran = tmp_path / "ran"
    template = tmp_path / "template/hooks"
    template.mkdir(parents=True)
    (template / "post-checkout").write_text(f"#!/bin/sh\ntouch {ran.as_posix()}\n", encoding="utf-8")
    (template / "post-checkout").chmod(0o755)
    his.write_text(his.read_text(encoding="utf-8") + f"[init]\n\ttemplateDir = {template.parent.as_posix()}\n[core]\n\thooksPath = {template.as_posix()}\n", encoding="utf-8")
    clone = lambda repo, **more: client.post(NEW + "/clone", headers=headers, json={"repo": repo, "root": "root", "path": "", **more})  # noqa: E731
    assert client.post(NEW + "/clone", json={"repo": "ana/web", "root": "root"}).status_code == 403 and clone("ext::sh/x").status_code == 400
    assert clone("ana/web", name="../x").status_code == 400 and clone("ana/web", path="../..").status_code == 403
    commands = []
    real = project_sources.subprocess.Popen
    monkeypatch.setattr(project_sources.subprocess, "Popen", lambda args, **how: commands.append((args, how)) or real(args, **how))
    started = clone("https://github.com/ana/web")
    assert started.status_code == 202
    done = cloned(client, started.json()["id"])
    assert (done["state"], done["key"], done["large"]) == ("done", "ana/web", True) and not ran.exists()
    args, how = commands[0]
    assert args[-3:-1] == ["--", "https://github.com/ana/web.git"] and "--no-recurse-submodules" in args and how["env"]["GIT_TERMINAL_PROMPT"] == "0" and not how.get("shell")
    assert (root / "web/app.py").read_text(encoding="utf-8") == "one\n" and not (root / project_sources.MAKING).exists() and not (root / "web/.git/hooks").exists()
    assert keys(app)["ana/web"]["path"] == root / "web" and _git(root / "web", "rev-parse", "HEAD") == _git(work, "rev-parse", "HEAD")
    again = clone("ANA/web")
    assert again.status_code == 409 and again.json()["there"] == "ana/web"
    (root / "taken").mkdir()
    on_github(disk, "ana/taken")
    refused = clone("ana/taken")
    assert refused.status_code == 409 and list((root / "taken").iterdir()) == []
    assert clone("ana/taken", path="web").status_code == 409                                    # not inside a repository
    assert client.post(f"{NEW}/clones/{done['id']}/forget", headers=headers).status_code == 200 and client.get(NEW + "/clones").json()["clones"] == []


def test_https_is_all_a_clone_may_use(place):
    app, client, headers, root, disk = place
    on_github(disk, "ana/web")
    app.state.ctx.clones.protocol = "https"           # and "github.com" is a folder here
    started = client.post(NEW + "/clone", headers=headers, json={"repo": "ana/web", "root": "root"}).json()
    done = cloned(client, started["id"])
    assert done["state"] == "failed" and "'file' not allowed" in done["error"] and list(root.iterdir()) == []


def test_a_clone_that_fails_or_is_cancelled_leaves_nothing(place, monkeypatch, tmp_path):
    app, client, headers, root, disk = place
    clone = lambda repo, **more: client.post(NEW + "/clone", headers=headers, json={"repo": repo, "root": "root", **more})  # noqa: E731
    failed = cloned(client, clone("ana/none").json()["id"])
    assert failed["state"] == "failed" and failed["error"] and list(root.iterdir()) == []
    # A git that never ends, until he cancels it.
    slow = tmp_path / "slow_git.py"
    slow.write_text("import pathlib, sys, time\npathlib.Path(sys.argv[1], '.git').mkdir(parents=True)\n"
                    "sys.stderr.write('Receiving objects:  42% (42/100), 3.10 MiB | 1 MiB/s\\r')\nsys.stderr.flush()\ntime.sleep(60)\n", encoding="utf-8")
    real = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda args, *a, **k: real([sys.executable, str(slow), args[-1]] if args[0] == "git" and "clone" in args else args, *a, **k))
    one = clone("ana/web").json()
    now = lambda: next(c for c in client.get(NEW + "/clones").json()["clones"] if c["id"] == one["id"])  # noqa: E731
    _wait(lambda: now()["percent"] == 42)
    assert now()["stage"].endswith("3.10 MiB") and app.state.ctx.clones.running() and clone("ana/web").json()["id"] == one["id"]
    assert clone("ana/two").status_code == 202 and clone("ana/three").status_code == 409        # two at once
    for each in client.get(NEW + "/clones").json()["clones"]:
        assert client.post(f"{NEW}/clones/{each['id']}/cancel", headers=headers).status_code == 200
    assert cloned(client, one["id"])["state"] == "cancelled"
    _wait(lambda: not app.state.ctx.clones.running())
    assert list(root.iterdir()) == []
    # What a stop of the computer left goes at the next start, and only that.
    (root / project_sources.MAKING / "0123abcd/.git").mkdir(parents=True)
    (root / project_sources.MAKING / "mine").mkdir()
    project_sources.sweep([root])
    assert [p.name for p in (root / project_sources.MAKING).iterdir()] == ["mine"]


# ------------------------------------------------------------------ a new one, and on GitHub

def test_a_new_project_never_touches_what_is_there(place, his):  # noqa: F811
    app, client, headers, root, _disk = place
    new = lambda name, **more: client.post(NEW + "/new", headers=headers, json={"name": name, "root": "root", **more})  # noqa: E731
    made = new("Mi  Canción №1")
    assert made.status_code == 201 and made.json() == {"key": "_local/mi-cancion-no1", "note": ""}
    folder = root / "mi-cancion-no1"
    assert (folder / "README.md").read_text(encoding="utf-8") == "# Mi Canción №1\n" and _git(folder, "log", "--format=%s") == "First commit"
    assert keys(app)["_local/mi-cancion-no1"]["name"] == "Mi Canción №1" and keys(app)["_local/mi-cancion-no1"]["branch"] == "main"
    (folder / "mine.txt").write_text("x", encoding="utf-8")
    assert new("mi canción nº1").status_code == 409 and (folder / "mine.txt").exists()
    assert new("...").status_code == 400 == new("con").status_code and new("Otro", path="mi-cancion-no1").status_code == 409
    his.write_text(re.sub(r"\[user\]\n.*\n.*\n", "[user]\n\tuseConfigOnly = true\n", his.read_text(encoding="utf-8")), encoding="utf-8")
    nameless = new("Otro").json()
    assert nameless["key"] == "_local/otro" and "user.name" in nameless["note"]


def test_publishing_is_private_unless_he_says_otherwise(place):
    app, client, headers, root, disk = place
    ctx, github = app.state.ctx, app.state.hub
    key = client.post(NEW + "/new", headers=headers, json={"name": "Mi App", "root": "root"}).json()["key"]
    tid = make(ctx.chat_history, "Una", folder=key)
    client.post(NEW, headers=headers, json={"key": key, "pinned": True, "icon": {"kind": "drawn", "name": "rocket", "hue": 2}})
    ctx.notes.save(key, "- en castellano")
    look = client.get(NEW + "/publish", params={"key": key}).json()
    assert {k: look[k] for k in ("why", "account", "name", "branch", "commits", "changed")} == {"why": "", "account": ME, "name": "mi-app", "branch": "main", "commits": 1, "changed": False}
    assert github.done == []                                                                    # looking creates nothing
    publish = lambda **more: client.post(NEW + "/publish", headers=headers, json={"key": key, "name": "mi-app", **more})  # noqa: E731
    assert client.post(NEW + "/publish", json={"key": key, "name": "mi-app"}).status_code == 403 and publish(name="mi app").status_code == 400 == publish(name="../x").status_code
    done = publish(public="true")                                                                 # only `true` is yes
    assert done.status_code == 201 and done.json() == {"key": f"{ME}/mi-app", "url": f"https://github.com/{ME}/mi-app", "problem": ""}
    assert github.done == [("POST", "/user/repos", {"name": "mi-app", "private": True, "auto_init": False})]
    assert _git(disk / ME / "mi-app.git", "rev-parse", "main") == _git(root / "mi-app", "rev-parse", "HEAD")
    # What was his under the old key is under the new one.
    assert key not in keys(app) and ctx.runner.repos.get(f"{ME}/mi-app") == root / "mi-app"
    assert ctx.chat_history.get_thread(tid)["folder_key"] == f"{ME}/mi-app" and projects.pinned(ctx.settings.data_dir) == [f"{ME}/mi-app"]
    assert projects.rows(ctx.settings.data_dir)[f"{ME}/mi-app"]["icon"]["name"] == "rocket" and "castellano" in ctx.notes.read(f"{ME}/mi-app").text
    assert publish(key=f"{ME}/mi-app").status_code == 409
    other = client.post(NEW + "/new", headers=headers, json={"name": "otro", "root": "root"}).json()["key"]
    assert publish(key=other, name="mi-app").status_code == 409 and other in keys(app)          # GitHub has that name already
    assert publish(key=other, name="otro", public=True).status_code == 201 and github.done[-1][2]["private"] is False


def test_what_stops_publishing(place, monkeypatch):
    app, client, headers, root, disk = place
    github = app.state.hub
    why = lambda key: client.get(NEW + "/publish", params={"key": key}).json()  # noqa: E731
    publish = lambda key: client.post(NEW + "/publish", headers=headers, json={"key": key, "name": "web"})  # noqa: E731
    add = lambda path, **more: client.post(NEW + "/add", headers=headers, json={"root": "root", "path": path, **more}).json()["key"]  # noqa: E731
    web = repo_of(root / "web")
    key = add("web")
    (web / "deep").mkdir()
    (web / "deep/.env").write_text("KEY=1", encoding="utf-8")
    (web / "deep/.env.example").write_text("KEY=", encoding="utf-8")
    assert why(key)["why"] == "" and why(key)["changed"]                                        # it is not in a commit, so it stays here
    _git(web, "add", "-A")
    _git(web, "commit", "-qm", "oops")
    assert why(key)["why"] == "keys" and "deep/.env" in why(key)["text"] and ".env.example" not in why(key)["text"]
    _git(web, "rm", "-q", "deep/.env")
    _git(web, "commit", "-qm", "sorry")
    refused = publish(key)
    assert refused.status_code == 409 and "deep/.env" in refused.json()["detail"] and github.done == []      # the history goes too
    (root / "plain").mkdir()
    assert why(add("plain"))["why"] == "plain"
    (root / "empty").mkdir()
    assert why(add("empty", git=True))["why"] == "no_commit" and (root / "empty/.git").is_dir()
    good = repo_of(root / "good")
    key = add("good")
    chat_copies.create(app.state.ctx.settings.data_dir, key, good)
    assert why(key)["why"] == "copies"
    monkeypatch.setattr(app.state.ctx.settings, "github_token", "")
    app.state.ctx.pulls._me = (float("-inf"), "")
    repo_of(root / "last")
    assert why(add("last"))["why"] == "account"


def test_nothing_goes_to_one_that_is_not_as_he_asked(place):
    app, client, headers, root, disk = place
    app.state.hub.public = True
    repo_of(root / "web")
    key = client.post(NEW + "/add", headers=headers, json={"root": "root", "path": "web"}).json()["key"]
    said = client.post(NEW + "/publish", headers=headers, json={"key": key, "name": "web"})
    assert said.status_code == 502 and _git(root / "web", "remote") == "" and _git(disk / ME / "web.git", "for-each-ref") == ""


def test_a_push_that_fails_is_said_and_can_be_tried_again(place):
    app, client, headers, root, disk = place
    repo_of(root / "web")
    key = client.post(NEW + "/add", headers=headers, json={"root": "root", "path": "web"}).json()["key"]
    real = app.state.hub.rest
    def full(method, path, body):
        answer = real(method, path, body)
        if method == "POST":
            hook = disk / ME / "web.git/hooks/pre-receive"
            hook.parent.mkdir(exist_ok=True)
            hook.write_text("#!/bin/sh\necho 'GH013: push declined'\nexit 1\n", encoding="utf-8")
            hook.chmod(0o755)
        return answer
    app.state.hub.rest = full
    said = client.post(NEW + "/publish", headers=headers, json={"key": key, "name": "web"}).json()
    assert said["key"] == f"{ME}/web" and said["problem"]
    (disk / ME / "web.git/hooks/pre-receive").unlink()
    assert client.post("/api/workbench/git", headers=headers, json={"folder": f"{ME}/web", "action": "push"}).status_code == 200


def test_one_that_got_its_address_by_other_means_is_one_project(place):
    app, client, headers, root, _disk = place
    repo_of(root / "web")
    key = client.post(NEW + "/add", headers=headers, json={"root": "root", "path": "web"}).json()["key"]
    _git(root / "web", "remote", "add", "origin", "https://github.com/ana/web.git")
    app.state.ctx.runner.repos.forget()
    listed = {p["key"]: p for p in client.get(NEW).json()["projects"]}
    assert listed[key]["linked"] == "ana/web" and "ana/web" not in listed                       # until he says so, nothing is sent there
    assert client.post(NEW + "/link", headers=headers, json={"key": key}).json() == {"key": "ana/web"}
    assert "ana/web" in keys(app) and key not in keys(app)


# ------------------------------------------------------------------ what it has of its own

def test_more_freedom_is_only_his_to_give(place):
    app, client, headers, root, _disk = place
    repo_of(root / "web", "ana/web")
    app.state.ctx.runner.repos.forget()
    start = lambda sure=None, **what: client.post(NEW, headers=headers, json={"key": "ana/web", "start": what, **({"sure": sure} if sure is not None else {})})  # noqa: E731
    now = lambda: projects.rows(app.state.ctx.settings.data_dir).get("ana/web", {}).get("start")  # noqa: E731
    for freer in ({"mode": "full"}, {"mode": "host"}, {"asks": "edits"}, {"mode": "confirm", "asks": "auto"}):
        asked = start(**freer)
        assert asked.status_code == 409 and asked.json()["ask"] and not now()
        assert start(sure="yes", **freer).status_code == 409
    both = start(mode="host", asks="edits").json()["ask"]                                         # each thing it means is said
    assert "outside the container" in both and "without asking" in both
    assert start(sure=True, mode="full", asks="edits").json()["project"]["start"] == {"mode": "full"} == now()
    assert start(mode="full", agent="codex", model="gpt-6.2-sol").status_code == 200              # it had it already
    assert start(mode="confirm", asks="each").status_code == 200 == start().status_code and now() == {}       # less asks for nothing
    own_settings.put(app.state.ctx.settings.data_dir, "chat_asks", "edits")                       # his usual is freer: then so may this
    assert start(asks="edits").status_code == 200 and start(asks="auto").status_code == 409
    for bad in ({"agent": "x"}, {"agent": "codex", "model": "a b"}, {"mode": "yolo"}, {"place": "moon"}, {"effort": "--x"}, {"mode": 3}):
        assert start(sure=True, **bad).status_code == 400, bad


def test_the_page_starts_as_the_project_says(place):
    app, client, headers, root, _disk = place
    repo_of(root / "web", "ana/web")
    app.state.ctx.runner.repos.forget()
    client.post(NEW, headers=headers, json={"key": "ana/web", "start": {"agent": "codex", "model": "gpt-6.2-sol", "effort": "low"}})
    page = client.get("/chat", params={"folder": "ana/web"}).text
    assert 'data-agent="codex"' in page and '"starts": {"effort": "low", "model": "gpt-6.2-sol", "note": ""}' in page
    assert 'data-agent="claude-code"' in client.get("/chat", params={"folder": "ana/web", "agent": "claude-code"}).text       # what he opens by hand wins
    agent_prefs.set_on(app.state.ctx.settings.data_dir, "codex", False)                           # one he turned off is not started
    assert 'data-agent="codex"' not in client.get("/chat", params={"folder": "ana/web"}).text


def test_name_icon_and_the_beginning_of_its_branches(place, tmp_path):
    app, client, headers, root, _disk = place
    web = repo_of(root / "web", "ana/web")
    app.state.ctx.runner.repos.forget()
    (web / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", encoding="utf-8")
    (tmp_path / "x.png").write_bytes(b"\x89PNG")
    os.symlink(tmp_path / "x.png", web / "out.png")
    change = lambda **what: client.post(NEW, headers=headers, json={"key": "ana/web", **what})  # noqa: E731
    assert change(name="  La <b>web</b>\n ").json()["project"]["name"] == "La <b>web</b>"
    assert change(icon={"kind": "file", "path": "logo.svg"}).status_code == 200
    drawn = client.get(NEW + "/icon", params={"key": "ana/web", "path": "logo.svg"})
    assert drawn.headers["content-type"] == "image/svg+xml" and "sandbox" in drawn.headers["content-security-policy"] and drawn.headers["x-content-type-options"] == "nosniff"
    for bad in ({"kind": "file", "path": "../x.png"}, {"kind": "file", "path": "out.png"}, {"kind": "file", "path": "app.py"}, {"kind": "file", "path": "none.png"}, {"kind": "drawn", "name": "x"}, "x"):
        assert change(icon=bad).status_code in (400, 403, 404), bad
    assert client.get(NEW + "/icon", params={"key": "ana/web", "path": "app.py"}).status_code == 404
    assert client.get("/api/chat-threads").json()["projects"]["ana/web"] == {"name": "La <b>web</b>", "icon": {"kind": "file", "path": "logo.svg"}}
    assert change(prefix="marco/").status_code == 200
    for bad in ("-x/", "a b", "x..y", "refs:x", "/x"):
        assert change(prefix=bad).status_code == 400, bad
    copy = client.post("/api/workbench/copies", headers=headers, json={"folder": "ana/web", "hint": "Arreglar esto"}).json()
    assert copy["branch"].startswith("marco/arreglar-esto-")
    # And a copy of one that is only here, whose key is not a repository.
    repo_of(root / "solo")
    client.post(NEW + "/add", headers=headers, json={"root": "root", "path": "solo"})
    made = client.post("/api/workbench/copies", headers=headers, json={"folder": "_local/solo"}).json()
    assert made["key"].startswith("_local/solo@") and made["label"].startswith("solo (") and _git(keys(app)[made["key"]]["path"], "remote") == ""


# ------------------------------------------------------------------ up to date

def test_it_only_goes_forward_when_nothing_of_his_is_in_the_way(place, monkeypatch):
    app, client, headers, root, disk = place
    ctx, work = app.state.ctx, on_github(disk, "ana/web", **{".gitignore": ".env\n"})
    cloned(client, client.post(NEW + "/clone", headers=headers, json={"repo": "ana/web", "root": "root"}).json()["id"])
    web, head = root / "web", lambda where: _git(where, "rev-parse", "HEAD")
    def more(**files):
        for name, text in files.items():
            (work / name).write_text(text, encoding="utf-8")
        _git(work, "add", "-Af")
        _git(work, "commit", "-qm", "more")
        _git(work, "push", "-q")
    update = lambda: client.post(NEW + "/update", headers=headers, json={"key": "ana/web"})  # noqa: E731
    assert update().json()["n"] == 0
    more(new="1")
    assert update().json()["n"] == 1 and head(web) == head(work)
    more(new="2")
    (web / "mine").write_text("x", encoding="utf-8")
    assert update().status_code == 409 and head(web) != head(work)                              # one of his that git does not follow yet
    (web / "mine").unlink()
    chat = app.state.agent_chats.get(client.post("/api/agents", headers=headers, json={"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low", "folder": "ana/web", "mode": "host"}).json()["id"])
    chat.busy = True
    refused = update()
    chat.busy = False
    assert refused.status_code == 409 and head(web) != head(work)
    more(**{".env": "THEIRS=1"})
    (web / ".env").write_text("MINE=1", encoding="utf-8")                                         # git ignores it, and it is his
    assert update().status_code == 409 and (web / ".env").read_text(encoding="utf-8") == "MINE=1"
    (web / ".env").unlink()
    assert update().json()["n"] == 2 and head(web) == head(work)
    # By itself only when he turned it on, on the main branch.
    more(new="3")
    app.state.quota_tick()
    assert ctx.following.last.get("ana/web", {}).get("n") == 2
    assert client.post(NEW, headers=headers, json={"key": "ana/web", "follow": True}).status_code == 200
    app.state.quota_tick()
    _wait(lambda: head(web) == head(work))
    _wait(lambda: ctx.following.last["ana/web"]["n"] == 1)
    more(new="4")
    app.state.quota_tick()
    assert head(web) != head(work)                                                              # not every minute
    _git(web, "switch", "-qc", "mine")
    folder = keys(app)["ana/web"]
    ctx.following._look({**folder, "key": "ana/web"}) if ctx.following._lock.acquire() else None
    assert ctx.following.last["ana/web"]["why"] == "not_main" and head(web) != head(work)
    repo_of(root / "solo")
    solo = client.post(NEW + "/add", headers=headers, json={"root": "root", "path": "solo"}).json()["key"]
    assert client.post(NEW, headers=headers, json={"key": solo, "follow": True}).status_code == 409
    monkeypatch.setattr(ctx.updater, "root", web)
    assert update().status_code == 409                                                          # Huo's own updates itself


# ------------------------------------------------------------------ the page

@pytest.fixture
def tab(place, chromium):  # noqa: F811
    """A page at some width, and its errors: `open_(width, path)`."""
    browser, _expect = chromium
    pages, errors = [], []
    with chat_site(place[0]) as base:
        def open_(width: int, path: str):
            page = browser.new_page(viewport={"width": width, "height": 844})
            page.set_default_timeout(8000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base + path)
            pages.append(page)
            return page
        yield open_
        wide = [page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") for page in pages]
        for page in pages:
            page.close()
    assert errors == [] and all(wide)


def sources(page, which: str):
    """The dialog, by the keyboard: Ctrl+K, and the arrows to where one comes from."""
    page.keyboard.press("Control+k")
    page.keyboard.type("Add a project")
    page.get_by_role("dialog").get_by_text("Add a project").first.wait_for()
    page.keyboard.press("Enter")
    box = page.locator("dialog.cp[open]")
    box.get_by_role("button", name=which).wait_for()
    while which not in page.evaluate("document.activeElement.textContent"):
        page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    return box


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_adds_a_folder_dresses_it_and_takes_it_out(chromium, place, tab, width):  # noqa: F811
    _browser, expect = chromium
    app, client, _headers, root, _disk = place
    (root / "group/notes").mkdir(parents=True)
    (root / "group/notes/logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    page = tab(width, "/chat?agent=claude-code")
    expect(page.locator("[data-text]")).to_be_visible()
    box = sources(page, "A folder of this computer")
    expect(box.get_by_role("button", name="group")).to_be_visible()
    expect(box.locator(".cp-foot .btn")).to_be_disabled()
    page.keyboard.type("gro")
    page.keyboard.press("Enter")
    expect(box.locator(".cp-trail")).to_contain_text("group")
    page.keyboard.press("Escape")                                     # one step back, not out
    expect(box.locator(".cp-title")).to_have_text("Add a project")
    box.get_by_role("button", name="A folder of this computer").click()
    box.locator(".cp-list .cp-row", has_text="notes").click()         # where he was
    box.get_by_label("Start Git in it").check()
    box.get_by_role("button", name="Add notes").click()
    expect(box.locator(".cp-title")).to_have_text("notes is ready")
    assert (root / "group/notes/.git").is_dir()

    box.get_by_role("button", name="Settings").click()
    box.get_by_label("Name", exact=True).fill("Field notes")
    page.keyboard.press("Tab")
    expect(box.locator(".cp-saved")).to_have_text("Saved")
    box.get_by_role("button", name="Icon").click()
    box.get_by_role("button", name="book").click()
    expect(box.locator(".is-big svg")).to_be_visible()
    box.get_by_role("button", name="Back").click()
    expect(box.locator(".cp-title")).to_have_text("Settings of Field notes")
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    # The page has it already, with its name: in the folders of a new conversation.
    picker = page.locator("[data-oc-folder]")
    assert picker.locator('option[value="_local/notes"]').text_content() == "Field notes"

    # And from the menu of a conversation in it.
    make(app.state.ctx.chat_history, "About birds", folder="_local/notes")
    page.reload()
    line = page.locator(".thread-item", has_text="About birds")
    if width < 600:
        page.locator(".chat-main [data-sidebar-toggle], .sidebar-toggle").first.click()
    expect(line.locator(".thread-project")).to_have_text("Field notes")
    line.locator(".thread-act").click()
    page.get_by_role("menuitem", name="Project settings").click()
    expect(box.locator(".cp-title")).to_have_text("Settings of Field notes")
    page.keyboard.press("Escape")

    page.goto(page.url.split("/chat")[0] + "/settings#projects")
    row = page.locator(".cp-all > .cp-row", has_text="Field notes")
    expect(row.locator(".thread-mono svg")).to_be_visible()
    row.click()
    page.locator("dialog.cp").get_by_role("button", name="Take it out of the lists").click()
    expect(page.locator(".cp-all > .cp-row", has_text="Field notes")).to_have_count(0)
    assert keys(app)["_local/notes"]["hidden"] and (root / "group/notes/logo.png").exists()
    page.get_by_role("button", name="Undo").click()
    expect(row).to_be_visible()


@browser_only
@pytest.mark.skipif(os.name == "nt", reason="its slow git is a script of sh, which Windows does not run as git")
def test_a_clone_is_seen_cancelled_and_goes_on_behind(chromium, place, tab, tmp_path, monkeypatch):  # noqa: F811
    _browser, expect = chromium
    _app, _client, _headers, root, disk = place
    on_github(disk, "ana/web")
    go, slow = tmp_path / "go", tmp_path / "bin"
    slow.mkdir()
    (slow / "git").write_text(f'''#!/bin/sh
case "$*" in *" clone "*) printf "Receiving objects:  42%% (42/100), 3.10 MiB | 1 MiB/s\\r" >&2; while [ ! -e "{go}" ]; do sleep 0.05; done;; esac
exec "{shutil.which("git")}" "$@"
''', encoding="utf-8")
    (slow / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{slow}{os.pathsep}{os.environ['PATH']}")
    page = tab(1280, "/chat?agent=claude-code")
    expect(page.locator("[data-text]")).to_be_visible()
    box = sources(page, "From GitHub")
    box.get_by_label("Repository").fill("git@github.com:ana/web.git")
    page.keyboard.press("Enter")
    expect(box.locator(".cp-problem")).to_contain_text("Other addresses are not used")
    box.get_by_label("Repository").fill("https://github.com/ana/web")
    page.keyboard.press("Enter")
    expect(box.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "42")
    box.get_by_role("button", name="Cancel").click()
    expect(box.locator(".cp-title")).to_have_text("ana/web was cancelled")
    assert not (root / "web").exists()

    box.get_by_role("button", name="Back").last.click()
    box.get_by_role("button", name="Clone").click()
    expect(box.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "42")
    box.get_by_role("button", name="Hide").click()
    expect(page.get_by_text("ana/web is still being cloned")).to_be_visible()
    go.touch()
    ready = page.locator("[data-notify]", has_text="ana/web is ready")
    ready.get_by_role("button", name="Open").click()
    page.wait_for_url("**folder=ana%2Fweb**")
    expect(page.locator("[data-oc-folder]")).to_have_value("ana/web")
    assert (root / "web/app.py").exists()


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_a_new_one_goes_to_github_as_he_chooses(chromium, place, tab, width):  # noqa: F811
    _browser, expect = chromium
    app, _client, _headers, root, _disk = place
    page = tab(width, "/chat?agent=claude-code")
    expect(page.locator("[data-text]")).to_be_visible()
    box = sources(page, "New project")
    page.keyboard.type("Música <b>")
    expect(box.locator(".cp-hint")).to_have_text(f"Makes {root / 'musica-b'}")
    page.keyboard.press("Enter")
    expect(box.locator(".cp-title")).to_have_text("Música <b> is ready")
    box.get_by_role("button", name="Put it on GitHub").click()
    expect(box.locator(".cp-account")).to_have_text(f"github.com/{ME}/")
    expect(box.get_by_role("radio", name="Private")).to_be_checked()
    box.get_by_role("radio", name="Public").check()
    expect(box.get_by_role("button", name="Create it public and send it")).to_be_visible()
    box.get_by_role("radio", name="Private").check()
    assert app.state.hub.done == []                                   # nothing until he presses
    box.get_by_role("button", name="Create it private and send it").click()
    expect(box.locator(".cp-title")).to_have_text("It is on GitHub, private")
    assert app.state.hub.done[0][2]["private"] is True and f"{ME}/musica-b" in keys(app) and "_local/musica-b" not in keys(app)
    box.get_by_role("button", name="New conversation").click()
    page.wait_for_url(f"**folder={ME}%2Fmusica-b**")
    expect(page.locator(".chat-meta-name")).to_have_text("Música <b>")


@browser_only
def test_a_conversation_starts_as_its_project_and_his_hand_wins(chromium, place, tab):  # noqa: F811
    _browser, expect = chromium
    app, client, headers, root, _disk = place
    for name in ("web", "tool", "plain"):
        repo_of(root / name, f"ana/{name}")
    app.state.ctx.runner.repos.forget()
    start = lambda key, **what: client.post(NEW, headers=headers, json={"key": key, "sure": True, "start": what})  # noqa: E731
    assert start("ana/web", agent="claude-code", model="claude-sonnet-4-6", asks="edits", place="copy").status_code == 200
    assert start("ana/tool", agent="codex", model="gpt-6.2-sol").status_code == 200
    page = tab(1280, "/chat?agent=claude-code&folder=ana/plain")
    folder, model, mode = page.locator("[data-oc-folder]"), page.locator("[data-oc-model]"), page.locator('[data-cc-chip="mode"]')
    expect(page.locator("[data-text]")).to_be_visible()
    usual, asks = model.input_value(), mode.text_content()
    move = lambda key: folder.evaluate("(el, key) => { el.value = key; el.dispatchEvent(new Event('change', {bubbles: true})); }", key)  # noqa: E731
    move("ana/web")
    expect(model).to_have_value("claude-sonnet-4-6")
    expect(mode).not_to_have_text(asks)
    expect(page.locator('[data-copy-choice] [value="copy"]')).to_be_checked()
    move("ana/plain")                                                 # and nothing of it stays
    expect(model).to_have_value(usual)
    expect(mode).to_have_text(asks)
    expect(page.locator('[data-copy-choice] [value="folder"]')).to_be_checked()
    # What he has already chosen in this conversation is not touched.
    page.locator('[data-copy-choice] [value="copy"]').check()
    page.locator('[data-copy-choice] [value="folder"]').check()
    move("ana/web")
    expect(model).to_have_value("claude-sonnet-4-6")
    expect(page.locator('[data-copy-choice] [value="folder"]')).to_be_checked()
    # Another agent is another page, and what he had written goes along.
    page.locator("[data-text]").fill("Look at the tests")
    move("ana/tool")
    page.wait_for_url("**folder=ana%2Ftool**")
    expect(page.locator("[data-chat-root]")).to_have_attribute("data-agent", "codex")
    expect(page.locator("[data-text]")).to_have_value("Look at the tests")
    expect(model).to_have_value("gpt-6.2-sol")


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_more_freedom_is_asked_on_the_page(chromium, place, tab, width):  # noqa: F811
    _browser, expect = chromium
    app, _client, _headers, root, _disk = place
    repo_of(root / "web", "ana/web")
    app.state.ctx.runner.repos.forget()
    page = tab(width, "/settings#projects")
    row = page.locator(".cp-all > .cp-row", has_text="ana/web")
    row.click()
    box = page.locator("dialog.cp")
    perms = box.locator("[data-perms]")
    perms.select_option(label="All permissions")
    ask = box.get_by_role("alertdialog")
    expect(ask).to_contain_text("the agent asks nothing")
    expect(ask.get_by_role("button", name="Leave it as it was")).to_be_focused()
    page.keyboard.press("Enter")
    expect(ask).to_be_hidden()
    expect(perms).to_have_value("")
    perms.select_option(label="All permissions")
    ask.get_by_role("button", name="Yes, for new ones here").click()
    expect(perms).to_have_value("full|")
    assert projects.rows(app.state.ctx.settings.data_dir)["ana/web"]["start"] == {"mode": "full"}
    page.keyboard.press("Escape")
    expect(row).to_be_focused()                                       # back where he was
    expect(row).to_contain_text("All permissions")
