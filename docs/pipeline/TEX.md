# Griftlands `.tex` textures (KTEX): spec, decoding, and our encoding plan

Status: written 2026-11-26 from two real shipped mod atlases and the community format tools.
**Not yet verified in the running game.** Every claim is tagged with how we know it:

| Tag | Meaning |
|---|---|
| **[C-data]** | Confirmed: measured in the sample files with our own probe |
| **[C-code]** | Confirmed: read in the community reader/writer source |
| **[C-lua]** | Confirmed: seen in shipped mod Lua |
| **[I]** | Inferred. Plausible, but not proven. Each one has a test in section 11 |
| **[GK]** | General knowledge from outside this project (e.g. the DDS/BCn specs) |

Evidence used:
* `samples/boss_bog_monster_slide/atlas0.tex` (10 MB; build name inside `build.bin` is `boss_drusk_slide`)
  and `samples/hesh.png/atlas0.tex` (1.3 MB; build name `beast_dial`). Both ship inside RageLeague's
  DemocraticRace mod, which loads them from Lua (`"DEMOCRATICRACE:assets/anim/hesh.png.zip"`, `battle_preview_anim = ".../boss_bog_monster_slide.zip"`).
* Format readers in instant-noodles/gltools (`gltex.py`, `glbin.py`, `img2glt.py`) and
  RageLeague/GriftlandsAnimConversion (`source/model/image_format.py`, `ganim_io.py`, `info/*.png`).
  Both are MIT-licensed. We read them to learn the format and **did not copy or run them**.
* In-game screenshots shipped in the mods' repos, used only for the art study (see `ART_STYLE.md`).

Probe tools (our own code, in the session scratchpad, not in the repo):
`probe/tex_probe.py` (header dump + numpy BC1/BC2/BC3/raw decoder + build.bin reader + UV overlay),
`probe/ktex_codec.py` (KTEX writer prototype with 4 encoder back-ends + round-trip metrics),
`probe/style_probe.py` (line weight, palette, grain and padding measurements).

---

## 1. TL;DR: what our compiler must write

```
offset  size  value
0       4     "KTEX"
4       1     0x02                      KTEX version
5       2     width   (u16 LE)          = DDS width
7       2     height  (u16 LE)          = DDS height
9       128   DDS header (below)
137     ...   BC3/DXT5 blocks, level 0 only, rows of 4x4 blocks top-to-bottom, left-to-right
```

DDS header (all u32 little-endian). These are exactly the values in both working samples:

| DDS offset | field | value |
|---|---|---|
| 0 | magic | `"DDS "` |
| 4 | dwSize | 124 |
| 8 | dwFlags | `0x00081007` = CAPS, HEIGHT, WIDTH, PIXELFORMAT, LINEARSIZE (no MIPMAPCOUNT flag) |
| 12 | dwHeight | H |
| 16 | dwWidth | W |
| 20 | dwPitchOrLinearSize | `ceil(W/4)*ceil(H/4)*16` (bytes in level 0) |
| 24 | dwDepth | 0 |
| 28 | dwMipMapCount | 1 |
| 32 | dwReserved1[11] | samples: `"IMAGEMAGICK"` then zeros. We write zeros |
| 76 | ddspf.dwSize | 32 |
| 80 | ddspf.dwFlags | `0x4` (FOURCC) |
| 84 | ddspf.dwFourCC | `"DXT5"` |
| 88..104 | bitcount + 4 masks | 0 |
| 108 | dwCaps | `0x1000` (TEXTURE) |
| 112..124 | dwCaps2..4, reserved2 | 0 |

Our layout matches the shipped sample header byte for byte, except offsets 41–51 (the `IMAGEMAGICK` tag) **[C-data]**.
Payload rules: straight (non-premultiplied) alpha, RGB = 0 where alpha = 0, width and height multiples of 4 and at most 4096.
Encode with ImageMagick cluster-fit, or with our numpy encoder as a fallback (section 9).

---

## 2. Container layout (KTEX v2 wrapping a DDS)

