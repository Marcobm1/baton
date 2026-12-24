"""HX-140: the keys of a project: sealed on the disk, given to the tasks he trusts, and never in a log or in a push."""

from __future__ import annotations

import base64
import dataclasses
import json
import os
import subprocess
import time

import pytest

from baton import preflight, project_secrets, secret_scrub
from baton import runner as runner_mod
from baton.i18n import strings
from baton.ping import agent_env
from baton.project_secrets import NOTHING, Hider, ProjectSecrets, SealError, in_push
from baton.projects import ProjectError
from baton.runner import Task
from test_hx21_git_actions import his  # noqa: F401
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx68_projects import place, repo_of, tab  # noqa: F401
from test_runner import _fake_agent_runner, _wait, git, make_repo

VALUE = 'pay_7Hq"2\\xÑ-94kd'          # what JSON, an address and a shell each write in their own way
OTHER = "postgres://ana:9fK2@db.example/shop"


class Seal:
    """Stands in for Windows: opens only with the same words, and what it gives has nothing of the value."""

    def seal(self, value: bytes, about: bytes) -> bytes:
        return base64.b85encode(bytes(b ^ 0x5A for b in about + b"\0\0" + value))

    def open(self, sealed: bytes, about: bytes) -> bytes:
        kept, _, value = bytes(b ^ 0x5A for b in base64.b85decode(sealed)).partition(b"\0\0")
        if kept != about:
            raise SealError("other words")
        return value


@pytest.fixture(autouse=True)
def _nothing_left(monkeypatch):
    monkeypatch.setattr(secret_scrub, "_exact", {})


@pytest.fixture
def kept(tmp_path) -> ProjectSecrets:
    return ProjectSecrets(tmp_path / "data", Seal())


def task(**more) -> Task:
    return Task(**{"id": "t1", "repo": "x/demo", "title": "Add DONE", "details": "", "agent": "codex", "where": "local", "created_at": time.time(),
                   "branch": "baton/t1", "base": "main", "open_pr": True, **more})


# ------------------------------------------------------------------ keeping them

def test_what_is_on_the_disk_says_nothing_and_opens_only_where_it_was(kept, tmp_path):
    kept.put("Ana/Shop", " pay_key ", f"  {VALUE}\n")
    assert kept.given("ana/shop").values == {"PAY_KEY": VALUE}
    [row] = kept.listed("ana/SHOP")
    assert row["name"] == "PAY_KEY" and row["opens"] and set(row) == {"name", "at", "opens"}
    raw = b"".join(p.read_bytes() for p in (tmp_path / "data").glob("baton.sqlite3*"))
    assert b"PAY_KEY" in raw and not Hider({"PAY_KEY": VALUE}).who(raw)
    # Put in the row of another project, it is as if it were not there.
    with project_secrets.db.connect(tmp_path / "data") as conn:
        conn.execute("INSERT INTO project_secrets SELECT 'ana/other', name, sealed, changed_at FROM project_secrets")
    assert kept.given("ana/other").values == {} and kept.given("ana/other").closed == ("PAY_KEY",)
    assert kept.listed("ana/other")[0]["opens"] is False
    assert VALUE not in repr(kept.given("ana/shop"))


@pytest.mark.skipif(os.name != "nt", reason="the encryption of Windows")
def test_windows_seals_and_opens_only_with_the_same_words():
    real = project_secrets.windows()
    sealed = real.seal(VALUE.encode(), b"ana/shop")
    assert not Hider({"K": VALUE}).who(sealed) and real.open(sealed, b"ana/shop").decode() == VALUE
    for wrong in (lambda: real.open(sealed, b"ana/other"), lambda: real.open(sealed[:-1] + bytes([sealed[-1] ^ 1]), b"ana/shop")):
        with pytest.raises(SealError):
            wrong()


