"""GN-127: the plan view lists each capability once, one per line, in order.

`task_capabilities` adds a read for every declared input, so a file the lead lists
both as a capability and as an input used to show twice.
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from test_orchestration import REPO, confirm, create, make_app, plan_json


def plan_with_inputs() -> str:
    plan = json.loads(plan_json(scope="pilot/text.py"))
    res = {"kind": "repository", "key": REPO}
    task = plan["tasks"][0]
    task["inputs"] = [
        {"resource": res, "path": "pilot/text.py"},        # same as the capability
        {"resource": res, "path": "tests/test_text.py"},   # only an input
    ]
    return json.dumps(plan)


def test_each_capability_appears_once_in_order_in_json_and_html(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch, answer=plan_with_inputs())
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)

    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    review = next(t for t in snap["plan"]["tasks"] if t["id"] == "review")
    # The capability comes first, then the input that was not already listed; the
    # input repeating the capability adds nothing. The output's write comes last.
    assert review["capabilities"][:2] == ["read_artifact pilot/text.py", "read_artifact tests/test_text.py"]
    assert len(review["capabilities"]) == len(set(review["capabilities"]))

    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "read_artifact pilot/text.pyread_artifact" not in html
    review_block = html.split('data-orch-node="review"')[1].split("</article>")[0]
    assert review_block.count("read_artifact pilot/text.py") == 1