* `"KTEX"` (4 bytes), then **1 byte version**, then **u16 width**, then **u16 height** (little-endian), then a complete DDS file **[C-code]** **[C-data]**.
  * gltools reads `magic = read(4); disc = read(5)` and passes the rest to Pillow as a DDS. RageLeague's
    `write_ktex` writes `"KTEX"`, `pack("<B", 2)`, `pack("<H", w)`, `pack("<H", h)`, then `image.save(..., "DDS")`.
  * In the bog sample, bytes 4..8 are `02 a0 0c 40 0c`: version 2, 3232, 3136. These equal the DDS width and height, which confirms the u8/u16/u16 split **[C-data]**.
* Both readers also accept a file that starts directly with `"DDS "` (no KTEX wrapper) **[C-code]**. We don't know which game files, if any, use this. **[I]** Don't rely on it.
* gltools also knows a third `.tex` variant with magic `"PLAX"`. It is a sub-rectangle table that points into another texture and is used for parallax/background art **[C-code]**. It is not used in anim zips, and we don't need it.
* This is **not** the Don't Starve KTEX format. DST's KTEX has a 32-bit bitfield after the magic (platform, pixel format, texture type, mip count, flags) and per-mip headers **[GK]**. Griftlands bytes 4..8 do not parse as that. DST tools (ktech, TEXTool) will not produce valid Griftlands textures.

### What the game seems to do with the KTEX width/height

`hesh.png/atlas0.tex` has KTEX header **576 x 864**, but its embedded DDS is **926 x 1388** **[C-data]**.
How that happened: gltools' `img2glt.py` copies the 9-byte header of the *original* Klei texture and appends a new ImageMagick DDS **[C-code]**.
The original `beast_dial` atlas was 576x864. Its build.bin UVs prove it (`u1 = 0.99826 = 575/576`, `v1 = 0.98611 = 852/864`) **[C-data]**.
The mod ships and references this file, so the engine apparently takes the size from the DDS header, or at least tolerates a mismatch **[I]**.
We always write the true size in both places.

---

## 3. Observed header values

| field | boss_bog_monster_slide | hesh.png |
|---|---|---|
| KTEX version | 2 | 2 |
| KTEX w x h | 3232 x 3136 | **576 x 864** (stale copy of the original) |
| DDS w x h | 3232 x 3136 | 926 x 1388 |
| DDS dwFlags | 0x81007 | 0x81007 |
| linear size | 10135552 (= 808x784 blocks x 16) | 1288064 (= 232x347 blocks x 16) |
| mipmap count | 1 (payload holds exactly one level) | 1 (exactly one level) |
| reserved1 | "IMAGEMAGICK" | "IMAGEMAGICK" |
| pixel format | FOURCC `DXT5` | FOURCC `DXT5` |
| caps | 0x1000 | 0x1000 |
| file size | 9 + 128 + 10135552 | 9 + 128 + 1288064 |
| alpha | 93% of px alpha=0, 6% opaque, 1% partial | 44% alpha=0, 9% opaque, 48% partial (semi-transparent jelly body) |
| RGB where alpha=0 | ~0 (mean 0.01) | ~0 (mean 0.55) |

Both atlases were written by **ImageMagick** (reserved tag) via the gltools `img2glt` workflow:
PNG → `magick -define dds:compression=dxt5` → original KTEX header prepended **[C-data]** **[C-code]**.
**We have no untouched Klei-encoded `.tex` file**, so we cannot say whether Klei's own atlases use mipmaps, DXT5, or premultiplied alpha.
The user's game files, arriving tomorrow, should settle this. See section 11.

In the bog zip, `build.bin` and `anim.bin` carry Klei-tool timestamps (2020-01-01), while `atlas0.tex` is dated 2022-12-30. So the modder reused Klei's build and anim files and replaced only the atlas **[C-data]**.
All three zip entries are Deflate-compressed.

---

## 4. Pixel formats

