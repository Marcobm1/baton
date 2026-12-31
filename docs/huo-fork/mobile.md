# HF-40 | Android and installed web app rehearsal

The [client change](https://github.com/Marcobm1/huo-client/pull/37) builds
on the Windows pilot. Its Android controls, share target and delivery
simulation require an authenticated mobile rehearsal on a disposable
loopback origin. The production site, installed apps, update channels
and portable HTML keep their previous behavior.

## From the chat

1. Open a conversation on a phone or tablet. The shared chat lane follows
   the available pane. The app uses the smaller of the layout and visual
   heights, applies any remaining safe insets once and leaves pinch zoom
   alone. The caret scrolls inside the editor.
2. Open the header menu, sidebar, details sheet or quick switch. Back
   dismisses the covering control. Selecting a destination consumes that
   history step. Opening classic chat with an unfinished draft preserves
   the pilot tab.
3. Open Window settings. An Android shell can show its version, options
   and update status. A previous shell can still open options. The web
   version shows whether the installed worker controls this document.
4. Share a small text file with a message. The existing worker holds a
   single share for review in a new draft. The user must accept it.
   Accepting a share does not send a turn.
5. In a sample conversation, try sending while disconnected. Keep the
   draft or edit it to cancel the retry. Reconnect with the same draft
   in the foreground to simulate one delivery.

## Ownership and limits

- The HF-22 fixture uses `mobile=True` and can enable HF-36's simulated
  Access settings alongside it. The original pairing page, one-use code,
  login checks, manifest, native feed and [worker](../offline-and-share.md)
  run against a temporary profile. The normal rehearsal denies the mobile
  endpoint. Only a full session gets the mobile grant. The test server
  rejects direct share uploads. Its mobile form policy allows the existing
  same-origin `/share` target for the worker.
- The [Android app](../apps.md) owns pairing, system notifications, files,
  options and installation. The page can report appearance and the visible
  sample chat, open options and request an update check. It cannot download
  or install a release. The web path accepts a foreground notice only from
  its controlling worker and recognizes exact sample chat destinations.
  A title is text. It cannot supply an action or an arbitrary URL.
- The mobile fixture redirects known chat links and the share landing.
  Classic chat uses an explicit return flag. Rollback restores the original
  route. Other real project links and shortcuts remain outside this
  fixture. The existing worker serves the offline recovery page without
  caching chat content. No real push subscription is created.
- Delivery posts a sample chat identifier and a random receipt ID. Prompt
  text, quotes and files stay on the client. The fixture checks the origin,
  CSRF token, session, permissions, server build and client digest. It
  acknowledges duplicates once per device and ID in a bounded in-memory
  ledger. A changed build or session stops retries and leaves the draft.
- Only a text draft already opted into local saving can recover a pending
  receipt across a reload. The tab stores the ID, timestamps and an opaque scope
  for up to one hour of retry eligibility. It checks the saved revision,
  device session and active receipt ledger before reuse. After a scope
  change [HF-42](release.md) retains the text and drops the stale retry.
  Unsent attachments and quotes stay in memory. An offline cold start offers
  recovery. Work on a new chat needs a connection.

## Evidence

Run the pinned pilot job with its normal package and digest.
`tests/test_hf40_contract.py` covers the temporary routes, pairing, replay,
access boundaries and rollback. `tests/hf40_browser.py` uses Chromium
with the real web worker, synthetic native replies, simulated keyboard
and insets. It exercises 320, 390, 820 and 1440 px, both themes, Back,
a multipart share, preview recovery, notices, classic chat and reconnection.
The job captures the visible mobile controls under `HF04_OUTPUT`.
The gallery compares HF-39 and HF-40 with sample data. The keyboard
pictures show the part of the window above the keyboard.

## Physical Android acceptance

HF-45 belongs to Marco once an approved opt-in build is available. The
loopback rehearsal is local to the test process. Keep the current app and
network settings as they are until then.

- Pair once, launch from a chat link, open a panel and press Back twice.
  Confirm the draft and the expected navigation destination.
- Rotate with the keyboard open. Check system bars, a long draft, the
  caret, attachment strip, last message and send button with large text.
- Share from another app with Huo open and closed. Confirm exactly one
  review, including the native handoff through the share redirect.
- Disconnect, keep one draft, reconnect another and resume after sleep.
  Confirm one delivery and no duplicate notice for the open conversation.
- Compare Android and the installed web app. Check foreground and
  background notices, classic fallback and the offline recovery page.
  Record device, OS, WebView version and findings without credentials.
