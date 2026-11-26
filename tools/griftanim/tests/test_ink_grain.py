"""ink.py (vector inking helpers) and the atlas/part paper-grain option."""
from __future__ import annotations

import io
import math

import numpy as np
import pytest
from PIL import Image

from griftanim import ink
from griftanim.atlas import apply_grain, rasterize_character
from griftanim.character import CharacterError, load_character

from charfixture import write_character


# ------------------------------------------------------------------ ink
def test_curve_passes_through_points_and_keeps_corners():
    pts = [ink.C(0, 0), ink.P(50, -20), ink.C(100, 0), ink.P(50, 40)]
    pl = ink.curve(pts, closed=True, step=1.0)
    for p in pts:
        d = np.hypot(pl.xy[:, 0] - p.x, pl.xy[:, 1] - p.y).min()
        assert d < 1e-6, p
    # corners are flagged at the control point samples
    assert pl.corner.sum() == 2
    # straight run between two corners stays straight when both ends are corners
    st = ink.curve([ink.C(0, 0), ink.C(100, 0), ink.C(100, 50)], closed=False, step=1.0)
    first = st.xy[st.xy[:, 0] < 99.9]
    assert np.allclose(first[:, 1], 0.0, atol=1e-9)


def test_width_multipliers_interpolate():
    pl = ink.curve([ink.P(0, 0, 0.0), ink.P(100, 0, 1.0)], closed=False, step=1.0)
    assert pl.w[0] == 0.0 and pl.w[-1] == 1.0
    assert np.all(np.diff(pl.w) >= -1e-12)


def _poly_area(xy):
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * abs(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def test_outline_is_outside_the_fill_and_thicker_away_from_the_light():
    circle = [ink.P(50 * math.cos(math.radians(a)), 50 * math.sin(math.radians(a))) for a in range(0, 360, 30)]
    pl = ink.curve(circle, True, 1.0)
    out = ink._outline_polygon(pl, 2.0, 0.55)
    r = np.hypot(out[:, 0], out[:, 1])
    assert r.min() > 50.0 - 0.05                      # never inside the form
    # light from the upper left: the lower-right rim gets the thickest line
    ang = np.degrees(np.arctan2(out[:, 1], out[:, 0]))
    lower_right = r[(ang > 30) & (ang < 80)].mean()
    upper_left = r[(ang < -100) & (ang > -150)].mean()
    assert lower_right - 50 > 1.5 * (upper_left - 50)
    # either winding gives an outward outline
    out2 = ink._outline_polygon(ink.curve(list(reversed(circle)), True, 1.0), 2.0, 0.55)
    assert np.hypot(out2[:, 0], out2[:, 1]).min() > 50.0 - 0.05
    # w = 0 hides the line (polygon tucked 0.7 inside the fill)
    hidden = ink._outline_polygon(ink.curve([ink.P(p.x, p.y, 0.0) for p in circle], True, 1.0), 2.0, 0.55)
    assert np.hypot(hidden[:, 0], hidden[:, 1]).max() < 50.0


def test_stroke_tapers_to_points():
    pl = ink.curve([ink.P(0, 0), ink.P(50, 10), ink.P(100, 0)], closed=False, step=1.0)
    poly = ink._stroke_polygon(pl, 4.0, (0.3, 0.3))
    n = len(pl.xy)
    left, right = poly[:n], poly[n:][::-1]
    width = np.hypot(*(left - right).T)
    assert width[0] < 1e-6 and width[-1] < 1e-6
    assert width.max() == pytest.approx(4.0, rel=0.02)


def test_limb_outline_and_cap_widths():
    pts = ink.limb([(0, -10, 10), (50, -8, 8), (100, -6, 6)], top_cap=8, bottom_cap=6, top_w=0.0, bottom_w=1.0)
    ws = [p.w for p in pts]
    assert 0.0 in ws and max(ws) == 1.0
    pl = ink.curve(pts, True, 1.0)
    assert pl.xy[:, 1].min() == pytest.approx(-8, abs=0.5) and pl.xy[:, 1].max() == pytest.approx(106, abs=0.5)


def test_ink_document_renders_and_clips():
    cairosvg = pytest.importorskip("cairosvg")
    k = ink.Ink(line=2.0, prefix="t_")
    k.shape([ink.P(10, 10), ink.P(90, 10), ink.P(90, 90), ink.P(10, 90)], "#c08040", "#603020", shift=(-6, -6),
            lights=[([ink.C(0, 0), ink.C(30, 0), ink.C(30, 30), ink.C(0, 30)], "#ffffff")])
    k.stroke([ink.P(20, 50), ink.P(80, 50)], 3.0)
    svg = k.svg()
    assert 'clipPath id="t_1"' in svg
    x, y, w, h = k.view()
    assert x <= 8 and y <= 8 and x + w >= 92 and y + h >= 92          # bbox includes the outline
    img = np.asarray(Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), scale=1))).convert("RGBA"))
    ox, oy = -x, -y
    px = lambda X, Y: img[int(Y + oy), int(X + ox)]
    assert tuple(px(85, 85)[:3]) == (0x60, 0x30, 0x20)        # lower-right crescent = shadow tone
    assert tuple(px(40, 30)[:3]) == (0xc0, 0x80, 0x40)        # base colour
    assert tuple(px(15, 15)[:3]) == (255, 255, 255)           # highlight, clipped to the form
    assert px(5, 5)[3] == 0                                   # ... and not outside it
    assert px(50, 50)[:3].max() < 40                          # the stroke


