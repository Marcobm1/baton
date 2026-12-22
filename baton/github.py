"""Find STATUS.md files in a GitHub account's repositories.

Discovery rules (default branch only):
  * a repository with STATUS.md at its root is one project;
  * a repository with projects/<slug>/STATUS.md files contributes one project
    per folder (useful for a "hub" repo holding projects that have no repo
    of their own yet).
Repositories with neither are ignored.
"""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import logging
import re
import json
import time
from dataclasses import dataclass, field
from collections.abc import Callable
from typing import Any, NoReturn, TypeVar
from urllib.parse import quote

import httpx

from . import status as status_mod
from . import pr_patch
from .github_rate import RateGuard, clock_time, is_rate_limited
from .fix_round import log_tail
from .flaky import failed_tests
from .merge_message import without_credits
from .project_detail import sections
from .status_compact import compact
from .config import Settings

API = "https://api.github.com"
_log = logging.getLogger(__name__)
_PR_URL_RE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)/?$")


def parse_pr_url(url: str) -> tuple[str, int] | None:
    """Extract (owner/repo, number) from a GitHub pull request URL, or None."""
    match = _PR_URL_RE.match((url or "").strip())
    if not match:
        return None
    owner, repo, number = match.groups()
    if owner in (".", "..") or repo in (".", ".."):
        return None
    return f"{owner}/{repo}", int(number)


