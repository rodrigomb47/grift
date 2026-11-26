"""ink: vector inking helpers for cut-out character parts in the Griftlands look (ART_STYLE.md).

Parts are written as SVG and rasterised by :mod:`griftanim.atlas` (cairosvg).  A plain SVG stroke has one
width, and a uniform vector line is the first thing that looks "not Griftlands" (ART_STYLE 2).  This
module draws every line as a **filled polygon** instead:

* :func:`curve` turns a list of control points into a dense polyline (centripetal Catmull-Rom through
  the points; ``C(...)`` points are corners).  Every point carries a **width multiplier** ``w``:
  ``w=0`` drops the line (joint caps that hide under the parent), small values make brush tips.
* :meth:`Ink.shape` paints one closed form the way a cel artist would:
  outline (variable width, thicker on the side away from the light, outside the fill), flat base
  colour, an automatic hard-edged **shadow crescent** (the fill shifted toward the light, ART_STYLE 3),
  extra graphic shadow/highlight shapes and interior strokes, all clipped to the form.
* :meth:`Ink.stroke` is an open, tapered brush stroke (interior lines, hatching, lashes).

Everything is plain SVG paths, so the result is deterministic and the files stay readable.
Coordinates follow SVG (+y down).  The default light comes from the upper left (front-upper-left
for a character facing right), so shadows sit on the lower right of each form.
"""
from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np

__all__ = ["P", "C", "Pt", "Poly", "curve", "Ink", "shade", "mix", "hexrgb", "rgbhex", "rot", "move",
           "scale_pts", "mirror_x", "limb"]

LIGHT = (-0.55, -0.83)          # unit vector toward the light (upper left), y down


# --------------------------------------------------------------------------- colour helpers
def hexrgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgbhex(c: Sequence[float]) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v * 255))):02x}" for v in c[:3])


def shade(h: str, value: float = 0.72, hue: float = -12.0, sat: float = 1.05) -> str:
    """Cel shadow tone: value x ``value``, hue shifted by ``hue`` degrees (negative = toward red when the
    base is orange/yellow; pass the sign that moves toward red or purple), saturation x ``sat``."""
    r, g, b = hexrgb(h)
    hh, s, v = colorsys.rgb_to_hsv(r, g, b)
    hh = (hh + hue / 360.0) % 1.0
    return rgbhex(colorsys.hsv_to_rgb(hh, max(0.0, min(1.0, s * sat)), max(0.0, min(1.0, v * value))))


def mix(a: str, b: str, t: float) -> str:
    ca, cb = hexrgb(a), hexrgb(b)
    return rgbhex([x + (y - x) * t for x, y in zip(ca, cb)])


# --------------------------------------------------------------------------- points and curves
@dataclass(frozen=True)
class Pt:
    x: float
    y: float
    corner: bool = False
    w: float = 1.0           # line width multiplier at this point


def P(x: float, y: float, w: float = 1.0) -> Pt:
    """Smooth control point (the curve passes through it with a continuous tangent)."""
    return Pt(float(x), float(y), False, float(w))


def C(x: float, y: float, w: float = 1.0) -> Pt:
    """Corner control point (tangent breaks here: hair tips, collar points, boot toes)."""
    return Pt(float(x), float(y), True, float(w))


def _pt(p) -> Pt:
    if isinstance(p, Pt):
        return p
    if len(p) == 2:
        return P(*p)
    raise TypeError(f"control point must be Pt or (x, y), got {p!r}")


