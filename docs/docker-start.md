# Starting Docker Desktop outside the agents

Decided 2026-12-04 (owner's approval) after Docker Desktop 4.75 failed to start twice.

## What happened

| When (local) | Who started Docker | What ended it |
|---|---|---|
| 2026-12-03 08:57 → 09:04 | The Claude Code agent of task HU-13 ("Docker was not running; I started it myself") | Baton closed the agent's Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, `baton/proc.py`) when the agent exited |
| 2026-12-03 10:16 → 2026-12-04 02:37 | A Claude desktop session through Desktop Commander | The Claude desktop app closed at 02:37:23 to auto-update; Docker's backend log stops at 02:37:43 |

Both times the backend log ends with no shutdown lines, and the next start failed with
`initializing Inference manager: ... remove ...\Docker\run\dockerInference: The file cannot be
accessed by the system` (the same for `docker-secrets-engine\engine.sock`).

What the tests on 2026-12-04 showed:

- A Docker started from inside the Claude desktop tree could not delete its own socket files
  even after a clean `docker desktop stop` (error 1920). The same files were removed without
  trouble by a Docker started from a scheduled task. So the start failure depends on where
  Docker was started from, which matches Claude Code issue #76383 (AF_UNIX sockets of
  processes started inside a Claude Code tree on Windows).
- An ordinary AF_UNIX socket created and deleted by the same process works anywhere, and
  killing its owner abruptly does not make it undeletable. We have not found the exact
  Windows mechanism.
- `rm` from WSL removes the stale files under `%LOCALAPPDATA%\Docker`; WSL cannot see
  `%LOCALAPPDATA%\docker-secrets-engine`.
- Docker's own "start at login" was disabled in Windows' Startup apps, so after a reboot
  Docker was off and agents started it themselves.

## The rule

1. Docker Desktop starts with Windows login (`AutoStart` in its settings and its Startup entry on).
2. A scheduled task `Docker Desktop` (on demand, no time limit, interactive user) starts it
   outside every process tree: `schtasks /run /tn "Docker Desktop"`. Its parent is then the
   Task Scheduler service, not an agent, Baton or the Claude app.
3. Agents never start Docker any other way (`DOCKER_RULE` in `baton/agents.py`, added to every
   task and work-folder prompt; also in `~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`).
   If it still fails they stop and report; they do not rename or delete Docker's folders.

## If it fails anyway

Quit Docker Desktop, then try in this order: start it with the scheduled task (it may remove the
stale sockets itself); remove the files under `%LOCALAPPDATA%\Docker\run` from WSL; as a last
resort rename `%LOCALAPPDATA%\Docker\run` and `%LOCALAPPDATA%\docker-secrets-engine`.
