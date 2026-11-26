import io
import struct
import time
import zipfile

import numpy as np
import pytest
from PIL import Image, ImageDraw

from griftanim import dxt
from griftanim.tex import KTex, TexError, available_encoders

HAVE_MAGICK = "magick" in available_encoders()


def _raw_tex(zpath):
    with zipfile.ZipFile(zpath) as z:
        return z.read("atlas0.tex")


def psnr_composited(ref: np.ndarray, test: np.ndarray) -> float:
    """PSNR after compositing over mid-grey (what a viewer sees)."""
    def comp(x):
        x = x.astype(np.float64)
        a = x[..., 3:4] / 255
        return x[..., :3] * a + 128 * (1 - a)
    mse = ((comp(ref) - comp(test)) ** 2).mean()
    return float("inf") if mse == 0 else 10 * np.log10(255 ** 2 / mse)


def cel_art(size=256, seed=3) -> np.ndarray:
    """Original test art in the target style: black outlines, flat fills, one hard
    shadow tone, a small eye, paper grain, transparent background."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    s = size / 256
    d.ellipse([40 * s, 30 * s, 200 * s, 190 * s], fill=(232, 180, 143, 255), outline=(0, 0, 0, 255), width=int(3 * s) or 1)
    d.pieslice([40 * s, 30 * s, 200 * s, 190 * s], 20, 140, fill=(185, 120, 94, 255))
    d.ellipse([80 * s, 80 * s, 120 * s, 110 * s], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=2)
    d.ellipse([92 * s, 86 * s, 110 * s, 104 * s], fill=(43, 108, 196, 255), outline=(0, 0, 0, 255), width=1)
    d.rectangle([30 * s, 200 * s, 230 * s, 250 * s], fill=(63, 90, 115, 255), outline=(0, 0, 0, 255), width=3)
    for i in range(12):
        d.line([(40 + i * 14) * s, 205 * s, (35 + i * 14) * s, 245 * s], fill=(0, 0, 0, 255), width=1)
    arr = np.array(im).astype(np.int16)
    rng = np.random.default_rng(seed)
    grain = rng.integers(-3, 4, arr.shape[:2])
    op = arr[..., 3] > 0
    arr[op, :3] += grain[op, None]
    return np.clip(arr, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- samples
def test_sample_tex_raw_roundtrip_byte_identical(any_sample_zip):
    raw = _raw_tex(any_sample_zip)
    t = KTex.from_bytes(raw)
    assert t.to_bytes() == raw
    assert t.pixel_format == "DXT5" and t.dds.mipmap_count == 1 and t.dds.flags == 0x81007


def test_sample_decode_matches_pillow(any_sample_zip):
    raw = _raw_tex(any_sample_zip)
    ours = KTex.from_bytes(raw).decode()
    pil = np.array(Image.open(io.BytesIO(raw[9:])).convert("RGBA"))
    assert ours.shape == pil.shape
    assert np.array_equal(ours, pil)


def test_hesh_header_mismatch_detected(hesh_zip):
    t = KTex.from_bytes(_raw_tex(hesh_zip))
    assert t.ktex == (2, 576, 864) and (t.width, t.height) == (926, 1388)
    assert t.header_size_mismatch
    fixed = t.with_true_size_header()
    assert fixed.ktex == (2, 926, 1388) and not fixed.header_size_mismatch


def test_our_header_matches_sample_layout(bog_zip):
    raw = _raw_tex(bog_zip)
    sample = KTex.from_bytes(raw)
    ours = KTex.from_image(np.zeros((sample.height, sample.width, 4), np.uint8)[:64, :64], encoder="numpy")
    ours_b = ours.to_bytes()
    # same KTEX version byte, flags, mip count, pixel format block, caps; reserved left zero
    assert ours_b[:5] == b"KTEX\x02" and struct.unpack_from("<HH", ours_b, 5) == (64, 64)
    hs, ho = sample.dds, ours.dds
    for f in ("size", "flags", "depth", "mipmap_count", "pf_size", "pf_flags", "fourcc",
              "rgb_bit_count", "caps", "caps2"):
        assert getattr(ho, f) == getattr(hs, f), f
    assert ho.reserved1 == b"\0" * 44
    assert ho.pitch_or_linear_size == 16 * 16 * 16          # 16x16 blocks of 16 bytes


def test_dxt1_rule_safety_on_sample(hesh_zip):
    t = KTex.from_bytes(_raw_tex(hesh_zip))
    fixed = dxt.make_dxt1_rule_safe(t.payload)
    assert np.array_equal(dxt.decode_bc3(fixed, t.width, t.height), t.decode())


@pytest.mark.parametrize("encoder", ["numpy"] + (["magick"] if HAVE_MAGICK else []))
def test_sample_reencode_quality(hesh_zip, encoder):
    ref = KTex.from_bytes(_raw_tex(hesh_zip)).decode().copy()
    ref[ref[..., 3] == 0, :3] = 0
    dec = KTex.from_bytes(KTex.from_image(ref, encoder=encoder).to_bytes()).decode()
    # measured: numpy 47.5 dB, magick cluster-fit 78.8 dB; alpha exact for both
    assert psnr_composited(ref, dec) > (45 if encoder == "numpy" else 70)
    assert int(np.abs(ref[..., 3].astype(int) - dec[..., 3]).max()) <= 2


# ---------------------------------------------------------------- our encoder on new art
def _block_safety(payload: bytes):
    blk = np.frombuffer(payload, np.uint8).reshape(-1, 16)
    c0 = blk[:, 8].astype(int) | blk[:, 9].astype(int) << 8
    c1 = blk[:, 10].astype(int) | blk[:, 11].astype(int) << 8
    idx = blk[:, 12:16].copy().view("<u4")[:, 0]
    return bool(np.all((c0 > c1) | ((c0 == c1) & (idx == 0))))


@pytest.mark.parametrize("encoder", ["numpy"] + (["magick"] if HAVE_MAGICK else []))
def test_encode_decode_cel_art(encoder):
    art = cel_art(256)
    t = KTex.from_image(art, encoder=encoder)
    dec = KTex.from_bytes(t.to_bytes()).decode()
    assert dec.shape == art.shape
    assert psnr_composited(art, dec) > 38
    a_err = np.abs(art[..., 3].astype(int) - dec[..., 3])
    assert a_err.max() <= 16                                    # hard silhouettes survive
    assert np.all(dec[art[..., 3] == 0, 3] == 0)                # transparent stays transparent
    assert np.all(dec[art[..., 3] == 255, 3] == 255)            # opaque stays opaque
    assert _block_safety(t.payload)
    # second generation: re-encoding a decoded texture barely changes it
    dec2 = KTex.from_image(dec, encoder=encoder).decode()
    assert psnr_composited(dec, dec2) > 42


def test_uniform_and_odd_sizes():
    img = np.zeros((37, 50, 4), np.uint8)
    img[5:30, 7:40] = (120, 200, 30, 255)
    t = KTex.from_image(img, encoder="numpy")
    assert (t.width, t.height, t.ktex) == (50, 37, (2, 50, 37))
    assert len(t.payload) == 13 * 10 * 16
    dec = t.decode()
    assert dec.shape == (37, 50, 4)
    assert np.all(dec[img[..., 3] == 0] == 0)
    assert np.abs(dec[10:20, 10:30].astype(int) - img[10:20, 10:30]).max() <= 4  # 565 rounding


def test_bgra_lossless():
    art = cel_art(64)
    t = KTex.from_image(art, fmt="bgra")
    assert t.pixel_format == "RGBA32"
    dec = KTex.from_bytes(t.to_bytes()).decode()
    ref = art.copy()
    ref[ref[..., 3] == 0, :3] = 0
    assert np.array_equal(dec, ref)


def test_bad_input():
    with pytest.raises(TexError):
        KTex.from_bytes(b"NOPE" + b"\0" * 200)
    with pytest.raises(TexError):
        KTex.from_image(np.zeros((8, 8, 4), np.uint8), fmt="dxt9")


def test_numpy_encoder_speed_2048():
    big = np.tile(cel_art(512), (4, 4, 1))                     # 2048x2048, little empty space
    t0 = time.time()
    payload = dxt.encode_bc3(big)
    dt = time.time() - t0
    assert len(payload) == 512 * 512 * 16
    assert dt < 30, f"2048x2048 took {dt:.1f}s"                # ~2 s on the dev container
