"""Agent definitions, OpenCode rules, prompts, CLI command builders, and output parsers."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Callable

from . import model_lists, programs
from .outbox import prompt_rule
from .ping import _NO_WINDOW, agent_env, find_agy, find_claude, find_codex
from .project_detail import DEFAULT_OWNER_TAG, normalize_owner_tag
from .task_models import catalog
from .task_store import Task, is_task_branch

AGENTS = {
    "claude-code": "Claude Code",
    "codex": "Codex",
    "gemini": "Gemini",
    "opencode": "OpenCode",
    "local": "IA local",
}

# Agents whose work Claude Code reviews (and rates) before it is merged. The
# others (Claude Code, Codex, Gemini) run with full permissions and merge alone.
REVIEWED_AGENTS = ("opencode", "local")
# A work folder has no diff to review, so only the agents whose work Baton
# accepts without a review may run a task there.
FOLDER_AGENTS = ("claude-code", "codex", "gemini")
FOLDER_PREFIX = "folder:"
_COPY_KEY = re.compile(r"([\w.-]+/[\w.-]+)@[0-9a-f]{8}")


def repo_key(folder_key: str) -> str:
    """The repository of a chat's folder: a copy of it (`owner/repo@id`, HX-39) shares its notes,
    its checks and its tasks. Any other key is given back as it is."""
    copy = _COPY_KEY.fullmatch(folder_key or "")
    return copy.group(1) if copy else folder_key


def is_folder_task(task: Task) -> bool:
    """True for a task that works in one of the owner's folders, not in a repository."""
    return task.repo.startswith(FOLDER_PREFIX)

# OpenCode has no OS sandbox, so Baton gives it its own agents with rules
# (OpenCode 2.x format: a list of {action, resource, effect}; last match wins).
# The list starts by denying EVERYTHING and then allows only what is needed,
# because OpenCode can have more tools than you expect: MCP servers (a GitHub
# one can push files), Code Mode ("execute"), subagents, scheduled automations.
# Explicit denies hold even with --auto, which only approves what isn't denied.
# Tested 2026-11-23: denying `edit` alone is not enough (the model wrote the
# file with the terminal), and an "allow everything except…" list let a helper
# keep GitHub and automation tools.
NO_GIT_CHANGES = ["git commit*", "git push*", "git checkout*", "git switch*", "git reset*",
                  "git rebase*", "git worktree*", "git branch*", "git remote*", "git tag*",
                  "gh *", "sudo*"]


def _rule(action: str, effect: str, resource: str = "*") -> dict:
    return {"action": action, "resource": resource, "effect": effect}


def with_servers(rules: list[dict], servers: Sequence[str], effect: str = "ask") -> list[dict]:
    """HX-69: OpenCode names the tools of an MCP server `<server>_<tool>`. The first rule denies everything,
    and theirs goes right after it, so that every rule of Baton's still wins over them."""
    return [*rules[:1], *(_rule(f"{name}_*", effect) for name in servers), *rules[1:]]


# Tested 2026-11-23: OpenCode's own tools (opencode_worktree_remove…) still
# ran under the deny-all, so they are named again explicitly, at the end.
ALWAYS_DENIED = [_rule(a, "deny") for a in ("opencode_*", "skill", "subagent", "execute")]

READ_RULES = [_rule("*", "deny")] + [_rule(a, "allow") for a in ("read", "glob", "grep")]

# Baton's tasks (and `baton delegate --write`): read, edit and run commands in
# the task's folder; never commit, push, change branch or leave the folder.
TASK_RULES = (READ_RULES + [_rule("edit", "allow"), _rule("shell", "allow")]
              + [_rule("shell", "deny", c) for c in NO_GIT_CHANGES] + ALWAYS_DENIED)

# HX-87: a folder can come from anybody, and OpenCode runs the plugins and MCP servers of its `opencode.json` and `.opencode`
# as soon as it opens there (seen on 2.6.6). So Huo starts it without them. Its AGENTS.md goes out with them: a task is told
# to read it, and a conversation gets it with his first message (chat_given.folder_piece).
OPENCODE_ENV = {"OPENCODE_DISABLE_PROJECT_CONFIG": "1"}

OPENCODE_CONFIG = {
    "$schema": "https://opencode.ai/config.json",
    "agents": {
        "baton": {
            "mode": "primary",
            "description": "Task sent from Baton, inside its own git worktree",
            "permissions": TASK_RULES,
        }
    },
}


