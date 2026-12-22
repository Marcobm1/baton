"""HX-93: every program of the computer in one look."""

from __future__ import annotations

import os
import struct
import subprocess
import sys

import psutil
import pytest

from baton import processes
from baton.processes import Program


def _answer(*programs, base=0x10000):
    """What Windows answers: entries one after the other, each with its name behind it."""
    raw = b""
    for i, (pid, parent, name, memory, worked, began) in enumerate(programs):
        said = name.encode("utf-16-le")
        entry = bytearray(processes._HEAD + len(said) + (-len(said) % 8))
        struct.pack_into("<I", entry, 0, len(entry) if i < len(programs) - 1 else 0)
        struct.pack_into("<qqq", entry, 32, int((began + processes._1970) * 1e7), int(worked * 5e6), int(worked * 5e6))
        struct.pack_into("<HHIQ", entry, 56, len(said), len(said) + 2, 0, base + len(raw) + processes._HEAD if said else 0)
        struct.pack_into("<QQ", entry, 80, pid, parent)
        struct.pack_into("<Q", entry, 144, memory)
        entry[processes._HEAD:processes._HEAD + len(said)] = said
        raw += bytes(entry)
    return raw, base


def test_the_answer_of_windows_is_read_entry_by_entry():
    raw, base = _answer((0, 0, "", 8192, 100, 0), (4, 0, "System", 1, 2, 3), (900, 4, "niño.exe", 5_000_000_000, 1.5, 1_766_000_000))
    assert processes.read(raw, base) == [Program(0, 0, "", 8192, 100.0, 0.0), Program(4, 0, "System", 1, 2.0, 3.0), Program(900, 4, "niño.exe", 5_000_000_000, 1.5, 1_766_000_000.0)]


def test_an_answer_cut_short_or_with_a_name_elsewhere_breaks_nothing():
    raw, base = _answer((1, 0, "one", 1, 0, 0), (2, 0, "two", 1, 0, 0))
    assert [one.pid for one in processes.read(raw[:-40], base)] == [1]
    assert [one.name for one in processes.read(raw, base - 100_000)] == ["", ""] and processes.read(b"", 0) == []


def test_a_look_tells_this_program_and_what_it_opened():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        now, me = processes.every(), psutil.Process()
        mine = now[os.getpid()]
        assert mine.parent == me.ppid() and mine.name == me.name() and abs(mine.began - me.create_time()) < .5
        assert mine.memory > 1_000_000 and 0 < mine.worked <= sum(me.cpu_times()[:2]) + .5
        assert child.pid in processes.family(now, os.getpid()) and os.getpid() not in processes.family(now, child.pid)
    finally:
        child.kill()
        child.wait()


@pytest.mark.skipif(os.name != "nt", reason="the answer of Windows")
def test_windows_is_asked_once_and_not_program_by_program(monkeypatch):
    monkeypatch.setattr(processes, "_asked", lambda: pytest.fail("asked one by one"))
    assert os.getpid() in processes.every()


def test_without_that_answer_they_are_asked_one_by_one(monkeypatch, caplog):
    def refuse():
        raise OSError("no")

    monkeypatch.setattr(processes.os, "name", "nt")
    monkeypatch.setattr(processes, "_asked", lambda: [Program(7, 1, "seven", 1, 1.0, 1.0)])
    monkeypatch.setattr(processes, "_windows", refuse)
    assert list(processes.every()) == [7] and "OSError" in caplog.text
    monkeypatch.setattr(processes, "_windows", lambda: [Program(8, 1, "eight", 1, 1.0, 1.0)])      # a list this program is not in
    assert list(processes.every()) == [7]


def test_a_number_used_again_joins_no_family():
    everyone = {one.pid: one for one in (Program(10, 1, "huo", 1, 0, 100), Program(11, 10, "mine", 1, 0, 101), Program(12, 11, "deep", 1, 0, 102),
                                         Program(13, 10, "older", 1, 0, 50), Program(14, 13, "of the older", 1, 0, 120), Program(15, 15, "itself", 1, 0, 1))}
    assert processes.family(everyone, 10) == [10, 11, 12] and processes.family(everyone, 15) == [15] and processes.family(everyone, 99) == [99]


