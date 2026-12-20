"""TL-08: the Ctrl+K palette is also the action layer.

A control marked data-palette="Label" becomes a palette row that presses the real control
(its two-step guard and form token stay); New task, Paper/Night and Mark all seen are
actions on every page; ">" lists actions only; rows are ranked by how they match, then by
recency, with the matched letters in bold. The ranking is tested with Node, the rest in
Chromium (both skipped where missing)."""

from __future__ import annotations

import html as html_lib
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from baton.i18n import strings
from browser_proxy import serve_from
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_gn160_merge_now import SHA, FakeGitHub, _app, pr

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "baton/static/workspace-jump.js"
BASE = "http://testserver"

RANKING = r"""
const assert = require("node:assert/strict");
const p = require(process.argv[1]);
const titles = list => list.map(x => x.title);
const items = [
  {title: "Emerge"}, {title: "Open merge"}, {title: "Merge now"}, {title: "Merge"},
  {title: "Tasks", href: "/tasks"}, {title: "New task", href: "/tasks/new"},
];
// Whole name, then prefix, then word start, then anywhere in the name.
const merge = p.rank(items, "merge", []);
assert.deepEqual(titles(merge), ["Merge", "Merge now", "Open merge", "Emerge"]);
assert.deepEqual(merge.map(x => x.kind), [p.WHOLE, p.PREFIX, p.WORD, p.INSIDE]);
// Where the bold letters go.
assert.deepEqual(merge.map(x => [x.at, x.len]), [[0, 5], [0, 5], [5, 5], [1, 5]]);
// Case and spaces do not matter.
assert.deepEqual(titles(p.rank(items, "  MERGE N ", [])), ["Merge now"]);
// The link counts after the name, with no letters to bold.
const link = p.rank(items, "/new", []);
assert.deepEqual(titles(link), ["New task"]);
assert.equal(link[0].kind, p.LINK);
assert.equal(link[0].at, -1);
// Within one kind, the most recent choice first; otherwise the order the rows came in.
const two = [{title: "Mark all seen"}, {title: "Manage", href: "/m"}, {title: "Make"}];
assert.deepEqual(titles(p.rank(two, "ma", [])), ["Mark all seen", "Manage", "Make"]);
assert.deepEqual(titles(p.rank(two, "ma", ["action:Make", "/m"])), ["Make", "Manage", "Mark all seen"]);
// Recency never lifts a weaker match over a better one.
assert.deepEqual(titles(p.rank(items, "merge", ["action:Emerge"])).slice(-1), ["Emerge"]);
// One typo only when nothing else matched, and only from four letters.
assert.deepEqual(titles(p.rank(items, "tsaks", [])), ["Tasks"]);
assert.equal(p.rank(items, "tsaks", [])[0].kind, p.TYPO);
assert.deepEqual(titles(p.rank(items, "tsk", [])), []);
assert.deepEqual(titles(p.rank([{title: "Tasks"}, {title: "Tsaks x"}], "tsaks", [])), ["Tsaks x"]);
// An empty query keeps every row, recent first.
assert.deepEqual(titles(p.rank(two, "", ["/m"])), ["Manage", "Mark all seen", "Make"]);
"""


def test_the_ranking_orders_by_match_then_recency():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the palette ranking test")
    # node can take over 10 s to start on a busy Windows runner
    subprocess.run([node, "-e", RANKING, str(SCRIPT)], check=True, timeout=60)


def test_the_palette_words_come_from_i18n():
    source = SCRIPT.read_text(encoding="utf-8")
    for word in ("Favorito", "Favourite", "Reciente", "Recent", '"Chat'):
        assert word not in source, word
    for lang in ("en", "es"):
        t = strings(lang)
        for key in ("jump_star", "jump_starred", "jump_recent", "jump_chat", "jump_action", "jump_here",
                    "jump_no_actions", "jump_paper", "jump_night"):
            assert t[key], (lang, key)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_merge_now_is_marked_for_the_palette(tmp_path, monkeypatch, lang):
    t = strings(lang)
    client, _ = _app(tmp_path, monkeypatch, FakeGitHub(pr()), lang)
    page = html_lib.unescape(client.get("/tasks/t1").text)
    go = re.search(r"<button[^>]*data-step-go[^>]*>", page[page.index("merge-now-form"):])[0]
    assert f'data-palette="{t["next_merge_now"]}"' in go
    dialog = re.search(r'<dialog id="workspace-jump".*?>', page, re.S)[0]
    for attr, key in (("data-star", "jump_star"), ("data-here", "jump_here"), ("data-night", "jump_night"),
                      ("data-mark-all", "needs_mark_all"), ("data-no-actions", "jump_no_actions")):
        assert f'{attr}="{t[key]}"' in dialog, attr


