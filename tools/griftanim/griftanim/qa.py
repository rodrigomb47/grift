"""Automated art and motion checks run by ``griftanim pack`` (as warnings) and ``griftanim qa``.

Style (ART_STYLE.md 8), measured on the part rasters (after grain, before DXT):

* ``line_core``: the darkest opaque pixels must be near-black (max(RGB) <= 20 in Klei's art);
* ``stroke``: silhouette stroke width, median of min(horizontal run, vertical run) of the line pixels
  that touch transparency, as a fraction of the head height (Klei ~0.018, +-40 %);
* ``grain``: 5x5 luminance standard deviation inside flat fills (Klei median 2.0, rule 1.5-3.5);
* ``saturation``: median HSV saturation of the fills (<= 40 %) and the number of saturated accent hues;
* ``margin``: every raster keeps ``atlas.pad`` fully transparent pixels on each side;
* ``shadow``: shadow coverage per material, when ``qa.materials`` lists ``{name: [base, shadow]}``
  colours: the fraction of a material's pixels in its shadow tone (Klei's graphic shadow masses cover
  roughly a third to a half of a form; reviewer target 35-50 %, warning below 25 %).

Motion, measured on the baked rig (rig units, +y down, ground y = 0):

* ``skate``: a foot that is planted (its lowest ink within 3 units of the ground) on two consecutive
  frames must not move sideways more than 1 unit per frame, outside the anim's ``allow_slide``
  ranges; feet = the end bones of the IK constraints (or ``qa.feet`` slot names);
* ``idle``: looping ``idle*`` anims must move: the head slot travels at least 1.5 % of the figure
  height and some slot at least 3 %.

Thresholds are module constants; ``qa.disable`` in character.json switches checks off by name.
Everything here is a heuristic proxy for "looks like Griftlands" and "reads at combat size": a warning
means *look at it*, not that the art is wrong.
"""
from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass, field

import numpy as np

from .atlas import Raster
from .bake import Rig, apply
from .character import Character
from .validate import Issue

__all__ = ["run_qa", "style_metrics", "motion_metrics", "ink_hull", "CHECKS"]

CHECKS = ("line_core", "stroke", "grain", "saturation", "margin", "shadow", "skate", "idle")

LINE_DARK = 32            # max(RGB) below this (opaque) = a line pixel (Klei line core <= 20; dark cloth
                          # shadows sit above ~30, so they are not mistaken for ink)
LINE_CORE_MAX = 20
STROKE_K = 0.018          # silhouette stroke / head height (ART_STYLE 2)
STROKE_TOL = 0.40
GRAIN_RANGE = (1.5, 3.5)
GRAIN_P90_MAX = 5.0
SAT_MEDIAN_MAX = 0.40
ACCENT_SAT = 0.60
SHADOW_MIN = 0.25
PLANTED_TOL = 3.0         # units above the ground that still count as planted
SKATE_PER_FRAME = 1.0
SKATE_TOTAL_WARN = 3.0
IDLE_HEAD_MIN = 0.015
IDLE_ANY_MIN = 0.03


def _hexrgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float64)


def _is_fx(name: str) -> bool:
    return name.startswith("fx")


def _runs(mask: np.ndarray, axis: int) -> np.ndarray:
    """Length of the run of True values containing each pixel, along ``axis``."""
    m = mask if axis == 1 else mask.T
    out = np.zeros(m.shape, np.int32)
    for i in range(m.shape[0]):
        row = m[i]
        if not row.any():
            continue
        d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
        starts, ends = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        for s, e in zip(starts, ends):
            out[i, s:e] = e - s
    return out if axis == 1 else out.T


def _box_mean(a: np.ndarray, r: int) -> np.ndarray:
    """Mean over (2r+1)^2 windows (valid region only)."""
    c = np.cumsum(np.cumsum(np.pad(a, ((1, 0), (1, 0))), 0), 1)
    n = 2 * r + 1
    s = c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
    return s / (n * n)


@dataclass
class _Acc:
    line_core: list = field(default_factory=list)
    stroke: list = field(default_factory=list)
    grain: list = field(default_factory=list)
    sat: list = field(default_factory=list)
    hue: list = field(default_factory=list)
    margins: list = field(default_factory=list)
    mat: dict = field(default_factory=dict)


