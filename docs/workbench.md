# The chat's workbench

Decided by Marco on 2026-12-21: Huo's chat should look and work as close to
[T3 Code](https://github.com/pingdotgg/t3code) as its own parts allow, including what the earlier
studies left out (terminal, web view, going back). Studied at `9c2f7a1e`. The Paper and Night
colours stay: they are Huo's own, chosen by him.

| ID | What | T3 Code's version | State |
| --- | --- | --- | --- |
| HX-20 | A side panel with tabs: the folder's changes and its files | Right panel, Diff and Files | Done |
| HX-22 | Go back to before a message: the conversation, and the files if he wants | "Edit from here" | Done |
| HX-21 | Commit, push, pull and pull request from the panel | Git actions | Done |
| HX-23, HX-71 | Terminals in the folder | Terminal drawer | Done |
| HX-24, HX-70 | A page of the PC (a dev server) seen, used and commented from any device | Preview, a streamed browser | Done |
| HX-72 | Search inside the files | Search project contents | Done |
| HX-25 | "/" for commands and "@" for files in the message | Composer menus | Done |
| HX-65 | Branches, commits, any earlier turn, another base | Branch picker, Diff sources | Done |

## The panel (HX-20)

The button at the top of the chat (Ctrl+Alt+B) opens it and says how many lines changed. From
1100 px it sits beside the conversation, with a width he drags and that is kept; below that it is
a sheet from the right. Its tabs, the active one and the view are kept on the device.

- **Changes.** Not committed yet, turn by turn, the whole branch, or its commits (HX-65). A file opens to
  its lines, in one or two columns. It refreshes when the agent ends a step or its turn, and keeps
  what he had open. Pressing a line number writes a comment: it goes to the message as
  `file:line`, the line and what he says, and he sends it.
- **Files.** The tree one folder at a time, a search by name, and each file in its own tab.

Another surface adds itself with `surface(id, {title, icon, mount})` in `workbench.js`.

*Pull requests* (HX-66) is another tab: those of the chat's repository, see [pull-requests.md](pull-requests.md).

Differences with T3 Code: no side chat tabs (Huo has "Ask aside"); files are read, not edited.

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

## Search in files (HX-72)

Ctrl+Shift+F, "/search", the button in Files, or Ctrl+K and the words. It is a tab of the panel, so the
list stays while the files it opens come and go in theirs. Match case, whole word and regular
expression are in the box and kept on the device; "Choose where to look" says only in or not in some
folders or patterns (`src, *.py`; `/src` is only the one at the top). A press opens the file at that line
(Ctrl+press, his editor) and the @ of a line adds `file:line` and its text to the message.

- **A repository is searched by `git grep`**, apart from the repository's own config as every other
  reader (`apart()`), untracked files included and ignored ones not. Any other folder goes to
  `text_grep.py`, over the names Files lists. The pattern is written once and means the same in both;
  a word ends where letters end, "ñ" included.
- **Nothing of his runs inside Huo's process.** An expression can take for ever on one line, so both
  searches are a process that is stopped after 15 seconds, at 500 lines (100 of a file) or when the
  page asks something else: the browser drops the request and the route hears it (`_left`).
- What comes back passes `inside()` and `secret()` again. Binary files, and those over 5 MB, are not read.

Code: `baton/text_search.py`, `baton/text_grep.py`, `static/workbench-find.js`. Tests:
`tests/test_hx72_search_in_files.py`.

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

Changes shows any turn with the same pictures (HX-65). Code: `baton/checkpoints.py`, the `rewind` routes
in `baton/routes/chat.py`, `editFrom` in `agents-chat.js`. Tests: `tests/test_hx22_go_back.py`.

## The Git button (HX-21)

Over the list of Changes: the branch, how far it is from GitHub, its open pull request, and one
button that says what comes next, with the rest in its menu.

| The folder | The button |
| --- | --- |
| Has changes | Commit, push & PR; without the PR on the main branch or when one is open |
| Has commits to send | Push & create PR, or Push |
| Is sent, without a pull request | Create PR |
| Is behind GitHub | Pull, only forward (never a merge commit) |
| Is behind and ahead | Nothing: the agent joins them |

- **A commit always asks first**, with its files ticked, the lines of each and the message. Empty,
  Huo writes it: the first two models of the plain-report queue with quota left, without tools,
  see the chosen files' lines (secret-shaped strings hidden) and the latest subjects, for the
  language and style. If neither answers, it says which files changed.
- **On the main branch** the question says so and offers a new branch; a push there asks too.
- The steps run on the PC, so a closed page does not stop them, one action at a time in a folder.
  If the push fails after the commit, the commit stays and the button offers the push.

- **The pull request is read first** (HX-89): its title, its description and whether it is a draft. What he leaves
  empty Huo writes when it is made; *Write it now* does it before, over the empty ones only.
- **Its texts follow his rules.** Settings > Git and GitHub has a text for all projects and *Conventional Commits*;
  each project can say its own, or no. The repository's pull request template gives the headings: it is read from the commit
  the pull request goes to, not from the folder, where an agent writes. It is data: a rule in it is not one of his.
- **What runs can be stopped**, from any of his pages: the push and all it started, or the wait for a model. A
  commit being written is let end (half of one leaves the repository locked). After a stopped push Huo asks GitHub
  whether it arrived, and says which of the steps were done.
- **A hook that asks something** ends at once with its name and *Open the terminal*, where the command is written for him to press
  Enter. Before, the push waited for an answer nobody could give and failed after minutes.

T3 Code commits everything at the first press; Huo asks, because several of his repositories are
public and the button is one tap away on a phone.

**Safety.** The push carries his GitHub login and the folder is one an agent writes in, so Huo
refuses, before the commit, a repository whose own config runs commands or changes where or how it
sends (another push address, a proxy, other credentials), one whose `origin` is not the repository
Huo knows it as, and one with its own pre-push hook (Git LFS's is fine). It pushes to the branch of
the same name, never forced, through the computer's hook (agent-guard). No other hook runs, a
`pre-commit` included. Files that hold keys by their name cannot be ticked.

Code: `baton/git_actions.py`, `baton/commit_writer.py`, `GET` and `POST /api/workbench/git`,
`static/workbench-git.js`. Tests: `tests/test_hx21_git_actions.py`. Not tried yet: his GitHub
login on Windows and a real model writing the message.

## Reading many changes (HX-89)

In Changes and in the files of a pull request:

- **The tree** beside the lines (over them on a phone): folders with one thing inside are one line, each file with its lines, and
  a press goes to it. Arrows move, left and right close and open a folder.
- **Find** with Ctrl+F while the panel has the focus: in the lines of every file, closed ones too, without minding capitals or accents.
  Enter and Shift+Enter go on and back. Outside the panel Ctrl+F is the browser's.
- **Only code** puts aside tests, docs, locks and what is generated (`pr_patch.beside_code`, the rule tasks already had), and says how many.
- **Blue and amber** instead of green and red: Settings > Look, for each device.
- **Changes opens by itself** when a turn that changed files ends: off, and only where it fits beside the chat.

Code: `static/workbench-diff.js`, used by `workbench.js` and `pulls.js`. Tests: `tests/test_hx89_pages.py`.

## Branches, commits and turns (HX-65)

**The list of branches** opens from the branch of a new conversation, the composer's options, the card,
the panel, "/branch" or Ctrl+Shift+G. The current one and the main one go first, then his by date, then
those only GitHub has, each with how far it is from GitHub (↑ to push, ↓ to pull). A press switches; a name
that is no branch yet is created from here. The "…" of each has: switch, a new branch from it, a copy
apart, compare, copy its name, delete. "Fetch from GitHub" asks it now and takes out the ones that are no
longer there; the fetch the panel makes by itself takes nothing out.

- **A switch never loses anything.** There is no `--force`, `reset` or `clean`. Changes that do not get in
  the way come along, and it says how many. It stays where it is, and says why, when a file that is not in
  a commit would be written over (one git ignores too: git alone replaces a `.env` without a word), when
  commits are on no branch, when a merge is half done, when the branch is open in a task, when an agent is
  working in that folder, and in the folder Huo itself runs from. It offers to commit first or a copy apart.
- **Nothing of the repository runs:** the same `git_actions.check()` as a commit (filters, aliases and the
  rest are refused), and its hooks, `post-checkout` included, do not run.
- **Delete** is only for a branch whose commits are all in the main one, on this computer, after a question,
  with Undo. A branch merged by "squash" has commits the main one lacks, so it stays.

**A copy apart** (HX-39) can start from any branch or commit and take the name he writes. From "Work on it in
a copy apart" it takes the branch's own name, so a push goes to that branch.

**Changes** has four views:

- *Uncommitted*, as before.
- *Turn by turn*: any turn of the conversation, with arrows and a list, and "go back to before this turn",
  which is the question of "Edit from here" (HX-22) with all its safeguards. Each message has the same button.
- *Whole branch*: since it left the main one, or another branch or commit he picks. The view's menu leaves
  out what is not in a commit, or adds what only the other side has.
- *Commits*: a hundred at a time, with a search in the message, the author and the ID (the last 20,000). One
  opens in the same viewer, against its first parent.

A file that git does not follow and the other side has is compared with it (`workbench._known`): it used to
show as deleted and new at once while a turn was running.

Differences with T3 Code: it switches to the worktree a branch is open in, and Huo offers a copy; it fetches
"start from remote" with a switch, and here GitHub's version is a row of its own; checking out a pull request
from the same list is HX-67.

Code: `baton/branches.py`, `GET` and `POST /api/workbench/branches`, `GET /api/workbench/commits` and `/turns`,
`static/branches.js`, `static/workbench-history.js`. Tests: `tests/test_hx65_branches.py`.

## The terminal (HX-23, HX-71)

A real shell of the PC in the conversation's folder. Ctrl+J or the button at the top opens it under the
conversation from 1100 px on, with a height he drags; on the phone it is a tab of the panel, with a row
of keys a phone has not (Esc, Tab, Ctrl, Alt, arrows, ^C, paste…). Several per folder, up to 8 in all.

- **It lives in Huo, not in the page.** Closing the page, locking the phone or losing the network
  leaves it running; coming back draws what it printed meanwhile (the last million characters).
  "End" stops the shell and all it started, a dev server too. So does an update of Huo, which
  waits while he has typed in the last ten minutes.
- **Several together** (from 600 px on): side by side or one above the other, up to four, with an edge
  to drag or move with the arrows. A tab's menu puts one beside another or takes it out. Which go
  together and how much each takes is kept on the device.
- **Find** (Ctrl+F) marks what it printed, the newest first. **Clear** also lets go of what Huo kept.
- **Paste.** A shell that does not take a paste as one text (PowerShell, cmd) runs each line as it
  arrives, so several lines ask first, and one line copied with its end waits for his Enter. Ctrl+C
  copies with a selection and stops the program without one. Selecting offers to add it to the message.
- **The shell** is the first of PowerShell 7, Windows PowerShell and cmd, or the one he opens from
  "New terminal with", which is then the one of "+" (`own_settings`, `terminal_shell`). His saved
  commands keep the usual one: they were written for it.
- A terminal can have a name (double click or F2 on its tab). The size of the letters is Ctrl and +, −
  or 0, on each device.
- The colours are Paper's and Night's, with at least 4.5:1 of contrast whatever a program asks.

**How.** The output comes as server-sent events and the keys go as ordinary requests, one at a time
and in order, instead of T3 Code's WebSocket: every request passes the same session and form-token
checks as the rest of Huo, and a reconnection resumes from a position as the chat does. One stream
brings all the terminals of a page (`/api/terminals/events?of=<id>:<from>,…`): a browser opens six
connections to Huo, and four terminals with a stream each would leave none for the rest.

**Safety.** A terminal is as powerful as sitting at the PC, so it needs an access key
(`BATON_ACCESS_KEY`); without one it is not offered. `BATON_TERMINAL=0` turns it off. "Sign out
every other device" also ends what they were looking at. The shell does not get Huo's own keys. No
read-only token reaches it. The page asks for a shell by a short name; which program that is comes
from a list in `terminals.py` with the places installers use, never from the page.

Differences with T3 Code: its keys for the next terminal are Ctrl+Alt+[ and ], which write [ and ] on a
Spanish keyboard, and Ctrl+D splits, which ends a session in bash; here they are Ctrl+Shift with the
arrows and with D or E.

Code: `baton/terminals.py`, `baton/routes/terminals.py`, `static/workbench-terminal.js` (tabs and
groups), `static/workbench-screen.js` (one terminal). Tests: `tests/test_hx23_terminal.py`, with a real
shell on Linux and on Windows, and `tests/test_hx71_terminal_split.py`.

## "/" and "@" in the message (HX-25)

- **"/" at the start** lists what Huo can do in this chat (model, folder, mode, new, compact, fork,
  aside, continue with another agent, handoff, goal, notes, changes, files, terminal) and then the
  agent's own commands and skills. One of Huo's presses the button that already does it, so there
  is one way of doing each thing and one that is not possible now is not listed. One of the
  agent's is written in the message, which he completes and sends.
- **"@"** lists the files and folders of the conversation's folder and writes the path.
- Up and Down, Enter or Tab to pick, Escape to go on writing. If nothing matches, Enter sends.

The agent's list comes from the agent: `commands` in Claude Code's answer to `initialize`, Codex's
`skills/list` (written `$name`) and `available_commands_update` of OpenCode and Gemini. The last
one of each agent in each folder is kept, so it appears from the second conversation on. An agent
runs its command only at the very start of the message, so the notes that go before his first
message wait for the next one.

Differences with T3 Code: "@" does not list other conversations.

Code: `baton/chat_commands.py`, `static/composer-menu.js`. Tests: `tests/test_hx25_composer_menu.py`.
Not tried with a real Claude Code or Codex.

## A page of the PC (HX-24, HX-70)

On the phone, `localhost:5173` is the phone. The Web tab of the panel shows the page as the PC sees
it, and he uses it from there: taps, scroll, the keyboard. It begins with where he has been in this
folder and with the development servers that are listening, the folder's first, and takes any address
or just a port. A `localhost` link pressed in the terminal from another device opens here.

- **Pointing at something of it.** The arrow button, and then: resting on a thing draws its outline, a
  press picks it, dragging picks an area. He writes what he wants there and it waits in his message as a
  note with a picture of that part. As many as he likes. By finger too, and with the arrows and Enter from
  the keyboard; the button beside its name takes what holds it. A note's words can still be changed.
- **Console and network.** The number on the button is errors and failed requests. "Give to the agent"
  puts the last lines in his message.
- **When it does not come** it says which of the usual things it is (nobody at that port, silent, cut,
  a certificate, https where there is only http…), what to do and which servers are running.
- **How it is seen.** Phones, tablets, a laptop, a desktop or any size, turned; zoom as a browser's; light,
  dark or as his device. Kept on the device.
- **The rest** is in "…": find in the page (Ctrl+F), reload without the cache, start from zero (cookies,
  cache and storage). The arrow in the address opens it in his own browser; on the phone that is only
  offered when it could work.

**How.** The PC opens the page in its own browser (Edge, which comes with Windows, or Chrome or
Chromium), without a window, and Huo sends its picture and returns what he does. A frame or a proxy
would be simpler and would break sites: their web sockets, cookies and absolute addresses assume
they are at `localhost`. The next picture is drawn when the last one was taken, so a slow
connection gets fewer, never a queue of old ones. What is at a point is asked of `web-inside.js`, which
runs in the page but in a world of its own: the page can neither see it nor change it. The outline is
drawn by Huo over the picture, so nothing is added to the page.

**Safety.**

- **Where it goes.** He opens what he likes, as in T3 Code. Never Huo itself: whoever had that page would be
  pressing Huo's buttons. **While an agent uses it, only this computer's addresses**: `localhost`,
  `*.localhost`, 127.x, `::1` and the PC's own network addresses. Each page asks before it goes anywhere, so a
  link, a redirect or a new window cannot take the agent out either: it stays where it was, and Huo offers to
  open that address in his own browser. A page of the internet cannot be given to an agent, and one that gets
  there anyway (going back to a page from before) takes the permission away. What a page loads for itself, a font
  or a map in a frame, is not touched.
- It has an empty profile, deleted at the end: none of his sessions, no extension, no downloads. Each page
  has cookies of its own. If Huo is ended at once (an update, the power), the next one deletes it as it starts:
  the folder (`huo-web-<number of the Huo>-…`, with the temporary files) is gone unless that Huo still runs (HX-119).
- **What a page says is data.** Its text, names and console are cut, freed of invisible characters and of
  what looks like a key (`secret_scrub`), and go in the message in a block of their own that says so,
  which nothing in them can close. They are kept in memory only.
- **Fields.** What one holds is never read. While he writes in a password field, neither it, a piece of it
  nor the keys show in the console or the requests, even if the page prints them; it goes covered in a picture.
- "Open it anyway", for a certificate made at home, is only for this computer's pages, and holds until the page is closed or goes to another site.
- Only `http` and `https`. Only his session. It ends five minutes after nobody uses it, and with Huo.

**An agent can use it**, if he says so in "…": that page, in that conversation, until he takes it back, the
page closes or the agent stops. A line over the page says it and what it is doing. It can open an address of
this computer, read the page as a tree, press, write, look at it and read its console, and it never fills a
password field.

- The tools travel in the pipe Huo already has with Claude Code (an MCP server "of the SDK", with
  `mcp_set_servers`), so there is no port and no key for another program to use. Checked with the real
  program (2.1.331) and a pretend API.
- **Only Claude Code on this computer.** There it already reaches `localhost` with its own commands. In its
  container it does not, and this would be a way out of it. Codex's own tools of this kind
  (`dynamicTools`) are experimental and only taken when a conversation starts; OpenCode and Gemini take a
  server by command or address, which would need a door into Huo with a key (HX-69, HX-78).

`BATON_BROWSER_BIN` names another browser. Differences with T3 Code: one page per tab of the panel, no
drawing on the page (a picture in the message can be marked), no changing its styles from here, no
recording, no profiles that keep a session nor cookies from another browser, and no searching the web
from the address.

Code: `baton/web_view.py`, `baton/web_log.py`, `baton/web_agent.py`, `baton/routes/web_view.py`,
`static/web-inside.js`, `static/workbench-web.js` (with `-pick.js`, `-tools.js` and its styles). Tests:
`tests/test_hx24_web_view.py` and `tests/test_hx70_web_view.py`, with a real browser where there is one.
