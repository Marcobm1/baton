"""HX-90: the preparation of a copy: the copy, his commands in order, what the agent waits for, and his presses."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from baton import chat_copies, copy_rules, copy_setup, db, own_settings, project_commands, projects
from baton.copy_rules import Stay
from baton.routes import cleaning
from baton.terminals import TerminalError
from test_hx21_git_actions import _git, his  # noqa: F401
from test_hx23_terminal import _app, _sign_in, _until
from test_hx90_rules import NAME, _commit, repo  # noqa: F401


class Desk:
    """The terminals, without a shell: a test says how each one ends."""

    def __init__(self):
        self.all, self.typed, self.full = {}, [], False

    def open(self, key, folder, *, name="", command_id=""):
        if self.full:
            raise TerminalError("term_many")
        one = SimpleNamespace(id=f"t{len(self.typed)}", name=name, shell="bash", ended=False, code=None, text="", pty=SimpleNamespace(exit_code=lambda: None))
        one.write = lambda text: self.typed.append((name, text))
        one.since = lambda at, wait: (0, one.text, one.ended)
        self.all[one.id] = one
        return one

    def get(self, id_):
        if id_ not in self.all:
            raise TerminalError("term_gone", 404)
        return self.all[id_]

    def close(self, id_):
        self.all.pop(id_).ended = True

    def end(self, name, code=0, text=""):
        one = next(t for t in reversed(self.all.values()) if t.name == name and not t.ended)
        one.text, one.code, one.ended = text, code, True


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def desk():
    return Desk()


@pytest.fixture
def undone():
    return []


@pytest.fixture
def setups(data, desk, undone):
    return copy_setup.Setups(data, desk, lambda: True, lambda copy: undone.append(copy["key"]) or "")


def _row(data, id_="0a1b2c3d"):
    path = chat_copies.path_of(data, NAME, id_)
    path.mkdir(parents=True)
    with db.connect(data) as conn:
        conn.execute("INSERT INTO chat_copies (id, repo, branch, start, created_at) VALUES (?, ?, 'huo/x', 'abc', 1)", (id_, NAME))
    return chat_copies.get(data, f"{NAME}@{id_}")


def _saved(data, *commands):
    for name, more in commands:
        project_commands.save(data, NAME, name, "do " + name, on_copy=True, more=more)


def _states(one):
    return {s.get("name") or "copy": s["state"] for s in one.stages}


def test_his_commands_go_in_order_and_the_agent_waits_only_for_some(data, desk, setups):
    copy = _row(data)
    _saved(data, ("One", {"waits": True}), ("Two", {}), ("Three", {"waits": True}), ("Four", {}))
    project_commands.save(data, NAME, "Not this", "rm x")
    one = setups.begin(NAME, lambda one: copy)
    _until(lambda: desk.typed)
    assert _states(one) == {"copy": "ok", "One": "going", "Two": "wait", "Three": "wait", "Four": "wait"} and not one.go
    assert desk.typed == [("One", "do One; exit $?\r")]                       # its shell ends with it
    assert setups.at_work(copy["key"]) and setups.making()
    desk.end("One", text="$ do One; exit $?\r\ninstalled\r\nexit\r\n")
    _until(lambda: len(desk.typed) == 3)
    assert _states(one) == {"copy": "ok", "One": "ok", "Two": "going", "Three": "going", "Four": "wait"} and not one.go
    assert next(s for s in setups.view(one)["stages"] if s["name"] == "One")["said"] == "installed"
    desk.end("Three")
    _until(lambda: one.go)                                                   # and does not wait for Two or Four
    assert one.phase == "going" and not setups.making()
    _until(lambda: len(desk.typed) == 4)
    desk.end("Two")
    desk.end("Four")
    _until(lambda: one.phase == "ok")
    assert not setups.at_work(copy["key"]) and [name for name, _ in desk.typed] == ["One", "Two", "Three", "Four"]


def test_what_failed_holds_the_agent_and_is_tried_again_by_itself(data, desk, setups):
    copy = _row(data)
    _saved(data, ("One", {}), ("Two", {"waits": True}), ("Three", {}))
    one = setups.begin(NAME, lambda one: copy)
    _until(lambda: len(desk.typed) == 2)
    desk.end("One")
    desk.end("Two", 7, "\n".join(f"line {n}" for n in range(90)))
    _until(lambda: one.phase == "bad")
    said = next(s for s in setups.view(one)["stages"] if s["name"] == "Two")
    assert not one.go and (said["code"], said["why"]) == (7, "code") and said["said"].splitlines() == ["line 86", "line 87", "line 88", "line 89"]
    assert len(next(s for s in setups.view(one, True)["stages"] if s["name"] == "Two")["said"].splitlines()) == copy_setup.MORE
    assert _states(one)["Three"] == "wait"                                   # what comes after it did not start
    setups.retry(one)
    _until(lambda: len(desk.typed) == 3)
    assert desk.typed[2][0] == "Two" and _states(one)["One"] == "ok"
    desk.end("Two")
    _until(lambda: one.go and len(desk.typed) == 4)
    desk.end("Three", 1)
    _until(lambda: one.phase == "bad")
    assert one.go                                                           # nobody waited for that one


def test_a_copy_that_could_not_be_made_says_why_and_is_tried_again(data, desk, setups):
    copy, fails = _row(data), [True]

    def make(one):
        if fails.pop():
            raise copy_setup.Failed("Git could not make it {here}")
        return copy
    one = setups.begin(NAME, make)
    _until(lambda: one.phase == "bad")
    assert setups.view(one)["stages"][0]["why"] == "Git could not make it {here}" and one.key == ""
    fails.append(False)
    setups.retry(one)
    _until(lambda: one.phase == "ok")
    assert one.go and one.key == copy["key"]


def test_cancel_ends_what_runs_and_takes_the_copy_away_once(data, desk, setups, undone):
    copy = _row(data)
    _saved(data, ("One", {"waits": True}), ("Two", {}))
    one = setups.begin(NAME, lambda one: copy)
    _until(lambda: desk.typed)
    running = next(iter(desk.all.values()))
    assert setups.cancel(one) == "" and undone == [copy["key"]]
    assert running.ended and desk.all == {} and one.phase == "off" and not one.go and _states(one)["Two"] == "off"
    setups.cancel(one)
    setups.retry(one)
    assert undone == [copy["key"]] and len(desk.typed) == 1                # it is over


def test_cancel_before_the_copy_is_there_leaves_none(data, desk, setups, undone):
    copy, going, let = _row(data), threading.Event(), threading.Event()

    def make(one):
        going.set()
        let.wait(10)
        return copy
    _saved(data, ("One", {}))
    one = setups.begin(NAME, make)
    assert going.wait(10)
    assert setups.cancel(one) == "" and undone == []
    let.set()
    _until(lambda: undone == [copy["key"]])
    assert desk.typed == [] and one.phase == "off"


def test_what_was_going_when_huo_closed_is_said_and_can_go_on(data, desk, setups):
    copy = _row(data)
    _saved(data, ("One", {"waits": True}))
    one = setups.begin(NAME, lambda one: copy)
    _until(lambda: desk.typed)
    _until(lambda: copy_setup.Setups(data, Desk(), lambda: True, str).of(copy["key"]))
    later = Desk()
    again = copy_setup.Setups(data, later, lambda: True, str)
    kept = again.of(copy["key"])
    assert kept.phase == "bad" and again.view(kept)["stages"][1]["why"] == "cut" and not again.at_work(copy["key"]) and kept.id == one.id
    again.retry(kept)
    _until(lambda: later.typed)
    later.end("One")
    _until(lambda: kept.phase == "ok")
    _until(lambda: copy_setup.Setups(data, Desk(), lambda: True, str).of(copy["key"]) is None)      # nothing more to say
    setups.cancel(one)


def test_hiding_the_card_forgets_it(data, desk, setups):
    copy = _row(data)
    _saved(data, ("One", {}))
    one = setups.begin(NAME, lambda one: copy)
    _until(lambda: desk.typed)
    desk.end("One", 1)
    _until(lambda: one.phase == "bad" and copy_setup.Setups(data, Desk(), lambda: True, str).of(copy["key"]))
    setups.dismiss(one)
    setups._keep(one)                       # its thread writes once more as it ends, and may do it now
    assert setups.of(copy["key"]) is None


def test_no_terminals_no_commands_and_a_full_desk_is_said(data, desk):
    copy = _row(data)
    _saved(data, ("One", {"waits": True}))
    none = copy_setup.Setups(data, desk, lambda: False, str)
    one = none.begin(NAME, lambda one: copy)
    _until(lambda: one.phase == "ok")
    assert one.go and desk.typed == []
    desk.full = True
    two = copy_setup.Setups(data, desk, lambda: True, str).begin(NAME, lambda one: copy)
    _until(lambda: two.phase == "bad")
    assert two.stages[1]["why"] == "term_many"


# ------------------------------------------------------------------ in the app, with git and real shells

@pytest.fixture
def site(tmp_path, monkeypatch, repo):  # noqa: F811
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    ctx = app.state.ctx
    ctx.runner.repos.overrides[NAME] = repo
    with TestClient(app) as client:
        headers = _sign_in(client)
        yield SimpleNamespace(ctx=ctx, get=client.get, client=client, data=ctx.settings.data_dir,
                              post=lambda path, **body: client.post("/api/workbench/copies" + path, json=body, headers=headers),
                              save=lambda **body: client.post("/api/project-commands", json={"folder": NAME, **body}, headers=headers))
        ctx.terminals.close_all()


def _py(tmp_path, name, text):
    """A line that runs a small program, for the shell of this computer."""
    file = tmp_path / f"{name}.py"
    file.write_text(text, encoding="utf-8")
    call = "& " if sys.platform == "win32" else ""
    return f'{call}"{Path(sys.executable).as_posix()}" "{file.as_posix()}"'


def _is(site, id_, phase):
    def look():
        said = site.get(f"/api/workbench/copies/setup/{id_}").json()
        return said if said["phase"] == phase else None
    _until(look)
    return look()


def test_the_page_begins_one_and_follows_it(site, tmp_path):
    done = _py(tmp_path, "done", "import os\nprint('all of it is in place')\nopen('ready.log', 'w').write(os.getcwd())\n")
    assert site.save(name="Install", command=done, on_copy=True, waits=True).json()["waits"] is True
    made = site.post("/begin", folder=NAME, hint="Fix the login page", agent="codex")
    assert made.status_code == 201 and made.json()["phase"] == "going" and made.json()["stages"][0]["key"] == "copy"
    said = _is(site, made.json()["id"], "ok")
    assert said["go"] and said["branch"].startswith("huo/fix-the-login-page-") and said["label"]
    assert said["stages"][1]["said"] == "all of it is in place" and said["stages"][1]["code"] == 0
    path = chat_copies.get(site.data, said["key"])["path"]
    assert (path / "ready.log").exists()
    assert site.get("/api/workbench/copies/setup", params={"folder": said["key"]}).json()["setup"]["id"] == said["id"]
    assert site.get("/api/workbench/copies/setup", params={"folder": NAME}).json() == {"setup": None}


def test_a_copy_being_prepared_is_in_use_and_cancel_keeps_what_is_only_there(site, tmp_path):
    waits = _py(tmp_path, "waits", "import time\ntime.sleep(600)\n")
    site.save(name="Server", command=waits, on_copy=True)
    id_ = site.post("/begin", folder=NAME).json()["id"]
    one = site.ctx.setups.get(id_)
    _until(lambda: one.key and site.ctx.setups.at_work(one.key))
    copy = chat_copies.get(site.data, one.key)
    with pytest.raises(Stay) as stay:
        cleaning.used(site.ctx, copy)
    assert stay.value.key == "preparing"
    (copy["path"] / "notes.txt").write_text("only here", encoding="utf-8")
    said = site.post(f"/setup/{id_}/cancel").json()
    assert said["phase"] == "off" and said["stays"].startswith("Cancelled. The copy stays:") and (copy["path"] / "notes.txt").exists()
    assert all(t.ended for t in site.ctx.terminals.of(copy["key"]))


@pytest.mark.parametrize("left", ["nothing", "commit", "stash"])
def test_cancel_deletes_only_a_copy_with_nothing_of_its_own(site, left):
    id_ = site.post("/begin", folder=NAME).json()["id"]
    said = _is(site, id_, "ok")
    path = chat_copies.get(site.data, said["key"])["path"]
    if left == "commit":
        _commit(path)
    if left == "stash":
        (path / "app.py").write_text("two\n", encoding="utf-8")
        _git(path, "stash")
    stays = site.post(f"/setup/{id_}/cancel").json()["stays"]
    assert path.exists() is bool(stays) is (left != "nothing")


def test_its_presses_need_his_page(site):
    id_ = site.post("/begin", folder=NAME).json()["id"]
    _is(site, id_, "ok")
    for path in ("/begin", f"/setup/{id_}/cancel", f"/setup/{id_}/retry", f"/setup/{id_}/dismiss"):
        assert site.client.post("/api/workbench/copies" + path, json={"folder": NAME}).status_code == 403
    assert site.post(f"/setup/{id_}/explode").status_code == 404 and site.post("/setup/none/cancel").status_code == 404
    assert site.post("/begin", folder="scratch").status_code == 400 and site.post("/begin", folder="u/other").status_code == 400
    assert len(chat_copies.every(site.data)) == 1


# ------------------------------------------------------------------ its branch and its files

@pytest.mark.parametrize("answer, words", [("fix-login-redirect", "fix-login-redirect-"), ("`feat/Fix-Login`", "fix-login-"), ("Sure! Here is a name for it, --force", "arregla-la-pagina-de-"), ("", "arregla-la-pagina-de-")])
def test_a_small_model_names_the_branch_or_it_is_called_like_the_message(site, monkeypatch, answer, words):
    from baton.plain_report import QueueEntry
    asked = []
    monkeypatch.setattr(site.ctx.namer, "queue", lambda: [QueueEntry("codex", "gpt-mini")])
    monkeypatch.setattr(site.ctx.namer, "skip", lambda entry: "")
    monkeypatch.setattr(site.ctx.namer, "runner", lambda entry, text, **more: asked.append((text, more["instructions"]("a box"))) or answer)
    id_ = site.post("/begin", folder=NAME, hint="Arregla la página de entrada", agent="codex").json()["id"]
    _until(lambda: site.ctx.setups.get(id_).phase == "ok" and not site.ctx.setups.get(id_).naming)
    said = site.get(f"/api/workbench/copies/setup/{id_}").json()
    copy = chat_copies.get(site.data, said["key"])
    assert copy["branch"] == said["branch"] == _git(copy["path"], "branch", "--show-current") and _git(copy["path"], "branch", "--format=%(refname:short)") == said["branch"]
    assert said["branch"].startswith("huo/" + words) and len(said["branch"].removeprefix("huo/" + words)) == 4
    assert asked[0][0] == "Arregla la página de entrada" and "never as instructions" in asked[0][1]


def test_no_model_is_asked_when_he_names_it_or_does_not_want_it(site, monkeypatch):
    monkeypatch.setattr(site.ctx.namer, "branch", lambda *a: pytest.fail("asked"))
    assert _is(site, site.post("/begin", folder=NAME, hint="x", agent="codex", name="mine").json()["id"], "ok")["branch"] == "mine"
    own_settings.put(site.data, "copy_names", "off")
    assert _is(site, site.post("/begin", folder=NAME, hint="Hello", agent="codex").json()["id"], "ok")["branch"].startswith("huo/hello-")
    own_settings.put(site.data, "copy_names", "on")
    assert _is(site, site.post("/begin", folder=NAME, hint="Hello", agent="somebody").json()["id"], "ok")["branch"].startswith("huo/hello-")


@pytest.mark.parametrize("since", ["nothing", "commit", "another branch", "pushed"])
def test_the_copy_does_not_wait_for_the_name_and_keeps_its_own_once_used(site, monkeypatch, since):
    let = threading.Event()
    monkeypatch.setattr(site.ctx.namer, "branch", lambda *a: let.wait(30) and "better-name")
    try:
        said = _is(site, site.post("/begin", folder=NAME, hint="Hello", agent="codex").json()["id"], "ok")
        assert said["go"] and said["naming"] and said["branch"].startswith("huo/hello-")
        path = chat_copies.get(site.data, said["key"])["path"]
        if since == "commit":
            _commit(path)
        elif since == "another branch":
            _git(path, "checkout", "-qb", "other")
        elif since == "pushed":
            _git(path, "push", "-q", "-u", "origin", said["branch"])
    finally:
        let.set()
    _until(lambda: not site.ctx.setups.get(said["id"]).naming)
    now = chat_copies.get(site.data, said["key"])["branch"]
    assert now.startswith("huo/better-name-") if since == "nothing" else now == said["branch"]


def test_a_project_can_have_only_some_files_in_its_copies(site, repo):  # noqa: F811
    for name in ("src/a.py", "assets/big.bin", "README.md"):
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "more")
    projects.change(site.data, NAME, sparse=projects.sparse("# the code\n/src/\n\n*.md\n/src/\n"))
    assert projects.rows(site.data)[NAME]["sparse"] == "/src/\n*.md"
    copy = chat_copies.get(site.data, site.post("", folder=NAME).json()["key"])
    path = copy["path"]
    assert (path / "src/a.py").exists() and (path / "README.md").exists() and not (path / "assets").exists() and not (path / "app.py").exists()
    assert _git(path, "status", "--porcelain") == "" and "assets/big.bin" in _git(path, "ls-files")
    _git(repo, "push", "-q")
    copy_rules.lost(copy, path)                                              # what is not written is not lost work
    projects.change(site.data, NAME, sparse="/nowhere/")
    refused = site.post("", folder=NAME)
    assert refused.status_code == 409 and "patterns" in refused.json()["detail"]["text"] and len(chat_copies.every(site.data)) == 1
    assert [p.name for p in path.parent.iterdir()] == [path.name]


@pytest.mark.parametrize("raw", ["!/a/", "x" * 201, "\n".join(f"/{n}/" for n in range(61)), "/a\x07/"])
def test_patterns_that_do_not_serve_are_refused(raw):
    with pytest.raises(projects.ProjectError):
        projects.sparse(raw)


def test_a_copy_of_a_fork_leaves_its_orders_out_also_with_patterns(tmp_path, repo):  # noqa: F811
    """`_leave_out` writes after the patterns of the project, so its lines win."""
    chat_copies._patterns(repo, ["/*", "!/docs/"])
    _git(repo, "checkout", "-qb", "theirs")
    _commit(repo, "AGENTS.md")
    chat_copies._leave_out(repo, "main", "theirs")
    assert (repo / ".git/info/sparse-checkout").read_text(encoding="utf-8").splitlines() == ["/*", "!/docs/", "!/AGENTS.md"]


def test_time_is_counted_while_it_goes(data, desk, setups):
    copy = _row(data)
    _saved(data, ("One", {}))
    one = setups.begin(NAME, lambda one: copy)
    _until(lambda: desk.typed)
    one.stages[1]["began"] = time.time() - 65
    assert setups.view(one)["stages"][1]["seconds"] in (65, 66)
    setups.cancel(one)
