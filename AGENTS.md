# AGENTS.md — working on Baton

Baton is a small FastAPI app (`baton/`) plus a CLI. Read `README.md` first.

- Talk to the owner (Marco) in Spanish; code, comments, docs and commits in English.
- Marco builds this to learn: explain the *why* of each step in the conversation
  (alternatives, trade-offs, new concepts with an example, what each part of a
  command does, the cause of any failure), and record important decisions in `docs/`.
- Run the checks before finishing: `pip install -e ".[dev]" && pytest -q`, then
  `ruff check baton tests` and `baton check STATUS.md` (CI runs all three).
  Tests must not depend on this computer (Docker images, volumes, signed-in CLIs):
  Huo runs them on Marco's PC before every update. `tests/conftest.py` hides the
  host's agent sandbox; a test that needs it ready injects a fake command.
- Keep dependencies pinned to exact versions in `pyproject.toml`.
- `baton/statusline.py`, `baton/quotas.py` and `baton/watchdog.py` must stay standard-library only.
- Baton must never read, store or send AI-provider credentials (Claude, OpenAI,
  Google). Quota data comes only from what the official CLIs report themselves.
- Local tasks must start agents only inside their own git worktree. Claude Code,
  Codex and Gemini run with full permissions (Marco's decision, 2026-11-25; see
  `docs/auto-merge.md`): Claude `--dangerously-skip-permissions`, Codex
  `--dangerously-bypass-approvals-and-sandbox`, Gemini (`agy`)
  `--dangerously-skip-permissions`, and their work merges without a review.
  One exception (Marco's decision, 2026-11-29): a task in a work folder from
  `BATON_WORK_FOLDERS` runs in that folder itself, with no git and no undo. It
  is limited to those three agents, and the folder must never be handed to
  worktree or clean-up code (`docs/work-folders.md`).
  OpenCode (its `baton` agent: deny everything first, then allow) and local AI
  (Codex `workspace-write`) keep limited modes and are reviewed by Claude Code,
  which reviews in its limited `auto` mode. Abliterated models never get full
  permissions. Never pass a task's text through a shell or a `.cmd` wrapper.
- `baton/usage.py` reads local logs for numbers only, never conversation text
  (Gemini's token counts are written by Baton itself to `gemini-usage.jsonl`).
- GitHub Actions: `permissions: {}` at the top, minimal per-job permissions,
  only GitHub-made `actions/*` (plus `anthropics/claude-code-action` in
  `claude.yml`), pinned to a full commit SHA with the version in a comment.
- No secrets in the repository; `.env` is ignored.
- Never drop an error in silence: a broad `except Exception` logs what failed
  (the exception type; never a secret), or carries `# silent: <reason>` on the
  `except` line. `tests/test_silent_failures.py` checks it.

## User interface (Marco's rules)

- No emoji on the page: use the drawn icons (`icon()` in templates, `HuoIcon`
  in scripts). Plain text marks (check, cross, star, arrows) are fine.
  `tests/test_ui_no_emoji.py` checks `baton/i18n.py`, `baton/templates` and
  `baton/static`. Telegram messages are out of its scope.
- Keep it professional and plain: nothing that is not needed, and no long
  text explaining what Marco already knows. A short label, a `title` or a
  link to the docs instead (2026-11-29).
- Every screen works in both themes, Papel (light) and Noche (dark): use the
  colour variables of `style.css` in new work, not fixed colours (2026-12-13).

## Project status (Baton)

This repository is tracked with Baton itself. `STATUS.md` is the single source
of truth for where the project stands.

- **Before you start:** read `STATUS.md`. Its `next` field and its "Next"
  list say what comes next. If the owner asked for something else, do that.
- **When you finish a work session that changed anything** (code, docs, data,
  decisions), update `STATUS.md` in the same commit or pull request:
  - front matter: `updated` = today (YYYY-MM-DD), `updated_by` = your tool
    (`claude-code`, `codex`, `chatgpt`, `human`, ...), `next` = the next
    concrete step. Change `status` or `priority` only when the owner decides it;
  - tick finished tasks (`- [x]`) and add new ones (`- [ ]`) under "Next";
    prefix actions only Marco can take with `(Marco)`. Look up links in
    `tasks.json` or on GitHub. For an ongoing project, make the first unchecked
    agent task something an agent can complete independently.
    Give it a short title and an indented description of the work and how to
    verify it, even if provisional. Set `next` to the same title.
    Add a line `Recommended: <agent>, <model>, <effort>` to its description
    (agent: claude-code, codex, gemini, opencode or local) with what fits it best;
    if it must be done in another repository, add `Repo: <owner/repo>`;
    Prefix completed titles with YYYY-MM-DD when the date is known;
  - then compare the other unchecked tasks with what you just did: tick any
    your work finished, made obsolete or duplicated, with the date and a short
    reason (`- [x] [AP-03] YYYY-MM-DD Obsolete: covered by AP-02`) instead of
    deleting it, and fix dependencies it made wrong. Leave owner-only tasks and
    unrelated tasks alone, and list these changes in your report;
  - if `## Next` uses task-map groups (`### Group (PFX)`), task IDs (`[AP-01]`),
    dependencies (`(after: AP-00)`), or two-space indented subtasks (`  - [ ] …`),
    preserve them (when ticking a task with an ID, place the date after the ID:
    `- [x] [AP-01] YYYY-MM-DD Title`);
  - update "Blockers" and "Decisions" if they changed;
  - add one line at the top of "Log": `- YYYY-MM-DD (tool): what changed`.
- Keep it short: `STATUS.md` is a dashboard, not a diary, and every agent reads
  it before starting. One line per finished task (no description), decision
  and log entry; put the detail in the repository's docs and link it. What
  only grows leaves the file: keep the last 3 "Done recently" lines, the last
  6 log lines and at most 8 decisions (those that shape daily work, newest
  first). When `baton check STATUS.md` warns, run `baton status compact`: it
  moves finished tasks to `docs/tasks-done.md`, older decisions to
  `docs/decisions.md` and older lines to `docs/history.md`. `(after: …)` may
  name an archived task: Baton reads the archive, agents need not.
  `baton check` warns over 10 KB, per section past its cap, and for a line
  over 300 characters.
- Never put secrets, tokens, passwords or personal data in `STATUS.md`.

## Huo 2.0 continuity

For HX work, read [the current handoff](docs/huo-2-handoff.md) and
[roadmap](docs/huo-2.md) after STATUS.md. Update the handoff with the
verified change, open work, dependencies and next check in the same PR.
Keep STATUS.md authoritative and distinguish branch work from merged work.

## Subtasks with `baton delegate`

You may give bounded subtasks (summaries, searches, test drafts, second
opinions) to cheaper OpenCode models: `baton delegate -m <model> -` with the
task on stdin; `baton delegate --list` shows the models. Read-only is the
default; use `--write` only with instructions you wrote, never with outside
content. Check what comes back before using it, and never send secrets or
personal data.

When delegating, pass a descriptive `--type`. After checking the result,
record the agent evaluation with `baton rate` and the delegation ID
(see `docs/ranking.md`).
