"""HX-134 in the browser: he asks for a change, reads it on a card, leaves one thing out, applies it and undoes it."""

from __future__ import annotations

import json

import pytest

from baton import aides
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make
from test_hx91_pages import desk  # noqa: F401
from test_hx108_aides import JOB, new
from test_hx108_pages import picture

pytestmark = browser_only
EN = STRINGS["en"]
CHANGE = {"why": "You asked for it to look every morning, and to say first what cannot wait.",
          "job": "Review the open pull requests, the oldest first.\nBegin with what cannot wait, in one sentence.\nNever comment on GitHub.",
          "skills": [{"name": "How to read a change", "text": "1. The description.\n2. The code around it.\n3. The tests."}],
          "by_itself": [{"days": ["mon", "tue", "wed", "thu", "fri"], "at": ["09:00"], "does": "talk", "say": "Which one is the most urgent?"}]}


@pytest.mark.parametrize("width, scheme", [(1440, "light"), (390, "dark")])
def test_he_reads_the_change_applies_a_part_and_undoes_it(desk, huo, width, scheme):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    data, one = ctx.settings.data_dir, new(ctx.settings.data_dir)
    client.post(f"/api/aides/{one}/times", headers=headers, json={"text": "Old words", "starts": "days", "days": ["0"], "at": ["07:00"]})
    row, = ctx.recurring.of_aide(one)
    change = CHANGE | {"helper": one, "by_itself": [CHANGE["by_itself"][0] | {"instead_of": row.id}]}
    tid = make(ctx.chat_history, "Cambios", said="Change my helper Revisor: a skill to read changes, and that it looks every morning at 9")
    ctx.chat_history.append_message(tid, "assistant", f"This is what would change:\n\n```huo-helpers\n{json.dumps([change])}\n```")
    page, expect = desk(width, f"/chat?agent=claude-code&thread={tid}", color_scheme=scheme)
    card = page.locator("[data-change]")
    expect(card).to_have_count(1)
    expect(card.get_by_role("heading", name="Revisor")).to_be_visible()
    boxes = card.get_by_role("checkbox")
    expect(boxes).to_have_count(3)
    assert [boxes.nth(i).is_checked() for i in range(3)] == [True] * 3
    expect(card).to_contain_text("Instead of: Mon · 07:00")
    card.scroll_into_view_if_needed()
    picture(page, f"change-{width}")
    first = card.locator(".hp-card-plan").first
    first.get_by_text(EN["hp_g_now"]).click()
    expect(first).to_contain_text(JOB.splitlines()[0])
    first.get_by_text(EN["hp_g_new"]).click()
    picture(page, f"change-open-{width}")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    boxes.first.uncheck()
    card.get_by_role("button", name=f"{EN['hp_g_do']}: Revisor").press("Enter")
    expect(card.get_by_role("status")).to_have_text(EN["hp_g_done"])
    now = aides.get(data, one)
    assert now.job == JOB and [s["name"] for s in now.skills] == ["How to read a change"] and ctx.recurring.of_aide(one)[0].at == "09:00"
    undo = card.get_by_role("button", name=f"{EN['hp_g_undo']}: Revisor")
    expect(undo).to_be_focused()
    picture(page, f"changed-{width}")
    page.reload()                                                               # it is said so on another device too
    expect(card.get_by_role("status")).to_have_text(EN["hp_g_done"])
    undo.click()
    expect(boxes).to_have_count(3)
    expect(card.get_by_role("button", name=f"{EN['hp_g_do']}: Revisor")).to_be_focused()
    assert aides.get(data, one).skills == () and ctx.recurring.of_aide(one)[0].at == "07:00"


def test_from_its_page_he_goes_to_say_it(desk, huo):  # noqa: F811
    one = new(huo[0].state.ctx.settings.data_dir)
    page, expect = desk(390, f"/helpers?id={one}&edit={one}")
    go = page.get_by_role("link", name=EN["hp_f_talk"])
    go.scroll_into_view_if_needed()
    picture(page, "talk-390")
    go.click()
    expect(page.locator("[data-text]")).to_have_value(EN["hp_f_talk_text"])
    assert f"aide={one}" in page.url and aides.get(huo[0].state.ctx.settings.data_dir, one).job == JOB
