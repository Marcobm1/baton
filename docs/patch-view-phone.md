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
