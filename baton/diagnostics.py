"""HX-75: what the settings page tells about Huo itself: its log, the programs it runs, what it keeps on
the disk, what the last update brought and the licences of what it uses. Read only, except two orders of
his: end a program that Huo started and nobody owns any more, and give back the room the database no
longer uses. Every line of the log leaves without secrets (`secret_scrub`) and without his home folder.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import time
from collections import deque
from pathlib import Path
from typing import Any

import psutil

from . import chat_copies, db, processes, update_copy
from .secret_scrub import scrub

_log = logging.getLogger(__name__)

LOG = "baton.log"
READ = 3_000_000                # bytes of the end of the log looked at
LINES, MOST = 300, 2000
_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) (DEBUG|INFO|WARNING|ERROR|CRITICAL):?\s*(.*)$")
_REQUEST = re.compile(r'^\S+:\d+ - "[A-Z]+ ')
LEVELS = {"all": 0, "warn": 1, "bad": 2}
_RANK = {"WARNING": 1, "ERROR": 2, "CRITICAL": 2}
SAMPLE = .4                     # seconds between two looks at the processor
WALK = 6.0                      # and the most that measuring the folders may take


# ------------------------------------------------------------------------ log

def log_lines(data_dir: Path, *, level: str = "all", find: str = "", limit: int = LINES) -> dict[str, Any]:
    """The last entries of Huo's log, the latest first. One that takes several lines (a traceback) is one."""
    path, least, wanted = Path(data_dir) / LOG, LEVELS.get(level, 0), find.strip().lower()
    try:
        with path.open("rb") as file:
            size = file.seek(0, os.SEEK_END)
            file.seek(max(0, size - READ))
            text = file.read().decode("utf-8", "replace")
    except OSError:
        return {"entries": [], "size": 0, "more": False}
    if size > READ:
        text = text.split("\n", 1)[-1]          # the first line is half of one
    found: deque[dict[str, Any]] = deque(maxlen=max(1, min(limit, MOST)))
    dropped, now, home = 0, None, str(Path.home())

    def close() -> None:
        nonlocal dropped
        if now is None or now["rank"] < least or wanted and wanted not in now["text"].lower():
            return
        # The page itself asks all day: those lines are left out unless he looks for them.
        if not wanted and not now["rank"] and _REQUEST.match(now["text"]):
            return
        # What is searched is what he reads: a search must not tell whether a hidden key begins like that.
        if wanted and wanted not in tidy(now["text"], home).lower():
            return
        dropped += len(found) == found.maxlen
        found.append(now)

    for line in text.splitlines():
        head = _LINE.match(line)
        if head:
            close()
            now = {"at": head[1], "level": {0: "info", 1: "warn", 2: "bad"}[_RANK.get(head[2], 0)], "rank": _RANK.get(head[2], 0), "text": head[3]}
        elif now is not None and line.strip():
            now["text"] += "\n" + line
    close()
    entries = [{"at": e["at"], "level": e["level"], "text": tidy(e["text"], home)[:8000]} for e in reversed(found)]
    return {"entries": entries, "size": size, "more": bool(dropped)}


def tidy(text: str, home: str) -> str:
    text = scrub(text)
    for one in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")} if len(home) > 3 else ():
        text = text.replace(one, "~")
    return text


# ------------------------------------------------------------------ programs

def _agents(ctx: Any) -> dict[int, dict[str, str]]:
    """{pid: whose it is} of the programs of tasks and chats."""
    found: dict[int, dict[str, str]] = {}
    for task_id, proc in list(ctx.runner._procs.items()):
        task = ctx.store.get(task_id)
        found[proc.pid] = {"kind": "task", "name": task.title if task else task_id, "href": f"/tasks/{task_id}"}
    for chat in ctx.agent_chats.open_chats():
        proc = getattr(getattr(chat, "client", None), "proc", None)
        if proc is not None:
            tid = str(getattr(chat, "_thread_id", "") or "")
            thread = ctx.chat_history.get_thread(tid) if tid else None
            found[proc.pid] = {"kind": "chat", "id": chat.id, "name": (thread or {}).get("title") or chat.folder_label,
                               "href": f"/chat?agent={chat.agent}&thread={tid}" if tid else ""}
    return found


