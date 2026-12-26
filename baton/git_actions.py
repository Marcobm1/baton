"""HX-21: commit, push, pull and pull request from the chat's side panel.

T3 Code's git button, with the same idea of what comes next: with changes it commits, pushes and
opens a pull request (only the first two on the main branch or when one is open already); with
commits to send it pushes; behind GitHub it pulls. Every action starts with the owner's click.

The folder belongs to an agent as much as to him, so before writing:

- `check()` refuses a repository whose config or hooks would make git run something, and, before
  the network, one that would send his GitHub login somewhere else (a proxy, another push URL);
- the push goes to `origin`, to the branch of the same name, never forced, and through the
  computer's own pre-push hook (agent-guard) even if the repository names other hooks;
- files that hold keys by their name are never committed from here.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from . import workbench
from .git_lock import GitLockError, GitLockTimeout, is_lock_error, run_locked
from .ping import _NO_WINDOW
from .proc import attach_job, close_job, kill_tree
from .secret_scrub import scrub
from .workbench import WorkbenchError, git
from .worktree import _remote_repo

log = logging.getLogger(__name__)

NETWORK_TIMEOUT = 300.0
ASKS_AFTER = 4.0              # seconds a hook's question stands on its line before it is taken for one
MAX_SAID = 200_000            # characters kept of what git and a hook print
MAX_MESSAGE = 5000
CONFIG_NETWORK = re.compile(r"^(http\..*|remote\..*\.(pushurl|mirror)|push\..*)$", re.IGNORECASE)
REPO_KEY = re.compile(r"^[\w.-]+/[\w.-]+$")
STOPPED = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "BISECT_LOG")
# What `git lfs install` writes in .git/hooks/pre-push: the one local hook that may run. To the letter:
# only the words of its message can change.
LFS_HOOK = re.compile(r"""#!/bin/sh\ncommand -v git-lfs >/dev/null 2>&1 \|\| \{ (?:echo|printf) >&2(?: "(?:[^"\\\n`$]|\\n)*")+; """
                      r"""exit \d; \}\ngit lfs pre-push "\$@"\n*""")
ACTIONS = {"commit": ("commit",), "push": ("push",), "pull": ("pull",), "pr": ("pr",),
           "commit_push": ("commit", "push"), "push_pr": ("push", "pr"),
           "commit_push_pr": ("commit", "push", "pr")}


# ------------------------------------------------------------------ what there is to do

def _git_dir(folder: Path, which: str = "--absolute-git-dir") -> Path:
    path = Path(git(folder, ["rev-parse", which]).strip())
    return path if path.is_absolute() else (folder / path).resolve()


def _count(folder: Path, *revs: str) -> int:
    return int(git(folder, ["rev-list", "--count", *revs, "--"]).strip() or 0)


def _exists(folder: Path, ref: str) -> bool:
    return bool(git(folder, ["rev-parse", "--verify", "-q", ref + "^{commit}"], ok=(0, 1)).strip())


def default_branch(folder: Path) -> str:
    return workbench.main_branch(folder).removeprefix("origin/")


def state(folder: Path) -> dict[str, Any]:
    """Where the folder's branch is against GitHub, as of the last fetch. Reads only."""
    if not workbench.is_repo(folder):
        return {"git": False}
    # The page asks for this after each turn and each press: every question more is a program more, 25 to 40 ms on Windows (HX-138).
    seen, refs = workbench.look(folder), workbench.refs(folder, "refs/heads", "refs/remotes/origin")
    branch = next((name.removeprefix("refs/heads/") for name, ref in refs.items() if ref.here), "") or workbench.branch(folder)
    url = (seen.value("remote.origin.url") or git(folder, ["config", "--get", "remote.origin.url"], ok=(0, 1))).strip()
    changed = workbench.status(folder, "--untracked-files=normal", "--no-renames", seen=seen)
    where, main = seen.git_dir, workbench.main_branch(folder, refs).removeprefix("origin/")
    remote, base = refs.get(f"refs/remotes/origin/{branch}"), refs.get(f"refs/remotes/origin/{main}")
    out: dict[str, Any] = {
        "git": True, "branch": branch, "main": main, "is_main": bool(branch) and branch == main,
        "origin": bool(url), "repo": _remote_repo(url), "changed": bool(changed),
        "stopped": any((where / name).exists() for name in STOPPED),
        "sent": False, "ahead": 0, "behind": 0, "own": 0}
    if not branch or not seen.head:
        return out
    if url and remote:
        out["sent"] = True
        if remote.commit != seen.head:          # the same commit: nothing to count
            behind, _, ahead = git(folder, ["rev-list", "--count", "--left-right", f"{remote.commit}...{seen.head}", "--"]).strip().partition("\t")
            out.update(ahead=int(ahead), behind=int(behind))
    elif url and not any(ref.commit == seen.head for name, ref in refs.items() if name.startswith("refs/remotes/")):
        out["ahead"] = _count(folder, seen.head, "--not", "--remotes=origin")
    if not out["is_main"] and base and base.commit != seen.head:
        out["own"] = _count(folder, f"{base.commit}..{seen.head}")
    return out


