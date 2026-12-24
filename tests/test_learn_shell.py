"""LE-12: Learn as its own place (docs/learn-redesign.md): shell, fonts, home, study time.

Content comes from docs/learning-example only; time from ``ctx.learn_clock``."""

from __future__ import annotations

import hashlib
import html
import re
from datetime import date
from pathlib import Path

import pytest

from baton import learn_time
from baton.learn_home import continue_card, subject_ring
from baton.learn_mastery import course_evidence, course_scores
from baton.learn_progress import Snapshot, continue_unit, course_progress
from baton.learn_time import CAP_SECONDS, StudyTime
from baton.learning import load_course
from test_learn_pages import EN, ES, EXAMPLE, PART1, SUBJECT, TOPIC, TOPIC_DIR, course_copy, edit, main_of, make_client  # noqa: F401
from test_learn_progress import token
from test_learn_review import at, client_at

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "baton" / "static"
FONTS = STATIC / "fonts"
PAGES = ["/learn", SUBJECT, TOPIC, PART1, f"{TOPIC}/phase/reading-check", f"{TOPIC}/phase/exercises",
         f"{TOPIC}/phase/quiz", "/learn/review", "/learn/library/glossary", "/learn/library/glossary/mutable"]
TITLES = {"theory": "Theory", "reading-check": "Reading check", "exercises": "Exercises", "quiz": "Quiz"}


# --- the shell -----------------------------------------------------------------------------

@pytest.mark.parametrize("lang", ["en", "es"])
def test_every_learn_page_has_its_own_header_and_no_huo_navigation(tmp_path, lang):
    t = EN if lang == "en" else ES
    client = make_client(tmp_path, EXAMPLE, lang)
    for path in PAGES:
        page = client.get(path).text
        assert '<html lang="%s" class="paper-night' % lang in page, path
        assert '<nav id="side-nav"' not in page and 'class="tab-bar"' not in page and 'class="mobile-top"' not in page
        reading = path == PART1          # LE-14: a part has the reading bar (tests/test_learn_reading.py)
        start = '<header class="learn-top is-reading">' if reading else '<header class="learn-top">'
        top = page[page.index(start):page.index("</header>")]
        assert f'<a class="learn-to-huo" href="/">{html.escape(t["learn_back_to_app"].replace("{app}", "Huo"))}</a>' in top
        for key in ("learn_home", "learn_subjects", "learn_review", "learn_library"):
            assert (f"<span>{t[key]}</span></a>" in top) != reading, (path, key)
        for key in ("learn_mode_auto", "learn_mode_paper", "learn_mode_night"):
            assert f'aria-pressed="false">{t[key]}</button>' in top
        # Huo's session pieces stay: the form token, the connection status and its sheet.
        assert '<meta name="huo-csrf" content="' in page and 'data-conn-status="learn"' in top
        assert 'id="conn-sheet"' in page and "/static/live.js" in page
        # Its own look: the tokens, two preloaded faces and the shell script.
        assert '/static/paper-night.css?v=' in page and '/static/learn-shell.js?v=' in page
        assert page.count('rel="preload"') == 2 and "<main>" in page


def test_the_current_section_is_marked(tmp_path):
    client = make_client(tmp_path)
    current = {"/learn": ("home", "page"), SUBJECT: ("subjects", "true"), TOPIC: ("subjects", "true"),
               "/learn/review": ("review", "page"), "/learn/library/glossary": ("library", "true"),
               "/learn/library/glossary/mutable": ("library", "true")}
    for path, (key, value) in current.items():
        top = client.get(path).text.split("</header>")[0]
        assert re.findall(r'data-learn-section="(\w+)" aria-current="(\w+)"', top) == [(key, value)], path


def test_the_mode_is_set_before_the_first_paint_and_huo_pages_share_it(tmp_path):
    client = make_client(tmp_path)
    page = client.get("/learn").text
    head = page[:page.index("</head>")]
    # The saved choice (light = Paper, dark = Night) is applied by an inline script before any stylesheet.
    assert head.index('localStorage.getItem("baton-theme")') < head.index('rel="stylesheet"')
    assert '<meta name="theme-color" content="#F3EEE3"' in head and '<meta name="theme-color" content="#121110"' in head
    # DS-02: the rest of Huo is in Paper and Night too, with its own navigation and no Learn shell.
    tasks = client.get("/tasks").text
    assert 'class="paper-night"' in tasks and '<nav id="side-nav"' in tasks and "learn-shell.js" not in tasks


