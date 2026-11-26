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
from .bake import Rig, element_matrix, pose_anim
from .binformat import AnimFile, BuildFrame, BuildSymbol
from .character import AnimDef, Character
from .render import RenderOptions, Renderer, View, _font, contact_sheet, save_gif
from .scene import ColourXform, DrawItem, Scene, quad_corners

__all__ = ["SourceRenderer", "write_anim_previews", "rest_pose_image", "common_scale",
           "sheet_for", "event_notes", "pose_report", "format_pose_report", "preview_names"]


class _NoBBox:
    bbox = None


class _SourceLayer:
    """Anim adapter with the attributes the Renderer reads (name, frames, frame_rate, frame()).
    ``start`` offsets the rig time (exported segments of a longer authored anim)."""

    def __init__(self, name: str, anim: AnimDef | None, start: int = 0, count: int | None = None):
        self.name = name
        self.anim = anim
        self.start = start
        self.frames = list(range(count if count is not None else (anim.frames if anim else 1)))
        self.frame_rate = anim.fps if anim else 30.0

    def frame(self, k):
        return _NoBBox()


class SourceRenderer(Renderer):
    """Renders a :class:`Character` from its rig and part rasters (no bank involved)."""

    def __init__(self, char: Character, rasters: dict[tuple[str, int], Raster], rig: Rig | None = None):
        self.char = char
        self.rasters = rasters
        self.rig = rig or Rig(char)
        self.element_order = char.element_order      # what the matching bank uses (source draws by z)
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
        """``rest``, an exported name (anim, segment or alias), or an authored anim's own name (all
        of its frames, also for anims exported as segments)."""
        if name == "rest":
            return _SourceLayer("rest", None)
        if name.endswith(WHOLE):                       # the whole authored action of a segmented anim
            a = self.char.anims.get(name[:-len(WHOLE)])
            if a is None:
                raise KeyError(f"no authored anim {name[:-len(WHOLE)]!r}")
            return _SourceLayer(name, a)
        hit = self.char.resolve_export(name)
        if hit is not None:
            a, start, count = hit
            return _SourceLayer(name, a, start, count)
        a = self.char.anims.get(name)
        if a is not None:
            return _SourceLayer(name, a)
        raise KeyError(f"no anim named {name!r}; have {self.char.export_names()}")

    def layer_items(self, layer, k: int) -> list[DrawItem]:
        pose = self.rig.evaluate(layer.anim, float(k + getattr(layer, "start", 0)))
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
def event_notes(anim: AnimDef | None, start: int = 0, count: int | None = None) -> dict[int, str]:
    """{frame: "EVENT: a, b"} for the frames of ``anim`` (rebased to ``start`` for segments)."""
    notes: dict[int, list[str]] = {}
    end = start + (count if count is not None else (anim.frames if anim else 0))
    for f, n in (anim.events if anim else []):
        if start <= f < end:
            notes.setdefault(f - start, []).append(n)
    for f, b, an, pl in (anim.spawns if anim else []):
        if start <= f < end:
            notes.setdefault(f - start, []).append(f"spawn {b}:{an}" + (f" ({pl})" if pl != "front" else ""))
    return {f: "EVENT: " + ", ".join(v) for f, v in notes.items()}


WHOLE = "@all"      # "attack@all" = every frame of the authored anim "attack" (whose segments are exported)


def resolve_anim(char: Character, name: str) -> tuple[AnimDef, int]:
    """Exported name (anim, segment, alias), ``<authored>@all``, or an authored anim name that is not
    also an exported name -> (anim definition, start frame)."""
    if name.endswith(WHOLE) and name[:-len(WHOLE)] in char.anims:
        return char.anims[name[:-len(WHOLE)]], 0
    hit = char.resolve_export(name)
    if hit is not None:
        return hit[0], hit[1]
    if name in char.anims:
        return char.anims[name], 0
    raise KeyError(f"no anim {name!r}; have {sorted(set(char.export_names()) | set(char.anims))}")