* The KTEX v2 header has **no pixel-format enum**. The format lives in the DDS pixel-format block (FourCC or RGB masks) **[C-code]** **[C-data]**.
* **DXT5 / BC3**: the only format we have seen working in shipped mods **[C-data]** **[I: works in game]**.
* DXT1 (BC1) and DXT3 (BC2): standard DDS, and Pillow reads them. Their game support is untested **[I]**.
* **Uncompressed 32-bit BGRA DDS**: RageLeague's `write_ktex` writes this (Pillow's default DDS save). The project README says the tool was never finished, and no mod we have ships such a file. Game support is **unverified**.
  This would make textures lossless at 4x the size, which is worth testing (section 11).
* DX10-header DDS (`"DX10"` FourCC, e.g. Pillow's `pixel_format="BC3"`) is risky. Don't use it. Pillow's `"DXT5"` option writes a classic FourCC header.
* The engine loads plain PNGs as standalone textures from mod paths, e.g. `engine.asset.Texture("DEMOCRATICRACE:assets/ui/opinion_track.png")` **[C-lua]**.
  Whether an anim build can name a PNG material (e.g. `atlas0.png`) is unknown **[I]**. If it can, we skip DXT loss entirely. This is test T4.

### BC3 decoding rules we implemented (and verified)

* Each 16-byte block is 8 bytes of alpha (a0, a1, 48 bits of 3-bit indices, LSB first) followed by 8 bytes of colour (c0 and c1 as RGB565 LE, then 32 bits of 2-bit indices, LSB first, row-major inside the 4x4) **[GK]**.
* Alpha: if `a0 > a1`, the palette is 8 values with 6 interpolated. Otherwise it is 6 values (4 interpolated) plus 0 and 255.
* Colour in BC2/BC3 is always the 4-colour palette `(c0, c1, (2c0+c1)/3, (c0+2c1)/3)`.
  Some drivers decode with the DXT1 rule (3 colours plus black when `c0 <= c1`). In every file here, including the samples and our encodes, no block has `c0 <= c1` with index 3, so both rules give identical pixels **[C-data]**. Our encoder keeps this guarantee: it forces index 0 when `c0 == c1` and swaps endpoints so `c0 >= c1`.
* Expand 565 to 888 by bit replication. Our numpy decoder (`tex_probe.py`) is **bit-identical to Pillow 13's DDS decoder** on all 14 files tested (2 samples plus 12 re-encodes; max |diff| = 0) **[C-data]**.

## 5. Orientation and UVs

* Rows are stored top to bottom (standard DDS). Image origin is top-left, and atlases decode upright **[C-data]**.
* build.bin UVs are normalised to the atlas size, with (0,0) at top-left and v increasing downward. Pixel rect = `(u0*W, v0*H)–(u1*W, v1*H)`. This was checked by drawing every bog build frame rect over the decoded atlas: each rect frames its art exactly (`probe/style_bog_uv_overlay.png`) **[C-data]**. The gltools splice code uses the same mapping **[C-code]**.
* UVs are normalised, so an atlas can be swapped for one of a different resolution without touching build.bin. hesh does exactly this (926x1388 pixels shown in a 575x852-unit quad, about 1.6x supersampling) **[C-data]**.
  In Klei's own bog build, the frame bbox w/h (world units) equals the UV rect size in pixels exactly (1380x1078, 127x197, ...). **Klei authors at 1 build unit = 1 atlas pixel** **[C-data]**.

## 6. Alpha: straight or premultiplied?

* In both atlases, fully transparent pixels have RGB of about 0 **[C-data]**.
* Partially transparent pixels on Klei line art are antialiased black outline edges (RGB 0). That data reads the same under either convention, so it doesn't decide the question **[C-data]**.
* The FX streak symbols in the bog atlas have alpha around 57 with RGB about (190,165,32): 82% of their partially transparent pixels have `max(RGB) > alpha + 8`. That is **straight alpha**. The hesh body also has bright RGB at low alpha **[C-data]**. Both look fine in a published mod, so straight alpha is at least accepted **[I]**.
* Conclusion: **write straight alpha, with RGB = 0 under alpha = 0**.
  Our characters have black outlines on every silhouette. Edge pixels are therefore black under both conventions, so for bodies the choice is close to irrelevant. For soft glows and FX it matters; this is test T3.

## 7. Mipmaps

Neither sample has mipmaps (count 1, no MIPMAPCOUNT flag, payload exactly one level) **[C-data]**.
We emit none by default. If in-game characters drawn at small combat scale shimmer or alias on thin lines, test a mipmapped variant (T5):
flags `|= 0x20000`, `dwCaps |= 0x400008` (COMPLEX|MIPMAP), with each level appended. Whether the engine uses extra levels is unknown **[I]**.

**Implemented (r5), off by default:** `"export": {"mips": 0}` in character.json (0 = full chain down to 4 px,
N = N levels) or `KTex.from_image(..., mips=N)`. Levels are 2x2 box-filtered in premultiplied alpha and each
is DXT5-encoded; the header gets MIPMAPCOUNT and COMPLEX|MIPMAP; `decode()` still reads level 0. For T5,
pack the same character twice (e.g. `-o out/saela_mip.zip` after setting `mips: 0`) and compare at combat zoom.
Context: Saela's body art is 2 texels per build unit (Klei's Drusk is 1), so at roughly 0.5 screen px per unit
a single-level atlas is minified ~4x; if that shimmers, either ship mips (if T5 shows they are read) or drop the
combat build to `texture_scale` 1–1.5 and keep the dense art for the dialog build (`characters/saela_dialog`).

