"""Draws numbers.png: 1 to 9 and "9+" in a row, 32 pixels each, the count on the taskbar.
Run by hand, and commit what it writes:

    python apps/desktop/scripts/make-icons.py      (needs Pillow; made with 13.0.0)

The icons (icon.ico, icon.png) come with the rest of Huo's from scripts/make_logo.py.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

APP = Path(__file__).resolve().parent.parent
OUT = APP / "assets"
GROUND, INK = "#A9502F", "#FFFFFF"      # Paper's accent, 5.6:1 with white
BIG = 8                                  # drawn this many times larger, then reduced


def main() -> None:
    OUT.mkdir(exist_ok=True)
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
