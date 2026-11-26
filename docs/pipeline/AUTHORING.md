# Authoring characters for Griftlands: the `griftanim` source format

This manual explains how to make an original cut-out character (art plus animations) as **plain text files**, and how to compile it into a Griftlands anim zip (`anim.bin` + `build.bin` + `atlas0.tex`). No game, GUI or Spriter is needed.
It is written for the character-art agent, and for anyone checking that agent's work.

* Tool: `tools/griftanim`. The modules are `character.py` (source format), `atlas.py` (rasterise and pack), `bake.py` (rig to frames), `compile.py` (pack, verify and preview) and `preview.py`.
* Worked example: [`characters/_rigtest/`](../../characters/_rigtest), a labelled capsule humanoid with idle, attack, hit and defeat.
  It shows every technique in this manual: IK legs, symbol swaps (eyes, mouth, hands), a z-order change, an FX flipbook, colour keys, a two-bone ponytail with secondary motion (§15), a squash `scale` key, and a sword dropped through a handoff slot (§11).
  Copy it to start a new character.
* Real character: [`characters/saela/`](../../characters/saela) (Saela Corrow, the first original anime-style NPC). Its art is drawn in code with `griftanim.ink` using the model-sheet method (§4.1). Read its `DESIGN.md` for the critique record and an honest assessment.
* Format specs this builds on: [FORMAT.md](FORMAT.md) (bins), [TEX.md](TEX.md) (texture), [ART_STYLE.md](ART_STYLE.md) (how the art should look), [INTEGRATION.md](INTEGRATION.md) (Lua hookup and anim names).

**Evidence labels** (same meaning as in FORMAT.md):

| Label | Meaning |
|---|---|
| **CONFIRMED** | Checked against the format spec and the two real sample banks, or tested here. |
| **INFERRED** | Plausible but not verified in the game. |
| **OPEN** | Needs the game's scripts or an in-game test. |

