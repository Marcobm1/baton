# HF-06 · Shared controls

[Plan](../huo-fork.md) · [Appearance](appearance.md) · [Client PR #3](https://github.com/Marcobm1/huo-client/pull/3) · [Pinned client](https://github.com/Marcobm1/huo-client/tree/d5b2738c26c1a05668fd3851b610c94f4ed65417/huo)

## Try the pilot

Open the offline sample. Click the magnifier in the header or press Ctrl+K (Cmd+K on macOS) outside a text field. Search by title, project, agent or model. Use the arrow keys and Enter to switch. Return to the first conversation to check the draft. The sidebar filter narrows the list to conversations with or without messages. The switcher always searches the full loaded list and clears the sidebar filter after a selection.

Open the model button for read-only information. On a phone, open history and then Appearance. The first Escape returns to the Appearance button. A second closes history. No account is needed. The sample has no send action, provider connection or persistent drafts.

## What runs

The [input list](https://github.com/Marcobm1/huo-client/blob/d5b2738c26c1a05668fd3851b610c94f4ed65417/huo/upstream.json) checks 23 files at the audited upstream revision. The compiler report records contributions from 20 isolated source modules. The other three inputs are the stylesheet and two notices. The build checks that each required control contributes code after bundling. Existing Base UI dependencies cover the new interactions. The web entry uses zero native titlebar height and the Huo catalogue for English and Spanish. No upstream backend, translation service or desktop bridge runs.

| Interaction | Source preserved | Huo binding |
| --- | --- | --- |
| Toolbar and history | Button, tooltip, input, menu and radio item | Named icon buttons, search, clear and count filters |
| Quick switch | Command dialog, autocomplete and scroll area | Loaded conversations only, keyboard navigation and a local selection |
| Model and appearance | Popover, dialog, title and close action | Provider information and existing device preferences |
| Mobile and pending reads | Sheet, popup focus, spinner and visibility observer | History, details and a single translated loading status |

The original glass, backdrop, dropdown, command highlight and visible animation rules come from the pinned stylesheet. Static scroll-area CSS replaces Base UI's injected style element to preserve the loopback content policy. A focus transfer in a sheet used to open a tooltip that consumed the first Escape. The binding now leaves that key to the active layer and keeps the button's accessible name. Typing in the draft reuses the message list and its copy controls.

## Local checks on 27 December 2026

Six Node tests and 96 focused Python tests passed, including 27 Chromium cases. The new [control cases](../../tests/hf06_browser.py) cover both themes at 390 × 844 and 1440 × 900. Existing [pilot cases](../../tests/hf04_browser.py) also cover 1920 × 1032, errors, offline use, storage and appearance. An extra offline pass used XL interface and chat text in Spanish at 320, 390, 820, 960 and 1440px in both themes. The checks found no horizontal overflow in the tested controls after adjusting the filter mark and touch area.

| Neutral control | 390px | 1440px |
| --- | --- | --- |
| Command popup width | 358px | 576px |
| Command row height | 44px | 32px |
| Filter row height | 44px | 28px |
| Appearance width | 390px, bottom sheet | 416px, centred dialog |

Measured light and dark popup blur was 12px and 16px respectively. Solid backgrounds removed the blur. The tests hold a request to check disabled actions and a running spinner, then switch to reduced motion and release the request. They check focus, long right-to-left titles, truncation, selection, nested Escape, content policy violations, WebSockets and unexpected requests. Only synthetic history is used.

To replay, use the revision in [the pilot job](../../.github/workflows/hf04.yml) and the [isolated build steps](pilot.md#replay-in-a-disposable-build-environment). Set `HF04_DIST` to the client build directory, `BATON_VISUAL_SMOKE=1` and optionally `HF04_OUTPUT` to a screenshot directory. Run `python -m pytest -n0 -q tests/test_hf04_contract.py tests/hf04_browser.py tests/hf06_browser.py` from Baton.

## Remaining visual review

These measurements check specific states against the shared source rules. There is no paired reference capture for every control and state yet. Keep [full visual acceptance](appearance.md#acceptance-decision) open. HF-07 covers the workspace frame. The complete model picker belongs to HF-14. The installed client keeps its own UI and update path. A [separate startup fix](../design.md#reading-and-navigating-the-workspace-hx-142-2026-12-26) in the integration PR removes a duplicate count request from that client.
