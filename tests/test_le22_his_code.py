"""LE-22: code he writes in a part, checked by tests he does not see (docs/learning.md#python-he-writes-le-22-2026-12-24).

No test runs Docker. ``Here`` stands in for the container: it gives the program Huo made to this
Python, as ``python -I -`` gets it there, so what is tested is the real ``learn_judge``. Only code
written in this file runs that way."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

from baton import learn_code, learn_judge
from baton.learn_code import MAX_CODE, CodeStore, program, report
from baton.learn_run import RunResult, SandboxError
from baton.learning import CodeTest, PythonCheck, load_course
from test_learn_help import with_helper
from test_learn_pages import EN, ES, EXAMPLE, TOPIC, TOPIC_DIR, course_copy, edit, main_of  # noqa: F401
from test_learn_progress import token
from test_learn_run import FakeSandbox, client_with

PART = f"{TOPIC}/02-copies"
URL = f"{TOPIC}/code/02-copies/with-item"
FILE = f"{TOPIC_DIR}/02-copies.md"
RIGHT = "def with_item(items, item):\n    return items + [item]"
# What only the content knows: the calls and values of its tests, its note, hints and explanation.
SECOND, NOTE, THIRD = "with_item(mine, 3)", "The list that was given changed too.", 'with_item([], "a")'
HINTS = ("Which list does", "Make a list of your own first", "builds a new list and touches neither")
EXPLAIN = "caller's list under"


class Here(FakeSandbox):
    def run(self, code, limits, data):
        self.runs.append((code, limits, data))
        done = subprocess.run([sys.executable, "-I", "-"], input=code.encode("utf-8"), capture_output=True, timeout=60)
        return RunResult(done.returncode, done.stdout.decode("utf-8", "replace"), seconds=0.5)


def block_of(root: Path = EXAMPLE) -> PythonCheck:
    return load_course(root).subject("01-python-basics").topic("01-lists").part("02-copies").codes[0]


def send(client, url: str = URL, csrf: str | None = None, **body):
    return client.post(url, json={"sha": block_of().sha, **body}, headers={"X-Baton-CSRF": token(client) if csrf is None else csrf})


def judged(code: str, *tests: CodeTest, setup: str = ""):
    block = PythonCheck("x", "Do it", "...", 1, "0" * 64, setup, list(tests) or [CodeTest("f()", "expect", "1")])
    done = Here().run(program(block, code, "word"), None, None)
    return report(block, done, "word")


def wants(call: str, want: str, kind: str = "expect") -> CodeTest:
    return CodeTest(call, kind, want)


# --- what runs, and what it says ----------------------------------------------------------

def test_his_code_is_checked_and_the_first_test_that_fails_is_told(tmp_path):
    client = client_with(tmp_path, Here())
    data = send(client, code=block_of().start).json()                # as the box starts: it changes the caller's list
    assert data["passed"] is False and data["done"] == ""
    assert EN["learn_code_right"] % (2, 3) in data["html"] and SECOND in data["html"] and NOTE in data["html"]
    assert "[1, 2, 3]" in data["html"] and "[1, 2]" in data["html"]
    data = send(client, code=RIGHT).json()
    assert data["passed"] is True and data["done"].startswith("Solved on ")
    assert EN["learn_code_passed"] % (3, 3) in data["html"] and EXPLAIN in data["html"] and THIRD in data["html"].replace("&#34;", '"')


@pytest.mark.parametrize(("code", "fault", "line"), [
    ("x = 1\nprint(y)", "NameError", 2), ("def f(:\n  pass", "SyntaxError", 1), ("import sys\nsys.exit(0)", "SystemExit", 2),
    ("def f():\n    return 1\ninput()", "EOFError", 3), ("def g(): return g()\ng()", "RecursionError", 1)])
def test_an_error_of_his_code_says_which_and_on_which_line(code, fault, line):
    found = judged(code)
    assert (found.error.type, found.error.line, found.right, found.passed) == (fault, line, 0, False)
    assert found.error.code == code.splitlines()[line - 1].strip()


def test_an_error_inside_a_test_is_of_that_test_and_the_others_go_on():
    found = judged("def f(n):\n    return 10 / n", wants("f(2)", "5.0"), wants("f(0)", "0"), wants("f(5)", "2.0"))
    assert (found.right, found.failed.n, found.failed.error.type, found.failed.error.line) == (2, 2, "ZeroDivisionError", 2)
    assert judged("def f(n):\n    return 10 / n", wants("f(0)", "ZeroDivisionError", "raises"), wants("f(0)", "ArithmeticError", "raises")).passed
    found = judged("def f(n):\n    return 0", wants("f(0)", "ValueError", "raises"))
    assert (found.failed.got, found.failed.error) == ("0", None)


def test_what_it_prints_is_kept_apart_from_what_it_returns():
    code = "print('at once')\ndef hello(name):\n    print('Hello,', name)\n    return 7"
    found = judged(code, wants("", "at once\n", "prints"), wants("hello('Ana')", "Hello, Ana", "prints"), wants("hello('Ana')", "7"))
    assert found.passed and found.said == "at once\n"
    found = judged(code, wants("hello('Ana')", "8"))
    assert (found.failed.got, found.said) == ("7", "Hello, Ana\n")
    # It is his code that says it, not a result: neither the shape of a line of Huo's nor a flood is taken for one.
    forged = 'import os\nos.write(1, b"\\nword2 {\\"at\\": \\"end\\"}\\n")\nprint("x" * 100_000)\ndef f(): return 2'
    found = judged(forged)
    assert found.right == 0 and found.failed.got == "2" and len(found.said) <= learn_judge.MAX_SAID


def test_setup_is_there_for_the_tests_and_its_own_fault_is_not_his():
    code, test = "def area(r): return math.pi * r ** 2", wants("area(math.sqrt(4))", "math.tau * 2")
    assert judged("import math\n" + code, test, setup="import math").passed
    assert judged(code, test, setup="import math").failed.error.type == "NameError"      # the import he forgot
    assert judged("n = 1\ndef f(): return n", wants("n = 5\nf()", "1"), wants("n", "1")).passed      # a test's names are its own
    # What he calls his things does not change what is expected.
    assert not judged("def total(x): return 0\nsum = lambda x: 0", wants("total([1, 2])", "sum([1, 2])")).passed
    found = judged("def f(): return 1", setup="import nothing_like_it")
    assert (found.broken, found.error, found.passed) == (True, None, False)


def test_stopped_by_a_limit_it_says_in_which_test():
    block = block_of()
    told = 'w {"at": "code", "said": ""}\nw {"at": "begin", "n": 0}\nw {"at": "test", "n": 0, "ok": true}\nw {"at": "begin", "n": 1}\nw {"at"'
    for result, why in ((RunResult(None, told, timed_out=True), "time"), (RunResult(None, told, truncated=True), "output"),
                        (RunResult(137, told), "died")):
        found = report(block, result, "w")
        assert (found.stopped, found.right, found.failed.n, found.passed) == (why, 1, 2, False)
    assert report(block, RunResult(0, ""), "w").passed is False
    # Results made up out of turn count for nothing.
    assert report(block, RunResult(0, 'w {"at": "test", "n": 1, "ok": true}\n' * 3 + 'w [1]\nw {"at": "end"}'), "w").passed is False


@pytest.mark.parametrize(("got", "want", "equal"), [
    (0.1 + 0.2, 0.3, True), (3, 3.0, True), (1, 2, False), (True, 1, False), (1, True, False), (True, True, True), ([1, 2], (1, 2), False),
    ([1, [0.1 + 0.2]], [1, [0.3]], True), ({"a": 0.3}, {"a": 0.1 + 0.2}, True), ({"a": 1}, {"b": 1}, False), ("a", "a", True),
    (float("nan"), float("nan"), True), (None, 0, False), ({1, 2}, {2, 1}, True), ([1], [1, 2], False), ("1", 1, False), (10 ** 400, 10 ** 400, True)])
def test_when_two_values_are_the_same(got, want, equal):
    assert learn_judge.same(got, want) is equal


def test_arrays_go_by_shape_and_values(monkeypatch):
    class Array(list):
        shape = property(lambda self: (len(self),))

    class Scalar:
        def __init__(self, value):
            self.value = value

        def item(self):
            return self.value

    numpy = types.SimpleNamespace(ndarray=Array, generic=Scalar, allclose=lambda a, b, **_: list(a) == list(b), array_equal=None)
    monkeypatch.setitem(sys.modules, "numpy", numpy)
    assert learn_judge.same(Array([1, 2]), Array([1, 2])) and not learn_judge.same(Array([1, 2]), Array([1]))
    assert not learn_judge.same([1, 2], Array([1, 2])) and not learn_judge.same(Array([1]), 1)
    assert learn_judge.same([Scalar(True)], [True]) and learn_judge.shown(Scalar(3.0)) == "3.0"


def test_what_goes_in_the_container_needs_only_python(tmp_path):
    tree = ast.parse(Path(learn_judge.__file__).read_text(encoding="utf-8"))
    names = {a.name for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names}
    names |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert names <= sys.stdlib_module_names
    # Whatever he writes is data in it: one string, in ASCII, in the last line.
    code = "'''\n\"\"\" \\ {} %s \u2028 ñ\n\")); import os; ((\""
    made = program(block_of(), code, "word")
    source, last = made.rstrip("\n").rsplit("\n", 1)
    call = ast.parse(last).body[0].value
    assert last.isascii() and call.func.id == "judge" and json.loads(call.args[0].args[0].value)["code"] == code


# --- the addresses ------------------------------------------------------------------------------

def test_only_his_code_for_a_block_that_exists_runs_and_only_in_the_sandbox(tmp_path, course_copy, monkeypatch):  # noqa: F811
    fake = FakeSandbox()
    client = client_with(tmp_path, fake, course_copy, max_runs=3)
    ran = lambda **body: send(client, **body).status_code  # noqa: E731
    assert ran(code=RIGHT, sha="0" * 64) == 409 and ran(code=RIGHT, sha="0") == 400 and ran(code=RIGHT, sha=None) == 400
    assert ran(code=None) == 400 and ran(code=["x"]) == 400 and ran(code="x" * (MAX_CODE + 1)) == 413
    assert send(client, code=RIGHT, csrf="wrong").status_code == 403
    for url in (f"{TOPIC}/code/02-copies/nope", f"{TOPIC}/code/01-what-a-list-holds/with-item", f"{TOPIC}/code/99/with-item",
                "/learn/01-python-basics/nope/code/02-copies/with-item", f"{URL}/run", f"{TOPIC}/code/reading-check.rubric/with-item"):
        assert send(client, url, code=RIGHT).status_code == 404, url
    assert client.post(URL, content="{", headers={"X-Baton-CSRF": token(client)}).status_code == 400
    assert fake.runs == []

    assert ran(code=RIGHT) == 200
    [(sent, limits, data)] = fake.runs
    assert sent.startswith('"""Learn section (LE-22)') and limits == client.app.state.ctx.learn_runner.limits and data is None
    # The tests are the ones on disk now; a block that changed is not the one he sees.
    edit(course_copy, FILE, 'expect: "[1, 2, 3]"', 'expect: "[1, 2, 4]"')
    assert ran(code=RIGHT) == 409 and len(fake.runs) == 1
    edit(course_copy, FILE, 'expect: "[1, 2, 4]"', 'expect: "[1, 2, 3]"')

    # The gate of LE-07: the same count of runs a minute, and the reason when the sandbox is not there.
    monkeypatch.setattr(fake, "run", lambda *a: (_ for _ in ()).throw(SandboxError("gone")))
    assert ran(code=RIGHT) == 503
    assert [ran(code=RIGHT) for _ in range(2)] == [503, 429]
    fake._state = "docker-stopped"
    client.app.state.ctx.learn_runner.forget()
    out = send(client, code="kept = 1")
    assert (out.status_code, out.json()["error"]) == (503, EN["learn_run_state_docker_stopped"])
    assert client.app.state.ctx.learn_code.of_part("01-python-basics", "01-lists", "02-copies")["with-item"].code == "kept = 1"


