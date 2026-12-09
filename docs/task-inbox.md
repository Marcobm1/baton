# Task inbox: tasks from GitHub issues, launched only after Allow on Telegram (GN-202, 2026-12-09)

Hub task MD-02 (`projects/asistente-telegram` in the hub repository, option A
decided on 2026-12-09). Muse (Meta) and dots (OpenAI) already read and write
GitHub with their own apps. They leave a task as an **issue** with a label in
a private repository; Baton reads it, asks the owner on Telegram, and only an
**Allow** press turns it into a task.

Code: `baton/task_inbox.py` (wired in `baton/web.py`), the Allow / Deny
buttons in `baton/telegram_approvals.py`. Tests: `tests/test_gn202_task_inbox.py`.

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
the default, or `local`; anything else falls back to `opencode`).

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
> issue para la misma tarea.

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
  one: OpenCode with its `baton` agent (deny everything, then allow) or local
  AI, never Claude Code, Codex or Gemini, which run with full permissions.
  The model comes from `.env`, not from the issue. The only thing the issue may
  choose is the repository (`Repo:` line), and only one with a local clone;
  the Telegram message shows it before you answer.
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

## Trade-offs

- **Polling, not a webhook.** A GitHub webhook would need Baton reachable from
  the internet. Polling every 2 minutes costs one API call and a delay of up
  to 2 minutes before the Telegram question.
- **PR always left open.** Safer than the usual reviewed auto-merge of
  OpenCode work, at the cost of one tap per task. Revisit if the inbox proves
  quiet and trustworthy.
- **No per-issue agent choice.** Choosing agent or model per issue on Telegram
  would need more buttons and more state; the `.env` default keeps it simple.
