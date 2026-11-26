#!/usr/bin/env python3
"""Review boards for art iterations (not used by the compiler).

    python3 characters/saela/review.py TAG            # model sheet (rest pose, straight from the SVGs)
    python3 characters/saela/review.py TAG --pose guard   # a rig pose/anim frame via griftanim (with grain)

Writes preview/iterations/TAG.png: the figure at preview size (1x), at combat size (0.5x, about what
a ~230 px tall fighter looks like), and a 2x close-up of the head and torso, side by side on the
mid-grey background the previews use.  Keep every board: they are the before/after record.
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools" / "griftanim"))
BG = (90, 92, 102)


def svg_png(path: Path, scale: float) -> Image.Image:
    import cairosvg
    return Image.open(io.BytesIO(cairosvg.svg2png(url=str(path), scale=scale))).convert("RGBA")


def rig_png(anim: str | None, pose: str | None, frame: int, scale: float) -> Image.Image:
    from griftanim.atlas import rasterize_character
    from griftanim.bake import pose_anim
    from griftanim.character import load_character
    from griftanim.preview import SourceRenderer
    from griftanim.render import RenderOptions
    char = load_character(HERE)
    r = SourceRenderer(char, rasterize_character(char))
    if pose:
        char.anims["__pose"] = pose_anim(char, pose)
        anim = "__pose"
    opts = RenderOptions(scale=scale, margin=12, background=BG, ground=True, origin=False, label=False)
    return r.render([anim], opts, frames=[frame]).frames[0].convert("RGBA")


def board(full: Image.Image, small: Image.Image, close: Image.Image, title: str) -> Image.Image:
    pad = 12
    w = full.width + small.width + close.width + 4 * pad
    h = max(full.height, small.height, close.height) + 2 * pad + 18
    out = Image.new("RGB", (w, h), (40, 41, 48))
    x = pad
    for im in (full, small, close):
        bg = Image.new("RGB", im.size, BG)
        bg.paste(im, (0, 0), im)
        out.paste(bg, (x, pad + 18))
        x += im.width + pad
    ImageDraw.Draw(out).text((pad, 4), title, fill=(230, 230, 230))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--pose")
    ap.add_argument("--anim")
    ap.add_argument("--frame", type=int, default=0)
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    outdir = HERE / "preview" / "iterations"
    outdir.mkdir(parents=True, exist_ok=True)
    if a.pose or a.anim:
        full = rig_png(a.anim, a.pose, a.frame, 1.0)
        small = rig_png(a.anim, a.pose, a.frame, 0.5)
        big = rig_png(a.anim, a.pose, a.frame, 2.0)
    else:
        sheet = HERE / "preview" / "model_sheet.svg"
        full, small, big = svg_png(sheet, 1.0), svg_png(sheet, 0.5), svg_png(sheet, 2.0)
    # close-up: the upper ~45 % of the 2x render (head, shoulders, chest)
    bb = big.getbbox() or (0, 0, big.width, big.height)
    close = big.crop((bb[0], bb[1], bb[2], bb[1] + int((bb[3] - bb[1]) * 0.45)))
    title = f"{a.tag}: 1x | 0.5x (combat size) | 2x close-up   {a.note}"
    img = board(full, small, close, title)
    img.save(outdir / f"{a.tag}.png")
    print(outdir / f"{a.tag}.png", img.size)


def expressions(tag: str) -> None:
    """Head close-ups for every eyes/mouth frame (and the hand frames) at 3x, one sheet."""
    import importlib.util
    import cairosvg
    spec = importlib.util.spec_from_file_location("mp", HERE / "make_parts.py")
    mp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mp)
    for fn in ("draw_head", "draw_eyes", "draw_mouth", "draw_hair", "draw_neck", "draw_torso", "draw_arms",
               "draw_hands"):
        getattr(mp, fn)()
    head_slots = ["hair_tail_2", "hair_tail_1", "hair_back", "torso", "neck", "head", "side_lock", "ahoge",
                  "hair_front", "eyes", "mouth", "brows"]
    combos = [("open", "neutral", "neutral"), ("half", "neutral", "soft"), ("closed", "smirk", "soft"),
              ("angry", "grit", "angry"), ("angry", "shout", "angry"), ("hurt", "hurt", "knit"),
              ("wide", "shout", "raised")]
    tiles = []
    for eyes, mouth, brows in combos:
        frames = {"eyes": eyes, "mouth": mouth, "brows": brows}
        body = "".join(f"<g>{dict(mp.DOCS[s]).get(frames.get(s), mp.DOCS[s][0][1]).body()}</g>" for s in head_slots)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="105" viewBox="-52 -490 100 105">'
               f'<rect x="-52" y="-490" width="100" height="105" fill="#5a5c66"/>{body}</svg>')
        im = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), scale=3))).convert("RGB")
        ImageDraw.Draw(im).text((4, 2), f"{eyes} / {mouth} / {brows}", fill=(240, 240, 240))
        tiles.append(im)
    for part, frames in (("hand_r", ("open", "fist", "grip")), ("hand_l", ("open", "fist", "spread"))):
        for fr in frames:
            k = dict(mp.DOCS[part])[fr]
            x, y, w, h = k.view(6)
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{x} {y} {w} {h}">'
                   f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#5a5c66"/>{k.body()}</svg>')
            im = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), scale=4))).convert("RGB")
            ImageDraw.Draw(im).text((2, 2), f"{part}:{fr}", fill=(240, 240, 240))
            tiles.append(im)
    W = sum(t.width for t in tiles[:4]) + 50
    rows = [tiles[:4], tiles[4:7], tiles[7:]]
    H = sum(max(t.height for t in r) for r in rows) + 40
    out = Image.new("RGB", (max(W, sum(t.width for t in tiles[7:]) + 80), H), (40, 41, 48))
    y = 10
    for r in rows:
        x = 10
        for t in r:
            out.paste(t, (x, y))
            x += t.width + 10
        y += max(t.height for t in r) + 10
    path = HERE / "preview" / "iterations" / f"{tag}.png"
    out.save(path)
    print(path, out.size)


def pose_strip(tag: str, names: list[str], scale: float = 0.55, note: str = "") -> Path:
    """Several poses (or anim:frame) side by side at one scale, ground line shown, origin marked."""
    from griftanim.atlas import rasterize_character
    from griftanim.bake import pose_anim
    from griftanim.character import load_character
    from griftanim.preview import SourceRenderer
    from griftanim.render import RenderOptions
    char = load_character(HERE)
    r = SourceRenderer(char, rasterize_character(char))
    ims = []
    for n in names:
        if ":" in n:
            an, fr = n.split(":")
            anim, frame = an, int(fr)
        else:
            char.anims["__p_" + n] = pose_anim(char, n)
            anim, frame = "__p_" + n, 0
        opts = RenderOptions(scale=scale, margin=10, background=BG, ground=True, origin=True, label=False)
        ims.append((n, r.render([anim], opts, frames=[frame]).frames[0].convert("RGB")))
    # bottom-align on the ground line
    H = max(im.height for _, im in ims) + 20
    W = sum(im.width for _, im in ims) + 10 * (len(ims) + 1)
    out = Image.new("RGB", (W, H + 14), (40, 41, 48))
    x = 10
    for n, im in ims:
        out.paste(im, (x, H - im.height + 14))
        ImageDraw.Draw(out).text((x, 2), n, fill=(240, 240, 240))
        x += im.width + 10
    if note:
        ImageDraw.Draw(out).text((W - 6 * len(note) - 10, 2), note, fill=(200, 200, 120))
    path = HERE / "preview" / "iterations" / f"{tag}.png"
    out.save(path)
    print(path, out.size)
    return path


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--strip":
        pose_strip(sys.argv[2], sys.argv[3].split(","), float(sys.argv[4]) if len(sys.argv) > 4 else 0.55)
    elif len(sys.argv) > 2 and sys.argv[1] == "--expressions":
        expressions(sys.argv[2])
    else:
        main()
