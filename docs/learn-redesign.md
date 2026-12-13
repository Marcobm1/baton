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

One set of CSS custom properties, two values each. Night is the same roles, not
another design. Contrast of every text and background pair below was checked at
4.5:1 or more; keep it that way when adding a pair.

| Role | Paper | Night |
|---|---|---|
| ground (page) | `#FBF8F1` | `#171614` |
| bar (top and bottom bars) | `#F3EEE3` | `#121110` |
| surface (cards) | `#FFFDF8` | `#1F1E1B` |
| surface-strong (current card) | `#F4EDE0` | `#26231F` |
| surface-off (not available yet) | `#F6F2E9` | `#1A1917` |
| code-inline | `#EFE8DA` | `#2A2824` |
| code-block | `#F1EBDD` | `#100F0E` |
| line | `#E4DCCB` | `#2E2C28` |
| line-strong | `#E0D8C7` | `#34322D` |
| track (empty progress) | `#E6DFCF` | `#38352F` |
| outline (secondary buttons) | `#B9AF9C` | `#5C574E` |
| text | `#1C1B19` | `#EDE8DD` |
| text-reading | `#23221F` | `#E6E0D4` |
| text-secondary | `#57534C` | `#BDB6A8` |
| text-muted | `#6B665D` | `#A39C8E` |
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

- **Lora** for reading and headings, **Poppins** for the interface, **IBM Plex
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
  back to Huo. On a phone the four sections are a bottom bar.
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
8. **The ring until LE-13** is the old number, steps done over steps in the topics
   with content, in `learn_home.subject_ring`, the one function LE-13 replaces.
9. **The week** runs Monday to Sunday; the bars scale to the busiest day and today's
   column has an outline (a shape, not a colour).
10. **Connection:** nothing shows while connected; the amber notice appears only when
    Huo cannot be reached. Huo's "needs you" notices are not shown inside Learn.
11. **Callouts:** "Idea clave" is the key-idea box; the two warnings use the review
    tint; the side note and the habit are plain cards. The title always says which.
12. **Home's heading** (the course title) is for screen readers only: the screen
    starts with the continue card.
