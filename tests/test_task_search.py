"""GN-109: search (?q=) and agent / "PR open" filters on /tasks, and the phone's pinned search bar."""
import html
import re
import time

import pytest
from fastapi.testclient import TestClient

from baton import runner as runner_mod, task_filter, web
from baton.config import Settings
from baton.github import Hub
from baton.i18n import strings
from baton.runner import Task
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)

EN = strings("en", "Huo")
ES = strings("es", "Huo")
PR = "https://github.com/u/app/pull/1"


def _task(tid, **kw):
    base = dict(id=tid, repo="u/app", title=f"Task {tid}", details="", agent="claude-code", where="local",
                created_at=time.time() - 3600, finished_at=time.time() - 60, status="done")
    return Task(**{**base, **kw})


SEED = [
    _task("a", title="Fix the login page", branch="baton/fix-login", summary="Updated auth", pr_url=PR),
    _task("b", title="Add dark mode", agent="codex", summary="Touches the SIDEBAR", pr_url=PR, merged=True),
    _task("c", title="Refactor LOGIN flow", repo="u/api", agent="gemini", status="failed", message="boom"),
    _task("d", title="Cloud job", where="cloud", pr_url=PR),
    _task("e", title="Write docs", repo="u/api", branch="baton/docs-readme"),
    _task("f", title="Long report", summary=("x " * 1500) + "needle"),
]


@pytest.fixture
def make(tmp_path, monkeypatch):
    async def load(self, force=False):
        return [], []

    monkeypatch.setattr(Hub, "load", load)

    def build(tasks=SEED, lang="en"):
        client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False)))
        store = runner_mod.TaskStore(tmp_path)
        for task in tasks:
            store.save(task)
        return client
    return build


def _history_titles(page):
    """Titles of the history rows (the "Right now" list is separate)."""
    section = page[page.index('id="history"'):]
    return [html.unescape(t) for t in re.findall(r'class="task-title" href="/tasks/[^"]+">([^<]+)</a>', section)]


def _titles(client, query):
    res = client.get("/tasks" + query)
    assert res.status_code == 200
    return set(_history_titles(res.text))


# ------------------------------------------------------------------ pure rules

def test_clean_query_trims_collapses_and_caps():
    assert task_filter.clean_query("  login \n  page ") == "login page"
    assert task_filter.clean_query("") == "" and task_filter.clean_query(None) == ""
    assert len(task_filter.clean_query("x" * 500)) == task_filter.MAX_QUERY


def test_every_word_must_match_somewhere():
    task = _task("z", title="Fix the login page", repo="u/app", branch="baton/fix", summary="Done")
    assert task_filter.matches_query(task, "LOGIN fix")
    assert task_filter.matches_query(task, "u/app done")        # repo + summary
    assert not task_filter.matches_query(task, "login missing")
    assert task_filter.matches_query(task, "")


# ------------------------------------------------------------------ the route

def test_q_matches_title_repo_branch_and_summary_ignoring_case(make):
    client = make()
    assert _titles(client, "?q=login") == {"Fix the login page", "Refactor LOGIN flow"}
    assert _titles(client, "?q=U/API") == {"Refactor LOGIN flow", "Write docs"}            # repo
    assert _titles(client, "?q=docs-readme") == {"Write docs"}                           # branch
    assert _titles(client, "?q=sidebar") == {"Add dark mode"}                            # summary, other case
    assert _titles(client, "?q=login+fix") == {"Fix the login page"}                     # every word
    assert _titles(client, "?q=%20%20") == _titles(client, "")                           # blank = no search


def test_q_only_reads_the_start_of_a_long_summary(make):
    client = make()
    assert _titles(client, "?q=report") == {"Long report"}
    assert _titles(client, "?q=needle") == set()


def test_agent_chip_filters_and_cloud_is_its_own_agent(make):
    client = make()
    assert _titles(client, "?agent=codex") == {"Add dark mode"}
    assert _titles(client, "?agent=cloud") == {"Cloud job"}
    assert "Cloud job" not in _titles(client, "?agent=claude-code")
    assert _titles(client, "?agent=nope") == _titles(client, "")                         # unknown: ignored
    page = client.get("/tasks").text
    assert 'aria-label="Agent"' in page and "Codex" in page and ">Cloud <" in page


def test_pr_open_means_a_pull_request_that_is_not_merged(make):
    client = make()
    assert _titles(client, "?pr=open") == {"Fix the login page", "Cloud job"}            # b is merged
    page = client.get("/tasks?pr=open").text
    chip = page[page.index('class="chips pr-chips"'):]
    assert re.search(r'<a class="chip" href="\?#history" aria-current="true">PR open <span class="count">2</span>', chip)
    assert 'href="?pr=open#history"' in client.get("/tasks").text                        # off: the chip turns it on
    assert _titles(client, "?pr=other") == _titles(client, "")                           # only "open" counts


