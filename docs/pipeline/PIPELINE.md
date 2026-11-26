# From concept to a tournament-ready custom NPC: the end-to-end pipeline

This is the plan for producing our **original anime-style NPCs** for the 128-contestant tournament with
no game, no GUI and no Spriter: everything is text, code and SVG, compiled by `tools/griftanim` into
Griftlands' native animation zips (`anim.bin` + `build.bin` + `atlas0.tex`). It says, step by step, what
to run, what comes out, what is **proven** and what is **not proven until the game scripts and an
in-game test**, and it ends with the exact checklist for the day the game's Lua scripts and the user's
earlier native banks arrive.

Status labels are the ones used across `docs/pipeline/`: **CONFIRMED** (checked against the reference
code and real sample bytes, or done by a shipped mod), **INFERRED** (consistent with all evidence, not
proven), **OPEN** (unknown until we read the game scripts or test in game). Nothing we built has been
loaded in the game yet.

Companion documents: [FORMAT.md](FORMAT.md) (bins), [TEX.md](TEX.md) (textures),
[AUTHORING.md](AUTHORING.md) (the character source format and tools), [ART_STYLE.md](ART_STYLE.md)
(the look), [INTEGRATION.md](INTEGRATION.md) (Lua hookup, anim names), and the worked example
[`characters/saela/DESIGN.md`](../../characters/saela/DESIGN.md).

---

## 1. The pipeline at a glance

```
concept + DESIGN.md
   -> make_parts.py (SVG parts drawn in code with griftanim.ink; one shared rest-pose space)
   -> character.json (parts, bones, slots, IK)  [generated]
   -> anims/poses.jsonc + anims/*.json (+ shared _lib/humanoid anims)  [hand-written]
   -> griftanim preview / inspect / qa          (iterate: look at PNGs, read numbers)
   -> griftanim pack characters/<id>_fx         (FX bank first)
   -> griftanim pack characters/<id>            (combat bank: zip + sidecars + QA + verify + previews + FX composites)
   -> griftanim pack characters/<id>_dialog     (dialog build: same SVGs at 4 texels/unit)
   -> griftanim portrait characters/<id>        (600x600 PNG for a custom_portrait patch)
   -> Lua: CreateCreatureBuild + CharacterDef + fight_data + presentation glue (reads the sidecar)
   -> in-game test (throwaway save: load addon, spawn one character, one native fight, then scale up)
```

Commands below use `G="python3 -I -B tools/griftanim/bin/griftanim"` from the repo root.

---

## 2. Stage by stage

### 2.1 Concept and design doc

* Write `characters/<id>/DESIGN.md`: one-line concept, Havarian background, silhouette (three masses
  that read at ~230 px combat height), palette with base/shadow pairs, weapon, fighting style, the
  signature move, and the anim list mapped to engine names (§3).
* Originality: no existing IP. Faction fit and the tournament's "named looks" (write-up §1) decided here.
* **Proven:** nothing to prove. **Rules:** ART_STYLE.md 7 (anime in shapes only; Griftlands line, tone,
  palette and grain everywhere; hands/boots Griftlands-sized; heads counted skull-only *and* with hair).

### 2.2 Parts: SVG drawn in code

* `characters/<id>/make_parts.py` draws every part with `griftanim.ink` in **one shared rest-pose space**
  (origin on the ground between the feet, +y down, facing right): pivots are joint positions, so joints
  line up by construction. It writes `parts/*.svg`, `character.json` and `preview/model_sheet.svg`.
* Ink gives brush outlines (thicker away from the light, "lost" lit edges), one hard shadow tone as a
  crescent **plus a graphic shadow mass** with drip edges (`Ink.mass`, ~35–50 % of each form), tapered
  strokes for folds, hatching and stitching. Grain is applied at rasterisation (`atlas.grain`).
* Saela's generator is the template: palette retone function, per-part shadow-mass table, face parts
  (eyes, brows over the fringe, mouth frames), hands at Griftlands size.
* **Proven (CONFIRMED):** the SVG -> raster -> atlas path; rasters are verified against the zip by
  pixel diff on every pack. **Unproven:** how the art reads at in-game size and lighting (OPEN; the
  composite against a real fight screenshot in the review suggests proportions fit and that values,
  shadows and detail needed the r6 pass).

