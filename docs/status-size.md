# Keeping STATUS.md small (GN-64, 2026-11-30)

Every agent reads `STATUS.md` before it starts, so each kilobyte there is paid
on every task. On 2026-11-30 Baton's own file was 21.6 KB: `## Next` held 78
finished tasks and `## Decisions` 26 entries with no cap. RV-E (2026-11-29) had
capped the log and asked for one line per finished entry, but finished tasks and
decisions kept growing.

**Rule: what only grows does not stay in the file every agent reads.**

## Caps

| Section | Kept in `STATUS.md` | The rest goes to |
| --- | --- | --- |
| Done recently | last 3 dated lines | `docs/history.md` |
| Next | open tasks (≤ 6 KB); finished ones until the next compact | `docs/tasks-done.md` |
| Decisions | 8, newest first: those that shape daily work | `docs/decisions.md` |
| Log | last 6 lines | `docs/history.md` |
| Whole file | ≤ 10 KB (`MAX_BYTES`) | |

Undated lines that link an archive ("Earlier: …") are pointers: they never
count toward a cap and never move. The caps live in `baton/status_compact.py`
(`CAPS`, `NEXT_MAX_BYTES`) and `baton/status.py` (`MAX_BYTES`).

## `baton status compact`

```
baton status compact [STATUS.md] [--dry-run]
```

- Finished top-level tasks of `## Next` move verbatim, with their description
  and subtasks, to `docs/tasks-done.md`, under the same `### Group (PFX)`
  heading. A group left empty by the run is dropped from `STATUS.md`.
- Decisions past the cap move from the bottom of the list (the oldest) to the
  top of `docs/decisions.md`; Done recently and Log lines past their caps go to
  a dated part of `docs/history.md`.
- Archives are written before `STATUS.md`, so a failure can only duplicate a
  line, never lose one. A second run has nothing to move.
- It adds a pointer line linking the archives if `STATUS.md` has none.

`baton check` prints one warning per section past its cap (advice: the exit
status stays 0) and says which command fixes it.

Which 8 decisions stay is a choice, not a date: whoever edits the list puts
the ones that still shape daily work at the top. For Baton the first list was
proposed by Claude Code on 2026-11-30, for Marco to confirm.

## Archived tasks still work

Baton reads `docs/tasks-done.md` next to a `STATUS.md` (only when the file
mentions `tasks-done.md`, which the pointer line does), so:

- **Progress** counts archived tasks as done (`Status.archived_done`), and the
  hub's bars do not jump back after a compact.
- **Dependencies**: `(after: GN-47)` on an open task stays valid when GN-47 is
  archived. The map keeps it as a finished prerequisite (`done_deps`): it never
  blocks, it is not drawn, and saving the map writes it back unchanged. The
  runner, "Queue up to here" and the Markdown drawer accept it too.

Agents never need to read the archive: an archived ID is simply finished.

## Alternatives considered

- **Delete finished tasks** (git keeps them): loses the `(after: …)` targets and
  the progress counts, and history in git is hard to browse.
- **Keep finished tasks but only the title**: still grows forever, just slower.
- **Collapse them into a count line** ("70 finished"): the map could not resolve
  old IDs.
- **Keep decisions by age only**: the oldest decisions (auto-merge, brand, UI
  reference) are often the ones that shape daily work, so the list is curated
  and compact only trims past the cap.

## What we give up

- The map no longer shows finished tasks; their history is in the archive.
- One extra GitHub request per project that has an archive on each refresh.
- If the pointer line is removed by hand, Baton stops reading the archive and
  `(after: …)` references to archived IDs show as unknown again.
