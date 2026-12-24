"""HX-108 in the browser: his helpers: making one, working with it from the chat, keeping what it proposes, and its place in the list."""

from __future__ import annotations

import os
import time

import pytest

from baton import aides, db
from baton.i18n import STRINGS
from test_agents_phase2 import _wait
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make, menu
from test_hx91_pages import desk, row  # noqa: F401
from test_hx108_aides import JOB, new

pytestmark = browser_only
EN = STRINGS["en"]
SHOTS = os.environ.get("HUO_SHOTS", "")


def picture(page, name):
    if SHOTS:
        page.wait_for_timeout(250)
        page.screenshot(path=os.path.join(SHOTS, f"{name}.png"))


def own(huo, one, *titles, **place):  # noqa: F811
    ctx = huo[0].state.ctx
    out = []
    for title in titles:
        out.append(make(ctx.chat_history, title))
        with db.connect(ctx.settings.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET aide_id = ? WHERE id = ?", (one, out[-1]))
        if place:
            ctx.chat_history.set_place(out[-1], **place)
    return out


def test_he_makes_one_and_begins_to_work_with_it(desk, huo):  # noqa: F811
    page, expect = desk(path="/helpers")
    expect(page.get_by_role("heading", name=EN["hp_none_title"])).to_be_visible()
    picture(page, "none")
    page.get_by_role("link", name=EN["hp_new"]).click()
    name = page.get_by_label(EN["hp_f_name"], exact=True)
    expect(name).to_be_focused()
    name.fill("Revisor de PR")
    page.get_by_role("radio", name=EN["hp_i_owl"]).check()
    page.get_by_label(EN["hp_f_job"]).fill(JOB)
    page.locator("main").get_by_label(EN["hp_f_agent"]).select_option("claude-code")
    page.locator("main").get_by_label(EN["hp_f_model"]).select_option("claude-sonnet-4-6")
    page.locator("main").get_by_label(EN["hp_f_asks"]).select_option("edits")
    picture(page, "form")
    page.get_by_role("button", name=EN["hp_save"]).click()
    expect(page.get_by_role("heading", name="Revisor de PR")).to_be_visible()
    assert "id=" in page.url and "edit" not in page.url
    expect(page.locator(".hp-work")).to_contain_text(EN["hp_no_work"])
    picture(page, "new")
    page.get_by_role("link", name=EN["hp_chat"]).click()
    chip = page.locator(".chat-topbar [data-chat-aide]")
    expect(chip).to_have_text("Revisor de PR")
    expect(page.locator(".empty-aide")).to_be_visible()
    picture(page, "chat-empty")
    expect(page.locator(".composer-chips")).to_contain_text(EN["ag_asks_short_edits"])
    page.locator('[data-mode][value="host"]').evaluate("e => { e.checked = true; e.dispatchEvent(new Event('change', {bubbles: true})); }")      # there is no container
    page.locator("[data-text]").fill("Mira la PR 1")
    page.keyboard.press("Enter")
    ctx = huo[0].state.ctx
    _wait(lambda: any(t["aide_id"] for t in ctx.chat_history.list_threads()))
    thread, = ctx.chat_history.list_threads(aided=True)
    assert (thread["model"], thread["agent"]) == ("claude-sonnet-4-6", "claude-code")
    chat = next(c for c in huo[0].state.agent_chats._chats.values() if getattr(c, "_thread_id", "") == thread["id"])
    _wait(lambda: not chat.busy and any(e["type"] == "user" for e in chat.wait(0, 0)[0]))
    assert JOB in next(e["text"] for e in chat.wait(0, 0)[0] if e["type"] == "user") and chat.level == "edits"
    expect(page.locator('.thread-folder[data-aide] .thread-item')).to_have_count(1)
    expect(chip).to_be_visible()
    # The next one is an ordinary one again.
    page.locator("[data-sidebar-new]").click()
    expect(chip).to_be_hidden()
    expect(page.locator(".empty-aide")).to_be_hidden()
    # And so is what is left when he deletes one of a helper.
    page.locator('.thread-folder[data-aide] .thread-link').click()
    expect(chip).to_be_visible()
    menu(page, "Mira la PR 1", "Delete")
    expect(chip).to_be_hidden()


def test_what_it_proposes_can_be_kept_for_it(desk, huo):  # noqa: F811
    ctx = huo[0].state.ctx
    one = new(ctx.settings.data_dir)
    tid, plain = own(huo, one, "PR 1")[0], make(ctx.chat_history, "Suelta")
    for thread in (tid, plain):
        ctx.chat_history.append_message(thread, "user", "¿y?")
        ctx.chat_history.append_message(thread, "assistant", "Listo.\n\nNOTE-PROPOSAL: Prefiere listas cortas.")
    page, expect = desk(path=f"/chat?agent=claude-code&thread={plain}")
    keep = page.get_by_role("button", name=EN["notes_keep_aide"].format(name="Revisor"))
    expect(page.locator(".note-proposal")).to_be_visible()
    expect(keep).to_have_count(0)
    page.locator('.thread-folder[data-aide] .thread-link').click()
    expect(page.locator(".chat-topbar [data-chat-aide]")).to_have_text("Revisor")
    picture(page, "proposal")
    keep.click()
    expect(page.locator(".note-proposal")).to_contain_text(EN["notes_kept"])
    assert "Prefiere listas cortas." in ctx.notes.read(aides.scope(one)).usable
    page.locator(".chat-topbar [data-chat-aide]").click()
    expect(page.get_by_label(EN["hp_memory"])).to_have_value("- Prefiere listas cortas.")


def test_his_words_stay_while_the_page_looks_again(desk, huo):  # noqa: F811
    ctx = huo[0].state.ctx
    one = new(ctx.settings.data_dir)
    ctx.notes.save(aides.scope(one), "- Una.")
    page, expect = desk(path=f"/helpers?id={one}")
    area, save = page.get_by_label(EN["hp_memory"]), page.locator(".hp-memory").get_by_role("button", name=EN["hp_save"])
    expect(area).to_have_value("- Una.")
    expect(save).to_be_hidden()
    area.fill("- Una.\n- Dos.")
    own(huo, one, "PR 7")
    look = "document.dispatchEvent(new Event('visibilitychange'))"
    page.evaluate(look)
    expect(page.locator(".hp-rows")).to_contain_text("PR 7")
    expect(area).to_have_value("- Una.\n- Dos.")
    save.click()
    expect(save).to_be_hidden()
    assert ctx.notes.read(aides.scope(one)).usable.strip() == "- Una.\n- Dos."
    # Something else wrote in the file: he sees it, and says that he has read it.
    ctx.notes.path(aides.scope(one)).write_text("- De fuera.\n", encoding="utf-8")
    page.evaluate(look)
    expect(area).to_have_value("- De fuera.")
    page.get_by_role("button", name=EN["hp_memory_accept"]).click()
    expect(page.get_by_text(EN["hp_memory_moved"])).to_have_count(0)
    assert ctx.notes.read(aides.scope(one)).accepted


def test_editing_asks_before_it_is_lost_and_back_works(desk, huo):  # noqa: F811
    one = new(huo[0].state.ctx.settings.data_dir)
    new(huo[0].state.ctx.settings.data_dir, name="Otro", icon="bear", job="Otra cosa")
    page, expect = desk(path="/helpers")
    expect(page.get_by_role("heading", name="Revisor")).to_be_visible()                    # the first one, on a wide screen
    page.locator(".fl-list a", has_text="Otro").click()
    expect(page.get_by_role("heading", name="Otro")).to_be_visible()
    page.go_back()
    expect(page.get_by_role("heading", name="Revisor")).to_be_visible()
    act = lambda text: (page.locator("main [data-more]").click(), page.get_by_role("menuitem", name=text).click())  # noqa: E731
    act(EN["hp_edit"])
    page.get_by_label(EN["hp_f_name"], exact=True).fill("Revisora")
    said = []
    page.once("dialog", lambda d: (said.append(d.message), d.dismiss()))
    page.get_by_role("link", name=EN["hp_cancel"]).click()
    expect(page.get_by_label(EN["hp_f_name"], exact=True)).to_have_value("Revisora")
    assert said == [EN["hp_f_lose"]]
    page.get_by_role("button", name=EN["hp_save"]).click()
    expect(page.get_by_role("heading", name="Revisora")).to_be_visible()
    page.once("dialog", lambda d: d.accept())
    act(EN["hp_delete"])
    expect(page.locator(".fl-list a")).to_have_count(1)
    assert aides.get(huo[0].state.ctx.settings.data_dir, one) is None


def full(huo):  # noqa: F811
    """Three helpers with work in every state, and other conversations."""
    ctx = huo[0].state.ctx
    data, history = ctx.settings.data_dir, ctx.chat_history
    one = new(data, name="Revisor de PR", job="Revisa las pull requests abiertas de este proyecto. Señala lo arriesgado y por qué.\nNo comentes en GitHub sin preguntarme.")
    two = new(data, name="Vigía de CI", icon="frog", job="Mira por qué fallan las pruebas y dime la causa.")
    new(data, name="Documentación", icon="bear", job="Mantén los documentos al día.")
    away, = own(huo, one, "PR 88: esperar a que Marta conteste", snoozed_until=time.time() + 7200)
    done = own(huo, one, "PR 84: sin riesgos", "PR 80: falta una prueba del inicio de sesión que además es muy larga para una línea")
    own(huo, two, "Fallo de Windows en la rama de los ayudantes")
    make(history, "Una conversación suelta")
    ctx.notes.save(aides.scope(one), "- Las pruebas de Windows tardan 12 minutos.\n- Prefiere una lista corta, con el riesgo primero.\n- El aviso de Node 20 no es un fallo.")
    with db.connect(data) as conn:
        conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("marco/web#84 merged", done[0]))
    return one, away


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_it_fits_on_a_phone_and_on_a_desk(desk, huo, width, theme):  # noqa: F811
    one, _away = full(huo)
    before = f"localStorage.setItem('baton-theme', '{theme}')"
    page, expect = desk(width, f"/helpers?id={one}", before)
    expect(page.locator(".hp-rows").first).to_be_visible()
    # Nothing of it is wider than its place: the box cuts what sticks out, so the page itself would not tell.
    wide = "Math.max(...[document.documentElement, ...document.querySelectorAll('.fl-runs, .fl-one, .hp-head, .hp-memory, .fl-edit')].map(n => n.scrollWidth - n.clientWidth))"
    assert page.evaluate(wide) <= 0
    expect(page.get_by_role("link", name=EN["hp_chat"])).to_be_in_viewport(ratio=1)
    expect(page.locator(".hp-pull")).to_have_text("84")
    picture(page, f"one-{theme}-{width}")
    if width < 700:
        page.locator(".fl-back").click()
        expect(page.locator(".fl-list a")).to_have_count(3)
        expect(page.locator(".fl-one")).to_be_hidden()
        assert page.evaluate(wide) <= 0
        small = page.evaluate("[...document.querySelectorAll('main .fl-list a, main .btn')].filter(n => n.offsetParent && n.offsetHeight < 32).map(n => n.textContent)")
        assert not small
        picture(page, f"list-{theme}")
    page.goto(page.url.split("/helpers")[0] + f"/helpers?id={one}&edit=1")
    expect(page.get_by_label(EN["hp_f_job"])).to_be_visible()
    assert page.evaluate(wide) <= 0
    picture(page, f"edit-{theme}-{width}")
    page.goto(page.url.split("/helpers")[0] + f"/chat?aide={one}")
    expect(page.locator(".empty-aide")).to_be_visible()
    assert page.evaluate(wide) <= 0
    picture(page, f"chat-{theme}-{width}")
    if width < 700:
        page.locator(".chat-topbar [data-sidebar-toggle]").click()
        expect(page.locator(".thread-folder[data-aide]").first).to_be_visible()
        picture(page, f"chats-{theme}")
