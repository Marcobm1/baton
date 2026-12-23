"""HX-115: each helper has a picture: twelve files of Huo, seen in the list, on its page, in the form and in its chats."""

from __future__ import annotations

from pathlib import Path

import pytest

from baton import aide_starts, aides, db
from baton.i18n import STRINGS
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx91_pages import desk  # noqa: F401
from test_hx108_aides import new
from test_hx108_pages import own, picture

EN = STRINGS["en"]
ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "baton" / "static" / "faces"


def test_every_picture_is_there_light_and_named():
    assert {f.stem for f in FOLDER.glob("*.webp")} == set(aides.FACES) and len(list(FOLDER.iterdir())) == len(aides.FACES) == 12
    for name in aides.FACES:
        raw = (FOLDER / f"{name}.webp").read_bytes()
        assert raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and len(raw) < 16_000, name
        assert all(STRINGS[lang][f"hp_i_{name}"] for lang in ("en", "es"))
    assert '"static/faces/*"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")          # an install brings them too


def test_each_template_has_its_own():
    assert {one.icon for one in aide_starts.STARTS} <= set(aides.FACES) and len({one.icon for one in aide_starts.STARTS}) == 6


def test_it_is_served_as_a_picture(huo):  # noqa: F811
    got = huo[1].get("/static/faces/owl.webp")
    assert got.status_code == 200 and got.headers["content-type"] == "image/webp"


def test_one_that_had_an_icon_gets_the_first_picture(huo):  # noqa: F811
    data = huo[0].state.ctx.settings.data_dir
    one = new(data, icon="cat")
    with db.connect(data) as conn:
        conn.execute("UPDATE aides SET icon = 'activity' WHERE id = ?", (one,))
    assert aides.get(data, one).icon == aides.every(data)[0].icon == aides.FACES[0]


SEEN = "n => n.complete && n.naturalWidth > 0 && n.getBoundingClientRect().width >= 20"


@browser_only
@pytest.mark.parametrize(("width", "theme"), [(1440, "dark"), (1440, "light"), (390, "dark"), (390, "light")])
def test_he_chooses_its_picture(desk, huo, width, theme):  # noqa: F811
    data = huo[0].state.ctx.settings.data_dir
    one = new(data, name="PR reviewer", icon="owl")
    page, expect = desk(width, f"/helpers?id={one}&edit=1", f"localStorage.setItem('baton-theme', '{theme}')")
    faces = page.locator(".hp-icons input")
    expect(faces).to_have_count(12)
    expect(page.get_by_role("radio", name=EN["hp_i_owl"])).to_be_checked()
    page.wait_for_function("[...document.querySelectorAll('.hp-icons img, .hp-begin img')].every(n => n.complete && n.naturalWidth > 0)")
    assert page.evaluate("[...document.querySelectorAll('.hp-icons label')].every(n => n.offsetWidth >= 44 && n.offsetHeight >= 44)")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    picture(page, f"faces-{theme}-{width}")
    page.get_by_role("radio", name=EN["hp_i_owl"]).press("ArrowRight")                    # with the keyboard, as any choice
    expect(page.get_by_role("radio", name=EN["hp_i_frog"])).to_be_checked()
    page.get_by_role("button", name=EN["hp_save"]).click()
    face = page.locator(".hp-top .hp-face")
    expect(face).to_be_visible()
    assert "/static/faces/frog.webp?v=" in face.get_attribute("src") and aides.get(data, one).icon == "frog"


@browser_only
def test_it_is_in_the_list_and_in_its_chats(desk, huo):  # noqa: F811
    data = huo[0].state.ctx.settings.data_dir
    one = new(data, name="PR reviewer", icon="owl")
    row, = own(huo, one, "PR 88")
    page, expect = desk(1440, f"/chat?agent=claude-code&thread={row}")
    for place in (f'.thread-folder[data-aide="{one}"] > summary .hp-face', ".chat-topbar [data-chat-aide] .hp-face"):
        face = page.locator(place)
        expect(face).to_be_visible()
        assert "/faces/owl.webp" in face.get_attribute("src") and face.get_attribute("alt") == ""        # its name is beside it
        assert face.evaluate(SEEN), place
    page.goto(page.url.split("/chat")[0] + f"/chat?aide={one}")
    face = page.locator(".chat-empty .hp-face")
    expect(face).to_be_visible()
    assert face.evaluate("n => n.getBoundingClientRect().width") == 72
    picture(page, "face-new-chat")
