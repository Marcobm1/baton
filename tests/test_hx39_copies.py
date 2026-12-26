"""HX-39: a chat in a copy of the repository: what it takes with it, what it never touches, how it goes."""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

import pytest

from baton import chat_copies, goal_check, project_commands
from baton.agents import repo_key
from baton.chat_copies import CopyError
from baton.chat_notes import Notes
from baton.chat_work import draft
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import _say, _start, env  # noqa: F401
from test_hx21_git_actions import _edit, _git, his, repo  # noqa: F401

NAME = "u/repo"


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


def _commit(folder, name="new.txt", text="x\n"):
    (folder / name).write_text(text, encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", name)


def _key(error):
    return error.value.key, error.value.words


# ------------------------------------------------------------------ the copy

def test_a_copy_is_whole_and_his_folder_stays_as_it_was(data, repo, tmp_path):  # noqa: F811
    _commit(repo, "local.txt")                              # his, not on GitHub yet
    _git(repo, "config", "user.name", "Marco here")
    _git(repo, "config", "core.sshCommand", "touch /tmp/never")
    _git(repo, "tag", "v1")
    _git(repo, "checkout", "-q", "-b", "other")              # not on GitHub, and his folder is on it
    _edit(repo)
    (repo / ".env").write_text("KEY=1\n", encoding="utf-8")
    before = (_git(repo, "status", "--porcelain"), _git(repo, "for-each-ref"), (repo / ".git/config").read_text(encoding="utf-8"))
    copy = chat_copies.create(data, NAME, repo, "¿Arregla el BOTÓN de guardar; $(rm -rf ~) en móvil?")
    path = copy["path"]
    assert re.fullmatch(r"huo/arregla-el-boton-de-[0-9a-f]{4}", copy["branch"]) and copy["key"] == f"{NAME}@{copy['id']}"
    assert path.parent == data.resolve() / "copies" and _git(path, "branch", "--format=%(refname:short)") == copy["branch"]
    assert _git(path, "rev-parse", "HEAD") == _git(repo, "rev-parse", "HEAD") and _git(path, "status", "--porcelain") == ""
    # What he has not committed stays with him, and so does a key that is only in a file.
    assert (path / "app.py").read_text(encoding="utf-8") == "one\n" and (path / "old.txt").exists() and not (path / ".env").exists()
    assert (_git(repo, "status", "--porcelain"), _git(repo, "for-each-ref"), (repo / ".git/config").read_text(encoding="utf-8")) == before
    # `origin` is GitHub and `origin/*` what he knew of it; of his settings, only plain values.
    assert _git(path, "remote", "get-url", "origin") == str(tmp_path / "hub.git")
    refs = _git(path, "for-each-ref", "--format=%(refname) %(objectname) %(symref)", "refs/heads", "refs/remotes", "refs/tags").splitlines()
    main = _git(repo, "rev-parse", "origin/main")
    assert [r.strip() for r in refs] == [f"refs/heads/{copy['branch']} {_git(repo, 'rev-parse', 'HEAD')}",
                                         f"refs/remotes/origin/HEAD {main} refs/remotes/origin/main",
                                         f"refs/remotes/origin/main {main}", f"refs/tags/v1 {_git(repo, 'rev-parse', 'v1')}"]
    assert _git(path, "config", "--local", "user.name") == "Marco here" and "sshcommand" not in _git(path, "config", "--local", "--list")
    # Its own files: nothing is a second name of one of his.
    assert all(p.stat().st_nlink == 1 for p in path.rglob("*") if p.is_file())


def test_a_password_in_the_address_does_not_travel(data, repo):  # noqa: F811
    _git(repo, "remote", "set-url", "origin", "https://marco:ghp_secret@github.com/u/repo.git")
    copy = chat_copies.create(data, NAME, repo)
    assert "ghp_secret" not in (copy["path"] / ".git/config").read_text(encoding="utf-8")
    assert _git(copy["path"], "remote", "get-url", "origin") == "https://github.com/u/repo.git"
    for told, kept in (("https://ghp_0123456789abcdef@github.com/u/repo.git", "https://github.com/u/repo.git"),
                       ("https://x-access-token@github.com/u/repo.git", "https://github.com/u/repo.git"),
                       ("https://marco@github.com/u/repo.git", "https://marco@github.com/u/repo.git")):     # which of his accounts
        assert chat_copies._without_password(told) == kept
    _git(repo, "remote", "set-url", "origin", "git@github.com:u/repo.git")
    assert _git(chat_copies.create(data, NAME, repo)["path"], "config", "remote.origin.url") == "git@github.com:u/repo.git"
    _git(repo, "remote", "remove", "origin")
    assert _git(chat_copies.create(data, NAME, repo)["path"], "remote") == ""


def test_what_cannot_be_copied_leaves_nothing(data, repo, tmp_path, monkeypatch):  # noqa: F811
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, "init", "-q")
    for source, key in ((empty, "empty"), (tmp_path / "none", "git")):
        with pytest.raises(CopyError) as error:
            chat_copies.create(data, NAME, source)
        assert error.value.key == key
    monkeypatch.setattr(chat_copies, "MAX_MB", -1)
    with pytest.raises(CopyError) as error:
        chat_copies.create(data, NAME, repo)
    assert _key(error) == ("big", {"mb": 0})
    monkeypatch.undo()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setattr(chat_copies, "MAX_COPIES", 1)
    chat_copies.create(data, NAME, repo)
    with pytest.raises(CopyError) as error:
        chat_copies.create(data, NAME, repo)
    assert _key(error) == ("many", {"n": 1}) and len(list((data / "copies").iterdir())) == 1
    for repo_name, id_ in (("repo", "0" * 8), ("u/../x", "0" * 8), ("u/repo", "../../etc"), ("u/repo", "0" * 9), ("u/repo", "zzzzzzzz")):
        with pytest.raises(CopyError, match="gone"):
            chat_copies.path_of(data, repo_name, id_)