def opener(ctx: Any, port: int) -> tuple[int, dict[str, str]] | None:
    """HX-78: (pid, whose it is) of the task or chat of Huo that opened, at any depth, the program at the other
    end of a connection of this computer. Asked to the system, not to the caller. None: nobody of Huo, or it
    cannot be known (a program that let go of the one that opened it)."""
    try:
        me = psutil.Process().pid
        pid = next((c.pid for c in psutil.net_connections("tcp") if c.laddr and c.laddr.port == port and c.pid and c.pid != me), None)
        if pid is None:
            return None
        caller = psutil.Process(pid)
        line = [caller.pid, *(p.pid for p in caller.parents())]
    except psutil.Error as exc:
        _log.info("The program behind a connection could not be told (%s)", type(exc).__name__)
        return None
    agents = _agents(ctx)
    return next(((pid, agents[pid]) for pid in line if pid in agents), None)


def _owners(ctx: Any) -> dict[int, dict[str, str]]:
    """{pid: whose it is} of what each part of Huo has started."""
    found = _agents(ctx)
    for row in ctx.models.overview(ctx.lang)["models"]:
        if row.get("pid"):
            found[int(row["pid"])] = {"kind": "model", "name": str(row.get("name") or row.get("id") or ""), "href": "/models"}
    return found


def _family(proc: psutil.Process) -> list[psutil.Process]:
    try:
        return [proc, *proc.children(recursive=True)]
    except psutil.Error:
        return [proc]


def heaviest(ctx: Any, most: int = 5) -> list[dict[str, Any]]:
    """HX-91: the tasks and chats that hold most memory, each with all it opened."""
    agents = _agents(ctx)
    if not agents:
        return []
    now = processes.every()
    found = [{**owner, "memory": sum(now[one].memory for one in processes.family(now, pid))} for pid, owner in agents.items() if pid in now]
    return sorted(found, key=lambda one: -one["memory"])[:most]


def programs(ctx: Any) -> dict[str, Any]:
    """What Huo runs, each with all it opened, and what uses most of the PC now. It takes a moment."""
    me, owners = os.getpid(), _owners(ctx)
    before, start = processes.every(), time.monotonic()
    time.sleep(SAMPLE)
    now, passed = processes.every(), time.monotonic() - start
    whole = passed * (psutil.cpu_count() or 1)

    def cpu(pid: int) -> float:
        """What it worked between the two looks, out of all this computer can. One that began meanwhile has no first look."""
        was = before.get(pid)
        return max(0.0, now[pid].worked - was.worked) / whole * 100 if was and abs(was.began - now[pid].began) < .5 else 0.0

    ours = processes.family(now, me)
    families = [processes.family(now, pid) for pid in ours if pid != me and now[pid].parent == me]
    mine = []
    for family in families:
        owner = next((owners[pid] for pid in family if pid in owners), None)
        mine.append({"pid": family[0], "since": now[family[0]].began, "program": now[family[0]].name, "parts": len(family), "cpu": round(sum(map(cpu, family)), 1),
                     "memory": sum(now[pid].memory for pid in family), **(owner or {"kind": "other", "name": "", "href": ""})})
    named: dict[str, list[float]] = {}
    for one in now.values():
        if one.pid in ours or one.pid <= 4:     # 0 and 4 are Windows itself: the first one is what is left over
            continue
        both = named.setdefault(re.sub(r"\.exe$", "", one.name or "?", flags=re.I), [0.0, 0])
        both[0] += cpu(one.pid)
        both[1] += one.memory
    top = [{"name": name, "cpu": round(busy, 1), "memory": int(size)} for name, (busy, size) in
           sorted(named.items(), key=lambda one: (-round(one[1][0]), -one[1][1]))[:6]]
    return {"huo": {"pid": me, "cpu": round(cpu(me), 1), "memory": now[me].memory if me in now else 0},
            "mine": sorted(mine, key=lambda one: (-one["cpu"], -one["memory"])), "top": top}


