# Saela Corrow, "the Undertow": prototype anime-style NPC

Saela is the first original character made with our no-GUI pipeline, from SVG parts drawn by code through to a native Griftlands anim zip. Her job is to prove that the pipeline can make a character who looks good, not just shapes that move.

* **Original design.** She is not based on any existing anime, game or other IP. The name, look, weapon and mechanic were made up for this project.
* **Status:** a prototype, revised after the art/animation review (round r5, see section 7).
  * **Combat bank:** every Tier-1 engine anim name (INTEGRATION.md 5.3) plus `attack_pre`/`attack`/`attack_pst`/`attack1`, `riposte`, `surrender`, `breakwater`; `profile: "combat"` so `pack` checks the names. Missing: `run_forward` (travel is not understood yet).
  * **FX bank** (`characters/saela_fx`) and **dialog build** (`characters/saela_dialog`, 4 texels/unit, `idle_neutral/angry/happy/sad`) are separate zips; a 600x600 portrait PNG comes from `griftanim portrait`.
  * All zips compile, re-read and verify. **Nothing has been loaded in the game yet** (see [Open questions](#9-open-questions)).
  * The combat mechanic below is a **DRAFT**: it waits on the game's card and condition APIs, which we have not read yet.

| | |
|---|---|
| Source | `characters/saela/` (`make_parts.py` generates `parts/*.svg`, `character.json`, and also `../saela_fx/character.json` + parts (smears traced from the rig) and `../saela_dialog/character.json`; poses and anims in `anims/` are written by hand; five engine-generic anims come from `characters/_lib/humanoid/anims/`) |
| Output | `out/saela.zip` (body: 1024×1024 DXT5 atlas, ~380 KB), `out/saela_fx.zip` (effects), `out/saela_dialog.zip` (2048×1024), each with `.anim_meta.json` / `_anim_meta.lua` sidecars (events, sound cues, FX spawns, segments, `fight_data` hints) |
| Previews | `preview/<anim>.gif` / `_sheet.png` per exported anim (from the zip), `<anim>_whole_sheet.png` for anims cut into segments, `attack_fx*` / `breakwater_fx*` composites with the FX bank, `rest_pose.png`, `parts.png`, `atlas0.png`, `report.json` (incl. QA metrics). Art iterations: `preview/iterations/` |
| Build names | `proto_saela`, `proto_saela_fx`, `proto_saela_dialog`. Placeholder prefix; give them the real mod prefix before shipping (FORMAT.md 11) |

---

## 1. Concept

**One line:** a former Cult of Hesh tide-warden turned freelance duelist. She fights like the sea: she gives ground, drags her opponents off balance, then breaks over them all at once.

**Background (Havaria).**
* Saela grew up on the Grout Bog shoreline. She was trained by the Cult as a *tide-warden*: the acolytes who keep the tide-gauges that set the times of the Cult's offerings to Hesh.
* She was good at it. She could read a swell, a crowd or a bar fight and tell you when it would turn.
* She left the Cult when she found that the "tithe tides" were rigged so that the Cult's priests could time their skims of lumin. She took a lumin-inlaid warden's blade with her.
* She now sells her sword arm to whoever pays: mostly Jakes running cargo up the coast, sometimes Spree bosses. When anyone asks, she also sells a "tide reading" of how a fight will go.
* The Cult would like the blade back. The Admiralty would like to know who taught her to fight. The tournament is good money and a good place to be seen not hiding.

**Personality.**
* She is dry, patient and a little smug. She counts breaths the way she used to count waves.
* She smirks when she is winning, and goes very quiet and very fast when she commits.
* She is superstitious about the tide, and she hates wasted motion and wasted money.
* She is not cruel. She is a professional who thinks every fight has a rhythm, and that it is rude not to listen to it.

**Faction fit:** unaffiliated. She has ex-Cult training and lumin tech, works with the Jakes, and is on the Cult's wanted list.

## 2. Look and silhouette

She is built so that **three masses read at combat size** (about 230 px tall). Check them in `preview/iterations/r4_final_guard.png` at 0.5x:

1. **Back-top:** a high, spiky, indigo ponytail on a two-bone chain, plus one swept-back *ahoge* lock. These carry most of the secondary motion.
2. **Back-low:** a burnt-orange waist sash with two long tails (a two-bone chain) that stream behind her in every move.
3. **Front:** a long, curved, single-edged blade with a glowing teal edge, held forward in a fencing guard.

The front hand is open and reaching forward: the "reading the tide" gesture. It gives her a distinct guard shape that is not just "person holding sword".

**Costume:**
* a cropped sea-green canvas jacket with a tall standing collar, brass trim and toggles, worn open over a dark fitted top;
* one riveted, two-lame pauldron on the sword (near) shoulder;
* the far sleeve rolled above the elbow, a bare forearm with a leather bracer;
* fingerless gloves;
* slate trousers, a leather tasset on the near thigh and a pouch at the front hip;
* tall leather boots with riveted knee plates. The plates also hide the knee joints of the cut-out.

**Anime signals, kept to shapes only (ART_STYLE 7):**
* large almond eyes with heavy lash lines, outer flicks, two-tone teal irises and a hard white glint;
* a small wedge nose and a small mouth;
* spiky clumped bangs with one lock between the eyes, a side lock and the ahoge;
* blush hatching drawn as three short strokes, not a gradient.

**Griftlands rendering, kept everywhere:**
* near-black brush lines that taper to points and are thicker on the side away from the light;
* flat fills with one hard, hue-shifted shadow tone, and rare highlights (hair band, metal rims, glints);
* paper grain on the fills.

**Proportions:**
* the head (crown to chin) is 67 units and the figure is 452 units to the crown: about **6.8 heads counting the skull only**; with hair the head mass is about 87 units, i.e. about **5.4 heads** as seen on screen (ART_STYLE 7 asks for both numbers);
* she is 480 units tall including the ahoge;
* hands and boots are Griftlands-sized: big enough to read at combat scale.

### Palette (hex)

| Material | Base | Shadow | Highlight / extra |
|---|---|---|---|
| Line (ink) | `#140d0e` | | |
| Skin | `#dcae8c` | `#b07462` | blush strokes `#d08877` |
| Hair (indigo) | `#403b62` | `#29233f` | band `#625d8c` |
| Eyes | iris `#2cc3bd` (accent 1) | iris band `#16707a` | sclera `#f3eee6`, pupil `#0e1a1e`, glint `#ffffff` |
| Jacket (sea-green canvas) | `#5c7266` | `#3c4e50` | `#7c9386` |
| Brass trim | `#b39a62` | `#7d6238` | |
| Fitted top | `#34363e` | `#24222c` | |
| Trousers | `#4b4e5a` | `#33323f` | |
| Leather (boots, tasset, bracer, pouch) | `#6e4b37` | `#4b2f28` | sole `#2b201c` |
| Gloves | `#3d322d` | `#2a2120` | |
| Metal (pauldron, knee plates, guard) | `#8e959a` | `#5e6169` | rim `#c8cecf` |
| Sash and hilt cord (accent 2) | `#c9592b` | `#8e3024` | `#e27c47` |
| Blade | `#aab4ba` | `#6f7883` | lumin edge `#86f5ec` / `#2fcac3` |
| FX (lumin water) | water `#2aa3a0`, rim `#5fe6dd` | `#18666f` | core and foam `#eafffb`, line `#0c3438` |

Far-side limbs use the same colours at 0.88 value (ART_STYLE 5).

Measured on the packed atlas (body parts, FX excluded):
* the line core has max RGB median 19 (target ≤ 20);
* fill saturation median is 37% (target ≤ 40%);
* saturated pixels fall into exactly two hue bins, orange and teal (target ≤ 2 accents);
* paper grain gives a 5×5 luminance std median of 1.2 (p90 2.1). That is a little under Klei's measured 2.0: we kept the faces low (1.2 on the head, 0 in the eyes and mouth) because stronger grain read as dirt on the skin at dialog zoom.

### Weapon: *the Lowmark*

* A warden's blade about 1 m long (162 units from grip to tip). It is single-edged, curves slightly upward, and has a hooked notch on the spine near the tip: a gaff, for dragging.
* The edge is a lumin-inlaid strip in teal. In the anims it brightens (an `add` colour key) during the charge and at contact.
* The hilt has a disc guard, an orange cord wrap and a ring pommel.

## 3. Fighting style

She is a **counter-puncher with a tide rhythm**.
* **Ebb:** she gives ground, parries and draws opponents onto the hook. Her guard is open-handed and patient.
* **Flow:** she commits in long, arcing cuts.
* Her big moments come after she has let the fight run against her a little.

In animation terms:
* She always recovers to the same guard pose (ART_STYLE / write-up rule: stance recovery meets the stance).
* Her attacks are big arcs with clear anticipation.
* Her signature is a *rising* cut, the opposite of her overhead basic attack, so the two read differently at a glance.

## 4. Combat mechanic: Tide (**DRAFT**)

> **DRAFT.** These are design intentions, not code. The game's card, condition and battle-event APIs are still unread; we receive them tomorrow. Every name and number here is a placeholder. The structure follows what the user's write-up says worked before:
> * a character-owned condition holds per-fight resources;
> * cards do the mechanical work;
> * reactions resolve after the action that caused them;
> * the AI reasons about allies and enemies relative to its own team.

**Layer 1: the Tide gauge** (a condition on Saela, 0 to 6 stacks). The blade's glow is the visual readout, if the engine lets Lua tint a slot or build at runtime (OPEN).

**Layer 2: currents.** Each of her cards is tagged **Ebb** or **Flow**.
* *Ebb* cards (guard, sidestep, hook-drag, read the tide) give defence or reposition, apply **Undertow** to an enemy, and raise Tide by 1 or 2.
* *Flow* cards (cuts) deal damage, get +X damage per Undertow on the target, and may *spend* Tide for riders (extra hit, pierce, bleed).

**Layer 3: turning the tide.** When she plays a card whose current is **opposite** to her previous card, she gets a **Crest**:
* the card gains a small bonus (Ebb→Flow: +2 damage; Flow→Ebb: +2 defence);
* Tide rises by 1.

Strictly alternating plays are strong; spamming one current is weak. That gives the AI and the player a rhythm to manage.

**Undertow** (enemy debuff, stacks):
* each stack adds to the damage the target takes from her Flow cards;
* Undertow decays by 1 at the end of the target's turn, so she must keep reading the fight;
* at 5 stacks the target is *Dragged Under*: it loses its next defend or evade (or is stunned for one action, whichever the engine supports).

**Signature: Breakwater** (anim `breakwater`).
* **Requires:** Tide 6 (full).
* **Effect:** a rising cut throws a lumin wave across the enemy line. It hits **every** enemy, for base damage plus 2 × that target's Undertow, and consumes their Undertow.
* **Cost:** Tide drops to 0 and she takes **Slack Water** for one turn: no Crest bonuses and reduced defence. The ocean pauses before it turns.
* **Presentation:** the anim shows the coil-and-charge (Tide ring at her feet, edge flickering) and the eruption of the crest in front of her. The wave that **travels to the enemies** is meant to be a separate FX asset positioned over the opposing formation by Lua, following the user's practice (write-up §3); it is not drawn yet.

**AI sketch:**
* Ebb when Tide < 3 or when she is the biggest threat's target;
* alternate currents whenever the hand allows;
* Flow when a target has 3 or more Undertow or is at lethal range;
* Breakwater when Tide is 6 and the summed Undertow across enemies is at least 4, or when it is lethal on any enemy;
* never Breakwater into a single nearly-dead enemy when a plain cut would do.

**Card to anim mapping (draft):**

| Card type | Anim |
|---|---|
| Flow cuts | `attack` (`attack1`); `hit` event at frame 15 |
| Ebb cards | `defend_*` / `step_back` (to be made) |
| Breakwater | `breakwater`; `hit` at 26, `fx_wave` at 25 |
| Damage taken | `hit` (`hit_mid`) |
| Death | `defeat` (`death`) |

**To check tomorrow:**
* how conditions store stacks and whether they can hook "card played" events with the previous card's tags;
* whether a card can read another fighter's condition stacks for damage;
* how multi-target attacks are declared;
* how damage timing is tied to the anim (we only have sidecar event frames; INTEGRATION.md 4.4).

## 5. Animations

All anims run at 30 fps and are drawn facing right; the game flips at runtime (INFERRED). Event frames, sound cues (`sfx_*`) and FX spawns are in `out/saela_anim_meta.lua`. Anims cut with `segments` are exported as the listed names; the whole action is previewed as `<anim>_whole_sheet.png`.

| Authored anim -> exported names | Frames | Beats | Events / spawns |
|---|---|---|---|
| `idle` (loop) | 48 | Breathing on the (r5: lower, wider) guard stance, at ~2.5x the r4 amplitude: hips dip 12 and shift 7 back onto the rear foot once per loop, torso/head turn 4–4.5°, the blade tip sways ~20 units, hair and sash swing 9–12° and trail 4–6 frames. Blink at 30–34 (brows soften). | none |
| `attack` -> `attack_pre` 0–10, `attack` 11–20, `attack_pst` 21–35, `attack1` (whole) | 36 | <ul><li>0–8 anticipation: weight back, blade cocked behind the head;</li><li>8–11 a living hold;</li><li>11–15 a 4-frame `cubic_in` strike with a **lifted** lunge step (front foot up 26 at 13, stamps down on the hit frame);</li><li>contact (r5 re-key): blade ~35° below horizontal pointing down-forward, arm extended, torso pitched forward, head following the blade, off-hand pulled back to the hip;</li><li>15–20 `back_out` into a follow-through that ends low-front outside the front leg, chest up;</li><li>20–26 she rises, 26–31 the front foot steps back with a lift; back foot pinned throughout.</li></ul> | fx 14, hit 15, sfx_cloth 8, sfx_whoosh 13, sfx_step 15/31; spawn `saela_fx:slash` @14 |
| `hit` -> `hit_mid` 0–7, `hit_mid_pst_idle` 8–23 | 24 | Jerked back with a small hop of the front foot (lifted, back foot pinned), peaking at 3, red flash (track group `flash`). Pain face (r5: squeezed lids with creases, knitted brows, bared-teeth grimace), then wide eyes and raised brows, then neutral; the front foot steps forward again (lifted) 12–16. | impact 0, sfx_impact 0, sfx_step 16 |
| `hit_mid_pst_stunned` (library) | 16 | From the flinch pose straight into the stunned stance. | none |
| `defend_action` (library) -> `defend_pre` 0–7, `defend` 8–39 (loop), `defend_pst` 40–51 | 52 | Guard up: blade raised across the body, crouched, braced breathing in the hold. | sfx_cloth 1/41 |
| `stunned_action` (library) -> `stunned_pre` 0–11, `stunned` 12–59 (loop), `stunned_pst` 60–75 | 76 | Hop back into a dazed slump (blade drooping, eyes half-shut, worried brows), figure-eight sway, then a head shake and a lifted step back into guard. | sfx_cloth 2/62 |
| `step_forward`, `step_back` (library) | 14 each | Lean and two lifted foot plants, **in place** (INFERRED that the engine moves the fighter). | sfx_step 6/11 |
| `taunt` | 40 | "Reading the tide": blade relaxed, chin up, smug half-lidded smirk with raised brows, the open off-hand sweeps palm-out, a casual flick of the blade. | sfx_cloth 9, sfx_whoosh 12 |
| `riposte` | 26 | From the raised guard, a short straight thrust with a lifted lunge, then a lifted step back to guard. | hit 7, sfx_whoosh 6, sfx_step 7/19 |
| `surrender` | 32 | Blade lowered point-down, off-hand raised open, head bowed, eyes shut; holds the last frame. | sfx_cloth 4 |
| `defeat` (`death`) | 64 | <ul><li>recoil, then a lifted stumble back (12);</li><li>knees buckle into a one-knee kneel on the planted blade (22), held with one heave;</li><li>she lets go (32): the sword is handed off to `sword_free` and topples about its planted tip;</li><li>she falls back flat (46), small landing squash, hair slaps down; a cool tint fades in.</li></ul> Deliberate foot motion during the buckle and fall is declared in `allow_slide`. Flash in track group `flash`. | impact 0, knee 22, release 32, collapse 46, sfx_impact 0, sfx_land 46 |
| `breakwater` | 60 | <ul><li>**Ebb:** a deep coil over planted feet, blade trailing low behind (0–10); a trembling charge hold (10–22), the edge flickers brighter, hair and sash lift;</li><li>**Flow:** a 4-frame rising cut (22–26) while the back foot leaves the ground;</li><li>r5 release pose (26–44): up on the front foot's toes, back leg extended and lifted behind, chest arched back, free arm flung back and down, blade ~10° forward of vertical, smirk, a slow 2-unit drift;</li><li>the back foot comes down straight into guard (50–56).</li></ul> | charge 8, fx_wave 25, hit 26, end 56, sfx_whoosh 24, sfx_impact 26, sfx_land 50; spawns `tide_back` (back) and `tide_front` @6, `rise` @24, `wave_erupt` @25, `wave_travel` @27 (on the target) |

**FX bank** (`characters/saela_fx`, `out/saela_fx.zip`, 0.6 texels/unit): `slash` (8 frames) and `rise` (8) smears **traced from the real blade path** by `make_parts.py` (the leading end sits on the blade tip on the contact frame; the rising smear runs back-low → under → front-high only), each with a `glow`-channel twin for TEX.md T3; `wave_erupt` (20), `wave_travel` (24, rolls across the target formation), `tide_back` / `tide_front` (28). Art is in fighter space, so Lua spawns them at the fighter's origin and facing.

**Dialog build** (`characters/saela_dialog`): the same rig and SVGs at 4 texels/unit (legs cheaper), poses `talk`, `talk_angry`, `talk_happy`, `talk_sad`, anims `idle_neutral`, `idle_angry`, `idle_happy`, `idle_sad` (60-frame breathing loops with a blink). The mood list and the dialog origin are OPEN. Portrait: `griftanim portrait characters/saela -o out/saela_portrait.png` (600x600 RGBA, bust crop, the format of DemocraticRace's working `custom_portrait`).

**Checks** (`tests/test_saela.py`, `griftanim qa`):
* **Ground contact:** body ink is never more than 5 units below y = 0 nor 3 above, on every frame of every anim.
* **Planted feet:** no foot within 3 units of the ground moves more than 1 unit per frame sideways outside `allow_slide` (the r4 attack slid the near foot 86 units).
* **Idle amplitude:** head travel ≥ 1.5 % and some slot ≥ 3 % of the figure height.
* **Style QA:** line core, stroke width, grain, saturation, margins, shadow coverage (≥ 30 %; r5 measures ~50 %).
* **Handoff:** the sword handoff in `defeat` is seamless, within 1.5 units.
* **Smear alignment:** the slash smear's leading end is within 6 units of the blade tip on the contact frame.

## 6. Rig and parts

* **Model-sheet authoring.** Every body part is drawn in **one shared rest-pose coordinate space** (origin on the ground between the feet). Each part's pivot is its joint's global position, and the bone rest positions in `character.json` are joint differences. Joints therefore line up by construction, and `preview/model_sheet.svg` is a free composite check.
* **Bones:** 27: 24 body bones, 2 IK targets and the handoff bone `sword_drop` (r6: the FX bones moved to `characters/saela_fx`).
* **IK:** both legs are two-bone IK with knees forward; every foot that changes place is lifted by a `y` track on its target.
* **Slots:** 30. The far arm and far leg sit behind the body; the near arm and sword are in front; `brows` sits over `hair_front`.
* **Secondary chains:** `hair_tail_1`→`hair_tail_2`, `sash_1`→`sash_2`, plus single-bone `side_lock` and `ahoge`.
* **Parts:** 29 parts, 47 images; the body atlas is 1024×1024.

| Part | Frames |
|---|---|
| `eyes` (both eyes) | `open`, `half`, `closed`, `angry`, `hurt` (squeezed lids, r6), `wide` |
| `brows` (r6, own part over the fringe) | `neutral`, `soft`, `angry`, `worried`, `knit`, `raised` |
| `mouth` | `neutral`, `smirk`, `shout`, `grit`, `hurt` (grimace, r6) |
| `hand_r` | `open`, `fist`, `grip` |
| `hand_l` | `open`, `fist`, `spread` |
| Everything else | 1 frame each: `head`, `hair_front`, `hair_back`, `side_lock`, `ahoge`, `hair_tail_1`, `hair_tail_2`, `neck`, `torso`, `hips`, `tasset`, `sash_1`, `sash_2`, `upper_arm_r`, `lower_arm_r`, `upper_arm_l`, `lower_arm_l`, `thigh_r`, `shin_r`, `foot_r`, `thigh_l`, `shin_l`, `foot_l`, `sword` (plus the handoff twin `sword_free`) |

**Texture:**
* body parts are at `texture_scale` 2 (2 texels per unit); the dialog build re-rasterises the same SVGs at 4;
* supersample 2;
* paper grain 5.6 on fills (1.2 on the head, 1.5 on the neck, 0 on eyes, brows and mouth); FX have none.

**Regenerate and compile:**

```bash
cd /home/user/grift
python3 -I -B characters/saela/make_parts.py   # parts/*.svg, character.json, model sheet, + saela_fx and saela_dialog sources
G="python3 -I -B tools/griftanim/bin/griftanim"
$G pack characters/saela_fx                    # FX bank first: the body's composite previews need out/saela_fx.zip
$G pack characters/saela                       # -> out/saela.zip (+ sidecars, previews, QA)
$G pack characters/saela_dialog                # -> out/saela_dialog.zip
$G portrait characters/saela -o out/saela_portrait.png
python3 characters/saela/review.py TAG --pose guard           # review board -> preview/iterations/TAG.png
python3 characters/saela/review.py --expressions TAG          # every eye/mouth/hand frame at 3-4x
python3 characters/saela/review.py --strip TAG attack:14,attack:15,guard 0.5
```

`make_parts.py` and `pack` are deterministic: re-running them gives byte-identical SVGs and zip.

## 7. Iteration record (`preview/iterations/`)

| Board | What it showed, and what changed next |
|---|---|
| `r0_first_draft` | First composite. **Problems:** <ul><li>bare skull and an oversized ear showing behind the face;</li><li>the far-cheek shadow read as a scar and the blush as scratches;</li><li>the bangs were helmet-even;</li><li>the pauldron was a grey blob;</li><li>the collar was invisible;</li><li>the sash tails were a flat strip.</li></ul> |
| `r1_head_hair_fix`, `r1_face4x_before_nose_fix` | The hair now covers the skull and the hairline goes round the ear; longer jaw, crisp pauldron, tall collar, twisted sash. Still wrong: the nose sat on the cheek contour (read as a scar), the cheek highlight read as a second nose, and the two crown spikes read as cat ears. |
| `r1b_face4x_after_nose_fix` | Nose moved under the far eye, highlight removed, crown smoothed, ahoge added. It then read as a horn and was shrunk into a swept-back curl. |
| `r2_guard_first` → `r2b_guard_wide` → `r2c_guard_fencing` | First pose through the rig, with grain: <ul><li>the legs overlapped into a hunched blob and the grain looked like dirt on the face;</li><li>widening the stance left the back knee forced forward over a back foot (looked like kneeling);</li><li>the final version is a real fencing stance with the back leg nearly straight.</li></ul> |
| `r2c_legs2x_before` → `r2d_legs2x_after` | Knees showed sausage-ended thighs above the plates, the tasset hid behind the pelvis, and the sash seam showed. Fixed with unlined knee caps, bigger plates, a tasset slot and an unlined sash seam. |
| `r3_expressions_hands` → `r3b_expressions_fixed` | Expression sheet: the side lock crowded the near eye, the nose line was too long, the angry brows were blobs, and the spread hand looked like claws. All fixed. |
| `r3c_guard_after_fixes`, `r4_final_guard`, `r5_grain_raised` | Final stance at 1x / 0.5x / 2x; grain raised towards Klei's measured texture. |
| `a1` → `a3_attack_frames` | Attack keys. The blade pointed straight up at contact, because the grip is at 90° to the forearm. Fixed by turning the hilt in the fist (`weapon` bone rot). Arcs redrawn to the measured tip path. |
| `r6_review_round` (art/animation review) | Before/after board. Composited next to Klei's Sal she read lighter, flatter, sparser and "sticker-outlined"; her feet skated (attack near foot 86 units), the idle barely moved, the contact pose read as a thrust, the sash read as a pipe, brows vanished in the fringe, the hurt face was chibi `><`. r6: base values down ~14 % with shadows at 0.65–0.76x, graphic shadow **masses** with drip edges (~50 % coverage, measured), lighter lit-side contour (1.25 line, lost lit edges), baldric with buckle and stitching, elbow/knee/ankle/crotch folds, plate hatching, scuffs, a wrapped sash with a two-lobe knot, brows over the fringe, squeezed-lid pain face with grimace, hands 1.22x with a 3/4 open hand, waist taper, darker near sleeve with a strap; guard 16 lower and ~10 % wider; strike/follow re-keyed; every foot move lifted; FX moved to their own bank. |
| `i1_idle_frames`, `h1_hit_frames`, `d1`–`d3_defeat_*`, `s1`–`s3_*` | Idle blink; hit (the flash was too strong and was reduced); defeat contacts (foot, sword, hair and sash sinking into the floor, fixed with `inspect` numbers); signature (the raised arm hid the face, so it was moved up-forward). |

## 8. Honest assessment

**What works.**
* At preview and combat size she reads as a finished, appealing anime-style character, not a placeholder. Her silhouette is distinctive: ponytail, sash, blade, open hand.
* The face carries clear expressions.
* Line work, cel shading and palette sit close to the measured Griftlands conventions.
* The attack and Breakwater have real anticipation, smear arcs, overlap and follow-through.
* The defeat has believable contacts and a clean prop handoff.

**Weakest points** (after the r6 review round; items fixed in r6 are marked).

1. **Anatomy is simplified.** The torso is a rigid block with no twist; shoulders do not deform when the near arm goes overhead (wind-up, Breakwater finish), which a hand-drawn bank would cheat with a swapped drawing. The waist now tapers (r6).
2. ~~Near sleeve and jacket the same green~~ (r6: sleeve one step darker, with a strap band).
3. **Hands:** r6 made them 1.22x and gave the open hand separate tapering fingers, but `grip` is still the `fist` drawing plus a hilt notch: no wrist or finger acting during cuts.
4. **No re-drawn key poses.** One set of 3/4-view parts rotated, so turns of the head or body are impossible without new drawings; lying down shows the same 3/4 parts on their side.
5. **Hair is rigid within each segment** (two joints); strong whips look segmented on single frames.
6. **The face only works from one angle**; no separate pupil looks.
7. **FX:** r6 moved them to their own bank and traced the smears from the real blade path, but they are still flat cyan shapes with a white core; the glow-channel twins only help if the engine blooms that channel (TEX.md T3). The wave is a stylised cel shape.
8. **Grain** is now ~1.5 on the body (r6: 5.6 strength), faces stay at 1.2; whether it reads as dirt at dialog zoom needs the in-game look.
9. **Scale and texel density are unknown.** ~470 units tall at 2 texels/unit against ~1000-unit Klei banks at 1 texel/unit (section 9). Line weights were tuned for this size.
10. **Library anims are stiff** (`defend_*`, `stunned*`, steps): they come from `_lib/humanoid` and have no hair/sash secondary motion; add Saela-specific overrides if they look stiff in game.
11. **No `run_forward`** and steps are in place until travel is understood.

## 9. Open questions

| Question | Status |
|---|---|
| Does the engine draw element 0 in front, put the combat origin at the feet, and at what world scale? | INFERRED / OPEN for all of the toolchain; `order-probe` the user's banks, then test `_rigtest_front0` / `_back0` in game, then Saela |
| Size next to Klei fighters | OPEN, and a known risk: Saela is ~470 build units tall; the only real banks we have are 844 (hesh, dialog) and 1070 (Klei's Drusk slide) units at ~1 texel/unit. If Klei humanoid combat banks are ~1000 units, change the global `scale` (and drop `texture_scale` toward 1) before drawing more characters |
| Which anim names does a combat fighter request, and is `hit_mid` followed by `hit_mid_pst_idle`? Does a hit play before `death` (the defeat replays the recoil)? | INFERRED from mod Lua (INTEGRATION.md 5.3); check `animfighter.lua` |
| Does the engine flash damaged fighters? | OPEN: if yes, rebuild with `"export": {"disable_track_groups": ["flash"]}` |
| Do `step_forward`/`step_back` move the fighter, and how does melee travel work (`run_forward`)? | OPEN; steps are in place, no run cycle yet |
| Mirrored-matrix elements from our writer in game | CONFIRMED legal in Klei data (FORMAT.md), untested from our writer (no mirrored slot is left in the body bank) |
| Glow channel; per-Tide blade tint | OPEN (TEX.md T3). The FX bank has `glow`-channel twins of the smears to test it |
| How are damage timing, FX spawns and sounds wired? | OPEN. Everything Lua needs is in the sidecar (events, `sounds`, `spawn` with placement); a presentation template waits on `animfighter.lua` and the user's Narmaya presentation contract |
| Shimmer at combat zoom with 2 texels/unit and one mip level | OPEN (TEX.md T5; `export.mips` exists for the test) |
| Card, condition and AI APIs for the Tide mechanic | OPEN. Waits on the game's scripts |
