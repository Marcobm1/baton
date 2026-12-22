"""GN-111: one primary next step on the task page, and the follow-ups it prefills."""

from __future__ import annotations

import html as html_lib
import json
import re
import time

import pytest
from fastapi.testclient import TestClient

from baton import next_step, quotas, web
from baton.config import Settings
from baton.github import Hub, Project
from baton.i18n import strings
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status import parse
from baton.task_report import task_report

PR_URL = "https://github.com/u/demo/pull/7"
AVAILABLE = {"claude-code": "", "codex": "", "gemini": "", "opencode": "", "local": "no model"}
CATALOGS = {"codex": {"gpt-a": {"label": "GPT A", "efforts": ["low", "high"]}},
            "claude-code": {"opus": {"label": "Opus", "efforts": ["high"]}}}
QUOTA_LOG = ("== Running Claude Code…\nYou've hit your weekly limit. Resets Friday.\n"
             "== Agent finished (exit code 1)\n!! exit code 1")


def win(provider: str, kind: str, left: float, resets_in_s: float | None = None) -> dict:
    """A `quotas.all_windows()` view with just what GN-111 reads."""
    return {"provider": provider, "kind": kind, "left": left, "used": 100 - left,
            "verdict": "exhausted" if left <= 5 else "ok", "resets_in_s": resets_in_s,
            "resets_at": None if resets_in_s is None else 1e9 + resets_in_s}


def pr(state="open", *, conflicts="none", checks_state="passed", passed=("pytest",), failed=(),
       pending=(), draft=False) -> dict:
    return {"number": 7, "state": state, "draft": draft, "conflicts": conflicts, "checks_state": checks_state,
            "checks": {"passed": list(passed), "failed": list(failed), "pending": list(pending)}, "error": ""}


def task(**kw) -> Task:
    fields = dict(id="t1", repo="u/demo", title="Export the report", details="Add CSV export.",
                  agent="claude-code", where="local", created_at=1.0, status="done", base="main",
                  branch="baton/t1", pr_url=PR_URL)
    return Task(**(fields | kw))


# ------------------------------------------------------------------ the decision

def test_agent_ranking_by_quota_left():
    windows = [win("claude", "5h", 0, 7800), win("codex", "5h", 40), win("codex", "week", 80),
               win("opencode", "5h", 90), win("gemini", "5h", 3)]
    ranked = next_step.rank_agents("claude-code", AVAILABLE, windows)
    # Codex counts its lowest window (40), Gemini is used up, local never offered.
    assert ranked == [{"agent": "opencode", "left": 90}, {"agent": "codex", "left": 40}]
    # No reading goes after the ones with a reading; an agent missing here is dropped.
    ranked = next_step.rank_agents("codex", AVAILABLE | {"opencode": "OpenCode CLI not found"},
                                   [win("gemini", "5h", 20)])
    assert ranked == [{"agent": "gemini", "left": 20}, {"agent": "claude-code", "left": None}]


def test_reset_time_waits_for_the_used_up_window():
    windows = [win("claude", "5h", 60, 600), win("claude", "week", 2, 7800)]
    assert next_step.resets_in("claude-code", windows) == 7800
    assert next_step.resets_in("codex", windows) is None


