"""LE-21: a part read by its sections, each a step of a few minutes."""

from __future__ import annotations

import html
import re

import pytest

from baton.learn_reading import MAX_SECTIONS, ReadingStore, valid_sections
from baton.learn_steps import Step, left, next_of
from test_learn_pages import EN, ES, PART1, TOPIC, TOPIC_DIR, course_copy, edit, main_of, make_client  # noqa: F401
from test_learn_progress import data_dir, mark, token

PART1_ID = "01-what-a-list-holds"
KEY = ("01-python-basics", "01-lists", PART1_ID)
STEPS = [Step("s-a", "A", 5), Step("s-b", "B", 10), Step("s-c", "C", 3)]


def store_of(client) -> ReadingStore:
    return ReadingStore(data_dir(client))


def heads(client, url=PART1) -> list[tuple[str, str]]:
    return [(i, re.sub("<[^>]+>", "", text)) for i, text in re.findall(r'<h2 id="(s-[^"]+)">(.*?)</h2>', html.unescape(client.get(url).text))]


def card(client) -> str:
    home = html.unescape(main_of(client.get("/learn").text))
    return home[home.index('<section class="learn-continue-card"'):].split("</section>")[0]


def outline(client, url=PART1) -> list[tuple[str, bool]]:
    page = html.unescape(client.get(url).text)
    if "data-learn-sections" not in page:
        return []
    rows = page[page.index("data-learn-sections"):].split("</ol>")[0]
    return [(i, bool(read)) for read, i in re.findall(r'<li( class="is-read")?><a href="#([^"]+)"', rows)]


# --- which one is next -------------------------------------------------------------------------

@pytest.mark.parametrize("read,at,step,was,minutes,anchor", [
    ((), "", "s-a", False, 18, ""),                          # nothing yet: from what comes before the first
    ((), "s-b", "s-b", True, 18, "s-b"),                     # where he was, also when he skipped one
    (("s-a",), "s-a", "s-b", False, 13, "s-b"),              # read: the one after it
    (("s-b", "s-c"), "s-c", "s-a", False, 5, "s-a"),         # the one he skipped
    (("s-a",), "", "s-b", False, 13, "s-b"),
    (("s-a", "s-gone"), "s-gone", "s-b", False, 13, "s-b"),  # one the text no longer has says nothing
    (("s-gone",), "s-gone", "s-a", False, 18, ""),
])
def test_he_goes_on_with(read, at, step, was, minutes, anchor):
    found = next_of(STEPS, set(read), at)
    assert (found.step.id, found.was, found.minutes, found.anchor) == (step, was, minutes, anchor)


def test_with_all_read_what_is_left_is_the_stop_and_without_sections_nothing_changes():
    assert next_of(STEPS, {"s-a", "s-b", "s-c"}, "s-b").step is None and next_of([], set(), "s-a") is None
    assert left([Step("s-a", "A", None)], set()) is None        # the part gives no minutes


# --- home ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("lang", ["en", "es"])
def test_continue_names_the_section_and_its_minutes(tmp_path, course_copy, lang):  # noqa: F811
    t, client = (EN if lang == "en" else ES), make_client(tmp_path, course_copy, lang)
    ids, store = heads(client), store_of(client)
    now = card(client)
    assert t["learn_step_next"] % ids[0][1] in now and t["learn_about_minutes"] % 15 in now and f'href="{PART1}">' in now
    store.mark_sections(*KEY, [ids[0][0]])
    store.save_position(*KEY, ids[1][0], 0.3)
    now = card(client)
    assert t["learn_step_at"] % ids[1][1] in now and f'href="{PART1}#{ids[1][0]}">' in now
    assert re.search(re.escape(t["learn_step_left"]).replace("%s", r"(\d+)"), now) and t["learn_about_minutes"] % 15 not in now
    store.mark_sections(*KEY, [i for i, _ in ids])
    now = card(client)
    assert t["learn_step_last"] in now and f'href="{PART1}#learn-stop">' in now
    # A section read is a mark of place: nothing is demonstrated, seen or read by it.
    assert re.search(r'<span class="learn-ring-n">0\s?%</span>', html.unescape(client.get("/learn").text))
    assert "is-read" not in client.get(TOPIC).text