def _classify_checks(check_runs: list[dict[str, Any]], statuses: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Group GitHub check runs and legacy commit statuses into pending, passed and failed."""
    out: dict[str, list[str]] = {"pending": [], "passed": [], "failed": []}
    for run in check_runs:
        name = run.get("name") or "check"
        if run.get("status") != "completed":
            out["pending"].append(name)
        elif run.get("conclusion") == "success":
            out["passed"].append(name)
        elif run.get("conclusion") not in ("skipped", "neutral"):
            out["failed"].append(name)
    for st in statuses:
        state = {"pending": "pending", "success": "passed"}.get(st.get("state"), "failed")
        out[state].append(st.get("context") or "status")
    return out


def _failed_links(check_runs: list[dict[str, Any]], statuses: list[dict[str, Any]]) -> list[dict[str, str]]:
    """TL-22: each failed check with the page that explains it, in `_classify_checks` order.

    A check run's `html_url` is its job on GitHub; a commit status's `target_url` is
    whatever its sender gave. Only https addresses become links ("" otherwise)."""
    def safe(url: Any) -> str:
        return url if isinstance(url, str) and url.startswith("https://") else ""

    out = [{"name": run.get("name") or "check", "url": safe(run.get("html_url") or run.get("details_url"))}
           for run in check_runs
           if run.get("status") == "completed"
           and run.get("conclusion") not in ("success", "skipped", "neutral")]
    out += [{"name": st.get("context") or "status", "url": safe(st.get("target_url"))}
            for st in statuses if st.get("state") not in ("pending", "success")]
    return out

# One page includes the rollup of both check runs and legacy commit statuses.
_OPEN_PULLS = """
query($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: OPEN, first: 100, after: $after, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes { number title headRefName isCrossRepository commits(last: 1) { nodes { commit { statusCheckRollup { state } } } } }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""


@dataclass
class Project:
    id: str
    repo: str
    path: str
    branch: str
    private: bool
    html_url: str
    pushed_at: dt.datetime | None
    status: status_mod.Status
    blocked_by: list[str] = field(default_factory=list)

    @property
    def status_sha(self) -> str:
        data = self.status.source.encode("utf-8")
        return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()

    @property
    def blocked(self) -> bool:
        return bool(self.blocked_by)

    @property
    def stale(self) -> bool:
        """True when the repo changed after STATUS.md's 'updated' day."""
        if not self.pushed_at or not self.status.updated:
            return False
        return (self.pushed_at.date() - self.status.updated).days >= STALE_DAYS[0]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "repo": self.repo,
            "path": self.path,
            "branch": self.branch,
            "private": self.private,
            "url": self.html_url,
            "pushed_at": self.pushed_at.isoformat() if self.pushed_at else None,
            "stale": self.stale,
            "blocked_by": self.blocked_by,
            **self.status.to_dict(),
        }


STALE_DAYS = [1]  # set from Settings at load time


def _keys(p: Project) -> set[str]:
    """Names a dependency can use to point at this project."""
    keys = {p.status.name, p.id, p.repo, p.repo.split("/")[-1]}
    if "/" in p.path:
        keys.add(p.path.rsplit("/", 2)[-2])  # folder: projects/<folder>/STATUS.md
    return {k.strip().casefold() for k in keys if k}


def resolve_dependencies(projects: list[Project]) -> None:
    """Fill each project's blocked_by: dependencies that are missing or not done."""
    lookup: dict[str, Project] = {}
    for p in projects:
        for key in _keys(p):
            lookup.setdefault(key, p)
    for p in projects:
        blocked = []
        for dep in p.status.depends_on:
            target = lookup.get(dep.casefold())
            if target is None or target is p:
                blocked.append(dep)
            elif target.status.status != "done":
                blocked.append(target.status.name)
        p.blocked_by = blocked


def _parse_time(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


class GitHubError(RuntimeError):
    def __init__(self, message: str = "", status: int | None = None, retry_at: float = 0.0):
        super().__init__(message)
        self.status = status        # the HTTP status GitHub answered, when known
        self.retry_at = retry_at    # TL-05: a rate limit's end (epoch seconds), when GitHub gave one


# TL-05: a poll of GitHub (the checks of a pull request) survives a blip: a 502, a
# timeout or a rate limit. Failed reads in a row pause poll, 2x and 4x poll (15, 30,
# 60 s), at least until a rate limit's end; the BLIP_LIMIT-th failure in a row raises.
BLIP_LIMIT = 5
BLIP_MAX_PAUSE = 15 * 60
BLIP_ERRORS: tuple[type[Exception], ...] = (GitHubError, httpx.HTTPError, ValueError, KeyError)
_T = TypeVar("_T")


def through_blips(read: Callable[[], _T], wait: Callable[[float], object], poll: float, *,
                  note: Callable[[str], object] | None = None, rate: RateGuard | None = None,
                  ) -> tuple[_T, float]:
    """`read()`'s answer, retried through blips. Returns (answer, seconds paused by `rate`).

    `rate` (a background read's guard) holds the read while GitHub is paused or nearly
    out of requests; that time is returned so a caller's own timeout can leave it out.
    """
    failures, paused = 0, 0.0
    while True:
        until = rate.paused_until(background=True) if rate is not None else 0.0
        if until:
            if note is not None and not paused:
                note(f"GitHub paused until {clock_time(until)} (rate limit); waiting")
            pause = min(max(until - rate.now(), 0.0), max(poll * 4, 0.01))
            wait(pause)
            paused += pause or 0.01     # a clock that does not move still ends the wait
            if paused > BLIP_MAX_PAUSE * 4:
                raise GitHubError(f"GitHub stayed paused for {int(paused // 60)} minutes")
            continue
        try:
            return read(), paused
        except BLIP_ERRORS as exc:
            failures += 1
            if failures >= BLIP_LIMIT:
                raise
            pause = poll * 2 ** min(failures - 1, 2)
            retry_at = getattr(exc, "retry_at", 0.0) or 0.0
            if retry_at:
                pause = max(pause, min(retry_at - time.time(), BLIP_MAX_PAUSE))
            if note is not None:
                detail = str(exc)[:160] or exc.__class__.__name__
                note(f"GitHub did not answer ({detail}); trying again in {pause:g} s "
                     f"({failures} of {BLIP_LIMIT - 1})")
            wait(pause)


class Hub:
    def __init__(self, settings: Settings):
        self.settings = settings
        STALE_DAYS[0] = max(1, settings.stale_days)
        self._cache: tuple[float, list[Project], list[str]] | None = None
        self._repo_meta: dict[str, tuple[str, str, list[Project]]] = {}
        self._lock = asyncio.Lock()
        self._pulls: dict[str, tuple[float, list[dict]]] = {}
        # TL-05: GitHub's rate-limit headers, read from every answer.
        self.rate = RateGuard()
        self._pull_locks: dict[str, asyncio.Lock] = {}
        # GN-84: changed files per (repo, PR, head SHA). A commit's diff never changes,
        # so a few recent ones are kept to open each file's patch without asking again.
        self._pr_files: dict[tuple[str, int, str], list[dict[str, Any]]] = {}

    async def open_pulls(self, repo: str) -> list[dict]:
        if not self.settings.github_token:
            return []
        async with self._pull_locks.setdefault(repo, asyncio.Lock()):
            cached = self._pulls.get(repo)
            if cached and time.monotonic() - cached[0] < self.settings.cache_seconds:
                return cached[1]
            # TL-05: while GitHub is paused, the last good list stands; nobody asks again.
            if self.rate.paused_until():
                return cached[1] if cached else []
            owner, name = repo.split("/", 1)
            variables = {"owner": owner, "name": name, "after": None}
            pulls = []
            try:
                async with self._client() as client:
                    while True:
                        response = await client.post("/graphql", json={"query": _OPEN_PULLS, "variables": variables})
                        self.rate.note(response.status_code, response.headers)
                        response.raise_for_status()
                        payload = response.json()
                        if payload.get("errors"):
                            raise GitHubError("Pull request information unavailable")
                        page = payload["data"]["repository"]["pullRequests"]
                        for pr in page["nodes"]:
                            commits = pr["commits"]["nodes"]
                            rollup = commits[-1]["commit"]["statusCheckRollup"] if commits else None
                            state = (rollup or {}).get("state")
                            checks = {"SUCCESS": "passed", "FAILURE": "failed", "ERROR": "failed",
                                      "PENDING": "pending", "EXPECTED": "pending"}.get(state, "none")
                            # GN-162: the head branch, and whether it lives in a fork (never started from).
                            pulls.append({"number": pr["number"], "title": pr["title"], "checks": checks,
                                          "head": pr.get("headRefName") or "",
                                          "fork": bool(pr.get("isCrossRepository"))})
                        if not page["pageInfo"]["hasNextPage"]:
                            break
                        variables["after"] = page["pageInfo"]["endCursor"]
            except httpx.HTTPStatusError as exc:
                # Cache permanent permission/not-found errors to avoid hammering GitHub,
                # but never cache transient 5xx / rate-limit failures for 5 minutes:
                # those serve the last good list (TL-05; a rate-limited answer is a 403 too).
                res = exc.response
                if res.status_code in (401, 403, 404) and not is_rate_limited(
                        res.status_code, res.headers, res.text):
                    self._pulls[repo] = (time.monotonic(), [])
                    return []
                return cached[1] if cached else []
            except (httpx.HTTPError, GitHubError, ValueError, KeyError, TypeError):
                return cached[1] if cached else []
            self._pulls[repo] = (time.monotonic(), pulls)
            return pulls

    def invalidate_pulls(self, repo: str) -> None:
        """Forget cached open pull requests for `repo` (e.g. after seeing one merged or closed)."""
        self._pulls.pop(repo, None)

    async def pull_state(self, repo: str, number: int) -> dict[str, Any] | None:
        """Read a pull request's live state on demand when a task page opens (GN-85).

        Returns None when no GitHub token is configured. Otherwise returns a dict with:
        number, state ("open" | "merged" | "closed" | "error"), draft, conflicts
        ("" | "none" | "conflicting" | "unknown"), checks_state
        ("" | "passed" | "failed" | "pending" | "none" | "unavailable"),
        checks ({"passed", "failed", "pending"}), and error. An open PR with
        a head commit also carries head_sha: the commit the patch view shows (GN-84),
        and merge_state: GitHub's raw `mergeable_state` (GN-160). Every open PR also
        carries title, head_ref (its head branch) and fork (GN-162).
        """
        if not self.settings.github_token:
            return None
        empty_checks = {"passed": [], "failed": [], "pending": []}
        try:
            async with self._client() as client:
                response = await client.get(f"/repos/{repo}/pulls/{number}")
                self.rate.note(response.status_code, response.headers)
                if response.status_code != 200:
                    _log.warning("Could not read PR %s#%s: HTTP %s", repo, number, response.status_code)
                    return {
                        "number": number, "state": "error", "draft": False,
                        "conflicts": "", "checks_state": "", "checks": empty_checks,
                        "error": f"HTTP {response.status_code}",
                    }
                pr = response.json()
                merged = bool(pr.get("merged") or pr.get("merged_at"))
                raw_state = (pr.get("state") or "").lower()
                if merged:
                    state = "merged"
                elif raw_state == "closed":
                    state = "closed"
                else:
                    state = "open"
                if state != "open":
                    return {
                        "number": number, "state": state, "draft": False,
                        "conflicts": "", "checks_state": "", "checks": empty_checks,
                        "error": "",
                    }
                draft = bool(pr.get("draft"))
                # GN-162: the head branch and whether it is in another repository (a fork,
                # or one GitHub no longer knows: `head.repo` is null once the fork is gone).
                head = pr.get("head") or {}
                head_repo = ((head.get("repo") or {}).get("full_name") or "").casefold()
                about = {"title": pr.get("title") or "", "head_ref": head.get("ref") or "",
                         "fork": head_repo != repo.casefold()}
                mergeable = pr.get("mergeable")
                mergeable_state = (pr.get("mergeable_state") or "").lower()
                if mergeable is False or mergeable_state == "dirty":
                    conflicts = "conflicting"
                elif mergeable is True or mergeable_state in ("clean", "unstable", "blocked", "behind", "has_hooks"):
                    conflicts = "none"
                else:
                    conflicts = "unknown"

                head_sha = (pr.get("head") or {}).get("sha") or ""
                if not head_sha:
                    return {
                        "number": number, "state": "open", "draft": draft,
                        "conflicts": conflicts, "checks_state": "unavailable",
                        "checks": empty_checks, "error": "", **about,
                    }
                runs_res, status_res = await asyncio.gather(
                    client.get(f"/repos/{repo}/commits/{head_sha}/check-runs", params={"per_page": 100}),
                    client.get(f"/repos/{repo}/commits/{head_sha}/status"),
                    return_exceptions=True,
                )
                runs_ok = False
                check_runs: list[dict[str, Any]] = []
                if isinstance(runs_res, httpx.Response) and runs_res.status_code == 200:
                    try:
                        check_runs = runs_res.json().get("check_runs", [])
                        runs_ok = True
                    except (ValueError, AttributeError) as exc:
                        _log.warning("Could not parse check runs for %s#%s: %s", repo, number, exc.__class__.__name__)
                else:
                    detail = f"HTTP {runs_res.status_code}" if isinstance(runs_res, httpx.Response) else runs_res.__class__.__name__
                    _log.warning("Could not read check runs for %s#%s: %s", repo, number, detail)

                statuses: list[dict[str, Any]] = []
                if isinstance(status_res, httpx.Response) and status_res.status_code == 200:
                    try:
                        statuses = status_res.json().get("statuses", [])
                    except (ValueError, AttributeError) as exc:
                        _log.warning("Could not parse commit statuses for %s#%s: %s", repo, number, exc.__class__.__name__)
                elif isinstance(status_res, Exception):
                    _log.warning("Could not read commit statuses for %s#%s: %s", repo, number, status_res.__class__.__name__)
                elif isinstance(status_res, httpx.Response) and status_res.status_code != 404:
                    _log.warning("Could not read commit statuses for %s#%s: HTTP %s", repo, number, status_res.status_code)

                checks = _classify_checks(check_runs, statuses)
                if not runs_ok and not statuses:
                    checks_state = "unavailable"
                elif checks["failed"]:
                    checks_state = "failed"
                elif checks["pending"]:
                    checks_state = "pending"
                elif checks["passed"]:
                    checks_state = "passed"
                else:
                    checks_state = "none"
                return {
                    "number": number, "state": "open", "draft": draft,
                    "conflicts": conflicts, "checks_state": checks_state,
                    "checks": checks, "error": "", "head_sha": head_sha,
                    "failed_links": _failed_links(check_runs, statuses),
                    # GN-160: GitHub's own word ("clean", "blocked" when a review or
                    # another protection rule still stands, "behind"...).
                    "merge_state": mergeable_state, **about,
                }
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            _log.warning("Could not read PR %s#%s: %s", repo, number, exc.__class__.__name__)
            return {
                "number": number, "state": "error", "draft": False,
                "conflicts": "", "checks_state": "", "checks": empty_checks,
                "error": exc.__class__.__name__,
            }

    async def pull_files(self, repo: str, number: int, sha: str = "") -> dict[str, Any]:
        """The PR's changed files with their patches at one commit (GN-84), read on demand.

        `sha` is the head commit the page showed; empty means the PR's current head.
        Returns {"sha", "head_sha" (current head, to notice a new push), "files"
        (see pr_patch.trim_files), "capped" (GitHub's 300-file limit reached),
        "error" ("" or a short reason)}. Asks GitHub for the PR (one call), then
        for `base...sha` through the compare API unless that commit is cached.
        """
        out: dict[str, Any] = {"sha": sha, "head_sha": "", "files": [], "capped": False, "error": ""}
        if not self.settings.github_token:
            out["error"] = "no token"
            return out
        try:
            async with self._client() as client:
                response = await client.get(f"/repos/{repo}/pulls/{number}")
                self.rate.note(response.status_code, response.headers)
                if response.status_code != 200:
                    _log.warning("Could not read PR %s#%s for its files: HTTP %s", repo, number, response.status_code)
                    out["error"] = f"HTTP {response.status_code}"
                    return out
                pr = response.json()
                head = (pr.get("head") or {}).get("sha") or ""
                base = (pr.get("base") or {}).get("sha") or ""
                out["head_sha"] = head
                shown = sha if pr_patch.valid_sha(sha) else head
                out["sha"] = shown
                if not pr_patch.valid_sha(shown) or not base:
                    out["error"] = "no head commit"
                    return out
                key = (repo.casefold(), number, shown)
                cached = self._pr_files.get(key)
                if cached is None:
                    # Three dots: the diff from the merge base, which is what the PR shows.
                    compare = await client.get(f"/repos/{repo}/compare/{base}...{shown}")
                    if compare.status_code != 200:
                        _log.warning("Could not compare %s#%s at %s: HTTP %s", repo, number, shown[:7], compare.status_code)
                        out["error"] = f"HTTP {compare.status_code}"
                        return out
                    raw = compare.json().get("files") or []
                    cached = pr_patch.trim_files(raw)
                    self._remember_files(key, cached)
                out["files"] = cached
                out["capped"] = len(cached) >= pr_patch.GITHUB_FILE_LIMIT
                return out
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            _log.warning("Could not read files of PR %s#%s: %s", repo, number, exc.__class__.__name__)
            out["error"] = exc.__class__.__name__
            return out

    def cached_pull_file(self, repo: str, number: int, sha: str, path: str) -> dict[str, Any] | None:
        """One file of a commit already listed by pull_files, or None when not cached."""
        files = self._pr_files.get((repo.casefold(), number, sha))
        if files is None:
            return None
        return next((f for f in files if f["path"] == path), None)

    def _remember_files(self, key: tuple[str, int, str], files: list[dict[str, Any]]) -> None:
        self._pr_files.pop(key, None)
        self._pr_files[key] = files
        while len(self._pr_files) > 4:              # oldest first: dicts keep insertion order
            self._pr_files.pop(next(iter(self._pr_files)))

    def _client(self) -> httpx.AsyncClient:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "baton-project-hub",
        }
        if self.settings.github_token:
            headers["Authorization"] = f"Bearer {self.settings.github_token}"
        return httpx.AsyncClient(base_url=API, headers=headers, timeout=20)

    async def _get(self, client: httpx.AsyncClient, url: str, **kw) -> httpx.Response:
        r = await client.get(url, **kw)
        until = self.rate.note(r.status_code, r.headers, r.text if r.status_code in (403, 429) else "")
        if r.is_server_error:
            r.raise_for_status()
        if until or (r.status_code == 401 and "rate limit" in r.text.lower()):
            hint = "" if self.settings.github_token else "; add a token or wait"
            raise GitHubError(f"GitHub paused until {clock_time(until or time.time() + 60)} "
                              f"(rate limit{hint}).", r.status_code, until)
        if r.status_code == 401:
            raise GitHubError("GitHub rejected the token (401). Check GITHUB_TOKEN.")
        return r

    async def _list_repos(self, client: httpx.AsyncClient) -> list[dict[str, Any]]:
        s = self.settings
        if s.repos:
            sem = asyncio.Semaphore(8)

            async def _one(full: str) -> dict[str, Any] | None:
                async with sem:
                    r = await self._get(client, f"/repos/{full}")
                    return r.json() if r.status_code == 200 else None

            fetched = await asyncio.gather(*(_one(full) for full in s.repos))
            return [item for item in fetched if item is not None]

        owner = s.owner
        me = ""
        if s.github_token:
            r = await self._get(client, "/user")
            if r.status_code == 200:
                me = r.json().get("login", "")
        owner = owner or me
        if not owner:
            raise GitHubError("Set BATON_OWNER (your GitHub user) or a GITHUB_TOKEN.")

        if me and me.lower() == owner.lower():
            url, params = "/user/repos", {"affiliation": "owner", "per_page": 100}
        else:
            url, params = f"/users/{owner}/repos", {"per_page": 100, "type": "owner"}
        repos: list[dict[str, Any]] = []
        page = 1
        while True:
            r = await self._get(client, url, params={**params, "page": page})
            if r.status_code != 200:
                raise GitHubError(f"Could not list repositories ({r.status_code}).")
            batch = r.json()
            repos.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return repos

    async def _raw(self, client: httpx.AsyncClient, repo: str, path: str, ref: str) -> str | None:
        r = await self._get(
            client,
            f"/repos/{repo}/contents/{path}",
            params={"ref": ref},
            headers={"Accept": "application/vnd.github.raw"},
        )
        return r.text if r.status_code == 200 else None

    async def _projects_in(self, client: httpx.AsyncClient, repo: dict[str, Any]) -> list[Project]:
        full, branch = repo["full_name"], repo.get("default_branch") or "main"
        r = await self._get(client, f"/repos/{full}/contents/", params={"ref": branch})
        if r.status_code != 200:
            return []
        root = {item["name"]: item["type"] for item in r.json()}
        found: list[tuple[str, str]] = []  # (id, path)
        if root.get("STATUS.md") == "file":
            found.append((full, "STATUS.md"))
        if root.get("projects") == "dir":
            r2 = await self._get(client, f"/repos/{full}/contents/projects", params={"ref": branch})
            if r2.status_code == 200:
                for item in r2.json():
                    if item["type"] == "dir":
                        found.append((f"{full}/{item['name']}", f"projects/{item['name']}/STATUS.md"))

        async def _load_one(pid: str, path: str) -> Project | None:
            text = await self._raw(client, full, path, branch)
            if text is None:
                return None
            archive = ""
            if status_mod.uses_archive(text):
                archive = await self._raw(client, full, status_mod.archive_path(path), branch) or ""
            fallback = repo["name"] if path == "STATUS.md" else path.split("/")[1]
            folder = path.rsplit("/", 1)[0] if "/" in path else ""
            html = repo["html_url"] + (f"/tree/{branch}/{folder}" if folder else "")
            return Project(
                id=pid,
                repo=full,
                path=path,
                branch=branch,
                private=bool(repo.get("private")),
                html_url=html,
                pushed_at=_parse_time(repo.get("pushed_at")),
                status=status_mod.parse(
                    text, fallback_name=fallback, owner_tag=self.settings.owner_tag, archive=archive
                ),
            )

        if len(found) <= 1:
            loaded = [await _load_one(pid, path) for pid, path in found]
        else:
            loaded = list(await asyncio.gather(*(_load_one(pid, path) for pid, path in found)))
        return [p for p in loaded if p is not None]

    @staticmethod
    def _stamp_frontmatter(head: str, today: str, by: str = "human") -> str:
        eol = "\r\n" if "\r\n" in head else "\n"
        if re.search(r"(?m)^updated:", head):
            head = re.sub(r"(?m)^updated:[^\r\n]*", lambda _: f"updated: {today}", head, count=1)
        else:
            idx = head.rfind(f"{eol}---")
            if idx != -1:
                head = head[:idx] + f"{eol}updated: {today}" + head[idx:]
        if re.search(r"(?m)^updated_by:", head):
            head = re.sub(r"(?m)^updated_by:[^\r\n]*", lambda _: f"updated_by: {by}", head, count=1)
        else:
            head = re.sub(r"(?m)^(updated:[^\r\n]*)", lambda m: f"{m.group(1)}{eol}updated_by: {by}", head, count=1)
        return head

    @staticmethod
    def _tick_line(raw_line: str, today: str) -> str:
        # Preserve canonical `- [x] [ID] YYYY-MM-DD ...` ordering when a task ID is present.
        id_line = re.sub(
            r"\[ \]\s+(\[[A-Z][A-Z0-9]{0,3}-\d{1,4}\])\s*",
            lambda m: f"[x] {m.group(1)} {today} ",
            raw_line,
            count=1,
        )
        if id_line != raw_line:
            return id_line
        return re.sub(r"\[ \]\s*", f"[x] {today} ", raw_line, count=1)

    async def complete_owner_action(self, project: Project, line: int, sha: str) -> None:
        status = project.status
        if sha != project.status_sha or not any(item.line == line for item in status.sections.owner_actions):
            raise ValueError("This action changed. Reload the project.")
        lines = status.body.splitlines(keepends=True)
        today = dt.date.today().isoformat()
        lines[line] = self._tick_line(lines[line], today)
        head = self._stamp_frontmatter(status.source.removesuffix(status.body), today, "human")
        await self._write_status(project, head + "".join(lines), sha, "Complete owner action in STATUS.md")

    async def complete_item(self, project: Project, line: int, sha: str, *, evidence: str = "") -> None:
        """Tick an agent task in the Next list (already done, or no longer needed).

        Like an agent finishing it: the title gets today's date, `next` moves to
        the next unchecked task an agent can do, and `updated`/`updated_by` are
        refreshed so the web commit does not trigger a stale warning."""
        status = project.status
        items = [item for item in status.sections.upcoming if item.line == line]
        if sha != project.status_sha or not items:
            raise ValueError("This task changed. Reload the project.")
        source = self._ticked(status, line, dt.date.today().isoformat(), "human")
        message = f"Mark done in STATUS.md: {items[0].title[:60]}"
        if evidence:
            message += f"\n\nCross-project review: {evidence}"
        await self._write_status(project, source, sha, message)

    @classmethod
    def _ticked(cls, status: status_mod.Status, line: int, today: str, by: str, link: str = "") -> str:
        """STATUS.md with the Next task on body line `line` ticked, as "Mark done" does it:
        today's date after its ID, `next` moved to the next agent task, `updated`/`updated_by`
        stamped. `link` (a Markdown link) goes at the end of the title, before `(after: ...)`."""
        lines = status.body.splitlines(keepends=True)
        ticked = cls._tick_line(lines[line], today)
        if link:
            text = ticked.rstrip("\r\n")
            after = re.search(r"\s*\(after:[^)]*\)\s*$", text, re.I)
            at = after.start() if after else len(text.rstrip())
            ticked = f"{text[:at]} ({link}){text[at:]}{ticked[len(text):]}"
        lines[line] = ticked
        body = "".join(lines)
        remaining = [item.title for item in sections(body, owner_tag=status.owner_tag).upcoming]
        nxt = remaining[0] if remaining else ""
        if nxt and (": " in nxt or nxt[0] in "\"'[{&*!|>%@`#"):
            nxt = json.dumps(nxt, ensure_ascii=False)        # keep the YAML valid
        head = status.source.removesuffix(status.body)
        head = re.sub(r"(?m)^next:[^\r\n]*", lambda _: f"next: {nxt}".rstrip(), head, count=1)
        return cls._stamp_frontmatter(head, today, by) + body

    async def save_task_map(self, project: Project, source: str, sha: str, message: str) -> str:
        """Commit an updated STATUS.md produced by the interactive task map.

        Uses optimistic blob-SHA concurrency and updates the cached Project in
        place on success so consecutive map edits stay responsive without
        re-fetching every repository in the hub.
        """
        if sha != project.status_sha:
            self._cache = None
            raise ValueError("STATUS.md changed. Reload the project.")
        await self._write_status(project, source, sha, message, keep_cache=True)
        project.status = status_mod.parse(
            source, fallback_name=project.status.name, owner_tag=self.settings.owner_tag,
            archive=project.status.archive,
        )
        return project.status_sha

    async def _write_status(
        self, project: Project, source: str, sha: str, message: str, *, keep_cache: bool = False
    ) -> None:
        payload = {"branch": project.branch, "sha": sha, "message": message,
                   "content": base64.b64encode(source.encode("utf-8")).decode("ascii")}
        async with self._client() as client:
            response = await client.put(f"/repos/{project.repo}/contents/{project.path}", json=payload)
        if response.status_code == 409:
            self._cache = None
            raise ValueError("STATUS.md changed. Reload the project.")
        if response.status_code != 200:
            raise GitHubError(f"GitHub could not update STATUS.md ({response.status_code}). "
                              "Check Contents: write permission and branch protection.")
        if not keep_cache:
            self._cache = None

    async def create_issue(self, repo: str, title: str, body: str) -> dict[str, Any]:
        """Open an issue (needs a token with Issues: write on that repo)."""
        if not self.settings.github_token:
            raise GitHubError("Creating tasks needs a GitHub token with Issues: write.")
        async with self._client() as client:
            r = await client.post(f"/repos/{repo}/issues", json={"title": title, "body": body})
        if r.status_code != 201:
            raise GitHubError(f"GitHub did not create the issue ({r.status_code}).")
        data = r.json()
        return {"number": data["number"], "url": data["html_url"]}

    async def agent_comments(self, repo: str, issue: int) -> list[str]:
        async with self._client() as client:
            response = await self._get(client, f"/repos/{repo}/issues/{issue}/comments",
                                       params={"sort": "created", "direction": "desc", "per_page": 100})
            if response.status_code != 200:
                raise GitHubError("Could not read the task's comments.")
            return [c["body"] for c in response.json()
                    if c["user"]["login"] in ("claude[bot]", "github-actions[bot]")]

    # ------------------------------------------- pull requests (task thread)
    # These are synchronous: they run in a local task's own thread.
    def _sync_headers(self) -> dict[str, str]:
        if not self.settings.github_token:
            raise GitHubError("This needs a GitHub token.")
        return {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "baton-project-hub",
            "Authorization": f"Bearer {self.settings.github_token}",
        }

    def pr_merged(self, repo: str, number: int) -> bool:
        response = httpx.get(f"{API}/repos/{repo}/pulls/{number}/merge", headers=self._sync_headers(), timeout=10)
        return response.status_code == 204

    def pr_open(self, repo: str, number: int) -> bool:
        response = httpx.get(f"{API}/repos/{repo}/pulls/{number}", headers=self._sync_headers(), timeout=10)
        response.raise_for_status()
        return response.json().get("state") == "open"

    def pr_settle_state(self, repo: str, number: int) -> str:
        """GN-229: "open", "merged" or "closed" (closed without merging), in one read.

        A background read: it waits while GitHub is paused or nearly out of requests
        (TL-05). Raises GitHubError with the status; `retry_at` is set for a rate limit."""
        if until := self.rate.paused_until(background=True):
            raise GitHubError(f"GitHub paused until {clock_time(until)}.", 429, until)
        r = httpx.get(f"{API}/repos/{repo}/pulls/{number}", headers=self._sync_headers(), timeout=10)
        until = self.rate.note(r.status_code, r.headers, r.text if r.status_code in (403, 429) else "")
        if r.status_code != 200:
            what = f"paused until {clock_time(until)}" if until else str(r.status_code)
            raise GitHubError(f"Could not read pull request {repo}#{number} ({what}).", r.status_code, until)
        pr = r.json()
        if not isinstance(pr, dict):
            raise GitHubError(f"GitHub answered something unexpected for {repo}#{number}.")
        if pr.get("merged") or pr.get("merged_at"):
            return "merged"
        return "closed" if (pr.get("state") or "").lower() == "closed" else "open"

    def map_source(self, pid: str) -> str:
        """Read the current checklist from the project repository's default branch."""
        owner, repo, *project = pid.split("/")
        path = f"projects/{project[0]}/STATUS.md" if project else "STATUS.md"
        headers = {**self._sync_headers(), "Accept": "application/vnd.github.raw"}
        response = httpx.get(f"{API}/repos/{owner}/{repo}/contents/{path}", headers=headers, timeout=10)
        response.raise_for_status()
        return response.text

    def _sync_client(self) -> httpx.Client:
        return httpx.Client(base_url=API, headers=self._sync_headers(), timeout=30)

    def tick_map_task(self, pid: str, task_id: str, pr_url: str, note: str = "") -> bool:
        """Tick map task `task_id` in project `pid`'s STATUS.md and archive it, in one commit (GN-80).

        For a task whose pull request `pr_url` merged in another repository, where its agent could
        not tick it. Like "Mark done" (`_ticked`) with a link to the PR after the title, then
        `status compact` moves it to docs/tasks-done.md. Reads and writes one commit of the default
        branch through Git's own objects, so STATUS.md and its archives change together; if the
        branch moves in between, it starts again once. False when the task is no longer unchecked
        there. Raises GitHubError (or httpx errors) saying why it could not."""
        owner, repo, *project = pid.split("/")
        full, path = f"{owner}/{repo}", (f"projects/{project[0]}/STATUS.md" if project else "STATUS.md")
        match = re.match(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)$", pr_url)
        archive_names = (status_mod.TASKS_ARCHIVE, status_mod.DECISIONS_ARCHIVE, status_mod.HISTORY_ARCHIVE)

        def fail(response: httpx.Response, what: str) -> NoReturn:
            try:
                why = str(response.json().get("message", ""))[:200]
            except ValueError:
                why = ""
            raise GitHubError(f"GitHub could not {what} in {full} ({response.status_code}"
                              f"{': ' + why if why else ''}).")

        def need(response: httpx.Response, ok: int, what: str) -> dict:
            if response.status_code != ok:
                fail(response, what)
            return response.json()

        with self._sync_client() as client:
            branch = need(client.get(f"/repos/{full}"), 200, "read the repository")["default_branch"]
            link = ""
            if match and match.group(1).casefold() != full.casefold():
                # As in the cross-project review (GN-69): a different repository may have a
                # different audience, so a private one (or one we cannot see) is not linked.
                source = client.get(f"/repos/{match.group(1)}")
                if source.status_code == 200 and source.json().get("private") is False:
                    link = f"[{match.group(1)}#{match.group(2)}]({pr_url})"
                    note = f"{note}\n\nMerged in {pr_url}".strip()
            ref = f"heads/{quote(branch, safe='/')}"
            for _ in range(2):
                head = need(client.get(f"/repos/{full}/git/ref/{ref}"), 200, "read the branch")["object"]["sha"]
                tree = need(client.get(f"/repos/{full}/git/commits/{head}"), 200, "read the commit")["tree"]["sha"]
                texts = {}
                for name in (path, *(status_mod.archive_path(path, a) for a in archive_names)):
                    r = client.get(f"/repos/{full}/contents/{quote(name)}", params={"ref": head},
                                   headers={"Accept": "application/vnd.github.raw"})
                    if r.status_code == 404 and name != path:
                        texts[name] = ""          # no archive yet: compact creates it
                        continue
                    if r.status_code != 200:
                        fail(r, f"read {name}")
                    texts[name] = r.text
                status = status_mod.parse(texts[path], owner_tag=self.settings.owner_tag)
                item = next((i for i in status.sections.upcoming if i.task_id == task_id), None)
                if item is None:
                    return False
                today = dt.date.today().isoformat()
                source = self._ticked(status, item.line, today, "baton", link)
                archives = {a: texts[status_mod.archive_path(path, a)] for a in archive_names}
                done = compact(source, archives, today=today)
                files = {path: done.status, **{status_mod.archive_path(path, a): text
                                               for a, text in done.files.items()}}
                message = f"Mark done in STATUS.md: [{task_id}] {item.title[:60]}" + (f"\n\n{note}" if note else "")
                blobs = [{"path": p, "mode": "100644", "type": "blob", "content": text} for p, text in files.items()]
                new_tree = need(client.post(f"/repos/{full}/git/trees", json={"base_tree": tree, "tree": blobs}),
                                201, "save STATUS.md")["sha"]
                commit = need(client.post(f"/repos/{full}/git/commits",
                                          json={"message": message, "tree": new_tree, "parents": [head]}),
                              201, "save STATUS.md")["sha"]
                moved = client.patch(f"/repos/{full}/git/refs/{ref}", json={"sha": commit, "force": False})
                if moved.status_code == 200:
                    self._cache = None
                    return True
                if moved.status_code != 422:      # 422: the branch moved meanwhile (or is protected)
                    break
        fail(moved, f"update {branch} (check Contents: write and branch protection)")

    def map_archive(self, pid: str) -> str:
        """Read the finished-task archive next to the project's STATUS.md ("" if missing)."""
        owner, repo, *project = pid.split("/")
        path = status_mod.archive_path(f"projects/{project[0]}/STATUS.md" if project else "STATUS.md")
        headers = {**self._sync_headers(), "Accept": "application/vnd.github.raw"}
        response = httpx.get(f"{API}/repos/{owner}/{repo}/contents/{path}", headers=headers, timeout=10)
        if response.status_code == 404:
            return ""
        response.raise_for_status()
        return response.text

    def open_pr(self, repo: str, branch: str, base: str, title: str, body: str,
                draft: bool = True) -> str:
        """Open a pull request, a draft if asked (and the plan allows it)."""
        return self.open_pull(repo, branch, base, title, body, draft)["url"]

    def open_pull(self, repo: str, branch: str, base: str, title: str, body: str, draft: bool = False) -> dict[str, Any]:
        """The same, saying whether it is a draft: {"url", "draft"}."""
        headers = self._sync_headers()
        r = httpx.post(f"{API}/repos/{repo}/pulls", headers=headers, timeout=30,
                       json={"title": title, "head": branch, "base": base, "body": body,
                             "draft": draft})
        if draft and r.status_code == 422 and "draft" in r.text.lower():
            # Draft pull requests aren't available on private repos of free plans.
            r = httpx.post(f"{API}/repos/{repo}/pulls", headers=headers, timeout=30,
                           json={"title": title, "head": branch, "base": base, "body": body})
        if r.status_code != 201:
            raise GitHubError(f"GitHub did not open the pull request ({r.status_code}).")
        made = r.json()
        return {"url": made["html_url"], "draft": bool(made.get("draft"))}

    def open_draft_pr(self, repo: str, branch: str, base: str, title: str, body: str) -> str:
        return self.open_pr(repo, branch, base, title, body, draft=True)

    def checks(self, repo: str, sha: str) -> dict[str, list[str]]:
        """Tests on a commit, by state: {"pending": [...], "passed": [...], "failed": [...]}.

        Reads GitHub Actions check runs and the older commit statuses. Skipped
        or neutral runs count as neither passed nor failed.
        """
        headers = self._sync_headers()
        r = httpx.get(f"{API}/repos/{repo}/commits/{sha}/check-runs", headers=headers,
                      params={"per_page": 100}, timeout=30)
        until = self.rate.note(r.status_code, r.headers, r.text if r.status_code in (403, 429) else "")
        if r.status_code != 200:
            what = f"paused until {clock_time(until)}" if until else str(r.status_code)
            raise GitHubError(f"Could not read the tests of {sha[:7]} ({what}).", r.status_code, until)
        check_runs = r.json().get("check_runs", [])
        r = httpx.get(f"{API}/repos/{repo}/commits/{sha}/status", headers=headers, timeout=30)
        self.rate.note(r.status_code, r.headers)
        statuses = r.json().get("statuses", []) if r.status_code == 200 else []
        out = _classify_checks(check_runs, statuses)
        # GN-173: which failed check runs these are, so a re-run's new attempt
        # can be told apart from the old failure it replaces.
        out["failed_ids"] = [str(run.get("id")) for run in check_runs
                             if run.get("status") == "completed"
                             and run.get("conclusion") not in ("success", "skipped", "neutral")]
        return out

    def rerun_failed_jobs(self, repo: str, sha: str) -> dict[str, list]:
        """Re-run the failed jobs of the GitHub Actions runs on `sha` (GN-173).

        Before the re-run, reads each failed job's log for its pytest ``FAILED``
        lines. Returns {"runs": [run ids], "jobs": [job names], "tests": [test
        names]}; no runs when nothing can be re-run. Needs the token's
        "Actions: write" permission; GitHub's refusal raises GitHubError.
        """
        headers = self._sync_headers()
        out: dict[str, list] = {"runs": [], "jobs": [], "tests": []}
        with httpx.Client(base_url=API, headers=headers, timeout=30, follow_redirects=True) as client:
            r = client.get(f"/repos/{repo}/actions/runs", params={"head_sha": sha, "per_page": 50})
            if r.status_code != 200:
                raise GitHubError(f"Could not list the workflow runs of {sha[:7]} ({r.status_code}).",
                                  status=r.status_code)
            failed_runs = [run for run in r.json().get("workflow_runs", [])
                           if run.get("status") == "completed"
                           and run.get("conclusion") in ("failure", "timed_out")]
            for run in failed_runs:
                jobs = client.get(f"/repos/{repo}/actions/runs/{run['id']}/jobs",
                                  params={"filter": "latest", "per_page": 100})
                for job in (jobs.json().get("jobs", []) if jobs.status_code == 200 else []):
                    if job.get("conclusion") not in ("failure", "timed_out"):
                        continue
                    out["jobs"].append(str(job.get("name") or "job"))
                    log = client.get(f"/repos/{repo}/actions/jobs/{job['id']}/logs")
                    if log.status_code == 200:
                        out["tests"] += [t for t in failed_tests(log.text) if t not in out["tests"]]
                rerun = client.post(f"/repos/{repo}/actions/runs/{run['id']}/rerun-failed-jobs")
                if rerun.status_code != 201:
                    raise GitHubError(f"GitHub did not re-run the failed jobs ({rerun.status_code}).",
                                      status=rerun.status_code)
                out["runs"].append(run["id"])
        return out

    def failed_logs(self, repo: str, sha: str, max_jobs: int = 3) -> list[dict[str, str]]:
        """The tail of each failed GitHub Actions job's log on `sha` (GN-176), newest
        attempt only: [{"job": name, "tail": text}]. For the automatic fix round, so
        the agent starts from the real error; "Actions: read" is enough."""
        headers = self._sync_headers()
        out: list[dict[str, str]] = []
        with httpx.Client(base_url=API, headers=headers, timeout=30, follow_redirects=True) as client:
            r = client.get(f"/repos/{repo}/actions/runs", params={"head_sha": sha, "per_page": 50})
            if r.status_code != 200:
                raise GitHubError(f"Could not list the workflow runs of {sha[:7]} ({r.status_code}).",
                                  status=r.status_code)
            for run in r.json().get("workflow_runs", []):
                if run.get("conclusion") not in ("failure", "timed_out"):
                    continue
                jobs = client.get(f"/repos/{repo}/actions/runs/{run['id']}/jobs",
                                  params={"filter": "latest", "per_page": 100})
                for job in (jobs.json().get("jobs", []) if jobs.status_code == 200 else []):
                    if job.get("conclusion") not in ("failure", "timed_out") or len(out) >= max_jobs:
                        continue
                    log = client.get(f"/repos/{repo}/actions/jobs/{job['id']}/logs")
                    tail = log_tail(log.text) if log.status_code == 200 else ""
                    out.append({"job": str(job.get("name") or "job"), "tail": tail})
        return out

    def comment(self, repo: str, number: int, body: str) -> None:
        r = httpx.post(f"{API}/repos/{repo}/issues/{number}/comments", headers=self._sync_headers(),
                       json={"body": body}, timeout=30)
        if r.status_code != 201:
            raise GitHubError(f"GitHub did not save the comment ({r.status_code}).")

    def close_pull(self, repo: str, number: int) -> None:
        """Close a pull request without merging it. Its branch stays, so it can be opened again."""
        r = httpx.patch(f"{API}/repos/{repo}/pulls/{number}", headers=self._sync_headers(),
                        json={"state": "closed"}, timeout=30)
        if r.status_code != 200:
            raise GitHubError(f"GitHub did not close the pull request ({r.status_code}).", r.status_code)

    def labeled_issues(self, repo: str, label: str) -> list[dict]:
        """Open issues of `repo` carrying `label`, oldest first (the GN-202 task inbox).

        GitHub's issue list also returns pull requests; those are left out. A background
        read: it waits while GitHub is paused or nearly out of requests (TL-05)."""
        if notice := self.rate.notice(background=True):
            raise GitHubError(notice + ".")
        r = httpx.get(f"{API}/repos/{repo}/issues", headers=self._sync_headers(), timeout=30,
                      params={"state": "open", "labels": label, "sort": "created",
                              "direction": "asc", "per_page": 100})
        self.rate.note(r.status_code, r.headers, r.text if r.status_code in (403, 429) else "")
        if r.status_code != 200:
            raise GitHubError(f"GitHub did not list the issues of {repo} ({r.status_code}).", r.status_code)
        items = r.json()
        if not isinstance(items, list):
            raise GitHubError(f"GitHub answered something unexpected for the issues of {repo}.")
        return [i for i in items if isinstance(i, dict) and "pull_request" not in i]

    def add_labels(self, repo: str, number: int, labels: list[str]) -> None:
        """Add labels to an issue; GitHub creates a label that does not exist yet."""
        r = httpx.post(f"{API}/repos/{repo}/issues/{number}/labels", headers=self._sync_headers(),
                       json={"labels": labels}, timeout=30)
        if r.status_code != 200:
            raise GitHubError(f"GitHub did not label the issue ({r.status_code}).", r.status_code)

    def default_branch(self, repo: str) -> str:
        r = httpx.get(f"{API}/repos/{repo}", headers=self._sync_headers(), timeout=30)
        if r.status_code != 200:
            raise GitHubError(f"GitHub did not describe {repo} ({r.status_code}).", r.status_code)
        return str(r.json().get("default_branch") or "main")

    def merge(self, repo: str, number: int, sha: str, method: str = "merge", *, credits: bool = True) -> str:
        """Merge the pull request only if its head is still `sha` (nobody pushed since), with a merge commit
        unless he chose "squash" or "rebase" (HX-66). Returns the merge commit ("" if GitHub did not say).
        Without `credits` its message goes without the lines agents sign with (HX-89); "rebase" writes none."""
        message = {} if credits or method == "rebase" else self._own_message(repo, number, method)
        r = httpx.put(f"{API}/repos/{repo}/pulls/{number}/merge", headers=self._sync_headers(),
                      json={"sha": sha, "merge_method": method, **message}, timeout=30)
        if r.status_code != 200:
            try:
                why = r.json().get("message", "")
            except ValueError:
                why = ""
            raise GitHubError(f"GitHub did not merge the pull request ({r.status_code}"
                              f"{': ' + why[:200] if why else ''}).", status=r.status_code)
        try:
            return str(r.json().get("sha") or "")
        except ValueError:
            return ""

    def _own_message(self, repo: str, number: int, method: str) -> dict[str, str]:
        """The message GitHub would write, when something has to leave it: {"commit_message"}, or nothing. A message
        that cannot be read stops the merge: afterwards it could not be changed."""
        owner, name = repo.split("/")
        r = httpx.post(f"{API}/graphql", headers=self._sync_headers(), timeout=30, json={
            "query": "query($owner: String!, $name: String!, $number: Int!, $how: PullRequestMergeMethod!) { repository(owner: $owner, name: $name) {"
                     " pullRequest(number: $number) { viewerMergeBodyText(mergeType: $how) } } }",
            "variables": {"owner": owner, "name": name, "number": number, "how": method.upper()}})
        try:
            text = r.json()["data"]["repository"]["pullRequest"]["viewerMergeBodyText"]
        except (ValueError, KeyError, TypeError) as exc:
            raise GitHubError("GitHub did not say the message of the merge, so nothing was merged.", 502) from exc
        clean = without_credits(str(text))
        return {} if clean == text else {"commit_message": clean}

    # ----------------------------------------------------- map guard (GN-174)
    def merge_changes(self, repo: str, sha: str) -> tuple[str, list[str]]:
        """The first parent of merge commit `sha` (the base branch before the merge) and the
        files the merge changed there."""
        with self._sync_client() as client:
            r = client.get(f"/repos/{repo}/commits/{sha}")
            if r.status_code != 200:
                raise GitHubError(f"GitHub could not read the merge commit ({r.status_code}).", status=r.status_code)
            parents = r.json().get("parents") or []
            if not parents:
                return "", []
            parent = str(parents[0]["sha"])
            c = client.get(f"/repos/{repo}/compare/{parent}...{sha}")
            if c.status_code != 200:
                raise GitHubError(f"GitHub could not compare the merge ({c.status_code}).", status=c.status_code)
            names = []
            for f in c.json().get("files") or []:
                names.extend(n for n in (f.get("filename"), f.get("previous_filename")) if n)
        return parent, names

    def file_at(self, repo: str, path: str, ref: str) -> str | None:
        """A file's text at `ref` (a branch or a commit); None when it does not exist there."""
        with self._sync_client() as client:
            r = client.get(f"/repos/{repo}/contents/{quote(path)}", params={"ref": ref},
                           headers={"Accept": "application/vnd.github.raw"})
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise GitHubError(f"GitHub could not read {path} ({r.status_code}).", status=r.status_code)
        return r.text

    def map_files(self, repo: str, path: str) -> dict[str, str] | None:
        """STATUS.md at `path` and its finished-task archive, both read at one commit of the
        default branch, so a repair built from them can name that commit as its parent.
        None when the file is not there."""
        with self._sync_client() as client:
            info = client.get(f"/repos/{repo}")
            if info.status_code != 200:
                raise GitHubError(f"GitHub could not read {repo} ({info.status_code}).", status=info.status_code)
            branch = info.json()["default_branch"]
            ref = client.get(f"/repos/{repo}/git/ref/heads/{quote(branch, safe='/')}")
            if ref.status_code != 200:
                raise GitHubError(f"GitHub could not read {branch} ({ref.status_code}).", status=ref.status_code)
            head = ref.json()["object"]["sha"]
        status = self.file_at(repo, path, head)
        if status is None:
            return None
        archive = self.file_at(repo, status_mod.archive_path(path), head) or ""
        return {"branch": branch, "head": head, "status": status, "archive": archive}

    def open_map_repair(self, repo: str, branch: str, head: str, files: dict[str, str],
                        title: str, body: str) -> dict[str, Any]:
        """Commit `files` on top of `head` in a new `baton/map-guard-…` branch and open a pull
        request into `branch`. Returns its url, number, commit and branch name."""
        with self._sync_client() as client:
            def need(response: httpx.Response, ok: int, what: str) -> dict:
                if response.status_code != ok:
                    raise GitHubError(f"GitHub could not {what} in {repo} ({response.status_code}).",
                                      status=response.status_code)
                return response.json()

            tree = need(client.get(f"/repos/{repo}/git/commits/{head}"), 200, "read the commit")["tree"]["sha"]
            blobs = [{"path": p, "mode": "100644", "type": "blob", "content": text} for p, text in files.items()]
            new_tree = need(client.post(f"/repos/{repo}/git/trees", json={"base_tree": tree, "tree": blobs}),
                            201, "save the repair")["sha"]
            commit = need(client.post(f"/repos/{repo}/git/commits",
                                      json={"message": f"{title}\n\n{body}", "tree": new_tree, "parents": [head]}),
                          201, "save the repair")["sha"]
            name = f"baton/map-guard-{dt.datetime.now():%Y%m%d-%H%M%S}-{commit[:7]}"
            need(client.post(f"/repos/{repo}/git/refs", json={"ref": f"refs/heads/{name}", "sha": commit}),
                 201, "create the repair branch")
        url = self.open_pr(repo, name, branch, title, body, draft=False)
        parsed = parse_pr_url(url)
        return {"url": url, "number": parsed[1] if parsed else 0, "sha": commit, "branch": name}

    def delete_branch(self, repo: str, branch: str) -> bool:
        """Delete a merged `baton/*` remote branch (refuses any other branch name)."""
        if not branch.startswith("baton/"):
            return False
        r = httpx.delete(
            f"{API}/repos/{repo}/git/refs/heads/{quote(branch, safe='/')}",
            headers=self._sync_headers(),
            timeout=30,
        )
        return r.status_code in (204, 404, 422)

    def invalidate(self) -> None:
        """Forget the cached projects, e.g. after a task merged a STATUS.md change."""
        self._cache = None
        self._repo_meta.clear()

    async def load(self, force: bool = False) -> tuple[list[Project], list[str]]:
        """Return (projects, errors). Cached for settings.cache_seconds."""
        async with self._lock:
            now = time.monotonic()
            if not force and self._cache and now - self._cache[0] < self.settings.cache_seconds:
                return self._cache[1], self._cache[2]
            if force:
                self._repo_meta.clear()
            errors: list[str] = []
            projects: list[Project] = []
            try:
                async with self._client() as client:
                    repos = await self._list_repos(client)
                    repos = [
                        r for r in repos
                        if not r.get("archived")
                        and (self.settings.include_forks or not r.get("fork"))
                        and r["full_name"].lower() not in self.settings.exclude
                        and r["name"].lower() not in self.settings.exclude
                    ]
                    sem = asyncio.Semaphore(8)
                    to_fetch: list[dict[str, Any]] = []
                    reused: list[Project] = []
                    seen_names: set[str] = set()
                    for r in repos:
                        full = r["full_name"]
                        seen_names.add(full)
                        branch = r.get("default_branch") or "main"
                        pushed = str(r.get("pushed_at") or "")
                        cached_repo = self._repo_meta.get(full)
                        if (
                            not force
                            and pushed
                            and cached_repo is not None
                            and cached_repo[0] == branch
                            and cached_repo[1] == pushed
                        ):
                            reused.extend(cached_repo[2])
                        else:
                            to_fetch.append(r)

                    async def _fetch(repo_item: dict[str, Any]) -> list[Project]:
                        async with sem:
                            return await self._projects_in(client, repo_item)

                    results = await asyncio.gather(
                        *(_fetch(r) for r in to_fetch), return_exceptions=True
                    )
                    projects.extend(reused)
                    for repo, res in zip(to_fetch, results, strict=True):
                        full = repo["full_name"]
                        if isinstance(res, Exception):
                            errors.append(f"{full}: {res}")
                            if self._cache:
                                projects.extend(p for p in self._cache[1] if p.repo == full)
                        else:
                            branch = repo.get("default_branch") or "main"
                            pushed = str(repo.get("pushed_at") or "")
                            if pushed:
                                self._repo_meta[full] = (branch, pushed, list(res))
                            projects.extend(res)
                    for stale in [k for k in self._repo_meta if k not in seen_names]:
                        self._repo_meta.pop(stale, None)
            except (GitHubError, httpx.HTTPError) as exc:
                errors.append(str(exc) or exc.__class__.__name__)
                if self._cache:
                    projects = list(self._cache[1])
            order = {"high": 0, "medium": 1, "low": 2}
            projects.sort(key=lambda p: (order.get(p.status.priority, 1), p.status.name.lower()))
            resolve_dependencies(projects)
            notice = self.rate.notice()
            if notice and not any(notice in e for e in errors):
                errors.append(notice)
            self._cache = (now, projects, errors)
            return projects, errors


def index_markdown(projects: list[Project], lang: str = "en") -> str:
    """A Markdown table of every project, for agents that read one repo at a time."""
    es = lang == "es"
    today = dt.date.today().isoformat()
    lines = [
        "# " + ("Índice de proyectos" if es else "Project index"),
        "",
        ("_Generado por Baton el " if es else "_Generated by Baton on ") + today
        + (". No lo edites a mano: cada proyecto se actualiza en su STATUS.md._" if es
           else ". Do not edit by hand: each project is updated in its own STATUS.md._"),
        "",
    ]
    groups = ["active", "planned", "paused", "done"]
    titles = {
        "active": "En curso" if es else "Active",
        "planned": "Sin empezar" if es else "Planned",
        "paused": "En pausa" if es else "Paused",
        "done": "Terminados" if es else "Done",
    }
    head = (
        "| Proyecto | Prioridad | Siguiente paso | Actualizado | STATUS.md |"
        if es else "| Project | Priority | Next step | Updated | STATUS.md |"
    )
    for g in groups:
        items = [p for p in projects if p.status.status == g]
        if not items:
            continue
        lines += [f"## {titles[g]}", "", head, "|---|---|---|---|---|"]
        for p in items:
            s = p.status
            link = f"https://github.com/{p.repo}/blob/{p.branch}/{p.path}"
            nxt = s.next_task.replace("|", "\\|").replace("\n", " ")
            if p.blocked:
                nxt = ("🔒 Bloqueado hasta completar: " if es else "🔒 Blocked until done: ") \
                    + ", ".join(p.blocked_by) + ". " + nxt
            upd = (s.updated.isoformat() if s.updated else "?") + (f" ({s.updated_by})" if s.updated_by else "")
            if p.stale:
                upd += " ⚠"
            lines.append(f"| **{s.name}** — {s.summary.replace('|', '/')} | {s.priority} | {nxt} | {upd} | [{p.repo}/{p.path}]({link}) |")
        lines.append("")
    if any(p.stale for p in projects):
        lines.append(
            "⚠ = " + ("el repo tiene cambios posteriores a la última actualización de su STATUS.md."
                      if es else "the repo changed after its STATUS.md was last updated.")
        )
    return "\n".join(lines) + "\n"
