# Faster New task (GN-121, 2026-12-04)

The New task form starts from what you did last, and can start from a task you
already ran. Idea from Huo's own `task_defaults.py` (it already remembered the
agent, model and effort) and from T3 Code's composer picks
([review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121)).

## What it remembers

| Field | Starts as | Where it comes from |
| --- | --- | --- |
| Agent, model, effort | the last local task's (as before) | `task_defaults.initial_choice` |
| Repository | the newest task's repository, **if it is still on the list** (projects or work folders) | `task_defaults.last_repo` |
| Priority | the newest task's priority; `normal` with no task yet | `task_defaults.last_priority` |

- The memory is the task history on the server, not the browser: the phone and
  the computer start from the same place, and no new storage exists to keep clean.
  The alternative, `localStorage`, would differ per device and survive after the
  task was deleted.
- An address that names a repository (`?repo=`, a follow-up, a map run, a hand-over
  from chat or Town Hall, the share target) always wins. A repository that left the
  list is not selected; the form falls back to the first one as before.
- The phone's breadcrumb still says "Tasks › New task" unless the address named a
  repository: a remembered one is a default, not where you came from.
- Trade-off: the priority is read from the task, so a priority changed later from the
  queue also counts as "last". That is a small, predictable drift and cheaper than a
  second record.

## Reuse a recent task

Under the repository field, **Reuse a recent task** lists up to five earlier tasks of
the chosen repository (newest first, with agent · model · effort). Tapping one fills
the title, details, agent, model and effort, shows "Filled from …", and sends nothing:
you edit and press the submit button as usual.

- Local tasks only (a cloud task has no agent or model to reuse), one row per title,
  and never a task whose details are longer than the form accepts (a follow-up's
  context): cutting those would start a different task than the one shown.
- An agent that this computer no longer has keeps the agent already selected; a model
  or effort that is no longer offered is left at the CLI default.
- The list is loaded by `task-form.js` from `GET /api/recent-tasks?repo=` when the
  page opens and when the repository changes (a later answer for an older choice is
  ignored). The page itself carries no task text, so it stays small however many
  repositories exist. Behind the same login as the rest; nothing is cached.
- Hidden for follow-ups and map runs (they already carry their own text), and without
  JavaScript (the form works as before). If the list cannot be loaded it says so once.
- The filled text goes through the normal input events, so the
  [draft](drafts.md) code keeps it like anything typed.

Checked by `tests/test_gn121_new_task_memory.py` (helpers, form, endpoint, login) and
`tests/test_gn121_new_task_browser.py` (`BATON_VISUAL_SMOKE=1`, 360 and 1280 px).
