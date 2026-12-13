# Learn section

Asked for by Marco on 2026-12-12: a section in Huo to study from. His courses move
here from a Claude project, re-edited to be more visual and interactive without
losing detail. Subjects hold topics; papers, videos, tools and the glossary live in
a library and also show inside the topics that use them. It must grow over time.

Status: the loader and `baton learn check` are built (LE-01, see [Built](#built-le-01-2026-12-13)).
Tasks LE-02 to LE-09 in `STATUS.md` build the rest.

## Decisions (Marco, 2026-12-13)

1. **Content lives outside Baton**, in a folder Baton reads (his is the private
   repository `Marcobm1/aprendizaje`). Why: Baton is public and the content has his
   notes, answers and scores. It is also how Baton already works with `STATUS.md`:
   the engine is generic and the data belongs to each user.
2. **Explanations in Spanish, every technical term also in English.** The format
   itself is language-neutral; the UI strings go through `i18n.py` as usual.
3. **Pilot first**: the NumPy topic, then he judges the style before the rest moves.
4. **Open exercises are corrected by an agent in Huo's chat.** Choice questions are
   graded in the page. His rule stays: no solution before the attempt.

## Vocabulary

| In the UI (es) | In the format | What it is |
|---|---|---|
| Asignatura | subject | A course, e.g. "Python for data" |
| Tema | topic | A block of a subject, studied in four phases |
| Parte | part | One Markdown file of theory, with a stop at the end |
| Biblioteca | library | Glossary, papers, videos, tools, other resources |

A topic follows his study method, in order: **theory** (parts), **reading check**
(he rebuilds the mechanism in his own words), **exercises**, **correction**. The
page shows the four phases and where he is. It never locks reading: it shows what
is missing and lets him go on (a soft gate, because a hard lock on your own notes
only gets in the way).

## Where the content comes from

`BATON_LEARNING_DIR`: absolute path of the content folder. Unset means the Learn
section does not appear in the navigation. Baton only reads this folder; it never
writes to it and never runs git in it. Progress, answers and submissions are
personal state and go to Baton's own data (`BATON_DATA_DIR`), not to the folder.

`docs/learning-example/` in this repository holds a tiny course in the same
format. Tests use it, and it is what a new user copies to start.

## Content format

```
course.yml
subjects/<subject>/subject.yml
subjects/<subject>/<topic>/topic.yml
subjects/<subject>/<topic>/NN-name.md            parts
subjects/<subject>/<topic>/reading-check.md      optional
subjects/<subject>/<topic>/reading-check.rubric.md   corrector only
subjects/<subject>/<topic>/exercises/NN-name.md  statement
subjects/<subject>/<topic>/exercises/NN-name.rubric.md   corrector only
subjects/<subject>/<topic>/quiz.yml              optional
subjects/<subject>/<topic>/widgets/*.html        optional
library/glossary.yml  papers.yml  videos.yml  tools.yml  resources.yml
```

Folder names are the ids (`01-numpy`); the numeric prefix sorts and is not shown.
An id is `[a-z0-9-]+`. Any other file or folder is ignored (his has `import/`).

**`course.yml`**: `title`, `language`, `subjects` (ordered list of folders).

**`subject.yml`**: `title`, `goal`, `status` (`active`, `planned`, `blocked`,
`done`), `requires` (subject folders), optional `started`, `book`, `closes_when`,
and `topics`: an ordered list where each item is a topic folder or
`{title, planned: true}` for one that has no content yet.

**`topic.yml`**: `title`, `summary`, `status`, `parts` (file names, or
`{title, planned: true}`), optional `reading_check`, `exercises` (list), `quiz`,
and `resources` (list of `kind:id`).

**A part** is Markdown with front matter `title`, `summary`, optional `minutes`.
Everything below renders as plain Markdown on GitHub, so the content stays
readable without Baton:

| Syntax | Meaning |
|---|---|
| `[[id]]`, `[[id\|text]]` | Glossary term: tap or click opens a popover with the Spanish name, the English name and the definition |
| `[[paper:id]]`, `[[video:id]]`, `[[tool:id]]`, `[[book:id]]`… | Link to a library entry; the entry lists the topics that cite it |
| `> [!IMPORTANT]` and the other four GitHub alerts | Callouts. In his content: IMPORTANT = key idea, WARNING = where it breaks, CAUTION = common confusion, TIP = habit, NOTE = side fact |
| ```` ```check ```` (YAML) | An inline question, graded in the page |
| ```` ```python run ```` | Code he can run from the page (see LE-06) |
| ```` ```widget ```` (YAML: `src`, `title`, `height`) | An interactive piece, in a sandboxed frame |

**A `check` block / a `quiz.yml` question**: `id`, `type` (`single`, `multi`),
`prompt`, `options`, `answer` (1-based index, or a list for `multi`), `explain`.
`quiz.yml` is a mapping with one field, `questions`, the list. Quiz questions add
`part` (file name without `.md`) and `terms` (glossary ids) so a miss links back to
what to review. `prompt`, `options` and `explain` are inline
Markdown.

**An exercise** is Markdown with front matter `title`, `kind` (`code`, `explain`),
optional `file` and `deliver` (list). `reading-check.md` has the same shape.
The matching `*.rubric.md`, next to its statement (`01-x.md` and `01-x.rubric.md`,
`reading-check.md` and `reading-check.rubric.md`), is never sent to the browser
before a submission exists; it is given to the correcting agent only.

**Library files**. `glossary.yml` is a mapping `id -> {es, en, def, see?, note?}`.
The others are lists of entries with `id`, `title`, an optional `url` (a book may
have none) and free descriptive
fields (`papers.yml`: `n`, `authors`, `year`, `kind` = `technical` | `policy`,
`status` = `read` | `reading` | `pending`, `read_on`, `summary`,
`keywords` = list of `{en, es}`, `tags`, `note`; `resources.yml`: `kind`).
`[[paper:id]]`, `[[video:id]]` and `[[tool:id]]` look in their own file; any other
kind (`[[book:id]]`, `[[course:id]]`…) is an entry of `resources.yml` with that `kind`.
Unknown fields are kept and shown as plain rows, so a new kind of resource needs
no code change.

`baton learn check [dir]` validates all of it: YAML, ids, files named by
`topic.yml`, every `[[…]]` target, `answer` in range, a widget's `src` inside the
topic folder. It prints one line per problem and exits non-zero, like `baton check`.

## Built (LE-01, 2026-12-13)

`baton/learning.py` reads the folder into plain dataclasses (`Course`, `Subject`,
`Topic`, `Part`, `Exercise`, `Question`, `Widget`, `PythonRun`, `Library`, `Entry`,
`Term`); `load_course(dir)` never raises for bad content and lists every mistake in
`Course.problems`. `baton learn check [dir]` prints them, one `file:line: message`
per line, and exits 1 (2 when no folder is given and `BATON_LEARNING_DIR` is unset).
A part is a list of blocks: `Markdown` runs (still source text, with the `[[…]]` left
in for the renderer) and the parsed `check`, `widget` and `python run` blocks between
them, so LE-02 renders each run with markdown-it and draws the blocks itself.
Real content checked: `Marcobm1/aprendizaje` on 2026-12-13, no problems.

What the format left open, decided here:

- **Strict structure, open library.** A field the format does not name is a problem
  in `course.yml`, `subject.yml`, `topic.yml`, front matter, `check`/`widget` blocks
  and quiz questions (it is almost always a typo, such as `reading-check:` for
  `reading_check:`). Library entries and glossary terms keep any extra field.
- **YAML**: a key written twice is a problem (PyYAML would keep the last one in
  silence, and a glossary id written twice would lose a definition).
- **Required fields**: everything the format lists without "optional", plus a
  widget's `title` (the frame needs an accessible name). `requires` may be left out
  (no requirements). A topic's `status` takes the subject values.
- **Questions**: `explain` is required; at least two `options`, each text (quote
  numbers: `"104"`); `answer` is an integer for `single` and a non-empty list without
  repeats for `multi`, every number between 1 and the number of options. Question ids
  are unique across the topic (its checks and its quiz), because LE-04 stores the
  answers by id.
- **References**: `[[…]]` inside code (fenced, indented or `inline`) is code, not a
  reference: `arr[[0, 2]]` is NumPy. Outside code, a `[[…]]` that is not `[[id]]` or
  `[[kind:id]]` is a problem. Inside a Markdown table `[[id\|text]]` works. Prompts,
  options and explanations of questions are scanned too; so are quiz `terms`,
  glossary `see`, topic `resources` and the subject's `book`.
- **Blocks** must stand at the top level of the part, not inside a list or a quote,
  so cutting the Markdown around them never breaks a list in half.
- **Files a topic names** (parts, exercises, reading check, quiz, widget `src`) go
  through one gate, `learning.topic_file`: relative, forward slashes only, no drive
  letter, and the real path after resolving `..`, symlinks and Windows junctions must
  stay inside the topic folder. LE-05 serves widgets through the same function.
  A widget must be an `.html` file. Parts and exercises are `.md` files named with an
  id.
- **Rubrics** (`*.rubric.md`) are never a part, an exercise, a reading check or a
  widget. The loader keeps only the rubric's path on its `Exercise` (never its text).
  A rubric with no statement listed in `topic.yml` is a problem.
- **Library**: a missing library file counts as empty. `url`, when present, must
  start with `https://` or `http://` (no `javascript:` links). A `resources.yml` entry
  needs a `kind`, and that kind cannot be `paper`, `video` or `tool` (they have their
  own files). Papers' `kind` and `status`, when present, take the listed values.
- Files are read as UTF-8 (a BOM is accepted). Nothing in the folder is written, and
  no program runs in it (a test checks both).

## Security

The content is written by people and by agents, and a topic can embed HTML. So:

- Markdown renders with raw HTML **off**. `[[…]]`, callouts and the fenced blocks
  are the only extensions.
- A widget is served only from inside its topic folder (path checked after
  resolving it; no symlinks out), in an
  `<iframe sandbox="allow-scripts">` **without** `allow-same-origin`, and with its
  own response header `Content-Security-Policy: default-src 'none'; script-src
  'unsafe-inline'; style-src 'unsafe-inline'; img-src data:`. Why: without
  same-origin the frame cannot read Huo's cookies or call its API, and the CSP
  stops it from loading or sending anything over the network. The only channel is
  `postMessage`; the page accepts one message shape,
  `{type: "learn-widget-height", height}`, and clamps the number.
- Rubrics never reach the browser before a submission.
- Text sent to a correcting agent (the statement, the rubric, his answer) is
  passed as data in the prompt, never through a shell, and the agent runs
  read-only.
- No request to a third party while studying: no CDN fonts, scripts or analytics.

## Open decision for LE-06: where `python run` code executes

Found on 2026-12-13 while writing the pilot: Pyodide (Python compiled to
WebAssembly, runs in the browser) ships `wasm32` wheels, and WebAssembly has
32-bit pointers. Object sizes (`sys.getsizeof`) and NumPy's default integer type
(`int32` on a 32-bit build) differ from 64-bit CPython, so a lesson about memory
layout would print numbers that contradict the text. Options:

- **A. On the PC, in the agents' Docker sandbox with the network closed**, with the
  versions pinned in the content folder. Same numbers as his machine. Needs Docker
  up; when it is not, the block shows a copy button and says why.
- **B. Pyodide in a sandboxed frame.** Runs in the browser, so it needs no Docker,
  but the numbers differ and the runtime has to be downloaded once, pinned by
  version and hash, and served by Baton (no CDN at study time).

Recommended: A, with the copy button as the fallback. LE-06 must confirm these
facts against Pyodide's and NumPy's current documentation before Marco decides.

## Pages

- `/learn`: subjects with progress, and "continue" (the next unfinished step).
- `/learn/<subject>`: goal, requirements, topics (planned ones are listed, greyed).
- `/learn/<subject>/<topic>`: the four phases; parts one at a time, with a stop at
  the end of each; resources of the topic at the side (below, on a phone).
- `/learn/library/<kind>` and `/learn/library/<kind>/<id>`: filter and search;
  each entry lists the topics that cite it.
- `/learn/review`: what is due today (see LE-08).

Follow `docs/design.md`: no emoji, no uppercase monospace labels, no help text for
what is obvious, near-black dark theme, phone first.

## Later ideas

Level tests every 6 to 8 weeks with a history of scores; a daily reminder on
Telegram when a review is due; diagrams from text (Mermaid) once there is a way to
ship the renderer without a CDN; notes per part; search across the content.
