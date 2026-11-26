"""Compile a character source directory into a mod-ready anim zip, then verify and preview it.

``compile_character(dir, out_zip)``:

1. load + validate the source (:mod:`griftanim.character`);
2. rasterise every part frame and pack the atlas pages (:mod:`griftanim.atlas`);
3. bake every anim with forward kinematics + IK (:mod:`griftanim.bake`);
4. encode the atlas (DXT5 by default, :mod:`griftanim.tex`) and write the zip with frame bboxes
   (union of quads inset by the pad, like Klei's exporter);
5. write sidecars next to the zip: ``<id>.anim_meta.json`` and ``<id>_anim_meta.lua`` (events, loop
   intent, durations: things anim.bin cannot store, FORMAT.md 5.9);
6. **verify**: re-open the zip with the strict reader (every byte consumed, header totals exact),
   re-serialise each bin byte for byte, validate, and pixel-diff renders FROM THE ZIP against renders
   FROM THE SOURCE RIG (:class:`griftanim.preview.SourceRenderer`);
7. previews into ``<dir>/preview/``: GIF + contact sheet per anim (from the zip), rest pose with
   skeleton, parts sheet with pivots, atlas page(s), ``report.json``.
"""
from __future__ import annotations

import json
import math
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np

from .animzip import AnimBank
from .atlas import AtlasResult, Raster, atlas_preview, build_atlas, make_build, parts_sheet, rasterize_character
from .bake import Rig, anim_metadata, bake_anims
from .binformat import AnimFile, Build
from .character import Character, load_character
from .preview import SourceRenderer, common_scale, preview_names, rest_pose_image, write_anim_previews
from .render import RenderOptions, Renderer
from .tex import KTex
from .validate import Issue, has_errors, validate_bank

__all__ = ["CompileOptions", "CompileResult", "compile_character", "build_bank", "verify_bank",
           "PROFILE_NAMES", "profile_issues", "lua_table"]

#: anim names per profile, from docs/pipeline/INTEGRATION.md 5.5 (INFERRED from mod Lua; re-check
#: against the game's scripts).  "required" -> warning when missing, "recommended" -> info.
PROFILE_NAMES = {
    "combat": {"required": ["idle", "hit_mid", "hit_mid_pst_idle", "hit_mid_pst_stunned", "defend_pre",
                            "defend", "defend_pst", "stunned_pre", "stunned", "stunned_pst",
                            "step_forward", "step_back", "death", "taunt"],
               "recommended": ["surrender", "riposte", "attack1", "run_forward"]},
    "dialog": {"required": ["idle_neutral"],
               "recommended": ["idle_angry", "portrait_neutral", "portrait_angry", "idle_side"]},
    "boss_slide": {"required": ["pre", "idle"], "recommended": ["pre_fx", "idle_fx"]},
    "none": {"required": [], "recommended": []},
}


@dataclass
class CompileOptions:
    encoder: str = "auto"                  # auto | magick | numpy
    fmt: str = "dxt5"                      # dxt5 | bgra (bgra UNVERIFIED in game)
    previews: bool = True
    preview_dir: str | None = None         # default <char>/preview
    preview_max_h: int = 600
    preview_max_w: int = 800
    gif_max_bytes: int = 2_000_000
    verify: bool = True
    verify_frames: int | None = 16         # frames per anim to diff (None = all)
    verify_scale: float = 1.0
    force: bool = False                    # write even with validation errors
    element_order: str | None = None       # override character.json export.element_order
    build_name: str | None = None          # override character.json build_name (e.g. two test variants)
    qa: bool = True                        # run the style/motion checks (warnings only)


@dataclass
class CompileResult:
    char: Character
    bank: AnimBank
    atlas: AtlasResult
    rig: Rig
    zip_path: Path | None = None
    meta_paths: list[Path] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    verify: dict | None = None
    previews: dict = field(default_factory=dict)
    timings: dict = field(default_factory=dict)
    qa: dict | None = None

    @property
    def ok(self) -> bool:
        return not has_errors(self.issues) and (self.verify is None or self.verify.get("ok", False))