def _page(browser, client):
    context = browser.new_context(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")
    context.add_init_script("window.EventSource = undefined")
    context.route(f"{BASE}/**", serve_from(client))
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    assert page.goto(BASE + "/tasks/t1").ok
    return context, page, errors


def test_choosing_merge_now_presses_the_real_button(chromium, tmp_path, monkeypatch):  # noqa: F811
    browser, expect = chromium
    t = strings("en")
    gh = FakeGitHub(pr())
    client, store = _app(tmp_path, monkeypatch, gh)
    context, page, errors = _page(browser, client)
    try:
        field = page.locator("#workspace-jump input")
        rows = page.locator("#jump-list [role=option]")
        # An empty query already offers the page's own action.
        page.keyboard.press("Control+k")
        expect(field).to_be_focused()
        expect(rows.filter(has_text="Merge now")).to_have_count(1)
        # ">" lists actions only: no page of the side navigation.
        field.fill(">")
        expect(rows.first).to_be_visible()
        assert not page.locator("#jump-list [role=option][href='/tasks']").count()
        assert rows.filter(has_text=t["jump_night"]).count() + rows.filter(has_text=t["jump_paper"]).count() == 1
        field.fill(">merge")
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("Merge now")
        expect(rows.first).to_contain_text(t["jump_here"])
        expect(rows.first.locator("b")).to_have_text("Merge")      # the matched letters in bold
        page.keyboard.press("Enter")
        expect(field).to_be_hidden()
        # The real button got the press: the two-step guard asks first, nothing is merged yet.
        go = page.locator(".merge-now-form [data-step-go]")
        expect(page.locator(".merge-now-form")).to_have_class(re.compile(r"\bis-armed\b"))
        expect(go).to_have_text(t["merge_now_confirm"].format(number=7, sha=SHA[:7]))
        expect(go).to_be_focused()
        assert gh.merged == []
        # The second tap merges, with the page's own form token and head commit.
        page.wait_for_timeout(450)    # task-live.js ignores a second tap in the first 400 ms
        go.click()
        page.wait_for_function("() => !document.querySelector('.merge-now-form')", timeout=8000)
        assert gh.merged == [("u/demo", 7, SHA)] and store.get("t1").merged
        assert not errors, errors
    finally:
        context.close()


def test_night_is_an_action_on_every_page(chromium, tmp_path, monkeypatch):  # noqa: F811
    browser, expect = chromium
    t = strings("en")
    client, _ = _app(tmp_path, monkeypatch, FakeGitHub(pr()))
    context, page, errors = _page(browser, client)
    try:
        page.evaluate("window.HuoTheme.apply('light')")
        page.keyboard.press("Control+k")
        field = page.locator("#workspace-jump input")
        field.fill("night")
        row = page.locator("#jump-list [role=option]").first
        expect(row).to_contain_text(t["jump_night"])
        expect(row).to_contain_text(t["jump_action"])
        page.keyboard.press("Enter")
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.keyboard.press("Control+k")
        page.locator("#workspace-jump input").fill(">paper")
        expect(page.locator("#jump-list [role=option]").first).to_contain_text(t["jump_paper"])
        page.keyboard.press("Enter")
        expect(page.locator("html")).to_have_attribute("data-theme", "light")
        # A query with no action says so instead of an empty box.
        page.keyboard.press("Control+k")
        page.locator("#workspace-jump input").fill(">zzzz")
        expect(page.locator("#workspace-jump [role=status]")).to_have_text(t["jump_no_actions"])
        assert not errors, errors
    finally:
        context.close()