> **Status (2026-11-26):** the compile chain is verified end to end, with no game involved:
> * the zip re-reads with the strict parser;
> * every bin re-serialises byte for byte;
> * renders from the zip match renders from the source rig (max difference 1/255 with a lossless texture, ≥ 41 dB with DXT5);
> * an independent parser and a minimal renderer written separately from FORMAT.md alone read the zip the same way (§14).
>
> **Nothing compiled here has been loaded in Griftlands yet.**
> The engine-side conventions it relies on are listed in [§16](#16-what-is-confirmed-what-is-not):
> * element 0 is drawn in front;
> * the origin sits at the feet;
> * the world scale;
> * the anim names the engine requests.

---

## Contents

1. [Quick start](#1-quick-start)
2. [Directory layout and file syntax](#2-directory-layout-and-file-syntax)
3. [Coordinates, units, scale, facing](#3-coordinates-units-scale-facing)
4. [Parts (the drawings)](#4-parts-the-drawings)
5. [Bones (the skeleton)](#5-bones-the-skeleton)
6. [Slots (what is drawn where, and in what order)](#6-slots-what-is-drawn-where-and-in-what-order)
7. [IK (two-bone legs and arms)](#7-ik-two-bone-legs-and-arms)
8. [Poses](#8-poses)
9. [Anims: keyframes, tracks, layering](#9-anims-keyframes-tracks-layering)
10. [Easing reference](#10-easing-reference)
11. [Symbol swaps, flipbooks, effects, colour](#11-symbol-swaps-flipbooks-effects-colour)
12. [Recommended humanoid rig and naming rules](#12-recommended-humanoid-rig-and-naming-rules)
13. [Anim names Griftlands asks for](#13-anim-names-griftlands-asks-for)
14. [Outputs: zip, sidecars, previews, verification](#14-outputs-zip-sidecars-previews-verification)
15. [Animation craft at 30 fps (practical rules)](#15-animation-craft-at-30-fps-practical-rules)
16. [What is confirmed, what is not](#16-what-is-confirmed-what-is-not)
17. [Reference: every key](#17-reference-every-key)
18. [Python API, tests, credits](#18-python-api-tests-credits)

---

## 1. Quick start

```bash
cd /home/user/grift
G="python3 -I -B tools/griftanim/bin/griftanim"     # isolated launcher, no install needed

# 1. start from the test rig
cp -r characters/_rigtest characters/mychar && rm -rf characters/mychar/preview
#    edit characters/mychar/character.json: "id": "mychar", "build_name": "mymod_mychar", ...
#    replace parts/*.svg with real art (keep or adjust the pivots)

# 2. iterate fast: render straight from the source (no texture encoding)
$G preview characters/mychar                     # -> characters/mychar/preview/source/*.gif, *_sheet.png
$G preview characters/mychar --anim attack --frames 12,17,22   # single full-size frames
$G inspect characters/mychar --anim defeat --frame 63           # numbers: bones, slot ink extents, ground contact

# 3. compile, verify and preview what the game will get
$G pack characters/mychar -o out/mychar.zip
#    -> out/mychar.zip, out/mychar.anim_meta.json, out/mychar_anim_meta.lua
#    -> characters/mychar/preview/{<anim>.gif, <anim>_sheet.png, rest_pose.png, parts.png, atlas0.png, report.json}
```

`python3 -m griftanim pack characters/mychar -o out/mychar.zip` also works if `tools/griftanim` is on `sys.path`, e.g. `PYTHONPATH=tools/griftanim`.
Without `-o`, the output is `out/<id>.zip` relative to the current directory.
`pack` exits 1 when validation or verification fails.

**The loop for an AI author:**

1. Draw parts as SVG.
2. Run `preview`, and **look at** `rest_pose.png`, `parts.png` and the sheets with the image viewer (Read tool).
3. Fix pivots, poses and timing. When something must touch something (feet or a fallen body on the ground, a hand on a prop), measure it with `inspect` (§9.5) instead of nudging numbers by eye.
4. Run `pack`.
5. Look at the `pack` previews again, which are rendered from the zip, and check `report.json` → `verify.ok`.

Never hand over a character whose previews you have not looked at.

---

## 2. Directory layout and file syntax

```
characters/<id>/
  character.json        the rig: settings, parts, bones, ik, slots, poses (and optionally anims)
  anims/*.json          anims; each file is ONE anim named after the file (attack.json -> "attack"),
                        or a container {"anims": {...}, "poses": {...}}
  parts/*.svg | *.png   the art
  preview/              GENERATED by pack (wiped and rewritten on every pack); don't keep sources here
  preview/source/       GENERATED by the preview command
  make_parts.py etc.    anything else is ignored by the tool
```

**Syntax.** Files are JSON with three relaxations (JSONC):
* `// line comments` and `/* block comments */`;
* trailing commas;
* duplicate keys are an **error**, not a silent override.

Inside any object, keys starting with `_` and the key `notes` are ignored, so you can use them for comments that survive tools.
Unknown keys are errors with a suggestion, e.g. `unknown key 'rotation' (did you mean rot?)`.
Every error names the file and the JSON path: `anims/defeat.json: tracks.sword.rot: 'sword' is a slot; channel 'rot' is a bone channel`.

**Anim files** are loaded from `anims/*.json` and `anims/*.jsonc` in name order. Override the list with `"anim_files": ["globs", ...]`.
A container file holds `"anims"` and/or a **pose library** (`"poses"` as an object).
A single-anim file's own `"poses"` is a *list* of pose keys (§9.2). The type tells the two apart.

---

## 3. Coordinates, units, scale, facing

Everything follows **SVG conventions**, which are also the engine's (FORMAT.md 5.4, CONFIRMED):

| Item | Convention |
|---|---|
| Axes | +x right, **+y down** |
| Rotation | degrees; **positive = clockwise on screen** (like SVG `rotate()`) |
| Origin (0, 0) | the character's anchor: **on the ground line, between the feet** (INFERRED for combat; OPEN, FORMAT.md 5.4). The previews draw the ground line at y = 0. |
| Facing | **draw and animate facing screen-right.** The game mirrors fighters at runtime (`SetXFlip`, INFERRED); no left-facing anims are needed. `"facing": "left"` is accepted but warned about. |
| Frame rate | 30 fps (all Klei samples; CONFIRMED). Per anim `"fps"` is allowed. |
| Matrix | written as Flash `(a, b, c, d, tx, ty)`; you never write matrices yourself |

**Units, three layers:**

```
SVG user unit  x part "units" (default 1)          = rig unit      (bones, slots, pivots in rig space)
rig unit       x character "scale" (default 1)      = build unit    (what the engine calls units)
build unit     x "texture_scale" (default 1)        = atlas texel   (texture resolution only)
```

* Klei draws at **1 build unit = 1 atlas texel** (CONFIRMED on the Drusk boss build). Keep both factors at 1 unless you have a reason.
* `texture_scale` changes only the **texture resolution**, not the size in build units: `w, h` in `build.bin` are display sizes and the UVs are normalised (CONFIRMED at the file level with hesh, whose UVs describe a 576x864 atlas over a 926x1388 DDS). That the **on-screen** size ignores texel density is INFERRED (strong): nobody has seen hesh's on-screen size, and its author also needed `scale_adjust = 1.5` and a `+240` offset in Lua (INTEGRATION.md 3.2).
  * Use `0.5` to halve atlas memory.
  * Use `2` on one part (e.g. the face) for extra crispness in dialog close-ups.
* **World size is OPEN.** How many screen pixels a build unit becomes depends on the camera and `fight_data.battle_scale`.
  The test rig is about 460 units tall. Make the first in-game test with a placeholder (§16) and change `scale` once, globally, if needed.
  `scale` rescales the art rendering and every bone/slot position together, so the rig stays consistent.

---

## 4. Parts (the drawings)

A **part** is one build symbol: a named drawing with one or more **frames** (alternative drawings: mouth shapes, hand poses, flipbook frames).
Parts don't know where they are; **slots** put them on bones (§6).

```jsonc
"parts": {
  "torso": { "src": "parts/torso.svg", "pivot": [42, 150] },          // one frame
  "mouth": { "pivot": [11, 9], "frames": [                            // several frames share the pivot
      { "name": "closed", "src": "parts/mouth_closed.svg" },
      { "name": "open",   "src": "parts/mouth_open.svg" },
      { "name": "grit",   "src": "parts/mouth_grit.svg", "pivot": [11, 8] } ] },  // per-frame override
  "gem":   { "src": "parts/sheet.svg#gem", "pivot": "center" },        // one element of an SVG sheet
  "fx_spark": { "frames": [ "parts/spark0.png", "parts/spark1.png", { "blank": true } ],
                "pivot": "center", "units": 0.5 },                     // PNGs drawn at 2x
  "visor_glow": { "src": "parts/visor_glow.svg", "pivot": [20, 8], "channel": "glow" }
}
```

| Key | Meaning |
|---|---|
| `src` | `"file.svg"`, `"file.png"` or `"file.svg#element_id"`, relative to the character directory. With `#id`, only that element (and its ancestors) is rendered. Resource elements are kept: `<defs>`, gradients, clipPaths, masks, `<style>` and similar. |
| `pivot` | The point that sits on the slot origin (the joint), in the **file's own coordinates** (SVG user units of the viewBox, or PNG pixels). Alternatively a keyword (`center`, `top`, `bottom`, `left`, `right`, `top_left`, `top_right`, `bottom_left`, `bottom_right`) relative to the **visible pixels' bounding box**. Use keywords only for one-off props; for flipbook frames of different sizes they jitter. |
| `frames` | a list (names default to `"0"`, `"1"`, …), or an object `{name: def}`. A string is shorthand for `{"src": ...}`; `null` or `{"blank": true}` is a **blank frame** (nothing drawn). |
| `units` | rig units per file unit (default 1). Draw at 2x for detail and set `0.5`. |
| `texture_scale` | per-part texel density override (see §3) |
| `channel` | build colour channel, e.g. `"glow"`. Klei's Drusk uses `colour`/`glow`, and Lua configures glow colour and bloom. How the engine applies it is INFERRED (TEX.md 10, ART_STYLE 3). |

`src`, `pivot`, `units` and `texture_scale` given on the part are defaults for its frames.

**What the compiler does with each frame (`atlas.py`)**, all CONFIRMED by tests:

1. Renders SVGs with cairosvg at exactly `units × scale × texture_scale` px per file unit. The viewBox is enlarged by a safety margin, so strokes that poke out of the canvas are not cut. A warning is printed if the art still reaches the margin.
   * Only plain-number or `px` `width`/`height` are understood; prefer a `viewBox`.
   * Text renders with the system fonts (DejaVu and Inter are installed). Don't rely on text in real art.
2. Trims to the visible pixels and adds a **4 px fully transparent pad** (Klei convention; this also isolates every DXT 4×4 block).
3. Packs all frames into the smallest **power-of-two** page with MaxRects, up to 4096×4096 (TEX.md 8). It spills into `atlas1.tex`, … if needed; multi-atlas is legal but untested in game.
   * Identical images are stored once.
   * `atlas.supersample` (render at N× and box-filter down) and `atlas.bleed` (spread edge colour into the transparent pad) are available; both are off by default.

**Drawing rules that follow from the pipeline** (the art style itself is ART_STYLE.md):

* **Draw each limb part hanging DOWN from its pivot** in the file, with the joint at the top. Rest-pose rotations then start at 0, and the numbers in §8 and §15 apply.
  The torso and neck point UP from their pivot at the waist and the base of the neck.
* **Joint overlap:** extend the child part past its pivot by about half its width, as a round cap. Leave the cap edge unoutlined where it meets the parent (ART_STYLE 5).
  The pivot is the **centre of the cap circle**, so the joint rotates without a gap.
* Put the pivot on the **actual joint**: shoulder ball, elbow, wrist, hip, knee, ankle, base of skull.
  Check `preview/parts.png`, which draws every frame with its pivot as a cyan cross.
* Keep **all frames of one part on the same canvas with the same pivot**: mouth shapes, hands, flipbook frames. That way swaps do not jump.
* **DXT5 rules** (TEX.md 9): features of 3+ colours need at least 4 px at export; eye glints at least 5 px. No large smooth gradients; use the paper grain from ART_STYLE 4.
* SVG `<text>` works, but real art should not depend on fonts.

### 4.1 Drawing real art in code: `griftanim.ink` and the model-sheet method

`characters/saela/make_parts.py` is the worked example: about 900 lines of Python produce every part, and the character looks hand-inked (DESIGN.md there, section 7, has the critique record).

**The model-sheet method.**
* Draw **every body part in one shared coordinate space**: the rest pose, origin on the ground between the feet, +y down, facing right.
* Each part file keeps those global coordinates (the viewBox is just cropped). Its `pivot` is the **global position of its joint**.
* Bone rest positions are then `joint(child) − joint(parent)`, and the script writes `character.json` from one `JOINTS` table. Joints line up by construction.
* Compositing all the SVG bodies in slot order (`preview/model_sheet.svg`) gives a free whole-figure check before any rigging.
* Small parts on a big bone (eyes, mouth) may instead take their own centre as pivot plus a slot `pos`, which avoids the "pivot far outside the drawing" warning.
* FX parts are the exception: draw them in their own local space with pivot (0, 0) and put them on root-level bones.

**`griftanim.ink`** writes plain SVG paths in the ART_STYLE look. Every line is a filled polygon, because a uniform SVG stroke is "the #1 thing that will look not Griftlands".

| Call | What it draws |
|---|---|
| `curve(points)` | dense polyline through `P(x, y, w)` (smooth) and `C(x, y, w)` (corner) points, by centripetal Catmull-Rom. `w` is a line-width multiplier: `0` = no line (a joint cap that tucks under its parent), about `0.1` = a brush tip (hair locks) |
| `Ink.shape(points, base, shadow, shift=(-3,-3), shadows=[], lights=[], strokes=[])` | one cel-shaded form:<ul><li>a variable-width outline outside the fill, thicker on the side away from the light (upper left);</li><li>the base colour;</li><li>an automatic hard **shadow crescent**: the base drawn shifted toward the light inside the form, so what it leaves uncovered is shadow;</li><li>extra shadow, highlight and stroke shapes, all clipped to the form.</li></ul> |
| `Ink.stroke(points, width, taper)` | open brush stroke tapering to points: interior lines, lashes, brows, hatching |
| `limb([(y, x_left, x_right), ...], top_cap, bottom_cap, top_w, bottom_w)` | outline of a vertical limb with round caps; `top_w=0` for a cap hidden under the parent |
| `shade(hex, value, hue)`, `mix(a, b, t)`, `rot`, `move`, `scale_pts`, `mirror_x` | colour and point helpers |
| `Ink.view()`, `Ink.svg()`, `Ink.body()` | a viewBox fitted to the drawing; a full SVG file; a bare body for compositing |

Lessons from Saela, all found by looking at renders rather than numbers:
* **Look at a 3-4x face crop and an expression sheet**, not only the full figure. The nose placed on the cheek contour read as a scar; symmetric crown spikes read as cat ears; a side lock crowded the near eye. None of these were visible at 1x.
* **Hide the knee and elbow seams under costume.** Knee plates and a cuff do it. A thigh's outlined end-cap above the knee looked like a sausage, so it is drawn with `bottom_w=0`.
* **Weapons need a free bone.** A grip drawn at 90° to the forearm cannot line the blade up with the arm through the wrist alone. Rotate a `weapon` bone under the hand (the hilt turning in the fist) for strikes.
* **Measure arcs before drawing slash FX.** A probe that prints the blade-tip world position per frame (the `Rig.evaluate(...).bones["weapon"]` matrix times the tip's local point) gives the radius and angles the arc frames must cover. See `characters/saela/anims/attack.json`.

### 4.2 Paper grain (`grain`)

`"atlas": {"grain": 3.6}` multiplies every fill by `1 + n` at rasterisation (ART_STYLE 4):
* **Noise:** n is fine noise blurred over about 1 texel, plus blotches about 40 rig units across. Its std is `grain / 128`, so `grain` is roughly the 8-bit std produced on a mid-grey fill.
* **What it does not touch:** black lines stay black, transparent pixels stay empty, and parts with `"channel": "glow"` get none.
* **Determinism:** it is seeded by part and frame name, so packs stay byte-identical.
* **Per-part override:** `"grain"` on a part, e.g. `0` for eyes, mouth and FX, or a low value on faces. At dialog zoom, grain at the body level reads as dirt or freckles on skin.

The source preview and the packed zip use the same rasters, so `verify` covers it.
Measured on Saela's packed atlas: `grain` 3.6 gives a 5×5 luminance std median of 1.2 in flat fills (p90 2.1). DXT5 smooths some of it away; Klei's measured median is 2.0.

---

## 5. Bones (the skeleton)

```jsonc
"bones": [
  { "name": "root" },                                         // no parent: placed at the origin
  { "name": "hips",  "parent": "root",  "pos": [0, -230] },   // pos = joint position in the PARENT's space
  { "name": "torso", "parent": "hips",  "pos": [0, -10], "rot": 0, "scale": 1, "skew": 0 },
  ...
]
```

* A list (or an object `{name: def}`) in any order; parents are resolved and cycles rejected.
* `pos`, `rot`, `scale` (a number or `[sx, sy]`) and `skew` (degrees, SVG `skewX`, −89..89) form the **rest pose**.
* Local transform = `T(pos) · R(rot) · K(skew) · S(sx, sy)`, and `world = world(parent) · local`.
* Bones are not exported. Only slots and parts are; the format has no bones (FORMAT.md 5.9, CONFIRMED). Bones exist only to compute each frame's matrices.
* **Helper bones** are free. Examples:
  * `weapon` under `hand_r`, so the weapon can be angled independently;
  * `fx` under `root` for effects;
  * `ik_foot_r` / `ik_foot_l` under `root` as IK targets;
  * `hair_tip` for secondary motion.
* **Rest pose:** stand upright, arms hanging, legs straight, every limb rotation 0. Anims and poses are **deltas from the rest pose**, so a neutral rest pose keeps all numbers readable.

**Check:** `preview/rest_pose.png` draws the rest pose with:
* bones as orange lines and dots;
* slot pivots as cyan crosses;
* a label column.

In the test rig every white ring (a part's pivot) sits on its parent's "+" mark (where the child should attach).
Do the same for real art while blocking in: temporary marks are cheap and make FK errors obvious.

---

## 6. Slots (what is drawn where, and in what order)

A **slot** draws one part on one bone. Its `name` is the exported **layer** name, the element's `folder_hash` (FORMAT.md 5.6).

```jsonc
"slots": [                                  // listed BACK to FRONT, like SVG
  { "name": "upper_arm_l" },                // bone and part default to the slot name
  { "name": "torso" },
  { "name": "eye",   "bone": "head", "pos": [16, -42] },              // part pivot placed at pos in bone space
  { "name": "sword", "bone": "weapon", "rot": 90 },                   // rest orientation of the art
  { "name": "hand_r", "frame": "open" },                              // default frame (name or index)
  { "name": "shield", "bone": "hand_l", "part": "shield", "z": 3, "scale": [-1, 1] },   // mirrored art
  { "name": "fx_slash", "bone": "fx", "visible": false, "z": 100, "scale": 1.8 }
]
```

| Key | Default | Meaning |
|---|---|---|
| `name` | required | exported layer name, unique |
| `bone`, `part` | = name | where, and what |
| `frame` | 0 | default frame (name or index) |
| `pos`, `rot`, `scale` | 0, 0, 1 | placement of the part's pivot in bone space (rig units, degrees, factor; negative = mirror) |
| `z` | 0 | draw-order override, see below |
| `visible`, `alpha`, `tint`, `add` | true, 1, `[1,1,1]`, `[0,0,0,0]` | rest colour state (§11) |

**Draw order.**
* Slots paint in **list order: first = furthest back, last = in front**.
* `z` overrides the list: a higher `z` is in front of a lower one; equal `z` falls back to list order.
* Animating `z` (§9) moves a slot through the stack mid-anim. In the test rig, the sword goes behind the body during the wind-up.

The compiler writes elements front to back, so element 0 is the front-most. This is the engine order we INFER (FORMAT.md 5.2). If an in-game test shows it reversed, the fix is one line in `bake.py` and `scene.py`; the source files do not change.

The same part may be used by several slots, for example one `hand` drawing for both hands with `"scale": [-1, 1]` on one of them.
Give each slot its own name.

---

## 7. IK (two-bone legs and arms)

```jsonc
"ik": [
  { "name": "leg_r", "bones": ["thigh_r", "shin_r"], "end": "foot_r", "target": "ik_foot_r",
    "bend": 1, "end_rot": "target" }
]
```

* After the bones are posed, the solver rotates `bones[0]` and `bones[1]` so that the origin of `end` (the ankle) lands on the origin of `target`.
  If the target is out of reach, the chain stretches toward it as far as it can.
  `bones[1]` must be a child of `bones[0]`, and `end` a child of `bones[1]`. The target must not be inside the chain; normally it is a child of `root`.
* `bend`: `1` means the lower bone turns **clockwise** relative to the upper one; `-1` means counter-clockwise.
  * For a right-facing character, knees bend forward with `1`.
  * Elbows that point down and back with the forearm forward: `-1`. Check in a preview.
  * `"auto"` (the default) copies the bend of the rest pose. A perfectly straight rest pose needs an explicit value; the tool warns.
* `end_rot`:
  * `"target"` (default): the end bone takes the target's world rotation plus its own local rotation. **Planted feet stay level**, and rotating the target rolls the foot.
  * `"chain"`: the end bone simply follows the lower bone, like a hand following the forearm.
* Animate the **target bones** (`ik_foot_r: {"pos": [...]}`) to step, lunge or slide. Animate `hips` up and down; the knees fold automatically.
* Per anim: `"ik": false` turns all IK off; `"ik": {"leg_l": false}` turns off one constraint.
  Rotations you key on IK-driven bones are overridden while IK is on.

---

## 8. Poses

A **pose** is a named, reusable state of the rig. Anims key poses (§9.2), which is the most robust way to author: think in key drawings, then time them.

```jsonc
"poses": {
  "guard":  { "hips": { "y": 10 }, "torso": { "rot": 6 },
              "upper_arm_r": { "rot": -30 }, "lower_arm_r": { "rot": -75 }, "hand_r": { "frame": "fist" },
              "ik_foot_r": { "pos": [22, 0] } },
  "windup": { "extends": "guard", "upper_arm_r": { "rot": -195 }, "mouth": { "frame": "grit" } }
}
```

* The body is `{bone_or_slot: {channel: value}}`, using the same channels and value formats as tracks (§9.3). The channel name says whether you mean the bone or the slot: `rot` is a bone channel, `frame` a slot channel.
* Values are **deltas from the rest pose**: `rot` adds to the rest rotation, `scale` multiplies.
* **A pose is a complete state.** When a pose is keyed, every channel that any pose in that anim mentions, but this pose doesn't, goes back to rest.
* `extends` copies another pose first. `rest` is built in: all deltas 0, slots at their defaults.
* Poses may be defined in `character.json` or in pose-library files in `anims/`. Names are global and unique.
* The `"*"` target is not allowed in poses; use an anim track.

---

## 9. Anims: keyframes, tracks, layering

### 9.1 Anim object

```jsonc
// anims/attack.json  (the file name is the anim name)
{
  "frames": 36,                 // length; frames 0..35 are exported (required when "loop": true)
  "fps": 30,                    // default: character "fps" (30)
  "loop": false,                // authoring intent: seamless wrap from the last key to the first
  "ease": "linear",             // default easing for this anim's continuous keys
  "poses":  [[0, "guard", "cubic_out"], [9, "windup"], [17, "strike", "back_out"], [36, "guard"]],
  "tracks": { "sword": { "z": [[0, 0], [5, -100], [15, 0]] } },
  "events": { "hit": 17, "fx": 15, "sfx_whoosh": 14 },   // or [[17, "hit"], ...]; "sfx_*" = sound cues (9.4)
  "aliases": ["attack1"],                   // export the same frames under extra names
  "ik": true,                               // or false, or {"leg_l": false}
  // --- r5 additions (all optional) ---
  "segments": {                             // export frame ranges [start, end) as separate anims (9.1.1)
    "attack_pre": [0, 11], "attack": [11, 21], "attack_pst": [21, 36],
    "attack1": [0, 36]                      // a whole-range segment may overlap the others
  },
  "track_groups": { "flash": ["*.add"] },   // named groups export settings can drop (9.1.2)
  "allow_slide": [[32, 50]],                // frames where planted feet may move on purpose (QA, 14.2)
  "spawn": [[14, "saela_fx", "slash"], [6, "saela_fx", "tide_back", "back"]]   // FX-bank anims (11.1)
}
```

#### 9.1.1 Segments: `X_pre` / `X` / `X_pst` from one action

Klei names three-part actions `X_pre`, `X`, `X_pst` (INTEGRATION.md 4.4, 5.4) and remaps expect them.
Author the action **once** and cut it with `segments`: `{name: [start, end]}` (end exclusive) or
`{name: {"range": [s, e], "loop": true, "aliases": [...]}}`.

* With `segments`, the anim is **not** exported under its own name unless a segment carries that name
  (Saela's `attack` anim exports `attack_pre`, `attack`, `attack_pst` and the whole cut as `attack1`).
  Put aliases on segments; an anim-level `aliases` next to `segments` is an error.
* Events, sound cues and spawns are **rebased** to each segment's frame 0 in the sidecar (§14).
* `"loop": true` marks a held loop such as `defend` or `stunned`; make the poses at `start` and `end` equal.
* Previews show each segment from the zip plus the whole action from the source rig (`<anim>_whole_sheet.png`);
  on the command line the whole authored action is `<anim>@all` (`griftanim preview ... --anim attack@all`).

#### 9.1.2 Track groups

`"track_groups": {"flash": ["*.add"]}` names tracks (`"target.channel"`) so a build can drop them with
`"export": {"disable_track_groups": ["flash"]}`. Saela's baked red damage flash is in `flash`: if the
engine already flashes damaged fighters (OPEN), rebuild without it instead of editing every anim.

#### 9.1.3 A shared motion library

`anim_files` globs may point outside the character, e.g.
`"anim_files": ["anims/*.json", "anims/*.jsonc", "../_lib/humanoid/anims/*.json"]` (paths are relative to
the character directory). `characters/_lib/humanoid/anims/` holds engine-generic anims (`defend_action`,
`stunned_action`, `hit_mid_pst_stunned`, `step_forward`, `step_back`) written **only** in terms of pose
names and standard bones/slots; each file's header states its contract (e.g. poses `guard`, `defend`,
`stunned`, `recoil`, `lean_fwd`, `lean_back`; bones `hips`, `torso`, `head`, `ik_foot_r`, `ik_foot_l`;
slots `eyes`, `brows`). A new character gets the whole Tier-1 set by defining those poses in its own
`poses.jsonc`. Character-specific secondary motion (hair, sash) is not in the library; add an override
anim in the character if the library version looks stiff.

* **Time is in frames**, starting at 0.
  * Keys may sit at fractional times; frames are sampled at whole numbers.
  * Anim frame *k* is shown at time `k / fps` (FORMAT.md 5.5).
* Without `frames`, a non-looping anim ends at its last key, inclusive.
* **Non-looping:** before the first key a channel holds the first key's value, after the last key the last value.
* **Looping (`"loop": true`):**
  * After the last key the channel interpolates toward the first key, one period (`frames`) later, so the cycle is seamless.
  * A key exactly at `t = frames` is allowed. It is the seam and should equal the key at 0; the tool warns if it doesn't.
  * The `looping` byte written to `anim.bin` stays 0 like every Klei sample, because looping is chosen by Lua at play time (INFERRED).
  * `"export": {"write_loop_flag": true}` writes 1 for an in-game test.

### 9.2 Keys

A track is a list of keys in increasing time:

```jsonc
[[0, 0], [10, 25, "back_out"], [16, 20], {"t": 24, "v": 0, "ease": "inout"}]
//  [frame, value]   [frame, value, ease]   object form
```

* The **ease on a key shapes the segment that starts at that key** (Flash and Spine convention).
  For a bounce *landing* at frame 36, put `"bounce_out"` on the key at frame 24 where the fall starts, not on the key at 36.
* Pose keys use the same form with a pose name as the value: `[9, "windup", "sine_inout"]`.

### 9.3 Channels

| Target | Channel | Value | Combine (pose + track + rest) | Default ease |
|---|---|---|---|---|
| bone | `pos` | `[dx, dy]` | add | anim `ease` |
| bone | `x`, `y` | number (not together with `pos` on one bone) | add | anim `ease` |
| bone | `rot` | degrees, + = clockwise | add | anim `ease` |
| bone | `scale` | number or `[sx, sy]` | multiply | anim `ease` |
| bone | `sx`, `sy` | number | multiply | anim `ease` |
| bone | `skew` | degrees (SVG skewX) | add | anim `ease` |
| slot | `frame` | frame name or index; numbers may be fractional (floored) | track replaces pose | **step** (give an ease to tween a flipbook) |
| slot | `visible` | true / false | track replaces pose | always step |
| slot | `z` | number | track replaces pose | always step |
| slot | `alpha` | 0..1 | multiply | anim `ease` |
| slot | `tint` | `[r, g, b]` 0..1 or `"#rrggbb"` (multiply colour) | multiply | anim `ease` |
| slot | `add` | `[r, g, b]`, `[r, g, b, a]` 0..1 or `"#rrggbb[aa]"` | add | anim `ease` |
| `"*"` | `alpha`, `tint`, `add` | as above, applied to **every** slot after its own colour | as above | anim `ease` |

**Layering:** final value = rest ⊕ pose track ⊕ explicit track, where ⊕ is the "combine" column.
* You can key poses and still add a breathing `y` track on `hips`, or an extra flick on `head`; the two add up.
* For `frame`, `visible` and `z`, an explicit track wins over the poses for the whole anim.

**Rotation path:** rotations interpolate numerically, with no shortest-path wrapping.
* `-30 → 165` swings **clockwise** through 195°.
* `-30 → -195` reaches the same angle **counter-clockwise**.

Choose the sign that makes the limb travel the way you want. The test rig's wind-up had exactly this bug: the arm went down and back instead of up the front. Check arcs in the contact sheet.

### 9.4 Events

The format has **no event track** (FORMAT.md 5.9, CONFIRMED by byte coverage). Events are written to sidecar files for Lua (§14):
* hit frames;
* FX spawn frames (and, with `spawn`, which FX-bank anim to start there);
* sound cues;
* the `collapse` moment.

**Sound cues** are events whose name starts with `sfx_`. Standard names: `sfx_whoosh`, `sfx_impact`,
`sfx_step`, `sfx_cloth`, `sfx_land`, `sfx_draw`, `sfx_sheathe`, `sfx_vocal_effort`, `sfx_vocal_hurt`,
`sfx_vocal_death`, `sfx_magic`; any other `sfx_*` name must be listed in the character's `"sounds"`
map. The sidecar lists them separately (`"sounds": {"sfx_step": [15]}`), and `"sounds": {"sfx_step":
"event:/..."}` in character.json maps cues to FMOD event paths once the game's scripts show how mods
play sounds (OPEN; null until then).

Event frames are whole frame numbers inside the anim. The previews print `EVENT: <name>` on those frames.
Damage timing in the engine is OPEN (INTEGRATION.md 4.4). The events are our record of intent for the mod's Lua.

### 9.5 Measuring poses: `inspect`

Eyeballing a contact sheet is not enough for contacts: a body that floats 40 units above the ground, or a hand that sinks 20 units into it, is easy to miss at thumbnail size. `inspect` prints the numbers:

```bash
$G inspect characters/_rigtest --pose down                 # a pose on its own
$G inspect characters/_rigtest --anim defeat --frame 30    # any anim frame (aliases work); --json for scripts
$G inspect characters/_rigtest --pose down --want hair_tail_1=-250,-11,92
```

* **bones:** world origin `x, y`, rotation (angle of the bone's local +x axis, + = clockwise) and scale. Everything is in rig units, +y down, ground at y = 0.
* **slots**, front to back: frame, z, alpha, and the extent of the slot's **ink** (`x0 x1 top bottom`). Ink means pixels with alpha ≥ 128, so the transparent pad and soft edges do not count. `bottom` > 0 is below the ground, and lines more than 4 units below are flagged. The last line gives the lowest slot and the ink bounds of the whole figure.
  * In `_rigtest`, standing feet touch at `bottom` = 2.0: half the 3-unit outline sits below y = 0. Aim lying bodies, dropped props and spread hair at roughly −5..+3.
* **`--want BONE=x,y[,rot]`** solves the **pose values** that put `BONE`'s origin at world `(x, y)`, and its +x axis at world angle `rot`, given where its parent is in that pose.
  * The output is a deltas-from-rest line to paste into the pose, e.g. `"hair_tail_1": {"pos": [0.0, 0.0], "rot": 152.0}`. That is how the `down` pose's ponytail was laid along the ground, pointing away from the head (world angle 92°).
  * Typical uses: a held prop resting on something in a static pose, a hand on a hip, hair or a cape lying on the ground. For a prop that *leaves* the hand, use a handoff slot (§11).
  * Other keys on the same bone add on top of these values. IK-driven bones are overridden.
  * `rot` ± 360 reverses the swing direction (§9.3).

`tests/test_authoring.py::test_rigtest_ground_contact` runs this check on every frame of `_rigtest`. Copy that test for real characters.

---

## 10. Easing reference

| Spec | Shape | Typical use |
|---|---|---|
| `linear` | constant speed | mechanical moves, flipbook tweens |
| `step` (`hold`) | jump at the next key | swaps, holds, limited animation |
| `in`, `out`, `inout` | cubic ease (aliases `ease_in`, `ease_out`, `ease_in_out`) | general motion: `out` = fast start / soft stop |
| `quad_*`, `cubic_*`, `quart_*`, `quint_*` | power curves, `*` = `in`, `out`, `inout` | stronger = higher power |
| `sine_*` | gentle | breathing, idles, floating |
| `expo_*`, `circ_*` | very sharp | strikes (`expo_in` into contact), snaps |
| `back_in` (`anticipate`) | dips backwards first | anticipation inside one segment |
| `back_out` (`overshoot`), `back_inout` | passes the target and settles | strikes, landings, head turns; `["back_out", 2.5]` = more overshoot (default 1.70158 ≈ 10 %) |
| `elastic_*` | wobbles; `["elastic_out", 0.4]` = period | springy props, hair, cartoony hits (use sparingly) |
| `bounce_*` | bounces | falls, dropped objects |
| `smooth` (`smoothstep`), `smoother` | S-curves | camera-like moves, slow turns |
| `["steps", n]` | n equal holds within the segment | "on twos" feel, stutter |
| `["bezier", x1, y1, x2, y2]` | CSS cubic-bezier | anything custom (x1, x2 in 0..1) |

Unknown names fail with suggestions. `easing.py` has the formulas.

---

## 11. Symbol swaps, flipbooks, effects, colour

* **Swaps** (mouth, eyes, hands, weapon states): give the part several frames and key `frame` on the slot.
  Steps are the default, so `[[0, "open"], [30, "closed"], [33, "open"]]` is a blink.
* **Flipbooks** (FX, cloth flaps drawn frame by frame): number the frames and tween `frame` linearly.
  `"frame": [[15, 0, "linear"], [19, 3]]` plays frames 0, 0, 1, 2, 3 over frames 15–19.
* **Show and hide:** use `visible` (step), or fade with `alpha`. Invisible or fully transparent slots are not written at all, which keeps `anim.bin` small.
* **Props that leave the hand (handoff slots).** The format has no re-parenting, and a slot stays on its bone. To drop, throw or pick up a prop:
  1. Add a second slot with the **same part** on a bone parented to `root`, with `"visible": false`. Two slots sharing one part cost no atlas space.
  2. On the release frame, step the held slot to `visible: false` and the free slot to `true`.
  3. Key the free bone's **first key to exactly where the held prop was** on that frame. Read the held bone's world `x y rot` from `inspect --anim ... --frame N`.
  4. Animate the free bone in **world space**: `x` with a gentle ease, `y` with `quad_in` for gravity, landing, bounce and slide.

  `_rigtest`'s defeat drops the sword this way at frame 25; a test checks the handoff is seamless (ink within 1.5 units).
  **Don't** fake a drop by keying the weapon helper bone's local offset across a moving hand. The offset is interpolated in the hand's rotating space, so the world path bulges. We measured the sword sinking 24 units into the ground, and the pose's `bounce_out` made it slide back and forth with the body. A 1-frame handoff avoids both.
* **Colour:** Flash semantics on straight RGBA, `out = in · mult + add`, with `mult = (tint, alpha)` (FORMAT.md 5.3, CONFIRMED order and maths).
  * Hit flash on the whole body: `"*": {"add": [[0, [0.85, 0.2, 0.2, 0]], [8, [0, 0, 0, 0]]]}`.
  * Silhouette: `tint [0,0,0]` plus an `add` colour.
  * Fades: `alpha`.
* **Effects go in a separate FX bank** (r5 rule, matching ART_STYLE 7 and the user's practice): trails, smears, projectiles, auras and area layers are **separate effect assets** positioned and timed by Lua, so they can be moved to the target formation, sorted in front of or behind the fighter, and cleaned up independently (write-up §3). They also stop FX from eating the body atlas (Saela's FX took half of a 2048x1024 atlas; body-only she fits 1024x1024).
  * The **only** exception: an effect that is literally part of a body part's colour, such as the lumin edge flare on Saela's blade (an `add` colour track on the `sword` slot).
  * Build each FX bank as its **own small character directory**: bones plus slots, no humanoid rig, its own zip, `profile: "none"`, often `texture_scale` 0.5–0.75 (soft shapes need few texels; keep outlines ≥ 1.5 texels). Example: `characters/saela_fx`.
  * Draw FX art in **fighter space** (pivot 0,0 = the fighter's origin) so Lua can spawn the anim at the fighter's position with the fighter's facing. A slash smear can then be traced from the real blade path (Saela's `make_parts.py` evaluates the rig to do it).
  * In the body anim, `"spawn": [[frame, "fx_bank_id", "fx_anim", "front"|"back"|"target"]]` records what Lua must start and where: `back` = behind the fighter, `target` = on the target formation. The sidecar carries it (§14); `pack` writes `<anim>_fx.gif`/`_fx_sheet.png` composites when the FX bank's zip exists next to the body zip (pack the FX bank first). Composites use the source rig for the body and the FX zip for the effects; `target` FX are drawn 360 units in front.
  * Name FX parts/slots `fx_*` and FX anims plainly (`slash`), so no anim shares a name with a part (an error).
* **Glow layer:** a part with `"channel": "glow"` is tagged like Klei's `drusk*_glow` symbols. Draw emissive parts twice, a colour version and a glow twin on a slot just in front of it.
  Whether the engine tints or blooms the glow channel (and whether glow art should be white or coloured) is OPEN; see TEX.md T3.
* **Runtime tints** (`skin_colour`, `hair_colour`, `base_glove`) belong to Klei's person builds. Their channel names are OPEN.
  For creature-style builds (INTEGRATION.md 7), bake the final colours into the art.

---

## 12. Recommended humanoid rig and naming rules

**Naming (CONFIRMED where it matters for the format; the rest is house style):**
* Part, slot, bone, pose and anim names are lower-case `snake_case`, `[a-z][a-z0-9_]*`. The tool enforces it.
* The character `id` may start with `_` or a digit (`_rigtest`).
* `build_name` should carry a mod prefix, `mymod_<id>`, against clashes with vanilla names (FORMAT.md 11, INFERRED).
* Sides: `_r` is the character's right side, which is the **near side** (drawn in front of the torso) when facing right. `_l` is the far side, behind, drawn ~5–8 % darker (ART_STYLE 5).
  These are our names; Klei's rig names are OPEN, so recheck if we ever target Klei's shared `med_combat_*` banks.
* Three-part actions use `X_pre`, `X`, `X_pst` (never `_post`) (INTEGRATION.md 5.4).

**Bones** (positions from the 460-unit test rig, 7–7.5 heads tall per ART_STYLE 7):

| Bone | Parent | Rest pos (example) | Notes |
|---|---|---|---|
| `root` | none | (0, 0) | ground, between the feet |
| `hips` | root | (0, −230) | pelvis centre; move it to crouch or bob |
| `torso` | hips | (0, −10) | waist joint; chest art points up |
| `neck` | torso | (4, −140) | |
| `head` | neck | (0, −20) | base of the skull |
| `upper_arm_r/l` | torso | (±6, −128) | shoulders |
| `lower_arm_r/l` | upper_arm | (0, 80) | elbows |
| `hand_r/l` | lower_arm | (0, 72) | wrists |
| `weapon` | hand_r | (0, 12) | grip centre (palm) |
| `thigh_r/l` | hips | (±10, 6) | hip joints |
| `shin_r/l` | thigh | (0, 105) | knees |
| `foot_r/l` | shin | (0, 105) | ankles; foot art points forward (+x) |
| `ik_foot_r/l` | root | the rest ankle positions | IK targets (§7) |
| `hair_tail_1`, `hair_tail_2` | head, hair_tail_1 | (−27, −40) rot 30; (0, 58) rot 10 | `_rigtest`'s ponytail chain: back of the skull, hanging down and back (§15 secondary motion) |
| `sword_drop` | root | (0, 0) | `_rigtest`'s world-space bone for the handoff slot `sword_free` (§11) |
| optional | | | `hair_back`, `hair_front`, `hair_tip_*` (under head), `cape_1..n` (chain under torso), `scarf_*`, `accessory_*`, `fx` (under root) |

**Slots, back to front** (the test rig's order; adjust per design):

| Order | Slots |
|---|---|
| back | `hair_back` / `hair_tail_2`, `hair_tail_1`, `cape_*`, far arm `upper_arm_l`, `lower_arm_l`, `hand_l` |
| | far leg `thigh_l`, `shin_l`, `foot_l` |
| | `hips`, near leg `thigh_r`, `shin_r`, `foot_r` |
| | `torso`, `neck`, `head` |
| | face: `eye_*` / `brow_*` / `mouth` / `nose`, then `hair_front` |
| | `weapon` art (and its hidden handoff twin, e.g. `sword_free`), near arm `upper_arm_r`, `lower_arm_r`, `hand_r` |
| front | `fx_*` (z 100) |

**Part frames** (ART_STYLE 5):
* eyes: `open`, `half`, `closed`, `angry`, `surprised`, `hurt`;
* brows (their **own part, drawn over the fringe**, anime-style; Saela r5): `neutral`, `angry`, `sad`/`worried`, `raised`, plus `knit` (pain) and `soft`;
* mouth: `closed`, `talk_a`, `talk_e`, `talk_o`, `grin`, `grit`, `open`;
* hands: `open`, `fist`, `grip`, `point`.

Hands may come from Klei's shared glove system in person builds (OPEN). In our creature-style builds they are ordinary parts.

---

## 13. Anim names Griftlands asks for

Set `"profile"` so `pack` warns about missing names (**every real character sets one**; `"none"` silently
hides missing engine anims, which is how Saela shipped with 11 of 14 Tier-1 names missing before r5):
* `"combat"`, `"dialog"`, `"boss_slide"` or `"none"`, or a list such as `["combat", "dialog"]`;
* the name lists come from INTEGRATION.md 5.5, INFERRED from mod Lua; re-check against the game's scripts.

Use `aliases` to export one anim under several names (e.g. `defeat` with `["death"]`), and `segments`
(§9.1.1) to cut one action into the names the engine plays in sequence: Saela's `hit` exports
`hit_mid` (0–7, the flinch) and `hit_mid_pst_idle` (8–23, the recovery), so an engine that plays both
gets each half once. Aliases duplicate frames in `anim.bin` (Saela: 8 names cost 732 KB before r5);
prefer Lua `anim_mapping` (INTEGRATION.md 4.5) for pure renames once the engine's lookup is known.

| Profile | Required (warning if missing) | Recommended (info) |
|---|---|---|
| combat | `idle, hit_mid, hit_mid_pst_idle, hit_mid_pst_stunned, defend_pre, defend, defend_pst, stunned_pre, stunned, stunned_pst, step_forward, step_back, death, taunt` | `surrender, riposte, attack1, run_forward` |
| dialog | `idle_neutral` | `idle_angry, portrait_neutral, portrait_angry, idle_side` |
| boss_slide | `pre, idle` | `pre_fx, idle_fx` |

Attack anims (`slash`, `slash_pre`, …) are whatever our own attack defs name (INTEGRATION.md 4.4).
For stance characters, make the `_pst` and recovery anims end exactly on the pose the next anim starts with (the write-up's rule). Keying both with the same pose name guarantees it.

---

## 14. Outputs: zip, sidecars, previews, verification

`pack characters/<id> -o out/<id>.zip` writes:

| File | Content |
|---|---|
| `out/<id>.zip` | `anim.bin`, `build.bin`, `atlas0.tex` (and `atlas1.tex`, … if needed); mod-ready (INTEGRATION.md 3 explains the `CreateCreatureBuild` hookup) |
| `out/<id>.anim_meta.json` | per exported anim: frames, fps, seconds, loop intent, events `{name: [frames]}`, sound cues `sounds`, FX `spawn` list, `alias_of`, `segment_of`/`source_frames`; plus `element_order`, `fight_data` (from `"fight"`) and `sound_events` (from `"sounds"`) |
| `out/<id>_anim_meta.lua` | the same data as a Lua file returning a table, for the mod, e.g. `["attack"] = { ..., events = { ["hit"] = { 17 } } }` |
| `<char>/preview/<anim>.gif` | every frame, **rendered from the zip**, one common scale for all anims, ≤ 600 px tall, < 2 MB |
| `<char>/preview/<anim>_sheet.png` | up to 24 evenly spaced frames with frame numbers, ≤ 600 px tall; events in the title |
| `<char>/preview/rest_pose.png` | the skeleton over the rest pose (§5) |
| `<char>/preview/parts.png` | every part frame with its pivot |
| `<char>/preview/atlas0.png` | the packed atlas with outlined, labelled rects |
| `<char>/preview/<anim>_whole_sheet.png` | for anims cut into segments: the whole authored action (source rig) |
| `<char>/preview/<anim>_fx.gif`, `_fx_sheet.png` | body + spawned FX-bank anims (needs `out/<fx bank>.zip`) |
| `<char>/preview/report.json` | counts, atlas size, warnings, profile issues, verification, **QA metrics** (§14.2), timings |

What the compiler writes into the bins (FORMAT.md 11 writer checklist, all CONFIRMED by our reader):
* symbols are sorted by hash;
* contiguous frame timelines with `duration = 1`;
* blank frames use `0xFFFFFFFF`;
* `root_symbol = "character"`, `frame_rate = 30`, `looping = 0`;
* elements front to back (or back to front with `export.element_order = "back_first"`, FORMAT.md 5.2.1) with `tz = index`;
* colours stored ABGR;
* layer = slot name;
* frame bbox = the union of the quads inset by the 4-unit pad (as Klei's exporter does).

**Verification** (`report.json` → `verify`; on by default, `--no-verify` to skip):

1. `strict_parse`: the zip re-opens with the strict reader. Every byte is consumed and the header totals are exact.
2. `build_bytes_roundtrip`, `anim_bytes_roundtrip`, `tex_roundtrip`: parse → write gives identical bytes.
3. `no_validation_errors`: names, hashes, timelines, UVs, materials, texture size.
4. `all_anims_present`: including aliases.
5. `render_zip_matches_source`:
   * every anim is rendered **from the zip** (build, atlas, UVs, encoded texture, anim.bin);
   * and again **from the source rig** (the pose evaluator plus unpacked part rasters, with no bins or atlas);
   * the two are pixel-diffed (16 frames per anim by default; `--verify-all` diffs every frame).
   * The rule is max diff ≤ 2 for `--format bgra` (lossless, for testing) and PSNR ≥ 32 dB per frame for DXT5.
   * Measured on `_rigtest`: bgra max diff 1 on all 168 frames; DXT5 41.8–46.5 dB. Isolated pixels differ by up to ~90 on tiny multicoloured text and rings, which is DXT5 block error as TEX.md predicts.

**Independent cross-checks.** The review's standalone parser now lives in the repo as
`tools/griftanim/tests/independent_parse.py` (shares no code with the writer) and
`tests/test_independent.py` runs it on a fresh `_rigtest` compile and on every zip in `out/`: 0 leftover
bytes, exact header totals, every hash equal to sdbm of its string, `tz == index`, every element
resolving to a build frame, and element data identical to what `griftanim` reads. The one-off checks
below were done in the session scratchpad:
* Pillow's DDS decoder gives bit-identical pixels to ours on `atlas0.tex`, and the KTEX header size equals the DDS size.
* Two compiles give byte-identical `anim.bin`, `build.bin` and `atlas0.tex`: the compile is deterministic.
  * On Saela's 2048×1024 atlas, ImageMagick's multithreaded cluster fit picked different endpoints for 5 bytes between runs.
  * `tex.py` therefore runs `convert` with `MAGICK_THREAD_LIMIT=1`. Repeated packs are now byte-identical (checked 4×).
* A ~60-line renderer written from FORMAT.md alone matches `griftanim`'s renderer on 15 frames:
  * it has its own bin reader, Flash matrix, centre-based rects, element 0 in front and nearest sampling;
  * content bboxes agree within 1 px and centroids within 0.6 px;
  * every large pixel difference lies within 2 px of an edge (sampling).

  This guards against a convention bug shared by the source renderer and the zip renderer.

### 14.2 Automated QA (`griftanim qa`, and warnings in `pack`)

`griftanim/qa.py` turns the review's probes into checks that run on every pack (as warnings) and in the
per-character tests. Thresholds are constants at the top of the module; `"qa": {"disable": [...]}`
switches checks off by name (the labelled `_rigtest` and FX banks disable the art checks).

| Check | Measures | Warns when |
|---|---|---|
| `line_core` | darkest opaque pixels | max(RGB) > 20 (Klei lines are black) |
| `stroke` | silhouette stroke width (min of h/v run), needs `qa.head_height` | off 0.018 × head height by > 40 % |
| `grain` | 5x5 luminance std inside flat fills | median outside 1.5–3.5 or p90 > 5 |
| `saturation` | fill HSV saturation | median > 40 %, or > 2 accent hues above 60 % |
| `margin` | raster borders | ink inside the pad |
| `shadow` | per material in `qa.materials` (`{name: [base, shadow]}`): share of its pixels in the shadow tone | overall < 25 % (Klei's graphic shadow masses cover roughly a third to a half) |
| `skate` | feet = IK end bones (or `qa.feet`); planted = lowest ink within 3 units of y = 0 on consecutive frames | sideways motion > 1 unit/frame totals > 3 units outside `allow_slide` |
| `idle` | looping `idle*` anims: slot pivot travel vs figure height | head < 1.5 %, or no slot ≥ 3 % (a frozen-looking idle at combat size) |

**Before handing over a character, check that:**
* `pack` exits 0 and `verify.ok` is true;
* there are no warnings you can't explain;
* every pivot cross in `parts.png` sits on its joint;
* every ring is on its "+" in `rest_pose.png`;
* every sheet reads clearly: silhouettes, arcs, contact frames, no popping at loop seams, no limbs passing through the body in the wrong layer;
* you looked at `<anim>.gif` frames at full size for at least the key frames (`preview --frames`).

---

## 15. Animation craft at 30 fps (practical rules)

These are standard animation practice, sized for Griftlands' 30 fps full-keyframe format:

* **Idle loops:** 40–60 frames, `"loop": true`, `sine_inout`.
  * Size amplitudes **relative to the figure height H** (r5: the old "3–6 unit dip" made Saela's idle read frozen at ~0.5 px/unit): hips dip 2–3 % of H (10–14 units on a 470-unit figure), torso and head 3–5°, a weapon tip sway of 3–5 % of H, hair and sash 8–12° trailing 4–6 frames, and one weight shift onto the back foot per loop. The QA `idle` check wants the head to travel ≥ 1.5 % of H.
  * Offset the head and arm keys by 2–6 frames from the hips so the motion overlaps.
  * Blink every 2–4 s, for 3 frames.
* **Attacks:**
  * anticipation (wind-up) 6–10 frames, then a **hold** of 2–4 frames on the same pose;
  * the strike in **2–4 frames** with `cubic_in` into the contact frame. Over a 4-frame strike, `cubic_in` shows the blade at 12 % and 42 % of its travel on the two frames before contact. `expo_in` shows 3 % and 18 %, which is a near-instant snap; use it only for a smear-frame style;
  * trailing FX (slash arcs, speed lines) start on the first frame the blade has visibly moved, never before, and their leading edge should sit at the blade. `_rigtest`'s arc slot is rotated −25° for this;
  * an **overshoot** (`back_out`) into the follow-through;
  * recovery in 10–14 frames.
  * Put the `hit` event on the contact frame. A 30–40-frame attack reads well.
* **Hits:** a reaction peak at frame 2–4 (`cubic_out`), then a recovery of 10–16 frames. Flash with `"*".add` for 4–8 frames. Swap to the hurt face.
* **Arcs:** limbs travel on arcs, never in straight lines between distant poses. Add an intermediate pose, or choose the rotation sign (§9.3), when the contact sheet shows a limb crossing the body.
* **Secondary motion** (hair, cape, scarf, ponytail). There is no physics; it's keyed, on a chain of 2–3 bones (`hair_tail_1` → `hair_tail_2` in `_rigtest`).
  * Child keys are **local** to the parent. "Following the parent's motion late" therefore means the child first rotates **opposite** to the parent's move (it drags). About 3–5 frames later it swings past in the parent's direction (overshoot), then settles in smaller swings.
  * Each segment down the chain is **2 frames later** and about 10–30 % bigger than the one above. Use `sine_inout` between the swings.
  * `_rigtest` `hit.json`: the body is jerked back at frame 3, so `hair_tail_1` is −28° at frame 3, +14 at 8, −5 at 13 and 0 at 20. `hair_tail_2` is −30 at 5, +18 at 10, −6 at 15 and 0 at 20. `idle.json` uses the gentle version: 4° and 6°, 4 and 8 frames behind the head.
  * **Hair hangs with gravity.** A pose that tilts the head a lot must counter-rotate the hair chain, or the hair sticks out rigidly. `_rigtest`'s `kneel` bows the head about 50°, so the pose sets `hair_tail_1` to −45. Check the hair bones' world `rot` with `inspect`: at rest it is +30° (hanging down and back), and it should stay near that unless the hair is meant to fly.
* **Scale is inherited.** A `scale`/`sx`/`sy` key on a bone scales all its children. A non-uniform scale on a bone with rotated children **shears** them.
  * Squash and stretch bones near the end of a chain. `_rigtest` `hit` squashes `head` to `[1.07, 0.93]`: the face slots squash with it, and the ponytail, a rotated child, shears by a few percent, which is invisible at this size.
  * For stronger squashes, hang only the slots that should squash from a helper bone and scale that bone.
* **Holds and limited animation:** a pose held for 3–6 frames with a tiny drift (1–2 units) reads better than a dead freeze. `["steps", n]` gives a deliberate stutter.
* **Weight:**
  * crouch with `hips.y` while IK keeps the feet planted;
  * **a planted foot never slides.** To move a foot, lift it: add a `y` track on its IK target (e.g. `[[11, 0, "sine_out"], [13, -26, "quad_in"], [15, 0]]`) over the frames its `x` changes, and land it on the hit frame. If two poses put a foot in different places, insert a pose that keeps it where it was, then step (Saela's `recover`, `recoil_settle`). Declare deliberate slides (a fall) with `"allow_slide"`; the QA `skate` check catches the rest;
  * keep IK targets **within reach** (thigh + shin): an unreachable target leaves the foot hanging wherever the hips drag it, which reads as a slide;
  * lunge by moving `ik_foot_r` forward and `hips` forward and down together;
  * fall by moving and rotating `hips`, sliding the foot targets along y = 0, rather than rotating `root` (the test rig's defeat does this).
* **Silhouette:** check the sheet as thumbnails. A pose that does not read at thumbnail size will not read at combat scale (ART_STYLE 5: ~230 px figures in combat).

---

## 16. What is confirmed, what is not

| Item | Status |
|---|---|
| Byte layout of everything we write; strict re-read; byte-exact rewrite | CONFIRMED (tests, both real samples) |
| Matrix order, y-down space, centre-based build rects, ABGR colour, symbol sort, hash table | CONFIRMED (FORMAT.md) |
| Our zip renders like the source rig (lossless: max diff 1/255) | CONFIRMED (`verify`) |
| Element 0 drawn in front | **INFERRED (strong)**: FORMAT.md 5.2; switchable (`export.element_order`), test banks `out/_rigtest_front0.zip` / `_rigtest_back0.zip` |
| Frame bbox matches Klei's | axis-aligned frames CONFIRMED (union minus pad); rotated FX frames: Klei's is tighter (FORMAT.md 5.8) |
| `step_forward`/`step_back` move the fighter themselves | **INFERRED**: the library steps are in place |
| Origin at the feet for combat anims; world scale; `battle_scale` | **OPEN**: test in game with `_rigtest` |
| Which anim names the engine requests; what happens when one is missing | **OPEN**: INTEGRATION.md 5.3, 6 |
| `looping` byte, `root_symbol`, frame bbox: runtime use | **OPEN**: we copy the samples (0, `character`, padded union) |
| Glow/colour channel behaviour, runtime tints | **OPEN** |
| DXT5 KTEX written by us loads in game | **INFERRED**: same layout as the shipped samples except the zeroed `IMAGEMAGICK` tag (TEX.md T1) |
| Multi-atlas banks (`atlas1.tex`) | **INFERRED legal**, untested |
| Events | not in the format (CONFIRMED); sidecar only |

**First in-game test (suggested):**
1. Register `out/_rigtest_front0.zip` and `out/_rigtest_back0.zip` as two creature builds (INTEGRATION.md 4.8 template; their build names differ). Their labelled parts make draw order, facing, origin and scale visible at a glance; exactly one of the two should look right. `out/_rigtest.zip` is the front-first default (same content as `_front0`).
2. Run the anim-request logger from INTEGRATION.md 6.4.
3. Compare the screenshot with `characters/_rigtest/preview/idle.gif`.

---

## 17. Reference: every key

**`character.json` top level**

| Key | Default | |
|---|---|---|
| `format` | `"griftanim.character/1"` | |
| `id` | directory name | `[a-z0-9_]+` |
| `build_name` | id | written into `build.bin`; use a mod prefix |
| `description` | none | free text |
| `scale` | 1.0 | build units per rig unit |
| `texture_scale` | 1.0 | atlas texels per build unit (0.001..16) |
| `fps` | 30 | default anim frame rate |
| `facing` | `"right"` | `"left"` is warned about |
| `profile` | `"none"` | `combat`, `dialog`, `boss_slide`, `none`, or a list (§13) |
| `atlas` | below | |
| `export` | below | |
| `fight` | none | `fight_data` sizing hints copied into the sidecar: `battle_scale`, `status_widget_dx/dy`, `status_widget_head_dx/dy`, `shadow_scale`, `shadow_symbol`, `approach_distance`, `death_fade_delay/time`, `scale_adjust`, `character_offset` (game units, INTEGRATION.md 4.3; placeholders until tuned in game) |
| `sounds` | none | `{"sfx_cue": "event:/..." or null}` (§9.4) |
| `qa` | none | `disable` (check names), `head_height`, `head_slot`, `figure_height`, `feet`, `materials` (§14.2) |
| `parts`, `bones`, `slots` | required | §4–6 |
| `ik` | none | §7 |
| `poses` | none | §8 |
| `anims` | none | §9 (or files in `anims/`) |
| `anim_files` | `["anims/*.json", "anims/*.jsonc"]` | glob list |

**`atlas`:**

| Key | Default | Meaning |
|---|---|---|
| `max_size` | 4096 | page size cap (64..8192; above 4096 warns) |
| `pot` | true | power-of-two pages (`false`: crop to a multiple of 4) |
| `square` | false | square pages only |
| `pad` | 4 | transparent px around each image |
| `spacing` | 0 | extra px between rects |
| `bleed` | 0 | px of colour bleed into the pad (keeps RGB under alpha 0) |
| `supersample` | 1 | render N× then box-filter |
| `alpha_threshold` | 0 | alpha ≤ this becomes fully transparent before trimming |
| `grain` | 0 | paper grain strength on fills (§4.2); a part's own `grain` overrides it; never applied to glow-channel parts |

**`export`:**

| Key | Default | Meaning |
|---|---|---|
| `write_loop_flag` | false | write `looping = 1` for looping anims (in-game test only) |
| `root_symbol` | `"character"` | the root string of every anim |
| `bbox_inset` | `"pad"` | frame bbox inset: `"pad"` = `pad / texture_scale`, or a number |
| `element_order` | `"front_first"` | `"back_first"` writes each frame's elements reversed (draw-order test, FORMAT.md 5.2.1) |
| `disable_track_groups` | `[]` | track groups (§9.1.2) left out of every anim, e.g. `["flash"]` |
| `mips` | 1 | DXT5 mip levels (0 = full chain); >1 is UNTESTED in game (TEX.md T0/T5) |

**Parts** (§4): `src`, `pivot`, `units`, `texture_scale`, `channel`, `grain`, `fighter_space` (art drawn in fighter space, pivot at the fighter's origin: skips the far-pivot warning), `frames`. Each frame takes `name`, `src`, `pivot`, `units`, `texture_scale`, `blank`.

**Bones** (§5): `name`, `parent`, `pos`, `rot`, `scale`, `skew`.

**Slots** (§6): `name`, `bone`, `part`, `frame`, `z`, `pos`, `rot`, `scale`, `visible`, `alpha`, `tint`, `add`.

**IK** (§7): `name`, `bones`, `end`, `target`, `bend`, `end_rot`.

**Poses** (§8): `{target: {channel: value}}` plus `extends`.

**Anims** (§9): `frames`, `fps`, `loop`, `ease`, `poses`, `tracks`, `events`, `aliases`, `ik`, `segments`, `track_groups`, `allow_slide`, `spawn`.

---

## 18. Python API, tests, credits

```python
from griftanim.character import load_character
from griftanim.compile import compile_character, CompileOptions, build_bank
from griftanim.bake import Rig, pose_anim, solve_local_delta
from griftanim.preview import SourceRenderer, pose_report
from griftanim.atlas import rasterize_character

char = load_character("characters/_rigtest")
pose = Rig(char).evaluate("attack", 17)          # .bones {name: world matrix}, .slots front->back
down = Rig(char).evaluate(pose_anim(char, "down"), 0)
solve_local_delta(char, down, "hair_tail_1", -250, -11, 92)   # -> {"pos": [dx, dy], "rot": 152.0} (pose values)
rep = pose_report(char, rasterize_character(char), anim="defeat", t=63)   # what `inspect` prints
res = compile_character("characters/_rigtest", "out/_rigtest.zip", CompileOptions(fmt="dxt5"))
assert res.ok and res.verify["ok"]
```

`tests/test_authoring.py` (87 tests) covers:
* the easing curves;
* JSONC;
* every validation error class;
* track sampling and loop wrap;
* pose/track layering;
* FK conventions (rotation sign, element order);
* z, visibility and alpha;
* IK reach and foot orientation;
* packing (no overlap, POT, page spill);
* raster trim, pad and pivot maths;
* `texture_scale` and dedupe;
* bake against rig;
* the loop flag and aliases;
* Lua escaping;
* the full `_rigtest` compile with previews;
* bone `scale`/`sx`/`skew` keys (pose × track, inherited by children), slot and global `tint`/`alpha`, and a mirrored slot (bgra zip == source);
* `pose_report` ink extents and the `--want` solver round trip;
* `_rigtest` ground contact on **every frame** of every anim, the lying end pose, and the seamless sword handoff;
* the CLI (`pack`, `preview`, `inspect`) and frame-numbered `render` output.

`tests/test_ink_grain.py` (9 tests) covers `griftanim.ink`:
* curves through their points, with corners;
* outlines outside the fill and thicker away from the light, for either winding; hidden `w=0` runs;
* brush tapers and limb caps;
* a rendered shape with its crescent, a clipped highlight and a stroke.

It also covers grain:
* off at 0, deterministic, seeded per part and frame;
* alpha untouched, black stays black, std in range;
* part override, glow exclusion, validation.

`tests/test_saela.py` (4 tests; skipped if the character is absent):
* anims and aliases;
* ground contact on every frame of every anim;
* the seamless sword handoff and the lying end pose;
* FX slots appearing only in their anims, with the slash from frame 14.

The full suite gives 172 passed.

Credits: format knowledge comes from RageLeague/GriftlandsAnimConversion and instant-noodles/gltools (MIT; read, not copied or run). See FORMAT.md.
SVG rendering uses cairosvg; DXT5 encoding uses ImageMagick when available, otherwise our numpy encoder (TEX.md).
