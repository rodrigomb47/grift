"""Vectorised (numpy) BCn / DXT block codecs.

* Decoders: BC1/DXT1 (with 1-bit alpha), BC2/DXT3, BC3/DXT5.  The BC3 decoder
  is bit-identical to Pillow 13's DDS decoder on the sample atlases (tested).
* Encoder: BC3/DXT5, our own implementation (TEX.md section 9 "numpy").
  Colour: alpha-weighted PCA endpoints, a min/max-box candidate, exhaustive
  4-colour index choice and two least-squares endpoint refinements, keeping
  the best candidate per block.  Alpha: the better of the 8-value and 6-value
  palettes per block.  Uniform blocks (e.g. empty atlas space) take an exact
  fast path.  Measured on the dev container: 2048x2048 of detailed art in
  about 1.7 s at 44.5 dB composited PSNR (ImageMagick cluster fit: 3.1 s, 44.9 dB).
* ``make_dxt1_rule_safe``: post-process any BC3 stream so that decoders that
  wrongly apply the DXT1 3-colour rule to BC3 colour blocks (c0 <= c1) still
  decode the same pixels (TEX.md section 4).

Block layout reminders (DirectX spec, general knowledge):
BC3 block = 8 bytes alpha (a0, a1, 16 x 3-bit indices LSB-first) + 8 bytes
colour (c0, c1 as RGB565 little-endian, 16 x 2-bit indices LSB-first, pixels
row-major inside the 4x4 block).
"""
from __future__ import annotations

import numpy as np

__all__ = ["decode_bc1", "decode_bc2", "decode_bc3", "encode_bc3", "make_dxt1_rule_safe",
           "image_to_blocks", "blocks_to_image", "BYTES_PER_BLOCK"]

BYTES_PER_BLOCK = {"DXT1": 8, "DXT3": 16, "DXT5": 16}


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def image_to_blocks(rgba: np.ndarray) -> np.ndarray:
    """(H, W, 4) uint8 -> (N, 16, 4) blocks in row-major block order.
    Partial edge blocks are filled by replicating the last row/column."""
    h, w = rgba.shape[:2]
    H, W = (h + 3) // 4 * 4, (w + 3) // 4 * 4
    if (H, W) != (h, w):
        p = np.empty((H, W, 4), np.uint8)
        p[:h, :w] = rgba
        p[:h, w:] = rgba[:, -1:]
        p[h:, :] = p[h - 1:h, :]
        rgba = p
    return rgba.reshape(H // 4, 4, W // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4)


def blocks_to_image(px: np.ndarray, width: int, height: int) -> np.ndarray:
    """(N, 16, 4) decoded pixels -> (height, width, 4)."""
    bw, bh = (width + 3) // 4, (height + 3) // 4
    img = px.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return np.ascontiguousarray(img[:height, :width])


def _expand565(c: np.ndarray) -> np.ndarray:
    r = (c >> 11) & 31
    g = (c >> 5) & 63
    b = c & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], -1).astype(np.int32)