def test_the_text_may_change_meanwhile(tmp_path, course_copy):  # noqa: F811
    client = make_client(tmp_path, course_copy)
    ids, store = heads(client), store_of(client)
    store.mark_sections(*KEY, [ids[0][0], ids[1][0]])
    file = f"{TOPIC_DIR}/{PART1_ID}.md"
    edit(course_copy, file, f"## {ids[0][1]}", "## A new name")
    client = make_client(tmp_path, course_copy)
    assert outline(client)[:2] == [("s-a-new-name", False), (ids[1][0], True)]
    assert EN["learn_step_next"] % "A new name" in card(client)
    # With one section, or none, the part is the step, as before.
    text = (course_copy / file).read_text(encoding="utf-8")
    top, *rest = re.split(r"(?m)^## .*$", text)
    (course_copy / file).write_text(top + "## Only one\n" + "".join(rest), encoding="utf-8")
    client = make_client(tmp_path, course_copy)
    assert outline(client) == [] and "learn-step-end" not in client.get(PART1).text
    assert EN["learn_in_phase"] % ("Theory", 1) in card(client) and EN["learn_about_minutes"] % 15 in card(client)


# --- the part ------------------------------------------------------------------------------------

def test_the_outline_has_its_sections_and_between_two_he_can_leave_it(tmp_path):
    client = make_client(tmp_path)
    ids = [i for i, _ in heads(client)]
    store_of(client).mark_sections(*KEY, [ids[1]])
    assert outline(client) == [(i, i == ids[1]) for i in ids]
    article = client.get(PART1).text.split("<article")[1].split("</article>")[0]
    # One before each section but the first, which says what is left from there.
    assert re.findall(r'data-learn-leave="([^"]+)" data-learn-left="([^"]+)"', article) == list(zip(ids[1:], ids[:-1], strict=True))
    minutes = [int(n) for n in re.findall(EN["learn_step_left"].replace("%s", r"(\d+)"), article)]
    assert minutes == sorted(minutes, reverse=True) and len(minutes) == len(ids) - 1 and minutes[0] < 15
    assert article.index("learn-step-end") > article.index(f'id="{ids[0]}"')
    # Once the part is marked read, all of it is.
    mark(client, "part", PART1_ID)
    assert all(read for _, read in outline(client))


def test_the_page_says_which_are_read(tmp_path):
    client = make_client(tmp_path)
    url, ids, store = f"{TOPIC}/position/{PART1_ID}", [i for i, _ in heads(client)], store_of(client)
    headers = {"X-Baton-CSRF": token(client)}

    def says(read, **more):
        return client.post(url, json={"section": ids[1], "ratio": 0, "read": read}, headers=headers, **more).status_code

    assert says([ids[0], "s-not-of-this-part"]) == 200 and store.sections(*KEY) == {ids[0]}
    assert store.position(*KEY).section == ids[1]
    for bad in ("s-a", [1], ["../x"], [""], [ids[0]] * (MAX_SECTIONS + 1), {"a": 1}):
        assert says(bad) == 400
    assert client.post(url, json={"section": "", "ratio": 0, "read": [ids[1]]}).status_code == 403
    assert client.post(url, json={"section": ids[0], "ratio": 0.5}, headers=headers).status_code == 200       # a page of before
    assert store.sections(*KEY) == {ids[0]} and valid_sections([ids[0], ids[0]]) == [ids[0]]
    data = client.get("/learn/progress.json").json()
    assert [(s["part"], s["section"]) for s in data["sections"]] == [(PART1_ID, ids[0])] and data["sections"][0]["at"]
