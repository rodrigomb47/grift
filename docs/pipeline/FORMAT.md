# Griftlands animation banks: `build.bin` (BILD v10) and `anim.bin` (ANIM v7)

Byte-level specification for the files inside a Griftlands animation zip
(`anim.bin` + `build.bin` + `atlas0.tex`). This is the document our writer is
built from. Last validated 2026-11-26 against two real anim zips (see section 1).

**Evidence labels** used on every claim:

| Label | Meaning |
|---|---|
| **CONFIRMED** | Two things agree: the reference code read below, and our own parse of real sample bytes. Most of these also pass the byte-exact round trip in section 1.3. |
| **INFERRED** | Consistent with the samples and the references but not proven, e.g. runtime behaviour we can't observe without the game. |
| **OPEN** | Unknown. Needs the game's Lua scripts or an in-game test. Listed again in section 12. |

---

## 0. TL;DR for the writer

* Both files are little-endian streams of `u32`, `f32` and length-prefixed strings,
  with **no alignment, padding, terminators, or checksums** (CONFIRMED).
* Names are referenced by a 32-bit **sdbm hash of the lower-cased string**. Each
  file ends with a `(hash, original string)` table listing every name it
  references (CONFIRMED, 33/33 sample entries match).
* `build.bin` = symbols, each holding frames. Each frame is an **axis-aligned
  rectangle**: a centre `(x, y)` and size `(w, h)` in symbol space, plus a UV
  rectangle in a material/atlas. There are no meshes and no vertex lists (CONFIRMED).
* `anim.bin` = named anims → frames → elements. Each element has:
  * symbol hash, symbol frame number, and layer ("folder") hash;
  * a **colour transform** of 4 multiply floats and 4 add floats, stored in
    **A,B,G,R order**;
  * a **2×3 affine matrix**, Flash convention: `x' = a·x + c·y + tx`, `y' = b·x + d·y + ty`;
  * `tz` = the element's index in the frame list.

  All CONFIRMED.
* Coordinate space is **y-down** (+y = screen down). Units are build pixels.
  Klei authors at 1 unit = 1 atlas texel, but UVs are normalised, so the texture
  can be any resolution (CONFIRMED with the hesh sample).
* Frame rate is a per-anim float, `30.0` in every sample anim. Build-frame
  `duration` counts anim frames (CONFIRMED).
* Not in the format: per-anim facing, sound/timeline events, bones, meshes
  (CONFIRMED by byte coverage). Facing is a runtime x-flip
  (`AnimController:SetXFlip`, INFERRED from mod Lua).

---

## 1. Sources and evidence

### 1.1 Reference implementations (read, not executed, not copied)

* **RageLeague / GriftlandsAnimConversion** (MIT): `source/model/ganim_format.py`,
  `ganim_io.py`, `image_format.py`, plus the diagrams `info/format_structure.png`,
  `build_data.png`, `anim_data.png`, `color_info.png`. The format description in
  `format_structure.png` is a comment block reportedly provided by a Klei developer.
* **instant-noodles / gltools** (MIT): `src/glbin.py` (bin → Spriter SCML),
  `gldc.py`, `glutil.py`, `gltex.py`, `img2glt.py` (img2glt by Fymir27).

Credit: our understanding of the layout comes from those projects. Our probe
code and this document are an independent implementation and write-up.

### 1.2 Samples

| Sample | Origin | Notes |
|---|---|---|
| `boss_bog_monster_slide.zip` (DemocraticRace mod) | **Klei-authored bins**. The build name is `boss_drusk_slide`; GriftlandsExpanded's `sal_boss_3_mod.lua` uses `battle_preview_anim = "anim/boss_drusk_slide.zip"` for the Drusk boss. The atlas was **re-encoded by the modder** (recolour; DDS header tag `IMAGEMAGICK`, zip date 2022 versus 2020 for the bins; several regions blanked to alpha 0). | 8 symbols, 35 build frames, 8 anims, 330 frames, 687 elements. Uses nested anims, shear, mirroring, tints, alpha fades, blank frames, multi-duration frames. |
| `hesh.png.zip` (DemocraticRace mod) | **Klei-authored bins** (build name `beast_dial`, Flash layer `Layer 37`) with a **modder-replaced atlas**. The KTEX header still says 576×864; the DDS inside is 926×1388. | 1 symbol, 1 frame, 5 dialog anims, 21 frames, 21 elements. |

### 1.3 Validation performed

These are temporary probe scripts in the session scratchpad,
`/tmp/claude-0/-home-user-grift/59374667-7eae-525c-9e43-14c861321c34/scratchpad/probe/`.
They are not part of the repo.

| Check | Result |
|---|---|
| `parse_probe.py`: parse every byte, report leftovers | **0 leftover bytes** in all four files: hesh build 137/137, hesh anim 2191/2191, bog build 1888/1888, bog anim 56612/56612. JSON dumps: `hesh_build.json`, `hesh_anim.json`, `bog_build.json`, `bog_anim.json`. |
| `fmt_roundtrip.py`: parse, re-serialize with the field order in this spec, compare bytes | **Byte-identical for all four files.** |
| Synthetic bank written from this spec alone (Appendix A) | Parses with 0 leftover. |
| Header counters | `build.total_frames` = sum of symbol frame-entry counts (1; 35). `anim.total_frames` = sum of anim frame counts (21; 330). `anim.total_element_refs` = sum of all elements (21; 687). All CONFIRMED. |
| Hash function: 8 candidates tried | Only `sdbm(lowercase(s))` matches all 33 table entries. Case-sensitive sdbm fails on `Layer_2`…`Layer_9` and `Layer 37`. |
| Cross references | Every symbol/folder/channel hash used is present in its file's table. No unused table entries. Every element frame resolves (section 5.2). |
| Matrix convention (`fmt_verify_render.py`, `fmt_inset_probe.py`) | Union of transformed quads vs the stored frame bbox. Flash order: median centre error 0.04 / 0.2 units. Transposed order: height errors up to 530 units and y-centre median 99 on the non-trivial frames. **Flash order wins.** |
| Visual render (`fmt_render_*.png`) | Both samples render upright and coherent with y-down + Flash matrix + centre-based quads. Bog nested anims compose correctly. |
| Library implementation (`tools/griftanim`, 2026-11-26) | `Build`/`AnimFile` `from_bytes` → `to_bytes` is **byte-identical** for all four files; so are the zip re-save and the unpack → JSON → pack round trip (atlas bytes included). The renderer reproduces the same coherent images, and for bog `pre`/`idle` every stored frame bbox equals the padded-quad union (centre within 0.25 units). Tests: `tools/griftanim/tests`. No discrepancy with this spec was found. |

---

## 2. Container: the anim `.zip`

* A plain zip (deflate in both samples) with entries at the **zip root**:
  `anim.bin`, `build.bin`, `atlas0.tex`. Entry order differs between the samples,
  so order is irrelevant (CONFIRMED). No directories, no other files.
