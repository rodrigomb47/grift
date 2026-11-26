"""Griftlands ``.tex`` textures (KTEX v2 wrapping a DDS), per docs/pipeline/TEX.md.

Layout (CONFIRMED on both samples)::

    "KTEX" | u8 version (2) | u16 width | u16 height | complete DDS file

The pixel format lives in the DDS header.  Both shipped (working) mod atlases
are DXT5/BC3, one mip level, straight alpha, rows top to bottom.  What we write
by default is exactly that layout; only the 44-byte DDS reserved field differs
(ImageMagick wrote "IMAGEMAGICK" there; we write zeros).

Reading is lossless: ``KTex.from_bytes(b).to_bytes() == b`` for any file whose
header we can parse (all header words and the reserved bytes are kept).

Encoders (TEX.md section 9 decision):

* ``"magick"`` - ImageMagick ``convert`` with cluster fit + weight-by-alpha,
  piped through stdin/stdout (no temp files); best quality, same encoder family
  as the known-working shipped atlases.
* ``"numpy"``  - our own vectorised BC3 encoder (:mod:`griftanim.dxt`).
* ``"auto"``   - ``magick`` when ``convert``/``magick`` is on PATH, else ``numpy``.

``fmt="bgra"`` writes an uncompressed 32-bit DDS (lossless).  Whether the game
accepts it is UNVERIFIED (TEX.md test T2) - use it only for that test.
Pillow's own DXT encoder is deliberately not offered (alpha errors up to 51/255).
"""
from __future__ import annotations

import io
import shutil
import struct
import os
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from PIL import Image

from . import dxt

__all__ = ["DDSHeader", "KTex", "TexError", "read_tex", "write_tex", "encode_image",
           "available_encoders", "image_to_rgba_array"]

KTEX_MAGIC = b"KTEX"
DDS_MAGIC = b"DDS "

DDSD_CAPS, DDSD_HEIGHT, DDSD_WIDTH, DDSD_PITCH = 0x1, 0x2, 0x4, 0x8
DDSD_PIXELFORMAT, DDSD_MIPMAPCOUNT, DDSD_LINEARSIZE = 0x1000, 0x20000, 0x80000
DDPF_ALPHAPIXELS, DDPF_FOURCC, DDPF_RGB = 0x1, 0x4, 0x40
DDSCAPS_TEXTURE = 0x1000
DDSCAPS_COMPLEX, DDSCAPS_MIPMAP = 0x8, 0x400000

_DDS_FLAG_NAMES = {DDSD_CAPS: "CAPS", DDSD_HEIGHT: "HEIGHT", DDSD_WIDTH: "WIDTH", DDSD_PITCH: "PITCH",
                   DDSD_PIXELFORMAT: "PIXELFORMAT", DDSD_MIPMAPCOUNT: "MIPMAPCOUNT",
                   DDSD_LINEARSIZE: "LINEARSIZE", 0x800000: "DEPTH"}

_HDR_MAIN = struct.Struct("<7I")      # size, flags, height, width, pitch/linear, depth, mips
_HDR_PF = struct.Struct("<2I4s5I")    # pf size, pf flags, fourcc, bitcount, r, g, b, a masks
_HDR_CAPS = struct.Struct("<5I")      # caps, caps2, caps3, caps4, reserved2


class TexError(ValueError):
    pass


