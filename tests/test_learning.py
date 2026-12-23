"""LE-01: load and validate a course folder (docs/learning.md).

Everything here uses docs/learning-example only; failing fixtures are copies of
it in tmp_path with one thing broken."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from baton.__main__ import main
from baton.learning import (
    Exercise,
    Markdown,
    Part,
    Planned,
    PythonRun,
    Question,
    Topic,
    Widget,
    find_references,
    load_course,
    topic_file,
)

EXAMPLE = Path(__file__).resolve().parents[1] / "docs" / "learning-example"
SUBJECT = "subjects/01-python-basics"
TOPIC = f"{SUBJECT}/01-lists"
PART1 = f"{TOPIC}/01-what-a-list-holds.md"
PART2 = f"{TOPIC}/02-copies.md"


@pytest.fixture
def course(tmp_path) -> Path:
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    return root


def edit(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(old) >= 1, f"{old!r} not in {rel}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def messages(root: Path) -> list[str]:
    return [str(p) for p in load_course(root).problems]


# --- the example ----------------------------------------------------------------

def test_example_loads_without_problems():
    course = load_course(EXAMPLE)
    assert course.problems == []
    assert (course.title, course.language) == ("Example course", "en")
    assert [s.id for s in course.subjects] == ["01-python-basics", "02-statistics"]
    basics, stats = course.subjects
    assert stats.requires == ["01-python-basics"] and stats.status == "planned"
    assert stats.topics == [Planned("Mean, median and spread")]
    assert basics.book.target == "book:fluent-python" and basics.started == "2026-12-13"

    topic = basics.topic("01-lists")
    assert isinstance(topic, Topic)
    assert [p.id for p in topic.parts] == ["01-what-a-list-holds", "02-copies"]
    first, second = topic.parts
    kinds = [type(b) for b in first.blocks]
    assert Widget in kinds and PythonRun in kinds and Question in kinds and kinds[0] is Markdown
    assert first.minutes == 15 and second.minutes is None
    single = first.checks[0]
    assert (single.id, single.type, single.answer, len(single.options)) == ("what-a-list-stores", "single", [2], 3)
    multi = second.checks[0]
    assert (multi.type, multi.answer) == ("multi", [2, 3])
    widget = next(b for b in first.blocks if isinstance(b, Widget))
    assert (widget.src, widget.height) == ("widgets/list-boxes.html", 240)
    run = next(b for b in first.blocks if isinstance(b, PythonRun))
    assert "b.append(4)" in run.code
    # The fenced blocks are cut out of the Markdown runs, plain code stays in them.
    text = "\n".join(b.text for b in first.blocks if isinstance(b, Markdown))
    assert "```check" not in text and "```widget" not in text and "```python run" not in text
    assert "grid = [[0, 0]]" in text

    assert [q.id for q in topic.quiz] == ["alias-append", "shallow-nested"]
    assert topic.quiz[0].part == "01-what-a-list-holds" and topic.quiz[0].terms == ["reference", "mutable"]
    assert isinstance(topic.reading_check, Exercise) and topic.reading_check.kind == "explain"
    exercise = topic.exercises[0]
    assert (exercise.id, exercise.kind, exercise.deliver_file) == ("01-shopping-list", "code", "shopping.py")

    targets = {r.target for r in topic.references()}
    assert {"reference", "mutable", "shallow-copy", "video:names-and-values", "tool:python-docs",
            "paper:numpy-array-programming", "book:fluent-python"} <= targets


def test_references_skip_code_and_read_labels():
    part = load_course(EXAMPLE).subjects[0].topics[0].parts
    refs = [r for p in part for r in p.references]
    assert not any("0" in r.id for r in refs)                 # grid = [[0, 0]] is Python
    assert ("reference", "references") in {(r.id, r.text) for r in refs}
    # Inside a table the pipe is written \| and still separates the label.
    assert ("shallow-copy", "shallow copy") in {(r.id, r.text) for r in refs}
    assert all(r.line and r.file.endswith(".md") for r in refs)


def test_find_references_rules():
    refs, bad = find_references("a [[x]] `[[not]]` ``b [[no]]`` \\[[esc]] [[paper:p-1|P]]\n\n[[Bad Id]]")
    assert [(r.kind, r.id, r.text) for r in refs] == [("", "x", ""), ("paper", "p-1", "P")]
    assert bad and bad[0][0] == 3


def test_shown_text_may_hold_single_brackets():
    # LE-02: found in the real content; before, the loader skipped it in silence.
    refs, bad = find_references("[[concatenate|`np.concatenate([x, y], axis=k)`]] and [[x|a]] [[y]]")
    assert [(r.id, r.text) for r in refs] == [
        ("concatenate", "`np.concatenate([x, y], axis=k)`"), ("x", "a"), ("y", "")]
    assert not bad


def test_a_bracketed_reference_is_checked_like_any_other(course):
    edit(course, PART2, "When you need", "[[nothing-here|`a[0]` and `b[1]`]] When you need")
    assert any("nothing-here" in m for m in messages(course))


def test_rubrics_are_attached_and_never_renderable():
    topic = load_course(EXAMPLE).subjects[0].topics[0]
    assert topic.exercises[0].rubric.name == "01-shopping-list.rubric.md"
    assert topic.reading_check.rubric.name == "reading-check.rubric.md"
    listed = [p.file for p in topic.parts] + [e.file for e in topic.exercises] + [topic.reading_check.file]
    assert not any(name.endswith(".rubric.md") for name in listed)
    # Only the path is kept: the rubric text never travels with the statement.
    assert "Rubric" not in topic.exercises[0].body and "rubric" not in repr(topic.exercises[0])


def test_library_keeps_unknown_fields():
    library = load_course(EXAMPLE).library
    tool = library.find("tool", "python-docs")
    assert tool.fields["checked"] == "2026-12" and tool.url.startswith("https://")
    book = library.find("book", "fluent-python")
    assert book.url == "" and book.fields["authors"] == "Luciano Ramalho"
    paper = library.find("paper", "numpy-array-programming")
    assert paper.fields["keywords"] == [{"en": "array", "es": "array"}]
    assert library.find("video", "names-and-values").fields["minutes"] == 25
    term = library.find("", "shallow-copy")
    assert (term.es, term.en, term.see) == ("copia superficial", "shallow copy", ["mutable"])
    assert term.note.startswith("copy.deepcopy")


# --- one failing fixture per rule -------------------------------------------------

def _outside_widget(root: Path) -> str:
    (root / SUBJECT / "outside.html").write_text("<p>outside</p>", encoding="utf-8")
    return "../outside.html"


CASES = [
    # YAML loads
    ("yaml", "course.yml", "subjects:\n", "subjects: [\n", "course.yml:", "YAML does not load"),
    ("yaml-duplicate-key", "library/glossary.yml", "mutable:\n", "reference:\n", "glossary.yml:", "duplicate key"),
    ("yaml-check-block", PART1, "answer: 2\n", "answer: [2\n", PART1, "YAML does not load"),
    # ids
    ("id-subject", "course.yml", "- 02-statistics", "- 02_Statistics", "course.yml", "is not an id"),
    ("id-topic", f"{SUBJECT}/subject.yml", "- 01-lists", "- Lists", "subject.yml", "is not an id"),
    ("id-check", PART2, "id: which-are-copies", "id: Which", PART2, "is not an id"),
    ("id-glossary", "library/glossary.yml", "mutable:\n  es", "Mutable:\n  es", "glossary.yml", "is not an id"),
    ("id-entry", "library/tools.yml", "id: python-docs", "id: python_docs", "tools.yml", "is not an id"),
    ("id-part-file", f"{TOPIC}/topic.yml", "- 02-copies.md", "- Copies.md", "topic.yml", "named with an id"),
    # files named by course.yml, subject.yml and topic.yml exist
    ("missing-subject", "course.yml", "- 02-statistics", "- 03-gone", "03-gone/subject.yml", "file not found"),
    ("missing-topic", f"{SUBJECT}/subject.yml", "- 01-lists", "- 02-gone", "02-gone/topic.yml", "file not found"),
    ("missing-part", f"{TOPIC}/topic.yml", "- 02-copies.md", "- 03-gone.md", "topic.yml", "file not found"),
    ("missing-exercise", f"{TOPIC}/topic.yml", "01-shopping-list.md", "02-gone.md", "topic.yml", "file not found"),
    ("missing-reading-check", f"{TOPIC}/topic.yml", "reading_check: reading-check.md",
     "reading_check: gone.md", "topic.yml", "file not found"),
    ("missing-quiz", f"{TOPIC}/topic.yml", "quiz: quiz.yml", "quiz: gone.yml", "topic.yml", "file not found"),
    # every [[...]] target exists
    ("ref-term", PART1, "[[mutable]]", "[[mutabel]]", PART1, "no glossary term 'mutabel'"),
    ("ref-entry", PART1, "[[video:names-and-values]]", "[[video:nope]]", PART1, "no library entry 'video:nope'"),
    ("ref-kind", PART1, "[[tool:python-docs]]", "[[course:python-docs]]", PART1, "'course:python-docs'"),
    ("ref-check-prompt", PART1, "a [[reference]] to each", "a [[pointer]] to each", PART1, "'pointer'"),
    ("ref-exercise", f"{TOPIC}/exercises/01-shopping-list.md", "[[reference]]", "[[ref]]", "shopping-list.md",
     "'ref'"),
    ("ref-resources", f"{TOPIC}/topic.yml", "- tool:python-docs", "- tool:gone", "topic.yml", "'tool:gone'"),
    ("ref-resources-kind", f"{TOPIC}/topic.yml", "- tool:python-docs", "- python-docs", "topic.yml",
     "must be kind:id"),
    ("ref-book", f"{SUBJECT}/subject.yml", "book:fluent-python", "book:gone", "subject.yml", "'book:gone'"),
    ("ref-see", "library/glossary.yml", "see: [mutable]\n\nmutable", "see: [gone]\n\nmutable", "glossary.yml",
     "'gone'"),
    ("ref-quiz-term", f"{TOPIC}/quiz.yml", "terms: [shallow-copy]", "terms: [deep-copy]", "quiz.yml",
     "'deep-copy'"),
    ("ref-check-term", PART2, "answer: [2, 3]", "answer: [2, 3]\nterms: [deep-copy]", PART2, "'deep-copy'"),
    ("check-terms-not-a-list", PART2, "answer: [2, 3]", "answer: [2, 3]\nterms: mutable", PART2,
     "'terms' must be a list"),
    ("ref-malformed", PART2, "When you need", "See [[Copy Rules]]. When you need", PART2, "is not a reference"),
    # answer within range and 1-based
    ("answer-high", PART1, "answer: 2\n", "answer: 4\n", PART1, "out of range"),
    ("answer-zero", PART1, "answer: 2\n", "answer: 0\n", PART1, "out of range"),
    ("answer-multi-high", PART2, "answer: [2, 3]", "answer: [2, 4]", PART2, "out of range"),
    ("answer-multi-not-list", PART2, "answer: [2, 3]", "answer: 2", PART2, "must be a list"),
    ("answer-multi-repeat", PART2, "answer: [2, 3]", "answer: [2, 2]", PART2, "repeats"),
    ("answer-single-list", PART1, "answer: 2\n", "answer: [2]\n", PART1, "one option number"),
    ("answer-quiz", f"{TOPIC}/quiz.yml", "answer: 2\n    explain: The copy", "answer: 3\n    explain: The copy",
     "quiz.yml", "out of range"),
    ("answer-bool", PART1, "answer: 2\n", "answer: true\n", PART1, "one option number"),
    # question shape
    ("question-type", PART1, "type: single", "type: open", PART1, "'type' must be one of"),
    ("question-options", PART2, '  - "`b = list(a)`"\n', "  - 3\n", PART2, "must be text"),
    ("question-id-twice", PART2, "id: which-are-copies", "id: what-a-list-stores", PART2, "used twice"),
    ("quiz-part", f"{TOPIC}/quiz.yml", "part: 02-copies", "part: 03-gone", "quiz.yml", "not a part of this topic"),
    ("check-nested", PART2, "```check\n", "> ```check\n", PART2, "must stand on its own"),
    # front matter and structure
    ("front-title", PART2, "title: Copies\n", "", PART2, "'title' is missing"),
    ("front-missing", PART2, "---\ntitle: Copies", "title: Copies", PART2, "front matter missing"),
    ("exercise-kind", f"{TOPIC}/exercises/01-shopping-list.md", "kind: code", "kind: essay", "shopping-list.md",
     "'kind' must be one of"),
    ("unknown-field", f"{TOPIC}/topic.yml", "status: active", "status: active\nreadingcheck: x.md", "topic.yml",
     "unknown field 'readingcheck'"),
    ("status", f"{SUBJECT}/subject.yml", "status: active", "status: started", "subject.yml",
     "'status' must be one of"),
    ("requires", "subjects/02-statistics/subject.yml", "requires: [01-python-basics]", "requires: [09-gone]",
     "subject.yml", "requires '09-gone'"),
    ("planned", "subjects/02-statistics/subject.yml", "planned: true", "planned: false", "subject.yml",
     "planned: true"),
    # widget src stays inside the topic folder
    ("widget-missing", PART1, "src: widgets/list-boxes.html", "src: widgets/gone.html", PART1, "file not found"),
    ("widget-not-html", PART1, "src: widgets/list-boxes.html", "src: quiz.yml", PART1, "must be an .html file"),
    ("widget-backslash", PART1, "src: widgets/list-boxes.html", "src: widgets\\list-boxes.html", PART1,
     "forward slashes"),
    ("widget-height", PART1, "height: 240", "height: tall", PART1, "'height'"),
    # rubrics are recognised and never renderable
    ("rubric-as-part", f"{TOPIC}/topic.yml", "- 02-copies.md", "- reading-check.rubric.md", "topic.yml",
     "is a rubric"),
    ("rubric-as-exercise", f"{TOPIC}/topic.yml", "01-shopping-list.md", "01-shopping-list.rubric.md", "topic.yml",
     "is a rubric"),
    ("rubric-orphan", f"{TOPIC}/topic.yml", "reading_check: reading-check.md\n", "", "reading-check.rubric.md",
     "rubric without a statement"),
    ("rubric-as-widget", PART1, "src: widgets/list-boxes.html", "src: reading-check.rubric.md", PART1,
     "names a rubric"),
    # library entries
    ("library-url", "library/tools.yml", "url: https://docs", "url: javascript:alert(1)//docs", "tools.yml",
     "must start with https://"),
    ("library-title", "library/videos.yml", "  title: Facts and myths about Python names and values\n", "",
     "videos.yml", "'title' is missing"),
    ("library-resource-kind", "library/resources.yml", "  kind: book\n", "", "resources.yml", "resource 'kind'"),
    ("library-paper-status", "library/papers.yml", "status: pending", "status: skimmed", "papers.yml",
     "'status' must be one of"),
    ("library-glossary-def", "library/glossary.yml", "  def: An object that can change", "  definition: An object",
     "glossary.yml", "'def' is missing"),
]


@pytest.mark.parametrize("rel,old,new,where,expected", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_each_rule_reports_one_line(course, rel, old, new, where, expected):
    edit(course, rel, old, new)
    found = messages(course)
    assert any(where in m and expected in m for m in found), found


def test_widget_src_with_dot_dot_is_rejected(course):
    edit(course, PART1, "src: widgets/list-boxes.html", f"src: {_outside_widget(course)}")
    assert any(PART1 in m and "leads outside the topic folder" in m for m in messages(course))


@pytest.mark.parametrize("src", ["/etc/passwd", "C:/Windows/win.ini", "C:widgets/list-boxes.html", "ABSOLUTE"])
def test_widget_src_absolute_is_rejected(course, src):
    if src == "ABSOLUTE":   # even an absolute path to the widget itself
        src = (course / TOPIC / "widgets" / "list-boxes.html").as_posix()
    edit(course, PART1, "src: widgets/list-boxes.html", f"src: '{src}'")
    assert any(PART1 in m and "absolute path" in m for m in messages(course))


def _symlink(link: Path, target: Path, directory: bool = False) -> None:
    try:
        os.symlink(target, link, target_is_directory=directory)
    except (OSError, NotImplementedError) as exc:   # Windows without Developer Mode
        pytest.skip(f"symlinks not available here ({type(exc).__name__})")


def test_widget_symlink_out_of_the_topic_is_rejected(course, tmp_path):
    secret = tmp_path / "secret.html"
    secret.write_text("<p>not course content</p>", encoding="utf-8")
    _symlink(course / TOPIC / "widgets" / "link.html", secret)
    edit(course, PART1, "src: widgets/list-boxes.html", "src: widgets/link.html")
    assert any("leads outside the topic folder" in m for m in messages(course))


def test_widget_folder_symlinked_out_of_the_topic_is_rejected(course, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "list-boxes.html").write_text("<p>x</p>", encoding="utf-8")
    shutil.rmtree(course / TOPIC / "widgets")
    _symlink(course / TOPIC / "widgets", outside, directory=True)
    assert any("leads outside the topic folder" in m for m in messages(course))


@pytest.mark.skipif(os.name != "nt", reason="junctions are a Windows feature")
def test_widget_folder_junction_out_of_the_topic_is_rejected(course, tmp_path):
    import _winapi   # junctions need no Developer Mode, unlike symlinks

    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "list-boxes.html").write_text("<p>x</p>", encoding="utf-8")
    shutil.rmtree(course / TOPIC / "widgets")
    _winapi.CreateJunction(str(outside), str(course / TOPIC / "widgets"))
    assert any("leads outside the topic folder" in m for m in messages(course))


def test_topic_file_gate(tmp_path):
    topic = tmp_path / "topic"
    (topic / "widgets").mkdir(parents=True)
    assert topic_file(topic, "widgets/a.html") == (topic / "widgets" / "a.html").resolve()
    assert topic_file(topic, "widgets/../widgets/a.html") == (topic / "widgets" / "a.html").resolve()
    for bad in ["", "../x.html", "widgets/../../x.html", "/x.html", "C:/x.html", "C:x.html",
                "\\\\server\\share\\x.html", "widgets\\a.html", str(topic / "widgets" / "a.html")]:
        with pytest.raises(ValueError):
            topic_file(topic, bad)


def test_problems_carry_the_file_line(course):
    edit(course, PART1, "answer: 2\n", "answer: 9\n")
    text = (course / PART1).read_text(encoding="utf-8").splitlines()
    fence = text.index("```check") + 1
    assert f"{PART1}:{fence}: check block: answer 9 is out of range: options are numbered 1 to 3" in messages(course)


def test_a_broken_file_does_not_hide_the_others(course):
    edit(course, "course.yml", "title: Example course", "title: [")
    (course / "library" / "videos.yml").write_text("- id: Bad\n", encoding="utf-8")
    found = messages(course)
    assert any(m.startswith("course.yml:") for m in found)
    assert any(m.startswith("library/videos.yml:") for m in found)


def test_ignored_files_and_folders(course):
    (course / "import").mkdir()
    (course / "import" / "notes.md").write_text("[[nothing]] {{ not yaml", encoding="utf-8")
    (course / TOPIC / "draft.md").write_text("no front matter", encoding="utf-8")
    assert messages(course) == []


def test_loading_never_writes_and_never_runs_programs(course, monkeypatch):
    def snapshot():
        return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(course.rglob("*")) if p.is_file()}

    def refuse(*args, **kwargs):
        raise AssertionError("learning.py must not start programs")

    before = snapshot()
    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(os, "system", refuse)
    assert load_course(course).problems == []
    assert snapshot() == before


def test_not_a_folder(tmp_path):
    problems = load_course(tmp_path / "nope").problems
    assert len(problems) == 1 and "not a folder" in str(problems[0])


def test_missing_library_files_are_empty(course):
    for name in ("papers.yml", "videos.yml"):
        (course / "library" / name).unlink()
    found = messages(course)
    assert found and all("no library entry" in m for m in found)


# --- the command ----------------------------------------------------------------

@pytest.fixture
def no_env(monkeypatch, tmp_path):
    monkeypatch.setenv("BATON_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.delenv("BATON_LEARNING_DIR", raising=False)


def test_cli_ok(no_env, capsys):
    assert main(["learn", "check", str(EXAMPLE)]) == 0
    assert "ok (2 subjects, 1 topics, 2 parts)" in capsys.readouterr().out


def test_cli_one_line_per_problem_and_nonzero_exit(no_env, course, capsys):
    edit(course, PART1, "[[mutable]]", "[[mutabel]]")
    edit(course, PART2, "answer: [2, 3]", "answer: [2, 4]")
    assert main(["learn", "check", str(course)]) == 1
    out = capsys.readouterr()
    lines = out.out.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith(f"{PART1}:") and "mutabel" in lines[0]
    assert lines[1].startswith(f"{PART2}:") and "out of range" in lines[1]
    assert "2 problem(s)" in out.err


def test_cli_defaults_to_the_setting(no_env, monkeypatch, capsys):
    monkeypatch.setenv("BATON_LEARNING_DIR", str(EXAMPLE))
    assert main(["learn", "check"]) == 0
    assert "ok" in capsys.readouterr().out


def test_cli_without_folder(no_env, capsys):
    assert main(["learn", "check"]) == 2
    assert "BATON_LEARNING_DIR is not set" in capsys.readouterr().err


def test_setting_is_unset_by_default(no_env, monkeypatch):
    from baton.config import Settings

    monkeypatch.setenv("BATON_USE_GH_CLI", "0")
    assert Settings().learning_dir == ""
    assert Settings.from_env().learning_dir == ""
    monkeypatch.setenv("BATON_LEARNING_DIR", str(EXAMPLE))
    assert Settings.from_env().learning_dir == str(EXAMPLE)


def test_planned_part_is_kept(course):
    edit(course, f"{TOPIC}/topic.yml", "  - 02-copies.md\n", "  - 02-copies.md\n  - title: Deep copies\n    planned: true\n")
    topic = load_course(course).subjects[0].topics[0]
    assert isinstance(topic.parts[1], Part) and topic.parts[2] == Planned("Deep copies")
