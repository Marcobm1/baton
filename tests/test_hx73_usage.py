"""HX-73: Huo's own history of tokens, what it would cost by API, and the Usage part of /quotas."""

from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import time
from pathlib import Path

import pytest

from baton import __main__ as cli
from baton import own_settings, usage, usage_history, usage_page, usage_prices
from baton.usage_prices import PUBLIC, Rate, public
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401

DAY = 86400
NOW = time.time()


def iso(at: float) -> str:
    return dt.datetime.fromtimestamp(at, dt.UTC).isoformat().replace("+00:00", "Z")


def said(name: str, at: float = NOW, model: str = "claude-opus-5-6", **tokens) -> str:
    return json.dumps({"type": "assistant", "timestamp": iso(at), "requestId": "r" + name, "message": {
        "id": "m" + name, "model": model, "usage": {k + "_tokens": n for k, n in tokens.items()}}}) + "\n"


class Logs:
    """The folders of the agents, and one reading of them."""

    def __init__(self, root: Path):
        self.root, self.data = root, root / "data"

    def claude(self, name: str = "a") -> Path:
        path = self.root / "claude/projects/p" / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def codex(self, name: str, *events: dict, folder: str = "sessions") -> Path:
        path = self.root / "codex" / folder / f"rollout-{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        return path

    def read(self, now: float | None = None, keep: int | None = 365) -> dict:
        return usage.collect(self.root / "claude", self.root / "codex", self.root / "opencode.db", data_dir=self.data, keep_days=keep, now=now)

    def total(self, days: int = 7, now: float | None = None, **only) -> usage_history.Sum:
        return usage_history.view(self.data, days, now=now, **only)["total"]


@pytest.fixture
def logs(tmp_path):
    return Logs(tmp_path)


def test_a_log_read_again_adds_nothing_twice(logs, monkeypatch):
    first, whole = logs.claude(), said("1", input=10, output=5) + said("2", output=7)
    first.write_text(whole + said("3", output=1)[:-1], encoding="utf-8")                      # the last line is not finished
    logs.claude("anonymous").write_text(json.dumps({"timestamp": iso(NOW), "message": {"model": "x", "usage": {"output_tokens": 3}}}))
    assert logs.read() == {"new": 4, "failed": 0} and logs.total().total == 26
    read, real = [], usage.read_new
    monkeypatch.setattr(usage, "read_new", lambda path, *a: read.append(path) or real(path, *a))
    assert logs.read()["new"] == 0 and read == []                                            # nothing changed: nothing is opened
    first.write_text(whole + said("3", output=40) + said("4", output=2), encoding="utf-8")   # it grows, and so does its last answer
    assert logs.read()["new"] == 1 and len(read) == 1 and logs.total().output == 5 + 7 + 40 + 2 + 3
    first.write_text(said("4", output=2) + said("5", output=100), encoding="utf-8")          # another program made it shorter
    logs.claude("taken-up").write_text(whole + said("6", output=1000), encoding="utf-8")     # taken up again: the old answers are copied
    assert logs.read()["new"] == 2 and logs.total().output == 57 + 100 + 1000
    for path in logs.claude().parent.iterdir():
        path.unlink()
    assert logs.read()["new"] == 0 and logs.total().answers == 7                             # the logs are gone, the history is not
    first.write_text(whole, encoding="utf-8")
    assert logs.read()["new"] == 0 and logs.total().output == 1157


def test_only_what_is_new_is_read(logs, monkeypatch):
    path = logs.claude()
    path.write_text(said("1", output=1) * 1 + "x" * 200_000 + "\n", encoding="utf-8")
    logs.read()
    seen, pick = [], usage._pick
    monkeypatch.setattr(usage, "_pick", lambda chunk, *a: seen.append(len(chunk)) or pick(chunk, *a))
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(said("2", output=1))
    assert logs.read()["new"] == 1 and seen == [len(said("2", output=1))]
    monkeypatch.setattr(usage, "BLOCK", 50)                                                  # a line of several blocks
    path.write_text(said("3", output=1) + "y" * 500 + "\n" + said("4", output=1), encoding="utf-8")
    assert logs.read()["new"] == 2


