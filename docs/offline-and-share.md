# "Can't reach Huo" page and the Android share target (GN-118, 2026-12-04)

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
  files, form posts) is never touched.
- **It never stores anything.** The offline page is a string inside the worker, built by `pwa.offline_document`
  from the translations and the title (HTML-escaped). There is no Cache API use at all, and on activation it
  deletes any cache that might exist. A cached copy of a task or a chat would be a stale and private copy
  sitting on the phone; the alternative (an app-shell cache that opens offline) was left out for that reason.

## The Android share target

The manifest has a `share_target`: `GET /share` with `title`, `text` and `url`. Once the app is installed,
Chrome on Android lists it in the share sheet. Share a page, a message or some selected text and New task
opens with the form filled in and a line "Shared from another app. Read it before sending".

- `pwa.shared_draft` makes the draft: the shared title becomes the task name; the text and the address
  (added when Android did not already put it in the text) become the details. With no title, the first line of
  the text names the task (80 characters). Control characters are dropped, the title is cut at 200 and the
  details at 5000, the form's own limits.
- It is a **GET** because a share target cannot send Huo's form token. That is safe because `/share` only
  fills a form: nothing is created until the owner presses send, which needs the token as always. The form
  is rendered by `/share` itself instead of redirecting, so a long shared text does not have to fit in a
  second address.
- Shared text comes from other apps and pages, so it is **untrusted**. It is escaped in the page and it
  reaches an agent only after the owner has read it and sent it.
- Signed out: the login redirect keeps the address (`/login?next=/share?...`), so the share survives it.
- Desktop browsers ignore `share_target`; use New task as usual. iOS does not support it.

The drafts of [GN-107](drafts.md) leave a form the server filled in alone, so a share is never replaced by
an old saved draft.

## Check

- `tests/test_gn118_offline_share.py`: the draft rules, the manifest, `/share` (prefilled, escaped, login
  round trip, nothing created), the worker (public, no storage calls, only navigations, localised and escaped
  page), `X-Huo`, registration, the strings.
- `tests/test_offline_browser.py` (opt-in, `BATON_VISUAL_SMOKE=1`): real Chromium installs the worker, Huo
  stops, opening a page shows the offline page (fits 390 px, `caches.keys()` is empty), and when Huo returns
  on the same port the page reloads by itself.
- By hand on the phone: install Huo from Chrome, turn Tailscale off and open the app; then share a web page to
  Huo.