def find_opencode() -> str | None:
    """The real opencode.exe, never the npm .cmd/.ps1 wrapper.

    Passing a task's text as an argument to a .cmd file would go through
    cmd.exe, which treats & | < > ^ as commands and cuts at line breaks.
    """
    explicit = os.environ.get("BATON_OPENCODE_BIN")
    if explicit:
        return explicit
    found = programs.which("opencode")
    if found and found.lower().endswith((".cmd", ".ps1", ".bat")):
        exe = Path(found).parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        return str(exe) if exe.is_file() else None
    return found


_models_cache: tuple[float, list[str]] | None = None
_models_lock = threading.Lock()
_models_due = threading.Lock()      # held while an old list is read again behind


def begin_opencode_models(kept: list[str]) -> None:
    """HX-102: the list of the last time (`model_lists`), as one that is due."""
    global _models_cache
    if kept and _models_cache is None:
        _models_cache = (0.0, kept)


def _renew_behind() -> None:
    try:
        renew_opencode_models()
    finally:
        _models_due.release()


def opencode_models() -> list[str]:
    """Models OpenCode can use right now (`opencode models`), cached 10 minutes. An older list is given at once and
    read again behind, like `task_models.catalog` (HX-102)."""
    cached = _models_cache
    if cached and time.time() - cached[0] < 600:
        return cached[1]
    if cached and cached[1]:
        if _models_due.acquire(blocking=False):
            threading.Thread(target=_renew_behind, daemon=True, name="catalog-opencode").start()
        return cached[1]
    return _read_opencode_models(cached)


def _read_opencode_models(before: tuple[float, list[str]] | None) -> list[str]:
    """Ask OpenCode. `before` is what there is now and is not enough; it stays if OpenCode does not answer."""
    global _models_cache
    with _models_lock:
        cached = _models_cache
        if cached and cached is not before and time.time() - cached[0] < 600:
            return cached[1]                    # another thread has just asked
        exe = find_opencode()
        models: list[str] = []
        if exe:
            try:
                r = subprocess.run([exe, "models"], capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=60, stdin=subprocess.DEVNULL,
                                   env=agent_env(), **_NO_WINDOW)
                models = [ln.strip() for ln in r.stdout.splitlines()
                          if re.fullmatch(r"[\w.\-]+/[\w.:\-/]+", ln.strip())]
            except (OSError, subprocess.SubprocessError):
                models = []
        model_lists.keep("opencode", models)
        _models_cache = (time.time(), models or (before[1] if before else []))
        return _models_cache[1]


def renew_opencode_models() -> list[str]:
    """HX-74: the list read again now, because OpenCode has just changed; the old one if it cannot be."""
    return _read_opencode_models(_models_cache)


def cached_opencode_models() -> list[str]:
    """The last `opencode models` list, without running OpenCode (safe in request handlers)."""
    return _models_cache[1] if _models_cache else []


def agy_events(output: str) -> tuple[str, dict]:
    """The model of agy's `init` event and its last `result` event.

    With `--output-format stream-json` agy writes one JSON object per line:
    `init` (model, tools, permission mode), `step_update` (text deltas, tool
    steps) and finally `result` (status, the whole `response` text and the
    token `usage`). The final report sits inside `response` as an escaped
    JSON string, so it is read from there rather than from the raw lines.
    """
    model, result = "", {}
    for line in output.splitlines():
        if not line.startswith("{") or '"event"' not in line:
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("event") == "init" and isinstance(ev.get("init"), dict):
            model = str(ev["init"].get("model") or model)
        elif ev.get("event") == "result" and isinstance(ev.get("result"), dict):
            result = ev["result"]
    return model, result


NEXT_TASK_REQUEST_TEMPLATE = (
    "When you finish a task, mark its checklist item complete in the project's STATUS.md "
    "(`- [x]` with the date); never delete a checklist line, and never leave a bare text "
    "line under a group heading: details go indented under a task. "
    "Then compare the other unchecked tasks there with what you just did: tick any your work "
    "finished, made obsolete or duplicated, with the date and a short reason (for example "
    "`- [x] [AP-03] YYYY-MM-DD Obsolete: covered by AP-02`), instead of deleting it, and fix "
    "dependencies your work made wrong. Leave {owner_tag} tasks and tasks unrelated to your work "
    "alone, and list each such change in your report as a \"Map:\" bullet under \"Changes:\". "
    "Prefix owner-only actions with {owner_tag}. Find links in tasks.json or on GitHub yourself. "
    "Prepare the first unchecked agent task under ## Next so an agent can do it independently. Reuse or add "
    "a short title and an indented description of the work and how to check it. "
    "A provisional draft is fine. Set the front matter next field to that title. "
    "If that task must be done in another repository, add a line `Repo: <owner/repo>` to its "
    "description. If this task belongs in another repository, say so in your report instead "
    "of changing files outside this one."
)
NEXT_TASK_REQUEST = NEXT_TASK_REQUEST_TEMPLATE.format(owner_tag=DEFAULT_OWNER_TAG)

