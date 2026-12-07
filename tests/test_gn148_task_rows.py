"""GN-148: status by shape, a monochrome agent mark, and the PR checks chip on task rows."""
from pathlib import Path
from types import SimpleNamespace

from baton import task_card, web
from baton.i18n import STRINGS

STATIC = Path(web.__file__).parent / "static"


def _task(**kw):
    base = dict(id="t1", priority="normal", status="done", pr_url="https://github.com/me/app/pull/7", merged=False, agent="codex",
                where="local", finished=True, finished_at=2.0, started_at=1.0, created_at=0.5,
                message="", summary="", steps=[])
    return SimpleNamespace(**{**base, **kw})


def test_chip_follows_the_cached_checks_of_an_open_pr():
    for checks, text in (("passed", "pr_chip_ready"), ("failed", "pr_chip_failing"), ("pending", "pr_chip_running")):
        pulls = {"me/app": [{"number": 7, "title": "x", "checks": checks}]}
        assert task_card.pr_checks_chip(_task(), pulls)[0] == text


def test_no_chip_without_an_open_pr_or_reported_checks():
    pulls = {"me/app": [{"number": 7, "title": "x", "checks": "none"}]}
    assert task_card.pr_checks_chip(_task(), pulls) is None
    assert task_card.pr_checks_chip(_task(), {"me/app": []}) is None          # closed or merged
    assert task_card.pr_checks_chip(_task(merged=True), pulls) is None
    assert task_card.pr_checks_chip(_task(pr_url=""), pulls) is None
    assert task_card.pr_checks_chip(_task(status="failed"), pulls) is None


def test_card_carries_mark_and_chip_text():
    t = STRINGS["en"]
    pulls = {"me/app": [{"number": 7, "title": "x", "checks": "failed"}]}
    out = task_card.card(_task(), 10.0, t, None, pulls)
    assert out["mark"] == "Cx" and out["pr_chip"] == {"text": "✗ checks failing", "cls": "pr-bad"}
    assert task_card.card(_task(where="cloud"), 10.0, t)["mark"] == "☁"


def test_shapes_are_in_the_stylesheet_and_queued_is_no_longer_amber():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    for rule in (".st-running .st-glyph", ".st-queued .st-glyph", ".st-failed .st-glyph", ".agent-mark"):
        assert rule in css
    assert ".task-card.st-running, .task-card.st-queued { --st-color: var(--warn)" not in css
    assert "prefers-reduced-motion: reduce) { .st-running .st-glyph { animation: none" in css
