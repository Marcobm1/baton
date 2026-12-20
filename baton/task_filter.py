"""Search and filters for the history on /tasks (GN-109).

Plain functions over stored tasks, so the route stays short and the rules can be
tested without a web app:

* `?q=` is a case-insensitive search over the title, repository, branch and the
  start of the summary. Every word must appear (in any of the four), so
  "login fix" finds "Fix the login page". Summaries can run to many kilobytes,
  so only the first SUMMARY_CHARS are searched.
* `?agent=` keeps one agent (cloud tasks are their own "agent").
* `?pr=open` keeps tasks whose pull request is still open (not merged, not closed).

The chip counts are "faceted": each chip's number counts what the page would show
if that chip were picked, with every other filter kept. `facets()` does that.
"""

from __future__ import annotations

from collections.abc import Callable

MAX_QUERY = 100          # characters kept from ?q=
SUMMARY_CHARS = 2000     # how much of a summary is searched

CLOUD = "cloud"


def clean_query(raw: str) -> str:
    """The text typed in the search box: trimmed, spaces collapsed, at most MAX_QUERY characters."""
    return " ".join((raw or "").split())[:MAX_QUERY]


def agent_key(task) -> str:
    """What the agent chip is called: the agent, or "cloud" for a cloud task."""
    return CLOUD if task.where == CLOUD else task.agent


def pr_open(task) -> bool:
    """A pull request exists and is still open: not merged, not closed without merging (GN-229)."""
    return bool(task.pr_url) and not task.merged and not getattr(task, "pr_closed", False)


def matches_query(task, query: str) -> bool:
    """True when every word of `query` appears in the title, repo, branch or summary start."""
    words = query.casefold().split()
    if not words:
        return True
    hay = " ".join((task.title, task.repo, task.branch, (task.summary or "")[:SUMMARY_CHARS])).casefold()
    return all(word in hay for word in words)


def predicates(*, query: str = "", repo: str = "", agent: str = "", pr: bool = False,
               status: str = "") -> dict[str, Callable]:
    """One test per active filter, keyed "q", "repo", "agent", "pr" or "status"."""
    tests: dict[str, Callable] = {}
    if query:
        tests["q"] = lambda x: matches_query(x, query)
    if repo:
        tests["repo"] = lambda x: x.repo == repo
    if agent:
        tests["agent"] = lambda x: agent_key(x) == agent
    if pr:
        tests["pr"] = pr_open
    if status and status != "all":
        tests["status"] = lambda x: x.status == status
    return tests


def apply(tasks: list, tests: dict[str, Callable], skip: str = "") -> list:
    """The tasks that pass every test except the one named `skip`."""
    keep = [fn for name, fn in tests.items() if name != skip]
    return [x for x in tasks if all(fn(x) for fn in keep)]


def tally(tasks: list, key: Callable) -> dict[str, int]:
    """How many tasks per key value (insertion order of first appearance)."""
    out: dict[str, int] = {}
    for x in tasks:
        k = key(x)
        out[k] = out.get(k, 0) + 1
    return out


def facets(history: list, tests: dict[str, Callable]) -> dict:
    """Chip counts for every filter group, each ignoring only its own filter.

    The repo and agent chips ignore the status filter as well: they say how many
    tasks of that repo or agent exist, whatever status is open.
    """
    no_status = {k: v for k, v in tests.items() if k != "status"}
    return {
        "status": tally(apply(history, tests, skip="status"), lambda x: x.status),
        "repo": tally(apply(history, no_status, skip="repo"), lambda x: x.repo),
        "agent": tally(apply(history, no_status, skip="agent"), agent_key),
        "pr": len(apply([x for x in history if pr_open(x)], no_status, skip="pr")),
    }
