# HF-24 | Changes and review

The pilot pairs [client PR #21](https://github.com/Marcobm1/huo-client/pull/21)
on top of #20 with the Baton branch `codex/hf24-review` based on `089166ee`.
The [workflow](../../.github/workflows/hf04.yml) and [package verifier](../../tests/hf22_package.py)
pin `e31074705ec7db6fc03c746a96005318d1697efc`.
The installed app, update policy, desktop and phone wrappers are unchanged.

## Try it

1. Choose **Huo → Changes** or search for **Changes** with Ctrl+K. The task
   opens with 100 changed files. Select **src/atlas.ts**. Use **Next change**
   and **Previous change** or Alt+Down and Alt+Up to jump between blocks.
   Horizontal arrow buttons change files. Try **data/sample.bin**.
2. On desktop resize the file tree by dragging its edge or pressing the
   arrow keys on its separator. Open **Split diff view** to put the versions
   side by side. **Stacked diff view** is the default and the fallback in
   narrow panels. Try wrapping long lines and hiding whitespace changes.
   On a phone the file button switches between the tree and the patch.
3. Select a line number. Type a comment and press Ctrl+Enter or Cmd+Enter.
   Escape cancels the draft. The comments button opens the list, including
   pending drafts. Only comments from the current revision jump to a line.
   Returning to a line with a note makes the relevant change visible.
4. Choose **Last turn** to compare three files. The task note is absent.
   Return to **Task** to find it again. The selected file and folded
   directories belong to the comparison. Layout, wrapping and whitespace
   preferences last for the tab, across both sources.
5. In the first Atlas chat, click **Review changes**. The tab opens beside
   the chat on desktop or in a sheet on phones. The existing details panel
   still lists helpers and their totals. Review is also available on its
   Changes tab and on the completed Atlas task.

## What the pilot takes from the fork

The [preparation step](https://github.com/Marcobm1/huo-client/blob/e31074705ec7db6fc03c746a96005318d1697efc/huo/prepareReview.mjs)
checks seven more MIT-licensed inputs from upstream revision
`d43d9ad183ea79ce10ec74cb86e14270cdf854f7` before adapting them.

- `DiffFileTree` and `diffFileTree.logic` supply the header, folder control,
  directory paths and ordering. The HF-23 explorer pane handles resizing.
  Huo renders a keyboard tree over the bounded inventory, without a host
  filesystem or the upstream tree runtime.
- The client runtime's `reviewFilePatchQueries` builds an indexed lookup on
  first use. Huo keeps up to eight successful patches per comparison and
  cancels abandoned reads. Opening the 100-file task issues one inventory
  request and one patch request. Folding or expanding folders issues none.
- `DiffPanel`, `DiffFileStatus`, `DiffCommentAnnotation` and
  `commentSubmitShortcut` supply the layout controls, retry indicator,
  annotation surface and submission gesture. Huo renders bounded patch rows,
  preserves old and new line numbers and uses the existing code tokens.
  Only whitespace differences in paired replacements are suppressed.
  Annotated rows stay visible. Counts reflect the full source comparison.

## Trust boundaries and revision changes

The portable file constructs fictional patches in memory. It works offline.
The signed-in [fixture](../../tests/hf24_fixture.py) is opt-in via
`rehearsal(tmp_path, review=True)`. The ordinary rehearsal has no review
endpoints. Both examples model the same two scopes with independent data.
The task models the [completed task](../../baton/routes/work.py) against its
base. The last turn models a [checkpoint pair](../../baton/routes/workbench.py).
Only fixed Atlas snapshots are available. The fixture uses
`workbench.patch_rows` and never runs Git or accepts arbitrary refs or paths.
HF-23 edits cannot change the comparison.

The two GET routes require a session and the active package digest. The
client checks the build and release on every response. Stale patch reads
return HTTP 409 and cause a fresh inventory read. Refreshing, reopening a
comparison or confirming a note rechecks the revision. A different revision
replaces the query index and detaches previous notes, including unsent text.
The old text is available in **Local comments** without a link to the new
line. A failed check keeps the draft for retry. Notes live only in this tab.
No comment is sent to GitHub, an agent or the server. Reloading clears them.

## Verification and limits

Follow the [package replay](integration.md#reproduce-in-a-test-checkout)
at this revision and set `HF04_DIST` to the matching client's `huo/dist`.
With the browser checks enabled, run

```powershell
python -m pytest -n0 -q tests/test_hf24_contract.py tests/hf24_browser.py
```

[Ten contract cases](../../tests/test_hf24_contract.py) check every patch
against its counts and coordinates, both revision scopes, rejected inputs,
session boundaries and rollback. [Seven browser cases](../../tests/hf24_browser.py)
exercise the read count, retry, task and chat entry points, keyboard and
touch, annotations, changed snapshots, the offline file and both themes.
The client passed 156 Node tests and TypeScript. The build checked 140
upstream files, 2,448 inputs and 53 package notices without a new dependency.

For a local size check, compress the built JavaScript and CSS assets separately
with Python gzip at level 9 and sum their byte lengths. The HF-23 and HF-24
packages measured 735,802 and 747,261 bytes respectively (+11,459 bytes,
1.56%). The standalone HTML grew from 3,702,127 to 3,743,313 bytes. These
are package sizes, independent of server compression and network timing.

Private comparisons use the same Atlas conversation before and after at
390 and 1440 px in both themes. Additional offline Spanish checks cover 320,
820 and 1920 px, with XL and increased contrast at 320 and 820. Synthetic
data, a lightweight row renderer and local annotations limit what this
demonstrates. Real project comparisons, matched visual acceptance, physical
devices and production activation remain open. HF-25 covers Git and worktrees.
