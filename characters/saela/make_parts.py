#!/usr/bin/env python3
"""Saela Corrow - parts and rig generator.

Run:  python3 characters/saela/make_parts.py   (writes parts/*.svg, character.json, preview/model_sheet.svg)

Every part is drawn in ONE shared coordinate space: the rest-pose model sheet, origin on the ground
between the feet, +y down, facing right (docs/pipeline/AUTHORING.md 3).  A part's pivot is simply the
global position of its joint, so joints line up by construction and the bone rest positions in
character.json are computed from the same JOINTS table (child joint - parent joint).

Line work, cel shadows and brush strokes come from griftanim.ink (ART_STYLE.md 2-3); the paper grain
is added at rasterisation time (character.json "atlas": {"grain": ...}).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools" / "griftanim"))
from griftanim.ink import C, Ink, P, limb, mix, move, rot, scale_pts, shade  # noqa: E402
import colorsys  # noqa: E402

OUT = HERE / "parts"

# ----------------------------------------------------------------------------------------- palette
INK = "#140d0e"
PAL = {
    "skin": "#dcae8c", "skin_sh": "#b07462", "skin_hl": "#efcdb2", "blush": "#d08877",
    "hair": "#403b62", "hair_sh": "#29233f", "hair_hl": "#625d8c",
    "iris": "#2cc3bd", "iris_sh": "#16707a", "pupil": "#0e1a1e", "sclera": "#f3eee6", "glint": "#ffffff",
    "jacket": "#5c7266", "jacket_sh": "#3c4e50", "jacket_hl": "#7c9386",
    "trim": "#b39a62", "trim_sh": "#7d6238",
    "suit": "#34363e", "suit_sh": "#24222c",
    "pants": "#4b4e5a", "pants_sh": "#33323f",
    "boot": "#6e4b37", "boot_sh": "#4b2f28", "sole": "#2b201c",
    "metal": "#8e959a", "metal_sh": "#5e6169", "metal_hl": "#c8cecf",
    "sash": "#c9592b", "sash_sh": "#8e3024", "sash_hl": "#e27c47",
    "glove": "#3d322d", "glove_sh": "#2a2120",
    "blade": "#aab4ba", "blade_sh": "#6f7883", "edge": "#86f5ec", "edge2": "#2fcac3",
    "lip": "#b5655a", "mouth": "#5a1f22", "teeth": "#f1ece4", "tongue": "#c0625d",
}
# r5 retone (art review: "values clearly lighter and flatter than Klei's"): light base values down ~14 %
# (skin 6 %, faces must stay readable; dark cloth 5 %) and every shadow tone at 0.65-0.76x its base value,
# keeping each pair's hand-picked hue shift and saturation ratio (ART_STYLE 3: value x0.6-0.8).
BASE_VALUE = {"skin": 0.94}


def _base_factor(v: float) -> float:
    return 0.86 if v > 0.5 else 0.95            # dark materials are dark already


def _shadow_ratio(v: float) -> float:
    """Shadow value / base value: ~0.65 for light materials, ~0.76 for dark ones (Klei's dark Drusk flesh
    pair is 0.78), so dark cloth never crushes into the line colour."""
    return 0.80 - 0.18 * v


def _retone(pal: dict) -> dict:
    out = dict(pal)
    for k, base in pal.items():
        sh = pal.get(k + "_sh")
        if sh is None or k in ("iris",):          # the eye accent keeps its value
            continue
        hb, sb, vb = colorsys.rgb_to_hsv(*(int(base[i:i + 2], 16) / 255 for i in (1, 3, 5)))
        hs, ss, vs = colorsys.rgb_to_hsv(*(int(sh[i:i + 2], 16) / 255 for i in (1, 3, 5)))
        dh = ((hs - hb + 0.5) % 1.0 - 0.5) * 360.0
        f = BASE_VALUE.get(k, _base_factor(vb))
        new_base = shade(base, f, 0.0, 1.0)
        out[k] = new_base
        out[k + "_sh"] = shade(new_base, _shadow_ratio(vb * f), dh, (ss / sb) if sb > 0.02 else 1.0)
        if k + "_hl" in pal:
            out[k + "_hl"] = shade(pal[k + "_hl"], f, 0.0, 1.0)
    return out


PAL = _retone(PAL)
PAL["sleeve"] = mix(PAL["jacket"], PAL["jacket_sh"], 0.28)     # near sleeve one step darker than the jacket
PAL["sleeve_sh"] = shade(PAL["sleeve"], 0.72, -8, 1.05)
PAL["strap"], PAL["strap_sh"] = shade(PAL["boot"], 0.82, 0.0, 1.0), shade(PAL["boot_sh"], 0.82, 0.0, 1.0)
FAR = 0.88          # far-side limbs: value x 0.88 (ART_STYLE 5: 5-8 % darker, a touch more for depth)


def far(c: str) -> str:
    return shade(c, FAR, 0.0, 1.0)


# ----------------------------------------------------------------------------------------- joints
# Global rest-pose positions (rig units).  Figure: crown -452, chin -383 -> head ~ 67 units, ~6.8 heads.
JOINTS = {
    "root":        (0, 0),
    "hips":        (0, -236),
    "torso":       (-2, -262),
    "neck":        (-6, -358),
    "head":        (-6, -389),
    "side_lock":   (-18, -431),
    "ahoge":       (1, -462),
    "hair_tail_1": (-27, -449),
    "hair_tail_2": (-74, -412),
    "upper_arm_r": (-22, -350),
    "lower_arm_r": (-24, -276),
    "hand_r":      (-25, -212),
    "weapon":      (-25, -192.5),   # grip axis: hand joint + 16 x 1.22 (r5 bigger hands)
    "upper_arm_l": (17, -352),
    "lower_arm_l": (19, -278),
    "hand_l":      (20, -214),
    "thigh_r":     (-11, -228),
    "shin_r":      (-13, -124),
    "foot_r":      (-14, -20),
    "thigh_l":     (11, -230),
    "shin_l":      (13, -126),
    "foot_l":      (14, -20),
    "sash_1":      (-31, -256),
    "sash_2":      (-44, -196),
}

# ----------------------------------------------------------------------------------------- helpers
DOCS: dict[str, list[tuple[str, Ink]]] = {}     # part -> [(frame name, drawing)]
LINE = 1.25         # silhouette line (r5: was 1.5, a heavy "sticker" contour; k ~ 0.019 x head height)
FINE = 0.9          # interior lines
HATCH = 0.6
# shadow masses (ART_STYLE 3, r5): fraction of each form on the side away from the light.  Faces and
# small features get none (expression must read); the skull a little.
MASS = {"head": None, "neck": 0.3, "eyes": None, "mouth": None, "brows": None, "ahoge": 0.3}
MASS_DEFAULT = 0.42


def new(part: str, line: float = LINE) -> Ink:
    k = Ink(ink=INK, line=line, prefix=f"{part}_", shade_amt=0.9)
    k.lit_min = 0.16                       # lit edges thin almost to nothing (lost edges, varied weight)
    k.mass = MASS.get(part, MASS_DEFAULT)
    return k


def add(part: str, k: Ink, frame: str = "0") -> None:
    DOCS.setdefault(part, []).append((frame, k))


def pts(*xy, w=1.0):
    return [P(x, y, w) for x, y in zip(xy[::2], xy[1::2])]


# ============================================================================================ HEAD
def draw_head() -> None:
    k = new("head")
    # skull + face: chin at (13,-383); face contour on the right (far cheek), jaw on the bottom
    face = [C(14.5, -380.5, 0.55), P(21, -387), P(25, -396.5), P(26.8, -406), P(26.4, -414.5),
            P(25, -423), P(24.6, -432), P(19, -444), P(6, -452), P(-10, -454), P(-26, -447),
            P(-34, -433), P(-35, -417), P(-31, -404), P(-24, -397, 0.4), P(-15, -397, 0.8),
            P(-4, -390), P(6, -384.5)]
    sh = PAL["skin_sh"]
    k.shape(face, PAL["skin"], sh, shift=(-2.2, -2.6),
            shadows=[
                # hair cast shadow under the fringe (zigzag lower edge shows between bang tips)
                ([P(-40, -470), P(30, -470), P(30, -433), C(25, -429), P(20, -434), C(14, -426),
                  P(9, -433), C(2, -427), P(-4, -433), C(-10, -429), P(-18, -434), C(-26, -424),
                  P(-40, -420)], sh),
                # far-side cheek plane: one angular shadow wedge from the cheekbone to the chin
                ([C(27.5, -413), P(24.6, -404), P(23.2, -395), C(17, -383.5), P(30, -380), P(31, -405)], sh),
                # under-jaw plane toward the neck
                ([C(-22, -398.5), P(-8, -394), C(6, -387.8), P(9, -378), P(-26, -378)], sh),
            ])
    # nose: a small wedge on the shadow side plus the tip tick (lit-side line omitted, ART_STYLE 6)
    k.poly([C(17.2, -404.8), P(18.5, -402.4), C(19.2, -400.8), C(16.6, -401.2)], sh)
    k.stroke([P(17.0, -405.4), P(18.4, -403.0), P(19.4, -401.0)], 0.85, (0.6, 0.15))
    k.stroke([P(19.2, -400.4), P(17.2, -400.3)], 0.75, (0.1, 0.6))
    # blush hatching on the near cheek (three short graphic strokes, not a gradient)
    for i in range(3):
        x = 0.5 + i * 2.4
        k.stroke([P(x + 1.0, -404.2), P(x - 0.4, -401.4)], 0.5, (0.4, 0.4), PAL["blush"], opacity=0.8)
    # ear (near side), half hidden by the side lock
    ear = [P(-14, -417), P(-19, -418.5), P(-22, -412), P(-21, -405), P(-17.5, -401.5), P(-14.5, -403)]
    k.shape(ear, PAL["skin"], sh, shift=(-1.0, -1.0), line=1.0,
            strokes=[([P(-15.5, -414.5), P(-19.2, -414.5), P(-19.6, -409), P(-17.2, -406)], 0.65, (0.25, 0.35))])
    add("head", k)


# --------------------------------------------------------------------------------------- EYES
EYE_N = dict(cx=0.0, cy=-413.0)     # near eye centre
EYE_F = dict(cx=17.0, cy=-413.0)    # far eye centre (foreshortened)


def _eye_open(k: Ink, near: bool, lid: float = 0.0, angry: float = 0.0, look: float = 0.0) -> None:
    """One open eye.  ``lid`` 0..1 lowers the upper lid (1 = nearly shut); ``angry`` slants the lid
    down toward the nose; ``look`` shifts the iris (+ = toward the face front)."""
    if near:
        o, i = (-9.2, -412.2), (7.5, -411.0)           # outer corner (back), inner corner (nose side)
        top = [(-4.5, -417.8), (1.5, -419.2), (5.6, -416.0)]
        bot = [(3.0, -407.8), (-3.5, -407.6)]
        icx, icy, irx, iry = 1.2 + look, -412.6, 4.2, 5.7
        flick = [(-8.5, -412.6), (-11.6, -414.4), (-13.0, -417.4)]
        spike = [(-6.8, -416.4), (-10.2, -420.4)]
        lower = [(-6.8, -408.6), (-1.0, -406.9)]
    else:
        o, i = (22.8, -413.0), (12.0, -411.2)
        top = [(19.6, -418.4), (15.0, -417.8), (13.0, -415.4)]
        bot = [(14.2, -408.0), (19.4, -408.0)]
        icx, icy, irx, iry = 16.2 + look * 0.7, -412.6, 3.1, 5.5
        flick = [(22.8, -413.6), (24.8, -415.4), (25.6, -418.0)]
        spike = None
        lower = [(21.2, -409.2), (17.0, -407.3)]
    # lid: interpolate the top points toward the corners' mid line
    mid_y = (o[1] + i[1]) / 2 - 1.0
    tp = []
    for n, (x, y) in enumerate(top):
        yy = y + (mid_y + 1.5 - y) * lid
        # angry: inner side (nose) pressed down harder
        frac = (x - o[0]) / (i[0] - o[0])
        yy += angry * 3.6 * max(0.0, frac - 0.15)
        tp.append((x, yy))
    if near:
        sclera = [C(*o)] + [P(*p) for p in tp] + [C(*i)] + [P(*p) for p in bot]
    else:
        sclera = [C(*i)] + [P(*p) for p in reversed(tp)] + [C(*o)] + [P(*p) for p in reversed(bot)]
    pl = k.shape(sclera, PAL["sclera"], None, line=0.0, outline=False,
                 shadows=[  # iris (two tones), pupil, upper-lid shadow on the sclera
                     ([P(icx - irx, icy), P(icx, icy - iry), P(icx + irx, icy), P(icx, icy + iry)], PAL["iris"]),
                     ([P(icx - irx - 1, icy - 1.4), P(icx, icy - iry - 1), P(icx + irx + 1, icy - 1.4),
                       P(icx, icy - iry - 3)], PAL["iris_sh"]),
                     ([P(icx - irx * 0.45, icy + 0.4), P(icx, icy - iry * 0.5), P(icx + irx * 0.45, icy + 0.4),
                       P(icx, icy + iry * 0.55)], PAL["pupil"]),
                     ([P(icx - irx * 0.75, icy + iry * 0.55), P(icx, icy + iry * 0.95), P(icx + irx * 0.75,
                       icy + iry * 0.55), P(icx, icy + iry * 0.3)], mix(PAL["iris"], "#ffffff", 0.35)),
                     ([C(o[0] - 2, o[1] - 6)] + [P(x, y + 1.6) for x, y in tp] + [C(i[0] + 2, i[1] - 6)],
                      "#cfc6c4"),
                 ])
    # glints (hard, white, upper-left = toward the light; >= 5 px at 2 texels/unit)
    gx, gy = icx - irx * 0.42, icy - iry * 0.42 + lid * 3
    if lid < 0.75:
        k.circle(gx, gy, 1.35, PAL["glint"])
        k.circle(icx + irx * 0.4, icy + iry * 0.45, 0.6, PAL["glint"])
    # upper lash line: the heaviest stroke on the face, with the outer flick
    if near:
        lash = [P(*flick[2]), P(*flick[1]), P(*o)] + [P(*p) for p in tp] + [P(i[0] + 0.3, i[1] - 0.2)]
        k.stroke(lash, 2.3, (0.12, 0.32))
        k.stroke([P(*spike[0]), P(*spike[1])], 1.2, (0.05, 0.8))
    else:
        lash = [P(i[0] - 0.3, i[1] - 0.2)] + [P(*p) for p in reversed(tp)] + [P(*o), P(*flick[1]), P(*flick[2])]
        k.stroke(lash, 2.0, (0.3, 0.12))
    k.stroke([P(*lower[0]), P(*lower[1])], 0.8, (0.2, 0.6))


BROW = "#1c1727"        # r5: near-black indigo, drawn OVER the fringe (anime convention) with a light rim


def _brows(k: Ink, mood: str) -> None:
    """Brows: thick angular wedges (ART_STYLE 6: Klei puts most expression in the brows).  r5: their own
    part, drawn over the fringe with a thin hair-highlight rim so they read on dark hair."""
    if mood == "neutral":
        n = [(7.0, -425.0), (0.0, -427.6), (-8.5, -426.2)]
        f = [(12.5, -425.4), (17.5, -427.8), (22.8, -426.8)]
    elif mood == "angry":
        n = [(8.0, -420.6), (0.0, -424.6), (-10.0, -428.2)]
        f = [(11.6, -421.0), (17.5, -424.8), (24.0, -428.2)]
    elif mood == "worried":
        n = [(7.0, -428.4), (0.5, -427.2), (-8.5, -423.4)]
        f = [(12.5, -428.6), (17.8, -427.2), (22.8, -423.8)]
    elif mood == "knit":        # pain: inner ends pulled up and together
        n = [(6.0, -429.6), (0.0, -426.4), (-8.5, -423.0)]
        f = [(13.5, -429.8), (18.2, -426.4), (22.8, -423.6)]
    elif mood == "raised":      # surprise
        n = [(7.0, -428.6), (0.0, -431.4), (-8.5, -429.6)]
        f = [(12.5, -429.0), (17.5, -431.6), (22.8, -430.2)]
    else:   # "soft" (closed, defeated)
        n = [(7.0, -424.4), (0.0, -426.0), (-8.5, -424.4)]
        f = [(12.5, -424.8), (17.5, -426.0), (22.8, -425.0)]
    for pts_, w in ((n, 2.6), (f, 2.2)):
        k.stroke([P(*p) for p in pts_], w + 0.9, (0.04, 0.95), PAL["hair_hl"])
        k.stroke([P(*p) for p in pts_], w, (0.04, 0.95), BROW)


def _eye_closed(k: Ink, near: bool, squeeze: bool = False) -> None:
    if near:
        if squeeze:      # r5: tightly squeezed lids with creases (was a chibi ">" mark)
            k.stroke([P(-12.5, -413.8), P(-6.5, -411.0), P(0.5, -410.0), P(7.2, -412.4)], 2.5, (0.12, 0.2))
            k.stroke([P(-9.0, -408.4), P(-2.5, -407.0), P(3.8, -408.2)], 1.0, (0.2, 0.4))
            k.stroke([P(-13.4, -417.4), P(-10.8, -415.2)], 0.7, (0.2, 0.5))
            k.stroke([P(-13.8, -410.4), P(-11.2, -410.0)], 0.6, (0.2, 0.5))
            k.stroke([P(-6.5, -416.6), P(0.5, -416.0), P(6.0, -417.4)], 0.7, (0.3, 0.3), PAL["skin_sh"])
        else:
            k.stroke([P(-12.5, -414.2), P(-8.5, -411.8), P(-1.0, -409.6), P(6.0, -410.8), P(7.8, -412.0)],
                     2.2, (0.12, 0.25))
            k.stroke([P(-7.5, -411.5), P(-10.0, -409.0)], 1.0, (0.05, 0.8))
    else:
        if squeeze:
            k.stroke([P(12.0, -412.4), P(16.0, -410.4), P(21.0, -410.8), P(24.6, -413.6)], 2.2, (0.2, 0.12))
            k.stroke([P(14.0, -407.6), P(19.2, -407.4)], 0.9, (0.3, 0.3))
            k.stroke([P(25.2, -416.6), P(23.2, -414.8)], 0.6, (0.3, 0.4))
            k.stroke([P(13.5, -416.6), P(19.0, -416.8)], 0.6, (0.3, 0.3), PAL["skin_sh"])
        else:
            k.stroke([P(12.0, -411.8), P(15.5, -409.8), P(20.5, -410.6), P(23.2, -412.4), P(25.0, -415.0)],
                     2.0, (0.25, 0.12))


def draw_eyes() -> None:
    frames = {
        "open":    lambda k: (_eye_open(k, True), _eye_open(k, False)),
        "half":    lambda k: (_eye_open(k, True, lid=0.55), _eye_open(k, False, lid=0.55)),
        "closed":  lambda k: (_eye_closed(k, True), _eye_closed(k, False)),
        "angry":   lambda k: (_eye_open(k, True, lid=0.25, angry=1.0, look=0.6),
                              _eye_open(k, False, lid=0.25, angry=1.0, look=0.6)),
        "hurt":    lambda k: (_eye_closed(k, True, squeeze=True), _eye_closed(k, False, squeeze=True)),
        "wide":    lambda k: (_eye_open(k, True, lid=-0.15, look=-0.4), _eye_open(k, False, lid=-0.15, look=-0.4)),
    }
    for name, fn in frames.items():
        k = new("eyes")
        fn(k)
        add("eyes", k, name)
    for mood in ("neutral", "soft", "angry", "worried", "knit", "raised"):
        k = new("brows")
        _brows(k, mood)
        add("brows", k, mood)


# --------------------------------------------------------------------------------------- MOUTH
def draw_mouth() -> None:
    sh = PAL["skin_sh"]

    def lipshadow(k):
        k.stroke([P(10.2, -389.0), P(12.0, -388.4), P(13.8, -389.0)], 0.8, (0.4, 0.4), sh)

    k = new("mouth")
    k.stroke([P(8.2, -392.4), P(11.5, -392.0), P(15.2, -392.6)], 1.15, (0.25, 0.3))
    lipshadow(k)
    add("mouth", k, "neutral")

    k = new("mouth")
    k.stroke([P(7.2, -394.4), P(9.5, -392.4), P(12.5, -392.0), P(15.4, -392.8)], 1.15, (0.2, 0.3))
    k.stroke([P(7.0, -393.8), P(6.4, -395.6)], 0.6, (0.1, 0.7))
    lipshadow(k)
    add("mouth", k, "smirk")

    # shout: open, upper teeth, tongue
    k = new("mouth")
    shout = [C(6.6, -394.6, 0.8), P(11.2, -395.6), C(16.6, -394.8, 0.8), P(15.6, -389.0), P(11.6, -385.8),
             P(8.0, -389.2)]
    k.shape(shout, PAL["mouth"], None, line=1.05, shift=None,
            shadows=[([C(6.0, -396), C(17, -396), C(16.2, -393.2), P(11.5, -392.6), C(7.0, -393.0)], PAL["teeth"]),
                     ([P(8.5, -387), P(11.5, -390.2), P(15.0, -388.0), P(12.0, -384.0)], PAL["tongue"])])
    add("mouth", k, "shout")

    # grit: clenched teeth
    k = new("mouth")
    grit = [C(6.4, -394.6), P(11.4, -395.2), C(16.4, -394.6), C(15.8, -389.6), P(11.2, -389.0), C(7.0, -389.6)]
    k.shape(grit, PAL["teeth"], None, line=1.05, shift=None,
            shadows=[([C(5, -389.0), C(18, -389.0), C(18, -387.0), C(5, -387.0)], "#cbbfb3")],
            strokes=[([P(6.6, -392.2), P(11.4, -392.0), P(16.2, -392.3)], 0.7, (0.0, 0.0)),
                     ([P(9.6, -395), P(9.6, -389.2)], 0.55, (0, 0)), ([P(12.8, -395.2), P(12.8, -389.2)], 0.55, (0, 0))])
    add("mouth", k, "grit")

    # hurt: r5 grimace - clenched teeth bared, corners dragged down (was a small wavy open mouth)
    k = new("mouth")
    hurt = [C(5.8, -393.4, 0.8), P(11.0, -394.9), C(16.8, -393.6, 0.8), P(17.2, -390.4), C(15.6, -388.6),
            P(11.0, -389.6), C(6.4, -388.8), P(5.2, -390.6)]
    k.shape(hurt, PAL["teeth"], None, line=1.05, shift=None,
            shadows=[([C(4, -389.6), C(19, -389.6), C(19, -387.0), C(4, -387.0)], "#cbbfb3")],
            strokes=[([P(5.8, -391.6), P(11.0, -391.0), P(16.6, -391.4)], 0.7, (0.0, 0.0)),
                     ([P(9.0, -394.6), P(9.2, -389.4)], 0.5, (0, 0)), ([P(13.2, -394.6), P(13.0, -389.4)], 0.5, (0, 0))])
    k.stroke([P(5.6, -390.2), P(4.6, -387.4)], 0.7, (0.1, 0.6))
    k.stroke([P(17.0, -390.4), P(17.8, -387.6)], 0.7, (0.1, 0.6))
    k.stroke([P(9.0, -386.6), P(11.2, -386.0), P(13.4, -386.6)], 0.6, (0.4, 0.4), PAL["skin_sh"])
    add("mouth", k, "hurt")


# ============================================================================================ HAIR
def hair_shape(k: Ink, pts_, lights=(), strand=(), shift=(-2.6, -3.0), line=LINE) -> None:
    k.shape(pts_, PAL["hair"], PAL["hair_sh"], shift=shift, line=line,
            lights=[(p, PAL["hair_hl"]) for p in lights],
            strokes=[(s, 0.8, (0.15, 0.55), PAL["hair_sh"]) for s in strand])


def draw_hair() -> None:
    T = 0.12            # line width multiplier at lock tips (brush taper)
    # ---- back mass (behind the head): only its rim and the nape spikes show
    k = new("hair_back")
    back = [P(8, -452), P(-10, -460), P(-29, -455), P(-41, -442), P(-46, -424), P(-44, -407),
            C(-44, -388, T), P(-37, -400), C(-33, -383, T), P(-27, -396), C(-20, -386, T), P(-17, -398),
            P(-12, -418), P(0, -440)]
    hair_shape(k, back, strand=[[P(-40, -430), P(-38, -410), P(-40, -395)], [P(-30, -420), P(-30, -402)]])
    add("hair_back", k)

    # ---- front cap + fringe (spiky bangs) on the head
    k = new("hair_front")
    front = [C(-31, -396.5, 0.6), P(-39.5, -410), P(-41.5, -429), P(-37, -447), P(-26, -459),
             P(-12, -465), P(4, -464), P(16, -459), P(25, -451), P(30.5, -442),
             P(32.5, -431), C(32, -406, T),                                     # far-side lock tip
             P(27.6, -421), C(23.5, -416.5, T), P(20.5, -429), C(10.8, -416, T),  # lock between the eyes
             P(8.5, -430.5), C(2.5, -423.5, T), P(-2, -432.5), C(-9.5, -424.5, T), P(-12.5, -431),
             C(-17.5, -427, T), P(-19.5, -431), P(-23.5, -425), P(-25.5, -416), P(-25.5, -405),
             C(-23.5, -398.5, 0.5)]
    ring = [C(-33, -445), P(-22, -455), P(-5, -458), P(12, -454.5), C(23, -448), P(18, -445.5), C(13, -449),
            P(7, -444.5), C(1, -449.5), P(-5, -445), C(-11, -450), P(-17, -445.5), C(-23, -450.5), P(-30, -440)]
    strands = [[P(-6, -455), P(-2, -444), P(1.5, -428)], [P(12, -452), P(13.5, -440), P(11.5, -421)],
               [P(-18, -452), P(-15, -440), P(-11, -430)], [P(22, -449), P(27, -436), P(30, -416)],
               [P(-30, -446), P(-35, -430), P(-34, -410)], [P(-26, -440), P(-29, -422), P(-29, -406)]]
    hair_shape(k, front, lights=[ring], strand=strands, shift=(-2.4, -3.4))
    add("hair_front", k)

    # ---- ahoge: one thin lock springing from the crown, swept back (own bone: bounces on hits)
    k = new("ahoge")
    aho = [P(-3, -461), P(3.5, -462), P(0.5, -470), P(-6, -477), C(-17, -479, T), P(-8, -473.5), P(-4, -467)]
    hair_shape(k, aho, shift=(-1.2, -1.6), line=1.3)
    add("ahoge", k)

    # ---- side lock (own bone, sways): hangs in front of the ear down past the jaw
    k = new("side_lock")
    lock = [P(-24, -437), P(-15, -437), P(-12, -420), P(-10.5, -402), C(-8.5, -374, T), P(-14.5, -394),
            C(-18.5, -381, T), P(-19, -400), P(-22.5, -420)]
    hair_shape(k, lock, strand=[[P(-17, -433), P(-15, -412), P(-12.5, -392)]], shift=(-1.8, -2.4), line=1.3)
    add("side_lock", k)

    # ---- ponytail: two bones.  tail_1 = the tie and the rising arc, tail_2 = the falling spiky tail
    k = new("hair_tail_2")
    t2 = [P(-87, -425), P(-65, -424), P(-60, -400), P(-57, -375), C(-52, -334, T), P(-63, -360),
          C(-65, -322, T), P(-72, -352), C(-82, -318, T), P(-82, -350), C(-97, -334, T), P(-91, -368),
          P(-92, -400)]
    hair_shape(k, t2, lights=[[C(-84, -412), P(-72, -414), C(-66, -404), P(-74, -398), C(-82, -401)]],
               strand=[[P(-74, -418), P(-70, -380), P(-64, -345)], [P(-84, -410), P(-84, -380), P(-80, -350)]],
               shift=(-2.6, -3.0))
    add("hair_tail_2", k)

    k = new("hair_tail_1")
    t1 = [P(-21, -453), P(-30, -466), P(-50, -470), P(-72, -460), P(-88, -440), P(-93, -418),
          C(-97, -394, T), P(-86, -408), C(-80, -390, T), P(-74, -404), C(-66, -393, T), P(-64, -414),
          P(-52, -440), P(-36, -448)]
    hair_shape(k, t1, lights=[[C(-34, -460), P(-50, -465), P(-70, -456), C(-80, -444), P(-70, -449),
                                C(-62, -444), P(-55, -455), C(-44, -452)]],
               strand=[[P(-40, -458), P(-64, -452), P(-80, -430), P(-86, -410)],
                       [P(-48, -448), P(-66, -440), P(-74, -418)]], shift=(-2.4, -3.2))
    # the tie: orange cord wrapped round the tail root (the sash accent repeated)
    tie = [P(-20, -459), P(-27, -462), P(-33, -452), P(-30, -440), P(-23, -440)]
    k.shape(tie, PAL["sash"], PAL["sash_sh"], shift=(-1.5, -1.5), line=1.2,
            strokes=[([P(-24, -459), P(-29, -443)], 0.6, (0.2, 0.2), PAL["sash_sh"])])
    add("hair_tail_1", k)


# ============================================================================================ BODY
def draw_neck() -> None:
    k = new("neck")
    neck = [C(-15, -395, 0), C(3, -393, 0), P(4.5, -374), C(6.5, -354, 0), C(-17.5, -354, 0), P(-15.5, -376)]
    k.shape(neck, PAL["skin"], PAL["skin_sh"], shift=(-1.5, 0),
            shadows=[([C(-20, -400), C(8, -400), P(6, -384), P(-3, -377.5), P(-12, -380), C(-20, -385)],
                      PAL["skin_sh"])],
            strokes=[([P(-8, -368), P(-5.5, -364), P(-2, -362)], 0.6, (0.3, 0.3), PAL["skin_sh"])])
    add("neck", k)


def draw_torso() -> None:
    k = new("torso")
    J, S = PAL["jacket"], PAL["jacket_sh"]
    # bodysuit (dark fitted top): full torso silhouette, bottom tucks under the sash
    # r5: waist tapers in (the old torso was a box) before the hips flare out again
    suit = [C(-22, -250, 0), P(-24, -284), P(-30, -318), P(-32, -344), P(-27, -364), P(-13, -371),
            P(5, -371), P(18, -367), P(27, -357), P(30.5, -340), P(33, -325), P(30.5, -311), P(22, -303),
            P(17, -286), C(17, -250, 0)]
    k.shape(suit, PAL["suit"], PAL["suit_sh"], shift=(-3, -2),
            shadows=[([C(14, -300), P(22, -305.5), P(30, -312), P(28, -298), C(18, -288)], PAL["suit_sh"])],
            strokes=[([P(12, -324), P(20, -316), P(28, -314)], 0.8, (0.3, 0.3)),          # under-bust fold
                     ([P(0, -286), P(-6, -272)], 0.6, (0.3, 0.3), "#4a4c56")])
    # tall standing collar (behind the neck)
    collar = [C(-31, -362), P(-31.5, -382), C(-29, -398), P(-16, -397), C(-3, -387), P(-2, -370)]
    k.shape(collar, mix(J, S, 0.25), S, shift=(-2, -2), line=1.35,
            shadows=[([C(-27, -395), P(-16, -394.5), C(-5, -386), P(-12, -378), C(-27, -372)], PAL["suit_sh"])],
            strokes=[([P(-30, -384), P(-24, -390), P(-17, -393)], 1.2, (0.0, 0.0), PAL["trim"])])
    # jacket back + near shoulder + near front panel (cropped under the bust, open at the front)
    jack = [C(-30.5, -296), P(-33, -322), P(-35, -348), P(-29, -367), C(-18, -373), P(-6, -373),
            C(1, -369), P(4, -354), P(8, -336), P(11, -317), C(13, -299), P(-8, -297)]
    k.shape(jack, J, S, shift=(-3.5, -3),
            shadows=[([C(-36, -330), P(-24, -326), C(-12, -320), P(-2, -308), C(2, -296), C(-36, -296)], S)],
            lights=[([C(-30, -364), P(-18, -369), C(-8, -368), P(-18, -364)], PAL["jacket_hl"])],
            strokes=[([P(-20, -360), P(-16, -340), P(-14, -318)], 0.7, (0.3, 0.4), S),
                     ([P(-30, -340), P(-26, -320), P(-28, -306)], 0.6, (0.3, 0.4), S)])
    # far front panel (over the far chest)
    jf = [C(18, -366), P(26, -360), P(31.5, -344), P(34, -326), C(32, -304), P(26, -303), C(23.5, -305),
          P(22, -326), P(19.5, -346)]
    k.shape(jf, far(J), far(S), shift=(-2.5, -2.5))
    # brass trim along the opening and hem
    k.stroke([P(1.5, -368), P(4.6, -352), P(8.6, -334), P(12.5, -316), P(15.2, -300)], 2.4, (0.0, 0.0), PAL["trim"])
    k.stroke([P(19, -364), P(21, -345), P(23.2, -326), P(24.6, -306)], 2.0, (0.0, 0.0), far(PAL["trim"]))
    k.stroke([P(-30, -298.5), P(-10, -299.5), P(12.5, -301)], 2.2, (0.0, 0.0), PAL["trim_sh"])
    for x, y in ((6.5, -344), (10.5, -324)):               # toggles on the trim
        k.circle(x, y, 1.6, PAL["metal"], line=0.8)
    # r5 gear: open fold strokes at the armpit and the waist pinch (ART_STYLE 2: open ends)
    k.stroke([P(-27, -352), P(-22, -344), P(-21, -335)], 0.7, (0.3, 0.5))
    k.stroke([P(-31, -306), P(-24, -309), P(-17, -306)], 0.6, (0.4, 0.4), S)
    k.stroke([P(14, -296), P(18, -290), P(17, -282)], 0.6, (0.4, 0.4))
    # leather baldric across the chest (near shoulder -> far hip) with a buckle and stitching
    strap = [C(-30, -369), P(-21, -372), P(-6, -345), P(10, -318), C(28, -293), P(19, -290), P(2, -314),
             P(-13, -340), C(-31, -362)]
    k.shape(strap, PAL["strap"], PAL["strap_sh"], shift=(-1.5, -1.5), line=1.05, mass=0.45,
            strokes=[([P(-24 + 2.2 * i, -365 + 4.0 * i), P(-23 + 2.2 * i, -363.4 + 4.0 * i)], 0.45, (0, 0),
                      mix(PAL["strap"], "#ffffff", 0.25)) for i in range(0, 22, 2)])
    buckle = [C(-3, -339), C(7, -333), C(4, -325), C(-6, -331)]
    k.shape(buckle, PAL["metal"], PAL["metal_sh"], shift=(-1, -1), line=1.0, mass=None,
            shadows=[([C(-0.5, -334.5), C(4, -332), C(2.6, -328.6), C(-1.9, -331.1)], PAL["strap_sh"])])
    # scuffs on the jacket hem: a couple of short broken marks
    k.stroke([P(-26, -302), P(-22, -301.5)], 0.5, (0.3, 0.3), PAL["jacket_hl"])
    k.stroke([P(-12, -301.5), P(-9, -302.5)], 0.45, (0.3, 0.3), S)
    add("torso", k)


def draw_hips() -> None:
    k = new("hips")
    # pelvis in trousers (thigh caps tuck under it); r5: shadow cast by the sash band onto the trousers
    pel = [C(-27, -268, 0), C(22, -268, 0), P(25, -250), P(24.5, -232), P(15, -218), P(0, -214.5),
           P(-14, -217), P(-25, -226), P(-28.5, -248)]
    k.shape(pel, PAL["pants"], PAL["pants_sh"], shift=(-3, -3),
            shadows=[([C(-31, -250), C(28, -250), P(25, -241), P(8, -238.5), P(-6, -240), C(-30, -239)],
                      PAL["pants_sh"])],
            strokes=[([P(4, -238), P(2, -226), P(-2, -218)], 0.7, (0.3, 0.3), PAL["pants_sh"]),
                     ([P(-6, -222), P(-1, -217.5), P(6, -219)], 0.6, (0.4, 0.4))])      # crotch fold
    # r5 sash: a WRAPPED cloth band (soft, slightly sagging silhouette, diagonal folds running to the
    # knot), not a rigid cylinder; the highlight is broken, the knot has two lobes and no end cap
    sash = [C(-31, -271), P(-20, -272.6), P(-6, -274), P(8, -273), C(24, -274.5), P(26.5, -266),
            P(26, -257), C(25, -249), P(12, -246.4), P(-2, -247.8), P(-16, -245.8), C(-31, -247.5),
            P(-32.5, -259)]
    k.shape(sash, PAL["sash"], PAL["sash_sh"], shift=(-2.5, -2.5), mass=0.38,
            lights=[([C(-22, -270.2), P(-13, -271.4), C(-5, -271.8), P(-13, -269.6)], PAL["sash_hl"]),
                    ([C(5, -271.6), P(12, -272.0), C(18, -271.6), P(11, -270.2)], PAL["sash_hl"])],
            strokes=[([P(19, -271), P(5, -262.5), P(-12, -257)], 0.75, (0.35, 0.5), PAL["sash_sh"]),
                     ([P(12, -250), P(-5, -254.5), P(-22, -258)], 0.7, (0.4, 0.4), PAL["sash_sh"]),
                     ([P(-8, -272), P(-18, -266.5), P(-26, -262)], 0.6, (0.4, 0.5)),
                     ([P(22, -262), P(16, -257.5)], 0.5, (0.3, 0.3))])
    # pouch on the near hip, with stitching
    pouch = [C(2, -249), C(16, -249), P(17, -237), C(14.5, -230), C(4.5, -230), P(1.5, -237)]
    k.shape(pouch, PAL["boot"], PAL["boot_sh"], shift=(-2, -2), line=1.1,
            strokes=[([P(2.5, -244), P(9.5, -242.5), P(16.5, -244)], 0.7, (0.1, 0.1))] +
                    [([P(4 + 2.4 * i, -236.2), P(5.2 + 2.4 * i, -236.2)], 0.4, (0, 0), mix(PAL["boot"], "#ffffff", 0.3))
                     for i in range(5)])
    k.circle(9.5, -242, 1.4, PAL["metal"], line=0.7)
    # the knot at the back hip: two lobes behind a pinched centre (the tails are their own bones)
    # (the lobes hang up and down rather than back: lying on her back in "down" they must not sink into the floor)
    for lobe in ([C(-33, -263), P(-37.5, -272), P(-42.5, -277), P(-45, -271), P(-41, -263.5), C(-35, -260)],
                 [C(-34, -254), P(-40, -250.5), P(-44.2, -245.5), P(-42, -240), P(-37, -244.5), C(-32, -250)]):
        k.shape(lobe, PAL["sash"], PAL["sash_sh"], shift=(-1.8, -1.8), line=1.1, mass=0.45,
                strokes=[([P(lobe[1].x + 2, lobe[1].y + 1), P((lobe[2].x + lobe[4].x) / 2, (lobe[2].y + lobe[4].y) / 2)],
                          0.55, (0.3, 0.5), PAL["sash_sh"])])
    knot = [P(-36, -263), P(-28, -264.5), P(-25.5, -257), P(-29, -250.5), P(-36, -251.5), P(-38.5, -257.5)]
    k.shape(knot, PAL["sash"], PAL["sash_sh"], shift=(-1.6, -1.6), line=1.15, mass=0.4,
            strokes=[([P(-35, -261), P(-30.5, -257), P(-34.5, -253)], 0.6, (0.2, 0.2), PAL["sash_sh"])])
    add("hips", k)


def draw_sash() -> None:
    T = 0.2
    k = new("sash_2")
    # r5: the tail narrows toward a ragged V-cut end, with long open fold strokes
    s2 = [P(-50, -206), P(-38, -208), P(-37, -182), P(-38.5, -154), C(-34, -126, T), P(-42, -137),
          C(-47.5, -121, T), P(-49.5, -152), P(-50.5, -180)]
    k.shape(s2, PAL["sash"], PAL["sash_sh"], shift=(-2.5, -2),
            shadows=[([C(-52, -206), C(-36, -209), P(-38, -200), C(-46, -190), C(-52, -192)], PAL["sash_sh"])],
            strokes=[([P(-44, -196), P(-43, -168), P(-42, -142)], 0.6, (0.2, 0.4), PAL["sash_sh"]),
                     ([P(-48, -184), P(-47.5, -154)], 0.5, (0.3, 0.4), PAL["sash_sh"]),
                     ([P(-40, -175), P(-41, -160)], 0.45, (0.3, 0.3))])
    add("sash_2", k)
    k = new("sash_1")
    # two tails from the knot, pinched where they leave it: a short one (back) and the long one
    short = [P(-38.5, -252), P(-34, -252), P(-34, -228), C(-30, -206, T), P(-38, -214), C(-42, -200, T), P(-41.5, -228)]
    k.shape(short, shade(PAL["sash"], 0.9, 0), shade(PAL["sash_sh"], 0.9, 0), shift=(-2, -2))
    s1 = [P(-36, -256), P(-29.5, -255), P(-33, -232), P(-37, -205), C(-38.5, -192, 0), C(-49.5, -192, 0), P(-48, -212),
          P(-42, -234)]
    k.shape(s1, PAL["sash"], PAL["sash_sh"], shift=(-2.5, -2),
            strokes=[([P(-33, -248), P(-39, -228), P(-43, -205)], 0.6, (0.2, 0.3), PAL["sash_sh"]),
                     ([P(-38, -238), P(-44, -214)], 0.45, (0.3, 0.3))])
    add("sash_1", k)


def draw_arms() -> None:
    # ---------------- near (right) arm: long sleeve, layered pauldron, turned-back cuff
    # r5: the near sleeve is one step darker than the jacket (and strapped), so a forward-extended arm
    # separates from the chest instead of growing out of the sternum
    J, S = PAL["sleeve"], PAL["sleeve_sh"]
    k = new("upper_arm_r")
    up = limb([(-356, -35, -9), (-338, -36, -8.5), (-318, -34.5, -11), (-298, -33, -13.5), (-281, -32, -15.5)],
              top_cap=11, bottom_cap=8, top_w=1.0, bottom_w=1.0)
    k.shape(up, J, S, shift=(-3.5, -2),
            strokes=[([P(-30, -300), P(-25, -293), P(-19, -294)], 0.7, (0.3, 0.3), S),
                     ([P(-33, -290), P(-27, -286), P(-21, -288)], 0.65, (0.4, 0.4)),            # elbow folds
                     ([P(-31, -296), P(-26, -298.5)], 0.5, (0.3, 0.3))])
    band = [C(-35.5, -321), P(-23, -323), C(-10.5, -320.5), P(-11.5, -313.5), C(-12.5, -312), P(-23, -314.5),
            C(-34.5, -313)]
    k.shape(band, PAL["strap"], PAL["strap_sh"], shift=(-1.2, -1.2), line=1.0, mass=0.4,
            strokes=[([P(-33 + 3 * i, -317.5), P(-32 + 3 * i, -317.5)], 0.4, (0, 0), mix(PAL["strap"], "#ffffff", 0.3))
                     for i in range(7)])
    # pauldron: two riveted lames over the shoulder (strong angular shape on the back silhouette)
    lame2 = [C(-41.5, -351), C(-9, -354), P(-9.5, -346), C(-14, -337), P(-26, -335), C(-39, -339)]
    k.shape(lame2, PAL["metal"], PAL["metal_sh"], shift=(-2.5, -3), line=1.3,
            lights=[([C(-40, -349), C(-11, -352), C(-11.5, -349.5), C(-39, -346.5)], PAL["metal_hl"])])
    lame1 = [C(-43, -354), P(-39, -367), C(-26, -374.5), P(-11, -370), C(-5.5, -357), P(-24, -352.5)]
    k.shape(lame1, PAL["metal"], PAL["metal_sh"], shift=(-3, -3.5), line=1.4,
            lights=[([C(-40.5, -359), P(-36.5, -367), C(-26, -372.5), P(-12, -368.5), C(-9, -362),
                      P(-25, -368.5), C(-37.5, -362)], PAL["metal_hl"])],
            strokes=[([P(-38, -357), P(-24, -355), P(-9, -358)], 0.5, (0.2, 0.2), PAL["metal_sh"])] +
                    # r5: hatching on the shadow side of the plate (ART_STYLE 2: hatching, not gradients)
                    [([P(-16 + 2.6 * i, -369 + 1.2 * i), P(-21 + 2.6 * i, -361 + 1.2 * i)], 0.45, (0.3, 0.3),
                      PAL["metal_sh"]) for i in range(4)])
    for x, y in ((-34, -359), (-14, -359)):
        k.circle(x, y, 1.25, PAL["metal_sh"], line=0.4)
    k.stroke([P(-30, -346), P(-24, -344.5)], 0.45, (0.3, 0.3), PAL["metal_hl"])                   # scuff
    add("upper_arm_r", k)

    k = new("lower_arm_r")
    lo = limb([(-282, -32, -15.5), (-262, -33, -15), (-242, -31.5, -17), (-224, -30.5, -19)],
              top_cap=8, bottom_cap=4, top_w=0.0)
    k.shape(lo, J, S, shift=(-3.5, -2),
            strokes=[([P(-31, -270), P(-25, -266), P(-19.5, -268)], 0.6, (0.4, 0.4)),
                     ([P(-29, -258), P(-24, -255.5)], 0.5, (0.3, 0.3), S)])
    cuff = [C(-37.5, -240), P(-25, -242.5), C(-12, -241), P(-11, -226), C(-12.5, -213), P(-25, -211.5), C(-37.5, -213)]
    k.shape(cuff, mix(J, PAL["jacket_hl"], 0.4), S, shift=(-3, -2.5), line=1.4,
            strokes=[([P(-36, -233), P(-24, -235), P(-12.5, -233)], 0.7, (0.1, 0.1), S)])
    k.stroke([P(-37, -238.5), P(-25, -241), P(-12.5, -239.5)], 1.8, (0.0, 0.0), PAL["trim"])
    add("lower_arm_r", k)

    # ---------------- far (left) arm: sleeve rolled above the elbow, bare forearm with a bracer
    Jf, Sf = far(J), far(S)
    k = new("upper_arm_l")
    up = limb([(-358, 5.5, 29), (-338, 5, 30.5), (-318, 6, 30.5), (-300, 7.5, 29.5), (-283, 9, 28.5)],
              top_cap=10, bottom_cap=8, top_w=1.0)
    k.shape(up, far(PAL["skin"]), far(PAL["skin_sh"]), shift=(-3, -2))
    sleeve = [C(3, -362), P(17, -370), C(32, -362), P(33, -330), C(33.5, -315), P(18, -312), C(3.5, -315), P(3, -340)]
    k.shape(sleeve, Jf, Sf, shift=(-3, -2.5))
    roll = [C(2.5, -322), P(18, -325), C(34, -321), P(34.5, -311), C(33, -307), P(18, -305), C(3, -308)]
    k.shape(roll, mix(Jf, PAL["jacket_hl"], 0.25), Sf, shift=(-2, -2), line=1.3,
            strokes=[([P(5, -315), P(18, -317), P(31, -314)], 0.6, (0.1, 0.1), Sf)])
    add("upper_arm_l", k)

    k = new("lower_arm_l")
    lo = limb([(-284, 8, 29), (-262, 7.5, 30.5), (-242, 9, 29.5), (-222, 11, 28)], top_cap=8, bottom_cap=4, top_w=0.0)
    k.shape(lo, far(PAL["skin"]), far(PAL["skin_sh"]), shift=(-3, -2))
    brac = [C(6, -262), P(19, -265), C(32, -262), P(30.5, -238), C(29, -222), P(19, -220), C(9, -222), P(7, -240)]
    k.shape(brac, far(PAL["boot"]), far(PAL["boot_sh"]), shift=(-2.5, -2), line=1.3,
            strokes=[([P(7.5, -254), P(19, -256), P(31, -254)], 1.4, (0.0, 0.0), far(PAL["metal"])),
                     ([P(8.5, -232), P(19, -234), P(30, -232)], 1.4, (0.0, 0.0), far(PAL["metal"]))] +
                    # r5: stitching down the bracer seam
                    [([P(25.5, -250 + 3.2 * i), P(25.3, -248.6 + 3.2 * i)], 0.4, (0, 0), far(mix(PAL["boot"], "#ffffff", 0.3)))
                     for i in range(5)])
    k.stroke([P(12, -275), P(17, -271), P(23, -272.5)], 0.55, (0.4, 0.4), far(PAL["skin_sh"]))      # elbow crease
    add("lower_arm_l", k)


HAND_SCALE = 1.22


def _hand(part: str, frame: str, x0: float, y0: float, farside: bool) -> None:
    """Hands in fingerless gloves.  (x0, y0) = wrist joint.  Hands are Griftlands-sized (big)."""
    f = far if farside else (lambda c: c)
    G, GS, SK, SKS = f(PAL["glove"]), f(PAL["glove_sh"]), f(PAL["skin"]), f(PAL["skin_sh"])
    k = new(part)
    # r5: hands 1.22x (ART_STYLE 7: Griftlands-sized hands; they read at combat scale)
    mv = lambda pp: move(scale_pts(pp, HAND_SCALE, HAND_SCALE, 0, 0), x0, y0)
    if frame == "open":
        # r5: relaxed open hand in 3/4: separate tapering fingers, slightly curled forward, knuckle line
        back = mv([C(-9.5, -2, 0), C(8, -3, 0), P(9, 6), C(8, 15.5), P(-1, 17.5), C(-10, 15.5), P(-10.5, 6)])
        for bx, ln, curl in ((-7.4, 15.5, 2.0), (-3.0, 18.5, 2.8), (1.6, 19.5, 3.2), (6.0, 17.0, 3.4)):
            fing = mv([C(bx - 2.3, 14), P(bx - 2.5 + curl * 0.3, 14 + ln * 0.55), P(bx - 1.0 + curl, 14 + ln - 0.8),
                       P(bx + 0.2 + curl, 14 + ln), P(bx + 1.6 + curl, 14 + ln - 1.6), P(bx + 2.3 + curl * 0.4, 14 + ln * 0.5),
                       C(bx + 2.2, 14)])
            k.shape(fing, SK, SKS, shift=(-1.2, -1.0), line=1.0, mass=0.4)
        k.shape(back, G, GS, shift=(-2.2, -2), line=1.25,
                strokes=[(mv([P(-9, 15), P(-1, 17), P(7.5, 15)]), 0.55, (0.1, 0.1), GS),           # knuckle line
                         (mv([P(-4, 4), P(-3, 12)]), 0.45, (0.3, 0.3), GS), (mv([P(2, 3.5), P(2.5, 11.5)]), 0.45, (0.3, 0.3), GS)])
        thumb = mv([C(5, 5), P(10, 8.5), P(12.5, 15), P(12, 21), P(9.4, 22), P(7, 16.5), C(5, 13)])
        k.shape(thumb, SK, SKS, shift=(-1.5, -1.5), line=1.1)
    elif frame in ("fist", "grip"):
        # knuckles face forward (+x); fingers curl round a horizontal grip axis at y0 + 16
        fist = mv([C(-11, -1, 0), C(9, -2, 0), P(10.5, 6), P(12.5, 13), P(12.5, 22), C(9.5, 28.5), P(0, 30),
                   C(-9.5, 28), P(-12, 18), P(-11.5, 6)])
        k.shape(fist, G, GS, shift=(-2.5, -2.5), line=1.4)
        fingers = mv([C(1, 7.5), P(8, 7), C(13, 9.5), P(13.5, 16), P(13, 23), C(10, 28.5), P(4, 28), C(2, 24),
                      P(2.5, 16)])
        k.shape(fingers, SK, SKS, shift=(-1.5, -1.5), line=1.15,
                strokes=[(mv([P(4, 14.5), P(12.8, 14.5)]), 0.6, (0.05, 0.3)), (mv([P(4, 21), P(12.8, 21)]), 0.6, (0.05, 0.3))])
        thumb = mv([C(-6, 8), P(2, 7), C(8, 12), P(7.5, 18), C(3, 18.5), P(-4, 15)])
        k.shape(thumb, SK, SKS, shift=(-1.5, -1.5), line=1.15)
        if frame == "grip":
            # the hilt passes through the fist: a dark gap at the knuckle side hints at it
            k.stroke(mv([P(10, 16), P(14, 16)]), 0.8, (0.0, 0.0))
    elif frame == "spread":
        # open palm toward the viewer, fingers fanned (casting / gesture)
        palm = mv([C(-10, -1, 0), C(9, -2, 0), P(10, 10), P(8, 20), P(-1, 23), P(-10, 19), P(-11, 9)])
        k.shape(palm, G, GS, shift=(-2, -2), line=1.3)
        for i, (dx, ang, ln) in enumerate(((-8, 12, 15), (-3, 4, 18), (2, -4, 18), (7, -12, 15))):
            fx = mv(rot([C(dx - 2.5, 17), P(dx - 2.7, 17 + ln * 0.6), P(dx - 1.6, 17 + ln - 1), P(dx, 17 + ln),
                         P(dx + 1.6, 17 + ln - 1), P(dx + 2.7, 17 + ln * 0.6), C(dx + 2.5, 17)], ang, dx, 17))
            k.shape(fx, SK, SKS, shift=(-1, -1), line=1.05)
        thumb = mv(rot([C(6, 6), P(13, 7), C(19, 10, 0.5), P(13, 13), C(7, 13)], -20, 6, 9))
        k.shape(thumb, SK, SKS, shift=(-1, -1), line=1.1)
    add(part, k, frame)


def draw_hands() -> None:
    xr, yr = JOINTS["hand_r"]
    xl, yl = JOINTS["hand_l"]
    for fr in ("open", "fist", "grip"):
        _hand("hand_r", fr, xr, yr, False)
    for fr in ("open", "fist", "spread"):
        _hand("hand_l", fr, xl, yl, True)


def draw_legs() -> None:
    for side, farside in (("r", False), ("l", True)):
        f = far if farside else (lambda c: c)
        hx, hy = JOINTS[f"thigh_{side}"]
        kx, ky = JOINTS[f"shin_{side}"]
        ax, ay = JOINTS[f"foot_{side}"]
        # thigh (trousers): quad bulge at the front (+x), hamstring at the back
        k = new(f"thigh_{side}")
        dx = hx
        th = limb([(hy - 10, dx - 18, dx + 18), (hy + 8, dx - 18.5, dx + 19.5), (hy + 30, dx - 17, dx + 18.5),
                   (hy + 56, dx - 14.5, dx + 15), (hy + 80, dx - 12, dx + 12), (ky - 2, kx - 11, kx + 10)],
                  top_cap=10, bottom_cap=9, top_w=0.0, bottom_w=0.0)
        k.shape(th, f(PAL["pants"]), f(PAL["pants_sh"]), shift=(-3.5, -2),
                strokes=[([P(dx + 6, hy + 26), P(dx + 3, hy + 56), P(kx + 2, ky - 18)], 0.6, (0.3, 0.4), f(PAL["pants_sh"])),
                         # r5: knee folds (open ends) and a worn patch line
                         ([P(kx - 9, ky - 16), P(kx - 3, ky - 12), P(kx + 4, ky - 14)], 0.6, (0.4, 0.4)),
                         ([P(kx - 7, ky - 24), P(kx - 1, ky - 21)], 0.5, (0.3, 0.4), f(PAL["pants_sh"])),
                         ([P(dx - 12, hy + 14), P(dx - 9, hy + 22)], 0.45, (0.3, 0.3), f(mix(PAL["pants"], "#ffffff", 0.18)))])
        add(f"thigh_{side}", k)
        if side == "r":
            # leather tasset hanging from the sash over the outer thigh: own slot (in front of the
            # hips) on the thigh bone, so it follows the leg
            k = new("tasset")
            tas = [C(hx - 22, hy - 20), P(hx - 4, hy - 22), C(hx + 6, hy - 20), P(hx + 4, hy + 6),
                   C(hx - 2, hy + 20), P(hx - 12, hy + 22), C(hx - 22, hy + 14), P(hx - 23, hy - 4)]
            k.shape(tas, PAL["boot"], PAL["boot_sh"], shift=(-2.5, -2.5), line=1.3,
                    strokes=[([P(hx - 21, hy - 4), P(hx - 8, hy - 4), P(hx + 4, hy - 4)], 0.6, (0.1, 0.1), PAL["boot_sh"])])
            for x, y in ((hx - 15, hy - 13), (hx - 2, hy - 13), (hx - 9, hy + 12)):
                k.circle(x, y, 1.3, PAL["metal"], line=0.6)
            add("tasset", k)

        # shin = tall boot with a riveted knee plate covering the knee joint
        k = new(f"shin_{side}")
        sh = limb([(ky - 18, kx - 14, kx + 12), (ky - 4, kx - 13, kx + 11), (ky + 8, kx - 11.5, kx + 9.5),
                   (ky + 28, kx - 13, kx + 9),
                   (ky + 50, kx - 13, kx + 8), (ky + 76, kx - 10.5, kx + 7), (ay - 8, ax - 9.5, ax + 8),
                   (ay + 4, ax - 10.5, ax + 9)], top_cap=None, bottom_cap=None, top_w=1.0, bottom_w=0.0)
        k.shape(sh, f(PAL["boot"]), f(PAL["boot_sh"]), shift=(-3, -2),
                lights=[([C(kx + 5, ky + 10), P(kx + 6.5, ky + 40), C(ax + 5, ay - 12), P(ax + 3.5, ay - 12),
                          P(kx + 4, ky + 40), C(kx + 3, ky + 10)], f(mix(PAL["boot"], "#ffffff", 0.18)))],
                strokes=[([P(kx - 12, ky + 46), P(kx - 2, ky + 47), P(kx + 8, ky + 46)], 1.6, (0.0, 0.0), f(PAL["sole"])),
                         ([P(kx - 12, ky + 52), P(kx - 2, ky + 53), P(kx + 8, ky + 52)], 0.6, (0.0, 0.0), f(PAL["boot_sh"])),
                         # r5: ankle folds where the boot shaft creases, a scuff, and seam stitching
                         ([P(ax - 8, ay - 14), P(ax - 2, ay - 11), P(ax + 5, ay - 13)], 0.6, (0.4, 0.4)),
                         ([P(ax - 6, ay - 22), P(ax + 1, ay - 19.5)], 0.5, (0.3, 0.4), f(PAL["boot_sh"])),
                         ([P(kx + 1, ky + 30), P(kx + 4, ky + 34)], 0.45, (0.3, 0.3), f(mix(PAL["boot"], "#ffffff", 0.25)))] +
                        [([P(kx - 9.5, ky + 14 + 4.2 * i), P(kx - 9.6, ky + 15.8 + 4.2 * i)], 0.4, (0, 0),
                          f(mix(PAL["boot"], "#ffffff", 0.28))) for i in range(7)])
        k.circle(kx - 2, ky + 49, 1.6, f(PAL["metal"]), line=0.6)
        knee = [C(kx - 12, ky - 27), P(kx - 1, ky - 31), C(kx + 12, ky - 27), P(kx + 15, ky - 10), P(kx + 11.5, ky + 6),
                C(kx + 1, ky + 14), P(kx - 10, ky + 7), P(kx - 14, ky - 10)]
        k.shape(knee, f(PAL["metal"]), f(PAL["metal_sh"]), shift=(-2.5, -2.5), line=1.4,
                lights=[([C(kx - 8, ky - 24), P(kx + 1, ky - 28), C(kx + 9, ky - 24), P(kx + 1, ky - 24.5)],
                         f(PAL["metal_hl"]))],
                strokes=[([P(kx - 11, ky - 4), P(kx + 1, ky - 1), P(kx + 13, ky - 5)], 0.6, (0.1, 0.1), f(PAL["metal_sh"]))] +
                        [([P(kx + 4 + 2.4 * i, ky - 12 + 0.8 * i), P(kx + 1 + 2.4 * i, ky - 3 + 0.8 * i)], 0.42, (0.3, 0.3),
                          f(PAL["metal_sh"])) for i in range(4)])                      # r5 hatching
        for x, y in ((kx - 6, ky - 18), (kx + 7, ky - 18)):
            k.circle(x, y, 1.2, f(PAL["metal_sh"]))
        add(f"shin_{side}", k)

        # foot (boot): toe forward (+x); sole fill bottom at y = -1.5 so the outline just meets y = 0
        k = new(f"foot_{side}")
        g = -1.5
        foot = [C(ax - 10, ay - 12, 0), C(ax + 8.5, ay - 12, 0), P(ax + 12, ay - 4), P(ax + 22, ay + 6),
                P(ax + 31, ay + 10.5), C(ax + 35, g - 3), C(ax + 33, g), C(ax - 11, g), C(ax - 12.5, g - 4),
                P(ax - 12, ay + 2)]
        k.shape(foot, f(PAL["boot"]), f(PAL["boot_sh"]), shift=(-2.5, -2),
                shadows=[([C(ax - 14, g - 4.5), C(ax + 37, g - 4.5), C(ax + 37, g + 2), C(ax - 14, g + 2)], f(PAL["sole"]))],
                strokes=[([P(ax + 6, ay + 2), P(ax + 14, ay + 7)], 0.6, (0.2, 0.2), f(PAL["boot_sh"])),
                         ([P(ax + 16, ay + 4), P(ax + 20, ay + 7.5)], 0.45, (0.3, 0.3), f(mix(PAL["boot"], "#ffffff", 0.25)))] +
                        [([P(ax + 9 + 3.2 * i, ay + 4.2 + 1.5 * i), P(ax + 10.3 + 3.2 * i, ay + 4.8 + 1.5 * i)], 0.4, (0, 0),
                          f(mix(PAL["boot"], "#ffffff", 0.28))) for i in range(5)])
        add(f"foot_{side}", k)


# ============================================================================================ SWORD
def draw_sword() -> None:
    gx, gy = JOINTS["weapon"]
    mv = lambda pp: move(pp, gx, gy)
    k = new("sword")
    # blade: single edge on the bottom, slight upward curve, hooked spine notch near the tip
    blade = mv([C(16, -6.5), P(60, -8.2), P(110, -11.5), C(140, -16.5), C(146, -20.5), C(150, -17.5),
                C(162, -21), P(158, -14), C(150, -6), P(110, 1.5), P(60, 4.2), C(16, 5)])
    k.shape(blade, PAL["blade"], PAL["blade_sh"], shift=None, line=1.4,
            shadows=[(mv([C(14, -8), P(60, -9.5), P(110, -13), C(146, -21), C(150, -16), P(110, -7.2), P(60, -3.2),
                          C(14, -2)]), PAL["blade_sh"])],
            lights=[(mv([C(16, 1.6), P(60, 0.8), P(110, -2.0), C(152, -10.5), P(110, 1.8), P(60, 4.6), C(16, 5.4)]),
                     PAL["edge2"]),
                    (mv([C(20, 3.1), P(60, 2.6), P(110, 0.0), C(150, -8.4), P(110, 1.2), P(60, 3.8), C(20, 4.2)]),
                     PAL["edge"])],
            strokes=[(mv([P(22, -5.2), P(70, -6.0)]), 0.5, (0.2, 0.3), PAL["metal_hl"]),
                     (mv([P(26, -1), P(60, -2), P(98, -4.5)]), 0.6, (0.2, 0.4), "#4d545d")])
    # guard: disc with a forward fin
    guard = mv([C(9, -13), P(15.5, -15), C(17.5, -9), P(18, 0), C(17, 9), P(13, 13), C(9.5, 9), P(9, 0)])
    k.shape(guard, PAL["metal"], PAL["metal_sh"], shift=(-2, -2), line=1.3,
            lights=[(mv([C(11, -11), P(14.5, -12.5), C(15.5, -8), P(12.5, -9)]), PAL["metal_hl"])])
    # grip with orange cord wrap, pommel ring
    grip = mv([C(-20, -5), C(9.5, -5.5), C(9.5, 5.5), C(-20, 5)])
    k.shape(grip, PAL["sash"], PAL["sash_sh"], shift=(-1.5, -1.5), line=1.2,
            strokes=[(mv([P(x, -5), P(x + 3, 5)]), 0.8, (0.0, 0.0), PAL["sash_sh"]) for x in range(-18, 9, 5)])
    pom = mv([C(-27, -6.5), P(-21, -8), C(-18.5, -4), C(-18.5, 4), P(-21, 8), C(-27, 6.5), P(-29, 0)])
    k.shape(pom, PAL["metal"], PAL["metal_sh"], shift=(-1.5, -1.5), line=1.3)
    k.circle(gx - 24.5, gy, 2.0, PAL["metal_sh"])
    add("sword", k)


# ============================================================================================ OUTPUT
SLOT_ORDER = [
    # back ... front (AUTHORING 6); far limbs behind the body, near arm and sword in front
    "hair_tail_2", "hair_tail_1", "hair_back", "sash_2", "sash_1",
    "upper_arm_l", "lower_arm_l", "hand_l",
    "foot_l", "shin_l", "thigh_l",
    "foot_r", "shin_r", "thigh_r",
    "torso", "hips", "tasset", "neck", "head", "side_lock", "ahoge", "hair_front", "eyes", "mouth", "brows",
    "sword", "upper_arm_r", "lower_arm_r", "hand_r",
]


def write_parts() -> dict:
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.svg"):
        f.unlink()
    meta = {}
    for part, frames in DOCS.items():
        files = []
        for name, k in frames:
            fn = f"{part}.svg" if len(frames) == 1 else f"{part}_{name}.svg"
            (OUT / fn).write_text(k.svg(comment=f"saela part {part} frame {name}; global rest-pose coords"))
            files.append((name, fn))
        meta[part] = files
    return meta


def model_sheet(path: Path, slots=SLOT_ORDER, frames: dict | None = None) -> None:
    """All parts composited in the rest pose (one SVG; quick look without the rig)."""
    frames = frames or {}
    bodies, bb = [], [1e9, 1e9, -1e9, -1e9]
    for s in slots:
        fr = dict(DOCS[s])
        k = fr.get(frames.get(s), DOCS[s][0][1])
        bodies.append(f"<g>{k.body()}</g>")
        bb = [min(bb[0], k.bb[0]), min(bb[1], k.bb[1]), max(bb[2], k.bb[2]), max(bb[3], k.bb[3])]
    x0, y0, x1, y1 = bb[0] - 10, bb[1] - 10, bb[2] + 10, bb[3] + 10
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{x1 - x0:.0f}" height="{y1 - y0:.0f}" '
                    f'viewBox="{x0:.1f} {y0:.1f} {x1 - x0:.1f} {y1 - y0:.1f}">\n'
                    f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="#5a5c66"/>\n'
                    + "\n".join(bodies) + "\n</svg>\n")


# ============================================================================================ RIG
BONES = [  # (name, parent); rest position = JOINTS[name] - JOINTS[parent]
    ("root", None), ("hips", "root"), ("torso", "hips"), ("neck", "torso"), ("head", "neck"),
    ("side_lock", "head"), ("ahoge", "head"), ("hair_tail_1", "head"), ("hair_tail_2", "hair_tail_1"),
    ("upper_arm_r", "torso"), ("lower_arm_r", "upper_arm_r"), ("hand_r", "lower_arm_r"), ("weapon", "hand_r"),
    ("upper_arm_l", "torso"), ("lower_arm_l", "upper_arm_l"), ("hand_l", "lower_arm_l"),
    ("thigh_r", "hips"), ("shin_r", "thigh_r"), ("foot_r", "shin_r"),
    ("thigh_l", "hips"), ("shin_l", "thigh_l"), ("foot_l", "shin_l"),
    ("sash_1", "hips"), ("sash_2", "sash_1"),
]
EXTRA_BONES = [  # root-level helpers: IK targets (at the rest ankles) and world-space FX/prop bones
    {"name": "ik_foot_r", "parent": "root", "pos": list(JOINTS["foot_r"])},
    {"name": "ik_foot_l", "parent": "root", "pos": list(JOINTS["foot_l"])},
    {"name": "sword_drop", "parent": "root"},
]
# paper grain per part (atlas default 3.6): faces get less, or the grain reads as dirt at dialog zoom
GRAIN = {"head": 1.2, "eyes": 0.0, "mouth": 0.0, "brows": 0.0, "neck": 1.5}
OWN_PIVOT = {"eyes": (7, -414), "mouth": (11.5, -391), "brows": (7, -426)}     # global coords of their centres
SLOT_POS: dict = {}
PART_BONE = {"tasset": "thigh_r", "eyes": "head", "mouth": "head", "brows": "head", "hair_front": "head",
             "hair_back": "head", "sword": "weapon"}
DEFAULT_FRAME = {"hand_r": "grip", "hand_l": "open", "eyes": "open", "mouth": "neutral", "brows": "neutral"}


def rig_json(meta: dict) -> str:
    parts = {}
    for part, files in meta.items():
        bone = PART_BONE.get(part, part)
        pivot = [round(v, 3) for v in JOINTS[bone]]
        if part in OWN_PIVOT:     # small parts on the head: pivot at their own centre, slot offset instead
            pivot = list(OWN_PIVOT[part])
            SLOT_POS[part] = [round(pivot[0] - JOINTS[bone][0], 3), round(pivot[1] - JOINTS[bone][1], 3)]
        if len(files) == 1:
            parts[part] = {"src": f"parts/{files[0][1]}", "pivot": pivot}
        else:
            parts[part] = {"pivot": pivot, "frames": [{"name": n, "src": f"parts/{f}"} for n, f in files]}
        if part in GRAIN:
            parts[part]["grain"] = GRAIN[part]
    bones = []
    for name, parent in BONES:
        b = {"name": name}
        if parent:
            b["parent"] = parent
            b["pos"] = [round(JOINTS[name][0] - JOINTS[parent][0], 3), round(JOINTS[name][1] - JOINTS[parent][1], 3)]
        bones.append(b)
    bones += EXTRA_BONES
    slots = []
    for sname in SLOT_ORDER:
        sl = {"name": sname}
        if PART_BONE.get(sname):
            sl["bone"] = PART_BONE[sname]
        if sname in DEFAULT_FRAME:
            sl["frame"] = DEFAULT_FRAME[sname]
        if sname in SLOT_POS:
            sl["pos"] = SLOT_POS[sname]
        slots.append(sl)
        if sname == "sword":   # handoff twin for drops (AUTHORING 11): same art on a root-level bone
            slots.append({"name": "sword_free", "bone": "sword_drop", "part": "sword", "visible": False})
    doc = {
        "format": "griftanim.character/1",
        "id": "saela",
        "build_name": "proto_saela",
        "description": "Saela Corrow, the Undertow: original anime-style prototype NPC (see DESIGN.md).",
        "scale": 1.0,
        "texture_scale": 2.0,
        "facing": "right",
        # r5: the engine anim-name check is ON (INTEGRATION 5.3); FX live in characters/saela_fx
        "profile": "combat",
        # grain 3.6 -> 5.6 (r5: measured body grain median was 1.2, below ART_STYLE 4's 1.5-3.5; faces keep 1.2)
        "atlas": {"max_size": 4096, "pot": True, "pad": 4, "supersample": 2, "grain": 5.6},
        # fight_data sizing hints, copied into the anim_meta sidecar.  Values are PLACEHOLDERS from
        # vanilla-looking defs (INTEGRATION 4.3); units are the game's.  Tune in game.
        "fight": {"battle_scale": 1.0, "shadow_symbol": "hips", "shadow_scale": 1.0,
                  "status_widget_dx": 0.5, "status_widget_dy": -0.95, "status_widget_head_dx": 0.0,
                  "status_widget_head_dy": 4.5},
        # sound cues used by the anims ("sfx_*" events) -> FMOD paths, null until the game's scripts show
        # how mods play sounds (AUTHORING 9.4)
        "sounds": {c: None for c in ("sfx_whoosh", "sfx_impact", "sfx_step", "sfx_cloth", "sfx_land")},
        "qa": {"head_height": 67, "head_slot": "head",
               "materials": {m: [PAL[m], PAL[m + "_sh"]] for m in
                             ("skin", "hair", "jacket", "suit", "pants", "boot", "metal", "sash", "glove", "sleeve",
                              "strap")}},
        # r5: engine-generic anims (defend, stunned, steps, hit -> stunned) come from the shared humanoid
        # library, driven by the poses this character defines (AUTHORING 9.6)
        "anim_files": ["anims/*.json", "anims/*.jsonc", "../_lib/humanoid/anims/*.json"],
        "parts": parts,
        "bones": bones,
        "ik": [
            {"name": "leg_r", "bones": ["thigh_r", "shin_r"], "end": "foot_r", "target": "ik_foot_r", "bend": 1},
            {"name": "leg_l", "bones": ["thigh_l", "shin_l"], "end": "foot_l", "target": "ik_foot_l", "bend": 1},
        ],
        "slots": slots,
    }
    head = ("// GENERATED by make_parts.py - edit that script, not this file.\n"
            "// Saela Corrow (characters/saela): parts are drawn in one rest-pose space, so every part pivot is\n"
            "// its joint's global position and bone rest positions are joint differences.  Poses: anims/poses.jsonc.\n")
    return head + json.dumps(doc, indent=1) + "\n"


# ============================================================================================ FX
# r5: effects live in their OWN bank, characters/saela_fx (user practice + ART_STYLE 7: FX in separate
# banks).  Lua spawns its anims at the event frames listed in the body anims' "spawn" keys (sidecar).
# The only effect left on the body is the lumin edge flare (an "add" colour track on the sword slot).
# Smears are traced from the ACTUAL blade path (the rig is evaluated after the body anims exist), so the
# arc never runs ahead of the blade or sweeps through space the blade never crossed.
FX = {"core": "#eafffb", "rim": "#5fe6dd", "deep": "#1f8f93", "water": "#2aa3a0", "water_sh": "#18666f",
      "foam": "#e6fffb", "glow": "#86f5ec", "line": "#0c3438"}
FXDOCS: dict[str, list[tuple[str, Ink]]] = {}
FX_DIR = HERE.parent / "saela_fx"
FX_TEXTURE_SCALE = 0.6      # soft graphic shapes need few texels (body art is at 2.0)
BLADE_TIP = (162.0, -21.0)  # in the weapon bone's space (rest pose = drawing space minus the joint)
BLADE_MID = (64.0, -7.0)


def fx_new(name: str) -> Ink:
    k = Ink(ink=FX["line"], line=2.4, prefix=f"{name}_", shade_amt=0.3)
    return k


def blade_path(anim: str, t0: float, t1: float, n: int = 18) -> list[tuple[tuple, tuple]]:
    """[(tip, mid)] world points (fighter space, rig units) of the blade over anim time t0..t1."""
    from griftanim.bake import Rig, apply
    from griftanim.character import load_character
    char = load_character(HERE)
    rig = Rig(char)
    a = char.anims[anim]
    out = []
    for i in range(n + 1):
        t = t0 + (t1 - t0) * i / n
        W = rig.evaluate(a, t).bones["weapon"]
        out.append((apply(W, *BLADE_TIP), apply(W, *BLADE_MID)))
    return out


def smear(path, width: float = 0.8, core: float = 0.42):
    """Crescent smear along ``path`` (oldest first): outer edge on the tip path, inner edge toward the
    blade middle; thin trailing end, thick round leading end.  Returns (outline points, core points)."""
    n = len(path) - 1
    outer, inner, cin = [], [], []
    for i, (tip, mid) in enumerate(path):
        u = i / n
        th = width * (u ** 1.5)
        outer.append(P(tip[0], tip[1], 0.25 + 0.75 * u))
        inner.append(P(tip[0] + (mid[0] - tip[0]) * th, tip[1] + (mid[1] - tip[1]) * th, 0.25 + 0.75 * u))
        cth = th * core
        cin.append(P(tip[0] + (mid[0] - tip[0]) * cth, tip[1] + (mid[1] - tip[1]) * cth))
    outline = [C(outer[0].x, outer[0].y, 0.1)] + outer[1:] + list(reversed(inner[1:]))
    core_pts = [C(outer[0].x, outer[0].y)] + [P(p.x, p.y) for p in outer[1:]] + list(reversed(cin[1:]))
    return outline, core_pts


def draw_smears(name: str, anim: str, spawn: int, frames: int = 4, trail: float = 1.6) -> None:
    """FX frame j shows the blade's travel over body time spawn+j-trail .. spawn+j."""
    for j in range(frames):
        t1 = spawn + j
        t0 = max(spawn - 1.0, t1 - trail)
        path = blade_path(anim, t0, t1)
        if j == frames - 1:                                   # last frame: a thinning afterimage
            path = blade_path(anim, t1 - trail * 1.3, t1 - 0.3)
        outline, core = smear(path, width=0.85 if j < frames - 1 else 0.5)
        k = fx_new(name)
        k.shape(outline, FX["rim"], None, shift=None, line=2.4, shadows=[(core, FX["core"])])
        FXDOCS.setdefault(name, []).append((str(j), k))
        g = fx_new(name + "_glow")                            # glow-channel twin (TEX.md T3): core only
        g.shape(core, "#ffffff", None, shift=None, line=0.0, outline=False)
        FXDOCS.setdefault(name + "_glow", []).append((str(j), g))