RECOMMEND_REQUEST = (
    "In that description add one line `Recommended: <agent>, <model>, <effort>` naming the "
    "agent, model and reasoning effort that fit that next task best: cheaper, faster models "
    "for simple and well-defined work; stronger models and more effort for complex, risky or "
    "design work. Leave out the model or the effort to use the tool's default. "
    "Choose from what this computer offers: {choices}."
)


def next_task_request(choices: str = "", *, owner_tag: str = DEFAULT_OWNER_TAG) -> str:
    """The next-task instructions, with the recommendation line when choices are known."""
    base = NEXT_TASK_REQUEST_TEMPLATE.format(owner_tag=normalize_owner_tag(owner_tag))
    if not choices:
        return base
    return f"{base} {RECOMMEND_REQUEST.format(choices=choices)}"


SUMMARY_REQUEST = (
    "Finish with a report for the owner, in the language required by the project's "
    "instructions or otherwise in the language of the task. Explain in plain language "
    "what you accomplished or found, how and why, what you actually verified and the "
    "results, any problems you ran into, and anything the owner needs to know or do "
    "next. Use clean labeled sections: \"Summary:\" (one sentence), \"Changes:\" "
    "(short bullets of what changed and why), \"Checks:\" (the checks you ran and "
    "their results), and \"Next:\" (only if the owner needs to decide or do something). "
    "If visual proof helps review the result (e.g. UI before/after screenshots, game "
    "renders, or charts), save PNG/JPEG/WebP images in `.baton-artifacts/` inside this "
    "worktree (Baton collects and removes that folder before committing so images are "
    "never pushed to git) and list them under \"Artifacts:\" as `filename.png | short caption`. "
    "Include no secrets. Put BATON_SUMMARY_BEGIN on its own line before the report and "
    "BATON_SUMMARY_END on its own line after it."
)


def extract_summary(output: str, marker: str = "BATON_SUMMARY", *, after: str = "") -> str:
    # Some CLIs colour their output. Ignore incomplete reports and echoed instructions.
    output = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output)
    if after:
        # A CLI can echo the task prompt. Only the rating after the final report counts.
        sections = re.split(rf"(?m)^[^\S\n]*{re.escape(after)}[^\S\n]*$", output)
        if len(sections) < 2:
            return ""
        output = sections[-1]
    report = None
    last = ""
    for line in output.splitlines():
        if line.strip() == f"{marker}_BEGIN":
            report = []
        elif line.strip() == f"{marker}_END":
            if report:
                last = "\n".join(report).strip() or last
            report = None
        elif report is not None:
            report.append(line)
    return last


REVIEW_PROMPT = """You are reviewing work that another AI agent ({author}) did for the task
below in the repository {repo}, before it is merged. This folder is a git
worktree on the branch `{branch}`; the work is the commits on top of
`origin/{base}` (see `git log origin/{base}..HEAD` and `git diff origin/{base}...HEAD`).{start_note}

Rules:
- First read the repository's AGENTS.md or CLAUDE.md and STATUS.md, and follow them.
- Check that the change does what the task asked and only that, that it is
  correct, that tests cover it and pass (run the project's tests if you can),
  that nothing unsafe was added (secrets, credentials, destructive commands)
  and that STATUS.md was updated as the rules say.
- If you find problems you can fix safely, fix them in this folder, keeping
  the fixes small, and run the tests again.
- If the work should not be merged and you cannot fix it safely, change
  nothing and explain why.
- Do NOT commit, push, switch branches or rewrite history: Baton commits your
  fixes and merges the pull request only if you allow it.
- Finish with a review for the owner, in the language required by the
  project's instructions or otherwise in the language of the task. Its first
  line must be exactly one of: "Verdict: APPROVE" (ready, nothing changed),
  "Verdict: FIXED" (you fixed problems: list them) or "Verdict: BLOCK" (do
  not merge: say why). Then say what you checked and the results. Put
  BATON_REVIEW_BEGIN on its own line before the review and BATON_REVIEW_END
  on its own line after it.

Task: {title}

{details}
"""

