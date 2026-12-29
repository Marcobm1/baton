"""HF-22 package tests use a tiny synthetic client and no build tools."""

import hashlib
import json
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from hf22_package import CLIENT_REVISION, CONTRACT, load_bundle, main, pack

WEB = {
    "index.html": (b'<head><script src="./assets/appearance.js"></script><link href="./assets/client.css">'
                   b'<link href="./assets/huo.svg"><script src="./assets/client.js"></script></head>'
                   b'<body><div id="root"></div></body>'),
    "assets/client.js": b"start()",
    "assets/client.css": b"body {}",
    "assets/appearance.js": b"theme()",
    "assets/diagram.html": b"<script>draw()</script>",
    "assets/huo.svg": b"<svg/>",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, obj):
    data = json.dumps(obj, indent=2, sort_keys=True).encode() + b"\n"
    path.write_bytes(data)
    return sha(data)


@pytest.fixture
def build(tmp_path):
    dist = tmp_path / "dist"
    lock = tmp_path / "package-lock.json"
    (dist / "assets").mkdir(parents=True)
    files = {**WEB, "NOTICES.txt": b"example 1.0.0\nSample MIT licence\r\n"}
    for name, data in files.items():
        (dist / name).write_bytes(data)
    (dist / "Huo.html").write_bytes(b"portable sample")
    write_json(dist / "manifest.json", {
        "source": {
            "repository": "pingdotgg/t3code",
            "revision": "d43d9ad183ea79ce10ec74cb86e14270cdf854f7",
            "sha256": {"example.ts": sha(b"sample")},
        },
        "sha256": {name: sha(data) for name, data in files.items()},
        "packages": ["example"],
    })
    write_json(lock, {"lockfileVersion": 3, "packages": {"node_modules/example": {"version": "1.0.0"}}})
    return dist, tmp_path / "bundle", lock


@pytest.fixture
def bundle(build):
    dist, root, lock = build
    return root, pack(dist, root, revision=CLIENT_REVISION, lockfile=lock)


def test_cli_pins_exact_build_and_exposes_only_web_bytes(build, monkeypatch, capsys):
    dist, root, lock = build
    monkeypatch.setattr(sys, "argv", [
        "hf22_package.py", str(dist), str(root),
        "--revision", CLIENT_REVISION, "--lockfile", str(lock),
    ])
    main()
    raw = (root / "manifest.json").read_bytes()
    digest = capsys.readouterr().out.strip()
    assert digest == sha(raw)
    manifest = json.loads(raw)
    assert manifest["revision"] == CLIENT_REVISION
    assert manifest["contract"] == CONTRACT
    assert manifest["build"]["commands"] == ["npm ci", "npm run build"]
    assert not (root / "Huo.html").exists()
    for key, path in (("licenses", dist / "NOTICES.txt"),
                      ("source", dist / "manifest.json"), ("lockfile", lock)):
        assert (root / manifest[key]).read_bytes() == path.read_bytes()
        assert manifest["sha256"][manifest[key]] == sha(path.read_bytes())
    snapshot = load_bundle(root, digest)
    (root / "assets/client.js").write_bytes(b"changed after activation")
    assert snapshot == WEB
    with pytest.raises(ValueError):
        load_bundle(root, digest)


def test_external_digest_cannot_be_replaced_by_a_consistent_rebuild(build, bundle):
    dist, _, lock = build
    root, digest = bundle
    (dist / "Huo.html").unlink()
    index = WEB["index.html"] + b"\r\n"
    (dist / "index.html").write_bytes(index)
    report = json.loads((dist / "manifest.json").read_bytes())
    report["sha256"]["index.html"] = sha(index)
    write_json(dist / "manifest.json", report)
    other = root.with_name("another")
    new_digest = pack(dist, other, revision=CLIENT_REVISION, lockfile=lock)
    assert load_bundle(other, new_digest)["index.html"] == index
    with pytest.raises(ValueError, match="Untrusted"):
        load_bundle(other, digest)


