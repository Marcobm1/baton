"""GN-111: the one primary next step on a task page, and the follow-up text it prefills.

The task page used to offer every action with the same weight. This module picks
one, from what the page already knows (the task, its log report, the PR's live
state, the quota windows), and says why in a short muted line:

  merged                          -> a "done" label, no button
  stopped by a usage limit (GN-226) -> "Retry with <agent>" (a form: the same task, queued
                                     again in its place, waiting for the agent's reset)
                                     or, once retried, a link to the retry
  failed, usage limit             -> "Run again with <agent>" for the other available
                                     agents, ranked by quota left, and when the
                                     agent that failed resets
  failed, interrupted by a restart -> "Continue from the branch" (GN-153: a follow-up
                                     that starts from the run's branch and files), or
                                     "Open the continuation" when Baton queued it by
                                     itself at start-up (TL-13)
  failed, anything else           -> "Retry as follow-up"
  PR open with merge conflicts    -> "Resolve conflicts" (prefilled follow-up)
  PR open, checks failed          -> "Fix N failing checks" (prefilled follow-up)
  PR open, checks passed, clean   -> "Merge now" (GN-160) when Baton may merge it here,
                                     otherwise "Open PR to merge"
  anything else                   -> None (the page stays as it was)

Every button is a plain link, so the page keeps working without scripts, and a
follow-up always lands on the editable New task form, never straight in the queue.
"""

from __future__ import annotations

import time
from datetime import date
from urllib.parse import urlencode

from . import agent_prefs
from .agents import AGENTS, REVIEWED_AGENTS
from .quotas import next_reset
from .task_card import failure_kind, short_duration
from .task_report import task_report
from .task_store import Task, is_task_branch

# The agents that can take a task again, and the quota provider each one spends.
# "local" spends no subscription quota and is left out: it is a much smaller model,
# not a like-for-like substitute for the agent that hit its limit.
QUOTA_PROVIDER = {"claude-code": "claude", "codex": "codex", "gemini": "gemini", "opencode": "opencode"}

FOLLOWUP_STEPS = ("retry", "checks", "conflicts", "continue")

# GN-160: GitHub's `mergeable_state` values that mean "nothing stands in the way".
# "blocked" (a required review or another protection rule), "behind" (must be
# brought up to date first), "dirty", "draft" and "unknown" never offer Merge now.
MERGE_NOW_STATES = ("clean", "has_hooks", "unstable")


def can_merge_now(task: Task, pr_state: dict | None) -> bool:
    """GN-160: may the task page merge this PR itself, at the head it shows?

    Only a finished run ("done": Baton no longer works on the branch), an open,
    ready (not draft) PR whose checks all passed, with no conflicts, a known head
    commit, and that GitHub says nothing blocks. Never where a review is still
    required: OpenCode and local AI only merge after Claude Code approves, so their
    open PR is left to the owner on GitHub; a review GitHub requires shows as
    "blocked"."""
    pr_state = pr_state or {}
    return (task.status == "done" and not task.merged and bool(task.pr_url)
            and task.agent not in REVIEWED_AGENTS
            and pr_state.get("state") == "open" and not pr_state.get("draft")
            and pr_state.get("checks_state") == "passed" and pr_state.get("conflicts") == "none"
            and pr_state.get("merge_state") in MERGE_NOW_STATES
            and bool(pr_state.get("head_sha")))


RESET_MARGIN_S = 30.0       # GN-161: after the reset, so the provider has surely let go
MAX_RUN_AT_S = 8 * 86400    # the same horizon as chat_limit.MAX_WAIT_S: a week's window plus a day


def clock_text(at: float, now: float | None = None) -> str:
    """'14:00' for today, 'Thu 14:00' for another day (the PC's local time)."""
    now = time.time() if now is None else now
    local = time.localtime(at)
    same_day = time.strftime("%Y-%m-%d", local) == time.strftime("%Y-%m-%d", time.localtime(now))
    return time.strftime("%H:%M" if same_day else "%a %H:%M", local)


def soon(at: float, t: dict[str, str], now: float | None = None) -> str:
    """'at 14:00', 'tomorrow at 14:00', 'on Thursday at 14:00' or 'on 2026-12-31 at 14:00', in his language."""
    now = time.time() if now is None else now
    local, clock = time.localtime(at), time.strftime("%H:%M", time.localtime(at))
    days = (date(*local[:3]) - date(*time.localtime(now)[:3])).days
    if days in (0, 1):
        return t["soon_today" if not days else "soon_tomorrow"].format(time=clock)
    day = t["soon_days"].split(",")[local.tm_wday] if 1 < days < 7 else time.strftime("%Y-%m-%d", local)
    return t["soon_day"].format(day=day, time=clock)


