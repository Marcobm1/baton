# HF-13 | Composer and drafts

The [client change](https://github.com/Marcobm1/huo-client/pull/10) builds on HF-12. The installed Huo app and its update path stay in place. The offline example adds turns to a tab. The loopback client has no send button or write transport.

## What to try

Open Atlas → New conversation. Paste Markdown, type `@`, then choose a file with the arrows and Enter or a tap. Attach an image, drop a file, or quote the previous message from Draft options. Enter adds a line. Ctrl/Cmd+Enter or the arrow adds a sample message. Return to the thread to see the new title. A reload drops sample turns and attachments.

Draft options switches to a plain textarea and back, and can remember text separately for each chat. Persistence starts off. If enabled, plain Markdown stays **unencrypted** in this browser profile. Leave it off on shared devices. The browser may restrict storage for a local file or treat another path as a separate document. The test server and sample use separate keys. A restored draft has a short notice. A second tab editing or removing the same saved text pauses writes until the user picks a version. A read before writing catches observed changes. Local storage offers no atomic cross-tab compare-and-set.

## Adaptation boundary

- [Build adapter](https://github.com/Marcobm1/huo-client/blob/cce9760eb1ac746bb76c407567ed013536c32e40/huo/prepareComposer.mjs) extracts the upstream Tiptap editor configuration, Markdown source and document mapping, paste commands, grouped undo, selection and IME handling, file input and CSS from checksum-pinned sources. The client uses its own minimal bindings for supported nodes. Tiptap packages are locked to 3.31.3. The web build checks retained code and dependency notices. No upstream store, sign-in or upload subsystem is loaded.
- Huo references serialize as `@path` or `@"path with spaces"`. Suggestions use project metadata. Pasted HTML cannot start a request. Plain prompts keep Markdown delimiters. Quotations are explicitly included in the outgoing text. Reading a selected file can fail. The composer checks the original draft and attachments again before committing and keeps them on failure.
- The [sample adapter](https://github.com/Marcobm1/huo-client/blob/cce9760eb1ac746bb76c407567ed013536c32e40/huo/src/prompt.ts) maps image data, text documents and local binary handles to the shape of the Huo attachment snapshot. Handles name positions in that turn's in-memory file list. They cannot authorize a server read. The pilot allows ten attachments total, up to 50 MiB each, with a 4 MiB limit on raster images. It extracts up to five small text documents. Image resizing, uploads and provider-specific limits belong to live integration.
- An empty sample chat reserves a route. The first successful turn promotes the draft in that slot, updates the title and count and resets undo without replacing the editor. Older-page requests still use the original count. Already loaded messages and the reader's scroll position stay independent of the draft.
- Text saves after 400 ms and flushes on hiding, leaving and switching threads. It expires on access after seven days. File objects, selection, quote and pending turns stay in memory. The plain editor also works if rich editor startup fails. Switching back to HF-12 restores the old textarea and leaves the separate pilot keys unused.

## Verification

Stage the catalogue and renderer with `python tests/hf04_export.py PATH_TO_CLIENT/huo`. Follow [the pinned client instructions](https://github.com/Marcobm1/huo-client/blob/cce9760eb1ac746bb76c407567ed013536c32e40/README.md#try-the-offline-sample). Set `HF04_DIST` to the absolute client `huo/dist` directory and enable `BATON_VISUAL_SMOKE=1` and `BATON_REQUIRE_BROWSER=1`. Run `python -m pytest -n0 -q tests/hf13_browser.py` for the focused checks. The [pilot job](../../.github/workflows/hf04.yml) includes the earlier suites.

The build checked 99 upstream inputs and retained code, TypeScript, 53 package notices and 50 Node tests. The editor tests compare the same DOM node before and after the first turn and the exact message text after a multiline paste.

The general Windows suite passed 4,665 tests with 703 skips. The browser-enabled run passed 211 focused checks. Two additional tests passed separately, bringing HF-13 to 21 new Chromium cases. One launches Chromium three times with the same temporary profile and verifies text recovery, attachment isolation and clearing. The other injects a mount failure and checks that the plain editor recovers the saved text. The short-history wheel test caught a longer sample sentence. Shortening that sentence restored the 1,703 px fixture at 1440 × 900. The scroll assertion is unchanged.

The private before-and-after gallery uses seven states, two themes and three widths (390, 1440 and 1920 px). A 320 px XL test checks the tight layout. The IME test drives Chromium composition directly. Real devices, live agents, cross-device drafts and final visual approval remain open. HF-14 covers model and reasoning selection.
