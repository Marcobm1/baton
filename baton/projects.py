"""HX-68: the projects of the chat as he wants them: the folders he adds, and what each one has of its own.

Huo finds the clones that are right under BATON_LOCAL_ROOT by itself. Here are the ones he adds from the page, and,
for any project: its name, its icon, whether the lists show it, what a new conversation in it starts with, how the
branches of its copies begin and whether it follows GitHub (`project_sources.py`).

- A folder comes only from inside BATON_LOCAL_ROOT or one of his work folders, and is named by its root and a relative
  path. Where links end is what counts, when it is added and each time it is used: one that leads out is as if it were not there.
- Its key is the repository's (`owner/name`) when it comes from GitHub, and `_local/name` when it does not: no account
  of GitHub starts with "_". `rekey()` changes it when he publishes it.
- "Taken out" hides it from the lists and nothing else: its files, its conversations and its tasks stay as they are.
- `start` are first values, not rules: what he chooses in a conversation wins. One that leaves the agent freer than his
  usual is saved only with `sure`, which the page sends after he has read what it means. Nothing else writes it: no file of
  a repository can.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any

from . import agent_prefs, chat_copies, db, own_settings, workbench
from .agents import repo_key
from .chat_rules import LEVELS
from .config import Settings, work_folder_slug
from .folder_changes import SKIP_DIRS
from .workbench import WorkbenchError
from .worktree import _origin_url_from_git_config, _remote_repo

LOCAL = "_local/"
PINNED = "pinned_projects"           # HX-58: the ones that go first, in the `meta` table
MAX_ADDED, MAX_NAME, MAX_PINNED, MAX_WORDS = 200, 60, 50, 400
MAX_SHOWN = 500                      # folders of one directory
MODES = ("confirm", "host", "full")
PLACES = ("folder", "copy")
START = ("agent", "model", "effort", "mode", "asks", "place")
HUES = 6
# What the icon can be: a drawing of `static/icons.js`, his letters, or a picture of the project's own.
DRAWN = ("folder", "code", "globe", "bot", "terminal", "book", "rocket", "gamepad", "music", "camera", "chart", "flask", "wrench", "leaf", "heart",
         "home", "map", "cart", "shield", "phone", "cloud", "cube", "star", "spark")
PICTURES = workbench.IMAGES | {".svg": "image/svg+xml", ".ico": "image/x-icon"}
MAX_PICTURE = 1_000_000
_PREFIX = re.compile(r"[A-Za-z0-9][\w.-]*(?:/[A-Za-z0-9][\w.-]*)*[/-]?\Z", re.ASCII)
_DEVICES = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?\Z", re.IGNORECASE)       # Windows has no such file
_lock = threading.Lock()


class ProjectError(Exception):
    """`key` names the page's text (`cp_err_<key>`)."""

    def __init__(self, key: str, status: int = 409, **words: Any):
        super().__init__(key)
        self.key, self.status, self.words = key, status, words


def is_local(key: str) -> bool:
    """A project of this computer alone: nothing to ask GitHub about."""
    return key.startswith(LOCAL)


# ------------------------------------------------------------------ what is kept

def _read(raw: str) -> dict[str, Any]:
    try:
        found = json.loads(raw or "{}")
    except ValueError:                       # silent: as if he had chosen nothing
        return {}
    return found if isinstance(found, dict) else {}


def rows(data_dir: Path) -> dict[str, dict[str, Any]]:
    """What he decided about each project, by its key."""
    with db.connect(data_dir) as conn:
        return {r["key"]: {"key": r["key"], "path": r["path"], "name": r["name"], "icon": _read(r["icon"]), "start": _read(r["start"]), "texts": _read(r["texts"]),
                           "prefix": r["prefix"], "sparse": r["sparse"], "hidden": bool(r["hidden"]), "follow": bool(r["follow"]), "words": r["words"]}
                for r in conn.execute("SELECT * FROM own_projects ORDER BY added_at, key")}


def change(data_dir: Path, key: str, **what: Any) -> None:
    """Keep `what` of one project. The names are this module's, never the page's."""
    values = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v for k, v in what.items()}
    with _lock, db.connect(data_dir) as conn:
        conn.execute("INSERT OR IGNORE INTO own_projects (key, added_at) VALUES (?, ?)", (key, time.time()))
        conn.execute(f"UPDATE own_projects SET {', '.join(f'{k} = ?' for k in values)} WHERE key = ?", (*values.values(), key))


def pinned(data_dir: Path) -> list[str]:
    try:
        found = json.loads(db.meta_value(data_dir, PINNED) or "[]")
    except ValueError:                       # silent: none is first
        return []
    return [k for k in found if isinstance(k, str)] if isinstance(found, list) else []