# Docker Desktop started from inside an agent's process tree dies with it: Baton
# closes the agent's Job Object (KILL_ON_JOB_CLOSE) when the agent exits, and an
# update of the Claude desktop app ends its tree too. Such a Docker also cannot
# remove its stale AF_UNIX sockets and then fails to start (2026-12-03 and
# 2026-12-04). A scheduled task starts it outside every tree. See docs/docker-start.md.
DOCKER_RULE = (
    "If you need Docker and it does not answer, never start Docker Desktop yourself "
    "(no Start-Process, start, \"Docker Desktop.exe\" or `docker desktop start`): it would "
    "die when you finish. On the owner's Windows PC start it only with "
    "`schtasks /run /tn \"Docker Desktop\"` and wait up to 3 minutes for `docker version`. "
    "If it still fails, or the error says \"The file cannot be accessed by the system\", "
    "do not rename or delete Docker's folders: stop and report it."
)

PROMPT = """You are working on the task below for the repository {repo}.
Baton created this folder for you: a git worktree of {repo} on the new branch
`{branch}`, based on `{base}`.{start_note} You are not in the owner's own working folder.

Rules:
- First read the repository's AGENTS.md or CLAUDE.md and STATUS.md, and follow them.
- Do the task. Keep the change focused on it.
- Update STATUS.md as the repository's rules say (updated_by: {agent}).
- {next_task_request}
- Do NOT commit, push, switch branches or rewrite history: when you finish,
  Baton commits everything in this folder and opens a pull request.
- If the task is unclear, needs secrets, or would need anything destructive or
  outside this folder, stop and explain why instead of doing it.
- {docker_rule}
- {progress_rule}
- {summary_request}

Task: {title}

{details}
"""

PROGRESS_RULE = 'Prefix progress updates with "Progress:".'


FOLDER_SUMMARY_REQUEST = (
    "Finish with a report for the owner, in the language of the task. Explain in plain "
    "language what you did or found, what you actually verified, any problems you ran "
    "into, and anything the owner needs to know or do next. Use clean labeled sections: "
    "\"Summary:\" (one sentence), \"Changes:\" (every file you created, changed, moved or "
    "deleted, and every program you started or left open), \"Checks:\" (the checks you ran "
    "and their results), and \"Next:\" (only if the owner needs to decide or do something). "
    "Include no secrets. Put BATON_SUMMARY_BEGIN on its own line before the report and "
    "BATON_SUMMARY_END on its own line after it."
)

FOLDER_PROMPT = """You are working on the task below directly in a folder on the owner's computer:
{path}
This is the owner's own folder, not a copy. It is not a git repository and nothing
here can be undone: every file you create, change or delete stays that way.

Rules:
- Do the task and only the task. Leave every file it does not need exactly as it is.
- Never delete, overwrite or move a file unless the task asks for that file.
  When in doubt, stop and ask in your report instead.
- Do not create a git repository here and do not commit anything.
- If the task is unclear, needs secrets or passwords, or needs something risky that
  it does not ask for, stop and explain why instead of doing it.
- {docker_rule}
- Prefix progress updates with "Progress:".
- {summary_request}

Task: {title}

{details}
"""


def build_folder_prompt(task: Task, path: Path | str) -> str:
    return FOLDER_PROMPT.format(path=path, title=task.title, summary_request=FOLDER_SUMMARY_REQUEST,
                                docker_rule=DOCKER_RULE, details=task.details or "(no more details)")


def available_agents(
    *,
    local_model: str,
    claude_bin: Callable[[], str | None] = find_claude,
    codex_bin: Callable[[], str | None] = find_codex,
    agy_bin: Callable[[], str | None] = find_agy,
    opencode_bin: Callable[[], str | None] = find_opencode,
) -> dict[str, str]:
    """agent -> "" if usable, else the reason it isn't."""
    out = {}
    out["claude-code"] = "" if claude_bin() else "Claude Code CLI not found"
    codex = codex_bin()
    out["codex"] = "" if codex else "Codex CLI not found"
    out["gemini"] = "" if agy_bin() else "Antigravity CLI (agy) not found"
    out["opencode"] = "" if opencode_bin() else "OpenCode CLI not found"
    out["local"] = ("" if (codex and local_model)
                    else "set BATON_LOCAL_MODEL (and install Ollama or LM Studio)")
    return out


