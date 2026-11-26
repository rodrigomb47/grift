"""Command line interface: ``python -m griftanim <command> ...``

Commands
--------
info      summary of a bank (zip or directory) + validation issues
validate  validation only; exit status 1 when there are errors
render    preview renders: PNG frames, contact sheet, GIF, MP4
unpack    zip -> editable directory (JSON + atlas PNG + original .tex)
pack      character source dir (character.json) or unpacked dir -> mod-ready zip;
          for characters also verifies the zip and writes previews to <dir>/preview/
preview   render a character straight from its source (no zip; fast iteration)
inspect   numbers for a character pose: bone transforms, slot ink extents (ground contact),
          and the pose values that put a bone at a wanted world spot (--want)
reorder   reverse every frame's element list (draw-order test banks)
order-probe  infer the draw-order convention of a proven bank (face vs head overlaps)
qa        style + motion checks for a character source
portrait  600x600 RGBA portrait PNG from a character source
hash      print Klei name hashes
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .animzip import AnimBank, pack_dir, unpack_bank
from .hashing import klei_hash, name_hash
from .render import RenderOptions, Renderer, render_to_files
from .validate import has_errors, validate_bank


def _load(path: str) -> AnimBank:
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"error: {path} does not exist")
    return AnimBank.load(p)


def _parse_frames(spec: str | None) -> list[int] | None:
    """'5', '0:10', '0:100:5', '1,4,9' -> frame list (None = all)."""
    if not spec:
        return None
    out: list[int] = []
    for part in spec.split(","):
        if ":" in part:
            bits = [int(b) if b else None for b in part.split(":")]
            start = bits[0] or 0
            stop = bits[1] if len(bits) > 1 and bits[1] is not None else 10 ** 6
            step = bits[2] if len(bits) > 2 and bits[2] else 1
            out.extend(range(start, stop, step))
        else:
            out.append(int(part))
    return out


def _stored_bounds(an) -> list | None:
    """[x0, y0, x1, y1] union of the anim's STORED frame bboxes (root space, build units): the quickest
    way to read a bank's unit height and where its origin sits (feet at y = 0? centred?)."""
    boxes = [f.bbox for f in an.frames if f.bbox is not None and (f.bbox[2] > 0 or f.bbox[3] > 0)]
    if not boxes:
        return None
    return [round(min(b[0] - b[2] / 2 for b in boxes), 1), round(min(b[1] - b[3] / 2 for b in boxes), 1),
            round(max(b[0] + b[2] / 2 for b in boxes), 1), round(max(b[1] + b[3] / 2 for b in boxes), 1)]


def summarize(bank: AnimBank) -> dict:
    d: dict = {"source": bank.source}
    b = bank.build
    if b is not None:
        d["build"] = {
            "name": b.name, "version": b.version, "materials": b.materials,
            "sdf_materials": b.sdf_materials, "symbols": [
                {"name": s.name, "channel": s.colour_channel, "entries": len(s.frames),
                 "timeline": s.timeline_length, "blank": sum(f.is_blank for f in s.frames),
                 "sizes": sorted({(round(f.w, 1), round(f.h, 1)) for f in s.frames if not f.is_blank})[:6]}
                for s in b.symbols]}
    a = bank.anims
    if a is not None:
        sym_names = {s.hash for s in b.symbols} if b else set()
        nested = {e.symbol for an in a.anims for f in an.frames for e in f.elements
                  if name_hash(e.symbol) not in sym_names and a.anim(e.symbol) is not None}
        d["anims"] = [
            {"name": an.name, "root": an.root_symbol, "fps": an.frame_rate, "looping": an.looping,
             "frames": len(an.frames), "seconds": round(an.duration, 3),
             "elements": sum(len(f.elements) for f in an.frames),
             "max_per_frame": max((len(f.elements) for f in an.frames), default=0),
             "symbols": sorted({e.symbol for f in an.frames for e in f.elements}),
             "nested_child": an.name in nested, "bounds": _stored_bounds(an)}
            for an in a.anims]
    d["textures"] = {n: t.info() for n, t in bank.textures.items()}
    return d


