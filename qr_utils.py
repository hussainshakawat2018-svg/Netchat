from __future__ import annotations

import struct
import zlib

_VERSIONS = {
    1: (21, 1, 19, 7, ()),
    2: (25, 1, 34, 10, (6, 18)),
    3: (29, 1, 55, 15, (6, 22)),
    4: (33, 1, 80, 20, (6, 26)),
    5: (37, 1, 108, 26, (6, 30)),
    6: (41, 2, 68, 18, (6, 34)),
}

_EXP = [1] * 512
_LOG = [0] * 256
_v = 1
for _i in range(255):
    _EXP[_i] = _v
    _LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_remainder(data: list[int], ecc_len: int) -> list[int]:
    gen = [1]
    for i in range(ecc_len):
        nxt = [0] * (len(gen) + 1)
        factor = _EXP[i]
        for j, g in enumerate(gen):
            nxt[j] ^= g
            nxt[j + 1] ^= _gf_mul(g, factor)
        gen = nxt
    buf = list(data) + [0] * ecc_len
    for i in range(len(data)):
        coef = buf[i]
        if coef != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], coef)
    return buf[len(data):]


def _encode_codewords(payload: bytes) -> tuple[int, list[int]]:
    n = len(payload)
    ver = 0
    for cand in range(1, 7):
        _, num_blocks, data_per_block, _, _ = _VERSIONS[cand]
        cap_bytes = num_blocks * data_per_block - 2
        if n <= cap_bytes:
            ver = cand
            break
    if ver == 0:
        raise ValueError("URL exceeds maximum QR capacity (134 bytes).")

    _, num_blocks, data_per_block, ecc_len, _ = _VERSIONS[ver]
    total_data = num_blocks * data_per_block

    bits: list[int] = [0, 1, 0, 0]
    for shift in range(7, -1, -1):
        bits.append((n >> shift) & 1)
    for b in payload:
        for shift in range(7, -1, -1):
            bits.append((b >> shift) & 1)

    max_bits = total_data * 8
    term = min(4, max_bits - len(bits))
    bits.extend([0] * term)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_bytes = []
    for i in range(0, len(bits), 8):
        val = 0
        for j in range(8):
            val = (val << 1) | bits[i + j]
        data_bytes.append(val)

    pad_idx = 0
    pads = (0xEC, 0x11)
    while len(data_bytes) < total_data:
        data_bytes.append(pads[pad_idx & 1])
        pad_idx += 1

    blocks_data: list[list[int]] = []
    blocks_ecc: list[list[int]] = []
    for blk in range(num_blocks):
        chunk = data_bytes[blk * data_per_block:(blk + 1) * data_per_block]
        blocks_data.append(chunk)
        blocks_ecc.append(_rs_remainder(chunk, ecc_len))

    out: list[int] = []
    for i in range(data_per_block):
        for blk in range(num_blocks):
            out.append(blocks_data[blk][i])
    for i in range(ecc_len):
        for blk in range(num_blocks):
            out.append(blocks_ecc[blk][i])
    return ver, out


def _place_finder(grid: list[list[int]], reserved: list[list[bool]], r0: int, c0: int) -> None:
    size = len(grid)
    for dr in range(-1, 8):
        r = r0 + dr
        if not (0 <= r < size):
            continue
        for dc in range(-1, 8):
            c = c0 + dc
            if not (0 <= c < size):
                continue
            dark = False
            if 0 <= dr <= 6 and 0 <= dc <= 6:
                if dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4):
                    dark = True
            grid[r][c] = 1 if dark else 0
            reserved[r][c] = True


def _place_alignment(grid: list[list[int]], reserved: list[list[bool]], r0: int, c0: int) -> None:
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            dark = abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)
            grid[r0 + dr][c0 + dc] = 1 if dark else 0
            reserved[r0 + dr][c0 + dc] = True


def _format_bits(mask: int) -> int:
    data5 = (0b01 << 3) | (mask & 0x7)
    bch = data5 << 10
    for shift in range(4, -1, -1):
        if bch & (1 << (shift + 10)):
            bch ^= 0x537 << shift
    return ((data5 << 10) | bch) ^ 0x5412


