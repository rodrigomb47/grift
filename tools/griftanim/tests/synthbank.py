"""Tiny synthetic banks built with the public API (no third-party data).

Parts are flat-coloured rectangles with a 2 px black outline, a 4 px
transparent margin (Klei convention) and a white "marker" square in their
top-left corner so orientation / mirroring can be checked in renders.
"""
from __future__ import annotations

import numpy as np

from griftanim.animzip import AnimBank
from griftanim.binformat import Anim, AnimFile, AnimFrame, Build, BuildFrame, BuildSymbol, Element
from griftanim.tex import KTex

MARGIN = 4


def make_part(w: int, h: int, fill, marker=(255, 255, 255)) -> np.ndarray:
    """(h, w, 4) RGBA image: margin, outline, fill, 8x8 marker at top-left inside."""
    img = np.zeros((h, w, 4), np.uint8)
    m = MARGIN
    img[m:h - m, m:w - m] = (0, 0, 0, 255)
    img[m + 2:h - m - 2, m + 2:w - m - 2, :3] = fill
    img[m + 2:m + 10, m + 2:m + 10, :3] = marker
    return img


def make_atlas(parts: dict[str, np.ndarray]):
    """Place parts left to right; return (atlas RGBA, {name: (x, y, w, h) in px})."""
    W = sum(p.shape[1] for p in parts.values())
    H = max(p.shape[0] for p in parts.values())
    W, H = (W + 3) // 4 * 4, (H + 3) // 4 * 4
    atlas = np.zeros((H, W, 4), np.uint8)
    rects, x = {}, 0
    for name, p in parts.items():
        h, w = p.shape[:2]
        atlas[:h, x:x + w] = p
        rects[name] = (x, 0, w, h)
        x += w
    return atlas, rects


def make_build(name: str, rects: dict, atlas_size, pivots: dict | None = None) -> Build:
    """Symbols whose image centre sits at ``pivots[name]`` (default 0, 0) in symbol space."""
    AW, AH = atlas_size
    syms = []
    for sname, (x, y, w, h) in rects.items():
        cx, cy = (pivots or {}).get(sname, (0.0, 0.0))
        syms.append(BuildSymbol(sname, [BuildFrame(0, 1, 0, cx, cy, w, h,
                                                   x / AW, y / AH, (x + w) / AW, (y + h) / AH)]))
    return Build(name, syms)


def el(symbol, matrix=(1, 0, 0, 1, 0, 0), frame=0, layer=None, mult=(1, 1, 1, 1), add=(0, 0, 0, 0)):
    return Element(symbol, frame, layer or symbol, tuple(float(v) for v in matrix),
                   tuple(float(v) for v in mult), tuple(float(v) for v in add))


def simple_bank(encoder: str = "numpy") -> AnimBank:
    """Two parts, 'body' (blue 96x128) and 'head' (red 64x64), anims:

    * ``idle``  2 frames: head (front) above body, head moves 10 units right in frame 1
    * ``spin``  1 frame: body rotated 90 degrees clockwise on screen (y-down)
    * ``tint``  1 frame: body with a 100 % green tint (mult 0, add green)
    """
    parts = {"body": make_part(96, 128, (40, 80, 200)), "head": make_part(64, 64, (210, 40, 40))}
    atlas, rects = make_atlas(parts)
    build = make_build("test_build", rects, (atlas.shape[1], atlas.shape[0]),
                       pivots={"body": (0.0, -64.0), "head": (0.0, -32.0)})
    idle = Anim("idle", [
        AnimFrame([el("head", (1, 0, 0, 1, 0, -120)), el("body")]),
        AnimFrame([el("head", (1, 0, 0, 1, 10, -120)), el("body")]),
    ])
    spin = Anim("spin", [AnimFrame([el("body", (0, 1, -1, 0, 0, 0))])])
    tint = Anim("tint", [AnimFrame([el("body", mult=(0, 0, 0, 1), add=(0, 1, 0, 0))])])
    anims = AnimFile([idle, spin, tint])
    tex = KTex.from_image(atlas, encoder=encoder)
    return AnimBank(build=build, anims=anims, textures={"atlas0.tex": tex}, source="synthetic")
