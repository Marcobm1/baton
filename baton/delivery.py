"""AO-06: who delivers working code. A view derived from what Huo already keeps.

Evidence (`evidence.py`) scores "done or failed", which only says a pull request
exists. This module reads, per finished local task, what happened to that work:

* **merged without a fix round**: the task's own PR merged and no task carries
  `fix_of` = its id (GN-176's automatic round for a real CI failure);
* **checks green first time**: the first CI outcome in the task's steps
  (`review_merge.wait_for_tests`). A failure that passed on Baton's one re-run is a
  chance failure (GN-173, also listed in `flaky.json`): it counts as green, and is
  counted apart as a flake. Later outcomes (after the reviewer's fixes or a merge
  round) are not the agent's first delivery and are not read;
* **reviews that fixed or blocked**: `ranking.review_verdict` of the reviewer's report;
* **median minutes and 5-hour quota** of the task and its fix round together, from the
  task's times and AO-05's `task_runs` (the quota is unknown when either run has no
  measured share, or the share was shared with another task);
* **said green, was red**: of the tasks whose report claims the checks passed, how
  many had a red first run. The claim is read with a few word patterns from the
  agent's own report (`claims_green`); no text of it is stored or shown.

The unit is the original task: a fix round is counted with the task it fixes, never as
a run of its own. Every rate carries its count and the Wilson interval of
`evidence.interval`; a rate over fewer than `MIN_RUNS` tasks says "not enough data",
and a row whose tasks are fewer than that gets no place in the order.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from statistics import median
from typing import Iterable

from .evidence import interval
from .ranking import review_verdict

MIN_RUNS = 5

# Step texts written by review_merge.wait_for_tests / runner._merge_published (after
# the "HH:MM:SS " stamp). Kept here as prefixes so a reworded step fails a test.
_PASSED = "Tests passed on GitHub"
_FLAKE = "Tests passed on GitHub after one re-run"
_RED = "Not merged: the tests failed on GitHub"
_NO_CI = "This repository runs no tests on GitHub"
_NOT_MERGED = "Not merged:"

# What a report says when it claims its checks passed ("12 passed", "all tests pass",
# "ruff: OK", "las pruebas pasan", "en verde") ...
_CLAIM = re.compile(
    r"\b\d+\s+passed\b"
    r"|\ball\s+(?:\d+\s+)?(?:the\s+)?(?:tests?|checks?)\s+(?:pass(?:ed|es)?|green)\b"
    r"|\b(?:tests?|checks?|pytest|ruff|baton\s+check)\b(?:[^.\n]|\.(?=\S)){0,40}?\b(?:pass(?:ed|es)?|green|ok)\b"
    r"|\b(?:pruebas|tests|checks|comprobaciones)\b(?:[^.\n]|\.(?=\S)){0,40}?\b(?:pasan|pasaron|en\s+verde)\b",
    re.I)
# ... unless it also reports a failure or a check it did not run.
_DOUBT = re.compile(
    r"\b[1-9]\d*\s+(?:failed|errors?|fallaron|fallan)\b"
    r"|\b(?:tests?|checks?|pruebas)\s+(?:failed|fail|fallan|fallaron)\b"
    r"|\b(?:could\s+not|couldn't|did\s+not|didn't|cannot|can't|unable\s+to)\s+run\b"
    r"|\bno\s+(?:pude|he\s+podido)\s+(?:ejecutar|correr|pasar)\b",
    re.I)


def claims_green(report: str) -> bool:
    """True when the agent's report says its checks passed and reports no failure."""
    text = report or ""
    return bool(_CLAIM.search(text)) and not _DOUBT.search(text)


def first_checks(steps: Iterable[str]) -> str | None:
    """"green", "flake" or "red" for the task's first CI outcome; None when unknown."""
    for raw in steps or ():
        text = raw.split(" ", 1)[1] if re.match(r"\d\d:\d\d:\d\d ", raw or "") else (raw or "")
        if text.startswith(_FLAKE):
            return "flake"
        if text == _PASSED:
            return "green"
        if text.startswith(_RED):
            return "red"
        if text.startswith(_NO_CI) or text.startswith(_NOT_MERGED):
            return None
    return None


@dataclass(frozen=True)
class Delivery:
    """One original task and what became of its work."""
    task_id: str
    agent: str
    model: str
    repo: str
    merged: bool            # its own PR merged
    fixed: bool             # it got an automatic fix round
    checks: str | None      # first CI outcome: green, flake, red, None (unknown)
    verdict: str            # the reviewer's APPROVE, FIXED, BLOCK, or ""
    claimed: bool           # its report said the checks passed
    seconds: float          # its run time plus its fix round's
    quota: float | None     # 5-hour points of it and its fix round (None: unknown)


