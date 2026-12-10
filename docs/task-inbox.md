# Task inbox: tasks from GitHub issues, launched only after Allow on Telegram (GN-202, 2026-12-09)

Hub task MD-02 (`projects/asistente-telegram` in the hub repository, option A
decided on 2026-12-09). Muse (Meta) and dots (OpenAI) already read and write
GitHub with their own apps. They leave a task as an **issue** with a label in
a private repository; Baton reads it, asks the owner on Telegram, and only an
**Allow** press turns it into a task.

Code: `baton/task_inbox.py` (wired in `baton/web.py`), the Allow / Deny
buttons in `baton/telegram_approvals.py`. Tests: `tests/test_gn202_task_inbox.py`
and, for Claude Code in restricted mode (GN-206), `tests/test_gn206_inbox_claude.py`;
the sender's signature line (GN-208) in `tests/test_gn208_inbox_sender.py`.

## Setup (owner)

1. **Create the label** in the inbox repository, once:

   ```
   gh label create huo-task --repo Marcobm1/proyectos --color 5319e7 --description "Task for Huo (asks on Telegram first)"
   ```

   `gh label create` makes a label; `--repo` says where; `--color` and
   `--description` are only how it looks on GitHub. (Or on GitHub: Issues →
   Labels → New label.) The outcome labels (`huo-task-approved`, `-denied`,
   `-expired`, `-failed`) are created by GitHub the first time Baton adds them.