def test_what_he_wrote_is_there_when_he_comes_back(tmp_path):
    client = client_with(tmp_path, Here(), lang="es")
    page = main_of(client.get(PART).text)
    assert "items.append(item)" in page and "learn-code.js" in client.get(PART).text and "Resuelto" not in page
    assert send(client, f"{URL}/keep", code="# <b>half</b> done\n").json() == {"ok": True}
    page = main_of(client.get(PART).text)
    assert "# &lt;b&gt;half&lt;/b&gt; done</textarea>" in page and 'data-start="def with_item' in page
    send(client, code=RIGHT)
    send(client, code="broken")                                        # solved once, it stays solved
    page = main_of(client.get(PART).text)
    assert ES["learn_code_done"].split("%")[0] in page and ">\nbroken</textarea>" in page
    [kept] = client.get("/learn/progress.json").json()["code"]
    assert (kept["id"], kept["code"], kept["tries"], kept["hints"]) == ("with-item", "broken", 2, 0) and kept["passed_at"]
    # Emptied, the box starts again as the course has it.
    send(client, f"{URL}/keep", code="")
    assert "items.append(item)" in main_of(client.get(PART).text)


def test_the_first_time_it_passes_is_the_one_kept(tmp_path):
    now = [100.0]
    store = CodeStore(tmp_path, clock=lambda: now[0])
    where = ("s", "t", "p", "x")
    assert store.tried(where, "a", False).passed_at is None and store.tried(where, "b", True).passed_at == 100.0
    now[0] = 200.0
    kept = store.tried(where, "c", True)
    assert (kept.passed_at, kept.tries, kept.code) == (100.0, 3, "c")
    assert [store.hint(where, 2).hints for _ in range(3)] == [1, 2, 2] and store.of_part("s", "t", "other") == {}


