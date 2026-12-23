"""HX-93: more sets of colours, another one by night, and more contrast. All of it is of this device."""
import pytest

from baton import web
from baton.config import Settings
from design_tokens import blocks, rgba
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401

GROUND = "() => getComputedStyle(document.body).backgroundColor"


def said(look: str) -> str:
    return "rgb(%d, %d, %d)" % rgba(blocks()[look]["ground"])[:3]


@pytest.fixture
def base(tmp_path):
    with chat_site(web.create_app(Settings(data_dir=tmp_path, self_update=False, lang="en"))) as address:
        yield address


@pytest.mark.parametrize("width", [390, 1280])
def test_one_set_by_day_and_another_by_night(chromium, base, width):  # noqa: F811
    browser, expect = chromium
    context = browser.new_context(viewport={"width": width, "height": 860}, color_scheme="light")
    page, faults = context.new_page(), []
    page.on("pageerror", lambda e: faults.append(str(e)))
    try:
        page.goto(f"{base}/settings#look-colours")
        day, night = page.locator("#look-colours"), page.locator("#look-night")
        expect(night.get_by_role("button", name="The same")).to_have_attribute("aria-pressed", "true")
        day.get_by_role("button", name="Mist").focus()
        page.keyboard.press("Enter")
        assert page.evaluate(GROUND) == said("mist-light")
        page.emulate_media(color_scheme="dark")
        assert page.evaluate(GROUND) == said("mist-dark")                    # nobody said anything of the night
        night.get_by_role("button", name="Plum").click()
        assert page.evaluate(GROUND) == said("plum-dark")
        expect(day.get_by_role("button", name="Mist")).to_have_attribute("aria-pressed", "true")
        page.emulate_media(color_scheme="light")                             # the sun comes up with the page open
        page.wait_for_function("document.documentElement.dataset.look === 'mist'")
        assert page.evaluate("document.querySelector('meta[name=theme-color]').content").upper() == blocks()["mist-light"]["bar"]
        # Night chosen by hand by day: its own set, from before the first paint too.
        page.locator('#look-mode [data-theme-choice="dark"]').click()
        assert page.evaluate(GROUND) == said("plum-dark")
        page.goto(f"{base}/tasks", wait_until="commit")
        page.wait_for_selector("body")
        assert page.evaluate("document.documentElement.dataset.look") == "plum"
        # Huo's own by night, with another by day.
        page.goto(f"{base}/settings#look-colours")
        night.get_by_role("button", name="Huo").click()
        assert page.evaluate(GROUND) == said("dark")
        page.locator('#look-mode [data-theme-choice="light"]').click()
        assert page.evaluate(GROUND) == said("mist-light")
        assert faults == [] and page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        # What is in the storage is a word from outside: one that is not a set is as if there was none.
        page.evaluate("localStorage.setItem('baton-look', 'x\"] body'); localStorage.setItem('baton-look-dark', 'zz')")
        page.reload()
        assert page.evaluate(GROUND) == said("light") and faults == []
    finally:
        context.close()


def test_more_contrast_by_his_word_and_by_the_system(chromium, base):  # noqa: F811
    browser, expect = chromium
    context = browser.new_context(viewport={"width": 1280, "height": 860}, color_scheme="dark")
    page = context.new_page()
    faint, line = ("() => getComputedStyle(document.querySelector('%s')).%s" % pair for pair in (("#look-contrast-name", "color"), (".set-card", "borderTopColor")))
    note = "() => getComputedStyle(document.querySelector('.st-note')).color"
    try:
        page.goto(f"{base}/settings#look-contrast")
        ink, before = page.evaluate(faint), (page.evaluate(note), page.evaluate(line))
        page.locator("#look-contrast").get_by_role("button", name="More").click()
        more = page.evaluate(note), page.evaluate(line)
        assert page.evaluate(faint) == ink and more[0] != before[0] and more[1] != before[1]
        page.reload()
        assert (page.evaluate(note), page.evaluate(line)) == more
        page.locator("#look-contrast").get_by_role("button", name="As the system says").click()
        assert (page.evaluate(note), page.evaluate(line)) == before
        page.emulate_media(contrast="more")
        assert (page.evaluate(note), page.evaluate(line)) == more
    finally:
        context.close()


def test_the_palette_offers_the_sets_he_is_not_looking_at(chromium, base):  # noqa: F811
    browser, expect = chromium
    context = browser.new_context(viewport={"width": 1280, "height": 860}, color_scheme="light")
    page = context.new_page()
    try:
        page.goto(f"{base}/tasks")
        page.keyboard.press("Control+k")
        box = page.locator("dialog[open] input").first
        box.fill("colours")
        expect(page.get_by_role("option", name="Colours: Black and white").or_(page.locator("dialog[open]").get_by_text("Colours: Black and white")).first).to_be_visible()
        assert page.locator("dialog[open]").get_by_text("Colours: Huo", exact=True).count() == 0
        page.locator("dialog[open]").get_by_text("Colours: Plum").first.click()
        assert page.evaluate(GROUND) == said("plum-light")
    finally:
        context.close()
