"""HX-94: a model that has just appeared says so, in the list of the chat and in Settings."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from baton import db, new_models
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401

DAY = 86400
SHOTS = os.environ.get("HUO_SHOTS", "")


def test_what_was_there_is_not_new_and_what_comes_is_for_two_weeks(tmp_path):
    def look(models, now):
        return new_models.fresh(tmp_path, "codex", models, now)
    assert look(["a", "b"], 100 * DAY) == set()                 # the first list
    assert look(["a", "b", "c"], 101 * DAY) == {"c"}
    assert look(["a", "c"], 114 * DAY) == {"c"}
    assert look(["a", "b", "c"], 116 * DAY) == set()            # two weeks later, and one that went and came is not new
    assert new_models.fresh(tmp_path, "gemini", ["a"], 116 * DAY) == set()
    db.set_meta_value(tmp_path, new_models.KEY + "codex", "[not json")
    assert look(["a", "z"], 117 * DAY) == set()                 # what was kept is broken: as the first time
    db.set_meta_value(tmp_path, new_models.KEY + "codex", json.dumps({"a": "x"}))
    assert look(["a"], 118 * DAY) == set()


def _one_is_new(app):
    """All seen long ago but the last."""
    data, models = app.state.ctx.settings.data_dir, list(app.state.ctx.catalog_fn("claude-code"))
    db.set_meta_value(data, new_models.KEY + "claude-code", json.dumps({m: 0 for m in models[:-1]} | {models[-1]: time.time() - DAY}))
    return models


def test_the_lists_know_it(huo):  # noqa: F811
    app, client, _ = huo
    models = _one_is_new(app)
    said = client.get("/api/agent-models?agent=claude-code").json()
    assert said["new"] == [models[-1]] and [row["id"] for row in said["all"] if row["new"]] == [models[-1]]
    assert f'"new_models": ["{models[-1]}"]' in client.get("/chat?agent=claude-code").text


@browser_only
def test_the_word_is_beside_its_name(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app, _, _ = huo
    models = _one_is_new(app)
    with chat_site(app) as base:
        for width, height in ((1440, 900), (390, 820)):
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto(base + "/chat?agent=claude-code")
            page.locator('.cc-chip[data-chip="model"], [data-cc-chip="model"]').first.click()
            rows = page.locator(".cc-pop-opt")
            expect(rows.first).to_be_visible()
            assert rows.count() >= len(models)
            expect(page.locator(".cc-pop-tag.news")).to_have_count(1)
            expect(page.locator(".cc-pop-tag.news")).to_have_text("new")
            if SHOTS:
                Path(SHOTS).mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(Path(SHOTS) / f"new-model-{width}.png"))
            page.close()