def _print_summary(s: dict) -> None:
    print(f"bank: {s['source']}")
    b = s.get("build")
    if b:
        print(f"build.bin  name={b['name']!r} v{b['version']} materials={b['materials']}"
              + (f" sdf={b['sdf_materials']}" if b['sdf_materials'] else ""))
        for sym in b["symbols"]:
            ch = f" channel={sym['channel']!r}" if sym["channel"] else ""
            print(f"  symbol {sym['name']!r:22}{ch:20} entries={sym['entries']:3} timeline={sym['timeline']:3} "
                  f"blank={sym['blank']:2} sizes={sym['sizes']}")
    else:
        print("build.bin  (absent)")
    anims = s.get("anims")
    if anims is not None:
        print(f"anim.bin   {len(anims)} anims")
        for a in anims:
            tag = " [nested child]" if a["nested_child"] else ""
            print(f"  anim {a['name']!r:22} root={a['root']!r:12} {a['fps']:g}fps loop={a['looping']} "
                  f"frames={a['frames']:4} ({a['seconds']}s) elements={a['elements']:5} "
                  f"max/frame={a['max_per_frame']:2}{tag}")
            print(f"       symbols: {', '.join(a['symbols'])}")
            if a["bounds"]:
                x0, y0, x1, y1 = a["bounds"]
                print(f"       stored bbox bounds: x {x0}..{x1}, y {y0}..{y1} (height {round(y1 - y0, 1)})")
    else:
        print("anim.bin   (absent)")
    for n, t in s["textures"].items():
        print(f"texture {n}: {t['pixel_format']} DDS {t['dds_size'][0]}x{t['dds_size'][1]}"
              f" KTEX {t['ktex_size']} mips={t['mipmap_count']} tag={t['reserved_tag']!r}"
              + ("  [KTEX/DDS size mismatch]" if t["header_size_mismatch"] else ""))


def cmd_info(args) -> int:
    bank = _load(args.bank)
    s = summarize(bank)
    issues = validate_bank(bank)
    if args.json:
        s["issues"] = [vars(i) for i in issues]
        print(json.dumps(s, indent=1))
        return 0
    _print_summary(s)
    if issues:
        print(f"\n{len(issues)} validation note(s):")
        for i in issues:
            if args.verbose or i.level != "info":
                print("  " + str(i))
        hidden = sum(1 for i in issues if i.level == "info") if not args.verbose else 0
        if hidden:
            print(f"  ({hidden} info note(s) hidden; use -v)")
    return 0


def cmd_validate(args) -> int:
    bank = _load(args.bank)
    issues = validate_bank(bank)
    for i in issues:
        if args.verbose or i.level != "info":
            print(i)
    n_err = sum(i.level == "error" for i in issues)
    n_warn = sum(i.level == "warning" for i in issues)
    print(f"{n_err} error(s), {n_warn} warning(s)")
    return 1 if has_errors(issues) else 0


def _top_level_anims(bank: AnimBank) -> list[str]:
    """Anims not used as nested children of other anims."""
    a = bank.anims
    sym = {s.hash for s in bank.build.symbols} if bank.build else set()
    child = {name_hash(e.symbol) for an in a.anims for f in an.frames for e in f.elements} - sym
    return [an.name for an in a.anims if klei_hash(an.name) not in child]


def cmd_render(args) -> int:
    bank = _load(args.bank)
    if bank.anims is None:
        raise SystemExit("error: bank has no anim.bin")
    build_bank = _load(args.build) if args.build else None
    r = Renderer(bank, build_bank, element_order=args.element_order)
    opts = RenderOptions(scale=args.scale, max_size=args.max_size, flip=args.flip,
                         background=None if args.transparent else tuple(args.bg),
                         ground=not args.no_ground, origin=not args.no_origin, bbox=args.bbox,
                         quads=args.quads, label=not args.no_label)
    formats = [f.strip() for f in args.formats.split(",") if f.strip()]
    names = _top_level_anims(bank) if args.anim == "all" else [args.anim]
    out = Path(args.out or f"render_{Path(args.bank).stem}")
    frames = _parse_frames(args.frames)
    for name in names:
        layers = [name] + list(args.overlay or [])
        for layer in layers:
            if bank.anims.anim(layer) is None:
                raise SystemExit(f"error: no anim {layer!r}; available: {', '.join(bank.anim_names)}")
        stem = "+".join(layers).replace(" ", "_") + ("_flip" if args.flip else "")
        res = render_to_files(r, layers, out, opts, formats, frames, stem=stem)
        print(f"{'+'.join(layers)}: {res['frames']} frame(s) @ {res['fps']:g} fps, "
              f"{res['size'][0]}x{res['size'][1]} px -> {out}")
        for k in ("sheet", "gif", "mp4"):
            if k in res:
                print(f"  {k}: {res[k]}")
        if "png" in res:
            print(f"  png: {len(res['png'])} frame(s) in {Path(res['png'][0]).parent}")
        for w in res["warnings"]:
            print(f"  warning: {w}")
    return 0