@pytest.mark.parametrize("lang", ["en", "es"])
def test_each_state_has_one_step(lang):
    t = strings(lang)
    decide = next_step.decide
    assert decide(task(status="running"), {}, None, t) is None
    assert decide(task(), {}, pr(checks_state="pending", pending=("ci",)), t) is None
    assert decide(task(), {}, pr("closed"), t) is None

    merged = decide(task(merged=True), {}, None, t)
    assert merged["kind"] == "merged" and merged["href"] == "" and merged["label"] == t["next_merged"]

    retry = decide(task(status="failed", message="The agent took longer than 60 minutes."), {}, None, t)
    assert retry["kind"] == "retry" and retry["label"] == t["next_retry"]
    assert retry["href"] == "/tasks/new?followup=t1&step=retry"
    assert retry["reason"].startswith(t["fail_timeout"])

    both = decide(task(), {}, pr(conflicts="conflicting", checks_state="failed", failed=("lint",)), t)
    assert both["kind"] == "conflicts" and "main" in both["reason"]   # conflicts first: checks rerun after
    assert both["href"] == "/tasks/new?followup=t1&step=conflicts"

    checks = decide(task(), {}, pr(checks_state="failed", failed=("lint", "pytest", "docs", "e2e")), t)
    assert checks["label"] == t["next_checks"].format(n=4) and checks["reason"] == f"{t['pr_failed_checks']}: lint, pytest, docs (+1)"
    one = decide(task(), {}, pr(checks_state="failed", failed=("lint",)), t)
    assert one["label"] == t["next_checks_one"].format(n=1)

    merge = decide(task(), {}, pr(passed=("pytest", "lint")), t)
    assert merge["kind"] == "merge" and merge["href"] == PR_URL
    assert merge["reason"] == t["next_merge_reason"].format(n=2)
    assert t["next_merge_draft"] in decide(task(), {}, pr(draft=True), t)["reason"]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_quota_failure_offers_other_agents(lang):
    t = strings(lang)
    windows = [win("claude", "week", 1, 2 * 3600 + 600), win("codex", "5h", 35), win("opencode", "5h", 70)]
    step = next_step.decide(task(status="failed"), {"failure": "quota"}, None, t,
                            available=AVAILABLE, windows=windows)
    assert step["kind"] == "quota" and step["label"] == t["next_run_with"].format(agent="OpenCode")
    assert step["href"] == "/tasks/new?followup=t1&step=retry&agent=opencode"
    assert t["next_quota_resets"].format(agent="Claude Code", time="2h 10m") in step["reason"]
    # GN-161: the last one is "Run again at <reset>" (see test_gn161_quota_run_at.py).
    assert [(o["label"], o["note"]) for o in step["others"][:-1]] == [
        (t["next_run_with"].format(agent="Codex"), t["next_quota_left"].format(pct="35 %")),
        (t["next_run_with"].format(agent="Gemini"), t["next_quota_unknown"]),
    ]
    assert step["others"][-1]["label"].startswith(t["next_run_at"].split("{")[0])
    # Nobody else can run it: retrying (after the reset) is the step.
    alone = next_step.decide(task(status="failed"), {"failure": "quota"}, None, t,
                             available={"claude-code": ""}, windows=windows)
    assert alone["kind"] == "retry" and [o["label"].split(" ")[0] for o in alone["others"]] == [
        t["next_run_at"].split(" ")[0]]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_prefilled_texts(lang):
    t = strings(lang)
    original = task(status="failed", base="develop")
    prefix, reply = next_step.followup_text("checks", original, t, failed_checks=["lint", "pytest"])
    assert prefix == t["next_checks_title"] and "lint, pytest" in reply
    assert next_step.followup_text("checks", original, t)[1] == t["next_checks_ask_unnamed"]
    prefix, reply = next_step.followup_text("conflicts", original, t)
    assert prefix == t["next_conflicts_title"] and "`origin/develop`" in reply
    prefix, reply = next_step.followup_text("retry", original, t, failure="quota")
    assert prefix == t["next_retry_title"] and t["fail_quota"].lower() in reply


# ------------------------------------------------------- quota failures in the logs

def _report(agent: str, output: str, code: int = 1, **kw) -> dict:
    log = f"== Running {agent}…\n{output}\n== Agent finished (exit code {code})\n!! exit code {code}"
    return task_report(task(agent=agent, status="failed", **kw), log)


@pytest.mark.parametrize("agent,output", [
    ("codex", "user\nDo it\ncodex\nWorking on it.\n"
              "ERROR: You've hit your usage limit. Upgrade to Pro or try again in 2 hours."),
    ("codex", "[2026-12-03T10:00:00] ERROR: exceeded retry limit, last status: 429 Too Many Requests"),
    ("codex", '{"type":"turn.failed","error":{"message":"Quota exceeded. Check your plan and billing details."}}'),
    ("opencode", "Error: Rate limit exceeded. Please try again later."),
    ("opencode", "AI_APICallError: You have reached your usage limit for this period"),
])
def test_codex_and_opencode_usage_limits_are_read_from_the_log(agent, output):
    report = _report(agent, output)
    assert report["failure"] == "quota" and report["reason"]