* Lua refers to zips by path. Game files use `"anim/<name>.zip"`; mod files use
  `"<MODALIAS>:assets/anim/<name>.zip"`, e.g.
  `"DEMOCRATICRACE:assets/anim/hesh.png.zip"` (CONFIRMED from mod Lua). The zip
  file name is arbitrary; `hesh.png.zip` works.
* `build.bin` lists its material files by name (`atlas0.tex`). These resolve
  relative to the zip root (INFERRED; RageLeague loads them from the same folder).
* A zip may hold only one of the two bins:
  * RageLeague's reader treats each as optional (CONFIRMED in code).
  * The Drusk Ancient def in GriftlandsExpanded (`sal_boss_3_mod.lua`), which
    references vanilla assets, separates `combat_anims = {"anim/med_combat_drusk_01.zip"}`
    (anims) from `build = "drusk_01"` (art).

  So anim-only banks shared across builds are likely (INFERRED, OPEN until we see game files).

---

## 3. Primitive encodings

| Type | Encoding | Status |
|---|---|---|
| `u32` | 4 bytes, little-endian, unsigned | CONFIRMED |
| `f32` | IEEE-754 binary32, little-endian. Samples contain no NaN, Inf or -0.0. | CONFIRMED |
| `bool32` | `u32`: 0 = false, 1 = true. Only 0 occurs in the samples; RageLeague writes 1 for true. | CONFIRMED (0) / INFERRED (1) |
| `lstr` | `u32 byte_length` followed by that many bytes. **No NUL terminator, no padding.** Samples are ASCII only; UTF-8 assumed by both references. | CONFIRMED (ASCII) |
| `hash32` | `u32` = `klei_hash(name)` below. `klei_hash("") == 0`. | CONFIRMED |
| magic | 4 raw ASCII bytes, `BILD` or `ANIM` (not length-prefixed) | CONFIRMED |

There is no alignment anywhere. For example, hesh `anim.bin` has the frame rate
at offset 49 (CONFIRMED).

### 3.1 The name hash

```python
def klei_hash(name: str) -> int:
    """sdbm over the lower-cased name, 32-bit wrap. Stored strings keep their case."""
    h = 0
    for ch in name.lower():
        h = (ord(ch) + (h << 6) + (h << 16) - h) & 0xFFFFFFFF
    return h
```

Test vectors. Those marked "sample" appear in the sample tables; the rest are computed:

| String | Hash | |
|---|---|---|
| `""` | `0x00000000` | sample |
| `"1"` | `0x00000031` | sample |
| `"chest"` | `0x5D5CC5A1` | sample |
| `"glow"` | `0xEDDBA30D` | sample |
| `"colour"` | `0xDEA4B38C` | sample |
| `"Layer_2"` and `"layer_2"` | `0x6F58B924` | sample (stored as `Layer_2`) |
| `"drusk1"` | `0x6541C3D2` | sample |
| `"head"` | `0x18E203C0` | computed |
| `"torso"` | `0x2C259373` | computed |
| `"character"` | `0xDC6335E9` | computed |
| `"idle"` | `0x46F5C7B4` | computed |

Notes:

* The hash covers the lower-cased string, but the table stores the original case
  (e.g. `Layer_2`) (CONFIRMED).
* For non-ASCII input it is unknown whether the hash runs per byte or per code
  point (OPEN). **Restrict all names to ASCII** `[A-Za-z0-9_ -]`. Our `klei_hash`
  hashes the **UTF-8 bytes with ASCII-only lower-casing**, which is what a C++ engine
  calling `tolower` per byte in the "C" locale would compute (INFERRED; identical to the
  old code-point version for every ASCII name). `validate` makes any non-ASCII name an
  **error**: symbol, layer, anim, colour channel, build name and material.
* Hash collisions are possible. A writer must reject two different names with
  the same hash inside one bank (INFERRED necessity).

---

## 4. `build.bin` (magic `BILD`, version 10)

### 4.1 Layout

```
offset size  field
0      4     magic            = "BILD"
4      4     version   u32    = 10
8      4     num_symbols u32
12     4     total_frames u32 = sum over symbols of num_frames (entry count, not timeline length)
16     4+n   build_name lstr
...    4     num_materials u32
             repeat num_materials:  material_name lstr     e.g. "atlas0.tex"
...    4     num_sdf_materials u32                          (0 in all samples)
             repeat num_sdf_materials: sdf_material_name lstr
             repeat num_symbols:                            (sorted by symbol hash ascending)
               4   symbol_hash          hash32
               4   colour_channel_hash  hash32              (0 = "" = no channel)
               4   looping              bool32              (0 in all samples)
               4   num_frames           u32
               repeat num_frames:  (44 bytes each)
                 4  frame_num    u32    first anim-frame this image covers
                 4  duration     u32    number of anim frames covered (>=1)
                 4  image_index  u32    material index; 0xFFFFFFFF = blank frame
                 4  x            f32    centre x of the image rect in symbol space
                 4  y            f32    centre y (y-down)
                 4  w            f32    width  in build units (pixels)
                 4  h            f32    height in build units
                 4  u0           f32    left   edge in material, 0..1
                 4  v0           f32    top    edge in material, 0..1 (0 = top row)
                 4  u1           f32    right  edge
                 4  v1           f32    bottom edge
...    4     num_hashed_strings u32
             repeat:  hash hash32, string lstr
EOF (no trailer)
```

Header: CONFIRMED (both samples, round trip). The `num_sdf_materials` loop body is
CONFIRMED only as RageLeague's code; both samples have 0 entries, so the string
loop is never exercised. gltools reads this word as a single `flag` instead. The
two agree when it is 0. **Writer: always write 0.**

### 4.2 Field semantics

