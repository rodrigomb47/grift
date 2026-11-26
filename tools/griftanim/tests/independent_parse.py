"""Independent Griftlands anim-bank parser, kept as a CROSS-CHECK for griftanim (tests/test_independent.py).

Written during the code review from the reference layout only (RageLeague/GriftlandsAnimConversion ganim_io.py
and the Klei developer's format diagram, both MIT, read not copied).  It deliberately shares NO code with
griftanim: if both agree on our output, a bug would have to be made twice the same way.
Usage: python3 -I independent_parse.py <zip-or-dir> [...]
"""
import io
import json
import math
import struct
import sys
import zipfile
from pathlib import Path


class R:
    def __init__(s, b):
        s.b = b
        s.p = 0

    def u32(s):
        v = struct.unpack_from("<I", s.b, s.p)[0]
        s.p += 4
        return v

    def i32(s):
        v = struct.unpack_from("<i", s.b, s.p)[0]
        s.p += 4
        return v

    def f32(s):
        v = struct.unpack_from("<f", s.b, s.p)[0]
        s.p += 4
        return v

    def str(s):
        n = s.u32()
        if n > 10000:
            raise ValueError(f"absurd string length {n} at {s.p-4}")
        v = s.b[s.p:s.p + n]
        s.p += n
        return v.decode("ascii")  # reference says ASCII

    def left(s):
        return len(s.b) - s.p


def sdbm(s):
    h = 0
    for c in s.lower().encode("ascii"):
        h = (c + (h << 6) + (h << 16) - h) & 0xFFFFFFFF
    return h


def parse_build(b):
    r = R(b)
    assert b[:4] == b"BILD", b[:4]
    r.p = 4
    d = {"version": r.u32()}
    nsym = r.u32()
    d["hdr_total_frames"] = r.u32()
    d["name"] = r.str()
    d["materials"] = [r.str() for _ in range(r.u32())]
    d["sdf"] = [r.str() for _ in range(r.u32())]
    syms = []
    for _ in range(nsym):
        sh, ch, loop, nf = r.u32(), r.u32(), r.u32(), r.u32()
        frames = []
        for _ in range(nf):
            fn, dur, img = r.u32(), r.u32(), r.u32()
            x, y, w, h, u0, v0, u1, v1 = (r.f32() for _ in range(8))
            frames.append(dict(fn=fn, dur=dur, img=img, x=x, y=y, w=w, h=h, u0=u0, v0=v0, u1=u1, v1=v1))
        syms.append(dict(hash=sh, ch=ch, loop=loop, frames=frames))
    d["symbols"] = syms
    tab = []
    for _ in range(r.u32()):
        h = r.u32()
        tab.append((h, r.str()))
    d["table"] = tab
    d["leftover"] = r.left()
    return d


def parse_anim(b):
    r = R(b)
    assert b[:4] == b"ANIM", b[:4]
    r.p = 4
    d = {"version": r.u32(), "hdr_elems": r.u32(), "hdr_frames": r.u32()}
    anims = []
    for _ in range(r.u32()):
        a = {"name": r.str(), "root": r.str(), "rate": r.f32(), "loop": r.u32()}
        frames = []
        for _ in range(r.u32()):
            bx, by, bw, bh = r.f32(), r.f32(), r.f32(), r.f32()
            els = []
            for _ in range(r.u32()):
                sh, sf, fh = r.u32(), r.u32(), r.u32()
                ap, bp, gp, rp, aa, ba, ga, ra = (r.f32() for _ in range(8))
                ma, mb, mc, md, tx, ty, tz = (r.f32() for _ in range(7))
                els.append(dict(sh=sh, sf=sf, fh=fh, mul=(rp, gp, bp, ap), add=(ra, ga, ba, aa),
                                m=(ma, mb, mc, md, tx, ty), tz=tz))
            frames.append(dict(bbox=(bx, by, bw, bh), els=els))
        a["frames"] = frames
        anims.append(a)
    d["anims"] = anims
    tab = []
    for _ in range(r.u32()):
        h = r.u32()
        tab.append((h, r.str()))
    d["table"] = tab
    d["leftover"] = r.left()
    return d


DDS_FLAGS = {0x1: "CAPS", 0x2: "HEIGHT", 0x4: "WIDTH", 0x8: "PITCH", 0x1000: "PIXELFORMAT",
             0x20000: "MIPMAPCOUNT", 0x80000: "LINEARSIZE", 0x800000: "DEPTH"}