@pytest.mark.parametrize("name,value,why", [
    ("", VALUE, "secret_name"), ("2FA", VALUE, "secret_name"), ("A-B", VALUE, "secret_name"), ("A" * 65, VALUE, "secret_name"), (None, VALUE, "secret_name"),
    ("path", VALUE, "secret_taken"), ("PYTHONPATH", VALUE, "secret_taken"), ("GIT_SSH_COMMAND", VALUE, "secret_taken"), ("NODE_OPTIONS", VALUE, "secret_taken"),
    ("GITHUB_TOKEN", VALUE, "secret_taken"), ("BATON_ACCESS_KEY", VALUE, "secret_taken"),
    ("ANTHROPIC_API_KEY", VALUE, "secret_ai"), ("OPENAI_KEY", VALUE, "secret_ai"), ("GEMINI", VALUE, "secret_ai"), ("CLAUDE_CODE_OAUTH_TOKEN", VALUE, "secret_ai"),
    ("MODEL_KEY", "sk-ant-" + "a1" * 20, "secret_ai"), ("MODEL_KEY", "sk-proj-" + "a1" * 20, "secret_ai"),
    ("PAY_KEY", "short", "secret_value"), ("PAY_KEY", "x" * 4001, "secret_value"), ("PAY_KEY", "two lines\nof it", "secret_value"), ("PAY_KEY", 12345678, "secret_value"),
])
def test_what_is_not_kept(kept, name, value, why):
    with pytest.raises(ProjectError) as said:
        kept.put("ana/shop", name, value)
    assert said.value.key == why and kept.listed("ana/shop") == []
    assert all("cp_err_" + why in strings(lang) for lang in ("en", "es"))


def test_the_names_that_projects_use_are_free(kept):
    names = ["STRIPE_KEY", "DATABASE_URL", "NPM_TOKEN", "NODE_AUTH_TOKEN", "HF_TOKEN", "AWS_SECRET_ACCESS_KEY", "GITHUB_CLIENT_SECRET", "GOOGLE_MAPS_KEY"]
    for name in names:
        kept.put("ana/shop", name, VALUE)
    assert [one["name"] for one in kept.listed("ana/shop")] == sorted(names)


def test_there_is_a_most_and_one_is_changed_or_removed(kept, monkeypatch):
    monkeypatch.setattr(project_secrets, "MAX_SECRETS", 2)
    kept.put("ana/shop", "A", VALUE)
    kept.put("ana/shop", "B", VALUE)
    with pytest.raises(ProjectError, match="many"):
        kept.put("ana/shop", "C", VALUE)
    kept.put("ana/shop", "a", OTHER)
    kept.remove("Ana/Shop", "B")
    assert kept.given("ana/shop").values == {"A": OTHER}
    with pytest.raises(ProjectError, match="gone"):
        kept.remove("ana/shop", "B")


def test_with_nowhere_safe_nothing_is_kept(tmp_path):
    none = ProjectSecrets(tmp_path, None)
    with pytest.raises(ProjectError, match="secret_off"):
        none.put("ana/shop", "PAY_KEY", VALUE)
    assert not none.ready and none.listed("ana/shop") == [] and none.for_task(task()) is NOTHING


# ------------------------------------------------------------------ out of sight

def test_it_is_hidden_however_it_is_written():
    from urllib.parse import quote
    hider = Hider({"PAY": VALUE, "DB": OTHER})
    once = json.dumps({"out": VALUE})
    said = [VALUE, once, json.dumps({"line": once}), json.dumps(VALUE, ensure_ascii=False), quote(VALUE, safe=""), base64.b64encode((VALUE + "\n").encode()).decode()]
    for text in said:
        clean = hider.text(f"a {text} b")
        assert "[hidden: PAY]" in clean and "94kd" not in clean and "7Hq" not in clean and clean.startswith("a "), text
    assert hider.who(f"KEY={VALUE}\r\n".encode("utf-16")) == "PAY" and hider.who(b"nothing") == ""
    assert hider.text(f"{OTHER} and {VALUE}") == "[hidden: DB] and [hidden: PAY]"
    assert Hider({}).text("the same") == "the same" and Hider({}).data(b"the same") == b"the same"


