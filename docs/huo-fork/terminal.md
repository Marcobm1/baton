# HF-27 | Terminal drawer

[Client PR #24](https://github.com/Marcobm1/huo-client/pull/24) builds on #23.
Baton's `codex/hf27-terminal` starts at `de20b99c`. Both the
[pilot workflow](../../.github/workflows/hf04.yml) and the [package verifier](../../tests/hf22_package.py)
pin `db277c29a7d15050cf43393d73ed2e6872d6fece`. The client stack stays open.
Nothing registers a terminal route on the installed app or changes its updater.

## Try it

In the portable sample open Atlas and choose the terminal icon in the header.
Ctrl + backtick and the command palette also toggle the drawer. Opening the
drawer only lists sessions. Choose **New terminal** and try `pwd`, `ls`,
`git status` or `help`. All results are synthetic.

- Split the active pane horizontally or vertically. Narrow screens stack
  panes and scroll the active tab into view. Add a separate group with +.
- Drag the separator or use its arrow keys, Home, End or Enter. A pane
  follows its last line through a resize unless the reader scrolled up.
- Use Alt + Page Up / Page Down to cycle. Up and Down recall commands and
  recover the unsent line. Choosing a history item only fills the input.
- Ctrl + Shift + C copies the selection or the pane output. Ctrl + C keeps
  browser selection behavior. Ctrl + L clears output and keeps history.
  Pasting multiple lines or exceeding 512 units is refused before truncation.
- Escape hides the drawer. Switching chats keeps unsent commands separate
  from the composer. Closing a session requires confirmation. The simulated
  `exit` ends input and keeps the transcript available until close.

## Source and transport

The [build adapter](https://github.com/Marcobm1/huo-client/blob/db277c29a7d15050cf43393d73ed2e6872d6fece/huo/prepareTerminal.mjs)
extracts split panes, group controls and drawer geometry from
`ThreadTerminalDrawer.tsx`, group transitions from `terminalUiStateStore.ts`,
cycling from `cycleThreadTerminal.ts` and focus ownership from `terminalFocus.ts`.
The four files are pinned to upstream `d43d9ad183ea79ce10ec74cb86e14270cdf854f7`.
Huo supplies the session adapter, bilingual controls, mobile tabs, input
and confirmation. A native toolbar hint leaves Escape to the active dialog.

Only [the disposable rehearsal](../../tests/hf22_server.py) with
`terminal=True` mounts [the fixture](../../tests/hf27_fixture.py).
It checks the signed-in session, active package, server build, origin,
strict request fields and per-thread revision. Each POST requires
`ctx.check_post`. The server serializes mutations and rejects stale revisions.
Two invented Atlas threads each allow four sessions, 50 commands per session
and a tail of 32,768 UTF-16 units. The fixture uses Huo's
[Terminal](../../baton/terminals.py) write checks, sizing, clear, end and
replay with an in-memory device. It skips host shell discovery, environment
setup and process launch. The portable version has no network transport.

One client store per chat retains layout and drafts in memory. Detaching
cancels reads. A pending action can still finish for its original chat.
Resize keeps the latest size while an action or refresh is in flight.
After an ambiguous response, reconnect reads the current IDs and output
without retrying an open or command. Review the transcript before resending
a retained draft. Reloading the portable file resets it. A signed-in reload
can recover server sessions within the same rehearsal.

## Renderer decision

Plain text and a single-line input cover the rehearsal. They do not model
ANSI, cursor movement, interrupt signals or interactive programs. The
portable file grew by 37,994 bytes over HF-26 (9,932 bytes with gzip
on these local builds). The existing xterm core, CSS, fit, search and
web-links files total 396,646 bytes before compression, or 105,602 bytes
compressed separately. These local asset sizes exclude bundler overhead.

The [current Huo loader](../../baton/static/workbench-terminal.js) loads
xterm and add-ons on first use. The [upstream drawer](https://github.com/Marcobm1/huo-client/blob/db277c29a7d15050cf43393d73ed2e6872d6fece/apps/web/src/components/ThreadTerminalDrawer.tsx)
instead creates a Ghostty surface with separate input, binary and reply
callbacks. Its [runtime](https://github.com/Marcobm1/huo-client/blob/db277c29a7d15050cf43393d73ed2e6872d6fece/packages/terminal-ghostty/src/runtime.ts)
references two WebAssembly files (774,334 and 137 bytes). The
[surface](https://github.com/Marcobm1/huo-client/blob/db277c29a7d15050cf43393d73ed2e6872d6fece/packages/terminal-ghostty/src/surface.ts)
also references a 1,177,576-byte symbols font. The repository sizes alone cannot predict wire
cost or whether the font loads for a given transcript.
Keep these assets off the pilot startup path. A renderer alone cannot
supply the missing stream or make the current line protocol interactive.

Before live adoption, compare Huo's existing lazy xterm path with the
upstream renderer using the same interactive workloads. Check first paint,
memory, Unicode widths, IME, selection, key delivery and streaming replay.
Keep actual process authorization and session ownership on the server.
This pilot only exchanges bounded snapshots and loads neither emulator.

## Verification

The build checked 166 pinned sources and 53 package notices. All 216 Node
tests passed. The general Python run passed 4,808 with 703 skipped.
[Ten contract tests](../../tests/test_hf27_contract.py) include concurrent
writers, malformed actions, inactive builds and Unicode limits.
[Nine browser cases](../../tests/hf27_browser.py) cover keyboard, touch,
copy through a substitute clipboard, resize, background, clear, close,
offline use and lost responses after both creation and input.

The first pilot run passed 447 of 448 cases. One sidebar check sent Home
right after dismissing Details. It now waits for the dialog to leave and
verifies focus on the separator before sending Home. Visual review also
found stale scroll position after a mobile split. A regression assertion
failed on the earlier client and passed after the resize correction.
All 19 terminal checks and four sidebar cases passed against the final pin.
The full pilot rerun passed all 448 cases.
Another 64 checks passed for the existing terminal, packaging, sign-in,
translations, icons and error handling.

Private comparisons show the HF-26 chat and seven HF-27 states at 390 and
1440 px in both themes. Additional checks use XL text and high contrast at
320, 820 and 1920 px. They compare two Huo versions. Matched reference
captures, physical devices and full visual approval remain open.
HF-28 covers isolated browser previews after HF-23.
