"""HX-135: the words of a script are found by halves, once for each language, and nobody goes over all of them on a page."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import baton
from baton.i18n import strings
from baton.tongue import Words, _asked, under

HERE = Path(baton.__file__).parent
USED = sorted({m for path in [*HERE.glob("routes/*.py"), HERE / "web.py"] for m in re.findall(r'under\((?:ctx\.)?t, "(\w+)"', path.read_text(encoding="utf-8"))})


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_same_words_as_going_over_all_of_them(lang):
    own, said = Words("en", "Huo"), strings(lang, "Huo")
    token = _asked.set(lang)
    try:
        assert len(USED) > 20
        for prefix in [*USED, "", "zz_none", "a", "wb"]:
            slow = {k: v for k, v in said.items() if k.startswith(prefix)}
            assert under(own, prefix, 0) == slow == under(said, prefix, 0), prefix
            assert under(own, prefix) == {k[len(prefix):]: v for k, v in slow.items()}, prefix
        assert all(under(own, prefix) for prefix in USED)       # none asks for words that are no longer there
    finally:
        _asked.reset(token)


def test_a_change_of_language_is_seen_at_once():
    own = Words("en", "Huo")
    before = under(own, "ls_")
    own.change_to("es")
    assert under(own, "ls_") == under(strings("es", "Huo"), "ls_") != before


def test_no_page_goes_over_all_the_words():
    # Each time is a third of a millisecond, and a page had more than twenty: `under` finds a group without that.
    slow = [f"{path.name}:{at}" for path in [*HERE.glob("routes/*.py"), HERE / "web.py"]
            for at, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if re.search(r"\bt\.items\(\)|\bfor \w+ in (ctx\.)?t\b(?!\.)", line)]
    assert not slow, "use baton.tongue.under: " + ", ".join(slow)