def end_program(ctx: Any, pid: int, since: float) -> bool:
    """End a program Huo opened that no task, chat or model owns, with all it opened. `since` is when it
    began: a number the system has given to another program since is not touched. False: it is not one."""
    if pid in _owners(ctx):
        return False
    found = next((c for c in psutil.Process().children() if c.pid == pid), None)
    if found is None:
        return False
    try:
        if abs(found.create_time() - since) > .5 or any(p.pid in _owners(ctx) for p in _family(found)):
            return False
        family = _family(found)
        for proc in reversed(family):
            proc.terminate()
        _, left = psutil.wait_procs(family, timeout=4)
        for proc in left:
            proc.kill()
    except psutil.NoSuchProcess:
        return True
    except psutil.Error as exc:
        _log.warning("A program could not be ended (%s)", type(exc).__name__)
        return False
    return True


# ---------------------------------------------------------------------- disk

def _weigh(path: Path, until: float) -> tuple[int, bool]:
    """(bytes, whether all of it was counted) of a file or a folder. Links are not followed."""
    try:
        if not path.is_dir():
            return path.stat().st_size, True
    except OSError:
        return 0, True
    total, stack = 0, [path]
    while stack:
        if time.monotonic() > until:
            return total, False
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total, True


# What each name in the data folder is; the rest is "other".
_PARTS = {"database": ("baton.sqlite3", "baton.sqlite3-wal", "baton.sqlite3-shm", *(f"{name}.sqlite3{more}" for name in ("townhall", "orchestration", "ranking") for more in ("", "-wal", "-shm"))),
          "logs": (LOG, LOG + ".1", "update-restart.log", "updates.jsonl"), "worktrees": ("worktrees",), "copies": ("copies",), "update": (update_copy.FOLDER,),
          "files": ("chat-uploads", "chat-files", "chat-stash"), "tasks": ("tasks", "artifacts")}


def _copies_elsewhere(data_dir: Path) -> list[Path]:
    """HX-90: the copies he keeps in another folder count too."""
    away = chat_copies.elsewhere(data_dir)
    return [c["path"] for c in chat_copies.every(data_dir) if c["path"].parent in away] if away else []


def storage(data_dir: Path) -> list[dict[str, Any]]:
    """[{key, bytes, whole}] of what Huo keeps, the largest first."""
    data_dir, until = Path(data_dir), time.monotonic() + WALK
    names = {name: key for key, some in _PARTS.items() for name in some}
    sizes: dict[str, list[Any]] = {}
    try:
        inside = list(data_dir.iterdir())
    except OSError:
        return []
    for path in inside:
        size, whole = _weigh(path, until)
        one = sizes.setdefault(names.get(path.name, "other"), [0, True])
        one[0] += size
        one[1] = one[1] and whole
    for path in _copies_elsewhere(data_dir):
        size, whole = _weigh(path, until)
        one = sizes.setdefault("copies", [0, True])
        one[0], one[1] = one[0] + size, one[1] and whole
    return [{"key": key, "bytes": size, "whole": whole} for key, (size, whole) in sorted(sizes.items(), key=lambda x: -x[1][0]) if size]


def compact(data_dir: Path) -> int:
    """Give the disk back what the database no longer uses. Bytes freed. sqlite3.Error when it is in use."""
    def weight() -> int:                        # what is not yet in the file waits in its journal
        return sum(_weigh(Path(data_dir) / name, time.monotonic() + 1)[0] for name in ("baton.sqlite3", "baton.sqlite3-wal"))

    before = weight()
    with db.connect(data_dir) as conn:
        conn.commit()
        conn.isolation_level = None
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return max(0, before - weight())


