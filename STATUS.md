---
name: Baton (hub + quotas)
status: active
priority: high
summary: Open-source hub that shows every STATUS.md in my GitHub repos, plus Claude, Codex, Gemini and OpenCode Go quota windows.
next: "Add execution dashboard (TC-15)"
updated: 2026-12-24
updated_by: claude-code
open_source: true
tags: [tooling, ai-agents]
links:
  Huo 2.0 handoff: docs/huo-2-handoff.md
  All of T3 Code: docs/t3code-parity.md
  Task notes: docs/task-notes.md
  Team roadmap: docs/team-roadmap.md
  Hub repo: https://github.com/Marcobm1/proyectos
  Future ideas: docs/ideas.md
---

## Done recently
- 2026-12-24: LE-22: code he writes in a part, checked in the sandbox by tests he does not see, with hints ([how](docs/learning.md#python-he-writes-le-22-2026-12-24))
- 2026-12-24: LE-30: an answer about a reading that ends while its page is written is shown, not told as cut off ([why](docs/learning.md#readings-le-26-2026-12-22))
- 2026-12-24: HX-139: Projects has only the projects, each with what waits for him; what repeated the inbox is gone ([what went where](docs/inbox.md#projects-has-only-the-projects-hx-139-2026-12-24))
- Earlier: [work and log](docs/history.md), [finished tasks](docs/tasks-done.md), [decisions](docs/decisions.md).

## Next
### Huo 2.0 (HX)
- [ ] [HX-34] (Marco) Live check of the night of 2026-12-22, with the real Claude Code and Codex
  [Checks](docs/task-notes.md#hx-34)
- [ ] [HX-101] (Marco) Install the two apps, and make the key of the Android one
  [Steps](docs/task-notes.md#hx-101)
- [ ] [HX-130] (Marco) Live check: write to the bot from the phone (after: HX-128)
  [Steps](docs/task-notes.md#hx-130)
- [ ] [HX-129] (Marco) Decide: whether what is scheduled goes in one place instead of four
  [What it is](docs/task-notes.md#hx-129)
- [ ] [HX-140] Secrets of a project, kept by Windows and given to its tasks
  [What he decided](docs/task-notes.md#hx-129)
  Recommended: claude-code, opus, high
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
- [ ] [LE-17] (Marco) Live check: run his course's blocks in the sandbox with Docker up (after: LE-07)
  [Checks](docs/task-notes.md#le-17)
- [ ] [LE-10] (Marco) Live check: an exercise corrected by the real Claude Code (after: LE-08)
  [Checks](docs/task-notes.md#le-10)
- [ ] [LE-25] (Marco) Live check: ask the helper while reading a real part (after: LE-24)
  [Checks](docs/task-notes.md#le-25)
- [ ] [LE-27] (Marco) Live check: give Readings the next thing he reads (after: LE-26)
  [Checks](docs/task-notes.md#le-27)
- [ ] [LE-31] Write the first python check blocks of his course (after: LE-22)
  [What to write and how to check it](docs/task-notes.md#le-31)
  Repo: Marcobm1/aprendizaje
  Recommended: claude-code, opus, high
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
- 2026-12-24 (Marco): Projects has only the projects ([why](docs/inbox.md#projects-has-only-the-projects-hx-139-2026-12-24)); a voice message to the bot is turned with the package `av` ([why](docs/telegram-write.md#with-his-voice-hx-132-2026-12-24)).
- 2026-12-24 (Marco): one inbox; what he has seen or put off is one state for all his devices ([why](docs/inbox.md)).
- 2026-12-24 (Marco): his conversations are beside every page, with his places in a strip; the chat's header no longer says "On this computer" ([why](docs/design.md#one-frame-hx-126-2026-12-24)).
- 2026-12-23 (Marco): a new version is tested in a copy apart, with its own environment; what runs is moved only when it passed ([why](docs/self-update.md#tested-in-a-copy-apart-hx-99-2026-12-23)).
- 2026-12-23 (Marco): helpers after Orca's bots: Huo works out how their work stands, and they look around only when he turns it on ([why](docs/helpers.md)).
- 2026-12-23 (Marco): the logo is the green flame with the tail of a message and two eyes; every size comes from `huo-icon.svg` ([design](docs/design.md)).
- 2026-12-22 (Marco): a desktop app and an Android app, told of each change; they are a shell (Electron, Kotlin) around the same pages ([contract](docs/apps.md)).
- 2026-12-20 (Marco): shift left (check > skill > repo > global > nota); Huo writes a global rule only on his click ([docs](docs/shift-left.md)).

## Log
- 2026-12-24 (claude-code): LE-22: learn_code.py, learn_judge.py, `python_check` in learning.py and learn_render.py, static/learn-code.js, table `learn_code`
- 2026-12-24 (claude-code): LE-30: `get`, `all`, `asks` and `_settled` in learn_log.py, routes/learn_log.py; tests/test_le30_just_ended.py
- 2026-12-24 (claude-code): HX-139: projects.html, routes/projects.py, theme.js, needs-you.js, daily.css; daily.js and _daily.html are gone; tests/test_hx139_projects.py
- 2026-12-24 (claude-code): HX-132: `from_ogg` in voice.py, `_listen` and `_heard` in telegram_write.py, `fetch` in telegram_approvals.py; the package `av`
- 2026-12-24 (claude-code): HX-138: `Look`, `look`, `refs` in workbench.py, `state` in git_actions.py; tests/test_hx138_fewer_gits.py
- 2026-12-24 (claude-code): HX-137: tests/conftest.py, `TICK_AT_START` in web.py, `_Kept.clean` in db.py; docs/testing.md
