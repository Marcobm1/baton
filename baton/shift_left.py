"""Shift left: a correction moves to an earlier step (SL, Marco's decision, 2026-12-20).

When the owner corrects an agent and writes "shift left", the agent takes the
correction to the earliest step that would have caught it, in this order:

    check > skill > repo > global > nota

and ends its answer with one line per rule:

    SHIFT-LEFT: <level> | <target file> | <the rule in one sentence>

The rule of the protocol lives in the hub's AGENTS.md (Marcobm1/proyectos,
"Shift left"). This module is Huo's side of it:

- `parse` reads those lines from an answer or a task report, the same idea as
  `NOTE-PROPOSAL:` (`chat_notes.py`) and `GOAL-DONE` (`chat_goal.py`).
- `ShiftLeftLog` keeps every line in `<data dir>/shift-left.json`, with its
  state (proposed, applied, discarded) and a pointer to an earlier, similar
  rule that was already written (`similar`): a rule that comes back after it
  was written in a repo, globally or in a note did not hold, and should climb
  to a check.
- `preview` and `apply` write a `global` rule. Only Huo's server writes, never
  the agent, only after the owner's click, only into the four global files in
  `GLOBAL_FILES`, only inside the managed section between `BEGIN` and `END`,
  and always after a copy `<file>.bak-shift-left-<date>`.

A line comes from an agent that may have read text from outside (a web page,
an issue). That is why nothing is written without a click, why the card shows
the full rule and the exact diff, and why the rule is treated as data:
`clean_rule` accepts one line, at most `MAX_RULE` characters, with no HTML
markers and no code fences, so it can never close the managed section or
smuggle a block of instructions.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

_log = logging.getLogger(__name__)

MARKER = "SHIFT-LEFT"
LEVELS = ("check", "skill", "repo", "global", "nota")
_ALIASES = {"note": "nota", "notes": "nota", "test": "check", "tests": "check", "repository": "repo",
            "repositorio": "repo", "skills": "skill"}
# Levels the agent applies itself, in its own branch or folder: the card only informs.
AGENT_LEVELS = ("check", "skill", "repo")
# A rule written at one of these levels that comes back did not hold (`repeat_of`).
WRITTEN_LEVELS = ("repo", "global", "nota")

MAX_RULE = 300           # one rule, one sentence
MAX_TARGET = 200
MAX_PER_ANSWER = 5       # lines read from one answer
MAX_ENTRIES = 500        # the log keeps the newest

PROPOSED, APPLIED, DISCARDED = "proposed", "applied", "discarded"
STATES = (PROPOSED, APPLIED, DISCARDED)

# The global instruction files Huo may write, relative to the home folder.
GLOBAL_FILES = {
    "claude": ".claude/CLAUDE.md",
    "codex": ".codex/AGENTS.md",
    "gemini": ".gemini/GEMINI.md",
    "opencode": ".config/opencode/AGENTS.md",
}
ALL = "todos"
_ALL_WORDS = ("todos", "todas", "all", "*")

BEGIN = "<!-- shift-left:rules:begin -->"
END = "<!-- shift-left:rules:end -->"
HEADING = "## Shift-left rules (added by Huo after the owner approved each one)"

_LINE = re.compile(rf"^[ \t>*_`-]*{MARKER}[*_`]*[ \t]*[:：][ \t]*(.*?)[ \t*_`]*$", re.IGNORECASE)
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_HTML = re.compile(r"<!--|-->|<\s*/?\s*[A-Za-z!?]")
_CODE = re.compile(r"`{3,}|~{3,}")
_DECOR = " \t*_`'\""

# What the "Shift left" button sends (agents-chat.js). It must not contain a line
# `parse` would read: an agent that echoes it would propose "<level>", which is no level.
REQUEST = """\
Shift left: apply the shift-left protocol to my last correction.
Take the correction to the earliest step that would have prevented it: check (a test, lint or script that \
fails), then skill, then repo (this repository's AGENTS.md or CLAUDE.md), then global (the agents' global \
instructions), then nota (a Huo note). Apply check, skill and repo yourself, in this folder or branch. Never \
edit global instructions or notes yourself: propose them.
End your answer with one line per rule:
SHIFT-LEFT: <level> | <target file> | <the rule in one sentence>
<level> is check, skill, repo, global or nota. For global the target is ~/.claude/CLAUDE.md, \
~/.codex/AGENTS.md, ~/.gemini/GEMINI.md, ~/.config/opencode/AGENTS.md or todos. Huo shows each line to the \
owner; only his click writes a global rule or a note."""
CORRECTION = "The correction:"


def request_text(correction: str = "") -> str:
    """The message of the button, with what the owner typed as the correction."""
    correction = str(correction or "").strip()
    return f"{REQUEST}\n\n{CORRECTION}\n{correction}" if correction else REQUEST


class ShiftLeftError(ValueError):
    """A rule or a target that cannot be written. `key` names the reason (a `sl_err_*` string)."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(key)
        self.key, self.detail = key, detail


