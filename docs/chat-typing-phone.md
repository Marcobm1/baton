# Typing in chat on the phone (GN-108, 2026-12-03)

Idea from T3 Code (`apps/web/index.html`, `softwareKeyboard.ts`), see the
[review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121). It covers both chat
pages: the local model chat (`chat.js`) and the agents chat (`agents-chat.js`).

## What changed

| Where | Keyboard (desktop) | Touch screen |
| --- | --- | --- |
| Enter | sends (the local chat queues while the model works) | adds a line |
| Shift+Enter | adds a line | adds a line |
| Ctrl/Cmd+Enter | sends | sends (a tablet with a keyboard) |
| Enter key label (`enterkeyhint`) | `send` | `enter` |

- "Touch screen" is `matchMedia("(pointer: coarse), (hover: none)")`, read at each
  key press, and the key label follows it if it changes. The send button always
  sends, so nothing depends on the rule: a phone has no Shift-Enter that is easy to hit,
  and a stray Enter used to send half a message.
- `interactive-widget=resizes-content` is in the viewport meta of `base.html` and
  `login.html`. Chrome on Android then resizes the page to the space above the
  keyboard (like `100dvh` does), instead of sliding the page up and hiding the
  header. Safari ignores it; nothing breaks there.
- **Tab bar**: while the composer has focus the bottom tab bar is hidden
  (`html.composer-focus`, `chat.css`, phone widths only) and the page loses the
  space reserved for it, so the header and the composer both fit above the keyboard.
- No JavaScript: the chat needs it anyway; other pages are untouched.

## Fixed-bottom elements checked

| Element | Result |
| --- | --- |
| Tab bar (`.tab-bar`, `position: fixed`) | hidden while the composer has focus |
| Toast (`.toast`, `bottom: tab-h + 1.3rem`) | only on pages without a chat composer; sits above the keyboard because the page resizes |
| Chat history drawer (`.chat-sidebar`, `top: 0; bottom: 0`) | follows the resized page |
| New task form | nothing is fixed or sticky at the bottom; it scrolls normally |

## Two details that were bugs on the first try

- The tab bar must not move while a finger is on a control. Tapping a chip
  (model, effort...) while typing blurs the field; if the tab bar came back then,
  the chip would move between touch start and click and the tap would be lost
  (`test_chat_settings_browser.py` caught it). So the bar leaves when the **field**
  is focused, and returns only when focus leaves the whole composer area
  (`[data-chat-dock]`), not when it moves between the field and its chips.
- The send button ignores `mousedown`'s default, so tapping it keeps the field
  focused: the keyboard stays up and the tab bar does not flicker after each message.
  The cost: the keyboard does not close on send; tap outside the composer to close it.

## Drafts (GN-107)

Unchanged: `drafts.js` listens to the textarea's `input` events and its `value`
setter, which this change does not touch ([drafts](drafts.md)). A new line typed
with Enter on a phone is saved like any other text.

## Checked by

`tests/test_chat_composer_browser.py` (`BATON_VISUAL_SMOKE=1`): at 360 px with
touch, light and dark (Enter adds a line, the button sends, the field keeps focus,
the tab bar is hidden while typing and back after, header and composer inside the
viewport, no horizontal scroll); Ctrl+Enter on a phone; desktop Enter and
Shift+Enter; both chats. The older browser tests that sent with Enter on a phone
now press Ctrl+Enter, which sends on every layout.
