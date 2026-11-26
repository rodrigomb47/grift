#!/usr/bin/env python3
"""Generate the simple labelled SVG parts of the _rigtest character.

Run from anywhere:  python3 characters/_rigtest/make_parts.py
The SVGs in parts/ are the committed source; this script only exists so they can be regenerated.

Conventions shown by every part (see docs/pipeline/AUTHORING.md):
* limbs are vertical capsules hanging DOWN from their pivot (the joint), drawn facing right;
* a white ring marks the part's pivot; a small "+" marks where the child part's pivot must land
  (so a correct rig shows every ring sitting on its parent's "+");
* far-side parts (suffix _l) are darker than near-side parts (suffix _r).
"""
from pathlib import Path

OUT = Path(__file__).resolve().parent / "parts"
M = 4          # canvas margin (SVG units)
INK = "#000"
FONT = 'font-family="DejaVu Sans, sans-serif"'


def svg(w, h, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}" height="{h:g}" '
            f'viewBox="0 0 {w:g} {h:g}">\n{body}\n</svg>\n')


def ring(x, y):
    return (f'<circle cx="{x:g}" cy="{y:g}" r="4" fill="#fff" stroke="{INK}" stroke-width="1.5"/>')


def plus(x, y):
    return (f'<path d="M{x - 5:g} {y:g}h10M{x:g} {y - 5:g}v10" stroke="{INK}" stroke-width="2"/>')


def capsule(name, length, width, fill, child=True, label=None):
    """Vertical capsule; pivot at the top cap centre, child joint `length` below it."""
    w, h = width + 2 * M, length + width + 2 * M
    px, py = M + width / 2, M + width / 2
    body = [f'<rect x="{M}" y="{M}" width="{width:g}" height="{length + width:g}" rx="{width / 2:g}" '
            f'fill="{fill}" stroke="{INK}" stroke-width="3"/>',
            f'<text x="{px:g}" y="{py + length / 2:g}" {FONT} font-size="11" text-anchor="middle" '
            f'dominant-baseline="middle" transform="rotate(90 {px:g} {py + length / 2:g})">{label or name}</text>',
            ring(px, py)]
    if child:
        body.append(plus(px, py + length))
    (OUT / f"{name}.svg").write_text(svg(w, h, "\n".join(body)))
    return (px, py)