def followup_href(task_id: str, step: str, agent: str = "", at: float | None = None, *, model: str = "",
                  effort: str = "") -> str:
    query = {"followup": task_id, "step": step}
    if agent:
        query |= {k: v for k, v in (("agent", agent), ("model", model), ("effort", effort)) if v}
    if at:
        query["at"] = str(int(at))
    return "/tasks/new?" + urlencode(query)


CONTINUED_STEP = "Continued by Baton after a restart as task "


def continued_as(task: Task) -> str:
    """TL-13: the id of the continuation Baton queued by itself for this interrupted
    run (a step on the run says so), or ""."""
    for s in reversed(task.steps):
        text = s.split(" ", 1)[-1]
        if text.startswith(CONTINUED_STEP):
            return text[len(CONTINUED_STEP):].strip()
    return ""


def can_continue(task: Task) -> bool:
    """GN-153: a run a restart interrupted can go on from its branch: a local task in a
    repository, on its own task branch (a work-folder task has no branch to go on from)."""
    return (task.where == "local" and failure_kind(task.message) == "interrupted"
            and is_task_branch(task.branch) and not task.repo.startswith("folder:"))


def spent_agents(windows: list[dict]) -> set[str]:
    """The agents with a window used up, as the last readings say."""
    out = {v.get("provider") for v in windows if v.get("verdict") == "exhausted"}
    return {agent for agent, provider in QUOTA_PROVIDER.items() if provider in out}


def rank_agents(failed_agent: str, available: dict[str, str], windows: list[dict], prefs: dict | None = None) -> list[dict]:
    """The other agents this computer can run, most quota left first; before them, when it can
    run too, the one he chose for this (HX-74, `prefs`).

    `windows` are `quotas.all_windows()` views. An agent's "left" is its lowest
    window (a fresh 5-hour window does not help while the week is used up); an
    agent whose quota is used up is dropped, and one with no reading goes after
    the ones with a reading, in the usual agent order."""
    out = []
    for order, (agent, provider) in enumerate(QUOTA_PROVIDER.items()):
        if agent == failed_agent or available.get(agent, "missing"):
            continue
        own = [v for v in windows if v.get("provider") == provider]
        if any(v.get("verdict") == "exhausted" for v in own):
            continue
        left = min((v["left"] for v in own), default=None)
        out.append({"agent": agent, "left": left, "order": order})
    out.sort(key=lambda a: (a["left"] is None, -(a["left"] or 0), a["order"]))
    ranked = [{"agent": a["agent"], "left": a["left"]} for a in out]
    return agent_prefs.fallback_first(prefs, ranked) if prefs else ranked


def resets_in(agent: str, windows: list[dict]) -> float | None:
    """Seconds until `agent` can be used again, if its windows say (None = unknown)."""
    provider = QUOTA_PROVIDER.get(agent)
    own = {v["kind"]: v for v in windows if v.get("provider") == provider}
    reset = next_reset(own)
    return reset["resets_in_s"] if reset else None


def quota_lines(available: dict[str, str], windows: list[dict], t: dict, now: float | None = None,
                prefs: dict | None = None) -> dict[str, dict]:
    """GN-161: the quota line under each agent on New task.

    {agent: {"text", "state", "switch", "switch_label"}} for the agents the quota readings
    know (never "local"); an agent with no reading is left out, so nothing is invented.
    `text` reads "62 % left · resets in 2h 10m · read 5m ago" (the reading's age is the
    newest of its windows); `state` is "ok", "low" (under 15 %) or "exhausted"; an
    exhausted agent also names `switch`, the other available agent with the most quota
    left, for a one-tap switch."""
    now = time.time() if now is None else now
    out: dict[str, dict] = {}
    for agent, provider in QUOTA_PROVIDER.items():
        own = [v for v in windows if v.get("provider") == provider]
        if not own or available.get(agent, "missing"):
            continue
        views = {v["kind"]: v for v in own}
        exhausted = any(v.get("verdict") == "exhausted" for v in own)
        tightest = min(own, key=lambda v: v["left"])
        left = tightest["left"]
        # HX-125: the time is that of the window the figure is of. With the soonest of the two, 39 % of a
        # week read as if it came back in two hours, which is when the 5-hour one does.
        reset = next_reset(views if exhausted else {tightest["kind"]: tightest})
        parts = [t["quota_exhausted"] if exhausted else t["quota_left"].format(pct=_pct(left))]
        if reset:
            parts.append(t["quota_resets_in"].format(time=short_duration(reset["resets_in_s"])))
        parts.append(t["quota_read_ago"].format(age=short_duration(min(v["age_s"] for v in own))))
        line = {"text": " · ".join(parts), "state": "exhausted" if exhausted else "low" if left < 15 else "ok",
                "switch": "", "switch_label": ""}
        if exhausted:
            ranked = [r for r in rank_agents(agent, available, windows, prefs) if r["left"] is not None or r.get("fallback")]
            if ranked:
                line["switch"] = ranked[0]["agent"]
                line["switch_label"] = t["quota_switch"].format(agent=AGENTS[ranked[0]["agent"]])
        out[agent] = line
    return out


