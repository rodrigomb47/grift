"""Preview renderer for Griftlands anim banks.

Composes anim frames from build symbols + atlas + per-element matrices
(see :mod:`griftanim.scene` for the conventions) and writes PNG frames, a
contact sheet, an animated GIF and an MP4 (ffmpeg).

Rendering details:

* Quads are drawn back to front.  ``element_order="front_first"`` (default) treats element 0
  as the front-most (INFERRED in FORMAT.md 5.2); ``"back_first"`` the opposite.
* The atlas region is mapped onto the quad with an affine transform
  (Pillow, bilinear) in premultiplied alpha, then composited "over" in float32.
  Regions drawn much smaller than their texel size are pre-shrunk with a box
  filter first, so minified previews do not alias.
* Colour transforms are applied per element on straight RGBA (Flash
  semantics, mult then add, RGBA order), composed through nested anims.
* Facing: the format has no facing; the game x-flips at runtime
  (``AnimController:SetXFlip``).  ``flip=True`` applies ``diag(-1, 1)`` at the root.
* Guides: a ground line at y = 0 (root origin), an origin cross, optional stored
  frame bbox (red) - all in the same y-down root space as the data.
"""
from __future__ import annotations

import math
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .animzip import AnimBank
from .binformat import Anim
from .scene import ColourXform, DrawItem, Scene

__all__ = ["RenderOptions", "Renderer", "RenderResult", "contact_sheet", "save_gif",
           "save_mp4", "save_frames", "render_to_files"]


@dataclass
class RenderOptions:
    scale: float | None = None          # output px per build unit; None = fit max_size
    max_size: int = 900                 # used when scale is None (never upscales past 1:1)
    margin: int = 24                    # px around the content
    flip: bool = False                  # runtime x-flip (facing the other way)
    background: tuple[int, int, int] | None = (52, 54, 64)   # None = transparent
    ground: bool = True                 # horizontal line at y = 0
    origin: bool = True                 # cross at (0, 0)
    bbox: bool = False                  # stored frame bbox of the first layer
    quads: bool = False                 # outline every quad (debug)
    label: bool = True                  # anim name / frame index text
    minify_threshold: float = 0.6       # pre-shrink sprites drawn below this scale


@dataclass
class View:
    width: int
    height: int
    matrix: np.ndarray                  # root space -> canvas px (3x3)
    scale: float


@dataclass
class RenderResult:
    frames: list[Image.Image]
    fps: float
    view: View
    layers: list[str]
    warnings: list[str] = field(default_factory=list)
    indices: list[int] = field(default_factory=list)     # anim frame number of each rendered frame


def _font(size: int = 13):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                   # very old Pillow
        return ImageFont.load_default()


