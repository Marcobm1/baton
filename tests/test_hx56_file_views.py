"""HX-56: how the side panel shows, edits and gives away a file; comments over several lines."""

from __future__ import annotations

import io
import os
import subprocess
import zipfile

import pytest

from baton import file_views, workbench
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401


def zipped(**parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name.replace("__", "/").replace("_dot_", "."), text)
    return out.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def test_the_words_of_office_files_and_the_names_of_a_zip(tmp_path):
    see = lambda name: workbench.read_file(tmp_path, name)  # noqa: E731
    (tmp_path / "a.docx").write_bytes(zipped(word__document_dot_xml=(
        f"<w:document {W}><w:body><w:p><w:r><w:t>Hola </w:t></w:r><w:r><w:t>mundo</w:t></w:r></w:p><w:p/><w:p><w:r><w:t>Dos</w:t></w:r></w:p></w:body></w:document>")))
    assert see("a.docx")["text"] == "Hola mundo\n\nDos" and see("a.docx")["kind"] == "words"
    (tmp_path / "b.xlsx").write_bytes(zipped(
        xl__workbook_dot_xml='<workbook><sheets><sheet name="Gastos"/></sheets></workbook>',
        xl__sharedStrings_dot_xml="<sst><si><t>Luz</t></si></sst>",
        xl__worksheets__sheet1_dot_xml='<worksheet><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="C1"><v>12.5</v></c></row></sheetData></worksheet>'))
    assert see("b.xlsx")["sheets"] == [{"name": "Gastos", "rows": [["Luz", "", "12.5"]]}]
    (tmp_path / "c.zip").write_bytes(zipped(uno_dot_txt="1", carpeta__dos_dot_txt="22"))
    assert see("c.zip")["names"] == [["uno.txt", 1], ["carpeta/dos.txt", 2]]
    # What is not what it says, or tries to grow without end, is only a binary file.
    (tmp_path / "d.docx").write_bytes(b"PK\x03\x04 no\0")
    (tmp_path / "e.docx").write_bytes(zipped(word__document_dot_xml='<!DOCTYPE a [<!ENTITY x "xx">]><a>&x;</a>'))
    assert see("d.docx")["kind"] == see("e.docx")["kind"] == "binary"
    for name, kind in (("a.pdf", "pdf"), ("a.mp3", "sound"), ("a.mp4", "video"), ("a.bin", "binary")):
        (tmp_path / name).write_bytes(b"%PDF-1.4\0\x80")
        assert see(name)["kind"] == kind


def test_a_text_says_how_it_is_seen_and_a_long_one_can_come_whole(tmp_path):
    for name, how in (("a.md", "markdown"), ("b.html", "page"), ("c.csv", "table"), ("d.svg", "drawing"), ("e.py", "")):
        (tmp_path / name).write_text("hola")
        got = workbench.read_file(tmp_path, name)
        assert got["as"] == how and got["mark"]
    (tmp_path / "log.txt").write_text("x" * (workbench.MAX_TEXT + 50))
    got = workbench.read_file(tmp_path, "log.txt")
    assert got["cut"] and got["more"] and not got["mark"]
    assert len(workbench.read_file(tmp_path, "log.txt", True)["text"]) == workbench.MAX_TEXT + 50


def test_he_saves_only_over_what_he_saw(tmp_path):
    one = tmp_path / "a.txt"
    one.write_bytes(b"\xef\xbb\xbfuno\r\ndos\r\n")
    os.chmod(one, 0o640)
    mark = workbench.read_file(tmp_path, "a.txt")["mark"]
    new = file_views.write(tmp_path, "a.txt", "uno\ntres\n", mark)["mark"]
    assert one.read_bytes() == b"\xef\xbb\xbfuno\r\ntres\r\n" and (os.name == "nt" or one.stat().st_mode & 0o777 == 0o640)
    with pytest.raises(workbench.WorkbenchError) as said:
        file_views.write(tmp_path, "a.txt", "x", mark)
    assert said.value.key == "changed" and said.value.status == 409 and b"tres" in one.read_bytes()
    file_views.write(tmp_path, "a.txt", "x", new)
    assert not list(tmp_path.glob(".huo-*"))
    (tmp_path / ".env").write_text("K=1")
    (tmp_path / "latin.txt").write_bytes("café".encode("latin-1"))
    assert workbench.read_file(tmp_path, "latin.txt")["mark"] == ""          # writing it would break its letters
    for path in (".env", "../a.txt", ".git/config", "nope.txt"):
        with pytest.raises(workbench.WorkbenchError):
            file_views.write(tmp_path, path, "x", "0" * 64)


