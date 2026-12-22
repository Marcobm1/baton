"""HX-92: in the message box, ":skill" writes what a skill says and "@model" has part of the work done by another model."""

from __future__ import annotations

import os

import pytest

from baton import chat_skills, i18n, worker_requests
from baton.routes import workers as workers_routes
from hx92_page import huo, new_page, shots  # noqa: F401
from test_agents_phase2 import _wait
from test_ao08_worker_requests import FakeChat, decide, env, requests_of, thread  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium  # noqa: F401


def _skill(place, name, text):
    file = place / name / "SKILL.md"
    file.parent.mkdir(parents=True)
    file.write_text(text, encoding="utf-8", newline="")
    return file


# ------------------------------------------------------------------ :skill (a27)
def test_the_skills_of_the_folder_and_his(tmp_path, monkeypatch):
    folder, home = tmp_path / "repo", tmp_path / "home"
    monkeypatch.setattr(chat_skills, "home", lambda: home)
    assert chat_skills.listed(folder) == [] and chat_skills.text(folder, "review") == ""
    _skill(folder / ".claude/skills", "review", "---\r\nname: review\r\ndescription: Reads a diff\r\n---\r\n\r\n# Review\r\n\r\nRead the diff first.\r\n")
    _skill(home / ".claude/skills", "review", "his own")
    _skill(home / ".agents/skills/synced", "write-tests", "---\ndescription: a: b: c\n---\nWrite the tests.")        # inside a folder of skills; not YAML
    _skill(home / ".codex/skills", "a-review", "Plain, with no header.")
    _skill(home / ".codex/skills", "review-long", "x" * (chat_skills.MAX_BYTES + 1))
    _skill(home / ".codex/skills", "review-empty", "---\nname: x\n---\n")
    # The folder's before his, the ones that start like that first; not the ones that cannot be read.
    assert chat_skills.listed(folder, "REV") == [
        {"name": "review", "where": "folder", "about": "Reads a diff"}, {"name": "a-review", "where": "own", "about": ""}]
    assert chat_skills.text(folder, "review") == "# Review\n\nRead the diff first."
    assert chat_skills.text(folder, "write-tests") == "Write the tests." and chat_skills.listed(folder, "tests")[0]["about"] == ""
    for name in ("../review", "review/..", "review-long", "nope", ""):
        assert chat_skills.text(folder, name) == ""


@pytest.mark.skipif(os.name == "nt", reason="A link needs permission on Windows")
def test_a_skill_that_is_a_link_to_elsewhere_is_not_read(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_skills, "home", lambda: tmp_path / "home")
    (tmp_path / "secret").write_text("a key", encoding="utf-8")
    (tmp_path / "repo/.claude/skills/bad").mkdir(parents=True)
    (tmp_path / "repo/.claude/skills/bad/SKILL.md").symlink_to(tmp_path / "secret")
    assert chat_skills.listed(tmp_path / "repo") == [] and chat_skills.text(tmp_path / "repo", "bad") == ""


# ------------------------------------------------------------------ @model (a33)
def test_which_model_a_text_names():
    assert worker_requests.mentions("the tests to @haiku:claude-code, the docs to @opencode-go/glm-5.3:opencode. @haiku:claude-code") == [
        {"agent": "claude-code", "model": "haiku"}, {"agent": "opencode", "model": "opencode-go/glm-5.3"}]
    assert worker_requests.mentions("@qwen:7b:local @default:codex") == [{"agent": "local", "model": "qwen:7b"}, {"agent": "codex", "model": ""}]
    for no in ("me@haiku:claude-code", "@src/app.py", "@haiku", "@haiku:claude-codex", "@haiku:codex/x", None):
        assert worker_requests.mentions(no) == [], no
    assert worker_requests.told("hello") == "" and "@haiku:claude-code" in worker_requests.told("use @haiku:claude-code")


def _ask(env, tid, **more):  # noqa: F811
    body = "\n".join(f"{k}: {v}" for k, v in {"id": "one", "what": "Write the tests", **more}.items())
    return workers_routes.answered(env["ctx"], FakeChat(tid), f"```worker-request\n{body}\n```")


def test_the_model_he_names_is_the_one_of_the_request(env):  # noqa: F811
    history = env["ctx"].chat_history
    tid = thread(env)
    history.append_message(tid, "user", "give the tests to @gpt-6.2-astra:gemini and the docs to @gpt-6.2-astra:codex")
    _ask(env, tid, id="docs", what="The docs, for @gpt-6.2-astra:codex")
    _ask(env, tid, id="tests", what="The tests", instructions="For @gpt-6.2-astra:gemini: write them.")
    _ask(env, tid, id="other", what="Something else, for @gpt-6.2-astra:claude-code")      # the agent names one that he did not
    picks = {r["id"]: r["suggested"] for r in requests_of(env, tid)}
    assert picks["docs"] == {"agent": "codex", "model": "gpt-6.2-astra", "effort": ""}
    assert picks["tests"] == {"agent": "gemini", "model": "gpt-6.2-astra", "effort": ""}
    assert picks["other"]["agent"] != "claude-code"                                        # Huo's own suggestion, as before
    # Nothing starts until he approves, and then it is that one.
    assert env["ctx"].store.all() == []
    done = decide(env, tid, "tests", action="approve", **picks["tests"])
    assert done.status_code == 200, done.text
    task = env["ctx"].store.get(done.json()["task_id"])
    assert (task.agent, task.model) == ("gemini", "gpt-6.2-astra")