def test_an_old_copy_is_not_new_and_what_he_does_not_keep_goes(logs):
    old, month = NOW - 100 * DAY, 30 * DAY
    logs.claude("old").write_text(said("old", old, output=10), encoding="utf-8")
    logs.claude("now").write_text(said("now", output=1), encoding="utf-8")
    assert logs.read()["new"] == 2 and logs.total(0).output == 11                            # the first time everything counts
    with sqlite3.connect(logs.data / "baton.sqlite3") as conn:
        assert conn.execute("SELECT COUNT(*) FROM usage_answers").fetchone()[0] == 1         # the old one is not kept one by one
    logs.claude("copy").write_text(said("old", old, output=10) + said("late", NOW - month, output=2), encoding="utf-8")
    assert logs.read()["new"] == 1 and logs.total(0).output == 13
    logs.read(keep=90)
    assert logs.total(0).output == 3
    logs.claude("older").write_text(said("x", NOW - 200 * DAY, output=5), encoding="utf-8")
    assert logs.read(keep=None)["new"] == 0


def codex_total(at: float, *numbers: int, last: tuple | None = None) -> dict:
    kinds = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens")
    info = {"total_token_usage": dict(zip(kinds, numbers, strict=True)), **({"last_token_usage": dict(zip(kinds, last, strict=True))} if last else {})}
    return {"type": "event_msg", "timestamp": iso(at), "payload": {"type": "token_count", "info": info}}


def test_codex_forks_archives_and_sessions_taken_up_again(logs):
    meta = {"type": "session_meta", "timestamp": iso(NOW - 900), "payload": {"id": "a", "model_provider": "openai"}}
    model = {"type": "turn_context", "payload": {"model": "gpt-6.2-sol"}}
    parent = [meta, model, codex_total(NOW - 800, 1000, 600, 100, 50), codex_total(NOW - 700, 3000, 2000, 100, 90)]
    path = logs.codex("a", *parent)
    logs.read()
    one = logs.total()
    assert (one.fresh, one.read, one.written, one.output) == (900, 2000, 100, 90)
    path.unlink()
    logs.codex("a", *parent, folder="archived_sessions")                                      # he archives it: another folder, the same
    fork = {"type": "session_meta", "timestamp": iso(NOW - 600), "payload": {"id": "b", "forked_from_id": "a", "model_provider": "openai"}}
    logs.codex("b", fork, meta, model, codex_total(NOW - 599.9, 1000, 600, 100, 50), codex_total(NOW - 599.8, 3000, 2000, 100, 90),
               codex_total(NOW - 590, 3500, 2400, 100, 95))
    assert logs.read()["new"] == 1 and logs.total().total == one.total + 505
    # Taken up again with the totals back at an earlier point: only the last request is new.
    logs.codex("c", meta, model, codex_total(NOW - 500, 9000, 0, 0, 10), codex_total(NOW - 400, 5000, 0, 0, 20, last=(700, 0, 0, 3)))
    logs.read()
    assert logs.total().total == one.total + 505 + 9010 + 703
    # Newer versions name each request, and their totals add nothing to that.
    record = {"type": "token_usage_record", "timestamp": iso(NOW - 300), "payload": {"response_id": "resp-1", "usage": {"input_tokens": 40, "output_tokens": 2}}}
    logs.codex("d", meta, model, record, codex_total(NOW - 299, 40, 0, 0, 2))
    assert logs.read()["new"] == 1 and logs.total(models=["gpt-6.2-sol"]).total == one.total + 505 + 9010 + 703 + 42