def _pct(left: float) -> str:
    return f"{left:.0f} %"


def decide(task: Task, report: dict, pr_state: dict | None, t: dict, *,
           available: dict[str, str] | None = None, windows: list[dict] | None = None,
           hold: dict | None = None, prefs: dict | None = None) -> dict | None:
    """The page's primary next step, or None.

    Returns {"kind", "label", "href", "reason", "others"}: `href` is "" for the
    merged label and for "merge_now" (a form, which also carries "number", "sha"
    and "short_sha"); `others` are secondary alternatives ({"label", "href", "note"}),
    only for a usage limit. `available` and `windows` are only needed (and only
    read by the route) when the run stopped on a usage limit; `hold` is the agent's
    queue hold (`Runner.holds`) while this run's stop still holds it (GN-226)."""
    name = AGENTS.get(task.agent, task.agent)
    state = (pr_state or {}).get("state", "")
    if task.merged or state == "merged":
        return {"kind": "merged", "label": t["next_merged"], "href": "", "reason": t["next_merged_reason"],
                "others": []}
    if task.status == "failed":
        if task.limit_stop:
            return _limit_stop_step(task, name, available or {}, windows or [], t, hold, prefs)
        if report.get("failure") == "quota":
            return _quota_step(task, name, available or {}, windows or [], t, prefs)
        kind = failure_kind(task.message)
        if kind == "interrupted" and continued_as(task):
            return {"kind": "continued", "label": t["next_continued"],
                    "href": f"/tasks/{continued_as(task)}", "reason": t["next_continued_reason"], "others": []}
        if kind == "interrupted" and can_continue(task):
            return {"kind": "continue", "label": t["next_continue"], "href": followup_href(task.id, "continue"),
                    "reason": t["next_continue_reason"], "others": []}
        word = t["fail_" + kind] if kind else t["st_failed"].capitalize()
        return {"kind": "retry", "label": t["next_retry"], "href": followup_href(task.id, "retry"),
                "reason": t["next_retry_reason"].format(word=word), "others": []}
    if state != "open" or not pr_state:
        return None
    checks = pr_state.get("checks") or {}
    failed = list(checks.get("failed") or [])
    if pr_state.get("conflicts") == "conflicting":
        return {"kind": "conflicts", "label": t["next_conflicts"], "href": followup_href(task.id, "conflicts"),
                "reason": t["next_conflicts_reason"].format(base=task.base or t["next_base_branch"]),
                "others": []}
    if pr_state.get("checks_state") == "failed" and failed:
        n = len(failed)
        names = ", ".join(failed[:3]) + (f" (+{n - 3})" if n > 3 else "")
        return {"kind": "checks", "label": (t["next_checks_one"] if n == 1 else t["next_checks"]).format(n=n),
                "href": followup_href(task.id, "checks"), "reason": f"{t['pr_failed_checks']}: {names}",
                "others": []}
    if pr_state.get("checks_state") == "passed" and pr_state.get("conflicts") == "none" and task.pr_url:
        total = sum(len(checks.get(k) or []) for k in ("passed", "failed", "pending"))
        reason = t["next_merge_reason"].format(n=total)
        if can_merge_now(task, pr_state):
            sha = pr_state["head_sha"]
            return {"kind": "merge_now", "label": t["next_merge_now"], "href": "", "reason": reason,
                    "others": [], "number": pr_state.get("number"), "sha": sha, "short_sha": sha[:7]}
        if pr_state.get("draft"):
            reason += " " + t["next_merge_draft"]
        return {"kind": "merge", "label": t["next_merge"], "href": task.pr_url, "reason": reason, "others": []}
    return None


