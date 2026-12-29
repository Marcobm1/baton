# HF-26 | Pull requests and issues

[Client PR #23](https://github.com/Marcobm1/huo-client/pull/23) builds on #22.
Baton's `codex/hf26-pulls` branch starts at `4c192c59`. The [pilot workflow](../../.github/workflows/hf04.yml)
and [package verifier](../../tests/hf22_package.py) pin client
`3fcfbea66c6321dc5c7739e922d46f20ae02d970`. The [signed-in rehearsal](../../tests/hf22_server.py)
enables the new endpoints only with `pulls=True`. The portable file uses
in-memory data. Neither mode contacts GitHub. The installed client,
self-update, desktop and Android shells are unchanged.

## Try it

1. Open **Pull requests** from the workspace menu or search for it in
   the command palette. Search by author, label, title or number. Narrow
   windows show the list and the detail in turn. Back restores row focus.
2. Open **#44** and inspect the failing keyboard check. **#45** is waiting
   for checks and cannot take over the same chat's watch. **#47** has
   conflicts. **#48** has green checks but lacks permission to merge.
3. In **#46**, start a comment, switch items and return. Send with
   Ctrl+Enter or Cmd+Enter. Request changes, then approve. Inspect the
   target branch and full commit in the confirmation. Escape cancels.
   The simulated merge applies once to that exact version.
4. Switch to **Issues**, link **#52** to the first chat and visit it.
   Open Details and follow the link back. The two tabs on an issue
   omit PR-only actions. The portable example resets on reload.

## Boundaries

Thirteen more pinned files at upstream `d43d9ad1` supply the segmented
controls, row layout, status glyphs, header, tabs, check rows, activity
cards, verdicts and comment button. The [adapter](https://github.com/Marcobm1/huo-client/blob/3fcfbea66c6321dc5c7739e922d46f20ae02d970/huo/preparePulls.mjs)
extracts these controls at build time. Huo supplies navigation, strings,
editor state and permissions. External avatars, host commands and upstream
stores are excluded. List and detail requests are independent. Changing
selection cancels detached reads and never replays a pending write.

The [fixture](../../tests/hf26_fixture.py) owns ten invented entries in
`sample/atlas`. It reuses [Huo's existing PR code](../../baton/pulls.py)
for shaping records, deciding permissions and dispatching actions against
a fake GitHub transport. No credentials, account lookup or CLI are needed.
It checks the session, build and package, origin, CSRF, fixed item numbers,
exact fields and body limits. Comments render as text. The server checks
the item version and commit under one lock before applying an action.
A watch belongs to one linked chat. Changing or removing that link stops
the watch and a second PR cannot silently replace it.

If a commit moves while confirmation is open, the old action fails. A
manual refresh keeps older reviews visible with a previous-version label.
A draft tied to the old commit requires another verdict. Reviews on an
older commit cannot approve a new one. Unknown results require a refresh
and the draft survives. Only the original conversation shows its links.

## Verification

Follow [package replay](integration.md#reproduce-in-a-test-checkout) with
the matching client and set `HF04_DIST` to its `huo/dist`. With visual checks
enabled, run

```powershell
python -m pytest -n0 -q tests/test_hf26_contract.py tests/hf26_browser.py tests/hf10_browser.py
```

[Ten contract tests](../../tests/test_hf26_contract.py) cover authority,
validation, simulated actions, exclusive watches, concurrency and moved
commits. [Eight browser tests](../../tests/hf26_browser.py) cover keyboard
and touch, chat and review drafts, conflict and permission states, stale
confirmation, link navigation and the Spanish offline sample. The first
full run found that linked rows counted against the inspector's fixed
height at 320 px with XL text. The rows now participate in upstream list
scrolling. Expanding the worker PRs also suppresses duplicate shortcuts.
A separate regression checks that the characters in a PR number stay
on one line, including with larger text. It measures the text's vertical
positions even when the browser splits text into fragments.

The client passed TypeScript and 194 Node tests with 162 pinned sources
and 53 package notices. No new dependency. Using the [same gzip method](review.md#verification-and-limits),
the three web assets grew from 756,821 to 772,136 bytes (+15,315, 2.02%).
The portable HTML grew from 3,779,920 to 3,839,869 bytes.

Private comparisons cover the previous and current menus, list, review,
failed check, merge confirmation, issue and linked chat at 390 and 1440 px
in both themes. Additional Spanish layouts cover 320, 820 and 1920 px.
Device comparisons and visual approval remain open. Real accounts,
persistent tracking, multi-process locking and production adoption are
outside this rehearsal. HF-27 covers the terminal drawer.