def rot(pts: Iterable, deg: float, cx: float = 0.0, cy: float = 0.0) -> list[Pt]:
    """Rotate control points clockwise on screen by ``deg`` around (cx, cy)."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for p in map(_pt, pts):
        dx, dy = p.x - cx, p.y - cy
        out.append(Pt(cx + dx * ca - dy * sa, cy + dx * sa + dy * ca, p.corner, p.w))
    return out


def move(pts: Iterable, dx: float, dy: float) -> list[Pt]:
    return [Pt(p.x + dx, p.y + dy, p.corner, p.w) for p in map(_pt, pts)]


def scale_pts(pts: Iterable, sx: float, sy: float | None = None, cx: float = 0.0, cy: float = 0.0) -> list[Pt]:
    sy = sx if sy is None else sy
    return [Pt(cx + (p.x - cx) * sx, cy + (p.y - cy) * sy, p.corner, p.w) for p in map(_pt, pts)]


def mirror_x(pts: Iterable, cx: float = 0.0) -> list[Pt]:
    """Mirror about the vertical line x = cx (reverses winding; harmless for fills)."""
    return [Pt(2 * cx - p.x, p.y, p.corner, p.w) for p in map(_pt, pts)]


@dataclass
class Poly:
    """Dense polyline: ``xy`` (N, 2), width multipliers ``w`` (N,), corner flags (N,)."""
    xy: np.ndarray
    w: np.ndarray
    corner: np.ndarray
    closed: bool

    def area(self) -> float:
        x, y = self.xy[:, 0], self.xy[:, 1]
        return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))

    def d(self) -> str:
        return _path_d(self.xy, self.closed)


def _cr_segment(p0, p1, p2, p3, n: int) -> np.ndarray:
    """Centripetal Catmull-Rom from p1 to p2 (n samples, p1 included, p2 excluded)."""
    def tj(ti, a, b):
        return ti + max(1e-6, float(np.hypot(*(b - a)))) ** 0.5
    t0 = 0.0
    t1 = tj(t0, p0, p1)
    t2 = tj(t1, p1, p2)
    t3 = tj(t2, p2, p3)
    t = np.linspace(t1, t2, n, endpoint=False)[:, None]
    a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
    a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
    a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
    b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
    b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
    return (t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2


def curve(pts: Sequence, closed: bool = True, step: float = 1.2) -> Poly:
    """Dense polyline through the control points.  Corners (and the ends of an open curve) get a
    tangent along the chord, so straight runs between corners stay straight."""
    ps = [_pt(p) for p in pts]
    if len(ps) < 2:
        raise ValueError("a curve needs at least 2 points")
    n = len(ps)
    arr = [np.array([p.x, p.y], float) for p in ps]
    xs, ws, cs = [], [], []
    nseg = n if closed else n - 1
    for i in range(nseg):
        i1, i2 = i, (i + 1) % n
        p1, p2 = arr[i1], arr[i2]
        if closed:
            i0, i3 = (i - 1) % n, (i + 2) % n
            p0 = arr[i0] if not ps[i1].corner else 2 * p1 - p2
            p3 = arr[i3] if not ps[i2].corner else 2 * p2 - p1
        else:
            p0 = arr[i - 1] if (i > 0 and not ps[i1].corner) else 2 * p1 - p2
            p3 = arr[i + 2] if (i + 2 < n and not ps[i2].corner) else 2 * p2 - p1
        chord = float(np.hypot(*(p2 - p1)))
        k = max(2, int(math.ceil(chord / step)))
        if chord < 1e-9:
            continue
        seg = _cr_segment(p0, p1, p2, p3, k)
        u = np.linspace(0.0, 1.0, k, endpoint=False)
        xs.append(seg)
        ws.append(ps[i1].w + (ps[i2].w - ps[i1].w) * u)
        c = np.zeros(k, bool)
        c[0] = ps[i1].corner
        cs.append(c)
    if not closed:
        xs.append(arr[-1][None, :])
        ws.append(np.array([ps[-1].w]))
        cs.append(np.array([ps[-1].corner]))
    return Poly(np.concatenate(xs), np.concatenate(ws), np.concatenate(cs), closed)


def _path_d(xy: np.ndarray, closed: bool) -> str:
    parts = [f"M{xy[0, 0]:.2f} {xy[0, 1]:.2f}"]
    parts += [f"L{x:.2f} {y:.2f}" for x, y in xy[1:]]
    if closed:
        parts.append("Z")
    return "".join(parts)


def _normals(xy: np.ndarray, closed: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(averaged normal, normal of the incoming segment, normal of the outgoing segment) per point;
    normals are the tangent rotated +90 deg in screen space (x, y) -> (-ty, tx)."""
    if closed:
        nxt = np.roll(xy, -1, 0)
        prv = np.roll(xy, 1, 0)
    else:
        nxt = np.vstack([xy[1:], 2 * xy[-1] - xy[-2]])
        prv = np.vstack([2 * xy[0] - xy[1], xy[:-1]])

    def unit(v):
        l = np.hypot(v[:, 0], v[:, 1])[:, None]
        return v / np.maximum(l, 1e-9)
    tin, tout = unit(xy - prv), unit(nxt - xy)
    tav = unit(tin + tout)
    bad = np.hypot(tav[:, 0], tav[:, 1]) < 0.5
    tav[bad] = tout[bad]
    rot90 = lambda t: np.stack([-t[:, 1], t[:, 0]], 1)
    return rot90(tav), rot90(tin), rot90(tout)


