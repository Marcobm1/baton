# HF-36 | Settings and access

[Client #33](https://github.com/Marcobm1/huo-client/pull/33) builds on
[Learn and Readings](learning.md). The [pilot workflow](../../.github/workflows/hf04.yml)
and [release verifier](../../tests/hf22_package.py) pin the same revision.
Window and shortcut choices affect the pilot on this device. The device list
is a simulation. The live app, desktop installer, updater and remote access
configuration stay unchanged.

## Try it

1. Open Settings from the Huo menu, command palette or Alt+S. Search
   for `contrast` in Spanish or `movil` in the Spanish device demo.
   Use Up and Down to move through results, Enter to reach the setting
   and Escape to clear the search. Searching never initiates an account
   check or changes a preference.
2. With focus on a section, use Up, Down, Home or End to move focus.
   Activate the section to open it. Use F6 to move between workspace
   areas. Try `#settings/window`, `#settings/shortcuts` and
   `#settings/access`. Existing links to keybindings still work.
3. In Window, change row density and check the same choice in the Huo
   menu. On desktop, hide the sidebar or disable conversation previews
   on hover. Mobile hides both desktop controls and their search results.
   Reduced motion respects the system preference.
4. In Shortcuts, change Projects from Alt+P to Alt+M. Use the keyboard
   or the touch picker. Check the command palette and reload. Try a key
   already assigned to another action, then restore defaults. Only
   supported navigation actions and combinations are eligible. Text
   editing, input methods, model digits and F6 keep their existing roles.
   A storage failure leaves a visible warning.
5. In Devices, start a read-only request. Check the scope before approving.
   Cancel it or advance the sample clock by five minutes to expire it.
   Approve a new one and check its role. Revoke it, first cancelling
   with Escape and then confirming. The current device cannot be revoked.
   Full access requires an explicit choice. Up to eight sample devices
   can be connected.

## Implementation and boundaries

The fork verifies the pinned upstream navigation, search and sidebar
sources before adapting the ranking and key handlers to Huo's catalogue.
The index contains only available controls. English and the active locale
share one ranking, with case and accents folded. Section groups, switches,
radio choices, buttons and key labels use the shared components. On narrow
panes the navigation moves above the controls.

The portable file keeps invented devices in memory until reload. In the
authenticated loopback [rehearsal](../../tests/hf22_server.py), explicitly
enable `access=True` to share sample state across tabs. Without this grant
the device section is absent. Neither path emits a pairing secret, creates
a guest link, opens a port for remote access or changes a real session.

The [fixture](../../tests/hf36_fixture.py) requires a current package and
server, an authenticated full-access session, exact origin and a checked
POST token even to read. It validates bounded JSON and the exact fields
for each action. A revision check under a lock prevents two tabs from
consuming one request or replaying a stale revocation. Tabs signal that a
new read is needed. A rejected write is never silently resubmitted.
The client checks device identities and roles across revisions. Lost
access removes the list and actions.

## Verification

- Built the client, verified source hashes and notices, and ran 365 Node tests.
- Passed 18 [contract tests](../../tests/test_hf36_contract.py) and
  11 [browser cases](../../tests/hf36_browser.py) covering keyboard and touch,
  deep links, permissions, two tabs, expiry, lost access and stale writes.
- Inspected both themes at 390 and 1440 px and large type with forced colors
  at 320, 820 and 1920 px. The local gallery contains eight HF-35 captures
  and 70 HF-36 captures. It compares pilot revisions. Matching the entire
  upstream interface remains unverified.
- Verified that a shortcut update reaches another tab, bad stored data
  falls back to defaults and blocked storage keeps changes in memory.
- The general suite passed 4,974 tests with 703 skipped. Ruff and the
  project status check passed. The pilot run exercised 704 cases. The
  Spanish HF-09 test initially matched both the command launcher and
  its shortcut editor. With an exact accessible name, all 28 HF-09 and
  HF-36 browser cases passed together.

HF-37 covers usage, models and ranking. Keep real device enrolment and
production rollout separate from this exercise.
