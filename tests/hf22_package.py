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
from pathlib import Path

from baton.pilot_package import (
    CLIENT_REVISION,
    CONTRACT,
    _DIST,
    _check_inventory,
    _check_path,
    _directory,
    _layout,
    _manifest,
    _read,
    _sha,
    load_bundle,
)

__all__ = ["CLIENT_REVISION", "CONTRACT", "load_bundle", "main", "pack"]


def _prepare_destination(destination: Path) -> None:
    path = destination.absolute()
    for part in (*reversed(path.parents), path):
        try:
            _check_path(part, directory=True)
        except FileNotFoundError:
            part.mkdir()
    if any(destination.iterdir()):
        raise ValueError("Package destination must be empty")
    (destination / "assets").mkdir()


def pack(dist: Path, destination: Path, *, revision: str, lockfile: Path) -> str:
    """Write a fresh package, publishing the manifest last. Return its digest."""
    if revision != CLIENT_REVISION:
        raise ValueError("Unreviewed client revision")
    _layout(dist, _DIST, optional="Huo.html")  # Standalone sample, never opened.
    _directory(lockfile.parent)
    files = {name: _read(dist / name) for name in _DIST}
    files["source-manifest.json"] = _read(dist / "manifest.json")
    files["package-lock.json"] = _read(lockfile)
    _check_inventory(files)
    manifest = _manifest(files)
    _prepare_destination(destination)
    files["manifest.json"] = manifest
    for name, data in files.items():
        with (destination / name).open("xb") as out:
            out.write(data)
    return _sha(manifest)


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
