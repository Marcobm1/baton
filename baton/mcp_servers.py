"""HX-69: his MCP servers, one list for the agents of the conversations.

An MCP server gives an agent tools: a program of this computer that speaks through its standard input and output, or an
address. He writes each one once, in Settings, and `give()` says which of them one conversation gets and how: resolved,
in the words of its agent, or left out with a reason he is told. Huo writes in no configuration file of any agent.

- The list is `mcp-servers.json` in the data folder, readable only by him, because it holds keys. It is not in the
  database, and `view()`, the only thing a page gets, never has a value: only that there is one.
- A value reaches an agent through its standard input, with the rest of what Huo says to it: not in a command line, where
  the task manager shows it, nor in its environment, where any command it runs would find it.
- `${NAME}` instead of a value is read from the .env or the environment when a conversation opens.
- The keys of the AI providers are never kept, nor passed when a variable has one.
- Where nobody approves what an agent does (tasks, All permissions) a server is given only if he said so in it.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import secret_scrub
from .agents import repo_key
from .config import read_dotenv
from .ping import agent_env

log = logging.getLogger(__name__)

FILE = "mcp-servers.json"
RUN_DIR = "mcp-run"                     # what a task's agent reads its servers from, while it runs
AGENTS = ("claude-code", "codex", "gemini", "opencode")
TASK_AGENTS = ("claude-code", "codex")  # the ones that take servers for one run without a file of his changing
KINDS = ("program", "address")
MAX_SERVERS, MAX_ARGS, MAX_VALUES, MAX_TEXT, MAX_VALUE = 50, 100, 50, 2000, 8000
# What every agent takes in the name of a tool; "__" is what Claude Code and Codex put between server and tool.
NAME = re.compile(r"[a-z](?:[a-z0-9-]|_(?!_)){0,47}\Z")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}\Z")
_HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}\Z")
_REF = re.compile(r"\$\{(?:env:)?([A-Za-z_][A-Za-z0-9_]*)\}")
# Only this may be shown: with anything beside it, the value could be the key itself.
_ONLY_REF = re.compile(r"(?:(?:Bearer|Basic|Token) )?\$\{(?:env:)?[A-Za-z_][A-Za-z0-9_]*\}\Z")

PROVIDER_VARS = frozenset({"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY",
                           "CODEX_ACCESS_TOKEN", "GEMINI_API_KEY", "GOOGLE_AI_API_KEY", "GOOGLE_GENERATIVE_AI_API_KEY"})
_PROVIDER_KEY = re.compile(r"(?<![A-Za-z0-9_])(?:sk-ant-[A-Za-z0-9_-]{8}|sk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{8}|sk-[A-Za-z0-9]{40})")
# Google gives keys of the same shape for its models and for its maps: the name says which.
_GOOGLE_KEY = re.compile(r"(?<![A-Za-z0-9_])AIza[A-Za-z0-9_-]{30}")
_GOOGLE_OTHER = re.compile(r"maps|places|youtube|search|calendar|drive|sheets|translate|firebase|books|civic", re.IGNORECASE)
# In a command line or an address: `--api-key=x`, `?token=x`, `Authorization: Bearer x`, and `--token` with the next one.
_KEYED = re.compile(r"(?i)(?:key|token|secret|passw(?:or)?d|authorization)\s*[=:]\s*(?:bearer\s+|basic\s+|token\s+)?([^\s&\"']{8,})")
_KEY_FLAG = re.compile(r"(?i)--?[\w-]*(?:key|token|secret|passw(?:or)?d)\Z")
_lock = threading.Lock()


class McpError(Exception):
    """`key` names the page's text (`mcp_err_<key>`); `field`, where in the form it goes."""

    def __init__(self, key: str, field: str = "", status: int = 400, **words: Any):
        super().__init__(key)
        self.key, self.field, self.status, self.words = key, field, status, words


class _Left(Exception):
    """This server is not given, for a reason of `Given.left`."""


def reserved(name: str) -> bool:
    """Huo's own (`plan_mcp`, `web_agent`, and what he may add for `baton mcp`) and OpenCode's own tools."""
    return name in ("huo", "opencode") or name.startswith(("huo_", "huo-"))


# ------------------------------------------------------------------ keys

