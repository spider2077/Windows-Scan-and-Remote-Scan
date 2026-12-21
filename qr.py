"""Small QR code maker (byte mode, error correction level L, versions 1-5: up to 106 bytes).
Enough for a local address; no outside library needed. matrix(text) -> list of rows of booleans."""

DATA = {1: 19, 2: 34, 3: 55, 4: 80, 5: 108}      # data codewords per version at level L
ECC = {1: 7, 2: 10, 3: 15, 4: 20, 5: 26}         # error correction codewords (one block)


def _mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_remainder(data, count):
    gen = [0] * (count - 1) + [1]                  # (x - a^0)(x - a^1)..., highest power dropped
    root = 1
    for _ in range(count):
        for j in range(count):
            gen[j] = _mul(gen[j], root)
            if j + 1 < count:
                gen[j] ^= gen[j + 1]
        root = _mul(root, 2)
    rem = [0] * count
    for byte in data:
        factor = byte ^ rem.pop(0)
        rem.append(0)
        for j in range(count):
            rem[j] ^= _mul(gen[j], factor)
    return rem


def matrix(text):
    raw = text.encode("utf-8")
    version = next((v for v in DATA if len(raw) + 2 <= DATA[v]), None)
    if version is None:
        raise ValueError("Text too long for this QR maker")
    size = 17 + 4 * version
    bits = [0, 1, 0, 0] + [(len(raw) >> i) & 1 for i in range(7, -1, -1)]
    for byte in raw:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    total = DATA[version] * 8
    bits += [0] * min(4, total - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    words += [pad[i % 2] for i in range(DATA[version] - len(words))]
    words += _rs_remainder(words, ECC[version])

    cells = [[False] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put(x, y, dark):
        if 0 <= x < size and 0 <= y < size:
            cells[y][x], fixed[y][x] = dark, True

    for i in range(size):                                   # timing lines
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):   # finder squares with their white border
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                put(cx + dx, cy + dy, max(abs(dx), abs(dy)) in (0, 1, 3))
    if version >= 2:                                        # one alignment square
        c = size - 7
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                put(c + dx, c + dy, max(abs(dx), abs(dy)) != 1)

    data = (1 << 3) | 0                                     # level L, mask 0
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    fmt = ((data << 10) | rem) ^ 0x5412
    bit = lambda i: (fmt >> i) & 1 == 1
    for i in range(6):
        put(8, i, bit(i))
    put(8, 7, bit(6)); put(8, 8, bit(7)); put(7, 8, bit(8))
    for i in range(9, 15):
        put(14 - i, 8, bit(i))
    for i in range(8):
        put(size - 1 - i, 8, bit(i))
    for i in range(8, 15):
        put(8, size - 15 + i, bit(i))
    put(8, size - 8, True)

    i, right = 0, size - 1
    while right >= 1:                                       # zigzag, two columns at a time
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not fixed[y][x]:
                    dark = i < len(words) * 8 and (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
                    cells[y][x] = dark ^ ((x + y) % 2 == 0)  # mask 0
        right -= 2
    return cells


def svg(text, scale=8, border=4):
    cells = matrix(text)
    size = len(cells) + 2 * border
    path = "".join(f"M{x + border},{y + border}h1v1h-1z" for y, row in enumerate(cells) for x, dark in enumerate(row) if dark)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size * scale}" height="{size * scale}">'
            f'<rect width="{size}" height="{size}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')