def format_model_choices(
    availability: dict[str, str],
    *,
    catalog_fn: Callable[[str], dict] = catalog,
    opencode_models_fn: Callable[[], list[str]] = opencode_models,
) -> str:
    """Agents and models available here, for the next-task recommendation."""
    parts = []
    for agent, reason in availability.items():
        if reason:
            continue
        if agent in ("claude-code", "codex", "gemini"):
            models = [f"{m} ({'/'.join(v['efforts'])})" if v["efforts"] else m
                      for m, v in catalog_fn(agent).items()]
            parts.append(f"{agent}: {'; '.join(models)}" if models else agent)
        elif agent == "opencode":
            models = opencode_models_fn()[:20]
            parts.append(f"opencode: {', '.join(models)}" if models else "opencode")
        else:
            parts.append(agent)
    return " | ".join(parts)


def start_note(task: Task) -> str:
    """GN-86: say that the worktree already holds an open PR's work, so the agent
    builds on it instead of redoing it ("" for a task that starts from its base)."""
    if not task.start_from or task.start_from.startswith("commit:"):
        return ""
    if task.start_from.startswith("interrupted:"):
        return ("\nIt continues an earlier run of this task that stopped when Baton restarted"
                " or the PC slept: that run's branch and the files it had changed (uncommitted,"
                " see `git status`) are already in this worktree. Check them and carry on from"
                " there instead of starting over.")
    whose = ("the earlier task this one follows up" if is_task_branch(task.start_from)
             else "an open pull request the owner asked you to work on")   # GN-162
    return (f"\nIt starts from the head of the still-open pull request branch `{task.start_from}`"
            f" ({whose}), so that work is already here; your pull"
            f" request targets `{task.base}` and will include it.")


def review_start_note(task: Task) -> str:
    """GN-86: the commits of the open PR this follow-up started from were already
    there; the reviewer judges only what this task added on top of them."""
    if not task.start_from or task.start_from.startswith(("commit:", "interrupted:")):
        return ""
    whose = "the earlier task's pull" if is_task_branch(task.start_from) else "the pull"   # GN-162
    return (f"\nThe commits of `origin/{task.start_from}` belong to {whose}"
            f" request, still open: review this task's work with"
            f" `git diff origin/{task.start_from}...HEAD`.")


def build_prompt(task: Task, *, choices: str = "", owner_tag: str = DEFAULT_OWNER_TAG, say: str = "", keys: str = "") -> str:
    """`say`: how the agent runs `baton` when its task has an outbox (AO-03), else "".
    `keys`: the line on the project's keys it has (HX-140, `project_secrets.rule`), else ""."""
    return PROMPT.format(
        progress_rule=(prompt_rule(say) if say else PROGRESS_RULE) + keys,
        repo=task.repo,
        branch=task.branch,
        base=task.base,
        start_note=start_note(task),
        agent=task.agent,
        title=task.title,
        summary_request=SUMMARY_REQUEST,
        docker_rule=DOCKER_RULE,
        next_task_request=next_task_request(choices, owner_tag=owner_tag),
        details=task.details or "(no more details)",
    )


RESUME_PROMPT = """This is a follow-up of the task you worked on earlier in this session, for the
repository {repo}. Baton now runs you in a new folder, {folder}: a git worktree of
{repo} on the new branch `{branch}`, based on `{base}`.{start_note}
Work only in this folder. The folder of the earlier run is no longer yours, even where
this conversation names its paths.

The rules of the earlier task still hold:
- Do the follow-up below. Keep the change focused on it.
- Update STATUS.md as the repository's rules say (updated_by: {agent}).
- {next_task_request}
- Do NOT commit, push, switch branches or rewrite history: when you finish,
  Baton commits everything in this folder and opens a pull request.
- If the follow-up is unclear, needs secrets, or would need anything destructive or
  outside this folder, stop and explain why instead of doing it.
- {docker_rule}
- {progress_rule}
- {summary_request}

Follow-up: {title}

{instruction}
"""


def build_resume_prompt(task: Task, folder: Path | str, instruction: str, *, choices: str = "",
                        owner_tag: str = DEFAULT_OWNER_TAG, say: str = "", keys: str = "") -> str:
    """AO-02: what a resumed session gets: where it now is, the rules, and only the new
    instruction (the original task and its summary are already in the session)."""
    return RESUME_PROMPT.format(
        repo=task.repo, folder=folder, branch=task.branch, base=task.base, start_note=start_note(task),
        agent=task.agent, next_task_request=next_task_request(choices, owner_tag=owner_tag),
        docker_rule=DOCKER_RULE, progress_rule=(prompt_rule(say) if say else PROGRESS_RULE) + keys,
        summary_request=SUMMARY_REQUEST, title=task.title, instruction=instruction or "(no more details)",
    )