def test_filters_combine(make):
    client = make()
    assert _titles(client, "?q=login&agent=gemini") == {"Refactor LOGIN flow"}
    assert _titles(client, "?q=login&status=done") == {"Fix the login page"}
    assert _titles(client, "?q=login&repo=u/api&status=failed") == {"Refactor LOGIN flow"}
    assert _titles(client, "?pr=open&agent=cloud&q=job") == {"Cloud job"}
    assert _titles(client, "?pr=open&agent=claude-code&q=cloud") == set()                # a cloud task is not "claude-code"
    assert _titles(client, "?pr=open&agent=codex") == set()


def test_chip_counts_follow_the_other_filters(make):
    client = make()
    page = client.get("/tasks?q=login").text
    status = page[page.index('class="chips status-chips"'):page.index("</nav>", page.index('class="chips status-chips"'))]
    assert re.search(r"All <span class=\"count\">2</span>", status)
    assert "Failed <span" in status and "Done <span" in status
    # A repo chip counts what picking it would show under the current search; it stays listed at 0.
    repo = page[page.index('class="chips repo-chips"'):page.index("</nav>", page.index('class="chips repo-chips"'))]
    assert re.search(r">app <span class=\"count\">1</span>", repo) and re.search(r">api <span class=\"count\">1</span>", repo)
    none = client.get("/tasks?q=docs").text
    assert re.search(r">app <span class=\"count\">0</span>", none)


def test_pager_and_chips_keep_every_filter(make):
    many = [_task(f"m{i}", title=f"Login step {i}", agent="codex", pr_url=PR, finished_at=time.time() - i)
            for i in range(12)]
    client = make(many + SEED)
    page = client.get("/tasks?q=login&agent=codex&pr=open").text
    assert len(_history_titles(page)) == 10
    nxt = re.search(r'<a class="btn ghost small" href="([^"]+)" rel="next">', page).group(1)
    for part in ("q=login", "agent=codex", "pr=open", "page=2"):
        assert part in html.unescape(nxt)
    page2 = client.get("/tasks" + html.unescape(nxt)).text
    assert len(_history_titles(page2)) == 2
    # Chips keep the search and the other filters, and drop the page.
    chips = html.unescape(page[page.index('class="chips repo-chips"'):page.index("</nav>", page.index('class="chips repo-chips"'))])
    assert 'href="?agent=codex&pr=open&q=login&repo=u%2Fapi#history"' in chips
    assert "page=" not in chips


def test_search_form_is_a_plain_get_that_keeps_filters(make):
    client = make()
    page = client.get('/tasks?status=done&repo=u/app&agent=codex&pr=open&q=a"b').text
    form = page[page.index('<form class="task-search"'):page.index("</form>", page.index('<form class="task-search"'))]
    assert 'method="get"' in form and 'action="/tasks#history"' in form and 'role="search"' in form
    for name, value in (("status", "done"), ("repo", "u/app"), ("agent", "codex"), ("pr", "open")):
        assert f'<input type="hidden" name="{name}" value="{value}">' in form
    assert 'name="q" value="a&#34;b"' in form                      # escaped, not injected
    assert 'type="submit"' in form and "Filters · 4" in form        # status, repo, agent, PR open
    assert "csrf" not in form                                       # a GET form needs no token


def test_search_xss_is_escaped_in_the_empty_state(make):
    page = make().get("/tasks?q=%3Cscript%3Ealert(1)%3C/script%3E").text
    assert "<script>alert(1)" not in page
    assert "&lt;script&gt;alert(1)" in page


@pytest.mark.parametrize("lang,t", [("en", EN), ("es", ES)])
def test_no_match_says_what_was_searched(make, lang, t):
    page = make(lang=lang).get("/tasks?q=zzz").text
    assert 'data-empty-state="tasks-filtered"' in page
    assert t["empty_tasks_search"] % "zzz" in page
    assert t["search_clear"] in page
    assert t["search_tasks"] in page and t["filters_btn"] in page    # the bar stays, so it can be edited
    assert "No tasks yet" not in page and t["empty_tasks_title"] not in page


def test_search_keeps_right_now_whole(make):
    running = _task("r", title="Still running", status="running", finished_at=None, started_at=time.time() - 30)
    client = make([running] + SEED)
    page = client.get("/tasks?q=login").text
    assert "Still running" in page[:page.index('id="history"')]
    assert set(_history_titles(page)) == {"Fix the login page", "Refactor LOGIN flow"}


