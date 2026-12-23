# Pages that update in place (GN-81, 2026-12-02)

The task list (`/tasks`) and the project inbox (`/`, "Needs attention" and the
project cards) used to reload the whole page with `<meta http-equiv="refresh">`
(every 10 s on `/tasks` while something ran, every 300 s elsewhere), and
`task-queue.js` reloaded `/tasks` every 10 s. A reload loses what the person
was doing: a half-typed field, selected rows, scroll, an open `<details>`.
Idea #1 of [the Orca and T3 Code review](orca-t3code-review.md).

## How it works

`baton/static/live.js` is loaded by `base.html` on every page and does nothing
unless the page has an element with both an `id` and `data-live`:

```html
<div id="tasks-live" data-live="10"> ... </div>          <!-- every 10 s -->
<div id="projects-live" data-live="60" data-live-src="/?status=active"> ... </div>
{{ m.live_status() }}                                     <!-- "Updated 2 min ago · Retry" -->
```

1. Every `data-live` seconds (at least 5) it fetches the same page again, or
   `data-live-src` when given. The projects page gives it so polling reads the
   cached view and never `/?refresh=1`, which asks GitHub again.
2. It parses the answer with `DOMParser`, takes the element with the same `id`
   and replaces only its contents. Everything outside (listeners, the page
   head, the scroll position) stays. If the HTML is the same as last time,
   nothing is touched.
3. Open `<details>` and keyboard focus are kept when the same element is still
   there after the swap.
4. After a swap it fires `baton:live` on `document`, so a page script can bind
   the new elements again.

There is no new endpoint: the server renders the same page as for a normal
visit. That costs a full render per poll, which is cheap for these pages, and
keeps one template as the only source of the markup.

## When it waits

An update never lands under the person's hands. It waits (and the status line
says "Paused while you edit") while:

- a text field, `<textarea>`, `<select>` or editable element anywhere on the
  page has focus;
- a field inside a live part differs from what the server sent (typed text,
  a ticked checkbox, a changed `<select>`), even
  after it loses focus, so typed text is never thrown away;
- text inside a live part is selected (someone copying a title);
- a page script holds it with `BatonLive.hold(fn)`; `task-queue.js` holds it
  during a drag, a pending save, with rows selected or while an error shows;
- the tab is hidden; it updates as soon as the tab is visible again if the
  interval has passed, and also on `online` and when the page comes back from
  the browser's back/forward cache.

While held it looks again every 2 s, so the list catches up soon after the
person stops.

## Keeping still under the thumb (GN-150, 2026-12-07)

On a phone a list that jumps while you aim at a row makes you tap the wrong
task. Three rules, all in `live.js`, for any row with `data-live-key`
(task rows `task:<id>`, project cards `project:<id>`, attention items
`attn:<kind>:<href>`):

- **No swap under a finger or a scroll.** While a finger touches the screen
  (`touchstart`/`touchend`, not pointer events: the browser cancels those as
  soon as it starts scrolling) or within 1 s of the last `scroll`, the update
  waits. An answer that arrives meanwhile is kept and lands when the page is
  still. Unlike typing, this is not shown as "Paused": it only lasts a moment.
- **The row you look at stays put.** Before a swap it notes the first keyed
  rows on screen and their distance from the top; afterwards it scrolls by
  however far the first one that still exists moved. At the very top of the
  page it does nothing, so a new row there comes into view. The browser's own
  scroll anchoring cannot do this: the swap replaces the rows it anchors to.
