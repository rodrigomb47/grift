# griftanim

`griftanim` is a small Python library and command-line tool for Griftlands **animation banks**. A bank is the zip a mod points at from Lua, for example `"MYMOD:assets/anim/foo.zip"`, and holds three files:

| File | What it holds |
|---|---|
| `build.bin` (BILD v10) | **symbols** (body parts), each a timeline of image rectangles in an atlas |
| `anim.bin` (ANIM v7) | named **anims**, each a list of full keyframes; each keyframe places elements with a 2x3 matrix and a colour transform |
| `atlas0.tex` (KTEX v2 + DDS, DXT5) | the texture |

What it does:
- reads and writes every part of a bank (the bins byte-exactly);
- decodes and encodes the texture;
- validates a bank;
- renders preview frames, contact sheets, GIFs and MP4s, with no game and no GUI.

It is the core of our pipeline for making original NPC art and animation. The format specs it implements live in
[`docs/pipeline/FORMAT.md`](../../docs/pipeline/FORMAT.md) and [`docs/pipeline/TEX.md`](../../docs/pipeline/TEX.md).

It also **authors** characters: a directory of text files (`character.json` with parts, bones, slots, IK and poses, plus `anims/*.json` keyframes) and SVG/PNG art compiles to a mod-ready zip.
Every pack is verified: the zip is re-read strictly and its renders are pixel-diffed against the source rig. Previews are written for review.
The manual is [`docs/pipeline/AUTHORING.md`](../../docs/pipeline/AUTHORING.md); the worked example is [`characters/_rigtest`](../../characters/_rigtest).
The first real character is [`characters/saela`](../../characters/saela). Its art is drawn in code with **`griftanim.ink`**: brush-like variable-width outlines, hard cel-shadow crescents and tapered strokes, written as plain SVG paths (AUTHORING.md 4.1). Paper grain on fills is an atlas option (`"grain"`, AUTHORING.md 4.2).

> **Status:** verified against the two real banks we have (`hesh.png.zip` and `boss_bog_monster_slide.zip` from the DemocraticRace mod). Files are reproduced byte for byte and renders are coherent. **Nothing has been loaded in the running game yet.** The INFERRED/OPEN items below are what in-game tests must settle.

## Running it

Requirements: Python >= 3.10, numpy, Pillow; **cairosvg** for SVG parts (authoring only). Optional: ImageMagick `convert` (best DXT5 encoder), `ffmpeg` (MP4), pytest.
Nothing needs installing.

```bash
# isolated mode: ignores PYTHONPATH, user site-packages and the cwd (use this on downloaded files)
python3 -I -B tools/griftanim/bin/griftanim info  path/to/bank.zip

# or, from inside tools/griftanim, on trusted inputs
python3 -m griftanim info path/to/bank.zip
```