def offer(s: dict[str, Any], pull: dict[str, Any] | None = None) -> dict[str, Any]:
    """The button and its menu: {"main": action or "", "why": why there is none, "can": [actions]}."""
    if not s.get("git"):
        return {"main": "", "why": "no_git", "can": []}
    if s["stopped"]:
        return {"main": "", "why": "stopped", "can": []}
    if not s["branch"]:
        return {"main": "", "why": "detached", "can": []}
    github, no_pr = bool(s["repo"]), pull is not None or s["is_main"] or not s["repo"]
    can = ["commit"] if s["changed"] else []
    if s["behind"]:
        if not s["ahead"] and not s["changed"]:
            return {"main": "pull", "why": "", "can": ["pull"]}
        if not s["changed"]:
            return {"main": "", "why": "diverged", "can": []}
        # GitHub has commits this branch lacks: a push would be refused.
        return {"main": "commit", "why": "", "can": ["commit", *([] if s["ahead"] else ["pull"])]}
    if s["changed"] and s["origin"]:
        can.append("commit_push")
        if not no_pr:
            can.append("commit_push_pr")
    to_send = s["origin"] and (s["ahead"] or (not s["sent"] and not s["is_main"] and s["own"]))
    if to_send:
        can.append("push")
    if github and not no_pr and s["own"]:
        can.append("push_pr" if to_send else "pr")
    if s["changed"]:
        main = next(a for a in ("commit_push_pr", "commit_push", "commit") if a in can)
    else:
        main = next((a for a in ("push_pr", "pr", "push") if a in can), "")
    return {"main": main, "why": "" if main else "clean", "can": can}


# ------------------------------------------------------------------ before writing

def _global_hooks() -> str:
    """The computer's own hooks folder (agent-guard's), read from his config, not the folder's."""
    home = Path.home()
    path = git(home, ["config", "--global", "--type=path", "--get", "core.hooksPath"], ok=(0, 1)).strip()
    return path if path and Path(path).is_dir() else ""


def _local_push_hook(folder: Path) -> str:
    """"" (none), "lfs" or "other": what .git/hooks/pre-push holds."""
    hook = _git_dir(folder, "--git-common-dir") / "hooks" / "pre-push"
    try:
        text = hook.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except FileNotFoundError:
        return ""
    except OSError as exc:
        log.info("Git actions: the pre-push hook could not be read (%s)", type(exc).__name__)
        return "other"
    return "lfs" if LFS_HOOK.fullmatch(text) else "other"


def check(folder: Path, key: str = "", network: bool = False) -> None:
    """WorkbenchError when this repository is not one to write in, or to send, from here."""
    if not workbench.is_repo(folder):
        raise WorkbenchError("no_git", 404)
    if workbench.planted(folder):
        raise WorkbenchError("planted", 409)
    if not network:
        return
    names = git(folder, ["config", "--local", "--no-includes", "--name-only", "--list", "-z"], ok=(0, 1)).split("\0")
    if any(CONFIG_NETWORK.match(name) for name in names) or _local_push_hook(folder) == "other":
        raise WorkbenchError("planted", 409)
    url = git(folder, ["remote", "get-url", "--push", "origin"], ok=(0, 2, 128)).strip()
    if not url:
        raise WorkbenchError("no_origin", 409)
    # A clone Huo knows as owner/name sends there and nowhere else.
    if REPO_KEY.match(key) and _remote_repo(url) != key.lower():
        raise WorkbenchError("other_origin", 409)


# ------------------------------------------------------------------ the actions