- **Changed rows are tinted for 1.6 s** (`.live-changed`, an inset shadow over
  the row's own background, fading out; static under reduced motion). A row is
  "changed" when its text differs from what the server sent last time, or it
  is new. `<time>` elements and anything marked `data-live-ignore` (running
  time, queue place, "waiting 5m") are left out, so the clock alone never tints
  a row. A forced update after the person's own action (a queue drag) does not
  tint.

Alternatives left out: comparing the whole row HTML (the "3 min ago" text would
tint every row every minute) and a "N new rows" button instead of swapping
(an extra tap for the common case of a status change).

## Late and failed answers

Each request gets a number. A newer request aborts the older one, and an
answer that arrives after a newer request was sent is dropped, so an old list
never overwrites a newer one. An answer that arrives after the person started
typing is dropped too. A request is cut after 15 s (up to 30 s on a slow link, GN-151).

A failed request (network, a non-200 answer, or a redirect to another page such
as sign-in) leaves the list as it was and turns the status line amber:
"Could not update · Updated 3 min ago · Retry". **Retry** fetches at once.

## Connection indicator (GN-82, 2026-12-02)

`base.html` renders a connection status indicator (`role="status"`,
`aria-live="polite"`) in both the desktop sidebar and the phone's top bar,
hidden until `static/live.js` boots so browsers without scripts see no stale
indicator.

Three states, driven by `static/live.js` on every page (not only `data-live`
pages):

- **Connected** (green dot): quiet in the phone's top bar (dot only, label
  available to screen readers) and a calm row in the sidebar footer.
- **Reconnecting** (amber pulsing dot, `prefers-reduced-motion` disables the
  pulse): after the 15 s grace (GN-151), a failed poll/fetch, an `EventSource` stream error while
  reconnecting, or an active retry. Shows `"Last data X min ago"` and a retry
  button.
- **Disconnected** (red dot): two or more consecutive failures over 45 s
  (GN-151), an abnormally closed `EventSource` stream, or browser `offline`.
  Shows `"Last data X min ago"`; the retry button tries again and tapping the
  indicator opens "Why can't I reach Huo?" (GN-151).

How failures are noticed without duplicating logic in every page script:

- **`data-live` pages** (`/`, `/tasks`): fed directly from `live.js`'s own
  polling; after a failure the next retry is capped at 10 s instead of waiting
  for a 60 s interval.
- **Same-origin `fetch` and `EventSource`**: `live.js` loads before page
  scripts and wraps `window.fetch` and `window.EventSource` for same-origin
  requests only, observing network errors, 5xx responses (such as 502/503 from
  Tailscale Serve while Huo restarts), and unexpected stream errors while
  ignoring intentional aborts, caller `.close()` and page unloads
  (`beforeunload` / `pagehide`).
- **Quiet pages without `data-live`** (`/quotas`, `/ranking`, idle `/chat`,
  etc.): probes `/healthz` on `visibilitychange` when returning to the tab,
  every 30 s while visible if no other request succeeded recently, and every
  10 s while degraded.
- **Returning to the tab (`visibilitychange`) and `online`**: immediately
  retries (the live refresh on `data-live` pages when degraded, or `/healthz`
  elsewhere) instead of waiting for the next timer tick.

## A slow link says so (GN-151, 2026-12-07)

Over Tailscale on a phone the link is often slow rather than gone. Four parts,
from the T3 Code review ([t3code-review-3.md](t3code-review-3.md), V9, P6, P7):

- **A tap is heard** (`static/pending.js`). Following a link or sending a form
  shows a 2 px bar at the top (`.nav-progress`, static under reduced motion)
  until the next page arrives. A form that sends the page away has its submit
  buttons disabled while it waits, and a second submit of the same form is
  cancelled, so a double tap cannot post twice. After 8 s a toast says
  "Still waiting for Huo… Retry". For a link or a GET form, Retry asks again.
  For a **POST**, Retry only stops waiting (`window.stop()`) and gives the
  button back with "Stopped waiting. It may still have arrived": the first
  post may already be on the PC, so the script never sends it again by itself.
  Skipped: forms a page script handles itself (`preventDefault`, checked after
  the event), new tabs, modifier keys, downloads, `#` links, other sites and
  anything under `data-no-pending`. The disabling happens just after the
  submit event, so the submitter's name and value are still in the post.
- **A grace period** (`GRACE_MS = 15000` in `live.js`). A failure no longer
  turns the dot amber at once: the dot and the "Could not update" line wait
  until failures have gone on for 15 s. Red needs two failures and 45 s
  (`ERROR_AFTER`), or a closed stream. The device saying it is offline still
  shows at once: that is not a blip.
