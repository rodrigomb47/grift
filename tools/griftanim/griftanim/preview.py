"""Previews for authored characters.

* :class:`SourceRenderer` draws a character **straight from its source rig**: the rig pose
  (:class:`griftanim.bake.Rig`) and the unpacked part rasters, without going through build.bin, the
  atlas, the UVs, the texture encoder or anim.bin.  Comparing it with :class:`griftanim.render.Renderer`
  on the packed zip checks the whole compile chain (``compile.verify_bank``).
* :func:`write_anim_previews` writes a GIF and a contact sheet per anim with a common scale, at most
  ``max_h`` px tall, GIFs shrunk until they are below ``gif_max_bytes``.
* :func:`rest_pose_image` draws the rest pose with the skeleton, joints and slot pivots on top.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw

from .atlas import Raster
from .bake import Rig, element_matrix
from .binformat import AnimFile, BuildFrame, BuildSymbol
from .character import AnimDef, Character
from .render import RenderOptions, Renderer, View, _font, contact_sheet, save_gif
from .scene import ColourXform, DrawItem, Scene, quad_corners

__all__ = ["SourceRenderer", "write_anim_previews", "rest_pose_image", "common_scale",
           "sheet_for", "event_notes"]


class _NoBBox:
    bbox = None


class _SourceLayer:
    """Anim adapter with the attributes the Renderer reads (name, frames, frame_rate, frame())."""

    def __init__(self, name: str, anim: AnimDef | None):
        self.name = name
        self.anim = anim
        self.frames = list(range(anim.frames if anim else 1))
        self.frame_rate = anim.fps if anim else 30.0

    def frame(self, k):
        return _NoBBox()


class SourceRenderer(Renderer):
    """Renders a :class:`Character` from its rig and part rasters (no bank involved)."""

    def __init__(self, char: Character, rasters: dict[tuple[str, int], Raster], rig: Rig | None = None):
        self.char = char
        self.rasters = rasters
        self.rig = rig or Rig(char)
        self.anim_bank = None
        self.build_bank = None
        self.scene = Scene(AnimFile([]), None)     # only used for its warnings list
        self._atlases = {}
        self._sprites = {}
        self._symbols: dict[str, BuildSymbol] = {}
        self._quads: dict[tuple[str, int], BuildFrame] = {}
        for key, r in rasters.items():
            if r.blank:
                continue
            td = r.texel_scale
            w, h = r.size
            x0, y0 = -r.pivot[0] / td, -r.pivot[1] / td          # image corners relative to the pivot
            x1, y1 = x0 + w / td, y0 + h / td
            self._quads[key] = BuildFrame(key[1], 1, 0, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0,
                                          0.0, 0.0, 1.0, 1.0)

    def get_layer(self, name: str):
        if name == "rest":
            return _SourceLayer("rest", None)
        a = self.char.anims.get(name)
        if a is None:
            for an in self.char.anims.values():
                if name in an.aliases:
                    return _SourceLayer(name, an)
            raise KeyError(f"no anim named {name!r}; have {list(self.char.anims)}")
        return _SourceLayer(name, a)

    def layer_items(self, layer, k: int) -> list[DrawItem]:
        pose = self.rig.evaluate(layer.anim, float(k))
        out = []
        for st in reversed(pose.slots):                     # back to front
            key = (st.part, st.frame)
            bf = self._quads.get(key)
            if bf is None:
                continue
            a, b, c, d, tx, ty = element_matrix(self.char, st.matrix)
            M = np.array([[a, c, tx], [b, d, ty], [0.0, 0.0, 1.0]])
            sym = self._symbols.setdefault(st.part, BuildSymbol(st.part))
            out.append(DrawItem(sym, bf, M, ColourXform(tuple(st.mult), tuple(st.add)),
                                (layer.name, st.name), st.name, self.rasters[key].rgba))
        return out

    def layer_bounds(self, layer, frames, root: np.ndarray):
        lo = np.array([np.inf, np.inf])
        hi = -lo
        for k in frames:
            for it in self.layer_items(layer, k):
                c = quad_corners(it.frame, root @ it.matrix)
                lo = np.minimum(lo, c.min(0))
                hi = np.maximum(hi, c.max(0))
        if not np.isfinite(lo).all():
            return None
        return (float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))


# --------------------------------------------------------------------------
def event_notes(anim: AnimDef | None) -> dict[int, str]:
    notes: dict[int, list[str]] = {}
    for f, n in (anim.events if anim else []):
        notes.setdefault(f, []).append(n)
    return {f: "EVENT: " + ", ".join(v) for f, v in notes.items()}


def common_scale(renderer: Renderer, names: Sequence[str], opts: RenderOptions, max_w: int, max_h: int) -> float:
    """One px-per-unit scale so every listed anim fits ``max_w`` x ``max_h`` (never upscales past 1)."""
    layers = [renderer.get_layer(n) for n in names]
    lo, hi = renderer.layer_bounds_union(layers, opts)
    span = np.maximum(hi - lo, 1.0)
    label_h = 18 if opts.label else 0
    s = min(1.0, (max_w - 2 * opts.margin - 2) / span[0], (max_h - 2 * opts.margin - label_h - 2) / span[1])
    return max(s, 0.01)


def sheet_for(frames: Sequence[Image.Image], title: str, max_w: int = 1200, max_h: int = 600,
              max_frames: int = 24) -> Image.Image:
    n = min(len(frames), max_frames)
    w, h = frames[0].size
    head = 22
    best = None
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        s = min((max_w - 4) / cols - 4, ((max_h - head - 4) / rows - 18) * w / h) / w
        s = min(s, 1.0)
        if best is None or s > best[0]:
            best = (s, cols)
    s, cols = best
    thumb = max(16, int(max(w, h) * s))
    img = contact_sheet(frames, max_frames=max_frames, thumb=thumb, cols=cols, title=title)
    if img.height > max_h or img.width > max_w:
        f = min(max_h / img.height, max_w / img.width)
        img = img.resize((max(1, int(img.width * f)), max(1, int(img.height * f))), Image.Resampling.LANCZOS)
    return img


def write_anim_previews(renderer: Renderer, char: Character, out_dir, names: Sequence[str] | None = None,
                        max_h: int = 600, max_w: int = 800, gif_max_bytes: int = 2_000_000,
                        formats: Sequence[str] = ("gif", "sheet"), scale: float | None = None) -> dict:
    """GIF + contact sheet per anim, all at one common scale.  Returns {anim: {kind: path, ...}}."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    names = list(names if names is not None else char.anims)
    base = RenderOptions(max_size=max(max_w, max_h))
    s = scale if scale is not None else common_scale(renderer, names, base, max_w, max_h)
    opts = RenderOptions(scale=s, max_size=max(max_w, max_h))
    written: dict = {}
    for name in names:
        anim = char.anims.get(name)
        res = renderer.render([name], opts, notes=event_notes(anim))
        info: dict = {"frames": len(res.frames), "size": [res.view.width, res.view.height],
                      "scale": round(s, 4)}
        if "gif" in formats:
            p = out / f"{name}.gif"
            limit = max(res.view.width, res.view.height)
            while True:
                save_gif(res.frames, p, res.fps, max_size=limit)
                if p.stat().st_size <= gif_max_bytes or limit <= 120:
                    break
                limit = int(limit * 0.8)
            info["gif"] = str(p)
            info["gif_bytes"] = p.stat().st_size
        if "sheet" in formats:
            p = out / f"{name}_sheet.png"
            loop = " loop" if anim and anim.loop else ""
            ev = f"  events {dict((n, f) for f, n in anim.events)}" if anim and anim.events else ""
            sheet_for(res.frames, f"{name}: {len(res.frames)} frames @ {res.fps:g} fps{loop}{ev}",
                      max_h=max_h).save(p)
            info["sheet"] = str(p)
        if res.warnings:
            info["warnings"] = res.warnings
        written[name] = info
    return written


