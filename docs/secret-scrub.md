# Nothing secret leaves for Telegram (TL-18, 2026-12-20)

A notice can carry an agent's raw command (approvals), the first 200 characters
of its answer (chat lines) or its summary (task lines). Any of them may hold a key
the agent read from a file or an environment variable. Before TL-18 Huo only
hid its own bot token and webhook address (`notify._mask`) in error messages.

## What it does

`baton/secret_scrub.py` (standard library only) has one function, `scrub(text)`,
that replaces these shapes with `[hidden]`:

| Shape | Example (invented) | Result |
|---|---|---|
| GitHub tokens | `ghp_…`, `gho_…`, `github_pat_…` | `[hidden]` |
| Anthropic / OpenAI keys | `sk-ant-…`, `sk-proj-…` (20+ characters) | `[hidden]` |
| AWS access key id | `AKIA` + 16 capitals/digits | `[hidden]` |
| Slack tokens | `xoxb-…`, `xoxp-…` | `[hidden]` |
| Tailscale keys | `tskey-…` | `[hidden]` |
| JWT | `eyJ….eyJ….…` | `[hidden]` |
| PEM private key | `-----BEGIN … PRIVATE KEY-----` … `-----END …-----` | `[hidden]` (whole block) |
| Authorization header | `Authorization: Bearer abc…`, `Authorization: Basic …` | label kept, value `[hidden]` |
| Assignment | `OPENAI_API_KEY=…`, `db_password="…"`, `?client_secret=…` | name kept, value `[hidden]` |

It is called once, at the top of `Notifier.send_sync`, over the title, the
body and the Telegram HTML. The photo caption and the webhook body are built from
the same title and body, so every channel gets the cleaned text.

## Choices and trade-offs

- **One gate, not one per message type.** Every Telegram and webhook notice goes
  through `send_sync`, so a new notice kind is covered without remembering to
  scrub it. What it does not cover: the short replies `telegram_approvals` posts
  after a button press (a task link or "denied", which come from Huo, not
  from the agent) and the watchdog's own message.
- **Avoiding false alarms over catching everything.** A hidden word in a notice
  is cheap, but a notice full of `[hidden]` is useless. So:
  - `sk-`, `ghp_`… must not follow a letter or digit (`task-runner-…` is not a key);
  - a bare `Bearer` needs a digit or 20+ characters ("bearer tokens" stays);
    `Basic` only counts after `Authorization`;
  - in an assignment, numbers and `true`/`false`/`none`/`null` stay
    (`max_tokens=4096`), and only `=` counts, not `:` (prose such as
    "Password: unchanged" stays).
- **HTML-safe.** Values stop at `<`, `>`, `&` and quotes, so a tag or an
  `href` is never cut; `&quot;…&quot;` quoting is recognised.
- **A net, not a guarantee.** An unknown key format with no telling name passes.
  That is why agents still get no notification secrets in their environment
  (`ping.agent_env`) and Baton never reads provider credentials.

Tests: `tests/test_secret_scrub.py` (one invented sample per shape, plain text
unchanged, and a run through `send_sync` with a fake HTTP client). The samples are
built by joining pieces so GitHub's secret scanning sees no token-shaped string.