@dataclass(frozen=True)
class Proposal:
    level: str
    target: str
    rule: str


def default_home() -> Path:
    """Where the global files are. Tests replace it (`tests/conftest.py`) so no test
    can ever touch the owner's real instructions."""
    return Path.home()


# ---------------------------------------------------------------- reading

def level(value: str) -> str:
    word = str(value or "").strip(_DECOR).lower()
    word = _ALIASES.get(word, word)
    return word if word in LEVELS else ""


def parse(text: str) -> list[Proposal]:
    """The SHIFT-LEFT lines of an answer: a line of its own, outside code blocks, with a
    known level. A line with "<level>" (the format, echoed) has no level and is skipped."""
    found: list[Proposal] = []
    fence = ""
    for raw in str(text or "").splitlines():
        opened = _FENCE.match(raw)
        if opened:
            mark = opened.group(1)
            if not fence:
                fence = mark[0]
            elif mark[0] == fence:
                fence = ""
            continue
        if fence:
            continue
        match = _LINE.match(raw)
        if not match:
            continue
        parts = match.group(1).split("|")
        if len(parts) < 3:
            continue
        lvl = level(parts[0])
        target = parts[1].strip(_DECOR)[:MAX_TARGET]
        rule = " ".join("|".join(parts[2:]).split()).strip(_DECOR)
        if not lvl or len(rule) < 3:
            continue
        item = Proposal(lvl, target, rule[:MAX_RULE * 2])
        if item not in found:
            found.append(item)
        if len(found) >= MAX_PER_ANSWER:
            break
    return found


def report_part(output: str, marker: str = "BATON_SUMMARY") -> str:
    """The part of a task's output that is its final report: from the last line that is
    only `BATON_SUMMARY_BEGIN` to the end (lines after `_END` count too). A CLI that echoes
    the task prompt shows the format before that line, never after."""
    lines = str(output or "").splitlines()
    begin = f"{marker}_BEGIN"
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip() == begin:
            return "\n".join(lines[i + 1:])
    return ""


def clean_rule(text: Any) -> str:
    """The rule as it would be written, or ShiftLeftError. It is data: one line, short,
    no HTML markers (they could close the managed section), no code fences."""
    value = str(text or "").strip()
    if "\n" in value or "\r" in value:
        raise ShiftLeftError("multiline")
    value = value.lstrip("-*• ").strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ShiftLeftError("control")
    if len(value) < 3:
        raise ShiftLeftError("empty")
    if len(value) > MAX_RULE:
        raise ShiftLeftError("too_long", str(MAX_RULE))
    if _HTML.search(value):
        raise ShiftLeftError("html")
    if _CODE.search(value):
        raise ShiftLeftError("code")
    return value


def targets(target: str, home: Path | None = None) -> list[str]:
    """The keys of GLOBAL_FILES a target names ("todos" is all four), or [] when it names
    anything else. Several may be given, separated by commas."""
    home_s = str(home or default_home()).replace("\\", "/").rstrip("/").lower()
    keys: list[str] = []
    for part in re.split(r"[,;+]", str(target or "")):
        low = part.strip(_DECOR).replace("\\", "/").lower()
        if not low:
            continue
        if low in _ALL_WORDS:
            return list(GLOBAL_FILES)
        for prefix in ("~/", "$home/", "%userprofile%/", home_s + "/"):
            if low.startswith(prefix):
                low = low[len(prefix):]
                break
        key = next((k for k, rel in GLOBAL_FILES.items() if low in (rel.lower(), k)), "")
        if not key:
            return []
        if key not in keys:
            keys.append(key)
    return keys


