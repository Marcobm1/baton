"""HF-22 web package for the disposable rehearsal only.

After checking the fork commit, running npm ci and npm run build in huo/:
    python tests/hf22_package.py huo/dist bundle --revision <full-sha> --lockfile huo/package-lock.json

Keep stdout (the SHA-256 of bundle/manifest.json) in a trusted channel separate
from the package. It pins this build's bytes, which can differ across platforms.
CI attests the checkout and build. A digest supplied by the bundle itself would
let a replacement bundle attest itself.

The six web files retain their paths. NOTICES.txt includes the upstream, Huo,
font and dependency licences. source-manifest.json is the unchanged client
manifest with the source hashes, package inventory and build graphs. These two
files and package-lock.json travel with the build but stay outside the web map.
Use a private staging directory with no concurrent writers during pack/load.
"""

import argparse
import hashlib
import json
import stat
from pathlib import Path

CLIENT_REVISION = "3fcfbea66c6321dc5c7739e922d46f20ae02d970"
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


def _check_path(path: Path, *, directory: bool) -> None:
    info = path.lstat()
    # Windows junctions and other reparse points can redirect a whole subtree.
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Reparse point: {path.name}")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"Expected a directory: {path.name}")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= _MAX_FILE:
        raise ValueError(f"Invalid file or size: {path.name}")


def _directory(root: Path, *, create: bool = False) -> None:
    path = root.absolute()
    for part in (*reversed(path.parents), path):
        try:
            _check_path(part, directory=True)
        except FileNotFoundError:
            if not create:
                raise
            part.mkdir()


def _read(path: Path) -> bytes:
    _check_path(path, directory=False)
    return path.read_bytes()


def _layout(root: Path, *, build: bool) -> None:
    """Only fixed paths are opened. Even case or separator aliases fail."""
    _directory(root)
    _check_path(root / "assets", directory=True)
    names = {p.name for p in root.iterdir()}
    if build:
        names.discard("Huo.html")  # Optional standalone sample, never opened.
    expected = {"index.html", "assets", "NOTICES.txt", "manifest.json"}
    if not build:
        expected.update(("source-manifest.json", "package-lock.json"))
    assets = {"assets/" + p.name for p in (root / "assets").iterdir()}
    if names != expected or assets != set(_WEB[1:]):
        raise ValueError("Unexpected or missing pilot files")


def _check_build(files: dict[str, bytes]) -> None:
    """Verify the client's inventory before trusting the output of the build."""
    try:
        report = json.loads(files["source-manifest.json"])
        lock = json.loads(files["package-lock.json"])
        source = report["source"]
        packages = report["packages"]
        locked = lock["packages"]
        if (source["repository"] != "pingdotgg/t3code"
                or source["revision"] != "d43d9ad183ea79ce10ec74cb86e14270cdf854f7"
                or not isinstance(source["sha256"], dict) or not source["sha256"]
                or report["sha256"] != {name: _sha(files[name]) for name in _DIST}):
            raise ValueError("Unexpected upstream source or build hashes")
        if (lock["lockfileVersion"] != 3 or not isinstance(locked, dict)
                or not isinstance(packages, list) or not packages):
            raise ValueError("Missing or unlocked client dependencies")
        # bundle.mjs prefixes each package notice with its installed version.
        notices = set(files["NOTICES.txt"].decode().splitlines())
        for name in packages:
            version = locked["node_modules/" + name]["version"]
            if not version or f"{name} {version}" not in notices:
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


def pack(dist: Path, destination: Path, *, revision: str, lockfile: Path) -> str:
    """Write a fresh package, publishing the manifest last. Return its digest."""
    if revision != CLIENT_REVISION:
        raise ValueError("Unreviewed client revision")
    _layout(dist, build=True)
    _directory(lockfile.parent)
    files = {name: _read(dist / name) for name in _DIST}
    files["source-manifest.json"] = _read(dist / "manifest.json")
    files["package-lock.json"] = _read(lockfile)
    _check_build(files)
    manifest = _manifest(files)
    _directory(destination, create=True)
    if any(destination.iterdir()):
        raise ValueError("Package destination must be empty")
    (destination / "assets").mkdir()
    files["manifest.json"] = manifest
    for name, data in files.items():
        with (destination / name).open("xb") as out:
            out.write(data)
    return _sha(manifest)


def load_bundle(directory: Path, digest: str) -> dict[str, bytes]:
    """Activate only the verified bytes. No subsequent file reads are needed."""
    _layout(directory, build=False)
    manifest = _read(directory / "manifest.json")
    if _sha(manifest) != digest:
        raise ValueError("Untrusted package manifest")
    files = {name: _read(directory / name) for name in _PAYLOAD}
    # Reconstruct the one accepted format instead of interpreting any paths
    # from JSON. This also enforces exact contract, revision and lockfile hash.
    if _manifest(files) != manifest:
        raise ValueError("Incompatible or damaged pilot package")
    return {name: files[name] for name in _WEB}


def main() -> None:
    parser = argparse.ArgumentParser(description="Pack the reviewed HF-22 web build")
    parser.add_argument("dist", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--lockfile", required=True, type=Path)
    args = parser.parse_args()
    print(pack(args.dist, args.destination, revision=args.revision, lockfile=args.lockfile))


if __name__ == "__main__":
    main()
