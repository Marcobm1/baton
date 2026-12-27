# Design system (2026-11-24, Paper and Night since 2026-12-13)

Huo is a control panel (rounded cards, pill tabs, thin bars, status dots) in two
modes of one system, **Paper** (day) and **Night**. Learn got them first (LE-12,
[learn-redesign.md](learn-redesign.md)); on 2026-12-13 Marco decided that they
replace the near-black theme of 2026-11-26 on every page (DS-02), and dropped the
Graphite restyle (#344). The sections below "Components" are the history of each
page; where they name an old colour or font, this top part wins.

## Shared controls (UX-01 to UX-06, 2026-12-27)

Night uses neutral surfaces on black, with the Huo accent for actions. A 40px desktop
header, a floating Details card and three model columns on wide screens follow the
[desktop reference](huo-workspace.md#desktop-reference). Size controls for the usable pane,
including the space left by the history column.
Keep 44px touch targets on small screens. Pin search above the software keyboard and
return focus on Escape. Let the reader keep its text measure and let lists fill the pane.
Use the same model search, marks, favourites and reasoning choices in forms and chats.
Long tool output waits behind a summary. A file path has its own space beside change counts
and previous and next buttons. [Examples and checks](huo-workspace.md#delivery-plan).

## Workspace (HX-145, 2026-12-27)

Use the pane edges for lists and grids. Reserve a drag handle only while tasks can move.
Conversation text and its composer stay aligned, with a larger default measure on wide
screens. Large type and the reader's chosen width take precedence. The composer uses
its own backdrop so a nested menu can blur the text behind it. High contrast, reduced
transparency and browsers without backdrop filters retain solid backgrounds.
[Interaction details and captures](huo-workspace.md#verification).

## Content first (HX-144, 2026-12-27)

The conversation stays centred when a chat opens. **Details** in the header pins the folder,
branch and related work on the right. A saved choice on this device still applies. Opening it by
keyboard moves focus into the panel. Escape inside closes it and returns focus to the button.
It folds temporarily while the workbench is open or when less than 41 rem remains for the chat
and its panel at desktop widths (1100 px and up). Resizing the history or changing the UI type
size can cross that limit. The header keeps the Git counts when the panel is closed. A closed
panel skips the request for related work.

Search, grouping and project filters share one row. The native selector shows an icon when
the history is narrow. The title and status still have separate lines. The composer grows
with the message. At large type sizes on a phone the model takes precedence over its effort,
which remains in the picker. Colour, type and contrast preferences still apply.

Projects place the next action beside the name when the list itself has at least 51 rem.
The same content stacks on smaller screens. Tasks, Inbox, Helpers and Settings use dividers
between rows. The new task editor grows from four lines in browsers with `field-sizing`.
Quota rows move reset times under the bar where space is tight. The debate conclusion is
readable in the chat. The full view puts supporting details in two columns where they fit,
with space for expanded sections on a phone.

### What fits on screen

Chromium with the same sample conversations and projects, default type, 1440 × 900 on desktop
and 390 × 844 on mobile. Positions are measured from the top of the viewport in CSS pixels.
These are examples from the captures. The tests check behaviour with different window and type sizes.

| Measurement | Before (`f3520969`) | HX-144 |
| --- | ---: | ---: |
| Desktop, bottom of the tenth conversation | 798 | 663 |
| Desktop, empty message box height | 112 | 95 |
| Desktop, height of four active project rows | 318 | 216 |
| Desktop, first task row height | 66 | 59 |
| Phone, bottom of the tenth conversation | 874 | 745 |
| Phone, start of the first round in a debate | 725 | 558 |

| Screen | Previous layout | Current layout |
| --- | --- | --- |
| Chat at 1440 px | [Before](screenshots/hx-144/before-chat-1440-dark.png) | [After](screenshots/hx-144/after-chat-1440-dark.png) |
| Projects at 1440 px | [Before](screenshots/hx-144/before-projects-1440-light.png) | [After](screenshots/hx-144/after-projects-1440-light.png) |
| Tasks at 1440 px | [Before](screenshots/hx-144/before-tasks-1440-dark.png) | [After](screenshots/hx-144/after-tasks-1440-dark.png) |
| History at 390 px | [Before](screenshots/hx-144/before-list-390-dark.png) | [After](screenshots/hx-144/after-list-390-dark.png) |
| Debate in chat at 390 px | [Before](screenshots/hx-144/before-card-390-dark.png) | [After](screenshots/hx-144/after-card-390-dark.png) |
| Debate transcript at 390 px | [Before](screenshots/hx-144/before-detail-390-light.png) | [After](screenshots/hx-144/after-detail-390-light.png) |
| Helpers at 390 px | [Before](screenshots/hx-144/before-helpers-390-light.png) | [After](screenshots/hx-144/after-helpers-390-light.png) |
| Settings at 390 px | [Before](screenshots/hx-144/before-settings-390-light.png) | [After](screenshots/hx-144/after-settings-390-light.png) |

Run `tests/test_hx144_content.py` with `BATON_VISUAL_SMOKE=1` for the keyboard paths,
on-demand requests, panel restoration, phone model label and project layout.

## One quiet frame, two sets of colours (HX-30, 2026-12-22)

Marco chose it from three working versions: the shape and the measures of T3 Code's chat
([what was compared](t3code-review-4.md)) with Huo's colours, and a second set, black and white
with a blue accent, one press away. This part wins over the ones below.

- **Colours.** Paper and Night as they were. `data-look="mono"` on `<html>` swaps the values
  of the same roles (`paper-night.css`), in both modes; nothing else changes. The choice is
  "Colours: Huo / Black and white" under the mode button, a round half-filled icon in the
  chat, and an action in Ctrl+K. It is kept on the device (`localStorage`, `baton-look`) and
  set before the first paint. A set of colours is one more block in that file.
- **More sets (HX-93).** `mist` (cold greys, teal) and `plum` (warm greys, violet) beside `mono`. The button goes round the
  four. `baton-look-dark` keeps another one for the night, or "huo"; `theme.js` puts in `data-look` the one of the mode he has
  in front, so the stylesheet knows nothing of it. A new one: its three blocks, its name in `LOOKS` (`theme.js`,
  `tests/design_tokens.py`), in `base.html` and in `i18n.py`; the contrast tests then read it like the rest.
- **More contrast (HX-93).** "Contrast: More", or the system's `prefers-contrast: more`, brings the faint texts to 7:1 and draws the
  lines. It is written with roles, so one block holds for every set by day and by night.
- **Type.** Inter for everything but Learn, which keeps Lora for reading and IBM Plex Mono for
  code; code elsewhere uses the system's (Consolas on Windows). Body 14 px. Weight says what is
  open or new: 400 for a chat already read, 500 for the one that is open.
- **Icons.** Lucide's shapes, 1.75 px lines, 16 px in the chat
  ([dependencies](dependencies.md#icons-hx-30-2026-12-22)). The one place with drawings is a helper's
  face ([HX-115](helpers.md#its-picture-hx-115)): they say who it is, and nothing else on a page is a picture.
- **The chat's frame** (`chat-frame.css`, after `chat.css`) has a 272 px list with search,
  grouping and filters. Dated rows put the title and agent above the project, branch and time.
  Project groups use one line per chat. The 52 px header identifies the project and title.
  A 46 rem column holds the owner's messages in a bubble up to 80% wide and the agent's replies
  as plain text. The message box has 16 px corners, the model on the right and one round send button.
  Details opens a panel on the right with the folder, branch, changes and related work (`thread-card.js`).
- **Older chats wait behind their count** ("Earlier 7"), from six on. A chat that waits,
  failed, answered or is open stays in sight.
- **While a turn runs** a line under the last words says for how long and the step. New blocks
  of the answer fade in once; with reduced motion they just appear.
- **Code has colours** (`code-colour.js`): comments, texts, numbers, keywords, calls and types
  with the colours there already are. 150 lines of our own instead of a library, so an
  unknown language stays plain and nothing is downloaded.

- **The other pages, the same frame** (HX-33, `pages-frame.css`, the last sheet of every page
  but the chat and Learn). The list at the left is as wide as the chat's, with rows of 32 px and
  its three controls in one line at the foot; the title of a page is 18 px in a 52 px head;
  buttons are 32 px on a computer and keep their 44 px on a phone. What is chosen or open is grey
  (`--selected` and `--accent-soft` point at `--row-on` there); the accent is left for the one
  main action, for links and for what waits for him. An agent is its mark, not two letters; what is
  new is a dot. On a phone the bar at the top says the page's name and the page does not repeat it.
- **One bar at the top of every page** (HX-113). `.page-head`, 52 px with a line under it, the first thing in `main`: where the
  page hangs from (`m.up(href, label)`), its name, its tabs (`.page-tabs`) and at the end what can be done. A page whose name is
  its content (a task, a project, a debate) has only the way back there. It stays while the page moves under it, and it
  reaches both edges; its words and all that follows share one width (`--page-pad`, 1.25rem per side on desktop since HX-145).
- **One filled button at most** on a page: the thing he most likely came for. What repeats in a row (start a model, rate a
  job) and what sends a filter is outlined. Steps, tabs, families and "this PC" are grey: colour says a state or an action.
- **Nothing here yet** (`.empty-state`) has no box: a drawing, what this is and how to begin. Inside a card, `is-compact`.
  No card goes inside another.
- `tests/test_hx113_frame.py` puts every page side by side and measures these.

## Paper and Night on every page (DS-02, 2026-12-13)

- **One token file.** `static/paper-night.css` holds every colour: the 24 roles of
  [learn-redesign.md](learn-redesign.md#tokens) and Huo's own colours below, Paper
  first, then Night twice (Auto at night, and chosen). Huo's names (`--bg`,
  `--panel`, `--ink`...) are aliases of the roles, written once. Every page's
  `<html>` has the class `paper-night` (`base.html`, `login.html`); the offline page,
  the manifest and the `theme-color` tags cannot load a stylesheet, so they read the
  same file through `pwa.mode_colours()`. `tests/test_design.py` fails on a hex
  colour (or `rgb()`, `hsl()`...) in any other stylesheet, in a template or in a
  script (one allowed: the white under a photo turned into a JPEG).
- **Huo's names as roles.** `--bg` ground, `--sidebar` bar (the phone's top and
  bottom bars too), `--panel` surface, `--panel-2` surface-strong (insets, fields,
  chips), `--selected` and `--accent-soft` accent-tint, `--ink` text, `--muted`
  text-secondary, `--faint` text-muted, `--primary` and `--focus` accent, `--shadow`
  none (cards have a 1 px line, no shadow; only a dragged row keeps `--lift`).
- **Accent on a tint is accent-text.** Paper's accent reaches 4.39:1 on its own
  tint, under 4.5, so a rule with an accent-tint background writes its text in
  `--accent-text` (as Learn does). The test checks it.
- **The states.** They differ in lightness, not in hue alone, and every one is
  4.5:1 or more as text on every ground and tint in its mode:

  | Token | State | Paper | Night |
  |---|---|---|---|
  | `--ok` | done, sent, online | `#1C4428` | `#A3DDB3` |
  | `--warn` | attention: it waits for the owner, or has been quiet too long | `#7A4F00` | `#E8B45A` |
  | `--bad` | failed, alerts, high priority | `#8A2A22` | `#F08A7F` |
  | `--queued` | queued, low priority | `#6B665D` | `#9A9385` |
  | `--info` | working, diff hunks, review notes | `#2B65A0` | `#74A9DF` |

  CIE L* in Paper: done 25, failed 32, attention 37, queued 43; in Night: queued 61,
  failed 68, attention 76, done 83. Every pair of these four is at least 5 apart in both modes
  (`test_the_states_differ_in_lightness_not_hue_alone`). Working (blue) is not: it is as light as queued in
  Paper and as failed in Night, and is told from them by its hue, its shape and its word. They all differ in shape
  (GN-148): a pulsing dot running, a dashed ring queued, a check done, a square
  failed; a queued pill and a queued card on the task map have a dashed border.
  Running and queued used to share amber; then queued became the quiet grey, and since HX-125 working is blue.
- **Working is blue and says "Working"; amber waits for him (HX-125, 2026-12-24).** The list of chats already had it
  so. The rows of Tasks, the map and the Town Hall had amber for "it works" and for "it waits for you", which are the
  two states he most needs to tell apart, and three words for the first ("Running", "Working", "In progress").
- **Providers:** `--claude` (Paper uses accent-text, Night the accent), `--openai`,
  and `--gemini`, `--opencode` for dots only.
- **Type.** See the first section (Poppins, Lora and IBM Plex Mono until HX-30). Labels, table
  heads, pills and form labels are sentence case (`--fs-sm`, pills `--fs-xs`): no uppercase
  monospace label is left.
- **Corners.** Cards 16 px (`--radius`), buttons, fields and rows 8 px
  (`--radius-button`, 12 until HX-30), small pieces 6 and 4, pills fully round.
- **Contrast.** Two tests: `test_every_rule_with_a_text_and_a_background_reaches_4_5_to_1`
  reads every rule of every Huo stylesheet that sets both a text and a background
  (`color-mix()` worked out as the browser does, a see-through one laid over a
  card) in both modes; `tests/test_paper_night_browser.py` opens every page (projects,
  a project and its map, tasks, a running and a failed task, new task, chat, Town
  Hall, quotas, models, machines, ranking, tools, notes, login, the offline page) at
  380 and 1280 px in both modes and measures every visible text against what is
  drawn under it, and checks no page scrolls sideways at 320 px.
- **Alternatives not taken.** Keep Huo's old token blocks and map them onto the
  roles inside `style.css` (two files with colours, the test could not say where a
  colour belongs); a separate class per page (one more thing to forget on a new
  page); give the manifest both modes (it takes one colour: Night's, so the splash
  screen does not flash white in a dark room; the pages then set the bar per mode).

## Layout

- **Phone first.** Baton is used mostly from the phone over Tailscale, so
  below 900 px there is a slim top bar (brand + theme button) and a tab bar at
  the bottom (Projects, Tasks, Quotas, Ranking), clear of the iPhone home
  indicator (`env(safe-area-inset-bottom)`).
- **Desktop:** the strip of his places and, beside it, the list of his conversations, the same on every page
  ([one frame](#one-frame-hx-126-2026-12-24)).

### One frame (HX-126, 2026-12-24)

Until then the chat had a sidebar of its own (his conversations) and every other page had another (his places), so to
look at his tasks he left his conversations behind, and the other way round. Now every page but Learn's is drawn inside
the same frame, as in T3 Code: a **strip** of 52 px with a drawing for each place (`templates/_rail.html`), the **list**
of his conversations (`templates/_threads.html`), and the page.

- **Why a strip and a list, and not one of the two.** The list alone leaves the twelve places behind a menu; the old
  sidebar beside the list takes 490 px of a 1440 px screen. The strip costs 52, and what is lost is the word beside each
  drawing: `data-tip` says it to the pointer and the focus, `aria-label` to a screen reader. What he opens now and then
  (Models, Machines, Ranking, Scheduled) is behind "More".
- **One definition of the places.** The strip, the picker and the phone's bar read the same lists of `base.html`.
- **The widths are variables of `<html>`:** `--rail-w`, `--list-w` and `--side-w`, their sum. What opens beside the frame
  (the update card, a tip) is placed with them. The width he drags is `--side-width`.
- **Folded or not is one choice for every page** (`<html data-list="folded">`, `localStorage["huo-list"]`), written by a
  small script in the head before the first paint, or the page would jump. `Ctrl+B` does it anywhere.
- **It does not blink between pages.** Each page is a new document and the list would be empty until it asked the server.
  On leaving a visible desktop list, `thread-list.js` keeps the rows in `sessionStorage` (this tab only, this version only)
  and the next page shows them until its own are drawn. A folded list, a drawer, a search or the archive clears this
  preview. The page to sign in removes it too.
- **Below 960 px** the list is a drawer over the page, on any page; below 900 the strip gives way to the phone's bar.
- **Learn keeps its own**: it is for reading, and its side holds the course.

### Where he is (HX-133, 2026-12-24)

The thirty pages were looked at side by side, wide and on a phone, now that they share a frame.

- **A long page loses its name when he goes down.** A task, a project, a debate, an objective: the name is big under the bar, and in the middle of a
  long record the bar said only "← Tasks". Now the name goes up to the bar when it has left the page (`m.back` in `_macros.html`, `.page-name` on the
  heading, `.page-now` in the bar), as in the apps of a phone and as T3 Code's bar always has the conversation's.
- **Without a script:** `view-timeline` ties the copy in the bar to the heading's way out of the page. The alternative, an `IntersectionObserver`, is
  one more file on each page and has to be tied again each time `live.js` puts new parts in. A browser that does not know it (Firefox for now) never shows the copy.
- **Not always there**, which would be simpler: the name would be said twice, one line under the other. Not only in the bar either: a question of the Town Hall
  can take three lines, and the bar cuts it.
- **On a phone** the page's own bar is folded, so its name has to be in the bar of the phone (`mobile_loc`). Three pages did not give it ("Machines" for the
  inspection, "Ranking" for two more), and `tests/test_hx133_where.py` asks it of those under another. Also there: the filters of the team's history are behind
  "Filters", with how many are on; a tab of the Town Hall opened by its address has the tabs in sight; "New task" of a project is beside its name.

### Reading and navigating the workspace (HX-142, 2026-12-26)

The reference was the conversation list and composer in T3 Code, alongside the choices in HX-30, HX-104,
HX-126 and HX-139. The rail and the phone bar mark the current page with a short line. The selected chat
uses the selected row colour, so it remains distinct when the pointer is over a different conversation. A focus
outline follows [keyboard navigation](chat-list.md#keyboard-navigation-hx-142).

- **New chat** shares the header with Huo. At narrow list widths it keeps its icon, accessible name and
  configured shortcut. Since HX-144 the search field shares its row with grouping and filters.
  The title leads each dated row. Its second line has the project mark, branch and time or live status.
  In a project group the title, status and model mark still fit on one line.
- **Starting a chat.** A chevron identifies the project picker. Where height permits, the branch, prompt ideas
  and editor sit together. A short viewport, attachments, an expanded editor, a plan or queued messages
  take priority over spare space. The permissions stay visible on phones. Below 390 px the model picker
  keeps the effort inside it to leave room for the name. Below 360 px, before the first message,
  the agent and its model have a row of their own. A new conversation names the folder in the heading.
  The desktop composer keeps a folder button with an accessible name. After the first message the
  header identifies the project.
- **Reading a chat.** Code actions sit in a distinct header. The details card follows the selected conversation,
  even within one project. It shows the full folder in a tooltip and offers a terminal only when available.
  Follow-up actions wait for the server to confirm that the conversation is independent.
  The panel button and Details share one working-tree count. The loader takes its first reading
  at `DOMContentLoaded`, after the deferred chat scripts have restored the folder. A 300 ms timer
  could run before that restoration and query the same folder twice. Later folder and agent events
  still refresh the count even when the path stays the same.
- **Projects, Tasks and Inbox.** Project marks come from the same local choices as the list. Reordering
  the projects keeps their colours. A dashed ring labels queued work and a solid blue dot labels running work.
  The local Projects filter matches words across the name, repository and visible work. It ignores case
  and accents and survives live refreshes. Escape clears it. Enter opens a single match. It only filters
  the selected status. The available width accounts for the resizable sidebar. A narrow project list
  moves priority and progress below the next step. Task search keeps a short prompt at 320 px. The
  field description lists what it searches and the icon buttons keep their accessible names.
  Tasks reserve a column for the queue grip. Wide layouts align the source and time
  and keep search beside History. Phones keep the grip at the right and search above the tab bar.
  Inbox counts unread rows that are currently available to mark as read and gives them a tinted preview.
- **Forms.** The selected agent in New task has a check mark beside its name. Settings shows the next
  level with chevrons on a phone. Its navigation scrolls independently on short desktop screens.
  Helper templates share a touch-friendly list on small screens.

The [before and after captures](screenshots/hx-142/) use invented data. Compare the same conversation
and project list at 1440 px, and the same new chat, task list and inbox at 390 px.
The 960 px examples use the largest UI text and a 460 px sidebar. Compare the first HX-142 layout
(`629ec38a`) with the final container rules for Projects
([before](screenshots/hx-142/before-wide-list-960-dark.png) and [after](screenshots/hx-142/after-wide-list-960-dark.png))
and Tasks ([before](screenshots/hx-142/before-wide-list-960-light.png) and [after](screenshots/hx-142/after-wide-list-960-light.png)).

### Debates in chat (HX-143, 2026-12-26)

The start screen places **Debate** beside the branch and prompt ideas. In an existing chat the
same action lives in the menu, the details card and the command list. A native dialog groups the
models by provider, puts the quota under each choice and sends focus to the first missing field.
On a phone its question and choices scroll between a fixed title and actions. With at most
420 px of height left, the whole form scrolls so the keyboard can bring each field into view.
The message and debate buttons share a row even at the largest text size on a 320 px phone.

The [result](townhall.md#start-a-debate-in-chat-hx-143) shares the chat's reading column. It folds
to one line on the next message. The full view places the conclusion before the rounds, with a
sticky participant list and section links when there is room. At a narrow width, the participants
move above the answer and a star with an accessible label identifies the moderator. The full form
uses the same spacing and focus colours. Its progress bar marks the current step, with history
beside it on wide screens and below it on phones. Each participant row keeps the role and
quota visible. **Details** expands the reason for the choice, effort and timing. Deleting a
row preserves the moderator when possible and moves focus to an adjacent selector. The native
export popover supports Tab and Escape even while the transcript script is still downloading.
The action bar measures the space left by the sidebar and the back link. When space runs low,
the chat button keeps its accessible name and shows its icon beside the task or cancel action and export.
See the [short editor](screenshots/hx-143/after-typing-320-light.png), the
[wide sidebar](screenshots/hx-143/after-detail-960-dark.png) and the other
[examples in Paper and Night](screenshots/hx-143/).

## Theme

- Three choices: **Auto** (follow the system), **Paper**, **Night** (DS-02; they
  were Light and Dark). The sidebar and the phone top bar have one button that
  cycles through them ("Mode: Paper"); Learn's "Aa" panel has the same three as
  buttons. Both write the same choice.
- The choice is stored in `localStorage` (`baton-theme`: `light` is Paper, `dark`
  is Night) and set as `<html data-theme="light|dark">`. Auto removes the attribute.
  The offline page reads it too.
- A tiny inline script in `<head>`, before the stylesheet, applies the saved
  choice before the first paint, so a dark page never flashes white. The
  buttons themselves are in `static/theme.js` (deferred). Without JavaScript
  the switch is hidden and Auto works through `prefers-color-scheme`.
- Alternatives not taken: a cookie read by the server (one more request
  round-trip and server state for a purely visual choice); a theme toggle
  without Auto (the system setting is the best default on a phone).

## Type and radius scale (GN-149, 2026-12-07)

Sizes and corners are tokens too, next to the colours in `static/style.css`.
`tests/test_design.py` fails on a raw `rem`/`px` in any `font-size` or
`border-radius` of the nine stylesheets (`learn.css` joined in LE-02, `daily.css` in DS-02); `em`, `%`,
`inherit`, `0` and `999px` pills are fine.

| Token | Value | Use |
|---|---|---|
| `--fs-xs` | .6875rem (11 px) | tiny labels, counters |
| `--fs-sm` | .75rem (12) | captions, chips, meta lines |
| `--fs-md` | .8125rem (13) | secondary text, buttons |
| `--fs-base` | .875rem (14) | body text |
| `--fs-lg` | 1rem (16) | emphasis, small headings |
| `--fs-xl` | 1.125rem (18) | section headings |
| `--fs-2xl` | 1.375rem (22) | page titles, big numbers |
| `--fs-field` | 16px | touch form fields (below 16 px iOS zooms) |
| `--radius-2xs` / `-xs` / `-sm` / `-md` / `--radius` | 4 / 6 / 8 / 10 / 16 px | tags and code / small buttons / cards (12 until DS-02) |
| `--radius-button` | 8 px | buttons and fields (paper-night.css, DS-02) |

The ~70 old sizes were rounded to the nearest step (at most about 1 px
change), so pages look the same. Alternative not taken: keep every size and
only name them (a long list nobody can choose from).

## Tokens

All colours are CSS variables in `static/paper-night.css` (see "Paper and Night on
every page" above); the rest of the CSS only uses `var(--…)`. `tests/test_design.py`
checks that no colour is written anywhere else, that both Night blocks match, and
the contrast.

- **Until 2026-12-13** the tokens sat at the top of `static/style.css`: a warm
  light theme and a neutral near-black dark one (`#0c0c0d` page, UI-1 on
  2026-11-26). Paper and Night replaced both (DS-02).
- **Contrast:** every text colour (`ink`, `muted`, `faint`, `accent`, `accent-text`,
  `ok`, `warn`, `bad`, `queued`, `info`) is at least 4.5:1 (WCAG AA) on cards,
  insets, bars and the page in both modes, and on the tints except plain accent.
- **Meaning:** green = fine, amber = attention (quota burning fast, it waits for him), blue = working, red =
  problem (exhausted, failed, high priority), grey = waiting (queued). States
  also carry a text label and a shape, never colour alone.
- **Providers:** Claude terracotta, OpenAI/Codex blue, for provider marks
  elsewhere (model badges, task map lanes). Not on `/quotas` (see below).
- **Quotas (Marco, 2026-12-01):** every quota bar and token sparkline uses the
  one accent colour. Four provider colours plus amber/red overrides and a
  coloured stripe beside each window were tiring to read. Only the verdict
  text turns amber (burning fast) or red (exhausted), and it says so in words.
  Since HX-104 (2026-12-23, he likes the usage of T3 Code) that verdict is a small arrow
  with its words, the bar is taller, and the mark of an even spend is back on it: one thin
  line, never a stripe. The one colour stays.
  The chart of Usage (HX-73) is the exception, because it must say who spent what: five
  `--chart-*` colours, one per agent and always the same, only in marks (the words keep the
  text's). They pass the checks for colour blindness side by side in the order they are
  stacked, and 3:1 on the page, in Paper, Night and both black and white modes.

## Components

- Cards: 16 px radius, 1 px border, no shadow (DS-02).
- Labels and table heads: sentence case, small and muted (DS-02; they
  were uppercase monospace).
- Numbers: tabular figures so columns don't jump.
- Pills: sentence case, with a status dot.
- Bars: 6 px (4 px on project cards), rounded. Quota bars show what is *left*,
  like the number above them (they used to show what was used next to a "% left"
  label). The elapsed-time tick was dropped on 2026-12-01 and is back since HX-104,
  as where an even spend would be; it changes sides with "Left" and "Used".
- Quota countdown: each window says beside its bar when it resets. When one is
  exhausted the card shows, under its name, a live counter to the reset that frees
  the provider again (a fresh 5-hour window does not help while the week is used up). It counts on the server's clock (the page carries the
  server's time) and reloads once when a window resets, so the card shows it
  full. Days with no tokens draw no sparkline bar instead of a flat stub.
- Fonts: Inter, and in Learn Lora and IBM Plex Mono, served by Huo from `static/fonts`.
  No font CDN, no icon font: icons are inline SVG with Lucide's shapes (HX-30).
- `prefers-reduced-motion` turns transitions off; focus is a visible 2 px
  outline in both themes.
- Buttons: a bare `<button>` gets the primary look with a *plain* colour, so
  any class on it (chips, icon buttons, links styled as buttons) can set its
  own. Only `.btn` forces its colour with `!important`, because it is also
  used on `<a>`. Never put `!important` on a bare element selector: until
  2026-11-26 `button { color: … !important }` made the `/chat` suggestion
  chips, the attach button and Sign out invisible (dark text on dark).
- `[hidden] { display: none !important; }` is global: the JS hides things
  with `el.hidden = true`, and a class that sets `display` (like `.btn`) must
  not undo that. `tests/test_design.py` checks both rules.

## `/chat` full-height layout (UI-2, 2026-11-26)

- **Scoped to `/chat` only:** `base.html` sets `<body class="page-{{ nav }}">`,
  so `chat.css` removes `main`'s `max-width` and outer padding only on
  `body.page-chat` without touching Projects, Tasks, Quotas, Models, Machines,
  or Ranking.
- **Desktop (`>= 960 px`):** the history sidebar (`.chat-sidebar`) sits flush
  to Baton's navigation rail at full viewport height (`100dvh`, `background: var(--sidebar)`,
  `1 px` hairline right border, no floating shadow or rounded outer frame).
  The conversation pane is a 3-zone flex column:
  1. **Slim topbar (`.chat-topbar`):** conversation title, subtle monospace
     folder and git branch chips (read directly from `.git/HEAD` without
     spawning `git`), New chat, and a `⋯` overflow menu (`Convert to task`,
     `Rename`, `Delete`).
  2. **Scrollable viewport (`.chat-scroll`):** internal scroll container with a
     centred `760 px` conversation column (`.chat-column`). Sticky auto-scroll
     and the `↓` jump button follow `.chat-scroll`.
  3. **Anchored composer dock (`.chat-dock`):** pinned to the bottom of the
     pane, centred to the same `760 px` measure.
- **Phone (`< 900 px`):** keeps `.mobile-top`, the bottom `.tab-bar`, and the
  slide-over history drawer (`.chat-sidebar` + backdrop) while keeping the
  composer anchored cleanly above `.tab-bar`.

## `/chat` composer control centre (UI-3, 2026-11-26)

- **Single bottom-row control bar:** agent, model (human-readable names from
  CLI catalogs or `readable_model_name()`), effort, folder, permission/tool
  mode, and local style/session resume live as compact chips in the bottom row
  of the `.composer` card with upward popovers (`.cc-popover`, clamped to the
  composer width on desktop and full-width on phones).
- **Locked, not hidden:** once an agent conversation starts (or while a local
  reply is streaming), the chips stay visible in the composer in a muted
  `.is-locked` state with a lock glyph so the active configuration always
  remains legible without pushing a separate banner into the message column.
- **Keyboard shortcuts:** `Enter` sends, `Shift+Enter` adds a newline,
  `Shift+Tab` cycles the permission/tool mode (or opens the mode popover if
  the alternate mode is disabled, explaining why), and `Esc` closes any open
  popover/menu/drawer or stops an active generation.

## `/chat` messages, tools, diffs & approvals (UI-4, 2026-11-26)

- **Cardless assistant prose:** `.msg-assistant` renders directly on the canvas
  (no card border, fill, or shadow) with comfortable line height (`1.62`) and
  subtle hover action buttons; `.msg-user` uses an understated inset pill.
- **Compact one-line tool rows with status dots:** `.ag-tool` and grouped
  `.ag-tool-group` render as sleek expandable rows led by an 8 px `.ag-dot`
  (pulsing while running, green on completion, red on failure; respects
  `prefers-reduced-motion`) and a subtle status text label.
- **Inline diffs with line numbers:** `BatonChat.diffBlock()` renders old/new
  tabular line-number gutters, `+added` / `-removed` header counts, and
  collapses unchanged stretches (>3 context lines from edits) cleanly.
- **Inline approvals with `1` / `2` shortcuts:** Allow/Deny buttons display
  `1` / `2` key caps; pressing `1` or `2` settles the active pending approval
  when focus is outside any text input or textarea.
- **Live `"Thinking… Ns"` timer & status line:** reasoning blocks stay
  collapsed by default with a live elapsed timer (`Thinking… Ns` → `Thought for Ns`),
  and `.composer-status` pairs keyboard/live status on the left with the context
  usage meter (or model/turn status) on the right.

## Unified `/chat` component (UI-5, 2026-11-27)

- **Single template (`templates/chat.html`):** the earlier split between an
  Agent branch and a Local branch was merged into one `<section class="chat" data-chat-root>`,
  one topbar, one scrollable log, one composer, one status bar, and one
  `#chat-strings` i18n payload built in Python (`_chat_strings()` in
  `baton/routes/chat.py`). Only the backend-specific hidden native controls,
  banners, and status-right widget vary between local models and ACP agents.
- **Single message & tool renderer (`static/chat-common.js`):** assistant
  bubbles (`createAssistantBubble`), copy buttons (`attachCopyButton`),
  collapsible read-only tool groups, one-line tool cards, line-numbered diffs,
  inline `1`/`2` approvals (`createToolsView`), and composer helpers
  (`initComposerControls`, `selectedLabel`, `shortFolder`, `bindAutosize`) live
  once in `window.BatonChat`.
- **Thin transport adapters:** `static/chat.js` (local `llama-server` & local
  tool harness) and `static/agents-chat.js` (ACP agents over SSE) only wire
  their session lifecycle, persistence, and transport endpoints into the shared
  component. `tests/test_design.py` guards both the single-template invariant
  and the absence of duplicated renderer code.

## `/chat` polish after review (UI-6, 2026-11-27)

- **Keyboard:** Shift+Tab cycles the permission mode only from the message box;
  everywhere else it moves focus backwards, as it should for keyboard users.
- **Restraint:** one accent action per view. The send button is a round arrow
  (text kept as its accessible name), "New chat" is a neutral button in the
  history column and an icon in the header only where the history is a drawer,
  and Deny is neutral (Allow is the primary action).
- **Header:** the folder chip shows the last folder name (`scratch (pruebas)`),
  never a full path; the full value is in its tooltip. On phones it hides: the
  folder already shows in its composer chip.
- **Tools:** kind labels are translated (Leer, Editar, Ejecutar…), groups use
  singular/plural, edits open their diff straight away (once, so a folded diff
  stays folded), and arguments that repeat the title are not shown twice.
  Tool rows are saved with the assistant turn and restored on reload.
- **Quiet chrome:** no "Keys: 1 allow · 2 deny" prose (the keycaps say it, and
  they hide on touch screens); the keys hint under the composer shows only
  while typing; the status line no longer repeats the model; the empty state
  just says what to ask.
- **Phone:** header is ☰ · title · ＋ · ⋯; composer chips sit in one row that
  scrolls sideways instead of wrapping into three.

## `/chat` visual smoke test (UI-7, 2026-11-28)

From the repository root, `python -m pip install -e ".[dev]"` installs the
pinned Playwright package. Run `python -m playwright install chromium` to
install its browser, or set `PLAYWRIGHT_CHANNEL=msedge` to use an installed
Edge. The test skips if the selected browser is missing. [Playwright browser guide](https://playwright.dev/python/docs/browsers)

```powershell
$env:BATON_VISUAL_SMOKE = "1"
python -m pytest -q tests/test_chat_browser.py
```

On macOS or Linux, run `BATON_VISUAL_SMOKE=1 python -m pytest -q tests/test_chat_browser.py`.
The test uses a loopback server, a temporary chat database, and the fake
Gemini ACP process. Baton's renderers load a saved Markdown reply and diff,
then show a live permission request. Desktop and mobile in light and dark
each produce a PNG in `.baton-artifacts/`.

Each case checks buttons in view in the empty chat, saved conversation, and
pending approval. It compares computed foreground and background colors,
accounting for transparent backgrounds and opacity, and reports button names
and ratios below 3:1. The screenshots are for manual review. Adding
`button { color: var(--on-accent) !important; }` to `style.css` temporarily
made all four cases fail. [Contrast formula](https://www.w3.org/WAI/WCAG22/Techniques/general/G145) · [Original regression](https://github.com/Marcobm1/baton/pull/76)

## Brand & icon: Huo (2026-11-27)

- **Visible brand vs. technical internals:** the web UI and mobile
  notifications default to **Huo** (`DEFAULT_TITLE = "Huo"` in
  `baton/config.py`) while keeping the Python package (`baton/`), CLI
  (`baton`), environment variables (`BATON_*`), data directory (`~/.baton`),
  and Windows scheduled task untouched for zero-breakage compatibility.
- **Dynamic `{app}` strings:** every visible brand mention in `baton/i18n.py`
  uses `{app}` (substituted via safe `str.replace` in `strings(lang, app)` so
  `%s` and `{port}` placeholders and literal braces never collide), and
  `Notifier` receives `app_name=settings.title` so Telegram and Webhook
  headings match `BATON_TITLE` automatically (keeping `"source": "baton"` in
  structured webhook JSON).
- **Single-source SVG icon (`static/huo-icon.svg`):** replaces the plain `◆`
  glyph in the desktop sidebar, mobile header, `/login`, and `<link rel="icon">`
  favicon, cache-busted by `css_v` (which now hashes `.svg` alongside `.css`
  and `.js`). Since HX-106 (Marco chose it among nine drafts, 2026-12-23) it is one
  green flame with the tail of a message and two eyes, on a near-black tile:
  *huǒ* is fire, and Huo is a place to talk. One path and two colours, so it can
  be read at 16 px, where the first one (Mr. Tail with a talisman) was a stain.
  The eyes are holes, so the same path serves in one colour. On the black look
  the tile melts into the page and only the flame is seen, on purpose.
- **Every size comes from that file:** `python scripts/make_logo.py` draws the
  PNGs, the one without corners for a phone that cuts its own shape
  (`huo-mask-512.png`), the badge and the icons of the Windows app. The Android
  drawables hold the path itself; `tests/test_hx106_logo.py` sees that it is one.

## Global Claude Code desktop look & mobile PWA (2026-11-27)

- **Warm off-white light palette & neutral primary actions:** light mode moved
  from cool blue-grey (`#eef1f5`) to warm Claude Code parchment (`#faf9f5` page,
  `#f3f1ea` rail/insets, `#ffffff` cards, `#e9e6dd` selected, `#e4e1d8`
  hairlines). Primary buttons and active filter chips use `--primary` /
  `--on-primary` (charcoal `#1f1e1c` on `#faf9f5` in light; crisp `#ececef` on
  `#0c0c0d` in dark, both >15:1 contrast), reserving `--accent` blue strictly
  for hyperlinks, focus rings, and progress indicators.
- **Collapsible global sidebar rail (`baton-sidebar`; replaced by [one frame](#one-frame-hx-126-2026-12-24)):** desktop (`>= 900 px`)
  adds a `[data-sidebar-toggle]` button in `.side-top` that flips
  `<html data-sidebar="collapsed|expanded">` (`220 px` ↔ `56 px` icon rail) and
  persists the choice in `localStorage` (`baton-sidebar`), applied before first
  paint in `<head>`. When no preference is stored yet, `/chat` starts collapsed
  to maximize conversation width while all other pages start expanded. The
  collapsed rail keeps native tooltips, alert badges on the Machines icon, a
  single `.side-theme-cycle` toggle, and an icon-only Sign out button.
- **Scrollable mobile tab bar:** with 8 sections in the bottom bar, fixed
  equal-width grid columns collided on 390 px screens; `.tab-bar` is now a
  horizontally scrollable flex strip (`scroll-snap-type: x proximity`) and
  `theme.js` centers the active tab into view on load.
- **Unified page chrome across all views:** consistent `.page-head` headers with
  a subtle bottom hairline, quiet `.back-link` navigation bars, neutral
  `.next-up` and segmented `.score-switch` controls, non-wrapping card footer
  actions, chevron accordions on `/machines`, and mono uppercase field labels on
  `/townhall`.
- **Installable mobile PWA:** dynamic `GET /manifest.webmanifest`
  (`application/manifest+json`, using `BATON_TITLE` for `name`/`short_name`,
  exempt from session auth so install prompts work when `BATON_ACCESS_KEY` is
  set), PNG icons rendered from `huo-icon.svg` (`apple-touch-icon.png` 180²,
  `huo-icon-192.png`, `huo-icon-512.png`, `huo-mask-512.png`), plus `theme-color` light/dark and
  standalone iOS/Android meta tags on both `base.html` and `login.html`.

## Visual cleanup (RV-C, 2026-11-29)

- **Sidebar:** brand on one line (a long title is cut with an ellipsis), no
  "Dashboard" label, no version, no GitHub link. Work pages (Projects, Tasks,
  Chat, Town Hall), a rule, then system pages (Quotas, Models, Machines,
  Ranking). One theme button that cycles Auto, Light, Dark.
- **Phone tab bar:** Projects, Tasks, Chat, Quotas and **More** (a `<details>`
  sheet with the other four). Eight tabs did not fit.
- **Icons:** templates use the `icon()` macro in `base.html` (plus, menu, more,
  check, x, warn, play, box, box-on) instead of ＋ ☰ ✓ ✗ ✕ ⚠ ▶ ☐ ☑. Decorative
  ones (★ ☁ 🖥 🔒 ↺) are gone. Text arrows (← → ↗) stay.
- **Labels:** form labels, section headings and table headers are sentence
  case in the text face. Uppercase monospace stayed for state chips until DS-02,
  which made them sentence case too.
- **Copy:** "New task"; shorter queue, merge, token and map hints; "1 job".


## Copy and language clean-up (RV-C2 / GN-57, 2026-12-01)

- **Icons in scripts:** `static/icons.js` (loaded in `<head>` before every page
  script) gives scripts the same SVG set as the `icon()` macro:
  `HuoIcon.html(name)` for HTML strings, `HuoIcon.el(name)` for DOM nodes. The
  task map and the chat no longer write ✓ ✕ ☑ ☐ ▾ ▸ ↶ ↷ ↻ ✎ ⎇ ■ −. Icon-only
  buttons carry an `aria-label`. `tests/test_copy_cleanup.py` checks that both
  sets draw the same paths and that the scripts hold none of those symbols.
- **Stored English, shown translated:** task messages and quota errors stay in
  English where they are stored (logs, API, notifications, and old tasks keep
  working). `baton/stored_text.py` translates them when a page shows them (the
  `stored` template filter), sentence by sentence; text Baton did not write (an
  exception, a git error) is left as it is. *Alternative not taken:* storing an
  i18n key plus arguments on each task. It would need a migration for every
  saved task and changes to every place that writes a message, for the same
  result on screen.
- **Quotas:** "Claude /30m · Codex /60m (8-24h)" became "Automatic check:
  Claude every 30 min, Codex every 60 min, from 8:00 to 24:00 · last: …".
- **Ranking:** the statistics column keeps one line of counts; the three
  per-criterion scores open under **By criterion**.
- **Help texts:** none over 160 characters (`test_no_ui_text_over_160_characters`).
- **Town Hall:** session status (running, completed, failed, cancelled) and
  mode (council, open floor) are shown in the page's language, also when the
  list repaints a finished session.

## Empty states with a next step (GN-87, 2026-12-02)

- **One shared pattern (`.empty-state`):** Tasks, Projects, Chat, Town Hall and
  Quotas replace bare muted one-liners with a card carrying a drawn icon, a
  short sentence-case title, a concise explanation (≤ 160 characters), an
  optional CLI command snippet (`baton new`, `baton ping all`), and one or more
  concrete next-step buttons or links.
- **Restraint and inline variant (`.is-compact`):** secondary sections (past
  Town Hall sessions beside the active form, scheduled reviews, local token
  usage, and filtered-empty lists) use the compact inset variant with ghost
  buttons on `--panel`, keeping one primary action per view.
- **Honest next steps on `/chat`:** when the chosen chat backend is unavailable
  or unconfigured, `/chat` inspects installed CLIs and configured chat folders
  and offers one-click switches only to backends that can actually open (never
  routing to another CLI when no chat folders exist), alongside `/models` or
  retry actions. Searching an empty thread list offers a **Clear search** button.
- **Progressive enhancement on `/townhall`:** the empty sessions card offers
  both a plain anchor to `#th-topic` and a **Try demo** action that enables
  demo mode, preselects two demo participants and fills a sample topic; the
  empty schedules card opens `#th-sched-new` and focuses its first field.

## Phone top bar location (GN-90, 2026-12-02)

- **Section title and `Parent › Current` breadcrumb:** on phones (`< 900 px`),
  `.mobile-top` replaces the static brand text with `.mobile-loc` between the
  brand icon (still a home link with `aria-label="{{ title }}"`) and the theme
  button. Top-level pages derive their localized section title from `sections`
  in `base.html`.
- **Detail views:** templates override `{% block mobile_loc %}` to show a
  clickable muted parent crumb, a decorative `›` separator, and the current
  item (`Project › Task` on `/tasks/{id}` and `/tasks/new`, `Projects › Name`
  on `/p/{id}`, `Town Hall › Topic/Goal`, `Ranking › #id`, `Chat › Notes`,
  `Models › Tools`). The parent caps at `45 %` width with ellipsis so the
  current title always keeps at least half the bar on narrow phones.

## Accessible script-built menus and dialogs (GN-88, 2026-12-02)

- **Independent toggles & state labels:** the two handlers of `[data-sidebar-toggle]`
  that fought over `aria-expanded` on `/chat` are one since HX-126
  (`thread-list.js`). Theme cycle
  buttons announce their active choice in `aria-label`, `title` and the desktop
  rail label (`Theme: Auto/Light/Dark`, localized).
- **Keyboard, Escape, and focus return:**
  - Native `<dialog>` elements (`#artifact-lightbox`, `.worker-dialog`,
    `#tm-help`, `#tm-chain`) carry `aria-label`/`aria-labelledby`, move focus
    inside on open, and return focus to their opener on `close` (whether closed
    by Escape, close button, or backdrop click).
  - `<details>` menus (`[data-tab-more]` on phones and `[data-chat-menu]` in
    chat) sync `aria-expanded` on `<summary>`, support `ArrowDown`/`ArrowUp`/
    `Home`/`End` across enabled items, and return focus to `<summary>` on
    Escape.
  - Script-built popovers (`.cc-popover` in chat; `.tm-groups-pop`,
    `.tm-display-pop`, new-group `.tm-pop`, and `#tm-menu` in the task map)
    keep `aria-expanded` on their triggers, move focus inside on open, expose
    active choices with `aria-current="true"` or `aria-pressed`, and return
    focus to their opener on Escape. On `< 960 px`, the closed chat history
    drawer uses `visibility: hidden` so Tab cannot reach off-screen links.
  - Glossary terms in the Learn pages (`a.learn-ref-term`, LE-03) are links that
    `learn.js` turns into buttons with `aria-haspopup="dialog"` and `aria-expanded`;
    Enter or Space opens one popover (a bottom sheet below 900 px), Escape closes it
    and returns focus to the term ([learning.md](learning.md#built-le-03-2026-12-13)).
  - Keyboard reordering (`↑` / `↓`) in `/tasks` restores focus to the moved
    task across `live.js` swaps.
- **Not by colour alone:** connection dots (`.conn-dot`) and chat tool dots
  (`.ag-dot`) vary by shape (solid circle, dashed ring, rotated square) in
  addition to colour and text labels; task-map upstream highlights use a dashed
  stroke distinct from solid downstream edges.
- **44 px phone touch targets:** on phone widths, top-bar controls, More sheet
  items, chat header/drawer/composer/popover buttons, task-queue controls,
  task-map toolbar/panel/menu buttons, and the lightbox close button enforce a
  44 px minimum target height (and 44 px width for icon-only controls). Verified
  by a Playwright keyboard-only walk at 1280 and 360 px plus a 44 px size check
  in `tests/test_accessibility.py`.

## Notices, toasts and Copy (GN-146)

- **`notice(kind, text, small)`** in `templates/_macros.html`: `info`, `ok`, `warn`
  or `bad`, with an icon and tint. `bad` (every error) is red with `role="alert"`;
  the others use `role="status"`. Text over 160 characters, or on several lines,
  shows its first line plus "Show full error" and a Copy button.
- **`static/notify.js`** (loaded by `base.html`): `BatonNotify.toast(text, {kind,
  action, ms})` is the only floating message (ranking confirmation, chat delete
  Undo, task map). Errors stay 8 s with a dismiss button. Hovering any toast pauses
  the whole stack so that neighbours expiring cannot move it out from under the pointer.
  Each timer resumes with its own time left. Keyboard focus pauses the focused toast
  ([AO-23](agents-plan.md#ao-23)).
- **`BatonNotify.copy(text)`** is the only copy code: secure Clipboard API first,
  then a hidden textarea for plain `http` (a phone on the LAN). It resolves
  `true`/`false`, and every caller reports a failure ("Could not copy").
  `data-copy-text="…"` on any button copies and toasts the result.

## Phone Back and the run bar (GN-152, 2026-12-07)

**Back closes overlays.** `static/back.js` gives `BatonBack.follow(close)`: it opens a
`CloseWatcher` when an overlay opens and destroys it when the overlay closes another way.
Android Back (and Esc) then goes to the newest overlay instead of leaving the page. Used by
the phone "More" sheet (`theme.js`), the drawer of conversations (`thread-list.js`) and the
/tasks filters (`task-filters.js`). Modal `<dialog>`s opened with `showModal()` already get
a close watcher from the browser, so they need nothing.

- Why `CloseWatcher` and not `history.pushState`: a fake history entry for each overlay
  breaks Forward/Back order, survives reloads and fights `live.js` swaps; `CloseWatcher` is
  made for exactly this. The price: browsers without it (Safari, Firefox today) keep the old
  behaviour, where Back leaves the page. It is feature-detected, never polyfilled.

**Run bar.** On a running task, a phone pill above the tab bar shows "Running 6m · last
step 3m ago" (ticked by `task-live.js` with the same times as the page) and **Stop**. It is
hidden without scripts and on wide screens, where the Cancel button in the page is enough.

- **Two-step Stop instead of `confirm()`.** The first tap turns the button into "Stop now",
  shows what is lost and offers "Keep running"; the second tap sends the form. It disarms
  after 6 s, and a tap within 400 ms of asking is ignored (a double tap never stops a task).
  The page's own Cancel button uses the same two steps. Without scripts the form posts at
  once, as before (the old `confirm()` also needed scripts).
- **Lost contact.** The bar follows `live.js`'s connection dot (`data-state`); on "error" it
  says "Lost contact" with **Retry now** (asks `BatonLive.retry()` and reopens the stream).
- **Keep screen on.** A log control, shown only where `navigator.wakeLock` exists. The lock
  is taken again when the tab comes back (browsers drop it while hidden) and is never saved:
  each visit starts with the screen sleeping normally.

## Deny with a note, and phone photos (GN-167, 2026-12-07)

- **Deny with a note.** In a Claude Code chat the approval card has "Deny with a note…":
  a small box whose text (cut to 500 characters, whitespace folded) goes to Claude as
  `Denied by user. The user's note: …`, so it can try again differently. Codex, Gemini and
  OpenCode have no field for a reason, so their cards do not show it. A timeout never carries a note.
- **Photos.** Before an image is attached the browser redraws it with the longest side at 2000 px
  as JPEG (quality 0.85), keeping the EXIF orientation (`createImageBitmap(..., "from-image")`).
  GIFs are left alone (they would stop moving). If the shrunk file is still over 4 MB, or the
  file is empty or unreadable, or four are already attached, a red chip says which file and why
  instead of dropping it silently. Drawing on images is left out for now.

## Project overview and daily work (2026-12-11)

Projects show current work or the next step, what waits for him, priority and
progress. What happened is in [the inbox](inbox.md) (HX-139). Open the name for the project, the live task
for its log, or the chevron for context and task actions. The disclosure follows
the project ID through a live reorder. A phone uses the native status picker
once its listener is ready. Without scripts the status links remain available.

The task history keeps search visible. Desktop filters open on demand and stay
visible for filtered results. Mobile filters still open above the search bar.
The chat start screen groups prompt suggestions and keeps permission controls
in the composer. The shared accent follows the green in Huo's existing mark.

## Standalone chat

On a phone Chat has no tabs at the bottom: the box he writes in is there, and
the places are at the foot of the drawer. On a desktop it is inside the same
frame as every page ([HX-126](#one-frame-hx-126-2026-12-24)). The drawer keeps
its Escape and Android Back behaviour. Only the mobile overlay owns a Back
entry, so resizing cannot trap the user in an invisible drawer.

Keep one composer for both states to preserve focus, drafts and attachments.
On a new thread, extra space below it groups the prompts and editor. As soon
as the welcome state disappears the transcript fills that space.

## Overlays that move (TL-04, 2026-12-20)

From the fourth study of T3 Code ([plan](t3code-review-4.md#tl-04)). Before this, every
`<dialog>`, the "Later" menu and the phone "More" sheet appeared and vanished in one
frame, and on a phone a dialog was a card in the middle of the screen. Everything is at
the end of `static/style.css`.

- **One rule for every `<dialog>`.** It enters in 200 ms from opacity 0 and scale .98 and
  leaves in 150 ms; the backdrop fades with it. The curve is `--ease-drawer`
  (`cubic-bezier(.32, .72, 0, 1)`: quick start, soft landing). `@starting-style` gives the
  first frame its values (a dialog goes from `display: none` to shown, so there is no
  "before" state to transition from without it). `transition-behavior: allow-discrete` on
  `display` and `overlay` keeps a closing modal drawn, and in the top layer, until the
  fade ends. A transition beats even `!important`, so `[hidden] { display: none
  !important }` still lets the "Later" menu fade out.
- **Phones (under 640 px): sheets.** A dialog sits at the bottom, full width, with the
  home-indicator inset added to its own bottom padding (`--sheet-pad`, 1 rem unless the
  dialog sets it: `.ws-dialog` 1.2 rem, `.worker-dialog` 0; Ctrl+K's id rule repeats the shape). It slides up
  1 rem instead of scaling. Learn's search and the task map's panel already fill the
  screen, and the picture viewer stays centred, so they keep their own layout. Ctrl+K gets
  a fixed height (`min(36rem, 85dvh)`): a sheet that grew with its results would move the
  field while typing. The `interactive-widget=resizes-content` viewport keeps the sheet
  above the keyboard on Android.
- **The "Later" menu only fades** (no scale): it opens under a finger, and nothing should
  move under it. During the fade-out it ignores taps (`pointer-events: none`).
- **The "More" sheet** is a `<details>`, whose content is shown without a style change
  `@starting-style` can catch, so a keyframe slides it up 1 rem when `[open]` arrives. It
  still closes at once, like every `<details>`.
- **Reduced motion:** every rule above sits inside `@media (prefers-reduced-motion:
  no-preference)`, so with reduced motion nothing moves (and `paper-night.css` still
  zeroes every duration).
- **Finish:** `text-wrap-style: pretty` on headings and prose (the longhand: `text-wrap`
  would also reset an inherited `white-space: nowrap`); `scrollbar-color` from
  `--outline`; `overscroll-behavior: contain` on dialogs and menus, so scrolling to the
  end of a list does not scroll the page behind; tabular figures on `time`, badges and
  pills; and, in Windows' contrast themes (`forced-colors: active`), a `Highlight`
  outline on focus. Those themes remove box-shadows and repaint borders, which is how
  fields and Learn's search field show focus. That rule uses `!important` with a
  class-narrowed selector (`:root.paper-night …`) so it wins over every `outline: none`.
- **Lora stays preloaded on every page.** The plan asked to preload it only where it is
  used, but every page's title (`h1`, `h2`) is set in Lora (`paper-night.css`;
  `tests/test_paper_night_browser.py` checks it on every page), so every page uses it.

Tests: `tests/test_design.py` (`test_tl04_*`: the dialog rule, the reduced-motion rule,
the phone sheet, the finish) and `tests/test_tl04_overlays_browser.py` (in Chromium: a
dialog transitions in and is still drawn while it closes, the 390 px sheet touches the
bottom and both sides, the menu fades, the More sheet slides, nothing moves under reduced
motion, Ctrl+K stays a centred card on a desktop).

## The Ctrl+K palette as the action layer (TL-08, 2026-12-20)

From the fourth study of T3 Code ([plan](t3code-review-4.md#tl-08)). Ctrl+K used to jump
only: pages, projects, tasks and chats, matched by substring plus one typo, with nothing
highlighted, and `>` filtered the page names. Now it can also *do* things
(`static/workspace-jump.js`).

- **Any control can be a row.** A button or link with `data-palette="Merge now"` becomes a
  row "Merge now · On this page" while it is shown and enabled (not inside `[hidden]`,
  `[inert]` or a closed dialog, and with a box on screen). Choosing the row closes the
  palette, focuses the real control and clicks it. Nothing is copied: the form keeps its
  token and head commit, and a two-step button still asks first ("Merge PR #7 at
  a1b2c3d"; a second tap merges). Marked today: Merge now, the next step's link, the
  usage-limit Retry and Cancel task (`templates/task.html`). The palette reads them each
  time it opens, so a live update that swapped the control is no problem.
  *Alternative left out:* a list of actions in Python passed to the page. It would repeat
  each form (URL, token, guard) and drift from the button the owner sees.
- **Actions on every page:** New task (a link), Switch to Paper / Switch to Night (the
  opposite of what is shown now, through `window.HuoTheme` from `theme.js`) and Mark all
  seen (only while something is unseen, through `window.HuoNeeds` from `needs-you.js`).
- **`>` lists actions only**, with "No action matches." when none does; it never asks the
  server. Without `>` the actions are ranked together with the pages.
- **Ranking** (`rank()`, pure, also loaded by Node in the test): by kind of match (whole
  name, prefix, start of a word, anywhere in the name, in the link, then one typo only
  when nothing else matched), then by how recently it was chosen, then in the order the
  rows came. Recency is a ranking hint, never a jump over a better match. The matched
  letters are bold (`<b>`), also in server results.
- **Recents stay behind "Remember searches"** (`huo-remember`): opened links in
  `huo-recent` as before, chosen actions by name in `huo-recent-actions`. With the switch
  off nothing is stored and no recents are shown.
- **Words** come from `i18n.py` (`jump_*`) through the dialog's `data-*` attributes; the
  script has no Spanish or English of its own.

Tests: `tests/test_tl08_palette.py` (the ranking in Node; the template marks; in Chromium,
">merge" lists Merge now with bold letters and Enter arms the real button, a second tap
merges; Night and Paper switch the theme; an empty `>` result says so).