def test_no_history_means_no_search_bar_and_one_agent_means_no_agent_chips(make):
    assert "task-search-bar" not in make([]).get("/tasks").text
    one = make([_task("only", title="One")]).get("/tasks").text
    assert "task-search-bar" in one and "agent-chips" not in one and "pr-chips" not in one


# ------------------------------------------------------------------ rendered check (360 px)

def test_phone_bar_is_pinned_above_the_tab_bar_and_filters_open_the_chips(make, chromium):  # noqa: F811
    browser, expect = chromium
    client = make()

    def serve(route):
        res = client.request(route.request.method, route.request.url, content=route.request.post_data,
                             headers=route.request.headers)
        route.fulfill(status=res.status_code, content_type=res.headers.get("content-type", "text/plain"),
                      body=res.content)

    for scheme in ("light", "dark"):
        context = browser.new_context(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True,
                                      color_scheme=scheme, reduced_motion="reduce")
        try:
            context.route("http://testserver/**", serve)
            page = context.new_page()
            page.add_init_script("window.EventSource = undefined")
            assert page.goto("http://testserver/tasks?q=login&agent=gemini").ok
            bar, panel, button = page.locator("#task-search-bar"), page.locator("#task-filter-panel"), \
                page.locator("[data-filters-toggle]")
            expect(page.locator(".task-search-input")).to_have_value("login")
            expect(button).to_have_text("Filters · 1")
            expect(panel).to_be_hidden()
            geometry = page.evaluate("""() => {
                const bar = document.querySelector('#task-search-bar').getBoundingClientRect();
                const tab = document.querySelector('.tab-bar').getBoundingClientRect();
                const input = document.querySelector('.task-search-input').getBoundingClientRect();
                const go = document.querySelector('.task-search-go').getBoundingClientRect();
                return {gap: tab.top - bar.bottom, barTop: bar.top, vh: innerHeight, input: input.height, go: go.height,
                        sideways: document.documentElement.scrollWidth - innerWidth,
                        size: parseFloat(getComputedStyle(document.querySelector('.task-search-input')).fontSize)};
            }""")
            assert abs(geometry["gap"]) <= 1, geometry                      # sits right on the tab bar
            assert geometry["input"] >= 44 and geometry["go"] >= 44, geometry
            assert geometry["size"] >= 16 and geometry["sideways"] <= 0, geometry   # no iOS zoom, no sideways scroll

            button.click()
            expect(panel).to_be_visible()
            expect(button).to_have_attribute("aria-expanded", "true")
            top = page.evaluate("document.querySelector('#task-filter-panel').getBoundingClientRect().bottom")
            assert top <= geometry["barTop"] + 1                             # opens upward, above the bar
            expect(panel.get_by_role("link", name="Gemini")).to_be_visible()
            page.keyboard.press("Escape")
            expect(panel).to_be_hidden()
            expect(button).to_be_focused()

            # The last card is not hidden behind the pinned bar.
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            last = page.evaluate("""() => {
                const rows = document.querySelectorAll('#history .task-row');
                return rows.length ? rows[rows.length - 1].getBoundingClientRect().bottom : 0;
            }""")
            assert 0 < last <= geometry["barTop"] + 1, (last, geometry)

            # A chip is a link: it keeps the search and goes to the filtered list.
            button.click()
            panel.get_by_role("link", name=re.compile("^Gemini")).click()
            expect(page.locator(".task-search-input")).to_have_value("login")
            assert "agent=gemini" in page.url and "q=login" in page.url
        finally:
            context.close()


def test_desktop_shows_the_chips_in_the_page_and_no_script_needs_no_button(make, chromium):  # noqa: F811
    browser, expect = chromium
    client = make()

    def serve(route):
        res = client.request(route.request.method, route.request.url, content=route.request.post_data,
                             headers=route.request.headers)
        route.fulfill(status=res.status_code, content_type=res.headers.get("content-type", "text/plain"),
                      body=res.content)

    for label, options in (("desktop", {"viewport": {"width": 1280, "height": 800}}),
                           ("phone without scripts", {"viewport": {"width": 360, "height": 740},
                                                      "java_script_enabled": False})):
        context = browser.new_context(color_scheme="dark", **options)
        try:
            context.route("http://testserver/**", serve)
            page = context.new_page()
            assert page.goto("http://testserver/tasks?pr=open").ok
            expect(page.locator("#task-filter-panel")).to_be_visible()
            expect(page.locator("[data-filters-toggle]")).to_be_hidden()
            expect(page.locator(".task-search-input")).to_be_visible()
            position = page.evaluate("getComputedStyle(document.querySelector('#task-search-bar')).position")
            assert position == "static", f"{label}: the bar must stay in the page"
        finally:
            context.close()