def build_resume_cmd(
    task: Task,
    session_id: str,
    *,
    claude_bin: Callable[[], str | None] = find_claude,
    codex_bin: Callable[[], str | None] = find_codex,
) -> list[str]:
    """AO-02: the command that resumes `session_id`, with the task's usual full
    permissions; the prompt goes on stdin. Only for Claude Code and Codex, never for an
    untrusted task (it has no limited resume here). `codex exec resume` has no `-C`
    or `--color`: it works in the process's folder (checked on codex-cli 0.171.0)."""
    if task.untrusted or task.agent not in ("claude-code", "codex"):
        raise ValueError("Only a trusted Claude Code or Codex task resumes a session.")
    if task.agent == "claude-code":
        cmd = [claude_bin() or "claude", "-p", "--dangerously-skip-permissions"]
        if task.model:
            cmd.extend(["--model", task.model])
        if task.effort:
            cmd.extend(["--effort", task.effort])
        return cmd + ["--resume", session_id]
    cmd = [codex_bin() or "codex", "--search", "exec", "resume", "--dangerously-bypass-approvals-and-sandbox"]
    if task.model:
        cmd.extend(["-m", task.model])
    if task.effort:
        cmd.extend(["-c", f"model_reasoning_effort={json.dumps(task.effort)}"])
    return cmd + [session_id, "-"]


def build_agent_cmd(
    task: Task,
    wt: Path,
    *,
    prompt_fn: Callable[[Task], str],
    local_provider: str,
    restricted: bool = False,
    claude_bin: Callable[[], str | None] = find_claude,
    codex_bin: Callable[[], str | None] = find_codex,
    agy_bin: Callable[[], str | None] = find_agy,
    opencode_bin: Callable[[], str | None] = find_opencode,
) -> list[str]:
    """The agent's command line (a list: no shell ever parses it).

    Tasks by Claude Code, Codex and Gemini run with full permissions;
    `restricted` (reviews) keeps Claude Code in `auto` mode and Codex in
    its sandbox. OpenCode and local AI are always limited.

    An untrusted task (GitHub task inbox, GN-202/GN-206) is always restricted,
    whoever asks: Claude Code gets `auto` mode, never
    `--dangerously-skip-permissions`, and Gemini, which has no limited task
    mode, is refused.
    """
    if task.untrusted:
        if task.agent == "gemini":
            raise ValueError("An untrusted task never runs Gemini: it has no limited mode.")
        restricted = True
    if task.agent == "opencode":
        # The prompt goes as the message argument (opencode.exe directly, no shell).
        return [opencode_bin() or "opencode", "run", "--standalone", "--auto", "--agent", "baton",
                "-m", task.model, "--title", f"Baton {task.id}", prompt_fn(task)]
    if task.agent == "gemini":
        # agy.exe directly (never a .cmd), the prompt as the -p argument.
        cmd = [agy_bin() or "agy", "-p", prompt_fn(task), "--output-format", "stream-json",
               "--dangerously-skip-permissions"]
        if task.model:
            cmd.extend(["--model", task.model])
        if task.effort:
            cmd.extend(["--effort", task.effort])
        return cmd
    if task.agent == "claude-code":
        mode = ["--permission-mode", "auto"] if restricted else ["--dangerously-skip-permissions"]
        cmd = [claude_bin() or "claude", "-p", *mode]
        if task.model:
            cmd.extend(["--model", task.model])
        if task.effort:
            cmd.extend(["--effort", task.effort])
        return cmd
    codex = codex_bin() or "codex"
    if task.agent == "codex" and not restricted:
        # No sandbox and no approvals: network and live web search included.
        cmd = [codex, "--search", "exec", "--dangerously-bypass-approvals-and-sandbox",
               "--color", "never", "-C", str(wt)]
        if is_folder_task(task):
            cmd.append("--skip-git-repo-check")   # Codex refuses a folder without git otherwise
    else:
        cmd = [codex, "exec", "-s", "workspace-write", "--color", "never", "-C", str(wt)]
    if task.agent == "local":
        cmd[2:2] = ["--oss", "--local-provider", local_provider, "-m", task.model]
    elif task.agent == "codex":
        if task.model:
            cmd.extend(["-m", task.model])
        if task.effort:
            cmd.extend(["-c", f"model_reasoning_effort={json.dumps(task.effort)}"])
    return cmd + ["-"]