- **"Why can't I reach Huo?"** A button laid over the indicator (a sibling, so
  `role="status"` stays outside any button) opens `#conn-sheet`, a modal
  `<dialog>` (a bottom sheet on a phone; Esc, Back and a tap outside close it).
  It shows whether the device is online, a fresh `/healthz` with its time in
  ms (or the HTTP code, the failure, or "No answer after 8 s"), the last
  contact, and the refresh pace; then what to try and Copy (the same lines as
  text, with the time and the page path). It says plainly that a sleeping PC
  and Tailscale being off look the same from the phone. Its `/healthz` result
  also counts for the dot.
- **A slower refresh on a slow link.** An answer slower than 4 s
  (`SLOW_ANSWER`), or a timeout, doubles the live refresh interval, up to
  60 s (`MAX_EVERY`), with ±20 % jitter once slowed; an answer under 2 s
  halves it back. The wait for an answer grows with it (15 s + 5 s per step).
  Failures in a row back off too: 10, 20, 40, 60 s, for the live refresh and
  for the `/healthz` probe on quiet pages.

Left out: a "why Huo was slow" recorder (R9), until the sheet shows Huo itself
is the slow part.

### Alternatives considered (GN-151)

- **Retry re-sends the post**: one tap fewer, but a post that did arrive would
  run twice (a task started twice, a merge sent twice). Stopping and handing
  the button back leaves that choice to the owner.
- **Wrap the indicator in the button**: simpler markup, but a live region
  inside a button may go unannounced (see GN-82 below).
- **A fixed slower pace on phones**: simple, but slow on a good Wi-Fi link and
  still too fast on a bad one; measuring the answers adapts both ways.

### Alternatives considered (GN-82)

- **A dedicated heartbeat WebSocket or SSE stream on every tab**: instant drop
  detection, but holds an open connection per tab and duplicates streams pages
  already open. Observing existing fetches/streams plus `/healthz` on wake and
  idle uses zero extra connections.
- **Putting `role="status"` on the retry `<button>`**: screen readers treat
  button children as presentational and may miss live updates; keeping
  `role="status"` on `.conn-indicator` beside `<button data-conn-retry>` keeps
  both live announcements and keyboard focus intact.

## Forms that stay (TL-01, 2026-12-20)

Before, a tap on Retry, Cancel or Merge now that met a 409, a 503 or "Invalid form
token" replaced the screen with FastAPI's `{"detail": "..."}`. Now two layers keep
the person in the app:

1. **The server** (`baton/error_pages.py`). An `HTTPException` (or an incomplete
   form) answered to a request that *wants HTML* renders `error.html`: the message
   in the `notice` macro, "Error 403", Back and Reload, with the same status code.
   "Wants HTML" means the Accept header names `text/html`, which a browser's own
   navigation and form posts send. `/api/`, `fetch` (Accept `*/*`), tests and
   anything with `X-Huo-Async: 1` keep the JSON. After a failed POST, Reload is a
   fresh GET of the page the form was on (the Referer, same site only), never the
   POST again. `error.html` stands alone like `login.html`: the error can reach
   someone not signed in, so it never shows the form token or the sidebar.
