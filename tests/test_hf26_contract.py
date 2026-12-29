"""HF-26. Test the signed-in pull request pilot without a GitHub account or network."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import re

import pytest
from starlette.testclient import TestClient

from baton import config, github
from hf22_server import rehearsal
from hf26_fixture import OfflineHub
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/pulls"
SUMMARY = {"kind", "number", "title", "author", "state", "labels", "checks", "conflict",
           "commentCount", "thread", "watching"}
DETAIL = SUMMARY | {"revision", "sha", "base", "branch", "body", "added", "removed", "comments",
                    "reviews", "jobs", "canMerge", "canReview", "canComment", "reason"}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The Atlas pilot tried to use a real GitHub account or transport")

    monkeypatch.setattr(config, "_gh_cli_token", forbidden)
    monkeypatch.setattr(github.Hub, "_client", forbidden)
    monkeypatch.setattr(github.Hub, "merge", forbidden)
    app, preview = rehearsal(tmp_path, pulls=True)
    ctx = app.state.ctx
    assert not ctx.settings.github_token and preview.activate(*bundle)
    # Entering TestClient starts the application's real background jobs.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, ctx)
        headers = {"X-Huo-Pilot": bundle[1], "X-Huo-Build": preview.baseline["server"],
                   "Origin": BASE, "X-Baton-CSRF": ctx.csrf_token}
        yield client, headers, preview


def read(site, path):
    client, headers, _ = site
    pins = {k: headers[k] for k in ("X-Huo-Pilot", "X-Huo-Build")}
    response = client.get(f"{API}/{path}", headers=pins)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    assert all(response.headers[k] == v for k, v in pins.items())
    return response.json()


def stamp(item):
    return {"revision": item["revision"], "sha": item["sha"]}


def act(site, item, action, *, status=200, **extra):
    client, headers, _ = site
    response = client.post(f"{API}/{item['number']}/do/{action}", headers=headers, json={**stamp(item), **extra})
    assert response.status_code == status, response.text
    if status == 200:
        updated = response.json()
        assert updated["revision"] != item["revision"] and updated == read(site, item["number"])
        assert "no-store" in response.headers["cache-control"]
        for pin in ("X-Huo-Pilot", "X-Huo-Build"):
            assert response.headers[pin] == headers[pin]
        return updated


def test_pulls_are_opt_in(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path, review=True)
    assert preview.activate(*bundle) and not hasattr(app.state, "hf26_advance")
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        assert "huo-pulls" not in client.get("/pilot/").text
        pin = {"X-Huo-Pilot": bundle[1]}
        assert client.get(API + "/list?kind=pr", headers=pin).status_code == 404
        assert client.post(API + "/46/do/merge", headers=pin).status_code == 405


def test_summary_and_detail_match_for_both_lists(site):
    for kind, numbers in (("pr", [46, 44, 45, 47, 48, 42, 43]), ("issue", [51, 52, 53])):
        rows = read(site, "list?kind=" + kind)
        assert [row["number"] for row in rows] == numbers
        for row in rows:
            item = read(site, row["number"])
            assert set(row) == SUMMARY and set(item) == DETAIL
            assert row == {k: item[k] for k in SUMMARY} and item["kind"] == kind
            assert re.fullmatch("[0-9a-f]{64}", item["revision"])
            assert item["commentCount"] == len(item["comments"])
            assert item["canComment"] == (item["state"] == "open")
            if kind == "pr":
                assert re.fullmatch("[0-9a-f]{40}", item["sha"])
                assert item["base"] and item["branch"] and item["jobs"]
                assert all(job["name"] and job["state"] == item["checks"] for job in item["jobs"])
            else:
                assert item["sha"] == item["base"] == item["branch"] == item["reason"] == ""
                assert item["added"] == item["removed"] == 0 and item["checks"] is None
                assert item["reviews"] == item["jobs"] == []
                assert not any(item[k] for k in ("canReview", "canMerge", "watching", "conflict"))
    green = read(site, 46)
    assert green["thread"] == "pilot-b" and green["canMerge"] and green["canReview"] and not green["watching"]
    assert green["comments"] and green["reviews"][0]["event"] == "approve"
    assert green["reviews"][0]["sha"] == green["sha"]
    assert read(site, 47)["conflict"] and not read(site, 48)["canReview"]
    assert all(read(site, n)["state"] == "merged" for n in (42, 43))


def test_merge_refuses_blocked_and_ended_items(site):
    for number, reason in ((44, "checks"), (45, "running"), (47, "conflicts"),
                           (48, "permission"), (42, "ended"), (51, "")):
        item = read(site, number)
        assert not item["canMerge"] and item["reason"] == reason
        act(site, item, "merge", status=403)
        if not item["canReview"]:
            act(site, item, "review", event="approve", text="", status=403)
        assert read(site, number) == item
    for number in (42, 53):
        act(site, read(site, number), "comment", text="Too late", status=403)


def test_review_changes_and_merge_only_the_displayed_head_once(site, monkeypatch):
    merged = []
    merge = OfflineHub.merge

    def record(self, repo, number, sha, method, **kwargs):
        merged.append((repo, number, sha))
        return merge(self, repo, number, sha, method, **kwargs)

    monkeypatch.setattr(OfflineHub, "merge", record)
    item = act(site, read(site, 46), "watch", watching=True)
    blocked = act(site, item, "review", event="changes", text="  Check the key.  ")
    assert blocked["reason"] == "changes" and not blocked["canMerge"]
    assert blocked["reviews"][-1]["text"] == "Check the key."
    comment = act(site, blocked, "review", event="comment", text="One more map")
    assert comment["reason"] == "changes"
    act(site, comment, "merge", status=403)
    ready = act(site, comment, "review", event="approve", text="")
    assert ready["canMerge"] and ready["reviews"][-1]["sha"] == item["sha"]
    act(site, item, "merge", status=409)
    act(site, ready, "merge", sha=read(site, 45)["sha"], status=409)
    assert not merged
    done = act(site, ready, "merge")
    assert done["state"] == "merged" and done["reason"] == "ended" and not done["watching"]
    assert not done["canMerge"] and not done["canReview"] and not done["canComment"]
    act(site, ready, "merge", status=409)
    assert merged == [("sample/atlas", 46, item["sha"])]


def test_advance_rejects_stale_sha_and_revision_independently(site):
    old = read(site, 46)
    site[0].app.state.hf26_advance(46)
    current = read(site, 46)
    assert current["sha"] != old["sha"] and current["revision"] != old["revision"]
    assert current["checks"] == "pending" and current["reason"] == "running"
    assert current["reviews"][0]["sha"] == old["sha"]
    act(site, old, "merge", status=409)
    act(site, current, "merge", sha=old["sha"], status=409)
    act(site, current, "merge", revision=old["revision"], status=409)
    act(site, current, "review", event="approve", text="", sha=old["sha"], status=409)
    act(site, current, "merge", status=403)
    assert read(site, 46) == current


def test_watches_are_exclusive_per_thread_and_link_changes_clear_them(site):
    first = read(site, 44)
    assert first["thread"] == "pilot-a" and first["watching"]
    other = act(site, read(site, 46), "watch", watching=True)
    act(site, read(site, 45), "watch", watching=True, status=422)
    assert read(site, 44) == first
    act(site, first, "watch", watching=False)
    second = act(site, read(site, 45), "watch", watching=True)
    assert second["watching"] and read(site, 46) == other
    assert not read(site, 44)["watching"]
    act(site, first, "watch", watching=True, status=409)
    changed = act(site, second, "link", thread="pilot-b")
    assert not changed["watching"] and read(site, 46) == other
    detached = act(site, other, "link", thread=None)
    assert detached["thread"] is None and not detached["watching"]
    for item in (detached, read(site, 42), read(site, 51)):
        act(site, item, "watch", watching=True, status=400)
    assert act(site, read(site, 52), "link", thread="pilot-a")["thread"] == "pilot-a"
    assert act(site, read(site, 53), "link", thread="pilot-b")["thread"] == "pilot-b"


def test_plain_comments_and_utf16_limit(site):
    issue = read(site, 51)
    assert "<b>focus</b>" in issue["comments"][0]["text"]
    text = "\U0001f5fa" * 1000
    act(site, issue, "comment", text=text + "x", status=400)
    updated = act(site, issue, "comment", text=" " + text + " ")
    assert updated["comments"][-1]["text"] == text
    assert updated["commentCount"] == issue["commentCount"] + 1
    assert read(site, "list?kind=issue")[0]["commentCount"] == updated["commentCount"]
    act(site, issue, "comment", text="Replay", status=409)
    pr = act(site, read(site, 44), "comment", text="  <b>sample</b>  ")
    assert pr["comments"][-1]["text"] == "<b>sample</b>" and pr["reason"] == "checks"


def test_two_tabs_cannot_repeat_a_write(site):
    client, headers, _ = site
    for action, extra in (("comment", {"text": "Just once"}), ("merge", {})):
        before = read(site, 46)
        body = {**stamp(before), **extra}
        url = f"{API}/46/do/{action}"
        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(client.post, url, headers=headers, json=body) for _ in range(2)]
            responses = [request.result() for request in requests]
        assert sorted(r.status_code for r in responses) == [200, 409]
        assert next(r.json() for r in responses if r.status_code == 200) == read(site, 46)
    final = read(site, 46)
    assert final["state"] == "merged" and sum(c["text"] == "Just once" for c in final["comments"]) == 1


def test_only_exact_actions_on_known_items(site):
    client, headers, _ = site
    item = read(site, 46)
    for path in ("list", "list?kind=pull", "list?kind=pr&kind=issue", "list?kind=pr&repo=other", "46?repo=other"):
        assert client.get(f"{API}/{path}", headers=headers).status_code == 422
    for number in ("99", "046", "1.0", "pilot-a"):
        assert client.get(f"{API}/{number}", headers=headers).status_code == 404
    assert client.post(API + "/99/do/merge", json=stamp(item), headers=headers).status_code == 404
    assert client.post("/api/pulls/46", json=stamp(item), headers=headers).status_code == 405
    url = API + "/46/do/merge"
    assert client.post(url + "?drop=true", json=stamp(item), headers=headers).status_code == 422
    assert client.post(url, data=stamp(item), headers=headers).status_code == 415
    json_headers = {**headers, "Content-Type": "application/json"}
    for raw in ('{"sha":"",' + json.dumps(stamp(item))[1:], "[]", "{", b"\xff"):
        assert client.post(url, content=raw, headers=json_headers).status_code == 400
    assert client.post(url, content=" " * 65537, headers=json_headers).status_code == 413
    for field in ("sha", "revision"):
        assert client.post(url, json={field: item[field]}, headers=headers).status_code == 400
    for bad in ({"sha": ""}, {"action": "merge"}, {"method": "merge"}, {"repo": "sample/atlas"},
                {"revision": []}, {"sha": "A" * 40}, {"revision": "b" * 63}):
        assert client.post(url, json={**stamp(item), **bad}, headers=headers).status_code == 400
    for action, extra in (("close", {}), ("drop", {}), ("watch", {"watching": 1}),
                          ("link", {"thread": "pilot-archive"}), ("link", {"thread": []}),
                          ("comment", {"text": "   "}), ("comment", {"text": "\0"}), ("comment", {"text": {}}),
                          ("review", {"text": "", "event": "changes"}), ("review", {"text": "ok", "event": []}),
                          ("review", {"text": "ok", "event": "approve", "notes": []})):
        act(site, item, action, status=400, **extra)
    assert read(site, 46) == item


def test_signed_in_origin_csrf_and_both_pins(site):
    client, headers, preview = site
    assert f'<meta name="huo-pulls" content="{headers["X-Baton-CSRF"]}">' in client.get("/pilot/").text
    item = read(site, 46)
    url = API + "/46/do/merge"
    for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
        without = {k: v for k, v in headers.items() if k != key}
        for bad in (without, {**headers, key: "invalid"}, [*headers.items(), (key, headers[key])]):
            assert client.post(url, headers=bad, json=stamp(item)).status_code == status
            if key.startswith("X-Huo"):
                assert client.get(API + "/46", headers=bad).status_code == status
    for extra in ({"Origin": BASE + ":8080"}, {"Sec-Fetch-Site": "cross-site"}):
        bad = {**headers, **extra}
        assert client.get(API + "/list?kind=pr", headers=bad).status_code == 403
        assert client.post(url, headers=bad, json=stamp(item)).status_code == 403
    assert read(site, 46) == item
    assert client.post("/logout", data={"csrf": headers["X-Baton-CSRF"]}).status_code == 303
    assert client.get(API + "/46", headers=headers).status_code == 303
    assert client.post(url, headers=headers, json=stamp(item)).status_code == 401
    login(client, client.app.state.ctx)
    preview.rollback()
    assert client.post(url, headers=headers, json=stamp(item)).status_code == 409
