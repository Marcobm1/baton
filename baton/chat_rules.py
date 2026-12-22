"""What a conversation asks the owner about, and what it no longer asks (HX-62).

Every action an agent asks to do still comes to Baton, one by one, and Baton answers each one once.
Here it is decided whether the answer waits for the owner:

- `level` "each" (the default): everything he has not allowed below.
- `level` "edits": changes to the files of the folder go on. Not the ones that hold keys, nor the
  ones another program obeys (`.git`, `.vscode`, a shell's start file…): those still ask.
- `level` "auto": the agent's own reviewer looks at each action first and only what it leaves open
  arrives here. Only for the agents that have one.
- `rules`: what he allowed from a card "in this conversation": that very command, a program of a
  short list (`PROGRAMS`), a site, a tool. He sees them in the mode's menu and takes them away there.

The agent is never told: no rule of its own is written, so nothing is left behind outside Baton, and
nothing here is wider than its text on the card. In doubt it asks.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from .chat_settings import SettingsError
from .sandbox import CONTAINER_WORKSPACE
from .workbench import secret

LEVELS = ("each", "edits", "auto")
KINDS = ("command", "program", "site", "search", "tool")
MAX_RULES = 50
MAX_COMMAND = 2000

# Folders and files that make another program do something, or that say how an agent behaves. The list
# is Claude Code's own ("protected paths", read on 2026-12-22) and what the other agents obey.
_DIRS = frozenset({".git", ".hg", ".svn", ".vscode", ".idea", ".husky", ".cargo", ".devcontainer", ".yarn", ".mvn", ".claude", ".codex",
                   ".gemini", ".agents", ".opencode", ".cursor", ".ssh", ".config", ".githooks"})
_FILES = frozenset({
    ".gitconfig", ".gitmodules", ".gitattributes", ".bashrc", ".bash_profile", ".bash_login", ".bash_aliases", ".bash_logout", ".zshrc",
    ".zprofile", ".zshenv", ".zlogin", ".zlogout", ".profile", ".envrc", ".npmrc", ".yarnrc", ".yarnrc.yml", ".pnp.cjs", ".pnp.loader.mjs",
    ".pnpmfile.cjs", "bunfig.toml", ".bunfig.toml", ".bazelrc", ".bazelversion", ".bazeliskrc", ".pre-commit-config.yaml", "lefthook.yml",
    "lefthook.yaml", ".lefthook.yml", ".lefthook.yaml", "gradle-wrapper.properties", "maven-wrapper.properties", ".devcontainer.json",
    ".ripgreprc", "pyrightconfig.json", ".mcp.json", ".claude.json", "opencode.json", "opencode.jsonc", "desktop.ini", "autorun.inf"})

# A program he can allow whatever its arguments: they test, check or build. `{n}` is one more word
# that belongs to it (the script of `npm run`). They run what the folder says, and the card says so.
PROGRAMS = tuple(tuple(line.split()) for line in """
pytest
ruff
mypy
pyright
black
isort
flake8
tsc
eslint
prettier
vitest
jest
python -m pytest
python -m unittest
python -m ruff
python -m mypy
python3 -m pytest
python3 -m unittest
py -m pytest
uv run pytest
uv run ruff
uv run mypy
poetry run pytest
npm test
npm run {n}
pnpm test
pnpm run {n}
yarn test
yarn run {n}
bun test
bun run {n}
npx tsc
npx eslint
npx prettier
npx vitest
npx jest
npx playwright test
cargo test
cargo check
cargo build
cargo clippy
cargo fmt
go test
go vet
go build
go fmt
dotnet test
dotnet build
make {n}
git status
git diff
git log
git show
git blame
git add
git commit
""".strip().splitlines())
# With one of these a program of the list writes elsewhere or runs another one.
_ODD = re.compile(r"^(--output|--ext-diff|--textconv|-exec|-toolexec|--exec|--rcfile|--config-file|--prefix|--git-dir|--work-tree|-o$|-C$)", re.IGNORECASE)
# More than one command, or text that becomes a command, a file or a value when it runs.
_COMPOUND = re.compile(r"[;&|<>`$(){}\r\n]")


class Ask(NamedTuple):
    """One action an agent asks to do, in the same words for every agent."""

    kind: str = "other"                 # "edit", "command", "site", "search", "tool"; "other" always asks
    value: str = ""                     # the command, the site or the tool
    paths: tuple[str, ...] = ()         # of an edit: all of them, as the agent wrote them
    cwd: str = ""                       # where a command runs, when the agent says it
    program: bool = True                # whether "any `pytest …`" may cover this command


ASK = Ask()


def rule_id(kind: str, value: str, cwd: str = "") -> str:
    return hashlib.sha256(json.dumps([kind, value, cwd]).encode()).hexdigest()[:12]


def _rule(kind: str, value: str = "", cwd: str = "") -> dict[str, str]:
    return {"id": rule_id(kind, value, cwd), "kind": kind, "value": value, **({"cwd": cwd} if cwd else {})}


def unwrapped(command: str) -> str:
    """The command inside the shell an agent puts around it (`bash -lc '…'`, `pwsh -Command '…'`)."""
    try:
        words = shlex.split(command)
    except ValueError:
        return command
    if len(words) < 3:
        return command
    shell = re.split(r"[\\/]", words[0])[-1].lower().removesuffix(".exe")
    flags = [w.lower() for w in words[1:-1]]
    if shell in ("bash", "sh", "zsh") and flags in (["-lc"], ["-c"]):
        return words[-1]
    if shell in ("pwsh", "powershell") and flags[-1] in ("-command", "-c") and set(flags[:-1]) <= {"-noprofile", "-nologo", "-noninteractive"}:
        return words[-1]
    return command


def program(command: str) -> str:
    """"pytest" or "npm run lint" when the command is only that program with arguments, or ""."""
    if _COMPOUND.search(command) or len(command) > MAX_COMMAND:
        return ""
    try:
        words = shlex.split(command.replace("\\", "/"))
    except ValueError:
        return ""
    if not words:
        return ""
    words[0] = re.sub(r"\.(exe|cmd)$", "", words[0], flags=re.IGNORECASE)
    for known in PROGRAMS:
        head = words[:len(known)]
        if len(head) < len(known) or any(k != w and k != "{n}" for k, w in zip(known, head, strict=True)):
            continue
        if known[-1] == "{n}" and not re.fullmatch(r"[\w][\w:.-]*", head[-1]):
            return ""
        return "" if any(_ODD.match(w) for w in words[len(known):]) else " ".join(head)
    return ""


def site(url: Any) -> str:
    """The host of a web address, or ""."""
    try:
        parts = urlsplit(url if isinstance(url, str) else "")
        return parts.hostname.lower() if parts.scheme in ("http", "https") and parts.hostname and not parts.username else ""
    except ValueError:
        return ""


def ordinary_file(path: str, folder: Path, cwd: str = "", *, isolated: bool = False) -> bool:
    """Whether changing `path` touches only a file of the folder that nobody else obeys.

    `cwd` is the folder as the agent sees it: another one than `folder` inside a container."""
    if not path or "\0" in path or re.search(r"~\d", path):          # a Windows short name hides the real one
        return False
    if isolated:
        if "\\" in path or ":" in path:                               # a name there and a way out of the folder on Windows
            return False
        inside = PurePosixPath(path)
        if inside.is_absolute():
            if not cwd or not inside.is_relative_to(cwd):
                return False
            inside = inside.relative_to(cwd)
        said = str(inside)
    else:
        said = path
    if ":" in (said[2:] if os.name == "nt" and re.match(r"[A-Za-z]:", said) else said if os.name == "nt" else ""):
        return False                                                  # another stream of a file
    root = os.path.realpath(folder)
    real = os.path.realpath(os.path.join(root, said))
    try:
        if os.path.normcase(os.path.commonpath([root, real])) != os.path.normcase(root):
            return False
    except ValueError:                                                # another drive
        return False
    parts = [p.rstrip(" .").lower() for p in Path(os.path.relpath(real, root)).parts]
    if not parts or parts == [""] or any(p in _DIRS for p in parts) or parts[-1] in _FILES or secret(parts[-1]):
        return False
    try:
        about = os.stat(real)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return os.path.isfile(real) and about.st_nlink < 2                # a second name of a file that may be elsewhere


def levels_for(agent: str, mode: str, isolated: bool | None = None) -> tuple[str, ...]:
    """What a conversation of this agent, in this place, can be told to ask. `full` asks nothing.

    Gemini never asks for its edits. Codex's reviewer looks at what leaves its own sandbox, and in the
    container there is none: there nothing would reach it, so it asks him or it is All permissions."""
    if mode == "full":
        return ()
    if agent == "gemini":
        return ("each",)
    confined = mode != "host" if isolated is None else isolated
    return LEVELS if agent == "claude-code" or agent == "codex" and not confined else LEVELS[:2]


class Asks:
    """Mixin of a live conversation: what goes on without asking. Its defaults are the class's, so a
    conversation that never heard of this asks everything."""

    level = "each"
    rules: tuple[dict[str, str], ...] = ()

    def levels(self) -> tuple[str, ...]:
        return levels_for(getattr(self, "agent", ""), getattr(self, "mode", ""), bool(getattr(self, "isolated", False)))

    def _apply_level(self, level: str) -> None:
        """Tell the agent, when the change is not only Baton's."""

    def asks_state(self) -> dict[str, Any]:
        return {"level": self.level, "levels": list(self.levels()), "rules": [dict(r) for r in self.rules]}

    def set_level(self, level: str) -> None:
        if level not in self.levels():
            raise SettingsError("ag_asks_no")
        if level == self.level:
            return
        self._apply_level(level)
        self._asks_changed(level=level)

    def forget_rule(self, ident: str) -> None:
        self._asks_changed(rules=tuple(r for r in self.rules if r["id"] != ident))

    def _asks_changed(self, *, level: str | None = None, rules: tuple[dict[str, str], ...] | None = None) -> None:
        with self.cond:
            self.level = level or self.level
            self.rules = self.rules if rules is None else rules
        self.emit("asks", **self.asks_state())
        self._let_waiting()

    def restore_asks(self, saved: Any) -> None:
        """What was allowed in this conversation before its agent was started again: only what is
        still valid, and never the level that needs the agent (it is set apart)."""
        if not isinstance(saved, dict):
            return
        rules = [r for r in saved.get("rules") or [] if isinstance(r, dict) and r.get("kind") in KINDS]
        self.rules = tuple(_rule(r["kind"], str(r.get("value") or "")[:MAX_COMMAND], str(r.get("cwd") or "")[:1000]) for r in rules[-MAX_RULES:])
        if saved.get("level") == "edits" and "edits" in self.levels():
            self.level = "edits"

    # ------------------------------------------------------------ one action
    def goes_on(self, ask: Ask) -> bool:
        """Whether this action needs no answer from him."""
        if getattr(self, "read_only", False) or ask.kind == "other" or not self.levels():
            return False
        if ask.kind == "edit":
            # In "auto" what arrives is what the agent's reviewer would not decide: it is his.
            return self.level == "edits" and self._ordinary(ask)
        allowed = {r["id"] for r in self.rules}
        return any(offer["id"] in allowed for offer in self._covers(ask))

    def offers(self, ask: Ask) -> list[dict[str, str]]:
        """What the card can offer to stop asking in this conversation, the narrowest first."""
        if getattr(self, "read_only", False) or not self.levels():
            return []
        if ask.kind == "edit":
            return [{"id": "edits", "kind": "edits", "value": ""}] if self.level == "each" and "edits" in self.levels() and self._ordinary(ask) else []
        return self._covers(ask) if len(self.rules) < MAX_RULES else []

    def _ordinary(self, ask: Ask) -> bool:
        isolated = bool(getattr(self, "isolated", False))
        cwd = str(getattr(self, "session_cwd", "") or (CONTAINER_WORKSPACE if isolated else ""))
        return bool(ask.paths) and all(ordinary_file(p, self.folder, cwd, isolated=isolated) for p in ask.paths)

    @staticmethod
    def _covers(ask: Ask) -> list[dict[str, str]]:
        """The rules that would let this action go on."""
        if ask.kind == "command":
            command = ask.value.strip()
            if not command or len(command) > MAX_COMMAND:
                return []
            whole = program(unwrapped(command)) if ask.program else ""
            return [_rule("command", command, ask.cwd), *([_rule("program", whole)] if whole else [])]
        if ask.kind in ("site", "tool"):
            return [_rule(ask.kind, ask.value)] if ask.value else []
        return [_rule("search")] if ask.kind == "search" else []

    def remember(self, permission_id: str, offer_id: str) -> bool:
        """He answered a card with "in this conversation". False: that card did not offer it."""
        with self.cond:
            perm = self.pending.get(permission_id)
            offer = next((o for o in getattr(perm, "offers", None) or () if o["id"] == offer_id), None)
        if offer is None:
            return False
        if offer["kind"] == "edits":
            self.set_level("edits")
        else:
            self._asks_changed(rules=(*(r for r in self.rules if r["id"] != offer["id"]), offer))
        return True

    def _let_waiting(self) -> None:
        """Other cards that were waiting and are allowed now (several subagents ask at once)."""
        with self.cond:
            ready = [pid for pid, perm in self.pending.items() if getattr(perm, "ask", None) and self.goes_on(perm.ask)]
        for pid in ready:
            self.answer(pid, True)


def keep(save: Callable[[str], None], chat: Any, *, always: bool = False) -> None:
    """Save what a conversation allows with the place it was allowed in: a rule for the container
    says nothing about this computer. One that asks everything says nothing, unless `always`."""
    state = chat.asks_state()
    plain = state["level"] == "each" and not state["rules"] and not always
    save("" if plain else json.dumps({"mode": chat.mode, "level": state["level"], "rules": state["rules"]}))


def kept(text: str, mode: str) -> dict[str, Any] | None:
    """What was saved, if it was for this place."""
    try:
        saved = json.loads(text) if text else None
    except ValueError:
        return None
    return saved if isinstance(saved, dict) and saved.get("mode") == mode else None
