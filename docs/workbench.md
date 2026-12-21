# The chat's workbench

Decided by Marco on 2026-12-21: Huo's chat should look and work as close to
[T3 Code](https://github.com/pingdotgg/t3code) as its own parts allow, including what the earlier
studies left out (terminal, web view, going back). Studied at `9c2f7a1e`. The Paper and Night
colours stay: they are Huo's own, chosen by him.

| ID | What | T3 Code's version | State |
| --- | --- | --- | --- |
| HX-20 | A side panel with tabs: the folder's changes and its files | Right panel, Diff and Files | Done |
| HX-22 | Go back to before a message: the conversation, and the files if he wants | "Edit from here" | Done |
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

## Going back (HX-22)

His own messages have Copy and "Edit from here". It opens a question that says what would happen
to each file, and he picks: go back and keep the files, or go back with them.

- **The conversation** goes on in a new thread with the same name, from before that message, whose
  text returns to the box. The old version is archived with everything it had, so nothing is lost.
  The agent starts a new session that reads the conversation up to there as text (as a fork from
  an earlier answer does), not its own memory of it.
- **The files.** At the start and the end of each turn Huo keeps a picture of the folder: a git
  commit no branch holds, made with a copy of the index and kept under `refs/huo/checkpoints/`.
  The index, the branch and the files are not touched, a push does not send it, and it goes after
  30 days or with the chat.
- **Only what the agent changed goes back.** T3 Code returns the whole folder, his own edits
  included, and asks for a separate worktree because of that. Huo's chats work in his own clone, so
  a file that also changed outside the agent's turns stays as it is and is named. The branch and
  its commits never move: after going back, a commit of the agent shows as changes to undo.
- **Undo**, for as long as he has not written: a picture is taken right before, too.

The files stay, with the reason said, when the folder has no repository, is on another branch, has
over 100 MB of new files, or its git config would make git run a command; and for a message that
joined a turn already running. If the files change while he decides, he is asked again.

Changes has "Latest turn" with the same pictures. Code: `baton/checkpoints.py`, the `rewind` routes
in `baton/routes/chat.py`, `editFrom` in `agents-chat.js`. Tests: `tests/test_hx22_go_back.py`.