def draw_fx() -> None:
    draw_smears("slash", "attack", spawn=ATTACK_FX_FRAME)
    draw_smears("rise", "breakwater", spawn=RISE_FX_FRAME)
    # ---- Breakwater crest: 5 frames (rise, tongue, curl, break, spray); base on the ground at y = 0
    waves = [
        [C(-40, 0), P(-22, -28), P(6, -52), C(28, -60, 0.2), P(38, -40), P(56, -14), C(82, 0)],
        [C(-50, 0), P(-32, -58), P(-8, -122), P(18, -160), C(44, -170, 0.2), P(48, -136), P(60, -72), P(86, -26), C(122, 0)],
        [C(-55, 0), P(-42, -80), P(-18, -170), P(18, -228), P(60, -250), P(98, -236), C(116, -206, 0.15),
         P(92, -214), P(72, -200), P(66, -160), P(80, -92), P(110, -36), C(152, 0)],
        [C(-50, 0), P(-36, -70), P(-8, -150), P(38, -198), P(96, -204), P(138, -172), C(156, -118, 0.15),
         P(128, -140), P(102, -150), P(90, -110), P(108, -50), C(172, 0)],
        [C(-40, 0), P(-6, -36), P(56, -64), P(118, -58), C(162, -30, 0.2), P(140, -22), C(196, 0)],
    ]
    foams = [
        [C(-10, -40), P(10, -56), C(30, -62), P(16, -48)],
        [C(-14, -128), P(14, -162), C(46, -172), P(30, -160), C(8, -146)],
        [C(-22, -172), P(16, -230), P(60, -252), P(100, -238), C(118, -206), P(96, -224), P(60, -236), C(20, -214)],
        [C(-6, -152), P(38, -200), P(96, -206), P(140, -174), C(158, -118), P(132, -158), P(96, -190), C(40, -184)],
        [C(0, -36), P(56, -66), P(118, -60), C(164, -30), P(118, -50), C(56, -56)],
    ]
    drops = [[], [(70, -186, 5)], [(130, -230, 6), (146, -196, 4), (40, -262, 4)],
             [(170, -160, 6), (182, -120, 5), (150, -214, 5), (118, -232, 4), (190, -84, 4)],
             [(150, -96, 6), (186, -70, 5), (214, -40, 4), (120, -110, 4), (96, -96, 3), (230, -20, 4)]]
    for i, (w, fo, dr) in enumerate(zip(waves, foams, drops)):
        k = fx_new("wave")
        k.shape(w, FX["water"], FX["water_sh"], shift=(-10, -12), line=2.6,
                lights=[(fo, FX["foam"])],
                strokes=[([P(-20 + 8 * j, -6), P(-6 + 10 * j, -40 - 20 * j), P(16 + 14 * j, -70 - 30 * j)], 3.0,
                          (0.3, 0.3), FX["glow"]) for j in range(min(i + 1, 4))])
        for (x, y, r) in dr:
            k.shape([P(x, y - 2.2 * r), P(x + r, y), P(x, y + r), P(x - r, y)], FX["foam"], FX["rim"],
                    shift=(-1, -1), line=1.8)
        FXDOCS.setdefault("wave", []).append((str(i), k))

    # ---- tide ring at the feet: back half / front half, 3 frames (crest teeth travel round the ring)
    for half in ("back", "front"):
        for f in range(3):
            k = fx_new(f"tide_{half}")
            rx, ry, wband = 78, 15, 7
            a_lo, a_hi = (180, 360) if half == "back" else (0, 180)
            outer, inner = [], []
            n = 36
            for i in range(n + 1):
                a = math.radians(a_lo + (a_hi - a_lo) * i / n)
                x, y = rx * math.cos(a), ry * math.sin(a)
                tooth = max(0.0, math.sin(math.radians((a_lo + (a_hi - a_lo) * i / n) * 4 + f * 30))) ** 3 * 12
                outer.append(P(x, y - wband - tooth, 0.4))
                inner.append(P(x * 0.97, y + wband * 0.4, 0.4))
            ring = [C(outer[0].x, outer[0].y)] + outer[1:-1] + [C(outer[-1].x, outer[-1].y)] + \
                   [C(inner[-1].x, inner[-1].y)] + list(reversed(inner[1:-1])) + [C(inner[0].x, inner[0].y)]
            k.shape(ring, FX["water"], FX["water_sh"], shift=(0, -3), line=1.8,
                    lights=[([P(o.x, o.y + 2) for o in outer[2:-2:3]] + [P(i_.x, i_.y - 4) for i_ in reversed(inner[2:-2:3])],
                             FX["glow"])])
            FXDOCS.setdefault(f"tide_{half}", []).append((str(f), k))