## 8. Size constraints

* Width and height do **not** need to be powers of two. Klei's own atlases measured 3232x3136 and 576x864 (from the KTEX headers), both multiples of 32 **[C-data]**. Klei's packer appears to round the atlas up to a multiple of 16 or 32 (575x852 content became a 576x864 atlas) **[I]**.
* hesh's DDS is 926 wide, not a multiple of 4, and still ships **[C-data]**. That suggests the engine (likely OpenGL) tolerates it **[I]**. We always pad to **multiples of 4**. D3D needs this for BCn, and it's free.
* The largest size seen is 3232. We cap at **4096 x 4096**. Spill to `atlas1.tex`, `atlas2.tex`, ... when needed: build.bin has a materials list and a per-frame material index **[C-code]**, though no multi-atlas sample has been seen **[I]**.

## 9. Encoding: approaches and round-trip results

We can't ship an uncompressed format until T2 passes, so we need a good BC3 encoder. Back-ends tried (`probe/ktex_codec.py`).
All of them write **our own KTEX and DDS headers** and only take block data from the encoder:

| back-end | how | notes |
|---|---|---|
| `pillow` | `Image.save(buf, "DDS", pixel_format="DXT5")`, drop its 128-byte header | Pillow 13 can encode BC1/BC2/BC3. Its header writes a wrong linear size `(w+3)*4` and mip count 0, so we discard it |
| `magick` | `convert in.png -define dds:compression=dxt5 -define dds:mipmaps=0 dds:out` | the same tool family that made the shipped samples |
| `magick-cluster` | plus `-define dds:cluster-fit=true -define dds:weight-by-alpha=true` | slower, best quality |
| `numpy` | our own BC3 encoder: alpha-weighted PCA endpoints, exhaustive 4-colour index pick, one least-squares refinement, best of the 8-value and 6-value alpha modes per block | no external tool, 3232x3136 in 8.6 s |

Metrics: PSNR on RGB over pixels with alpha > 0; PSNR on alpha; PSNR after compositing over mid-grey (what a viewer sees); max abs errors; 99.9th percentile composited error.

**A. True first encode of non-DXT art** (`probe/synth_test.png`, 1024², an SVG cel-art test: black-outlined flat fills, hard shadow shapes, eye, hatching, gradient box, soft radial glow, ±3 paper grain):

| back-end | PSNR rgb | PSNR alpha | PSNR composited | max err rgb / alpha | p99.9 composited |
|---|---|---|---|---|---|
| pillow | 34.12 | 46.56 | 41.65 | 170 / 51 | 20.7 |
| magick | 34.76 | 58.23 | 43.35 | 170 / 23 | 16.0 |
| magick-cluster | 38.18 | 58.23 | **45.36** | 148 / 23 | **13.0** |
| numpy (ours) | **40.01** | 58.23 | 44.73 | **118** / 23 | **13.0** |