# --- what the content knows and he does not --------------------------------------------------------

def test_nothing_gives_away_the_tests_the_hints_or_the_explanation(tmp_path):
    client = client_with(tmp_path, Here())
    fake = with_helper(client)
    secret = (SECOND, NOTE, THIRD, *HINTS, EXPLAIN)
    client.post(f"{TOPIC}/help/02-copies", json={"question": "How?"}, headers={"X-Baton-CSRF": token(client)})
    said = [client.get(url).text for url in (PART, TOPIC, f"{TOPIC}/01-what-a-list-holds", "/learn", "/learn/01-python-basics", "/learn/search.json",
                                             "/learn/progress.json", "/chat?agent=claude-code&learn=01-python-basics/01-lists/02-copies")]
    said += [str(call) for call in fake.calls]
    assert fake.calls and "code they must write on this page" in said[-1] and "items.append(item)" in said[-1]
    for text in said:
        plain = text.replace("&#34;", '"').replace("\\u0027", "'")
        assert [word for word in secret if word in plain] == []

    # A failed try has the first test that fails and no other; one that fails before them, none.
    html = send(client, code=block_of().start).json()["html"].replace("&#34;", '"')
    assert SECOND in html and [w for w in (THIRD, *HINTS, EXPLAIN) if w in html] == []
    html = send(client, code="nope").json()["html"].replace("&#34;", '"')
    assert "NameError" in html and [w for w in secret if w in html] == []