def test_it_goes_only_when_nothing_is_lost(data, repo):  # noqa: F811
    _commit(repo, "local.txt")                              # in his folder: not only in the copy
    _git(repo, "tag", "-a", "-m", "x", "old")
    copy = chat_copies.create(data, NAME, repo)
    path, key = copy["path"], copy["key"]
    chat_copies.check(data, key)
    nothing = {"files": 0, "commits": 0, "ignored": []}

    def left():
        with pytest.raises(CopyError) as error:
            chat_copies.check(data, key)
        why, words = _key(error)
        return why, {name: value for name, value in words.items() if value != nothing[name]}

    (path / "a").mkdir()
    (path / "a" / "0.txt").write_text("x", encoding="utf-8")
    (path / "b.txt").write_text("x", encoding="utf-8")
    assert left() == ("work", {"files": 2})
    _git(path, "stash", "-u")
    assert left()[1]["commits"] >= 1 and "files" not in left()[1]       # put away is not kept anywhere else
    _git(path, "stash", "drop")
    (path / ".git/info/exclude").write_text(".env\nout/\nnode_modules/\n", encoding="utf-8")
    for name in ("out/report.md", "node_modules/x/index.js", ".env"):
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text("x", encoding="utf-8")
    assert left() == ("work", {"ignored": [".env", "out/"]})            # the dependencies can be had again
    (path / ".env").unlink()
    (path / "out/report.md").unlink()
    _git(path, "worktree", "add", "-q", "--detach", str(path.parent / "side"))
    _commit(path.parent / "side")
    assert left() == ("work", {"commits": 1})
    _git(path, "worktree", "remove", "--force", str(path.parent / "side"))
    _commit(path, "tagged.txt")
    _git(path, "tag", "keep")
    _git(path, "reset", "-q", "--hard", "HEAD~1")
    assert left() == ("work", {"commits": 1})
    _git(path, "tag", "-d", "keep")
    _commit(path)
    assert left() == ("work", {"commits": 1})
    _git(path, "checkout", "-q", "--detach")
    _commit(path, "loose.txt")
    assert left() == ("work", {"commits": 2})
    _git(path, "push", "-q", "origin", "HEAD:refs/heads/mine")
    _git(path, "fetch", "-q", "origin")
    chat_copies.check(data, key)                             # all of it is on GitHub
    (path / ".git/HEAD").write_text("nonsense", encoding="utf-8")
    assert left()[0] == "unread"
    chat_copies.remove(data, key)
    assert not path.exists() and chat_copies.every(data) == [] and (repo / "local.txt").exists()
    with pytest.raises(CopyError, match="gone"):
        chat_copies.remove(data, key)


