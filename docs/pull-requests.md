# Pull requests and issues (HX-66)

`/pulls` and `/issues` (in the menu, "Pull requests") list those of every repository; the tab *Pull requests* of the chat's
panel lists those of the chat's repository. It is one view, `static/pulls.js`, over one reader, `baton/pulls.py`.

## What it does

- **The list**: open, merged, closed or any; everyone's, his, waiting for his review or assigned to him; by repository; failing,
  approved, with changes requested or drafts; and a search box that also takes GitHub's own words (`label:bug`) and opens a pasted
  link, `owner/repo#12` or, with a repository chosen, `#12`. Each row says the first thing in the way: checks, conflicts, changes
  requested, draft, a review. "All" is of his repositories; "Opened by me" also has the ones in other people's.
- **One**: description, checks with their log on GitHub, how the failed ones end, reviewers, conversation, comments on their line,
  commits, and the changed files in the same viewer as the panel's Changes.
- **His presses**: comment, reply, resolve, comment on a line now or with the review, approve, ask for changes, edit title and
  description, draft or ready, update the branch, run failed checks again, close, open again, merge (merge commit, squash or rebase:
  only what the repository allows), delete the branch; for issues also create, and close as done or as not planned.
- **Work on this**: opens a chat (`/chat?about=owner/repo#12`) or a task (`/tasks/new?repo=…&issue=3`) with it.

## Rules it keeps

- **Nothing by itself.** Every change is a press of his, with Huo's form token. Closing, merging and deleting a branch ask first and
  name what they will do; "Cancel" has the focus.
- **A rule of a branch is never passed over.** GitHub's API merges for an owner even when a protection is not met. So before merging
  Huo reads the pull request again and goes on only with `CLEAN`, `UNSTABLE` (a check failed that no rule requires: the question
  says so) or `HAS_HOOKS`; with anything else it refuses, whatever the page sent, and there is no "merge anyway". The merge carries
  the commit he saw, so a push in between stops it.
- **A branch is only deleted** when its pull request ended, it is not the main one nor of a fork, it has no newer commits and no other
  open pull request goes into it.
- **What people wrote is data.** On the page it goes through the chat's Markdown, which escapes it; tags, comments and characters
  nobody sees are taken out first, pictures stay links (loading one tells its server that he is reading), and a block of commands is
  not offered to the terminal. An agent gets it as a document between two marks made for that time, named as untrusted. A task from an
  issue in which anybody else wrote is held like those of the inbox ([task-inbox.md](task-inbox.md)): limited permissions, and its pull
  request waits for him.

## What it asks of GitHub

It uses the login Huo already has (`GITHUB_TOKEN`, or `gh auth token`) and adds none. Lists and details are GraphQL, one question each,
about one point of the 5,000 an hour. GraphQL has no ETag, so an answer is kept: 45 seconds a list, 15 one of them, and it stands while
GitHub is paused or does not answer. A page in view asks once a minute, every 20 seconds while checks run.

With `gh auth login` everything works. A fine-grained token needs, besides reading Contents and Metadata:

| To | Permission |
| --- | --- |
| see them, comment, review, edit, draft, close | Pull requests: read and write; Issues: read and write |
| merge, update or delete the branch | Contents: read and write |
| see checks | Commit statuses: read, and Actions: read for the logs. Check runs of Actions are not always given to these tokens: they show as "No checks" |
| run the failed ones again | Actions: read and write |

Without one of them GitHub refuses, and the message says which it was.

## Left out

Merge queues and stacked pull requests, automatic merging of one, reactions, editing or deleting a comment already sent, choosing
reviewers, labels or the base branch, a pull request that undoes another, artifacts of Actions, saved views and the guided review: GitHub's
page is one press away. Avatars are not loaded, because that asks GitHub's servers for each one.

Tests: `tests/test_hx66_pulls.py`, with a GitHub in memory (`tests/fake_github.py`). Nothing contacts the real one.