def main():
    OUT.mkdir(exist_ok=True)
    pivots = {}
    near = {"upper_arm": "#d9a066", "lower_arm": "#e8b77d", "thigh": "#6f8f4f", "shin": "#86a862"}
    far = {"upper_arm": "#9c7247", "lower_arm": "#a9845a", "thigh": "#4f6738", "shin": "#617a46"}
    for side, pal in (("r", near), ("l", far)):
        pivots[f"upper_arm_{side}"] = capsule(f"upper_arm_{side}", 80, 26, pal["upper_arm"])
        pivots[f"lower_arm_{side}"] = capsule(f"lower_arm_{side}", 72, 22, pal["lower_arm"])
        pivots[f"thigh_{side}"] = capsule(f"thigh_{side}", 105, 34, pal["thigh"])
        pivots[f"shin_{side}"] = capsule(f"shin_{side}", 105, 28, pal["shin"])
        # foot: pivot at the ankle, toes forward (+x), sole on the ground 14 units below the ankle
        fc = "#6b4a2f" if side == "r" else "#4d3521"
        (OUT / f"foot_{side}.svg").write_text(svg(62, 34, "\n".join([
            f'<path d="M10 4 h12 q6 0 8 8 l2 4 h14 q10 0 10 9 v5 h-50 z" fill="{fc}" stroke="{INK}" '
            f'stroke-width="3" stroke-linejoin="round"/>',
            f'<text x="34" y="27" {FONT} font-size="9" text-anchor="middle" fill="#fff">foot_{side}</text>',
            ring(16, 16)])))
        pivots[f"foot_{side}"] = (16, 16)
        # hands: two frames (open, fist); pivot at the wrist (top)
        hc = "#f2cfa0" if side == "r" else "#b8946a"
        (OUT / f"hand_{side}_open.svg").write_text(svg(40, 44, "\n".join([
            f'<path d="M8 10 q0 -6 12 -6 q12 0 12 6 v14 q0 14 -12 14 q-12 0 -12 -14 z" fill="{hc}" '
            f'stroke="{INK}" stroke-width="3"/>',
            f'<path d="M14 26v9M20 27v10M26 26v9" stroke="{INK}" stroke-width="1.5"/>',
            f'<text x="20" y="20" {FONT} font-size="7" text-anchor="middle">open</text>',
            ring(20, 8)])))
        (OUT / f"hand_{side}_fist.svg").write_text(svg(40, 44, "\n".join([
            f'<rect x="7" y="5" width="26" height="28" rx="11" fill="{hc}" stroke="{INK}" stroke-width="3"/>',
            f'<path d="M12 22h16" stroke="{INK}" stroke-width="1.5"/>',
            f'<text x="20" y="17" {FONT} font-size="7" text-anchor="middle">fist</text>',
            ring(20, 8), plus(20, 20)])))
        pivots[f"hand_{side}"] = (20, 8)
    # torso: pivot at the waist (bottom centre); shoulders at (+-6, -128), neck at (4, -140)
    (OUT / "torso.svg").write_text(svg(84, 166, "\n".join([
        '<path d="M14 18 q28 -14 56 0 l-6 136 h-44 z" fill="#5b7fbf" stroke="#000" stroke-width="3" '
        'stroke-linejoin="round"/>',
        f'<text x="42" y="90" {FONT} font-size="13" text-anchor="middle" fill="#fff">torso</text>',
        f'<path d="M60 60 l8 4 l-8 4" fill="none" stroke="#fff" stroke-width="2"/>',   # "front" chevron
        ring(42, 150), plus(48, 22), plus(36, 22), plus(46, 10)])))
    pivots["torso"] = (42, 150)
    # hips/pelvis: pivot at the hips bone; thighs at (+-10, 6), torso at (0, -10)
    (OUT / "hips.svg").write_text(svg(76, 56, "\n".join([
        '<rect x="6" y="6" width="64" height="42" rx="14" fill="#3f5a8a" stroke="#000" stroke-width="3"/>',
        f'<text x="38" y="38" {FONT} font-size="10" text-anchor="middle" fill="#fff">hips</text>',
        ring(38, 22), plus(48, 28), plus(28, 28), plus(38, 12)])))
    pivots["hips"] = (38, 22)
    # neck: pivot at the base (bottom), head at (0, -20)
    (OUT / "neck.svg").write_text(svg(34, 44, "\n".join([
        '<rect x="5" y="5" width="24" height="34" rx="9" fill="#e2b48a" stroke="#000" stroke-width="3"/>',
        ring(17, 32), plus(17, 12)])))
    pivots["neck"] = (17, 32)
    # head: pivot at the base of the skull; nose points right (facing)
    (OUT / "head.svg").write_text(svg(88, 84, "\n".join([
        '<circle cx="42" cy="40" r="32" fill="#f0c8a0" stroke="#000" stroke-width="3"/>',
        '<path d="M73 36 l9 8 l-8 4" fill="#f0c8a0" stroke="#000" stroke-width="3" stroke-linejoin="round"/>',
        '<path d="M14 26 q22 -26 52 -8" fill="none" stroke="#7a3b1e" stroke-width="7" stroke-linecap="round"/>',
        f'<text x="34" y="60" {FONT} font-size="11" text-anchor="middle">head</text>',
        ring(42, 72)])))
    pivots["head"] = (42, 72)
    # ponytail: two tapered segments for secondary motion (optional hair bones, AUTHORING.md 12/15);
    # pivot at the top cap centre, hanging down like a limb, "+" where the next segment attaches
    (OUT / "hair_tail_1.svg").write_text(svg(38, 92, "\n".join([
        '<path d="M7 14 A12 12 0 0 1 31 14 C34 34 28 56 26 72 A7 7 0 0 1 12 72 C10 56 4 34 7 14 Z" '
        'fill="#7a3b1e" stroke="#000" stroke-width="3" stroke-linejoin="round"/>',
        f'<text x="19" y="44" {FONT} font-size="8" text-anchor="middle" fill="#fff" '
        f'transform="rotate(90 19 44)">tail_1</text>',
        ring(19, 14), plus(19, 72)])))
    pivots["hair_tail_1"] = (19, 14)
    (OUT / "hair_tail_2.svg").write_text(svg(30, 74, "\n".join([
        '<path d="M7 10 A8 8 0 0 1 23 10 C26 30 20 48 15 66 C10 48 4 30 7 10 Z" '
        'fill="#6a3218" stroke="#000" stroke-width="3" stroke-linejoin="round"/>',
        f'<text x="15" y="34" {FONT} font-size="7" text-anchor="middle" fill="#fff" '
        f'transform="rotate(90 15 34)">tail_2</text>',
        ring(15, 10)])))
    pivots["hair_tail_2"] = (15, 10)
    # eye frames: pivot at the eye centre
    eyes = {
        "open": '<ellipse cx="12" cy="10" rx="8" ry="6" fill="#fff" stroke="#000" stroke-width="2"/>'
                '<circle cx="15" cy="10" r="3.5" fill="#000"/>',
        "closed": '<path d="M4 11 q8 5 16 0" fill="none" stroke="#000" stroke-width="2.5" stroke-linecap="round"/>',
        "hurt": '<path d="M6 5 l12 10 M18 5 l-12 10" stroke="#000" stroke-width="2.5" stroke-linecap="round"/>',
    }
    for k, body in eyes.items():
        (OUT / f"eye_{k}.svg").write_text(svg(24, 20, body))
    pivots["eye"] = (12, 10)
    mouths = {
        "closed": '<path d="M4 9 h14" stroke="#000" stroke-width="2.5" stroke-linecap="round"/>',
        "open": '<ellipse cx="11" cy="9" rx="6" ry="5" fill="#7a1f1f" stroke="#000" stroke-width="2"/>',
        "grit": '<rect x="3" y="5" width="16" height="8" rx="2" fill="#fff" stroke="#000" stroke-width="2"/>'
                '<path d="M8 5v8M14 5v8" stroke="#000" stroke-width="1"/>',
    }
    for k, body in mouths.items():
        (OUT / f"mouth_{k}.svg").write_text(svg(22, 18, body))
    pivots["mouth"] = (11, 9)
    # sword: pivot at the grip centre, blade pointing UP (-y) in the file
    (OUT / "sword.svg").write_text(svg(36, 190, "\n".join([
        '<path d="M18 6 l8 14 v136 h-16 v-136 z" fill="#c8d0dc" stroke="#000" stroke-width="3" stroke-linejoin="round"/>',
        '<path d="M18 22 v128" stroke="#8a94a3" stroke-width="2"/>',
        '<rect x="4" y="154" width="28" height="8" rx="3" fill="#b08d3c" stroke="#000" stroke-width="2.5"/>',
        '<rect x="13" y="162" width="10" height="22" rx="3" fill="#5a3b22" stroke="#000" stroke-width="2.5"/>',
        f'<text x="18" y="90" {FONT} font-size="10" text-anchor="middle" transform="rotate(-90 18 90)">sword</text>',
        ring(18, 172)])))
    pivots["sword"] = (18, 172)
    # slash fx: 4 flipbook frames of a growing crescent; pivot = arc centre
    for i in range(4):
        sweep = 50 + 35 * i
        import math
        r1, r2 = 120, 96 - 6 * i
        a0 = math.radians(-60)
        a1 = math.radians(-60 + sweep)
        def pt(r, a):
            return 140 + r * math.cos(a), 140 + r * math.sin(a)
        x0, y0 = pt(r1, a0)
        x1, y1 = pt(r1, a1)
        x2, y2 = pt(r2, a1)
        x3, y3 = pt(r2, a0)
        large = 1 if sweep > 180 else 0
        d = (f"M{x0:.1f} {y0:.1f} A{r1} {r1} 0 {large} 1 {x1:.1f} {y1:.1f} "
             f"L{x2:.1f} {y2:.1f} A{r2} {r2} 0 {large} 0 {x3:.1f} {y3:.1f} Z")
        (OUT / f"fx_slash_{i}.svg").write_text(svg(280, 280, "\n".join([
            f'<path d="{d}" fill="#fff4b0" stroke="#000" stroke-width="3" stroke-linejoin="round"/>',
            f'<text x="140" y="140" {FONT} font-size="12" text-anchor="middle">fx {i}</text>'])))
    pivots["fx_slash"] = (140, 140)
    for k, v in sorted(pivots.items()):
        print(f"{k:12} pivot {v}")


if __name__ == "__main__":
    main()