def test_a_value_that_comes_in_pieces_never_reaches_the_file(tmp_path):
    # One is the beginning of the other, and one repeats itself: the two ways of cutting it wrong.
    hider = Hider({"LONG": "abcabcabcXYZ", "PART": "abcabcab", "SAME": "zzzzzzzz"})
    text = b"1 abcabcabcXYZ 2 abcabcab 3 abcabcabcabcXYZ zzzzzzzzzz abcabc end abcabcabcXY"
    whole = hider.data(text)
    for size in (1, 2, 3, 5, 7, 11, 64):
        path = tmp_path / f"{size}.log"
        path.write_bytes(b"before\n")
        with hider.through(path) as pipe:
            for at in range(0, len(text), size):
                os.write(pipe.fileno(), text[at:at + size])
        got = path.read_bytes().removeprefix(b"before\n")
        assert got == whole, size
        assert hider.who(got) == ""


def test_what_can_go_is_not_kept_waiting(tmp_path):
    path = tmp_path / "log"
    with Hider({"PAY": VALUE}).through(path) as pipe:
        os.write(pipe.fileno(), b"a line\nanother, with no end")
        limit = time.monotonic() + 10
        while path.read_bytes() != b"a line\nanother, with no end" and time.monotonic() < limit:
            time.sleep(.01)
        assert path.read_bytes() == b"a line\nanother, with no end"


# ------------------------------------------------------------------ who gets them

def test_only_the_tasks_he_can_trust(kept):
    kept.put("x/demo", "PAY_KEY", VALUE)
    for agent in ("claude-code", "codex", "gemini"):
        given = kept.for_task(task(agent=agent))
        assert given.over({"PATH": "p", "Pay_Key": "an older one"}) == {"PATH": "p", "PAY_KEY": VALUE, "BATON_SECRET_NAMES": "PAY_KEY"}
    for more in ({"agent": "opencode"}, {"agent": "local"}, {"untrusted": True}, {"policy_key": "p"}, {"where": "github"}, {"repo": "folder:notes"}, {"repo": "x/other"}):
        assert kept.for_task(task(**more)).over({"PATH": "p"}) == {"PATH": "p"}, more


def test_what_the_agent_starts_with_baton_does_not_have_them(kept):
    kept.put("x/demo", "PAY_KEY", VALUE)
    env = kept.for_task(task()).over({"PATH": "p"})
    assert VALUE in env.values() and agent_env(env) == agent_env({**env, "Pay_Key": VALUE}) == {"PATH": "p"}
    assert agent_env({"PATH": "p", "PAY_KEY": "x"}) == {"PATH": "p", "PAY_KEY": "x"}      # without the list it is any variable


# ------------------------------------------------------------------ one whole task

AGENT = """
import os, sys, pathlib
sys.stdin.reconfigure(encoding="utf-8"); prompt = sys.stdin.read()
sys.stdout.reconfigure(encoding="utf-8")
key = os.environ.get("PAY_KEY", "none")
print("the key is", key, flush=True)
print("asked with", "`PAY_KEY`" in prompt, "and it is in it", key in prompt)
pathlib.Path("DONE.md").write_text({write}, encoding="utf-8")
print("BATON_SUMMARY_BEGIN\\nPaid with", key + ".\\nBATON_SUMMARY_END")
"""