def _limit_stop_step(task: Task, name: str, available: dict[str, str], windows: list[dict], t: dict,
                     hold: dict | None, prefs: dict | None = None) -> dict:
    """GN-226: a run stopped by its agent's usage limit. One click queues it again with the
    same agent; another agent stays a choice of the owner's (an editable follow-up)."""
    retry = task.limit_stop.get("retry")
    if retry:
        return {"kind": "limit_retried", "label": t["next_limit_retried"], "href": f"/tasks/{retry}",
                "reason": t["next_limit_retried_reason"].format(agent=name), "others": []}
    if hold and hold.get("resume_at"):
        reason = t["next_limit_until"].format(agent=name, time=clock_text(hold["resume_at"]),
                                              wait=short_duration(hold["in_s"] or 0))
    elif hold:
        reason = t["next_limit_room"].format(agent=name)
    else:
        reason = t["next_limit_released"].format(agent=name)
    others = [{"label": t["next_run_with"].format(agent=AGENTS[a["agent"]]),
               "href": _go_on(task, a),
               "note": t["next_quota_left"].format(pct=_pct(a["left"])) if a["left"] is not None
               else t["next_quota_unknown"]}
              for a in rank_agents(task.agent, available, windows, prefs)]
    return {"kind": "limit_retry", "label": t["next_limit_retry"].format(agent=name), "href": "",
            "reason": reason, "others": others}


def _go_on(task: Task, one: dict) -> str:
    return followup_href(task.id, "retry", one["agent"], model=one.get("model", ""), effort=one.get("effort", ""))


def _quota_step(task: Task, name: str, available: dict[str, str], windows: list[dict], t: dict,
                prefs: dict | None = None) -> dict:
    wait = resets_in(task.agent, windows)
    reason = (t["next_quota_resets"].format(agent=name, time=short_duration(wait)) if wait
              else t["next_quota_hit"].format(agent=name))
    ranked = rank_agents(task.agent, available, windows, prefs)
    # GN-161: "Run again at 14:00": a follow-up the queue holds until the reset has passed.
    own = {v["kind"]: v for v in windows if v.get("provider") == QUOTA_PROVIDER.get(task.agent)}
    reset = next_reset(own)
    run_at = []
    if reset and reset.get("resets_at") and 0 < reset["resets_in_s"] <= MAX_RUN_AT_S:
        at = reset["resets_at"] + RESET_MARGIN_S
        run_at = [{"label": t["next_run_at"].format(time=clock_text(at)),
                   "href": followup_href(task.id, "retry", task.agent, at), "note": t["next_run_at_note"]}]
    if not ranked:
        # Nobody else can take it now: retrying is all there is (after the reset).
        return {"kind": "retry", "label": t["next_retry"], "href": followup_href(task.id, "retry"),
                "reason": reason, "others": run_at}

    def note(left: float | None) -> str:
        return t["next_quota_left"].format(pct=_pct(left)) if left is not None else t["next_quota_unknown"]

    first, rest = ranked[0], ranked[1:]
    first_name = AGENTS[first["agent"]]
    return {
        "kind": "quota",
        "label": t["next_run_with"].format(agent=first_name),
        "href": _go_on(task, first),
        "reason": f"{reason} · {first_name}: {note(first['left'])}",
        "others": [{"label": t["next_run_with"].format(agent=AGENTS[a["agent"]]),
                    "href": _go_on(task, a), "note": note(a["left"])}
                   for a in rest] + run_at,
    }


def followup_context(task: Task, store, t: dict) -> str:
    """The context every follow-up of `task` starts with: the original task, its agent's
    summary, its PR, and the "My reply" heading the owner (or TL-13) writes under."""
    summary = task.summary or task_report(task, store.read_log(task.id))["summary"]
    parts = [
        f"{t['original_task']}\n{task.title}\n{task.details}".rstrip(),
        f"{t['agent_summary']}\n{summary or t['no_summary']}",
    ]
    if task.pr_url:
        parts.append(f"PR: {task.pr_url}")
    parts.append(f"{t['your_reply']}\n")
    return "\n\n".join(parts)


def followup_text(step: str, original: Task, t: dict, *, failed_checks: list[str] | None = None,
                  failure: str = "") -> tuple[str, str]:
    """(title prefix, reply) that a prefilled follow-up starts with; both stay editable.

    The reply goes under "My reply" in the usual follow-up context, so the agent
    still gets the original task, its summary and the PR link. `failure` is the
    log report's failure ("quota" names the usage limit, which the stored message
    does not)."""
    if step == "checks":
        names = ", ".join(failed_checks or [])
        reply = t["next_checks_ask"].format(names=names) if names else t["next_checks_ask_unnamed"]
        return t["next_checks_title"], reply
    if step == "conflicts":
        return t["next_conflicts_title"], t["next_conflicts_ask"].format(base=original.base or "main")
    if step == "continue":
        return t["next_continue_title"], t["next_continue_ask"]
    kind = "quota" if failure == "quota" else failure_kind(original.message)
    word = t["fail_" + kind] if kind else t["st_failed"]
    return t["next_retry_title"], t["next_retry_ask"].format(word=word.lower())
