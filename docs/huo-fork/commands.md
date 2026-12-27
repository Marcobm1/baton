# HF-09 | Workspace commands and routes

[Plan](../huo-fork.md) · [Client change](https://github.com/Marcobm1/huo-client/pull/6) · [History](history.md) · [Browser tests](../../tests/hf09_browser.py)

The [pinned client](https://github.com/Marcobm1/huo-client/commit/a294da4472894a4420c59b60f08e5c554c678649) builds on client PR #5. This is an independent, read-only pilot. The live client, desktop applications, automatic updates and provider sessions stay in place.

## Try it

Open the offline sample in a browser. Choose Atlas, open a conversation and enter a draft. Click the magnifier or press Ctrl+K (Cmd+K on macOS) outside a text field.

- Search for `release`. Open the task or the conversation. Back restores the previous view, including the draft and selection in this tab.
- Type `>` for available commands. Choose Files and open `docs/navigation.md`. The arrow, Escape or Backspace on an empty field returns to the previous query. Escape at the top returns focus to the opener.
- Use F6 and Shift+F6 to cycle through visible areas. Try Ctrl/Cmd+F6 if the browser reserves F6. A menu or modal keeps focus inside. Open Settings to check Appearance and Keyboard shortcuts.
- Try a direct link such as `Huo.html#tasks/pilot-review`, `#files/pilot-guide`, `#chat/pilot-b`, `#projects?project=Relay` or `#settings/shortcuts`. Reload restores the destination and clears the in-memory draft. An unknown conversation shows a missing state.

## Shared source and boundaries

The fork verifies 57 inputs from the [MIT source](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7) before preparing the client. HF-09 adds the original command content and picker row, the query and view reducer, accent folding and grouped ranking, browser navigation calls and the single-window focus controller. The build checks that each module contributes code. Huo owns the destinations, data adapters and translated labels.

| Surface | Pilot behaviour |
| --- | --- |
| Search | The root shows recent conversations and commands. Scoped views preserve the parent query. Ranking runs locally on metadata. Search can load settled and archived metadata without sending the query. The history field still handles message text. |
| Focus | The controller remembers each visible area and waits for an asynchronous destination. Opening a chat from Projects targets the composer, avoiding a spurious sidebar card read. Repeated keys and composition events cannot accept a result. |
| Routes | Loopback accepts the project, chat, task, file and settings entry paths in the [test host](../../tests/hf04_server.py). This includes `/p/sample/atlas`, `/chat?agent=codex&thread=pilot-a` and `/settings#keybindings`. Fragments work offline. Browser history handles Back and Forward. Toolbar arrows stay within the current session. |
| Access | A fixed set of actions can open a view or move focus. A task title, path, extra URL or action field cannot select a command. The only new read is a loopback GET of two synthetic task summaries and two fixed file excerpts. No filesystem, provider or production workspace access is involved. |

## Verification and limits

The [pilot job](../../.github/workflows/hf04.yml) pins the matching client revision and checks both entry points. The local TypeScript build, bundle inspection, 15 dependency notices and 17 Node checks passed. The focused run passed 154 Python tests including 17 new browser cases. They cover keyboard, touch, English and Spanish, composition, missing and archived links, failed reads, a misleading action field, draft selection and offline navigation. The local comparison uses invented data in both themes at 390 × 844, 1440 × 900 and 1920 × 1032. It includes the previous selector, the new palette, grouped results, tasks and keyboard shortcuts.

The gallery compares pilot versions. A matched review against the reference and real-device checks remain open. Project routing uses sample labels and a fixed fixture alias. Production identity belongs to HF-29. Tasks and files are navigation examples. Execution, live files and a client switch remain outside this milestone. HF-10 covers adaptive details and child views.