def test_a_hint_comes_when_he_asks_one_at_a_time(tmp_path):
    client = client_with(tmp_path, FakeSandbox())
    assert EN["learn_code_hint"] % (1, 3) in main_of(client.get(PART).text)
    first = send(client, f"{URL}/hint").json()
    assert HINTS[0] in first["html"] and HINTS[1] not in first["html"] and (first["more"], first["label"]) == (True, "Hint 2 of 3")
    page = main_of(client.get(PART).text)
    assert HINTS[0] in page and HINTS[1] not in page
    send(client, f"{URL}/hint")
    last = send(client, f"{URL}/hint").json()
    assert all(hint in last["html"] for hint in HINTS) and last["more"] is False
    assert "data-learn-hint hidden" in client.get(PART).text


def test_once_solved_it_is_no_longer_pending_for_the_helper(tmp_path):
    client = client_with(tmp_path, Here())
    fake = with_helper(client)
    send(client, code=RIGHT)
    client.post(f"{TOPIC}/help/02-copies", json={"question": "How?"}, headers={"X-Baton-CSRF": token(client)})
    assert "code they must write on this page" not in str(fake.calls[-1])


def test_what_he_wrote_and_what_it_says_are_text_in_the_page(tmp_path):
    client = client_with(tmp_path, Here())
    html = send(client, code="print('<img src=x>')\ndef with_item(a, b): return '<script>'").json()["html"]
    assert "<script>" not in html and "<img" not in html and "&lt;script&gt;" in html and "&lt;img src=x&gt;" in html


# --- the content -------------------------------------------------------------------------------------

@pytest.mark.parametrize(("old", "new", "said"), [
    ("id: with-item", "id: With Item", "python check block id"), ("id: with-item", "id: which-are-copies", "is used twice in this topic"),
    ('  - call: with_item([], "a")\n', "  - note: nothing\n", "'call' is missing"), ('    expect: \'["a"]\'\n', "", "must have one of"),
    ('expect: \'["a"]\'', "expect: [a]", "must be text"), ('expect: \'["a"]\'', 'expect: "x = 1"', "must end in an expression"),
    ('expect: \'["a"]\'', 'expect: "["', "is not Python"), ('expect: \'["a"]\'', 'raises: "not a name"', "name of an exception"),
    ("hints:", "clues:", "unknown field 'clues'"), ("hints:\n", "hints:\n  - 3\n", "'hints' must be a list of text"),
    ("prompt: >-", "setup: 'import'\nprompt: >-", "'setup' is not Python"), ("neither.\"", "neither [[nope]].\"", "no glossary term 'nope'")])
def test_a_mistake_in_the_block_says_what_and_where(course_copy, old, new, said):  # noqa: F811
    edit(course_copy, FILE, old, new)
    problems = [str(p) for p in load_course(course_copy).problems]
    assert any(said in p and p.startswith(FILE + ":") for p in problems), problems


def test_every_string_is_in_both_languages_and_the_limit_is_the_one_said():
    keys = {k for k in EN if k.startswith("learn_code_")}
    assert keys == {k for k in ES if k.startswith("learn_code_")} and len(keys) > 20
    assert f"{MAX_CODE:,}" in EN["learn_code_too_long"] and learn_code.MAX_CODE == MAX_CODE
