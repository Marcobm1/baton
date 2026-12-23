"""A GitHub that is not there (HX-66, HX-67): it keeps pull requests and issues in memory and answers what
`baton/pulls.py` asks and does. No test, and no demo, talks to the real one."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import unquote

import httpx

from baton.github import API

ME, A, B = "marco", "a" * 40, "b" * 40
PATCH = "@@ -1,4 +1,5 @@ def enter():\n def enter(user):\n-    token = make(user)\n+    token = make(user, days=30)\n+    log(user)\n     return token\n "
WHO = {"__typename": "User", "login": ME}


def said(who: str = "ana", body: str = "Looks right.", at: str = "2026-12-21T10:00:00Z", **more: Any) -> dict[str, Any]:
    return {"id": f"IC_{who}_{at[8:10]}{at[11:13]}{at[14:16]}", "author": {"__typename": "Bot" if who.endswith("bot") else "User", "login": who}, "body": body, "createdAt": at,
            "lastEditedAt": None, "url": "https://github.com/u/demo/pull/7#c", "viewerDidAuthor": who == ME, "authorAssociation": "OWNER" if who == ME else "NONE",
            "isMinimized": False} | more


def run(name: str, ended: str | None = "SUCCESS", **more: Any) -> dict[str, Any]:
    return {"__typename": "CheckRun", "name": name, "status": "COMPLETED" if ended else "IN_PROGRESS", "conclusion": ended, "detailsUrl": f"https://github.com/u/demo/actions/runs/1/job/{len(name)}",
            "startedAt": "2026-12-21T10:00:00Z", "completedAt": "2026-12-21T10:02:05Z" if ended else None, "isRequired": False,
            "checkSuite": {"workflowRun": {"workflow": {"name": "CI"}}}} | more


def thread(path: str = "app/session.py", line: int = 3, *comments: dict[str, Any], **more: Any) -> dict[str, Any]:
    comments = comments or (said("ana", "Should this be logged?", diffHunk=PATCH[:120], pullRequestReview={"id": "PRR_1"}),)
    return {"id": f"PRRT_{line}", "isResolved": False, "isOutdated": False, "path": path, "line": line, "originalLine": line, "startLine": None, "originalStartLine": None,
            "diffSide": "RIGHT", "subjectType": "LINE", "viewerCanReply": True, "viewerCanResolve": True, "viewerCanUnresolve": True,
            "comments": {"totalCount": len(comments), "nodes": list(comments)}} | more


def pull(number: int = 7, title: str = "Keep the session for a month", **more: Any) -> dict[str, Any]:
    checks = more.pop("runs", [run("tests"), run("lint")])
    states = {c.get("conclusion") for c in checks}
    talk = more.pop("talk", [])
    out = {
        "__typename": "PullRequest", "id": f"PR_{number}", "number": number, "title": title, "url": f"https://github.com/u/demo/pull/{number}", "body": "It lasts **30 days**.",
        "state": "OPEN", "isDraft": False, "createdAt": "2026-12-20T09:00:00Z", "updatedAt": "2026-12-21T10:00:00Z", "mergedAt": None, "closedAt": None, "additions": 2, "deletions": 1,
        "changedFiles": 1, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": None, "baseRefName": "main", "headRefName": "feature/session", "headRefOid": A,
        "isCrossRepository": False, "author": WHO, "mergedBy": None, "headRef": {"id": "REF"}, "headRepository": {"nameWithOwner": more.get("repo", "u/demo")}, "viewerDidAuthor": True,
        "viewerCanUpdate": True, "viewerCanClose": True, "viewerCanReopen": True, "viewerCanUpdateBranch": True, "viewerCanDeleteHeadRef": True, "labels": {"nodes": []}, "assignees": {"nodes": []},
        "reviewRequests": {"nodes": []}, "latestReviews": {"nodes": []}, "comments": {"totalCount": len(talk), "nodes": talk}, "reviews": {"totalCount": 0, "nodes": []},
        "reviewThreads": {"totalCount": 0, "nodes": []},
        "commits": {"totalCount": 1, "nodes": [{"commit": {"oid": A, "messageHeadline": title, "committedDate": "2026-12-20T09:00:00Z", "url": f"https://github.com/u/demo/commit/{A}",
                                                          "author": {"name": "Marco", "user": {"login": ME}}, "statusCheckRollup": {"state": "SUCCESS"}}}]},
        "statusCheckRollup": {"state": "FAILURE" if "FAILURE" in states else "PENDING" if None in states else "SUCCESS", "contexts": {"totalCount": len(checks), "nodes": checks}} if checks else None}
    return out | more


def issue(number: int = 3, title: str = "The clock is an hour late", **more: Any) -> dict[str, Any]:
    talk = more.pop("talk", [])
    return {"__typename": "Issue", "id": f"I_{number}", "number": number, "title": title, "url": f"https://github.com/u/demo/issues/{number}", "body": "Since Sunday.", "ended": "OPEN",
            "stateReason": None, "createdAt": "2026-12-19T09:00:00Z", "updatedAt": "2026-12-20T10:00:00Z", "closedAt": None, "author": WHO, "viewerDidAuthor": True, "viewerCanUpdate": True,
            "viewerCanClose": True, "viewerCanReopen": True, "labels": {"nodes": []}, "assignees": {"nodes": []}, "comments": {"totalCount": len(talk), "nodes": talk},
            "closedByPullRequestsReferences": {"nodes": []}} | more


class FakeGitHub:
    def __init__(self, *items: dict[str, Any], **repo: Any):
        self.items = {(i.pop("repo", "u/demo"), i["number"]): i for i in items}
        self.repo = {"isPrivate": False, "isArchived": False, "viewerPermission": "ADMIN", "defaultBranchRef": {"name": "main"}, "mergeCommitAllowed": True, "squashMergeAllowed": True,
                     "rebaseMergeAllowed": False, "viewerDefaultMergeMethod": "SQUASH", "deleteBranchOnMerge": False} | repo
        self.main: list[dict[str, Any]] = []        # the checks of the last commit of the main branch
        self.last = B                               # and which one it is
        self.files = [{"filename": "app/session.py", "status": "modified", "additions": 2, "deletions": 1, "patch": PATCH}, {"filename": "logo.png", "status": "added", "additions": 0, "deletions": 0}]
        self.runs = [{"id": 1, "status": "completed", "conclusion": "failure"}]
        self.says = "Two lines.\n\nCo-Authored-By: Claude <noreply@anthropic.com>"      # the message of a merge, as GitHub would write it
        self.user = httpx.Response(200, json={"login": ME}, headers={"x-oauth-scopes": "repo, workflow, gist"})
        self.asked: list[str] = []                  # the questions, one word each
        self.done: list[tuple[str, str, Any]] = []  # the changes: method, path, body
        self.refuse: dict[str, httpx.Response] = {}  # a word of the path or of the query -> what it answers
        self.tick = 0

    def use(self, monkeypatch: Any) -> "FakeGitHub":
        """Every way Huo has of asking GitHub goes here."""
        from baton import github
        transport = httpx.MockTransport(self.handler)
        client, sync = httpx.AsyncClient, httpx.Client
        base = sync(transport=transport)
        monkeypatch.setattr(github.Hub, "_client", lambda hub: client(base_url=API, transport=transport))
        monkeypatch.setattr(github.httpx, "Client", lambda **how: sync(**how | {"transport": transport}))
        for verb in ("get", "post", "put", "patch", "delete"):
            monkeypatch.setattr(github.httpx, verb, getattr(base, verb))
        return self

    def at(self, repo: str, number: int | str) -> dict[str, Any]:
        return self.items[(repo, int(number))]

    def touch(self, item: dict[str, Any], **more: Any) -> None:
        self.tick += 1
        item.update(more, updatedAt=f"2026-12-22T10:{self.tick:02}:00Z")

    # ---------------------------------------------------------------- answers
    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        path = unquote(request.url.path)
        for word, answer in self.refuse.items():
            if word in path or path == "/graphql" and word in body["query"] + json.dumps(body["variables"]):
                return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)
        if path == "/graphql":
            return httpx.Response(200, json=self.graphql(body["query"], body["variables"]))
        return self.rest(request.method, path, body)

    def graphql(self, query: str, v: dict[str, Any]) -> dict[str, Any]:
        if "search(" in query:
            self.asked.append("list")
            found = [i | {"repository": {"nameWithOwner": repo, "isPrivate": self.repo["isPrivate"]}} for (repo, _), i in self.items.items() if self.matches(repo, i, v["q"])]
            found.sort(key=lambda i: i["updatedAt"], reverse=True)
            start = int(v.get("after") or 0)
            page = found[start:start + v["n"]]
            return {"data": {"viewer": {"login": ME}, "search": {"issueCount": len(found), "nodes": page,
                                                                 "pageInfo": {"hasNextPage": start + v["n"] < len(found), "endCursor": str(start + v["n"])}}}}
        if "repositories(" in query:
            self.asked.append("repos")
            return {"data": {"viewer": {"login": ME, "repositories": {"nodes": [{"nameWithOwner": r, "hasIssuesEnabled": True} for r in dict.fromkeys(repo for repo, _ in self.items)]}}}}
        if "defaultBranchRef { name target" in query:
            self.asked.append("main")
            target = {"oid": self.last, "url": f"https://github.com/u/demo/commit/{self.last}", "statusCheckRollup": {"contexts": {"nodes": self.main}} if self.main else None}
            return {"data": {"repository": {"nameWithOwner": f"{v['owner']}/{v['name']}", "defaultBranchRef": self.repo["defaultBranchRef"] | {"target": target}}}}
        if "headRefName: $head" in query:
            self.asked.append("branch")
            found = [i for (repo, _), i in self.items.items() if repo == f"{v['owner']}/{v['name']}" and i["__typename"] == "PullRequest" and i["headRefName"] == v["head"]]
            return {"data": {"repository": {"pullRequests": {"nodes": [{"number": i["number"], "state": i["state"], "isCrossRepository": bool(i.get("isCrossRepository"))} for i in found]}}}}
        if "viewerMergeBodyText" in query:
            self.asked.append("message")
            return {"data": {"repository": {"pullRequest": {"viewerMergeBodyText": self.says}}}}
        if "issueOrPullRequest" in query:
            self.asked.append("one")
            repo = f"{v['owner']}/{v['name']}"
            found = self.items.get((repo, v["number"]))
            if found is None:
                return {"data": {"viewer": {"login": ME}, "repository": None}, "errors": [{"type": "NOT_FOUND", "message": "Could not resolve"}]}
            return {"data": {"viewer": {"login": ME}, "repository": self.repo | {"nameWithOwner": repo, "issueOrPullRequest": found}}}
        name = re.search(r"\{ (\w+)\(", query)[1]
        self.done.append(("graphql", name, v))
        for item in self.items.values():
            if item["id"] == v["id"]:
                self.touch(item, isDraft=name == "convertPullRequestToDraft")
            for th in (item.get("reviewThreads") or {}).get("nodes") or []:
                if th["id"] == v["id"] and "body" in v:
                    th["comments"]["nodes"].append(said(ME, v["body"], "2026-12-22T11:00:00Z", pullRequestReview=None))
                    self.touch(item)
                elif th["id"] == v["id"]:
                    self.touch(item)
                    th["isResolved"] = name == "resolveReviewThread"
        return {"data": {name: {"ok": True}}}

    def matches(self, repo: str, item: dict[str, Any], q: str) -> bool:
        return all(self.fits(repo, item, word, q) for word in q.split())

    @staticmethod
    def fits(repo: str, item: dict[str, Any], word: str, q: str) -> bool:
        key, sign, value = word.partition(":")
        state, kind = item.get("state") or item.get("ended"), item["__typename"]
        if not sign:
            return word.lower() in item["title"].lower()
        if key == "is":
            return {"pr": kind == "PullRequest", "issue": kind == "Issue", "open": state == "OPEN", "closed": state != "OPEN", "merged": state == "MERGED", "unmerged": state != "MERGED"}[value]
        if key == "repo":
            return f"repo:{repo}" in q
        return {"author": item["viewerDidAuthor"], "draft": bool(item.get("isDraft")), "status": (item.get("statusCheckRollup") or {}).get("state") == "FAILURE",
                "base": item.get("baseRefName") == value, "review": str(item.get("reviewDecision")).lower() == value, "review-requested": bool((item.get("reviewRequests") or {}).get("nodes")),
                "assignee": bool(item["assignees"]["nodes"])}.get(key, True)

    def rest(self, method: str, path: str, body: Any) -> httpx.Response:
        if method != "GET":
            self.done.append((method, path, body))
        if path == "/user":
            return self.user
        m = re.match(r"/repos/([^/]+/[^/]+)/(.*)", path)
        if not m:
            return httpx.Response(404, json={"message": "Not Found"})
        repo, rest = m.groups()
        if n := re.fullmatch(r"(pulls|issues)/(\d+)(?:/(\w[\w-]*))?", rest):
            item, what = self.items.get((repo, int(n[2]))), n[3]
            if item is None:
                return httpx.Response(404, json={"message": "Not Found"})
            if method == "GET" and what is None:
                return httpx.Response(200, json={"state": item["state"].lower(), "head": {"sha": item["headRefOid"], "ref": item["headRefName"], "repo": {"full_name": repo}}, "base": {"sha": B}, "title": item["title"],
                                                 "mergeable": True, "mergeable_state": "clean"})
            if what is None:
                state = body.get("state")
                more = {k: body[k] for k in ("title", "body") if k in body}
                if state:
                    more |= ({"ended": state.upper(), "stateReason": str(body.get("state_reason") or "").upper()} if item["__typename"] == "Issue" else {"state": state.upper(), "closedAt": "2026-12-22T10:00:00Z"})
                self.touch(item, **more)
                return httpx.Response(200, json={})
            if what == "merge":
                if body["sha"] != item["headRefOid"]:
                    return httpx.Response(409, json={"message": "Head branch was modified"})
                self.touch(item, state="MERGED", mergedAt="2026-12-22T10:00:00Z", mergedBy={"login": ME})
                return httpx.Response(200, json={"sha": B})
            if what == "comments" and n[1] == "issues":
                item["comments"]["nodes"].append(said(ME, body["body"], f"2026-12-22T10:{self.tick:02}:30Z"))
            self.touch(item)
            return httpx.Response(200 if what in ("reviews", "update-branch") else 201, json={})
        if rest == "issues":
            number = max(n for r, n in self.items if r == repo) + 1
            self.items[(repo, number)] = issue(number, body["title"], body=body["body"], updatedAt="2026-12-22T12:00:00Z")
            return httpx.Response(201, json={"number": number, "html_url": f"https://github.com/{repo}/issues/{number}"})
        if rest.startswith("compare/"):
            return httpx.Response(200, json={"files": self.files})
        if rest.startswith("git/ref/heads/"):
            return httpx.Response(200, json={"object": {"sha": next((i["headRefOid"] for (r, _), i in self.items.items() if r == repo and i.get("headRefName") == rest[14:]), B)}})
        if method == "DELETE" and rest.startswith("git/refs/heads/"):
            for (r, _), i in self.items.items():
                if r == repo and i.get("headRefName") == rest[15:]:
                    self.touch(i, headRef=None)
            return httpx.Response(204)
        if rest == "actions/runs":
            return httpx.Response(200, json={"workflow_runs": self.runs})
        if re.fullmatch(r"actions/runs/\d+/approve", rest):
            for item in self.items.values():
                self.touch(item, waiting={"nodes": []})
            return httpx.Response(201, json={})
        if rest == "actions/runs/1/jobs":
            return httpx.Response(200, json={"jobs": [{"id": 5, "name": "tests", "conclusion": "failure"}]})
        if rest == "actions/jobs/5/logs":
            return httpx.Response(200, text="setup\nE   AssertionError: assert 29 == 30\nFAILED tests/test_session.py::test_month\n")
        if rest.endswith("rerun-failed-jobs"):
            return httpx.Response(201, json={})
        return httpx.Response(404, json={"message": "Not Found"})
