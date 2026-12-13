# Learn section

Asked for by Marco on 2026-12-12: a section in Huo to study from. His courses move
here from a Claude project, re-edited to be more visual and interactive without
losing detail. Subjects hold topics; papers, videos, tools and the glossary live in
a library and also show inside the topics that use them. It must grow over time.

Status: the loader and `baton learn check` are built (LE-01, see [Built](#built-le-01-2026-12-13)),
and so are the reading pages (LE-02, see [Built](#built-le-02-2026-12-13)) and the glossary
popovers and library pages (LE-03, see [Built](#built-le-03-2026-12-13)).
Tasks LE-04 to LE-09 in `STATUS.md` build the rest.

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

## Built (LE-02, 2026-12-13)

The reading pages: `baton/routes/learn.py` (routes), `baton/learn_pages.py` (which
course, the order of a topic's steps), `baton/learn_render.py` (HTML), templates
`learn*.html` and `static/learn.css`.

| Address | What it shows |
|---|---|
| `/learn` | Subjects with their topics and status, and "Continue": for now the first topic whose status is not `planned` (LE-04 adds progress) |
| `/learn/<subject>` | Goal, requirements, book, start date, when it closes, topics (planned ones greyed, not links) |
| `/learn/<subject>/<topic>` | The four phases as a numbered list (theory with its parts, reading check, exercises, quiz) and Start |
| `/learn/<subject>/<topic>/<part>` | One part, "Part 1 of 4 · 35 min", the summary, the text, the stop, previous/next |
| `/learn/<subject>/<topic>/phase/reading-check`, `.../exercises`, `.../quiz` | The phases after the theory |

- **Navigation**: "Learn"/"Aprender" sits after Town Hall in the sidebar and in the
  phone's "More" sheet, only when `BATON_LEARNING_DIR` is set and the course loads
  (before the first read, when `course.yml` exists; after it, when `course.yml` was
  read). A folder that is set but does not load hides the entry, and `/learn` still
  answers: it says the folder could not be read and lists the first five problems
  and `baton learn check`. Problems in one file leave the rest readable: `/learn`
  lists the first five on top. Unset, every `/learn` address is a 404.
- **Phases at their own address** (`.../phase/quiz`): a part is one path segment and a
  phase two, so a part named `quiz.md` can never hide the quiz.
- **Cache**: reading the real course takes about 0.4 s, so `CourseCache` keeps it and
  reads again only when a file's name, size or time changed, looked at most every
  2 s. Marco can edit a part and reload the page.
- **Rendering**: markdown-it, CommonMark plus tables, raw HTML off. `#` in a part
  becomes `h2` (the page's `h1` is the part title); `##` and below keep their level.
  Tables sit in a box that scrolls sideways; code blocks scroll instead of wrapping.
  Baton has no syntax highlighting, so code is plain. An image is shown as a link to
  it, never loaded (no request to another site while studying). Links to other sites
  get `rel="noopener noreferrer"`. The pages do not reload themselves every 5 minutes
  like the others, so a long read never jumps.
- **Callouts**: the five GitHub alerts become a box with a title that says its
  meaning: IMPORTANT "Key idea", WARNING "Where it breaks", CAUTION "Common confusion",
  TIP "Habit", NOTE "Side note". The `[!KIND]` must stand alone on the quote's first
  line, as on GitHub.
- **Seams**: `PartRenderer` has one method per later task. LE-03 replaces
  `reference` (today a marked `<span data-ref="kind:id">` with the shown text, else
  the term's name in the course's `language`, else the entry's title), LE-04 replaces
  `check` (today the prompt and options; the answer and the explanation are never in
  the page), LE-05 replaces `widget` (today a titled placeholder) and LE-07
  replaces `python_run` (today ordinary code). The quiz page uses `check` too.
  `tests/test_learn_pages.py::test_each_later_task_replaces_one_method` holds them.
- **Statements**: the reading check and the exercises show title, kind, `file`,
  the statement and `deliver`. No route reads a file of the content folder: every
  page is built from the loaded objects, and a rubric is only a path on `Exercise`
  that no template uses. A test requests rubrics by every URL shape it could take.
- **Reference text with brackets**: the real content has
  `[[concatenate|`np.concatenate([x, y], axis=k)`]]`. LE-01's pattern did not allow
  `[` or `]` in the shown text, so the loader skipped it in silence and the page showed
  the raw syntax. The shown text now runs to the first `]]` (single brackets allowed),
  in `learning.REFERENCE`, which both the loader and the renderer use; the shown text
  renders as inline Markdown.
- **For LE-03**: register `/learn/library/...` and `/learn/review` before the
  subject routes (FastAPI tries routes in order), or a subject folder named
  `library` would hide them.

## Built (LE-03, 2026-12-13)

Glossary popovers and the library: `PartRenderer.reference` (the LE-03 seam),
`learn_pages` (library lists, filters, who cites what), `routes/learn.py` (the library
routes, before the subject routes), `templates/learn_library.html`, `learn_entry.html`
and `static/learn.js`.

| Address | What it shows |
|---|---|
| `/learn/library` | Goes to the glossary |
| `/learn/library/<kind>` | `glossary`, `papers`, `videos`, `tools`, `resources`: the five lists as tabs with counts, a text filter, and the filters the entries' fields allow |
| `/learn/library/<kind>/<id>` | One entry: every field it has, then "Cited in" (topics and the parts or phases inside them, and the subject whose `book` it is) |

- **A term is a link first.** `[[id]]` renders as a link to `/learn/library/glossary/<id>`,
  so it works without scripts and a middle-click opens the entry. `learn.js` gives it
  `role="button"`, `aria-haspopup="dialog"` and `aria-expanded`, and a click, Enter or
  Space opens the popover: the name in the course's language, the other name (left out
  when both are the same, as with "mutable"), the definition, the related terms (`see`,
  links to their entries) and "Open in the library". Escape, Android Back (`BatonBack`),
  a tap elsewhere or the focus leaving it close it; Escape gives the focus back to the
  term. One popover at a time: a second term replaces the first. Below 900 px it is a
  bottom sheet with a 44 px close button, and the page scrolls so the sheet never hides
  the term. Alternative not taken: a `<button>` in the text (no page to fall back on
  without scripts, and no way to open the entry in a new tab).
- **Only the page's terms travel.** The renderer notes each term as it draws it; after
  the content the template writes them as `<script type="application/json" id="learn-terms">`
  with Jinja's `tojson` (which escapes `<`, `>` and `&`, so a definition cannot close the
  tag). Marco's largest part sends 24 of his 242 terms, about 9 KB. The script puts every
  text in with `textContent`. Alternatives not taken: the whole glossary in every page
  (66 KB of JSON for his 242 terms, growing with every term), or a request per tap (a wait on a slow phone link).
- **`[[kind:id]]`** links to `/learn/library/<list>/<id>`: `paper` to papers, `video` to
  videos, `tool` to tools, any other kind (`book`, `course`...) to resources. A target the
  library does not have stays marked text (`is-missing`); `baton learn check` reports it.
- **Filters**: the text filter looks in names (glossary: Spanish, English and the id; the
  definition is not searched, it matched too much) or in title, id, authors, tags and
  keywords. Every word must appear, case and accents ignored ("atencion" finds
  "atención"). Papers add kind, status and challenge day ("Any day", then each day in
  number order); resources add their kind. A filter shows only when some entry has a
  value for it. The form is a plain GET, so it works without scripts and the address
  keeps the filter; `learn.js` filters the same rows as you type, on the same folded text
  (`learn_pages.search_text`), and updates the address.
- **Fields**: in the order written. Known ones have a label in both languages; unknown ones
  are rows with the field name as written. Papers' kind and status and resource kinds are
  translated where Baton knows the word; others show as written. `value_html` escapes
  every piece; a value that is one `http`/`https` address (the `url` field or any other,
  like `pdf`) is a link with `rel="noopener noreferrer"`; `javascript:`, `data:` and
  anything else stay text. A list of short values reads as one line ("python, numpy";
  keywords as "self-attention (autoatención)"), longer ones as a list; `{title, url}`
  items are links.
- **Topic resources**: the side box lists topic.yml `resources` first, then every library
  entry the parts, reading check and exercises cite, each once, each a link to its entry
  page (which has the web address). Glossary terms are not listed there.
- **Reserved names**: a subject folder named `library` or `review` is a problem in
  `baton learn check`, because those pages would hide it.
- Two resources of different kinds may share an id (`book:x` and `course:x`); their page
  shows both.

What Marco's course showed that the example did not (checked read-only on 2026-12-13):
paper fields the format does not name (`challenge_day`, `published`, `daily_test`,
`noted_on`, `why`, `venue`, `cited_for`...), a `topics` text field on 73 entries (his
note of where the old export used it, shown as a plain row next to Baton's own "Cited
in"), list fields of `{title, url}` (`docs`) and of bare addresses (`links`), 13 resource
kinds, a `source` field on 200 glossary terms, and that most entries are not cited yet
(145 of 242 terms, 12 of 133 papers).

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
  each entry lists the topics that cite it (built, LE-03).
- `/learn/review`: what is due today (see LE-08).

Follow `docs/design.md`: no emoji, no uppercase monospace labels, no help text for
what is obvious, near-black dark theme, phone first.

## Later ideas

Level tests every 6 to 8 weeks with a history of scores; a daily reminder on
Telegram when a review is due; diagrams from text (Mermaid) once there is a way to
ship the renderer without a CDN; notes per part; search across the content.