def ran(tmp_path, monkeypatch, kept, write: str, agent: str = "codex", checks: list | None = None):
    work, origin = make_repo(tmp_path)
    if checks is not None:
        (work / ".baton").mkdir()
        (work / preflight.PREFLIGHT_FILE).write_text(json.dumps({"checks": checks}), encoding="utf-8")
        git(work, "add", "-A")
        git(work, "commit", "-qm", "checks")
        git(work, "push", "-q")
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    opened = []
    store, runner = _fake_agent_runner(tmp_path, work, AGENT.replace("{write}", write), opened)
    runner.secrets = kept
    one = task(agent=agent)
    prompts = []
    build = runner_mod.build_prompt
    monkeypatch.setattr(runner_mod, "build_prompt", lambda *a, **k: prompts.append(build(*a, **k)) or prompts[-1])
    runner.submit(one)
    done = _wait(store, "t1")
    for _ in range(200):                # its thread leaves after the page knows the result
        if "t1" not in runner._given:
            break
        time.sleep(.02)
    assert runner._given == {}
    there = subprocess.run(["git", "-C", str(origin), "branch", "--list", "baton/t1"], capture_output=True, text=True, check=True).stdout
    return done, store.read_log("t1"), opened, bool(there.strip()), prompts


def test_a_task_works_with_the_key_and_nobody_reads_it(tmp_path, monkeypatch, kept):
    kept.put("x/demo", "PAY_KEY", VALUE)
    done, log, opened, pushed, prompts = ran(tmp_path, monkeypatch, kept, '"paid " + str(len(key))')
    assert done.status == "done" and pushed, done.message
    assert "the key is [hidden: PAY_KEY]" in log and "asked with True and it is in it False" in log
    assert "Keys of the project in its environment: PAY_KEY" in log
    assert done.summary == "Paid with [hidden: PAY_KEY]."
    assert not Hider({"PAY_KEY": VALUE}).who("\n".join([log, *prompts, *map(str, opened), json.dumps(dataclasses.asdict(done), default=str)]).encode())
    # From then on, what Huo sends anywhere hides it too.
    assert secret_scrub.scrub(f"look: {VALUE}") == "look: [hidden: PAY_KEY]"


def test_a_commit_with_the_value_is_not_pushed(tmp_path, monkeypatch, kept):
    kept.put("x/demo", "PAY_KEY", VALUE)
    done, log, opened, pushed, _prompts = ran(tmp_path, monkeypatch, kept, '"KEY=" + key')
    assert done.status == "failed" and not pushed and opened == []
    assert "PAY_KEY" in done.message and "nothing was pushed" in done.message and "baton/t1" in done.message and VALUE not in done.message + log


def test_the_quick_checks_have_it_and_say_nothing_of_it(tmp_path, monkeypatch, kept):
    kept.put("x/demo", "PAY_KEY", VALUE)
    check = "import os, sys; sys.stdout.reconfigure(encoding='utf-8'); print('with', os.environ['PAY_KEY']); sys.exit(1)"
    done, log, _opened, pushed, _prompts = ran(tmp_path, monkeypatch, kept, '"paid"', checks=[{"name": "pays", "cmd": ["{python}", "-c", check]}])
    assert pushed and "with [hidden: PAY_KEY]" in log and VALUE not in log, done.message


def test_without_trust_or_without_keys_all_is_as_it_was(tmp_path, monkeypatch, kept):
    kept.put("x/demo", "PAY_KEY", VALUE)
    done, log, _opened, pushed, prompts = ran(tmp_path, monkeypatch, kept, '"paid"', agent="opencode")
    assert done.status == "done" and pushed and "the key is none" in log and "asked with False" in log
    assert all("keys of the project" not in p for p in prompts)


def test_one_that_does_not_open_is_said(tmp_path, monkeypatch, kept):
    kept.put("x/demo", "PAY_KEY", VALUE)
    monkeypatch.setattr(Seal, "open", lambda *a: (_ for _ in ()).throw(SealError("other user")))
    done, log, _opened, pushed, _prompts = ran(tmp_path, monkeypatch, kept, '"paid"')
    assert done.status == "done" and pushed and "the key is none" in log and "Not given, because Windows could not open them: PAY_KEY." in log


# ------------------------------------------------------------------ before a push

