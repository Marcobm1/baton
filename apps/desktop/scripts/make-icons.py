"""Draws the app's icons from Huo's own (baton/static/huo-icon-512.png). Run by hand when that
one changes, and commit what it writes:

    python apps/desktop/scripts/make-icons.py      (needs Pillow; made with 13.0.0)

- icon.ico     16 to 256: the program, the installer, the taskbar and the tray
- icon.png     256: the shell's own pages
- numbers.png  1 to 9 and "9+" in a row, 32 pixels each: the count on the taskbar
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

APP = Path(__file__).resolve().parent.parent
HUO = APP.parent.parent / "baton" / "static" / "huo-icon-512.png"
OUT = APP / "assets"
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
GROUND, INK = "#A9502F", "#FFFFFF"      # Paper's accent, 5.6:1 with white
BIG = 8                                  # drawn this many times larger, then reduced


def main() -> None:
    OUT.mkdir(exist_ok=True)
    huo = Image.open(HUO).convert("RGBA")
    each = [huo.resize((n, n), Image.Resampling.LANCZOS) for n in SIZES]
    each[-1].save(OUT / "icon.ico", sizes=[(n, n) for n in SIZES], append_images=each[:-1])
    each[-1].save(OUT / "icon.png", optimize=True)

    side = 32 * BIG
    row = Image.new("RGBA", (side * 10, side))
    draw = ImageDraw.Draw(row)
    for i in range(10):
        text = str(i + 1) if i < 9 else "9+"
        font = ImageFont.truetype("segoeuib.ttf", (24 if i < 9 else 19) * BIG)
        x = i * side
        draw.ellipse((x + BIG, BIG, x + side - BIG, side - BIG), fill=GROUND)
        draw.text((x + side / 2, side / 2), text, font=font, fill=INK, anchor="mm")
    row.resize((320, 32), Image.Resampling.LANCZOS).save(OUT / "numbers.png", optimize=True)


if __name__ == "__main__":
    main()