def rest_pose_image(src: SourceRenderer, max_w: int = 800, max_h: int = 600, labels: bool = True) -> Image.Image:
    """Rest pose with bones (orange lines parent -> child), joints (dots), slot pivots (cyan crosses)
    and a label column on the right (bone names, leader lines to their joints)."""
    font = _font(10)
    layer = src.get_layer("rest")
    pose = src.rig.evaluate(None, 0.0)
    sc = src.char.scale
    joints = {b.name: (pose.bones[b.name][4] * sc, pose.bones[b.name][5] * sc) for b in src.char.bones}
    opts = RenderOptions(label=True)
    lo, hi = src.layer_bounds_union([layer], opts)
    pts = np.array(list(joints.values()))
    lo = np.minimum(lo, pts.min(0))
    hi = np.maximum(hi, pts.max(0))
    span = np.maximum(hi - lo, 1.0)
    label_w = 130 if labels else 0
    s = min(1.0, (max_w - label_w - 2 * opts.margin) / span[0], (max_h - 2 * opts.margin - 20) / span[1])
    top = opts.margin + 18
    M = np.array([[s, 0, opts.margin - lo[0] * s], [0, s, top - lo[1] * s], [0, 0, 1.0]])
    W = int(math.ceil(span[0] * s)) + 2 * opts.margin + label_w
    H = int(math.ceil(span[1] * s)) + top + opts.margin
    view = View(W + W % 2, H + H % 2, M, s)
    img = src.render_frame([layer], 0, view, RenderOptions(scale=s, label=True),
                           note=None).convert("RGB")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 17], fill=(52, 54, 64))
    d.text((6, 3), "rest pose: bones orange, joints dots, slot pivots cyan", fill=(235, 235, 235), font=font)

    def px(x, y):
        v = M @ np.array([x, y, 1.0])
        return float(v[0]), float(v[1])

    for b in src.char.bones:
        p = px(*joints[b.name])
        if b.parent is not None:
            d.line([px(*joints[b.parent]), p], fill=(255, 150, 40), width=2)
    for b in src.char.bones:
        p = px(*joints[b.name])
        d.ellipse([p[0] - 3, p[1] - 3, p[0] + 3, p[1] + 3], fill=(255, 150, 40), outline=(0, 0, 0))
    for st in pose.slots:
        p = px(st.matrix[4] * sc, st.matrix[5] * sc)
        d.line([p[0] - 5, p[1], p[0] + 5, p[1]], fill=(0, 255, 255))
        d.line([p[0], p[1] - 5, p[0], p[1] + 5], fill=(0, 255, 255))
    if labels:
        x_col = W - label_w + 18
        items = sorted(((px(*joints[b.name]), b.name) for b in src.char.bones), key=lambda t: t[0][1])
        y_next = 20.0
        for (jx, jy), name in items:
            ly = max(jy, y_next)
            y_next = ly + 11
            d.line([(jx, jy), (x_col - 3, ly)], fill=(120, 110, 90), width=1)
            d.text((x_col, ly - 6), name, fill=(255, 210, 160), font=font)
    return img