@pytest.mark.parametrize("agent,output,code", [
    ("codex", "user\nDo it\ncodex\nSummary: documented how the rate limit works.", 1),   # the agent's words
    ("codex", "ERROR: You've hit your usage limit.", 0),                                  # it still finished
    ("codex", "ERROR: failed to apply patch", 1),                                          # another error
    ("gemini", "Error: Rate limit exceeded.", 1),                                          # never Gemini, for now
    ("local", "ERROR: rate limit", 1),                                                     # no quota to spend
])
def test_other_endings_are_not_usage_limits(agent, output, code):
    assert _report(agent, output, code)["failure"] == ""


# ------------------------------------------------------------------- the pages

def _app(tmp_path, monkeypatch, *, lang="en", live=None, windows=()):
    project = Project("u/demo", "u/demo", "STATUS.md", "main", False, "", None, parse(""))

    async def load(self, force=False):
        return [project], []

    async def pull_state(self, repo, number):
        return live

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    monkeypatch.setattr(Runner, "agents_available", lambda self: dict(AVAILABLE))
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOGS.get(agent, {}))
    monkeypatch.setattr(web, "opencode_models", lambda: [])
    monkeypatch.setattr(LocalRepos, "get", lambda self, repo: tmp_path)
    monkeypatch.setattr(quotas, "all_windows", lambda data_dir, codex_home: list(windows))
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang=lang, github_token="test")))
    return client, TaskStore(tmp_path)


def _section(page: str) -> str:
    m = re.search(r'<section class="next-step[^"]*"[^>]*>.*?</section>', page, re.S)
    return html_lib.unescape(m[0]) if m else ""


@pytest.mark.parametrize("lang", ["en", "es"])
def test_task_page_shows_the_step_for_each_state(tmp_path, monkeypatch, lang):
    t = strings(lang)
    cases = [
        (pr(checks_state="failed", failed=("lint", "pytest")), {}, "checks",
         t["next_checks"].format(n=2), "/tasks/new?followup=t1&step=checks"),
        (pr(conflicts="conflicting"), {}, "conflicts", t["next_conflicts"], "step=conflicts"),
        (pr(), {}, "merge", t["next_merge"], f'href="{PR_URL}"'),
        (pr("merged"), {}, "merged", t["next_merged"], ""),
        (None, {"status": "failed", "pr_url": "", "message": "The agent stopped with exit code 1; see the log."},
         "retry", t["next_retry"], "step=retry"),
    ]
    for i, (live, fields, kind, label, link) in enumerate(cases):
        client, store = _app(tmp_path / str(i), monkeypatch, lang=lang, live=live)
        store.save(task(**fields))
        page = client.get("/tasks/t1").text
        section = _section(page)
        assert f'data-next-step="{kind}"' in section and label in section, kind
        assert link in section, kind
        assert section.count('class="btn next-step-primary"') == (0 if kind == "merged" else 1)
        # The PR link stays, as a secondary button, unless it is the step itself.
        rest = page.split("</section>", 1)[1]
        if kind == "merge":
            assert t["open_pr_link"] not in rest.split("<details", 1)[0]
        elif fields.get("pr_url", PR_URL):
            assert f'class="btn ghost" href="{PR_URL}"' in rest


def test_task_page_without_a_step_is_unchanged(tmp_path, monkeypatch):
    client, store = _app(tmp_path, monkeypatch, live=pr(checks_state="pending", pending=("ci",)))
    store.save(task())
    page = client.get("/tasks/t1").text
    assert "next-step" not in page and f'class="btn" href="{PR_URL}"' in page