def test_a_copy_that_cannot_go_stays_whole(data, repo, monkeypatch):  # noqa: F811
    copy = chat_copies.create(data, NAME, repo)
    monkeypatch.setattr(chat_copies.time, "sleep", lambda seconds: None)
    rename = Path.rename
    monkeypatch.setattr(Path, "rename", lambda self, to: (_ for _ in ()).throw(PermissionError()))     # as Windows with a file open
    with pytest.raises(CopyError, match="busy"):
        chat_copies.remove(data, copy["key"])
    assert _git(copy["path"], "status", "--porcelain") == "" and [c["key"] for c in chat_copies.every(data)] == [copy["key"]]
    monkeypatch.setattr(Path, "rename", rename)
    # What a stop in the middle left goes at the next start; a finished copy never does, not even one of another database.
    (data / "copies/repo-11111111.making").mkdir()
    (data / "copies/repo-22222222.gone").mkdir()
    (data / "copies/repo-33333333").mkdir()
    chat_copies.sweep(data)
    assert sorted(p.name for p in (data / "copies").iterdir()) == sorted([copy["path"].name, "repo-33333333"])
    chat_copies.sweep(data / "nowhere")


@pytest.mark.parametrize("name", ["huo", "v1", "feat/one"])
def test_any_branch_can_be_copied(data, repo, name):  # noqa: F811
    _git(repo, "tag", "v1")
    _git(repo, "checkout", "-q", "-b", name)
    copy = chat_copies.create(data, NAME, repo, "x")
    assert _git(copy["path"], "for-each-ref", "refs/heads", "--format=%(refname)") == "refs/heads/" + copy["branch"]


def test_making_and_deleting_run_nothing_planted(data, repo, tmp_path):  # noqa: F811
    from test_gn234_safe_reads import _plant
    mark = tmp_path / "mark"
    _plant(repo, mark)
    _git(repo, "-c", "filter.evil.clean=", "-c", "core.fsmonitor=", "add", ".gitattributes")
    _git(repo, "-c", "filter.evil.clean=", "-c", "core.fsmonitor=", "commit", "-qm", "attributes")
    mark.unlink(missing_ok=True)
    copy = chat_copies.create(data, NAME, repo)
    _plant(copy["path"], mark)
    (copy["path"] / "app.py").write_text("two\n", encoding="utf-8")
    with pytest.raises(CopyError, match="work"):
        chat_copies.check(data, copy["key"])
    chat_copies.remove(data, copy["key"])
    assert not mark.exists()


def test_a_copy_has_its_repositorys_notes_checks_and_commands(data):
    key = f"{NAME}@0a1b2c3d"
    assert repo_key(key) == NAME
    assert [repo_key(k) for k in (NAME, "scratch", "folder:a@0a1b2c3d", f"{NAME}@xyz", "")] == [NAME, "scratch", "folder:a@0a1b2c3d", f"{NAME}@xyz", ""]
    notes = Notes(data)
    notes.save(NAME, "Use tabs.")
    assert "Use tabs." in notes.block(key, "u/repo (copy)")
    one = project_commands.save(data, key, "Tests", "npm t")
    assert project_commands.of(data, NAME) == [one] == project_commands.of(data, key) and project_commands.get(data, key, one["id"])
    (data / goal_check.named_checks.CHECKS_FILE).write_text(
        '{"version": 1, "workspaces": {"u/repo": {"tests": {"command": ["true"]}}}}', encoding="utf-8")
    assert goal_check.checks_for(data, key) == goal_check.checks_for(data, NAME) != []
    assert draft({"folder_key": key, "title": "T", "messages": []}, "en")["folder"] == NAME