class Renderer:
    """Renders anims of ``anim_bank``; symbols/atlases come from ``build_bank``
    (defaults to the same bank - pass another bank to preview a shared anim
    set on a different build)."""

    def __init__(self, anim_bank: AnimBank, build_bank: AnimBank | None = None,
                 element_order: str = "front_first"):
        self.anim_bank = anim_bank
        self.build_bank = build_bank or anim_bank
        if anim_bank.anims is None:
            raise ValueError(f"{anim_bank.source or 'bank'} has no anim.bin")
        self.element_order = element_order
        self.scene = Scene(anim_bank.anims, self.build_bank.build, element_order=element_order)
        self._atlases: dict[int, Image.Image] = {}
        self._sprites: dict[tuple, tuple[Image.Image, float, float]] = {}

    # ---- resources
    def _atlas(self, index: int) -> Image.Image | None:
        if index not in self._atlases:
            build = self.build_bank.build
            name = build.materials[index] if build and 0 <= index < len(build.materials) else None
            tex = self.build_bank.textures.get(name) if name else None
            if tex is None:
                self.scene._warn(f"material #{index} ({name}) missing; drawing placeholder boxes")
                self._atlases[index] = None
            else:
                self._atlases[index] = tex.to_image()
        return self._atlases[index]

    def _sprite(self, it: DrawItem, shrink: float):
        """Colour-transformed, premultiplied ('RGBa') crop of the item's atlas
        region (or of ``it.image``), optionally pre-shrunk.  Returns (image, crop_w,
        crop_h) where crop_w/h are the unshrunk crop size (for the UV mapping)."""
        bf = it.frame
        if it.image is not None:
            key = ("img", id(it.image), it.colour.mult, it.colour.add, round(shrink, 3))
            crop_arr = it.image
        else:
            atlas = self._atlas(bf.image_index)
            if atlas is None:
                return None
            AW, AH = atlas.size
            box = (int(round(bf.u0 * AW)), int(round(bf.v0 * AH)),
                   int(round(bf.u1 * AW)), int(round(bf.v1 * AH)))
            if box[2] <= box[0] or box[3] <= box[1]:
                return None
            key = (bf.image_index, box, it.colour.mult, it.colour.add, round(shrink, 3))
            crop_arr = None
        hit = self._sprites.get(key)
        if hit is not None:
            return hit
        crop = Image.fromarray(crop_arr, "RGBA") if crop_arr is not None else atlas.crop(box)
        cw, ch = crop.size
        arr = np.asarray(crop, dtype=np.float32) / 255.0
        if not it.colour.is_identity:
            arr = np.clip(arr * np.array(it.colour.mult, np.float32) +
                          np.array(it.colour.add, np.float32), 0.0, 1.0)
        arr[..., :3] *= arr[..., 3:4]                         # premultiply
        img = Image.fromarray(np.rint(arr * 255).astype(np.uint8), "RGBa")
        if shrink < 1.0:
            nw, nh = max(1, int(round(cw * shrink))), max(1, int(round(ch * shrink)))
            img = img.resize((nw, nh), Image.Resampling.BOX)
        if len(self._sprites) > 512:
            self._sprites.clear()
        self._sprites[key] = (img, cw, ch)
        return self._sprites[key]

    # ---- layout
    def root_matrix(self, opts: RenderOptions) -> np.ndarray:
        return np.diag([-1.0 if opts.flip else 1.0, 1.0, 1.0])

    # ---- layer access (overridden by renderers that do not read anim.bin, e.g. the source rig)
    def get_layer(self, name: str):
        return self.scene.get_anim(name)

    def layer_items(self, layer, k: int) -> list[DrawItem]:
        return self.scene.items(layer, k)

    def layer_bounds(self, layer, frames, root: np.ndarray):
        return self.scene.bounds(layer, frames, root)

    def layer_bounds_union(self, layers, opts: RenderOptions, frames: Sequence[int] | None = None):
        """(lo, hi) root-space bounds of the layers over the frames, including the origin."""
        root = self.root_matrix(opts)
        lo, hi = np.array([0.0, 0.0]), np.array([0.0, 0.0])
        for a in layers:
            ks = range(len(a.frames)) if frames is None else [min(k, len(a.frames) - 1) for k in frames]
            b = self.layer_bounds(a, ks, root)
            if b is not None:
                lo = np.minimum(lo, b[:2])
                hi = np.maximum(hi, b[2:])
        return lo, hi

    def make_view(self, layers: Sequence[Anim], opts: RenderOptions,
                  frames: Sequence[int] | None = None) -> View:
        root = self.root_matrix(opts)
        lo, hi = np.array([0.0, 0.0]), np.array([0.0, 0.0])   # always include the origin
        for a in layers:
            ks = range(len(a.frames)) if frames is None else [min(k, len(a.frames) - 1) for k in frames]
            b = self.layer_bounds(a, ks, root)
            if b is not None:
                lo = np.minimum(lo, b[:2])
                hi = np.maximum(hi, b[2:])
        span = np.maximum(hi - lo, 1.0)
        label_h = 18 if opts.label else 0
        if opts.scale is not None:
            s = float(opts.scale)
        else:                                                 # fit inside max_size (1 px slack for even sizes)
            avail_w = max(1, opts.max_size - 2 * opts.margin - 1)
            avail_h = max(1, opts.max_size - 2 * opts.margin - label_h - 1)
            s = min(1.0, avail_w / float(span[0]), avail_h / float(span[1]))
        w = int(math.ceil(span[0] * s)) + 2 * opts.margin
        h = int(math.ceil(span[1] * s)) + 2 * opts.margin + (18 if opts.label else 0)
        w += w % 2
        h += h % 2                                            # even sizes for yuv420p video
        top = opts.margin + (18 if opts.label else 0)
        M = np.array([[s, 0, opts.margin - lo[0] * s], [0, s, top - lo[1] * s], [0, 0, 1.0]]) @ root
        return View(w, h, M, s)

    # ---- drawing
    def _draw_item(self, canvas: np.ndarray, it: DrawItem, view: View, opts: RenderOptions,
                   dbg: list) -> None:
        bf = it.frame
        F = view.matrix @ it.matrix                          # symbol space -> canvas px
        det = F[0, 0] * F[1, 1] - F[0, 1] * F[1, 0]
        if abs(det) < 1e-9:
            return
        corners = (F @ np.array([[bf.rect[0], bf.rect[2], bf.rect[2], bf.rect[0]],
                                 [bf.rect[1], bf.rect[1], bf.rect[3], bf.rect[3]],
                                 [1, 1, 1, 1]], dtype=np.float64))[:2].T
        if opts.quads:
            dbg.append(corners)
        H, W = canvas.shape[:2]
        x0 = max(0, int(math.floor(corners[:, 0].min())))
        y0 = max(0, int(math.floor(corners[:, 1].min())))
        x1 = min(W, int(math.ceil(corners[:, 0].max())) + 1)
        y1 = min(H, int(math.ceil(corners[:, 1].max())) + 1)
        if x1 <= x0 or y1 <= y0:
            return
        # canvas px per texel, to decide whether to pre-shrink the sprite
        if it.image is not None:
            tex_w, tex_h = float(it.image.shape[1]), float(it.image.shape[0])
        else:
            atlas = self._atlas(bf.image_index)
            if atlas is None:
                dbg.append(corners)
                return
            AW, AH = atlas.size
            tex_w = max(1e-6, (bf.u1 - bf.u0) * AW)
            tex_h = max(1e-6, (bf.v1 - bf.v0) * AH)
        px_per_texel = math.sqrt(abs(det) * (bf.w / tex_w) * (bf.h / tex_h))
        shrink = 1.0
        if px_per_texel < opts.minify_threshold:
            shrink = max(1 / 32, min(1.0, 2 ** math.ceil(math.log2(px_per_texel * 1.5))))
        spr = self._sprite(it, shrink)
        if spr is None:
            return
        img, cw, ch = spr
        sw, sh = img.size
        # sprite px -> symbol space: crop spans the rect exactly
        L = np.array([[bf.w / sw, 0, bf.rect[0]], [0, bf.h / sh, bf.rect[1]], [0, 0, 1.0]])
        inv = np.linalg.inv(F @ L) @ np.array([[1, 0, x0], [0, 1, y0], [0, 0, 1.0]])
        layer = img.transform((x1 - x0, y1 - y0), Image.Transform.AFFINE,
                              tuple(inv[:2].ravel()), resample=Image.Resampling.BILINEAR)
        src = np.asarray(layer, dtype=np.float32) * (1.0 / 255.0)
        dst = canvas[y0:y1, x0:x1]
        dst *= 1.0 - src[..., 3:4]
        dst += src

    def _background(self, view: View, opts: RenderOptions) -> np.ndarray:
        H, W = view.height, view.width
        canvas = np.zeros((H, W, 4), np.float32)
        if opts.background is not None:
            canvas[..., :3] = np.array(opts.background, np.float32) / 255.0
            canvas[..., 3] = 1.0
        if opts.ground:
            gy = view.matrix[1, 2]                           # canvas y of root y = 0
            iy = int(round(gy))
            if 0 <= iy < H:
                line = np.array([0.55, 0.62, 0.45, 1.0], np.float32)
                canvas[iy, :] = line
                below = slice(iy + 1, H)
                if opts.background is not None:
                    canvas[below, :, :3] *= 0.85             # darker "floor" below y = 0
        return canvas

    def render_frame(self, layers: Sequence[Anim], k: int, view: View,
                     opts: RenderOptions, note: str | None = None) -> Image.Image:
        canvas = self._background(view, opts)
        dbg: list = []
        for a in layers:
            kk = min(k, len(a.frames) - 1)
            for it in self.layer_items(a, kk):
                # item matrices are in unflipped root space; view.matrix carries the flip
                self._draw_item(canvas, it, view, opts, dbg)
        if opts.background is not None:
            out = Image.fromarray(np.rint(np.clip(canvas[..., :3], 0, 1) * 255).astype(np.uint8), "RGB")
        else:
            a = canvas[..., 3:4]
            rgb = np.where(a > 0, canvas[..., :3] / np.maximum(a, 1e-6), 0)
            out = Image.fromarray(np.rint(np.clip(np.concatenate([rgb, a], -1), 0, 1) * 255)
                                  .astype(np.uint8), "RGBA")
        d = ImageDraw.Draw(out)
        for c in dbg:
            d.polygon([tuple(p) for p in c], outline=(255, 0, 255))
        if opts.bbox and layers:
            fr = layers[0].frame(k)
            if fr.bbox is not None and fr.bbox[2] > 0:
                bx, by, bw, bh = fr.bbox
                pts = view.matrix @ np.array([[bx - bw / 2, bx + bw / 2], [by - bh / 2, by + bh / 2], [1, 1]])
                xs, ys = sorted(pts[0]), sorted(pts[1])
                d.rectangle([xs[0], ys[0], xs[1], ys[1]], outline=(255, 70, 70), width=1)
        if opts.origin:
            ox, oy = view.matrix[0, 2], view.matrix[1, 2]
            d.line([ox - 9, oy, ox + 9, oy], fill=(0, 255, 255), width=1)
            d.line([ox, oy - 9, ox, oy + 9], fill=(0, 255, 255), width=1)
        if opts.label:
            n = max(len(a.frames) for a in layers) if layers else 0
            txt = (f"{' + '.join(a.name for a in layers)}   frame {k}/{n - 1}   "
                   f"{'flipped' if opts.flip else 'as authored'}   scale {view.scale:.3g}")
            d.text((6, 3), txt, fill=(235, 235, 235), font=_font())
        if note and opts.label:
            d.text((6, 19), note, fill=(255, 220, 60), font=_font())
        return out

    def render(self, anim_names: Sequence[str], opts: RenderOptions | None = None,
               frames: Sequence[int] | None = None, notes: dict[int, str] | None = None,
               view: View | None = None) -> RenderResult:
        """Render ``anim_names`` stacked (first = back) at the same frame index.
        ``notes`` = {frame: text} drawn under the label (e.g. event names);
        ``view`` = reuse a fixed view (e.g. to compare two renderers pixel by pixel)."""
        opts = opts or RenderOptions()
        layers = [self.get_layer(n) for n in anim_names]
        if not layers or not any(a.frames for a in layers):
            raise ValueError("nothing to render (no frames)")
        layers = [a for a in layers if a.frames]
        n = max(len(a.frames) for a in layers)
        ks = list(range(n)) if frames is None else [k for k in frames if 0 <= k < n]
        view = view or self.make_view(layers, opts)
        notes = notes or {}
        imgs = [self.render_frame(layers, k, view, opts, notes.get(k)) for k in ks]
        return RenderResult(imgs, layers[0].frame_rate or 30.0, view, [a.name for a in layers],
                            list(self.scene.warnings), ks)


