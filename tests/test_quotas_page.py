"""The /quotas page: one colour for every bar, no stripes or ticks, and a
countdown to each provider's next reset (Marco, 2026-12-01)."""

import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import github, quotas
from baton.config import Settings
from baton.web import create_app

STATIC = Path(__file__).resolve().parents[1] / "baton" / "static"


def _view(kind, used, resets_in, provider="codex"):
    now = time.time()
    w = quotas.Window(provider, kind, used, now + resets_in if resets_in else None, now - 60, "codex-logs")
    return w.view(now)


def test_next_reset_is_the_soonest_window():
    windows = {"5h": _view("5h", 40, 3600), "week": _view("week", 30, 3 * 86400)}
    nr = quotas.next_reset(windows)
    assert nr["kind"] == "5h" and not nr["blocked"]
    assert nr["resets_at"] == windows["5h"]["resets_at"]


def test_an_exhausted_window_wins_even_if_another_resets_sooner():
    # The 5-hour window resets in an hour, but the week is used up for two days:
    # the provider is unusable until the week resets.
    windows = {"5h": _view("5h", 10, 3600), "week": _view("week", 99, 2 * 86400)}
    nr = quotas.next_reset(windows)
    assert nr["kind"] == "week" and nr["blocked"]


def test_no_reset_time_means_no_countdown():
    assert quotas.next_reset({"5h": _view("5h", 40, None)}) is None
    assert quotas.next_reset({}) is None
    # Old-style views without the keys (as in older tests) do not break the grouping.
    assert quotas.by_provider([{"provider": "x", "kind": "5h", "age_s": 1, "source": "manual"}])[0]["next_reset"] is None


@pytest.mark.parametrize("lang, label", [("en", "Usable in"), ("es", "Disponible en")])
def test_quotas_page_shows_countdowns_and_one_bar_colour(tmp_path, monkeypatch, lang, label):
    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    views = [_view("5h", 20, 2 * 3600, "claude"), _view("week", 97, 86400, "codex"),
             _view("5h", 10, None, "gemini")]
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: views)
    page = TestClient(create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False))).get("/quotas").text

    assert "/static/quotas.js" in page and re.search(r'data-now="\d+"', page)
    # The big counter is for the one that cannot be used (HX-104); each window says its reset beside its bar.
    assert page.count('class="q-count"') == 1 and page.count('class="q-when"') == 3
    assert page.count("q-next blocked") == 1 and label in page
    # The bar shows what is left (80 % for Claude's 5-hour window), and a mark where an even spend would be: two
    # hours of five are left. Gemini does not say when it resets, so it has no mark.
    assert re.search(r'class="fill" style="width: 80(\.0)?%"', page)
    assert re.search(r'class="q-even" style="left: 40(\.0)?%"', page) and page.count('class="q-even"') == 2
    assert re.findall(r'data-pace="(\w+)"', page) == ["down", "out"]


def test_bars_share_one_colour_and_lose_their_stripes():
    css = (STATIC / "style.css").read_text(encoding="utf-8") + (STATIC / "quotas.css").read_text(encoding="utf-8")
    quota_rules = [line for line in css.splitlines()
                   if line.startswith((".quota", ".q-row", ".tok[", ".spark"))]
    assert not [line for line in quota_rules
                if re.search(r"var\(--(claude|openai|gemini|opencode)\)", line)]
    assert "border-left" not in "".join(line for line in quota_rules if line.startswith(".q-row"))


def test_countdown_script_never_reloads_in_a_loop():
    js = (STATIC / "quotas.js").read_text(encoding="utf-8")
    # Only windows still in the future when the page loaded count down, and the
    # reload is scheduled once.
    assert "> startNow" in js and "if (!reloadAt)" in js