def _said(exc: WorkbenchError) -> WorkbenchError:
    """What git or GitHub refused, as one of the page's texts, with its own words if it is another."""
    text = exc.detail
    for key, pattern in (
            ("guard", r"agent-guard"),
            ("moved_on", r"non-fast-forward|fetch first|\[rejected\]|stale info"),
            ("protected", r"GH006|GH013|protected branch|push declined"),
            # A clone's progress includes its folder. A number in that path is not an HTTP response.
            ("login", r"Authentication failed|could not read Username|Permission denied|Invalid username|"
                      r"\b(?:HTTP(?:/[\d.]+)?|returned error:|status(?: code)?:?)\s+403\b|\b403 Forbidden\b"),
            ("offline", r"Could not resolve host|Failed to connect|timed out|Connection (refused|reset)"),
            ("identity", r"Please tell me who you are|empty ident|user\.(name|email)"),
            ("overwrites", r"would be overwritten"),
            ("ff_only", r"Not possible to fast-forward|not something we can merge")):
        if re.search(pattern, text, re.IGNORECASE):
            return WorkbenchError(key, 409)
    return WorkbenchError(exc.key, exc.status, scrub(text)[-300:])


def refused(exc: WorkbenchError) -> Exception:
    """What to raise for it: a lock is tried again (`run_locked`)."""
    return GitLockError(exc.detail) if is_lock_error(exc.detail) else _said(exc)


def write(folder: Path, args: list[str], **kw: Any) -> str:
    try:
        return git(folder, args, **kw)
    except WorkbenchError as exc:
        raise refused(exc) from exc


def login_env() -> dict[str, str]:
    """The GitHub login `agent_env()` hides from agents, for what he asks for himself."""
    env = {k: v for k in ("GITHUB_TOKEN", "GH_TOKEN") if (v := os.environ.get(k))}
    return {**env, "GCM_INTERACTIVE": "never"}   # never a window nobody would see


class Stop:
    """HX-89: what he can stop of an action: the git on the network that runs now, with all it started, and the
    wait for a model. A commit being written is let end: half of one would leave the repository locked."""

    def __init__(self) -> None:
        self.asked = False
        self.over = threading.Event()
        self.result: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None

    def ask(self) -> None:
        with self._lock:
            self.asked, proc = True, self._proc
        if proc is not None:
            kill_tree(proc)

    def hold(self, proc: subprocess.Popen[bytes] | None) -> None:
        with self._lock:
            self._proc = proc
            asked = self.asked
        if proc is not None and asked:
            kill_tree(proc)

    def check(self) -> None:
        if self.asked:
            raise WorkbenchError("halted", 409)

    def wait(self, fn: Callable[[], Any]) -> Any:
        """What a model writes, or as soon as he stops: nobody reads that answer then."""
        found: dict[str, Any] = {}
        done = threading.Event()

        def go() -> None:
            try:
                found["value"] = fn()
            except Exception as exc:       # silent: raised below, in the thread that asked
                found["error"] = exc
            finally:
                done.set()
        threading.Thread(target=go, daemon=True, name="git-words").start()
        while not done.wait(.1):
            self.check()
        self.check()
        if "error" in found:
            raise found["error"]
        return found["value"]


# What a hook leaves when it wanted to read an answer and there is no terminal; and a line that waits for one.
_NO_TERMINAL = re.compile(r"/dev/tty|not a (?:tty|terminal)|EOF when reading a line|Inappropriate ioctl for device", re.IGNORECASE)
_QUESTION = re.compile(r"(?:\?|[\[(](?:y|yes|s|si|sí) ?/ ?(?:n|no)[\])][?:>]*)\s*\Z|\b(?:password|passphrase|username|enter|press|confirm|continue)\b[^\r\n]*\Z", re.IGNORECASE)


def _hook(events: Path) -> tuple[str, int | None]:
    """The last hook git started, and how it ended (None: it is running), from git's own trace. "" for none."""
    name, child, ended, main = "", None, None, ""
    try:
        lines = events.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:                              # silent: git has not written it yet
        return "", None
    for line in lines:
        try:
            one = json.loads(line)
        except ValueError:                       # silent: a line git is still writing
            continue
        main = main or str(one.get("sid"))
        if one.get("sid") != main:               # a git that the hook itself started
            continue
        if one.get("event") == "child_start" and one.get("child_class") == "hook":
            name, child, ended = str(one.get("hook_name") or "")[:60], one.get("child_id"), None
        elif one.get("event") == "child_exit" and child is not None and one.get("child_id") == child:
            ended = int(one.get("code") or 0)
    return name, ended


