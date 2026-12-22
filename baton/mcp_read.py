"""HX-69: MCP servers written elsewhere: a piece of configuration he pastes, and what his agents already have.

Both give the same: what the form needs to be filled in. Of the files of his agents only the servers are looked at, and
no value ever leaves this module: a written one is left for him to write again, and only `${NAME}` comes along. Nothing
is changed in them.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .mcp_servers import _ONLY_REF, NAME, has_key, keys_at, reserved
from .secret_scrub import HIDDEN

log = logging.getLogger(__name__)

MAX_PASTE, MAX_FILE, MAX_FOUND = 50_000, 40_000_000, 60
_KNOWN = frozenset({"type", "transport", "command", "args", "env", "environment", "env_vars", "url", "serverUrl", "httpUrl", "headers", "http_headers", "env_http_headers",
                    "bearer_token_env_var", "enabled", "disabled", "name"})


def tidy_json(text: str) -> str:
    """JSON with comments and commas at the end, as OpenCode's files have, without them."""
    out, n = [], 0
    for part in re.finditer(r'"(?:[^"\\\n]|\\.)*"|//[^\n]*|/\*.*?\*/', text, re.DOTALL):
        out += [text[n:part.start()], part[0] if part[0].startswith('"') else " "]
        n = part.end()
    joined = "".join(out) + text[n:]
    return re.sub(r'("(?:[^"\\\n]|\\.)*")|,(\s*[}\]])', lambda m: m[1] or m[2], joined)


def _parsed(text: str) -> Any:
    for one in (text, "{" + text.strip().rstrip(",") + "}"):         # a piece without its outer braces
        try:
            return json.loads(tidy_json(one))
        except ValueError:                   # silent: it may be written in the other way
            continue
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:          # silent: the caller says that it is not understood
        return None


def _refs(value: str) -> str:
    """The ways other programs name a variable (`${env:X}`, `{env:X}`), in ours."""
    return re.sub(r"(?<!\$)\{env:([A-Za-z_]\w*)\}", r"${\1}", re.sub(r"\$\{env:([A-Za-z_]\w*)\}", r"${\1}", value))


def _strings(raw: Any) -> list[str]:
    return [str(x) for x in raw if isinstance(x, str | int | float) and not isinstance(x, bool)] if isinstance(raw, list) else []


def _pairs(raw: Any) -> list[tuple[str, str]]:
    return [(str(k), _refs(str(v))) for k, v in raw.items() if isinstance(v, str | int | float)] if isinstance(raw, dict) else []


def _name(name: str) -> str:
    """The nearest one that is good here."""
    plain = re.sub(r"_{2,}", "_", re.sub(r"[^a-z0-9_-]+", "-", name.lower())).lstrip("0123456789-_").rstrip("-_")[:44]
    plain = plain if NAME.match(plain) else "server"
    return "mcp-" + plain if reserved(plain) else plain


def _entry(name: str, raw: dict[str, Any], *, written: bool) -> dict[str, Any] | None:
    """One server as the form takes it, or None for what is not one. `written`: with the values it has."""
    command, args = raw.get("command"), _strings(raw.get("args"))
    if isinstance(command, list):            # OpenCode writes both in one list
        command, args = (str(command[0]) if command else ""), [*_strings(command[1:]), *args]
    url = next((raw[k] for k in ("url", "serverUrl", "httpUrl") if isinstance(raw.get(k), str)), "")
    if not isinstance(command, str) or not (command or url):
        if not url:
            return None
        command = ""
    kind = "program" if command else "address"
    if kind == "program":
        values = [*_pairs(raw.get("env")), *_pairs(raw.get("environment"))]
        values += [(str(v), f"${{{v}}}") for v in (x.get("name") if isinstance(x, dict) else x for x in raw.get("env_vars") or []) if isinstance(v, str)]
    else:
        values = [*_pairs(raw.get("headers")), *_pairs(raw.get("http_headers"))]
        values += [(k, f"${{{v}}}") for k, v in _pairs(raw.get("env_http_headers"))]
        if isinstance(raw.get("bearer_token_env_var"), str):
            values.append(("Authorization", f"Bearer ${{{raw['bearer_token_env_var']}}}"))
    unique = {(k if kind == "program" else k.lower()): (k, v) for k, v in reversed(values)}
    url = _refs(url)
    if not written:
        command = HIDDEN if has_key(command) else command
        for n in keys_at(args):
            args[n] = HIDDEN
        url = re.sub(r"//[^/@]*@", "//", url)
        url = url.split("?")[0] if has_key(url) else url
    asks = [k for k, v in reversed(unique.values()) if not written and not _ONLY_REF.match(v)]
    return {"name": _name(name), "was": name[:100], "kind": kind, "command": command, "args": args, "url": url if kind == "address" else "",
            "values": [{"name": k, "value": "" if k in asks else v} for k, v in reversed(unique.values())], "asks": asks,
            "sse": kind == "address" and str(raw.get("type") or raw.get("transport") or "").lower() == "sse",
            "off": raw.get("enabled") is False or raw.get("disabled") is True, "dropped": sorted(str(k)[:40] for k in raw if k not in _KNOWN)[:10]}


