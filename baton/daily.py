"""Read-only projections for the daily workspace. No remote refresh or execution."""
import re
from collections import defaultdict
from urllib.parse import urlencode

from . import chat_approvals, quotas, task_card, task_map
from .agents import AGENTS

MONTH = 30 * 86400


def capacity(ctx):
    windows = quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home)
    return freshness(windows)


def freshness(windows):
    return [dict(w, stale=w.get("expired_reading", False) or w.get("age_s", 3601) > 3600) for w in windows]


def decisions(ctx, tasks, windows, now):
    items = []
    for a in chat_approvals.pending(ctx.agent_chats.open_chats(), now):
        items.append(dict(key=f"chat:{a['chat_id']}:{a['id']}", title=a["title"] or a["agent_label"],
                          href=a["href"], since=a["since"], expires=a["expires"], group=0, kind=a["kind"]))
    for x in task_card.unique_pulls(tasks):
        key = task_card.snooze_key(x)
        if key:
            items.append(dict(key=key, title=x.title, href=f"/tasks/{x.id}", since=x.finished_at or x.created_at,
                              group=1 if x.status != "failed" else 2, kind=key.split(":")[-1]))
    for alert in ctx.alerts.active_alerts():
        items.append(dict(key=f"alert:{alert['id']}", title=alert["message"], href="/machines",
                          since=alert["opened_at"], group=2, kind="machine"))
    for w in windows:
        if not w["stale"] and w["left"] <= 10:
            items.append(dict(key=f"quota:{w['provider']}:{w['kind']}:{w['resets_at']}",
                              title=f"{w['provider']} · {w['kind']} · {w['used']}%", href="/quotas",
                              since=w["seen_at"], group=2, kind="quota"))
    return sorted(items, key=lambda a: (a["group"], a["since"]))


def category(text):
    for key, pattern in (("fix", r"fix|bug|error|fallo|arregl|corr[ií]g"),
                         ("test", r"test|prueba|verific"), ("docs", r"doc|readme|manual")):
        if re.search(pattern, text, re.I):
            return key
    return "general"


def evidence(ctx, tasks, windows, now):
    """Only explicit human reviews of linked tasks, never inferred scores."""
    by_id = {t.id: t for t in tasks if t.where == "local"}
    scores = defaultdict(lambda: defaultdict(list))
    for job in ctx.ranking.overview("task")[1]:
        task = by_id.get(job["task_id"])
        if task and job["started"] >= now - MONTH and job["human"] is not None:
            scores[task.agent][category(task.title)].append(job["human"])
    result = {}
    for agent in AGENTS:
        own = [w for w in windows if w["provider"] == ("claude" if agent == "claude-code" else agent)]
        reviews = scores[agent]
        all_scores = [s for group in reviews.values() for s in group]
        result[agent] = dict(
            windows=own, exhausted=any(not w["stale"] and w["left"] <= 0 for w in own),
            low=any(not w["stale"] and w["left"] <= 10 for w in own),
            known=bool(own) and all(not w["stale"] for w in own),
            count=len(all_scores), mean=round(sum(all_scores)/len(all_scores), 2) if all_scores else None,
            reviews={k: [len(v), round(sum(v)/len(v), 2)] for k, v in reviews.items()})
    return result


def pending(projects, tasks, query="", repo=""):
    linked = {(x.status_project_id, x.status_task_id) for x in tasks}
    for p in projects:
        parsed = task_map.parse_status_map(p.status.source, owner_tag=p.status.owner_tag,
                                           archived=p.status.archived_ids)
        if parsed.problems:
            continue
        done = {item.id for item in parsed.tasks if item.done} | set(p.status.archived_ids)
        for item in parsed.tasks:
            if item.done or item.owner or (p.id, item.id) in linked or set(item.deps) - done:
                continue
            target = item.repo or p.repo
            if repo and target.casefold() != repo.casefold():
                continue
            haystack = f"{item.id} {item.title} {item.desc} {target}".casefold()
            if not all(word in haystack for word in query.casefold().split()):
                continue
            params = urlencode(dict(repo=target, status_project_id=p.id, status_task_id=item.id,
                                    title=item.title[:200]))
            yield dict(title=item.title, key=item.id, repo=target, href="/tasks/new?" + params)
