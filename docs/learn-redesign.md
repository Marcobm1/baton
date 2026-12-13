# Paper and Night: the look of Learn, then of all Huo

Decided by Marco on 2026-12-13, after seeing the mockups: Learn must feel like a
place to study for hours, not like one more page of Huo. He approved the structure
of the four screens and two modes of one system, **Paper** (day) and **Night**. He
then asked for the same style on the rest of Huo, which replaces the near-black
theme of 2026-11-26. His earlier rules stay: no emoji, no uppercase monospace
labels, no help text for the obvious, phone first.

The mockups are in `docs/learn-redesign/mockups/` (`Papel*.dc.html` and
`Noche*.dc.html`: home, subject, reading on a phone, reading on a PC). They are
design sources from a canvas tool and do not run alone: read their markup for
exact sizes, spacing and colours. Their numbers are sample data.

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

The same tokens and fonts, page by page, keeping each page's layout. Before that
reaches pages outside Learn, Marco decides what happens to the open pull requests
that restyle Huo (#344 "Apply Graphite in Huo…", #345): see DS-01 in `STATUS.md`.
`docs/design.md` is updated by the task that makes the theme global, not before.
