"""HX-77: a QR code of a short text, as rows of dark (True) and light modules. Standard library only.

Byte mode, error correction M (15 % of it may be lost), versions 1 to 10: up to 213 bytes, enough for an
address with a code in it. The standard is ISO/IEC 18004; the tables below are its tables 9 and E.1.
"""

from __future__ import annotations

# Of each version: codewords of correction in a block, and (blocks, codewords of data) of each group.
_BLOCKS = {1: (10, ((1, 16),)), 2: (16, ((1, 28),)), 3: (26, ((1, 44),)), 4: (18, ((2, 32),)), 5: (24, ((2, 43),)), 6: (16, ((4, 27),)),
           7: (18, ((4, 31),)), 8: (22, ((2, 38), (2, 39))), 9: (22, ((3, 36), (2, 37))), 10: (26, ((4, 43), (1, 44)))}
_ALIGN = {1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30), 6: (6, 34), 7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46), 10: (6, 28, 50)}
_MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3, lambda r, c: (r // 2 + c // 3) % 2,
          lambda r, c: r * c % 2 + r * c % 3, lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i], _LOG[_x] = _x, _i
    _x = _x << 1 ^ (0x11D if _x & 0x80 else 0)
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _times(a: int, b: int) -> int:
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _correction(data: list[int], count: int) -> list[int]:
    """The Reed-Solomon codewords of a block."""
    generator = [1]
    for i in range(count):
        generator = [a ^ _times(b, _EXP[i]) for a, b in zip([0, *generator], [*generator, 0], strict=True)]
    generator.reverse()                                     # the highest power first, and that one is 1
    rest = data + [0] * count
    for i in range(len(data)):
        if factor := rest[i]:
            for j, g in enumerate(generator):
                rest[i + j] ^= _times(g, factor)
    return rest[len(data):]


def _codewords(text: bytes) -> tuple[int, list[int]]:
    for version, (_, groups) in _BLOCKS.items():
        room = sum(blocks * size for blocks, size in groups)
        long = 16 if version > 9 else 8
        if 4 + long + 8 * len(text) <= 8 * room:
            break
    else:
        raise ValueError("too long for a QR code of this size")
    bits = "0100" + format(len(text), f"0{long}b") + "".join(format(byte, "08b") for byte in text)
    bits += "0" * min(4, 8 * room - len(bits))
    bits += "0" * (-len(bits) % 8)
    count = _BLOCKS[version][0]
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(room - len(data))]
    parts, at = [], 0
    for blocks, size in groups:
        for _ in range(blocks):
            parts.append(data[at:at + size])
            at += size
    fixes = [_correction(part, count) for part in parts]
    out = [part[i] for i in range(max(map(len, parts))) for part in parts if i < len(part)]
    return version, out + [fix[i] for i in range(count) for fix in fixes]


def _bch(value: int, bits: int, generator: int) -> int:
    rest = value << bits
    while rest.bit_length() > bits:
        rest ^= generator << rest.bit_length() - generator.bit_length()
    return value << bits | rest


