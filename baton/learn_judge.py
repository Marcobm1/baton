"""Learn section (LE-22): what runs his code and its tests, inside the container.

Huo never calls ``judge``: ``learn_code.program`` sends the text of this file on the
container's standard input, followed by one line that calls it. So it has the standard
library only, and it writes what happened as lines of JSON, each after a word that is
new for every run (``nonce``): whatever his code prints is not taken for a result.

His code could find the tests from inside (they are in the same process) or make up a
result. It is his own exercise, on his own computer; what must hold is that nothing gets
out of the container, and that is ``learn_run``'s part.
"""

from __future__ import annotations

import ast
import io
import json
import math
import os
import sys
import traceback

YOURS = "<your code>"
TESTS = "<test>"
MAX_SAID = 8_000        # characters of what his code prints, each time
MAX_VALUE = 600         # of a value, an error or a line of his code


class Kept(io.TextIOBase):
    """Standard output while his code runs: the first ``MAX_SAID`` characters."""

    def __init__(self):
        self.parts, self.size = [], 0

    def writable(self):
        return True

    def write(self, text):
        if self.size < MAX_SAID:
            self.parts.append(text[:MAX_SAID - self.size])
        self.size += len(text)
        return len(text)

    def take(self):
        text = "".join(self.parts)
        self.parts, self.size = [], 0
        return text


def plain(value):
    """A NumPy scalar as the Python number it is."""
    numpy = sys.modules.get("numpy")
    return value.item() if numpy is not None and isinstance(value, numpy.generic) else value


def same(got, want):
    """Whether two values are the same one for an exercise: ``0.1 + 0.2`` is ``0.3``, ``True`` is
    not ``1``, a list is not a tuple, and an array is compared by its shape and its values."""
    numpy = sys.modules.get("numpy")
    if numpy is not None and (isinstance(got, numpy.ndarray) or isinstance(want, numpy.ndarray)):
        if not (isinstance(got, numpy.ndarray) and isinstance(want, numpy.ndarray)) or got.shape != want.shape:
            return False
        try:
            return bool(numpy.allclose(got, want, rtol=1e-9, atol=1e-12, equal_nan=True))
        except TypeError:                                  # text or objects
            return bool(numpy.array_equal(got, want))
    got, want = plain(got), plain(want)
    if isinstance(got, bool) or isinstance(want, bool):
        return got is want
    if isinstance(got, (int, float)) and isinstance(want, (int, float)):
        if isinstance(got, float) or isinstance(want, float):
            return math.isclose(got, want, rel_tol=1e-9, abs_tol=1e-12) or (got != got and want != want)
        return got == want
    for kind in (list, tuple):
        if isinstance(got, kind) or isinstance(want, kind):
            return (isinstance(got, kind) and isinstance(want, kind) and len(got) == len(want)
                    and all(same(a, b) for a, b in zip(got, want, strict=True)))
    if isinstance(got, dict) and isinstance(want, dict):
        return got.keys() == want.keys() and all(same(got[key], want[key]) for key in want)
    return bool(got == want)


def same_text(got, want):
    """What was printed, whatever the spaces at the end of a line or of the text."""
    def lines(text):
        return [line.rstrip() for line in text.rstrip().splitlines()]

    return lines(got) == lines(want)


def shown(value):
    try:
        text = repr(plain(value))
    except Exception as exc:  # silent: his object's own repr fails; its type is what can be said of it
        text = f"<{type(value).__name__}: repr() raised {type(exc).__name__}>"
    return text if len(text) <= MAX_VALUE else text[:MAX_VALUE] + "…"


def fault(exc, code):
    """An exception as data, with the line of his code it comes from."""
    lines, at = code.splitlines(), None
    if isinstance(exc, SyntaxError) and exc.filename == YOURS:
        at, text = exc.lineno, exc.msg
    else:
        for frame in traceback.extract_tb(exc.__traceback__):
            if frame.filename == YOURS:
                at = frame.lineno
        try:
            text = str(exc)
        except Exception:  # silent: his exception cannot say what it is; its name is given
            text = ""
    line = lines[at - 1].strip() if at and at <= len(lines) else ""
    return {"type": type(exc).__name__, "text": (text or "")[:MAX_VALUE], "line": at, "code": line[:MAX_VALUE]}


def run(source, space, name):
    """Run ``source``; the value of its last line when that is an expression."""
    tree = ast.parse(source, name)
    last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
    exec(compile(tree, name, "exec", dont_inherit=True), space)
    return eval(compile(ast.Expression(last.value), name, "eval", dont_inherit=True), space) if last else None


def judge(job, nonce):
    """``job``: ``{"code", "setup", "tests": [{"call", "expect" | "prints" | "raises"}]}``."""
    out = os.dup(1)

    def tell(**what):
        os.write(out, f"\n{nonce} {json.dumps(what)}\n".encode("ascii"))

    said = Kept()
    sys.stdout = sys.stderr = said
    code, setup = job["code"], job["setup"]
    his, clean = {"__name__": "__main__"}, {"__name__": "__main__"}
    try:
        exec(compile(code, YOURS, "exec", dont_inherit=True), his)
    except BaseException as exc:  # silent: told in the result, also when his code calls exit()
        return tell(at="code", said=said.take(), error=fault(exc, code))
    first = said.take()
    tell(at="code", said=first)
    try:
        run(setup, clean, TESTS)
    except BaseException as exc:  # silent: told in the result
        return tell(at="setup", error=fault(exc, code))
    for n, test in enumerate(job["tests"]):
        tell(at="begin", n=n)
        said.take()
        ok, got, error = False, "", None
        # What the tests prepare is theirs: his functions do not see it, so an import he forgot is an error here
        # too. And a name a test gives does not reach the next one.
        space = {**clean, **his}
        try:
            value = run(test["call"], space, TESTS)
            if "prints" in test:
                got = said.take() if test["call"] else first
                ok = same_text(got, test["prints"])
            elif "raises" in test:
                got = shown(value)
            else:
                got, ok = shown(value), same(value, run(test["expect"], clean, TESTS))
        except BaseException as exc:  # silent: told in the result
            error = fault(exc, code)
            ok = "raises" in test and test["raises"] in [kind.__name__ for kind in type(exc).__mro__]
        tell(at="test", n=n, ok=ok, got=got, said=said.take(), error=None if ok else error)
    tell(at="end")