COMPACT_ERRORS = (sqlite3.Error, OSError)


# ------------------------------------------------------------------- updates

_brought: dict[tuple[Any, ...], list[dict[str, Any]]] = {}


def brought(updater: Any, limit: int = 12, span: str = "") -> list[dict[str, Any]]:
    """The latest changes of the Huo that is running, or those of `span` ("old..new"): [{title, number, at}]."""
    asked = (str(getattr(updater, "root", "")), span or getattr(updater, "running", ""), limit)
    if asked in _brought:                        # HX-98: what is behind a commit does not change, and git takes 35 ms
        return list(_brought[asked])
    try:
        said = updater.git("log", asked[1], f"-{limit * 3}", "--merges", "--first-parent", "--format=%ct%x09%s%x09%b%x1e")
    except (OSError, RuntimeError, AttributeError) as exc:
        _log.info("Could not read what the last updates brought (%s)", type(exc).__name__)
        return []
    out = []
    for one in said.split("\x1e"):
        at, _, rest = one.strip().partition("\t")
        subject, _, body = rest.partition("\t")
        number = re.match(r"Merge pull request #(\d+)", subject)
        title = next((line.strip() for line in body.splitlines() if line.strip()), subject)
        if at.isdigit() and number:
            out.append({"title": title[:200], "number": int(number[1]), "at": int(at)})
    if asked[0]:
        if len(_brought) > 20:
            _brought.clear()
        _brought[asked] = out[:limit]
    return out[:limit]


# ------------------------------------------------------------------ licences

NAMES = {"icons": "Lucide", "lobe-icons": "Lobe Icons", "mermaid": "Mermaid", "xterm": "xterm.js", "katex": "KaTeX", "temml": "Temml"}


def licences(static: Path) -> list[dict[str, str]]:
    """The licence texts Huo serves beside what it uses of others."""
    found = [(NAMES.get(name := p.name.split("-LICENSE")[0], name), p.name) for p in static.glob("*-LICENSE.txt")]
    found += [(p.stem.replace("-", " ").replace("OFL", "").strip().title() or p.stem, f"fonts/{p.name}") for p in (static / "fonts").glob("*.txt")]
    return [{"name": name, "href": "/static/" + path} for name, path in sorted(found)]


# -------------------------------------------------------------------- charts

def day(samples: list[dict[str, Any]], now: float, points: int = 96) -> dict[str, list[float | None]]:
    """The last 24 hours of a machine in `points` steps: {cpu_pct, ram_pct, gpu_pct, gpu_temp_c}, each the
    mean of its step, or None where there was nothing."""
    step = 86400 / points
    sums: dict[str, list[list[float]]] = {key: [[] for _ in range(points)] for key in ("cpu_pct", "ram_pct", "gpu_pct", "gpu_temp_c")}
    for one in samples:
        at = int((float(one["ts"]) - (now - 86400)) // step)
        if 0 <= at < points:
            for key, steps in sums.items():
                if one.get(key) is not None:
                    steps[at].append(float(one[key]))
    return {key: [round(sum(s) / len(s), 1) if s else None for s in steps] for key, steps in sums.items() if any(steps)}


def path(values: list[float | None], *, top: float = 100.0, wide: int = 240, high: int = 40) -> str:
    """The line of a chart as an SVG path, broken where nothing was measured."""
    out, drawing = [], False
    for i, value in enumerate(values):
        if value is None:
            drawing = False
            continue
        x, y = i * wide / max(1, len(values) - 1), high - min(max(value, 0), top) * high / top
        out.append(f"{'L' if drawing else 'M'}{x:.1f} {y:.1f}")
        drawing = True
    return " ".join(out)
