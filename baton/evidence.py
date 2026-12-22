"""Passive evidence for local repository tasks. No model calls or dispatch."""
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from statistics import median

from .agents import FOLDER_AGENTS, REVIEWED_AGENTS
from .quotas import MINUTES

GROUPS = {"review": REVIEWED_AGENTS, "full": FOLDER_AGENTS}
TOPICS = {
    "tests": r"tests?|testing|pytest|pruebas?|coverage|cobertura|ci",
    "docs": r"docs?|readme|documentation|documentación|documentar|manual",
    "ui": r"ui|ux|css|html|mobile|móvil|interfaz|panel|pantalla|layout|frontend",
    "fix": r"fix(?:es)?|bug|error|corregir|corrige|arregla|fallo|reparar",
}
SOURCES = {"codex": {"codex-logs"}, "claude": {"statusline", "ping"},
           "gemini": {"agy-usage"}, "opencode": {"opencode-go"}}


@dataclass(frozen=True)
class Run:
    agent: str
    repo: str
    topic: str
    start: float
    end: float
    done: bool
    rework: int | None = None


def history(conn):
    records = conn.execute("""
        SELECT agent, repo, title, started_at, finished_at, status, review_rating
        FROM tasks WHERE where_kind='local' AND status IN ('done','failed')
        AND started_at > 0 AND finished_at >= started_at AND untrusted=0
        AND repo NOT LIKE 'folder:%' AND coalesce(fix_of,'')=''
        ORDER BY started_at, id
    """)
    runs = []
    for row in records:
        topic = next((k for k, pattern in TOPICS.items()
                      if re.search(rf"\b(?:{pattern})\b", row["title"], re.I)), "other")
        try:
            rating = json.loads(row["review_rating"] or "null")
        except ValueError:
            rating = None
        score = rating.get("rework") if isinstance(rating, dict) else None
        if type(score) is not int or not 1 <= score <= 10:
            score = None
        runs.append(Run(row["agent"], row["repo"], topic, row["started_at"],
                        row["finished_at"], row["status"] == "done", score))
    return runs


def interval(wins, n):
    """Wilson 95% interval, including all-success and zero-success groups."""
    z = 1.96
    center = (wins + z*z/2) / (n + z*z)
    radius = z * (wins*(1-wins/n) + z*z/4)**0.5 / (n + z*z)
    return round(100*(center-radius)), round(100*(center+radius))


def evaluate(runs):
    """Frozen chronological split. Score only the agent actually observed."""
    if len(runs) < 5:
        return None
    cutoff = runs[4*len(runs)//5].start
    totals = defaultdict(list)
    contexts = defaultdict(list)
    for r in runs:
        if r.end < cutoff:
            totals[r.agent].append(r.done)
            contexts[r.agent, r.repo, r.topic].append(r.done)
    base, contextual = [], []
    held = sum(r.start >= cutoff for r in runs)
    for r in runs:
        if r.start < cutoff or not totals[r.agent]:
            continue
        past = totals[r.agent]
        subset = contexts[r.agent, r.repo, r.topic]
        prior = (sum(past)+1)/(len(past)+2)
        estimate = (sum(subset)+5*prior)/(len(subset)+5)
        base.append((r.done-prior)**2)
        contextual.append((r.done-estimate)**2)
    if not base:
        return None
    return dict(n=len(base), held=held, baseline=sum(base)/len(base),
                contextual=sum(contextual)/len(base))


def compare(runs, group, repo="", topic=""):
    allowed = GROUPS[group]
    pool = [r for r in runs if r.agent in allowed]
    check = evaluate(pool)
    rows = []
    for agent in allowed:
        sample = [r for r in pool if r.agent == agent and (not repo or r.repo == repo)
                  and (not topic or r.topic == topic)]
        if not sample:
            continue
        n = len(sample)
        wins = sum(r.done for r in sample)
        scores = [r.rework for r in sample if r.rework is not None]
        lo, hi = interval(wins, n)
        rows.append(dict(agent=agent, n=n, wins=wins, lo=lo, hi=hi,
                         seconds=round(median(r.end-r.start for r in sample)),
                         rated=len(scores), rework=median(scores) if scores else None))
    rows.sort(key=lambda r: (-r["lo"], -r["n"]))
    # Never promote a small or statistically ambiguous lead.
    eligible = [r for r in rows if r["n"] >= 5]
    pick = None
    if (len(eligible) >= 2 and eligible[0]["lo"] > max(r["hi"] for r in eligible[1:])
            and check and check["n"] >= 20 and check["contextual"] < check["baseline"]):
        pick = eligible[0]["agent"]
    return rows, check, pick


def forecast(w):
    """Projected usage at reset at the observed mean rate, for fixed windows."""
    if (w["source"] not in SOURCES.get(w["provider"], ()) or w["kind"] not in ("5h", "week")
            or not 0 <= w["age_s"] <= 900 or w["expired_reading"] or not w["resets_at"]
            or not 0 < w["used"] <= 100):
        return None
    span = MINUTES[w["kind"]]*60
    elapsed = span - (w["resets_at"]-w["seen_at"])
    if not 0.1*span <= elapsed < span:
        return None
    return round(w["used"]*span/elapsed, 1)


def ahead(w):
    """HX-08: where the pace of `forecast` ends: {"at", "early_s"} when the window runs out before
    its reset, {"left"} when it does not. None whenever `forecast` cannot say, or it is used up."""
    demand = forecast(w)
    if demand is None or w["used"] >= 100:
        return None
    if demand <= 100:
        return {"at": None, "early_s": 0, "left": round(100 - demand)}
    span = MINUTES[w["kind"]]*60
    began = w["resets_at"] - span
    at = began + (w["seen_at"] - began)*100/w["used"]
    return {"at": at, "early_s": w["resets_at"] - at, "left": 0}
