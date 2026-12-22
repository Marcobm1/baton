# Area A: composer and conversation. T3 Code (1e3b5b8d) vs Huo (main 7deeb0d)

Paths: T3 docs = `docs/user/`; T3 code = `apps/web/src/components/` unless given in full. Huo paths are under `baton/`. "cc.js" = `static/chat-common.js`, "ac.js" = `static/agents-chat.js`.
Read-only: nothing was run. "(doc)" rows rest on the T3 doc, not its code. "Not verified" says what I did not confirm.

## Writing a message

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Long messages are accepted, up to 120,000 characters | composer.md | PARTLY | 20,000 (agent_chat.py:91); counter and "as document" button cc.js:498-520 | S | low: long pastes become files |
| A large paste turns into a file attachment by itself | composer.md | YES | over 8,000 chars becomes pasted-N.txt with "Insert as text", cc.js:1832-1866 | - | - |
| A shortcut pastes a long text inline instead (Ctrl+Shift+V) | composer.md | PARTLY | "Insert as text" on the chip; no key | S | low |
| Markdown is formatted live in the box (lists, quotes, headings, code with language, Tab indent) | composer.md; ComposerPromptEditorTiptap, ComposerCodeBlockLanguagePicker | NO | plain textarea | L | low: agents read plain Markdown |
| The live formatting can be turned off | composer.md | N/A | Huo has only the plain box | - | - |
| Text direction follows right-to-left writing | textDirection hook | NO | not verified beyond absence of dir=auto | S | low: writes en/es |
| Choose whether Enter or Ctrl+Enter sends | packages/contracts/src/settings.ts:566 | NO | Enter sends, Shift+Enter newline, touch newline: cc.js:2503 | S | low |
| Typing or pasting anywhere goes to the message box | usePasteToFocusComposer | YES | static/chat-hands.js (HX-45) | - | - |
| A draft is kept per conversation | composer.md | YES | static/drafts.js, ac.js:1487,1557 ("Draft restored · Discard", 7 days) | - | - |
| A new chat greets with what to build and in which project | DraftHeroHeadline, DraftHeroProjectHeading | YES | new chat title says where it runs; folder chip (templates/chat.html) | - | - |

