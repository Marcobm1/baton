# HF-28 | Browser previews

[Client PR #25](https://github.com/Marcobm1/huo-client/pull/25) builds on #24.
Baton's `codex/hf28-browser` starts at `9686ba93`. The [pilot workflow](../../.github/workflows/hf04.yml)
and [package verifier](../../tests/hf22_package.py) pin client
`a4ee740b7df2915283bd0061129d482e647779f3`. Keep the client stack open.
The installed app, its browser routes and its updater stay in place.

## Try it

In the portable file open either Atlas conversation. Choose the globe in
the chat header, or search for the browser command with Ctrl + K.
The right panel becomes a sheet when the chat would be too narrow.

- Use the Reports link, the address field or the back and forward buttons.
  The two addresses are `http://localhost:4173/` and
  `http://localhost:4173/reports`. These names refer to invented pages.
  No connection is made to a service on port 4173.
- Toggle the device toolbar. Try phone, tablet, desktop or custom dimensions
  from 320 to 1440 CSS pixels per axis. Rotate, lock the ratio, expand the
  preview or turn off the toolbar to fit the panel again.
- Select an element with a mouse or touch. For keyboard selection use the
  arrow keys, Shift for single pixels and Enter to confirm. Read the selector
  and text, open the console or clear its messages. Selection stays in the
  preview. Nothing is sent to chat.
- Ctrl + L focuses the address bar within the panel. Escape cancels an edit
  or selection before dismissing the preview. Closing restores focus and
  leaves the conversation draft intact.

## Source and rendering

The [build adapter](https://github.com/Marcobm1/huo-client/blob/a4ee740b7df2915283bd0061129d482e647779f3/huo/prepareBrowser.mjs)
extracts reviewed controls from seven pinned inputs in upstream
`d43d9ad183ea79ce10ec74cb86e14270cdf854f7`.

| Source | Reuse |
| --- | --- |
| `PreviewChromeRow.tsx`, `input-group.tsx` | Navigation, stop, refresh, draft address, IME handling and selection control |
| `BrowserDeviceToolbar.tsx`, `ScreenRotationIcon.tsx` | Dimension fields, preset transitions, rotation, aspect lock and exit |
| `browserViewportLayout.ts`, `browserDeviceToolbarState.ts` | Fit, scale, aspect calculations and viewport updates |
| `PreviewPanelShell.tsx` | Focus return to a visible origin or the browser toggle |

Huo supplies the language catalogue, an accessible native device selector,
the existing inspector layout, console, selection and transport. Only the
latest successful navigation updates the 32-entry history. Stop, close,
switching threads and newer requests invalidate work in flight. Opening
the console or the selection card scales the same capture. It avoids an
extra browser launch and keeps the selected box in document coordinates.

## Isolation

The portable file uses script-free copies of the [two sample pages](../../tests/hf28_pages.py).
The exporter stages these at build time and CI checks them against the
client commit. The guest has an empty sandbox, no same-origin access and
no message handler for browser actions. An overlay maps points to fixed
sample regions. Console lines are simulated. No live URL becomes a frame
source, and the portable file makes no network requests.

Only [the disposable rehearsal](../../tests/hf22_server.py) with
`browser=True` enables [the snapshot endpoint](../../tests/hf28_fixture.py).
Every request requires the Huo session, current package and build, same
origin and `ctx.check_post`. The server validates exact fields, thread,
address, size and coordinates. It maps the selected fixture to a random
path on a private loopback port. A fresh [WebViews](../../baton/web_view.py)
context can load only that document. Its policy permits a single fixed
script by digest for two console messages. No shell, external browser,
agent or evaluation action is exposed to the page.

The parent receives a bounded JPEG, scrubbed log entries and optional
element text, selector and clipped coordinates. The adapter checks the
response against the request and renders text as text. No guest markup
enters the signed-in chat DOM. The server closes its browser and listener
on success, error or timeout. Stopping a client read discards the reply.
A render already accepted on the server can still finish and clean up.

## Verification

- Built with 173 pinned source files and 53 package notices. All 234 Node
  tests passed. The portable HTML grew by 57,649 bytes over HF-27
  (13,632 bytes with gzip for these local builds).
- The general Python run passed 4,818 with 703 skipped. The [ten contract
  checks](../../tests/test_hf28_contract.py) include login, origin, CSRF,
  pins, malformed input, resource cleanup and rollback during rendering.
- The [eleven browser cases](../../tests/hf28_browser.py) cover real
  snapshots in both themes at 390 and 1440 px, keyboard, touch, blocked
  URLs, cancellation, focus, selection, the offline sandbox and draft
  retention. The first 320 px pass caught a four-pixel header overflow
  with XL text. The revised touch targets fit on rerun. The full pilot suite
  passed all 469 checks against the pinned client.
- A private gallery compares HF-27 and HF-28 across eight states, two
  widths and both themes. Additional checks used high contrast with XL
  text at 320, 820 and 1920 px. No private captures are checked in.

The first hosted run hit the old 12-minute job limit before pytest could
report a failure near the access-revocation test. The serial job now prints
case names and slowest durations and has 25 minutes. The test revokes
access at the intercepted POST so an earlier refresh cannot race the click.
It also verifies the 403 response alongside the retained draft.

The preview is a snapshot rehearsal. Arbitrary sites, persistent sessions,
live interaction with external pages, physical devices, matched reference
approval and production adoption remain open. HF-29 covers Projects and
the map after HF-22.