def test_shade_and_mix():
    assert ink.mix("#000000", "#ffffff", 0.5) == "#808080"
    s = ink.shade("#c0a080", 0.7, 0.0, 1.0)
    assert max(ink.hexrgb(s)) == pytest.approx(max(ink.hexrgb("#c0a080")) * 0.7, abs=1 / 255)


# ------------------------------------------------------------------ grain
def _flat(rgb=(128, 128, 128), size=64):
    a = np.zeros((size, size, 4), np.uint8)
    a[8:-8, 8:-8, :3] = rgb
    a[8:-8, 8:-8, 3] = 255
    a[20:24, 8:-8, :3] = 0                    # a black "line"
    return a


def test_apply_grain_properties():
    a = _flat()
    assert np.array_equal(apply_grain(a, 0, "x"), a)                   # 0 = off
    g1, g2 = apply_grain(a, 2.0, "part/0"), apply_grain(a, 2.0, "part/0")
    assert np.array_equal(g1, g2)                                       # deterministic
    assert not np.array_equal(g1, apply_grain(a, 2.0, "part/1"))        # seeded per part/frame
    assert np.array_equal(g1[..., 3], a[..., 3])                        # alpha untouched
    assert np.all(g1[a[..., 3] == 0] == 0)                              # transparent stays empty
    assert np.all(g1[20:24, 8:-8, :3] == 0)                             # black lines stay black
    fill = g1[30:-8, 8:-8, 0].astype(float)
    assert 1.0 < fill.std() < 3.5 and abs(fill.mean() - 128) < 1.5


def test_grain_option_parsing_and_glow_exclusion(tmp_path):
    root = write_character(tmp_path / "c")
    import json
    from griftanim.character import parse_jsonc
    cj = root / "character.json"
    d = parse_jsonc(cj.read_text(), str(cj))
    d.setdefault("atlas", {})["grain"] = 2.0
    first = next(iter(d["parts"]))
    d["parts"][first]["grain"] = 0
    cj.write_text(json.dumps(d))
    c = load_character(root)
    assert c.atlas["grain"] == 2.0 and c.parts[first].grain == 0
    plain = rasterize_character(c)
    d["atlas"]["grain"] = 0.0
    cj.write_text(json.dumps(d))
    c0 = load_character(root)
    base = rasterize_character(c0)
    assert np.array_equal(plain[(first, 0)].rgba, base[(first, 0)].rgba)        # part override 0 = off
    changed = [k for k in base if not base[k].blank and not np.array_equal(plain[k].rgba, base[k].rgba)]
    assert changed                                                                # the others got grain
    # glow-channel parts never get grain (ART_STYLE 4: glow fills have none)
    d["atlas"]["grain"] = 2.0
    del d["parts"][first]["grain"]
    d["parts"][first]["channel"] = "glow"
    cj.write_text(json.dumps(d))
    glow = rasterize_character(load_character(root))
    assert np.array_equal(glow[(first, 0)].rgba, base[(first, 0)].rgba)
    d["atlas"]["grain"] = -1
    cj.write_text(json.dumps(d))
    with pytest.raises(CharacterError):
        load_character(root)