# --------------------------------------------------------------------------
# outputs
# --------------------------------------------------------------------------
def _flatten(img: Image.Image, bg=(52, 54, 64)) -> Image.Image:
    if img.mode == "RGB":
        return img
    base = Image.new("RGBA", img.size, bg + (255,))
    base.alpha_composite(img.convert("RGBA"))
    return base.convert("RGB")


def save_frames(frames: Sequence[Image.Image], out_dir, prefix: str = "frame",
                indices: Sequence[int] | None = None) -> list[Path]:
    """Write ``<prefix>_NNNN.png``; NNNN = the anim frame number (``indices``) or the position."""
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, f in zip(indices if indices is not None else range(len(frames)), frames):
        p = d / f"{prefix}_{i:04d}.png"
        f.save(p, compress_level=3)
        paths.append(p)
    return paths


def contact_sheet(frames: Sequence[Image.Image], max_frames: int = 36, thumb: int = 300,
                  cols: int | None = None, title: str = "", indices: Sequence[int] | None = None
                  ) -> Image.Image:
    """Grid of (evenly sampled) frames with their frame numbers."""
    n = len(frames)
    idx = list(range(n)) if n <= max_frames else \
        sorted({int(round(i * (n - 1) / (max_frames - 1))) for i in range(max_frames)})
    labels = list(indices) if indices is not None else list(range(n))
    w, h = frames[0].size
    s = min(1.0, thumb / max(w, h))
    tw, th = max(1, int(w * s)), max(1, int(h * s))
    cols = cols or max(1, min(len(idx), int(math.ceil(math.sqrt(len(idx) * th / tw)))))
    rows = int(math.ceil(len(idx) / cols))
    head = 22 if title else 0
    sheet = Image.new("RGB", (cols * (tw + 4) + 4, rows * (th + 18) + 4 + head), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    font = _font(12)
    if title:
        d.text((6, 4), title, fill=(240, 240, 240), font=_font(14))
    for j, i in enumerate(idx):
        r, c = divmod(j, cols)
        x, y = 4 + c * (tw + 4), head + 4 + r * (th + 18)
        sheet.paste(_flatten(frames[i]).resize((tw, th), Image.Resampling.LANCZOS), (x, y + 16))
        d.text((x + 2, y + 1), f"#{labels[i]}", fill=(200, 200, 200), font=font)
    return sheet


def save_gif(frames: Sequence[Image.Image], path, fps: float = 30.0, max_size: int | None = 640) -> Path:
    imgs = [_flatten(f) for f in frames]
    if max_size and max(imgs[0].size) > max_size:
        s = max_size / max(imgs[0].size)
        size = (max(1, int(imgs[0].width * s)), max(1, int(imgs[0].height * s)))
        imgs = [i.resize(size, Image.Resampling.LANCZOS) for i in imgs]
    pal = [i.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for i in imgs]
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    dur = max(20, int(round(1000.0 / fps)))
    pal[0].save(p, save_all=True, append_images=pal[1:], duration=dur, loop=0, disposal=1, optimize=False)
    return p


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def save_mp4(frames: Sequence[Image.Image], path, fps: float = 30.0, crf: int = 18) -> Path:
    """H.264 (yuv420p) via ffmpeg reading raw RGB frames from a pipe."""
    exe = shutil.which("ffmpeg")
    if exe is None:
        raise RuntimeError("ffmpeg not found")
    imgs = [_flatten(f) for f in frames]
    w, h = imgs[0].size
    w2, h2 = w + (w % 2), h + (h % 2)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w2}x{h2}", "-r", f"{fps:g}", "-i", "-", "-c:v", "libx264",
           "-pix_fmt", "yuv420p", "-crf", str(crf), "-movflags", "+faststart", str(p)]
    data = bytearray()
    for im in imgs:
        if (w2, h2) != im.size:
            pad = Image.new("RGB", (w2, h2), (0, 0, 0))
            pad.paste(im, (0, 0))
            im = pad
        data += im.tobytes()
    res = subprocess.run(cmd, input=bytes(data), capture_output=True)
    if res.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + res.stderr.decode(errors="replace")[:500])
    return p