def _hook_error(key: str, name: str) -> WorkbenchError:
    """`name` and where it is, as he would look for it."""
    hooks = _global_hooks()
    place = Path(hooks) / name if hooks else None
    if place is not None and place.is_file():
        home = Path.home()
        name = f"{name} ({'~/' + place.relative_to(home).as_posix() if place.is_relative_to(home) else place})"
    return WorkbenchError(key, 409, name)


def _live(folder: Path, args: list[str], env: dict[str, str], stop: Stop, limit: float) -> str:
    """Git on the network, heard while it runs: he can stop it, and a hook with a question ends at once instead of
    waiting for an answer that nobody can give here (HX-89). It has no terminal, so what reads one fails."""
    line, run_env = workbench.command(folder, args, env)
    stop.check()
    with tempfile.TemporaryDirectory(prefix="huo-git-", ignore_cleanup_errors=True) as tmp:
        events = Path(tmp) / "events"
        run_env["GIT_TRACE2_EVENT"] = str(events)
        try:
            proc = subprocess.Popen(line, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=run_env,
                                    **({} if os.name == "nt" else {"start_new_session": True}), **_NO_WINDOW)
        except OSError as exc:
            log.info("Git actions: git could not run (%s)", type(exc).__name__)
            raise WorkbenchError("git", 502, type(exc).__name__) from exc
        attach_job(proc)
        stop.hold(proc)
        out, said, heard = bytearray(), bytearray(), [time.monotonic()]

        def read(pipe: Any, into: bytearray) -> None:
            with pipe:
                while part := pipe.read1(4096):
                    into += part
                    del into[:-MAX_SAID]
                    heard[0] = time.monotonic()
        readers = [threading.Thread(target=read, args=one, daemon=True) for one in ((proc.stdout, out), (proc.stderr, said))]
        for reader in readers:
            reader.start()
        until, why = time.monotonic() + limit, ""

        def in_a_hook() -> bool:
            name, ended = _hook(events)
            return bool(name) and ended is None
        try:
            while not why:
                try:
                    proc.wait(.1)
                    break
                except subprocess.TimeoutExpired:
                    now, tail = time.monotonic(), bytes(said[-400:]).decode("utf-8", "replace")
                    if now > until:
                        why = "hook_slow" if in_a_hook() else "slow"
                    elif now - heard[0] > ASKS_AFTER and _QUESTION.search(re.split(r"[\r\n]", tail)[-1]) and in_a_hook():
                        why = "hook_asks"
        finally:
            if proc.poll() is None:
                kill_tree(proc)
            stop.hold(None)
            close_job(proc)
        for reader in readers:
            reader.join(2)                       # a program the hook left running can hold the pipe
        name, ended = _hook(events)
        text = bytes(said).decode("utf-8", "replace")
        stop.check()
        if why == "slow":
            raise WorkbenchError("git", 504, "timed out")
        if why or proc.returncode and name and ended and _NO_TERMINAL.search(text):
            log.info("Git actions: the %s hook stopped a push (%s)", name, why or "hook_asks")
            raise _hook_error(why or "hook_asks", name)
        if proc.returncode:
            log.info("Git actions: git %s exited with %s", args[2 if args[0] == "-c" else 0], proc.returncode)
            raise WorkbenchError("git", 502, text.strip()[-600:])
        return bytes(out).decode("utf-8", "replace")


def _network(folder: Path, args: list[str], stop: Stop | None = None, limit: float | None = None) -> str:
    """As the owner's own push: with his login and his hooks."""
    env = login_env()
    env["GIT_NO_LAZY_FETCH"] = "0"               # a partial clone gets what a pull needs; `check()` came first
    hooks = _global_hooks()
    if hooks:
        args = ["-c", f"core.hooksPath={hooks}", *args]
    try:
        return _live(folder, args, env, stop or Stop(), limit or NETWORK_TIMEOUT)
    except WorkbenchError as exc:
        if exc.key != "git":
            raise
        raise refused(exc) from exc


def refused_files(paths: Iterable[str]) -> list[str]:
    return [p for p in paths if workbench.secret(p)]


