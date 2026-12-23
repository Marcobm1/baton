"""HX-89 on the page: boxes that are ticked, the workflows of a fork, the tree and the search of a diff, the pull request
before there is one, stopping it, and what each project says about its texts."""

from __future__ import annotations

import re

import httpx
import pytest

from baton import own_settings, projects, pulls
from fake_github import A, FakeGitHub, ME, issue, pull
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx21_git_actions import _git, his  # noqa: F401
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx89_git import EN, _hook, site  # noqa: F401

BODY = "Steps:\r\n\r\n- [ ] write it\r\n- [x] read it\r\n\r\n```\r\n- [ ] not a box\r\n```\r\n<!-- - [ ] nor this -->\r\n1. one\r\n   - [ ] inside **it**\r\n"
OTHER = {"__typename": "User", "login": "ana"}


@pytest.fixture
def hub(site, monkeypatch):  # noqa: F811
    return lambda *items, **repo: FakeGitHub(*items, **repo).use(monkeypatch)


def _do(site, action, body=None, number=7):  # noqa: F811
    return site.client.post(f"/api/pulls/u/demo/{number}/do/{action}", headers=site.headers, json=body or {})


# ------------------------------------------------------------------ boxes

def test_a_box_is_ticked_in_the_text_github_has_and_nothing_else_of_it(site, hub):  # noqa: F811
    gh = hub(pull(7, body=BODY), issue(3, body="- [ ] a"), pull(8, body=BODY, viewerCanUpdate=False))
    one = site.client.get("/api/pulls/u/demo/7").json()
    assert one["boxes"] == [False, True, False]
    done = _do(site, "tick", {"n": 2, "on": True, "mark": one["source"]["mark"]}).json()["one"]
    assert done["boxes"] == [False, True, True] and gh.at("u/demo", 7)["body"] == BODY.replace("\r\n", "\n").replace("[ ] inside", "[x] inside")
    assert set(gh.done[-1][2]) == {"body"}
    # What he saw is not what there is now: nothing is written.
    late = _do(site, "tick", {"n": 0, "on": True, "mark": one["source"]["mark"]})
    assert late.status_code == 409 and late.json()["detail"] == EN["gh_err_ticked"] and len(gh.done) == 1
    mark = done["source"]["mark"]
    for bad, code in (({"n": 3, "on": True, "mark": mark}, 409), ({"n": -1, "on": True, "mark": mark}, 409), ({"n": True, "on": True, "mark": mark}, 400), ({"n": 0, "on": 1, "mark": mark}, 400)):
        assert _do(site, "tick", bad).status_code == code, bad
    assert site.client.post("/api/pulls/u/demo/7/do/tick", json={"n": 0, "on": True, "mark": mark}).status_code == 403
    other = site.client.get("/api/pulls/u/demo/3").json()
    assert _do(site, "tick", {"n": 0, "on": True, "mark": other["source"]["mark"]}, 3).json()["one"]["boxes"] == [True]
    assert site.client.get("/api/pulls/u/demo/8").json()["boxes"] == []           # he cannot edit it


def test_boxes_that_do_not_read_the_same_here_are_only_drawings():
    assert pulls.boxes("- [ ] a\n- [ ] <b>b</b>\n", "u/demo") == [False, False]
    assert pulls.boxes("<details>\n\n- [ ] a\n", "u/demo") in ([], [False])
    assert pulls.boxes("- [ ] <!-- x -->\n- [x] b", "u/demo") == [] or len(pulls.boxes("- [ ] <!-- x -->\n- [x] b", "u/demo")) == 2
    for hostile in ("- [ ] " * 9000, "<!--" * 15_000 + "- [ ] a", "- [x] `\n" * 8000):
        pulls.boxes(hostile, "u/demo")                                      # none takes seconds: the suite has a limit


# ------------------------------------------------------------------ the workflows of a fork, and a merge

WAITS = {"nodes": [{"commit": {"checkSuites": {"nodes": [{"conclusion": "ACTION_REQUIRED", "workflowRun": {"workflow": {"name": "CI"}}}, {"conclusion": "SUCCESS", "workflowRun": {"workflow": {"name": "Docs"}}}]}}}]}