def matrix(text: str) -> list[list[bool]]:
    version, words = _codewords(text.encode("utf-8"))
    size = 17 + 4 * version
    grid: list[list[bool | None]] = [[None] * size for _ in range(size)]

    def finder(row: int, col: int) -> None:
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= row + r < size and 0 <= col + c < size:
                    grid[row + r][col + c] = max(abs(r - 3), abs(c - 3)) not in (2, 4)

    for row, col in ((0, 0), (0, size - 7), (size - 7, 0)):
        finder(row, col)
    for row in _ALIGN[version]:
        for col in _ALIGN[version]:
            if grid[row][col] is None:
                for r in range(-2, 3):
                    for c in range(-2, 3):
                        grid[row + r][col + c] = max(abs(r), abs(c)) != 1
    for i in range(8, size - 8):
        for row, col in ((6, i), (i, 6)):
            if grid[row][col] is None:
                grid[row][col] = i % 2 == 0
    grid[size - 8][8] = True
    # Where the format goes, kept until the mask is known; and the version, from the seventh on.
    first = [(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(r, 8) for r in (7, 5, 4, 3, 2, 1, 0)]
    second = [(size - 1 - i, 8) for i in range(7)] + [(8, size - 8 + i) for i in range(8)]
    for row, col in first + second:
        grid[row][col] = False
    if version > 6:
        about = _bch(version, 12, 0x1F25)
        for i in range(18):
            grid[i // 3][size - 11 + i % 3] = grid[size - 11 + i % 3][i // 3] = bool(about >> i & 1)
    free = [[cell is None for cell in line] for line in grid]
    bits = iter("".join(format(word, "08b") for word in words))
    up = True
    for right in range(size - 1, 0, -2):
        right -= right <= 6                                  # the column of the timing line is skipped
        for row in range(size - 1, -1, -1) if up else range(size):
            for col in (right, right - 1):
                if free[row][col]:
                    grid[row][col] = next(bits, "0") == "1"
        up = not up

    best: tuple[int, list[list[bool]]] | None = None
    for number, mask in enumerate(_MASKS):
        tried = [[bool(cell) ^ (free[r][c] and not mask(r, c)) for c, cell in enumerate(line)] for r, line in enumerate(grid)]
        form = _bch(number, 10, 0x537) ^ 0x5412              # the two bits of level M are 00
        for i in range(15):
            bit = bool(form >> 14 - i & 1)
            for row, col in (first[i], second[i]):
                tried[row][col] = bit
        points = _penalty(tried)
        if best is None or points < best[0]:
            best = points, tried
    assert best is not None
    return best[1]


def _penalty(grid: list[list[bool]]) -> int:
    size, points = len(grid), 0
    lines = ["".join("1" if cell else "0" for cell in line) for line in grid]
    for line in [*lines, *("".join(column) for column in zip(*lines, strict=True))]:
        run = 1
        for a, b in zip(line, line[1:] + " ", strict=True):
            if a == b:
                run += 1
            else:
                points += run - 2 if run >= 5 else 0
                run = 1
        points += 40 * sum(line.startswith(one, i) for one in ("10111010000", "00001011101") for i in range(size - 10))
    points += 3 * sum(lines[r][c] == lines[r][c + 1] == lines[r + 1][c] == lines[r + 1][c + 1] for r in range(size - 1) for c in range(size - 1))
    dark = sum(line.count("1") for line in lines) * 100 / size**2
    return points + 10 * int(abs(dark - 50) // 5)


def text(said: str) -> str:
    """HX-93: the code for a terminal, two rows in each line. Its margin is drawn too: half of the terminals are dark."""
    grid = matrix(said)
    wide = len(grid) + 4
    rows = [[False] * wide] * 2 + [[False, False, *row, False, False] for row in grid] + [[False] * wide] * 2
    if len(rows) % 2:
        rows.append([False] * wide)
    # Light is what is painted, so it reads the same on black and on white: the colours are asked for by name.
    lines = ("".join(" ▄▀█"[(not low) + 2 * (not high)] for high, low in zip(rows[at], rows[at + 1], strict=True)) for at in range(0, len(rows), 2))
    return "\n".join(f"\x1b[97;40m{line}\x1b[0m" for line in lines)


def svg(text: str, label: str) -> str:
    """The code as an image, with the light margin it needs. Its two colours are of the page (`--qr-…`)."""
    from html import escape

    grid = matrix(text)
    side = len(grid) + 8
    runs = []
    for r, line in enumerate(grid):
        c = 0
        while c < len(line):
            if line[c]:
                start = c
                while c < len(line) and line[c]:
                    c += 1
                runs.append(f"M{start + 4} {r + 4}h{c - start}v1h-{c - start}z")
            else:
                c += 1
    return (f'<svg class="qr" viewBox="0 0 {side} {side}" role="img" aria-label="{escape(label, quote=True)}" shape-rendering="crispEdges">'
            f'<rect width="{side}" height="{side}"/><path d="{"".join(runs)}"/></svg>')