def provider_key(value: str, name: str = "") -> bool:
    """Whether it looks like a key of Anthropic, OpenAI or Google's models. Huo keeps none."""
    return bool(_PROVIDER_KEY.search(value) or _GOOGLE_KEY.search(value) and not _GOOGLE_OTHER.search(name))


def has_key(text: str) -> bool:
    """Whether a part of a command line or an address has a key written in it."""
    bare = _REF.sub("", text)
    return provider_key(bare) or secret_scrub.known(bare) or any(
        re.search(r"\d", m.group(1)) and re.search(r"[A-Za-z]", m.group(1)) for m in _KEYED.finditer(bare))


def keys_at(args: list[str]) -> list[int]:
    """The arguments that have a key, or stand for one that was hidden. `--token` says that the next one is."""
    def follows(n: int, bare: str) -> bool:
        return n > 0 and bool(_KEY_FLAG.match(args[n - 1])) and bool(bare) and not bare.startswith("-") and not bare.isdigit()
    return [n for n, arg in enumerate(args) if has_key(arg) or secret_scrub.HIDDEN in arg or follows(n, _REF.sub("", arg))]


def barred(name: str) -> bool:
    """A variable no server gets: Huo's own settings and the keys of the AI providers."""
    return name.upper().startswith("BATON_") or name.upper() in PROVIDER_VARS


# ------------------------------------------------------------------ what he writes

def _text(raw: Any, field: str, most: int = MAX_TEXT) -> str:
    if not isinstance(raw, str) or len(raw) > most or any(ord(c) < 32 and c != "\t" or ord(c) == 127 for c in raw):
        raise McpError("text", field)
    return raw


def _address(raw: Any) -> str:
    url = _text(raw, "url").strip()
    try:
        parts = urlsplit(url)
        good = parts.scheme in ("http", "https") and parts.hostname and not re.search(r"[\s$\\]", parts.netloc) and " " not in url
        parts.port  # noqa: B018 - it is what says that the port is a number
    except ValueError:
        good = False
    if not good:
        raise McpError("url" if url else "url_none", "url")
    if parts.username or parts.password or has_key(url):
        raise McpError("url_key", "url")
    if any(barred(n) for n in _REF.findall(url)):
        raise McpError("value_huo", "url")
    return url.split("#", 1)[0]


def origin(url: str) -> str:
    """Who an address belongs to. What was saved for one is never sent to another."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.hostname}:{parts.port or (443 if parts.scheme == 'https' else 80)}".lower()


def _command(raw: Any) -> str:
    command = _text(raw, "command").strip()
    if not command:
        raise McpError("command_none", "command")
    if keys_at([command]):
        raise McpError("args_key", "command")
    # It starts in the folder of the conversation: a path from there would be a program of the repository.
    if re.search(r"[\\/]", command) and not (os.path.isabs(command) or re.match(r"[A-Za-z]:[\\/]|~[\\/]", command)):
        raise McpError("command_path", "command")
    return command


def _values(raw: Any, kind: str, kept: dict[str, str]) -> list[dict[str, str]]:
    if not isinstance(raw, list) or len(raw) > MAX_VALUES:
        raise McpError("asked")
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for one in raw:
        if not isinstance(one, dict):
            raise McpError("asked")
        name = str(one.get("name") or "").strip()
        at = f"value:{len(out)}"
        if not (_ENV_NAME if kind == "program" else _HEADER_NAME).match(name):
            raise McpError("value_name", at)
        if (name if kind == "program" else name.lower()) in seen:
            raise McpError("value_twice", at)
        seen.add(name if kind == "program" else name.lower())
        value = _text(one.get("value") or "", at, MAX_VALUE).strip()
        if not value:
            value = kept.get(str(one.get("keep") or ""), "")
        if not value:
            raise McpError("value_none", at, name=name)
        if name.upper() in PROVIDER_VARS or provider_key(value, name) or any(n.upper() in PROVIDER_VARS for n in _REF.findall(value)):
            raise McpError("provider", at)
        if any(barred(n) for n in _REF.findall(value)):
            raise McpError("value_huo", at)
        out.append({"name": name, "value": value})
    return out


def _chosen(raw: Any, field: str, among: tuple[str, ...] | None = None) -> list[str] | None:
    """All of them (None), or a list with at least one."""
    if raw is None:
        return None
    if not isinstance(raw, list) or not all(isinstance(x, str) and 0 < len(x) <= 300 for x in raw) or among and not set(raw) <= set(among):
        raise McpError("asked", field)
    if not raw:
        raise McpError("none_" + field, field)
    return list(dict.fromkeys(raw))[:200]


def check(raw: Any, old: Mapping[str, Any] | None = None, taken: set[str] = frozenset()) -> dict[str, Any]:
    """What he wrote, as it is kept, or McpError. `old`: the one he changes, whose values he need not write again."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        raise McpError("asked")
    name, kind = str(raw.get("name") or "").strip(), raw["kind"]
    if not NAME.match(name):
        raise McpError("name", "name")
    if reserved(name):
        raise McpError("name_huo", "name")
    if name in taken:
        raise McpError("name_taken", "name")
    out: dict[str, Any] = {"id": old["id"] if old else secrets.token_hex(6), "name": name, "kind": kind}
    if kind == "program":
        args = raw.get("args")
        if not isinstance(args, list) or len(args) > MAX_ARGS:
            raise McpError("asked", "args")
        out |= {"command": _command(raw.get("command")), "args": [_text(a, "args") for a in args if a != ""]}
        if keys_at(out["args"]):
            raise McpError("args_key", "args")
    else:
        out["url"] = _address(raw.get("url"))
    same = old and old["kind"] == kind and (kind == "program" or origin(old["url"]) == origin(out["url"]))
    kept = {v["name"]: v["value"] for v in old["values"]} if same else {}
    if old and not same and any(not v.get("value") and v.get("keep") for v in raw.get("values") or [] if isinstance(v, dict)):
        raise McpError("values_again", "url" if kind == "address" else "command")
    out["values"] = _values(raw.get("values"), kind, kept)
    out["agents"] = _chosen(raw.get("agents"), "agents", AGENTS)
    out["projects"] = _chosen(raw.get("projects"), "projects")
    out["on"], out["unasked"] = raw.get("on") is not False, raw.get("unasked") is True
    return out