| Field | Semantics | Status |
|---|---|---|
| `version` | Must be 10. RageLeague accepts exactly 10; gltools accepts ≥ 10. The diagram's comment `#BUILD format 9` is stale. | CONFIRMED value |
| `build_name` | Internal name. Lua refers to builds by **registry key** (e.g. `cognitive_hesh_build` → `CreateCreatureBuild{dialog_build = "...hesh.png.zip"}`), not by this string. The hesh mod ships a `build_name` (`beast_dial`) that matches nothing in its Lua. Use a unique, mod-prefixed name anyway in case of global collisions. | INFERRED |
| `materials[]` | Texture file names, relative to the zip. Both samples: `["atlas0.tex"]`. More atlases would presumably be `atlas1.tex`, … | CONFIRMED (one) / INFERRED (several) |
| `sdf_materials[]` | Purpose unknown (signed-distance-field textures?). Always empty. | OPEN, write 0 |
| `symbol_hash` | `klei_hash(symbol_name)`. Anim elements reference symbols by this hash. | CONFIRMED |
| symbol order | **Ascending unsigned hash** in the Klei bog build (8 symbols: `0x31 < 0x32 < 0x13FA8119 < … < 0xCAD89A58`). Probably binary-searched at runtime. **Writer must sort.** | CONFIRMED order / INFERRED necessity |
| `colour_channel_hash` | Names a runtime tint/glow group. Bog: `drusk*_glow` → `"glow"`, `drusk*_colour` → `"colour"`, fx → `""`. Lua evidence: `CreatePersonBuild{ colours = { base_glove = 0x312926ff }, glow = { colour = ..., bloom = ..., threshold = ... } }`, and Drusk's `battle_preview_glow = { colour = 0xF2FE79FF, ... }`. The glow-channel art in the atlas is exactly the yellow-green lights. CharacterDefs also carry `skin_colour` and `hair_colour`; their channel names are OPEN. | CONFIRMED field / INFERRED meaning |
| `looping` (symbol) | Probably whether the symbol's own timeline wraps. Always 0. | OPEN, write 0 |
| `frame_num`, `duration` | The symbol is a timeline of images. Entry *i* covers anim-frame numbers `[frame_num, frame_num + duration)`. Entries are contiguous: `frame_num[i+1] = frame_num[i] + duration[i]`, first = 0, no gaps (all samples). An element's `symbol_frame` *f* selects the entry whose span contains *f*. 24 bog elements reference a number inside a span rather than at its start, e.g. `bolt_b` frame 5 → entry `frame_num 4, duration 2`. | CONFIRMED |
| `image_index` | Index into `materials[]`. **`0xFFFFFFFF` marks a blank (invisible) entry**, which then has `x = y = w = h = u0 = v0 = u1 = v1 = 0` (11 such entries in bog). | CONFIRMED |
| `x, y` | **Centre of the image rectangle** in the symbol's local space, y-down. The rectangle spans `[x - w/2, x + w/2] × [y - h/2, y + h/2]`. In Spriter pivot terms (fraction from left, fraction from bottom): `pivot_x = 0.5 - x/w`, `pivot_y = 0.5 + y/h` (gltools); inversely `x = (0.5 - pivot_x)·w`, `y = (pivot_y - 0.5)·h`. | CONFIRMED (gltools + renders) |
| `w, h` | Displayed size in build units. Independent of texture resolution (hesh draws at 575×852 from a 926×1388 texture). Klei data is 1:1 with atlas texels: for all 24 non-blank bog frames, `(u1-u0)·3232 == w` and `(v1-v0)·3136 == h` exactly. | CONFIRMED |
| `u0, v0, u1, v1` | Normalised texture rectangle, `u0<u1`, `v0<v1`, v = 0 at the **top** row (DDS row order). Klei UV edges fall on exact texel boundaries (max misalignment 0.0001 px) with no half-texel inset. No rotated-in-atlas flag exists. | CONFIRMED |
| hashed strings | Exactly the set of names used by this file: every symbol name plus every colour-channel name, including `""` → 0 whenever a symbol has no channel. Table order looks arbitrary: not sorted by hash, string or first use. Treat it as a lookup set. | CONFIRMED set / INFERRED order irrelevant |

### 4.3 Klei packing conventions (useful, not required)

* Klei pads each image with **4 px of transparent border** inside its region:
  margins (L,T,R,B) are (4,4,4,4) on `drusk1_*`. On symbols `1` and `2` they are
  (11,4,4,4), because the source art itself had extra transparency. The `w, h`
  values include this pad. That is why anim frame bboxes are about 8 units
  smaller than the quads (section 5.8) (CONFIRMED in bog).
* Atlases in both samples are DXT5 DDS, 1 mip level, written by ImageMagick
  (re-encoded by modders). See Appendix B.

---

## 5. `anim.bin` (magic `ANIM`, version 7)

### 5.1 Layout

```
offset size  field
0      4     magic                    = "ANIM"
4      4     version u32              = 7
8      4     total_element_refs u32   = sum of num_elements over every frame of every anim
12     4     total_frames u32         = sum of num_frames over every anim
16     4     num_anims u32
             repeat num_anims:
               4+n  name          lstr   e.g. "idle"
               4+n  root_symbol   lstr   e.g. "character" (plain string, NOT hashed)
               4    frame_rate    f32    30.0 in every sample anim
               4    looping       bool32 0 in every sample anim (even "idle")
               4    num_frames    u32
               repeat num_frames:
                 4  x   f32   frame bounding box centre x
                 4  y   f32   frame bounding box centre y
                 4  w   f32   bbox width   (0 if nothing visible)
                 4  h   f32   bbox height
                 4  num_elements u32          (0 allowed)
                 repeat num_elements:  (72 bytes each)
                   4  symbol_hash   hash32  build symbol, or a nested anim's name (5.7)
                   4  symbol_frame  u32     frame number inside the symbol's timeline
                   4  folder_hash   hash32  Flash layer name ("folder"/"layername")
                   4  mult_a  f32 \
                   4  mult_b  f32  | colour multiply, stored A,B,G,R
                   4  mult_g  f32  |
                   4  mult_r  f32 /
                   4  add_a   f32 \
                   4  add_b   f32  | colour add, stored A,B,G,R (0..1 = 0..255)
                   4  add_g   f32  |
                   4  add_r   f32 /
                   4  a   f32 \
                   4  b   f32  | 2x3 affine, Flash order
                   4  c   f32  |  x' = a*x + c*y + tx
                   4  d   f32  |  y' = b*x + d*y + ty
                   4  tx  f32  |
                   4  ty  f32 /
                   4  tz  f32     = element index in this frame (0,1,2,...)
...    4     num_hashed_strings u32
             repeat:  hash hash32, string lstr
EOF (no trailer)
```

The whole layout is CONFIRMED: both samples, byte-exact round trip, header
counters match. Field names come from the Klei comment block in
`format_structure.png`. That diagram **omits the 8 colour floats**, but
RageLeague's `color_info.png` / `ganim_io.py` and gltools' element struct both
place them right after `folder_hash`. The bytes agree.

### 5.2 Field semantics