def test_every_commit_that_would_go_is_looked_at(tmp_path):
    work, _origin = make_repo(tmp_path)
    hider = Hider({"PAY": VALUE})

    def commit(said: str, **files: str | bytes | None) -> str:
        for name, text in files.items():
            path = work / name.replace("_", ".")
            if text is None:
                path.unlink()
            else:
                path.write_bytes(text if isinstance(text, bytes) else text.encode())
        git(work, "add", "-A")
        git(work, "commit", "-qm", said, "--allow-empty")
        return in_push(work, hider)

    def pushed() -> None:
        git(work, "push", "-q", "origin", "HEAD:main")
        git(work, "fetch", "-q", "origin")
        assert in_push(work, hider) == ""

    assert in_push(work, hider) == "" and commit("nothing of it", a_txt="fine\n") == ""
    assert commit("in a file", a_txt=f"fine\n{VALUE}\n") == "PAY"
    assert commit("gone again, but it is in the one before", a_txt="fine\n") == "PAY"
    pushed()                            # what is there already is not this push's
    assert commit("- " + VALUE) == "PAY"
    pushed()
    assert commit("as PowerShell writes a file", b_txt=f"KEY={VALUE}\r\n".encode("utf-16")) == "PAY"
    pushed()
    assert commit("in the middle of a binary file", c_bin=bytes(range(256)) + VALUE.encode() + b"\0") == "PAY"
    pushed()
    git(work, "mv", "c.bin", "moved.bin")
    assert commit("only its place") == ""
    assert commit("and out", moved_bin=None, b_txt="KEY=\n") == ""