# --------------------------------------------------------------------------
def profile_issues(char: Character, names: Sequence[str]) -> list[Issue]:
    have = set(names)
    out = []
    for pname in char.profiles:
        prof = PROFILE_NAMES.get(pname, PROFILE_NAMES["none"])
        miss = [n for n in prof["required"] if n not in have]
        if miss:
            out.append(Issue("warning", f"profile {pname}",
                             f"missing anims the engine probably requests (INTEGRATION.md 5.3, INFERRED): "
                             f"{', '.join(miss)}  (add them, use 'aliases'/'segments', or remap in Lua)"))
        rec = [n for n in prof["recommended"] if n not in have]
        if rec:
            out.append(Issue("info", f"profile {pname}", f"optional anims not present: {', '.join(rec)}"))
    return out


def build_bank(char: Character, encoder: str = "auto", fmt: str = "dxt5"
               ) -> tuple[AnimBank, AtlasResult, Rig, dict[tuple[str, int], Raster]]:
    """Source -> in-memory :class:`AnimBank` (no files written)."""
    rasters = rasterize_character(char)
    a = char.atlas
    atlas = build_atlas(rasters, a["max_size"], a["pot"], a["spacing"], a["square"])
    build = make_build(char, atlas)
    rig = Rig(char)
    blank = {k for k, r in rasters.items() if r.blank}
    anims = bake_anims(char, rig, blank)
    keep_rgb = a["bleed"] > 0
    mips = int(char.export.get("mips", 1))
    textures = {name: KTex.from_image(page, fmt=fmt, encoder=encoder, zero_transparent_rgb=not keep_rgb,
                                      mips=mips)
                for name, page in zip(atlas.materials, atlas.pages)}
    bank = AnimBank(build=build, anims=anims, textures=textures, source=str(char.root))
    return bank, atlas, rig, rasters


def _bbox_inset(char: Character) -> float:
    v = char.export.get("bbox_inset", "pad")
    if v == "pad":
        return char.atlas["pad"] / char.texture_scale
    return float(v)


def lua_table(meta: dict) -> str:
    """Lua source returning the anim metadata table (events etc.)."""
    def s(x: str) -> str:
        return '"' + x.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'

    def val(v, ind):
        pad = "    " * ind
        if v is None:
            return "nil"
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return repr(v) if not isinstance(v, float) or not v.is_integer() else str(int(v))
        if isinstance(v, str):
            return s(v)
        if isinstance(v, list):
            return "{ " + ", ".join(val(x, ind + 1) for x in v) + " }"
        if isinstance(v, dict):
            if not v:
                return "{}"
            items = [f"{pad}    [{s(k)}] = {val(x, ind + 1)}," for k, x in v.items()]
            return "{\n" + "\n".join(items) + f"\n{pad}}}"
        raise TypeError(type(v))

    return ("-- Generated by griftanim from the character source; do not edit by hand.\n"
            "-- anim.bin has no event track (FORMAT.md 5.9): event frames are 0-based anim frames,\n"
            "-- shown at time frame / fps.  'loop' is the authoring intent; the game picks looping in Lua.\n"
            f"return {val(meta, 0)}\n")


def write_sidecars(char: Character, zip_path: Path) -> list[Path]:
    meta = anim_metadata(char)
    meta["bank"] = zip_path.name
    stem = zip_path.name[:-4] if zip_path.name.lower().endswith(".zip") else zip_path.name
    pj = zip_path.with_name(f"{stem}.anim_meta.json")
    pj.write_text(json.dumps(meta, indent=1) + "\n")
    pl = zip_path.with_name(f"{stem}_anim_meta.lua")
    pl.write_text(lua_table(meta))
    return [pj, pl]


# --------------------------------------------------------------------------
def _diff_stats(a, b) -> dict:
    x = np.asarray(a.convert("RGB"), np.float64)
    y = np.asarray(b.convert("RGB"), np.float64)
    if x.shape != y.shape:
        return {"shape_mismatch": [list(x.shape), list(y.shape)]}
    d = np.abs(x - y)
    mse = float((d ** 2).mean())
    return {"max": float(d.max()), "mean": float(d.mean()),
            "psnr": float("inf") if mse == 0 else 10 * math.log10(255 ** 2 / mse),
            "px_over_16": int((d.max(-1) > 16).sum()), "px": int(d.shape[0] * d.shape[1])}


