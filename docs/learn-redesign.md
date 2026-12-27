# Paper and Night: the look of Learn, then of all Huo

Decided by Marco on 2026-12-13, after seeing the mockups: Learn must feel like a
place to study for hours, not like one more page of Huo. He approved the structure
of the four screens and two modes of one system, **Paper** (day) and **Night**. He
then asked for the same style on the rest of Huo, which replaces the near-black
theme of 2026-11-26. His earlier rules stay: no emoji, no uppercase monospace
labels, no help text for the obvious, phone first.

The mockups live in Marco's design canvas "Aprender en Huo: rediseño" (four
artboards per mode: `PapelInicio`, `PapelAsignatura`, `PapelLectura`,
`PapelEscritorio`, and the same in `Noche`). They are not in this repository, so
"Screen anatomy" below gives their measures. Night is the same layout with the
other column of the token table.

On 2026-12-13 Marco also decided DS-01: the Graphite restyle (#344) is dropped in
favour of Paper and Night.

## Tokens

One set of CSS custom properties, two values each. On 2026-12-27 the
[workspace pass](huo-workspace.md#desktop-reference) updated the neutral colours in
Night while preserving the reading layout and accent. Keep every text and background
pair at a contrast ratio of 4.5:1 or higher.

| Role | Paper | Night |
|---|---|---|
| ground (page) | `#FBF8F1` | `#000000` |
| bar (top and bottom bars) | `#F3EEE3` | `#000000` |
| surface (cards) | `#FFFDF8` | `#111111` |
| surface-strong (current card) | `#F4EDE0` | `#1C1C1C` |
| surface-off (not available yet) | `#F6F2E9` | `#0A0A0A` |
| code-inline | `#EFE8DA` | `#212121` |
| code-block | `#F1EBDD` | `#0C0C0C` |
| line | `#E4DCCB` | `#202020` |
| line-strong | `#E0D8C7` | `#2B2B2B` |
| track (empty progress) | `#E6DFCF` | `#303030` |
| outline (secondary buttons) | `#B9AF9C` | `#535353` |
| text | `#1C1B19` | `#E8E8E8` |
| text-reading | `#23221F` | `#E1E1E1` |
| text-secondary | `#57534C` | `#ACACAC` |
| text-muted | `#6B665D` | `#9C9C9C` |
| accent (fills, links, active) | `#A9502F` | `#E08A66` |
| on-accent | `#FFFFFF` | `#2A120A` |
| accent-text (on tints) | `#8F4226` | `#F0A887` |
| accent-tint (key idea) | `#F6E4DA` | `#33211A` |
| accent-tint-strong | `#F3D9CC` | `#46291E` |
| seen (second ring) | `#E3B29E` | `#6B4334` |
| review (amber text) | `#8A5A00` | `#E8B45A` |
| review-tint | `#FBF0D6` | `#262010` |
| review-line | `#E7CF99` | `#4A3C1C` |

Never tell two states apart by hue alone: they also differ in lightness or shape.

## Type

- **Lora** for reading and headings, **Inter** for the interface
  (Poppins until HX-30), **IBM Plex
  Mono** for code. All three are under the SIL Open Font License: ship the woff2
  files in `baton/static/fonts/` with their licence texts. No font CDN, as for
  everything else in Learn.
- Reading text: 18px and line height 1.7 on a phone, 20px and 1.7 on a wide
  screen, in a column no wider than 700px (about 68 characters). Interface text
  14 to 16px. Small labels are sentence case, never uppercase monospace.
- The "Aa" control sets the mode (Auto, Paper, Night) and the reading size (three
  steps). Auto follows `prefers-color-scheme`. The choice is his alone: keep it in
  the browser, and set it before first paint so the page does not flash.

## Learn: its own place

- Its own header ("Aprender") and its own navigation: Inicio, Asignaturas,
  Repaso, Biblioteca. Huo's navigation is not shown inside Learn; one link goes
  back to Huo. On a phone the four sections are a bottom bar (five since LE-26, with Lecturas).
- **Home** (`PapelInicio`): "continue where you left off" with the topic's four
  phases as a bar, today's review, study time this week, and every subject as a
  card with its ring.
- **Subject** (`PapelAsignatura`): the ring, the goal, what counts, and the path
  of topics with the four phases of the current one. Topics with no content are
  listed, dashed.
- **Reading on a phone** (`PapelLectura`): a slim bar with where he is, a thin
  line for how much of the part is read, the text, and a stop at the end that asks
  whether he can explain it without looking before it lets him go on. A glossary
  term opens a sheet from the bottom.
- **Reading on a PC** (`PapelEscritorio`): three columns. The topic outline, the
  text, and beside it the terms of the part, its resources, his notes and "ask
  about this part". Below about 900px the side columns go under the text.
- **Focus mode**: only the text and the thin progress line.

## Progress: seen and demonstrated

Two numbers, one ring. **Seen** is what he has read. **Demonstrated** is what he
has produced, and it is the big number: check questions answered right, the
reading check corrected, the exercise corrected, the topic quiz at 80% or more.
Same idea as Khan Academy's mastery percentage, which counts only skills at
Proficient or Mastered. It matches his rule that recognising without producing is
a miss.

- A topic is 100 points: theory 40 (share of its check questions right), reading
  check 20, exercises 20, quiz 20. A phase the topic does not have gives its
  points to the others in proportion.
- A subject is the mean of its topics, **counting planned topics as 0**, so the
  number is honest about the whole subject. Show "N of M topics have content"
  beside it. (Open for Marco: he may prefer the percentage over existing topics
  only. Keep the rule in one function.)
- Seen: parts marked as read at their stop, over all parts, same rule for planned
  topics.

## Also approved

- Quick search with Ctrl+K (and a search button on a phone) over topics, parts,
  glossary terms and readings.
- Short notices for "saved" and "added to review".
- Motion only where state changes (an answer, the ring filling), short, and off
  under `prefers-reduced-motion`.
- Remember the position inside a part, not only which part.
- Notes per part, his alone, stored with his progress.

Marco's list of UI repositories is for ideas only. They are React libraries and
Baton has no build step: take the patterns (bottom sheet, command palette, short
notices), not the code, and add no dependency.

## The rest of Huo

The same tokens and fonts, page by page, keeping each page's layout (DS-02).
`docs/design.md` is updated by that task, not before. #345 (chat, Home, Inbox,
task board) is a separate change and is not decided here: if it merges first,
DS-02 themes what it adds.

Built on 2026-12-13 (DS-02): every page has the `paper-night` class, colours live
only in `static/paper-night.css`, and Huo's states, type and corners are described
in [design.md](design.md#paper-and-night-on-every-page-ds-02-2026-12-13). Whichever of
DS-02 and #345 merges second takes the other in: #345 uses these tokens for what it adds.

## Screen anatomy

Measures from the mockups, in CSS px. Phone artboards are 390 wide.

**Shared.** Page padding 20 (reading: 22). Cards: radius 16 (the "continue" card
18), padding 16 to 20, 1px line border, no shadow. Gaps: 22 between blocks, 12
between cards, 6 to 8 inside a card. Primary button: accent fill, on-accent text,
16px semibold, 14 padding, radius 12, full width on a phone. Secondary button:
1px outline, same size. Every tap target at least 44 high. Icons are 22px line
icons, stroke 1.8.

**Header and navigation.** Header: a 26px open-book line icon in accent, the word
"Aprender" in Lora 24 semibold, and "Volver a Huo" in text-muted 14 at the right.
Bottom bar on a phone: bar colour, 1px top line, four equal items (icon over an
11.5px label); the current one in accent and semibold.

**Home, top to bottom.** (1) Continue card on surface-strong: a 13px muted label,
the part title in Lora 26 semibold, a 14px line "topic · part n of m · about N
min", four 6px rounded segments for the topic's phases (filled, partly filled,
empty), a 13px line saying the section he is in, the primary button. (2) Two
tiles side by side: review of the day on review-tint with review-line border (13px
label in review colour, the count at 28 semibold, a 13px line), and study time
this week (13px label, 28 semibold total, seven thin bars 26 high). (3)
"Asignaturas" at 18 semibold with "Dominio del total" muted at the right, then one
card per subject: a 56px ring (track 5, accent arc, percentage inside at 14
semibold), the title at 16 semibold, a 13px muted line, and one 5px segment per
topic (dashed for planned). Subjects that cannot start yet use surface-off, a
muted ring with a dash, and no segments.

**Subject.** Back arrow (44 square) and "Asignatura n de m" muted. Title in Lora
28 semibold. A 112px ring (stroke 9): the seen arc under the accent arc, the
percentage at 26 semibold and the word "dominio" at 11 below it; beside it a
legend with a 10px dot each for demonstrated and seen, and "n de m temas con
contenido". The goal as a 14px paragraph. A card "Qué cuenta como dominio". Then
"Camino": a vertical line of 30px numbered circles joined by a 2px line. The
current topic is a surface-strong card with its title at 17 semibold, a 13px
status line and its four phases as rows (a 26px numbered dot, the name at 15, a
13px muted detail, and a 5px bar under Theory); a last line in review colour
when questions are due. Planned topics: dashed circle, title at 15, "Sin contenido
todavía" at 13. A closing 13px line with the subject's closing rule.

**Reading on a phone.** Top bar on bar colour: back arrow, "topic · part n of m"
at 14, the "Aa" button in Lora 19; under it a 3px line filled to the share read.
Title in Lora 32/1.15 semibold, summary 16/1.5 secondary, a 13px muted meta line.
Section heading in Lora 23 semibold. Body in Lora 18/1.7 in text-reading. A term:
accent-text with a dotted underline (offset 4). Inline code: mono 15 on
code-inline, radius 5. Term sheet: surface-strong card with the seen-colour
border, the Spanish name at 17 semibold, the English name in mono 13 accent-text
at the right, the definition at 15/1.55, and two text links ("Ver en el glosario",
"Añadir al repaso" in review colour). Key idea: accent-tint box, radius 14, a 13px
semibold label in accent-text, the sentence in Lora 18/1.6. Code block: code-block
ground, 1px line, radius 14, a header row with the language at 13 muted and
"Copiar", code in mono 14/1.65. Widget: a surface card with its title at 14
semibold above the frame. Question: surface card, "Pregunta n de m" at 13 muted,
the prompt at 17/1.5 medium, options as full-width 48px buttons (radius 12, 1.5px
outline; right answer: accent border on accent-tint; a wrong pick: review-line
border on review-tint), then the verdict in semibold and the explanation at
15/1.55 above a 1px line. Stop: review-tint card with review-line border, the
label "Parada" in review colour at 13 semibold, the question in Lora 18/1.55, the
primary button "Sí, siguiente parte" and a secondary "Todavía no: releer esa
sección". Bottom bar: "Anterior", "Índice del tema", "Siguiente" at 14.

**Reading on a PC.** Top bar: "Aprender" in Lora 21 semibold, a 14px muted
breadcrumb, then "Aa", "Modo concentración" and "Volver a Huo"; the 3px progress
line under it. Content: max width 1320, padding 36 top and 28 at the sides, three
columns with a 40 gap that wrap. Left, 230 to 280 wide: the topic title at 16
semibold, a 5px bar and a 13px "n % demostrado · n % visto" line, then the phases;
under Theory, one row per part with a 10px dot (filled when read, ring when not)
and the current part on surface-strong in semibold. Centre, up to 700 wide: title
in Lora 42/1.12, summary 18, body in Lora 20/1.7, section heading in Lora 27,
key idea in Lora 21. Right, 230 to 290 wide: "Términos de esta parte" as pills
(13px, 1px line, fully rounded), the open term card, "Recursos" as links, a
labelled notes box of four rows, and "Preguntar sobre esta parte" as a secondary
button.

## Built (LE-12, 2026-12-13)

- **Tokens:** `baton/static/paper-night.css`, every role of the table under its own
  name, Paper and Night. They act on a page whose `<html>` has the class
  `paper-night` (only Learn today); DS-02 adds the class to the other pages. Inside
  that scope Huo's own tokens (`--bg`, `--panel`, `--ink`, `--primary`...) point at
  these roles, so Huo's buttons, fields and dialogs drawn inside Learn match it.
  `tests/test_learn_contrast.py` checks the file against the table above and every
  text and background pair `learn.css` uses at 4.5:1 in both modes; the browser test
  measures every text on every Learn page (`tests/test_learn_shell_browser.py`).
- **Fonts:** `baton/static/fonts/`, latin subsets from Google Fonts with every
  Spanish letter checked; sources, versions and hashes in
  [dependencies.md](dependencies.md#fonts-for-paper-and-night-le-12-2026-12-13).
- **Shell:** `templates/_learn_top.html`, home in `learn.html` (data from
  `learn_home.py`), study time in `learn_time.py` and `static/learn-shell.js`
  ([how it is measured](learning.md#study-time-le-12-2026-12-13)).

Decided while building, where this document was silent or open:

1. **The mode is Huo's theme choice.** Paper is "light" and Night is "dark" in the
   same `baton-theme` key, so one choice holds in Learn and, after DS-02, in Huo;
   nothing is renamed. Until DS-02 a Huo page shows its old light or dark look.
2. **"Aa" sets only the mode** for now. The three reading sizes belong to the
   reading screens (LE-14).
3. **"Asignaturas" goes to the subject cards on Inicio** (`/learn#subjects`): the
   document has no separate list of subjects. It is the current section on a
   subject's and a topic's pages. "Biblioteca" opens the glossary.
4. **On a wide screen the four sections sit in the header**, after "Aprender": the
   document gives the phone bar and the reading top bar, not the other screens on a PC.
5. **Continue card:** "the section he is in" is the phase ("Teoría, fase 1 de 4"):
   the position inside a part is not stored until LE-14. For a step that is not a
   part, the line under the title is "topic · subject". A phase the topic does not
   have is a dashed segment.
6. **The review tile is always there**, at 0 and quiet when nothing is due, so the
   two tiles stay side by side.
7. **A subject cannot start yet** when it is `planned` or `blocked`, or has no topic
   with content. Its 13px line is its status and "n de m temas con contenido".
8. **The ring until LE-13** was the old number, steps done over steps in the topics
   with content; LE-13 replaced it with demonstrated and seen (below).
9. **The week** runs Monday to Sunday; the bars scale to the busiest day and today's
   column has an outline (a shape, not a colour).
10. **Connection:** nothing shows while connected; the amber notice appears only when
    Huo cannot be reached. Huo's "needs you" notices are not shown inside Learn.
11. **Callouts:** "Idea clave" is the key-idea box; the two warnings use the review
    tint; the side note and the habit are plain cards. The title always says which.
12. **Home's heading** (the course title) is for screen readers only: the screen
    starts with the continue card.

## Built (LE-14, 2026-12-13)

- **Reading screen:** `templates/learn_part.html` (a part only; the reading check, the
  exercises and the quiz keep the topic page). The bar is the reading variant of
  `_learn_top.html`; styles at the end of `static/learn.css`; behaviour in
  `static/learn.js` (term card, Copy, read line, position, focus mode, notes) and
  `static/learn-shell.js` ("Aa" sizes). Notes and positions: `learn_reading.py`
  ([what is stored and sent](learning.md#reading-a-part-le-14-2026-12-13)).
- **Checked** with `tests/test_learn_reading.py` and, in Chromium at 320, 380, 1000 and
  1280 px in both modes, `tests/test_learn_reading_browser.py`. Marco's course (15
  parts, the longest with 17 code blocks, a table and a widget) fits at 320, 380 and
  1280 px in Paper and Night with no text under 4.5:1 and every widget still
  `sandbox="allow-scripts"` (read-only, on 2026-12-13).

Decided while building, where this document was silent or open:

1. **Columns:** three only from 1200 px, where 230 + 700 + 290 and two 40 px gaps fit.
   From 900 to 1200 px the outline stays on the left and the rail goes under the text
   (the right column is the one that wraps first); below 900 px everything follows the
   text. In the page the text comes first, then the rail, then the outline, so a screen
   reader and the keyboard reach the text first; on a PC the outline is drawn left.
2. **The phone bar** has the back arrow (to the topic), "topic · part n of m" and "Aa"
   only. Focus mode is in "Aa" on a phone and a button in the bar on a PC. On a part the
   phone's bottom bar is "Anterior / Índice del tema / Siguiente" instead of the four
   sections; on a PC the previous and next cards stay at the end of the text.
3. **The read line** is the share of the part, its text and its stop, that has come into
   view: it reaches 100 % when the stop's end is on screen.
4. **Reading sizes:** 16, 18 or 20 px on a phone and 18, 20 or 22 px on a PC (18 and 20
   are the document's sizes); the key idea follows, headings do not. In "Aa" on every
   Learn page, because statements use the same reading text. Kept in
   `localStorage["baton-learn-size"]`.
5. **Focus mode** is kept for the tab (`sessionStorage`), so the next part opens the same
   way, and set before the first paint. A phone has no Escape, so a small close button
   in the top corner (and Android Back) leaves it too; it is the one thing besides the
   text and the line.
6. **The stop:** the label "Parada", the question "Antes de seguir: ¿puedes explicarlo
   sin mirar?" in Lora, the part's summary under it. The button says "Sí, siguiente
   parte" when the next step is a part and "Sí, seguir: <step>" otherwise (the reading
   check, or the subject after the last step). Once read: the date, "Marcar como no
   leída" and a link "Seguir: <step>". "Todavía no" opens the part's `##` sections and
   "Desde el principio"; a part with no sections offers only that.
7. **Sections** are the `h2` headings (Markdown `#` and `##`), with ids `s-<slug>`,
   unique on the page.
8. (Since LE-21 "Continue" on home opens the section it names; the offer is for the other ways in.)
   **The position is stored by Baton, not the browser**, so the phone and the PC share
   it. It is always offered, never jumped to, also when the address has no `#section`;
   the offer goes away when he scrolls a screen away or closes it.
9. **The outline's line** says only "n % visto" (parts marked read over written parts)
   with its 5 px bar: "demostrado" is LE-13's rule and is added there.
10. **Questions in a part** are titled "Pregunta n de m" among the part's checks (they
    were "Comprueba").
11. **The term card** keeps "Relacionados" from LE-03 and ends with "Ver en el
    glosario" and "Añadir al repaso" (box 0, due tomorrow, like a miss; asking twice
    changes nothing). On a phone it is a sheet that keeps the focus (`aria-modal`); a
    tap outside gives the focus back to the term. From 1200 px it opens in the rail,
    under the pills; between 900 and 1200 px next to the term.
12. **Pills are 44 px high:** the tap-target rule wins over a slimmer pill.
13. **Notes** save themselves 1.5 s after he stops typing, when the field loses the
    focus and when he leaves, and with "Guardar notas" (the form works without
    scripts). The word "Guardadas" next to the button stood in for LE-15's notices, which replaced it.
14. **Resources** in the rail are the topic's: a part has no list of its own.
15. **Motion:** the sheet slides up in 180 ms, a graded question and the offer fade in
    over 160 ms; under `prefers-reduced-motion` no animation or transition runs in Learn.

## Built (LE-13, 2026-12-13)

- **The rule:** `baton/learn_mastery.py`. `topic_score` and `subject_score` are pure
  functions over counts (`TopicEvidence`); `topic_evidence` gathers the counts from the
  stored rows. Home's rings and topic segments (`learn_home.subject_ring`), the subject
  page and the reading outline all call it, so one number shows everywhere.
  `COUNT_PLANNED_TOPICS = True` is the one switch for Marco's open question: set it to
  `False` and a subject is the mean over its topics with content only (the "what counts"
  card follows it).
- **Subject page:** `templates/learn_subject.html`, data from `learn_home.subject_path`
  and `current_topic`; styles under "a subject (LE-13)" in `static/learn.css`.
- **Checked** with `tests/test_learn_mastery.py` (the rule and the pages) and, in Chromium
  at 320, 380 and 1280 px in both modes, `tests/test_learn_mastery_browser.py`. Marco's
  course (home, the 6 subject pages, 3 parts) fits at 320, 380 and 1280 px in Paper and Night with no
  text under 4.5:1 (read-only, progress in a temporary folder, on 2026-12-13).

Decided while building, where this document was silent or open:

1. **"Right" is the latest answer** to a check question: a right answer missed later no
   longer counts, as a miss sends it to review. Reviews (LE-09) are not answers here.
2. **"Corrected" is any correction that came back**, whatever it says: the verdict
   (Produced, Partial, Missing) is free text from the corrector, not data Baton can trust.
   "Mark as done" by hand without a correction is not demonstrated. An exercise counts
   by the share of exercises with a correction.
3. **The quiz** counts all 20 points when its best finished attempt reached 80 %, compared
   in whole numbers (79 of 100 is not 80 %); an open attempt does not count.
4. **Theory with no check question** has nothing to demonstrate, so it is a missing phase
   and its 40 points go to the others. A topic with nothing to demonstrate at all is 0.
5. **Seen** is parts read over written parts in a topic; a planned part is not counted,
   a topic with no written part is 0 seen. Only planned topics follow the switch.
6. **Shown numbers are rounded down**, so "100 %" appears only when everything is done.
7. **Both rings draw the seen arc** under the accent arc, home's 56 px ones too (the
   "two numbers, one ring" rule); each ring's accessible name says both numbers. The
   outline's 5 px bar draws seen under demonstrated the same way.
8. **The current topic** on the path is the one of this subject studied last with a step
   still open, else its first open topic (as "Continue", inside one subject); a subject
   with every topic finished has no current card. Topics marked `planned` or `done` in the
   content are never current.
9. **Circles on the path:** current is an accent fill, finished (100 % demonstrated) a tint
   with an accent ring, open an outline, planned dashed: fill and line differ, not only hue.
   A phase dot is filled when all its points are demonstrated, dashed when the topic lacks it.
10. **The phase rows** say what is missing: theory "n of m read · n of m questions right" with
    the 5 px bar of parts read; the reading check corrected, waiting or not sent; exercises
    "n of m corrected"; the quiz's best and "counts from 80 %".
11. **"Due for review"** is a line on any topic with questions due today, not only the
    current one (terms have no topic, so they are not counted there).
12. **Kept from the old subject page:** "Requires" and the book, as one muted line under the
    goal, and the status after "Subject n of m" when it is not active. The start date and
    each topic's parts and minutes left the page: the design does not have them.
13. **A subject that cannot start** still shows its real numbers on its own page (usually 0);
    on home it keeps LE-12's dash.

## Built (LE-15, 2026-12-13)

- **Quick search:** the dialog is in `templates/_learn_top.html`, its behaviour in
  `static/learn-search.js`, its index in `baton/learn_search.py` (`GET /learn/search.json`,
  [what it holds](learning.md#quick-search-le-15-2026-12-13)); styles at the end of
  `static/learn.css`.
- **Short notices:** one polite live region in the shell (`[data-learn-notice]`,
  `role="status"`), filled by `LearnNotice.show` in `static/learn-shell.js`.
- **Checked** with `tests/test_learn_search.py` and, in Chromium at 380 and 1280 px in both
  modes (and 320 px for overflow), `tests/test_learn_search_browser.py`, on the example
  course grown to 242 terms and 133 papers. Marco's course (3 topics, 15 parts, 242 terms,
  133 papers): a 77 KB index, a 304 on the next page, about 1 ms per key press, no
  sideways scroll and no text under 4.5:1 at 320, 380 and 1280 px in Paper and Night
  (read-only, progress in a temporary folder, on 2026-12-13).

Decided while building, where this document was silent or open:

1. **"Readings" are the library's papers.** Videos, tools and other resources are not in
   the search; their lists keep their own filter.
2. **A term is found by either name**, never by its definition, so a common word does not
   match half the glossary. Topics and parts also match their summary, and a part its
   topic's title; papers match their authors and year.
3. **The search runs in the browser** over an index the server builds once per loaded
   course and sends once per page (the first time the search opens). Typing never waits
   on the network.
4. **Order:** groups in a fixed order (topics, parts, glossary, papers). Inside a group, a
   name that is exactly the typed words first, then one that starts with them, then one
   with a word that starts with the first typed word, then the rest in course order.
5. **Group sizes:** 8 topics, 8 parts, 6 terms, 6 papers. A longer glossary or papers
   group ends with "Ver los N", the library list filtered by the same words (it takes
   `?q=`). With nothing typed the search lists the topics.
6. **The phone's button** is a 44 px search icon in the header, before "Aa", also on the
   reading bar. From 900 px it is hidden and Ctrl+K (Cmd+K on a Mac) is the way in, so the
   PC header keeps exactly the items of "Screen anatomy". Without scripts the button is
   not shown.
7. **The dialog** is the whole screen on a phone (the keyboard takes the lower half) and a
   640 px panel near the top on a PC. The chosen result is surface-strong with a 3 px accent
   bar at its left (a shape, not only a fill). The result count is said to a screen reader,
   not shown; "nothing found" is shown.
8. **Huo's own search** (`static/workspace-jump.js`, also Ctrl+K) leaves the shortcut to
   Learn's on Learn pages. The last row of Learn's search, "Buscar «…» en todo Huo", closes
   it and opens Huo's with the same words. Huo's pages keep Ctrl+K for Huo's search.
9. **Notices** say "Notas guardadas" and "«term» añadido al repaso" (the term named, as the
   card may be closed by then). They show for 3.5 s, under the header on a phone (where
   neither the term sheet nor the keyboard covers them) and low in the right corner on a
   PC, above every sheet, and ignore taps. They fade in over 160 ms, not under
   `prefers-reduced-motion`.
10. **When "Notas guardadas" is said:** on "Guardar notas" and when he leaves the field. The
    quiet save 1.5 s after he stops typing still happens but waits to be announced, so a
    screen reader is not interrupted at every pause. A failed save is not a notice: "No se
    guardaron" stays next to the button until he acts.
11. **The term card** no longer says "Añadido al repaso" inline (LE-14, item 11): once added,
    the link becomes a quiet "En tu repaso" and the notice says what happened.

## Built (LE-20, 2026-12-22)

Today's session ([what it asks and why](learning.md#todays-session-le-20-2026-12-22)). What it changes here:

1. **Home starts with the session card**, above "Continue": accent tint and border, the size in the
   reading font ("5 questions · about 5 min"), what it has in one line, one full-width button.
2. **One filled button per page.** While a session is offered, "Continue" keeps its card and gets an
   outline; when the session is done its card goes quiet and "Continue" is filled again.
3. **The session page** is one column of 700 px: "Question 2 of 5", a tag ("Review" or "Before
   reading"), a bar of segments (done, now, to come), then the same question card as everywhere.
4. **Keys are shown where they work**: a small number on each option, only with a mouse or trackpad
   and scripts on. The question and the verdict take the focus with no ring, since neither is a control.
5. **The end** is the score, seven dots for the week with their number in words, and what to read again.
