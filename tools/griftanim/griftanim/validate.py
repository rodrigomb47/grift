"""Consistency checks for builds, anim sets and whole banks.

Levels: ``error`` (the game will very likely misbehave or our writer refuses),
``warning`` (legal but unusual / untested in game), ``info`` (worth knowing).
Rules come from docs/pipeline/FORMAT.md (writer checklist, section 11) and
TEX.md (sizes, formats).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .binformat import ANIM_VERSION, BUILD_VERSION, AnimFile, Build
from .hashing import SAFE_NAME_RE, is_unknown_name, klei_hash, name_hash

__all__ = ["Issue", "validate_build", "validate_anims", "validate_bank", "has_errors"]


@dataclass
class Issue:
    level: str          # "error" | "warning" | "info"
    where: str
    message: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.where}: {self.message}"


def has_errors(issues) -> bool:
    return any(i.level == "error" for i in issues)


def _check_name(name: str, where: str, what: str, out: list[Issue]) -> None:
    if is_unknown_name(name):
        out.append(Issue("warning", where, f"{what} hash {name} has no string in the table"))
    elif not SAFE_NAME_RE.match(name):
        out.append(Issue("warning", where, f"{what} {name!r} has characters outside [A-Za-z0-9_ .-] "
                                           "(non-ASCII hashing is unverified)"))


def _check_collisions(names, where: str, out: list[Issue]) -> None:
    seen: dict[int, str] = {}
    for n in names:
        if is_unknown_name(n):
            continue
        h = klei_hash(n)
        prev = seen.setdefault(h, n)
        if prev.lower() != n.lower():
            out.append(Issue("error", where, f"hash collision: {prev!r} and {n!r} -> 0x{h:08X}"))


def validate_build(build: Build) -> list[Issue]:
    out: list[Issue] = []
    W = "build.bin"
    if build.version != BUILD_VERSION:
        out.append(Issue("error", W, f"version {build.version}, expected {BUILD_VERSION}"))
    if not build.materials:
        out.append(Issue("warning", W, "no materials (every frame must then be blank)"))
    if build.sdf_materials:
        out.append(Issue("warning", W, f"sdf_materials {build.sdf_materials}: meaning unknown, samples have none"))
    hashes = [s.hash for s in build.symbols]
    if len(set(hashes)) != len(hashes):
        out.append(Issue("error", W, "duplicate symbol names"))
    if hashes != sorted(hashes):
        out.append(Issue("info", W, "symbols not sorted by hash in memory (the writer sorts them)"))
    _check_collisions(list(build.names_in_use()), W, out)
    for s in build.symbols:
        w = f"build symbol {s.name!r}"
        _check_name(s.name, w, "symbol", out)
        if s.colour_channel:
            _check_name(s.colour_channel, w, "colour channel", out)
        if s.looping:
            out.append(Issue("info", w, f"looping flag {s.looping} (always 0 in samples)"))
        if not s.frames:
            out.append(Issue("warning", w, "symbol has no frames"))
        expect = 0
        for f in s.frames:
            fw = f"{w} frame_num {f.frame_num}"
            if f.duration < 1:
                out.append(Issue("error", fw, f"duration {f.duration} < 1"))
            if f.frame_num != expect:
                out.append(Issue("warning", fw, f"timeline not contiguous (expected frame_num {expect})"))
            expect = f.frame_num + max(f.duration, 1)
            vals = (f.x, f.y, f.w, f.h, f.u0, f.v0, f.u1, f.v1)
            if not all(math.isfinite(v) for v in vals):
                out.append(Issue("error", fw, "non-finite value"))
                continue
            if f.is_blank:
                if any(vals):
                    out.append(Issue("info", fw, "blank frame with non-zero geometry (Klei writes zeros)"))
                continue
            if f.image_index >= len(build.materials):
                out.append(Issue("error", fw, f"image_index {f.image_index} but only "
                                              f"{len(build.materials)} material(s)"))
            if f.w <= 0 or f.h <= 0:
                out.append(Issue("warning", fw, f"non-positive size {f.w}x{f.h}"))
            if not (0 <= f.u0 <= f.u1 <= 1 and 0 <= f.v0 <= f.v1 <= 1):
                out.append(Issue("warning", fw, f"UV rect {f.uv} outside 0..1 or inverted"))
    return out


def validate_anims(anims: AnimFile, build: Build | None = None) -> list[Issue]:
    out: list[Issue] = []
    W = "anim.bin"
    if anims.version != ANIM_VERSION:
        out.append(Issue("error", W, f"version {anims.version}, expected {ANIM_VERSION}"))
    names = [a.name for a in anims.anims]
    if len(set(names)) != len(names):
        out.append(Issue("error", W, "duplicate anim names"))
    elif len({n.lower() for n in names}) != len(names):
        out.append(Issue("warning", W, "anim names differ only by case"))
    _check_collisions(list(anims.names_in_use()), W, out)
    symbols = build.symbol_map() if build else {}
    anim_hashes = {klei_hash(a.name) for a in anims.anims}
    nested_used: set[str] = set()
    for a in anims.anims:
        w = f"anim {a.name!r}"
        _check_name(a.name, w, "anim name", out)
        if not a.frames:
            out.append(Issue("warning", w, "anim has no frames"))
        if not (a.frame_rate > 0 and math.isfinite(a.frame_rate)):
            out.append(Issue("error", w, f"frame_rate {a.frame_rate}"))
        elif a.frame_rate != 30.0:
            out.append(Issue("info", w, f"frame_rate {a.frame_rate} (all Klei samples use 30)"))
        if a.looping:
            out.append(Issue("info", w, f"looping flag {a.looping} (0 in all samples; effect unknown)"))
        missing_bbox = 0
        for k, fr in enumerate(a.frames):
            if fr.bbox is None:
                missing_bbox += 1
            for i, e in enumerate(fr.elements):
                ew = f"{w} frame {k} element {i}"
                vals = tuple(e.matrix) + tuple(e.mult) + tuple(e.add)
                if not all(math.isfinite(v) for v in vals):
                    out.append(Issue("error", ew, "non-finite matrix/colour value"))
                if e.tz is not None and e.tz != i:
                    out.append(Issue("info", ew, f"tz {e.tz} != index {i}"))
                if not e.layer:
                    out.append(Issue("warning", ew, "empty layer name"))
                h = name_hash(e.symbol)
                if build is None:
                    continue
                sym = symbols.get(h)
                if sym is not None:
                    if sym.frame_at(e.symbol_frame) is None:
                        out.append(Issue("error", ew, f"symbol {e.symbol!r} has no frame covering "
                                                      f"{e.symbol_frame} (timeline {sym.timeline_length})"))
                elif h in anim_hashes:
                    nested_used.add(e.symbol)
                else:
                    out.append(Issue("error", ew, f"symbol {e.symbol!r} is neither a build symbol nor an anim"))
        if missing_bbox:
            out.append(Issue("info", w, f"{missing_bbox} frame(s) without bbox (computed on save)"))
    for n in sorted(nested_used):
        out.append(Issue("info", W, f"anim {n!r} is used as a nested symbol (supported, but our writer avoids nesting)"))
    return out


def validate_bank(bank) -> list[Issue]:
    """Validate an :class:`griftanim.animzip.AnimBank` (bins + textures)."""
    out: list[Issue] = []
    if bank.build is None and bank.anims is None:
        out.append(Issue("error", "bank", "neither build.bin nor anim.bin present"))
        return out
    if bank.build is not None:
        out += validate_build(bank.build)
    if bank.anims is not None:
        out += validate_anims(bank.anims, bank.build)
    if bank.build is not None:
        for m in bank.build.materials:
            if m not in bank.textures:
                out.append(Issue("error", m, "material listed in build.bin but missing from the bank"))
    for name, tex in bank.textures.items():
        if bank.build is not None and name not in bank.build.materials:
            out.append(Issue("info", name, "texture not referenced by build.bin"))
        if tex.pixel_format != "DXT5":
            out.append(Issue("warning", name, f"pixel format {tex.pixel_format}: only DXT5 is known to work in game"))
        if tex.ktex is None:
            out.append(Issue("warning", name, "bare DDS without KTEX wrapper"))
        elif tex.header_size_mismatch:
            out.append(Issue("warning", name, f"KTEX header says {tex.ktex[1]}x{tex.ktex[2]} but DDS is "
                                              f"{tex.width}x{tex.height} (tolerated by the hesh mod)"))
        if tex.width % 4 or tex.height % 4:
            out.append(Issue("warning", name, f"size {tex.width}x{tex.height} not a multiple of 4"))
        if max(tex.width, tex.height) > 4096:
            out.append(Issue("warning", name, f"size {tex.width}x{tex.height} above 4096 (untested)"))
        if tex.dds.mipmap_count > 1:
            out.append(Issue("info", name, f"{tex.dds.mipmap_count} mip levels (samples have 1)"))
    for name in bank.extra_files:
        out.append(Issue("info", name, "extra file in bank (ignored by the format)"))
    return out
