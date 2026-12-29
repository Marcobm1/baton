# HF-23 | Files and project search

On 2026-12-29 [client PR #20](https://github.com/Marcobm1/huo-client/pull/20)
builds on #19 at `6bfa585baf004057969d62b108f183262dec5c8a`. Baton starts from
`fe10326f` on `codex/hf23-files`. The [pilot workflow](../../.github/workflows/hf04.yml)
builds this exact source and tests the resulting package. The loader accepts
one pinned revision at a time. Use the paired artifact and manifest digest
from the same run as described in [HF-22](integration.md). Its older package
remains reproducible with the HF-22 checkout.

## Try it

In the portable **Huo.html**, choose **Huo → Files**. Under **docs**, open
**guide.md** and switch to **Preview**. Open **src/atlas.ts** in a second tab.
Select a tab with the arrow keys, Home or End. Delete closes the focused tab.
Use the explorer's left edge or its arrow keys to resize it. On a narrow
screen the tree and file take turns using the available width.

Search for **Waypoint 180** and choose the matching line in **docs/long.md**.
Browser Back and Forward revisit the open files without a new document.
Use Ctrl+S or Cmd+S to save. Close an edited tab and cancel the discard dialog.
From the Atlas conversation open the **release check** excerpt and choose
**Open in Files** to reach the referenced line. The command palette's original
file bookmarks still work.

## What runs

- [The port](https://github.com/Marcobm1/huo-client/blob/6bfa585baf004057969d62b108f183262dec5c8a/huo/prepareFiles.mjs)
  verifies seven additional files from the pinned upstream tree. The pane,
  resize handle, width and stable callback hooks, header, search control,
  directory expansion inputs and relative breadcrumbs come from these sources.
  Existing tab styles, close buttons, local icons, tooltips, Markdown rendering
  and syntax tokens are shared with the rest of the client. A small Huo tree
  replaces the upstream host and filesystem integration. No new dependency.
- The [file workspace](https://github.com/Marcobm1/huo-client/blob/6bfa585baf004057969d62b108f183262dec5c8a/huo/src/Files.tsx)
  requests the root once, reads a directory on expansion and reads a file
  on open. It cancels obsolete queries and ignores superseded responses.
  The editor retains selection and both scroll axes. Narrow editors wrap
  complete text and measure a wrapped search target only on an explicit
  jump. The wide editor renders only the visible line numbers.
- The [tab state](https://github.com/Marcobm1/huo-client/blob/6bfa585baf004057969d62b108f183262dec5c8a/huo/src/fileBook.ts)
  retains each draft in its tab. Only opaque IDs and the two existing
  bookmarks enter history. A late save acknowledges only the exact submitted
  text. A stale mark keeps the local version visible. Reload and close require
  confirmation before discarding a draft. The classic chat action and release
  recovery keep the original browser tab open while changes are pending.
- The **portable example** uses a private in-memory Atlas and resets on reload.
  Its build rejects embedded API paths and its content policy blocks connections.
  The standalone read-only service and the default HF-22 setup retain excerpts.
- The **signed-in rehearsal** explicitly opts in with `files=True`. The
  [fixture](../../tests/hf23_fixture.py) creates a private Atlas folder inside
  the test profile with seven invented files. Only this fixture exposes the
  file routes. It cannot select another project. The installed application,
  account handling, updater and desktop and phone wrappers are unchanged.

## File and session boundaries

The fixture requires the application session, correct release digest and build.
The sole save endpoint requires a matching origin, JSON and Baton's existing
CSRF check. Recheck the release before writing. A change to the server or
package stops the adapter. Never retry a write automatically.

The server checks the fixed inventory, file type and path on every operation.
Reject outside paths, secret names, unexpected entries, symlinks, junctions
and hard links. Reuse `workbench.list_dir`, `workbench.read_file` and
`file_views.write` for the actual operations, including the previous content
mark, byte order mark and line endings. The rehearsal limits saves to the
400,000-byte preview limit so a successful edit remains fully readable.
Truncated text and binary files have no edit mark. A per-project lock
serializes reads and saves from this profile. These tests assume a private
directory with no hostile concurrent filesystem writer.

Search is a case-insensitive literal match over names and previewable lines.
Queries are at most 200 characters. Return up to 100 matches with excerpts
of at most 240 characters. A filename result uses line zero. Text lines
start at one. File previews for Markdown and highlighted source are bounded
to 64,000 characters and 2,000 lines. Larger complete text remains editable.
No code in a project file runs.

## Checks and limitations

Run the [HF-22 package replay](integration.md#reproduce-in-a-test-checkout)
with the new revision. In the same environment, point `HF04_DIST` to the
matching client's `huo/dist` directory for the portable file. Then run

```powershell
python -m pytest -n0 -q tests/test_hf23_contract.py tests/hf23_browser.py
```

[Ten contract cases](../../tests/test_hf23_contract.py) cover authorization,
untrusted paths and aliases, literal search, byte limits, encoding, stale
writes and rollback. [Seven browser cases](../../tests/hf23_browser.py)
exercise the signed-in workspace and offline sample, including keyboard
focus, touch, lazy reads, switching with unsaved edits, failure recovery
and a real external edit in the temporary project. Local checks also cover
141 Node tests, TypeScript, 133 pinned sources and 53 package notices.
Private Spanish checks used 320, 390, 820, 1440 and 1920 px in both themes,
with XL at 320 and 820. Windows exercised hard links and junctions. Symlink
creation depends on host permissions and is also covered by Linux CI.

Keep live project access, physical devices, full visual acceptance and
production activation open. HF-24 covers changes and review. It can reuse
the pane and tabs while retaining Huo's task and turn comparison sources.