ATTACK_FX_FRAME = 14       # = the body anim's "fx" event / spawn frame
RISE_FX_FRAME = 24
FX_BONES = ["slash", "rise", "wave", "tide"]
FX_SLOTS = [  # (slot, bone, part, z).  Parts/slots are "fx_*" so they never share a name with an anim.
    ("fx_tide_back", "tide", "fx_tide_back", -10), ("fx_tide_front", "tide", "fx_tide_front", 90),
    ("fx_wave", "wave", "fx_wave", 95), ("fx_slash", "slash", "fx_slash", 100),
    ("fx_slash_glow", "slash", "fx_slash_glow", 101),
    ("fx_rise", "rise", "fx_rise", 100), ("fx_rise_glow", "rise", "fx_rise_glow", 101),
]


def write_fx_bank() -> None:
    """characters/saela_fx/{character.json, parts/*.svg}; its anims/*.json are written by hand."""
    pdir = FX_DIR / "parts"
    pdir.mkdir(parents=True, exist_ok=True)
    for f in pdir.glob("*.svg"):
        f.unlink()
    parts = {}
    for part0, frames in FXDOCS.items():
        part = "fx_" + part0
        files = []
        for name, k in frames:
            fn = f"{part}_{name}.svg"
            (pdir / fn).write_text(k.svg(comment=f"saela_fx {part} frame {name}; fighter space, pivot 0,0"))
            files.append({"name": name, "src": f"parts/{fn}"})
        parts[part] = {"pivot": [0, 0], "frames": files}
        if part0 in ("slash", "rise", "slash_glow", "rise_glow"):
            parts[part]["fighter_space"] = True          # smears are drawn where the blade is
        if part.endswith("_glow"):
            parts[part]["channel"] = "glow"
    doc = {
        "format": "griftanim.character/1", "id": "saela_fx", "build_name": "proto_saela_fx",
        "description": "Saela's effects bank (slash smears, Breakwater crest, tide ring).  Spawned by Lua at the "
                       "body anims' spawn frames, at the fighter's position and facing.",
        "scale": 1.0, "texture_scale": FX_TEXTURE_SCALE, "facing": "right", "profile": "none",
        "atlas": {"max_size": 2048, "pot": True, "pad": 4, "supersample": 2, "grain": 0},
        "qa": {"disable": ["grain", "saturation", "stroke", "shadow", "skate", "idle"]},
        "parts": parts,
        "bones": [{"name": "root"}] + [{"name": b, "parent": "root"} for b in FX_BONES],
        "slots": [{"name": sn, "bone": b, "part": pt, "z": z, "visible": False} for sn, b, pt, z in FX_SLOTS],
    }
    head = ("// GENERATED by characters/saela/make_parts.py - edit that script, not this file.\n"
            "// Saela's FX bank: art is drawn in FIGHTER space (pivot 0,0 = the fighter's origin), so Lua spawns\n"
            "// these anims at the fighter's position with the fighter's facing.  Anims: anims/*.json (by hand).\n")
    (FX_DIR / "character.json").write_text(head + json.dumps(doc, indent=1) + "\n")