def cmd_unpack(args) -> int:
    bank = _load(args.bank)
    man = unpack_bank(bank, args.out, crops=args.crops, keep_tex=not args.no_tex)
    print(f"unpacked {args.bank} -> {args.out}")
    for k in ("build", "anim"):
        if k in man:
            print(f"  {man[k]}")
    for n, t in man["textures"].items():
        print(f"  {t.get('png', '(no png)')}  ({n}: {t['info']['pixel_format']} "
              f"{t['info']['dds_size'][0]}x{t['info']['dds_size'][1]})")
    return 0


def _print_compile(res, verbose: bool = False) -> None:
    c = res.char
    pages = " + ".join(f"{p.shape[1]}x{p.shape[0]}" for p in res.atlas.pages)
    print(f"character {c.id!r}: {len(c.parts)} parts ({res.atlas.unique_images} images), "
          f"{len(c.bones)} bones, {len(c.slots)} slots, {len(c.anims)} anims; atlas {pages}")
    for a in c.anims.values():
        extra = (f" aliases={a.aliases}" if a.aliases else "") + (f" events={a.events}" if a.events else "")
        if a.segments:
            extra += " segments=" + ", ".join(f"{g.name}[{g.start}:{g.end}]" + (f"+{g.aliases}" if g.aliases else "")
                                              for g in a.segments)
        print(f"  anim {a.name:16} {a.frames:4} frames @ {a.fps:g} fps{' loop' if a.loop else ''}{extra}")
    if c.element_order != "front_first":
        print(f"  element order: {c.element_order} (element 0 drawn at the BACK)")
    for w in res.warnings:
        print(f"  warning: {w}")
    for i in res.issues:
        if verbose or i.level != "info":
            print(f"  {i}")


def _cmd_pack_character(args) -> int:
    from .character import CharacterError
    from .compile import CompileOptions, compile_character
    from .character import load_character
    try:
        cid = load_character(args.src).id
    except CharacterError as exc:
        print(f"error: {exc}")
        return 1
    out = args.output or args.out or str(Path("out") / f"{cid}.zip")
    opts = CompileOptions(encoder=args.encoder, fmt=args.format, previews=not args.no_preview,
                          preview_dir=args.preview_dir, verify=not args.no_verify,
                          verify_frames=None if args.verify_all else 16, force=args.force,
                          element_order=args.element_order, qa=not args.no_qa, build_name=args.build_name)
    try:
        res = compile_character(args.src, out, opts)
    except CharacterError as exc:
        print(f"error: {exc}")
        return 1
    _print_compile(res, args.verbose)
    if res.zip_path is None:
        print("refusing to write: validation errors (use --force to override)")
        return 1
    print(f"wrote {res.zip_path} ({res.zip_path.stat().st_size} bytes)")
    for p in res.meta_paths:
        print(f"wrote {p}")
    if res.verify is not None:
        v = res.verify
        print("verify: " + ", ".join(f"{k}={'ok' if ok else 'FAIL'}" for k, ok in v["checks"].items()))
        w = v.get("pixel_diff_worst")
        if w:
            print(f"verify: zip vs source render, worst frame {w['anim']}#{w.get('frame')}: "
                  f"PSNR {w['psnr']:.1f} dB, max diff {w['max']:.0f}  ({v['pixel_rule']})")
    if res.previews:
        print(f"previews: {Path(res.previews['parts']).parent}/ "
              f"({len(res.previews.get('anims', {}))} anims: gif + sheet; rest_pose.png, parts.png, atlas*.png, report.json)")
    return 0 if res.ok else 1