def pin(data_dir: Path, key: str, on: bool) -> list[str]:
    with _lock:
        kept = [k for k in pinned(data_dir) if k != key]
        kept = [*kept, key][-MAX_PINNED:] if on else kept
        db.set_meta_value(data_dir, PINNED, json.dumps(kept))
    return kept


def arrange(folders: list[dict], first: list[str]) -> list[dict]:
    """For a list to choose from: the pinned ones first, the ones he took out at the end (the page does not
    show them, but a conversation that is in one still finds its folder)."""
    order = {key: n for n, key in enumerate(first)}
    return sorted(folders, key=lambda f: (bool(f.get("hidden")), order.get(f["key"], len(order))))


# ------------------------------------------------------------------ where they can be

def _same(one: Any, other: Any) -> bool:
    return os.path.normcase(str(one)) == os.path.normcase(str(other))


def _within(root: Path, path: Path) -> bool:
    """`path` is inside `root` and is not it. Both with their links resolved."""
    a, b = os.path.normcase(str(root)), os.path.normcase(str(path))
    try:
        return a != b and os.path.commonpath([a, b]) == a
    except ValueError:                       # silent: another drive
        return False


def roots(settings: Settings) -> list[dict[str, Any]]:
    """The folders a project can be in: the one of his clones and his work folders."""
    out: list[dict[str, Any]] = []
    for key, name, raw in [("root", "", settings.local_root), *(("folder:" + work_folder_slug(n), n, p) for n, p in settings.work_folders)]:
        path = Path(os.path.realpath(Path(raw).expanduser())) if raw else None
        if path and path.is_dir() and not any(_same(path, r["path"]) for r in out):
            out.append({"key": key, "name": name or path.name, "path": path})
    return out


def _allowed(settings: Settings, path: Path, among: list[dict[str, Any]] | None = None) -> bool:
    """A folder of his that can be a project: inside a root, and neither Huo's data nor around it."""
    data = Path(os.path.realpath(settings.data_dir))
    return (any(_within(r["path"], path) for r in (roots(settings) if among is None else among))
            and not (_same(data, path) or _within(data, path) or _within(path, data)) and path.is_dir())


def place(settings: Settings, root: str, rel: str) -> tuple[Path, Path]:
    """(the root, the folder) of what the page names, or an error."""
    where = next((r["path"] for r in roots(settings) if r["key"] == root), None)
    if where is None:
        raise ProjectError("root", 404)
    try:
        path = workbench.inside(where, rel)
    except WorkbenchError as exc:
        raise ProjectError("outside", 403) from exc
    if not path.is_dir():
        raise ProjectError("gone", 404)
    return where, path


def repo_at(path: Path) -> str:
    """The repository of GitHub a folder came from, "" for none."""
    return _remote_repo(_origin_url_from_git_config(path))


def browse(settings: Settings, root: str, rel: str, known: dict[str, str]) -> dict[str, Any]:
    """The folders inside one of his. `known`: path -> key of the projects there are."""
    where, here = place(settings, root, rel)
    names = {os.path.normcase(path): key for path, key in known.items()}

    def view(path: Path, name: str, at: str) -> dict[str, Any]:
        return {"name": name, "path": at, "git": workbench.is_repo(path), "repo": repo_at(path), "key": names.get(os.path.normcase(str(path)), "")}

    base, found, more = workbench.clean(rel), [], 0
    try:
        with os.scandir(here) as entries:
            for entry in sorted(entries, key=lambda e: e.name.casefold()):
                if entry.name.startswith((".", "$")) or entry.name in SKIP_DIRS:
                    continue
                real = Path(os.path.realpath(entry.path))
                try:
                    if not entry.is_dir() or not _within(where, real):       # a link that leads out is not offered
                        continue
                except OSError:              # silent: gone, or not his to read
                    continue
                if len(found) >= MAX_SHOWN:
                    more += 1
                else:
                    found.append(view(real, entry.name, f"{base}/{entry.name}".strip("/")))
    except OSError as exc:
        raise ProjectError("gone", 404) from exc
    return {"root": root, "here": {**view(here, here.name, base), "can": _allowed(settings, here), "full": str(here)}, "folders": found, "more": more}


# ------------------------------------------------------------------ adding and taking out