def test_opencode_only_gives_what_changed_and_a_fork_is_no_new_answer(logs):
    db = sqlite3.connect(logs.root / "opencode.db")
    db.execute("create table session_message (id text primary key, session_id text, type text, seq int, time_created int, time_updated int, data text)")

    def put(name: str, at: float, updated: float, output: int, provider: str = "opencode-go", model: str = "glm-5.3") -> None:
        db.execute("insert or replace into session_message values (?,'s','assistant',1,?,?,?)", (name, int(at * 1000), int(updated * 1000), json.dumps({
            "time": {"created": int(at * 1000)}, "model": {"id": model, "providerID": provider},
            "tokens": {"input": 100, "output": output, "reasoning": 1, "cache": {"read": 7, "write": 0}}})))
        db.commit()

    put("m1", NOW - 60, NOW - 60, 10)
    put("m2", NOW - 50, NOW - 50, 20, "ollama", "qwen3.8-27b")
    assert logs.read()["new"] == 2
    put("m1", NOW - 60, NOW - 5, 30)                                                         # it went on writing
    put("fork", NOW - 60, NOW - 4, 30)
    put("m3", NOW - 3, NOW - 3, 5)
    assert logs.read()["new"] == 1
    data = usage_history.view(logs.data)
    assert {k: v.output for k, v in data["models"]} == {("opencode", "opencode-go/glm-5.3"): 37, ("local", "ollama/qwen3.8-27b"): 21}
    db.execute("drop table session_message")
    db.commit()
    db.close()
    assert logs.read() == {"new": 0, "failed": 0} and logs.total().answers == 3


def test_a_log_that_cannot_be_read_waits(logs, monkeypatch):
    logs.claude().write_text(said("1", output=1), encoding="utf-8")

    def busy(*_):
        raise PermissionError("in use")
    with monkeypatch.context() as patch:
        patch.setattr(usage, "read_new", busy)
        assert logs.read() == {"new": 0, "failed": 1}
    assert usage_history.view(logs.data)["read_at"] is None and logs.read()["new"] == 1


def test_prices_have_a_page_and_a_day_and_are_never_guessed():
    for name, prices in PUBLIC.items():
        assert name == usage_prices.plain(name)
        for price in prices:
            assert price.source.startswith("https://") and dt.date.fromisoformat(price.checked) <= dt.date.today()
            assert all(n is None or n > 0 for n in price.rate) and (price.long is None) == (price.over == 0) and price.over in (0, *usage.SIZES)
            assert price.rate.read < price.rate.input < price.rate.output
    opus = public("claude-opus-5-6").rate
    assert public("claude-opus-5-6[1m]").rate == public("anthropic/Claude-Opus-5-6-20261201").rate == opus == Rate(4, 20, .2, 5, 8)
    assert public("gemini-4-neon-high") == public("gemini-4-neon") and public("opencode-go/glm-5.3")
    for unknown in ("claude-opus-9", "gpt-6.2", "opencode/big-pickle", "gpt-6.2-astra-mini", "", "?"):
        assert public(unknown) is None, unknown
    assert public("gemini-3.8-flash", "2026-12-31").rate.input == .75 and public("gemini-3.8-flash", "2027-01-01").rate.input == 1.5
    # A million of each: 4 + 0.2 + (half for five minutes, half for an hour) 6.5 + 20.
    assert sum(opus.parts(10**6, 10**6, 10**6, 500_000, 10**6)) == pytest.approx(30.7)
    assert opus.saved(10**6, 10**6, 500_000) == pytest.approx(8 - 6.7)