def _u16(lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    return lo.astype(np.uint32) | (hi.astype(np.uint32) << 8)


def _u32(b: np.ndarray) -> np.ndarray:
    return (b[:, 0].astype(np.uint32) | (b[:, 1].astype(np.uint32) << 8) |
            (b[:, 2].astype(np.uint32) << 16) | (b[:, 3].astype(np.uint32) << 24))


# --------------------------------------------------------------------------
# decoders
# --------------------------------------------------------------------------
def _decode_colour(blocks8: np.ndarray, four_colour_only: bool) -> np.ndarray:
    c0 = _u16(blocks8[:, 0], blocks8[:, 1])
    c1 = _u16(blocks8[:, 2], blocks8[:, 3])
    idx = _u32(blocks8[:, 4:8])
    p0, p1 = _expand565(c0), _expand565(c1)
    n = len(blocks8)
    pal = np.empty((n, 4, 4), np.int32)
    pal[:, 0, :3], pal[:, 1, :3] = p0, p1
    pal[:, :, 3] = 255
    four = np.ones(n, bool) if four_colour_only else (c0 > c1)
    pal[:, 2, :3] = np.where(four[:, None], (2 * p0 + p1) // 3, (p0 + p1) // 2)
    pal[:, 3, :3] = np.where(four[:, None], (p0 + 2 * p1) // 3, 0)
    if not four_colour_only:
        pal[~four, 3, 3] = 0
    sel = (idx[:, None] >> (2 * np.arange(16, dtype=np.uint32))[None, :]) & 3
    return np.take_along_axis(pal, sel[:, :, None].astype(np.intp), 1).astype(np.uint8)


def _decode_alpha_bc3(blocks8: np.ndarray) -> np.ndarray:
    a0 = blocks8[:, 0].astype(np.int32)
    a1 = blocks8[:, 1].astype(np.int32)
    bits = np.zeros(len(blocks8), np.uint64)
    for i in range(6):
        bits |= blocks8[:, 2 + i].astype(np.uint64) << np.uint64(8 * i)
    pal = np.empty((len(blocks8), 8), np.int32)
    pal[:, 0], pal[:, 1] = a0, a1
    eight = a0 > a1
    for i in range(1, 7):
        six_val = ((5 - i) * a0 + i * a1) // 5 if i <= 4 else (0 if i == 5 else 255)
        pal[:, 1 + i] = np.where(eight, ((7 - i) * a0 + i * a1) // 7, six_val)
    sel = (bits[:, None] >> (np.uint64(3) * np.arange(16, dtype=np.uint64))[None, :]) & np.uint64(7)
    return np.take_along_axis(pal, sel.astype(np.intp), 1).astype(np.uint8)


def _blocks(payload: bytes | np.ndarray, n: int, bpb: int) -> np.ndarray:
    p = np.frombuffer(payload, np.uint8) if not isinstance(payload, np.ndarray) else payload
    if p.size < n * bpb:
        raise ValueError(f"payload too short: {p.size} bytes for {n} blocks of {bpb}")
    return p[: n * bpb].reshape(n, bpb)


def _nblocks(width: int, height: int) -> int:
    return ((width + 3) // 4) * ((height + 3) // 4)


def decode_bc1(payload, width: int, height: int) -> np.ndarray:
    blk = _blocks(payload, _nblocks(width, height), 8)
    return blocks_to_image(_decode_colour(blk, four_colour_only=False), width, height)


def decode_bc2(payload, width: int, height: int) -> np.ndarray:
    blk = _blocks(payload, _nblocks(width, height), 16)
    px = _decode_colour(blk[:, 8:], four_colour_only=True)
    a = blk[:, :8]
    nib = np.stack([a & 15, a >> 4], -1).reshape(-1, 16)
    px[:, :, 3] = (nib * 17).astype(np.uint8)
    return blocks_to_image(px, width, height)


def decode_bc3(payload, width: int, height: int) -> np.ndarray:
    blk = _blocks(payload, _nblocks(width, height), 16)
    px = _decode_colour(blk[:, 8:], four_colour_only=True)
    px[:, :, 3] = _decode_alpha_bc3(blk[:, :8])
    return blocks_to_image(px, width, height)


# --------------------------------------------------------------------------
# BC3 encoder
# --------------------------------------------------------------------------
_PAL_W = np.array([[1, 0], [0, 1], [2 / 3, 1 / 3], [1 / 3, 2 / 3]], np.float32)


def _to565(c: np.ndarray) -> np.ndarray:
    c = np.clip(np.rint(c), 0, 255).astype(np.int32)
    return (((c[..., 0] * 31 + 127) // 255) << 11) | (((c[..., 1] * 63 + 127) // 255) << 5) | \
        ((c[..., 2] * 31 + 127) // 255)


def _pick(col, wgt, e0, e1, col_sq=None):
    """Quantise endpoints, choose the best index per pixel. Returns q0, q1, idx, weighted SSE."""
    q0, q1 = _to565(e0), _to565(e1)
    p0, p1 = _expand565(q0), _expand565(q1)
    pal = np.stack([p0, p1, (2 * p0 + p1) // 3, (p0 + 2 * p1) // 3], 1).astype(np.float32)
    if col_sq is None:
        col_sq = (col * col).sum(-1)
    # |c - p|^2 = |c|^2 - 2 c.p + |p|^2, via batched matmul (much faster than a 4-D diff)
    err = col_sq[:, :, None] - 2 * np.matmul(col, pal.transpose(0, 2, 1)) + (pal * pal).sum(-1)[:, None, :]
    np.maximum(err, 0, out=err)
    idx = err.argmin(-1)
    tot = (np.take_along_axis(err, idx[..., None], -1)[..., 0] * wgt).sum(1)
    return q0, q1, idx, tot


def _refine(col, wgt, idx):
    """Least-squares endpoints for fixed indices."""
    wts = _PAL_W[idx] * np.sqrt(wgt)[..., None]            # (n,16,2), weighted rows
    A = np.matmul(wts.transpose(0, 2, 1), wts) + np.eye(2, dtype=np.float32) * 1e-4
    B = np.matmul(wts.transpose(0, 2, 1), col * np.sqrt(wgt)[..., None])
    sol = np.linalg.solve(A, B)
    return sol[:, 0], sol[:, 1]


def _encode_colour(col: np.ndarray, alpha: np.ndarray):
    n = len(col)
    wgt = (alpha / np.float32(255.0) + np.float32(1e-3)).astype(np.float32)   # weight-by-alpha
    wsum = wgt.sum(1)
    mean = (col * wgt[..., None]).sum(1) / wsum[:, None]
    d = col - mean[:, None]
    dw = d * wgt[..., None]
    cov = np.matmul(dw.transpose(0, 2, 1), d)
    axis = np.full((n, 3), 1 / np.sqrt(3), np.float32)
    for _ in range(6):                                      # power iteration
        axis = np.matmul(cov, axis[:, :, None])[:, :, 0]
        axis /= np.linalg.norm(axis, axis=1, keepdims=True) + 1e-12
    t = np.matmul(d, axis[:, :, None])[:, :, 0]
    vis = alpha > 0
    big = np.float32(1e9)
    tmin = np.where(vis, t, big).min(1)
    tmax = np.where(vis, t, -big).max(1)
    none = ~vis.any(1)
    tmin[none] = 0
    tmax[none] = 0
    cands = [(mean + axis * tmax[:, None], mean + axis * tmin[:, None])]
    # min/max box candidate (helps two-colour blocks that are not on the PCA axis)
    lo = np.where(vis[..., None], col, big).min(1)
    hi = np.where(vis[..., None], col, -big).max(1)
    lo[none] = 0
    hi[none] = 0
    cands.append((hi, lo))
    col_sq = (col * col).sum(-1)
    best = None
    for e0, e1 in cands:
        res = _pick(col, wgt, e0, e1, col_sq)
        for _ in range(2):
            r0, r1 = _refine(col, wgt, res[2])
            res2 = _pick(col, wgt, r0, r1, col_sq)
            better = res2[3] < res[3]
            res = tuple(np.where(better.reshape((-1,) + (1,) * (x.ndim - 1)), y, x)
                        for x, y in zip(res, res2))
        if best is None:
            best = res
        else:
            better = res[3] < best[3]
            best = tuple(np.where(better.reshape((-1,) + (1,) * (x.ndim - 1)), y, x)
                         for x, y in zip(best, res))
    q0, q1, idx, _ = best
    return q0.astype(np.int64), q1.astype(np.int64), idx.astype(np.int64)


def _encode_alpha(a: np.ndarray):
    n = len(a)
    amin, amax = a.min(1), a.max(1)
    pal8 = np.stack([amax, amin] + [((7 - i) * amax + i * amin) // 7 for i in range(1, 7)], 1)
    inner = (a > 0) & (a < 255)
    imin = np.where(inner, a, 256).min(1)
    imax = np.where(inner, a, -1).max(1)
    has_inner = imax >= imin
    lo6 = np.where(has_inner, imin, 0)
    hi6 = np.where(has_inner, imax, 255)
    pal6 = np.stack([lo6, hi6] + [((5 - i) * lo6 + i * hi6) // 5 for i in range(1, 5)] +
                    [np.zeros(n, np.int64), np.full(n, 255, np.int64)], 1)
    e8 = np.abs(a[:, :, None] - pal8[:, None, :])
    e6 = np.abs(a[:, :, None] - pal6[:, None, :])
    i8, i6 = e8.argmin(-1), e6.argmin(-1)
    s8 = (np.take_along_axis(e8, i8[..., None], -1)[..., 0] ** 2).sum(1)
    s6 = (np.take_along_axis(e6, i6[..., None], -1)[..., 0] ** 2).sum(1)
    use6 = s6 < s8
    a0 = np.where(use6, lo6, amax)
    a1 = np.where(use6, hi6, amin)
    aidx = np.where(use6[:, None], i6, i8)
    # amax == amin in 8-value mode: decoder sees a0 == a1 -> 6-value mode, where index 0 is still a0
    aidx = np.where(((~use6) & (amax == amin))[:, None], 0, aidx)
    return a0, a1, aidx


def _encode_chunk(blk_u8: np.ndarray) -> np.ndarray:
    col = blk_u8[:, :, :3].astype(np.float32)
    a = blk_u8[:, :, 3].astype(np.int64)
    q0, q1, idx = _encode_colour(col, a.astype(np.float32))
    # keep c0 >= c1 (swap indices accordingly) and use index 0 when c0 == c1,
    # so DXT1-rule decoders decode identically (see make_dxt1_rule_safe)
    swap = q0 < q1
    q0, q1 = np.where(swap, q1, q0), np.where(swap, q0, q1)
    idx = np.where(swap[:, None], np.array([1, 0, 3, 2])[idx], idx)
    idx = np.where((q0 == q1)[:, None], 0, idx)
    a0, a1, aidx = _encode_alpha(a)
    sh2 = (2 * np.arange(16)).astype(np.uint64)
    sh3 = (3 * np.arange(16)).astype(np.uint64)
    cbits = (idx.astype(np.uint64) << sh2).sum(1, dtype=np.uint64)
    abits = (aidx.astype(np.uint64) << sh3).sum(1, dtype=np.uint64)
    out = np.empty((len(blk_u8), 16), np.uint8)
    out[:, 0], out[:, 1] = a0, a1
    for i in range(6):
        out[:, 2 + i] = (abits >> np.uint64(8 * i)) & np.uint64(255)
    out[:, 8], out[:, 9] = q0 & 255, q0 >> 8
    out[:, 10], out[:, 11] = q1 & 255, q1 >> 8
    for i in range(4):
        out[:, 12 + i] = (cbits >> np.uint64(8 * i)) & np.uint64(255)
    return out


def _encode_uniform(px: np.ndarray) -> np.ndarray:
    """Blocks whose 16 pixels are identical: exact alpha, nearest 565 colour."""
    out = np.zeros((len(px), 16), np.uint8)
    a = px[:, 3].astype(np.int64)
    out[:, 0] = a                      # a0 == a1 -> index 0 decodes to a0 exactly
    out[:, 1] = a
    q = _to565(px[:, :3].astype(np.float32)).astype(np.int64)
    out[:, 8], out[:, 9] = q & 255, q >> 8
    out[:, 10], out[:, 11] = q & 255, q >> 8   # c0 == c1, all colour indices 0
    return out


def encode_bc3(rgba: np.ndarray, chunk: int = 16384) -> bytes:
    """Encode (H, W, 4) uint8 straight-alpha RGBA to a BC3/DXT5 level-0 payload.

    Uniform blocks (including the fully transparent space that fills most
    atlases) take a fast exact path; the rest go through the full encoder."""
    rgba = np.ascontiguousarray(rgba, dtype=np.uint8)
    if rgba.ndim != 3 or rgba.shape[2] != 4:
        raise ValueError("expected an (H, W, 4) RGBA array")
    blk = image_to_blocks(rgba)
    flat = blk.view(np.uint32).reshape(len(blk), 16)
    uniform = (flat == flat[:, :1]).all(1)
    out = np.empty((len(blk), 16), np.uint8)
    if uniform.any():
        out[uniform] = _encode_uniform(blk[uniform, 0])
    rest = np.flatnonzero(~uniform)
    for i in range(0, len(rest), chunk):
        sel = rest[i:i + chunk]
        out[sel] = _encode_chunk(blk[sel])
    return out.tobytes()


def make_dxt1_rule_safe(payload: bytes) -> bytes:
    """Rewrite BC3 colour blocks so c0 > c1 or (c0 == c1 with all indices 0).

    BC3 colour is always the 4-colour palette, so swapping endpoints (and
    remapping indices 0<->1, 2<->3) does not change the decoded pixels; it only
    protects against decoders that apply the DXT1 3-colour rule."""
    blk = np.frombuffer(payload, np.uint8).reshape(-1, 16).copy()
    c0 = _u16(blk[:, 8], blk[:, 9])
    c1 = _u16(blk[:, 10], blk[:, 11])
    idx = _u32(blk[:, 12:16])
    swap = c0 < c1
    if swap.any():
        # remap each 2-bit index i -> i ^ 1  (0<->1, 2<->3)
        idx = np.where(swap, idx ^ np.uint32(0x55555555), idx)
        blk[swap, 8:10], blk[swap, 10:12] = blk[swap, 10:12].copy(), blk[swap, 8:10].copy()
    idx = np.where(c0 == c1, np.uint32(0), idx)
    for i in range(4):
        blk[:, 12 + i] = (idx >> np.uint32(8 * i)) & np.uint32(255)
    return blk.tobytes()