def cmd_pack(args) -> int:
    from .character import find_character_file
    if find_character_file(args.src) is not None:
        return _cmd_pack_character(args)
    out = args.output or args.out
    if not out:
        print("error: an output path is required: pack DIR OUT.zip (or -o OUT.zip)")
        return 2
    args.out = out
    bank = pack_dir(args.src, encoder=args.encoder, fmt=args.format, bbox_mode=args.bbox,
                    bbox_inset=args.bbox_inset)
    for n in bank.notes:
        print(f"note: {n}")
    if args.element_order == "back_first":
        from .animzip import reorder_elements
        reorder_elements(bank)
        print("note: element lists reversed (back_first)")
    issues = validate_bank(bank)
    for i in issues:
        if i.level != "info":
            print(i)
    if has_errors(issues) and not args.force:
        print("refusing to write: validation errors (use --force to override)")
        return 1
    p = bank.save_zip(args.out)
    print(f"packed {args.src} -> {p} ({p.stat().st_size} bytes)")
    return 0


def cmd_preview(args) -> int:
    from .atlas import parts_sheet, rasterize_character
    from .bake import Rig
    from .character import CharacterError, load_character
    from .preview import SourceRenderer, rest_pose_image, write_anim_previews
    try:
        char = load_character(args.src)
        rasters = rasterize_character(char)
    except CharacterError as exc:
        print(f"error: {exc}")
        return 1
    rig = Rig(char)
    for w in char.warnings + rig.warnings + [w for r in rasters.values() for w in r.warnings]:
        print(f"warning: {w}")
    out = Path(args.out) if args.out else char.root / "preview" / "source"
    sr = SourceRenderer(char, rasters, rig)
    from .preview import preview_names, resolve_anim
    if args.anim in (None, "all"):
        names = preview_names(char)
        names += [a.name + "@all" for a in char.anims.values() if a.segments]     # whole actions too
    else:
        names = [a.strip() for a in args.anim.split(",")]
    for n in names:
        try:
            resolve_anim(char, n)
        except KeyError as exc:
            print(f"error: {exc.args[0]}")
            return 1
    out.mkdir(parents=True, exist_ok=True)
    rest_pose_image(sr).save(out / "rest_pose.png")
    parts_sheet(char, rasters).save(out / "parts.png")
    res = write_anim_previews(sr, char, out, names, max_h=args.max_height)
    for n, info in res.items():
        print(f"{n}: {info['frames']} frames -> {info.get('gif')}, {info.get('sheet')}")
    if args.frames:
        for n in names:
            ks = [k for k in _parse_frames(args.frames) if 0 <= k < len(sr.get_layer(n).frames)]
            if not ks:
                continue
            r = sr.render([n], RenderOptions(max_size=args.max_height), ks)
            for k, img in zip(ks, r.frames):
                p = out / f"{n.replace('@all', '_whole')}_f{k:03d}.png"
                img.save(p)
                print(f"  {p}")
    print(f"rest pose + parts sheet -> {out}")
    return 0


def cmd_inspect(args) -> int:
    from .atlas import rasterize_character
    from .bake import Rig, pose_anim, solve_local_delta
    from .character import CharacterError, load_character
    from .preview import format_pose_report, pose_report
    try:
        char = load_character(args.src)
        rasters = rasterize_character(char)
    except CharacterError as exc:
        print(f"error: {exc}")
        return 1
    rig = Rig(char)
    try:
        rep = pose_report(char, rasters, rig, anim=args.anim, t=float(args.frame), pose=args.pose)
    except KeyError as exc:
        print(f"error: {exc.args[0]}")
        return 1
    wants = []
    for w in args.want or []:
        name, _, nums = w.partition("=")
        try:
            vals = [float(v) for v in nums.split(",")]
            if name not in char.bone_names or len(vals) not in (2, 3):
                raise ValueError
        except ValueError:
            print(f"error: --want {w!r}: expected BONE=x,y or BONE=x,y,rot with a bone of {char.id!r}")
            return 1
        if args.pose is not None:
            state = rig.evaluate(pose_anim(char, args.pose), 0.0)
        elif args.anim is not None:
            from .preview import resolve_anim
            a, start = resolve_anim(char, args.anim)
            state = rig.evaluate(a, float(args.frame) + start)
        else:
            state = rig.evaluate(None, 0.0)
        delta = solve_local_delta(char, state, name, *vals)
        wants.append({"bone": name, "world": vals, "delta": delta})
    if args.json:
        rep["want"] = wants
        print(json.dumps(rep, indent=1))
        return 0
    print(format_pose_report(rep))
    for w in wants:
        d = w["delta"]
        val = {"pos": [round(v, 1) + 0.0 for v in d["pos"]]}            # + 0.0: no "-0.0"
        if "rot" in d:
            val["rot"] = round(d["rot"], 1) + 0.0
        print(f"want {w['bone']} at {w['world']}: write in the pose/track (deltas from rest, parent as posed "
              f"here): \"{w['bone']}\": {json.dumps(val)}")
    return 0