def parse_tex(b):
    d = {}
    off = 0
    if b[:4] == b"KTEX":
        d["ktex_ver"], d["ktex_w"], d["ktex_h"] = struct.unpack_from("<BHH", b, 4)
        off = 9
    assert b[off:off + 4] == b"DDS ", b[off:off + 4]
    size, flags, h, w, pitch, depth, mips = struct.unpack_from("<7I", b, off + 4)
    reserved = b[off + 32:off + 76]
    pfsize, pfflags, fourcc, bits, rm, gm, bm, am = struct.unpack_from("<2I4s5I", b, off + 76)
    caps, caps2, caps3, caps4, res2 = struct.unpack_from("<5I", b, off + 108)
    payload = len(b) - off - 128
    blk = {b"DXT1": 8, b"DXT3": 16, b"DXT5": 16}.get(fourcc)
    lvl0 = ((w + 3) // 4) * ((h + 3) // 4) * blk if blk else w * h * bits // 8
    d.update(dds_size=size, flags=hex(flags), flag_names="|".join(v for k, v in DDS_FLAGS.items() if flags & k),
             w=w, h=h, pitch_or_linear=pitch, depth=depth, mips=mips,
             reserved=reserved.rstrip(b"\0").decode("latin1"), pf_size=pfsize, pf_flags=hex(pfflags),
             fourcc=fourcc, bits=bits, masks=[hex(m) for m in (rm, gm, bm, am)],
             caps=hex(caps), caps2=hex(caps2), payload=payload, level0=lvl0,
             pow2=(w & (w - 1) == 0, h & (h - 1) == 0), mult4=(w % 4 == 0, h % 4 == 0))
    return d


def load(path):
    p = Path(path)
    if p.is_dir():
        return {n.name: n.read_bytes() for n in p.iterdir() if n.is_file()}
    with zipfile.ZipFile(p) as z:
        return {i.filename: z.read(i) for i in z.infolist()}


def analyse(path):
    files = load(path)
    out = {"path": str(path), "files": sorted(files)}
    B = parse_build(files["build.bin"])
    A = parse_anim(files["anim.bin"])
    probs = []
    # --- build
    nfr = sum(len(s["frames"]) for s in B["symbols"])
    if nfr != B["hdr_total_frames"]:
        probs.append(f"build hdr total_frames {B['hdr_total_frames']} != {nfr}")
    if B["leftover"]:
        probs.append(f"build leftover {B['leftover']}")
    btab = dict(B["table"])
    for h, s in B["table"]:
        if sdbm(s) != h:
            probs.append(f"build table hash mismatch {h:08X} {s!r} sdbm={sdbm(s):08X}")
    hs = [s["hash"] for s in B["symbols"]]
    out["build_sorted_by_hash"] = hs == sorted(hs)
    out["build_dup_hash"] = len(hs) != len(set(hs))
    for s in B["symbols"]:
        if s["hash"] not in btab:
            probs.append(f"symbol hash {s['hash']:08X} not in table")
        if s["ch"] and s["ch"] not in btab:
            probs.append(f"channel hash {s['ch']:08X} not in table")
    out["build_table_has_zero"] = 0 in btab
    out["build_channels"] = sorted({btab.get(s["ch"], hex(s["ch"])) for s in B["symbols"]})
    out["build_sym_loop"] = sorted({s["loop"] for s in B["symbols"]})
    imgs = [f["img"] for s in B["symbols"] for f in s["frames"]]
    out["build_img_idx"] = sorted(set(imgs))
    out["build_name"] = B["name"]
    out["materials"] = B["materials"]
    out["sdf"] = B["sdf"]
    out["n_symbols"] = len(B["symbols"])
    out["n_build_frames"] = nfr
    out["table_order_build"] = [s for _, s in B["table"]][:6]
    # frame_num / duration layout per symbol
    nonstd = []
    uvbad = []
    sizes = []
    for s in B["symbols"]:
        expect = 0
        for f in s["frames"]:
            if f["fn"] != expect:
                nonstd.append((btab.get(s["hash"]), f["fn"], expect))
            expect = f["fn"] + f["dur"]
            if f["dur"] != 1:
                nonstd.append((btab.get(s["hash"]), "dur", f["dur"]))
            for k in ("u0", "v0", "u1", "v1"):
                if not (0 <= f[k] <= 1):
                    uvbad.append((btab.get(s["hash"]), k, f[k]))
            if f["u1"] < f["u0"] or f["v1"] < f["v0"]:
                uvbad.append((btab.get(s["hash"]), "inverted", f["u0"], f["v0"], f["u1"], f["v1"]))
            sizes.append((f["w"], f["h"]))
            if f["img"] >= len(B["materials"]):
                probs.append(f"image index {f['img']} >= num materials {len(B['materials'])} in {btab.get(s['hash'])}")
            for k in ("x", "y", "w", "h", "u0", "v0", "u1", "v1"):
                if not math.isfinite(f[k]):
                    probs.append(f"non-finite {k} in {btab.get(s['hash'])}")
    out["build_frame_nonstandard"] = nonstd[:10]
    out["n_build_frame_nonstandard"] = len(nonstd)
    out["uv_bad"] = uvbad[:10]
    if sizes:
        out["build_wh_range"] = [min(w for w, h in sizes), max(w for w, h in sizes), min(h for w, h in sizes), max(h for w, h in sizes)]
    # --- anim
    if A["leftover"]:
        probs.append(f"anim leftover {A['leftover']}")
    ne = sum(len(f["els"]) for a in A["anims"] for f in a["frames"])
    nf = sum(len(a["frames"]) for a in A["anims"])
    if ne != A["hdr_elems"] or nf != A["hdr_frames"]:
        probs.append(f"anim hdr ({A['hdr_elems']},{A['hdr_frames']}) != ({ne},{nf})")
    atab = dict(A["table"])
    for h, s in A["table"]:
        if sdbm(s) != h:
            probs.append(f"anim table hash mismatch {h:08X} {s!r}")
    out["anim_table_has_zero"] = 0 in atab
    symmap = {s["hash"]: s for s in B["symbols"]}
    anames = {sdbm(a["name"]): a for a in A["anims"]}
    out["anims"] = []
    tz_kinds = set()
    det_neg = 0
    scales = []
    mul_range = [9, -9]
    add_range = [9, -9]
    unresolved = set()
    missing_frames = []
    el_counts = []
    max_abs_t = 0
    bbox_bad = []
    for a in A["anims"]:
        info = {"name": a["name"], "root": a["root"], "rate": a["rate"], "loop": a["loop"], "frames": len(a["frames"])}
        out["anims"].append(info)
        for fi, f in enumerate(a["frames"]):
            el_counts.append(len(f["els"]))
            bx, by, bw, bh = f["bbox"]
            if not all(math.isfinite(v) for v in f["bbox"]) or bw < 0 or bh < 0:
                bbox_bad.append((a["name"], fi, f["bbox"]))
            if f["els"] and bw == 0 and bh == 0:
                bbox_bad.append((a["name"], fi, "zero bbox with elements"))
            for ei, e in enumerate(f["els"]):
                if e["tz"] == ei:
                    tz_kinds.add("index")
                elif e["tz"] == 0:
                    tz_kinds.add("zero")
                else:
                    tz_kinds.add(f"other:{e['tz']}")
                ma, mb, mc, md, tx, ty = e["m"]
                if not all(math.isfinite(v) for v in e["m"] + e["mul"] + e["add"] + (e["tz"],)):
                    probs.append(f"non-finite value in {a['name']}#{fi} el{ei}")
                det = ma * md - mb * mc
                if det < 0:
                    det_neg += 1
                scales.append((math.hypot(ma, mb), math.hypot(mc, md)))
                max_abs_t = max(max_abs_t, abs(tx), abs(ty))
                for v in e["mul"]:
                    mul_range[0] = min(mul_range[0], v)
                    mul_range[1] = max(mul_range[1], v)
                for v in e["add"]:
                    add_range[0] = min(add_range[0], v)
                    add_range[1] = max(add_range[1], v)
                if e["sh"] in symmap:
                    s = symmap[e["sh"]]
                    if not any(fr["fn"] <= e["sf"] < fr["fn"] + fr["dur"] for fr in s["frames"]):
                        missing_frames.append((a["name"], fi, atab.get(e["sh"]), e["sf"]))
                elif e["sh"] in anames:
                    pass
                else:
                    unresolved.add(atab.get(e["sh"], hex(e["sh"])))
                if e["sh"] not in atab:
                    probs.append(f"element symbol hash {e['sh']:08X} missing from anim table")
                if e["fh"] and e["fh"] not in atab:
                    probs.append(f"folder hash {e['fh']:08X} missing from anim table")
    out["tz_kinds"] = sorted(tz_kinds)[:8]
    out["n_elements"] = ne
    out["neg_det"] = det_neg
    if scales:
        sx = [s[0] for s in scales]
        sy = [s[1] for s in scales]
        out["scale_range"] = [round(min(sx), 4), round(max(sx), 4), round(min(sy), 4), round(max(sy), 4)]
    out["max_abs_translation"] = round(max_abs_t, 2)
    out["mul_range"] = mul_range
    out["add_range"] = add_range
    out["unresolved_symbols"] = sorted(map(str, unresolved))
    out["missing_symbol_frames"] = missing_frames[:10]
    out["n_missing_symbol_frames"] = len(missing_frames)
    out["elements_per_frame"] = [min(el_counts), max(el_counts)] if el_counts else None
    out["bbox_bad"] = bbox_bad[:10]
    out["table_order_anim"] = [s for _, s in A["table"]][:6]
    # textures
    out["tex"] = {}
    for n, b in files.items():
        if n.endswith(".tex"):
            out["tex"][n] = parse_tex(b)
            if B["materials"] and n not in B["materials"]:
                probs.append(f"{n} present but not referenced in materials")
    for m in B["materials"]:
        if m not in files:
            probs.append(f"material {m} missing from bank")
    out["problems"] = probs
    return out, B, A


if __name__ == "__main__":
    for p in sys.argv[1:]:
        o, _, _ = analyse(p)
        print(json.dumps(o, indent=1, default=str))
