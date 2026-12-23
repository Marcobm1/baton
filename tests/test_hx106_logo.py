"""HX-106: one drawing of the logo, in every place that shows it."""

from __future__ import annotations

import re
import struct
from pathlib import Path

from fastapi.testclient import TestClient

from baton.config import Settings
from baton.web import create_app

ROOT = Path(__file__).resolve().parent.parent
STATIC, DESKTOP = ROOT / "baton" / "static", ROOT / "apps" / "desktop" / "assets"
ICON = (STATIC / "huo-icon.svg").read_text(encoding="utf-8")


def _size(png: bytes) -> tuple[int, int]:
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", png[16:24])


def test_the_android_app_has_the_same_flame():
    flame = re.search(r'id="mark"[^>]* d="([^"]+)"', ICON)[1]
    drawables = ROOT / "apps" / "android" / "app" / "src" / "main" / "res" / "drawable"
    for name in ("ic_front", "ic_mono", "ic_notice"):
        text = (drawables / f"{name}.xml").read_text(encoding="utf-8")
        assert re.findall(r'android:pathData="([^"]+)"', text) == [flame], name
        assert 'android:fillType="evenOdd"' in text, "its eyes are holes"


def test_each_picture_is_of_its_size():
    sizes = {"huo-icon-192": 192, "huo-icon-512": 512, "huo-mask-512": 512, "apple-touch-icon": 180, "huo-badge-96": 96}
    for name, size in sizes.items():
        assert _size((STATIC / f"{name}.png").read_bytes()) == (size, size), name
    data = (DESKTOP / "icon.ico").read_bytes()
    kind, count = struct.unpack("<HH", data[2:6])
    found = []
    for n in range(count):
        width, *_, length, at = struct.unpack("<BBBBHHII", data[6 + 16 * n:22 + 16 * n])
        assert _size(data[at:at + length]) == (width or 256,) * 2
        found.append(width or 256)
    assert kind == 1 and found == [16, 20, 24, 32, 40, 48, 64, 128, 256]


def test_the_phone_gets_one_without_corners(tmp_path):
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="en", self_update=False)))
    icons = client.get("/manifest.webmanifest").json()["icons"]
    assert [one["src"] for one in icons if one["purpose"] == "maskable"] == ["/static/huo-mask-512.png"]
    assert all(client.get(one["src"]).status_code == 200 for one in icons)