def cmd_reorder(args) -> int:
    from .animzip import reorder_elements
    bank = _load(args.bank)
    n = reorder_elements(bank)
    p = bank.save_zip(args.out)
    print(f"reversed the element order of {n} frame(s) (tz = new index; bboxes unchanged) -> {p}")
    print("render it with --element-order back_first to see what the game would draw if element 0 is "
          "at the BACK")
    return 0


FACE_RE = r"eye|mouth|brow|pupil|iris|lash|nose|lip|teeth|blush|mouth"
HEAD_RE = r"^(head|face|skull)([_ ]?(base|front|0|1))?$"


def order_evidence(bank: AnimBank, front_re: str = FACE_RE, back_re: str = HEAD_RE) -> dict:
    """Per frame: do elements matching ``front_re`` (by layer or symbol name, e.g. eyes, mouth) that
    overlap an element matching ``back_re`` (e.g. head) have LOWER indices (evidence that element 0
    is in front) or higher ones?  Overlap = their transformed quads' boxes intersect."""
    import re

    from .scene import Scene, quad_corners, element_matrix
    fr_re, bk_re = re.compile(front_re, re.I), re.compile(back_re, re.I)
    syms = bank.build.symbol_map() if bank.build else {}
    out = {"front_first": 0, "back_first": 0, "frames": 0, "examples": []}
    for a in bank.anims.anims:
        for k, fr in enumerate(a.frames):
            boxes = []
            for i, e in enumerate(fr.elements):
                sym = syms.get(name_hash(e.symbol))
                bf = sym.frame_at(e.symbol_frame) if sym else None
                if bf is None or bf.is_blank:
                    continue
                c = quad_corners(bf, element_matrix(e))
                tag = ("F" if (fr_re.search(e.layer) or fr_re.search(e.symbol)) else
                       "B" if (bk_re.search(e.layer) or bk_re.search(e.symbol)) else None)
                if tag:
                    boxes.append((i, tag, c.min(0), c.max(0), e.layer or e.symbol))
            votes = []
            for i, t, lo, hi, n1 in boxes:
                if t != "F":
                    continue
                for j, t2, lo2, hi2, n2 in boxes:
                    if t2 == "B" and (lo <= hi2).all() and (lo2 <= hi).all():
                        votes.append((i < j, n1, i, n2, j))
            if votes:
                out["frames"] += 1
                ff = sum(v[0] for v in votes) > len(votes) / 2
                out["front_first" if ff else "back_first"] += 1
                if len(out["examples"]) < 6:
                    v = votes[0]
                    out["examples"].append(f"{a.name}#{k}: {v[1]!r} is element {v[2]}, {v[3]!r} is element {v[4]}")
    return out


def cmd_order_probe(args) -> int:
    bank = _load(args.bank)
    if bank.anims is None or bank.build is None:
        print("error: needs both anim.bin and build.bin")
        return 1
    ev = order_evidence(bank, args.front, args.back)
    print(f"frames where a front feature (/{args.front}/) overlaps a back part (/{args.back}/): {ev['frames']}")
    for e in ev["examples"]:
        print(f"  {e}")
    if not ev["frames"]:
        print("no evidence: no overlapping face/head elements by those name patterns (try --front/--back)")
        return 2
    print(f"  feature has the LOWER index  -> element 0 is in FRONT (front_first): {ev['front_first']} frame(s)")
    print(f"  feature has the HIGHER index -> element 0 is at the BACK (back_first): {ev['back_first']} frame(s)")
    verdict = "front_first" if ev["front_first"] > ev["back_first"] else "back_first"
    print(f"verdict for this bank (assuming it renders correctly in game): {verdict}")
    return 0