def every_file(folder: Path) -> list[str]:
    """All that is not committed, for a folder with more changes than the page lists."""
    base = "HEAD" if _exists(folder, "HEAD") else workbench.EMPTY_TREE
    with workbench.apart(folder) as env:
        out = git(folder, ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", workbench.SUBMODULES, "--name-only", "-z", base, "--"], env=env)
    out += git(folder, ["ls-files", "--others", "--exclude-standard", "-z"])
    return [p for p in dict.fromkeys(out.split("\0")) if p and not workbench.secret(p)]


def commit(folder: Path, paths: list[str], message: str) -> dict[str, str]:
    """Commit these files as they are now, and nothing else that was staged."""
    if not paths:
        raise WorkbenchError("no_files")
    for path in paths:
        workbench.clean(path)
    if refused_files(paths):
        raise WorkbenchError("secret_files", 403)
    message = message.replace("\0", "").strip()[:MAX_MESSAGE]
    if not message:
        raise WorkbenchError("no_message")
    names = {"data": "\0".join(paths), "env": {"GIT_LITERAL_PATHSPECS": "1"}, "timeout": 120.0}
    from_input = ["--pathspec-from-file=-", "--pathspec-file-nul"]
    write(folder, ["add", "-A", *from_input], **names)
    write(folder, ["commit", "-q", "--only", "--cleanup=whitespace", "-m", message, *from_input], **names)
    return {"commit": git(folder, ["rev-parse", "--short", "HEAD"]).strip(), "subject": message.splitlines()[0]}


def push(folder: Path, stop: Stop | None = None) -> None:
    branch = workbench.branch(folder)
    if not branch:
        raise WorkbenchError("detached", 409)
    if _local_push_hook(folder) == "lfs" and not _global_hooks():
        _network(folder, ["lfs", "push", "origin", branch], stop)      # its hook does not run here
    ref = f"refs/heads/{branch}"
    try:
        _network(folder, ["push", "--no-recurse-submodules", "-u", "origin", f"{ref}:{ref}"], stop)
    except WorkbenchError as exc:
        if exc.key == "moved_on":
            fetch(folder)                          # so the panel shows what GitHub has
        raise


def arrived(folder: Path) -> bool | None:
    """After a push that was stopped: whether GitHub has it all the same. None when it does not answer. What it has
    is noted here too, so the panel counts right."""
    ref = f"refs/heads/{workbench.branch(folder)}"
    try:
        there = _network(folder, ["ls-remote", "origin", ref], limit=15).split("\t")[0].strip()
        if there != workbench.head(folder):
            return False
        workbench.git(folder, ["update-ref", f"refs/remotes/origin/{ref.removeprefix('refs/heads/')}", there])
    except WorkbenchError as exc:
        log.info("Git actions: GitHub did not say whether a stopped push arrived (%s)", exc.key)
        return None
    return True


def fetch(folder: Path, *refs: str, prune: bool = False, stop: Stop | None = None) -> None:
    """Every branch of GitHub's, or only these. With `prune`, the ones that are no longer there leave the list
    too (HX-65)."""
    _network(folder, ["fetch", "-q", "--no-tags", "--no-recurse-submodules", *(["--prune"] if prune else []), "origin",
                      *(refs or ("+refs/heads/*:refs/remotes/origin/*",))], stop)


def pull(folder: Path, stop: Stop | None = None) -> None:
    """Only forward: it never makes a merge commit nor moves a commit of his."""
    branch = workbench.branch(folder)
    if not branch:
        raise WorkbenchError("detached", 409)
    fetch(folder, stop=stop)
    forward(folder, branch)


def forward(folder: Path, branch: str) -> None:
    """To what GitHub had at the last fetch, or not at all. A file git ignores is his too: it is not written over."""
    write(folder, ["merge", "-q", "--ff-only", "--no-overwrite-ignore", f"refs/remotes/origin/{branch}"], timeout=120.0)


def slug(text: str) -> str:
    import unicodedata

    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:48].rstrip("-") or "changes"


def new_branch(folder: Path, subject: str) -> str:
    """A branch for these changes, which come along; the one it leaves stays as it was."""
    name = base = "feature/" + slug(subject)
    n = 1
    while _exists(folder, f"refs/heads/{name}") or _exists(folder, f"refs/remotes/origin/{name}"):
        n += 1
        name = f"{base}-{n}"
    write(folder, ["switch", "-q", "-c", name], timeout=120.0)
    return name


