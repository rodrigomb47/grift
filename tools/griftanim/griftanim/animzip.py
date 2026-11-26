"""Mod-ready animation zips: ``anim.bin`` + ``build.bin`` + ``atlas*.tex``.

A Griftlands anim zip is a plain zip with the entries at its root (FORMAT.md
section 2).  Either bin may be absent (anim-only or build-only banks).
Textures are the files named in ``build.materials`` (normally ``atlas0.tex``;
more atlases are allowed by the format but untested in game).

:class:`AnimBank` loads from a zip or a directory and writes either.  Loading
then saving keeps every file byte-identical (bins via the lossless model,
textures as raw bytes); new or changed content is serialised by the format
modules.  Zip entries are written deflated with a fixed timestamp so output is
reproducible.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from .binformat import AnimFile, Build
from .scene import Scene, compute_bboxes, frame_bounds, frame_fingerprint
from .tex import KTex

__all__ = ["AnimBank", "BUILD_FILE", "ANIM_FILE", "load_bank", "unpack_bank", "pack_dir",
           "MANIFEST_FILE", "refresh_edited_frames", "BBOX_MODES", "reorder_elements"]

MANIFEST_FILE = "manifest.json"

BUILD_FILE = "build.bin"
ANIM_FILE = "anim.bin"
ZIP_DATE = (2020, 1, 1, 0, 0, 0)


@dataclass
class AnimBank:
    """In-memory anim bank.

    ``textures`` maps a material file name (``atlas0.tex``) to a :class:`KTex`.
    ``extra_files`` keeps any other zip entries verbatim (none in known banks).
    """
    build: Build | None = None
    anims: AnimFile | None = None
    textures: dict[str, KTex] = field(default_factory=dict)
    extra_files: dict[str, bytes] = field(default_factory=dict)
    source: str = ""
    #: raw bytes as loaded, used to report whether a re-save is byte-identical
    raw: dict[str, bytes] = field(default_factory=dict, repr=False)
    #: notes from :func:`pack_dir` (frames whose bbox/tz were recomputed, and why)
    notes: list[str] = field(default_factory=list)

    # ---- loading
    @classmethod
    def load(cls, path, strict: bool = True) -> "AnimBank":
        p = Path(path)
        if p.is_dir():
            files = {f.name: f.read_bytes() for f in p.iterdir() if f.is_file()}
        else:
            with zipfile.ZipFile(p) as z:
                files = {}
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    files[info.filename] = z.read(info)
        return cls.from_files(files, source=str(p), strict=strict)

    @classmethod
    def from_files(cls, files: dict[str, bytes], source: str = "", strict: bool = True) -> "AnimBank":
        bank = cls(source=source, raw=dict(files))
        if BUILD_FILE in files:
            bank.build = Build.from_bytes(files[BUILD_FILE], strict=strict)
        if ANIM_FILE in files:
            bank.anims = AnimFile.from_bytes(files[ANIM_FILE], strict=strict)
        wanted = list(bank.build.materials) if bank.build else []
        for name, data in files.items():
            if name in (BUILD_FILE, ANIM_FILE):
                continue
            if name in wanted or name.lower().endswith(".tex"):
                bank.textures[name] = KTex.from_bytes(data)
            else:
                bank.extra_files[name] = data
        return bank

    # ---- queries
    def texture(self, material: int | str = 0) -> KTex:
        name = self.build.materials[material] if isinstance(material, int) else material
        if name not in self.textures:
            raise KeyError(f"texture {name!r} not in bank (have {sorted(self.textures)})")
        return self.textures[name]

    def atlas_image(self, material: int | str = 0) -> Image.Image:
        return self.texture(material).to_image()

    @property
    def anim_names(self) -> list[str]:
        return self.anims.names if self.anims else []

    # ---- writing
    def files(self, fill_bboxes: bool = True, bbox_inset: float = 0.0) -> dict[str, bytes]:
        """Serialise to ``{entry name: bytes}`` (anim.bin, build.bin, textures, extras).

        Frames whose ``bbox`` is ``None`` get the union of their quads
        (``fill_bboxes``); existing boxes are kept untouched."""
        out: dict[str, bytes] = {}
        if self.anims is not None:
            if fill_bboxes:
                compute_bboxes(self.anims, self.build, inset=bbox_inset)
            out[ANIM_FILE] = self.anims.to_bytes()
        if self.build is not None:
            out[BUILD_FILE] = self.build.to_bytes()
        for name, tex in self.textures.items():
            out[name] = tex.to_bytes()
        out.update(self.extra_files)
        return out

    def to_zip_bytes(self, **kw) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for name, data in self.files(**kw).items():
                info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, data)
        return buf.getvalue()

    def save_zip(self, path, **kw) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self.to_zip_bytes(**kw))
        return p

    def save_dir(self, path, **kw) -> Path:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        for name, data in self.files(**kw).items():
            (p / name).write_bytes(data)
        return p

    def unchanged_files(self) -> dict[str, bool]:
        """For each loaded file: would re-saving reproduce it byte for byte?"""
        new = self.files(fill_bboxes=False)
        return {k: new.get(k) == v for k, v in self.raw.items()}


def load_bank(path, strict: bool = True) -> AnimBank:
    return AnimBank.load(path, strict=strict)


# --------------------------------------------------------------------------
# unpacked (editable) directory form
# --------------------------------------------------------------------------
def _pixels_sha256(rgba: np.ndarray) -> str:
    h = hashlib.sha256()
    h.update(np.asarray(rgba.shape, np.int64).tobytes())
    h.update(np.ascontiguousarray(rgba).tobytes())
    return h.hexdigest()


def _png_name(material: str) -> str:
    return (material[:-4] if material.lower().endswith(".tex") else material) + ".png"


def unpack_bank(bank: AnimBank, out_dir, crops: bool = False, keep_tex: bool = True) -> dict:
    """Write an editable, lossless directory form of ``bank``::

        manifest.json   source, texture headers, pixel hashes
        build.json      Build.to_dict()   (lossless, incl. string table order)
        anim.json       AnimFile.to_dict()
        atlas0.png      decoded atlas (straight RGBA)
        atlas0.tex      original texture bytes (reused by pack while the PNG is unchanged)
        symbols/<symbol>/<frame_num>.png   (with crops=True) each build frame's atlas region

    Returns the manifest dict."""
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    man: dict = {"tool": "griftanim", "source": bank.source, "textures": {}}
    if bank.build is not None:
        (d / "build.json").write_text(json.dumps(bank.build.to_dict(), indent=1))
        man["build"] = "build.json"
    if bank.anims is not None:
        (d / "anim.json").write_text(json.dumps(bank.anims.to_dict(), indent=1))
        man["anim"] = "anim.json"
        # per-frame content hashes: pack_dir recomputes bbox and tz only for frames edited since
        man["anim_frame_fingerprints"] = [[a.name, [frame_fingerprint(f) for f in a.frames]]
                                          for a in bank.anims.anims]
    for name, tex in bank.textures.items():
        entry = {"info": tex.info()}
        try:
            rgba = tex.decode()
            Image.fromarray(np.array(rgba), "RGBA").save(d / _png_name(name))
            entry["png"] = _png_name(name)
            entry["png_pixels_sha256"] = _pixels_sha256(rgba)
        except Exception as exc:  # undecodable format: keep the raw file only
            entry["decode_error"] = str(exc)
        if keep_tex:
            (d / name).write_bytes(tex.to_bytes())
            entry["tex"] = name
        man["textures"][name] = entry
    for name, data in bank.extra_files.items():
        (d / name).write_bytes(data)
    if crops and bank.build is not None:
        images: dict[str, Image.Image] = {}
        for s in bank.build.symbols:
            for f in s.frames:
                if f.is_blank or f.image_index >= len(bank.build.materials):
                    continue
                mat = bank.build.materials[f.image_index]
                if mat not in bank.textures:
                    continue
                if mat not in images:
                    images[mat] = bank.textures[mat].to_image()
                img = images[mat]
                W, H = img.size
                box = tuple(int(round(v)) for v in (f.u0 * W, f.v0 * H, f.u1 * W, f.v1 * H))
                if box[2] <= box[0] or box[3] <= box[1]:
                    continue
                sd = d / "symbols" / s.name.replace("/", "_")
                sd.mkdir(parents=True, exist_ok=True)
                img.crop(box).save(sd / f"{f.frame_num:03d}.png")
    (d / MANIFEST_FILE).write_text(json.dumps(man, indent=1))
    return man


BBOX_MODES = ("changed", "all", "keep")


def refresh_edited_frames(bank: AnimBank, fingerprints: list | None, mode: str = "changed",
                          inset: float = 0.0) -> list[str]:
    """Make stored frame bboxes and element ``tz`` consistent with the element lists.

    * ``mode="changed"`` (default): a frame whose content fingerprint differs from the one recorded
      at unpack time (or every frame, when there is no record and its stored bbox is stale, see
      :func:`griftanim.validate._bbox_is_stale`) gets ``tz = index`` on every element and a fresh
      bbox (union of its quads, shrunk by ``inset``).  Untouched frames keep their bytes, so an
      unedited unpack/pack round trip stays byte-identical.
    * ``mode="all"``: every frame is refreshed (tz = index, bbox recomputed).
    * ``mode="keep"``: nothing is changed (the old behaviour; the validator still warns).

    Returns human-readable notes."""
    if mode not in BBOX_MODES:
        raise ValueError(f"bbox mode must be one of {BBOX_MODES}")
    if bank.anims is None or mode == "keep":
        return []
    from .validate import _bbox_is_stale, _ranges
    known = {}
    if fingerprints:
        for name, fps in fingerprints:
            known.setdefault(name, fps)
    scene = Scene(bank.anims, bank.build) if bank.build is not None else None
    notes = []
    for a in bank.anims.anims:
        fps = known.get(a.name)
        redo = []
        for k, fr in enumerate(a.frames):
            if mode == "all":
                hit = True
            elif fps is not None:
                hit = k >= len(fps) or fps[k] != frame_fingerprint(fr)
            else:
                hit = fr.bbox is not None and scene is not None and _bbox_is_stale(scene, a, k, fr.bbox)
            if hit:
                redo.append(k)
                for e in fr.elements:
                    e.tz = None
                fr.bbox = frame_bounds(scene, a, k, inset) if scene is not None else None
        if redo and mode != "all":
            why = "edited since unpack" if fps is not None else "stored bbox did not match the content"
            notes.append(f"anim {a.name!r}: frame(s) {_ranges(redo)} {why}: bbox recomputed, tz = index")
    if mode == "all":
        notes.append("every frame: bbox recomputed, tz = index (--bbox all)")
    return notes


def pack_dir(src_dir, encoder: str = "auto", fmt: str = "dxt5", bbox_mode: str = "changed",
             bbox_inset: float = 0.0) -> AnimBank:
    """Build an :class:`AnimBank` from an unpacked directory (see :func:`unpack_bank`).

    Textures: a material's PNG is re-encoded unless the original ``.tex`` is
    present and the PNG pixels still match the manifest hash, in which case the
    original bytes are reused (lossless round trip).  Without a PNG the ``.tex``
    is used as is.

    Frame bboxes and ``tz``: see :func:`refresh_edited_frames` (``bbox_mode``).  Frames without
    a ``bbox`` get one computed on save.  What was refreshed is listed in ``bank.notes``."""
    d = Path(src_dir)
    man = json.loads((d / MANIFEST_FILE).read_text()) if (d / MANIFEST_FILE).exists() else {}
    bank = AnimBank(source=str(d))
    if (d / "build.json").exists():
        bank.build = Build.from_dict(json.loads((d / "build.json").read_text()))
    if (d / "anim.json").exists():
        bank.anims = AnimFile.from_dict(json.loads((d / "anim.json").read_text()))
        bank.notes = refresh_edited_frames(bank, man.get("anim_frame_fingerprints"), bbox_mode, bbox_inset)
    materials = bank.build.materials if bank.build else []
    for m in materials:
        png, texf = d / _png_name(m), d / m
        known = man.get("textures", {}).get(m, {})
        if png.exists():
            rgba = np.asarray(Image.open(png).convert("RGBA"))
            if texf.exists() and known.get("png_pixels_sha256") == _pixels_sha256(rgba):
                bank.textures[m] = KTex.from_bytes(texf.read_bytes())
            else:
                bank.textures[m] = KTex.from_image(rgba, fmt=fmt, encoder=encoder)
        elif texf.exists():
            bank.textures[m] = KTex.from_bytes(texf.read_bytes())
        else:
            raise FileNotFoundError(f"material {m}: neither {png.name} nor {texf.name} in {d}")
    return bank


def reorder_elements(bank: AnimBank) -> int:
    """Reverse the element list of every frame and reset ``tz`` to the new index: turns a
    front-first bank into a back-first one and vice versa (``griftanim reorder``).  Bboxes do not
    change.  Returns the number of frames touched."""
    n = 0
    if bank.anims is None:
        return 0
    for a in bank.anims.anims:
        for fr in a.frames:
            fr.elements.reverse()
            for e in fr.elements:
                e.tz = None
            n += 1
    return n
