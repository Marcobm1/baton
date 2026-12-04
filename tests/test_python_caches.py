"""Python caches a worker's run creates are discarded before the write-scope check (HU-05 pilot)."""

import os

import pytest

from baton import attempt_workspace


def _staged(tmp_path, files):
    source = tmp_path / "source"
    for rel, data in files.items():
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / rel).write_bytes(data)
    return attempt_workspace.stage(source, tmp_path / "staging", lambda rel: True)


def test_new_bytecode_and_pytest_cache_are_discarded(tmp_path):
    staged = _staged(tmp_path, {"pilot/text.py": b"x = 1\n"})
    (staged.root / "pilot/text.py").write_bytes(b"x = 2\n")
    (staged.root / "pilot/__pycache__").mkdir()
    (staged.root / "pilot/__pycache__/text.cpython-311.pyc").write_bytes(b"\x00")
    (staged.root / ".pytest_cache/v/cache").mkdir(parents=True)
    (staged.root / ".pytest_cache/v/cache/nodeids").write_bytes(b"[]")
    (staged.root / ".pytest_cache/README.md").write_bytes(b"cache")

    assert attempt_workspace.discard_python_caches(staged) == 3
    change = attempt_workspace.changes(staged)
    assert change.created == [] and change.modified == ["pilot/text.py"]


@pytest.mark.parametrize("extra", ["notes.txt", "data/secret.pyc"])
def test_a_pycache_with_anything_but_bytecode_is_kept_and_reported(tmp_path, extra):
    staged = _staged(tmp_path, {"pilot/text.py": b"x = 1\n"})
    cache = staged.root / "pilot/__pycache__"
    (cache / extra).parent.mkdir(parents=True, exist_ok=True)
    (cache / "text.cpython-311.pyc").write_bytes(b"\x00")
    (cache / extra).write_bytes(b"hidden")

    assert attempt_workspace.discard_python_caches(staged) == 0
    assert f"pilot/__pycache__/{extra}" in attempt_workspace.changes(staged).created


def test_a_staged_cache_file_is_never_removed(tmp_path):
    staged = _staged(tmp_path, {"pilot/__pycache__/text.cpython-311.pyc": b"granted"})
    (staged.root / "pilot/__pycache__/other.cpython-311.pyc").write_bytes(b"\x00")

    assert attempt_workspace.discard_python_caches(staged) == 0
    assert (staged.root / "pilot/__pycache__/text.cpython-311.pyc").read_bytes() == b"granted"


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="needs symlinks")
def test_a_cache_with_a_link_is_kept(tmp_path):
    staged = _staged(tmp_path, {"a.py": b"1\n"})
    cache = staged.root / ".pytest_cache"
    cache.mkdir()
    try:
        os.symlink(tmp_path / "source" / "a.py", cache / "link")
    except OSError:
        pytest.skip("symlinks not allowed here")

    assert attempt_workspace.discard_python_caches(staged) == 0
    assert (cache / "link").is_symlink()