def test_study_pages_and_only_they_count_time(tmp_path):
    client = make_client(tmp_path)
    for path in PAGES:
        counted = 'data-learn-study="/learn/study-time"' in client.get(path).text
        assert counted == (path not in ("/learn", SUBJECT, TOPIC) and "/library" not in path), path


# --- fonts -----------------------------------------------------------------------------------

def _font_table() -> dict[str, str]:
    doc = (ROOT / "docs" / "dependencies.md").read_text(encoding="utf-8")
    return dict(re.findall(r"^\| `([\w-]+\.woff2)` \|.*\| `([0-9a-f]{64})` \|$", doc, re.M))


def test_fonts_are_the_files_recorded_with_their_licences():
    table = _font_table()
    shipped = {p.name for p in FONTS.glob("*.woff2") if not p.name.startswith("KaTeX_")}      # those: test_hx63_visuals.py
    assert shipped == set(table) and len(shipped) == 5
    for name, digest in table.items():
        assert hashlib.sha256((FONTS / name).read_bytes()).hexdigest() == digest, name
    for licence in ("Lora-OFL.txt", "Inter-OFL.txt", "IBMPlexMono-OFL.txt"):
        text = (FONTS / licence).read_text(encoding="utf-8")
        assert "SIL Open Font License, Version 1.1" in text, licence
    css = (STATIC / "paper-night.css").read_text(encoding="utf-8")
    faces = re.findall(r"@font-face \{(.*?)\}", css, re.S)
    assert len(faces) == 5
    for face in faces:
        assert "font-display: swap" in face
        name = re.search(r'url\("/static/fonts/([\w-]+\.woff2)"\)', face).group(1)
        assert name in shipped
    # Sensible fallbacks, and nothing from outside Huo.
    assert 'Georgia' in css and 'system-ui' in css and 'ui-monospace' in css
    assert "url(http" not in css and "@import" not in css
    assert '"static/fonts/*"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_fonts_are_served(tmp_path):
    client = make_client(tmp_path)
    r = client.get("/static/fonts/lora-latin.woff2")
    assert r.status_code == 200 and r.content[:4] == b"wOF2"


# --- the home screen ------------------------------------------------------------------------------

def test_subject_ring_is_demonstrated_and_a_planned_subject_cannot_start(course_copy):  # noqa: F811
    course = load_course(EXAMPLE)
    scores = course_scores(course_evidence(course, Snapshot(), set()))
    python, stats = course.subjects
    ring = subject_ring(python, scores)
    assert (ring.percent, ring.seen, ring.startable, ring.with_content, ring.topics) == (0, 0, True, 1, 1)
    assert [(s.title, s.percent, s.planned) for s in ring.segments] == [("Lists: names, objects and copies", 0.0, False)]
    off = subject_ring(stats, scores)
    assert (off.percent, off.startable, off.segments) == (None, False, [])
    # Blocked by hand: it cannot start either, whatever its topics hold.
    edit(course_copy, "subjects/01-python-basics/subject.yml", "status: active", "status: blocked")
    blocked = load_course(course_copy)
    assert subject_ring(blocked.subjects[0], course_scores(course_evidence(blocked, Snapshot(), set()))).percent is None


def test_continue_card_says_where_and_how_long():
    course = load_course(EXAMPLE)
    progress = course_progress(course, Snapshot(), TITLES)
    topic, unit = continue_unit(course, Snapshot(), progress)
    card = continue_card(course.subjects[0], topic, unit, progress[(topic.subject, topic.id)], TITLES)
    assert (card.part_number, card.parts_total, card.minutes, card.phase_number, card.started) == (1, 2, 15, 1, False)
    assert [(b.key, b.done, b.total) for b in card.phases] == [
        ("theory", 0, 2), ("reading-check", 0, 1), ("exercises", 0, 1), ("quiz", 0, 1)]


def test_a_phase_the_topic_lacks_is_a_dashed_segment(tmp_path, course_copy):  # noqa: F811
    edit(course_copy, f"{TOPIC_DIR}/topic.yml", "quiz: quiz.yml\n", "")
    home = main_of(make_client(tmp_path, course_copy).get("/learn").text)
    bar = home[home.index('class="learn-phase-bar"'):]
    bar = bar[:bar.index("</div>")]
    assert bar.count('class="learn-phase-seg"') == 3 and bar.count('class="learn-phase-seg is-none"') == 1
    assert f'Quiz: {EN["learn_phase_none"]}' in bar