def _mass_polygon(xy: np.ndarray, light, mass: float, seed: int, drips: float = 1.0) -> list[Pt]:
    """Graphic shadow MASS for a closed form (ART_STYLE 3: "drips, wedges and zigzags ... mostly on
    one side"): a polygon covering the part of the form away from the light, whose edge is a jagged
    line with a few drips reaching into the lit side.  It is clipped to the form by :meth:`Ink.shape`.

    ``mass`` = fraction of the form's depth (measured across the light) in shadow.  For elongated
    forms (limbs) the depth is measured across the long axis, so a vertical limb lit from the upper
    left is shadowed down its right side rather than at its bottom end."""
    L = np.array(light, float)
    L = L / np.hypot(*L)
    c = xy.mean(0)
    q = xy - c
    ev, evec = np.linalg.eigh(q.T @ q / max(len(q), 1))
    major, minor = evec[:, 1], evec[:, 0]
    aspect = math.sqrt(max(ev[1], 1e-9) / max(ev[0], 1e-9))
    w = min(1.0, max(0.0, (aspect - 1.1) / 1.4))
    lm = minor * (1.0 if L @ minor >= 0 else -1.0)
    d = (1 - w) * L + w * lm
    d = d / max(np.hypot(*d), 1e-9)
    u = np.array([-d[1], d[0]])
    t, s = q @ d, q @ u
    t0, t1 = float(t.min()), float(t.max())
    s0, s1 = float(s.min()) - 2.0, float(s.max()) + 2.0
    depth = t1 - t0
    tb = t0 + mass * depth
    rng = np.random.default_rng(seed)
    n = max(3, int((s1 - s0) / max(6.0, depth * 0.35)))
    edge = []
    for i in range(n + 1):
        si = s0 + (s1 - s0) * i / n
        jitter = (rng.random() - 0.5) * 0.10 * depth
        edge.append((si, tb + jitter, True))
        if i < n:                                   # a tooth between stations; some become drips
            sm = si + (s1 - s0) / n * (0.35 + 0.3 * rng.random())
            drip = rng.random() < 0.35 * drips
            amp = (0.20 if drip else 0.07) * depth * (0.6 + 0.8 * rng.random())
            edge.append((sm, tb + amp, not drip))
    far_t = t0 - depth - 10.0
    pts = [C(*(c + u * s1 + d * far_t)), C(*(c + u * s0 + d * far_t))]
    for si, ti, corner in edge:
        p = c + u * si + d * ti
        pts.append(C(*p) if corner else P(*p))
    return pts