# ------------------------------------------------------------------ from the page

@pytest.fixture
def site(env, repo):  # noqa: F811
    env["app"].state.ctx.runner.repos.overrides[NAME] = repo
    env["post"] = lambda path, **body: env["client"].post("/api/workbench/copies" + path, json=body, headers=env["headers"])
    return env


def test_the_conversation_works_there_and_carries_on_without_it(site, repo):  # noqa: F811
    assert site["client"].post("/api/workbench/copies", json={"folder": NAME}).status_code == 403
    for folder in ("scratch", "folder:desk", "u/none", str(repo)):
        assert site["post"]("", folder=folder).status_code == 400
    made = site["post"]("", folder=NAME, hint="Say hi").json()
    assert re.fullmatch(r"huo/say-hi-[0-9a-f]{4}", made["branch"]) and made["label"] == "u/repo (copy)"
    assert site["post"]("", folder=made["key"]).status_code == 400                      # not a copy of a copy
    page = site["client"].get("/chat?agent=opencode").text
    assert f'<option value="{NAME}" data-branch="main" data-repo>' in page
    assert f'<option value="{made["key"]}" data-branch="{made["branch"]}" data-copy>' in page
    assert made["key"] not in site["client"].get("/townhall").text
    chat = _start(site, folder=made["key"])
    where = Path(site["chats"].get(chat["id"]).folder)
    assert where.parent.name == "copies" and _say(site, chat["id"], "hello")
    assert site["client"].get("/api/workbench/git", params={"folder": made["key"]}).json()["branch"] == made["branch"]
    (where / "work.txt").write_text("x", encoding="utf-8")
    live = site["chats"].get(chat["id"])
    live.busy = True
    refused = site["post"]("/delete", folder=made["key"], sure=True)
    assert refused.status_code == 409 and refused.json()["detail"]["ask"] is False and where.exists()
    live.busy = False
    (where / ".git/info/exclude").write_text("*.log\n", encoding="utf-8")
    for n in range(6):
        (where / f"{n}.log").write_text("x", encoding="utf-8")
    asked = site["post"]("/delete", folder=made["key"]).json()["detail"]
    assert asked["ask"] is True and "Files not committed: 1" in asked["text"] and where.exists() and live.alive
    assert "0.log, 1.log, 2.log, 3.log (+2)." in asked["text"]
    assert site["post"]("/delete", folder=made["key"], sure=True).status_code == 200
    assert not where.exists() and site["chats"].get(chat["id"]) is None
    assert site["post"]("/delete", folder=made["key"]).status_code == 404 == site["post"]("/delete", folder=NAME).status_code
    # The conversation stays, and it goes on in the repository's folder or nowhere.
    data = {"agent": "opencode", "model": "local-inkling/inkling-2-mini", "effort": "low", "folder": "scratch", "mode": "host", "thread_id": chat["thread_id"]}
    assert site["client"].post("/api/agents", json=data, headers=site["headers"]).status_code == 400
    assert site["client"].get(f"/api/chat-threads/{chat['thread_id']}").json()["copy"] is False
    # Going on is a new session in his folder, told what was said and where it was.
    again = _start(site, folder=NAME, thread_id=chat["thread_id"])
    carried = site["chats"].get(again["id"])._carry
    assert "a separate copy of the repository, which the owner has deleted" in carried and "hello" in carried
    thread = site["app"].state.ctx.chat_history.get_thread(chat["thread_id"])
    assert again["thread_id"] == chat["thread_id"] and (thread["folder_key"], thread["folder_label"]) == (NAME, NAME)


