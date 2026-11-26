"""Read/write Griftlands ``build.bin`` (BILD v10) and ``anim.bin`` (ANIM v7).

Implements docs/pipeline/FORMAT.md.  Design goals:

* **Byte-exact round trip.**  ``Build.from_bytes(b).to_bytes() == b`` and the
  same for ``AnimFile`` on every real file we have (tested on both samples).
  Everything the bytes contain is kept: f32 values (Python floats hold every
  f32 exactly), integer flags, ``tz``, the frame bounding boxes, and the
  trailing hash->string table, including its arbitrary order.
* **Name-based model.**  Symbols, layers and colour channels are plain strings
  in the model; hashing (:func:`griftanim.hashing.klei_hash`) and the string
  table are handled on write.  A hash with no table entry becomes the
  placeholder ``"#XXXXXXXX"`` so it still round-trips.
* **Colours in RGBA order.**  The file stores the multiply and add colour
  vectors as A,B,G,R (CONFIRMED, FORMAT.md 5.3); the model uses R,G,B,A and
  converts on read/write.

Format knowledge credit: RageLeague/GriftlandsAnimConversion (MIT) and
instant-noodles/gltools (MIT) were read to learn the layout; this is an
independent implementation.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Sequence

from .hashing import is_unknown_name, klei_hash, name_hash, unknown_name

__all__ = [
    "BLANK_IMAGE", "BUILD_MAGIC", "BUILD_VERSION", "ANIM_MAGIC", "ANIM_VERSION",
    "FormatError", "BuildFrame", "BuildSymbol", "Build", "Element", "AnimFrame",
    "Anim", "AnimFile", "IDENTITY_MATRIX", "IDENTITY_MULT", "IDENTITY_ADD",
]

BLANK_IMAGE = 0xFFFFFFFF
BUILD_MAGIC = b"BILD"
BUILD_VERSION = 10
ANIM_MAGIC = b"ANIM"
ANIM_VERSION = 7

IDENTITY_MATRIX = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
IDENTITY_MULT = (1.0, 1.0, 1.0, 1.0)
IDENTITY_ADD = (0.0, 0.0, 0.0, 0.0)

_U32 = struct.Struct("<I")
_F32 = struct.Struct("<f")
_SYMBOL_HDR = struct.Struct("<4I")          # hash, channel hash, looping, num_frames
_BUILD_FRAME = struct.Struct("<3I8f")       # 44 bytes
_ANIM_HDR = struct.Struct("<4I")            # version, total elements, total frames, num anims
_ANIM_FRAME_HDR = struct.Struct("<4fI")     # bbox x, y, w, h, num_elements
_ELEMENT = struct.Struct("<3I15f")          # 72 bytes


class FormatError(ValueError):
    """Raised for malformed or unsupported files."""


# --------------------------------------------------------------------------
# low-level stream helpers
# --------------------------------------------------------------------------
class _Reader:
    __slots__ = ("data", "pos")

    def __init__(self, data: bytes):
        self.data = memoryview(data)
        self.pos = 0

    def need(self, n: int) -> None:
        if self.pos + n > len(self.data):
            raise FormatError(f"unexpected end of file: need {n} bytes at offset {self.pos}, "
                              f"file has {len(self.data)}")

    def raw(self, n: int) -> bytes:
        self.need(n)
        b = bytes(self.data[self.pos:self.pos + n])
        self.pos += n
        return b

    def u32(self) -> int:
        self.need(4)
        v = _U32.unpack_from(self.data, self.pos)[0]
        self.pos += 4
        return v

    def f32(self) -> float:
        self.need(4)
        v = _F32.unpack_from(self.data, self.pos)[0]
        self.pos += 4
        return v

    def unpack(self, st: struct.Struct) -> tuple:
        self.need(st.size)
        v = st.unpack_from(self.data, self.pos)
        self.pos += st.size
        return v

    def lstr(self) -> str:
        n = self.u32()
        b = self.raw(n)
        try:
            return b.decode("utf-8")
        except UnicodeDecodeError as exc:  # keep the bytes recoverable
            raise FormatError(f"string at offset {self.pos - n} is not UTF-8: {b!r}") from exc

    @property
    def remaining(self) -> int:
        return len(self.data) - self.pos


def _lstr(s: str) -> bytes:
    b = s.encode("utf-8")
    return _U32.pack(len(b)) + b


def _same_f32(a: Sequence[float], b: Sequence[float]) -> bool:
    """Bit-level equality of float sequences once stored as f32 (-0.0 != 0.0)."""
    return len(a) == len(b) and all(_F32.pack(x) == _F32.pack(y) for x, y in zip(a, b))


def _read_string_table(r: _Reader) -> list[tuple[int, str]]:
    n = r.u32()
    out = []
    for _ in range(n):
        h = r.u32()
        out.append((h, r.lstr()))
    return out


def _resolver(table: Sequence[tuple[int, str]]):
    """hash -> model name.  Uses the table when its string really hashes to the
    stored value, otherwise the ``#XXXXXXXX`` placeholder."""
    good = {}
    for h, s in table:
        if klei_hash(s) == h and h not in good:
            good[h] = s

    def resolve(h: int) -> str:
        if h in good:
            return good[h]
        return "" if h == 0 else unknown_name(h)

    return resolve


