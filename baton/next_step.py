"""GN-111: the one primary next step on a task page, and the follow-up text it prefills.

The task page used to offer every action with the same weight. This module picks
one, from what the page already knows (the task, its log report, the PR's live
state, the quota windows), and says why in a short muted line:

  merged                          -> a "done" label, no button
  failed, usage limit             -> "Run again with <agent>" for the other available
                                     agents, ranked by quota left, and when the
                                     agent that failed resets
  failed, interrupted by a restart -> "Continue from the branch" (GN-153: a follow-up
                                     that starts from the run's branch and files)
  failed, anything else           -> "Retry as follow-up"
  PR open with merge conflicts    -> "Resolve conflicts" (prefilled follow-up)
  PR open, checks failed          -> "Fix N failing checks" (prefilled follow-up)
  PR open, checks passed, clean   -> "Open PR to merge"
  anything else                   -> None (the page stays as it was)

Every button is a plain link, so the page keeps working without scripts, and a
follow-up always lands on the editable New task form, never straight in the queue.
"""

from __future__ import annotations

from urllib.parse import urlencode

from .agents import AGENTS
from .quotas import next_reset
from .task_card import failure_kind, short_duration
from .task_store import Task, is_task_branch

# The agents that can take a task again, and the quota provider each one spends.
# "local" spends no subscription quota and is left out: it is a much smaller model,
# not a like-for-like substitute for the agent that hit its limit.
QUOTA_PROVIDER = {"claude-code": "claude", "codex": "codex", "gemini": "gemini", "opencode": "opencode"}

FOLLOWUP_STEPS = ("retry", "checks", "conflicts", "continue")


def followup_href(task_id: str, step: str, agent: str = "") -> str:
    query = {"followup": task_id, "step": step}
    if agent:
        query["agent"] = agent
    return "/tasks/new?" + urlencode(query)


def can_continue(task: Task) -> bool:
    """GN-153: a run a restart interrupted can go on from its branch: a local task in a
    repository, on its own task branch (a work-folder task has no branch to go on from)."""
    return (task.where == "local" and failure_kind(task.message) == "interrupted"
            and is_task_branch(task.branch) and not task.repo.startswith("folder:"))


def rank_agents(failed_agent: str, available: dict[str, str], windows: list[dict]) -> list[dict]:
    """The other agents this computer can run, most quota left first.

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
    return [{"agent": a["agent"], "left": a["left"]} for a in out]


def resets_in(agent: str, windows: list[dict]) -> float | None:
    """Seconds until `agent` can be used again, if its windows say (None = unknown)."""
    provider = QUOTA_PROVIDER.get(agent)
    own = {v["kind"]: v for v in windows if v.get("provider") == provider}
    reset = next_reset(own)
    return reset["resets_in_s"] if reset else None


def _pct(left: float) -> str:
    return f"{left:.0f} %"


def decide(task: Task, report: dict, pr_state: dict | None, t: dict, *,
           available: dict[str, str] | None = None, windows: list[dict] | None = None) -> dict | None:
    """The page's primary next step, or None.

    Returns {"kind", "label", "href", "reason", "others"}: `href` is "" for the
    merged label; `others` are secondary alternatives ({"label", "href", "note"}),
    only for a usage limit. `available` and `windows` are only needed (and only
    read by the route) when the run stopped on a usage limit."""
    name = AGENTS.get(task.agent, task.agent)
    state = (pr_state or {}).get("state", "")
    if task.merged or state == "merged":
        return {"kind": "merged", "label": t["next_merged"], "href": "", "reason": t["next_merged_reason"],
                "others": []}
    if task.status == "failed":
        if report.get("failure") == "quota":
            return _quota_step(task, name, available or {}, windows or [], t)
        kind = failure_kind(task.message)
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
        if pr_state.get("draft"):
            reason += " " + t["next_merge_draft"]
        return {"kind": "merge", "label": t["next_merge"], "href": task.pr_url, "reason": reason, "others": []}
    return None


def _quota_step(task: Task, name: str, available: dict[str, str], windows: list[dict], t: dict) -> dict:
    wait = resets_in(task.agent, windows)
    reason = (t["next_quota_resets"].format(agent=name, time=short_duration(wait)) if wait
              else t["next_quota_hit"].format(agent=name))
    ranked = rank_agents(task.agent, available, windows)
    if not ranked:
        # Nobody else can take it now: retrying is all there is (after the reset).
        return {"kind": "retry", "label": t["next_retry"], "href": followup_href(task.id, "retry"),
                "reason": reason, "others": []}

    def note(left: float | None) -> str:
        return t["next_quota_left"].format(pct=_pct(left)) if left is not None else t["next_quota_unknown"]

    first, rest = ranked[0], ranked[1:]
    first_name = AGENTS[first["agent"]]
    return {
        "kind": "quota",
        "label": t["next_run_with"].format(agent=first_name),
        "href": followup_href(task.id, "retry", first["agent"]),
        "reason": f"{reason} · {first_name}: {note(first['left'])}",
        "others": [{"label": t["next_run_with"].format(agent=AGENTS[a["agent"]]),
                    "href": followup_href(task.id, "retry", a["agent"]), "note": note(a["left"])}
                   for a in rest],
    }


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