def _outline_polygon(poly: Poly, width: float, shade_amt: float, light=LIGHT, lo: float = 0.35,
                     hi: float = 1.9, miter: float = 2.0) -> np.ndarray:
    """Outer offset of a closed curve: P + n_out * w.  Hidden (w=0) runs go 0.7 units inside so the
    outline's antialiased edge never shows a dark fringe beside the fill."""
    xy = poly.xy
    nav, nin, nout = _normals(xy, True)
    sign = -1.0 if poly.area() > 0 else 1.0          # y-down: positive shoelace area = clockwise
    nav, nin, nout = nav * sign, nin * sign, nout * sign
    L = np.array(light, float)
    L = L / np.hypot(*L)
    f = np.clip(1.0 - shade_amt * (nav @ L), lo, hi)
    w = width * poly.w * f
    w = np.where(poly.w <= 1e-6, -0.7, w)
    out = []
    for i in range(len(xy)):
        if poly.corner[i] and w[i] > 0:
            a, b = nin[i], nout[i]
            m = a + b
            ml = np.hypot(*m)
            cosh = max(1e-6, float(np.dot(a, b)))
            if ml > 1e-6 and (1.0 / math.sqrt((1 + cosh) / 2)) <= miter:
                out.append(xy[i] + m / ml * w[i] / math.sqrt((1 + cosh) / 2))
            else:
                out.append(xy[i] + a * w[i])
                out.append(xy[i] + b * w[i])
        else:
            out.append(xy[i] + nav[i] * w[i])
    return np.array(out)


def _taper(u: np.ndarray, a: float, b: float, power: float = 0.75) -> np.ndarray:
    """0 at both ends, 1 in the middle; ``a``/``b`` = fraction of the length used by each taper."""
    def s(x):
        x = np.clip(x, 0, 1)
        return (x * x * (3 - 2 * x)) ** power
    out = np.ones_like(u)
    if a > 0:
        out = out * s(u / a)
    if b > 0:
        out = out * s((1 - u) / b)
    return out