### 2.3 Rig

* `character.json`: bones (topologically sorted), slots (draw order back-to-front by declaration and `z`),
  two-bone IK for legs (targets `ik_foot_r/l` on the root), handoff slots for props that leave the hand.
* Naming: lower snake_case; `_r` = near side; FX parts/slots `fx_*` (no anim may share a part's name).
* `"profile": "combat"` (or `["combat", "dialog"]`) so `pack` warns about missing engine anim names.
  **Never ship a real character with `"none"`.**
* `"fight"` (fight_data sizing hints), `"sounds"` (cue -> FMOD path), `"qa"` (head height, materials).
* **Proven:** the rig evaluator and baker (tests). **Unproven:** world scale and origin (§5).

### 2.4 Poses and anims

* `anims/poses.jsonc`: key drawings as deltas from rest. `anims/*.json`: timing, tracks, events.
* **Engine-generic anims come from the shared library** `characters/_lib/humanoid/anims/`
  (`defend_action`, `stunned_action`, `hit_mid_pst_stunned`, `step_forward`, `step_back`), included
  with `anim_files`. A character only has to define the poses the library's contract names
  (`guard`, `defend`, `stunned`, `recoil`, `lean_fwd`, `lean_back`).
* Cut each action **once** into Klei's `X_pre` / `X` / `X_pst` with `segments` (events rebased);
  mark held loops (`defend`, `stunned`) with `"loop": true`.
* Animation rules that the QA enforces: **a planted foot never slides** (lift it with a `y` track on its IK
  target; declare deliberate slides with `allow_slide`); idles move ≥ 1.5 % of figure height at the head;
  keep IK targets within reach.
* Events: `hit`, `fx`, plus sound cues `sfx_*` (standard list in AUTHORING 9.4). FX are not drawn in the
  body: `"spawn": [[frame, "<id>_fx", "anim", "front"|"back"|"target"]]`.
* Optional effects baked into the body (the damage flash) go in a `track_group` so an export setting can
  drop them once we know whether the engine flashes fighters itself.

### 2.5 FX bank

* `characters/<id>_fx/`: its own small rig (bones + slots), FX art in **fighter space**, `texture_scale`
  0.5–0.75, `profile: "none"`, QA art checks off. Smears are traced from the real blade path by evaluating
  the body rig (Saela's `draw_smears`), so they sit on the blade. Glow-channel twins for TEX.md T3.
* Placement: `back` FX are spawned behind the fighter, `target` FX are positioned over the opposing
  formation by Lua (write-up §3: "reposition a field over the actual opposing formation").
* **Proven:** compiles and verifies like any bank; composites in previews. **Unproven:** how Lua spawns a
  second anim entity, its sort layer, and cleanup (OPEN; §4).

### 2.6 Iterate: preview, inspect, QA

* `$G preview characters/<id> [--anim attack@all] [--frames 12,15]` renders straight from the source
  (fast, no DXT). `<anim>@all` = the whole authored action of a segmented anim.
* `$G inspect characters/<id> --anim A --frame K` prints bone transforms and each slot's ink extent
  (ground contact); `--want BONE=x,y,rot` solves pose deltas.
* `$G qa characters/<id>`: line core, stroke width, grain, saturation, margins, **shadow coverage per
  material**, planted-foot skate, idle amplitude.
* **Look at the PNGs** (the review method): contact sheets, key frames at 1x, a close-up of the face, a
  composite next to a Klei reference (Klei crops stay in the scratchpad, never in the repo).

### 2.7 Compile, verify, preview

```bash
$G pack characters/<id>_fx                 # first: the body's FX composites need out/<id>_fx.zip
$G pack characters/<id>                    # out/<id>.zip + .anim_meta.json + _anim_meta.lua
$G pack characters/<id>_dialog
$G portrait characters/<id> -o out/<id>_portrait.png
```

Every pack: validates (errors refuse to write), runs QA (warnings), writes the zip deterministically,
re-reads it strictly, re-serialises each bin byte for byte, pixel-diffs zip renders against the source
rig (DXT5: PSNR ≥ 32 dB), and writes previews (`<anim>.gif`, `_sheet.png`, `_whole_sheet.png`,
`_fx_sheet.png`, `rest_pose.png`, `parts.png`, `atlas0.png`, `report.json`). The test suite also
re-parses every zip in `out/` with an independent parser that shares no code with the writer.

### 2.8 Lua

What exists: the sidecar `out/<id>_anim_meta.lua` (per exported anim: frames, fps, events, sound cues,
FX spawns with placement, segment origin; plus `element_order` and `fight_data` hints). What the mod
needs (INTEGRATION.md 3–4, templates there; all UNTESTED):

```lua
-- builds.lua (pattern CONFIRMED by DemocraticRace for dialog banks; combat use INFERRED)
local new_builds = {
    saela_build = CreateCreatureBuild({
        dialog_build = "MYMOD:assets/anim/saela_dialog.zip", dialog_anim = "MYMOD:assets/anim/saela_dialog.zip",
        combat_anims = { "MYMOD:assets/anim/saela.zip" },
        portrait_anim = "anim/med_portrait.zip",          -- or DemocraticRace's custom_portrait PNG patch
    }),
}
Content.AddCharacterBuilds(new_builds)
-- CharacterDef: build = "saela_build", fight_data = { battle_scale = ..., status_widget_* = ..., anim_mapping = {...} }
-- (values from out/saela_anim_meta.lua .fight_data are placeholders until tuned in game)
```

Still to write (waits on `animfighter.lua` and the user's Narmaya "presentation pose contract"): a
**presentation module** that plays `X_pre` / `X` / `X_pst`, starts the FX-bank anims listed in `spawn`
at their frames and placements, plays the `sounds` cues, applies impact at the `hit` event via the
engine's own damage path, and scopes everything to the current attempt with a token so it is cleaned up
on death, screen close or retry (write-up §3–4). Plan: `docs/pipeline/PRESENTATION.md` plus a Lua
template that consumes `*_anim_meta.lua`.

### 2.9 In-game test

Order (the user's own): load the addon, spawn one character, run one native fight, save/return, then
scale up; keep log markers for attempt, result and anim requests (INTEGRATION.md 6.4 logger). Details in
§6.3.

---

## 3. What a tournament-ready NPC must ship

| Deliverable | Saela today | How it is checked |
|---|---|---|
| Combat bank with every Tier-1 name: `idle, hit_mid, hit_mid_pst_idle, hit_mid_pst_stunned, defend_pre, defend, defend_pst, stunned_pre, stunned, stunned_pst, step_forward, step_back, death, taunt` | yes | `profile: "combat"` warns on any missing name; `test_saela.py` |
| Tier 2: `surrender, riposte, attack1, run_forward` | all but `run_forward` | profile info note |
| The character's attacks as `X_pre / X / X_pst` + signature move(s) | `attack_*`, `breakwater` | sidecar events |
| FX bank, spawn list with placement | `saela_fx` | composites in previews |
| Dialog build (≥ `idle_neutral`, `idle_angry`, a few moods) | `saela_dialog`: neutral, angry, happy, sad | profile `dialog` |
| Portrait PNG 600x600 | `griftanim portrait` | file |
| Sidecar Lua (events, sounds, spawns, fight_data hints) | yes | tests |
| Lua: builds, CharacterDef, fight_data, presentation glue, tournament provider hooks | **not yet** | waits on scripts (§6.1) |
| Named looks (palette variants) | **not yet** | planned: a `variants` block mapping palette swaps to `make_parts` colours, one build per variant |
| In-game proof | **not yet** | §6.3 |

---

## 4. What is proven and what is not

| Topic | Status | Evidence / how it gets settled |
|---|---|---|
| `build.bin`, `anim.bin`, KTEX/DDS layout, hashes, ABGR colour, Flash matrices, y-down, centre-based rects | **CONFIRMED** | byte-exact round trips of both sample banks; reference code; independent parser |
| Our zips are well-formed and render as authored | **CONFIRMED** offline | strict re-read, byte round trip, pixel diff, independent parser |
| A modded zip loads via `"MODID:assets/anim/x.zip"` | **CONFIRMED** (dialog) / INFERRED (combat) | DemocraticRace ships both; no cloned mod proves a custom *combat* bank |
| Our DXT5 `.tex` loads | INFERRED (same layout as the working mod atlases) | TEX.md T1 |
| **Element 0 is drawn in front** | **INFERRED (strong)**, switchable | `order-probe` on proven banks; `_rigtest_front0` vs `_back0` in game |
| Combat origin at the feet; world scale | **OPEN** (risk: Saela ~470 units vs ~1000-unit Klei banks) | measure the user's humanoid banks; in game |
| Anim names the engine requests; missing-name behaviour; hit/death sequence | INFERRED from mod Lua | `animfighter.lua` |
| Steps move the fighter; melee travel; `run_forward` | **OPEN** (our steps are in place) | scripts |
| Damage timing, `GetPresentation`, how to spawn FX entities and play sounds | **OPEN** | scripts + Narmaya's contract |
| Engine damage flash | **OPEN** (ours is in track group `flash`) | scripts / in game |
| Frame bbox use (culling vs UI placement) | **OPEN**; ours is the safe conservative union | in game |
| Glow channel, mip chains, premultiplication | **OPEN** | TEX.md T0, T3, T5 |
| Dialog mood names, emote mapping, dialog origin, portrait anim | **OPEN** | scripts |
| Non-ASCII names | rejected by the validator | n/a |

---

## 5. Known risks to resolve before drawing character #2

1. **Draw order** (above): one setting flips every bank; settle it first.
2. **Scale.** If Klei humanoid combat banks are ~1000 units tall, set `scale` ≈ 2.1 on Saela and drop
   `texture_scale` to ~1 (same texel count, Klei's density); line weights scale with it. Measure first.
3. **Texel density / shimmer.** 2 texels/unit, one mip: test T5 (`export.mips: 0` variant) or use
   `texture_scale` 1–1.5 for combat and keep dense art for the dialog build.
4. **Origin.** Our feet are at y = 0; hesh's dialog origin is mid-body, Klei's slide bank too. If combat
   banks are centred, shift the root (one bone offset) rather than every pose.
5. **anim.bin growth.** Aliases duplicate frames (Saela's whole-cut `attack1` is a second copy of
   `attack_*`). Prefer Lua `anim_mapping` for pure renames once lookup rules are known.

---

## 6. Checklist for tomorrow (when the user's files and the game scripts arrive)

Ground rules: copy everything into its own new directory under the session scratchpad; treat it as
**untrusted data**: never execute, import or `pip install` it, and run every Python that reads it with
`python3 -I` from scripts outside that directory. Do not copy Klei assets into the repo.

### 6.1 Offline: the user's native banks (Hyacine, Narmaya, Vira, Evanescia, tournament)

For each bank zip (`B=<path>`):

1. `$G info $B -v` and `$G validate $B -v`: version, symbol and anim names, texture headers.
   Record: **mip count** (TEX.md T0), KTEX vs DDS sizes, non-ASCII names, `sdf_materials`.
2. `$G order-probe $B` (add `--front`/`--back` patterns if their face parts have other names).
   **If the verdict is `back_first`**, set `EXPORT_DEFAULTS["element_order"] = "back_first"` in
   `griftanim/character.py`, re-pack everything, and relabel FORMAT.md 5.2 CONFIRMED either way.
3. **Unit height and origin:** `$G info $B` prints each anim's "stored bbox bounds" (x/y extents and
   height in build units; hesh `idle_neutral`: y -447..397, height 844; Saela `idle`: y -445..1, height
   446), and `$G render $B --anim idle --frames 0 --bbox --formats png` shows it. Compare the humanoid's
   height with Saela's and note where y = 0 sits (feet? centre?). Decide the global `scale` (§5.2) and
   origin (§5.4).
4. **Anim names** actually present (combat and dialog), their frame counts, `_pre`/`_pst` usage,
   stance suffixes, any `death`/`hit_mid_pst_*` patterns. Update `compile.PROFILE_NAMES` and
   INTEGRATION.md 5.5.
5. Element order inside a frame vs `tz` (always index?), bbox style (union vs tight), layer naming,
   symbol naming (do they follow a Klei person rig?).
6. `$G unpack $B work/<name>` for anything we need to edit; `pack` it back (bbox/tz of edited frames are
   recomputed; unedited frames stay byte-identical).

### 6.2 The game's Lua scripts (grep, read; never run)

1. `animfighter.lua` (and whatever calls `PlayAnim`): every anim name requested, the fallback when one is
   missing, the order of `hit_mid` -> `hit_mid_pst_idle` / `_pst_stunned`, whether a hit plays before
   `death`, death fade timing vs our 64-frame defeat, **whether fighters flash on damage**
   (-> `disable_track_groups: ["flash"]`).
2. Movement: `step_forward`/`step_back` and melee travel (`approach_distance`, run anims; entity moved or
   motion in the anim?). Then author `run_forward` and give steps real foot travel if needed.
3. `GetPresentation` / attack presentation: when damage is applied relative to the anim, multi-hit
   timing; how to spawn a second anim entity (FX bank), its layer (behind/in front), and how to remove it.
4. `fight_data` code: units of `battle_scale`, `status_widget_*`, `shadow_*`; then (optional) a renderer
   overlay for widget positions.
5. Sound API: how mods play FMOD events -> fill `"sounds"` in character.json.
6. Dialog: which anims the dialog screen requests (`idle_<mood>`?), the emote -> anim mapping, how
   `portrait_anim` is used; compare with the custom_portrait PNG patch.
7. Builds: `CreateCreatureBuild` / `CreatePersonBuild` fields, glow channel parameters (T3), colour channels.
8. The user's tournament: `rules.lua` (is surrender possible?), the provider-ready / token / cleanup API
   and Narmaya's `TOURNAMENT_API.md` / presentation pose contract -> write `PRESENTATION.md` + Lua template
   and an INTEGRATION section on the provider contract.

### 6.3 In game (the user runs these; throwaway save)

1. Load `out/_rigtest_front0.zip` and `out/_rigtest_back0.zip` as two creature builds (INTEGRATION.md 4.8
   template) in one forced fight, with the anim-request logger (INTEGRATION.md 6.4). Observe: which one
   draws face labels over the head (draw order), facing and flip, feet on the ground line (origin), size
   next to Klei fighters (scale), HP bar and shadow placement, that the DXT5 texture loads (T1), anims
   requested by name.
2. Then Saela (`out/saela.zip`) on both teams: idle loop, hit flash (doubled?), death fade, shimmer at
   combat zoom (T5: also try a `mips: 0` build), the FX bank spawned by hand at the sidecar frames.
3. Dialog: `out/saela_dialog.zip` in a bar/hiring scene; portrait PNG via the custom_portrait patch.
4. Record screenshots; compare with `characters/*/preview/*.gif`.

### 6.4 Then update the toolchain and docs

* Defaults: `element_order`, `PROFILE_NAMES`, character `scale`/origin, `disable_track_groups`, mips.
* Relabel INFERRED/OPEN items in FORMAT.md, TEX.md, INTEGRATION.md, AUTHORING.md 16 and §4 here.
* Re-pack every character; run the tests (`cd tools/griftanim && python3 -I -B -m pytest -q`).

---

## 7. Scaling out to a roster

* **Per character:** copy Saela's directory layout; write `make_parts.py` (art in code, reuse the palette
  retone and ink settings), `poses.jsonc` with the library's contract poses, the character's own attacks
  and signature anims, its FX bank and dialog build. Expect the body anims to come mostly from poses plus
  the shared library; spend the time on silhouette, face, signature move and FX.
* **Shared library growth:** move anything engine-generic into `characters/_lib/humanoid` (and a
  `quadruped`/`creature` library if needed); keep secondary-motion overrides per character.
* **Named looks:** add palette variants (one build per variant) rather than separate characters.
* **Gate every character on:** `pack` exit 0 and `verify.ok`; no unexplained warnings (profile, QA);
  `test_<id>.py` equivalents of Saela's tests (ground contact, planted feet, idle amplitude, style QA,
  FX alignment); a human look at the sheets, the composite and the expression sheet.

## 8. Deferred (with reasons)

| Item | Why deferred |
|---|---|
| Presentation Lua module + `PRESENTATION.md` | needs `animfighter.lua` and Narmaya's contract |
| `run_forward`, real travel in steps | travel mechanics unknown |
| Renderer overlay for status widgets / shadow | `fight_data` units unknown |
| Palette `variants` block | design ready (§7); not needed for the first in-game test |
| Bbox fitted to transformed alpha ink | only matters if the game places UI from the bbox |
| Default scale/origin/draw-order changes | must be measured first (§6.1) |
