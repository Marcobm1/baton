"""Draws every size of Huo's icon from baton/static/huo-icon.svg. Run by hand when that one changes, and commit what it writes:

    python scripts/make_logo.py      (with the Chromium of the browser tests: docs/testing.md)

- huo-icon-192.png, huo-icon-512.png   the installed page, and its notices
- huo-mask-512.png                     the same with no corners, for the shape each phone cuts
- apple-touch-icon.png                 the same for iOS, which cuts its own corners and paints black what is see-through
- huo-badge-96.png                     only the flame, in white: the status bar of Android
- apps/desktop/assets/icon.png, .ico   the Windows app, each size drawn on its own and not reduced from a larger one

The Android app has the path itself in its drawables (tests/test_hx106_logo.py sees that it is the same).
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATIC, DESKTOP = ROOT / "baton" / "static", ROOT / "apps" / "desktop" / "assets"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def ico(pictures: dict[int, bytes]) -> bytes:
    """An .ico with a PNG for each size: a header, sixteen bytes for each one, and the pictures."""
    at, heads = 6 + 16 * len(pictures), b""
    for size, png in pictures.items():
        heads += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), at)
        at += len(png)
    return struct.pack("<HHH", 0, 1, len(pictures)) + heads + b"".join(pictures.values())


def main() -> None:
    icon = (STATIC / "huo-icon.svg").read_text(encoding="utf-8")
    whole = re.sub(r'(id="ground"[^>]* d=")[^"]*', r"\1M0 0H1024V1024H0Z", icon)
    ground, flame = re.search(r'<path id="ground"[^>]*/>', icon)[0], re.search(r'<path id="mark"[^>]*/>', icon)[0]
    # A phone may cut anything outside the middle 80 %: there the flame is a bit smaller.
    mask = whole.replace(flame, f'<g transform="translate(512 512) scale(.92) translate(-512 -512)">{flame}</g>')
    badge = icon.replace(ground, "").replace(flame, re.sub('fill="#[0-9a-f]+"', 'fill="#fff"', flame)).replace("0 0 1024 1024", "152 152 720 720")
    with sync_playwright() as p:
        browser = p.chromium.launch()

        def draw(svg: str, size: int) -> bytes:
            page = browser.new_page(viewport={"width": size, "height": size})
            page.set_content(f"<style>body {{ margin: 0 }} svg {{ display: block; width: {size}px; height: {size}px }}</style>{svg}")
            png = page.screenshot(omit_background=True)
            page.close()
            return png

        for name, svg, size in (("huo-icon-192", icon, 192), ("huo-icon-512", icon, 512), ("huo-mask-512", mask, 512), ("apple-touch-icon", whole, 180), ("huo-badge-96", badge, 96)):
            (STATIC / f"{name}.png").write_bytes(draw(svg, size))
        each = {size: draw(icon, size) for size in SIZES}
        (DESKTOP / "icon.png").write_bytes(each[256])
        (DESKTOP / "icon.ico").write_bytes(ico(each))
        browser.close()


if __name__ == "__main__":
    main()
