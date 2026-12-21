# The chat's workbench

Decided by Marco on 2026-12-21: Huo's chat should look and work as close to
[T3 Code](https://github.com/pingdotgg/t3code) as its own parts allow, including what the earlier
studies left out (terminal, web view, going back). Studied at `9c2f7a1e`. The Paper and Night
colours stay: they are Huo's own, chosen by him.

| ID | What | T3 Code's version | State |
| --- | --- | --- | --- |
| HX-20 | A side panel with tabs: the folder's changes and its files | Right panel, Diff and Files | Done |
| HX-22 | Go back to before a message: the conversation, and the files if he wants | "Edit from here" | |
| HX-21 | Commit, push and pull request from the panel | Git actions | |
| HX-23 | A terminal in the folder | Terminal drawer | |
| HX-24 | A page of the PC (a dev server) seen from the phone | Preview, a streamed browser | |
| HX-25 | "/" for commands and "@" for files in the message | Composer menus | |

## The panel (HX-20)

The button at the top of the chat (Ctrl+Alt+B) opens it and says how many lines changed. From
1100 px it sits beside the conversation, with a width he drags and that is kept; below that it is
a sheet from the right. Its tabs, the active one and the view are kept on the device.

- **Changes.** Not committed yet, or the whole branch since it left the main one. A file opens to
  its lines, in one or two columns. It refreshes when the agent ends a step or its turn, and keeps
  what he had open. Pressing a line number writes a comment: it goes to the message as
  `file:line`, the line and what he says, and he sends it.
- **Files.** The tree one folder at a time, a search by name, and each file in its own tab.

Another surface adds itself with `surface(id, {title, icon, mount})` in `workbench.js`.

Differences with T3 Code: no pull request, subagents or side chat tabs (Huo has them on their own
pages and in "Ask aside"); files are read, not edited.

### What keeps it safe

An agent writes in these folders and Huo reads them on his computer, so:

- the page names a folder by its key and never by a path; a path inside it is resolved, links and
  junctions included, and must end inside; `.git` cannot be read;
- git runs without what the repository's own config could make it execute (file monitor, external
  diff, text converters, pager). `workbench.planted()` names what a write would run (filters,
  hooks, aliases…) for HX-21 and HX-22 to refuse;
- files that hold keys by their name (`.env`, `*.pem`, `id_ed25519`, `auth.json`…) are listed with
  a lock and never opened;
- text is set as text; an image is served without scripts. Nothing here writes, and the read-only
  tokens cannot use it.

Code: `baton/workbench.py`, `baton/routes/workbench.py`, `static/workbench.js`,
`workbench-loader.js` and `workbench.css`. Tests: `tests/test_hx20_workbench.py`.