# ============================================================================================ DIALOG
# r5: a separate dialog build (CreateCreatureBuild's dialog_build/dialog_anim, INTEGRATION 3.2): the SAME
# rig and SVG parts re-rasterised at 4 texels per unit for the head and upper body (dialog shows a
# ~970 px waist-up figure at 1080p; the combat build's 2 texels/unit would be magnified ~2x).  Legs are
# mostly off-screen in dialog, so they stay cheap.  Its anims (dialog idles per mood) are hand-written
# in characters/saela_dialog/anims/.  The mood list and the dialog origin are OPEN (INTEGRATION 5.3).
DIALOG_DIR = HERE.parent / "saela_dialog"
DIALOG_TEXTURE_SCALE = 4.0
DIALOG_CHEAP = {"thigh_r": 1.5, "thigh_l": 1.5, "shin_r": 1.5, "shin_l": 1.5, "foot_r": 1.0, "foot_l": 1.0,
                "tasset": 1.5, "sash_2": 2.0, "sword": 2.0}


def write_dialog_build(combat_doc: dict) -> None:
    doc = json.loads(json.dumps(combat_doc))
    doc.update({"id": "saela_dialog", "build_name": "proto_saela_dialog", "profile": "dialog",
                "texture_scale": DIALOG_TEXTURE_SCALE,
                "description": "Saela's dialog build: the combat rig and art at 4 texels/unit for the waist-up view.",
                "anim_files": ["anims/*.json", "anims/*.jsonc"],
                "qa": {**combat_doc["qa"], "disable": ["skate", "idle"]}})
    doc.pop("fight", None)
    doc["atlas"] = {**doc["atlas"], "grain": 6.4}     # denser texels average the grain down: measured 1.44 at 5.6
    for name, part in doc["parts"].items():
        if "src" in part:
            part["src"] = "../saela/" + part["src"]
        for f in part.get("frames", []):
            f["src"] = "../saela/" + f["src"]
        if name in DIALOG_CHEAP:
            part["texture_scale"] = DIALOG_CHEAP[name]
    DIALOG_DIR.mkdir(exist_ok=True)
    head = ("// GENERATED by characters/saela/make_parts.py - edit that script, not this file.\n"
            "// Saela's DIALOG build: same rig and SVGs as characters/saela at 4 texels/unit (head + upper body).\n")
    (DIALOG_DIR / "character.json").write_text(head + json.dumps(doc, indent=1) + "\n")


def main() -> None:
    draw_head(); draw_eyes(); draw_mouth(); draw_hair()
    draw_neck(); draw_torso(); draw_hips(); draw_sash(); draw_arms(); draw_hands(); draw_legs(); draw_sword()
    meta = write_parts()
    text = rig_json(meta)
    (HERE / "character.json").write_text(text)
    write_dialog_build(json.loads("".join(l for l in text.splitlines(True) if not l.startswith("//"))))
    (HERE / "preview").mkdir(exist_ok=True)
    model_sheet(HERE / "preview" / "model_sheet.svg", frames={"hand_r": "grip", "hand_l": "open"})
    print(f"{sum(len(v) for v in meta.values())} part frames in {len(meta)} parts")
    # effects bank: needs the body rig and anims (smears follow the measured blade path)
    draw_fx()
    write_fx_bank()
    print(f"fx bank: {sum(len(v) for v in FXDOCS.values())} frames in {len(FXDOCS)} parts -> {FX_DIR}")


if __name__ == "__main__":
    main()