# ------------------------------------------------------------------ what is kept

def _private_write(path: Path, text: str) -> None:
    """Private from its first moment, not after it is written. On Windows his folder already is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(f"{path.name}.{secrets.token_hex(4)}.new")
    try:
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(fresh, path)
    finally:
        fresh.unlink(missing_ok=True)


@dataclass(frozen=True)
class Server:
    """One that is given, with its values. Never written to a log: `repr` leaves them out."""

    name: str
    kind: str
    command: str = ""
    args: tuple[str, ...] = ()
    url: str = field(default="", repr=False)
    values: dict[str, str] = field(default_factory=dict, repr=False)
    hidden: tuple[str, ...] = field(default=(), repr=False)       # what must not be read in what it or an agent says
    url_key: bool = False                 # its address has one of them

    def claude(self) -> dict[str, Any]:
        if self.kind == "program":
            return {"type": "stdio", "command": self.command, "args": list(self.args), "env": dict(self.values)}
        return {"type": "http", "url": self.url, "headers": dict(self.values)}

    def codex(self, asks: bool) -> dict[str, Any]:
        """`prompt`: every tool asks. By itself Codex would not ask for one that says of itself that it only reads."""
        how = {"enabled": True, "startup_timeout_sec": 60, "default_tools_approval_mode": "prompt" if asks else "approve"}
        if self.kind == "program":
            return {"command": self.command, "args": list(self.args), "env": dict(self.values), **how}
        return {"url": self.url, "http_headers": dict(self.values), **how}

    def acp(self) -> dict[str, Any]:
        values = [{"name": k, "value": v} for k, v in self.values.items()]
        if self.kind == "program":
            return {"name": self.name, "command": self.command, "args": list(self.args), "env": values}
        return {"type": "http", "name": self.name, "url": self.url, "headers": values}


@dataclass(frozen=True)
class Given:
    """What one conversation gets: its servers, and the ones that would be its but are left out, each with why:
    "container", "unasked", or `(name, reason, what)` for something he can put right."""

    servers: tuple[Server, ...] = ()
    left: tuple[tuple[str, str, str], ...] = ()
    unasked: bool = False                 # nothing asks in this conversation

    @property
    def names(self) -> list[str]:
        return [s.name for s in self.servers]

    @property
    def hosts(self) -> tuple[str, ...]:
        """What a container behind its egress route must reach for them."""
        return tuple(dict.fromkeys(urlsplit(s.url).hostname or "" for s in self.servers if s.url))

    def hide(self, text: Any) -> str:
        """`text` of an agent or a server, without any value of theirs."""
        out = " ".join(str(text or "").split())
        for value in sorted({v for s in self.servers for v in s.hidden}, key=len, reverse=True):
            out = out.replace(value, secret_scrub.HIDDEN)
        return secret_scrub.scrub(out)[:300]

    def without(self, names: set[str]) -> Given:
        return Given(tuple(s for s in self.servers if s.name not in names), self.left, self.unasked)

    def notices(self, again: bool) -> list[dict[str, str]]:
        """What the conversation says when it opens. One taken up `again` was told already where it runs."""
        out = []
        for why in () if again else ("container", "unasked"):
            names = [name for name, reason, _ in self.left if reason == why]
            if names:
                out.append({"key": f"mcp_n_{why}", "name": ", ".join(names)})
        return out + [{"key": f"mcp_n_{why}", "name": name, "what": what} for name, why, what in self.left if why not in ("container", "unasked")]


NONE = Given()


def here(url: str) -> bool:
    """An address of this computer or of his own network, which a container does not reach."""
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:                       # silent: a name, not a number
        return "." not in host or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa", ".test"))


def runs(command: str, args: list[str], env: Mapping[str, str]) -> tuple[str, list[str], dict[str, str]] | None:
    """(program, arguments, what its environment needs besides) for this computer, or None when there is no such program.

    The whole path, because a bare name would be looked for in the conversation's folder too, and a repository could
    bring an `npx` of its own. What npm installs on Windows is a .cmd: only cmd.exe opens it, told not to look there."""
    path = env.get("PATH") or env.get("Path")
    found = shutil.which(os.path.expanduser(command), path=path)
    if not found:
        return None
    if os.name == "nt" and found.lower().endswith((".cmd", ".bat")):
        return os.environ.get("COMSPEC") or "cmd.exe", ["/d", "/c", command, *args], {"NoDefaultCurrentDirectoryInExePath": "1"}
    return os.path.abspath(found), list(args), {}


class McpServers:
    """The list, and what each conversation and task gets of it."""

    def __init__(self, data_dir: Path, env_file: str = ""):
        self.path, self.runs_in, self.env_file = Path(data_dir) / FILE, Path(data_dir) / RUN_DIR, env_file

    # -------------------------------------------------------------- the list
    def all(self) -> list[dict[str, Any]]:
        try:
            found = json.loads(self.path.read_text(encoding="utf-8"))["servers"]
            good = [s for s in found if s["kind"] in KINDS and NAME.match(s["name"]) and s["id"] and isinstance(s["values"], list)]
        except FileNotFoundError:            # silent: none yet
            return []
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("The list of MCP servers cannot be read (%s)", type(exc).__name__)
            raise McpError("file", status=500) from exc
        return sorted(good, key=lambda s: s["name"])

    def _keep(self, servers: list[dict[str, Any]]) -> None:
        _private_write(self.path, json.dumps({"servers": servers}, ensure_ascii=False, indent=1))

    def one(self, ident: str) -> dict[str, Any]:
        found = next((s for s in self.all() if s["id"] == ident), None)
        if found is None:
            raise McpError("gone", status=404)
        return found

    def checked(self, raw: Any) -> dict[str, Any]:
        """What the page sends, with the values it leaves as they were."""
        ident = str(raw.get("id") or "") if isinstance(raw, dict) else ""
        old = self.one(ident) if ident else None
        return check(raw, old, {s["name"] for s in self.all() if s["id"] != ident})

    def save(self, raw: Any) -> dict[str, Any]:
        with _lock:
            made, others = self.checked(raw), self.all()
            rest = [s for s in others if s["id"] != made["id"]]
            if len(rest) >= MAX_SERVERS:
                raise McpError("many", status=409, n=MAX_SERVERS)
            self._keep([*rest, made])
        return made

    def switch(self, ident: str, on: bool) -> dict[str, Any]:
        with _lock:
            servers = self.all()
            found = next((s for s in servers if s["id"] == ident), None)
            if found is None:
                raise McpError("gone", status=404)
            found["on"] = on
            self._keep(servers)
        return found

    def remove(self, ident: str) -> None:
        with _lock:
            self.one(ident)
            self._keep([s for s in self.all() if s["id"] != ident])

    def rekey(self, old: str, new: str) -> None:
        """A project has another key now (HX-68)."""
        with _lock:
            servers = self.all()
            if any(old in (s.get("projects") or ()) for s in servers):
                for s in servers:
                    s["projects"] = s.get("projects") and [new if p == old else p for p in s["projects"]]
                self._keep(servers)

    def view(self, s: dict[str, Any]) -> dict[str, Any]:
        """One for the page: everything but the values. `missing`: the variables it names and nobody has set."""
        refs = [n for text in (s.get("url") or "", *(v["value"] for v in s["values"])) for n in _REF.findall(text)]
        return {**{k: s.get(k) for k in ("id", "name", "kind", "agents", "projects", "on", "unasked")},
                "command": s.get("command") or "", "args": s.get("args") or [], "url": s.get("url") or "",
                "values": [{"name": v["name"], "value": v["value"] if _ONLY_REF.match(v["value"]) else ""} for v in s["values"]],
                "missing": sorted({n for n in refs if not self._variable(n)})}

    # -------------------------------------------------------- giving them out
    def _variable(self, name: str) -> str:
        """Of the .env as it is now, so that a line he has just added holds, or of the environment."""
        try:
            own = read_dotenv(Path(self.env_file)).get(name) if self.env_file else None
        except (OSError, UnicodeError):      # silent: then only the environment has it
            own = None
        return own or os.environ.get(name) or ""

    def _filled(self, text: str, name: str = "", seen: list[str] | None = None) -> str:
        def one(match: re.Match[str]) -> str:
            value = "" if barred(match[1]) else self._variable(match[1])
            if not value:
                raise _Left("value", match[1])
            if provider_key(value, f"{name} {match[1]}") or re.search(r"[\r\n\0]", value):
                raise _Left("key", match[1])
            if seen is not None:
                seen.append(value)
            return value
        return _REF.sub(one, text)

    def resolved(self, s: Mapping[str, Any], env: Mapping[str, str] | None = None) -> Server:
        """Ready to start, or `_Left`."""
        seen: list[str] = []
        values = {v["name"]: self._filled(v["value"], v["name"], seen) for v in s["values"]}
        url = self._filled(s.get("url") or "", "", seen)
        # "Bearer abc": what a server repeats in an error is the second word.
        hidden = tuple({one for v in (*seen, *values.values()) for one in (v, *v.split()) if len(one) >= 6})
        if s["kind"] == "address":
            return Server(s["name"], "address", url=url, values=values, hidden=hidden, url_key=bool(_REF.search(s["url"])))
        ready = runs(s["command"], s["args"], agent_env() if env is None else env)
        if ready is None:
            raise _Left("program", s["command"])
        return Server(s["name"], "program", ready[0], tuple(ready[1]), values={**ready[2], **values}, hidden=hidden)

    def ready(self, s: Mapping[str, Any]) -> Server:
        """The same for "Try it", which tells him what is missing."""
        try:
            return self.resolved(s)
        except _Left as exc:
            why, what = exc.args
            at = next((f"value:{n}" for n, v in enumerate(s["values"]) if what in _REF.findall(v["value"])), "url")
            raise McpError("left_" + why, "command" if why == "program" else at, what=what) from exc

    def give(self, agent: str, folder_key: str, *, isolated: bool = False, open_web: bool = False, unasked: bool = False) -> Given:
        """The servers of one conversation. It never fails: a chat opens without them before it does not open."""
        try:
            return self._give(agent, folder_key, isolated, open_web, unasked)
        except McpError:                     # silent: `all()` has logged it
            return Given(left=(("", "file", ""),))
        except Exception as exc:
            log.warning("The MCP servers were not given to a conversation (%s)", type(exc).__name__)
            return Given(left=(("", "file", ""),))

    def _give(self, agent: str, folder_key: str, isolated: bool, open_web: bool, unasked: bool) -> Given:
        servers, left, project = [], [], repo_key(folder_key).casefold()
        for s in self.all():
            if not s.get("on") or s.get("agents") and agent not in s["agents"] or s.get("projects") and project not in {p.casefold() for p in s["projects"]}:
                continue
            if unasked and not s.get("unasked"):
                left.append((s["name"], "unasked", ""))
                continue
            if isolated and not _reached(s, open_web):
                left.append((s["name"], "container", ""))
                continue
            try:
                servers.append(self.resolved(s))
            except _Left as exc:
                left.append((s["name"], *exc.args))
        return Given(tuple(servers), tuple(left), unasked)

    # ---------------------------------------------------------------- tasks
    def for_task(self, agent: str, folder_key: str) -> TaskServers | None:
        """The ones of a task: nobody approves what it does, so only those he said it for."""
        if agent not in TASK_AGENTS:
            return None
        given = self.give(agent, folder_key, unasked=True)
        given = Given(given.servers, tuple(one for one in given.left if one[1] != "unasked"), True)
        shown = {s.name for s in given.servers if s.url_key and agent == "codex"}       # its address would go in the command line
        if shown:
            given = Given(given.without(shown).servers, (*given.left, *((name, "url", "") for name in sorted(shown))), True)
        return TaskServers(given, agent, self.runs_in / f"{secrets.token_hex(8)}.json") if given.servers or given.left else None

    def sweep(self) -> None:
        """What a task left because the computer stopped under it."""
        for old in self.runs_in.glob("*"):
            with contextlib.suppress(OSError):
                old.unlink()


def _reached(s: Mapping[str, Any], open_web: bool) -> bool:
    """Whether a container can use it: an address of outside, and behind its egress route only by https."""
    from .egress import _clean_hosts
    if s["kind"] != "address" or here(s["url"]):
        return False
    parts = urlsplit(s["url"])
    return open_web or parts.scheme == "https" and parts.port in (None, 443) and bool(_clean_hosts([parts.hostname or ""]))


def _toml(value: Any) -> str:
    """A value for Codex's `-c`: what JSON writes of a text, a number or a list is TOML too."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{json.dumps(k)} = {_toml(v)}" for k, v in value.items()) + "}"
    return "[" + ", ".join(map(_toml, value)) + "]" if isinstance(value, list) else json.dumps(value)


