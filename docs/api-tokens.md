# Read-only API tokens (GN-205, 2026-12-10)

A helper program (first user: the Telegram assistant, `Marcobm1/asistente-telegram`
TG-02) needs to *read* where things stand in Huo: projects, quotas, machines and
alerts. It must never start a task, press a button or read anything else.

## What a token can do

With `Authorization: Bearer <token>` a program may make exactly these requests:

| Method | Path | Returns |
| --- | --- | --- |
| `GET` | `/api/projects` | every STATUS.md the hub reads (`?refresh=1` reloads from GitHub) |
| `GET` | `/api/quotas` | the quota windows |
| `GET` | `/api/machines` | machine cards, open alerts and the unread count |
| `GET` | `/api/alerts` | open and recent alerts |

Every other request that carries a Bearer token answers **401**: any other route,
any other method (`HEAD`, `POST`, `PUT`, `PATCH`, `DELETE`) on these four paths,
and even public paths such as `/healthz` or `/login`. It never gets the login
redirect, since a program sends it. The one exception is a machine's heartbeat
(`POST /api/machines/heartbeat`), which keeps its own per-machine tokens; a read
token is refused there too.

The check lives in the auth middleware (`require_auth` in `baton/web.py`), before
any route runs, so a new route is closed to read tokens unless it is added to
`READ_ONLY_PATHS` in `baton/api_tokens.py`. `tests/test_gn205_api_tokens.py`
walks every registered route to prove it.

## How it is stored

- The raw token (`baton_ro_` + 32 random bytes) is shown **once** on /machines.
  Huo stores only its SHA-256 hash in `baton.sqlite3` (table `api_tokens`), like
  machine tokens. It is never `BATON_ACCESS_KEY` and never a session cookie.
- The `baton_ro_` prefix makes a leaked token easy to recognise.
- "Last used" is written at most once a minute, so polling does not mean a
  database write per request.

## Create, list, revoke

On **Machines → Read-only API tokens**: give it a name and press *Create token*;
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
- **What is lost:** a token cannot be limited to one of the four endpoints, and
  it has no expiry date; revoke it when the helper is no longer needed.
- Without `BATON_ACCESS_KEY` sign-in is off and every endpoint is open on
  loopback anyway; the page says so. Tokens matter once sign-in is on.