def _build_string_table(names_in_use: Iterable[str],
                        preserved: Sequence[tuple[int, str]] | None) -> list[tuple[int, str]]:
    """Return the (hash, string) table to write.

    * If a table was preserved from reading and it lists exactly the hashes in
      use, it is written verbatim (this keeps the arbitrary Klei order, so files
      round-trip byte for byte).
    * Otherwise a fresh table is built: preserved entries that are still used
      keep their relative order, new names follow in first-use order.

    Raises FormatError on a hash collision between two different names.
    """
    spelled: dict[int, str] = {}
    first_use: dict[int, None] = {}          # ordered set of hashes in use
    for n in names_in_use:
        h = name_hash(n)
        first_use.setdefault(h, None)
        if is_unknown_name(n):
            continue
        prev = spelled.get(h)
        if prev is None:
            spelled[h] = n
        elif prev.lower() != n.lower():
            raise FormatError(f"hash collision: {prev!r} and {n!r} both hash to 0x{h:08X}")
    used_hashes = list(first_use)
    used = set(used_hashes)
    if preserved is not None:
        p_hashes = [h for h, _ in preserved]
        if len(set(p_hashes)) == len(p_hashes) and set(p_hashes) == used:
            return [(h, s) for h, s in preserved]
    out: list[tuple[int, str]] = []
    seen: set[int] = set()
    for h, s in preserved or ():
        if h in used and h not in seen:
            out.append((h, spelled.get(h, s)))
            seen.add(h)
    for h in used_hashes:
        if h not in seen and h in spelled:
            out.append((h, spelled[h]))
            seen.add(h)
    return out


# --------------------------------------------------------------------------
# build.bin
# --------------------------------------------------------------------------
@dataclass
class BuildFrame:
    """One image of a symbol timeline: an axis-aligned rectangle.

    ``x, y`` is the rectangle CENTRE in symbol space (y-down), ``w, h`` its
    display size in build units; ``u0, v0, u1, v1`` the normalised texture rect
    (v = 0 is the top row).  The entry covers anim frames
    ``[frame_num, frame_num + duration)`` of the symbol's timeline.
    ``image_index`` indexes ``Build.materials``; ``BLANK_IMAGE`` = invisible.
    """
    frame_num: int = 0
    duration: int = 1
    image_index: int = 0
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    u0: float = 0.0
    v0: float = 0.0
    u1: float = 0.0
    v1: float = 0.0

    @classmethod
    def blank(cls, frame_num: int = 0, duration: int = 1) -> "BuildFrame":
        return cls(frame_num, duration, BLANK_IMAGE)

    @property
    def is_blank(self) -> bool:
        return self.image_index == BLANK_IMAGE

    @property
    def rect(self) -> tuple[float, float, float, float]:
        """(left, top, right, bottom) in symbol space."""
        return (self.x - self.w / 2, self.y - self.h / 2, self.x + self.w / 2, self.y + self.h / 2)

    @property
    def uv(self) -> tuple[float, float, float, float]:
        return (self.u0, self.v0, self.u1, self.v1)

    def covers(self, n: int) -> bool:
        return self.frame_num <= n < self.frame_num + self.duration

    def to_dict(self) -> dict:
        return {"frame_num": self.frame_num, "duration": self.duration,
                "image_index": -1 if self.is_blank else self.image_index,
                "x": self.x, "y": self.y, "w": self.w, "h": self.h,
                "uv": [self.u0, self.v0, self.u1, self.v1]}

    @classmethod
    def from_dict(cls, d: dict) -> "BuildFrame":
        idx = d.get("image_index", 0)
        u0, v0, u1, v1 = d.get("uv", (0.0, 0.0, 0.0, 0.0))
        return cls(int(d.get("frame_num", 0)), int(d.get("duration", 1)),
                   BLANK_IMAGE if idx is None or idx < 0 else int(idx),
                   float(d.get("x", 0.0)), float(d.get("y", 0.0)),
                   float(d.get("w", 0.0)), float(d.get("h", 0.0)),
                   float(u0), float(v0), float(u1), float(v1))