def cmd_qa(args) -> int:
    from .atlas import rasterize_character
    from .bake import Rig
    from .character import CharacterError, load_character
    from .qa import run_qa
    try:
        char = load_character(args.src)
    except CharacterError as exc:
        print(f"error: {exc}")
        return 1
    rasters = rasterize_character(char)
    issues, metrics = run_qa(char, rasters, Rig(char))
    if args.json:
        print(json.dumps({"issues": [vars(i) for i in issues], "metrics": metrics}, indent=1, default=str))
        return 0
    st = metrics["style"]
    print(f"{char.id}: style metrics: " + ", ".join(
        f"{k}={v:.3g}" if isinstance(v, float) else f"{k}={v}" for k, v in st.items()
        if k not in ("shadow_by_material", "margin_violations")))
    if "shadow_by_material" in st:
        print("  shadow coverage by material: " + ", ".join(f"{k} {v:.0%}" for k, v in st["shadow_by_material"].items()))
    mo = metrics["motion"]
    print(f"  figure height {mo['figure_height']:.1f} units")
    for an, feet in mo["skate"].items():
        print(f"  {an:14} planted-foot slide: " + ", ".join(f"{f} {v['total']:.1f}" for f, v in feet.items()))
    for an, v in mo["idle"].items():
        hd = v["head"]
        print(f"  {an:14} idle travel: head {max(hd) if hd else 0:.1f}, max {v['max_travel']:.1f} ({v['max_slot']})")
    for i in issues:
        print(f"  {i}")
    print(f"{len(issues)} warning(s)")
    return 0


def cmd_portrait(args) -> int:
    from .character import CharacterError, load_character
    from .preview import portrait_image
    try:
        char = load_character(args.src)
        img = portrait_image(char, anim=args.anim, frame=args.frame, pose=args.pose, size=args.size,
                             crop=args.crop, flip=args.flip, head_bone=args.head_bone)
    except (CharacterError, KeyError, ValueError) as exc:
        print(f"error: {exc.args[0] if exc.args else exc}")
        return 1
    out = Path(args.out or (Path("out") / f"{char.id}_portrait.png"))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(f"wrote {out} ({img.size[0]}x{img.size[1]} RGBA, crop={args.crop})")
    return 0