def target_label(keys: Iterable[str]) -> str:
    keys = list(keys)
    if len(keys) == len(GLOBAL_FILES):
        return ALL
    return ", ".join("~/" + GLOBAL_FILES[k] for k in keys)


# ---------------------------------------------------------------- the managed section

def add_rule(text: str, rule: str) -> str:
    """`text` with `rule` as a bullet inside the managed section (made at the end when
    missing). A rule already there changes nothing. Works on "\\n" line ends."""
    bullet = f"- {rule}"
    begin = text.find(BEGIN)
    end = text.find(END, begin + len(BEGIN)) if begin >= 0 else -1
    if begin >= 0 and end > begin:
        inner = text[begin + len(BEGIN):end]
        if any(line.strip() == bullet for line in inner.split("\n")):
            return text
        return text[:begin + len(BEGIN)] + inner.rstrip("\n") + "\n" + bullet + "\n" + text[end:]
    if begin >= 0 or END in text:
        # One marker without the other: someone edited the section by hand. Never guess.
        raise ShiftLeftError("broken_section")
    block = f"{BEGIN}\n{HEADING}\n{bullet}\n{END}\n"
    return block if not text.strip() else text.rstrip("\n") + "\n\n" + block


def _read(path: Path) -> tuple[bytes, str, str]:
    """(raw bytes, text with "\\n" line ends, the file's line end)."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return b"", "", "\n"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ShiftLeftError("not_utf8") from exc
    newline = "\r\n" if "\r\n" in text else "\n"
    return raw, text.replace("\r\n", "\n"), newline


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest() if raw else ""


def _installed(home: Path, key: str) -> bool:
    """The agent's folder exists (~/.claude, ~/.codex, ~/.gemini, ~/.config/opencode)."""
    return (home / GLOBAL_FILES[key]).parent.is_dir()


def preview(rule: str, keys: list[str], home: Path | None = None) -> list[dict[str, Any]]:
    """What Apply would write, file by file: the exact diff, and the hash of the file as
    it is now (`base`), so Apply refuses a file that changed after the owner read it."""
    home = Path(home or default_home())
    rule = clean_rule(rule)
    out: list[dict[str, Any]] = []
    for key in keys:
        path = home / GLOBAL_FILES[key]
        item: dict[str, Any] = {"key": key, "path": "~/" + GLOBAL_FILES[key], "exists": path.is_file(),
                                "base": "", "diff": "", "same": False, "error": ""}
        if not _installed(home, key):
            item["error"] = "not_installed"
            out.append(item)
            continue
        try:
            raw, text, _nl = _read(path)
            item["base"] = _sha(raw)
            new = add_rule(text, rule)
        except ShiftLeftError as exc:
            item["error"] = exc.key
            out.append(item)
            continue
        item["same"] = new == text
        item["diff"] = "".join(difflib.unified_diff(
            text.splitlines(keepends=True), new.splitlines(keepends=True),
            fromfile=item["path"], tofile=item["path"], n=2))
        out.append(item)
    return out


def _backup_path(path: Path, stamp: str) -> Path:
    candidate = path.with_name(f"{path.name}.bak-shift-left-{stamp}")
    n = 2
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak-shift-left-{stamp}-{n}")
        n += 1
    return candidate


_write_lock = threading.Lock()


