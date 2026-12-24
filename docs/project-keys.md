# Keys of a project (HX-140, 2026-12-24)

A task that has to talk to a payment service, a database or a private registry needs its key. Before this, the ways were to
write it in the task (it stays in the task, in the prompt and in the log) or in a file of the folder (a task works in its own
worktree, where an ignored `.env` does not exist). Now he writes it once, in **Settings → Projects → the project → Keys for its
tasks**, and the tasks of that repository get it as an environment variable, which is where programs look for one.

## What happens with one

1. **Kept.** Windows encrypts it for his user (DPAPI, `CryptProtectData`). In Huo's database there is what came out, tied to its
   repository and its name: moved to another row, or to another computer or account, it does not open.
2. **Given.** When a task starts, its agent gets it in its environment, and the prompt says its name, never its value. The quick
   checks (`.baton/preflight.json`) and his commands that prepare the worktree get it too, because they run the same tests.
3. **Out of sight.** What the agent prints goes through `Hider` before it reaches the log on the disk. So everything that is made
   from the log (the summary, the pull request, a notice) has `[hidden: NAME]`. It knows the value as it is, inside JSON, in an
   address, in base64 and in UTF-16, which is how Windows PowerShell writes a file.
4. **Before a push.** Huo looks in every commit that GitHub does not have yet, and in its message. With a value in one, nothing is
   pushed, and the task says which key and on which local branch it is. A line that takes one away does not count.

## Who gets them

| | |
|---|---|
| Tasks of Claude Code, Codex and Gemini in that repository | yes |
| Tasks of OpenCode and of local AI | no: they work with fewer permissions, and OpenCode's models are of many companies |
| Tasks that came from outside (the GitHub inbox, a webhook) | no: their text is not his |
| Work folders and managed tasks | no |
| What an agent hands on with `baton delegate` | no: the variables are taken out |
| The reviewer | no: it reads the work of another one |
| Conversations | no. They have their [MCP servers](mcp-servers.md); if he wants this there too, it is another piece |

## What is not taken

- **Keys of AI providers**, by their name or by their shape. Huo never keeps one.
- A name that already means something to the programs of the computer (`PATH`, `GIT_…`, `PYTHONPATH`, `NODE_OPTIONS`), and the ones Huo
  takes from every agent (`GITHUB_TOKEN`).
- A value of fewer than 8 characters: hidden in a log, it would hide half of the log. More than one line: a file with a key inside goes in base64.

## What it does not do

- **An agent that has a key can use it**, and what it prints also goes to its own provider and to its own history on this computer.
  That is why the page says to use keys that can be revoked. A test key of the service is better than the real one.
- **It does not stop a program that runs as him.** DPAPI protects a copy: a backup, a stolen disk, another account. A program of
  his user can ask Windows the same as Huo does, and an agent with all permissions is one.
- An agent that changes the value (backwards, or in halves) can get it past the log and the push.

## Why this way

- **DPAPI and not a password of its own:** a password would have to be written at each start, or be kept beside what it protects.
- **DPAPI and not the Credential Manager:** it is the same encryption, and there each key is an entry that any program can list. In the
  database it is with its project.
- **Not in plain text where there is no DPAPI** (Linux, a container): the page says that there is nowhere safe and keeps nothing.
- **A pipe and not a clean-up at the end:** cleaning the log when the task ends would leave the value on the disk if the computer stopped in between.

## Checked

With invented agents and real git (`tests/test_hx140_project_keys.py`), and the encryption with the real Windows. **Not** with the real Claude
Code, Codex or Gemini. By its source, Codex passes variables with KEY, TOKEN or SECRET in their name to its commands unless
`shell_environment_policy.ignore_default_excludes = false` is in his `config.toml`.
