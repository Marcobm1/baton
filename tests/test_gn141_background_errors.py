"""GN-141: caught background failures are visible without exposing their tracebacks."""

import logging
import time

from fastapi.testclient import TestClient

from baton.background import Steps
from baton.config import Settings
from baton.web import create_app


def test_error_report_counts_failures_and_keeps_five_clean_one_line_summaries():
    steps = Steps(logging.getLogger("baton.test"), secrets=["s3cr3t-token"])

    for number in range(6):
        def fail(number=number):
            raise RuntimeError(f"line {number} used s3cr3t-token\nprivate continuation")

        assert steps.run(f"step {number}", fail) is False

    report = steps.error_report()
    assert report["count"] == 6
    assert len(report["recent"]) == 5
    assert [error["where"] for error in report["recent"]] == [
        "step 5", "step 4", "step 3", "step 2", "step 1",
    ]
    latest = report["recent"][0]
    assert latest["message"] == "RuntimeError: line 5 used *** private continuation"
    assert "\n" not in latest["message"]
    assert "s3cr3t-token" not in repr(report)
    assert "Traceback (most recent call last)" not in repr(report)


def test_a_caught_minute_tick_error_raises_the_counter_on_machines(tmp_path, monkeypatch):
    secret = "github-secret-123"
    app = create_app(Settings(data_dir=tmp_path / "data", github_token=secret, self_update=False))
    ctx = app.state.ctx
    before = ctx.background_steps.error_report()["count"]

    def broken_usage(*_args, **_kwargs):
        raise RuntimeError(f"usage read failed for {secret}\nprivate continuation")

    monkeypatch.setattr("baton.routes.deps.usage.collect", broken_usage)
    app.state.quota_tick()

    report = ctx.background_steps.error_report()
    assert report["count"] == before + 1
    latest = report["recent"][0]
    assert latest["where"] == "token usage"
    assert latest["message"] == "RuntimeError: usage read failed for *** private continuation"

    response = TestClient(app).get("/machines")
    assert response.status_code == 200
    assert f'data-background-error-count="{before + 1}"' in response.text
    assert "token usage" in response.text
    assert "RuntimeError: usage read failed for *** private continuation" in response.text
    assert time.strftime("%Y-%m-%d %H:%M", time.localtime(latest["at"])) in response.text
    assert secret not in response.text
    assert "Traceback (most recent call last)" not in response.text
