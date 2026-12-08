# Patch view on the phone (GN-120, 2026-12-04)

Builds on the read-only patch view of [GN-84](task-details.md) (the "Changed
files in the PR" list on `/tasks/{id}`). Idea from T3 Code's `PullRequestFiles.tsx`
([review](orca-t3code-review-2.md)).

- **Sticky file header.** The summary row of an *open* file (`.pr-file[open] > summary`)
  is `position: sticky`, so on a long patch you always see which file you are in.
  On the phone it sits under the top bar (same offset as the task log controls).
- **No nested scroller on the phone.** Under 900 px `pre.patch` has no
  `max-height`/`overflow`, so one finger scrolls the page; two scrollers inside each
  other trap the thumb. On desktop the patch keeps its 70 vh box.
- **Viewed marks.** Each row has a "Viewed" button. Marking a file folds it, dims the
  row and updates "N of M viewed". The marks live in this browser's `localStorage`
  under `baton.pr-viewed:<task>:<sha>`: Baton stores nothing, and a new push (new
  SHA) starts with a clean list. Without scripts the button stays hidden.

Alternative not taken: saving marks on the server. It would sync across devices but
needs a table and an API for a tick box; per-device is enough for one owner.

Tests: `tests/test_pr_patch.py` (fragment test and a 360 px browser test).

## Line notes, Code only and breakdown (GN-159, 2026-12-08)

Spec: the GN-159 row in [t3code-review-3.md](t3code-review-3.md#accepted-gn-146-to-gn-169)
(proposals R1, C8, P8, R6; T3 Code's `reviewCommentContext.ts` and `ChangeBreakdownGrid.tsx`).

- **Line numbers.** `pr_patch.patch_lines` now returns `(kind, text, new_no)`: added and
  context lines carry their line number in the new file, counted from each hunk header
  (`@@ -a,b +c,d @@` starts at `c`). Deleted lines have none (they are not in the new
  file), so a note always names a line the agent can open. The number is a button in a
  gutter; selecting text does not copy it (`user-select: none`).
- **Notes.** Tapping a number opens a small editor under the line (Save, Cancel, Delete).
  Notes live in this browser's `localStorage` under `baton.pr-notes:<task>:<sha>`, like
  Viewed: Baton stores nothing, and a new push starts clean.
- **Sending them.** "N notes · Ask the agent to fix these" links to
  `/tasks/new?followup=<task>&review_sha=<sha>&review=<JSON>`. The server
  (`parse_review_notes`) keeps at most 50 notes, checks each is a path, a positive whole
  line number and a note, cuts long text and control characters, and
  `review_notes_text` writes one numbered block per note: `` `path:line` ``, the quoted
  line and the note. New task shows it in the details field: **it is never sent by
  itself**; the owner reads, edits and presses Send. Before the task ends the bar says
  the notes can be sent later (a follow-up needs a finished task). "Clear" needs two taps.
- **Code only and breakdown.** `changed_file_kind` sorts each path by name only: test
  folders (`tests/`, `__tests__/`, `spec/`…) and test file names (`test_*.py`,
  `*.test.ts`, `*_test.go`, `conftest.py`) are Tests; `docs/`, `.md`/`.rst`/`.txt` and
  README/LICENSE/CHANGELOG are Docs; everything else is Code. Above the list:
  "Code +80 −10 · Tests +120 · Docs +6", and an "All / Code only" switch when the PR has
  code and something else. The switch only hides rows; nothing is fetched again.

Alternatives not taken: notes on deleted lines (they would need the old-side number and
"line 12 of the old file" confuses an agent working on the new one); building the text
in the browser (the server would have to trust free text in the URL; the JSON is
checked and formatted in one tested place); sending the notes straight away (the
spec's rule: a follow-up is always read first). The line-number buttons are as tall as
a line, below 44 px: a taller hit area would overlap the next line.

Tests: `tests/test_gn159_patch_review.py` (numbers across hunks, kinds, note checks and
text, fragments, a prefilled New task that queues nothing, and a 360 px browser test).
