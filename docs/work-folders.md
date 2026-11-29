# Work folders: tasks without a repository (GN-63, 2026-11-29)

Marco's decision: agents may work in folders that are not repositories, his
whole Desktop to begin with, for jobs on the PC such as opening a program or
exporting something. The chat side is in
[agents-chat.md](agents-chat.md#work-folders-a-chat-outside-any-repository-2026-11-29).
This page is about tasks.

## What is different from a task in a repository

| | Repository | Work folder |
|---|---|---|
| Where the agent works | A new git worktree, a copy | The folder itself |
| Result | Commit, pull request, merge | The files as the agent left them |
| Undo | Close the pull request | None |
| Cancel | The worktree and branch are removed | The agent stops; the folder is left as it is |
| Agents | All five | Claude Code, Codex and Gemini |
| Record | The diff | A list of files created, changed and deleted |

A work folder is listed in `BATON_WORK_FOLDERS` and chosen in the task form
under "Folders without a repository". The form sends its key
(`folder:<name>`), never a path, and the server checks the key against the
list. The form says before sending that there is no branch, pull request or
undo.

## Rules the code keeps

- **The folder is never treated as a worktree.** `Runner._run_in_folder` runs
  no git command and never sets `task.worktree`; the clean-up used after a
  cancel (`discard_worktree`) is never given the folder's path, so no code path
  can remove it.
- **Nothing of Baton's is created in the folder.** The delegation folder that
  repository tasks get (`Ranking.worktree_env`) is skipped, and so is the
  collection of `.baton-artifacts`.
- **Only agents that need no review.** OpenCode and local models are reviewed
  by Claude Code before their work is accepted, and a review needs a diff. A
  folder has none, so they are refused there, in the form and again in the
  runner.
- **One task at a time per folder**, as with a repository.
- **Not for map tasks or cloud tasks.** Both need a repository.
- **Its own prompt** (`FOLDER_PROMPT`): the folder is the owner's own and
  nothing can be undone; touch only what the task needs; never delete,
  overwrite or move a file the task does not ask for; no git; report every file
  changed and every program started.

## The record of changes

`baton/folder_changes.py` lists the folder before and after the agent runs
(name, size and modification time; it never reads a file) and writes the
difference to the task log and the task's message:

```
== Files changed in the folder: 1 created, 1 modified, 1 deleted
   + informe.pdf
   ~ notas.txt
   - borrador.txt
```

It is a record, not a backup. Limits, stated rather than hidden:

- `.git`, `node_modules`, `.venv`, `venv`, `__pycache__`, `.cache` and
  `.baton-artifacts` are not listed.
- A folder with more than 200,000 files, or one that takes more than 30
  seconds to list, is not compared: the task says "not recorded" instead of
  showing a partial list that would report changes that never happened.
- A change outside the folder is not seen. The agent runs with full
  permissions, as in every task, and its report is the only record of that.

## Programs

On Windows a repository task runs inside a job object that closes every
process the agent left behind when it ends. A folder task gets none, so a
program the agent was asked to open can stay open after the task. Cancelling
still stops the agent's whole process tree.

Not yet checked on a real desktop: whether a window opened by a task is visible
depends on how Baton itself was started (a scheduled task that runs only while
the user is signed in shares his desktop; one that runs "whether signed in or
not" does not).

## Checked

`tests/test_work_folders.py`: the agent's working folder is the folder itself
and holds nothing of Baton's; the record lists created, changed and deleted
files and skips noisy folders; no git command runs and no pull request opens;
cancelling stops the agent and leaves every file; OpenCode, local models and a
missing folder are refused before anything runs; Codex gets
`--skip-git-repo-check`; the form offers the folder with its warning, and the
server refuses a path, an unknown key, a cloud task and a map task.