def _stroke_polygon(poly: Poly, width: float, taper=(0.3, 0.3), min_w: float = 0.0) -> np.ndarray:
    xy = poly.xy
    seg = np.hypot(*np.diff(xy, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    u = s / max(s[-1], 1e-9)
    w = np.maximum(width * poly.w * _taper(u, *taper), min_w) / 2.0
    nav, _, _ = _normals(xy, False)
    left = xy + nav * w[:, None]
    right = xy - nav * w[:, None]
    return np.vstack([left, right[::-1]])


# --------------------------------------------------------------------------- limb helper
def limb(stations: Sequence[tuple], top_cap: float | None = None, bottom_cap: float | None = None,
         top_w: float = 0.0, bottom_w: float = 1.0, side_w: tuple[float, float] = (1.0, 1.0)) -> list[Pt]:
    """Closed outline of a vertical limb from ``stations`` = [(y, x_left, x_right), ...] top to bottom.

    The outline goes down the right edge, round the bottom cap, up the left edge and round the top cap.
    ``top_cap``/``bottom_cap`` = how far each cap bulges past the first/last station (None = flat end
    with corners).  ``top_w``/``bottom_w`` are the line width multipliers on the caps: 0 = no line, for
    a joint cap that tucks under its parent (ART_STYLE 5)."""
    st = [tuple(map(float, s)) for s in stations]
    wl, wr = side_w
    y0, l0, r0 = st[0]
    y1, l1, r1 = st[-1]
    pts: list[Pt] = []
    if top_cap is None:
        pts.append(C(r0, y0, top_w))
    for (y, l, r) in st[(1 if top_cap is None else 0):(-1 if bottom_cap is None else None)]:
        pts.append(P(r, y, wr))
    if bottom_cap is None:
        pts += [C(r1, y1, bottom_w), C(l1, y1, bottom_w)]
    else:
        cx, hw = (l1 + r1) / 2, (r1 - l1) / 2
        for a in (30, 65, 90, 115, 150):
            t = math.radians(a)
            pts.append(P(cx + hw * math.cos(t), y1 + bottom_cap * math.sin(t), bottom_w))
    for (y, l, r) in list(reversed(st))[(1 if bottom_cap is None else 0):(-1 if top_cap is None else None)]:
        pts.append(P(l, y, wl))
    if top_cap is None:
        pts.append(C(l0, y0, top_w))
    else:
        cx, hw = (l0 + r0) / 2, (r0 - l0) / 2
        for a in (210, 245, 270, 295, 330):
            t = math.radians(a)
            pts.append(P(cx + hw * math.cos(t), y0 + top_cap * math.sin(t), top_w))
    return pts


# --------------------------------------------------------------------------- the document
@dataclass
class Ink:
    """Accumulates SVG elements for one part.  ``line`` is the base silhouette width (rig units)."""
    ink: str = "#120c0c"
    line: float = 1.6
    shade_amt: float = 0.55
    light: tuple[float, float] = LIGHT
    #: thinnest outline (fraction of ``line``) on the edge facing the light: low values = "lost" lit edges
    lit_min: float = 0.35
    #: default shadow-mass fraction for :meth:`shape` (None = only the crescent)
    mass: float | None = None
    step: float = 1.0
    prefix: str = "k"
    items: list[str] = field(default_factory=list)
    defs: list[str] = field(default_factory=list)
    bb: list[float] = field(default_factory=lambda: [math.inf, math.inf, -math.inf, -math.inf])
    _n: int = 0

    def _grow(self, xy) -> None:
        xy = np.asarray(xy, float).reshape(-1, 2)
        self.bb = [min(self.bb[0], float(xy[:, 0].min())), min(self.bb[1], float(xy[:, 1].min())),
                   max(self.bb[2], float(xy[:, 0].max())), max(self.bb[3], float(xy[:, 1].max()))]

    # -- low level
    def _clip(self, d: str) -> str:
        self._n += 1
        cid = f"{self.prefix}{self._n}"
        self.defs.append(f'<clipPath id="{cid}"><path d="{d}"/></clipPath>')
        return cid

    def raw(self, svg: str) -> None:
        self.items.append(svg)

    def poly(self, pts, fill: str, closed: bool = True, opacity: float = 1.0) -> None:
        """Plain filled curve, no line."""
        pl = curve(pts, closed, self.step)
        self._grow(pl.xy)
        op = f' fill-opacity="{opacity:g}"' if opacity < 1 else ""
        self.items.append(f'<path d="{pl.d()}" fill="{fill}"{op}/>')

    # -- forms
    def shape(self, pts, fill: str, shadow: str | None = None, shift=(-3.0, -3.0), line: float | None = None,
              shade_amt: float | None = None, shadows: Sequence = (), lights: Sequence = (),
              strokes: Sequence = (), line_color: str | None = None, outline: bool = True,
              mass: float | None = -1.0, drips: float = 1.0) -> Poly:
        """One cel-shaded closed form.

        * ``shadow`` + ``shift``: automatic crescent shadow (the base colour is drawn shifted by
          ``shift``, toward the light, inside the form; what it leaves uncovered is shadow).
          ``shift=None`` with a shadow colour = no automatic crescent (use ``shadows``).
        * ``mass`` (default: ``self.mass``; ``None`` = off): a graphic shadow mass covering that
          fraction of the form on the side away from the light, with a jagged, dripping edge
          (:func:`_mass_polygon`).  Needs a ``shadow`` colour.
        * ``shadows``/``lights``: [(points, colour)] extra flat shapes clipped to the form.
        * ``strokes``: [(points, width, taper)] or dicts for :meth:`stroke`, clipped to the form.
        """
        pl = curve(pts, True, self.step)
        self._grow(pl.xy)
        d = pl.d()
        lw = self.line if line is None else line
        if outline and lw > 0:
            o = _outline_polygon(pl, lw, self.shade_amt if shade_amt is None else shade_amt, self.light,
                                 lo=self.lit_min)
            self._grow(o)
            self.items.append(f'<path d="{_path_d(o, True)}" fill="{line_color or self.ink}"/>')
        inner: list[str] = []
        if shadow and shift is not None:
            self.items.append(f'<path d="{d}" fill="{shadow}"/>')
            inner.append(f'<path d="{d}" fill="{fill}" transform="translate({shift[0]:g} {shift[1]:g})"/>')
        else:
            self.items.append(f'<path d="{d}" fill="{fill}"/>')
        m = self.mass if mass == -1.0 else mass
        if shadow and m:
            import zlib
            seed = zlib.crc32(f"{self.prefix}{self._n}{len(self.items)}".encode())
            mp = _mass_polygon(pl.xy, self.light, m, seed, drips)
            inner.append(f'<path d="{curve(mp, True, self.step).d()}" fill="{shadow}"/>')
        for sp, col in shadows:
            inner.append(f'<path d="{curve(sp, True, self.step).d()}" fill="{col}"/>')
        for sp, col in lights:
            inner.append(f'<path d="{curve(sp, True, self.step).d()}" fill="{col}"/>')
        for s in strokes:
            inner.append(self._stroke_svg(**s) if isinstance(s, dict) else self._stroke_svg(*s))
        if inner:
            cid = self._clip(d)
            self.items.append(f'<g clip-path="url(#{cid})">' + "".join(inner) + "</g>")
        return pl

    def _stroke_svg(self, pts, width: float | None = None, taper=(0.3, 0.3), color: str | None = None,
                    closed: bool = False, min_w: float = 0.0, opacity: float = 1.0) -> str:
        pl = curve(pts, False, self.step)
        if closed:
            raise ValueError("strokes are open; use shape() for closed forms")
        poly = _stroke_polygon(pl, self.line * 0.7 if width is None else width, taper, min_w)
        self._grow(poly)
        op = f' fill-opacity="{opacity:g}"' if opacity < 1 else ""
        return f'<path d="{_path_d(poly, True)}" fill="{color or self.ink}"{op}/>'

    def stroke(self, pts, width: float | None = None, taper=(0.3, 0.3), color: str | None = None,
               min_w: float = 0.0, opacity: float = 1.0) -> None:
        """Open brush stroke tapering to points (interior lines, hatching, lashes)."""
        self.items.append(self._stroke_svg(pts, width, taper, color, False, min_w, opacity))

    def strokes(self, lines: Iterable, **kw) -> None:
        for pts in lines:
            self.stroke(pts, **kw)

    def circle(self, cx: float, cy: float, r: float, fill: str, line: float = 0.0) -> None:
        self._grow([[cx - r - line, cy - r - line], [cx + r + line, cy + r + line]])
        if line > 0:
            self.items.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r + line:.2f}" fill="{self.ink}"/>')
        self.items.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{fill}"/>')

    def ellipse(self, cx, cy, rx, ry, fill: str, angle: float = 0.0) -> None:
        m = max(rx, ry)
        self._grow([[cx - m, cy - m], [cx + m, cy + m]])
        self.items.append(f'<ellipse cx="{cx:.2f}" cy="{cy:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" fill="{fill}" '
                          f'transform="rotate({angle:g} {cx:.2f} {cy:.2f})"/>')

    # -- output
    def view(self, margin: float = 3.0) -> tuple[float, float, float, float]:
        """Integer viewBox around everything drawn so far, plus ``margin``."""
        x0, y0 = math.floor(self.bb[0] - margin), math.floor(self.bb[1] - margin)
        x1, y1 = math.ceil(self.bb[2] + margin), math.ceil(self.bb[3] + margin)
        return (x0, y0, x1 - x0, y1 - y0)

    def body(self) -> str:
        """The drawing without the <svg> wrapper (for compositing several parts into one sheet)."""
        defs = ("<defs>" + "".join(self.defs) + "</defs>\n") if self.defs else ""
        return defs + "\n".join(self.items)

    def svg(self, view: tuple[float, float, float, float] | None = None, comment: str = "") -> str:
        x, y, w, h = view if view is not None else self.view()
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}" height="{h:g}" '
                f'viewBox="{x:g} {y:g} {w:g} {h:g}">\n')
        if comment:
            head += f"<!-- {comment} -->\n"
        defs = ("<defs>" + "".join(self.defs) + "</defs>\n") if self.defs else ""
        return head + defs + "\n".join(self.items) + "\n</svg>\n"