def test_the_cost_of_long_prompts_of_his_prices_and_of_what_has_none(logs):
    logs.claude().write_text(said("1", model="claude-haiku-5-5", input=100_000, output=0) + said("2", model="claude-haiku-5-5", input=100_001)
                             + said("3", model="secret-model", input=50) + said("4", input=0, cache_read_input=900, cache_creation_input=50, output=50),
                             encoding="utf-8")
    logs.read()
    data = usage_history.view(logs.data)
    models = {model: one for (_, model), one in data["models"]}
    assert models["claude-haiku-5-5"].cost == pytest.approx(.01 + .0500005)                  # the second costs five times more
    assert data["no_price"] == ["secret-model"] and data["total"].unpriced == 50 and models["secret-model"].cost == 0
    assert models["claude-opus-5-6"].hit == pytest.approx(900 / 950)
    usage_history.set_price(logs.data, "claude-haiku-5-5", Rate(0, 0))
    usage_history.set_price(logs.data, "secret-model", Rate(1_000, 0))
    data = usage_history.view(logs.data)
    assert {m: round(one.cost, 6) for (_, m), one in data["models"]}["secret-model"] == .05 and data["no_price"] == []
    usage_history.leave_out(logs.data, "claude-haiku-5-5", True)
    data = usage_history.view(logs.data)
    assert data["total"].total == 1050 and [m for (_, m), _ in data["out"]] == ["claude-haiku-5-5"]


def test_periods_and_filters(logs):
    noon = dt.datetime.combine(dt.date.today(), dt.time(12, 30)).timestamp()
    ages = {"h": 3600, "d": 30 * 3600, "w": 10 * DAY, "q": 80 * DAY, "y": 300 * DAY}
    logs.claude().write_text("".join(said(k, noon - age, output=1) for k, age in ages.items()), encoding="utf-8")
    logs.codex("a", {"type": "turn_context", "payload": {"model": "gpt-6.2-sol"}}, codex_total(noon - 60, 5, 0, 0, 5))
    logs.read(now=noon)
    seen = {days: usage_history.view(logs.data, days, now=noon) for days in (1, 7, 30, 90, 0)}
    assert {days: v["total"].total for days, v in seen.items()} == {1: 11, 7: 12, 30: 13, 90: 14, 0: 15}
    assert [(v["unit"], len(v["bars"])) for v in seen.values()][:4] == [("hour", 24), ("day", 7), ("day", 30), ("day", 90)]
    assert seen[0]["unit"] == "week" and 43 <= len(seen[0]["bars"]) <= 45 and all(start.weekday() == 0 for start, _ in seen[0]["bars"])
    assert sum(one.total for v in seen[0]["bars"] for one in v[1].values()) == 15
    assert usage_history.view(logs.data, 0, now=noon + 900 * DAY)["unit"] == "month"
    only = usage_history.view(logs.data, 7, agents=["codex"], now=noon)
    assert only["total"].total == 10 and set(only["choices"]) == {"claude-code", "codex"}
    assert logs.total(7, now=noon, models=["claude-opus-5-6"]).total == 2


def test_numbers_as_he_reads_them():
    assert [usage_page.money(n, "es") for n in (0, .001, 1.5, 1234.4)] == ["0\u00a0$", "<0,01\u00a0$", "1,50\u00a0$", "1.234\u00a0$"]
    assert [usage_page.money(n, "en") for n in (0, .001, 1.5, 1234.4)] == ["$0", "<$0.01", "$1.50", "$1,234"]
    assert [usage_page.percent(n, 1000, "en") for n in (0, 1, 999, 1000)] == ["0%", "<1%", "99%", "100%"]
    for peak in (3, 47, 13.69, 25.3e6, 1e9, .4):
        marks = usage_page.scale(peak, .01)
        assert marks[0] == 0 and marks[-1] >= peak * .999 and marks[-2] < peak and 3 <= len(marks) <= 6, (peak, marks)