@dataclass
class BuildSymbol:
    """A named part (``head``, ``arm_upper`` ...) with a timeline of images."""
    name: str
    frames: list[BuildFrame] = field(default_factory=list)
    colour_channel: str = ""
    looping: int = 0

    @property
    def hash(self) -> int:
        return name_hash(self.name)

    @property
    def timeline_length(self) -> int:
        return max((f.frame_num + f.duration for f in self.frames), default=0)

    def frame_at(self, n: int) -> BuildFrame | None:
        """The entry whose span contains anim-frame number ``n`` (FORMAT.md 4.2)."""
        for f in self.frames:
            if f.covers(n):
                return f
        return None

    def to_dict(self) -> dict:
        return {"name": self.name, "colour_channel": self.colour_channel,
                "looping": self.looping, "frames": [f.to_dict() for f in self.frames]}

    @classmethod
    def from_dict(cls, d: dict) -> "BuildSymbol":
        return cls(d["name"], [BuildFrame.from_dict(f) for f in d.get("frames", [])],
                   d.get("colour_channel", "") or "", int(d.get("looping", 0)))


@dataclass
class Build:
    """Contents of ``build.bin``."""
    name: str
    symbols: list[BuildSymbol] = field(default_factory=list)
    materials: list[str] = field(default_factory=lambda: ["atlas0.tex"])
    sdf_materials: list[str] = field(default_factory=list)
    version: int = BUILD_VERSION
    #: (hash, string) table as read from a file; reused verbatim on write when
    #: it still matches the names in use.  ``None`` for new builds.
    string_table: list[tuple[int, str]] | None = None

    # ---- queries
    def symbol(self, name_or_hash: str | int) -> BuildSymbol | None:
        h = name_or_hash if isinstance(name_or_hash, int) else name_hash(name_or_hash)
        for s in self.symbols:
            if s.hash == h:
                return s
        return None

    def symbol_map(self) -> dict[int, BuildSymbol]:
        return {s.hash: s for s in self.symbols}

    @property
    def total_frames(self) -> int:
        return sum(len(s.frames) for s in self.symbols)

    def names_in_use(self, symbols: Sequence[BuildSymbol] | None = None) -> Iterator[str]:
        for s in (self.symbols if symbols is None else symbols):
            yield s.name
            yield s.colour_channel

    # ---- binary
    @classmethod
    def from_bytes(cls, data: bytes, strict: bool = True) -> "Build":
        r = _Reader(data)
        magic = r.raw(4)
        if magic != BUILD_MAGIC:
            raise FormatError(f"not a build.bin (magic {magic!r})")
        version = r.u32()
        if version != BUILD_VERSION and strict:
            raise FormatError(f"unsupported build version {version} (expected {BUILD_VERSION})")
        num_symbols = r.u32()
        total_frames = r.u32()
        name = r.lstr()
        materials = [r.lstr() for _ in range(r.u32())]
        sdf_materials = [r.lstr() for _ in range(r.u32())]
        raw_symbols = []
        for _ in range(num_symbols):
            sh, ch, looping, nf = r.unpack(_SYMBOL_HDR)
            frames = []
            for _ in range(nf):
                fn, dur, img, x, y, w, h, u0, v0, u1, v1 = r.unpack(_BUILD_FRAME)
                frames.append(BuildFrame(fn, dur, img, x, y, w, h, u0, v0, u1, v1))
            raw_symbols.append((sh, ch, looping, frames))
        table = _read_string_table(r)
        if r.remaining and strict:
            raise FormatError(f"{r.remaining} unexpected trailing bytes in build.bin")
        counted = sum(len(f) for *_, f in raw_symbols)
        if counted != total_frames and strict:
            raise FormatError(f"build header total_frames={total_frames} but symbols hold {counted}")
        resolve = _resolver(table)
        symbols = [BuildSymbol(resolve(sh), frames, resolve(ch), looping)
                   for sh, ch, looping, frames in raw_symbols]
        return cls(name, symbols, materials, sdf_materials, version, table)

    def to_bytes(self, sort_symbols: bool = True) -> bytes:
        """Serialise.  Symbols are written sorted by ascending hash (the Klei
        order, FORMAT.md 4.2) unless ``sort_symbols`` is False."""
        syms = sorted(self.symbols, key=lambda s: s.hash) if sort_symbols else list(self.symbols)
        hashes = [s.hash for s in syms]
        if len(set(hashes)) != len(hashes):
            raise FormatError("duplicate symbol names (or hash collision) in build")
        table = _build_string_table(self.names_in_use(syms), self.string_table)
        out = [BUILD_MAGIC, _U32.pack(self.version), _U32.pack(len(syms)),
               _U32.pack(sum(len(s.frames) for s in syms)), _lstr(self.name),
               _U32.pack(len(self.materials))]
        out += [_lstr(m) for m in self.materials]
        out.append(_U32.pack(len(self.sdf_materials)))
        out += [_lstr(m) for m in self.sdf_materials]
        for s in syms:
            out.append(_SYMBOL_HDR.pack(s.hash, name_hash(s.colour_channel), s.looping, len(s.frames)))
            for f in s.frames:
                out.append(_BUILD_FRAME.pack(f.frame_num, f.duration, f.image_index,
                                             f.x, f.y, f.w, f.h, f.u0, f.v0, f.u1, f.v1))
        out.append(_U32.pack(len(table)))
        for h, s in table:
            out.append(_U32.pack(h) + _lstr(s))
        return b"".join(out)

    # ---- JSON-friendly dict (lossless)
    def to_dict(self) -> dict:
        d = {"format": "griftanim.build/1", "name": self.name, "version": self.version,
             "materials": list(self.materials), "sdf_materials": list(self.sdf_materials),
             "symbols": [s.to_dict() for s in self.symbols]}
        if self.string_table is not None:
            d["string_table"] = [["0x%08X" % h, s] for h, s in self.string_table]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Build":
        st = d.get("string_table")
        return cls(d["name"], [BuildSymbol.from_dict(s) for s in d.get("symbols", [])],
                   list(d.get("materials", ["atlas0.tex"])), list(d.get("sdf_materials", [])),
                   int(d.get("version", BUILD_VERSION)),
                   None if st is None else [(int(h, 16), s) for h, s in st])