def apply(rule: str, keys: list[str], bases: dict[str, str], home: Path | None = None,
          now: float | None = None) -> list[dict[str, str]]:
    """Write `rule` into each file of `keys`, after a backup. A file whose agent is not
    installed here is left out (the card says so). Every other file is checked first
    (unchanged since the preview, a section that can be edited): one problem and nothing
    is written. Returns what was written: [{"key", "path", "backup"}]."""
    home = Path(home or default_home())
    rule = clean_rule(rule)
    if not keys or any(k not in GLOBAL_FILES for k in keys):
        raise ShiftLeftError("target")
    present = [k for k in keys if _installed(home, k)]
    if not present:
        raise ShiftLeftError("not_installed", ", ".join("~/" + GLOBAL_FILES[k] for k in keys))
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now if now is not None else time.time()))
    with _write_lock:
        plan: list[tuple[str, Path, bytes, str, str]] = []
        for key in present:
            path = home / GLOBAL_FILES[key]
            raw, text, newline = _read(path)
            if _sha(raw) != str(bases.get(key) or ""):
                raise ShiftLeftError("changed", "~/" + GLOBAL_FILES[key])
            new = add_rule(text, rule)
            if new != text:
                plan.append((key, path, raw, new.replace("\n", newline), newline))
        done: list[dict[str, str]] = []
        for key, path, raw, new, _nl in plan:
            backup = ""
            if raw:
                bak = _backup_path(path, stamp)
                bak.write_bytes(raw)
                backup = bak.name
            tmp = path.with_name(path.name + ".shift-left.tmp")
            tmp.write_bytes(new.encode("utf-8"))
            os.replace(tmp, path)
            done.append({"key": key, "path": "~/" + GLOBAL_FILES[key], "backup": backup})
        return done


# ---------------------------------------------------------------- similar rules

_STOP = set("""
the and for with that this from into when then than your you are was were will would should could must not
never always only also before after each every them they their there here what which while where about over
una uno unos unas los las del con por para que como cuando antes despues siempre nunca solo cada este esta
estos estas ese esa eso sus mas sin sobre entre hay ser estar debe deben hace hacer
""".split())


