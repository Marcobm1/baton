"""HX-93: every program of this computer at once: its name, who opened it, its memory and how long it has worked.

psutil asks Windows about one program at a time, and for those of the system and of other users it takes a long
way round: 580 of them took ten seconds, twice, for a list that is looked at for one. Windows also tells all of them
in one answer (`NtQuerySystemInformation`, what its own Task Manager reads), in a few milliseconds. Elsewhere, and if
that answer ever comes in another shape, psutil is asked as before.
"""

from __future__ import annotations

import ctypes
import logging
import os
import struct
import sys
from typing import NamedTuple

import psutil

_log = logging.getLogger(__name__)


class Program(NamedTuple):
    pid: int
    parent: int
    name: str
    memory: int             # bytes in use
    worked: float           # seconds of processor since it began
    began: float            # when, in seconds since 1970, as psutil tells it


_PROCESSES = 5              # SystemProcessInformation
_TOO_SMALL = -1073741820    # STATUS_INFO_LENGTH_MISMATCH
_HEAD = 184                 # bytes of an entry that are read here, on 64 bits
_MOST = 64 * 1024 * 1024
_1970 = 11_644_473_600      # Windows counts from 1601


def _windows() -> list[Program]:
    ask = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    ask.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
    ask.restype = ctypes.c_long
    size, needed = 1024 * 1024, ctypes.c_ulong()
    while True:
        room = ctypes.create_string_buffer(size)
        said = ask(_PROCESSES, room, size, ctypes.byref(needed))
        if said == 0:
            break
        if said != _TOO_SMALL or size >= _MOST:
            raise OSError(f"NtQuerySystemInformation answered {said:#x}")
        size = min(_MOST, max(size * 2, needed.value + 65536))        # others can begin between the two questions
    return read(room.raw, ctypes.addressof(room))


def read(raw: bytes, base: int) -> list[Program]:
    """The entries of that answer. `base` is where it was in memory: the names are after each entry, and it says where."""
    found, at = [], 0
    while at + _HEAD <= len(raw):
        further, = struct.unpack_from("<I", raw, at)
        began, user, kernel = struct.unpack_from("<qqq", raw, at + 32)
        length, = struct.unpack_from("<H", raw, at + 56)
        where, = struct.unpack_from("<Q", raw, at + 64)
        pid, parent = struct.unpack_from("<QQ", raw, at + 80)
        memory, = struct.unpack_from("<Q", raw, at + 144)
        start = where - base
        name = raw[start:start + length].decode("utf-16-le", "replace") if where and 0 <= start <= len(raw) - length else ""
        found.append(Program(pid, parent, name, memory, (user + kernel) / 1e7, max(0.0, began / 1e7 - _1970)))
        if not further:
            break
        at += further
    return found


def _asked() -> list[Program]:
    found = []
    for proc in psutil.process_iter(["ppid", "name", "memory_info", "cpu_times", "create_time"]):
        said = proc.info
        times = said["cpu_times"]
        found.append(Program(proc.pid, said["ppid"] or 0, said["name"] or "", said["memory_info"].rss if said["memory_info"] else 0,
                             times.user + times.system if times else 0.0, said["create_time"] or 0.0))
    return found


def every() -> dict[int, Program]:
    """{pid: it} of all of them now."""
    if os.name == "nt" and sys.maxsize > 2 ** 32:
        try:
            found = {one.pid: one for one in _windows()}
            if os.getpid() in found:
                return found
            _log.warning("Windows gave a list of programs without this one; they are asked one by one")
        except (OSError, AttributeError, struct.error) as exc:
            _log.warning("Windows did not give the list of programs at once (%s); they are asked one by one", type(exc).__name__)
    return {one.pid: one for one in _asked()}


def family(all_: dict[int, Program], pid: int) -> list[int]:
    """A program and all it opened, at any depth. Windows keeps the number of a parent that ended and gives it to
    another later: one that is older than its parent is not its child."""
    under: dict[int, list[int]] = {}
    for one in all_.values():
        under.setdefault(one.parent, []).append(one.pid)
    found, seen = [pid], {pid}
    for each in found:
        for child in under.get(each, ()):
            if child not in seen and (each not in all_ or all_[child].began >= all_[each].began - .1):
                seen.add(child)
                found.append(child)
    return found
