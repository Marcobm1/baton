"""HX-92: files of the side panel: dragged to the message (c20), attached ones seen there (a17), and
one outside the project, only to read and only by his own press (a19, c30)."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from baton import chat_files, elsewhere, same_computer
from baton.i18n import strings
from baton.workbench import WorkbenchError
from hx92_page import huo, new_page, shots  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium  # noqa: F401

EN = strings("en")


@pytest.fixture
def disk(tmp_path):
    """Huo's data in one place and his other files in another."""
    data, his = tmp_path / "data", tmp_path / "his files"
    data.mkdir(exist_ok=True)
    his.mkdir()
    (his / "notes.md").write_text("# His notes\n\nOnly to read.\n", encoding="utf-8")
    (data / "baton.db").write_text("x", encoding="utf-8")
    return SimpleNamespace(data=data, his=his, notes=his / "notes.md", held=elsewhere.Elsewhere(data))


def refused(held, said):
    with pytest.raises(WorkbenchError) as got:
        held.ask(str(said))
    return got.value.key


def test_it_asks_with_the_whole_path_and_opens_that_file_alone(disk):
    asked = disk.held.ask(f'"{disk.his / ".." / disk.his.name / "notes.md"}"')
    assert asked["path"] == os.path.realpath(disk.notes) and asked["size"] == disk.notes.stat().st_size
    got = disk.held.open(asked["ask"])
    assert got["name"] == "notes.md" and disk.held.file(got["folder"], "notes.md").samefile(disk.notes)
    (disk.his / "other.md").write_text("no", encoding="utf-8")
    for key, name in ((got["folder"], "other.md"), (got["folder"], "../notes.md"), ("outside:", ""), ("outside:nothing", "notes.md")):
        with pytest.raises(WorkbenchError):
            disk.held.file(key, name)
    with pytest.raises(WorkbenchError) as late:          # one yes, one ticket
        disk.held.open(asked["ask"])
    assert late.value.key == "asked_late"


def test_what_it_never_opens(disk, monkeypatch):
    looked = []
    real = os.path.realpath
    monkeypatch.setattr(elsewhere.os.path, "realpath", lambda p, **k: looked.append(str(p)) or real(p, **k))
    for said in ("", "notes.md", "../notes.md", "//server/share/a.txt", "\\\\server\\share\\a.txt", "\\\\?\\C:\\a.txt", "\\\\.\\COM1", "https://example.com/a.txt", "a" * 2000):
        assert refused(disk.held, said) == "full_path"
    assert not looked, "a network address was asked for"
    for name in (".env", "id_ed25519", "cert.pem", ".claude.json", "oauth_creds.json", "Login Data", "cookies.sqlite", ".bash_history", ".ssh/config", ".aws/config", ".git/config",
                 ".config/gh/hosts.yml", "Microsoft/Protect/x"):
        where = disk.his / name
        assert refused(disk.held, where) == "secret", name          # said before whether it is there
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text("x", encoding="utf-8")
        assert refused(disk.held, where) == "secret", name
    assert refused(disk.held, disk.data / "baton.db") == "secret"
    assert refused(disk.held, disk.his) == "not_file"
    assert refused(disk.held, disk.his / "gone.md") == "gone"
    if os.name == "nt":
        assert refused(disk.held, f"{disk.notes}:stream") == "full_path"
    else:
        assert refused(disk.held, "/proc/self/environ") == "secret"


def test_a_yes_is_for_the_file_he_saw(disk, monkeypatch):
    first, second = disk.held.ask(str(disk.notes)), disk.held.ask(str(disk.notes))
    now = elsewhere.time.monotonic()
    monkeypatch.setattr(elsewhere.time, "monotonic", lambda: now + elsewhere.ASKED_SECONDS + 1)
    with pytest.raises(WorkbenchError) as late:
        disk.held.open(first["ask"])
    assert late.value.key == "asked_late"
    monkeypatch.setattr(elsewhere.time, "monotonic", lambda: now)
    opened = disk.held.open(second["ask"])
    third = disk.held.ask(str(disk.notes))
    key = disk.his / "server.pem"
    key.write_text("k", encoding="utf-8")
    disk.notes.unlink()
    try:
        disk.notes.symlink_to(key)
    except OSError:
        pytest.skip("no symbolic links on this computer")
    for call in (lambda: disk.held.open(third["ask"]), lambda: disk.held.file(opened["folder"], "notes.md")):
        with pytest.raises(WorkbenchError) as moved:
            call()
        assert moved.value.key == "secret"               # where it leads is what counts


