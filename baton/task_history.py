"""Read the queue and one page of history from a single SQLite snapshot."""

from . import ranking_view, task_filter
from .task_store import _task_from_row

_AGENT = "CASE WHEN where_kind='cloud' THEN 'cloud' ELSE agent END"
_HISTORY = "status NOT IN ('running','queued')"
_OPEN = "pr_url != '' AND merged = 0 AND pr_closed = 0"   # GN-229: a closed PR is not open


def read_page(conn, *, query, repo, agent, pr, status, page_number):
    active = [_task_from_row(row) for row in conn.execute(
        "SELECT * FROM tasks WHERE status IN ('queued','running') ORDER BY created_at DESC, rowid")]
    # Only fixed SQL expressions enter the statement. All filter values are bound.

    def counts(column, conditions):
        where, values = predicate(conditions)
        return dict(conn.execute(
            f"SELECT {column}, COUNT(*) FROM tasks WHERE {where} GROUP BY {column} "
            "ORDER BY COUNT(*) DESC, MAX(created_at) DESC, MIN(rowid)", values))

    def predicate(conditions):
        return " AND ".join([_HISTORY, *conditions]), [v for v in conditions.values() if v is not None]

    repos = counts("repo", {})
    agents = counts(_AGENT, {})
    repo = repo if repo in repos else ""
    agent = agent if agent in agents else ""
    common = {}
    if query:
        # SQLite lower() is ASCII-only. Keep casefold and literal substring matching.
        words = query.casefold().split()

        def matches(title, repository, branch, summary):
            text = " ".join((title, repository, branch, summary or "")).casefold()
            return all(word in text for word in words)

        conn.create_function("matches", 4, matches)
        # Evaluate the text predicate once per row across all facet queries.
        # This connection is scoped to one request. Only row IDs enter its temp table.
        conn.execute(f"CREATE TEMP TABLE hits AS SELECT rowid AS rid FROM tasks WHERE {_HISTORY} "
                     "AND matches(title,repo,branch,substr(summary,1,?))", (task_filter.SUMMARY_CHARS,))
        common["rowid IN (SELECT rid FROM hits)"] = None
    if pr:
        common[_OPEN] = None
    by_repo = {"repo = ?": repo} if repo else {}
    by_agent = {f"{_AGENT} = ?": agent} if agent else {}
    base = common | by_repo | by_agent
    statuses = counts("status", base)
    facets = {
        "status": statuses,
        "repo": counts("repo", common | by_agent) if common or agent else repos,
        "agent": counts(_AGENT, common | by_repo) if common or repo else agents,
    }
    # PR counts ignore both the selected status and the PR toggle.
    where, values = predicate(base | {_OPEN: None})
    facets["pr"] = conn.execute(f"SELECT COUNT(*) FROM tasks WHERE {where}", values).fetchone()[0]
    any_pr = bool(conn.execute(f"SELECT 1 FROM tasks WHERE {_HISTORY} AND {_OPEN} LIMIT 1").fetchone())
    if status != "all":
        base["status = ?"] = status
    total = sum(statuses.values()) if status == "all" else statuses.get(status, 0)
    size = ranking_view.PER_PAGE_TASKS
    page = ranking_view.paginate(range(total), page_number, size)
    where, values = predicate(base)
    # By when it ended, which is the time a row shows (HX-125): by when it was made, the ages of the list went up and down.
    page["items"] = [_task_from_row(row) for row in conn.execute(
        f"SELECT * FROM tasks WHERE {where} ORDER BY COALESCE(finished_at, created_at) DESC, rowid LIMIT ? OFFSET ?",
        [*values, size, (page["page"] - 1) * size])]
    return active, page, facets, repos, agents, repo, agent, any_pr