def test_a_page_from_before_the_copy_goes_on_in_it(site):
    made = site["post"]("", folder=NAME).json()
    chat = _start(site, folder=made["key"])
    assert _say(site, chat["id"], "hello")
    site["chats"].close(chat["id"])
    saved = site["client"].get(f"/api/chat-threads/{chat['thread_id']}").json()
    assert saved["copy"] == {k: made[k] for k in ("key", "label", "branch")} | {"fork": ""}
    again = _start(site, folder=NAME, thread_id=chat["thread_id"])       # the page did not know the copy
    assert Path(site["chats"].get(again["id"]).folder).parent.name == "copies"
    assert site["app"].state.ctx.chat_history.get_thread(chat["thread_id"])["folder_key"] == made["key"]


def test_a_debate_can_save_a_copy_choice_before_the_first_message(site):
    """HX-143: the model debate itself never creates a worktree or consumes the choice."""
    from baton import chat_debate
    from baton.routes.townhall import _debate_origin

    ctx = site["app"].state.ctx
    start = chat_debate.Start(once="test_debate_123456", agent="opencode", chat_folder=NAME, topic="Choose",
                              chat_copy=chat_debate.CopyPlan(name="later"),
                              people=[{"provider": "codex", "model": "one"}, {"provider": "gemini", "model": "two"}])
    _debate_origin(ctx, start, "session", NAME)
    thread = ctx.chat_history.list_threads()[0]["id"]
    assert not list(chat_copies.every(ctx.store.dir))
    for folder in (NAME, "scratch", "folder:desk"):
        stale = {"agent": "opencode", "model": "local-inkling/inkling-2-mini", "effort": "low",
                 "folder": folder, "mode": "host", "thread_id": thread}
        assert site["client"].post("/api/agents", json=stale, headers=site["headers"]).status_code == 409
    key = site["post"]("", folder=NAME, hint="Later").json()["key"]
    chat = _start(site, folder=key, thread_id=thread)
    assert chat["thread_id"] == thread and _say(site, chat["id"], "hello")
    saved = site["client"].get("/api/chat-threads/" + thread).json()
    assert saved["folder_key"] == key and saved["copy"]["key"] == key and "pending_copy" not in saved
    assert saved["debates"] == ["session"]


def test_a_handoff_waits_for_its_first_message(site):
    """A conversation that carries another on, and has said nothing, keeps what it brings when the copy goes."""
    made = site["post"]("", folder=NAME).json()
    chat = _start(site, folder=made["key"])
    assert _say(site, chat["id"], "remember the lighthouse")
    site["chats"].close(chat["id"])
    history = site["app"].state.ctx.chat_history
    linked = history.create_thread(agent="opencode", model="local-inkling/inkling-2-mini", effort="low", folder_key=made["key"], folder_label="x")["id"]
    from baton import chat_continue
    history.append_message(linked, "system", chat_continue.link_text("opencode", chat["thread_id"], "x"), meta=chat_continue.FROM_META)
    assert site["post"]("/delete", folder=made["key"], sure=True).status_code == 200
    again = _start(site, folder=NAME, thread_id=linked)
    assert "remember the lighthouse" in site["chats"].get(again["id"])._carry