def _fork(**more):
    return pull(7, isCrossRepository=True, headRepository={"nameWithOwner": "ana/demo"}, author=OTHER, viewerDidAuthor=False, runs=[], waiting=WAITS, **more)


def test_the_workflows_of_a_fork_run_when_he_says_and_only_at_that_commit(site, hub):  # noqa: F811
    gh = hub(_fork())
    gh.runs = [{"id": 5, "head_sha": A, "conclusion": "action_required"}, {"id": 6, "head_sha": "c" * 40, "conclusion": "action_required"}, {"id": 7, "head_sha": A, "conclusion": "success"}]
    one = site.client.get("/api/pulls/u/demo/7").json()
    assert one["can"]["approve"] and one["waiting"] == ["CI"]
    assert _do(site, "approve", {"sha": "c" * 40}).status_code == 409 and not gh.done
    got = _do(site, "approve", {"sha": A}).json()
    assert got["said"] == {"runs": 1} and gh.done == [("POST", "/repos/u/demo/actions/runs/5/approve", None)]
    assert not got["one"]["can"]["approve"] and _do(site, "approve", {"sha": A}).json()["detail"] == EN["gh_err_nothing_waits"]


def test_nobody_else_may_and_his_own_need_no_word(site, hub):  # noqa: F811
    hub(_fork(), viewerPermission="READ")
    assert not site.client.get("/api/pulls/u/demo/7").json()["can"]["approve"]
    hub(pull(7, waiting=WAITS))
    assert not site.client.get("/api/pulls/u/demo/7?fresh=true").json()["can"]["approve"]


def test_the_credits_leave_a_merge_when_he_asks_for_it(site, hub):  # noqa: F811
    gh = hub(pull(7), pull(8), pull(9))
    assert _do(site, "merge", {"sha": A, "method": "merge"}).status_code == 200
    assert gh.done[-1][2] == {"sha": A, "merge_method": "merge"} and "message" not in gh.asked           # as it comes: GitHub writes it whole
    own_settings.put(site.ctx.settings.data_dir, "merge_credits", "on")
    assert _do(site, "merge", {"sha": A, "method": "squash"}, 8).status_code == 200
    assert gh.done[-1][2] == {"sha": A, "merge_method": "squash", "commit_message": "Two lines."}
    gh.refuse["viewerMergeBodyText"] = httpx.Response(502, text="Bad gateway")
    before = len(gh.done)
    assert _do(site, "merge", {"sha": A, "method": "merge"}, 9).status_code >= 400 and len(gh.done) == before      # not merged with a message he does not want


# ------------------------------------------------------------------ the pages

@pytest.fixture
def desk(site, chromium):  # noqa: F811
    """A page of the chat with its panel at `u/demo`; it says at the end that no script failed."""
    browser, expect = chromium
    errors, pages = [], []

    def go(width=1440, path="/chat?agent=claude-code", **how):
        page = browser.new_page(viewport={"width": width, "height": 860}, **how)
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + path)
        if path.startswith("/chat"):
            page.evaluate("""() => { const at = document.querySelector('[data-oc-folder]'); if (![...at.options].some(o => o.value === 'u/demo')) at.append(new Option('u/demo', 'u/demo'));
                                     at.value = 'u/demo'; at.dispatchEvent(new Event('change')); }""")
        pages.append(page)
        return page, expect
    with chat_site(site.app) as base:
        yield go
        for page in pages:
            page.close()
    assert not errors