Visual check at 3x zoom (`probe/enc_compare_synth.png`, `probe/enc_compare_glow.png`): pillow shows visible block artefacts where the blue iris meets its black line. magick-cluster and numpy are indistinguishable from the source.
The large max errors are on pixels with very low alpha, which barely show.

**B. Re-encoding the decoded samples** (decode → re-encode → decode → compare with the first decode. A perfect encoder could reach lossless, since every block is already representable):

| sample | back-end | PSNR rgb | PSNR alpha | PSNR composited | max err rgb / alpha |
|---|---|---|---|---|---|
| bog 3232x3136 | pillow | 49.36 | 38.63 | 44.61 | 60 / 51 |
| | magick | 58.72 | inf | 74.41 | 34 / 0 |
| | magick-cluster | 64.08 | inf | **83.47** | 25 / 0 |
| | numpy | 57.78 | inf | 69.18 | **4** / 0 |
| hesh 926x1388 | pillow | 40.10 | 36.69 | 43.18 | 255 / 51 |
| | magick | 48.30 | inf | 54.68 | 29 / 0 |
| | magick-cluster | **74.28** | inf | **78.84** | **2** / 0 |
| | numpy | 42.71 | inf | 47.23 | 33 / 0 |

**Decision**
1. Primary: **ImageMagick cluster-fit** (`convert` 6.9.12 is installed). Take only the blocks and write our own headers. This is the same encoder family as the known-working files, and the best composited quality.
2. Fallback: **our numpy encoder**. Pure Python/numpy, deterministic, near cluster-fit on new art. Use it where `convert` is missing.
3. **Never** use Pillow's encoder. Its alpha error reaches 51/255 and alpha is where our silhouettes live.
4. Before encoding: premultiply nothing, zero RGB where alpha = 0, pad to multiples of 4 by replicating edges, and keep at least 4 px of transparent margin around each part (section 10). That way no block mixes two parts.

**Implemented in `tools/griftanim`** (`griftanim.tex`, `griftanim.dxt`, 2026-11-26):

* `KTex.from_bytes(b).to_bytes() == b` for both samples.
* The numpy decoder is bit-identical to Pillow's.
* `encoder="auto"` picks ImageMagick cluster fit, piped through stdin/stdout with no temp files, and falls back to the numpy encoder.
* The numpy encoder now has an exact fast path for uniform blocks and two least-squares refinements.
  * 2048² detailed art: 1.7 s at 44.5 dB (ImageMagick: 3.1 s, 44.9 dB).
  * hesh re-encode: 47.5 dB (ImageMagick: 78.8 dB).
  * bog re-encode: 69.2 dB (ImageMagick: 83.5 dB).
  * Alpha is exact on both samples.
* Every BC3 stream, ImageMagick's included, goes through `make_dxt1_rule_safe`. It swaps endpoints to keep c0 > c1 and zeroes the indices when c0 == c1, so DXT1-rule decoders show the same pixels.

A minimal header writer (the reference is `ktex_codec.py`):

```python
def ktex_bytes(w, h, bc3_blocks: bytes) -> bytes:
    import struct
    nblk = ((w + 3) // 4) * ((h + 3) // 4)
    assert len(bc3_blocks) == nblk * 16
    dds = b"DDS " + struct.pack("<7I", 124, 0x81007, h, w, nblk * 16, 0, 1) + b"\0" * 44
    dds += struct.pack("<2I4s5I", 32, 0x4, b"DXT5", 0, 0, 0, 0, 0)
    dds += struct.pack("<5I", 0x1000, 0, 0, 0, 0)
    return b"KTEX" + struct.pack("<BHH", 2, w, h) + dds + bc3_blocks
```

### What DXT5 does to our art (drawing rules that follow from it)