| Field | Semantics | Status |
|---|---|---|
| `version` | Must be 7. The diagram's comment `#ANIM format 5` is stale. | CONFIRMED value |
| `total_element_refs`, `total_frames` | Exact totals as described. Probably used for pre-allocation, so **must be exact**. | CONFIRMED values / INFERRED necessity |
| `name` | The anim name that Lua plays and queries: `PlayAnim("emerge")`, `AnimController:GetAnimInfo(anim)`. **No facing suffix** is required by the format. Names seen in samples: `pre`, `idle`, `pre_fx`, `idle_fx`, `fx`, `fx copy` (spaces allowed), `drusk1`, `drusk2`, `idle_neutral`, `portrait_neutral`, `idle_angry`, `portrait_angry`, `idle_side`. File order is arbitrary (not sorted). | CONFIRMED |
| `root_symbol` | Name of the Flash library symbol the anim was exported from. Every top-level anim in both samples uses `"character"`; nested anims use their own name (`drusk1` → root `drusk1`, `fx` → `fx`). Not hashed and not in the hash table. Runtime use unknown. **Writer: `"character"` for top-level anims, `root == name` for nested ones.** | CONFIRMED values / OPEN purpose |
| `frame_rate` | Frames per second. `30.0` in all 13 sample anims. Duration = `num_frames / frame_rate` (e.g. bog `idle` = 100 frames = 3.333 s). | CONFIRMED |
| `looping` | 0 everywhere, even for idles the game obviously loops, so looping is chosen at play time by Lua. Write 0 for parity. | CONFIRMED value / INFERRED meaning |
| frame bbox `x,y,w,h` | Centre and size, in root space, of the frame's visible content. Klei computes it from *content* bounds: unpadded and transformed. Nested anims contribute their own bboxes (bog `pre` bbox = `drusk1` bbox moved by the element's `tx, ty`, exactly). Frames with no visible element have `0,0,0,0`: 46 bog frames, 20 with no elements and 26 whose elements all hit blank build entries. Probably used for culling and hit/bounds queries. **Writer: write the union of the transformed quads** (optionally inset by the pad); exactness is not required. | CONFIRMED (computation, approx.) / INFERRED (use) |
| `symbol_hash` | Hash of a build symbol name, **or** of an anim name in the same file (nested anim, 5.7). | CONFIRMED |
| `symbol_frame` | Frame number in the symbol's timeline (4.2 `frame_num`/`duration`), not a list index. For nested anims it is a frame index into that anim. | CONFIRMED (build symbols) / INFERRED (nested anim > 0; samples only use 0) |
| `folder_hash` | Hash of the Flash **layer** name the element sits on (`Layer 37`, `Layer_2`, …; for nested anims the authors named layers `drusk1`, `1`, `3`). Several elements in one frame may share a layer (27 bog frames do). Probably used by runtime layer hide/show APIs, as in Don't Starve. **Writer: give each body part its own layer name, e.g. the symbol name.** | CONFIRMED field / INFERRED use |
| `mult_*` | Multiplicative colour, 0..1, order **A,B,G,R**. Klei XML stores percent; RageLeague divides by 100. | CONFIRMED (see 5.3) |
| `add_*` | Additive colour, 0..1 (= value/255), order **A,B,G,R**. | CONFIRMED (see 5.3) |
| `a,b,c,d,tx,ty` | Affine transform from the symbol's local space to the parent (anim root, or the enclosing nested anim). Full affine is used in Klei data: non-uniform scale (0.16…4.38), shear (`b=0, c=±1.75`), and mirroring (211 of 687 bog elements have det < 0). | CONFIRMED (see 5.4) |
| `tz` | Equals the element's index in the frame's element list (708/708 elements). | CONFIRMED |
| element order / draw order | **Element 0 is the front-most** (drawn last); higher index = further back. Evidence: gltools assigns Spriter `z_index = num_elements - i` (first = top); Flash JSFL exporters list layers top-down, and the Klei XML in `anim_data.png` numbers `depth` 1..n in list order; in Klei's bog `fx` anim `Layer_3` is listed before `Layer_2` (supports it), while `idle_fx` is non-monotonic (no help). Our render of `drusk1` cannot separate the two orders: its glow and colour layers share linework. Klei data always has `tz == index`, so "sorted by tz" and "list order" cannot be told apart either. **Because every character we bake depends on this, it is a switch, not a constant** (section 5.2.1). | INFERRED (strong) |
| hashed strings | Exactly the set of element symbol names (including nested anim names used as symbols) plus folder names. Anim names and root symbols are **not** included unless also used as a symbol or folder. Order arbitrary. | CONFIRMED |

#### 5.2.1 Draw order is switchable until it is CONFIRMED

If the engine drew element 0 at the back, every character would render inside out (face under the
skull, sash behind the hips). So the convention is one setting, used consistently by every tool:

| Where | Setting |
|---|---|
| character source | `"export": {"element_order": "front_first"}` (default) or `"back_first"`: the baker writes each frame's list reversed; `tz` is always the new index |
| `griftanim pack characters/<id>` | `--element-order back_first` overrides it; `--build-name` gives the variant its own build name |
| `griftanim render` | `--element-order back_first` draws a bank under the other convention |
| `griftanim reorder IN.zip OUT.zip` | reverses every frame of an existing bank (bboxes unchanged, `tz` re-derived) |
| `griftanim order-probe BANK` | reads a *proven* bank (e.g. the user's Hyacine/Narmaya humanoids): counts frames where face features (eye/mouth/brow…) overlap the head and reports which side has the lower index |
| verify / previews | `compile` renders the zip with the character's convention and pixel-diffs it against the source rig (which draws by z), so both conventions verify |

The frame bbox (union of quads) does not depend on the order. **To settle it:** run `order-probe` on
the user's banks tomorrow (offline), then load `out/_rigtest_front0.zip` and `out/_rigtest_back0.zip`
in one game session; the one whose labelled face parts sit on top of the head is right. Then set the
default in `griftanim/character.py` (`EXPORT_DEFAULTS`) and relabel this row CONFIRMED.

### 5.3 Colour transform

Per channel, on straight (non-premultiplied) RGBA in 0..1 (Flash ColorTransform
semantics):

```
R' = R*mult_r + add_r     G' = G*mult_g + add_g
B' = B*mult_b + add_b     A' = A*mult_a + add_a      (then clamp 0..1)
```

Evidence for the **A,B,G,R** storage order (CONFIRMED):

* RageLeague's field names (`c_ap, c_bp, c_gp, c_rp`, "note the reverse order")
  and the Klei-side writer snippet in `color_info.png` (`pack('ffff', ap, bp, gp, rp)`).
* Bog `pre_fx` fades 108 elements by changing **only the first stored float**
  (1.0 → 0.9615 → 0.9231 → …, steps of 1/26). That is an alpha fade.
* Bog `idle_fx` stores mult `[1,0,0,0]` and add `[0, 46/255, 222/255, 195/255]`.
  Read as ABGR this is a Flash "100 % tint" to RGB(195,222,46), yellow-green,
  at full alpha. A second tint decodes to RGB(255,167,32), orange. Read as RGBA,
  the alpha would be 0 and the lightning bolts invisible.

Identity transform = mult `1,1,1,1`, add `0,0,0,0`. 386/687 bog elements and
all hesh elements use it.

### 5.4 Matrix and coordinate conventions

* Order: `x' = a·x + c·y + tx`, `y' = b·x + d·y + ty`, i.e. the matrix is
  `[[a, c, tx], [b, d, ty]]` (Adobe Flash `Matrix` convention, referenced by
  RageLeague). CONFIRMED by:
  * gltools: `scale_x = hypot(a, b)`, `scale_y = hypot(c, d)`;
  * bog `pre_fx` mirroring `fx` by negating `a` and `c` (not `a` and `b`);
  * the bbox fit in 1.3 (the transposed order is off by hundreds of units);
  * coherent renders.
* **Space is y-down.** CONFIRMED:
  * gltools negates `ty` when converting to Spriter (y-up);
  * gltools' pivot formula assumes y-down build offsets;
  * texture row 0 (`v0`) maps to `y - h/2`;
  * both samples render upright.
* Composition: `M_world(element) = M_parent · M_element`. The quad corners
  `(x∓w/2, y∓h/2)` from the build frame are transformed by `M_world`.
* Spriter-style decomposition (gltools, y-up, angle CCW in degrees):
  * `pos = (tx, -ty)`
  * `sx = hypot(a, b)`, `sy = hypot(c, d)`
  * `θ = atan2((c/sy - b/sx)/2, (a/sx + d/sy)/2)`
  * when det < 0, one scale is negated

  Inverse (for building matrices from position/angle/scale with y-up angle θ):

  ```
  a =  sx·cosθ    c = sy·sinθ    tx = x_px
  b = -sx·sinθ    d = sy·cosθ    ty = -y_up_px
  ```

  Shear has no Spriter equivalent but is legal in the format.
* **Origin (0,0)** of the root is the character's anchor. Where that anchor sits
  on the body for combat versus dialog anims is OPEN:
  * hesh `idle_neutral` puts the image centre at (12.6, -25.4) (origin near the
    middle of the creature);
  * hesh `idle_side` puts the origin near the bottom;
  * bog `idle` puts it left of the monster (a slide-in preview).

  Must be measured on real `med_combat_*` banks.
* **Units:** build units = authoring pixels. Klei: 1 unit = 1 atlas texel.
  World scaling happens at runtime (e.g. `fight_data.battle_scale = 1.25`,
  `battle_preview_offset = {x=100, y=0}`). The unit → world factor is OPEN.

### 5.5 Timing

* Anim frame *k* is shown at time `k / frame_rate`. Every frame is a full
  keyframe; there is no interpolation data (CONFIRMED). Tweening is baked by the
  exporter: bog streaks move a few units per frame.
* Build symbol timelines advance only via the element's `symbol_frame`, which
  the exporter writes per anim frame (`bolt_b` cycles 0..11 inside `idle_fx`)
  (CONFIRMED).

### 5.6 Folder (layer) hash vs symbol hash

The two are independent namespaces, but the same string may appear as both
(`drusk1`, `drusk2` and `1` are used as both symbol and folder in bog). The
table holds one entry per distinct string (CONFIRMED).

### 5.7 Nested anims (movie clips)

If `symbol_hash` matches **no build symbol** but equals the hash of an **anim
name in the same anim.bin**, the element instances that anim:

* render its frame number `symbol_frame`;
* compose its matrix and (INFERRED) its colour with the child's.

Bog `pre`/`idle` contain exactly two elements, `drusk1` and `drusk2`, each a
one-frame anim whose own elements are the `drusk*_glow` and `drusk*_colour`
build symbols (CONFIRMED in data: 270 elements resolve only this way, and the
parent bbox equals the child bbox moved by `tx, ty`). gltools handles the same
case as a Spriter sub-entity. Whether the lookup uses `name` or `root_symbol`
is OPEN; they are equal in every sample. **Writer: avoid nesting.** Flatten to
build symbols unless we want it deliberately, and if nesting, keep
`name == root_symbol`.

### 5.8 Frame bbox details

hesh shows the relation exactly. The build frame is 575×852 at centre
(0.075, -0.025). The element translates by (12.6, -25.4). The stored bbox is
centre (12.675, -25.425), size 566.85×843.85, i.e. 8.15 units smaller on each
axis (the 4 px pad). In `idle_side` the scale 0.9999847 scales the bbox too
(566.8413). In bog, 179/284 non-empty frames match the padded-quad union within
2 units at the centre. The outliers:

* `fx`, `fx copy`, `pre_fx`: symbols `1`/`2` have asymmetric transparent margins
  (11 px vs 4 px) stretched 4.38×, which shifts the content centre by about 25 units.
* `idle_fx`: 49 frames are off by 2–20 units, consistent with content trimming
  of `bolt_b`/`fx17`. This can't be checked directly because the modder blanked
  those regions in this atlas.
* `idle_fx` frames 75 and 76 are off by about 380 units, an apparent exporter quirk.
  Closer look (griftanim, 2026-11-26): in frames 73–76 two `fx17` elements alternate
  between blank and visible entries. The stored bbox of frame 75 is byte-identical to
  frame 74's, and frame 76's matches frame 75's visible content. So the stored boxes
  lag one frame behind the elements, a one-frame bbox lag in the exporter.
  Content-trimmed rotated `fx17`/`bolt_b` quads explain the smaller 2–20 unit misfits.

**Correction (review, r5):** "stored bbox = quad union minus the pad" holds **only for axis-aligned
frames** (hesh; bog `drusk1`/`drusk2`, 8.4–8.9 units narrower in total). On rotated or scaled FX frames
Klei's box is much **tighter** than the quad union: 57–89 units narrower in `fx`/`pre_fx`, 2.9–97 in
`idle_fx`. It is probably fitted to the visible (alpha) pixels after transformation. Our writer stores
the exact quad union shrunk by the pad (`pad / texture_scale` per side): never smaller than the
content, so it is safe for culling. If the game turns out to place UI from it (health bar, intent
icons), FX-heavy frames would make that UI jump; the fix then is to fit the box to transformed alpha
ink, or to keep FX in their own bank (which Saela now does). INFERRED: which systems read the bbox.

**Stale boxes after editing.** `unpack` records a content fingerprint per frame; `pack` gives every
frame whose elements changed a fresh bbox and `tz = index` (`--bbox changed`, the default; `all` /
`keep` also exist), so an unedited round trip stays byte-identical. `validate` warns when a stored box
cannot belong to its frame (centre outside the quad union, or no overlap); Klei's own bog `idle_fx`
frames 75–76 trip it (the exporter lag above).

CONFIRMED approximate (axis-aligned); Klei's rule for rotated frames is INFERRED.

### 5.9 What anim.bin does NOT contain (vs. Don't Starve)

Each item is CONFIRMED by byte coverage, which leaves no room for hidden fields:

* no per-anim facing byte;
* no per-frame event list (sounds and hit timings live in Lua);
* no bank hash (the root is a plain string);
* no per-element mesh or vertex data;
* no interpolation curves.

---

## 6. Reference rendering model (for our preview renderer)

```
render(anim_name, k, M_parent = I, C_parent = identity):
  A = anims[anim_name]; F = A.frames[min(k, len-1)]
  for e in reversed(F.elements):            # element 0 is front-most
      M = M_parent · [[e.a, e.c, e.tx], [e.b, e.d, e.ty], [0,0,1]]
      C = C_parent ∘ colour(e)               # apply child then parent (INFERRED)
      if e.symbol_hash in build.symbols:
          bf = entry of that symbol with frame_num <= e.symbol_frame < frame_num+duration
          if bf.image_index == 0xFFFFFFFF: continue
          tex = materials[bf.image_index]
          src = tex.crop(u0*W, v0*H, u1*W, v1*H)       # W,H = actual texture size
          quad corners (symbol space): (x-w/2, y-h/2) (x+w/2, y-h/2) (x+w/2, y+h/2) (x-w/2, y+h/2)
          draw src (colour-transformed by C, straight alpha "over") onto M·quad
      elif e.symbol_hash == hash(name of some anim B):
          render(B.name, e.symbol_frame, M, C)
```

This model reproduces both samples: see `fmt_render_bog_idle_0_front0.png` and
`fmt_render_hesh_sheet.png` in the probe dir. For a game-like view, apply the
runtime x-flip (`SetXFlip`) as `diag(-1, 1)` on the root.

---

## 7. Coordinates, units, timing: summary

| Item | Value | Status |
|---|---|---|
| Axis | +x right, **+y down** | CONFIRMED |
| Matrix | `[[a, c, tx], [b, d, ty]]`, column-vector, Flash order | CONFIRMED |
| Quad | centre `(x,y)`, size `(w,h)` from the build frame | CONFIRMED |
| UV | normalised, origin top-left, no inset | CONFIRMED |
| Units | build px; Klei 1 unit = 1 texel; texture resolution free | CONFIRMED |
| Frame rate | per anim `f32`, 30.0 in all samples | CONFIRMED |
| Draw order | element 0 = front | INFERRED (strong) |
| Facing | runtime `AnimController:SetXFlip(bool)` (mod Lua: `SetXFlip(fighter:GetTeamID() == TEAM.RED)`) | INFERRED |
| World scale | runtime (`battle_scale`, preview offsets) | OPEN factor |

---

## 8. How Lua refers to banks, builds and anims (from cloned mods)

This is INFERRED from mod Lua; the game's own scripts arrive tomorrow.

* **Builds** are registered in Lua and referenced by key:

  ```lua
  Content.AddCharacterBuilds{ key = CreateCreatureBuild{
      dialog_build = zip, dialog_anim = zip, combat_anims = { zip, ... }, portrait_anim = zip } }
  ```

  Then `CharacterDef{ build = key }`. A creature build may point every slot at
  one zip (hesh does). `CreatePersonBuild{ file = "anim/..._build.zip",
  colours = {...}, glow = {...} }` is the human-rig variant: art only, anims
  presumably shared.
* **Anim banks:**
  * `combat_anims` is a list of zips searched for anim names. The Drusk Ancient
    mod def uses the vanilla `anim/med_combat_drusk_01.zip` with `build = "drusk_01"`.
  * `battle_preview_anim` is a zip whose `pre`, `idle`, `*_fx` anims drive the
    boss intro slide.
  * `battle_preview_glow` tints that zip's `glow` channel.
* **Anim names** are plain strings matched against `anim.name`:
  * `AnimFighter:PlayAnim("emerge")`, `WaitAnim()`,
    `AnimController:GetAnimInfo(name)` (nil when the name is missing),
    `anim:SetAnimDoneFn(fn)`.
  * Card defs pick an attack anim by name (`anim = "taunt"`, `"stab"`,
    `"attack2"`, `"hero_taunt"`, …).
  * `fight_data.anim_mapping = { logical = "actual" }` remaps names
    (`splat → splort`, `surrender → death`, `riposte → debilitate`,
    `idle → idle2`).
  * Conditions can remap anims (`FIGHTER_REMAP_ANIMS`) and supply
    `pre_anim`/`post_anim` (e.g. `stunned_ground_pre`/`_pst`).
  * Klei name patterns seen: `X_pre` / `X` / `X_pst`, `hit_mid_pst_idle`,
    `defend_pst`, `stunned_pst`, `blast_pre`/`blast_pst`, `attack1..3`,
    `taunt`, `taunt2`, `death`, `emerge`.
  * Dialog anims seen in hesh: `idle_<emotion>`, `portrait_<emotion>`,
    `idle_side`.
  * The full required set for a combat NPC is OPEN (see section 12).
* **No facing in names:** combat facing is `SetXFlip`, not `_left`/`_right` anims.

---

## 9. Per-sample summaries

### 9.1 `hesh.png.zip`

| Item | Value |
|---|---|
| build_name | `beast_dial` |
| materials / sdf | `atlas0.tex` / none |
| symbols | `chest` (channel `""`): 1 entry, 575×852 at centre (0.075, -0.025), UV (0,0)-(0.99826, 0.98611) |
| atlas | KTEX header 576×864; DDS 926×1388 DXT5, 1 mip. UV × header size = w,h exactly. |
| anims (all root `character`, 30 fps, loop 0, 1 element per frame, folder `Layer 37`) | `idle_neutral` 8 frames (0.267 s); `portrait_neutral` 2 (0.067 s); `idle_angry` 8; `portrait_angry` 2; `idle_side` 1 (0.033 s) |
| element values | colour identity; matrix identity except `idle_side` scale 0.9999847; `tx` ∈ [-152.4, 91.65], `ty` ∈ [-342.45, 55.65]; tz = 0 |
| frame bbox | w ∈ [566.84, 566.85], h ∈ [843.84, 843.85]; centre = element centre |
| hash tables | build: `""`, `chest` · anim: `chest`, `Layer 37` |

### 9.2 `boss_bog_monster_slide.zip`

Build `boss_drusk_slide`, 8 symbols (in file order = ascending hash), 35 entries:

| Symbol | Channel | Entries | Timeline length | Blank entries | Size(s) |
|---|---|---|---|---|---|
| `1` | `""` | 1 | 1 | 0 | 351×59 |
| `2` | `""` | 1 | 1 | 0 | 351×59 |
| `drusk1_colour` | `colour` | 1 | 1 | 0 | 1380×1078 |
| `drusk1_glow` | `glow` | 1 | 1 | 0 | 1380×1078 |
| `drusk2_colour` | `colour` | 1 | 1 | 0 | 531×571 |
| `drusk2_glow` | `glow` | 1 | 1 | 0 | 531×571 |
| `fx17` | `""` | 20 | 20 | 8 | 514..996 × 303..547 |
| `bolt_b` | `""` | 9 | 12 | 3 | 127..178 × 197..333 (durations 1–2) |

Atlas: 3232×3136 (KTEX header = DDS size), DXT5, 1 mip. In the shipped (modder-edited)
atlas only `1`, `2`, `drusk1_colour` and `drusk1_glow` have visible texels. Every
`drusk2_*`, `fx17` and `bolt_b` region is fully transparent, so `idle_fx` renders nothing
and the visible body is `drusk1` alone (measured by griftanim). Value ranges:

* build `x` ∈ [-251.64, 503.79], `y` ∈ [-35.09, 65.83];
* `duration` ∈ {1: 32 entries, 2: 3};
* `image_index` ∈ {0: 24, 0xFFFFFFFF: 11}.

Anims (all 30 fps, loop 0):

| Anim | Root | Frames | Duration | Elements (total / max per frame) | Symbols used |
|---|---|---|---|---|---|
| `pre` | character | 35 | 1.167 s | 70 / 2 | nested `drusk1`, `drusk2` |
| `idle` | character | 100 | 3.333 s | 200 / 2 | nested `drusk1`, `drusk2` |
| `pre_fx` | character | 35 | 1.167 s | 130 / 6 (8 empty frames) | `1`, `2`, `bolt_b` |
| `idle_fx` | character | 100 | 3.333 s | 175 / 4 (8 empty frames) | `bolt_b`, `fx17` |
| `fx` | fx | 29 | 0.967 s | 54 / 2 | `1` |
| `fx copy` | fx copy | 29 | 0.967 s | 54 / 2 | `2` |
| `drusk1` | drusk1 | 1 | 0.033 s | 2 / 2 | `drusk1_glow` (layer `1`), `drusk1_colour` (layer `3`) |
| `drusk2` | drusk2 | 1 | 0.033 s | 2 / 2 | `drusk2_glow`, `drusk2_colour` |

Element value ranges:

* `a` ∈ [-4.377, 4.377], `b` ∈ [-0.188, 0.518], `c` ∈ [-1.751, 1.751], `d` ∈ [-0.304, 3.437];
* `tx` ∈ [-524.8, 1021.7], `ty` ∈ [-247.9, 242.3], `tz` ∈ {0..5};
* `symbol_frame` ∈ [0, 19];
* `scale_x` ∈ [0.164, 4.377], `scale_y` ∈ [0.193, 3.855];
* determinant: 476 positive, 211 negative.

Colour combos:

| Count | mult (ABGR) | add (ABGR) | Meaning |
|---|---|---|---|
| 386 | 1,1,1,1 | 0,0,0,0 | identity |
| 146 | 1,0,0,0 | 0, 46/255, 222/255, 195/255 | tint RGB(195,222,46) |
| 51 | 1,0,0,0 | 0, 32/255, 167/255, 1 | tint RGB(255,167,32) |
| 108 | alpha-only fades (first mult float < 1, other mults 1), all in `pre_fx` | 0,0,0,0 | |

Frame bbox: `x` ∈ [-966.8, 1250.8], `y` ∈ [-312.3, 183.2], `w` ≤ 1955.4,
`h` ≤ 1069.7. Anim hash table: 18 entries (`1`, `2`, `3`, `Layer_2..7`,
`Layer_9`, `drusk1`, `drusk2`, the four `drusk*_*`, `bolt_b`, `fx17`).

---

## 10. Discrepancies between the references (resolved by the samples)

| Topic | RageLeague | gltools | Samples say |
|---|---|---|---|
| Word after the materials | `num_sdf_materials` followed by that many strings | single `flag` int | 0 in both; write 0 |
| Colour floats | present (mult ABGR, add ABGR) | present (`a,b,g,r`, then `uk1..uk4`) | present, ABGR |
| Klei diagram (`format_structure.png`) | omits colour floats; says "format 9 / 5" | n/a | colour floats exist; versions are 10 / 7 |
| Version check | `== 10`, `== 7` | `>= 10`, `>= 7` | write exactly 10 / 7 |
| Element `frame` | "symbol frame" | `ndx`, used as a file id | timeline frame number with duration spans |
| Draw order | `tz` "index? ordering" | first element = top z | `tz` == index; first = top (INFERRED) |

---

## 11. Writer checklist (normative for our tool)

1. Write the magics `BILD`/`ANIM` and the versions `10`/`7`, little-endian, no padding.
2. Every string is a `u32` length plus ASCII bytes, with no NUL. Every name is hashed with `klei_hash` (lower-cased sdbm).
3. **build.bin**
   * `total_frames` = number of frame entries.
   * One material, `atlas0.tex` (more if needed, indexed by `image_index`).
   * `num_sdf_materials = 0`.
   * **Symbols sorted by ascending unsigned hash.**
   * Per symbol: `looping = 0`. Frame entries are contiguous from 0 with `duration ≥ 1`.
   * Blank entries use `image_index = 0xFFFFFFFF` and all floats 0.
   * `x, y` = image centre relative to the symbol pivot (y-down); `w, h` = display size.
   * UVs are normalised with v = 0 at the top.
   * Hash table = all symbol names + all channel names (include `""` if any symbol has channel 0).
4. **anim.bin**
   * Header totals exact.
   * `root_symbol = "character"`, `frame_rate = 30.0`, `looping = 0` (OPEN whether 1 matters).
   * Every frame is a full keyframe.
   * Elements in front-to-back order (the `element_order` switch, 5.2.1) with `tz = index`, always.
   * Colour floats in **A,B,G,R** order (identity `1,1,1,1 / 0,0,0,0`).
   * Matrix floats `a,b,c,d,tx,ty` in Flash order.
   * `symbol_frame` is a frame number covered by that symbol's timeline.
   * `folder_hash` = a layer name (use the part name).
   * Frame bbox = union of transformed quads (inset by the pad), or `0,0,0,0` when empty. Recompute it
     whenever a frame's elements change.
   * Every anim has at least one frame; no anim may share a name (hash) with a build symbol; all names ASCII.
   * Hash table = all element symbol names + folder names.
5. Validate every output by re-parsing it with zero leftover bytes, plus a reference render (section 6).
6. Keep every hash collision-free within a bank, and use mod-prefixed names (`build_name`, anim names if custom) to avoid clashes with vanilla content (INFERRED).

---

## 12. Open questions (need game scripts/files or in-game tests)

1. The exact set of anim names a combat NPC needs (idle, hit, defend, stunned,
   death, attacks, walk/run, `_pre`/`_pst` variants), and which anims the
   dialog and portrait systems request (`idle_<emotion>`, `portrait_<emotion>`, …).
2. Origin and anchor convention for combat and dialog anims (feet? centre?),
   and how build units map to world units (`battle_scale`, camera).
3. Whether combat banks are anim-only zips shared across builds (symbol-swap
   rigs such as `med_combat_*`), and which symbol names a shared rig expects.
4. Runtime meaning of the build symbol `looping`, the anim `looping` flag,
   `root_symbol`, `sdf_materials`, and the frame bbox.
5. Colour-channel names used by person builds (`skin`, `hair`, `base_glove`, …)
   and how `glow` and bloom are applied.
6. Draw order: confirm element 0 = front, offline with `griftanim order-probe` on the user's proven
   humanoid banks, then in game with `out/_rigtest_front0.zip` vs `out/_rigtest_back0.zip` (5.2.1).
7. Nested anim lookup (by `name` or `root_symbol`?), and colour composition through nesting.
8. Whether the game reads texture dimensions from the KTEX header or from the DDS
   (hesh suggests a mismatched header is tolerated), whether mipmaps are required,
   and whether the atlas must be premultiplied (sample atlases look straight-alpha
   but are modder-encoded).
9. How the game hashes non-ASCII names (we reject them); maximum atlas size; multi-atlas support in practice;
   whether a DXT5 mip chain is read (`export.mips`, TEX.md T0/T5).
10. Which systems read the frame bbox (culling only, or UI placement too?), see 5.8.

---

## Appendix A: annotated synthetic bank (our own data, generated from this spec)

Two 128×128 parts in a 256×256 atlas (`head` top-left, `torso` top-right). Anim
`idle` has one frame: head above torso. Generated by `fmt_roundtrip.py`, and
re-parsed with 0 leftover bytes.

`build.bin` (209 bytes):

```
0000  42 49 4c 44                    magic = 'BILD'
0004  0a 00 00 00                    version = 10
0008  02 00 00 00                    num_symbols = 2
000C  02 00 00 00                    total_frames = 2
0010  0a 00 00 00                    build_name len = 10
0014  64 65 6d 6f 5f 62 75 69 6c 64  'demo_build'
001E  01 00 00 00                    num_materials = 1
0022  0a 00 00 00                    material[0] len = 10
0026  61 74 6c 61 73 30 2e 74 65 78  'atlas0.tex'
0030  00 00 00 00                    num_sdf_materials = 0
0034  c0 03 e2 18                    sym[0].hash = 0x18E203C0 ('head')   <- sorted ascending
0038  00 00 00 00                    sym[0].colour_channel_hash = 0 ('')
003C  00 00 00 00                    sym[0].looping = 0
0040  01 00 00 00                    sym[0].num_frames = 1
0044  00 00 00 00                      frame_num = 0
0048  01 00 00 00                      duration = 1
004C  00 00 00 00                      image_index = 0
0050  00 00 00 00                      x = 0.0
0054  00 00 00 00                      y = 0.0
0058  00 00 00 43                      w = 128.0
005C  00 00 00 43                      h = 128.0
0060  00 00 00 00                      u0 = 0.0
0064  00 00 00 00                      v0 = 0.0
0068  00 00 00 3f                      u1 = 0.5
006C  00 00 00 3f                      v1 = 0.5
0070  73 93 25 2c                    sym[1].hash = 0x2C259373 ('torso')
0074  00 00 00 00 | 00 00 00 00 | 01 00 00 00     channel 0, looping 0, num_frames 1
0080  00 00 00 00 | 01 00 00 00 | 00 00 00 00     frame_num 0, duration 1, image_index 0
008C  x=0.0  y=0.0  w=128.0  h=128.0  u0=0.5  v0=0.0  u1=1.0  v1=0.5
00AC  03 00 00 00                    num_hashed_strings = 3
00B0  00 00 00 00 | 00 00 00 00      (0x00000000, '')
00B8  c0 03 e2 18 | 04 00 00 00 | 68 65 61 64          (0x18E203C0, 'head')
00C4  73 93 25 2c | 05 00 00 00 | 74 6f 72 73 6f       (0x2C259373, 'torso')
00D1  EOF
```

`anim.bin` (246 bytes):

```
0000  41 4e 49 4d                    magic = 'ANIM'
0004  07 00 00 00                    version = 7
0008  02 00 00 00                    total_element_refs = 2
000C  01 00 00 00                    total_frames = 1
0010  01 00 00 00                    num_anims = 1
0014  04 00 00 00 69 64 6c 65        name = 'idle'
001C  09 00 00 00 63 68 61 72 61 63 74 65 72   root_symbol = 'character'
0029  00 00 f0 41                    frame_rate = 30.0
002D  00 00 00 00                    looping = 0
0031  01 00 00 00                    num_frames = 1
0035  x=0.0  y=-64.0  w=128.0  h=256.0            frame bbox (union of both quads)
0045  02 00 00 00                    num_elements = 2
0049  el[0]: symbol 0x18E203C0 'head', symbol_frame 0, folder 0x18E203C0 'head'
0055        mult A,B,G,R = 1,1,1,1   add A,B,G,R = 0,0,0,0
0075        a=1 b=0 c=0 d=1 tx=0 ty=-128 tz=0          <- front-most
0091  el[1]: symbol 0x2C259373 'torso', symbol_frame 0, folder 0x2C259373 'torso'
009D        mult 1,1,1,1   add 0,0,0,0
00BD        a=1 b=0 c=0 d=1 tx=0 ty=0 tz=1
00D9  02 00 00 00                    num_hashed_strings = 2
00DD  (0x18E203C0, 'head')  (0x2C259373, 'torso')
00F6  EOF
```

## Appendix B: `atlas0.tex` facts that matter for UVs

These are summary facts; the full texture spec is in [`TEX.md`](TEX.md), which agrees with them.

* Layout: `"KTEX"` + `u8` (2 in both samples; RageLeague calls it the version)
  + `u16 width` + `u16 height` + a complete DDS file (`"DDS "` + 124-byte
  header + payload). CONFIRMED for both samples.
* Both samples: DXT5 (FourCC `DXT5`), mip count 1, header flags `0x81007`,
  written by ImageMagick (`IMAGEMAGICK` in the DDS reserved field). Both atlases
  were re-encoded by modders, so this proves only what the game *accepts*.
* hesh: KTEX width/height (576×864) ≠ DDS size (926×1388), yet that mod ships.
  This is why UVs being normalised matters: `w, h` in the build define the
  on-screen size, and the texture may be supersampled (INFERRED that the runtime
  uses the DDS size or only normalised UVs).
* Pixel content looks straight-alpha (bright RGB at low alpha). Premultiplication
  requirement is OPEN.

## Appendix C: quick diff vs. Don't Starve (for readers who know DS ktools)

The Don't Starve column comes from general knowledge of the DS ktools formats
and was **not verified in this session** (we have no DS files). The Griftlands
column is this spec.

| | Don't Starve | Griftlands (this spec) |
|---|---|---|
| build version | 6 | 10 |
| build frame geometry | vertex list (alpha-trimmed triangles) | single rect: centre, size, UV rect |
| build extras | — | `colour_channel_hash` and `looping` per symbol; `sdf_materials` |
| anim version | 4 | 7 |
| anim header | bank hash, facing byte per anim | root symbol string, frame rate, looping flag |
| frame events | present | absent |
| element colour | absent | mult + add, ABGR |
| hash | sdbm, lower-case | same |
