# Read-only API tokens (GN-205, 2026-12-10)

A helper program (first user: the Telegram assistant, `Marcobm1/asistente-telegram`
TG-02) needs to *read* where things stand in Huo: projects, quotas, machines,
alerts, tasks and what waits on the owner. It must never start a task, press a
button or read anything else.

Since HX-78 there is another kind (`baton_ch_…`), for agents that use the conversations:
[outside-agents.md](outside-agents.md). It is kept and revoked in the same way, and
neither kind opens what the other does.

## What a token can do

With `Authorization: Bearer <token>` a program may make exactly these requests:

| Method | Path | Returns |
| --- | --- | --- |
| `GET` | `/api/projects` | every STATUS.md the hub reads (`?refresh=1` reloads from GitHub), with `owner_actions` (GN-210, below) |
| `GET` | `/api/quotas` | the quota windows |
| `GET` | `/api/machines` | machine cards, open alerts and the unread count |
| `GET` | `/api/alerts` | open and recent alerts |
| `GET` | `/api/tasks` | running, queued and the last 10 finished tasks (GN-209, below) |
| `GET` | `/api/needs` | the tasks that wait on the owner: open PRs and owner checkpoints (GN-210, below) |

Every other request that carries a Bearer token answers **401**: any other route,
any other method (`HEAD`, `POST`, `PUT`, `PATCH`, `DELETE`) on these six paths,
and even public paths such as `/healthz` or `/login`. It never gets the login
redirect, since a program sends it. The one exception is a machine's heartbeat
(`POST /api/machines/heartbeat`), which keeps its own per-machine tokens; a read
token is refused there too.

The check lives in the auth middleware (`require_auth` in `baton/web.py`), before
any route runs, so a new route is closed to every token unless `scopes_for` in
`baton/api_tokens.py` opens it (`READ_ONLY_PATHS` for read tokens). `tests/test_gn205_api_tokens.py`
walks every registered route to prove it.

## `GET /api/tasks` (GN-209, 2026-12-10)

For the Telegram assistant (`Marcobm1/asistente-telegram` TG-14, TG-03): "what is
running, what is waiting, what finished".

```json
{
  "running":  [{"id": "...", "title": "...", "repo": "owner/repo", "agent": "claude-code",
                "model": "", "status": "running", "created_at": 1765380000.0,
                "started_at": 1765380010.0, "finished_at": null, "pr_url": ""}],
  "queued":   [{"...same fields...": "", "position": 1, "repo_position": 1, "start_after": null}],
  "finished": [{"...same fields...": "", "status": "done", "pr_url": "https://github.com/..."}]
}
```

- `running`: tasks running now (and cloud tasks sent but not finished, status `sent`).
- `queued`: local tasks in the order they will start; `position` is the place in
  the whole queue (1 = next), `repo_position` the place in its repository's line
  (0 = it waits for its `start_after` time, GN-161).
- `finished`: the last 10 finished tasks (done, no-changes, failed, cancelled),
  newest first. Times are Unix seconds.
- The fields are an **allow-list** (`TASK_FIELDS` in `baton/routes/api.py`): never
  the task details (the prompt), the message or review (they can quote logs),
  branches, worktrees or other paths. A field added to `Task` later stays out
  until it is named there. Only this exact path is open: `/api/tasks/<id>/events`
  and the artifact routes still answer 401 to a read token.

## `GET /api/needs` and `owner_actions` (GN-210, 2026-12-10)

For the Telegram assistant (`Marcobm1/asistente-telegram` TG-25, TG-27): "what is
waiting on me".

- `inbox` is how many things are new in [the inbox](inbox.md) (HX-127): a number, never what they are.
- `GET /api/needs` is the same route the "Needs you" badge polls (GN-156), now open
  to read tokens too. It answers
  `{"keys": ["..."], "items": [{"key": "...", "href": "/tasks/<id>", "title": "..."}]}`:
  the tasks whose PR waits to be merged or that stopped at an owner checkpoint,
  oldest wait first (at most 50). Only these three fields per item, never the
  prompt or logs. `POST` and the other methods still answer 401.
- Each project in `GET /api/projects` carries `owner_actions`: the titles of its
  unchecked owner tasks (the `BATON_OWNER_TAG` prefix, such as `(Marco)`, and the
  task ID removed), from `Sections.owner_actions` in `baton/project_detail.py`.
  Titles only: no description, line number or dependencies.

## How it is stored

- The raw token (`baton_ro_` + 32 random bytes) is shown **once** on `/settings`.
  Huo stores only its SHA-256 hash in `baton.sqlite3` (table `api_tokens`), like
  machine tokens. It is never `BATON_ACCESS_KEY` and never a session cookie.
- The `baton_ro_` prefix makes a leaked token easy to recognise.
- "Last used" is written at most once a minute, so polling does not mean a
  database write per request.

## Create, list, revoke

On **Settings → Access and security → Read-only API tokens**: give it a name and press *Create token*;
copy the token straight away. The list shows each token's name, when it was
created and last used, and a *Revoke* button; a revoked token stops working at
once. Only the signed-in owner can do this (session cookie + CSRF); a read token
cannot create or revoke tokens.

"Sign out every other device" (GN-154) does not end these tokens: they are
revoked one by one.

## Why this design

- **Alternatives:** share `BATON_ACCESS_KEY` (gives the helper everything and
  cannot be revoked without changing the key everywhere), or a signed session
  cookie (same problem, plus it expires after 30 days). A separate scoped token
  gives the least access and can be revoked on its own.
- **What is lost:** a token cannot be limited to one of the five endpoints, and
  it has no expiry date; revoke it when the helper is no longer needed.
- Without `BATON_ACCESS_KEY` sign-in is off and every endpoint is open on
  loopback anyway; the page says so. Tokens matter once sign-in is on.