@pytest.fixture
def spent(huo):  # noqa: F811
    app, client, headers = huo
    logs = Logs(Path(app.state.ctx.settings.data_dir).parent / "logs")
    logs.data = app.state.ctx.settings.data_dir
    logs.claude().write_text("".join(said(str(i), time.time() - i * 5 * 3600, input=1000, cache_read_input=9000, output=500) for i in range(60))
                             + said("odd", model="o<b>dd</b>", output=10) + said("odd2", model='od"d&', output=10), encoding="utf-8")
    logs.codex("a", {"type": "turn_context", "payload": {"model": "gpt-6.2-sol"}}, codex_total(time.time() - 60, 50_000, 40_000, 0, 5000))
    logs.read()
    app.state.ctx.usage_at = time.time()                                                     # the page does not look for others
    return app, client, headers["X-Baton-CSRF"]


def test_the_page_and_what_he_changes_on_it(spent):
    app, client, csrf = spent
    page = client.get("/quotas").text
    assert "o<b>dd</b>" not in page and "o&lt;b&gt;dd&lt;/b&gt;" in page
    assert page.count('class="us-col"') == 7 and client.get("/quotas?period=24h").text.count('class="us-col"') == 24
    assert client.get("/quotas?period=../x&by=1&agent=nobody").text.count('class="us-col"') == 7
    assert "An estimate: you pay a subscription" in page and "platform.claude.com" in page
    own = {"period": "30", "by": "cost", "agent": "claude-code", "about": "o<b>dd</b>", "csrf": csrf}
    price = {"input": "1,5", "output": "3", "read": "", "written": "0"}
    assert client.post("/quotas/price", data={**own, **price, "csrf": "no"}).status_code == 403
    assert client.post("/quotas/leave-out", data={**own, "out": "1", "csrf": ""}).status_code == 403
    for bad in ({"input": ""}, {"input": "-1"}, {"output": "nan"}, {"read": "1e9"}, {"written": "x"}):
        got = client.post("/quotas/price", data={**own, **price, **bad})
        assert got.status_code == 400 and "0 to 10000" in got.json()["detail"], bad
    assert client.post("/quotas/price", data={**own, **price, "about": "never used"}).status_code == 404
    assert client.post("/quotas/leave-out", data={**own, "about": "never used", "out": "1"}).status_code == 404
    saved = client.post("/quotas/price", data={**own, **price}, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers["location"] == "/quotas?period=30&by=cost&agent=claude-code#usage"
    folder = app.state.ctx.settings.data_dir
    view = usage_history.view(folder)
    assert view["own"] == {"o<b>dd</b>": Rate(1.5, 3, None, 0)} and view["no_price"] == ['od"d&']
    client.post("/quotas/leave-out", data={**own, "out": "1"})
    page = client.get("/quotas").text
    assert "Left out of the totals" in page and usage_history.view(folder)["all_out"] == ["o<b>dd</b>"]
    client.post("/quotas/leave-out", data=own)
    client.post("/quotas/price", data={**own, "public": "1"})
    view = usage_history.view(folder)
    assert not view["all_out"] and not view["own"]


def test_how_long_it_is_kept_is_his(spent):
    app, client, csrf = spent
    assert "Keep the history of tokens" in client.get("/settings").text and "for one year" in client.get("/quotas").text
    assert client.post("/machines/own", data={"key": "usage_keep", "value": "always", "csrf": csrf}).status_code == 200
    assert client.post("/machines/own", data={"key": "usage_keep", "value": "7", "csrf": csrf}).status_code == 400
    assert own_settings.get(app.state.ctx.settings.data_dir, "usage_keep") == "always" and "for good" in client.get("/quotas").text


def test_the_terminal_says_it_too(logs, monkeypatch, capsys):
    logs.claude().write_text(said("1", input=1_000_000) + said("2", model="odd", output=5), encoding="utf-8")
    for name, value in (("BATON_DATA_DIR", logs.data), ("CLAUDE_CONFIG_DIR", logs.root / "claude"), ("CODEX_HOME", logs.root / "codex"),
                        ("BATON_OPENCODE_DB", logs.root / "opencode.db")):
        monkeypatch.setenv(name, str(value))
    assert cli.main(["usage", "--json", "--days", "30"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["total"]["cost_usd"] == 4 and got["models_without_price"] == ["odd"] and got["unit"] == "day" and "estimate" in got["note"]
    assert got["periods"] == [{"start": dt.date.fromtimestamp(NOW).isoformat(), "agents": {"claude-code": got["total"]}}]
    assert cli.main(["usage"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"claude-opus-5-6 +claude-code +1M +\$4.00\n", out) and "no price" in out and "estimate" in out
    with pytest.raises(SystemExit):
        cli.main(["usage", "--days", "-1"])


# ---------------------------------------------------------------- in the browser

@pytest.fixture(params=[1280, 390])
def page(chromium, spent, request):  # noqa: F811
    browser, expect = chromium
    data, now, narrow = spent[0].state.ctx.settings.data_dir, time.time(), request.param < 600
    (data / "claude-usage.json").write_text(json.dumps({
        "seen_at": now, "source": "statusline", "rate_limits": {"five_hour": {"used_percentage": 30, "resets_at": now + 3600}}}))
    with chat_site(spent[0]) as base:
        context = browser.new_context(viewport={"width": request.param, "height": 860}, has_touch=narrow, is_mobile=narrow)
        tab, errors = context.new_page(), []
        tab.set_default_timeout(8000)
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.narrow = narrow
        tab.goto(base + "/quotas")
        yield tab, base, expect
        assert not errors
        context.close()


@browser_only
def test_he_looks_around_without_leaving_the_page(page):
    tab, base, expect = page
    tab.evaluate("window.same = 1")
    tab.get_by_role("link", name="30 days").click()
    expect(tab.locator(".us-col")).to_have_count(30)
    expect(tab).to_have_url(re.compile(r"/quotas\?period=30#usage$"))
    expect(tab.get_by_role("link", name="30 days")).to_be_focused()
    tab.keyboard.press("c")
    expect(tab.locator(".us-big")).to_contain_text("$")
    expect(tab.get_by_text("you pay a subscription").first).to_be_visible()
    tab.keyboard.press("Control+Shift+Digit1")
    expect(tab.locator(".us-col")).to_have_count(24)
    tab.keyboard.press("t")
    tab.keyboard.press("2")
    expect(tab.locator(".us-col")).to_have_count(7)
    # Only one agent, with the list still open and the focus where it was; then none of it.
    tab.locator(".us-pick summary").first.click()
    codex = tab.get_by_role("checkbox", name="Codex")
    codex.check()
    expect(tab.locator(".us-agents li")).to_have_count(1)
    expect(codex).to_be_focused()
    assert "agent=codex" in tab.url and tab.locator(".us-pick summary").first.inner_text() == "ChatGPT · Codex"
    tab.keyboard.press("Escape")
    expect(tab.locator(".us-pick[open]")).to_have_count(0)
    assert tab.evaluate("window.same") == 1 and tab.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    # A model out of the totals, and back.
    tab.goto(base + "/tasks")
    with tab.expect_navigation():
        tab.evaluate("location.href = '/quotas?period=30&model=gpt-6.2-sol'")
    tab.get_by_role("button", name="Leave gpt-6.2-sol out of the totals").click()
    expect(tab.get_by_text("Nothing in this period")).to_be_visible()
    tab.get_by_role("button", name="Count gpt-6.2-sol again").click()
    expect(tab.locator(".us-agents li")).to_have_count(1)
    assert "period=30" in tab.url and "model=gpt-6.2-sol" in tab.url
    tab.keyboard.press("Escape")                                                             # one step back, however much he looked
    expect(tab).to_have_url(base + "/tasks")


@browser_only
def test_the_chart_says_its_values(page):
    tab, base, expect = page
    tab.goto(base + "/quotas?period=7")
    plot, tip = tab.locator(".us-plot"), tab.locator(".us-tip")
    plot.scroll_into_view_if_needed()
    box = plot.bounding_box()
    at = (box["x"] + box["width"] * 6.5 / 7, box["y"] + 60)
    tab.touchscreen.tap(*at) if tab.narrow else tab.mouse.move(*at)
    expect(tip).to_contain_text(re.compile(r"Codex.*Claude Code.*Total", re.S))
    inside = tip.bounding_box()
    assert inside["x"] >= box["x"] - 1 and inside["x"] + inside["width"] <= box["x"] + box["width"] + 1
    tab.touchscreen.tap(20, 90) if tab.narrow else tab.mouse.move(5, 5)
    expect(tip).to_be_hidden()
    plot.focus()
    tab.keyboard.press("Home")
    first = tip.inner_text()
    tab.keyboard.press("ArrowRight")
    assert tip.inner_text() != first and tab.locator(".us-col.is-on").count() == 1
    tab.keyboard.press("Escape")
    expect(tip).to_be_hidden()
    assert tab.url.endswith("period=7")
    # HX-104: below, by model or by day; the device keeps which.
    table = tab.get_by_role("region", name="Tokens per day")
    expect(table).to_be_hidden()
    tab.get_by_role("button", name="Day", exact=True).click()
    expect(table.get_by_role("row")).to_have_count(1 + 7)
    expect(tab.locator(".us-models")).to_be_hidden()
    tab.reload()
    expect(table).to_be_visible()
    tab.get_by_role("button", name="Model", exact=True).click()
    expect(table).to_be_hidden()


@browser_only
def test_he_writes_a_price_and_takes_it_back(page):
    tab, base, expect = page
    tab.get_by_role("link", name="Set a price").click()
    tab.get_by_role("button", name="Change the price of o<b>dd</b>").click()
    dialog = tab.get_by_role("dialog", name="o<b>dd</b>")
    expect(dialog.get_by_label("New input")).to_be_focused()
    dialog.get_by_label("New input").fill("20000")
    dialog.get_by_label("Output").fill("2")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.get_by_role("alert")).to_contain_text("0 to 10000")
    dialog.get_by_label("New input").fill("1.5")
    dialog.get_by_role("button", name="Save").click()
    row = tab.locator(".us-rates tbody tr", has_text="o<b>dd</b>")
    expect(row).to_contain_text("Yours")
    expect(row).to_contain_text("1.5")
    row.get_by_role("button").click()
    tab.get_by_role("button", name="Remove my price").click()
    expect(row).to_contain_text("Not known")
    small = tab.evaluate("[...document.querySelectorAll('.us :is(button, a, summary)')].filter(e => e.checkVisibility() && !e.closest('.us-rates, .us-models th') && e.offsetHeight < 43).map(e => e.outerHTML.slice(0, 90))")
    assert not tab.narrow or not small, small


@browser_only
def test_limits_as_used_or_left_on_this_device(page):
    tab, base, expect = page
    row = tab.locator(".q-row").first
    expect(row).to_contain_text("70% left")
    tab.get_by_role("button", name="Used", exact=True).click()
    expect(row).to_contain_text("30% used")
    tab.reload()
    expect(row.get_by_role("img", name="30% used")).to_be_visible()
    expect(tab.get_by_role("button", name="Used", exact=True)).to_have_attribute("aria-pressed", "true")
    tab.goto(base + "/chat?agent=claude-code")
    expect(tab.locator("[data-quota-chip]")).to_contain_text("30 % used")
    box = tab.locator("[data-chat-root] [data-text]")
    for command, there in (("/usage-l", "#limits"), ("/usage", "#usage")):
        tab.goto(base + "/chat?agent=claude-code")
        box.press_sequentially(command)
        expect(tab.locator("#composer-menu [aria-selected=true]")).to_contain_text("/usage")
        box.press("Enter")
        expect(tab).to_have_url(base + "/quotas" + there)