def test_the_routes(huo, disk, monkeypatch):  # noqa: F811
    app, client, token = huo
    URL = "/api/workbench/outside"
    monkeypatch.setattr(same_computer, "is_here", lambda client, forwarded="": True)
    assert client.post(URL, json={"path": str(disk.notes)}).status_code == 403                       # no token of the page
    assert client.post(URL, json=["x"], headers=token).json()["detail"] == EN["wb_err_full_path"]
    asked = client.post(URL, json={"path": str(disk.notes)}, headers=token).json()
    assert "text" not in asked and asked["path"] == os.path.realpath(disk.notes)
    got = client.post(URL, json={"ask": asked["ask"]}, headers=token).json()
    where = {"folder": got["folder"], "path": got["name"]}
    read = client.get("/api/workbench/file", params=where).json()
    assert "Only to read." in read["text"] and read["mark"] == ""
    assert client.get("/api/workbench/raw", params=where).status_code == 200
    # Nothing else takes the ticket: neither what writes nor what lists, searches or runs git.
    for path in ("file", "new"):
        assert client.post("/api/workbench/" + path, json={**where, "text": "mine", "mark": "x"}, headers=token).status_code == 404
    for path in ("files", "search", "find", "changes", "path", "editor"):
        assert client.get("/api/workbench/" + path, params=where).status_code == 404, path
    assert disk.notes.read_text(encoding="utf-8").startswith("# His notes")
    # From his phone it is not even asked, and a ticket is of no use there.
    monkeypatch.setattr(same_computer, "is_here", lambda client, forwarded="": False)
    assert client.post(URL, json={"path": str(disk.notes)}, headers=token).json()["detail"] == EN["wb_err_not_here"]
    assert client.get("/api/workbench/file", params=where).status_code == 404
    assert TestClient(app).post(URL, json={"path": str(disk.notes)}, headers=token, follow_redirects=False).status_code in (303, 401, 403)


def attach(huo, chat="hx92chat", **files):  # noqa: F811
    folder = huo[0].state.ctx.settings.data_dir / "chat-uploads" / chat
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name.replace("__", ".")).write_text(text, encoding="utf-8")
    return "attached:" + chat


def test_an_attached_file_is_read_from_its_conversation(huo):  # noqa: F811
    key = attach(huo, doc_01_plan__md="# Plan", file_02_page__html="<p>hi</p><script>1</script>", doc_03_costs__csv="a,b\n1,2")
    ask = lambda kind, name, folder=key: huo[1].get("/api/workbench/" + kind, params={"folder": folder, "path": name})  # noqa: E731
    plan = ask("file", "doc_01_plan.md").json()
    assert (plan["as"], plan["mark"], plan["text"]) == ("markdown", "", "# Plan")
    assert ask("file", "file_02_page.html").json()["as"] == "page" and ask("file", "doc_03_costs.csv").json()["as"] == "table"
    raw = ask("raw", "file_02_page.html")
    assert "attachment" in raw.headers["content-disposition"] and 'page.html' in raw.headers["content-disposition"] and "file_02" not in raw.headers["content-disposition"]
    for name, folder in (("nothing.md", key), ("../hx92chat/doc_01_plan.md", key), ("doc_01_plan.md", "attached:other"), ("hx92chat/doc_01_plan.md", "attached:.."), ("x", "attached:held")):
        assert ask("file", name, folder).status_code == 404, (name, folder)


PLAN = "# Plan for Friday\n\n1. Read the **log**\n2. Fix the count\n\n| Step | Hours |\n| --- | ---: |\n| Read | 1 |\n| Fix | 3 |\n"
PAGE = "<h1>Report</h1><p id=a>closed</p><script>const say = text => { document.getElementById('a').textContent = text; }; fetch('/api/chat-threads').then(() => say('reached'), () => say('drawn, and shut'));</script>"