@pytest.mark.parametrize("name", [*WEB, "NOTICES.txt", "source-manifest.json", "package-lock.json", "manifest.json"])
@pytest.mark.parametrize("action", ["remove", "modify"])
def test_all_package_files_are_required_and_checked(bundle, name, action):
    root, digest = bundle
    path = root / name
    if action == "remove":
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises((OSError, ValueError)):
        load_bundle(root, digest)


@pytest.mark.parametrize("field,value", [
    ("contract", "huo-pilot-v2"), ("revision", "0" * 40), ("source", "../source.json"),
    ("licenses", "C:\\outside"), ("lockfile", "/outside"),
])
def test_even_a_pinned_manifest_must_be_compatible(bundle, field, value):
    root, _ = bundle
    path = root / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest[field] = value
    with pytest.raises(ValueError, match="Incompatible"):
        load_bundle(root, write_json(path, manifest))


@pytest.mark.parametrize("bad_path", ["../outside", "assets\\client.js", "/abs", "assets/CLIENT.js", "a:stream"])
def test_only_exact_web_paths_are_accepted(build, bundle, bad_path):
    dist, _, lock = build
    root, _ = bundle
    for directory in (root, dist):
        path = directory / "manifest.json"
        report = json.loads(path.read_bytes())
        report["sha256"][bad_path] = sha(b"outside")
        digest = write_json(path, report)
        with pytest.raises(ValueError):
            if directory == root:
                load_bundle(root, digest)
            else:
                pack(dist, root.with_name("other"), revision=CLIENT_REVISION, lockfile=lock)


@pytest.mark.parametrize("fault", ["revision", "notice", "extra", "missing", "manifest", "lock", "version"])
def test_invalid_build_never_publishes_a_manifest(build, fault):
    dist, root, lock = build
    revision = CLIENT_REVISION
    if fault == "revision":
        revision = "f" * 40
    elif fault == "notice":
        (dist / "NOTICES.txt").write_bytes(b"replaced")
    elif fault == "extra":
        (dist / "assets/debug.js").write_bytes(b"extra")
    elif fault == "missing":
        (dist / "assets/diagram.html").unlink()
    elif fault == "manifest":
        write_json(dist / "manifest.json", [])
    elif fault == "lock":
        write_json(lock, {"lockfileVersion": 3, "packages": {}})
    elif fault == "version":
        write_json(lock, {"lockfileVersion": 3, "packages": {"node_modules/example": {"version": "2.0.0"}}})
    with pytest.raises((OSError, ValueError)):
        pack(dist, root, revision=revision, lockfile=lock)
    assert not (root / "manifest.json").exists()


def test_never_overwrite_an_existing_bundle_or_allow_extra_files(build, bundle):
    dist, root, lock = build
    _, digest = bundle
    with pytest.raises(ValueError):
        pack(dist, root, revision=CLIENT_REVISION, lockfile=lock)
    assert load_bundle(root, digest) == WEB
    (root / "Huo.html").write_bytes(b"untracked")
    with pytest.raises(ValueError):
        load_bundle(root, digest)


def test_hard_link_to_identical_bytes_is_rejected(bundle):
    root, digest = bundle
    (root.parent / "alias").hardlink_to(root / "assets/client.js")
    with pytest.raises(ValueError):
        load_bundle(root, digest)


@pytest.mark.parametrize("relative", [".", "assets", "assets/client.js", "manifest.json"])
def test_no_redirects_even_to_identical_files(bundle, relative, monkeypatch):
    root, digest = bundle
    target = root / relative
    original = Path.lstat

    # Creating Windows symlinks may require elevated privileges.
    def junction(path):
        if path == target:
            return SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return original(path)

    monkeypatch.setattr(Path, "lstat", junction)
    with pytest.raises(ValueError, match="Reparse point"):
        load_bundle(root, digest)