def slug(name: str) -> str:
    """A name as a folder of this computer and a repository of GitHub: "Mi app" -> "mi-app"."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(name or "")) if not unicodedata.combining(c)).lower()
    out = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9._-]+", "-", plain)).strip("-._ ")[:MAX_NAME].rstrip("-._")
    return "" if _DEVICES.match(out) or out.endswith(".git") else out


def folder_name(raw: Any) -> str:
    """A name he wrote for a new folder, as it is, or ProjectError "name"."""
    text = str(raw or "").strip()
    if not re.fullmatch(r"[\w.][\w. -]{0,99}", text) or text.endswith((".", ".git")) or text in (".", "..") or _DEVICES.match(text):
        raise ProjectError("name", 400)
    return text


def clean_name(name: Any) -> str:
    return " ".join("".join(c for c in str(name or "") if c.isprintable()).split())[:MAX_NAME]


def add(settings: Settings, path: Path, known: dict[str, str], *, name: str = "", git: bool = False) -> str:
    """Put a folder on the list and give back its key. One that is there already only shows again.
    `known`: path -> key of what there is. Nothing in the folder changes, but for a `git init` he asked for."""
    path = Path(os.path.realpath(path))
    there = next((key for p, key in known.items() if _same(p, path)), "")
    if there:
        change(settings.data_dir, there, hidden=0)
        return there
    if not _allowed(settings, path):
        raise ProjectError("outside", 403)
    kept = rows(settings.data_dir)
    if sum(bool(r["path"]) for r in kept.values()) >= MAX_ADDED:
        raise ProjectError("many", n=MAX_ADDED)
    repo = repo_at(path)
    other = next((p for p, key in known.items() if key == repo), "") if repo else ""
    if other:
        raise ProjectError("have", repo=repo, path=other)
    if git and not workbench.is_repo(path):
        try:
            workbench.git(path, ["init", "-q", "-b", "main"])
        except WorkbenchError as exc:
            raise ProjectError("git", 502) from exc
    key = repo or _free(slug(path.name) or "project", kept)
    change(settings.data_dir, key, path=str(path), hidden=0, **({"name": name} if name else {}))
    return key


def _free(name: str, kept: dict[str, Any]) -> str:
    n, key = 1, LOCAL + name
    while key in kept:
        n += 1
        key = f"{LOCAL}{name}-{n}"
    return key


def _added(settings: Settings, kept: dict[str, dict[str, Any]]) -> dict[str, Path]:
    """The ones he added whose folder is still where it was and still his to use."""
    mine = {key: Path(r["path"]) for key, r in kept.items() if r["path"]}
    if not mine:
        return {}
    among = roots(settings)
    return {key: path for key, path in mine.items() if _same(os.path.realpath(path), path) and _allowed(settings, path, among)}


def clones(settings: Settings) -> dict[str, Path]:
    """For `LocalRepos`: the ones he added that come from GitHub, so tasks and pull requests know them too."""
    return {key: path for key, path in _added(settings, rows(settings.data_dir)).items() if not is_local(key)}


def local(settings: Settings, kept: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The projects of this computer alone, as `ctx.chat_folders()` lists them. One without Git is "plain":
    it has no copies and no changes to show."""
    return [{"key": key, "label": kept[key]["name"] or path.name, "path": path, **({} if workbench.is_repo(path) else {"kind": "plain"})}
            for key, path in _added(settings, kept).items() if is_local(key)]


def paths(settings: Settings) -> list[Path]:
    """Every folder he added, for what looks over them (`guard_watch`)."""
    return list(_added(settings, rows(settings.data_dir)).values())


# ------------------------------------------------------------------ what it has of its own

def icon(raw: Any) -> dict[str, Any]:
    """An icon as it is kept, {} for the one it has by itself. ProjectError for anything else."""
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise ProjectError("asked", 400)
    kind, hue = raw.get("kind"), raw.get("hue")
    out: dict[str, Any] = {"kind": kind}
    if hue is not None and type(hue) is int and 0 <= hue < HUES:
        out["hue"] = hue
    if kind == "letters":
        text = "".join(c for c in str(raw.get("text") or "") if c.isalnum())[:2]
        if text:
            out["text"] = text
        return out if len(out) > 1 else {}
    if kind == "drawn" and raw.get("name") in DRAWN:
        return out | {"name": raw["name"]}
    if kind == "file" and Path(str(raw.get("path") or "")).suffix.lower() in PICTURES:
        try:
            return {"kind": "file", "path": workbench.clean(raw["path"])}
        except WorkbenchError as exc:
            raise ProjectError("outside", 403) from exc
    raise ProjectError("asked", 400)


def picture(folder: Path, rel: str) -> tuple[Path, str]:
    """The file of an icon and its type."""
    try:
        target = workbench.inside(folder, rel)
        kind = PICTURES.get(target.suffix.lower())
        if kind and target.is_file() and target.stat().st_size <= MAX_PICTURE:
            return target, kind
    except (WorkbenchError, OSError) as exc:
        raise ProjectError("gone", 404) from exc
    raise ProjectError("gone", 404)


def prefix(raw: Any) -> str:
    """How the branches of its copies begin; "" for Huo's own."""
    text = str(raw or "").strip()
    if text and (len(text) > 40 or not _PREFIX.match(text) or ".." in text or ".lock" in text or text.endswith(".")):
        raise ProjectError("prefix", 400)
    return "" if text == chat_copies.PREFIX else text