def verify_bank(zip_path: Path, char: Character, rasters: dict[tuple[str, int], Raster], rig: Rig,
                fmt: str = "dxt5", frames_per_anim: int | None = 16, scale: float = 1.0) -> dict:
    """Re-open the zip and check it parses strictly, re-serialises byte for byte, validates, and
    renders like the source rig.  Thresholds: bgra (lossless) max diff <= 2 levels; dxt5 PSNR >= 32 dB
    per frame (DXT5 is lossy; see TEX.md 9 for the expected error)."""
    rep: dict = {"zip": str(zip_path), "checks": {}}
    with zipfile.ZipFile(zip_path) as z:
        entries = {i.filename: z.read(i) for i in z.infolist()}
    rep["entries"] = {k: len(v) for k, v in entries.items()}
    bank = AnimBank.load(zip_path, strict=True)            # strict: 0 leftover bytes, exact totals
    rep["checks"]["strict_parse"] = True
    rep["checks"]["build_bytes_roundtrip"] = Build.from_bytes(entries["build.bin"]).to_bytes() == entries["build.bin"]
    rep["checks"]["anim_bytes_roundtrip"] = AnimFile.from_bytes(entries["anim.bin"]).to_bytes() == entries["anim.bin"]
    rep["checks"]["tex_roundtrip"] = all(KTex.from_bytes(entries[m]).to_bytes() == entries[m]
                                         for m in bank.build.materials)
    issues = validate_bank(bank)
    rep["validation_errors"] = [str(i) for i in issues if i.level == "error"]
    rep["checks"]["no_validation_errors"] = not rep["validation_errors"]
    names = preview_names(char)
    rep["checks"]["all_anims_present"] = all(bank.anims.anim(n) is not None for n in char.export_names())
    rep["element_order"] = char.element_order
    zr = Renderer(bank, element_order=char.element_order)
    sr = SourceRenderer(char, rasters, rig)
    opts = RenderOptions(scale=scale, background=(128, 128, 128), ground=False, origin=False, label=False,
                         margin=8)
    worst = None
    per_anim = {}
    for n in names:
        layer = zr.get_layer(n)
        N = len(layer.frames)
        ks = list(range(N))
        if frames_per_anim and N > frames_per_anim:
            ks = sorted({int(round(i * (N - 1) / (frames_per_anim - 1))) for i in range(frames_per_anim)})
        view = zr.make_view([layer], opts)
        za = zr.render([n], opts, ks, view=view).frames
        sa = sr.render([n], opts, ks, view=view).frames
        stats = [_diff_stats(x, y) for x, y in zip(za, sa)]
        if any("shape_mismatch" in s for s in stats):
            per_anim[n] = {"error": "render size mismatch"}
            worst = {"anim": n, "psnr": 0.0, "max": 255.0}
            continue
        mn = min(stats, key=lambda s: s["psnr"])
        per_anim[n] = {"frames_compared": len(ks), "min_psnr": round(mn["psnr"], 2),
                       "max_abs": max(s["max"] for s in stats),
                       "mean_abs": round(float(np.mean([s["mean"] for s in stats])), 4),
                       "px_over_16": sum(s["px_over_16"] for s in stats)}
        if worst is None or mn["psnr"] < worst["psnr"]:
            worst = {"anim": n, "frame": ks[stats.index(mn)], "psnr": mn["psnr"], "max": mn["max"]}
    rep["pixel_diff"] = per_anim
    rep["pixel_diff_worst"] = worst
    if fmt == "bgra":
        ok_px = all(v.get("max_abs", 255) <= 2 for v in per_anim.values())
        rule = "max abs diff <= 2 (lossless texture)"
    else:
        ok_px = all(v.get("min_psnr", 0) >= 32 for v in per_anim.values())
        rule = "PSNR >= 32 dB on every compared frame (DXT5 is lossy)"
    rep["checks"]["render_zip_matches_source"] = ok_px
    rep["pixel_rule"] = rule
    rep["ok"] = all(rep["checks"].values())
    return rep


# --------------------------------------------------------------------------
def _clean_preview_dir(d: Path) -> None:
    if not d.is_dir():
        return
    for p in d.iterdir():
        if p.is_file() and p.suffix.lower() in (".gif", ".png", ".json", ".mp4"):
            p.unlink()