def cmd_hash(args) -> int:
    for n in args.names:
        print(f"0x{klei_hash(n):08X}  {n}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="griftanim", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"griftanim {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("info", help="summarise a bank (zip or directory)")
    p.add_argument("bank")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("-v", "--verbose", action="store_true", help="show info-level notes too")
    p.set_defaults(fn=cmd_info)

    p = sub.add_parser("validate", help="check a bank; exit 1 on errors")
    p.add_argument("bank")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=cmd_validate)

    p = sub.add_parser("render", help="render preview frames / sheet / gif / mp4")
    p.add_argument("bank")
    p.add_argument("--anim", required=True, help="anim name, or 'all' for every top-level anim")
    p.add_argument("--overlay", action="append", help="extra anim drawn on top (repeatable), e.g. idle_fx")
    p.add_argument("--build", help="take build + atlas from this other bank (shared anim sets)")
    p.add_argument("--out", help="output directory (default ./render_<bank>)")
    p.add_argument("--frames", help="frame selection: 5 | 0:10 | 0:100:5 | 1,4,9")
    p.add_argument("--formats", default="png,sheet,gif,mp4", help="comma list of png,sheet,gif,mp4")
    p.add_argument("--scale", type=float, help="px per build unit (default: fit --max-size)")
    p.add_argument("--max-size", type=int, default=900)
    p.add_argument("--flip", action="store_true", help="mirror like the game's SetXFlip (other facing)")
    p.add_argument("--bbox", action="store_true", help="draw the stored frame bbox")
    p.add_argument("--quads", action="store_true", help="outline every quad (debug)")
    p.add_argument("--transparent", action="store_true", help="transparent PNG background")
    p.add_argument("--bg", type=int, nargs=3, default=(52, 54, 64), metavar=("R", "G", "B"))
    p.add_argument("--no-ground", action="store_true")
    p.add_argument("--no-origin", action="store_true")
    p.add_argument("--no-label", action="store_true")
    p.add_argument("--element-order", default="front_first", choices=["front_first", "back_first"],
                   help="draw-order convention: element 0 in front (default, INFERRED) or at the back")
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("unpack", help="zip -> editable directory (json + png + tex)")
    p.add_argument("bank")
    p.add_argument("out")
    p.add_argument("--crops", action="store_true", help="also export each symbol frame as a PNG")
    p.add_argument("--no-tex", action="store_true", help="do not keep the original .tex bytes")
    p.set_defaults(fn=cmd_unpack)

    p = sub.add_parser("pack", help="character dir or unpacked dir -> mod-ready zip (+ verify + previews)")
    p.add_argument("src", help="characters/<id> (has character.json) or a directory made by 'unpack'")
    p.add_argument("out", nargs="?", help="output zip (or use -o)")
    p.add_argument("-o", "--output", help="output zip (characters default: out/<id>.zip)")
    p.add_argument("--encoder", default="auto", choices=["auto", "magick", "numpy"])
    p.add_argument("--format", default="dxt5", choices=["dxt5", "bgra"],
                   help="texture format (bgra is UNVERIFIED in game)")
    p.add_argument("--force", action="store_true", help="write even with validation errors")
    p.add_argument("--no-preview", action="store_true", help="characters: skip preview rendering")
    p.add_argument("--preview-dir", help="characters: preview directory (default <char>/preview)")
    p.add_argument("--no-verify", action="store_true", help="characters: skip re-reading/pixel-diffing the zip")
    p.add_argument("--verify-all", action="store_true", help="characters: pixel-diff every frame (default 16/anim)")
    p.add_argument("--element-order", choices=["front_first", "back_first"],
                   help="characters: override export.element_order; unpacked dirs: back_first reverses "
                        "every frame's element list before writing")
    p.add_argument("--no-qa", action="store_true", help="characters: skip the style/motion checks")
    p.add_argument("--build-name", help="characters: override build_name (e.g. two test variants of one rig)")
    p.add_argument("--bbox", default="changed", choices=["changed", "all", "keep"],
                   help="unpacked dirs: recompute frame bboxes and tz for frames edited since unpack "
                        "(default), for all frames, or keep the stored values")
    p.add_argument("--bbox-inset", type=float, default=0.0,
                   help="unpacked dirs: shrink recomputed bboxes by this many units per side")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=cmd_pack)

    p = sub.add_parser("preview", help="render a character from its source rig (no zip; fast)")
    p.add_argument("src", help="characters/<id>")
    p.add_argument("--anim", help="anim name(s), comma separated, or 'all' (default)")
    p.add_argument("--out", help="output dir (default <char>/preview/source)")
    p.add_argument("--frames", help="also save single frames: 5 | 0:10 | 0:100:5 | 1,4,9")
    p.add_argument("--max-height", type=int, default=600)
    p.set_defaults(fn=cmd_preview)

    p = sub.add_parser("inspect", help="numbers for a character pose: bones, slot ink extents, --want solver")
    p.add_argument("src", help="characters/<id>")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--anim", help="anim (or alias) to evaluate; default: rest pose")
    g.add_argument("--pose", help="evaluate a named pose on its own")
    p.add_argument("--frame", type=float, default=0.0, help="frame of --anim (default 0)")
    p.add_argument("--want", action="append", metavar="BONE=x,y[,rot]",
                   help="solve the pose delta that puts BONE's origin at world x,y (and its +x axis at rot)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_inspect)

    p = sub.add_parser("reorder", help="reverse every frame's element list (front_first <-> back_first)")
    p.add_argument("bank")
    p.add_argument("out", help="output zip")
    p.set_defaults(fn=cmd_reorder)

    p = sub.add_parser("order-probe", help="infer the draw-order convention of a proven bank from face/head overlaps")
    p.add_argument("bank")
    p.add_argument("--front", default=FACE_RE, help="regex for elements that must be drawn in front (default: face features)")
    p.add_argument("--back", default=HEAD_RE, help="regex for elements they cover (default: head)")
    p.set_defaults(fn=cmd_order_probe)

    p = sub.add_parser("qa", help="style + motion checks for a character source (no zip)")
    p.add_argument("src", help="characters/<id>")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_qa)

    p = sub.add_parser("portrait", help="render a 600x600 RGBA portrait PNG from a character source")
    p.add_argument("src", help="characters/<id>")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--anim", help="anim (or segment/alias) to take the pose from; default: rest pose")
    g.add_argument("--pose", help="named pose")
    p.add_argument("--frame", type=float, default=0.0)
    p.add_argument("--size", type=int, default=600)
    p.add_argument("--crop", default="bust", choices=["bust", "head"])
    p.add_argument("--flip", action="store_true", help="mirror (facing left)")
    p.add_argument("--head-bone", default="head")
    p.add_argument("-o", "--out", help="output PNG (default out/<id>_portrait.png)")
    p.set_defaults(fn=cmd_portrait)

    p = sub.add_parser("hash", help="print Klei name hashes")
    p.add_argument("names", nargs="+")
    p.set_defaults(fn=cmd_hash)
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