| Command | What it does |
|---|---|
| `info BANK [--json] [-v]` | Summary of build symbols, anims, texture headers and validation notes. `BANK` is a zip or a directory holding the three files. |
| `validate BANK [-v]` | Validation only. Exit status 1 if there are errors. |
| `render BANK --anim NAME` | Preview renders (options below). `--anim all` renders every top-level anim. |
| `unpack BANK DIR [--crops]` | Editable form: `build.json`, `anim.json`, `atlas0.png`, the original `atlas0.tex` and `manifest.json`. `--crops` also writes `symbols/<sym>/<frame>.png`. |
| `pack DIR OUT.zip [--encoder auto\|magick\|numpy]` | Back to a mod-ready zip. Validates first and refuses on errors unless `--force`. |
| `pack characters/<id> [-o OUT.zip]` | **Compile a character source** (directory with `character.json`). Writes the zip (default `out/<id>.zip`), `<id>.anim_meta.json` and `<id>_anim_meta.lua` (events). Then verifies: strict re-read, byte round trip, validation, zip-vs-source pixel diff. Writes previews to `<id>/preview/`. Options: `--format dxt5\|bgra`, `--no-preview`, `--no-verify`, `--verify-all`, `--preview-dir`. Exit 1 on failure. |
| `preview characters/<id> [--anim a,b] [--frames 5,9]` | Render a character **straight from its source** (no zip, no DXT): GIFs, sheets, rest pose, parts sheet into `<id>/preview/source/`. For fast iteration. |
| `inspect characters/<id> [--anim A --frame K \| --pose P] [--want BONE=x,y[,rot]] [--json]` | Numbers for one rig state: bone world transforms, each slot's ink extent (ground contact: `bottom` > 0 is below y = 0), and the pose values that put a bone at a wanted world spot. AUTHORING.md 9.5. |
| `qa characters/<id> [--json]` | Style metrics (line core, stroke width, grain, saturation, margins, shadow coverage) and motion checks (planted-foot skate, idle amplitude). Also run by `pack` as warnings. AUTHORING.md 14.2. |
| `portrait characters/<id> [--anim A --frame K \| --pose P] [--crop bust\|head] [--size 600] [-o PNG]` | RGBA portrait PNG re-rasterised from the SVGs (default 600x600 bust, the format of DemocraticRace's working `custom_portrait`). |
| `reorder BANK OUT.zip` | Reverse every frame's element list (front_first <-> back_first), `tz` re-derived. |
| `order-probe BANK [--front RE] [--back RE]` | Infer a proven bank's draw-order convention from face-over-head overlaps (FORMAT.md 5.2.1). |
| `hash NAME...` | Klei name hashes. |

`render` options:

| Option | Effect |
|---|---|
| `--overlay NAME` | Draw another anim on top. Repeatable, e.g. `--anim idle --overlay idle_fx`. |
| `--build OTHER.zip` | Take the symbols and atlas from another bank. For shared anim sets. |
| `--frames 0:30:2` | Frame selection. Also accepts `5` or `1,4,9`. PNGs are named by anim frame number (`idle_0009.png`); out-of-range frames are skipped. |
| `--formats png,sheet,gif,mp4` | Which outputs to write. |
| `--scale S` / `--max-size N` | Pixels per build unit. By default the render fits `--max-size` and never upscales. |
| `--flip` | The game's runtime `SetXFlip`, i.e. the other facing. |
| `--bbox` | Draw the stored frame bbox. |
| `--quads` | Outline every quad (debug). |
| `--transparent`, `--bg R G B` | Background. |
| `--no-ground`, `--no-origin`, `--no-label` | Hide the guides. |
| `--element-order front_first\|back_first` | Draw-order convention (default front_first = element 0 in front, INFERRED). |

`pack` options added in r5: `--element-order` and `--build-name` (characters: build a draw-order test
variant), `--no-qa`; for unpacked directories `--bbox changed|all|keep` (default `changed`: frames edited
since `unpack` get a fresh bbox and `tz = index`; unedited frames keep their bytes) and `--bbox-inset`.

Example:

```bash
G="python3 -I -B tools/griftanim/bin/griftanim"
$G render bank.zip --anim pre --overlay pre_fx --out renders/ --bbox
# -> renders/pre+pre_fx_frames/*.png, pre+pre_fx_sheet.png, pre+pre_fx.gif, pre+pre_fx.mp4
$G unpack bank.zip work/ && $G pack work/ rebuilt.zip   # byte-identical if nothing was edited
```

`pack` re-encodes an atlas PNG only if its pixels changed. Otherwise it reuses the original `.tex` bytes, so the round trip is lossless.

## Python API

```python
from griftanim import AnimBank
from griftanim.binformat import Build, BuildSymbol, BuildFrame, AnimFile, Anim, AnimFrame, Element
from griftanim.tex import KTex
from griftanim.render import Renderer, RenderOptions, render_to_files

bank = AnimBank.load("bank.zip")            # or a directory
bank.build.symbol("head").frames[0]         # BuildFrame(x, y, w, h, u0, v0, u1, v1, ...)
bank.anims.anim("idle").frames[0].elements  # [Element(symbol, symbol_frame, layer, matrix, mult, add, tz)]
bank.texture(0).decode()                    # (H, W, 4) uint8 RGBA

# authoring from scratch (see tests/synthbank.py for a complete example)
build = Build("mymod_npc", [BuildSymbol("head", [BuildFrame(0, 1, 0, 0, -32, 64, 64, 0, 0, .5, 1)])])
anims = AnimFile([Anim("idle", [AnimFrame([Element("head", 0, "head", (1, 0, 0, 1, 0, -100))])])])
bank = AnimBank(build=build, anims=anims, textures={"atlas0.tex": KTex.from_image("atlas.png")})
bank.save_zip("mymod_npc.zip")              # bboxes are computed for frames that have none

render_to_files(Renderer(bank), ["idle"], "out/", RenderOptions(bbox=True))
```

| Module | Contents |
|---|---|
| `hashing` | `klei_hash` (sdbm over the lower-cased name). `#XXXXXXXX` is the placeholder for a hash with no known string. |
| `binformat` | Dataclasses plus `from_bytes`/`to_bytes`/`to_dict`/`from_dict` for `build.bin` and `anim.bin`. |
| `dxt` | numpy BC1/BC2/BC3 decoders, our BC3 encoder, and `make_dxt1_rule_safe`. |
| `tex` | `KTex` container. Lossless header round trip, `decode()`, `from_image(fmt="dxt5"\|"bgra", encoder=...)`. |
| `scene` | Turns an anim frame into an ordered list of textured quads (nesting, matrices, colour), plus bbox computation. |
| `animzip` | `AnimBank` load/save for zips and directories, and `unpack_bank` / `pack_dir`. |
| `render` | `Renderer`, `contact_sheet`, `save_gif`, `save_mp4`, `render_to_files`. |
| `validate` | `validate_bank` returns a list of `Issue(level, where, message)`. |
| `cli` | The command line. |
| `easing` | Easing curves (linear, step, cubic/sine/expo/back/elastic/bounce families, smoothstep, steps, CSS bezier). |
| `character` | Character source format: JSONC loader, schema validation with did-you-mean errors, data model. |
| `atlas` | Rasterise parts (cairosvg/Pillow), trim, add the 4 px pad, MaxRects power-of-two packing with page spill; `make_build`; atlas and parts previews. |
| `bake` | `Rig`: track sampling, pose layering, FK, two-bone IK; `bake_anims` → `AnimFile`; anim metadata (events); `pose_anim`, `solve_local_delta` (world spot → pose values). |
| `preview` | `SourceRenderer` (renders the rig without any bank), GIF/sheet writer with size limits, rest pose with skeleton, `pose_report` (ink extents, what `inspect` prints). |
| `compile` | `compile_character`: source → zip + sidecars → QA → verify → previews (incl. FX composites). |
| `qa` | Style and motion checks (`run_qa`), `ink_hull`. |

### Model conventions

These are the rules the code follows. Labels come from FORMAT.md: CONFIRMED means checked against both the reference code and the sample bytes.

| Topic | Rule | Status |
|---|---|---|
| Axes | +x right, **+y down**. Units are build units; Klei uses 1 unit = 1 atlas texel. | CONFIRMED |
| Matrix | `Element.matrix = (a, b, c, d, tx, ty)`, Flash order: `x' = a·x + c·y + tx`, `y' = b·x + d·y + ty`. Nested anims compose as `M_parent @ M_child`. | CONFIRMED |
| Build frame | `x, y` = **centre** of the image rectangle in symbol space (the symbol pivot is (0,0)); `w, h` = display size. UVs are normalised with v = 0 at the top. | CONFIRMED |
| Symbol timeline | Entry *i* covers `[frame_num, frame_num + duration)`; `Element.symbol_frame` picks the covering entry. `image_index = 0xFFFFFFFF` marks a blank frame. | CONFIRMED |
| Colour | `Element.mult` / `Element.add` are in **R,G,B,A** order in the model; the file stores A,B,G,R. Flash semantics: `out = in·mult + add`. | CONFIRMED |
| Draw order | Element 0 of a frame is the **front-most**; the renderer draws the list in reverse. Switchable everywhere (`export.element_order`, `--element-order`, `reorder`) until settled (FORMAT.md 5.2.1). `tz` is always the element index. | INFERRED (strong) |
| Nested anims | An element whose symbol is not a build symbol but names an anim instances that anim. Colour composes child first, then parent. | CONFIRMED (geometry) / INFERRED (colour) |
| Facing | Not in the format. The game x-flips at runtime; `--flip` does the same. | INFERRED |
| Frame bbox | `AnimFrame.bbox = (cx, cy, w, h)`, or `None`. On save, `None` becomes the union of the transformed quads (no inset); stored values are kept, except that `pack` of an unpacked dir recomputes frames edited since `unpack`. Klei's boxes equal union-minus-pad only on axis-aligned frames (FORMAT.md 5.8). | CONFIRMED (approx.) |
| Names | ASCII only (non-ASCII is a validation error); the hash runs over UTF-8 bytes with ASCII lower-casing. An anim may not share a name with a build symbol; every anim needs ≥ 1 frame. | CONFIRMED (ASCII) / INFERRED (non-ASCII) |
| String table | The `(hash, string)` table read from a file is reused verbatim while it still matches the names in use. Otherwise it is regenerated. Symbols are written sorted by hash. | CONFIRMED |

### Textures

Default output is **DXT5 with a single mip level, straight alpha, KTEX v2 header, true size in both headers**. This is the only layout seen working in shipped mods. An optional mip chain (`export.mips`, `KTex.from_image(mips=N)`) exists for in-game test T5 only. Encoders:

| Encoder | Quality / speed |
|---|---|
| `auto` | ImageMagick if it is on PATH, otherwise `numpy`. |
| `magick` | `convert` cluster-fit with weight-by-alpha, piped through stdin/stdout. Best quality: 78.8 dB re-encoding hesh, 44.9 dB on new 2048² art. |
| `numpy` | Ours. 2048² detailed art in about 1.7 s at 44.5 dB; 47.5 dB re-encoding hesh; alpha exact on the samples. |

Notes:
- Every BC3 stream is post-processed with `make_dxt1_rule_safe`, so decoders that misapply the DXT1 3-colour rule show the same pixels.
- `fmt="bgra"` writes uncompressed DDS. It is lossless but **unverified in game** (TEX.md test T2).
- Pillow's own DXT encoder is deliberately not offered: its alpha error reaches 51/255.
- Atlas sizes should be multiples of 4 (TEX.md section 8); the validator warns otherwise.

## Tests

```bash
cd tools/griftanim
python3 -I -B -m pytest -q        # add --basetemp=<dir> to control where temp files go
```

197 tests: format/IO, authoring, ink/grain, the review fixes (`test_review_fixes.py`: element order, edited-bank bbox/tz refresh, validator gaps, hashing, segments, track groups, sound cues, spawns, portrait, mips), 10 for `characters/saela` + `saela_fx` (Tier-1 names, ground contact, planted feet, idle amplitude, style QA, handoff, FX alignment), and an **independent parser cross-check** (`independent_parse.py` shares no code with griftanim; `test_independent.py` runs it on a fresh compile and on every zip in `out/`). Sample-based tests read `$GRIFTANIM_SAMPLES` (expects `hesh.png.zip` and `boss_bog_monster_slide.zip`) and skip when the files are absent. The `_rigtest` and Saela tests read `characters/` from this repo. Third-party sample files are **not** in this repo.

The tests cover:
- byte-identical round trips of both samples' bins, textures, zips and unpack/pack;
- JSON round trips;
- FORMAT.md Appendix A offsets;
- ABGR colour storage;
- collision, duplicate, truncation, version and counter errors;
- decoder bit-identical to Pillow;
- encoder quality bounds and DXT1-rule safety;
- render conventions on synthetic banks: placement, element-0-front, rotation without mirroring, flip, tint, nesting with colour;
- sample renders checked against Klei's stored bboxes;
- CLI and validator;
- authoring (`test_authoring.py`): easing, JSONC, validation errors, sampling and loop wrap, pose/track layering, FK sign conventions, z/visibility/alpha, bone scale/skew and slot tint channels, mirrored slots, IK reach and foot orientation, packing, raster pivot maths, compile + verify (bgra max diff ≤ 2, DXT5 PSNR ≥ 32 dB), sidecars, the full `_rigtest` with preview size limits, `_rigtest` ground contact on every frame plus the seamless prop handoff, the pose report and solver, and the CLI.

## Validation renders (what was looked at)

`render` was run on every anim of both samples, and the PNG frames and contact sheets were inspected by eye:

- **bog `idle` / `pre`**:
  - the Drusk-style monster is upright and fully assembled (nested `drusk1` anim, glow and colour layers);
  - `pre` slides it in from the right;
  - the rendered content sits inside Klei's stored frame bbox to within about 3 px at 0.25 scale;
  - the stored bbox matches the union of quads shrunk by the 4-unit pad on every frame.
- **bog `pre_fx`, and `pre + pre_fx`**:
  - tinted speed streaks appear in yellow-green RGB(195,222,46) and orange RGB(255,167,32), and fade out by frame 26 (alpha-only colour transform);
  - the streaks overlay the sliding body plausibly.
- **bog `idle_fx`**:
  - draws nothing, because the modder's atlas has the `fx17`/`bolt_b` (and `drusk2_*`) regions fully transparent (0 visible texels);
  - `--quads` outlines line up with the stored bboxes. The exceptions are content-trimmed rotated quads and frames 75/76, whose stored bbox is the previous frame's content (an exporter lag).
- **hesh**: all five anims are upright. The origin sits mid-body for `idle_*`, high up for `portrait_*`, and near the bottom for `idle_side`, as FORMAT.md describes. `--flip` mirrors about the origin.

## Credits

The file formats were learned by reading two MIT-licensed community projects:
- **RageLeague / GriftlandsAnimConversion** (its format notes come from a Klei developer);
- **instant-noodles / gltools**, including `img2glt` by Fymir27.

No code from either project is included or executed. This package is an independent implementation. The test data is our own synthetic art; the third-party sample banks are only read from outside the repo.

## Characters in this repo

| Directory | What |
|---|---|
| `characters/_rigtest` | labelled test rig for the first in-game run (`out/_rigtest.zip`, `_rigtest_front0.zip`, `_rigtest_back0.zip`) |
| `characters/saela` | first real NPC (combat bank, profile `combat`); `make_parts.py` also generates the two below |
| `characters/saela_fx` | her FX bank (smears traced from the blade path, crest, tide ring) |
| `characters/saela_dialog` | her dialog build (same SVGs at 4 texels/unit, mood idles) |
| `characters/_lib/humanoid` | shared engine-generic anims driven by per-character poses (AUTHORING.md 9.1.3) |

The end-to-end plan and tomorrow's checklist are in [`docs/pipeline/PIPELINE.md`](../../docs/pipeline/PIPELINE.md).

## Next steps

- Done: the atlas packer, the rig/pose/IK baker, profile anim-name checks, segments, FX banks with spawn composites, QA, portraits. See AUTHORING.md.
- Draw order: `griftanim order-probe` on the user's proven humanoid banks, then `out/_rigtest_front0.zip` vs `_rigtest_back0.zip` in game (FORMAT.md 5.2.1).
- In-game tests: TEX.md T0–T7 and INTEGRATION.md section 6. Load the `_rigtest` variants first: their labelled parts show draw order, facing, origin and scale (AUTHORING.md 16).
- Once the game scripts and the user's banks arrive: confirm the anim names, origin and world scale, then update the profile lists in `compile.py` (`PROFILE_NAMES`).