def style_metrics(char: Character, rasters: dict[tuple[str, int], Raster]) -> dict:
    """Numbers for the style checks over the non-FX, non-glow parts."""
    acc = _Acc()
    pad = int(char.atlas.get("pad", 4))
    mats = {k: (_hexrgb(v[0]), _hexrgb(v[1])) for k, v in (char.qa.get("materials") or {}).items()}
    palette = []
    for name, (b, s) in mats.items():
        palette += [(name, 0, b), (name, 1, s)]
    pal_rgb = np.array([p[2] for p in palette]) if palette else None
    for (pname, fi), r in rasters.items():
        part = char.parts[pname]
        if r.blank or _is_fx(pname) or part.channel == "glow":
            continue
        a = r.rgba
        alpha = a[..., 3]
        rgb = a[..., :3].astype(np.float64)
        mx = rgb.max(-1)
        opaque = alpha >= 250
        line = opaque & (mx < LINE_DARK)
        texels_per_unit = r.texel_scale * char.scale
        # margin
        h, w = alpha.shape
        border = np.concatenate([alpha[:pad].ravel(), alpha[h - pad:].ravel(), alpha[:, :pad].ravel(),
                                 alpha[:, w - pad:].ravel()]) if min(h, w) > 2 * pad else alpha.ravel()
        acc.margins.append((pname, fi, int((border > 0).sum())))
        if line.any():
            acc.line_core.append(np.percentile(mx[line], 25))
            # silhouette line pixels: line pixels with a (nearly) transparent 4-neighbour
            tr = alpha < 128
            nb = np.zeros_like(tr)
            nb[1:] |= tr[:-1]
            nb[:-1] |= tr[1:]
            nb[:, 1:] |= tr[:, :-1]
            nb[:, :-1] |= tr[:, 1:]
            ink = (alpha >= 128) & (mx < LINE_DARK)
            sil = ink & nb
            if sil.any():
                run = np.minimum(_runs(ink, 1), _runs(ink, 0))
                acc.stroke += list(run[sil] / texels_per_unit)
        fill = opaque & (mx >= LINE_DARK)
        if fill.sum() > 50:
            px = rgb[fill] / 255.0
            hsv = np.array([colorsys.rgb_to_hsv(*p) for p in px[:: max(1, len(px) // 4000)]])
            acc.sat += list(hsv[:, 1])
            acc.hue += list(hsv[hsv[:, 1] > ACCENT_SAT, 0])
            # grain: 5x5 windows fully inside one flat fill
            if min(h, w) > 8:
                lum = rgb @ np.array([0.299, 0.587, 0.114])
                m = _box_mean(lum, 2)
                v = np.maximum(_box_mean(lum * lum, 2) - m * m, 0.0)
                inside = _box_mean(fill.astype(np.float64), 2) > 0.999
                flat = inside & (np.sqrt(v) < 8.0)          # excludes base/shadow borders
                if flat.any():
                    acc.grain += list(np.sqrt(v[flat])[:: max(1, int(flat.sum()) // 3000)])
            if pal_rgb is not None:
                d = np.linalg.norm(rgb[fill][:, None, :] - pal_rgb[None], axis=-1)
                near = d.argmin(1)
                ok = d[np.arange(len(near)), near] < 40
                for idx, cnt in zip(*np.unique(near[ok], return_counts=True)):
                    name, is_sh, _ = palette[idx]
                    acc.mat.setdefault(name, [0, 0])[is_sh] += int(cnt)
    out: dict = {}
    if acc.line_core:
        out["line_core_max_rgb_p25"] = float(np.median(acc.line_core))
    if acc.stroke:
        out["stroke_median_units"] = float(np.median(acc.stroke))
    if acc.grain:
        g = np.array(acc.grain)
        out["grain_median"] = float(np.median(g))
        out["grain_p90"] = float(np.percentile(g, 90))
    if acc.sat:
        out["saturation_median"] = float(np.median(acc.sat))
        hues = np.array(acc.hue)
        if len(hues):
            hist = np.bincount((hues * 12).astype(int) % 12, minlength=12)
            out["accent_hues"] = int((hist > 0.02 * len(acc.sat)).sum())
        else:
            out["accent_hues"] = 0
    out["margin_violations"] = [(p, f, n) for p, f, n in acc.margins if n]
    if acc.mat:
        per = {k: (s / (b + s) if b + s else 0.0, b + s) for k, (b, s) in acc.mat.items()}
        tot = sum(n for _, n in per.values())
        out["shadow_by_material"] = {k: round(v, 3) for k, (v, _) in per.items()}
        out["shadow_coverage"] = float(sum(v * n for v, n in per.values()) / tot) if tot else 0.0
    return out


def _head_height(char: Character) -> float | None:
    hh = char.qa.get("head_height")
    return float(hh) if hh else None


def style_issues(char: Character, m: dict, disabled: set[str]) -> list[Issue]:
    out = []
    W = "qa style"
    if "line_core" not in disabled and m.get("line_core_max_rgb_p25", 0) > LINE_CORE_MAX:
        out.append(Issue("warning", W, f"line core max(RGB) {m['line_core_max_rgb_p25']:.0f} > {LINE_CORE_MAX}: "
                                       "lines are not near-black (ART_STYLE 2)"))
    hh = _head_height(char)
    if "stroke" not in disabled and hh and "stroke_median_units" in m:
        want = STROKE_K * hh
        got = m["stroke_median_units"]
        if abs(got - want) > STROKE_TOL * want:
            out.append(Issue("warning", W, f"silhouette stroke median {got:.2f} units vs {want:.2f} "
                                           f"(0.018 x head height {hh:g}, +-40 %)"))
    if "grain" not in disabled and "grain_median" in m:
        g, p90 = m["grain_median"], m["grain_p90"]
        if not GRAIN_RANGE[0] <= g <= GRAIN_RANGE[1] or p90 > GRAIN_P90_MAX:
            out.append(Issue("warning", W, f"fill grain median {g:.2f} (want {GRAIN_RANGE[0]}-{GRAIN_RANGE[1]}), "
                                           f"p90 {p90:.2f} (want <= {GRAIN_P90_MAX}) (ART_STYLE 4/8)"))
    if "saturation" not in disabled and "saturation_median" in m:
        if m["saturation_median"] > SAT_MEDIAN_MAX:
            out.append(Issue("warning", W, f"median fill saturation {m['saturation_median']:.0%} > 40 % "
                                           "(Griftlands palettes are muted)"))
        if m.get("accent_hues", 0) > 2:
            out.append(Issue("warning", W, f"{m['accent_hues']} saturated accent hues (> 60 %): at most 2"))
    if "margin" not in disabled and m.get("margin_violations"):
        bad = ", ".join(f"{p}#{f}" for p, f, _ in m["margin_violations"][:6])
        out.append(Issue("warning", W, f"rasters with ink inside the {char.atlas.get('pad', 4)} px pad: {bad}"))
    if "shadow" not in disabled and "shadow_coverage" in m and m["shadow_coverage"] < SHADOW_MIN:
        out.append(Issue("warning", W, f"shadow coverage {m['shadow_coverage']:.0%} < {SHADOW_MIN:.0%}: shadows read "
                                       "as thin crescents next to Klei's graphic shadow masses (ART_STYLE 3)"))
    return out


# --------------------------------------------------------------------------- motion
def ink_hull(r: Raster, char: Character, alpha_min: int = 128) -> np.ndarray | None:
    """(N, 2) points in symbol space (rig units) whose affine image bounds the part's ink:
    the left/right-most inked texel corners of every row."""
    if r.blank:
        return None
    a = r.rgba[..., 3] >= alpha_min
    rows = np.nonzero(a.any(1))[0]
    if not len(rows):
        return None
    left = a[rows].argmax(1)
    right = a.shape[1] - 1 - a[rows][:, ::-1].argmax(1)
    k = r.texel_scale * char.scale
    xs = np.concatenate([left, left, right + 1, right + 1]).astype(np.float64)
    ys = np.concatenate([rows, rows + 1, rows, rows + 1]).astype(np.float64)
    return np.stack([(xs - r.pivot[0]) / k, (ys - r.pivot[1]) / k], 1)


def _feet(char: Character) -> list[tuple[str, str]]:
    """[(slot, bone)] of the feet."""
    names = char.qa.get("feet")
    if names:
        return [(s, char.slot(s).bone) for s in names]
    ends = [ik.end for ik in char.ik]
    return [(s.name, s.bone) for s in char.slots if s.bone in ends and s.visible]


def motion_metrics(char: Character, rasters: dict[tuple[str, int], Raster], rig: Rig | None = None) -> dict:
    rig = rig or Rig(char)
    hulls: dict = {}
    feet = _feet(char)
    out: dict = {"skate": {}, "idle": {}}
    # figure height from the rest pose ink
    rest = rig.evaluate(None, 0.0)
    ys = []
    for st in rest.slots:
        if _is_fx(st.part):
            continue
        hk = (st.part, st.frame)
        if hk not in hulls:
            hulls[hk] = ink_hull(rasters[hk], char) if hk in rasters else None
        h = hulls[hk]
        if h is not None:
            a, b, c, d, tx, ty = st.matrix
            ys.append(b * h[:, 0] + d * h[:, 1] + ty)
    fig_h = float(char.qa.get("figure_height") or (np.concatenate(ys).max() - np.concatenate(ys).min()
                                                     if ys else 0.0))
    out["figure_height"] = fig_h
    head_slot = char.qa.get("head_slot") or ("head" if "head" in char.slot_names else None)
    for an in char.anims.values():
        n = an.frames
        lows: dict[str, list] = {s: [] for s, _ in feet}
        xs: dict[str, list] = {s: [] for s, _ in feet}
        pivots: dict[str, list] = {}
        for k in range(n):
            pose = rig.evaluate(an, float(k))
            by = {st.name: st for st in pose.slots}
            for s, bone in feet:
                st = by.get(s)
                bw = pose.bones[bone]
                xs[s].append(bw[4])
                if st is None:
                    lows[s].append(-1e9)
                    continue
                hk = (st.part, st.frame)
                if hk not in hulls:
                    hulls[hk] = ink_hull(rasters[hk], char)
                h = hulls[hk]
                a, b, c, d, tx, ty = st.matrix
                lows[s].append(float((b * h[:, 0] + d * h[:, 1] + ty).max()) if h is not None else -1e9)
            if an.loop:
                for st in pose.slots:
                    if not _is_fx(st.part):
                        pivots.setdefault(st.name, []).append((st.matrix[4], st.matrix[5]))
        allowed = set()
        for s0, s1 in an.allow_slide:
            allowed.update(range(s0, s1 + 1))
        sk = {}
        for s, _ in feet:
            total, worst = 0.0, []
            for k in range(n - 1):
                if lows[s][k] >= -PLANTED_TOL and lows[s][k + 1] >= -PLANTED_TOL:
                    dx = abs(xs[s][k + 1] - xs[s][k])
                    if dx > SKATE_PER_FRAME and not ({k, k + 1} <= allowed):
                        total += dx
                        worst.append((k + 1, round(dx, 1)))
            sk[s] = {"total": round(total, 1), "frames": sorted(worst, key=lambda t: -t[1])[:5]}
        out["skate"][an.name] = sk
        if an.loop and an.name.startswith("idle") and pivots:
            trav = {nm: (float(np.ptp([p[0] for p in v])), float(np.ptp([p[1] for p in v])))
                    for nm, v in pivots.items()}
            best = max(trav.items(), key=lambda t: max(t[1]))
            out["idle"][an.name] = {"head": trav.get(head_slot), "max_slot": best[0],
                                    "max_travel": max(best[1]), "travel": trav}
    return out


def motion_issues(char: Character, m: dict, disabled: set[str]) -> list[Issue]:
    out = []
    if "skate" not in disabled:
        for an, feet in m["skate"].items():
            for s, v in feet.items():
                if v["total"] > SKATE_TOTAL_WARN:
                    out.append(Issue("warning", f"qa motion anim {an!r}",
                                     f"planted foot {s!r} slides {v['total']:.1f} units sideways (worst frames "
                                     f"{v['frames']}); lift it, pin it, or declare \"allow_slide\""))
    if "idle" not in disabled:
        H = m.get("figure_height") or 0.0
        for an, v in m["idle"].items():
            if not H:
                continue
            head = max(v["head"]) if v["head"] else 0.0
            if v["head"] is not None and head < IDLE_HEAD_MIN * H:
                out.append(Issue("warning", f"qa motion anim {an!r}",
                                 f"idle head travel {head:.1f} units = {head / H:.1%} of figure height "
                                 f"(want >= {IDLE_HEAD_MIN:.1%}): reads frozen at combat size"))
            if v["max_travel"] < IDLE_ANY_MIN * H:
                out.append(Issue("warning", f"qa motion anim {an!r}",
                                 f"largest idle slot travel {v['max_travel']:.1f} units ({v['max_slot']}) "
                                 f"< {IDLE_ANY_MIN:.0%} of figure height"))
    return out


def run_qa(char: Character, rasters: dict[tuple[str, int], Raster], rig: Rig | None = None
           ) -> tuple[list[Issue], dict]:
    """All checks -> (issues, metrics).  Issues are warnings at most."""
    disabled = set(char.qa.get("disable") or [])
    sm = style_metrics(char, rasters)
    mm = motion_metrics(char, rasters, rig)
    issues = style_issues(char, sm, disabled) + motion_issues(char, mm, disabled)
    return issues, {"style": sm, "motion": {"figure_height": mm["figure_height"], "skate": mm["skate"],
                                            "idle": {k: {kk: vv for kk, vv in v.items() if kk != "travel"}
                                                     for k, v in mm["idle"].items()}}}