@pytest.mark.parametrize("lang", ["en", "es"])
def test_task_page_on_a_usage_limit_ranks_the_other_agents(tmp_path, monkeypatch, lang):
    t = strings(lang)
    windows = [win("claude", "week", 0, 2 * 3600 + 600), win("codex", "5h", 80), win("opencode", "5h", 30)]
    client, store = _app(tmp_path, monkeypatch, lang=lang, windows=windows)
    store.save(task(status="failed", pr_url="", message="The agent stopped with exit code 1; see the log."))
    store.log_path("t1").write_text(QUOTA_LOG, encoding="utf-8")
    page = client.get("/tasks/t1").text
    section = _section(page)
    assert t["next_run_with"].format(agent="Codex") in section.split("next-step-others")[0]
    assert "/tasks/new?followup=t1&step=retry&agent=codex" in section
    assert t["next_quota_resets"].format(agent="Claude Code", time="2h 10m") in section
    others = section.split("next-step-others", 1)[1]
    assert others.index("OpenCode") < others.index("Gemini")
    assert t["failure_quota"] % "Claude Code" in html_lib.unescape(page)


def _initial(form: str) -> tuple[str, str, str]:
    """The agent, model and effort the New task form starts with."""
    initial = json.loads(re.search(r'id="task-initial">(.*?)</script>', form, re.S)[1])
    return initial["agent"], initial["model"], initial["effort"]


def test_retry_with_another_agent_opens_an_editable_form(tmp_path, monkeypatch):
    t = strings("en")
    client, store = _app(tmp_path, monkeypatch)
    store.save(task(status="failed", pr_url="", agent="codex", model="gpt-a", effort="high"))
    store.log_path("t1").write_text(QUOTA_LOG.replace("Claude Code", "Codex").replace(
        "You've hit your weekly limit. Resets Friday.", "ERROR: You've hit your usage limit."), encoding="utf-8")

    form = html_lib.unescape(client.get("/tasks/new?followup=t1&step=retry&agent=claude-code&model=opus").text)
    assert re.search(r'value="local:claude-code" checked', form)          # the explicit agent wins
    assert _initial(form)[:2] == ("claude-code", "opus")                    # and its model
    assert f'value="{t["next_retry_title"]}: Export the report"' in form
    assert t["next_retry_ask"].format(word=t["fail_quota"].lower()) in form
    assert re.search(r"<textarea name=\"details\"[^>]*>", form) and 'name="followup" value="t1"' in form

    # Without an agent the follow-up keeps the original's choice, as before.
    form = client.get("/tasks/new?followup=t1").text
    assert re.search(r'value="local:codex" checked', form) and _initial(form) == ("codex", "gpt-a", "high")


def test_fix_checks_and_resolve_conflicts_are_prefilled(tmp_path, monkeypatch):
    t = strings("en")
    client, store = _app(tmp_path, monkeypatch, live=pr(checks_state="failed", failed=("lint", "pytest")))
    store.save(task())
    form = html_lib.unescape(client.get("/tasks/new?followup=t1&step=checks").text)
    assert f'value="{t["next_checks_title"]}: Export the report"' in form
    assert t["next_checks_ask"].format(names="lint, pytest") in form
    assert "Add CSV export." in form and PR_URL in form     # the usual follow-up context stays

    form = html_lib.unescape(client.get("/tasks/new?followup=t1&step=conflicts").text)
    assert t["next_conflicts_ask"].format(base="main") in form
    assert client.get("/tasks/new?followup=t1&step=deploy").status_code == 422


def test_when_a_task_will_start_is_said_in_words():
    en, es = strings("en", "Huo"), strings("es", "Huo")
    at = lambda day, hour=6: time.mktime((2026, 12, day, hour, 28, 0, 0, 0, -1))      # noqa: E731  (the 22nd is a Tuesday)
    now = at(22, 1)
    assert [next_step.soon(at(day), en, now) for day in (22, 23, 24, 28, 29)] == [
        "at 06:28", "tomorrow at 06:28", "on Thursday at 06:28", "on Monday at 06:28", "on 2026-12-29 at 06:28"]
    assert next_step.soon(at(23), es, now) == "mañana a las 06:28" and next_step.soon(at(26), es, now) == "el sábado a las 06:28"
    assert next_step.soon(at(21), en, now) == "on 2026-12-21 at 06:28"
