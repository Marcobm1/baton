"""HX-74: which version of each agent's CLI is here, the last one published, and updating it.

On 2026-12-22 the chat did not offer Opus 5.6 because Claude Code had gone a month without an
update, and nothing said so. A list of models comes from its CLI: an old CLI has an old list.

- The version is what `<cli> --version` says, read again when its file changes.
- The last one published is what npm's registry says (no account, nothing of his in the request),
  at most every few hours. Nothing waits for it: a page shows what is known and asks again.
- An update runs only when he presses it, one at a time, never under a task or a turn of that agent.
  What it runs is written here (`plan`), after how the CLI was installed: a page only names an agent.
  The rules for telling who installed it are those of T3 Code (`maintenanceResolver.ts`, MIT).

Huo never touches the CLI's sign-in: each one updates itself, or npm does.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import psutil

from . import db
from .ping import _NO_WINDOW, agent_env
from .proc import kill_tree
from .secret_scrub import scrub

_log = logging.getLogger(__name__)

NPM = "https://registry.npmjs.org/"
PACKAGES = {"claude-code": "@anthropic-ai/claude-code", "codex": "@openai/codex", "opencode": "@opencode/cli"}
OPENCODE_1 = "opencode-ai"          # OpenCode 2 is another package; each one is compared with its own
WORDS = {"claude-code": "claude", "codex": "codex", "gemini": "agy", "opencode": "opencode"}
WINGET = {"claude-code": "Anthropic.ClaudeCode", "gemini": "Google.AntigravityCLI"}

KEEP = 6 * 3600             # how long what npm said is good for
KEEP_BAD = 1800             # and how long to wait after it did not answer
FOUND_FOR = 10
FORCED_GAP = 10             # "Check again" pressed twice is one question
FETCH_TIMEOUT = 4.0
VERSION_TIMEOUT = 20
UPDATE_LIMIT = 15 * 60      # stopping an installer half-way can leave the CLI broken, so it is long
WAIT_EVERY = 3.0
CLOSING = 8.0
MAX_BYTES = 2_000_000
TAIL = 6000
LATEST_KEY, QUIET_KEY = "agent_latest", "agent_update_quiet"

_VERSION = re.compile(r"(?<![\w.])v?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)")
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)?|[@-Z\\-_])")


class UpdateRefused(RuntimeError):
    """`key` names the text; `why` lists what is in the way ({"kind", "name", "href"}), if that is it."""

    def __init__(self, key: str, why: list[dict[str, str]] | None = None):
        super().__init__(key)
        self.key, self.why = key, why or []


# ------------------------------------------------------------------ versions

def version_in(text: str) -> str:
    """The version in what `--version` printed ("2.1.355 (Claude Code)", "codex-cli 0.171.0", "v2.4.1")."""
    found = _VERSION.search(_ANSI.sub("", text or ""))
    return found.group(1) if found else ""


def _rank(version: str) -> tuple:
    numbers, _, early = version.partition("-")
    parts = [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in early.split(".")] if early else []
    return tuple(int(n) for n in numbers.split(".")), not early, parts        # 2.0.0-rc.1 comes before 2.0.0


def newer(latest: str, installed: str) -> bool:
    """Whether `latest` comes after `installed`. False when either is not known."""
    if not (_VERSION.fullmatch(latest or "") and _VERSION.fullmatch(installed or "")):
        return False
    return _rank(latest) > _rank(installed)


def package_of(agent: str, version: str) -> str:
    return OPENCODE_1 if agent == "opencode" and version.split(".")[0] in ("0", "1") else PACKAGES.get(agent, "")


def read_version(exe: str) -> str:
    try:
        ran = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=VERSION_TIMEOUT, stdin=subprocess.DEVNULL, env=agent_env(), **_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        _log.info("Could not read the version of %s (%s)", os.path.basename(exe), type(exc).__name__)
        return ""
    return version_in(ran.stdout) or version_in(ran.stderr)


def fetch_latest(package: str) -> str:
    """The version npm has as the latest of `package`, or "". Never follows it elsewhere."""
    try:
        with httpx.Client(timeout=httpx.Timeout(FETCH_TIMEOUT), follow_redirects=False) as client:
            with client.stream("GET", f"{NPM}{package}/latest", headers={"Accept": "application/json", "User-Agent": "Huo"}) as answer:
                if answer.status_code != 200:
                    return ""
                body, until = b"", time.monotonic() + 2 * FETCH_TIMEOUT
                for piece in answer.iter_bytes():
                    body += piece
                    if len(body) > MAX_BYTES or time.monotonic() > until:
                        return ""
        said = str(json.loads(body).get("version") or "")
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        _log.info("Could not read the last version of %s (%s)", package, type(exc).__name__)
        return ""
    return said if _VERSION.fullmatch(said) else ""


# ------------------------------------------------------------- how to update it

@dataclass(frozen=True)
class Plan:
    """How this CLI is updated. `argv` is empty when Huo cannot do it: `shown` is then for him to run."""
    how: str                                    # own, npm, winget, editor, other
    argv: tuple[str, ...] = ()
    shown: str = ""                             # the same, as it is written in a terminal
    env: dict[str, str | None] = field(default_factory=dict)      # None takes a variable away
    also: str = ""                              # what to try when `argv` changes nothing
    replaces: str = ""                          # the folder it writes over: nothing in it may be running


def _npm(windows: bool) -> list[str]:
    """npm as a program of its own: on Windows by its script, so that no `.cmd` reads the arguments."""
    found = shutil.which("npm")
    if not found:
        return []
    if windows and found.lower().endswith((".cmd", ".bat", ".ps1")):
        folder = os.path.dirname(found)
        script = os.path.join(folder, "node_modules", "npm", "bin", "npm-cli.js")
        node = os.path.join(folder, "node.exe")
        node = node if os.path.isfile(node) else shutil.which("node")
        return [node, script] if node and os.path.isfile(script) else []
    return [found]


def _npm_prefix(paths: list[str], package: str, word: str, windows: bool) -> str:
    """The global npm folder that holds this CLI, or "" when npm did not put it there."""
    for path in paths:
        slashed = path.replace("\\", "/")
        if not windows:
            at = slashed.lower().rfind(f"/lib/node_modules/{package.lower()}/")
            if at > 0 and "/node_modules/" not in slashed[:at].lower():
                return path[:at]
            continue
        at = slashed.lower().find("/node_modules/")
        prefix = path[:at] if at > 0 else os.path.dirname(path)
        # A project's own copy has no `claude.cmd` beside its `node_modules`.
        if os.path.isfile(os.path.join(prefix, word + ".cmd")) and os.path.isfile(
                os.path.join(prefix, "node_modules", *package.split("/"), "package.json")):
            return prefix
    return ""


def plan(agent: str, exe: str, version: str = "", *, windows: bool = os.name == "nt") -> Plan:
    """How to update the CLI at `exe`. Every order is one of these; nothing in it comes from a page."""
    word, package = WORDS[agent], package_of(agent, version)
    paths = list(dict.fromkeys([exe, os.path.realpath(exe)]))
    names = [p.replace("\\", "/").lower() for p in paths]
    if any("/winget/links/" in n or "/winget/packages/" in n for n in names):
        shown = f"winget upgrade --id {WINGET[agent]} --exact" if agent in WINGET else ""
        if agent == "gemini":       # agy keeps itself up to date wherever it is; Claude Code does not, under winget
            return Plan("winget", (exe, "update"), "agy update", {"AGY_CLI_DISABLE_AUTO_UPDATE": None}, also=shown)
        return Plan("winget", shown=shown)
    if package and (prefix := _npm_prefix(paths, package, word, windows)):
        npm = _npm(windows)
        order = ("install", "-g", "--prefix", prefix, f"--allow-scripts={package}", "--no-fund", "--no-audit", f"{package}@latest")
        parts = (prefix, "node_modules", *package.split("/")) if windows else (prefix, "lib", "node_modules", *package.split("/"))
        return Plan("npm", (*npm, *order) if npm else (), f"npm install -g {package}@latest", replaces=os.path.join(*parts))
    if any("/node_modules/" in n for n in names):
        return Plan("other")
    if any("/.vscode/extensions/" in n for n in names):
        return Plan("editor")
    if agent == "claude-code" and any(
            n.endswith("/.local/bin/claude.exe") or "/.local/share/claude/" in n or "/claude/versions/" in n for n in names):
        return Plan("own", (exe, "update"), "claude update")
    if agent == "codex":
        home = next((p[:n.index("/packages/standalone/")] for p, n in zip(paths, names, strict=True) if "/packages/standalone/" in n), "")
        if home:
            return Plan("own", (exe, "update"), "codex update", {"CODEX_HOME": home})
    if agent == "opencode" and any(n.endswith(("/.opencode/bin/opencode", "/.opencode/bin/opencode.exe")) for n in names):
        return Plan("own", (exe, "upgrade", "--method", "curl"), "opencode upgrade")
    if agent == "gemini" and any(n.endswith(("/agy/bin/agy.exe", "/.local/bin/agy")) for n in names):
        return Plan("own", (exe, "update"), "agy update", {"AGY_CLI_DISABLE_AUTO_UPDATE": None})
    return Plan("other")


# What stands between a program and whoever opened it.
_BETWEEN = {"node", "cmd", "conhost", "npm", "npx", "sh", "bash", *WORDS.values()}


def _bare(name: str) -> str:
    return re.sub(r"\.(?:exe|cmd)$", "", str(name or "").lower())


def held_open(folder: str, word: str) -> list[dict[str, str]]:
    """Who is running a program of this installation: [{"name", "own"}], `own` when it is Huo.

    npm writes over the files, and Windows does not let go of one that runs: the update would stop
    half-way with the CLI broken. Only names and places are read, never what a program was called
    with. One of that name whose place cannot be read counts too: it may be this one."""
    root = os.path.normcase(os.path.realpath(folder)).replace("\\", "/")
    found: dict[str, dict[str, Any]] = {}
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        exe, name = proc.info.get("exe"), _bare(proc.info.get("name") or "")
        if exe:
            place = os.path.normcase(os.path.realpath(exe)).replace("\\", "/")
            # `codex-win32-x64` beside `codex` is of the same installation.
            if not (place.startswith(root + "/") or place.startswith(root + "-")):
                continue
        elif name != word:
            continue
        who = proc.info.get("name") or word
        try:
            line = proc.parents()
        except psutil.Error:                    # it has ended, or it is not his to look at
            line = []
        for parent in line:
            if parent.pid == os.getpid():
                who = ""
                break
            try:
                near = parent.name()
            except psutil.Error:                # the same: the next one up may say more
                continue
            if near and _bare(near) not in _BETWEEN:
                who = near
                break
        found[who.lower()] = {"name": re.sub(r"\.exe$", "", who, flags=re.I), "own": not who}
    return list(found.values())


def _environment(changes: dict[str, str | None]) -> dict[str, str]:
    upper = {k.upper() for k in changes}
    env = {k: v for k, v in agent_env().items() if k.upper() not in upper}
    return {**env, "NO_COLOR": "1", **{k: v for k, v in changes.items() if v is not None}}


def readable(raw: bytes, home: str = "") -> str:
    """The end of what an installer said: no colours, one line per progress bar, no keys, no home folder."""
    text = _ANSI.sub("", raw.decode("utf-8", "replace")).replace("\r\n", "\n")
    lines = [line.rsplit("\r", 1)[-1].rstrip() for line in text.split("\n")]
    text = "".join(c for c in "\n".join(lines) if c in "\n\t" or c.isprintable())
    text = scrub(re.sub(r"\n{3,}", "\n\n", text).strip())
    for one in {home, home.replace("\\", "/")} if len(home) > 3 else ():
        text = text.replace(one, "~")
    return text


def why_failed(tail: str) -> str:
    """The line that says why, for one line of a page (`npm error`'s first ones only name a file)."""
    lines = [line.strip() for line in tail.splitlines() if line.strip()]
    skip = re.compile(r"npm (?:error|ERR!)(?: (?:code|syscall|path|dest|errno|file) | A complete log|$)")
    named = [line for line in lines if re.search(r"\bE[A-Z]{3,}\b|error|fail|denied", line, re.I) and not skip.match(line)]
    return (named or lines or [""])[-1][:300]


class AgentUpdates:
    """The versions known, and the updates under way. `finders`: agent -> its program; `blocked`: agent ->
    what it is working on; `prepare` and `updated` run before and after (`updated` says whether it ran)."""

    def __init__(self, data_dir: Path, finders: dict[str, Callable[[], str | None]], *,
                 blocked: Callable[[str], list[dict[str, str]]] = lambda agent: [],
                 prepare: Callable[[str], Any] = lambda agent: None,
                 updated: Callable[[str, bool], Any] = lambda agent, ran: None,
                 admission: Callable[[], Any] | None = None):
        self.data_dir, self.finders = data_dir, finders
        self.blocked, self.prepare, self.updated, self.admission = blocked, prepare, updated, admission
        self._lock = threading.Lock()
        self._found: dict[str, tuple[float, str]] = {}
        self._seen: dict[str, dict[str, Any]] = {}
        self._latest: dict[str, dict[str, Any]] = self._kept(LATEST_KEY)
        self._runs: dict[str, dict[str, Any]] = {}
        self._checking: set[str] = set()
        self._stop: dict[str, threading.Event] = {}

    def _kept(self, key: str) -> dict[str, Any]:
        try:
            kept = json.loads(db.meta_value(self.data_dir, key) or "{}")
        except ValueError:
            return {}
        return {k: v for k, v in kept.items() if isinstance(v, dict if key == LATEST_KEY else str)} if isinstance(kept, dict) else {}

    def _exe(self, agent: str, again: bool = False) -> str:
        """Where its program is. Looking walks the whole PATH, so the answer is kept a moment."""
        at, exe = self._found.get(agent, (0.0, ""))
        if again or not at or time.monotonic() - at > FOUND_FOR:
            self._found[agent] = (time.monotonic(), exe := self.finders[agent]() or "")
        return exe

    # ------------------------------------------------------------ what is known
    def known(self, agent: str) -> dict[str, Any]:
        """What a page shows now, without running or asking anything."""
        exe = self._exe(agent)
        seen = self._seen.get(agent) or {}
        seen = seen if exe and seen.get("exe") == exe else {}
        version = seen.get("version", "")
        package = package_of(agent, version)
        published = self._latest.get(package) or {}
        latest = str(published.get("version") or "")
        how = seen.get("plan") or Plan("")
        is_new = newer(latest, version)
        return {
            "agent": agent, "installed": bool(exe), "version": version, "latest": latest, "package": package,
            "new": is_new, "quiet": is_new and self._kept(QUIET_KEY).get(agent) == latest,
            "read_at": seen.get("at") or 0, "asked_at": published.get("at") or 0, "answered": bool(published.get("ok")),
            "checking": agent in self._checking, "how": how.how, "command": how.shown, "also": how.also,
            "can_update": bool(how.argv), "update": self._view(agent),
        }

    def _view(self, agent: str) -> dict[str, Any] | None:
        run = self._runs.get(agent)
        if not run:
            return None
        return {k: v for k, v in run.items() if k != "raw"} | {"tail": readable(run["raw"], str(Path.home()))[-TAIL:]}

    def _stamp(self, exe: str) -> tuple:
        try:
            info = os.stat(os.path.realpath(exe))
        except OSError:
            return (exe,)
        return exe, info.st_mtime_ns, info.st_size

    def look(self, agents: tuple[str, ...] = tuple(WORDS), *, force: bool = False) -> None:
        """Find out what is not known, or no longer good, in threads of its own."""
        for agent in agents:
            with self._lock:
                if agent in self._checking or self.at_work(agent) or not (force or self._due(agent)):
                    continue
                self._checking.add(agent)
            threading.Thread(target=self._look, args=(agent, force), daemon=True, name=f"version-{agent}").start()

    def _due(self, agent: str) -> bool:
        exe = self._exe(agent)
        if not exe:
            return False
        seen = self._seen.get(agent)
        if not seen or seen["stamp"] != self._stamp(exe):
            return True
        return self._stale(package_of(agent, seen["version"]))

    def _stale(self, package: str, force: bool = False) -> bool:
        if not package:
            return False
        last = self._latest.get(package) or {}
        age = time.time() - float(last.get("at") or 0)
        return age < 0 or age > (FORCED_GAP if force else KEEP if last.get("ok") else KEEP_BAD)

    def _look(self, agent: str, force: bool) -> None:
        try:
            self._read(agent, force)
            package = package_of(agent, (self._seen.get(agent) or {}).get("version", ""))
            if (self._seen.get(agent) or {}).get("exe") and self._stale(package, force):
                said = fetch_latest(package)
                with self._lock:
                    before = str((self._latest.get(package) or {}).get("version") or "")
                    # No answer keeps the last one: it was published, and that does not change.
                    self._latest[package] = {"version": said or before, "at": time.time(), "ok": bool(said)}
                    kept = json.dumps(self._latest)
                db.set_meta_value(self.data_dir, LATEST_KEY, kept)
        except Exception as exc:
            _log.warning("Could not check the version of %s (%s)", agent, type(exc).__name__)
        finally:
            with self._lock:
                self._checking.discard(agent)

    def _read(self, agent: str, force: bool = False) -> str:
        exe = self._exe(agent, again=force)
        if not exe:
            self._seen.pop(agent, None)
            return ""
        stamp, seen = self._stamp(exe), self._seen.get(agent)
        if force or not seen or seen["stamp"] != stamp:
            version = read_version(exe)
            self._seen[agent] = seen = {"exe": exe, "stamp": stamp, "version": version, "at": time.time(), "plan": plan(agent, exe, version)}
        return seen["version"]

    def hush(self, agent: str, version: str) -> None:
        """Say no more about this version of it. The next one is said again."""
        if agent not in WORDS or not _VERSION.fullmatch(version):
            raise ValueError(version)
        with self._lock:
            db.set_meta_value(self.data_dir, QUIET_KEY, json.dumps({**self._kept(QUIET_KEY), agent: version}))

    # --------------------------------------------------------------- updating
    def running(self) -> bool:
        """Whether an installer is at work: Huo does not restart under it. Takes no lock."""
        return any(run["state"] == "running" for run in list(self._runs.values()))

    def at_work(self, agent: str) -> bool:
        """Whether the installer of this one is at work: its program may be half written."""
        run = self._runs.get("codex" if agent == "local" else agent)
        return bool(run) and run["state"] == "running"

    def holds(self, agent: str) -> bool:
        """Whether this agent must start nothing new now. Local AI runs on Codex's program. No lock."""
        run = self._runs.get("codex" if agent == "local" else agent)
        return bool(run) and run["state"] in ("waiting", "running")

    def _in_the_way(self, agent: str) -> list[dict[str, str]]:
        others = [{"kind": "update", "name": other, "href": ""} for other, run in list(self._runs.items())
                  if other != agent and run["state"] == "running"]
        return others or self.blocked(agent)

    def update(self, agent: str, *, wait: bool = False) -> None:
        """Start it, or (`wait`) start it as soon as nothing is in the way. UpdateRefused says why not."""
        if agent not in WORDS or not self._exe(agent, again=True):
            raise UpdateRefused("agv_err_missing")
        self._read(agent)
        how = self._seen[agent]["plan"]
        if not how.argv:
            raise UpdateRefused("agv_err_by_hand")
        # Somebody else's program may stay open for days: waiting for it would keep his tasks waiting.
        if outside := [p for p in self._open(agent, how) if not p["own"]]:
            raise UpdateRefused("agv_err_open", self._programs(outside))
        with self._lock:
            if self.holds(agent):
                return
            why = self._in_the_way(agent)
            if why and not wait:
                raise UpdateRefused("agv_err_busy", why)
            self._runs[agent] = {"state": "waiting", "why": why, "raw": b"", "asked": time.time(), "started": 0.0,
                                 "ended": 0.0, "before": "", "after": "", "reason": ""}
            self._stop[agent] = stop = threading.Event()
        threading.Thread(target=self._go, args=(agent, stop), daemon=True, name=f"update-{agent}").start()

    @staticmethod
    def _open(agent: str, how: Plan) -> list[dict[str, Any]]:
        return held_open(how.replaces, WORDS[agent]) if how.replaces else []

    @staticmethod
    def _programs(found: list[dict[str, Any]]) -> list[dict[str, str]]:
        return [{"kind": "huo_open" if p["own"] else "program", "name": p["name"], "href": ""} for p in found]

    def withdraw(self, agent: str) -> bool:
        """Do not wait any longer. An installer at work is not stopped: that would leave half of it."""
        run = self._runs.get(agent)
        if not run or run["state"] != "waiting":
            return False
        self._stop[agent].set()
        return True

    def _take(self, run: dict[str, Any], agent: str) -> bool:
        """Turn from waiting to running, with the queue held so that nothing starts in between."""
        with self.admission() if self.admission else contextlib.nullcontext(True) as free:
            run["why"] = self._in_the_way(agent) if free else [{"kind": "huo", "name": "", "href": ""}]
            if run["why"]:
                return False
            run.update(state="running", started=time.time())
            return True

    def _go(self, agent: str, stop: threading.Event) -> None:
        run = self._runs[agent]
        while not stop.is_set() and not self._take(run, agent):
            stop.wait(WAIT_EVERY)
        if run["state"] != "running":
            self._runs.pop(agent, None)
            self._finished(agent, ran=False)        # what waited for it goes on
            return
        state, reason = "failed", ""
        try:
            run["before"] = self._read(agent, force=True)
            how = self._seen[agent]["plan"]
            self.prepare(agent)
            until = time.monotonic() + CLOSING              # what Huo has just closed takes a moment to go
            while (still := self._open(agent, how)) and time.monotonic() < until and all(p["own"] for p in still):
                time.sleep(.5)
            if still:
                run["why"], state = self._programs(still), "open"
                return
            code = self._run(run, how)
            run["after"] = self._read(agent, force=True)
            if code is None:
                state = "stopped"
            elif code:
                reason = why_failed(readable(run["raw"], str(Path.home())))
            elif run["after"] and run["after"] != run["before"]:
                state = "done"
            else:
                state = "same"
                latest = self._latest.get(package_of(agent, run["after"])) or {}
                if newer(str(latest.get("version") or ""), run["after"]):
                    self.hush(agent, latest["version"])       # its own channel has not got it yet: no more of it
        except Exception as exc:
            _log.warning("Updating %s failed (%s)", agent, type(exc).__name__)
            reason = type(exc).__name__
        finally:
            run.update(state=state, reason=reason, ended=time.time())
            self._finished(agent, ran=True)

    def _finished(self, agent: str, *, ran: bool) -> None:
        try:
            self.updated(agent, ran)
        except Exception as exc:
            _log.warning("Could not finish the update of %s (%s)", agent, type(exc).__name__)

    def _run(self, run: dict[str, Any], how: Plan) -> int | None:
        """Its exit code, or None when it took too long and was stopped."""
        proc = subprocess.Popen(list(how.argv), cwd=str(Path.home()), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, env=_environment(how.env), start_new_session=os.name != "nt", **_NO_WINDOW)

        def read() -> None:
            # `read1` gives what there is: a progress bar has no end of line to wait for.
            while piece := proc.stdout.read1(4096):
                run["raw"] = (run["raw"] + piece)[-4 * TAIL:]

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            code: int | None = proc.wait(timeout=UPDATE_LIMIT)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            code = None
        reader.join(timeout=5)
        return code
