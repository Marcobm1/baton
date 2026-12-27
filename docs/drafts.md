# Drafts that survive (GN-107, 2026-12-03)

What the owner types in the **New task** form, the chat composers and the
**Town Hall** forms is kept in the browser, so a reload, a closed tab or a phone
that reclaimed the page does not lose it. Idea from T3 Code
(`composerDraftStore.ts`) and Orca (`durable-draft-rows.ts`), see the
[review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121).

## Switching providers in a new chat (UX-01)

A [provider change](huo-workspace.md#ux-01) keeps the mounted editor and checks the
destination draft first. A text-only conflict offers to open the other draft. When files
are attached and the destination has text, stay in the current editor until the user
resolves the conflict. A change to this draft from another tab also stops the transfer.
Only text goes into browser storage. Reloading or changing devices loses unsent files.
An existing session, a helper and local chat keep their separate contexts.

## How it behaves

- **Saved** 400 ms after typing stops, and at once on `pagehide` and when the
  page becomes hidden (switching apps on a phone fires that).
- **Restored** with a small "Draft restored · Discard" line above the field.
  Discard empties the field and deletes the draft.
- **Never over a prefilled form**: if the server rendered any text in the form
  (`?followup=`, `?title=`, `?details=`, a map run, a hand-over from chat or Town
  Hall, a Town Hall form that came back with its error) the form is neither
  restored nor saved, so a prefill can never replace or overwrite a draft. A
  form with `data-draft-skip` (follow-up and map runs) is left alone too.
  Chat composers restore only into an empty textarea.
- **Cleared on a successful submit or send.** A chat message clears it the moment
  the composer empties (a failed send puts the text back, which saves it again).
  A form can only know it was *sent*, not that it *worked*: on submit the draft
  is marked "submitted"; the next page load deletes it, unless that page is the
  same form marked `data-draft-failed` by the server (the New task page with
  `?error=`, the orchestration form with `orch_error`), which keeps it.
- **Expires after 7 days** without being touched.
- **Per page and per conversation**: each chat thread has its own draft; a new
  chat is `new`, and when the first message gives it an id the typed text follows.
  Deleting a conversation deletes its draft.
- Without JavaScript nothing changes: the forms work as before.

## What is stored

Only in `localStorage`, never sent to the server. Value:
`{"t": <ms when saved>, "v": {"<field>": "<text>"}, "sub": 1 when submitted}`.

| Key | Holds |
| --- | --- |
| `baton-draft:form:task-new` | New task: `title`, `details` |
| `baton-draft:form:townhall-new` | Town Hall: `topic` |
| `baton-draft:form:orchestration-new` | Orchestration: `goal`, `criteria`, `constraints` |
| `baton-draft:form:townhall-schedule` | Town Hall schedule: `name`, `topic` |
| `baton-draft:chat:<agent>:<thread id or new>` | One chat composer: `text` (`local`, `opencode`, `gemini`, `claude-code`, `codex`) |

Other keys in `localStorage` (preferences) are listed where they are used:
`baton-theme`, `baton-sidebar` ([design](design.md)), `baton-tm-prefs`
([project detail](project-detail.md)), `baton-chat-*` and `baton-agents-*`
(chat model, effort, folder). Attachments (images, documents) are not part of a
draft.

## How it is built

One script, `baton/static/drafts.js`, loaded on every page from `base.html` (its two
texts come from `draft_restored` / `draft_discard`, EN/ES, in `i18n.py`).

- **Forms** opt in with `data-draft="<name>"`; every plain text field with a name
  is kept. Adding a form is one attribute.
- **Chat** calls `BatonDrafts.field(textarea, {before: form})` and then
  `switchTo(key)` when the conversation changes, `rekey(key)` when a new one
  gets its id and `drop()` when it is deleted. The chat code sets
  `text.value = ""` after a send, which fires no event, so the script wraps the
  textarea's `value` setter to notice it. The alternative, a `save()` call at
  each of about ten places in `chat.js` and `agents-chat.js`, would break the
  next time someone adds one.
- Only text the owner changed on this page is written (`dirty`), so a page that
  never changed cannot wipe a draft another tab saved.
- A full storage or blocked storage is ignored: drafts are a convenience.

Checked by `tests/test_drafts_browser.py` (`BATON_VISUAL_SMOKE=1`): save, restore,
discard, flush on leaving, clear on submit, keep after a failed submit, no
restore over `?title=`, `?details=` and `?followup=`, 7-day expiry, Town Hall
forms, chat threads, and the note at 360 px in light and dark.