def test_a_merge_of_what_is_on_github_is_not_the_task_s(tmp_path):
    work, _origin = make_repo(tmp_path)
    git(work, "checkout", "-qb", "baton/t1")
    (work / "mine.txt").write_text("mine\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "mine")
    git(work, "checkout", "-q", "main")
    (work / "theirs.txt").write_text(VALUE, encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "theirs")
    git(work, "push", "-q", "origin", "main")
    git(work, "checkout", "-q", "baton/t1")
    git(work, "merge", "-q", "--no-edit", "main")
    assert in_push(work, Hider({"PAY": VALUE})) == ""


def test_when_git_cannot_say_nothing_goes(tmp_path):
    with pytest.raises(RuntimeError, match="nothing was pushed"):
        in_push(tmp_path, Hider({"PAY": VALUE}))


# ------------------------------------------------------------------ the page

AT = "/api/chat-projects/secrets"


@pytest.fixture
def shop(place):  # noqa: F811
    app, client, headers, root, _disk = place
    repo_of(root / "shop", "ana/shop")
    repo_of(root / "notes")
    app.state.ctx.runner.repos.forget()
    ctx = app.state.ctx
    ctx.project_secrets = ctx.runner.secrets = ProjectSecrets(ctx.settings.data_dir, Seal())
    return app, client, headers


def test_the_page_never_gets_a_value(shop):
    app, client, headers = shop
    assert client.get(AT, params={"key": "ana/shop"}).json() == {"on": True, "secrets": []}
    got = client.post(AT, headers=headers, json={"key": "ana/shop", "name": "pay_key", "value": VALUE})
    assert got.status_code == 200 and [one["name"] for one in got.json()["secrets"]] == ["PAY_KEY"] and got.headers["cache-control"] == "no-store"
    assert app.state.ctx.runner.secrets.for_task(task(repo="ana/shop")).values == {"PAY_KEY": VALUE}
    for said in (got, client.get(AT, params={"key": "ana/shop"}), client.get("/api/chat-projects")):
        assert not Hider({"K": VALUE}).who(said.content)
    wrong = client.post(AT, headers=headers, json={"key": "ana/shop", "name": "OPENAI_API_KEY", "value": VALUE})
    assert wrong.status_code == 400 and wrong.json()["detail"] == strings("en")["cp_err_secret_ai"] and VALUE not in wrong.text
    assert client.post(AT + "/remove", headers=headers, json={"key": "ana/shop", "name": "PAY_KEY"}).json()["secrets"] == []


def test_only_his_page_and_only_a_repository(shop):
    _app, client, headers = shop
    for path in (AT, AT + "/remove"):
        assert client.post(path, json={"key": "ana/shop", "name": "PAY_KEY", "value": VALUE}).status_code == 403
        for key in ("ana/none", "_local/notes", "scratch", None):
            assert client.post(path, headers=headers, json={"key": key, "name": "PAY_KEY", "value": VALUE}).status_code == 404, key
    assert client.get(AT, params={"key": "_local/notes"}).status_code == 404


def test_where_windows_is_not_there_the_page_says_so(shop):
    app, client, headers = shop
    app.state.ctx.project_secrets = ProjectSecrets(app.state.ctx.settings.data_dir, None)
    assert client.get(AT, params={"key": "ana/shop"}).json() == {"on": False, "secrets": []}
    got = client.post(AT, headers=headers, json={"key": "ana/shop", "name": "PAY_KEY", "value": VALUE})
    assert got.status_code == 409 and got.json()["detail"] == strings("en")["cp_err_secret_off"]


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_adds_one_changes_it_and_deletes_it(chromium, shop, tab, width):  # noqa: F811
    _browser, expect = chromium
    app, _client, _headers = shop
    keys = app.state.ctx.project_secrets
    page = tab(width, "/settings#projects")
    page.locator(".cp-all .cp-row", has_text="ana/shop").click()
    box = page.locator("dialog.cp[open]")
    add = box.get_by_role("button", name="Add a key")
    add.click()
    # By the keyboard, from the name to the end.
    expect(box.get_by_label("Name")).to_be_focused()
    page.keyboard.type("path")
    page.keyboard.press("Tab")
    page.keyboard.insert_text(VALUE)
    assert box.get_by_label("Value").get_attribute("type") == "password"
    page.keyboard.press("Enter")
    expect(box.get_by_role("alert")).to_have_text("PATH already means something to the programs of this computer. Choose another name.")
    box.get_by_label("Name").fill("pay_key")
    page.keyboard.press("Enter")
    row = box.locator(".cp-secret")
    expect(row).to_contain_text("PAY_KEY")
    expect(add).to_be_focused()
    assert keys.given("ana/shop").values == {"PAY_KEY": VALUE} and VALUE not in page.content()
    # Another value for the same one.
    row.get_by_role("button", name="Change PAY_KEY").click()
    expect(box.get_by_label("Value")).to_be_focused()
    expect(box.get_by_label("Value")).to_have_value("")
    page.keyboard.insert_text(OTHER)
    box.get_by_role("button", name="Save").click()
    expect(row).to_contain_text("Since")
    assert keys.given("ana/shop").values == {"PAY_KEY": OTHER}
    # It is asked before it goes, and "Cancel" is where he is.
    bin_ = row.get_by_role("button", name="Delete PAY_KEY")
    bin_.click()
    expect(box.get_by_role("alertdialog", name="Delete PAY_KEY")).to_contain_text("cannot give you its value back")
    page.keyboard.press("Enter")
    expect(bin_).to_be_focused()
    bin_.click()
    box.get_by_role("button", name="Delete", exact=True).click()
    expect(row).to_have_count(0)
    assert keys.listed("ana/shop") == []


@browser_only
def test_the_page_says_which_one_does_not_open(chromium, shop, tab):  # noqa: F811
    _browser, expect = chromium
    app, _client, _headers = shop
    app.state.ctx.project_secrets.put("ana/shop", "PAY_KEY", VALUE)
    app.state.ctx.project_secrets._sealer.open = lambda *_a: (_ for _ in ()).throw(SealError("other user"))
    page = tab(390, "/settings#projects")
    page.locator(".cp-all .cp-row", has_text="ana/shop").click()
    expect(page.locator("dialog.cp[open] .cp-secret")).to_contain_text("It does not open on this computer. Write it again.")