def test_the_routes(huo):  # noqa: F811
    app, client, headers = huo
    ask = lambda what, **q: client.get(f"/api/workbench/{what}", params={"folder": "scratch", **q})  # noqa: E731
    got = ask("file", path="src/main.py").json()
    save = {"folder": "scratch", "path": "src/main.py", "text": "y = 1\n", "mark": got["mark"]}
    assert client.post("/api/workbench/file", json=save).status_code == 403                  # not from another page
    assert client.post("/api/workbench/file", headers=headers, json=save).status_code == 200
    assert client.post("/api/workbench/file", headers=headers, json=save).status_code == 409
    assert client.post("/api/workbench/file", headers=headers, json={**save, "mark": ""}).status_code == 400
    root = app.state.agent_chats.get(_start(huo, "claude-code")).folder
    (root / "x.html").write_text("<script>1</script>")
    (root / "x.svg").write_text("<svg/>")
    page = ask("raw", path="x.html")
    assert page.headers["content-disposition"].startswith("attachment") and page.headers["content-type"] == "application/octet-stream"
    assert "sandbox" in ask("raw", path="x.svg").headers["content-security-policy"]
    assert ask("raw", path="x.svg", download="1").headers["content-disposition"].startswith("attachment")
    (root / ".env").write_text("K=1")
    assert ask("raw", path=".env").status_code == 403 and ask("raw", path="../x").status_code in (400, 403)


def test_changes_without_the_spaces(tmp_path):
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    (tmp_path / "a.py").write_text("if x:\n  y\n")
    (tmp_path / "b.py").write_text("uno\ndos\n")
    git("add", "-A")
    git("commit", "-qm", "1")
    (tmp_path / "a.py").write_text("if x:\n    y\n")
    (tmp_path / "b.py").write_text("uno\n  dos\ntres\n")
    (tmp_path / "new.py").write_text("n\n")
    assert [f["path"] for f in workbench.changes(tmp_path)["files"]] == ["a.py", "b.py", "new.py"]
    less = workbench.changes(tmp_path, spaces=False)
    assert [f["path"] for f in less["files"]] == ["b.py", "new.py"] and less["count"] == 2
    assert [r[3] for r in workbench.patch(tmp_path, "b.py", spaces=False)["rows"] if r[0] in "+-"] == ["tres"]
    assert workbench.patch(tmp_path, "a.py", spaces=False)["only_spaces"] and workbench.patch(tmp_path, "new.py", spaces=False)["rows"]


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_the_panel_shows_them(chromium, huo, width):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    root = chat.folder
    (root / "docs").mkdir()
    (root / "docs/plan.md").write_text("---\nstatus: activo\n---\n# El plan\n\n**Uno** y [el código](../src/main.py)\n", encoding="utf-8")
    (root / "docs/page.html").write_text("<h1>Portada</h1><script>document.querySelector('h1').textContent = 'Lista ' + (window.origin === 'null'); try { parent.document.title = 'x' } catch (e) { document.body.append('cerrada') }</script>")
    (root / "datos.csv").write_text('a;b\n"x;y";2\n')
    (root / "code.py").write_text('"""Uno\ndos"""\ndef f():\n    return 1\n' + "z = 2\n" * 30)
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 820})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        see = lambda path: page.evaluate("p => window.HuoPanel.open('file:' + p)", path)  # noqa: E731
        try:
            page.goto(base + f"/chat?agent=claude-code&thread={chat._thread_id}")
            panel = page.locator("[data-workbench]")
            view = panel.locator(".wb-surface:not([hidden])")
            see("docs/plan.md")
            expect(view.get_by_role("heading", name="El plan")).to_be_visible()
            expect(view.locator(".code-block")).to_contain_text("status: activo")
            expect(view.locator(".is-said-file")).to_have_text("el código")
            view.get_by_role("button", name="Formatted").click()
            expect(view.locator(".wb-row").nth(3)).to_contain_text("# El plan")
            view.get_by_role("button", name="Formatted").click()
            see("datos.csv")
            expect(view.locator("td").first).to_have_text("x;y")
            see("docs/page.html")
            inside = view.frame_locator("iframe").frame_locator("iframe")          # HX-63: the wall, and the page in it
            expect(inside.locator("h1")).to_have_text("Lista true")
            expect(inside.locator("body")).to_contain_text("cerrada")

            # Colours that go over several lines, a comment over three, and a small change.
            see("code.py")
            expect(view.locator(".wb-row").nth(1).locator(".ck-text, [class*=ck]")).to_have_text('dos"""')
            view.get_by_role("button", name="Comment on line 3", exact=True).click()
            view.get_by_role("button", name="One line more").click()
            expect(view.locator(".wb-row.is-picked")).to_have_count(2)
            view.locator(".wb-comment textarea").fill("¿y esto?")
            view.get_by_role("button", name="Add to the message").last.click()
            expect(page.locator("[data-text]")).to_have_value("`code.py:3-4`\n> def f():\n>     return 1\n\n¿y esto?")
            if width > 1100:
                numbers = view.locator("button.wb-n")
                numbers.nth(5).hover()
                page.mouse.down()
                numbers.nth(8).hover()
                page.mouse.up()
                expect(view.locator(".wb-comment-where")).to_have_text("Comment on lines 6-9")
                page.keyboard.press("Escape")
            else:
                see("code.py")
            view.get_by_role("button", name="Edit", exact=True).click()
            area = view.locator(".wb-edit textarea")
            area.fill("cambiado\n")
            (root / "code.py").write_text("otro\n")
            page.keyboard.press("Control+s")
            expect(view.locator(".wb-edit-note")).to_contain_text("has changed since you opened it")
            expect(area).to_have_value("cambiado\n")
            view.get_by_role("button", name="Save over it").click()
            expect(view.locator(".wb-row")).to_have_text(["1cambiado"])
            assert (root / "code.py").read_text() == "cambiado\n"
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and not errors
        finally:
            page.close()