@browser_only
def test_an_attached_file_opens_beside_the_conversation(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    attach(huo, chat._thread_id, doc_01_plan__md=PLAN, file_02_report__html=PAGE, doc_03_costs__csv="Step,Hours\nRead,1\nFix,3\n")
    history = app.state.ctx.chat_history
    files = [chat_files.entry(p) for p in sorted((app.state.ctx.settings.data_dir / "chat-uploads" / chat._thread_id).iterdir())]
    history.append_message(chat._thread_id, "user", "Look at these three", files=files)
    history.append_message(chat._thread_id, "assistant", "I have read them.")
    with chat_site(app) as base:
        page = new_page(browser, base, f"/chat?agent=claude-code&thread={chat._thread_id}")
        panel, sent = page.locator("[data-workbench]"), page.locator(".msg-user .msg-doc-link")
        expect(sent).to_have_count(3)
        sent.filter(has_text="plan.md").click()
        expect(panel.get_by_role("tab", selected=True)).to_have_text("plan.md")
        expect(panel.get_by_role("heading", name="Plan for Friday")).to_be_visible()
        expect(panel.get_by_role("button", name=EN["wb_edit"], exact=True)).to_be_hidden()
        expect(panel.locator(".wb-loose")).to_have_attribute("title", EN["wb_attached_tag"])
        shots(page, "attached-markdown")
        page.keyboard.press("Escape")
        sent.filter(has_text="costs.csv").click()
        expect(panel.locator("table").last).to_contain_text("Fix")
        # An HTML page is drawn in the closed frame: its own script runs there and reaches nothing of Huo.
        sent.filter(has_text="report.html").click()
        expect(panel.frame_locator(".wb-surface:not([hidden]) iframe").frame_locator("iframe").locator("#a")).to_have_text("drawn, and shut")        # HX-63: the wall, and the page in it
        # They are of this visit: another page does not ask for them.
        assert "attached" not in page.evaluate("localStorage.getItem('huo-panel-tabs')")
        with page.context.expect_page() as other:                 # with Ctrl it opens on its own, as before
            sent.filter(has_text="plan.md").click(modifiers=["ControlOrMeta"])
        assert "/api/chat-files/" in other.value.url
        assert not page.errors


@browser_only
def test_a_file_of_the_tree_is_dragged_to_the_message(chromium, huo):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        page = new_page(browser, base, "/chat?agent=claude-code")
        page.evaluate("HuoPanel.open('files')")
        panel, box = page.locator("[data-workbench]"), page.locator("[data-chat-root] [data-text]")
        box.fill("Read and say what it does")
        box.evaluate("e => e.setSelectionRange(4, 4)")
        row = panel.locator(".wb-entry", has_text="my notes.md")
        row.drag_to(box)
        expect(box).to_have_value('Read @"my notes.md"  and say what it does')
        box.fill("")
        panel.locator('.wb-entry.is-dir[data-path="src"]').drag_to(page.locator(".chat"))
        expect(box).to_have_value("@src/ ")
        expect(box).to_be_focused()
        # Held over the chat, it says what happens on letting go.
        row.hover()
        page.mouse.down()
        spot = page.locator(".chat").bounding_box()
        page.mouse.move(spot["x"] + 200, spot["y"] + 200, steps=4)
        page.mouse.move(spot["x"] + 220, spot["y"] + 220, steps=4)
        expect(page.locator(".chat.is-dropping")).to_be_visible()
        page.mouse.up()
        expect(box).to_have_value('@src/ @"my notes.md" ')
        assert not page.errors


@browser_only
def test_a_file_outside_opens_only_when_he_says_so(chromium, huo, disk):  # noqa: F811
    browser, expect = chromium
    app, real = huo[0], os.path.realpath(disk.notes)
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    history = app.state.ctx.chat_history
    history.append_message(chat._thread_id, "user", "Where did you leave it?")
    history.append_message(chat._thread_id, "assistant", f"The notes are in `{disk.notes}:3`, and the key in `{disk.his / 'server.pem'}`. Open them.")
    with chat_site(app) as base:
        page = new_page(browser, base, f"/chat?agent=claude-code&thread={chat._thread_id}")
        reads = []
        page.on("request", lambda r: reads.append(r.url) if "outside%3A" in r.url else None)
        panel, ask, named = page.locator("[data-workbench]"), page.locator("dialog[open]"), page.locator(".msg-assistant .is-said-file")
        if os.name == "nt":                               # elsewhere the temporary folder may have any name
            expect(named).to_have_count(2)
            named.first.click()
        else:
            page.evaluate("path => HuoPanel.outside(path, 3)", str(disk.notes))
        expect(ask.locator("code")).to_have_text(real)
        expect(ask).to_contain_text(EN["wb_outside_sure"])
        shots(page, "outside-ask")
        # A script of the page that presses it gets nothing: the press has to be his.
        ask.locator("form").evaluate("e => e.dispatchEvent(new SubmitEvent('submit', {cancelable: true, bubbles: true}))")
        page.keyboard.press("Escape")
        expect(ask).to_have_count(0)
        assert not reads
        panel.get_by_role("tab", name=EN["wb_files"]).click() if panel.get_by_role("tab", name=EN["wb_files"]).count() else page.evaluate("HuoPanel.open('files')")
        panel.get_by_role("button", name=EN["wb_outside"]).click()
        field = ask.get_by_label(EN["wb_outside_path"])
        field.fill(str(disk.his / "server.pem"))
        page.keyboard.press("Enter")
        expect(ask.get_by_role("alert")).to_have_text(EN["wb_err_secret"])
        shots(page, "outside-key")
        field.fill(str(disk.notes))
        page.keyboard.press("Enter")
        expect(ask.locator("code")).to_have_text(real)
        assert not reads
        ask.get_by_role("button", name=EN["wb_outside_open"]).click()
        expect(panel.get_by_role("tab", selected=True)).to_have_text("notes.md")
        expect(panel.get_by_role("heading", name="His notes")).to_be_visible()
        expect(panel.get_by_role("button", name=EN["wb_edit"], exact=True)).to_be_hidden()
        assert reads
        shots(page, "outside-open")
        page.reload()
        expect(page.locator("[data-panel-toggle]")).to_be_visible()
        assert "outside:" not in page.evaluate("localStorage.getItem('huo-panel-tabs')")
        assert not page.errors