def sparse(raw: Any) -> str:
    """HX-90: the patterns of the files a new copy has, one a line, as git's sparse checkout reads them; "" for all of them."""
    lines = [line.strip() for line in str(raw or "").splitlines()]
    lines = list(dict.fromkeys(line for line in lines if line and not line.startswith("#")))
    if len(lines) > 60 or any(len(line) > 200 or not line.isprintable() for line in lines) or lines and all(line.startswith("!") for line in lines):
        raise ProjectError("sparse", 400)
    return "\n".join(lines)


def words(raw: Any) -> str:
    """The names dictation spells as he does in it, in one line. They are a hint of spelling for the model that listens."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(raw or "")).split())[:MAX_WORDS]


def said(data_dir: Path, folder_key: str) -> str:
    """Those words, for a conversation in the project or in a copy of it."""
    return rows(data_dir).get(repo_key(folder_key), {}).get("words", "") if folder_key else ""


def start(raw: Any) -> dict[str, str]:
    """What a new conversation starts with, checked. A value left out is his usual."""
    if not isinstance(raw, dict) or not all(isinstance(raw.get(k, ""), str) for k in START):
        raise ProjectError("asked", 400)
    agent, model, effort, mode, asks, where = (raw.get(k, "").strip() for k in START)
    if agent and agent not in agent_prefs.MANAGED or model and not agent_prefs.is_model(agent, model) \
            or effort and not re.fullmatch("[a-z]{1,12}", effort) or mode not in ("", *MODES) or asks not in ("", *LEVELS) or where not in ("", *PLACES):
        raise ProjectError("asked", 400)
    model = model if agent else ""
    found = {"agent": agent, "model": model, "effort": effort if model else "", "mode": mode, "asks": asks if mode != "full" else "", "place": where}
    return {k: v for k, v in found.items() if v}


def texts(raw: Any) -> dict[str, str]:
    """HX-89: how the commits and pull requests of this project are written, checked; what is left out is as in general."""
    if not isinstance(raw, dict) or not isinstance(raw.get("rules", ""), str) or raw.get("conventional", "") not in ("", "on", "off"):
        raise ProjectError("asked", 400)
    rules = own_settings.SETTINGS["git_rules"].read(raw.get("rules", ""))
    return {k: v for k, v in (("rules", rules), ("conventional", raw.get("conventional", ""))) if v}


def freer(new: dict[str, str], old: dict[str, str], usual: str) -> list[str]:
    """What of `new` gives an agent more freedom than his usual and than what this project had ("full", "host",
    "auto", "edits"); nothing when it asks for the same or for less. `usual`: his choice for every chat."""
    mode, asks, out = new.get("mode", ""), new.get("asks", ""), []
    if mode in ("full", "host") and mode != old.get("mode"):
        out.append(mode)
    if asks and asks != old.get("asks") and LEVELS.index(asks) > LEVELS.index(usual if usual in LEVELS else LEVELS[0]):
        out.append(asks)
    return out


def dressed(kept: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """What the page needs of each project he changed something of, by its key."""
    out = {}
    for key, row in kept.items():
        own = {k: row[k] for k in ("name", "icon", "start", "hidden") if row[k]}
        if is_local(key) and "name" not in own and row["path"]:
            own["name"] = Path(row["path"]).name
        if own:
            out[key] = own
    return out


# ------------------------------------------------------------------ another key

def rekey(data_dir: Path, notes: Any, old: str, new: str) -> None:
    """A project of this computer has a repository on GitHub now: what was kept under its old key goes to the new
    one (its conversations and their sessions, its commands, its notes, what he decided about it)."""
    if not is_local(old) or is_local(new):
        raise ProjectError("asked", 400)
    if any(c["repo"] == old for c in chat_copies.every(data_dir)):
        raise ProjectError("copies")
    text = notes.read(old)
    if text.text.strip() and text.accepted and not notes.read(new).text.strip():
        notes.save(new, text.text)
        notes.save(old, "")
    first = pinned(data_dir)
    with _lock, db.connect(data_dir) as conn:
        conn.execute("DELETE FROM own_projects WHERE key = ?", (new,))
        conn.execute("UPDATE own_projects SET key = ? WHERE key = ?", (new, old))
        for table in ("chat_threads", "chat_sessions"):
            conn.execute(f"UPDATE {table} SET folder_key = ?, folder_label = ? WHERE folder_key = ?", (new, new, old))
        conn.execute("UPDATE project_commands SET folder = ? WHERE folder = ?", (new, old))
        conn.execute("UPDATE aides SET folder_key = ? WHERE folder_key = ?", (new, old))
        conn.execute("UPDATE recurring_templates SET folder = ? WHERE folder = ?", (new, old))
    if old in first:
        db.set_meta_value(data_dir, PINNED, json.dumps([new if k == old else k for k in first]))
