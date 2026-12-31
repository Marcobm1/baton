"""Audit what the pinned pilot covers without starting any production handler."""

import asyncio
import csv
from functools import lru_cache
from pathlib import Path
import re

from fastapi import Request, Response
import pytest
from starlette.routing import Match

from baton.routes import ROUTERS
from hf22_server import rehearsal
from test_hf22_package import build, bundle  # noqa: F401


ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "docs" / "huo-fork"
RESULTS = ("working", "partial", "missing", "deliberately excluded", "superseded")


def register(name):
    with (AUDIT / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream, strict=True))


@lru_cache(maxsize=128)
def names_in_file(path):
    return set(re.findall(r"^(?:async )?def (test_\w+)\(", path.read_text(encoding="utf-8"), re.M))


def check_reference(reference, *, test=False, fork=None):
    path, _, name = reference.partition("::")
    assert "\\" not in path and ".." not in path.split("/") and ":" not in path
    if path.startswith("huo/"):
        assert not name and (not test or path.startswith("huo/tests/") and path.endswith(".test.mjs"))
        if fork:
            assert (fork / path.removeprefix("huo/")).is_file(), reference
    elif test:
        assert path.startswith("tests/") and name in names_in_file(ROOT / path), reference
    else:
        assert path.startswith(("baton/", "apps/")) and not name and (ROOT / path).is_file(), reference


def features(letter):
    file = next((ROOT / "docs/t3code-parity").glob(f"{letter}-*.md"))
    original = [line.split("|")[1].strip() for line in file.read_text(encoding="utf-8").splitlines()
                if line.startswith("|") and not line.startswith(("| Feature", "|-"))]
    header, *rows = register(f"hf41-{letter}.csv")
    assert header == ["id", "feature", "result", "source", "test", "reason"]
    assert [row[:2] for row in rows] == [[letter + str(i), title] for i, title in enumerate(original, 1)]
    return rows


@pytest.mark.parametrize("letter", "abcde")
def test_original_features_keep_their_own_result_and_evidence(letter):
    rows = features(letter)
    for key, title, result, source, test, reason in rows:
        assert result in RESULTS and title and reason.strip(), key
        check_reference(source)
        check_reference(test, test=True)
    check_totals(f"(hf41-{letter}.csv) | ", rows)


def check_totals(prefix, rows):
    counts = [str(sum(row[2] == result for row in rows)) for result in RESULTS]
    summary = (AUDIT / "parity.md").read_text(encoding="utf-8")
    assert prefix + " | ".join(counts + [str(len(rows))]) + " |" in summary


def test_feature_totals_include_every_source_row():
    check_totals("| Total | ", [row for letter in "abcde" for row in features(letter)])


def test_page_inventory_matches_upstream_register_and_current_templates():
    coverage = (AUDIT / "coverage.md").read_text(encoding="utf-8").split("## All web route files")[1]
    declared = [(name, line.split("|")[1].strip())
                for line in coverage.split("## Huo server inventory")[0].splitlines()
                if line.startswith("| HF-")
                for name in re.findall(r"`([^`]+\.(?:html|tsx))`", line)]
    header, *rows = register("hf41-web.csv")
    assert header == ["file", "owner", "destination", "result", "reason"]
    assert sorted((row[0], row[1]) for row in rows) == sorted(declared)
    assert sorted(row[0] for row in rows if row[0].endswith(".html")) == sorted(
        p.name for p in (ROOT / "baton/templates").glob("*.html")
    )
    for file, owner, destination, result, reason in rows:
        assert re.fullmatch("HF-[0-9]{2}", owner) and result in RESULTS and reason.strip(), file
        assert destination.startswith("#") or destination in {"classic", "outside", "/login", "/pair"}, file


def test_registered_handlers_and_first_match():
    routes = [route for router in ROUTERS for route in router.routes]
    actual = [(method, route.path, route.endpoint.__module__.replace(".", "/") + ".py", route.endpoint.__name__)
              for route in routes for method in route.methods]
    rows = register("routes.csv")[1:]
    assert sorted(actual) == sorted(tuple(row[1:5]) for row in rows)
    # A declared URL could be hidden by an earlier, more general route.
    for method, pattern, _, _ in actual:
        scope = route_scope(method, pattern)
        first = next(route for route in routes if route.matches(scope)[0] == Match.FULL)
        assert first.path == pattern, (method, pattern, first.path)


def route_scope(method, pattern):
    return {"type": "http", "method": method, "path": re.sub(r"\{[^}]+\}", "123", pattern),
            "headers": [(b"host", b"127.0.0.1")], "query_string": b"", "scheme": "http"}


@pytest.mark.parametrize("shell", ["web", "desktop", "mobile"])
def test_original_endpoints_keep_one_owner(tmp_path, bundle, shell):  # noqa: F811
    app, preview = rehearsal(tmp_path, desktop=shell == "desktop", mobile=shell == "mobile")
    assert preview.activate(*bundle)
    # Stop at the next middleware. Reaching it does not imply authentication or
    # a successful operation. In particular never dispatch any production POST.
    isolate = next(m.kwargs["dispatch"] for m in app.user_middleware if "dispatch" in m.kwargs
                   and m.kwargs["dispatch"].__name__ == "isolate")

    async def reached_server(request):
        return Response(status_code=204)

    async def verify():
        for _, method, pattern, _, _, _, boundary in register("routes.csv")[1:]:
            scope = route_scope(method, pattern)
            response = await isolate(Request(scope), reached_server)
            denied = 404 if method == "GET" else 405
            expected = {
                "entry": 204, "history": 204, "classic": denied, "external": denied,
                "shell": 204 if shell != "web" else denied,
                "mobile": 204 if shell == "mobile" else denied,
                "landing": 303 if shell == "mobile" else denied,
            }
            assert response.status_code == expected[boundary], (method, pattern, boundary)
            if response.status_code == 204 and method != "GET":
                assert (method, pattern) in {("POST", "/login"), ("POST", "/logout"), ("POST", "/pair")}

    asyncio.run(verify())
