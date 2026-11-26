# Authoring characters for Griftlands: the `griftanim` source format

This manual explains how to make an original cut-out character (art plus animations) as **plain text files**, and how to compile it into a Griftlands anim zip (`anim.bin` + `build.bin` + `atlas0.tex`). No game, GUI or Spriter is needed.
It is written for the character-art agent, and for anyone checking that agent's work.

* Tool: `tools/griftanim`. The modules are `character.py` (source format), `atlas.py` (rasterise and pack), `bake.py` (rig to frames), `compile.py` (pack, verify and preview) and `preview.py`.
* Worked example: [`characters/_rigtest/`](../../characters/_rigtest), a labelled capsule humanoid with idle, attack, hit and defeat.
  Copy it to start a new character.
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
> * renders from the zip match renders from the source rig (max difference 1/255 with a lossless texture, ≥ 41 dB with DXT5).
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
3. Fix pivots, poses and timing.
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
* `texture_scale` changes only the **texture resolution**, never the on-screen size: `w, h` in `build.bin` are display sizes (CONFIRMED with hesh).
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
  "events": { "hit": 17, "fx": 15 },        // or [[17, "hit"], [15, "fx"]]
  "aliases": ["attack1"],                   // export the same frames under extra names
  "ik": true                                // or false, or {"leg_l": false}
}
```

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
* FX spawn frames;
* sound cues;
* the `collapse` moment.

Event frames are whole frame numbers inside the anim. The previews print `EVENT: <name>` on those frames.
Damage timing in the engine is OPEN (INTEGRATION.md 4.4). The events are our record of intent for the mod's Lua.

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
* **Colour:** Flash semantics on straight RGBA, `out = in · mult + add`, with `mult = (tint, alpha)` (FORMAT.md 5.3, CONFIRMED order and maths).
  * Hit flash on the whole body: `"*": {"add": [[0, [0.85, 0.2, 0.2, 0]], [8, [0, 0, 0, 0]]]}`.
  * Silhouette: `tint [0,0,0]` plus an `add` colour.
  * Fades: `alpha`.
* **Effects: in the bank or separate?** The user's earlier mods keep trails, projectiles, auras and area layers as **separate effect assets**. They are positioned and timed by Lua, so they can be moved to the target formation and cleaned up independently (write-up §3).
  * Put an effect **in the character bank** only when it is welded to the body pose: a slash arc that follows the swing, a muzzle flash, a glow that is part of the costume.
  * Build reusable or targeted FX as their **own small character directory**: bones plus slots, no humanoid rig needed, and their own zip. The same tool handles it.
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
| optional | | | `hair_back`, `hair_front`, `hair_tip_*` (under head), `cape_1..n` (chain under torso), `scarf_*`, `accessory_*`, `fx` (under root) |

**Slots, back to front** (the test rig's order; adjust per design):

| Order | Slots |
|---|---|
| back | `hair_back`, `cape_*`, far arm `upper_arm_l`, `lower_arm_l`, `hand_l` |
| | far leg `thigh_l`, `shin_l`, `foot_l` |
| | `hips`, near leg `thigh_r`, `shin_r`, `foot_r` |
| | `torso`, `neck`, `head` |
| | face: `eye_*` / `brow_*` / `mouth` / `nose`, then `hair_front` |
| | `weapon` art, near arm `upper_arm_r`, `lower_arm_r`, `hand_r` |
| front | `fx_*` (z 100) |

**Part frames** (ART_STYLE 5):
* eyes: `open`, `half`, `closed`, `angry`, `surprised`, `hurt`;
* brows: `neutral`, `angry`, `sad`, `raised`;
* mouth: `closed`, `talk_a`, `talk_e`, `talk_o`, `grin`, `grit`, `open`;
* hands: `open`, `fist`, `grip`, `point`.

Hands may come from Klei's shared glove system in person builds (OPEN). In our creature-style builds they are ordinary parts.

---

## 13. Anim names Griftlands asks for

Set `"profile"` so `pack` warns about missing names:
* `"combat"`, `"dialog"`, `"boss_slide"` or `"none"`;
* the name lists come from INTEGRATION.md 5.5, INFERRED from mod Lua; re-check against the game's scripts.

Use `aliases` to export one anim under several names. For example, `hit` with `"aliases": ["hit_mid"]`, or `defeat` with `["death"]`.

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
| `out/<id>.anim_meta.json` | per anim: frames, fps, seconds, loop intent, events `{name: [frames]}`, `alias_of` |
| `out/<id>_anim_meta.lua` | the same data as a Lua file returning a table, for the mod, e.g. `["attack"] = { ..., events = { ["hit"] = { 17 } } }` |
| `<char>/preview/<anim>.gif` | every frame, **rendered from the zip**, one common scale for all anims, ≤ 600 px tall, < 2 MB |
| `<char>/preview/<anim>_sheet.png` | up to 24 evenly spaced frames with frame numbers, ≤ 600 px tall; events in the title |
| `<char>/preview/rest_pose.png` | the skeleton over the rest pose (§5) |
| `<char>/preview/parts.png` | every part frame with its pivot |
| `<char>/preview/atlas0.png` | the packed atlas with outlined, labelled rects |
| `<char>/preview/report.json` | counts, atlas size, warnings, profile issues, verification, timings |

What the compiler writes into the bins (FORMAT.md 11 writer checklist, all CONFIRMED by our reader):
* symbols are sorted by hash;
* contiguous frame timelines with `duration = 1`;
* blank frames use `0xFFFFFFFF`;
* `root_symbol = "character"`, `frame_rate = 30`, `looping = 0`;
* elements front to back with `tz = index`;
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
   * Measured on `_rigtest`: bgra max diff 1 on all 168 frames; DXT5 41–46 dB. Isolated pixels differ by up to ~90 on tiny multicoloured text and rings, which is DXT5 block error as TEX.md predicts.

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
  * Breathing is a 3–6 unit `hips.y` dip plus 1–3° of torso and head rotation.
  * Offset the head and arm keys by 2–6 frames from the hips so the motion overlaps.
  * Blink every 2–4 s, for 3 frames.
* **Attacks:**
  * anticipation (wind-up) 6–10 frames, then a **hold** of 2–4 frames on the same pose;
  * the strike in **2–4 frames** with `expo_in`/`cubic_in` into the contact frame;
  * an **overshoot** (`back_out`) into the follow-through;
  * recovery in 10–14 frames.
  * Put the `hit` event on the contact frame. A 30–40-frame attack reads well.
* **Hits:** a reaction peak at frame 2–4 (`cubic_out`), then a recovery of 10–16 frames. Flash with `"*".add` for 4–8 frames. Swap to the hurt face.
* **Arcs:** limbs travel on arcs, never in straight lines between distant poses. Add an intermediate pose, or choose the rotation sign (§9.3), when the contact sheet shows a limb crossing the body.
* **Secondary motion** (hair, cape, scarf, ponytail): key the child bones with the same shape as the parent's motion, **delayed by 2–4 frames** and at 40–70 % of the amplitude, with `sine_inout`.
  Chains of 2–3 bones, each delayed a bit more, give follow-through. There is no physics; it's keyed.
* **Holds and limited animation:** a pose held for 3–6 frames with a tiny drift (1–2 units) reads better than a dead freeze. `["steps", n]` gives a deliberate stutter.
* **Weight:**
  * crouch with `hips.y` while IK keeps the feet planted;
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
| Element 0 drawn in front | **INFERRED (strong)**: FORMAT.md 5.2 |
| Origin at the feet for combat anims; world scale; `battle_scale` | **OPEN**: test in game with `_rigtest` |
| Which anim names the engine requests; what happens when one is missing | **OPEN**: INTEGRATION.md 5.3, 6 |
| `looping` byte, `root_symbol`, frame bbox: runtime use | **OPEN**: we copy the samples (0, `character`, padded union) |
| Glow/colour channel behaviour, runtime tints | **OPEN** |
| DXT5 KTEX written by us loads in game | **INFERRED**: same layout as the shipped samples except the zeroed `IMAGEMAGICK` tag (TEX.md T1) |
| Multi-atlas banks (`atlas1.tex`) | **INFERRED legal**, untested |
| Events | not in the format (CONFIRMED); sidecar only |

**First in-game test (suggested):**
1. Register `out/_rigtest.zip` as a creature build (INTEGRATION.md 4.8 template). Its labelled parts make draw order, facing, origin and scale visible at a glance.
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
| `profile` | `"none"` | `combat`, `dialog`, `boss_slide`, `none` (§13) |
| `atlas` | below | |
| `export` | below | |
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

**`export`:**

| Key | Default | Meaning |
|---|---|---|
| `write_loop_flag` | false | write `looping = 1` for looping anims (in-game test only) |
| `root_symbol` | `"character"` | the root string of every anim |
| `bbox_inset` | `"pad"` | frame bbox inset: `"pad"` = `pad / texture_scale`, or a number |

**Parts** (§4): `src`, `pivot`, `units`, `texture_scale`, `channel`, `frames`. Each frame takes `name`, `src`, `pivot`, `units`, `texture_scale`, `blank`.

**Bones** (§5): `name`, `parent`, `pos`, `rot`, `scale`, `skew`.

**Slots** (§6): `name`, `bone`, `part`, `frame`, `z`, `pos`, `rot`, `scale`, `visible`, `alpha`, `tint`, `add`.

**IK** (§7): `name`, `bones`, `end`, `target`, `bend`, `end_rot`.

**Poses** (§8): `{target: {channel: value}}` plus `extends`.

**Anims** (§9): `frames`, `fps`, `loop`, `ease`, `poses`, `tracks`, `events`, `aliases`, `ik`.

---

## 18. Python API, tests, credits

```python
from griftanim.character import load_character
from griftanim.compile import compile_character, CompileOptions, build_bank
from griftanim.bake import Rig
from griftanim.preview import SourceRenderer

char = load_character("characters/_rigtest")
pose = Rig(char).evaluate("attack", 17)          # .bones {name: world matrix}, .slots front->back
res = compile_character("characters/_rigtest", "out/_rigtest.zip", CompileOptions(fmt="dxt5"))
assert res.ok and res.verify["ok"]
```

`tests/test_authoring.py` (82 tests) covers:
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
* the CLI.

Credits: format knowledge comes from RageLeague/GriftlandsAnimConversion and instant-noodles/gltools (MIT; read, not copied or run). See FORMAT.md.
SVG rendering uses cairosvg; DXT5 encoding uses ImageMagick when available, otherwise our numpy encoder (TEX.md).
