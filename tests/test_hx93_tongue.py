"""HX-93: the language of each device, over the one of Huo."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from baton.i18n import STRINGS, strings
from baton.tongue import Language, Words, now, of_cookies
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401


@pytest.fixture
def app(tmp_path):
    return web.create_app(Settings(data_dir=tmp_path, self_update=False, lang="es"))


def test_a_device_that_chose_reads_huo_in_its_language_and_the_others_do_not(app):
    his, other = TestClient(app), TestClient(app, cookies={"huo_lang": "en"})
    page, there = his.get("/settings").text, other.get("/settings").text
    assert '<html lang="es"' in page and '<html lang="en"' in there
    assert strings("es")["st_search"] in page and strings("en")["st_search"] in there and strings("es")["st_search"] not in there
    # Each row says its own: Huo's is still Spanish, this browser's is English.
    row = there[there.index('id="language"'):there.index('id="device-language"')]
    assert '<option value="es" lang="es" selected>' in row
    mine = there[there.index('id="device-language"'):][:900]
    assert '<option value="en" lang="en" selected>' in mine and '<option value="" selected>' in page[page.index('id="device-language"'):][:900]
    # And what is asked for from a page: the words of a script, a dialog, a refusal.
    assert other.get("/tasks").text.count("Tareas") == 0 and "Tareas" in his.get("/tasks").text
    words = json.loads(re.search(r'id="agent-strings"[^>]*>(.*?)</script>', there, re.S)[1])
    assert words["agv_check"] == strings("en")["agv_check"]
    assert '<html lang="en"' in other.get("/no-such-page", headers={"accept": "text/html"}).text


def test_what_huo_writes_by_itself_keeps_its_language(app):
    ctx, there = app.state.ctx, TestClient(app, cookies={"huo_lang": "en"})
    there.get("/")
    assert ctx.lang == ctx.settings.lang == ctx.notifier.lang == "es" and ctx.t["save"] == strings("es")["save"]
    ctx.speak("en")
    assert '<html lang="en"' in TestClient(app).get("/").text and '<html lang="es"' in TestClient(app, cookies={"huo_lang": "es"}).get("/").text


@pytest.mark.parametrize("value", ["fr", "", "EN", '"><script>', "es-ES", "en\u00e9"])
def test_a_cookie_that_is_not_a_language_is_as_if_there_was_none(app, value):
    assert of_cookies(f"huo_lang={value}") == ""
    assert '<html lang="es"' in TestClient(app).get("/", headers={"cookie": f"huo_lang={value}".encode("latin-1")}).text


def test_the_words_are_read_like_the_dictionary_they_stand_for():
    words = Words("es", "Huo")
    assert dict(words) == strings("es", "Huo") and len(words) == len(STRINGS["es"]) and words.get("no such", "-") == "-" and "save" in words
    with pytest.raises(KeyError):
        words["no such"]
    # In a template `t.key` asks for an attribute first: none may have the name of a word.
    assert not [key for key in STRINGS["en"] if hasattr(words, key) and not hasattr({}, key)]
    assert dict(Words("fr", "Huo"))["save"] == strings("en")["save"]
    lang = Language(lambda: "es")
    assert lang == "es" and lang != "en" and {"es": 1}[lang] == 1 and f"x_{lang}" == "x_es" and now("es") == "es"


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_chooses_it_with_the_keyboard_and_before_signing_in(chromium, tmp_path, width):  # noqa: F811
    browser, expect = chromium
    key = "k" * 40
    site = web.create_app(Settings(data_dir=tmp_path, self_update=False, access_key=key, lang="es"))
    with chat_site(site) as base:
        context = browser.new_context(viewport={"width": width, "height": 844})
        errors = []
        try:
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"{base}/pair#{'c' * 43}")
            page.get_by_role("button", name="English").click()
            expect(page.locator("html")).to_have_attribute("lang", "en")
            assert page.locator("[data-pair] [name=code]").input_value() == "c" * 43 and "#" not in page.url      # the code is not lost
            page.goto(f"{base}/login")
            expect(page.locator("html")).to_have_attribute("lang", "en")
            page.locator("input[type=password]").fill(key)
            page.keyboard.press("Enter")
            page.wait_for_url(f"{base}/")
            page.goto(f"{base}/settings#device-language")
            choice = page.get_by_role("combobox", name="Language of this device")
            expect(choice).to_have_value("en")
            expect(page.locator("#language select")).to_have_value("es")
            choice.focus()
            choice.select_option("")
            expect(page.locator("html")).to_have_attribute("lang", "es")
            assert page.evaluate("document.cookie").count("huo_lang") == 0 and page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            assert errors == []
        finally:
            context.close()