## Attachments

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Attach pictures by picking or pasting | composer.md | YES | cc.js:1681 createAttachments, file input in templates/chat.html:338 | - | - |
| Drag and drop files onto the chat | chat/TimelineOverlays.tsx:17 | NO | no dragover/drop handler for files in static/*.js | S | high: daily gesture on the PC |
| Many and large pictures (10 MiB, 80 per message), auto-resized | composer.md | PARTLY | 4 pictures, 4 MiB after shrink to 2000 px (models.py:65-66) | S | medium: phone screenshots in batches |
| HEIC photos are converted | composer.md | NO | accept list has no HEIC (templates/chat.html:338); not verified what iOS hands over | S | low |
| Attach documents and code files | composer.md | YES | PDF 8 MiB, text 1 MiB, 5 per message (chat_documents.py:22-26) | - | - |
| Attach any other file (video, audio, zip), up to 100 files / 50 MiB (2 GiB on LAN) | composer.md | NO | fixed accept list; other types refused | M | medium: would let an agent work on any file |
| Upload starts on attach, with progress, retry and "attach again" | chat/ComposerAttachmentStrip.tsx | PARTLY | chips and busy state; files travel with the prompt, no progress/retry | S | low: small files |
| Add a folder (drag or "Folder…") as a path reference | composer.md | PARTLY | "@" names folders inside the chat's folder only (static/composer-menu.js) | M | low |
| Send files to the composer from the phone's share sheet | composer.md (mobile) | PARTLY | PWA share_target goes to New task with "Ask in chat" (routes/api.py:123, routes/tasks.py:123); files not verified, appears text/links only | M | medium: phone is his second screen |
| Pictures show as thumbnails and can be placed as inline chips within the text | composer.md | PARTLY | thumbnails above the box only | M | low |
| Pictures you sent stay visible in the conversation | chat/TimelineUserMessageRow.tsx | PARTLY | local chat shows them (static/chat.js:554); agent chats never call renderThumbs (ac.js), so they vanish from the bubble | S | high: cannot see what was sent |
| Click a picture to enlarge, with zoom and previous/next | chat/ExpandedImageDialog.tsx, ZoomableImage | NO | static/lightbox.js serves only task/delivery artifacts | S | high: screenshots are unreadable small on a phone |
| Draw on a picture before sending (pen, arrow, text, eraser, undo) | ImageAnnotationOverlay.tsx | NO | - | M | medium: pointing at UI bugs from the phone |
| Preview an attached file (rendered Markdown/HTML/CSV, audio, zip browsing, password) | composer.md | NO | document chips show name and tokens only | M | low |
| Image/video menu: copy, save, copy path or URL, open in viewer | media/MediaActions.tsx:172-192 | PARTLY | only the browser's own menu | S | low |
| A file outside the project can be opened read-only | composer.md | NO | workbench is confined to the folder (workbench.py) | M | low |
| HTML and PDF files render in the file viewer (also Markdown) | composer.md | NO | viewer does text and images; binary gets a note (static/workbench.js:662-669) | M | medium: reports and pages agents write |

## Sending, queue, steer

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Messages typed while the agent works are queued | chat/QueuedRunsControl.tsx | YES | chat_queue.py, ac.js:1262-1340 | - | - |
| A queued message can be sent now, edited or removed | QueuedRunsControl.tsx:433-523 | YES | ac.js:1281 (no Edit if it has attachments) | - | - |
| The queue pauses on stop/restart and can be resumed | composer.md | YES | held state, chat_queue.py | - | - |
| Steer into the running turn, with a "waiting to be read" badge | TimelineUserMessageRow.tsx ~1405 | PARTLY | "Now" steers (chat_claude.py:444, chat_codex.py:395); no badge state, not verified for Gemini/OpenCode | S | low |
| Setting: follow-ups queue or steer by default | composer.md | NO | always queues | S | medium: some prefer steering |
| Ctrl+Enter does the opposite of the default; keys to send or edit the oldest/last queued | composer.md; packages/shared/src/keybindings.ts:75-171 | NO | Ctrl+Enter just sends (cc.js:2503) | S | low |
| One button that is Send, Queue or Stop, and Esc stops | composer.md | YES | cc.js:2472, 2424 | - | - |
| Send in the background, or send and jump to a new/next chat | keybindings.ts (composer.send*) | NO | - | S | low |
| Send one prompt to several models at once | useMultipleModelSend | PARTLY | Compare runs two agents (ac.js:233-260) | M | low |
| Messages written offline are queued on the phone | composer.md (mobile) | NO | draft survives, nothing auto-sends | M | low: Tailscale is usually up |

## Commands, mentions, context

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| "/" menu with app and agent commands, "$" skills | chat/useComposerMenuItems.ts:285-370 | YES | static/composer-menu.js, chat_commands.py | - | - |
| ":skill-name" expands a skill inside a sentence; option to list skills under "/" | composer.md | PARTLY | skills come in the "/" and "$" menus; no inline expander | S | low |
| /model, /fork, /compact | composer.md | YES | composer-menu.js | - | - |
| /clear: fresh agent session in the same thread, with a "New session" divider | composer.md, ComposerFreshSession.tsx | PARTLY | "new" clears the words / opens another chat; no divider in thread | M | medium: keeps one topic per chat without old context |
| Restart the agent session | composer.md | PARTLY | idle process closes after 30 min (agent_chat.py:93); no command | S | low |
| Goals with pause, resume, show, clear and a criterion | composer.md | PARTLY | goal chip with turn count and check, End button (ac.js:862); no pause/resume/show | S | low |
| "@" a file or folder | composer.md | YES | composer-menu.js | - | - |
| "@" another thread (or drag it / paste its link) as context | composer.md | NO | "Continue in" and Explore carry one over, not a mention | M | medium: "do as in that chat" |
| "#" a pull request as context | useComposerMenuItems.ts:462 | NO | agent can use gh if asked | S | low |
| "@" a model to have part of the work delegated to it | composer.md, subagents.md | PARTLY | worker-request card lets you pick the model; nothing from the composer | S | low |
| "@" a project folder outside the chat's own | composer.md | NO | - | S | low |
| Terminal selection added to the message | composer.md | YES | static/workbench-terminal.js:104,218 | - | - |
| Diff line comments added to the message | composer.md | YES | static/workbench.js (file:line into the box) | - | - |
| Web preview annotations added to the message | composer.md | PARTLY | camera button attaches the view as a picture (static/workbench-web.js:193); no element pick or drawing | M | medium |
| Context shows as inline chips placed within the sentence | ContextChip.tsx | NO | context goes in as text | L | low |
| A pasted API key is detected and offered to be stored securely | chat/PastedSecretChips.tsx, ChatComposer.tsx:1158 | NO | handoff review redacts secrets (static/chat-review.js) but the composer does not warn | S | medium: stops keys reaching history |
| The agent can ask for a secret through a secure card | SecretRequestCard.tsx | NO | - | M | low-medium |
| Setting for context window size / usage shown | composer.md, ComposerUsageLimits | PARTLY | meter, Compact and quota chip (ac.js:1018); window size not choosable | S | low |

## History, stash, links

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Up arrow recalls earlier messages | composer.md | YES | static/chat-hands.js:172 (loaded page only) | - | - |
| A suggested next prompt appears, Tab accepts | composer.md | NO | prompt ideas on an empty chat only | M | medium: fast on the phone, costs tokens |
| Stash a draft (Ctrl+S, up to 100, with attachments) and bring it back | composer.md | NO | - | S | medium: park an idea mid-turn |
| A link prefills the composer with agent and folder | prompt-links.md | YES | prompt_links.py, routes/chat.py:294 | - | - |
| The link can also name model and pull request | prompt-links.md | NO | agent, folder, prompt only | S | low |
| "Copy prompt link" from the palette or a sent message | prompt-links.md | NO | links are only built server-side (notify.py:152) | S | low |
| Invisible characters in link text are stripped with a warning | prompt-links.md | PARTLY | strips control characters only (prompt_links.py) | S | low-medium: hidden-text injection |
| A link to an existing thread can prefill it, asking before overwriting | prompt-links.md | NO | ?thread= opens it; prompt handling with thread not verified | S | low |
| Copy a link to a thread | prompt-links.md | PARTLY | address bar holds it (ac.js:1677); no menu entry | S | low |
| Choose app or browser to open the link | prompt-links.md | N/A | no native app | - | - |

## Reading the conversation

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Markdown answers: lists, tables, headings, quotes, code | ChatMarkdown.tsx | YES | cc.js:58-316 | - | - |
| Code blocks: wrap, copy, fold | chat/MarkdownCodeBlock.tsx:174-230 | YES | cc.js:131,318 and code-colour.js | - | - |
| Run a shell command from a code block in the terminal | MarkdownCodeBlock.tsx:251 | NO | terminal exists, no button | S | medium: saves copy and paste |
| Copy a table as Markdown, CSV, HTML, chat text or PNG | chat/MarkdownTable.tsx:97-113 | NO | tables only wrap | S | medium: tables go to other apps |
| Task lists you can tick | ChatMarkdown.tsx "Toggle task" | NO | static icons | S | low |
| Math is rendered (setting, off by default) | ChatMarkdown.tsx:1012; settings.ts:670 | NO | - | M | low |
| Mermaid diagrams, with source toggle and enlarge | chat/MermaidDiagram.tsx | YES | static/diagram.js, cc.js:135 | - | - |
| Pictures and media inside answers | ChatMarkdown.tsx, media/ | NO | no image syntax in the renderer (cc.js:58-316) | S | medium: screenshots agents take |
| File names in answers are links: open, diff, preview, copy path | chat/MarkdownFileLink.tsx ~280-480 | NO | only web links; the panel can open files but nothing links to it | M | high: most answers name files |
| Open a file in the desktop editor | chat/OpenInPicker.tsx | YES | Ctrl+O, static/chat-editor.js (chat-keys.js:66) | - | - |
| Link menu: built-in browser, system browser, copy link | chat/externalLinkContextMenu.ts:28 | PARTLY | plain link with the browser's menu | S | low |
| Toggle an answer between rendered and Markdown source | ChatMarkdown.tsx | NO | Copy gives the source | S | low |
| "Use template" / "Open app" on agent artifacts | ChatMarkdown.tsx:379 | NO | not verified what these do in T3 | M | low |
| Copy an answer | TimelineAssistantRows.tsx | YES | cc.js:2530 | - | - |
| Cite a selection, comment on the chip, jump to the source | composer.md (chat.citeSelection) | PARTLY | Quote inserts the text (cc.js:2563, chat-hands.js:127); no chip, comment or jump back | M | low |
| Reply to a specific response | TimelineAssistantRows.tsx:361 | YES | Quote under each answer | - | - |
| Find in the thread | chat/ThreadFindBar.tsx | YES | static/chat-find.js | - | - |
| Minimap to jump between messages, previous/next turn keys | chat/TimelineMinimap.tsx | YES | static/chat-marks.js (no turn keys) | - | - |
| Scroll-to-end button and keep my message at top | TimelineOverlays.tsx:46 | YES | cc.js:374 | - | - |
| Older turns load on demand | chat/MessagesTimeline.tsx | PARTLY | all loaded, drawn lazily | M | low |
| Long sent messages fold | TimelineUserMessageRow.tsx:1536 | YES | cc.js:2584 | - | - |
| "Sending…" state on a message | TimelineUserMessageRow.tsx | PARTLY | button busy state only | S | low |
| Thinking / Thought with duration | TimelineWorkEntryRow.tsx | YES | cc.js:2066 | - | - |
| A finished turn folds into one line with time, steps and files | MessagesTimeline.tsx | YES | cc.js:2650-2740 | - | - |
| Tool calls with status, output and diffs | chat/V2ItemInspector.tsx | PARTLY | rows and diffs (cc.js:2741-2860); no image or search-result inspector, no "load output" (not verified how much is cut) | M | low |
| Markers for "context compacted" and "cut off by a steer" | MessagesTimeline.tsx:2290,2461 | PARTLY | compact has a note/meter; no steer-cut marker (not verified) | S | low |
| Two-finger swipe goes back/forward | HistorySwipeNavigation.tsx | PARTLY | browser and Android Back close overlays (static/back.js); chats use replaceState, so Back does not step between chats | S | low-medium |

## Changing course

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Edit from here, keeping or reverting files | TimelineUserMessageRow.tsx:1454 | YES | ac.js:905-1060, with Undo | - | - |
| Fork from a response | TimelineAssistantRows.tsx:231 | YES | ac.js:221 | - | - |
| Side question that does not disturb the thread (/side, /btw) | useComposerMenuItems.ts | YES | Ask aside, ac.js:282 | - | - |
| History is carried over on provider switch, restart or fork, within a budget, favouring first request, recent turns and command results | portable-handoffs.md | PARTLY | chat_handover.py: 4,000 per message, 40,000 total, older dropped; tool output left out | M | medium: better continuation |
| Omitted history can be fetched by the new agent on demand | portable-handoffs.md | NO | no thread-reading tool seen | M | medium |
| A fresh session starts by itself when there is not enough room | portable-handoffs.md | PARTLY | "Compact first" offer at 80% (ac.js:1110) | M | low |
| The handoff size cap is configurable | portable-handoffs.md | NO | constants | S | low |

## Questions, approvals, plans, banners

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Agent questions with options and a custom answer | ComposerPendingUserInputPanel.tsx | YES | cc.js:2969-3110 (hide/skip included) | - | - |
| Attach files or paste pictures in a custom answer | question-attachments.md | NO | textarea of 1,000 chars only | M | medium: "like this screenshot" |
| Approve or decline a tool request, also with a note | ComposerPendingApprovalActions.tsx; permission-modes.md | YES | cc.js:2903-2965, keys 1/2 | - | - |
| "Always allow this session" | ComposerPendingApprovalActions.tsx | NO | allow once only by design (chat_codex.py:618) | M | high: fewer taps on the phone; a safety decision for the owner |
| Always allow app tools in this project, with a revoke list | permission-modes.md | NO | - | M | low-medium |
| Typing while an approval waits declines it with that feedback | permission-modes.md | PARTLY | Deny with note for Claude | S | low |
| A proposed plan can be downloaded or saved to the workspace | chat/ProposedPlanCard.tsx:203-368 | NO | plan panel only (cc.js:3481) | S | low |
| Live plan / to-do panel | ProposedPlanCard.tsx | YES | cc.js:3481, chat_plan.py | - | - |
| Card showing own-copy (worktree) setup, with cancel and "work locally" | chat/WorktreeSetupCard.tsx | PARTLY | own copy and delete (chat_copies.py, chat-copy.js); no progress card or setup script seen | M | low |
| Banner for usage limit with reset time and send then | chat/ThreadErrorBanner.tsx | YES | cc.js:3356-3410 | - | - |
| Provider status banner with refresh and setup link | chat/ProviderStatusBanner.tsx:174,290 | PARTLY | error line with provider status, static/provider-status.js; refresh button not verified | S | low |
| Messages the agent sends to the user mid-work, shown apart | TimelineAssistantRows / SentMessageTimelineRow | NO | - | M | low |
| Ask the user to open a link | chat/LinkRequestCard.tsx | NO | a link in the text | S | low |
| Move a thread to another machine | ThreadHandoffDialog.tsx, HandoffRequestCard.tsx | N/A | one PC | - | - |
| Share a thread with guests who can write | GuestShareControls | N/A | one owner, no other users | - | - |
| Send feedback or reports to the maker | FeedbackRequestCard | N/A | no company behind it | - | - |

## Permission modes

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Supervised and full access chosen per thread, changeable mid-chat | permission-modes.md | YES | confirm / full / host (routes/chat.py:1609, ac.js ~790) | - | - |
| "Auto-accept edits" and "Auto" modes | permission-modes.md | NO | --permission-mode auto only for restricted tasks (agents.py:543) | M | high: less approving from the phone |
| Shortcut to change mode | permission-modes.md (Ctrl+Shift+A) | YES | Shift+Tab (cc.js:2424) | - | - |
| A default mode for new threads, overridable per project | permission-modes.md | PARTLY | not verified whether the last choice is remembered per folder | S | low |
| An organisation can cap the modes | permission-modes.md | N/A | no organisation | - | - |
| A git push hook's questions reach the user | permission-modes.md | NO | repos with own pre-push hook are refused (docs/workbench.md) | M | low |

## Subagents

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Native subagents have their own read-only timeline | subagents.md | NO | their text and tools are mixed inline into the main turn (chat_claude.py:579-590) | M | high: parallel agents are unreadable |
| A list of subagents with status; open in panel or main view; see work time | ThreadSubagentsPanel; subagents.md | NO | only a count for tasks (subagents.py, Claude only) | M | medium |
| Stop one subagent or workflow; stopping the parent stops them | subagents.md | PARTLY | stopping the turn stops all; no single stop | S | low |
| App-delegated subagents with another model, own composer and worktree | subagents.md | PARTLY | worker requests become queued tasks with a chosen model (static/chat-workers.js); not a live chat you write to | L | medium |
| Subagent approvals surface in the parent with the subagent's name | permission-modes.md | PARTLY | asks arrive in the parent; no name | S | low |

## Voice and read aloud

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Dictate into the composer and comment boxes (mic button, shortcut, tap or hold, Esc discards) | voice-input.md | NO | no MediaRecorder, getUserMedia or SpeechRecognition anywhere; only the phone keyboard's own | M | high: phone use |
| Choose where transcription happens (this PC's model, server, cloud services, Apple) | voice-input.md | NO | - | M | medium: private local option |
| Send the raw audio to the model | voice-input.md | NO | - | M | low |
| Language choice, translation, personal and project dictionaries, silence and filler removal | voice-input.md | NO | - | M | medium: Spanish with code terms |
| The transcript is cleaned up by a text model, with Skip | voice-input.md | NO | - | S | low-medium |
| Send while still recording; pick microphone; test mic and model | voice-input.md | NO | - | S | low |
| Read a response aloud | composer.md | YES | device voices, static/chat-hands.js:44-81 | - | - |
| Player with pause, speed, word highlight, click a word, "read from here", background play | composer.md | NO | only start and stop | M | low-medium |
| Better voices from cloud or local models | composer.md | NO | device voices only | M | low |

## Screen capture and visual answers

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| A global shortcut captures a window, with app, title and accessibility text, into the draft | snap-shot.md | NO | no desktop capture; Win+Shift+S then paste is the workaround (server runs on the PC, so a helper is possible) | M | medium: desktop-app bugs |
| Agents show self-contained HTML visuals inline, themed and sandboxed | html-renders.md | NO | sandboxed frames exist only for Learn widgets and diagrams (learn_render.py:508-527) | M | high: charts and mock-ups on the phone |
| Visuals are checked in a headless browser before showing | html-renders.md | NO | - | M | low |
| MCP Apps run inline with approvals and full screen | html-renders.md | NO | - | L | low |

## Models, effort, generated text

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Choose model and effort, also mid-chat | ModelPickerContent, TraitsPicker | YES | cc.js:2095-2440, routes/chat.py:1581 | - | - |
| Search the model list | ModelPickerContent | YES | filter when more than 8 | - | - |
| Favourite models and number keys to pick | ModelPickerSidebar, ModelListRow | NO | - | S | low |
| Add custom model ids and rename models | composer.md | NO | not seen for agent chats | S | low-medium |
| Default provider, model and options remembered, with project override | composer.md | PARTLY | last agent remembered (cc.js:3843); per-project override not verified/absent | S | low |
| "New" and "unavailable" markers on models | ModelListRow | NO | not verified | S | low |
| Speed / service tier choice | TraitsSpeed | NO | - | S | low |
| Keys to raise or lower effort, cycle provider | keybindings.ts | NO | Ctrl+Shift+M opens the model menu | S | low |
| Thread titles written by a model, and "regenerate title" | text-generation.md | NO | first message clipped (chat_history.py:41); manual rename | S | high: the chat list is how he finds things |
| Branch names written by a model | text-generation.md | PARTLY | slug from the hint (chat_copies.py:81-89) | S | low |
| Commit and PR text written by a model | text-generation.md | YES | commit_writer.py, commit_text.py | - | - |
| Choose which model or API writes these texts (with test) | text-generation.md | NO | no setting found; not verified for the plain-report queue | M | low |

## Other keys

| Feature | T3 Code | Huo | Evidence / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Keys for new chat, previous/next chat, find, model, panels | keybindings.ts:75-171 | YES | static/chat-keys.js:47-70 | - | - |
| Keys for pin, settle, popout, regenerate title, copy reference, undo, branch, workspace, worktree | keybindings.ts | NO | most act on features of other areas | S | low |
| Change the key bindings | keybindings.ts | NO | fixed (chat-keys.js) | M | low |

## Missing, in the order I would build them

1. Sent pictures visible in agent chats. T3: TimelineUserMessageRow. Huo: keep URLs with the message; call renderThumbs in ac.js (send, saved, queue).
2. Image viewer with zoom. T3: ExpandedImageDialog + ZoomableImage. Huo: widen static/lightbox.js to .msg-imgs and workbench images.
3. Drag and drop attach. T3: TimelineOverlays drop zone. Huo: cc.js createAttachments, chat.css.
4. File names in answers open in the panel. T3: MarkdownFileLink resolves paths against the project. Huo: cc.js renderer + static/workbench.js; server checks the path is in the folder.
5. Model-written chat titles. T3: apps/server text generation. Huo: small job after the first answer (cheap/local model); chat_history.py.
6. Voice dictation. T3: record, transcribe on the environment (voice-input.md). Huo: mic in static/composer + route running a local Whisper; phone needs HTTPS through Tailscale.
7. Auto-accept edits / Auto modes and "allow for this session". T3: runtime mode maps to each provider's flags. Huo: chat_claude.py, chat_codex.py, chat_approvals.py. Owner must decide: relaxes a deliberate rule.
8. Subagent timelines. T3: subagents.md, ThreadSubagentsPanel. Huo: group by parent_tool_use_id (chat_claude.py:579) into foldable blocks in cc.js.
9. Inline HTML visuals. T3: html-renders.md (tool returns HTML, sandboxed frame, theme variables). Huo: an MCP tool like plan_mcp.py + sandboxed iframe in cc.js.
10. Pictures in answers and rendered Markdown/HTML/PDF in the file viewer. Huo: cc.js renderer, static/workbench.js, workbench.py.
11. Files in question answers. T3: question-attachments.md. Huo: reuse createAttachments in the question card (cc.js:2969).
12. Prompt stash. T3: Ctrl+S list. Huo: static/drafts.js + chat-keys.js.
13. Draw on a picture. T3: ImageAnnotationOverlay. Huo: canvas layer in the new viewer.
14. Copy table (CSV/Markdown/PNG) and "run in terminal" on code. Huo: cc.js, workbench-terminal.js.
15. Warn on a pasted secret. T3: PastedSecretChips. Huo: cc.js paste handler, patterns from the handoff redaction.
16. More and bigger attachments, any file type. Huo: models.py limits, chat_documents.py (save to disk, give the agent the path).
17. Queue-or-steer default and Ctrl+Enter. Huo: cc.js:2503, chat_queue.py, settings.
18. "@" another chat. Huo: composer-menu.js + chat_handover.py transcript.
19. Better handoffs plus a tool to read earlier history. T3: portable-handoffs.md. Huo: chat_handover.py, new MCP tool.
20. /clear inside the same chat with a divider. Huo: agent_chat.py, ac.js.
21. Suggested next prompt. Huo: after a turn, small model call; ghost text in cc.js.
22. Window capture from the PC. T3: snap-shot.md. Huo: Windows helper with a global hotkey that posts to the draft.