def compile_character(src, out_zip=None, opts: CompileOptions | None = None, log=print) -> CompileResult:
    opts = opts or CompileOptions()
    t0 = time.time()
    char = load_character(src)
    if opts.element_order:
        from .scene import check_element_order
        char.export["element_order"] = check_element_order(opts.element_order)
    if opts.build_name:
        char.build_name = opts.build_name
    timings = {"load": time.time() - t0}
    t = time.time()
    bank, atlas, rig, rasters = build_bank(char, opts.encoder, opts.fmt)
    timings["build"] = time.time() - t
    res = CompileResult(char, bank, atlas, rig, timings=timings)
    res.warnings = list(char.warnings) + list(rig.warnings) + [w for r in rasters.values() for w in r.warnings]
    from .scene import compute_bboxes
    compute_bboxes(bank.anims, bank.build, inset=_bbox_inset(char))
    res.issues = validate_bank(bank) + profile_issues(char, bank.anims.names)
    if opts.qa:
        t = time.time()
        from .qa import run_qa
        q_issues, res.qa = run_qa(char, rasters, rig)
        res.issues += q_issues
        timings["qa"] = time.time() - t
    if has_errors(res.issues) and not opts.force:
        return res
    if out_zip is not None:
        zp = Path(out_zip)
        bank.save_zip(zp)
        res.zip_path = zp
        res.meta_paths = write_sidecars(char, zp)
        if opts.verify:
            t = time.time()
            res.verify = verify_bank(zp, char, rasters, rig, opts.fmt, opts.verify_frames, opts.verify_scale)
            timings["verify"] = time.time() - t
    if opts.previews:
        t = time.time()
        pdir = Path(opts.preview_dir) if opts.preview_dir else char.root / "preview"
        pdir.mkdir(parents=True, exist_ok=True)
        _clean_preview_dir(pdir)
        shown = AnimBank.load(res.zip_path) if res.zip_path else bank
        zr = Renderer(shown, element_order=char.element_order)
        names = preview_names(char)
        scale = common_scale(zr, names, RenderOptions(max_size=max(opts.preview_max_w, opts.preview_max_h)),
                             opts.preview_max_w, opts.preview_max_h)
        res.previews["anims"] = write_anim_previews(zr, char, pdir, names, opts.preview_max_h,
                                                    opts.preview_max_w, opts.gif_max_bytes, scale=scale)
        sr = SourceRenderer(char, rasters, rig)
        whole = [a.name + "@all" for a in char.anims.values() if a.segments]
        if whole:                     # the full action of segmented anims, from the source rig
            res.previews["actions"] = write_anim_previews(sr, char, pdir, whole, opts.preview_max_h,
                                                          opts.preview_max_w, opts.gif_max_bytes, scale=scale)
        if any(a.spawns for a in char.anims.values()):       # body + FX-bank composites
            from .preview import write_fx_composites
            zdir = res.zip_path.parent if res.zip_path else Path("out")
            banks = {b for a in char.anims.values() for _, b, _, _ in a.spawns}
            res.previews["fx"] = write_fx_composites(char, sr, {b: zdir / f"{b}.zip" for b in banks}, pdir,
                                                     opts.preview_max_h, opts.preview_max_w, opts.gif_max_bytes)
        p = pdir / "rest_pose.png"
        rest_pose_image(sr, opts.preview_max_w, opts.preview_max_h).save(p)
        res.previews["rest_pose"] = str(p)
        p = pdir / "parts.png"
        parts_sheet(char, rasters, 900, opts.preview_max_h).save(p)
        res.previews["parts"] = str(p)
        for i in range(len(atlas.pages)):
            p = pdir / f"atlas{i}.png"
            atlas_preview(atlas, i, opts.preview_max_h).save(p)
            res.previews[f"atlas{i}"] = str(p)
        timings["previews"] = time.time() - t
        report = {
            "character": char.id, "build_name": char.build_name, "zip": str(res.zip_path) if res.zip_path else None,
            "zip_bytes": res.zip_path.stat().st_size if res.zip_path else None,
            "texture_format": opts.fmt, "atlas_pages": [list(p.shape[1::-1]) for p in atlas.pages],
            "unique_images": atlas.unique_images, "parts": len(char.parts),
            "symbol_frames": sum(len(p.frames) for p in char.parts.values()),
            "bones": len(char.bones), "slots": len(char.slots),
            "element_order": char.element_order, "profiles": char.profiles,
            "anims": {a.name: {"frames": a.frames, "fps": a.fps, "loop": a.loop, "aliases": a.aliases,
                               "events": a.events,
                               "segments": {g.name: [g.start, g.end] for g in a.segments} or None}
                      for a in char.anims.values()},
            "exported_anims": char.export_names(),
            "warnings": res.warnings, "issues": [str(i) for i in res.issues if i.level != "info"],
            "verify": res.verify, "qa": res.qa, "previews": res.previews,
            "timings_s": {k: round(v, 2) for k, v in timings.items()},
        }
        (pdir / "report.json").write_text(json.dumps(report, indent=1, default=str) + "\n")
    res.timings = timings
    return res
