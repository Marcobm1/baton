"""HX-81: the keyboard shortcuts of Huo: one list, and what the owner changed of it.

A press is written like `Ctrl+Shift+O`: the modifiers in that order and one key, named as
`static/keys.js` names it. A letter or a digit is where it is on the keyboard; a sign is the one that
comes out. On a Mac, Ctrl is ⌘. What he changed is in the `meta` table, so it holds on every device.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import db

KEPT = "own_keys"
MOST = 3                      # presses for one thing

# Ctrl or Alt with one key, or a function key by itself: what is only letters is for writing.
_NAMED = "Enter|Tab|Space|Backspace|Delete|Home|End|PageUp|PageDown|ArrowUp|ArrowDown|ArrowLeft|ArrowRight|Backquote"
_PRESS = re.compile(rf"(?:(?=Ctrl\+|Alt\+)(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:[A-Z0-9]|F(?:[1-9]|1[0-2])|{_NAMED}|[^\w\s])|(?:Shift\+)?F(?:[1-9]|1[0-2]))")


@dataclass(frozen=True)
class Command:
    group: str
    keys: tuple[str, ...] = ()
    fixed: bool = False       # part of how a text box or a terminal works: shown, not changed


COMMANDS: dict[str, Command] = {
    "new": Command("chats", ("Ctrl+Shift+O",)), "up": Command("chats", ("Alt+ArrowUp",)), "down": Command("chats", ("Alt+ArrowDown",)),
    "nth": Command("chats", ("Alt+1 … 9",), True), "recent": Command("chats", ("Alt+Backquote",)), "find": Command("chats", ("Ctrl+F",)),
    "jump": Command("chats", ("Ctrl+K",)), "list": Command("chats", ("Ctrl+B",)), "pin": Command("chats", ("Ctrl+Shift+P",)),
    "done": Command("chats"), "archive": Command("chats", ("Ctrl+Shift+S",)), "rename": Command("chats", ("F2",)), "link": Command("chats", ("Ctrl+Shift+L",)),
    "retitle": Command("chats", ("Shift+F2",)), "popout": Command("chats", ("Alt+Shift+O",)), "path": Command("chats", ("Alt+Shift+C",)),
    "pull_number": Command("chats", ("Alt+Shift+K",)),
    "undo": Command("chats", ("Ctrl+Z",)),
    "send": Command("write", ("Enter",), True), "other": Command("write", ("Ctrl+Enter",), True), "next": Command("write", ("Alt+Enter",), True),
    "line": Command("write", ("Shift+Enter",), True), "keep": Command("write", ("Ctrl+S",)), "before": Command("write", ("ArrowUp",), True),
    "model": Command("write", ("Ctrl+Shift+M",)), "fav": Command("write", ("1 … 9",), True), "more": Command("write", ("Ctrl+Shift+.",)), "less": Command("write", ("Ctrl+Shift+,",)),
    "dictate": Command("write", ("Ctrl+Shift+D",)), "paste_text": Command("write", ("Ctrl+Shift+V",), True),
    "mode": Command("write", ("Shift+Tab",), True), "stop": Command("write", ("Escape",), True),
    "changes": Command("panel", ("Ctrl+D",)), "branch": Command("panel", ("Ctrl+Shift+G",)), "files": Command("panel", ("Ctrl+P",)),
    "inside": Command("panel", ("Ctrl+Shift+F",)), "side": Command("panel", ("Ctrl+Alt+B",)), "full": Command("panel"),
    "pull_link": Command("panel", ("Ctrl+Shift+K",)), "tab_close": Command("panel", ("Alt+W",)), "tab_back": Command("panel", ("Alt+Shift+W",)), "terminal": Command("panel", ("Ctrl+J",)),
    "editor": Command("panel", ("Ctrl+O",)),
    "term_find": Command("term", ("Ctrl+F",), True), "term_beside": Command("term", ("Ctrl+Shift+D",), True), "term_stack": Command("term", ("Ctrl+Shift+E",), True),
    "term_move": Command("term", ("Ctrl+Shift+← →",), True), "term_new": Command("term", ("Ctrl+Shift+Backquote",), True), "term_copy": Command("term", ("Ctrl+C",), True),
    "term_all": Command("term", ("Ctrl+Shift+A",), True), "term_ends": Command("term", ("Ctrl+Shift+Home / End",), True), "term_size": Command("term", ("Ctrl+＋ − 0",), True),
    "flow_down": Command("flows", ("J",), True), "flow_up": Command("flows", ("K",), True), "flow_pick": Command("flows", ("1 … 5",), True),
    "area": Command("all", ("F6", "Ctrl+F6")), "area_before": Command("all", ("Shift+F6", "Ctrl+Shift+F6")), "settings": Command("all", ("Ctrl+,",)),
    "usage": Command("all", ("Ctrl+U",)), "theme": Command("all"), "keys": Command("all", ("Ctrl+/",)),
}
GROUPS = ("chats", "write", "panel", "term", "flows", "all")


class Taken(ValueError):
    """The press belongs to one that cannot be changed: `.by` is which."""

    def __init__(self, by: str) -> None:
        super().__init__(by)
        self.by = by


class Keys:
    """What holds now. Every page asks for it, so it is read from the disk once."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self._lock = threading.Lock()
        self._own: dict[str, tuple[str, ...]] | None = None

    def _read(self) -> dict[str, tuple[str, ...]]:
        if self._own is None:
            try:
                raw = json.loads(db.meta_value(self.data_dir, KEPT) or "{}")
            except ValueError:
                raw = {}
            self._own = {name: tuple(keys) for name, keys in (raw.items() if isinstance(raw, dict) else ())
                         if name in COMMANDS and not COMMANDS[name].fixed and isinstance(keys, list)
                         and all(isinstance(k, str) and _PRESS.fullmatch(k) for k in keys)}
        return self._own

    def of(self, name: str) -> tuple[str, ...]:
        return self._read().get(name, COMMANDS[name].keys)

    def page(self) -> dict[str, dict[str, Any]]:
        """What the pages get: {name: {i: place in the list, g: group, k: presses, f: fixed, o: changed by him}}."""
        with self._lock:
            own = self._read()
            return {name: {"i": i, "g": one.group, "k": list(own.get(name, one.keys)), **({"f": 1} if one.fixed else {}), **({"o": 1} if name in own else {})}
                    for i, (name, one) in enumerate(COMMANDS.items())}

    def taken(self, press: str) -> str:
        """The name of what has this press now, or ""."""
        return next((name for name in COMMANDS if press in self.of(name) or name == "nth" and re.fullmatch(r"Alt\+[1-9]", press)), "")

    def put(self, name: str, keys: list[str]) -> list[str]:
        """These presses for `name`. The names of those that lost one of them. KeyError: there is no such
        thing, or it is fixed. ValueError: not a press. Taken: it is of a fixed one."""
        if name not in COMMANDS or COMMANDS[name].fixed:
            raise KeyError(name)
        keys = list(dict.fromkeys(keys))
        if len(keys) > MOST or not all(isinstance(key, str) and _PRESS.fullmatch(key) for key in keys):
            raise ValueError("press")
        with self._lock:
            own, lost = dict(self._read()), []
            for other, one in COMMANDS.items():
                if other == name or one.group == "term":        # the terminal reads its own while he is in it
                    continue
                has = own.get(other, one.keys)
                if not set(has) & set(keys) and not (other == "nth" and any(re.fullmatch(r"Alt\+[1-9]", key) for key in keys)):
                    continue
                if one.fixed:
                    raise Taken(other)
                own[other] = tuple(key for key in has if key not in keys)
                lost.append(other)
            own[name] = tuple(keys)
            self._save(own)
            return lost

    def reset(self, name: str = "") -> list[str]:
        """As they come: one, or all of them. One that was given to another meanwhile is taken back."""
        if name:
            lost = self.put(name, list(COMMANDS[name].keys))
            with self._lock:
                self._save(dict(self._read()))
            return lost
        with self._lock:
            self._save({})
        return []

    def _save(self, own: dict[str, tuple[str, ...]]) -> None:
        own = {name: keys for name, keys in own.items() if keys != COMMANDS[name].keys}
        db.set_meta_value(self.data_dir, KEPT, json.dumps({name: list(keys) for name, keys in own.items()}))
        self._own = own
