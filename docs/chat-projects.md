# Projects: add, clone, create, publish, and what each one starts with (HX-68)

A project of the chat is a folder of this computer. Until 2026-12-22 they were only the clones under
`BATON_LOCAL_ROOT` and the folders of `BATON_WORK_FOLDERS`. Now they are also added from the page: Ctrl+K,
"Add a project", at the end of the list of folders of a new conversation, on Projects and on
`/settings#projects`.

## Where a project can be

Only inside the folders Huo may already use: `BATON_LOCAL_ROOT` and the ones of `BATON_WORK_FOLDERS`. The page
names a folder by one of those and a path inside it, never by a whole path. `..`, `.git`, a link that leaves the
folder and a folder inside another repository are refused, and a stored path is looked at again each time it is
used. A folder that turns into a link to somewhere else later is as if it were not there.

| | What it does |
|---|---|
| New project | A folder that did not exist, with Git, a `README.md` and one commit. The name can have accents; the folder does not |
| A folder of this computer | One he has. It is not changed; with "Start Git in it", `git init` and nothing else |
| From GitHub | `owner/name` or `https://github.com/owner/name`. His own ones are listed when there is a token |

One without an address on GitHub is `_local/<name>`: no account of GitHub can begin with `_`, so it is never
mistaken for a repository.

## A clone

- Only `https://github.com/…`. No other host, ssh, `ext::`, `file:`, port, user or password in the address.
- Git is run without a shell and never asks: no terminal prompt, `--` before the address, every other protocol off.
  A private one comes with the login git already has on this computer.
- Nothing of the repository runs: no hooks (nor the ones of his git template), no submodules, no
  installing. Files kept in Git LFS stay as pointers, and the page says how to bring them.
- It is made in `.huo-making/<id>` beside its place and moved there when it is whole. An error, a Cancel or an hour
  leaves nothing; what a power cut left goes at the next start. Something that is already there is never touched.
- Two at a time. The dialog can be hidden: a notice says when it ends.

## On GitHub

"Put it on GitHub" is on a new project, in its settings and in the panel's Git, for one that has no address. The
page says the account and the name before he presses, and **private is what is chosen** until he says otherwise.
Huo asks GitHub for a private repository, looks at what was made, and sends nothing if it is not private.

It stops, with the names, if a file that looks like a key (`.env`, `id_rsa`, `*.pem`…) is in a commit, now or in
an earlier one: deleting it later does not take it out of the history. It also stops with no commit yet, a merge
half way or an address already there. If the repository is made and the push fails, the address stays and the Git
button sends it later. No agent can do this: it needs the page's own token.

Its conversations, commands and notes go along to its new name. That is why it waits while a conversation has a
copy apart: a copy would keep the old one.

## What each one has of its own

Its settings open from the menu of any of its conversations and from `/settings#projects`.

- **Name, icon and place.** Two letters with a colour, a drawing, or a picture of the project (PNG, JPG, GIF, WebP,
  SVG or ICO, up to 1 MB, shown as a picture and never as a page). "Keep it first" is the pin of the list.
- **What a new conversation starts with**: agent, model, effort, permissions, and his folder or a copy apart. The order
  is what he chooses in the conversation, the project, [Settings](settings.md), and the last one he used.
- **More freedom is asked.** A start that lets the agent do more than his usual one ("All permissions", "On this
  computer", edits without asking) is refused by the server until he says yes to what it means. Less is just saved.
  A file of a repository cannot set any of this.
- **How the branches of its copies begin**, `huo/` when it is empty.
- **Take it out of the lists.** It deletes nothing: the folder and its conversations stay, and it can be put back.

## Up to date

"Update now" fetches the branch and goes forward. "Keep it up to date" does it every ten minutes, one project at
a time, and only on the main branch, with nothing changed and no agent at work in the folder. It never merges,
never forces, and stops if an ignored file (a `.env`) would be replaced. The folder Huo runs from is not in this: it
[updates itself](self-update.md).

## In the code

`baton/projects.py` (what is kept, the folders, the start), `baton/project_sources.py` (clone, create, publish,
follow), `baton/routes/chat_projects.py`, `static/projects-loader.js` (on every page: names, marks and the door)
and `static/projects.js` (the dialog, loaded when it opens). Table `own_projects`.
