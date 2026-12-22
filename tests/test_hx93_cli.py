"""HX-93: `baton doctor`, `baton status` and `baton service`. No Task Scheduler, no Docker and no agent is really asked."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from baton import __main__ as cli
from baton import doctor, qr, service
from baton.config import Settings
from baton.service import Service, ServiceError


class Scheduler:
    """Task Scheduler, for one task."""

    def __init__(self):
        self.xml, self.runs, self.asked, self.refuse, self.falls = None, False, [], False, True

    def __call__(self, *args):
        self.asked.append(args[0])
        code, out = 0, b""
        if args[0] == "/Query":
            code, out = (0, self.xml) if self.xml else (1, b"")
        elif args[0] == "/Create":
            code = 1 if self.refuse else 0
            self.xml = self.xml if self.refuse else Path(args[args.index("/XML") + 1]).read_bytes()
        elif args[0] == "/Delete":
            self.xml = None
        elif args[0] == "/Run":
            self.runs = True
        elif args[0] == "/End":
            self.runs = not self.falls
        return SimpleNamespace(returncode=code, stdout=out)


@pytest.fixture
def made(tmp_path, monkeypatch):
    monkeypatch.setenv("USERDOMAIN", "PC")
    monkeypatch.setenv("USERNAME", "Someone & co")
    tasks, clock = Scheduler(), [0.0]

    def one(**how):
        how = {"root": tmp_path, "python": "C:/x/pythonw.exe", **how}
        return Service(how.pop("name", "Baton"), run=tasks, probe=lambda url: "abc1234-x" if tasks.runs else "", clock=lambda: clock[0],
                       sleep=lambda s: clock.__setitem__(0, clock[0] + s), **how)
    return SimpleNamespace(new=one, tasks=tasks)


# ----------------------------------------------------------------- the service

def test_it_is_installed_started_seen_and_taken_away(made, tmp_path):
    one = made.new(port=9000)
    assert one.installed() is None and one.install() == "started" and made.tasks.runs
    task = one.installed()
    assert task == {"command": "C:/x/pythonw.exe", "arguments": "-m baton serve --port 9000", "folder": str(tmp_path)} and one.is_ours(task)
    said = made.tasks.xml.decode("utf-16")
    # As his is: no window, no limit of time, up again if it falls, never two, only for him and without an administrator.
    for what in ("<ExecutionTimeLimit>PT0S<", "<MultipleInstancesPolicy>IgnoreNew<", "<Count>3<", "PC\\Someone &amp; co", "<LogonTrigger>", "InteractiveToken", "LeastPrivilege"):
        assert what in said
    before = len(made.tasks.asked)
    assert one.install() == "same" and "/Create" not in made.tasks.asked[before:]
    made.tasks.runs = False
    assert one.install() == "started"                                       # it was there and nobody answered
    assert one.restart() and made.tasks.asked[-2:] == ["/End", "/Run"]
    assert one.uninstall() and one.installed() is None and one.uninstall() is False


def test_what_is_not_his_huo_is_not_touched(made, tmp_path):
    made.new(root=tmp_path / "another").install()
    kept, one = made.tasks.xml, made.new()
    for order in (one.install, one.restart, one.uninstall):
        with pytest.raises(ServiceError):
            order()
    assert made.tasks.xml == kept
    assert one.install(force=True) == "installed" and one.is_ours(one.installed())       # he said so


def test_one_that_does_not_stop_or_is_refused_is_said(made):
    one = made.new()
    one.install()
    made.tasks.falls = False                    # he opened another by hand: the task ends and that one still answers
    with pytest.raises(ServiceError, match="Another Huo"):
        one.restart()
    made.tasks.xml, made.tasks.refuse = None, True
    with pytest.raises(ServiceError, match="did not take"):
        one.install()
    for name in ("", "a & del", 'x" /RU SYSTEM'):
        with pytest.raises(ServiceError):
            made.new(name=name)


def test_the_task_he_has_is_read_as_windows_gives_it(made, tmp_path):
    made.tasks.xml = (f'<?xml version="1.0" encoding="UTF-16"?>\r\r\n<Task version="1.3" xmlns="{service.SPACE[1:-1]}"><Actions><Exec><Command>C:\\p\\pythonw.exe</Command>'
                      f"<Arguments>-m baton serve --port 8787</Arguments><WorkingDirectory>{tmp_path}</WorkingDirectory></Exec></Actions></Task>").encode("ascii")
    assert made.new().is_ours(made.new().installed()) and made.new().install() == "started"
    made.tasks.xml = b"<?xml nothing"
    with pytest.raises(ServiceError):
        made.new().installed()


# ------------------------------------------------------------------ the doctor

@pytest.fixture
def home(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    with closing(sqlite3.connect(data / "baton.sqlite3")) as conn:
        conn.execute("CREATE TABLE t (x)")
        conn.commit()
    monkeypatch.setattr(doctor, "answering_build", lambda url: "")
    monkeypatch.setattr(doctor, "_run", lambda *argv, **kw: (0, "git version 2") if argv[0] == "git" else (127, ""))
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    monkeypatch.setattr("baton.agent_guard.audit", lambda roots: [])
    for name in ("find_claude", "find_codex", "find_agy"):
        monkeypatch.setattr(f"baton.ping.{name}", lambda: None)
    monkeypatch.setattr("baton.agents.find_opencode", lambda: None)
    monkeypatch.setattr(doctor, "Service", lambda *a, **kw: SimpleNamespace(name="Baton", installed=lambda: None))
    return Settings(data_dir=data)


def _of(found, name):
    return next(one for one in found if one["name"] == name)


def test_each_thing_has_its_line_and_what_to_do(home, tmp_path, monkeypatch):
    monkeypatch.setattr("baton.ping.find_claude", lambda: "claude.exe")
    monkeypatch.setattr("baton.agent_health.state_of", lambda agent, exe, version="": "signed-out" if exe else "missing")
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["fastapi==0.0.1", "nobody-has-this==1.0", "psutil==' + doctor.metadata.version("psutil")
                                             + '", "a @ git+https://x/y@z", "pywinpty==0.0.1; sys_platform == \'nowhere\'"]\n', encoding="utf-8")
    (home.data_dir / "updates.jsonl").write_text('{"new": "abcdef1234", "result": "running", "date": "2026-12-22T10:00:00Z"}\n'
                                                 '{"new": "fedcba9876", "result": "pytest -q (exit 1): tests/test_x.py::test_y", "date": "2026-12-22"}\n', encoding="utf-8")
    found = doctor.look(home, port=1, root=tmp_path)
    assert _of(found, "Huo")["state"] == "bad" and "http://127.0.0.1:1" in _of(found, "Huo")["said"]
    assert _of(found, "Claude Code") == {"name": "Claude Code", "state": "bad", "said": "nobody is signed in", "do": "claude auth login"}
    assert _of(found, "Codex")["state"] == "note" and _of(found, "Docker")["state"] == "note"
    assert "fastapi" in _of(found, "Packages")["said"] and "nobody-has-this missing" in _of(found, "Packages")["said"] and "psutil" not in _of(found, "Packages")["said"]
    assert _of(found, "Updates")["state"] == "bad" and "test_y" in _of(found, "Updates")["said"]
    assert _of(found, "Database")["state"] == _of(found, "Git")["state"] == "ok"
    assert any(one["name"] == "Start with Windows" for one in found) is (os.name == "nt")


def test_no_value_of_the_settings_file_is_ever_printed(home, tmp_path):
    path = tmp_path / ".env"
    path.write_text("BATON_ACCESS_KEY=a-very-secret-key\nGITHUB_TOKEN=ghp_nobodyshouldseethis\n", encoding="utf-8")
    home.env_file, home.access_key, home.github_token, home.token_source = str(path), "a-very-secret-key", "ghp_nobodyshouldseethis", "GITHUB_TOKEN"
    said = json.dumps(doctor.look(home, port=1, root=tmp_path))
    assert "2 settings" in said and "a-very-secret-key" not in said and "ghp_" not in said
    path.write_bytes(b"A=\xff\xfe\x00bad")
    assert _of(doctor.look(home, port=1, root=tmp_path), "Settings file")["state"] == "bad"


def test_a_look_that_breaks_is_a_line_and_the_others_go_on(home, tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "database", lambda *a: 1 / 0)
    found = doctor.look(home, port=1, root=tmp_path)
    assert "ZeroDivisionError" in _of(found, "Database")["said"] and _of(found, "Python")


def test_a_damaged_database_is_told_and_a_big_empty_one_gives_its_room_back(home, tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "WORTH", 100_000)
    path = home.data_dir / "baton.sqlite3"
    with closing(sqlite3.connect(path)) as conn:
        conn.executemany("INSERT INTO t VALUES (?)", [("y" * 4000,)] * 600)
        conn.commit()
        conn.execute("DELETE FROM t")
        conn.commit()
    found = doctor.look(home, port=1, root=tmp_path)
    assert _of(found, "Database")["do"] == "baton doctor --fix"
    size = path.stat().st_size
    assert "given back" in doctor.fix(home, found)[0] and path.stat().st_size < size - 1_000_000
    assert doctor.fix(home, doctor.look(home, port=1, root=tmp_path)) == []
    path.write_bytes(b"this is not a database" * 100)
    assert _of(doctor.look(home, port=1, root=tmp_path), "Database")["state"] == "bad"


def test_another_program_at_its_port_and_older_files_are_told(home, tmp_path, monkeypatch):
    import socket
    with socket.create_server(("127.0.0.1", 0)) as taken:
        assert "another program" in doctor.running(home, tmp_path, taken.getsockname()[1])["said"]
    monkeypatch.setattr(doctor, "answering_build", lambda url: "1111111-css")
    monkeypatch.setattr(doctor, "_run", lambda *argv, **kw: (0, "2" * 40))
    assert doctor.running(home, tmp_path, 1)["state"] == "note"
    monkeypatch.setattr(doctor, "_run", lambda *argv, **kw: (0, "1" * 40))
    assert doctor.running(home, tmp_path, 1)["state"] == "ok"


# ------------------------------------------------------------------ the orders

def test_the_orders_print_what_there_is(home, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_settings", lambda: home)
    monkeypatch.setattr("baton.watchdog.answering_build", lambda url: "abc1234-x" if ":9123/" in url else "")
    monkeypatch.setattr("baton.reach.program", lambda: None)
    monkeypatch.setattr("baton.service._schtasks", lambda *a: SimpleNamespace(returncode=1, stdout=b""))
    monkeypatch.setattr("baton.service.Service._python", lambda self: "pythonw.exe")
    home.public_url = "https://pc.example.ts.net"
    assert cli.main(["status"]) == 1 and "not running" in capsys.readouterr().out
    (home.data_dir / "serving.json").write_text('{"port": 9123}', encoding="utf-8")          # the port of the one that runs
    assert cli.main(["status", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["here"] == "http://127.0.0.1:9123" and said["other"] == "https://pc.example.ts.net" and said["up"] and said["build"] == "abc1234-x"
    assert cli.main(["doctor", "--json"]) == 1
    assert {"found", "done"} == set(json.loads(capsys.readouterr().out))
    assert cli.main(["doctor"]) == 1 and " NO   Huo" in capsys.readouterr().out
    if os.name == "nt":
        assert cli.main(["service", "status"]) == 1 and "Starts with Windows: no" in capsys.readouterr().out
        monkeypatch.setattr(cli, "_under_way", lambda folder: 2)
        for order in ("restart", "uninstall"):
            assert cli.main(["service", order]) == 1 and "2 task(s) under way" in capsys.readouterr().err
    else:
        assert cli.main(["service", "install"]) == 2


def test_status_still_keeps_a_status_md(tmp_path, capsys):
    (tmp_path / "STATUS.md").write_text("---\nname: x\nstatus: active\nupdated: 2026-12-01\nupdated_by: human\n---\n\n## Next\n- [ ] One\n", encoding="utf-8")
    assert cli.main(["status", "compact", str(tmp_path / "STATUS.md"), "--dry-run"]) == 0


def test_the_code_for_a_terminal_is_the_same_as_the_one_of_the_page():
    said = "https://pc.example.ts.net/"
    grid, rows = qr.matrix(said), []
    for line in qr.text(said).split("\n"):
        body = re.sub(r"\x1b\[[\d;]*m", "", line)
        rows += [[c in " ▄" for c in body], [c in " ▀" for c in body]]
    assert [row[2:2 + len(grid)] for row in rows[2:2 + len(grid)]] == [[bool(cell) for cell in row] for row in grid]
    assert not any(rows[0] + rows[1])           # the margin