class Actions:
    """One action at a time in each folder; `doing()` says which step it is at."""

    def __init__(self) -> None:
        self._doing: dict[str, str] = {}
        self._stops: dict[str, Stop] = {}
        self._lock = threading.Lock()

    def doing(self, folder: Path) -> str:
        return self._doing.get(str(folder), "")

    def can_stop(self, folder: Path) -> bool:
        return str(folder) in self._stops

    def stop(self, folder: Path, wait: float = 45.0) -> dict[str, Any]:
        """HX-89: stop what is running there, from any page of his. What it had done, once it has ended."""
        with self._lock:
            stop = self._stops.get(str(folder))
        if stop is None:
            raise WorkbenchError("not_running", 409)
        stop.ask()
        stop.over.wait(wait)
        return stop.result

    def _take(self, place: str, step: str) -> None:
        with self._lock:
            if place in self._doing:
                raise WorkbenchError("working", 409)
            self._doing[place] = step

    def _leave(self, place: str) -> None:
        with self._lock:
            self._doing.pop(place, None)

    def alone(self, folder: Path, step: str, fn: Callable[[], Any]) -> Any:
        """HX-65: one write of another module, after the checks the actions here have."""
        self._take(str(folder), step)
        try:
            check(folder)
            if state(folder)["stopped"]:
                raise WorkbenchError("stopped", 409)
            return run_locked(_git_dir(folder, "--git-common-dir").parent, fn)
        except (GitLockError, GitLockTimeout) as exc:
            log.warning("Git actions: %s stopped, git is in use (%s)", step, type(exc).__name__)
            raise WorkbenchError("locked", 409) from exc
        finally:
            self._leave(str(folder))

    def run(self, folder: Path, key: str, action: str, *, paths: list[str], message: str, branch: bool,
            write_message: Callable[[Path, list[str]], str],
            open_pull: Callable[[Path], dict[str, Any]], write_pull: Callable[[Path], None] | None = None) -> dict[str, Any]:
        """The steps in order. What was done before a failure, or before he stopped it (`halted`), stays done and is
        said with it."""
        steps = ACTIONS.get(action)
        if steps is None:
            raise WorkbenchError("path")
        place = str(folder)
        self._take(place, steps[0])
        done: dict[str, Any] = {"done": []}
        stop = self._stops[place] = Stop()

        def step(name: str, fn: Callable[[], Any]) -> Any:
            if "branch" not in done["done"] or name != "commit":     # a new branch and its commit are one thing
                stop.check()
            self._doing[place] = name
            result = fn()
            done["done"].append(name)
            return result

        try:
            check(folder, key, steps != ("commit",))
            if state(folder)["stopped"]:
                raise WorkbenchError("stopped", 409)
            clone = _git_dir(folder, "--git-common-dir").parent

            def locked(fn: Callable[[], Any]) -> Any:
                return run_locked(clone, fn)

            def sent(fn: Callable[[Path, Stop], None]) -> None:
                def go() -> None:
                    stop.check()                 # he may have stopped it while another program had the clone
                    fn(folder, stop)
                locked(go)

            if "commit" in steps:
                if not paths:
                    raise WorkbenchError("no_files")
                if refused_files(paths):
                    raise WorkbenchError("secret_files", 403)
                if not message.strip():
                    self._doing[place] = "message"
                    message = stop.wait(lambda: write_message(folder, paths))
                if branch:
                    done["branch"] = step("branch", lambda: locked(lambda: new_branch(folder, message.splitlines()[0])))
                done.update(step("commit", lambda: locked(lambda: commit(folder, paths, message))))
            if "pull" in steps:
                step("pull", lambda: sent(pull))
            if "push" in steps:
                step("push", lambda: sent(push))
            if "pr" in steps:
                if write_pull is not None:
                    self._doing[place] = "text"
                    stop.wait(lambda: write_pull(folder))
                done.update(step("pr", lambda: open_pull(folder)))
        except (GitLockError, GitLockTimeout) as exc:
            log.warning("Git actions: %s stopped, git is in use (%s)", action, type(exc).__name__)
            done["error"] = WorkbenchError("locked", 409)
        except WorkbenchError as exc:
            log.info("Git actions: %s stopped at %s (%s)", action, self._doing.get(place), exc.key)
            if exc.key == "halted":
                done["halted"] = self._left(folder, steps, done["done"], self._doing.get(place) == "push")
            else:
                done["error"] = exc
        finally:
            stop.result = done
            self._stops.pop(place, None)
            self._leave(place)
            stop.over.set()
        return done

    @staticmethod
    def _left(folder: Path, steps: tuple[str, ...], done: list[str], pushing: bool) -> str:
        """What is true after he stopped it (`wb_git_halt_<it>`): a push that was cut may have arrived all the same."""
        if pushing:
            there = arrived(folder)
            if there is None:
                return "unsure"
            if there:
                done.append("push")
                return "sent" if "pr" in steps else "late"
        if "push" in done:
            return "sent"
        return "commit" if "commit" in done else "push" if "commit" not in steps and "push" in steps else "nothing"