# --------------------------------------------------------------------------
# anim.bin
# --------------------------------------------------------------------------
@dataclass
class Element:
    """One placed symbol (or nested anim) in an anim frame.

    ``matrix`` = (a, b, c, d, tx, ty), Flash order:
    ``x' = a*x + c*y + tx``, ``y' = b*x + d*y + ty`` (y-down).
    ``mult``/``add`` are the colour transform in **R,G,B,A** order on 0..1
    (stored as A,B,G,R in the file).  ``tz`` is written as the element's index
    when ``None`` (Klei data always has tz == index).
    Element 0 of a frame is the front-most by default (INFERRED, FORMAT.md 5.2; the
    ``element_order`` options of the baker and renderer flip this for testing).
    """
    symbol: str
    symbol_frame: int = 0
    layer: str = ""
    matrix: tuple[float, float, float, float, float, float] = IDENTITY_MATRIX
    mult: tuple[float, float, float, float] = IDENTITY_MULT
    add: tuple[float, float, float, float] = IDENTITY_ADD
    tz: float | None = None

    @property
    def has_colour(self) -> bool:
        return not (_same_f32(self.mult, IDENTITY_MULT) and _same_f32(self.add, IDENTITY_ADD))

    def tz_is_index(self, index: int) -> bool:
        """True when the stored ``tz`` is what the writer would emit anyway (``None`` or == index)."""
        return self.tz is None or _F32.pack(self.tz) == _F32.pack(float(index))

    def to_dict(self, index: int | None = None) -> dict:
        """JSON form.  ``tz`` is left out when it equals ``index`` (the normal case: Klei data always
        has tz == index), so reordering elements in an unpacked ``anim.json`` cannot leave a stale
        tz behind; a non-standard tz is kept so the round trip stays lossless."""
        d = {"symbol": self.symbol, "frame": self.symbol_frame, "layer": self.layer,
             "matrix": list(self.matrix)}
        if self.has_colour:
            d["mult"] = list(self.mult)
            d["add"] = list(self.add)
        if self.tz is not None and (index is None or not self.tz_is_index(index)):
            d["tz"] = self.tz
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Element":
        tz = d.get("tz")
        return cls(d["symbol"], int(d.get("frame", 0)), d.get("layer", "") or "",
                   tuple(float(v) for v in d.get("matrix", IDENTITY_MATRIX)),
                   tuple(float(v) for v in d.get("mult", IDENTITY_MULT)),
                   tuple(float(v) for v in d.get("add", IDENTITY_ADD)),
                   None if tz is None else float(tz))