def test_home_in_spanish_has_its_three_blocks(tmp_path):
    body = html.unescape(main_of(make_client(tmp_path, EXAMPLE, "es").get("/learn").text))
    for key in ("learn_home_start", "learn_review_today", "learn_time_week", "learn_subjects", "learn_mastery_total"):
        assert ES[key] in body, key
    assert ES["learn_part_n_of"] % (1, 2) in body and ES["learn_about_minutes"] % 15 in body
    assert ES["learn_step_next"] % "The mechanism" in body         # LE-21: the first of its sections
    assert '<span class="learn-ring-n">0 %</span>' in body
    assert body.index("learn-continue-card") < body.index("learn-tiles") < body.index('id="subjects"')


# --- study time ---------------------------------------------------------------------------------------

def post_time(client, view: str, seconds, csrf: str | None = None, **headers):
    return client.post("/learn/study-time", json={"view": view, "seconds": seconds},
                       headers={"X-Baton-CSRF": token(client) if csrf is None else csrf, **headers})


def test_study_time_keeps_the_highest_total_per_view_within_the_cap_and_the_clock(tmp_path):
    client, clock = client_at(tmp_path, day=14)          # a Monday
    view = "a1b2c3d4e5f6a7b8"
    assert post_time(client, view, 60).json() == {"seconds": 60}
    assert post_time(client, view, 30).json() == {"seconds": 60}          # a late, smaller report changes nothing
    # Active time cannot grow faster than the clock: 10 s later, at most about 70 s.
    clock.now += 10
    assert post_time(client, view, 600).json()["seconds"] <= 60 + 10 + learn_time.SLACK_SECONDS
    clock.now += 3 * 3600
    assert post_time(client, view, 10 ** 6).json() == {"seconds": CAP_SECONDS}
    assert post_time(client, "other-view-0001", 120).json() == {"seconds": 120}


def test_study_time_refuses_bad_reports_and_cross_site_posts(tmp_path):
    client, _ = client_at(tmp_path)
    assert post_time(client, "a1b2c3d4e5f6", 10, csrf="wrong").status_code == 403
    assert post_time(client, "a1b2c3d4e5f6", 10, Origin="https://evil.example").status_code == 403
    for view, seconds in (("short", 10), ("bad id with spaces", 10), ("a1b2c3d4e5f6", "10"), ("a1b2c3d4e5f6", True)):
        assert post_time(client, view, seconds).status_code == 400, (view, seconds)
    assert client.post("/learn/study-time", content=b"{", headers={"X-Baton-CSRF": token(client),
                                                                 "Content-Type": "application/json"}).status_code == 400


def test_the_week_runs_monday_to_sunday_in_his_time_zone_and_shows_on_home(tmp_path):
    client, clock = client_at(tmp_path, day=16)          # Wednesday 16 December 2026
    data = client.app.state.ctx.settings.data_dir
    store = StudyTime(data, clock=clock, zone="Europe/Madrid")
    clock.now = at(13, 23, 50)                           # Sunday of the week before: not counted
    store.record("last-week-view", 600)
    clock.now = at(14, 9, 0)                             # Monday, 30 min of one view
    store.record("monday-view-01", 1800)
    clock.now = at(16)
    store.record("wednesday-view", 2100)                 # 35 min
    store.record("wednesday-view2", 900)                 # and 15 more
    week = store.week()
    assert week.days[0] == (date(2026, 12, 14), 1800) and week.days[2] == (date(2026, 12, 16), 3000)
    assert week.total == 4800 and week.today == date(2026, 12, 16)
    home = html.unescape(main_of(client.get("/learn").text))
    tile = home[home.index("learn-time-tile"):]
    assert EN["learn_time_h_min"] % (1, 20) in tile
    assert 'style="height: 60%"' in tile and 'style="height: 100%"' in tile
    assert '<li class="is-today">' in tile and f'{EN["learn_day_2"]}: {EN["learn_minutes"] % 50}' in tile
    export = client.get("/learn/progress.json").json()
    assert sorted(row["seconds"] for row in export["study_time"]) == [600, 900, 1800, 2100]


def test_the_page_counts_with_the_same_limits_as_the_server():
    js = (STATIC / "learn-shell.js").read_text(encoding="utf-8")
    found = re.search(r"var IDLE = (\d+), CAP = (\d+) \* 60, FLUSH = (\d+);", js)
    assert found, "learn-shell.js limits not found"
    idle, cap_minutes, flush = (int(n) for n in found.groups())
    assert (idle, cap_minutes * 60, flush) == (learn_time.IDLE_SECONDS, CAP_SECONDS, learn_time.FLUSH_SECONDS)