def history(conn, flaky_ids: Iterable[str] = ()) -> list[Delivery]:
    """Finished local tasks of trusted repositories, oldest first (fix rounds folded in)."""
    flaky = set(flaky_ids)
    rows = conn.execute("""
        SELECT t.id, t.agent, t.model, t.repo, t.status, t.started_at, t.finished_at,
               t.steps, t.summary, t.review, t.merged, coalesce(t.fix_of, '') AS fix_of,
               r.quota_5h, r.shared
        FROM tasks t LEFT JOIN task_runs r ON r.task_id = t.id
        WHERE t.where_kind = 'local' AND t.untrusted = 0 AND t.repo NOT LIKE 'folder:%'
        ORDER BY t.started_at, t.id
    """).fetchall()
    rounds: dict[str, list] = {}
    for row in rows:
        if row["fix_of"]:
            rounds.setdefault(row["fix_of"], []).append(row)
    out = []
    for row in rows:
        if (row["fix_of"] or row["status"] not in ("done", "failed")
                or not row["started_at"] or (row["finished_at"] or 0) < row["started_at"]):
            continue
        chain = [row, *rounds.get(row["id"], [])]
        seconds = 0.0
        for r in chain:
            if r["started_at"] and r["finished_at"] and r["finished_at"] >= r["started_at"]:
                seconds += r["finished_at"] - r["started_at"]
        shares = [r["quota_5h"] for r in chain if r["quota_5h"] is not None and not r["shared"]]
        quota = round(sum(shares), 1) if len(shares) == len(chain) else None
        try:
            steps = json.loads(row["steps"] or "[]")
        except ValueError:
            steps = []
        checks = first_checks(steps if isinstance(steps, list) else [])
        if checks is None and row["id"] in flaky:
            checks = "flake"
        out.append(Delivery(
            task_id=row["id"], agent=row["agent"], model=row["model"] or "", repo=row["repo"],
            merged=bool(row["merged"]), fixed=row["id"] in rounds, checks=checks,
            verdict=review_verdict(row["review"] or ""), claimed=claims_green(row["summary"] or ""),
            seconds=seconds, quota=quota))
    return out


def rate(wins: int, n: int) -> dict:
    """A share with its count and 95 % interval; `enough` is False under MIN_RUNS."""
    if not n:
        return {"wins": 0, "n": 0, "pct": None, "lo": None, "hi": None, "enough": False}
    lo, hi = interval(wins, n)
    return {"wins": wins, "n": n, "pct": round(100 * wins / n), "lo": lo, "hi": hi,
            "enough": n >= MIN_RUNS}


def table(items: list[Delivery], repo: str = "") -> list[dict]:
    """One row per agent and model (in `repo` only, when given).

    Rows with at least MIN_RUNS tasks come first, ordered by the lower end of the
    "merged without a fix round" interval, and get a place (`rank`); the others follow
    in name order with no place."""
    groups: dict[tuple[str, str], list[Delivery]] = {}
    for d in items:
        if not repo or d.repo == repo:
            groups.setdefault((d.agent, d.model), []).append(d)
    rows = []
    for (agent, model), runs in groups.items():
        known = [d for d in runs if d.checks is not None]
        reviewed = [d for d in runs if d.verdict]
        claimed = [d for d in known if d.claimed]
        quotas = [d.quota for d in runs if d.quota is not None]
        rows.append({
            "agent": agent, "model": model, "n": len(runs), "enough": len(runs) >= MIN_RUNS,
            "repos": len({d.repo for d in runs}),
            "merged": rate(sum(d.merged and not d.fixed for d in runs), len(runs)),
            "green": rate(sum(d.checks in ("green", "flake") for d in known), len(known)),
            "flakes": sum(d.checks == "flake" for d in known),
            "reworked": rate(sum(d.verdict in ("FIXED", "BLOCK") for d in reviewed), len(reviewed)),
            "said_green": rate(sum(d.checks == "red" for d in claimed), len(claimed)),
            "seconds": median(d.seconds for d in runs),
            "quota": median(quotas) if quotas else None, "quota_n": len(quotas),
            "rank": None,
        })
    ranked = sorted((r for r in rows if r["enough"]),
                    key=lambda r: (-r["merged"]["lo"], -r["n"], r["agent"], r["model"]))
    for place, r in enumerate(ranked, 1):
        r["rank"] = place
    rest = sorted((r for r in rows if not r["enough"]), key=lambda r: (r["agent"], r["model"]))
    return ranked + rest
