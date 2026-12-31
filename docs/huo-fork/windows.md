# HF-39 | Windows shell rehearsal

The signed-in pilot can now run inside Huo's existing Windows window.
The regular web app, installed desktop app, startup address and update
channels stay unchanged. The portable HTML has no desktop connection.
A production switch still needs the release and rollback checks in the
[fork plan](../huo-fork.md).

## From the chat

1. Press F10 or choose the three dots in the title bar. Escape returns
   focus to the button. In a narrow window the same menu also offers
   classic chat. A dialog or an open menu keeps its keyboard controls.
2. Open the saved conversation in another window. Only its sample ID
   travels in the address. A draft or attachment stays with its editor.
   With no supported conversation selected, the action is disabled.
3. Choose Windows options to manage the server address, tray and notices.
   Choose Window settings for the installed version and update status.
   The page can ask for a check. Download and installation stay in the
   existing native controls. The app updater and Baton's server updater
   are independent.

## Boundaries

The server is the [HF-22 rehearsal](integration.md) with `desktop=True`,
a temporary profile and the pinned build. It adds a marker to the
signed-in page for a full session and permits the existing authenticated
notice feed. No new write endpoint, provider, session store or production
route is involved. Rollback removes the marker and feed, and the next
pilot request returns to classic chat.

The client requires a top-level loopback page, the session markers,
the desktop marker and a valid Windows reply to `hello`. It reuses the
fork's window-controls overlay, chat header, menu and settings components.
Caption colors come from the selected palette. The requested height is
the layout token in CSS pixels. Echoing the measured rectangle back to
Windows could compound rounding errors at fractional zoom.

The [existing bridge](../apps.md) still checks each sender. Pop-outs
accept only the current origin and the three sample conversations.
They have no opener or referrer. Before HX-105 the preload exposed the
bridge only in the main window. The previous and current shells share
the same update fields. A reply without update fields also works and
leaves update management to Windows options. The page never renders
native error details.

The shell receives a classic chat link for foreground notice matching
and an empty link when leaving a chat, hiding the page or retiring the
preview. Focus is checked by the shell itself. The pilot never writes a
badge count or starts a parallel notification feed.

## Checks

- The client build, portable sample and Node tests cover invalid replies,
  supported update states, failed ports and allowed destinations.
- `tests/test_hf39_contract.py` checks the session grant, feed, host,
  logout, rollback and blocked writes. `tests/hf39_browser.py` simulates
  the preload at 390 and 1440 pixels in light and dark. It checks F10,
  Escape, quick switch, draft retention and the older main-only bridge.
- In GitHub Actions the Linux job builds the client at the pinned commit.
  The Windows job takes the package and a separate manifest digest.
  `tests/hf39_server.py` verifies it and starts an isolated loopback site.
  `tests/hf39_electron.mjs` uses the real shell from source on a hosted
  Windows runner. It checks the incoming address, caption bounds and zoom,
  edit menu, notice filtering, options, pop-outs, external link handoff,
  tray restore and return to classic chat. The system browser is stubbed.
  The runner keeps screenshots in the `huo-windows-pilot` artifact.
  No installer is built or released by this job.

The browser gallery uses simulated shell messages. Native behavior needs
a green Windows job. A packaged installation, real update delivery and
final visual acceptance remain separate.
