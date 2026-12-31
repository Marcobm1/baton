"""Verify the pinned pilot package in a private directory with no concurrent writers.

Obtain the manifest digest separately from the trusted build. Never accept a
digest from the package itself. Only the six verified web files leave the loader.
"""

import hashlib
import json
import os
import re
import stat
from pathlib import Path

CLIENT_REVISION = "c17cc782f9da36793b6705ce23a91119a8540c20"
CONTRACT = "huo-pilot-v1"  # Exact match. No earlier or later contract is supported.
_WEB = (
    "index.html",
    "assets/appearance.js",
    "assets/client.css",
    "assets/client.js",
    "assets/diagram.html",
    "assets/huo.svg",
)
_DIST = (*_WEB, "NOTICES.txt")
_PAYLOAD = (*_DIST, "source-manifest.json", "package-lock.json")
_MAX_FILE = 8 * 1024 * 1024


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _check_path(path: Path, *, directory: bool) -> int:
    info = path.lstat()
    # Windows junctions and other reparse points can redirect a whole subtree.
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Reparse point: {path.name}")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"Expected a directory: {path.name}")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= _MAX_FILE:
        raise ValueError(f"Invalid file or size: {path.name}")
    return info.st_size


def _directory(root: Path) -> None:
    path = root.absolute()
    for part in (*reversed(path.parents), path):
        _check_path(part, directory=True)


def _read(path: Path) -> bytes:
    size = _check_path(path, directory=False)
    with path.open("rb") as stream:
        data = stream.read(size + 1)
    if len(data) != size:
        raise ValueError(f"File size changed: {path.name}")
    return data


def _entries(path: Path, expected: set[str], *, optional: str | None = None) -> None:
    # Stop on the first extra entry, even in a very large directory.
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name == optional:
                continue
            if entry.name not in expected:
                raise ValueError("Unexpected pilot file")
            expected.remove(entry.name)
    if expected:
        raise ValueError("Missing pilot files")


def _layout(root: Path, names: tuple[str, ...], *, optional: str | None = None) -> None:
    """Only fixed paths are opened. Even case or separator aliases fail."""
    _directory(root)
    _check_path(root / "assets", directory=True)
    expected = {name.partition("/")[0] for name in names} | {"manifest.json"}
    _entries(root, expected, optional=optional)
    _entries(root / "assets", {name.removeprefix("assets/") for name in names if name.startswith("assets/")})


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key in pilot metadata")
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError("Invalid number in pilot metadata")


def _check_inventory(files: dict[str, bytes]) -> None:
    """Check the source report, lockfile and notices against the same snapshot."""
    try:
        report = json.loads(files["source-manifest.json"], object_pairs_hook=_unique_keys,
                            parse_constant=_invalid_constant)
        lock = json.loads(files["package-lock.json"], object_pairs_hook=_unique_keys,
                          parse_constant=_invalid_constant)
        source = report["source"]
        packages = report["packages"]
        locked = lock["packages"]
        if (source["repository"] != "pingdotgg/t3code"
                or source["revision"] != "d43d9ad183ea79ce10ec74cb86e14270cdf854f7"
                or not isinstance(source["sha256"], dict) or not source["sha256"]
                or not all(path and _is_digest(digest) for path, digest in source["sha256"].items())
                or report["sha256"] != {name: _sha(files[name]) for name in _DIST}):
            raise ValueError("Unexpected upstream source or build hashes")
        if (type(lock["lockfileVersion"]) is not int or lock["lockfileVersion"] != 3
                or not isinstance(locked, dict) or not isinstance(packages, list) or not packages
                or not all(isinstance(name, str) and name for name in packages)
                or len(set(packages)) != len(packages)):
            raise ValueError("Missing or unlocked client dependencies")
        # bundle.mjs prefixes each package notice with its installed version.
        notices = set(files["NOTICES.txt"].decode().splitlines())
        for name in packages:
            version = locked["node_modules/" + name]["version"]
            if not isinstance(version, str) or not version or f"{name} {version}" not in notices:
                raise ValueError("Package notice and lockfile disagree")
    except (KeyError, TypeError, RecursionError) as exc:
        raise ValueError("Malformed client manifest or lockfile") from exc


def _manifest(files: dict[str, bytes]) -> bytes:
    metadata = {
        "contract": CONTRACT,
        "repository": "Marcobm1/huo-client",
        "revision": CLIENT_REVISION,
        "build": {"directory": "huo", "commands": ["npm ci", "npm run build"]},
        "licenses": "NOTICES.txt",
        "source": "source-manifest.json",
        "lockfile": "package-lock.json",
        "sha256": {name: _sha(data) for name, data in files.items()},
    }
    return (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode()


def load_bundle(directory: Path, digest: str) -> dict[str, bytes]:
    """Return a verified snapshot or raise ValueError or OSError on failure."""
    if not _is_digest(digest):
        raise ValueError("Invalid package digest")
    _layout(directory, _PAYLOAD)
    manifest = _read(directory / "manifest.json")
    if _sha(manifest) != digest:
        raise ValueError("Untrusted package manifest")
    files = {name: _read(directory / name) for name in _PAYLOAD}
    # Reconstruct the one accepted format instead of interpreting any paths
    # from JSON. This also enforces exact contract, revision and lockfile hash.
    if _manifest(files) != manifest:
        raise ValueError("Incompatible or damaged pilot package")
    _check_inventory(files)
    return {name: files[name] for name in _WEB}