2. **The browser** (`static/forms.js`, on every page). A POST form marked
   `data-async` is sent with `fetch`:
   - refused: the page stays, a red toast gives the server's words, with Reload;
     the buttons come back (two-step forms disarm on `baton:async-done`);
   - no answer: a red toast says it may still have happened; never resent;
   - the answer is another page (Retry lands on the new task): it goes there and
     the toast follows across the load (`sessionStorage`, 30 s at most);
   - the answer is this page: a hidden `[data-async-result="ok|warn|bad"]` says
     what happened (Merge now's `?merge=changed` is a failure toast); on success
     BatonLive refreshes the live parts, or the page reloads when it has none.

Marked so far: Merge now, Retry (task page and the quota-hold notice), Resume now,
and both Cancel forms on the task page. "Later" posts nothing (it is per device,
`needs-you.js`), so it already never left the page. Without scripts every form
posts as before and lands on `error.html` when refused.

Alternatives: swapping the task page's content from the fetched answer (it would
break `task-live.js`'s stream and listeners; a reload is simpler); answering every
error as HTML (scripts and tests read `detail`); rendering `error.html` inside
`base.html` (it would show the form token to a visitor who is not signed in).

## New version, Reload (TL-03, 2026-12-20)

After a self-update an open page kept running the old JavaScript against the new
server, and a late script (`chat-review.js`) could fail to load with no reason given.
Now the page and the server compare builds:

- **The build id** is `<commit7>-<css_v>`: the commit the process started on (`dev`
  outside a git checkout) and the hash of the static files that already busts caches.
  `web.build_id()` makes it once per process.
- **Both sides carry it.** The ASGI middleware that adds `X-Huo: 1` adds
  `X-Huo-Build` to every answer (pages, `/api/`, `/healthz`, static files), and
  `base.html` puts the same id in `<meta name="huo-build">`.
- **`live.js` compares them** on every same-origin `fetch`, every live refresh and
  every `/healthz` probe. On a difference the stale pill (`.stale-code`, the one
  "Restart to update" uses) becomes "New version · Reload"; a tap reloads, and
  `drafts.js` keeps typed text across it. It **never reloads by itself**.
- **Reload once.** `BatonLive.build.reloadOnce()` reloads at most once per server
  build (`sessionStorage["huo-reloaded-build"]`) and not at all while any field has
  unsent text or `BatonLive.hold` is active; it then just shows the pill. Without
  `sessionStorage` it never reloads (no guard, no loop).
- **`review-loader.js`**: when the import fails it asks `/healthz` which build runs;
  another build means reload once or a "Reload to update" toast, otherwise the old
  "Could not open" message.
- **The round button says it first** (HX-95): `live.js` sends `huo:build` before it shows the pill. Where the
  button is, it takes the event (`preventDefault`) and offers Reload in [its card](self-update.md).

Alternatives: reloading on every mismatch (it would lose text and could loop while a
proxy mixes old and new answers); a version endpoint polled on a timer (one more
request; every answer already passes through the wrapper); only the commit (a
static-file change without a commit, in development, would go unnoticed). The cost:
one short header on every answer.

## One stream helper (TL-07, 2026-12-20)

Six scripts opened their own `EventSource`, each with its own reconnect rules. The
chat and task streams kept alive with SSE comments (`: keepalive`), which a page
cannot see, so a socket a sleeping phone had killed still said "open" and the chat
showed nothing new. And `chat_notify.watched()` counts an open chat stream as
"watching", so a hidden page could silence the Telegram line for a finished turn.

- **`static/stream.js`, `BatonStream(url, opts)`**, loaded by `base.html` right after
  `live.js` (which wraps `EventSource` for the connection dot, so every stream still
  shows there). Every page stream goes through it: `agents-chat.js` (the conversation
  and the side question), `task-live.js`, `orchestration.js`, `task-map.js`,
  `townhall.js` and `workspace-events.js`; a test fails on a new bare `new EventSource`.
- **Cursor.** It keeps the last event id; on a reopen `resumeParam` puts the cursor in
  the address (`?after=3`). `cursor()` lets a page give its own (the chat sends the
  next seq, `after`, not the last id). `url` may be a function (`?hidden=1`).
- **The end of a stream can be old.** The chat's stream ends with `idle` when no turn runs. Asked to
  listen with one still open, the page looks once more after that end: it may belong to
  the turn before, or to the page opening, while his next message already began one.
- **Back-off.** A dropped connection the browser retries by itself is left to it;
  a refused one (`CLOSED`) is retried after 1 s, 2 s, 4 s … `maxDelay` (30 s), reset
  by an open. `closeOnError` makes every retry the helper's and `beforeReopen(go)`
  runs first: Town Hall asks whether the session ended while it was away.
- **Silence watchdog.** The servers send `event: ping` (`baton/sse.py`, with a data
  line, or the browser never dispatches it) every 15 s (Town Hall every 10 s; the
  workspace stream's `pulse` every 12 s does the same job). No frame for 40 s: close
  and reopen. Back to a visible page, or `online`, after 20 s of silence: reopen at
  once. One timer per stream, moved to the end of the silence when it fires.
- **Only a visible page watches.** `hiddenClose: true` (the chat) closes the stream
  of a page hidden for 20 s, so `chat.viewers` drops to 0 and a turn that ends meanwhile
  sends its Telegram line; visible again, it reopens from `after`. `pagehide` lets every
  stream go and `pageshow` from the back-forward cache brings it back.
- **`task-live.js`** passes `reopenOnVisibility`: every visibility change reopens, so
  the server polls ten times slower (`?hidden=1`) while nobody looks, as before.
- **`workspace-events.js`** keeps its lock and its one-tab-owns-the-stream design;
  a refused stream is now retried with back-off by the tab that holds the lock instead
  of letting the lock go for 30 s.

Alternatives: a WebSocket with its own heartbeat, as T3 Code does (a second protocol
and server for what SSE already does); keeping comment keep-alives and only reopening on
`visibilitychange` (the dead socket stays "open" on a screen left on); a `setInterval`
per stream (wakes a phone every few seconds for nothing). The cost: one small frame
every 15 s per open stream.

Tests: `tests/test_tl07_stream.py` (the helper with a fake clock in Node; the real chat
stream in Chromium: silent 45 s reopens with `after=3`, hidden 20 s leaves
`chat.viewers` at 0; the routes send `event: ping`).

## The queue on `/tasks`

`task-queue.js` used to bind its rows once and reload the page after every
change. Now:

- it is loaded outside `#tasks-live`, on every visit to `/tasks`, so it can
  bind a queue that appears in a later update;
- `setup()` binds the rows; on `baton:live` it runs again, and an
  `AbortController` removes the window listeners of the previous run;
- after a move, priority change or cancel it calls `BatonLive.refresh()`, which
  fetches at once, ignores the holds and swaps even if nothing changed; it
  reloads the page only if that fails.

## Without scripts

The pages keep their old reload inside `<noscript>`, so a browser without
scripts still sees fresh data. The status line stays hidden.

## Alternatives considered

- **Swap the whole `<main>`**: simpler, but it would remove the queue's
  listeners and any form outside the list.
- **A JSON endpoint and client-side templates**: less data per poll, but the
  markup would live twice (Jinja and JavaScript) and drift.
- **Server-sent events**: instant, but a stream per open tab, and the task
  list changes rarely enough that polling every 10–60 s is fine. Chat and the
  task map already use streams where seconds matter.
- **htmx or a similar library**: does this out of the box, but adds a
  dependency for about 250 lines of plain JavaScript.

Other pages still reload every 300 s from `base.html`; they can opt in by
marking a part `data-live` and overriding the `refresh` block with
`<noscript>{{ super() }}</noscript>`.

## Tests

- `tests/test_live_updates.py`: the pages mark their live parts, keep the
  reload only in `<noscript>`, the projects page never polls `?refresh=1`, and
  every page renders the bilingual sidebar and mobile connection indicators
  with `role="status"`.
- `tests/test_live_updates_browser.py` (opt-in, `BATON_VISUAL_SMOKE=1`, with
  Playwright's fake clock): typed text and selected rows survive an update, the
  list then updates without a reload, the queue still works on the new rows, a
  failed update says so and Retry recovers; the project inbox shows a new
  failed task in place; dropping the real uvicorn server turns the indicator
  amber then red with `"Last data …"` on both 1280 px desktop and 360 px phone
  and `visibilitychange` recovers when Huo comes back; non-`data-live` pages
  track `EventSource` errors and `/healthz` probes.
- `tests/test_gn151_slow_link.py`: every page has the sheet, the button over
  the dot and `pending.js` in both languages; the grace, the pace and the
  never-resend-a-post rules are in the scripts; opt-in browser checks that the
  dot stays green through the grace then turns amber, that the sheet reports
  the device, `/healthz` and the pace, and that a post disables its button,
  holds back a second submit and says "Still waiting for Huo…".