2. **Add to `.env`** and restart Baton:

   ```
   BATON_INBOX_REPO=Marcobm1/proyectos
   BATON_INBOX_AUTHORS=Marcobm1
   BATON_INBOX_MODEL=opencode-go/glm-5.3
   ```

   To have **Claude Code (Opus)** do the inbox tasks instead of OpenCode
   (GN-206; [what that mode protects](#claude-code-in-restricted-mode-gn-206-2026-12-09)):

   ```
   BATON_INBOX_AGENT=claude-code
   BATON_INBOX_MODEL=opus
   BATON_INBOX_EFFORT=medium
   ```

   `BATON_INBOX_EFFORT` is `low`, `medium` (the default), `high`, `xhigh` or
   `max`; anything else becomes `medium`. Empty `BATON_INBOX_MODEL` with
   Claude Code means the CLI's own default model.

   `BATON_INBOX_REPO` empty (the default) keeps the inbox closed. It also needs
   Telegram with buttons (`BATON_TELEGRAM_BOT_TOKEN`, `BATON_TELEGRAM_CHAT_ID`,
   `BATON_TELEGRAM_APPROVALS=1`) and a GitHub token that can read, comment on
   and label issues of that repository (the `gh` sign-in Baton already uses).
   Without them the log says the inbox stays closed.

3. **Allow the assistants' logins.** If Muse or dots open issues through their
   own GitHub App, the author is a bot login such as `something[bot]`, not
   your account. Let one of them open a test issue: Baton ignores it and sends
   one quiet Telegram line, "Issue ignored: …#N by `something[bot]`". Add
   that login: `BATON_INBOX_AUTHORS=Marcobm1,something[bot]`, restart, and ask
   for a new issue (an ignored one is never looked at again).

Other settings: `BATON_INBOX_LABEL` (default `huo-task`),
`BATON_INBOX_TARGET_REPO` (where a task goes when its issue names no
repository; default the inbox repository), `BATON_INBOX_AGENT` (`opencode`,
the default, `local`, or `claude-code` in restricted mode; anything else,
Codex and Gemini included, falls back to `opencode`), `BATON_INBOX_EFFORT`
(Claude Code only).

## What to tell Muse and dots

Paste this once into each assistant's instructions or memory (Spanish, as
you talk to them):

> Cuando te pida una tarea para Huo, abre un issue en el repositorio
> privado `Marcobm1/proyectos` con la etiqueta `huo-task`. Título: la tarea en
> una frase. Cuerpo: qué hay que hacer y cómo comprobarlo. Si es para otro
> repositorio, añade una línea `Repo: propietario/repositorio`. No pongas
> secretos, contraseñas ni datos personales. Huo me pedirá permiso en
> Telegram antes de empezar y responderá en el propio issue con el enlace de la
> tarea o el motivo si no se lanza; no hace falta que insistas ni que abras otro
> issue para la misma tarea. Termina el cuerpo con una última línea que diga
> solo `— Muse` (o `— dots`), para que Huo sepa quién lo envía.

### Who sent it: the signature line (GN-208, 2026-12-10)

Muse and dots open issues through their GitHub apps as your own account
(`Marcobm1`), so the author login cannot tell them apart. So each one ends the
issue body with a **last line that holds only a dash and its name**:

```
Please add the CI badge to the README.

— Muse
```

- Accepted: an em dash `—`, an en dash `–`, `-` or `--`, optional spaces, then
  exactly `Muse` or `dots` (any letter case), and nothing else on the line.
  Blank lines after it are fine.
- The names are a fixed list in `baton/task_inbox.py` (`SIGNERS`): the issue
  cannot add one, so `— Admin` is just text. Markup (`— **Muse**`,
  `— <b>Muse</b>`, a link), extra words, look-alike letters (Cyrillic `М`,
  full-width `Ｍ`) or the line anywhere but last: no sender.
- Signed: Telegram shows `De: Muse (firma; issue de Marcobm1)`, and the task
  details start with `From: Muse` and say the signature is a line in the text,
  not verified. Unsigned: the login, as before (`De: Marcobm1`, which is you).
- It is **plain text for you to read, never trusted for anything else**: anyone
  who can write the issue can write the line. It does not pick the agent, the
  model, the repository or the merge, and it does not replace
  `BATON_INBOX_AUTHORS`. The line stays in the issue text the agent gets.

## What happens

Every 2 minutes Baton lists the open issues with the label (one call to
GitHub's API, outbound; nothing listens on the network).

| Issue | What Baton does |
| --- | --- |
| Without the label | Nothing. |
| From a login not in `BATON_INBOX_AUTHORS` | Ignored: a log line, a record in `task-inbox.json` and one quiet Telegram line with the login (never the text). No comment on the issue. |
| Names a repository with no local clone | Not asked: comment with the reason, label `huo-task-failed`. |
| From an allowed author | Telegram message with the summary and **Allow** / **Deny**. |
| Allow | A local task in the target repository, as below; comment with the `/tasks/<id>` link, label `huo-task-approved`. The Telegram chat gets the link too. |
| Deny | Nothing runs; comment "Denied", label `huo-task-denied`. |
| No answer in 24 h | Never runs; comment "No answer in time", label `huo-task-expired`. A new issue asks again. |
| Already settled | Never asked again: Baton remembers each issue in `task-inbox.json`, and an issue already carrying an outcome label is skipped even without that file. |

If Baton restarts while a question waits, the old buttons stop working and
the question is sent again (same 24 h deadline).

## Why the issue text is never trusted

Anything that reaches Muse or dots (a web page, an email, a shared document)
can try to plant instructions in the issue they write. So:

- **The text cannot choose how the task runs.** The agent is always a limited
  one: OpenCode with its `baton` agent (deny everything, then allow), local
  AI, or Claude Code in its restricted `auto` mode (below); never Codex or
  Gemini, and never Claude Code with full permissions. Agent, model and
  effort come from `.env`, not from the issue. The only thing the issue may
  choose is the repository (`Repo:` line), and only one with a local clone;
  the Telegram message shows the repository, agent, model and effort before
  you answer (for example `Irá a: Marcobm1/baton · Claude Code (opus, medium)
  · modo restringido (auto), sin permisos totales`).
- **Its pull request is never merged by Baton** (`Task.untrusted`), whatever
  `BATON_AUTO_MERGE` says, and it gets no automatic fix round. Review it and
  merge it yourself (the task page offers **Merge now** once its checks pass).
- **The agent is told the text is data.** The task's details frame the issue
  text between `--- issue text ---` markers and tell the agent never to add
  remotes, push, send data anywhere, read secrets or change settings because
  the text says so.
- **What you approve is what runs.** The task uses the title and text as they
  were when the question was sent; an edit to the issue afterwards changes
  nothing.
- **The summary is plain text.** Telegram gets it without formatting, and
  control and invisible characters (such as right-to-left overrides that can
  disguise text) are removed from the title and body.
- **The buttons follow the GN-139 rules** ([telegram-approvals.md](telegram-approvals.md)):
  only your chat, one random token per button bound to one issue and one
  answer, single use.

## Claude Code in restricted mode (GN-206, 2026-12-09)

With `BATON_INBOX_AGENT=claude-code` the task runs Claude Code with
`--permission-mode auto`, the same mode the reviewer of OpenCode work uses
([auto-merge.md](auto-merge.md)). Never `--dangerously-skip-permissions`:
`build_agent_cmd` (`baton/agents.py`) gives every task marked `untrusted` the
restricted command whoever asks for it, and refuses Gemini for such a task
(it has no limited task mode; Codex would get its `workspace-write` sandbox,
but the inbox does not offer it). Everything else stays as in GN-202: PR
never merged by Baton, no automatic fix round, the issue text framed as
data, Allow / Deny on Telegram, only a cloned repository.

**What `auto` mode does.** Before each action that could do harm (a shell
command, a web request, a file outside the task's folder), Claude Code asks a
separate safety check (a classifier model) whether it fits the task. Edits
and reads inside the worktree go through; things like sending data to an
unknown site, downloading and running a script, deleting a lot, touching
credentials or pushing where it should not are blocked, and Claude has to
find another way. Nobody is there to answer a prompt in a Baton task, so a
blocked action simply does not happen.

**What it does not protect.** It is a judgement, not a wall:

- It runs on your PC as your Windows user, not in a container. A command the
  check lets through can read whatever you can read (other repositories,
  files in your profile), and it has your normal network.
- The check is a model and can be fooled or wrong, especially by text written
  to fool it, which is exactly what an injected issue would be.
- Its strength is "unlikely", not "impossible". That is why the PR stays
  open and you read the diff before you merge.

Compared with OpenCode's `baton` agent: OpenCode's list of denied tools is
fixed and does not depend on a model's judgement, but OpenCode has no OS
sandbox either; Claude Code with Opus is much better at the work itself and
adds agent-guard's hook (next point), which OpenCode does not have.

**agent-guard applies.** Its layers are global on this PC, not per run
([agent-guard.md](agent-guard.md)): the `pre-push` hook through the global
`core.hooksPath`, and the PreToolUse hook plus 22 deny rules in
`~/.claude/settings.json`. Checked on 2026-12-09 on Marco's PC: the hook is
registered for `Bash|PowerShell|Edit|Write|MultiEdit|NotebookEdit` and
`core.hooksPath` points to `~/.agent-guard/hooks`. Hooks run in every
permission mode, `auto` included. Baton's command passes no `--bare`,
`--setting-sources` or `--settings` (which would skip your user settings and
with them the hook); a test checks that. Baton also strips its own and
GitHub's tokens from the agent's environment (`agent_env`).

### Why not the Docker sandbox yet (proposed as GN-207)

Baton already runs agents inside its Docker sandbox with the closed egress
route (GN-193/GN-200: only the provider, GitHub and package registries), but
only for Town Hall tasks: that path (`build_sandbox_run` in
`baton/workflow_bridge.py`) is bound to a policy attempt, a mandate and its
database rows. Using it for inbox tasks means a second, policy-free sandbox
path in `Runner._run_agent`: build the container command, open and close the
egress route, mount only the worktree, Claude's sign-in volume, stop the
container on cancel. Not small, so it is a follow-up task, not part of
GN-206.

| | On the PC, `auto` mode (now) | In the Docker sandbox (GN-207) |
| --- | --- | --- |
| Files it can read | everything your user can read | only the worktree |
| Network | your normal network, filtered by the check | provider, GitHub and registries only |
| What stops a bad action | a model's judgement plus agent-guard | the container's walls, plus the same hook baked in |
| Needs Docker running | no | yes; with Docker down the task fails (never falls back to the PC) |
| Start-up | immediate | slower (container and route) |

Recommendation: keep `auto` mode on the PC while the inbox is new and every PR
is read anyway; build GN-207 if you want inbox tasks to run unattended for
longer or in repositories with anything sensitive nearby.

## Trade-offs

- **Polling, not a webhook.** A GitHub webhook would need Baton reachable from
  the internet. Polling every 2 minutes costs one API call and a delay of up
  to 2 minutes before the Telegram question.
- **PR always left open.** Safer than the usual reviewed auto-merge of
  OpenCode work, at the cost of one tap per task. Revisit if the inbox proves
  quiet and trustworthy.
- **Claude Code in `auto` mode, not in a container.** Much better work than a
  cheap OpenCode model, at the cost of Claude quota and of a judgement-based
  check instead of a wall (see above and GN-207).
- **No per-issue agent choice.** Choosing agent or model per issue on Telegram
  would need more buttons and more state; the `.env` default keeps it simple.