@dataclass
class AnimFrame:
    """A full keyframe.  ``bbox`` = (centre x, centre y, w, h) of the visible
    content in root space; ``None`` means "not computed yet" (written as zeros
    unless the bank writer fills it in, see ``scene.compute_bboxes``)."""
    elements: list[Element] = field(default_factory=list)
    bbox: tuple[float, float, float, float] | None = None

    def to_dict(self, keep_tz: bool = False) -> dict:
        d = {"elements": [e.to_dict(None if keep_tz else i) for i, e in enumerate(self.elements)]}
        if self.bbox is not None:
            d["bbox"] = list(self.bbox)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "AnimFrame":
        bb = d.get("bbox")
        return cls([Element.from_dict(e) for e in d.get("elements", [])],
                   None if bb is None else tuple(float(v) for v in bb))


@dataclass
class Anim:
    name: str
    frames: list[AnimFrame] = field(default_factory=list)
    root_symbol: str = "character"
    frame_rate: float = 30.0
    looping: int = 0

    @property
    def duration(self) -> float:
        return len(self.frames) / self.frame_rate if self.frame_rate else 0.0

    def frame(self, k: int) -> AnimFrame:
        """Frame ``k``, clamped to the last frame (how nested anims are sampled)."""
        if not self.frames:
            raise IndexError(f"anim {self.name!r} has no frames")
        return self.frames[max(0, min(k, len(self.frames) - 1))]

    def to_dict(self, keep_tz: bool = False) -> dict:
        return {"name": self.name, "root_symbol": self.root_symbol, "frame_rate": self.frame_rate,
                "looping": self.looping, "frames": [f.to_dict(keep_tz) for f in self.frames]}

    @classmethod
    def from_dict(cls, d: dict) -> "Anim":
        return cls(d["name"], [AnimFrame.from_dict(f) for f in d.get("frames", [])],
                   d.get("root_symbol", "character"), float(d.get("frame_rate", 30.0)),
                   int(d.get("looping", 0)))


