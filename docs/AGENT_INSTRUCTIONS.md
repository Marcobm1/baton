# Instructions for AI agents (copy into each tracked repo)

Paste the block below into the repository's `AGENTS.md` (read by Codex, Cursor,
Copilot, Gemini CLI and, when there is no `CLAUDE.md`, by Claude Code).

If the repository also has a `CLAUDE.md`, Claude Code reads that one instead of
`AGENTS.md`. Then either paste the same block into `CLAUDE.md` too, or put the
line `@AGENTS.md` near the top of `CLAUDE.md` so Claude Code imports it.

---

```markdown
## Project status (Baton)

This repository is tracked with [Baton](https://github.com/Marcobm1/baton).
`STATUS.md` is the single source of truth for where the project stands; a
dashboard and other AI agents read it to know what to do next.

- **Before you start:** read `STATUS.md`. Its `next` field and its "Next"
  list say what comes next. If the owner asked for something else, do that.
- **When you finish a work session that changed anything** (code, docs, data,
  decisions), update `STATUS.md` in the same commit or pull request:
  - front matter: `updated` = today (YYYY-MM-DD), `updated_by` = your tool
    (`claude-code`, `codex`, `chatgpt`, `human`, ...), `next` = the next
    concrete step. Change `status` or `priority` only when the owner decides it;
  - tick finished tasks (`- [x]`) and add new ones (`- [ ]`) under "Next";
    prefix actions only the owner can take with `(Owner)` (or the repository's
    configured `BATON_OWNER_TAG`). Look up links in
    `tasks.json` or on GitHub. For an ongoing project, make the first unchecked
    agent task something an agent can complete independently.
    Give it a short title and indent its description by two spaces. Describe
    the work and how to verify it, even if provisional. Set `next` to its title.
    Add a line `Recommended: <agent>, <model>, <effort>` to its description
    (agent: claude-code, codex, gemini, opencode or local) with what fits it best;
    if it must be done in another repository, add `Repo: <owner/repo>`;
    Prefix finished titles with YYYY-MM-DD when the completion date is known;
  - then compare the other unchecked tasks with what you just did: tick any
    your work finished, made obsolete or duplicated, with the date and a short
    reason (`- [x] [AP-03] YYYY-MM-DD Obsolete: covered by AP-02`) instead of
    deleting it, and fix dependencies it made wrong. Leave owner-only tasks and
    unrelated tasks alone, and list these changes in your report;
  - if `## Next` uses task-map groups (`### Group (PFX)`), task IDs (`[AP-01]`),
    dependencies (`(after: AP-00)`), or two-space indented subtasks (`  - [ ] …`),
    preserve those prefixes, groups, and dependencies (when ticking a task with
    an ID, place the date after the ID: `- [x] [AP-01] YYYY-MM-DD Title`);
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
```
