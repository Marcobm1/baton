# HF-07 | One window layout

[Plan](../huo-fork.md) · [Client PR #4](https://github.com/Marcobm1/huo-client/pull/4) · [Pilot integration](../../.github/workflows/hf04.yml) · [Browser checks](../../tests/hf07_browser.py)

The read-only pilot opens Projects. Choose a project to browse its saved conversations, then a conversation to read it. The list is the only initial data request. A transcript is fetched on selection. A draft, selection and reading position belong to one thread in the current tab. Switching views keeps them. Reload clears them.

## Source and bindings

The [frame adapter](https://github.com/Marcobm1/huo-client/blob/e9b2f934e8270459c9f0c0842aa1a400cc042ffd/huo/frame.mjs) extracts the upstream layout, sidebar stores and pointer handling, breadcrumb, project initials and chat geometry. The [manifest](https://github.com/Marcobm1/huo-client/blob/e9b2f934e8270459c9f0c0842aa1a400cc042ffd/huo/upstream.json) checks 40 inputs against the original source at `d43d9ad1`. The build verifies the modules in both bundles. No upstream entry point, native bridge, account or remote icon lookup is required.

| Area | Behaviour |
| --- | --- |
| Navigation | The Huo menu opens Projects (Alt+P) and Chat (Alt+C). The two arrows visit up to 100 places in the current tab. Click the project in a chat breadcrumb to return to its conversations. The optional `#chat` entry starts in Chat. |
| Keyboard | Ctrl+B or Cmd+B toggles history. Place and sidebar shortcuts ignore typing, composition and nested popups. Tab to the divider, use arrows for 8px steps or Shift for 32px. Home and End reach the limits. Enter or a double click restores 256px. |
| Resizing | Drag the divider to resize or fold the column. The middle of the left edge restores it. The minimum follows interface size and caption space. The main pane keeps 640px when space allows. The mobile sheet has separate open state. |
| Persistence | Only the desktop width and visibility use `huo-client:sidebar-width:v1` and `huo-client:sidebar-open:v1`. Invalid values fall back to defaults. A blocked write shows an in-tab notice. |
| Projects | Full-width rows use the saved folder label and local project initials. Identical labels share a display group. This view cannot enumerate projects with no history. HF-29 owns the project adapter. Other destinations are marked unavailable until connected. |
| Details | The card leaves 32px to the reading lane. Below 60rem of available pane width, a sheet replaces the card. The conversation and composer share a centre line and respect the user's width choice. |

## Local evidence on 27 December 2026

The TypeScript and offline builds, six Node tests and 112 focused Python checks passed. The Python run includes 43 Chromium cases across the three pilot suites. The offline sample has six fictional projects. The loopback server uses disposable SQLite fixtures. The browser checks reject unexpected traffic, script errors, policy violations and WebSockets.

| Neutral viewport | Default history | Header | Composer | Projects pane |
| --- | ---: | ---: | ---: | ---: |
| 390 × 844 | Closed sheet | 52px | 366 × 117px | 390px |
| 1440 × 900 | 256px | 40px | 736 × 112px | 1184px |
| 1920 × 1032 | 256px | 40px | 736 × 112px | 1664px |

These are Chromium measurements at the default text size in light and dark modes. A native scrollbar can shift the centre by half its width. The compact search hint keeps its full accessible name. The breadcrumb must include the flex rule for its current item so long right-to-left titles truncate before the header buttons. The browser regression checks this with Arabic text.

The tests cover dragging and restoring, keyboard focus after collapse, a viewport change with a stored width, larger type, high contrast, denied storage, touch, shortcuts, preserved drafts and nested Escape. A simulated Window Controls Overlay reserves 144px on the right, then 90px on the left. The tests check hit targets, drag and non-drag CSS and the fullscreen transition. Physical Windows caption behaviour still needs the desktop build. No local desktop build was run.

## Replay and next step

Follow the [isolated build steps](pilot.md#replay-in-a-disposable-build-environment) with the exact revision in the pilot workflow. Set `HF04_DIST` to the build directory, `BATON_VISUAL_SMOKE=1` and optionally `HF04_OUTPUT` to a capture directory. From Baton run `python -m pytest -n0 -q tests/test_hf04_contract.py tests/hf04_browser.py tests/hf06_browser.py tests/hf07_browser.py`. The pilot job includes the offline file, notices, build manifest and synthetic screenshots in its artifact.

The installed application and update path stay unchanged. HF-08 covers history rows and previews. HF-09 owns routes and command navigation. The live editor, provider picker and full inspector have separate milestones. Keep [visual acceptance](appearance.md#acceptance-decision) open until matching states are compared against the reference.