@dataclass
class DDSHeader:
    """All 124 bytes of a DDS header (after the ``"DDS "`` magic), kept verbatim."""
    width: int
    height: int
    flags: int = DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PIXELFORMAT | DDSD_LINEARSIZE
    pitch_or_linear_size: int = 0
    depth: int = 0
    mipmap_count: int = 1
    reserved1: bytes = b"\0" * 44
    pf_flags: int = DDPF_FOURCC
    fourcc: bytes = b"DXT5"
    rgb_bit_count: int = 0
    r_mask: int = 0
    g_mask: int = 0
    b_mask: int = 0
    a_mask: int = 0
    caps: int = DDSCAPS_TEXTURE
    caps2: int = 0
    caps3: int = 0
    caps4: int = 0
    reserved2: int = 0
    size: int = 124
    pf_size: int = 32
    dx10: bytes | None = None   # 20-byte DX10 extension header when fourcc == "DX10"

    @classmethod
    def parse(cls, data: bytes, offset: int = 0) -> "DDSHeader":
        if data[offset:offset + 4] != DDS_MAGIC:
            raise TexError(f"no DDS magic at offset {offset}")
        if len(data) < offset + 128:
            raise TexError("truncated DDS header")
        size, flags, height, width, pitch, depth, mips = _HDR_MAIN.unpack_from(data, offset + 4)
        reserved1 = bytes(data[offset + 32:offset + 76])
        pf_size, pf_flags, fourcc, bits, rm, gm, bm, am = _HDR_PF.unpack_from(data, offset + 76)
        caps, caps2, caps3, caps4, res2 = _HDR_CAPS.unpack_from(data, offset + 108)
        dx10 = bytes(data[offset + 128:offset + 148]) if fourcc == b"DX10" else None
        return cls(width, height, flags, pitch, depth, mips, reserved1, pf_flags, fourcc, bits,
                   rm, gm, bm, am, caps, caps2, caps3, caps4, res2, size, pf_size, dx10)

    def pack(self) -> bytes:
        if len(self.reserved1) != 44:
            raise TexError("reserved1 must be 44 bytes")
        b = (DDS_MAGIC
             + _HDR_MAIN.pack(self.size, self.flags, self.height, self.width,
                              self.pitch_or_linear_size, self.depth, self.mipmap_count)
             + self.reserved1
             + _HDR_PF.pack(self.pf_size, self.pf_flags, self.fourcc, self.rgb_bit_count,
                            self.r_mask, self.g_mask, self.b_mask, self.a_mask)
             + _HDR_CAPS.pack(self.caps, self.caps2, self.caps3, self.caps4, self.reserved2))
        return b + (self.dx10 or b"")

    @property
    def byte_size(self) -> int:
        return 128 + (len(self.dx10) if self.dx10 else 0)

    @property
    def pixel_format(self) -> str:
        """``"DXT1"``, ``"DXT3"``, ``"DXT5"``, ``"RGBA32"``/``"RGB24"``... or the raw FourCC."""
        if self.pf_flags & DDPF_FOURCC:
            return self.fourcc.decode("latin1")
        if self.pf_flags & DDPF_RGB:
            return ("RGBA" if self.pf_flags & DDPF_ALPHAPIXELS else "RGB") + str(self.rgb_bit_count)
        return "unknown"

    @property
    def flag_names(self) -> str:
        return "|".join(n for bit, n in _DDS_FLAG_NAMES.items() if self.flags & bit) or "0"

    def level0_size(self) -> int:
        fmt = self.pixel_format
        if fmt in dxt.BYTES_PER_BLOCK:
            return ((self.width + 3) // 4) * ((self.height + 3) // 4) * dxt.BYTES_PER_BLOCK[fmt]
        if self.pf_flags & DDPF_RGB:
            return self.width * self.height * (self.rgb_bit_count // 8)
        raise TexError(f"unsupported pixel format {fmt!r}")


@dataclass
class KTex:
    """A parsed ``.tex`` file.  ``ktex`` = (version, width, height) of the KTEX
    wrapper, or ``None`` for a bare DDS.  ``payload`` = every byte after the DDS
    header (level 0 plus any further mip levels)."""
    dds: DDSHeader
    payload: bytes
    ktex: tuple[int, int, int] | None = (2, 0, 0)
    _cache: np.ndarray | None = field(default=None, repr=False, compare=False)

    # ---- (de)serialisation
    @classmethod
    def from_bytes(cls, data: bytes) -> "KTex":
        data = bytes(data)
        if data[:4] == KTEX_MAGIC:
            if len(data) < 9:
                raise TexError("truncated KTEX header")
            ver, w, h = struct.unpack_from("<BHH", data, 4)
            ktex, off = (ver, w, h), 9
        elif data[:4] == DDS_MAGIC:
            ktex, off = None, 0
        else:
            raise TexError(f"unknown texture magic {data[:4]!r}")
        hdr = DDSHeader.parse(data, off)
        return cls(hdr, data[off + hdr.byte_size:], ktex)

    def to_bytes(self) -> bytes:
        head = b""
        if self.ktex is not None:
            ver, w, h = self.ktex
            head = KTEX_MAGIC + struct.pack("<BHH", ver, w, h)
        return head + self.dds.pack() + self.payload

    # ---- properties
    @property
    def width(self) -> int:
        """Pixel width actually stored (DDS header).  The KTEX header may differ:
        hesh.png ships 576x864 in KTEX with a 926x1388 DDS (TEX.md section 2)."""
        return self.dds.width

    @property
    def height(self) -> int:
        return self.dds.height

    @property
    def pixel_format(self) -> str:
        return self.dds.pixel_format

    @property
    def header_size_mismatch(self) -> bool:
        return self.ktex is not None and (self.ktex[1], self.ktex[2]) != (self.width, self.height)

    def info(self) -> dict:
        lvl0 = None
        try:
            lvl0 = self.dds.level0_size()
        except TexError:
            pass
        return {
            "container": "KTEX" if self.ktex is not None else "bare DDS",
            "ktex_version": self.ktex[0] if self.ktex else None,
            "ktex_size": [self.ktex[1], self.ktex[2]] if self.ktex else None,
            "dds_size": [self.width, self.height],
            "header_size_mismatch": self.header_size_mismatch,
            "pixel_format": self.pixel_format,
            "dds_flags": "0x%X (%s)" % (self.dds.flags, self.dds.flag_names),
            "mipmap_count": self.dds.mipmap_count,
            "linear_size": self.dds.pitch_or_linear_size,
            "reserved_tag": self.dds.reserved1.rstrip(b"\0").decode("latin1"),
            "caps": "0x%X" % self.dds.caps,
            "payload_bytes": len(self.payload),
            "level0_bytes": lvl0,
        }

    # ---- pixels
    def decode(self) -> np.ndarray:
        """Level 0 as an (H, W, 4) uint8 straight-alpha RGBA array (cached)."""
        if self._cache is not None:
            return self._cache
        fmt, w, h = self.pixel_format, self.width, self.height
        need = self.dds.level0_size()
        if len(self.payload) < need:
            raise TexError(f"payload has {len(self.payload)} bytes, level 0 needs {need}")
        if fmt == "DXT5":
            img = dxt.decode_bc3(self.payload, w, h)
        elif fmt == "DXT3":
            img = dxt.decode_bc2(self.payload, w, h)
        elif fmt == "DXT1":
            img = dxt.decode_bc1(self.payload, w, h)
        elif self.dds.pf_flags & DDPF_RGB:
            img = _decode_rgb_masks(self.dds, self.payload)
        else:
            raise TexError(f"cannot decode pixel format {fmt!r}")
        img.setflags(write=False)
        self._cache = img
        return img

    def to_image(self) -> Image.Image:
        return Image.fromarray(np.array(self.decode()), "RGBA")

    # ---- construction
    @classmethod
    def from_image(cls, image, fmt: str = "dxt5", encoder: str = "auto",
                   zero_transparent_rgb: bool = True, ktex_version: int = 2, mips: int = 1) -> "KTex":
        """Encode a Pillow image or (H, W, 4) uint8 array.

        ``fmt``: ``"dxt5"`` (default, the only format seen working) or ``"bgra"``
        (uncompressed, UNVERIFIED in game).  The texture keeps the image size;
        atlas packers should produce sizes that are multiples of 4 (TEX.md 8).
        ``mips`` > 1 (DXT5 only) appends that many levels in total (or 0 = down to 4x4), each a 2x2
        box-filtered (premultiplied) copy of the previous one, with the DDS MIPMAPCOUNT flag and
        COMPLEX|MIPMAP caps.  Both shipped mod atlases have ONE level; whether the game samples a
        mip chain is UNTESTED (TEX.md T0/T5) - this exists to run that test.
        """
        rgba = image_to_rgba_array(image)
        if zero_transparent_rgb:
            rgba = rgba.copy()
            rgba[rgba[:, :, 3] == 0, :3] = 0
        h, w = rgba.shape[:2]
        if not (1 <= w <= 65535 and 1 <= h <= 65535):
            raise TexError(f"texture size {w}x{h} out of range")
        fmt = fmt.lower()
        if fmt == "dxt5":
            payload = encode_bc3_payload(rgba, encoder)
            hdr = DDSHeader(w, h, pitch_or_linear_size=len(payload))
            levels = _mip_chain(rgba, mips)
            if len(levels) > 1:
                payload += b"".join(encode_bc3_payload(lv, encoder) for lv in levels[1:])
                hdr.flags |= DDSD_MIPMAPCOUNT
                hdr.mipmap_count = len(levels)
                hdr.caps |= DDSCAPS_COMPLEX | DDSCAPS_MIPMAP
        elif fmt == "bgra":
            if mips != 1:
                raise TexError("mip chains are only written for dxt5")
            payload = np.ascontiguousarray(rgba[:, :, [2, 1, 0, 3]]).tobytes()
            hdr = DDSHeader(w, h, flags=DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PIXELFORMAT | DDSD_PITCH,
                            pitch_or_linear_size=w * 4, pf_flags=DDPF_RGB | DDPF_ALPHAPIXELS,
                            fourcc=b"\0\0\0\0", rgb_bit_count=32, r_mask=0x00FF0000,
                            g_mask=0x0000FF00, b_mask=0x000000FF, a_mask=0xFF000000)
        else:
            raise TexError(f"unknown texture format {fmt!r} (use 'dxt5' or 'bgra')")
        return cls(hdr, payload, (ktex_version, w, h))

    def with_true_size_header(self) -> "KTex":
        """Copy whose KTEX width/height equal the DDS size (fixes hesh-style stale headers)."""
        ver = self.ktex[0] if self.ktex else 2
        return replace(self, ktex=(ver, self.width, self.height), _cache=self._cache)


# --------------------------------------------------------------------------
def _mip_chain(rgba: np.ndarray, mips: int) -> list[np.ndarray]:
    """[level0, level1, ...]: ``mips`` levels in total (0 = until a side would drop below 4)."""
    levels = [rgba]
    want = mips if mips > 0 else 64
    while len(levels) < want:
        a = levels[-1]
        h, w = a.shape[:2]
        if w < 8 or h < 8:
            break
        f = a.astype(np.float64) / 255.0
        f[..., :3] *= f[..., 3:4]                                  # premultiply
        f = f[: h // 2 * 2, : w // 2 * 2].reshape(h // 2, 2, w // 2, 2, 4).mean(axis=(1, 3))
        rgb = np.where(f[..., 3:4] > 0, f[..., :3] / np.maximum(f[..., 3:4], 1e-9), 0.0)
        out = np.rint(np.clip(np.concatenate([rgb, f[..., 3:4]], -1), 0, 1) * 255).astype(np.uint8)
        levels.append(out)
    return levels


def image_to_rgba_array(image) -> np.ndarray:
    if isinstance(image, np.ndarray):
        arr = image
        if arr.ndim != 3 or arr.shape[2] != 4 or arr.dtype != np.uint8:
            raise TexError("array must be (H, W, 4) uint8 RGBA")
        return np.ascontiguousarray(arr)
    if isinstance(image, (str, Path)):
        image = Image.open(image)
    return np.asarray(image.convert("RGBA")).copy()


def _decode_rgb_masks(hdr: DDSHeader, payload: bytes) -> np.ndarray:
    w, h, bpp = hdr.width, hdr.height, hdr.rgb_bit_count // 8
    if bpp not in (3, 4):
        raise TexError(f"unsupported RGB bit count {hdr.rgb_bit_count}")
    raw = np.frombuffer(payload, np.uint8, count=w * h * bpp).reshape(h, w, bpp)
    val = np.zeros((h, w), np.uint32)
    for i in range(bpp):
        val |= raw[:, :, i].astype(np.uint32) << np.uint32(8 * i)
    out = np.full((h, w, 4), 255, np.uint8)
    for ch, m in enumerate((hdr.r_mask, hdr.g_mask, hdr.b_mask, hdr.a_mask)):
        if m:
            shift = (m & -m).bit_length() - 1
            width = bin(m).count("1")
            v = (val & np.uint32(m)) >> np.uint32(shift)
            out[:, :, ch] = (v * 255 // ((1 << width) - 1)).astype(np.uint8)
    return out


def _magick_binary() -> str | None:
    return shutil.which("convert") or shutil.which("magick")


def available_encoders() -> list[str]:
    return (["magick"] if _magick_binary() else []) + ["numpy"]


def _bc3_magick(rgba: np.ndarray) -> bytes:
    exe = _magick_binary()
    if exe is None:
        raise TexError("ImageMagick (convert/magick) not found; use encoder='numpy'")
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG", compress_level=1)
    cmd = [exe, "png:-", "-define", "dds:compression=dxt5", "-define", "dds:mipmaps=0",
           "-define", "dds:cluster-fit=true", "-define", "dds:weight-by-alpha=true", "dds:-"]
    # one thread: ImageMagick's multithreaded cluster fit picked different endpoints for a few blocks
    # between runs (seen on a 2048x1024 atlas: 5 bytes differed), which broke byte-identical packs
    env = {**os.environ, "MAGICK_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1"}
    res = subprocess.run(cmd, input=buf.getvalue(), capture_output=True, check=False, env=env)
    if res.returncode != 0:
        raise TexError(f"ImageMagick failed: {res.stderr.decode(errors='replace')[:400]}")
    out = res.stdout
    hdr = DDSHeader.parse(out)
    if hdr.fourcc != b"DXT5" or (hdr.width, hdr.height) != (rgba.shape[1], rgba.shape[0]):
        raise TexError(f"unexpected ImageMagick output {hdr.fourcc!r} {hdr.width}x{hdr.height}")
    n = hdr.level0_size()
    payload = out[hdr.byte_size:hdr.byte_size + n]
    if len(payload) != n:
        raise TexError("ImageMagick output truncated")
    return payload


def encode_bc3_payload(rgba: np.ndarray, encoder: str = "auto") -> bytes:
    """Level-0 BC3 blocks for an RGBA array, made DXT1-rule safe."""
    if encoder == "auto":
        encoder = "magick" if _magick_binary() else "numpy"
    if encoder == "magick":
        payload = _bc3_magick(rgba)
    elif encoder == "numpy":
        payload = dxt.encode_bc3(rgba)
    else:
        raise TexError(f"unknown encoder {encoder!r} (auto, magick, numpy)")
    return dxt.make_dxt1_rule_safe(payload)


def encode_image(image, fmt: str = "dxt5", encoder: str = "auto") -> KTex:
    return KTex.from_image(image, fmt=fmt, encoder=encoder)


def read_tex(path) -> KTex:
    return KTex.from_bytes(Path(path).read_bytes())


def write_tex(path, image_or_tex, fmt: str = "dxt5", encoder: str = "auto") -> KTex:
    tex = image_or_tex if isinstance(image_or_tex, KTex) else KTex.from_image(image_or_tex, fmt, encoder)
    Path(path).write_bytes(tex.to_bytes())
    return tex
