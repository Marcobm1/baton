# Keyboard shortcuts

`Ctrl+/` (or `?` when not writing) shows them in a chat; **Settings → Keyboard shortcuts** shows them all and
changes them. They hold on every device: what he changed is in the database (`own_keys`), and only that.

- Press one and then the keys. Esc leaves it as it was. A shortcut needs Ctrl or Alt, or is F1 to F12: a letter
  alone is for writing. Up to three for one thing.
- If the keys were of another, they are taken from it and the page says so. The ones that belong to a text box
  or to the terminal (Enter, Esc, Shift+Tab, `Ctrl+C`…) are shown and cannot be changed or taken.
- A letter or a digit is where it is on the keyboard; a sign is the one that comes out, so `Ctrl+/` is Ctrl, Shift
  and 7 on a Spanish keyboard. On a Mac, Ctrl is ⌘.
- The browser keeps some for itself (`Ctrl+N`, `Ctrl+T`, `Ctrl+W`, `Ctrl+Tab`): they never reach a page.
- **Enter in the message** sends, or starts a line: then `Ctrl+Enter` sends and `Ctrl+Shift+Enter` does the other
  thing (into the turn, or wait). On a phone Enter is always a line.
- `F6` and `Shift+F6` go from one part of the page to the next: the list, the conversation, the message, the panel,
  the terminal. Each part remembers where he was.

## In the code

`baton/keys.py` is the one list: name, group, keys and whether it is fixed. Every page carries it, and a script asks
`HuoKey.is(event, "jump")` (`static/keys.js`), never `event.key`. A new one is a line there, its name `keys_<name>` in
`i18n.py`, and either an action in `static/chat-keys.js` (it also goes to `Ctrl+K`), one for every page in `keys.js`,
or a script of its own that asks `HuoKey.is`.
