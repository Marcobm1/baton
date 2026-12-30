# HF-35 | Learn and Readings

[Client #32](https://github.com/Marcobm1/huo-client/pull/32) builds on
[HF-34](schedules.md). The [pilot workflow](../../.github/workflows/hf04.yml)
and [package verifier](../../tests/hf22_package.py) pin the same fork
revision. The sample and the signed-in rehearsal use invented content.
The [existing course](../learning.md), real helper, reading log, runner
and updater are unchanged. Project links remain deferred.

## Try it

1. Open **Learn** from the Huo menu or command palette. Home has two
   subjects, four lessons, one question due and two sample readings.
   The portable file starts over on reload. In the signed-in rehearsal
   with `learning=True`, tabs share progress until the rehearsal ends.
2. Start the list lesson. Expand index 1 to see 3 kg. Use the left and
   right arrows to move between lessons. Editing a note or moving through
   the radio choices keeps the arrows inside that control. Focus mode
   hides the local navigation and tools. Escape restores them.
3. Save a note with Ctrl+Enter or Cmd+Enter. Search for part of it in
   Library. Search ignores case and accents and also covers readings.
   Use the lesson helper to reveal a prepared hint or example.
4. Mark the lesson as read. Home should show one read and zero
   demonstrated. Answer 8 to put this question after the mean question
   in Review. Answer 6 for the mean and 3 for the index. Finish review.
   Two lessons are now demonstrated and only one has been marked read.
   A later mistake returns to Review without erasing a previous pass.
5. Under Python, enter `return items + [item]` in the exercise.
   The simulated check accepts spaces around punctuation and requires
   the separator after `return`. It compares one example statement.
   The body stays out of the progress response. No interpreter, container
   or model starts.
6. In Readings, add sample text. Mark it read, move it back to unread
   and save a note. Paste markup to check literal rendering. The form
   takes text only and never follows links. The log holds 20 entries
   including both seeds. Titles allow 100 characters, bodies 2,000 and
   notes 800. The two example readings link back to related lessons.

## Design and isolation

The reader uses a 46 rem maximum line area, the workspace focus order,
a details column and the upstream step marks, radio group, text area
and buttons. Narrow panes stack the tools below the article and move
the five navigation actions to the bottom. The existing sidebar stays
available. Controls use the shared theme tokens and bilingual catalogue.

The interactive index example uses a fixed local document with an empty
sandbox, a restrictive content policy, no referrer and no scripts or
message bridge. It receives numbers and a translated label only. Pasted
content and notes render as text in the parent document.

The [fixture](../../tests/hf35_fixture.py) exists only on the opt-in
[rehearsal server](../../tests/hf22_server.py). A session, the current
package and server identifiers, the expected origin and the POST token
are required even for a read. The fixture accepts exact message shapes
and limits request size. A lock protects the revision check and mutation.
An invalidation from another tab prompts a fresh read without broadcasting
note contents. Two edits based on the same note require choosing which
version to keep. A rejected write leaves the draft in place. Retry reads
the latest state and the user decides whether to submit again.

## Verification

- Built the fork, checked upstream source hashes and notices, and ran
  348 Node tests, including malformed responses and route boundaries.
- All 675 pilot cases passed in the final run. The general suite passed
  4,952 tests with 703 skipped. Ruff and the status check passed.
- Ran 17 [contract cases](../../tests/test_hf35_contract.py) and nine
  [browser cases](../../tests/hf35_browser.py). These include the
  sandbox, separate progress counts, review ordering, helper, plain
  text, concurrent tabs, access loss and stale writes.
- Inspected light and dark screenshots at 390 and 1440 px, plus large
  text with forced colors at 320, 820 and 1920 px. The local gallery
  pairs four classic lesson captures with 56 pilot captures. The two
  versions use different example lessons. The comparison covers layout
  and controls. Visual parity still needs owner review.
- Checked a signed-in rehearsal with learning disabled. The menu item
  stays disabled and a direct lesson URL makes no learning request.
- A live course, model-backed help, real Python execution and persistent
  reading data still require a separate integration and review. Keep
  production on the existing client. HF-36 covers settings and access.