def _servers(found: Any) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every server of a configuration, whichever program it was written for."""
    if not isinstance(found, dict):
        return
    for key in ("mcpServers", "mcp_servers", "servers", "mcp"):
        inside = found.get(key)
        if isinstance(inside, dict):
            if isinstance(inside.get("servers"), dict):
                inside = inside["servers"]
            yield from ((str(k), v) for k, v in inside.items() if isinstance(v, dict))
            return
    if any(isinstance(found.get(k), str | list) for k in ("command", "url", "serverUrl", "httpUrl")):
        yield str(found.get("name") or ""), found
        return
    yield from ((str(k), v) for k, v in found.items() if isinstance(v, dict))


def pasted(text: str) -> list[dict[str, Any]]:
    """The servers of what he pasted, with their values, which are his and in his page already."""
    if not text.strip() or len(text) > MAX_PASTE:
        return []
    return [one for name, raw in _servers(_parsed(text)) if (one := _entry(name, raw, written=True))][:MAX_FOUND]


# ------------------------------------------------------------------ what his agents have

def places(codex_home: Path | str) -> list[tuple[str, Path]]:
    home = Path.home()
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "opencode"
    return [("claude-code", Path(os.environ.get("CLAUDE_CONFIG_DIR") or home) / ".claude.json"), ("codex", Path(codex_home) / "config.toml"),
            ("gemini", home / ".gemini" / "config" / "mcp_config.json"), ("opencode", config / "opencode.json"), ("opencode", config / "opencode.jsonc")]


def _of(agent: str, path: Path) -> Iterator[tuple[str, dict[str, Any]]]:
    """The servers one file names. The rest of the file is let go of here."""
    if not path.is_file() or path.stat().st_size > MAX_FILE:
        return
    text = path.read_text(encoding="utf-8-sig")
    found = tomllib.loads(text) if path.suffix == ".toml" else json.loads(tidy_json(text) if path.suffix == ".jsonc" or agent == "opencode" else text)
    if not isinstance(found, dict):
        return
    keep = {"codex": "mcp_servers", "opencode": "mcp"}.get(agent, "mcpServers")
    yield from _servers({keep: found.get(keep) or {}})
    if agent == "claude-code":               # `claude mcp add` keeps them by the folder it was run in
        for project in (found.get("projects") or {}).values() if isinstance(found.get("projects"), dict) else ():
            yield from _servers({keep: project.get(keep) or {}}) if isinstance(project, dict) else ()


def found(codex_home: Path | str) -> list[dict[str, Any]]:
    """What his agents have of their own, one row for the same server in several."""
    out: dict[str, dict[str, Any]] = {}
    for agent, path in places(codex_home):
        try:
            for name, raw in _of(agent, path):
                one = _entry(name, raw, written=False)
                if one is None or one["name"].startswith("mcp-huo"):       # Huo's own door (`baton mcp`, HX-78)
                    continue
                key = json.dumps([one["was"], one["command"], one["args"], one["url"]])
                there = out.setdefault(key, {**one, "agents": []})
                there["off"] = there["off"] and one["off"]
                if agent not in there["agents"]:
                    there["agents"].append(agent)
        except (OSError, ValueError, RecursionError) as exc:          # TOMLDecodeError and UnicodeError are ValueErrors
            log.info("The MCP servers of %s could not be read (%s)", agent, type(exc).__name__)
    return sorted(out.values(), key=lambda one: one["was"].lower())[:MAX_FOUND]