def _fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_many_changes_have_a_tree_a_search_and_only_code(site, desk, width):  # noqa: F811
    for path, text in (("src/web/routes/login.py", "token = make(user)\nlog('Entró')\n"), ("src/web/app.py", "x = 1\n" * 60 + "TOKEN = 2\n"), ("tests/test_login.py", "token\n")):
        (site.folder / path).parent.mkdir(parents=True, exist_ok=True)
        (site.folder / path).write_text(text, encoding="utf-8")
    page, expect = desk(width)
    page.locator("[data-panel-toggle]").click()
    expect(page.locator(".wb-file")).to_have_count(3)
    # The tree: folders with one thing inside are one line, and a press goes to the file.
    page.get_by_role("button", name=EN["wb_tree"]).click()
    tree = page.get_by_role("navigation", name=EN["wb_tree"])
    expect(tree.locator(".is-dir")).to_have_text(["src/web", "routes", "tests"])
    side = tree.bounding_box()["x"] + tree.bounding_box()["width"] <= page.locator(".wb-list").bounding_box()["x"] + 1
    assert side == (width > 600)                                                # beside the lines, or over them on a phone
    tree.get_by_role("button", name="login.py", exact=False).first.click()
    expect(page.locator('[data-file="src/web/routes/login.py"] .wb-code')).to_be_visible()
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowLeft")
    expect(tree.locator(".wb-leaf:visible")).to_have_text([re.compile(name) for name in ("^src/web$", "^routes$", r"^app\.py", "^tests$", r"^test_login\.py")])
    # Ctrl+F in the changes looks in their lines, also in the files that are closed.
    page.keyboard.press("Control+f")
    box = page.get_by_role("textbox", name=EN["wb_lookfor"])
    expect(box).to_be_focused()
    box.fill("token")
    status = page.locator(".wb-lookfor-n")
    expect(status).to_have_text(re.compile(r"^\d/3$"))
    before = status.text_content()
    page.keyboard.press("Enter")
    expect(status).not_to_have_text(before)
    for _ in range(3):
        if status.text_content() == "1/3":
            break
        page.keyboard.press("Enter")
    expect(page.locator('[data-file="src/web/app.py"] .wb-code')).to_be_visible()
    assert page.evaluate("[...CSS.highlights.get('huo-diff-here')].map(String).join()").lower() == "token"
    box.fill("entro")                                                           # without the accent
    expect(status).to_have_text("1/1")
    box.fill("nowhere")
    expect(status).to_have_text(EN["wb_lookfor_none"])
    page.keyboard.press("Escape")
    expect(box).to_be_hidden()
    expect(page.locator("[data-workbench]")).to_be_visible()                    # the search closes, not the panel
    assert page.evaluate("CSS.highlights.get('huo-diff').size") == 0 and _fits(page)
    page.get_by_role("button", name=EN["wb_looks"]).click()
    page.get_by_role("menuitemcheckbox", name=EN["wb_only_code"]).click()
    expect(page.locator(".wb-file")).to_have_count(2)
    expect(page.locator(".wb-aside")).to_contain_text(EN["wb_aside_one"])
    page.locator(".wb-aside").get_by_role("button").click()
    expect(page.locator(".wb-file")).to_have_count(3)


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_a_pull_request_is_read_and_changed_before_there_is_one(site, desk, width):  # noqa: F811
    page, expect = desk(width)
    page.locator("[data-panel-toggle]").click()
    page.get_by_role("button", name=EN["wb_git_push_pr"], exact=True).click()
    dialog = page.get_by_role("dialog", name=EN["wb_pr_title"])
    title, text = dialog.get_by_label(EN["wb_pr_name"]), dialog.get_by_label(EN["wb_pr_text"])
    expect(title).to_be_focused()
    title.fill("My own title")
    dialog.get_by_role("button", name=EN["wb_pr_write"]).click()
    expect(text).to_have_value("Because one was not enough")
    expect(title).to_have_value("My own title")                                 # his words stay
    dialog.get_by_label(EN["wb_pr_draft"]).check()
    assert _fits(page)
    text.press("Control+Enter")
    _wait(lambda: site.opened)
    expect(page.locator("[data-notify]")).to_contain_text(EN["wb_git_done_pr"])
    assert site.opened == [{"branch": "work", "base": "main", "title": "My own title", "body": "Because one was not enough", "draft": True}]
    # Its key copies the address of the branch's pull request.
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    if width > 1100:
        page.locator("[data-text]").focus()
        page.keyboard.press("Control+Shift+K")
        page.wait_for_function("async () => await navigator.clipboard.readText() === 'https://github.com/u/demo/pull/9'")


