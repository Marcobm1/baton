# Changes so far on a running task (TL-21)

Huo writes a task's `diff_stat` only when it commits. During a 30-minute run the
task page used to show steps, not files. Now, while the page of a running local
task is open, it shows **"4 files · +60 −9 so far"** under the progress line, and
the line folds open into the list of files (new files marked "new", binaries
"binary", at most 50 listed and "and N more").

## How it is read

`baton/live_changes.py` runs two read-only commands in the task's worktree:

```
git --no-optional-locks diff --numstat -z --no-renames HEAD
git --no-optional-locks status --porcelain -z --untracked-files=all
```

- `diff … HEAD` compares the files on disk with the task's start commit, so staged
  and unstaged edits both count.
- `status` adds the files git does not track yet (`??`); their lines are counted by
  Huo (files over 512 KB are listed without a count).
- `--no-optional-locks` stops git from refreshing the index, so watching never
  takes `index.lock` while the agent works in the same folder.
- `-z` separates records with NUL, so a path with spaces or accents needs no
  unquoting; `--no-renames` keeps one path per record.
- `.baton-artifacts/` is left out: Baton removes it before the commit.

The folder is always `worktree.task_worktree_path(...)`, the one Huo derives from
the task's id and repository. The page never sends a path. Work-folder tasks
(`BATON_WORK_FOLDERS`) never get here: their folder is not a git worktree.

## When it runs

The reading lives in the task page's live stream (`/api/tasks/{id}/events`):

| Rule | Why |
| --- | --- |
| Only while a stream is open and the tab is in front (no `?hidden=1`) | Nobody watching, nothing runs. Rendering the page itself runs no git. |
| At most one reading per task every 15 s, shared by every open page | Two tabs or a phone and a PC cost the same as one. |
| A reading over 2 s skips the next round | A huge repository or a busy disk is not slowed further. |
| A failed git call keeps the last reading | The line does not flicker away. |
| The stream sends `changes` only when they differ | Same rule as the log window. |

Alternative not taken: a background loop in the runner every 15 s for every
running task. It would run even when nobody looks, which TL-21 rules out.
