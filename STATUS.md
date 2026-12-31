---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Bring settings and access to the pilot (HF-36)"
updated: 2026-12-31
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Huo 2.0 handoff: docs/huo-2-handoff.md
  Workspace plan: docs/huo-workspace.md
  Fork plan: docs/huo-fork.md
  All of T3 Code: docs/t3code-parity.md
  Task notes: docs/task-notes.md
  Team roadmap: docs/team-roadmap.md
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-31: HX-146 [long debates are not cut](docs/townhall.md#long-debates-hx-146-2026-12-31), by size or by time
- 2026-12-27: UX-01 to UX-06 [keep drafts, check both sign-ins, share model pickers and improve chat, mobile and history](docs/huo-workspace.md#delivery-plan)
- 2026-12-27: HX-145 adds [provider browsing, account checks, compact history and wider pages](docs/huo-workspace.md)
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Client pilot (HF)
- [ ] [HF-36] Bring settings and access to the pilot (after: HF-22)
  [Plan](docs/huo-fork.md). Port search, sections, keyboard configuration, device pairing, read-only access and shell preferences. Hide unsupported controls. Test a direct link, lost access, revoke and high contrast. Exclude cloud enrolment, provider secrets and guest links.
  Repo: Marcobm1/huo-client
  Recommended: codex, gpt-6.2-sol, high
### Huo 2.0 (HX)
- [ ] [HX-34] (Marco) Live check of the night of 2026-12-22, with the real Claude Code and Codex
  [Checks](docs/task-notes.md#hx-34)
- [ ] [HX-101] (Marco) Install the two apps, and make the key of the Android one
  [Steps](docs/task-notes.md#hx-101)
- [ ] [HX-130] (Marco) Live check: write to the bot from the phone (after: HX-128)
  [Steps](docs/task-notes.md#hx-130)
- [ ] [HX-129] (Marco) Decide: whether what is scheduled goes in one place instead of four
  [What it is](docs/task-notes.md#hx-129)
- [ ] [HX-147] (Marco) Live check: a long debate with the real CLIs (after: HX-146)
  Two rounds and an OpenCode model. No answer stops at 120 s, and the page says by when it ends.
### Agents and orchestrator (AO)
- [ ] [AO-25] (Marco) Live check: Plan first with the real Claude Code and Codex (after: AO-07)
  [Plan](docs/agents-plan.md#ao-07)
- [ ] [AO-27] (Marco) Live check: a real worker request, approved on Telegram (after: AO-08)
  [Plan](docs/agents-plan.md#ao-08)
- [ ] [AO-28] (Marco) Live check: Send now in a real Claude chat (after: AO-11)
  [Plan](docs/agents-plan.md#ao-11)
- [ ] [AO-29] (Marco) Live check: a real Claude Code and Codex task's journal (after: AO-10)
  [Plan](docs/agents-plan.md#ao-10)
- [ ] [AO-31] (Marco) Live check: the lead amends a real objective's plan (after: AO-12)
  [Plan](docs/agents-plan.md#ao-12)
- [ ] [AO-32] (Marco) Live check: agent-guard stops a real task (after: AO-14)
  [Plan](docs/agents-plan.md#ao-14)
- [ ] [AO-33] (Marco) Live check: a goal on a named check (after: AO-13)
### Shift left (SL)
- [ ] [SL-02] (Marco) Live check: Shift left and Apply a global rule in a chat
### Workspace improvements (WS)
- [ ] [WS-10] Review execution signals on consented real cases (after: WS-09)
  [Checks](docs/task-notes.md#ws-10)
  Recommended: codex, gpt-6.2-sol, high
### Ideas from Orca and T3 Code (OR)
- [ ] [GN-95] (Marco) Run the four-agent read-only orchestration review with Claude (after: GN-93, GN-92)
### Orchestration fixes from the HU-05 pilot (HP)
- [ ] [GN-137] (Marco) Live check: OpenCode as worker and as reviewer (after: GN-135, GN-136)
  [Checks](docs/task-notes.md#gn-137)

### Tasks, agents and providers (AG)
- [ ] [GN-106] (Marco) Live check: one Codex worker and one Codex colleague turn in the sandbox (after: GN-101)
  [Checks](docs/task-notes.md#gn-106)
- [ ] [GN-182] (Marco) Live check per agent: folders beside it, an approved command, a child process (after: GN-179, GN-180, GN-181)
- [ ] [GN-213] (Marco) Decide: queue local tasks during a self-update check instead of a 503 (after: GN-212)
  [Checks](docs/task-notes.md#gn-213)
### Agent security (SE)
- [ ] [GN-204] Live check GN-200 with Codex and OpenCode in All permissions (after: GN-201)
  [Checks](docs/task-notes.md#gn-204)
  Recommended: claude-code, sonnet, medium
- [ ] [GN-211] (Marco) Live check: inbox issue, Allow on Telegram, Claude Code in the sandbox, PR left open (after: GN-207)
  [Checks](docs/task-notes.md#gn-211)
### Learn section (LE)
- [ ] [LE-10] (Marco) Live check: an exercise corrected by the real Claude Code (after: LE-08)
  [Checks](docs/task-notes.md#le-10)
- [ ] [LE-25] (Marco) Live check: ask the helper while reading a real part (after: LE-24)
  [Checks](docs/task-notes.md#le-25)
- [ ] [LE-27] (Marco) Live check: give Readings the next thing he reads (after: LE-26)
  [Checks](docs/task-notes.md#le-27)
### Team collaboration (TC)
- [ ] [TC-15] Add execution dashboard (after: TC-10, TC-02)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-16] Inspect graph and list (after: TC-15)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-18] Test mobile and keyboard (after: TC-12, TC-13, TC-14, TC-16, TC-17)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-19] Offer modes and teams (after: TC-12)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-20] Accept owner input (after: TC-13, TC-14)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-21] Trace conclusions (after: TC-03, TC-17, TC-20)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-22] Preview action drafts (after: TC-21, TC-19)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-23] Draft objectives (after: TC-15)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-24] Check readiness (after: TC-23)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-25] Explain mandate profiles (after: TC-24)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-26] Edit and compare plans (after: TC-16, TC-25)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-27] Handle failures safely (after: TC-26)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-28] Report evidence (after: TC-26)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-29] Connect council and review (after: TC-22, TC-27, TC-28)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high
- [ ] [TC-30] Show outcomes and lessons (after: TC-28, TC-18)
  [Plan](docs/team-roadmap.md)
  Recommended: codex, gpt-6.2-sol, high

## Blockers
- "On this computer" (explicit, and the only mode for work folders) still runs approved commands as the host Windows user, by design ([confirm-on-host.md](docs/confirm-on-host.md)).

## Decisions
- 2026-12-31 (Marco): long debates are not cut. Claude Code set ten minutes per answer and no overall limit unless he writes one ([why](docs/townhall.md#long-debates-hx-146-2026-12-31)).
- 2026-12-27 (Marco): require [100% visual fidelity](docs/huo-fork/appearance.md) for shared client surfaces. Keep Huo identity and optional palettes.
- 2026-12-24 (Marco): Projects has only the projects ([why](docs/inbox.md#projects-has-only-the-projects-hx-139-2026-12-24)); a voice message to the bot is turned with the package `av` ([why](docs/telegram-write.md#with-his-voice-hx-132-2026-12-24)).
- 2026-12-24 (Marco): one inbox; what he has seen or put off is one state for all his devices ([why](docs/inbox.md)).
- 2026-12-24 (Marco): his conversations are beside every page, with his places in a strip; the chat's header no longer says "On this computer" ([why](docs/design.md#one-frame-hx-126-2026-12-24)).
- 2026-12-23 (Marco): a new version is tested in a copy apart, with its own environment; what runs is moved only when it passed ([why](docs/self-update.md#tested-in-a-copy-apart-hx-99-2026-12-23)).
- 2026-12-23 (Marco): helpers after Orca's bots: Huo works out how their work stands, and they look around only when he turns it on ([why](docs/helpers.md)).
- 2026-12-23 (Marco): the logo is the green flame with the tail of a message and two eyes; every size comes from `huo-icon.svg` ([design](docs/design.md)).

## Log
- 2026-12-31 (claude-code): HX-146 moves to the current Town Hall. Debates keep every round and long prompts arrive whole, also in the sandbox. Approvals need evidence seen whole. No model calls.
- 2026-12-30 (codex): [HF-35](docs/huo-fork/learning.md) adds Learn, review, notes and Readings to the pilot. Reading and answering have separate counters. The isolated exercise, hints and Python check use samples.
- 2026-12-30 (codex): [HF-34](docs/huo-fork/schedules.md) adds a shared schedule form, a fixed clock and run history to separate task, reminder and workflow pages. The rehearsal simulates webhook recovery.
- 2026-12-29 (codex): [HF-33](docs/huo-fork/town-hall.md) brings debate history, partial replies, dissent, goals and simulated schedules to Town Hall. Recommendations cannot start work.
- 2026-12-29 (codex): [HF-32](docs/huo-fork/helpers.md) adds helper homes, separate notes and drafts, skills, optional reminders and Shift Left to the pilot. Helpers and Inbox share a proposal and its undo action.
- 2026-12-29 (codex): [HF-31](docs/huo-fork/tasks.md) adds task history, queue ordering, new tasks, retries and replay to the pilot. Rehearsal writes check the queue revision. The HX-63 browser test waits for the redrawn chart to report its height before opening full screen.