* A 4x4 block holds 2 colour endpoints plus 2 blends. Black line plus one flat fill gives near-lossless blocks. **Three or more distinct colours inside 4 px** (a tiny multicolour eye highlight touching a line and an iris) will smear. Keep sub-features at 4 px or more, and eye highlights at 5 px or more, at export scale.
* RGB565 has 32 levels for red and blue and 64 for green. Wide, smooth gradients band. Klei's paper grain (section 3 of ART_STYLE) hides this. Keep the grain, and avoid large soft gradients.
* Alpha keeps 8 levels per block between its endpoints and is very good on hard silhouettes plus a 1 px antialias ring.

## 10. Atlas packing conventions seen in a Klei build (boss_drusk_slide)

* Frame rects are packed **edge to edge**. Gaps between neighbouring rects were 0, 4 or 7 px, with all rect edges on integer pixels. Rects are not aligned to the 4x4 block grid **[C-data]**.
* Inside each rect there is about **4 px of fully transparent margin** on every side. Measured on all 4 non-blank rects: drusk1_colour and drusk1_glow have 4/4/4/4. FX streaks have 11/4/4/4 because their tails fade out **[C-data]**. The packer therefore pads trimmed art by 4 px **[I]**. This also isolates DXT blocks and bilinear filtering between parts. **We copy this: trim to alpha bounds, add 4 px, pack tight.**
* Rect size in pixels equals the build frame bbox w/h (1 unit = 1 px), and bbox x/y place the rect centre relative to the symbol origin. The centre convention comes from gltools' pivot maths **[C-code]**, and sibling doc `FORMAT.md` reports test renders that agree with it.
* Large frames come first, in a MaxRects-like placement **[I]**. The modder blanked unused rects (20 of 24 are empty), which is why the shipped atlas is 93% transparent.
* Build symbols can carry a **colour channel**. This build uses `colour` and `glow`: the same figure exists as a full-colour layer and a "glow" layer (black line art plus saturated yellow-green lit panels, everything else transparent) at identical bbox/UV size **[C-data]**.
  Lua configures the glow channel with a colour, bloom and threshold, e.g. `battle_preview_glow = { colour = 0xF2FE79FF, bloom = 0.12, threshold = 0.02 }` for this Drusk build in GriftlandsExpanded, and `glow = { colour = 0x11FFFEFF, bloom = 0.15, threshold = 0.02 }` in a DemocraticRace `CreatePersonBuild` **[C-lua]**.
  How the colour combines with the texels is **[I]** (tint-multiply is most likely). The glow layer is straight alpha with soft edges, so it is the case where premultiplication matters (T3).

## 11. In-game tests to run once the game and the user's files are available

| id | test | settles |
|---|---|---|
| T0 | Decode one untouched Klei `.tex` from the game data with `tex_probe.py info` | Klei's real pixel format, mipmaps, premultiplication, KTEX dims |
| T1 | Ship a test build with our KTEX (DXT5, our headers, zero reserved) | the core claim that the engine loads our files |
| T2 | Same atlas as uncompressed BGRA DDS (`DDPF_RGB|ALPHAPIXELS`, 32 bpp, masks R=0xFF0000 G=0xFF00 B=0xFF A=0xFF000000) | lossless path possible? |
| T3 | Soft radial glow, straight alpha vs premultiplied, over a bright background | blend mode; halo or dark fringe |
| T4 | Material named `atlas0.png` holding a PNG inside the zip | skip DXT entirely? |
| T5 | Mipmapped DXT5 (`export.mips: 0`) vs single level at combat zoom | shimmer on thin lines; whether the engine reads extra levels |
| T6 | KTEX header dims deliberately different from DDS | confirms the hesh observation |
| T7 | Atlas 4096 wide vs 4100 wide | upper limit |

## 12. Credits

Format knowledge comes from **instant-noodles/gltools** (MIT) and **RageLeague/GriftlandsAnimConversion** (MIT).
The latter's format notes come from Klei developer "Kevin" on the Griftlands Discord.
No code from either project is included or executed. Our probe and encoder are independent implementations.
