# Gemini (Antigravity CLI) and Google's terms for consumer plans

> **Update 2026-12-03 (GN-66): the terms changed and Huo's uses are now permitted.**
> See [the new terms](#new-terms-2026-12-01-gn-66) below. Nothing is switched off.

Checked on 2026-11-30. Marco uses Gemini through `agy` with a Google AI Pro
(consumer) login. This page records what Google says, where Huo stands, and the
decision. It is not legal advice; Google itself says it cannot give formal legal
interpretations of its terms.

## What Google says

- **Official FAQ** (antigravity.google/docs/faq): headless mode (`agy -p`) is
  "intended for direct scripting and CI workflows"; "wrapping `agy` inside
  third-party coding agents or applications, or automating account rotation, is
  not supported under consumer plans". Using third-party software to access
  Antigravity "can result in suspension or termination of your account".
  For third-party coding agents it recommends a Gemini Enterprise or Google AI
  Studio API key.
- **Forum, 2026-11-16** (discuss.ai.google.dev, thread 200697, Google staff):
  wrapping `agy` (`agy acp` or `agy -p`) inside Codex or Claude Code so they can
  delegate to it is not supported on consumer plans, even with a human
  approving each step, and can trigger automated suspension. What matters is
  which application starts and directs the session. Direct use in ACP editors
  (Zed, T3 Code) is supported.
- **Forum, 2026-11-09** (thread 198889, Google staff): a private, single-user,
  interactive app on one's own PC that launches the unmodified `agy acp` is
  permitted. It must let the binary handle sign-in, and it must not do
  unattended background automation, multi-user serving, account rotation, or
  wrap `agy` as a sub-agent inside another agent's loop.

Several follow-up questions in thread 200697 were unanswered on 2026-11-30.

## Where Huo stands

| Use | Code | Assessment |
| --- | --- | --- |
| `/chat` with Gemini: the owner types, the agent answers | `agent_chat.py` (`agy acp`) | Close to the permitted case of 2026-11-09. Exception: a chat goal (CH-05) sends "continue" by itself. |
| Quota every 5 minutes and the model list | `ping.fetch_gemini_quota` (`agy -p /usage`), `task_models.catalog` (`agy models`) | Not addressed by Google. No model is used, but Huo runs `agy` in the background. |
| Gemini tasks in the queue, also chained | `agents.py` (`agy -p … --dangerously-skip-permissions`) | An application running `agy` unattended. High risk. |
| Chat workers (CH-07): a Claude or Codex answer becomes a Gemini task | `chat_workers.py` | The delegation the 2026-11-16 answer names. High risk. |
| Town Hall with Gemini (scheduled runs are unattended) | `townhall_bridge.py` | Huo directs a session where Gemini reads Claude's and Codex's output. High risk. |
| All permissions with Gemini (GN-65) | sandbox `agy acp` | Like the chat, without approvals. Waits for this decision. |

## Decision (Marco, 2026-11-30)

Nothing changes for now: he has no Gemini quota until 2026-12-03, and Google may
clarify or change its terms. On 2026-12-03 the terms are checked again (GN-66).
If they are unchanged, the high-risk uses above are switched off behind one
setting, **not removed**, so they can come back if the terms change. The
interactive chat stays.

## New terms, 2026-12-01 (GN-66)

On 2026-12-01 Google rewrote section 6 of the Antigravity additional terms
(announced by Varun Mohan on X; Marco spotted it). Checked on 2026-12-03 on
[antigravity.google/terms](https://antigravity.google/terms):

- **Permitted:** running the unmodified harness through supported interfaces,
  including a third-party UI over the agent client protocol, calling it as a
  tool or subagent from another harness, and the CLI in headless mode; also
  configuring it with custom agents, MCP servers, skills, rules, hooks and plugins.
- **Prohibited:** using the credentials it provides (such as OAuth tokens)
  directly in third-party software; modifying or bypassing its runtime, or using
  it as a raw model proxy; sharing, pooling or reselling entitlements across users.
- **Enforcement:** suspension of Antigravity access, with an appeal path.

Where Huo stands now:

| Use | Under the new terms |
| --- | --- |
| `/chat` (`agy acp`), chat goals | A third-party UI over ACP: permitted. |
| Quota and model list (`agy -p /usage`, `agy models`) | Headless CLI: permitted. |
| Queue tasks, chat workers, Town Hall turns | Calling `agy` as a tool or subagent from another harness: permitted. |
| Sign-in | Always `agy`'s own login (on the host, or `baton sandbox-login gemini` inside the container's volume). Huo never reads, copies or sends Antigravity tokens, so the credential ban does not apply. |
| Users | One owner (Marco), also over Tailscale from his phone: no sharing or pooling. |

**Decision (2026-12-03):** GN-66 closes without switching anything off. Keep
`agy` unmodified and never let Huo touch its tokens; if a future change needs
either, check this page first. Gemini stays out of the Telegram rewrite queue
(GN-99) until Marco decides otherwise; that was a quota choice, not a terms one.
