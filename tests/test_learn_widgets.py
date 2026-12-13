"""LE-05: widgets in sandboxed frames (docs/learning.md#security), from docs/learning-example only.

Courses with extra files (a second topic, a file outside the topic folder) are
copies of the example in tmp_path. The browser side (sandbox, CSP, messages) is
in test_learn_widgets_browser.py."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from baton import learn_widgets
from baton.learn_render import PartRenderer
from baton.learn_widgets import MAX_HEIGHT, MIN_HEIGHT, WIDGET_CSP, clamp_height, widget_file
from baton.learning import Widget, load_course
from test_learn_pages import EN, EXAMPLE, PART1, SUBJECT, TOPIC, TOPIC_DIR, course_copy, make_client  # noqa: F401

WIDGET = "widgets/list-boxes.html"
WIDGET_URL = f"{TOPIC}/widget/{WIDGET}"
SECRET = "le05-secret-outside-the-topic"
OTHER_TOPIC = f"{SUBJECT}/02-tuples"


def _lists(course):
    return course.subject("01-python-basics").topic("01-lists")


# --- serving the file ------------------------------------------------------------------

def test_the_widget_is_served_as_written_with_its_headers(tmp_path):
    response = make_client(tmp_path).get(WIDGET_URL)
    assert response.status_code == 200
    assert response.content == (EXAMPLE / TOPIC_DIR / WIDGET).read_bytes()
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["x-content-type-options"] == "nosniff"
    csp = response.headers["content-security-policy"]
    assert csp == WIDGET_CSP
    # Exactly the directives docs/learning.md#security names, plus the sandbox the frame has.
    directives = dict(d.strip().split(" ", 1) for d in csp.split(";"))
    assert directives == {"default-src": "'none'", "script-src": "'unsafe-inline'", "style-src": "'unsafe-inline'",
                          "img-src": "data:", "sandbox": "allow-scripts"}
    assert "allow-same-origin" not in csp


def test_no_widget_route_when_the_learn_section_is_off(tmp_path):
    assert make_client(tmp_path, None).get(WIDGET_URL).status_code == 404


@pytest.fixture
def hostile_course(course_copy):  # noqa: F811
    """The example plus: a file above the topic, an .html no part names, a rubric and
    Markdown next to the widget, and a second topic with a widget of its own."""
    root = course_copy
    topic = root / TOPIC_DIR
    (root / "secret.html").write_text(f"<p>{SECRET}</p>", encoding="utf-8")
    (root / "subjects" / "secret.html").write_text(f"<p>{SECRET}</p>", encoding="utf-8")
    (topic / "widgets" / "unlisted.html").write_text(f"<p>{SECRET}</p>", encoding="utf-8")
    (topic / "widgets" / "notes.rubric.html").write_text(f"<p>{SECRET}</p>", encoding="utf-8")
    other = root / "subjects" / "01-python-basics" / "02-tuples"
    (other / "widgets").mkdir(parents=True)
    (other / "widgets" / "tuple-boxes.html").write_text(f"<p>{SECRET} tuple</p>", encoding="utf-8")
    (other / "topic.yml").write_text("title: Tuples\nsummary: Fixed rows.\nstatus: active\nparts:\n  - 01-rows.md\n",
                                     encoding="utf-8")
    (other / "01-rows.md").write_text(
        "---\ntitle: Rows\nsummary: A tuple.\n---\n\nText.\n\n```widget\nsrc: widgets/tuple-boxes.html\n"
        "title: Tuple boxes\n```\n", encoding="utf-8")
    subject = root / "subjects" / "01-python-basics" / "subject.yml"
    subject.write_text(subject.read_text(encoding="utf-8").replace("  - 01-lists", "  - 01-lists\n  - 02-tuples"),
                       encoding="utf-8")
    course = load_course(root)
    assert not course.problems, course.problems
    return root


def _escapes(root: Path) -> list[str]:
    drive_path = str((root / "secret.html").resolve()).replace("\\", "/")
    names = [
        "../../../secret.html", "..%2F..%2F..%2Fsecret.html", "%2e%2e/%2e%2e/%2e%2e/secret.html",
        "%2e%2e%2f%2e%2e%2f%2e%2e%2fsecret.html", "widgets/..%2F..%2F..%2F..%2Fsecret.html",
        "..%5C..%5C..%5Csecret.html", "widgets%5C..%5C..%5C..%5C..%5Csecret.html", "..%252F..%252F..%252Fsecret.html",
        "/secret.html", "%2Fsecret.html", f"{drive_path}", f"/{drive_path}", drive_path.replace("/", "%5C"),
        "widgets/unlisted.html", "widgets/notes.rubric.html", "widgets%2Funlisted.html",
        "reading-check.rubric.md", "01-what-a-list-holds.md", "topic.yml", "widgets", "widgets/", "",
        "../02-tuples/widgets/tuple-boxes.html", "widgets/tuple-boxes.html", "%2e%2e/02-tuples/widgets/tuple-boxes.html",
        "widgets/list-boxes.html%00", "widgets/list-boxes.html%20", "WIDGETS/LIST-BOXES.HTML", "widgets/./list-boxes.html",
    ]
    urls = [f"{TOPIC}/widget/{name}" for name in names]
    # Another topic's widget, asked through this topic, and this topic's widget through the other one.
    urls += [f"{OTHER_TOPIC}/widget/{WIDGET}", f"{OTHER_TOPIC}/widget/../01-lists/{WIDGET}",
             f"{OTHER_TOPIC}/widget/%2e%2e/01-lists/{WIDGET}", f"/learn/01-python-basics/no-topic/widget/{WIDGET}",
             f"/learn/no-subject/01-lists/widget/{WIDGET}"]
    return urls


def test_every_way_out_of_the_topic_folder_is_refused(tmp_path, hostile_course):
    client = make_client(tmp_path, hostile_course)
    # What the route does serve, so a 404 below is a refusal and not a broken route.
    assert client.get(WIDGET_URL).status_code == 200
    assert SECRET in client.get(f"{OTHER_TOPIC}/widget/widgets/tuple-boxes.html").text
    for url in _escapes(hostile_course):
        response = client.get(url)
        assert SECRET not in response.text, url
        if response.status_code == 200:
            # Only an address the client tidied up into the real one may answer, with the real file.
            assert response.content == (EXAMPLE / TOPIC_DIR / WIDGET).read_bytes(), url
        else:
            assert response.status_code == 404, (url, response.status_code)


def test_the_gate_holds_even_if_a_part_named_the_way_out(hostile_course, monkeypatch):
    """Defence in depth: ``topic_file`` and the .html rule apply after the names a part gives."""
    topic = _lists(load_course(hostile_course))
    drive_path = str((hostile_course / "secret.html").resolve())
    bad = ["../../../secret.html", "widgets/../../../../secret.html", drive_path, drive_path.replace("\\", "/"),
           "/secret.html", "widgets\\..\\..\\..\\..\\secret.html", "reading-check.rubric.md", "topic.yml",
           "widgets/missing.html", "widgets"]
    monkeypatch.setattr(learn_widgets, "named_widgets", lambda t: set(bad) | {WIDGET})
    assert widget_file(topic, WIDGET) == (hostile_course / TOPIC_DIR / WIDGET).resolve()
    for src in bad:
        assert widget_file(topic, src) is None, src


def test_a_widget_turned_into_a_link_out_after_loading_is_refused(tmp_path, hostile_course):
    """The folder can change after the course was read: the path is checked again when served."""
    topic = _lists(load_course(hostile_course))
    target = hostile_course / TOPIC_DIR / WIDGET
    assert widget_file(topic, WIDGET) is not None
    target.unlink()
    try:
        os.symlink(hostile_course / "secret.html", target)
    except (OSError, NotImplementedError):
        pytest.skip("this system does not let the test create a symlink")
    assert widget_file(topic, WIDGET) is None
    assert learn_widgets.read_widget(topic, WIDGET) is None


# --- the frame in the page ---------------------------------------------------------------

def _frames(page: str) -> list[str]:
    return re.findall(r"<iframe[^>]*>", page)


def test_the_part_shows_the_widget_in_a_sandboxed_frame(tmp_path):
    page = make_client(tmp_path).get(PART1).text
    frames = _frames(page)
    assert len(frames) == 2            # one for scripts, one inside <noscript>
    for frame in frames:
        assert 'sandbox="allow-scripts"' in frame
        assert 'title="A list is a row of references"' in frame
        assert 'loading="lazy"' in frame and 'referrerpolicy="no-referrer"' in frame
        assert 'height="240"' in frame
    assert "allow-same-origin" not in page and "allow-top-navigation" not in page
    scripted, plain = frames
    # The script adds ?theme= to data-src; without scripts the frame loads the file as it is.
    assert f'data-src="{WIDGET_URL}"' in scripted and " src=" not in scripted
    assert f'src="{WIDGET_URL}"' in plain
    assert re.search(r"<noscript><iframe[^>]*></iframe></noscript>", page)
    assert '<figcaption class="learn-widget-title">A list is a row of references</figcaption>' in page


def test_the_title_and_the_address_are_escaped(course_copy):  # noqa: F811
    topic = _lists(load_course(course_copy))
    out = PartRenderer(load_course(course_copy), EN, topic=topic).widget(
        Widget('widgets/a"b<c>.html', 'Say "hi" <b>now</b>', None, 1))
    assert "<b>" not in out and 'Say &#34;hi&#34; &lt;b&gt;now&lt;/b&gt;' in out
    assert "widgets/a%22b%3Cc%3E.html" in out


def test_the_starting_height_is_clamped():
    assert clamp_height(None) == learn_widgets.DEFAULT_HEIGHT
    assert clamp_height(1) == MIN_HEIGHT
    assert clamp_height(10 ** 9) == MAX_HEIGHT
    assert clamp_height(600) == 600


def test_without_a_topic_the_widget_is_only_its_title():
    course = load_course(EXAMPLE)
    out = PartRenderer(course, EN).widget(Widget(WIDGET, "A title", 300, 1))
    assert "<iframe" not in out and "A title" in out


def test_the_script_clamps_with_the_same_numbers():
    script = (Path(learn_widgets.__file__).parent / "static" / "learn.js").read_text(encoding="utf-8")
    assert f"var WIDGET_MIN = {MIN_HEIGHT};" in script and f"var WIDGET_MAX = {MAX_HEIGHT};" in script