@dataclass
class AnimFile:
    """Contents of ``anim.bin``: a list of named anims."""
    anims: list[Anim] = field(default_factory=list)
    version: int = ANIM_VERSION
    string_table: list[tuple[int, str]] | None = None

    def anim(self, name: str) -> Anim | None:
        """Look an anim up by exact name, falling back to a case-insensitive match."""
        for a in self.anims:
            if a.name == name:
                return a
        low = name.lower()
        for a in self.anims:
            if a.name.lower() == low:
                return a
        return None

    def anim_by_hash(self) -> dict[int, Anim]:
        out: dict[int, Anim] = {}
        for a in self.anims:
            out.setdefault(klei_hash(a.name), a)
        return out

    @property
    def names(self) -> list[str]:
        return [a.name for a in self.anims]

    @property
    def total_frames(self) -> int:
        return sum(len(a.frames) for a in self.anims)

    @property
    def total_elements(self) -> int:
        return sum(len(f.elements) for a in self.anims for f in a.frames)

    def names_in_use(self) -> Iterator[str]:
        for a in self.anims:
            for f in a.frames:
                for e in f.elements:
                    yield e.symbol
                    yield e.layer

    # ---- binary
    @classmethod
    def from_bytes(cls, data: bytes, strict: bool = True) -> "AnimFile":
        r = _Reader(data)
        magic = r.raw(4)
        if magic != ANIM_MAGIC:
            raise FormatError(f"not an anim.bin (magic {magic!r})")
        version, total_elements, total_frames, num_anims = r.unpack(_ANIM_HDR)
        if version != ANIM_VERSION and strict:
            raise FormatError(f"unsupported anim version {version} (expected {ANIM_VERSION})")
        raw = []
        for _ in range(num_anims):
            name = r.lstr()
            root = r.lstr()
            rate = r.f32()
            looping = r.u32()
            nf = r.u32()
            frames = []
            for _ in range(nf):
                bx, by, bw, bh, ne = r.unpack(_ANIM_FRAME_HDR)
                els = [r.unpack(_ELEMENT) for _ in range(ne)]
                frames.append(((bx, by, bw, bh), els))
            raw.append((name, root, rate, looping, frames))
        table = _read_string_table(r)
        if r.remaining and strict:
            raise FormatError(f"{r.remaining} unexpected trailing bytes in anim.bin")
        n_frames = sum(len(x[4]) for x in raw)
        n_elems = sum(len(f[1]) for x in raw for f in x[4])
        if strict and (n_frames != total_frames or n_elems != total_elements):
            raise FormatError(f"anim header totals (frames={total_frames}, elements={total_elements}) "
                              f"do not match content ({n_frames}, {n_elems})")
        resolve = _resolver(table)
        anims = []
        for name, root, rate, looping, frames in raw:
            out_frames = []
            for bbox, els in frames:
                elements = []
                for (sh, sf, lh, ma, mb, mg, mr, aa, ab, ag, ar,
                     a, b, c, d, tx, ty, tz) in els:
                    elements.append(Element(resolve(sh), sf, resolve(lh), (a, b, c, d, tx, ty),
                                            (mr, mg, mb, ma), (ar, ag, ab, aa), tz))
                out_frames.append(AnimFrame(elements, bbox))
            anims.append(Anim(name, out_frames, root, rate, looping))
        return cls(anims, version, table)

    def to_bytes(self) -> bytes:
        table = _build_string_table(self.names_in_use(), self.string_table)
        out = [ANIM_MAGIC, _ANIM_HDR.pack(self.version, self.total_elements, self.total_frames,
                                          len(self.anims))]
        for an in self.anims:
            out += [_lstr(an.name), _lstr(an.root_symbol), _F32.pack(an.frame_rate),
                    _U32.pack(an.looping), _U32.pack(len(an.frames))]
            for fr in an.frames:
                bx, by, bw, bh = fr.bbox if fr.bbox is not None else (0.0, 0.0, 0.0, 0.0)
                out.append(_ANIM_FRAME_HDR.pack(bx, by, bw, bh, len(fr.elements)))
                for i, e in enumerate(fr.elements):
                    a, b, c, d, tx, ty = e.matrix
                    mr, mg, mb, ma = e.mult
                    ar, ag, ab, aa = e.add
                    out.append(_ELEMENT.pack(name_hash(e.symbol), e.symbol_frame, name_hash(e.layer),
                                             ma, mb, mg, mr, aa, ab, ag, ar,
                                             a, b, c, d, tx, ty,
                                             float(i) if e.tz is None else e.tz))
        out.append(_U32.pack(len(table)))
        for h, s in table:
            out.append(_U32.pack(h) + _lstr(s))
        return b"".join(out)

    # ---- JSON-friendly dict (lossless)
    def to_dict(self, keep_tz: bool = False) -> dict:
        d = {"format": "griftanim.anim/1", "version": self.version,
             "anims": [a.to_dict(keep_tz) for a in self.anims]}
        if self.string_table is not None:
            d["string_table"] = [["0x%08X" % h, s] for h, s in self.string_table]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "AnimFile":
        st = d.get("string_table")
        return cls([Anim.from_dict(a) for a in d.get("anims", [])],
                   int(d.get("version", ANIM_VERSION)),
                   None if st is None else [(int(h, 16), s) for h, s in st])