def preview_names(char: Character) -> list[str]:
    """The exported anim names worth a preview: every anim and segment, no aliases."""
    return [name for a in char.anims.values() for name, *_ in a.exported()]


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
    names = list(names if names is not None else preview_names(char))
    base = RenderOptions(max_size=max(max_w, max_h))
    s = scale if scale is not None else common_scale(renderer, names, base, max_w, max_h)
    opts = RenderOptions(scale=s, max_size=max(max_w, max_h))
    written: dict = {}
    for name in names:
        hit = None if name.endswith(WHOLE) else char.resolve_export(name)
        if hit is not None:
            anim, start, count = hit
        else:                                   # an authored anim rendered whole (source renderer)
            anim, start, count = char.anims.get(name[:-len(WHOLE)] if name.endswith(WHOLE) else name), 0, None
        seg = None if hit is None else next((g for g in anim.segments if g.name == name), None)
        stem = name[:-len(WHOLE)] + "_whole" if name.endswith(WHOLE) else name
        res = renderer.render([name], opts, notes=event_notes(anim, start, count))
        info: dict = {"frames": len(res.frames), "size": [res.view.width, res.view.height],
                      "scale": round(s, 4)}
        if "gif" in formats:
            p = out / f"{stem}.gif"
            limit = max(res.view.width, res.view.height)
            while True:
                save_gif(res.frames, p, res.fps, max_size=limit)
                if p.stat().st_size <= gif_max_bytes or limit <= 120:
                    break
                limit = int(limit * 0.8)
            info["gif"] = str(p)
            info["gif_bytes"] = p.stat().st_size
        if "sheet" in formats:
            p = out / f"{stem}_sheet.png"
            looped = seg.loop if seg is not None else (anim.loop if anim else False)
            loop = " loop" if looped else ""
            end = start + (count if count is not None else (anim.frames if anim else 0))
            evs = {n: f - start for f, n in (anim.events if anim else []) if start <= f < end}
            ev = f"  events {evs}" if evs else ""
            if seg is not None:
                ev += f"  [segment {seg.start}-{seg.end} of {anim.name}]"
            title = (f"{anim.name} (whole action, source rig; exported as "
                     f"{', '.join(g.name for g in anim.segments)})" if name.endswith(WHOLE) else name)
            sheet_for(res.frames, f"{title}: {len(res.frames)} frames @ {res.fps:g} fps{loop}{ev}",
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


# --------------------------------------------------------------------------
# numeric pose inspection (ground contact, prop placement) - `griftanim inspect`
# --------------------------------------------------------------------------
def pose_report(char: Character, rasters: dict[tuple[str, int], Raster], rig: Rig | None = None,
                anim: str | None = None, t: float = 0.0, pose: str | None = None,
                ink_alpha: int = 128) -> dict:
    """Numbers for one rig state, in RIG units (+y down, ground = y 0):

    * every bone's world origin, rotation (angle of its local +x axis, + = clockwise) and scale;
    * every drawn slot (front to back) with its frame, z, alpha and the extent of its INK
      (pixels with alpha >= ``ink_alpha``, so the 4 px pad and soft edges are ignored):
      ``bottom`` is the lowest point; > 0 means below the ground line.

    Evaluates ``anim`` at frame ``t``, or the pose ``pose`` alone, or the rest pose."""
    rig = rig or Rig(char)
    if pose is not None:
        what, state = f"pose {pose!r}", rig.evaluate(pose_anim(char, pose), 0.0)
    elif anim is not None:
        a, start = resolve_anim(char, anim)
        what, state = f"anim {anim!r} frame {t:g}", rig.evaluate(a, t + start)
    else:
        what, state = "rest pose", rig.evaluate(None, 0.0)
    bones = {}
    for b in char.bones:
        m = state.bones[b.name]
        sx = math.hypot(m[0], m[1])
        det = m[0] * m[3] - m[1] * m[2]
        bones[b.name] = {"x": m[4], "y": m[5], "rot": math.degrees(math.atan2(m[1], m[0])),
                         "sx": sx, "sy": det / sx if sx else 0.0}
    slots = []
    for order, st in enumerate(state.slots):
        part = char.parts[st.part]
        e = {"slot": st.name, "part": st.part, "frame": part.frames[st.frame].name, "element": order,
             "z": st.z, "alpha": st.mult[3]}
        r = rasters.get((st.part, st.frame))
        ys, xs = (np.nonzero(r.rgba[..., 3] >= ink_alpha) if r is not None and not r.blank
                  else (np.array([]), np.array([])))
        if len(xs) == 0:
            e["blank"] = True
        else:
            k = r.texel_scale * char.scale              # texels per rig unit
            # all four corners of every inked texel, in symbol space (rig units)
            px = np.concatenate([xs, xs + 1, xs, xs + 1]).astype(np.float64)
            py = np.concatenate([ys, ys, ys + 1, ys + 1]).astype(np.float64)
            px, py = (px - r.pivot[0]) / k, (py - r.pivot[1]) / k
            a, b, c, d, tx, ty = st.matrix
            wx, wy = a * px + c * py + tx, b * px + d * py + ty
            e.update(x0=float(wx.min()), x1=float(wx.max()), top=float(wy.min()), bottom=float(wy.max()))
        slots.append(e)
    inked = [e for e in slots if not e.get("blank")]
    lowest = max(inked, key=lambda e: e["bottom"]) if inked else None
    return {"character": char.id, "what": what, "bones": bones, "slots": slots,
            "lowest": None if lowest is None else {"slot": lowest["slot"], "y": lowest["bottom"]},
            "bounds": None if not inked else [min(e["x0"] for e in inked), min(e["top"] for e in inked),
                                              max(e["x1"] for e in inked), max(e["bottom"] for e in inked)]}


def format_pose_report(rep: dict, ground_tol: float = 4.0) -> str:
    """Plain-text table of :func:`pose_report` (what ``griftanim inspect`` prints)."""
    lines = [f"{rep['character']}: {rep['what']}  (rig units, +y down, ground y = 0, rot + = clockwise)",
             "bones:", f"  {'name':16} {'x':>8} {'y':>8} {'rot':>8} {'sx':>6} {'sy':>6}"]
    for n, b in rep["bones"].items():
        lines.append(f"  {n:16} {b['x']:8.1f} {b['y']:8.1f} {b['rot']:8.1f} {b['sx']:6.2f} {b['sy']:6.2f}")
    lines += ["slots, front to back (ink extent):",
              f"  {'slot':16} {'frame':12} {'z':>5} {'alpha':>5} {'x0':>8} {'x1':>8} {'top':>8} {'bottom':>8}"]
    for e in rep["slots"]:
        if e.get("blank"):
            lines.append(f"  {e['slot']:16} {e['frame']:12} {e['z']:5g} {e['alpha']:5.2f}  (blank)")
            continue
        note = f"  <- {e['bottom']:.1f} below ground" if e["bottom"] > ground_tol else ""
        lines.append(f"  {e['slot']:16} {e['frame']:12} {e['z']:5g} {e['alpha']:5.2f} {e['x0']:8.1f} "
                     f"{e['x1']:8.1f} {e['top']:8.1f} {e['bottom']:8.1f}{note}")
    if rep["lowest"]:
        lo = rep["lowest"]
        x0, y0, x1, y1 = rep["bounds"]
        lines.append(f"lowest ink: {lo['slot']} at y = {lo['y']:.1f}; ink bounds x {x0:.1f}..{x1:.1f}, "
                     f"y {y0:.1f}..{y1:.1f} (height {y1 - y0:.1f})")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# portrait PNG (`griftanim portrait`): for DemocraticRace-style custom_portrait patches
# --------------------------------------------------------------------------
def _bone_group(char: Character, root_bone: str) -> set[str]:
    out = {root_bone}
    for b in char.bones:                               # parents come first
        if b.parent in out:
            out.add(b.name)
    return out


def portrait_image(char: Character, anim: str | None = None, frame: float = 0.0, pose: str | None = None,
                   size: int = 600, crop: str = "bust", flip: bool = False, head_bone: str = "head",
                   background=None) -> Image.Image:
    """A ``size`` x ``size`` RGBA portrait rendered straight from the source rig.

    The parts are re-rasterised at the density the portrait needs (vector SVG art stays sharp), so
    this is independent of the bank's ``texture_scale``.  ``crop``: ``"head"`` (head and hair, 1.3x
    margin) or ``"bust"`` (head plus shoulders: the framing of DemocraticRace's 600x600
    ``hesh_portrait.png``).  ``flip`` mirrors it (portrait widgets may expect the other facing; OPEN).
    Framing comes from the ink of the skull slot (``qa.head_slot``, default ``head``; hair tails
    would skew it), or of every slot on ``head_bone`` when there is no such slot."""
    import copy

    from .atlas import rasterize_character
    from .qa import ink_hull
    rig0 = Rig(char)
    if pose is not None:
        a_def, t = pose_anim(char, pose), 0.0
    elif anim is not None:
        a_def, start = resolve_anim(char, anim)
        t = frame + start
    else:
        a_def, t = None, 0.0
    from .atlas import rasterize_frame
    head_slot = char.qa.get("head_slot") or "head"
    use = {head_slot} if head_slot in char.slot_names else {s.name for s in char.slots if s.bone == head_bone}
    state = rig0.evaluate(a_def, t)
    # framing from the skull's ink at the bank's own density (cheap), in build units
    lo, hi = np.array([np.inf, np.inf]), np.array([-np.inf, -np.inf])
    for st in state.slots:
        if st.name not in use:
            continue
        r = rasterize_frame(char, char.parts[st.part], st.frame)
        h = ink_hull(r, char)
        if h is None:
            continue
        m = element_matrix(char, st.matrix)
        sc = char.scale
        pts = np.stack([m[0] * h[:, 0] * sc + m[2] * h[:, 1] * sc + m[4],
                        m[1] * h[:, 0] * sc + m[3] * h[:, 1] * sc + m[5]], 1)
        lo, hi = np.minimum(lo, pts.min(0)), np.maximum(hi, pts.max(0))
    if not np.isfinite(lo).all():
        raise ValueError(f"no ink found on bone {head_bone!r} or its children")
    hw, hh = hi - lo
    cx = (lo[0] + hi[0]) / 2
    if crop == "head":
        side = 1.9 * max(hw, hh)
        top = (lo[1] + hi[1]) / 2 - side * 0.55
    elif crop == "bust":
        side = 3.1 * max(hh, hw)
        top = lo[1] - 0.16 * side
    else:
        raise ValueError("crop must be 'head' or 'bust'")
    left = cx - side / 2
    s = size / side                                    # px per build unit
    hi_char = copy.deepcopy(char)
    factor = max(1.0, s * 1.25 / char.texture_scale)   # re-rasterise ~1.25 texels per output px
    hi_char.texture_scale = char.texture_scale * factor
    for p in hi_char.parts.values():
        for f in p.frames:
            if f.texture_scale is not None:
                f.texture_scale *= factor
    rasters = rasterize_character(hi_char)
    sr = SourceRenderer(hi_char, rasters, Rig(hi_char))
    layer = _SourceLayer("portrait", a_def)
    view = View(size, size, np.array([[s, 0, -left * s], [0, s, -top * s], [0, 0, 1.0]]), s)
    opts = RenderOptions(scale=s, background=background, ground=False, origin=False, label=False)
    k = int(round(t))
    pose_layer = _SourceLayer("portrait", a_def, 0, max(1, k + 1))
    img = sr.render_frame([pose_layer if a_def is not None else layer], k if a_def is not None else 0,
                          view, opts)
    if flip:
        from PIL import ImageOps
        img = ImageOps.mirror(img)
    return img


# --------------------------------------------------------------------------
# body + FX-bank composites (the "spawn" key): what Lua is expected to show together
# --------------------------------------------------------------------------
TARGET_OFFSET = 360.0      # preview only: where a "target"-placed FX is drawn (build units, +x)


class _ComboLayer:
    def __init__(self, name: str, body_layer, spawns: list):
        self.name = name
        self.body = body_layer
        self.frames = body_layer.frames
        self.frame_rate = body_layer.frame_rate
        self.spawns = spawns                     # [(start frame, fx Renderer, fx layer, placement)]

    def frame(self, k):
        return _NoBBox()


class ComboRenderer(Renderer):
    """Draws a body layer (any renderer) with FX-bank anims spawned at given frames.  FX items keep
    their own bank's atlas (cropped per item).  Placement: "back" = behind the body, "front" = over it,
    "target" = over it, shifted by :data:`TARGET_OFFSET` (in game Lua puts it on the target)."""

    def __init__(self, body: Renderer):
        self.body = body
        self.anim_bank = None
        self.build_bank = None
        self.element_order = getattr(body, "element_order", "front_first")
        self.scene = Scene(AnimFile([]), None)
        self._atlases = {}
        self._sprites = {}
        self._crops: dict = {}

    def combo_layer(self, name: str, body_name: str, spawns: list) -> _ComboLayer:
        """``spawns`` = [(frame, fx Renderer, fx anim name, placement)]."""
        return _ComboLayer(name, self.body.get_layer(body_name),
                           [(f, r, r.get_layer(an), pl) for f, r, an, pl in spawns])

    def get_layer(self, layer):
        return layer

    def _fx_items(self, r: Renderer, layer, j: int, shift: float) -> list[DrawItem]:
        out = []
        for it in r.layer_items(layer, j):
            bf = it.frame
            key = (id(r), bf.image_index, bf.u0, bf.v0, bf.u1, bf.v1)
            crop = self._crops.get(key)
            if crop is None:
                atlas = r._atlas(bf.image_index)
                if atlas is None:
                    continue
                W, H = atlas.size
                box = (int(round(bf.u0 * W)), int(round(bf.v0 * H)), int(round(bf.u1 * W)), int(round(bf.v1 * H)))
                crop = np.asarray(atlas.crop(box).convert("RGBA")).copy()
                self._crops[key] = crop
            M = it.matrix if not shift else np.array([[1, 0, shift], [0, 1, 0], [0, 0, 1.0]]) @ it.matrix
            out.append(DrawItem(it.symbol, bf, M, it.colour, it.path, it.layer, crop))
        return out

    def layer_items(self, layer, k: int) -> list[DrawItem]:
        back, front = [], []
        for f0, r, fl, place in layer.spawns:
            j = k - f0
            if 0 <= j < len(fl.frames):
                items = self._fx_items(r, fl, j, TARGET_OFFSET if place == "target" else 0.0)
                (back if place == "back" else front).extend(items)
        return back + self.body.layer_items(layer.body, k) + front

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


def write_fx_composites(char: Character, body: Renderer, fx_zips: dict, out_dir, max_h: int = 600,
                        max_w: int = 800, gif_max_bytes: int = 2_000_000) -> dict:
    """``<anim>_fx.gif`` + sheet for every authored anim with ``spawn`` entries whose banks are in
    ``fx_zips`` ({bank id: zip path}).  Body frames come from ``body`` (whole authored actions are
    rendered as ``name@all``).  Returns {anim: info or {"skipped": reason}}."""
    from .animzip import AnimBank
    out = Path(out_dir)
    renderers: dict = {}
    done: dict = {}
    combo = ComboRenderer(body)
    for a in char.anims.values():
        if not a.spawns:
            continue
        missing = sorted({b for _, b, _, _ in a.spawns if b not in fx_zips or not Path(fx_zips[b]).exists()})
        if missing:
            done[a.name] = {"skipped": f"fx bank zip(s) not built: {', '.join(missing)} (pack them first)"}
            continue
        for b in {b for _, b, _, _ in a.spawns}:
            if b not in renderers:
                renderers[b] = Renderer(AnimBank.load(fx_zips[b]), element_order=body.element_order)
        body_name = a.name + WHOLE if a.segments else a.name
        try:
            layer = combo.combo_layer(f"{a.name}+fx", body_name,
                                      [(f, renderers[b], an, pl) for f, b, an, pl in a.spawns])
        except KeyError as exc:
            done[a.name] = {"skipped": str(exc)}
            continue
        opts0 = RenderOptions(max_size=max(max_w, max_h))
        lo, hi = combo.layer_bounds_union([layer], opts0)
        span = np.maximum(hi - lo, 1.0)
        s = max(0.01, min(1.0, (max_w - 50) / span[0], (max_h - 70) / span[1]))
        opts = RenderOptions(scale=s)
        notes = event_notes(a)
        res = combo.render([layer], opts, notes=notes)
        p = out / f"{a.name}_fx.gif"
        limit = max(res.view.width, res.view.height)
        while True:
            save_gif(res.frames, p, res.fps, max_size=limit)
            if p.stat().st_size <= gif_max_bytes or limit <= 120:
                break
            limit = int(limit * 0.8)
        ps = out / f"{a.name}_fx_sheet.png"
        sheet_for(res.frames, f"{a.name} + spawned FX ({', '.join(f'{an}@{f}' for f, _, an, _ in a.spawns)}): "
                              f"{len(res.frames)} frames", max_h=max_h).save(ps)
        done[a.name] = {"gif": str(p), "sheet": str(ps), "frames": len(res.frames)}
    return done
