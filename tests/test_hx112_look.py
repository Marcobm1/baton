"""HX-112: a helper beside its conversation, as a bot of Orca is: its row in the side list, its home in the panel, and headings that fold."""

from __future__ import annotations

import pytest

from baton import aide_looks as al, aides, db, recurring as rc
from baton.aide_looks import Proposal
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx91_pages import desk  # noqa: F401
from test_hx108_aides import new
from test_hx108_pages import own, picture

EN = STRINGS["en"]
WHY = Proposal("Fix the two checks that fail on #554", "They have been red since this morning, and nobody has looked at them.", "Look at why the checks of #554 fail.", "https://github.com/marco/web/pull/554")


def busy(huo):  # noqa: F811
    """A helper with something in each part, another one that waits for him and one that has done nothing."""
    ctx = huo[0].state.ctx
    data = ctx.settings.data_dir
    one = new(data, name="PR reviewer", job="Review the open pull requests of this project that nobody has reviewed yet.\nDo not comment on GitHub unless I ask you to.")
    two = new(data, name="CI failures", icon="activity", job="Say why the checks fail.")
    new(data, name="Docs", icon="book", job="Keep the docs true.")
    rows = own(huo, one, "PR 88: wait for the answer of Marta", "PR 84: nothing to fear", "PR 80: a test of the login is missing", "PR 79", "PR 78", "PR 77", "PR 76", "PR 75")
    failed, = own(huo, two, "Windows fails in the branch of the helpers")
    with db.connect(data) as conn:
        conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("marco/web#88 open", rows[0]))
        conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("marco/web#84 merged", rows[1]))
    al.take(data, one, [WHY])
    ctx.recurring.save(rc.Template(id="a1b2c3d4", title="Look at what is open", details="Look at what is open", repo="", base="", agent="claude-code", kind=rc.CHAT, folder="scratch", aide_id=one, at="08:30"))
    return one, two, rows, failed


@browser_only
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_its_home_is_beside_its_conversation(desk, huo, theme):  # noqa: F811
    one, _two, rows, _failed = busy(huo)
    page, expect = desk(1440, f"/chat?agent=claude-code&thread={rows[-1]}", f"localStorage.setItem('baton-theme', '{theme}')")
    page.locator(".chat-topbar [data-chat-aide]").click()
    home = page.locator(".hp-panel .hp-home")
    expect(home.get_by_role("heading", name="PR reviewer")).to_be_visible()
    expect(home.locator(".hp-waiting")).to_contain_text("PR 88")
    expect(home.locator(".hp-props")).to_contain_text(WHY.title)
    expect(home.locator(".hp-rows [aria-current]")).to_contain_text("PR 75")               # the one he is reading
    expect(home.locator(".hp-ended li")).to_have_count(5)
    picture(page, f"panel-{theme}")
    # The rest of those that are done, and what he folds stays folded, here and on its page.
    home.get_by_role("button", name=EN["hp_more_n"].replace("{n}", "2")).click()
    expect(home.locator(".hp-ended li")).to_have_count(7)
    fold = home.get_by_role("button", name=EN["hp_done"], exact=True)
    fold.press("Enter")
    expect(fold).to_have_attribute("aria-expanded", "false")
    expect(home.locator(".hp-ended .hp-rows")).to_be_hidden()
    # A schedule is written on its page, which opens with the form.
    home.get_by_role("button", name=EN["hp_time_add"]).click()
    page.wait_for_url("**/helpers?**")
    expect(page.get_by_label(EN["hp_t_text"])).to_be_focused()
    expect(page.get_by_role("button", name=EN["hp_done"], exact=True)).to_have_attribute("aria-expanded", "false")


@browser_only
def test_the_side_list_says_how_each_one_stands(desk, huo):  # noqa: F811
    one, two, rows, failed = busy(huo)
    page, expect = desk(1440, f"/chat?agent=claude-code&thread={failed}")
    first, last = page.locator(f'.thread-folder[data-aide="{one}"] > summary'), page.locator(".thread-folder[data-aide] > summary").last
    expect(first).to_contain_text(EN["hp_proposed_1"])
    expect(last).to_contain_text(EN["hp_quiet"])
    expect(page.locator(f'.thread-folder[data-aide="{two}"] > summary')).to_contain_text("Windows fails")          # what it did last
    # The panel follows the conversation: another helper's, and one of none, where all of them are.
    page.locator(".chat-topbar [data-chat-aide]").click()
    name = page.locator(".hp-panel .hp-home h3")
    expect(name).to_have_text("CI failures")
    page.locator(f'.thread-folder[data-aide="{one}"] .thread-link').first.click()
    expect(name).to_have_text("PR reviewer")
    page.locator("[data-sidebar-new]").click()
    rows = page.locator(".hp-panel .hp-list button")
    expect(rows).to_have_count(3)
    picture(page, "panel-all")
    rows.nth(1).click()
    expect(name).to_have_text("CI failures")


def test_the_panel_asks_for_its_words_once(huo):  # noqa: F811
    _app, client, _headers = huo
    one = new(huo[0].state.ctx.settings.data_dir)
    plain, whole = client.get("/api/aides", params={"id": one}).json(), client.get("/api/aides", params={"id": one, "words": "1"}).json()
    assert "texts" not in plain and whole["texts"]["title"] == EN["hp_title"] and whole["texts"]["day_0"] == EN["rt_day_0"] and whole["one"]["id"] == one
    assert whole["aides"][0]["effort_name"] and aides.count([], 0)["n"]["working"] == 0