def render_to_files(renderer: Renderer, anim_names: Sequence[str], out_dir,
                    opts: RenderOptions | None = None, formats: Sequence[str] = ("png", "sheet", "gif", "mp4"),
                    frames: Sequence[int] | None = None, stem: str | None = None,
                    notes: dict[int, str] | None = None) -> dict:
    """Render and write the requested outputs.  Returns {kind: path(s)} plus warnings."""
    res = renderer.render(anim_names, opts, frames, notes)
    stem = stem or "+".join(anim_names).replace(" ", "_").replace("/", "_")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: dict = {"frames": len(res.frames), "fps": res.fps,
                     "size": [res.view.width, res.view.height], "warnings": res.warnings}
    idx = list(res.indices) if res.indices else list(range(len(res.frames)))   # out-of-range frames dropped
    if "png" in formats:
        written["png"] = [str(p) for p in save_frames(res.frames, out / f"{stem}_frames", stem, idx)]
    if "sheet" in formats:
        p = out / f"{stem}_sheet.png"
        contact_sheet(res.frames, title=f"{' + '.join(res.layers)}  ({len(res.frames)} frames @ {res.fps:g} fps)",
                      indices=idx).save(p)
        written["sheet"] = str(p)
    if "gif" in formats:
        written["gif"] = str(save_gif(res.frames, out / f"{stem}.gif", res.fps))
    if "mp4" in formats:
        if ffmpeg_available():
            written["mp4"] = str(save_mp4(res.frames, out / f"{stem}.mp4", res.fps))
        else:
            written["warnings"].append("ffmpeg not found: mp4 skipped")
    return written