@browser_only
def test_leaving_while_it_is_made_does_not_follow_him(chromium, site, monkeypatch):  # noqa: F811
    """A big repository takes minutes: what waited must not go on in the conversation he went to."""
    browser, expect = chromium
    ctx = site["app"].state.ctx
    other = ctx.chat_history.create_thread(agent="opencode", model="local-inkling/inkling-2-mini", effort="low", folder_key="scratch", folder_label="scratch", title="The other one")["id"]
    ctx.chat_history.append_message(other, "user", "hello")
    hold, make = threading.Event(), chat_copies.create
    monkeypatch.setattr(chat_copies, "create", lambda *a, **kw: (hold.wait(20), make(*a, **kw))[1])
    with chat_site(site["app"]) as base:
        context = browser.new_context(viewport={"width": 1280, "height": 860})
        try:
            page = context.new_page()
            page.goto(f"{base}/chat?agent=opencode")
            page.evaluate("v => { const s = document.querySelector('[data-oc-folder]'); s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); }", NAME)
            page.get_by_role("radio", name="A copy apart").check()
            page.locator("[data-form] textarea").fill("for the copy")
            page.locator("[data-send]").click()
            expect(page.locator(".setup-card")).to_contain_text("Make the copy")
            page.locator(f'.thread-link[href*="{other}"]').click()
            expect(page.locator(".msg-user")).to_have_text(re.compile("hello"))
            hold.set()
            expect(page.locator(".notify")).to_contain_text("The copy is ready")
            page.wait_for_timeout(400)
            assert ctx.agent_chats.open_chats() == [] and page.locator("[data-oc-folder]").input_value() == "scratch"
            expect(page.locator(".msg-user")).to_have_count(1)
            expect(page.locator("[data-send]")).to_have_attribute("aria-label", "Send")
        finally:
            hold.set()
            context.close()


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_chooses_a_copy_and_deletes_it(chromium, site, repo, width):  # noqa: F811
    browser, expect = chromium
    with chat_site(site["app"]) as base:
        context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
        try:
            page = context.new_page()
            faults: list[str] = []
            page.on("pageerror", lambda e: faults.append(str(e)))
            page.goto(f"{base}/chat?agent=opencode")
            place, folder = page.locator("[data-empty-place]"), page.locator("[data-oc-folder]")
            pick = "v => { const s = document.querySelector('[data-oc-folder]'); s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); }"
            page.evaluate(pick, "scratch")
            expect(place).to_be_hidden()                             # nothing to copy there
            page.evaluate(pick, NAME)
            expect(place).to_be_visible()
            expect(page.locator("[data-copy-why]")).to_be_hidden()
            page.get_by_role("radio", name="A copy apart").check()
            expect(page.locator("[data-copy-why]")).to_contain_text("A new branch from main")
            assert chat_copies.every(site["app"].state.ctx.settings.data_dir) == []              # choosing makes none
            page.evaluate("() => { const r = document.querySelector('[data-mode][value=host]'); r.checked = true; r.dispatchEvent(new Event('change', {bubbles: true})); }")
            page.locator("[data-form] textarea").fill("hello there")
            page.locator("[data-send]").click()
            expect(page.locator(".msg-assistant").first).to_be_visible(timeout=15000)
            copy, = chat_copies.every(site["app"].state.ctx.settings.data_dir)
            expect(folder).to_have_value(copy["key"])
            assert copy["branch"].startswith("huo/hello-there-")
            (copy["path"] / "work.txt").write_text("x", encoding="utf-8")
            expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send", timeout=15000)
            page.locator("[data-chat-menu] summary").click()
            page.locator("[data-copy-delete-item]").click()
            sure = page.locator(".wb-dialog .btn.danger")
            expect(page.locator(".wb-dialog")).to_contain_text(copy["branch"])
            sure.click()
            expect(page.locator(".wb-dialog [role=alert]")).to_contain_text("Files not committed: 1")
            assert copy["path"].exists()
            sure.click()
            expect(page.locator(".wb-dialog")).to_have_count(0)
            expect(folder).to_have_value(NAME)
            expect(page.locator("[data-log]")).to_contain_text("the agent starts again in your folder")
            assert not copy["path"].exists() and not os.path.lexists(copy["path"])
            page.reload()
            expect(page.locator("[data-log]")).to_contain_text("the agent starts again in your folder")
            expect(folder).to_have_value(NAME)
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
        finally:
            context.close()
