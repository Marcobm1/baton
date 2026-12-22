# "Can't reach Huo" page and what other apps share (GN-118, HX-85)

Two small things for the installed app on the phone. Idea from the
[Orca and T3 Code review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121); neither tool has a PWA
service worker, so this one is Huo's own.

## The offline page

Before, when the phone could not reach Huo (Tailscale off, the PC asleep) Chrome showed its own dinosaur
page. Now the app shows "Can't reach Huo", says what to check, has a **Try again** button, and checks
`/healthz` every 8 s while visible and on `online`/`visibilitychange`; when Huo answers it reloads.

How it works:

- `/sw.js` (`routes/api.py`, text in `baton/pwa.py`) is a service worker. It has to be served from the root:
  a worker only controls pages below its own path. It is public, like the manifest, because the browser
  fetches it to check for updates and it holds no secret (only the localised page text).
- `static/sw-register.js` registers it from `base.html` and `login.html`. Browsers allow it on https or
  `localhost` only; Tailscale Serve gives https, plain `http://<tailscale-ip>:8787` does not register (nothing
  breaks, there is just no offline page).
- The worker answers **navigations** (`request.mode === "navigate"`, GET) only: it asks the network, and if
  that throws, or answers 502/503/504 **without** the `X-Huo` header, it returns the offline page. A gateway
  error from a proxy in front of Huo counts as "can't reach"; Huo's own 502/503 pages carry `X-Huo: 1`
  (middleware `mark_huo` in `web.py`) and are shown as they are. Everything else (API calls, event streams,
  files, form posts) is never touched, but for what another app shares (below).
- **It never stores anything.** The offline page is a string inside the worker, built by `pwa.offline_document`
  from the translations and the title (HTML-escaped). There is no Cache API use at all, and on activation it
  deletes any cache that might exist. A cached copy of a task or a chat would be a stale and private copy
  sitting on the phone; the alternative (an app-shell cache that opens offline) was left out for that reason.

## What other apps share (HX-85)

The installed app is in the share sheet of Android, and in Windows' and ChromeOS's with Chrome or Edge, for words, addresses,
pictures and files. What is shared opens a new conversation with all of it in the message, in the project he chooses there as
always, and a line: "Shared from another app. Read it before you send it." From that line it can go to **another
conversation**, which he picks in the list itself, with its search; or be **a task**, when it is only words. iOS has no such thing for a web app.

- The manifest's `share_target` is a **POST** of a form with files. The browser sends it by itself, without Huo's token, so it
  never gets to Huo: the service worker (`baton/pwa.py`) takes it, keeps it **in memory**, and sends the page to
  `/chat?shared=1`, which asks for it (`static/chat-shared.js`) and gets it once. From there each file goes as anything he
  attaches: with the token, the composer's limits and their messages. Nothing is written on the phone, not even in the browser's cache.
- The worker lives a few minutes for it, enough to sign in or for the PC to wake up. If it is gone, or there was no worker, the
  page says to share it again. `POST /share` on the server reads nothing and says the same.
- It is **untrusted**: another app, or a page that sends that form, decides what is in it. It only fills the box. The words pass
  through `POST /api/shared-words`, which takes out the characters nobody sees (`prompt_links`) and says how many there were.
- To another conversation: the message is kept as "for later" (`chat_stash.py`) and the other page takes it (`#take=<id>`); what
  he was writing there stays above. Escape leaves it where it was.
- `/share?title=…&text=…&url=…` (GET) is New task filled in, "As a task", and what an app installed before this still opens:
  Chrome takes some days to read a new manifest. `pwa.shared_draft` makes the title (80 characters of the first line
  without one) and the details, with the form's limits. Signing in on the way keeps the address.

A message that a link brings (`/chat?prompt=…`) starts a conversation too: it went into the last one that was open, and without
an agent in the address it was lost on the way to the last agent he had used.

## Check

- `tests/test_gn118_offline_share.py`: the draft rules, the manifest, `/share` (prefilled, escaped, login
  round trip, nothing created), the worker (public, no storage calls, only navigations, localised and escaped
  page), `X-Huo`, registration, the strings.
- `tests/test_hx85_share.py`: the manifest, the server's side, and in real Chromium a form with files that the worker takes, to
  a new conversation, to another one and to a task.
- `tests/test_offline_browser.py` (opt-in, `BATON_VISUAL_SMOKE=1`): real Chromium installs the worker, Huo
  stops, opening a page shows the offline page (fits 390 px, `caches.keys()` is empty), and when Huo returns
  on the same port the page reloads by itself.
- By hand on the phone: install Huo from Chrome, turn Tailscale off and open the app; then share a web page to
  Huo.
