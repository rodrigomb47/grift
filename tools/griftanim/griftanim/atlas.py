"""Part rasterisation, atlas packing and ``build.bin`` construction.

Pipeline per part frame (see docs/pipeline/AUTHORING.md, section "Parts"):

1. **Rasterise** the SVG (cairosvg) or PNG at ``px_per_file_unit = units * scale * texture_scale``
   (x ``supersample``, then box-filtered down in premultiplied alpha).  SVGs are rendered with
   their viewBox enlarged by a safety margin so strokes that poke out of the canvas survive.
   ``file.svg#id`` renders only that element (plus ``<defs>``-like resources).
2. **Trim** to the visible pixels (alpha > ``alpha_threshold``) and **pad** with ``pad`` (default 4)
   fully transparent pixels on every side - Klei's convention (FORMAT.md 4.3, TEX.md 10).  The 4 px pad
   also keeps every 4x4 DXT block that touches a part's ink inside that part's rectangle.
   Optional **paper grain** (``atlas.grain`` or a part's ``grain``; ART_STYLE 4): fills are multiplied
   by ``1 + n``, n = fine noise (blurred over ~1 px) + low-frequency blotches, seeded by the part name
   and frame so packs are deterministic.  Black lines stay black (0 x anything); glow-channel parts and
   fully transparent pixels get none.
3. Optional **bleed**: copy edge colours into the transparent pad (alpha stays 0) to avoid dark fringes
   under bilinear filtering.  Off by default: the shipped samples have RGB = 0 where alpha = 0 and
   our black outlines make fringes invisible.
4. **Pack** all rectangles (identical images share one) with MaxRects (best short side fit) into the
   smallest power-of-two page that holds them, at most ``max_size`` (4096, TEX.md 8); spill to
   ``atlas1.tex``, ... when needed (multi-atlas is legal in the format but untested in game).
5. **Build symbols**: one symbol per part, one frame entry per part frame (``frame_num = index``,
   ``duration = 1``); ``x, y`` = padded image centre relative to the pivot, ``w, h`` = padded size, in
   build units (texels / texture_scale); UVs normalised, v = 0 at the top (FORMAT.md 4.2).
"""
from __future__ import annotations

import hashlib
import io
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .binformat import BLANK_IMAGE, Build, BuildFrame, BuildSymbol
from .character import PIVOT_KEYWORDS, Character, CharacterError, Part, PartFrame

__all__ = ["Raster", "Placement", "AtlasResult", "rasterize_frame", "rasterize_character",
           "pack_rects", "build_atlas", "make_build", "atlas_preview", "parts_sheet", "AtlasError"]

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

#: SVG elements that never paint by themselves; kept when isolating "file.svg#id"
_RESOURCE_TAGS = {"defs", "style", "linearGradient", "radialGradient", "pattern", "clipPath", "mask",
                  "filter", "symbol", "marker", "title", "desc", "metadata", "font", "font-face"}


class AtlasError(CharacterError):
    pass


@dataclass
class Raster:
    """A rasterised part frame: padded straight-alpha RGBA and its pivot in image pixels.

    Pixel (i, j) covers [i, i+1) x [j, j+1); ``pivot`` is in the same continuous pixel coordinates
    (x right, y down).  ``texel_scale`` = texels per build unit."""
    key: tuple[str, int]
    rgba: np.ndarray | None
    pivot: tuple[float, float] = (0.0, 0.0)
    texel_scale: float = 1.0
    src_label: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def blank(self) -> bool:
        return self.rgba is None

    @property
    def size(self) -> tuple[int, int]:
        return (0, 0) if self.rgba is None else (self.rgba.shape[1], self.rgba.shape[0])

    def digest(self) -> str:
        h = hashlib.sha256()
        h.update(np.asarray(self.rgba.shape, np.int64).tobytes())
        h.update(np.ascontiguousarray(self.rgba).tobytes())
        return h.hexdigest()


