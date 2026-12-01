"""Time Baton's pages, JSON API and static assets in-process (GN-49).

Usage:  python scripts/bench_pages.py [--runs N]

Builds the app with a throwaway data folder (no network, no ~/.baton, no
background loops: the lifespan is not started) and reports, per URL, the
median and worst server time over N runs, plus the bytes sent with and
without gzip. Run it before and after a change to compare.
"""

from __future__ import annotations

import argparse
import re
import statistics
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from baton import task_models
from baton.config import Settings
from baton.web import create_app

PAGES = ["/", "/tasks", "/tasks/new", "/quotas", "/models", "/ranking", "/chat",
         "/townhall", "/machines", "/notes", "/tools", "/login"]
API = ["/api/projects", "/api/quotas", "/api/models", "/api/machines", "/api/alerts",
       "/api/chat-threads", "/api/agents/sessions", "/api/chat-notes", "/api/townhall",
       "/healthz"]


def wire_size(client: TestClient, url: str) -> int:
    """Bytes on the wire with gzip (large files stream without content-length)."""
    with client.stream("GET", url, headers={"accept-encoding": "gzip"}) as resp:
        return sum(len(chunk) for chunk in resp.iter_raw())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=15)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(data_dir=Path(tmp) / "data", self_update=False,
                            local_paths=str(root), codex_home=Path(tmp) / "codex",
                            claude_home=Path(tmp) / "claude",
                            opencode_db=Path(tmp) / "opencode.db")
        client = TestClient(create_app(settings))
        start = time.perf_counter()
        client.get("/townhall")
        print(f"first /townhall after start (model lists not read yet): "
              f"{(time.perf_counter() - start) * 1000:.0f} ms\n")
        print(f"{'URL':28} {'status':>6} {'median ms':>10} {'max ms':>8} {'bytes':>9} {'gzip':>8}")
        for url in PAGES + API:
            times = []
            for _ in range(args.runs):
                start = time.perf_counter()
                resp = client.get(url, headers={"accept-encoding": "identity"})
                times.append((time.perf_counter() - start) * 1000)
            wire = wire_size(client, url)
            print(f"{url:28} {resp.status_code:>6} {statistics.median(times):>10.1f} "
                  f"{max(times):>8.1f} {len(resp.content):>9} {wire:>8}")
        # Two real-life cases the medians above hide.
        print("\nreal-life cases (median of 4)")
        poll = []
        for _ in range(4):   # /machines polls every 5 s: the 2 s GPU cache has expired
            time.sleep(2.1)
            start = time.perf_counter()
            client.get("/api/machines")
            poll.append((time.perf_counter() - start) * 1000)
        print(f"{'/api/machines, 5 s poll':40} {statistics.median(poll):>8.1f} ms")
        for url in ("/townhall", "/tasks/new"):
            after = []
            for _ in range(4):   # the 10-minute model lists have just expired
                for agent, (_expires, models) in list(task_models._cache.items()):
                    task_models._cache[agent] = (0, models)
                start = time.perf_counter()
                client.get(url)
                after.append((time.perf_counter() - start) * 1000)
                time.sleep(3)   # let a background refresh, if any, finish
            print(f"{url + ', model lists expired':40} {statistics.median(after):>8.1f} ms")
        # Static assets each page loads: what the browser downloads on a cold cache.
        page_assets: dict[str, int] = {}
        for url in PAGES:
            html = client.get(url).text
            for src in re.findall(r'(?:src|href)="(/static/[^"]+)"', html):
                page_assets.setdefault(src.split("?")[0], 0)
        print(f"\n{'static asset':34} {'bytes':>9} {'gzip':>8}")
        total = total_gz = 0
        for path in sorted(page_assets):
            raw = len(client.get(path, headers={"accept-encoding": "identity"}).content)
            wire = wire_size(client, path)
            total, total_gz = total + raw, total_gz + wire
            print(f"{path:34} {raw:>9} {wire:>8}")
        print(f"{'total':34} {total:>9} {total_gz:>8}")


if __name__ == "__main__":
    main()