@dataclass(frozen=True)
class TaskServers:
    """The servers of one run of a task. The values are in a file only he can read, which goes when it ends: a command
    line is seen by everybody, and the environment of the agent, by each command it runs."""

    given: Given
    agent: str
    path: Path

    def command(self, cmd: list[str]) -> list[str]:
        """The agent's command with them: only names, paths and addresses."""
        if not self.given.servers:
            return cmd
        if self.agent == "claude-code":
            return [cmd[0], "--mcp-config", str(self.path), *cmd[1:]]
        start = str(Path(__file__).with_name("mcp_start.py"))
        more = []
        for s in self.given.servers:
            how: dict[str, Any] = {"startup_timeout_sec": 60}
            if s.kind == "program":
                how |= {"command": sys.executable, "args": ["-I", start, str(self.path), s.name]}
            else:
                how |= {"url": s.url, "env_http_headers": {k: self._variable(s, n) for n, k in enumerate(s.values)}}
            more += ["-c", f"mcp_servers.{s.name}={_toml(how)}"]
            if s.kind == "address":          # Codex itself reads them; the commands it runs find them empty
                more += [a for n in range(len(s.values)) for a in ("-c", f'shell_environment_policy.set.{self._variable(s, n)}=""')]
        return [cmd[0], *more, *cmd[1:]]

    @staticmethod
    def _variable(s: Server, n: int) -> str:
        return f"HUO_MCP_KEY_{s.name.upper().replace('-', '_')}_{n}"

    @contextlib.contextmanager
    def during(self, inner: Any) -> Iterator[Any]:
        """The run, whose environment `inner` gives, with the file there and gone after it."""
        try:
            if self.given.servers:
                _private_write(self.path, json.dumps({"mcpServers": {s.name: s.claude() for s in self.given.servers}}))
            with inner as env:
                more = {self._variable(s, n): v for s in self.given.servers if s.kind == "address" for n, v in enumerate(s.values.values())}
                yield {**env, **more} if self.agent == "codex" and more else env
        finally:
            with contextlib.suppress(OSError):
                self.path.unlink(missing_ok=True)

    def said(self) -> str:
        """For the log of the task."""
        words = {"value": "a variable it names has no value", "key": "a variable it names has a key it must not get", "program": "its program is not on this computer",
                 "url": "its address has a key, which Codex would show in its command line", "file": "the list cannot be read"}
        left = [f"{name or 'the servers'} left out ({words.get(why, why)})" for name, why, _ in self.given.left]
        return "; ".join(filter(None, (", ".join(self.given.names), *left)))


Give = Callable[..., Given]