def words(text: str) -> set[str]:
    """The words that carry a rule's meaning: lower case, no accents, three letters or
    more, common words left out, and a plural "s" dropped so "tests" meets "test"."""
    plain = unicodedata.normalize("NFKD", str(text or "").lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    out = set()
    for w in re.findall(r"[a-z0-9_]+", plain):
        if len(w) < 3 or w in _STOP:
            continue
        out.add(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return out


def destination(lvl: str, target: str) -> str:
    """Where a rule lives, for `similar`: every global file is one place (the lesson is the
    same whichever agent reads it), every note is one place, and a file in a repository is
    known by its name (AGENTS.md, a skill's SKILL.md, a test file)."""
    if lvl in ("global", "nota"):
        return lvl
    name = str(target or "").strip(_DECOR).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower()
    return name or lvl


def similar(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two rules look alike: the same destination and most words in common (at least two,
    and at least 60 % of the shorter rule's words)."""
    if destination(a["level"], a["target"]) != destination(b["level"], b["target"]):
        return False
    wa, wb = words(a["rule"]), words(b["rule"])
    shared = wa & wb
    return len(shared) >= 2 and len(shared) >= 0.6 * min(len(wa), len(wb))


# ---------------------------------------------------------------- the log

_log_lock = threading.Lock()


def problem(lvl: str, target: str, rule: str, home: Path | None = None) -> str:
    """Why a proposed line cannot be applied as it stands ("" when it can)."""
    if lvl not in ("global", "nota"):
        return ""
    try:
        clean_rule(rule)
    except ShiftLeftError as exc:
        return exc.key
    if lvl == "global" and not targets(target, home):
        return "target"
    return ""


class ShiftLeftLog:
    """Every SHIFT-LEFT line Huo has read, newest last, in `<data dir>/shift-left.json`."""

    def __init__(self, data_dir: Path, home: Path | None = None) -> None:
        self.path = Path(data_dir) / "shift-left.json"
        self._home = home

    @property
    def home(self) -> Path:
        return Path(self._home or default_home())

    def _load(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            _log.warning("Could not read %s (%s)", self.path.name, type(exc).__name__)
            return []
        return [e for e in data if isinstance(e, dict) and e.get("id")] if isinstance(data, list) else []

    def _save(self, entries: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries[-MAX_ENTRIES:], indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def entries(self) -> list[dict[str, Any]]:
        with _log_lock:
            return self._load()

    def get(self, entry_id: str) -> dict[str, Any] | None:
        return next((e for e in self.entries() if e["id"] == entry_id), None)

    def for_ref(self, source: str, ref: str) -> list[dict[str, Any]]:
        return [e for e in self.entries() if e.get("source") == source and e.get("ref") == ref]

    def record(self, found: Iterable[Proposal], *, source: str, ref: str, agent: str = "", title: str = "",
               folder: str = "", now: float | None = None) -> list[dict[str, Any]]:
        """Keep the new lines of one answer or report. A line already kept for the same chat
        or task (a reload, a resumed run, the agent repeating itself) is not kept twice."""
        stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now if now is not None else time.time()))
        new: list[dict[str, Any]] = []
        with _log_lock:
            entries = self._load()
            for item in found:
                if any(e.get("source") == source and e.get("ref") == ref and e["level"] == item.level
                       and e["target"] == item.target and e["rule"] == item.rule for e in entries):
                    continue
                entry: dict[str, Any] = {
                    "id": secrets.token_hex(5), "at": stamp, "source": source, "ref": str(ref)[:80],
                    "title": str(title or "")[:120], "agent": str(agent or "")[:40], "folder": str(folder or "")[:120],
                    "level": item.level, "target": item.target, "rule": item.rule,
                    # check, skill and repo are applied by the agent in its own branch or folder.
                    "state": APPLIED if item.level in AGENT_LEVELS else PROPOSED,
                    "by": "agent" if item.level in AGENT_LEVELS else "",
                    "problem": problem(item.level, item.target, item.rule, self.home),
                    "repeat_of": "", "files": [], "decided_at": "",
                }
                if item.level != "check":
                    earlier = next((e for e in reversed(entries) if e["state"] == APPLIED
                                    and e["level"] in WRITTEN_LEVELS and similar(entry, e)), None)
                    if earlier:
                        entry["repeat_of"] = earlier["id"]
                entries.append(entry)
                new.append(entry)
            if new:
                self._save(entries)
        return new

    def decide(self, entry_id: str, state: str, *, rule: str = "", target: str = "",
               files: list[dict[str, str]] | None = None, now: float | None = None) -> dict[str, Any]:
        """The owner applied or discarded a proposed line. Only a proposal changes state."""
        if state not in (APPLIED, DISCARDED):
            raise ShiftLeftError("state")
        stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now if now is not None else time.time()))
        with _log_lock:
            entries = self._load()
            entry = next((e for e in entries if e["id"] == entry_id), None)
            if entry is None:
                raise ShiftLeftError("unknown")
            if entry["state"] != PROPOSED:
                raise ShiftLeftError("decided")
            entry["state"], entry["decided_at"] = state, stamp
            if rule:
                entry["applied_rule"] = rule
            if target:
                entry["applied_target"] = target
            if files is not None:
                entry["files"] = files
            entry["problem"] = ""
            self._save(entries)
            return dict(entry)

    def view(self, entry: dict[str, Any]) -> dict[str, Any]:
        """An entry with the earlier rule it repeats, for the cards and the list."""
        out = dict(entry)
        if entry.get("repeat_of"):
            earlier = self.get(entry["repeat_of"])
            if earlier:
                out["repeat"] = {"id": earlier["id"], "level": earlier["level"], "at": earlier["at"],
                                 "rule": earlier.get("applied_rule") or earlier["rule"],
                                 "target": earlier.get("applied_target") or earlier["target"]}
        return out


_TELEGRAM = {
    "en": (" [waits for your click in Huo]", " [repeated: make it a check]"),
    "es": (" [espera tu clic en Huo]", " [repetida: súbela a check]"),
}


def telegram_lines(entries: Iterable[dict[str, Any]], lang: str = "en") -> list[str]:
    """One plain line per entry, for the task's Telegram report (escaped by the caller)."""
    waits, repeated = _TELEGRAM.get(lang, _TELEGRAM["en"])
    lines = []
    for e in entries:
        where = f" ({e['target']})" if e.get("target") else ""
        wait = waits if e.get("state") == PROPOSED else ""
        again = repeated if e.get("repeat_of") else ""
        lines.append(f"{e['level']}{where}: {e['rule']}{wait}{again}")
    return lines