# --------------------------------------------------------------------------
# SVG / PNG rasterisation
# --------------------------------------------------------------------------
def _tag(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _length(v: str | None, what: str, path: Path) -> float | None:
    if v is None:
        return None
    s = v.strip()
    if s.endswith("px"):
        s = s[:-2]
    try:
        return float(s)
    except ValueError:
        raise AtlasError(f"{path.name}: svg {what}={v!r}: only plain numbers or px are supported "
                         "(add a viewBox)") from None


def _prepare_svg(path: Path, element_id: str | None) -> tuple[ET.Element, tuple[float, float, float, float]]:
    try:
        tree = ET.parse(path)
    except ET.ParseError as exc:
        raise AtlasError(f"{path.name}: invalid SVG/XML: {exc}") from None
    root = tree.getroot()
    if _tag(root) != "svg":
        raise AtlasError(f"{path.name}: root element is not <svg>")
    vb = root.get("viewBox")
    if vb:
        try:
            x, y, w, h = (float(t) for t in vb.replace(",", " ").split())
        except ValueError:
            raise AtlasError(f"{path.name}: bad viewBox {vb!r}") from None
    else:
        w, h = _length(root.get("width"), "width", path), _length(root.get("height"), "height", path)
        if not w or not h:
            raise AtlasError(f"{path.name}: needs a viewBox or numeric width/height")
        x, y = 0.0, 0.0
    if w <= 0 or h <= 0:
        raise AtlasError(f"{path.name}: empty viewBox")
    if element_id:
        parents = {c: p for p in root.iter() for c in p}
        target = next((e for e in root.iter() if e.get("id") == element_id), None)
        if target is None:
            ids = [e.get("id") for e in root.iter() if e.get("id")]
            from .character import _suggest
            raise AtlasError(f"{path.name}: no element with id {element_id!r}{_suggest(element_id, ids)}")
        keep = {target}
        e = target
        while e in parents:
            e = parents[e]
            keep.add(e)
        for anc in [a for a in keep if a is not target]:
            for child in list(anc):
                if child not in keep and _tag(child) not in _RESOURCE_TAGS:
                    anc.remove(child)
    return root, (x, y, w, h)


def _render_svg(path: Path, element_id: str | None, k: float) -> tuple[np.ndarray, tuple[float, float]]:
    """Render at ``k`` px per user unit.  Returns (RGBA, user-space point at pixel corner (0, 0))."""
    import cairosvg                       # imported lazily: only the authoring path needs it
    root, (x, y, w, h) = _prepare_svg(path, element_id)
    m = max(8.0, 0.1 * max(w, h))         # safety margin for strokes outside the canvas
    vx, vy, vw, vh = x - m, y - m, w + 2 * m, h + 2 * m
    root.set("viewBox", f"{vx:g} {vy:g} {vw:g} {vh:g}")
    root.set("width", f"{vw:g}")
    root.set("height", f"{vh:g}")
    root.set("preserveAspectRatio", "none")
    data = ET.tostring(root, encoding="utf-8")
    if math.ceil(vw * k) * math.ceil(vh * k) > 16384 * 16384:
        raise AtlasError(f"{path.name}: render would be {vw * k:.0f}x{vh * k:.0f} px; reduce scale")
    png = cairosvg.svg2png(bytestring=data, scale=k)
    arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA")).copy()
    return arr, (vx, vy)


def _premul_resize(arr: np.ndarray, size: tuple[int, int], resample) -> np.ndarray:
    img = Image.fromarray(arr, "RGBA").convert("RGBa").resize(size, resample)
    return np.asarray(img.convert("RGBA")).copy()


def _box_down(arr: np.ndarray, ss: int) -> np.ndarray:
    """Exact ss x ss box filter in premultiplied alpha."""
    h, w = arr.shape[:2]
    H, W = -(-h // ss) * ss, -(-w // ss) * ss
    a = np.zeros((H, W, 4), np.float64)
    a[:h, :w] = arr
    a[..., :3] *= a[..., 3:4] / 255.0
    a = a.reshape(H // ss, ss, W // ss, ss, 4).mean(axis=(1, 3))
    alpha = a[..., 3:4]
    a[..., :3] = np.where(alpha > 0, a[..., :3] * 255.0 / np.maximum(alpha, 1e-9), 0)
    return np.clip(np.rint(a), 0, 255).astype(np.uint8)


def _bleed(arr: np.ndarray, n: int) -> np.ndarray:
    """Spread RGB of visible pixels into alpha-0 neighbours ``n`` times (alpha unchanged)."""
    out = arr.copy()
    filled = out[..., 3] > 0
    rgb = out[..., :3].astype(np.float64)
    for _ in range(n):
        acc = np.zeros_like(rgb)
        cnt = np.zeros(filled.shape, np.float64)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)):
            src = np.roll(np.roll(filled, dy, 0), dx, 1)
            col = np.roll(np.roll(rgb, dy, 0), dx, 1)
            if dy == -1:
                src[-1, :] = False
            if dy == 1:
                src[0, :] = False
            if dx == -1:
                src[:, -1] = False
            if dx == 1:
                src[:, 0] = False
            acc += col * src[..., None]
            cnt += src
        new = (~filled) & (cnt > 0)
        if not new.any():
            break
        rgb[new] = acc[new] / cnt[new][:, None]
        filled = filled | new
    out[..., :3] = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
    out[out[..., 3] > 0, :3] = arr[arr[..., 3] > 0, :3]
    return out


def _grain_noise(h: int, w: int, seed: int, texel: float) -> np.ndarray:
    """Unit-variance mottled noise: 0.6 x fine (~1 texel blur) + 0.4 x blotches (~40 units across)."""
    rng = np.random.default_rng(seed)
    fine = rng.standard_normal((h + 2, w + 2))
    fine = (fine[:-2, :-2] + fine[1:-1, :-2] + fine[2:, :-2] + fine[:-2, 1:-1] + 2 * fine[1:-1, 1:-1]
            + fine[2:, 1:-1] + fine[:-2, 2:] + fine[1:-1, 2:] + fine[2:, 2:]) / 10.0
    fine /= max(fine.std(), 1e-9)
    cell = max(4, int(round(40 * texel)))                 # blotch size in texels
    gh, gw = h // cell + 3, w // cell + 3
    g = rng.standard_normal((gh, gw)).astype(np.float32)
    big = np.asarray(Image.fromarray(g, "F").resize((gw * cell, gh * cell), Image.Resampling.BICUBIC))
    oy, ox = int(rng.integers(0, cell)), int(rng.integers(0, cell))
    blot = big[oy:oy + h, ox:ox + w].astype(np.float64)
    blot /= max(blot.std(), 1e-9)
    return 0.6 * fine + 0.4 * blot


def apply_grain(arr: np.ndarray, amount: float, seed_text: str, texel: float = 1.0) -> np.ndarray:
    """Multiply RGB by 1 + n with std(n) = ``amount`` / 128, where alpha > 0 (ART_STYLE 4).
    ``amount`` is roughly the 8-bit luminance std produced on a mid-grey fill."""
    if amount <= 0 or arr.size == 0:
        return arr
    seed = int(hashlib.sha256(seed_text.encode()).hexdigest()[:8], 16)
    n = _grain_noise(arr.shape[0], arr.shape[1], seed, texel) * (amount / 128.0)
    out = arr.copy()
    rgb = out[..., :3].astype(np.float64) * (1.0 + n[..., None])
    vis = out[..., 3] > 0
    out[..., :3] = np.where(vis[..., None], np.clip(np.rint(rgb), 0, 255), out[..., :3]).astype(np.uint8)
    return out


def rasterize_frame(char: Character, part: Part, index: int) -> Raster:
    fr: PartFrame = part.frames[index]
    key = (part.name, index)
    if fr.blank:
        return Raster(key, None, src_label=fr.src_label)
    opts = char.atlas
    td = fr.texture_scale if fr.texture_scale is not None else char.texture_scale
    k = fr.units * char.scale * td                       # px per file unit
    ss = opts["supersample"]
    warnings: list[str] = []
    if fr.src.suffix.lower() == ".svg":
        arr, (ox, oy) = _render_svg(fr.src, fr.element_id, k * ss)
        if ss > 1:
            arr = _box_down(arr, ss)
        kx = ky = k
    else:
        img = Image.open(fr.src).convert("RGBA")
        arr = np.asarray(img).copy()
        ox = oy = 0.0
        w0, h0 = img.size
        if abs(k - 1.0) > 1e-9:
            nw, nh = max(1, round(w0 * k)), max(1, round(h0 * k))
            arr = _premul_resize(arr, (nw, nh), Image.Resampling.LANCZOS)
            kx, ky = nw / w0, nh / h0
        else:
            kx = ky = 1.0
    if opts["alpha_threshold"]:
        arr[arr[..., 3] <= opts["alpha_threshold"]] = 0
    grain = opts.get("grain", 0.0) if part.grain is None else part.grain
    if grain > 0 and part.channel != "glow":
        arr = apply_grain(arr, grain, f"{part.name}/{fr.name}", k)
    alpha = arr[..., 3]
    ys, xs = np.nonzero(alpha)
    label = f"part {part.name!r} frame {fr.name!r} ({fr.src_label})"
    if len(xs) == 0:
        warnings.append(f"{label}: renders fully transparent; exported as a blank frame")
        return Raster(key, None, src_label=fr.src_label, warnings=warnings)
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    if fr.src.suffix.lower() == ".svg" and (x0 == 0 or y0 == 0 or x1 == arr.shape[1] or y1 == arr.shape[0]):
        warnings.append(f"{label}: art reaches the edge of the render margin and may be clipped")
    if isinstance(fr.pivot, str):
        fx, fy = PIVOT_KEYWORDS[fr.pivot]
        px, py = x0 + fx * (x1 - x0), y0 + fy * (y1 - y0)
    else:
        px, py = (fr.pivot[0] - ox) * kx, (fr.pivot[1] - oy) * ky
    pad = opts["pad"]
    crop = arr[y0:y1, x0:x1]
    out = np.zeros((crop.shape[0] + 2 * pad, crop.shape[1] + 2 * pad, 4), np.uint8)
    out[pad:pad + crop.shape[0], pad:pad + crop.shape[1]] = crop
    if opts["bleed"]:
        out = _bleed(out, opts["bleed"])
    else:
        out[out[..., 3] == 0, :3] = 0
    pivot = (px - x0 + pad, py - y0 + pad)
    w, h = out.shape[1], out.shape[0]
    if not part.fighter_space and not (-w <= pivot[0] <= 2 * w and -h <= pivot[1] <= 2 * h):
        warnings.append(f"{label}: pivot is far outside the drawing ({pivot[0]:.0f}, {pivot[1]:.0f} px in a "
                        f"{w}x{h} image) - check the pivot coordinates")
    return Raster(key, out, pivot, td, fr.src_label, warnings)


def rasterize_character(char: Character) -> dict[tuple[str, int], Raster]:
    out = {}
    for part in char.parts.values():
        for i in range(len(part.frames)):
            out[(part.name, i)] = rasterize_frame(char, part, i)
    return out


# --------------------------------------------------------------------------
# packing
# --------------------------------------------------------------------------
@dataclass
class Placement:
    page: int
    x: int
    y: int
    w: int
    h: int


class _MaxRects:
    """MaxRects bin packer, best-short-side-fit, no rotation (the format has no rotated flag)."""

    def __init__(self, width: int, height: int):
        self.W, self.H = width, height
        self.free = [(0, 0, width, height)]

    def insert(self, w: int, h: int) -> tuple[int, int] | None:
        best = None
        for fx, fy, fw, fh in self.free:
            if w <= fw and h <= fh:
                score = (min(fw - w, fh - h), max(fw - w, fh - h), fy, fx)
                if best is None or score < best[0]:
                    best = (score, fx, fy)
        if best is None:
            return None
        x, y = best[1], best[2]
        self._split(x, y, w, h)
        return x, y

    def _split(self, x, y, w, h):
        out = []
        for fx, fy, fw, fh in self.free:
            if x >= fx + fw or x + w <= fx or y >= fy + fh or y + h <= fy:
                out.append((fx, fy, fw, fh))
                continue
            if x > fx:
                out.append((fx, fy, x - fx, fh))
            if x + w < fx + fw:
                out.append((x + w, fy, fx + fw - x - w, fh))
            if y > fy:
                out.append((fx, fy, fw, y - fy))
            if y + h < fy + fh:
                out.append((fx, y + h, fw, fy + fh - y - h))
        out = [r for r in out if r[2] > 0 and r[3] > 0]
        pruned = []
        for i, a in enumerate(out):
            contained = False
            for j, b in enumerate(out):
                if i != j and b[0] <= a[0] and b[1] <= a[1] and a[0] + a[2] <= b[0] + b[2] \
                        and a[1] + a[3] <= b[1] + b[3] and (a != b or j < i):
                    contained = True
                    break
            if not contained:
                pruned.append(a)
        self.free = pruned


def _try_pack(sizes, order, W, H, spacing):
    mr = _MaxRects(W + spacing, H + spacing)
    pos = {}
    for i in order:
        w, h = sizes[i]
        p = mr.insert(w + spacing, h + spacing)
        if p is None:
            return None
        pos[i] = p
    return pos


def _candidates(max_size: int, pot: bool, square: bool, min_w: int, min_h: int, area: int):
    if pot:
        dims = [1 << n for n in range(5, 15) if (1 << n) <= max_size]
    else:
        dims = sorted({min(max_size, (v + 3) // 4 * 4) for v in
                       [64 * i for i in range(1, max_size // 64 + 1)] + [max_size]})
    out = []
    for W in dims:
        for H in dims:
            if square and W != H:
                continue
            if W < min_w or H < min_h or W * H < area:
                continue
            if max(W, H) > 4 * min(W, H):
                continue
            out.append((W * H, abs(W - H), -W, W, H))
    return [(W, H) for *_, W, H in sorted(out)]


def pack_rects(sizes: list[tuple[int, int]], max_size: int = 4096, pot: bool = True, spacing: int = 0,
               square: bool = False) -> tuple[list[tuple[int, int]], list[Placement]]:
    """Pack (w, h) rectangles.  Returns (page sizes, placement per input rect)."""
    if not sizes:
        return [], []
    for w, h in sizes:
        if w > max_size or h > max_size:
            raise AtlasError(f"a part image is {w}x{h} px, larger than atlas.max_size {max_size}; "
                             "lower scale/texture_scale or split the part")
    order = sorted(range(len(sizes)), key=lambda i: (-max(sizes[i]), -sizes[i][0] * sizes[i][1], i))
    remaining = list(order)
    pages: list[tuple[int, int]] = []
    placements: list[Placement | None] = [None] * len(sizes)
    while remaining:
        sub = [sizes[i] for i in remaining]
        area = sum((w + spacing) * (h + spacing) for w, h in sub)
        min_w = max(w for w, _ in sub)
        min_h = max(h for _, h in sub)
        done = None
        for W, H in _candidates(max_size, pot, square, min_w, min_h, area):
            pos = _try_pack(sizes, remaining, W, H, spacing)
            if pos is not None:
                done = (W, H, pos)
                break
        if done is None:                       # does not fit one page: fill a full page greedily
            W = H = max_size if pot else max_size // 4 * 4
            mr = _MaxRects(W + spacing, H + spacing)
            pos = {}
            for i in remaining:
                p = mr.insert(sizes[i][0] + spacing, sizes[i][1] + spacing)
                if p is not None:
                    pos[i] = p
            if not pos:
                raise AtlasError("packing failed")
            # repack this page's subset into the smallest page that holds it
            subset = [i for i in remaining if i in pos]
            sub = [sizes[i] for i in subset]
            area = sum((w + spacing) * (h + spacing) for w, h in sub)
            for W2, H2 in _candidates(max_size, pot, square, max(w for w, _ in sub), max(h for _, h in sub), area):
                p2 = _try_pack(sizes, subset, W2, H2, spacing)
                if p2 is not None:
                    W, H, pos = W2, H2, p2
                    break
            done = (W, H, pos)
        W, H, pos = done
        page = len(pages)
        if not pot:                            # crop to the used extent, multiple of 4
            W = max(4, (max(pos[i][0] + sizes[i][0] for i in pos) + 3) // 4 * 4)
            H = max(4, (max(pos[i][1] + sizes[i][1] for i in pos) + 3) // 4 * 4)
        pages.append((W, H))
        for i, (x, y) in pos.items():
            placements[i] = Placement(page, x, y, sizes[i][0], sizes[i][1])
        remaining = [i for i in remaining if i not in pos]
    return pages, placements  # type: ignore[return-value]


@dataclass
class AtlasResult:
    pages: list[np.ndarray]                         # (H, W, 4) uint8 straight RGBA per page
    placements: dict[tuple[str, int], Placement]    # per non-blank raster key
    rasters: dict[tuple[str, int], Raster]
    unique_images: int = 0

    @property
    def materials(self) -> list[str]:
        return [f"atlas{i}.tex" for i in range(len(self.pages))]


def build_atlas(rasters: dict[tuple[str, int], Raster], max_size: int = 4096, pot: bool = True,
                spacing: int = 0, square: bool = False) -> AtlasResult:
    uniq: dict[str, list[tuple[str, int]]] = {}
    for key, r in rasters.items():
        if not r.blank:
            uniq.setdefault(r.digest(), []).append(key)
    groups = list(uniq.values())
    sizes = [rasters[g[0]].size for g in groups]
    page_sizes, places = pack_rects(sizes, max_size, pot, spacing, square)
    pages = [np.zeros((H, W, 4), np.uint8) for W, H in page_sizes]
    placements: dict[tuple[str, int], Placement] = {}
    for g, pl in zip(groups, places):
        img = rasters[g[0]].rgba
        pages[pl.page][pl.y:pl.y + pl.h, pl.x:pl.x + pl.w] = img
        for key in g:
            placements[key] = pl
    if not pages:                                   # every frame blank: keep one tiny page
        pages = [np.zeros((4, 4, 4), np.uint8)]
    return AtlasResult(pages, placements, rasters, len(groups))


def make_build(char: Character, atlas: AtlasResult) -> Build:
    symbols = []
    for part in char.parts.values():
        frames = []
        for i in range(len(part.frames)):
            r = atlas.rasters[(part.name, i)]
            if r.blank:
                frames.append(BuildFrame.blank(i, 1))
                continue
            pl = atlas.placements[(part.name, i)]
            page = atlas.pages[pl.page]
            AH, AW = page.shape[:2]
            td = r.texel_scale
            w_img, h_img = r.size
            frames.append(BuildFrame(i, 1, pl.page,
                                     (w_img / 2 - r.pivot[0]) / td, (h_img / 2 - r.pivot[1]) / td,
                                     w_img / td, h_img / td,
                                     pl.x / AW, pl.y / AH, (pl.x + pl.w) / AW, (pl.y + pl.h) / AH))
        symbols.append(BuildSymbol(part.name, frames, part.channel))
    return Build(char.build_name, symbols, atlas.materials)


# --------------------------------------------------------------------------
# preview images
# --------------------------------------------------------------------------
def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _checker(w: int, h: int, s: int = 8) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w]
    v = np.where(((xx // s) + (yy // s)) % 2 == 0, 92, 72).astype(np.uint8)
    return Image.fromarray(np.dstack([v, v, v + 6]), "RGB")


def atlas_preview(atlas: AtlasResult, page: int = 0, max_size: int = 600) -> Image.Image:
    """Atlas page on a checkerboard with every rect outlined and labelled."""
    arr = atlas.pages[page]
    H, W = arr.shape[:2]
    s = min(1.0, max_size / max(W, H))
    base = _checker(W, H, max(4, int(8 / s)))
    base.paste(Image.fromarray(arr, "RGBA"), (0, 0), Image.fromarray(arr, "RGBA"))
    img = base.resize((max(1, int(W * s)), max(1, int(H * s))), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(img)
    seen = set()
    font = _font(10)
    for key, pl in atlas.placements.items():
        if pl.page != page or (pl.x, pl.y) in seen:
            continue
        seen.add((pl.x, pl.y))
        d.rectangle([pl.x * s, pl.y * s, (pl.x + pl.w) * s - 1, (pl.y + pl.h) * s - 1], outline=(255, 0, 255))
        d.text((pl.x * s + 2, pl.y * s + 1), f"{key[0]}:{key[1]}", fill=(255, 255, 0), font=font)
    return img


def parts_sheet(char: Character, rasters: dict[tuple[str, int], Raster], max_w: int = 900,
                max_h: int = 600) -> Image.Image:
    """Every part frame at a common scale on a checkerboard, with its pivot (cyan cross) and name."""
    items = [(k, r) for k, r in rasters.items()]
    if not items:
        return Image.new("RGB", (64, 64))
    label_h = 14
    cells = [(max(r.size[0], 24), max(r.size[1], 24)) for _, r in items]
    names = [f"{k[0]}:{char.parts[k[0]].frames[k[1]].name}" for k, _ in items]
    for s in [1.0, 0.75, 0.5, 0.375, 0.25, 0.1875, 0.125, 0.09, 0.0625, 0.04]:
        x = y = row_h = 0
        width = 0
        pos = []
        for (cw, ch), nm in zip(cells, names):
            w, h = max(int(cw * s) + 8, 6 * len(nm) + 6), int(ch * s) + label_h + 8
            if x + w > max_w and x > 0:
                x, y = 0, y + row_h
                row_h = 0
            pos.append((x, y))
            x += w
            row_h = max(row_h, h)
            width = max(width, x)
        height = y + row_h
        if height <= max_h:
            break
    sheet = Image.new("RGB", (max(width, 64), max(height, 32)), (30, 30, 36))
    d = ImageDraw.Draw(sheet)
    font = _font(10)
    for ((pname, idx), r), (x, y) in zip(items, pos):
        fname = char.parts[pname].frames[idx].name
        d.text((x + 2, y + 1), f"{pname}:{fname}", fill=(230, 230, 230), font=font)
        if r.blank:
            d.text((x + 4, y + label_h + 4), "blank", fill=(150, 150, 150), font=font)
            continue
        w, h = max(1, int(r.size[0] * s)), max(1, int(r.size[1] * s))
        chk = _checker(w, h, 6)
        im = Image.fromarray(r.rgba, "RGBA").resize((w, h), Image.Resampling.LANCZOS)
        chk.paste(im, (0, 0), im)
        sheet.paste(chk, (x + 4, y + label_h + 4))
        px, py = x + 4 + r.pivot[0] * s, y + label_h + 4 + r.pivot[1] * s
        d.line([px - 6, py, px + 6, py], fill=(0, 255, 255))
        d.line([px, py - 6, px, py + 6], fill=(0, 255, 255))
    return sheet