@browser_only
def test_what_runs_can_be_stopped_from_any_of_his_pages(site, desk, tmp_path):  # noqa: F811
    mark = tmp_path / "ran"
    _hook(tmp_path, site.folder, "pre-push", f"echo ran > '{mark.as_posix()}'\nsleep 60\n")
    page, expect = desk()
    page.locator("[data-panel-toggle]").click()
    page.locator(".wb-git-more summary").click()
    push = page.get_by_role("button", name=EN["wb_git_push"], exact=True)
    push.focus()
    # The state read again (the fetch that begins with the panel ends about now) does not close it under his hand.
    page.evaluate("window.was = document.querySelector('.wb-git-more'); document.querySelector('[data-oc-folder]').dispatchEvent(new Event('change'))")
    page.wait_for_function("document.querySelector('.wb-git-more') && document.querySelector('.wb-git-more') !== window.was")
    expect(push).to_be_focused()
    push.click()
    _wait(mark.exists)
    phone, _ = desk(390)
    phone.locator("[data-panel-toggle]").click()
    phone.get_by_role("button", name=EN["wb_git_stop"], exact=True).click()
    for each in (phone, page):
        expect(each.locator("[data-notify]")).to_contain_text(EN["wb_git_halt_push"])
        expect(each.get_by_role("button", name=EN["wb_git_stop"], exact=True)).to_have_count(0)
    assert _git(tmp_path / "hub.git", "branch", "--list", "work") == ""


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_boxes_and_a_fork_on_the_page_of_a_pull_request(site, hub, desk, width):  # noqa: F811
    gh = hub(_fork(body=BODY, viewerCanUpdate=True))
    gh.runs = [{"id": 5, "head_sha": A, "conclusion": "action_required"}]
    page, expect = desk(width, "/pulls?open=u/demo/7")
    boxes = page.get_by_role("checkbox")
    expect(boxes).to_have_count(3)
    first = page.get_by_role("checkbox", name="write it")
    expect(first).not_to_be_checked()
    first.focus()
    page.keyboard.press("Space")
    expect(first).to_be_checked()
    expect(first).to_be_focused()
    assert "[x] write it" in gh.at("u/demo", 7)["body"]
    page.get_by_role("button", name=EN["gh_approve"]).click()
    dialog = page.get_by_role("dialog", name=EN["gh_approve_title"].format(n=7))
    expect(dialog).to_contain_text("ana/demo")
    assert not any("approve" in str(d[1]) for d in gh.done)
    dialog.get_by_role("button", name=EN["gh_approve_yes"]).click()
    expect(page.locator("[data-notify]")).to_contain_text(EN["gh_approve_done_one"])
    expect(page.get_by_role("button", name=EN["gh_approve"])).to_have_count(0)
    # The same tree and search over its files.
    page.get_by_role("tab").nth(2).click()
    expect(page.locator(".wb-file")).to_have_count(2)
    page.get_by_role("button", name=EN["wb_tree"]).click()
    expect(page.get_by_role("navigation", name=EN["wb_tree"]).locator(".wb-leaf")).to_have_count(3)
    page.get_by_role("button", name=EN["wb_lookfor"]).click()
    page.get_by_role("textbox", name=EN["wb_lookfor"]).fill("days")
    expect(page.locator(".wb-lookfor-n")).to_have_text("1/1")
    assert _fits(page)


@browser_only
def test_the_texts_of_a_project_and_the_section_of_git(site, hub, desk):  # noqa: F811
    hub()
    data = site.ctx.settings.data_dir
    page, expect = desk(1440, "/settings#s-git")
    expect(page.locator("[data-github-said]")).to_contain_text("Signed in as " + ME)
    rules = page.get_by_role("textbox", name=EN["own_git_rules"])
    rules.fill("Say why.\nNo lists.")
    with page.expect_navigation():
        rules.blur()
    expect(rules).to_have_value("Say why.\nNo lists.")
    assert own_settings.get(data, "git_rules") == "Say why.\nNo lists."
    page, expect = desk()
    page.evaluate("window.HuoProjects.open('settings', {key: 'u/demo'})")
    dialog = page.get_by_role("dialog")
    dialog.get_by_label(EN["cp_conventional"]).select_option("on")
    _wait(lambda: projects.rows(data).get("u/demo", {}).get("texts") == {"conventional": "on"})
    dialog.get_by_label(EN["cp_rules"], exact=True).fill("In French.")
    dialog.get_by_label(EN["cp_rules"], exact=True).blur()
    _wait(lambda: projects.rows(data)["u/demo"]["texts"] == {"rules": "In French.", "conventional": "on"})
    page, expect = desk(1440, "/settings#s-look")
    page.locator("#look-diff").get_by_role("button", name=EN["st_diff_blue"]).click()
    expect(page.locator("html")).to_have_attribute("data-type-diff", "blue")