def _apply_format(grid: list[list[int]], mask: int) -> None:
    size = len(grid)
    fmt = _format_bits(mask)
    c1 = (
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    )
    for i, (r, c) in enumerate(c1):
        grid[r][c] = (fmt >> (14 - i)) & 1

    for i in range(7):
        grid[size - 1 - i][8] = (fmt >> (14 - i)) & 1
    for i in range(7, 15):
        grid[8][size - 15 + i] = (fmt >> (14 - i)) & 1


def _mask_match(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask == 5:
        return ((r * c) % 2 + (r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _penalty(grid: list[list[int]]) -> int:
    size = len(grid)
    score = 0

    for r in range(size):
        run = 1
        for c in range(1, size):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)

    for c in range(size):
        run = 1
        for r in range(1, size):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)

    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3

    p1 = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
    p2 = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for r in range(size):
        row = grid[r]
        for c in range(size - 10):
            seg = tuple(row[c:c + 11])
            if seg == p1 or seg == p2:
                score += 40
    for c in range(size):
        for r in range(size - 10):
            seg = tuple(grid[r + k][c] for k in range(11))
            if seg == p1 or seg == p2:
                score += 40

    dark = sum(sum(row) for row in grid)
    total = size * size
    pct = (dark * 100) // total
    prev5 = abs(pct - (pct % 5) - 50) // 5
    next5 = abs(pct - (pct % 5) + 5 - 50) // 5
    score += min(prev5, next5) * 10
    return score


def _build_matrix(text: str) -> list[list[int]]:
    ver, codewords = _encode_codewords(text.encode("utf-8"))
    size, _, _, _, align = _VERSIONS[ver]
    grid = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    _place_finder(grid, reserved, 0, 0)
    _place_finder(grid, reserved, 0, size - 7)
    _place_finder(grid, reserved, size - 7, 0)

    for ar in align:
        for ac in align:
            if not reserved[ar][ac]:
                _place_alignment(grid, reserved, ar, ac)

    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        grid[6][i] = val
        reserved[6][i] = True
        grid[i][6] = val
        reserved[i][6] = True

    grid[4 * ver + 9][8] = 1
    reserved[4 * ver + 9][8] = True

    for i in range(9):
        reserved[8][i] = True
        reserved[i][8] = True
    for i in range(size - 8, size):
        reserved[8][i] = True
    for i in range(size - 7, size):
        reserved[i][8] = True

    bit_stream: list[int] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bit_stream.append((cw >> shift) & 1)

    bit_idx = 0
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    if bit_idx < len(bit_stream):
                        grid[r][c] = bit_stream[bit_idx]
                        bit_idx += 1
        col -= 2
        up = not up

    best_grid: list[list[int]] | None = None
    best_score = 10**9
    for mask in range(8):
        cand = [list(row) for row in grid]
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and _mask_match(mask, r, c):
                    cand[r][c] ^= 1
        _apply_format(cand, mask)
        sc = _penalty(cand)
        if sc < best_score:
            best_score = sc
            best_grid = cand

    assert best_grid is not None
    return best_grid


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _encode_png_gray(rows: list[bytes], width: int, height: int) -> bytes:
    raw = bytearray()
    for row in rows:
        raw.append(0)
        raw.extend(row)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def make_qr_png(text: str, scale: int = 8, border: int = 4) -> bytes:
    matrix = _build_matrix(text)
    size = len(matrix)
    dim = (size + border * 2) * scale
    white_row = b"\xff" * dim
    rows: list[bytes] = [white_row] * (border * scale)
    border_px = b"\xff" * (border * scale)
    dark_px = b"\x00" * scale
    light_px = b"\xff" * scale
    for r in matrix:
        line = bytearray(border_px)
        for cell in r:
            line.extend(dark_px if cell else light_px)
        line.extend(border_px)
        row_bytes = bytes(line)
        for _ in range(scale):
            rows.append(row_bytes)
    rows.extend([white_row] * (border * scale))
    return _encode_png_gray(rows, dim, dim)