def test_only_his_words_choose_and_never_something_broader(env):  # noqa: F811
    choices = [{"agent": "gemini", "models": [{"id": "flash"}]}, {"agent": "opencode", "models": [{"id": "opencode-go/glm-5.3"}]}]
    his = {"role": "user", "content": "the tests to @flash:gemini"}
    # With one named, the request need not repeat it; in Confirm it cannot be an agent with every permission.
    assert worker_requests.wished([his], {"what": "Tests"}, choices) == {"agent": "gemini", "model": "flash", "effort": ""}
    assert worker_requests.wished([his], {"what": "Tests"}, worker_requests.within(choices, True)) is None
    assert worker_requests.wished([{"role": "user", "content": "@made-up:gemini"}], {"what": "Tests"}, choices) is None
    for other in ({"role": "assistant", "content": his["content"]}, his | {"meta": "by:Codex"}):            # its agent, or another one (HX-78)
        assert worker_requests.wished([other], {"what": "Tests, for @flash:gemini"}, choices) is None
    # The last message of his that names one counts.
    later = {"role": "user", "content": "better @opencode-go/glm-5.3:opencode"}
    assert worker_requests.wished([his, later, {"role": "user", "content": "go"}], {"what": "Tests"}, choices)["agent"] == "opencode"


def test_the_menu_offers_what_a_worker_may_be(env):  # noqa: F811
    ask = lambda **q: env["client"].get("/api/workbench/worker-models", params={"folder": "folder:desk", **q}).json()["models"]  # noqa: E731
    assert [m["mention"] for m in ask(q="astra", mode="full")] == [f"@gpt-6.2-astra:{a}" for a in ("claude-code", "codex", "gemini")]
    assert ask(q="ASTRA", mode="host") == [] == ask(q="glm", folder="scratch")
    assert env["client"].get("/api/workbench/worker-models").status_code == 422


def test_the_agent_is_told_how_and_he_sees_his_own_words(huo):  # noqa: F811
    app, client, headers = huo
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "the tests to @haiku:claude-code"})
    _wait(lambda: not chat.busy)
    said = next(e for e in chat.events if e["type"] == "user")
    assert "worker-request block" in said["text"] and said["note"] == "the tests to @haiku:claude-code"
    assert client.get(f"/api/chat-threads/{chat._thread_id}").json()["messages"][0]["content"] == "the tests to @haiku:claude-code"


def test_their_words():
    en, es = i18n.strings("en"), i18n.strings("es")
    for key in ("wb_m_worker", "wb_skill_own", "wb_skill_folder", "wb_err_skill"):
        assert en[key] != es[key]


@browser_only
def test_both_in_the_box(chromium, huo, tmp_path, monkeypatch):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    monkeypatch.setattr(chat_skills, "home", lambda: tmp_path / "home")
    _skill(tmp_path / "home/.claude/skills", "short", "Answer in one line.")
    _skill(tmp_path / "home/.claude/skills", "review-diff", "---\ndescription: Reads a diff and says what is wrong\n---\n# Review\n\nRead the diff first.")

    async def here(ctx, thread):
        return "folder:desk", "", ""
    monkeypatch.setattr(workers_routes, "_where", here)
    monkeypatch.setattr(workers_routes, "_choices", lambda ctx, repo: [
        {"agent": "claude-code", "label": "Claude Code", "models": [{"id": "claude-haiku-5-5", "label": "Haiku 5.5"}]},
        {"agent": "opencode", "label": "OpenCode", "models": [{"id": "opencode-go/haiku-like", "label": "opencode-go/haiku-like"}]}])
    with chat_site(app) as base:
        page = new_page(browser, base, "/chat?agent=claude-code")
        box, menu = page.locator("[data-text]"), page.locator("#composer-menu")
        rows = menu.get_by_role("option")
        box.click()
        page.keyboard.type("note: a face :) and : alone")
        page.wait_for_timeout(250)
        expect(menu).to_be_hidden()
        box.fill("")
        page.keyboard.type("Look at this, :rev")
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("Reads a diff and says what is wrong")
        shots(page, "skill-menu")
        page.keyboard.press("Enter")
        expect(box).to_have_value("Look at this, \n\n# Review\n\nRead the diff first. ")
        page.keyboard.press("Control+z")                         # it is a thing he wrote
        expect(box).to_have_value("Look at this, :rev")
        box.fill("")
        page.keyboard.type(":sho")
        expect(rows).to_have_count(1)
        page.keyboard.press("Tab")
        expect(box).to_have_value("Answer in one line. ")

        page.keyboard.type("The tests to @haiku")
        expect(rows).to_have_count(1)                            # it starts on this computer: only what it may start
        expect(rows.first).to_contain_text("opencode-go/haiku-like")
        page.locator('[data-mode][value="full"]').evaluate("e => { e.checked = true; }")
        page.keyboard.press("Backspace")
        expect(rows).to_have_count(2)
        shots(page, "model-menu")
        page.keyboard.press("Enter")
        expect(box).to_have_value("Answer in one line. The tests to @claude-haiku-5-5:claude-code ")
        assert page.errors == []
        page.context.close()
