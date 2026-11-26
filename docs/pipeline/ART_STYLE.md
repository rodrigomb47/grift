# Griftlands art style: measured conventions, and how we blend in an anime look

Purpose: our original anime-style NPCs must look like they belong next to Klei's characters in dialog and in combat.
This guide turns measurements into rules we can implement in a procedural or SVG drawing pipeline.

## 0. Evidence and confidence

| source | what it is | trust for style |
|---|---|---|
| `boss_drusk_slide` atlas (shipped in DemocraticRace as `boss_bog_monster_slide.zip`) | **Klei art**: a full-figure boss illustration in two layers (`colour`, `glow`) at 1 unit = 1 px. It was re-encoded by a modder, but the art itself is Klei's | high: measured at 1:1 |
| In-game screenshots in the mod repos (DemocraticRace tutorial slides, CharacterRandomizer and ChallengeFight screenshots) | Klei characters rendered in game (Sal, Nadan, Wrux, Kel, Fssh, combat line-ups). They have lighting, UI dimming and resampling applied | medium: proportions and faces eyeballed, colours roughly sampled |
| `hesh.png` atlas | **modder art** (sketchy scan-like lines, translucent body) | low: do **not** imitate |

**Limitation:** neither sample atlas is a rigged humanoid. Part-cutting rules in section 5 are therefore **inferred** and must be checked against the user's native animation banks and the game files tomorrow.
Tags used below: **[M]** = measured with `probe/style_probe.py`; **[E]** = eyeballed from screenshots; **[I]** = inferred.

Working files (session scratchpad, not committed, because they are crops of Klei art):
`probe/style_annotated_drusk.png`, `probe/style_bog_colour_head_1to1.png`, `probe/style_bog_glow_head_1to1.png`,
`probe/style_bog_zoom5x.png`, `probe/style_bog_uv_overlay.png`, `probe/style_palette_swatches.png`,
`probe/ref_sal_face_bright.png`, `probe/ref_sal_dialog.png`, `probe/ref_nadan_dialog.png`, `probe/ref_dialog_kel.png` (Wrux),
`probe/ref_combat_crop1.png`, `probe/ref_screens_sheet.png`.

---

## 1. The look in one paragraph

Western TV-animation or graphic-novel cutout style: **confident black ink lines with tapered ends, flat local colours, exactly one hard-edged shadow tone drawn as graphic shapes, a subtle paper-grain texture over every fill, a muted and earthy palette, and one or two saturated accents** (a red scarf, cyan tech lights). Faces are angular and adult, with sharp jaws, wedge noses, and small, dark, expressive eyes. Costumes are gear-heavy (straps, belts, pouches, wraps, armour plates) and worn.
There is no airbrushing, no glossy gradients, no rim lights, and no coloured line art.

## 2. Line work

* **Colour:** pure black core `#000000` in Klei's atlas [M]. In-game lines read as near-black (`#1c0d10` in the dimmed screenshot) because of scene tint [E].
  Use `#000` to `#140c0c`. Never colour the lines.
* **Weight at 1:1 export** (Drusk figure, about 1000 px tall) [M]:
  * silhouette lines: median **3 px** (p25 2, p90 4);
  * interior lines: **2–3 px**, tapering to 1 px at ends;
  * hatching and texture lines (metal grooves, fur, folds): **1–2 px**.
* **Weight relative to the head** (Sal and Wrux at 1080p dialog scale, head about 170 px) [M on screenshots]: line ≈ **1.2–1.8 % of head height**, and the same proportion holds in Klei's 1:1 atlas.
  Express our stroke widths as `k * head_height`: silhouette k ≈ 0.018, interior k ≈ 0.012, hatching k ≈ 0.007, with a 1 px minimum.
* **Taper:** lines are brush strokes. They swell in the middle and thin to points; interior strokes often stop short of touching the outline (open ends), as in the Drusk drips and Wrux's shirt folds [M/E].
  A uniform-width vector stroke is the #1 thing that will look "not Griftlands". Draw strokes as filled variable-width polygons.
* **Antialiasing:** about a 1 px ring [M] (on the colour layer, semi-transparent pixels number roughly 0.45x the silhouette-line pixels). Render at 2x and downsample by box filter.
* **Hatching instead of gradients:** parallel 1–2 px strokes for metal sheen, grooves, fur and deep folds (Drusk armour plates, Nadan's belts, Wrux's sleeves) [M/E].

## 3. Colour and shading

* **Tones per material:** base plus **one** shadow tone, hard-edged [M]. Metal may add a third, lighter edge band (Drusk plates) [M]. No soft gradients.
* **Shadow shapes are graphic.** Drips, wedges and zigzags follow the form loosely and sit mostly on one side; the edge is crisp [M].
* **Shadow colour:** same material, value about **×0.6–0.8**, hue shifted **10–25° toward red or purple**, saturation similar or slightly lower [M]:
  * Drusk flesh: base `#522f17` (HSV 25°, 71 %, 32 %) → shadow `#401a19` (3°, 61 %, 25 %);
  * Wrux shirt: `#b6ad8c` → `#6f664f`;
  * Sal scarf: `#460b13` → `#37080e`. These two come from screenshots and are only approximate [E].
* **Palette:** muted and earthy. Most surfaces have HSV saturation **15–35 %** (metals 13–17 %, cloth 23–29 %, skin 30–35 %) [M/E].
  Each character gets **one or two saturated accents** at 60–85 % saturation (Sal's red scarf at 84 %, cyan tech lights, the Drusk glow at 79 %).
  Values sit in the middle range. Avoid large pure-white or pure-black fills; black is reserved for lines.
* **Highlights are rare:** metal edge bands, a small hard white glint in eyes, and wet or shiny props. There are no specular gradients.
* **Glow elements** (lights, energy, cyber parts) are flat saturated cyan or yellow-green. In Klei's boss build they also exist in a separate `glow` colour-channel layer that holds the line art and the lit panels only [M].
  Lua drives this channel per build. In DemocraticRace `builds.lua`, `CreatePersonBuild{ ..., glow = { colour = 0x11FFFEFF, bloom = 0.15, threshold = 0.02 } }` uses cyan, which matches Sal's tech lights.
  In GriftlandsExpanded, Drusk's `battle_preview_glow = { colour = 0xF2FE79FF, bloom = 0.12, threshold = 0.02 }` is yellow-green and matches the atlas glow art [C-lua].
  So glow art gets a colour plus a bloom pass. Whether the colour multiplies the art (meaning we should draw glow parts near-white) or replaces it is unverified [I].
  Plan a `glow` layer for any emissive part, and test both white and pre-coloured glow art in game (TEX.md T3).
* Skin and hair can be **tinted at runtime**. `CharacterDef` takes `skin_colour = 0xF0B8A0FF` and `hair_colour = 0xB55239FF` alongside separate `build` (body) and `head` builds (DemocraticRace `advisors.lua`).
  If we plug into that system, skin and hair art probably has to be authored neutral, light grey or white, with a channel tag [I]. If we bake final colours, the tint fields don't apply. Decide after reading the user's banks.
  Person builds also declare named tint channels and a shared glove system: `CreatePersonBuild{ gender = GENDER.FEMALE, file = "anim/med_female_tei_utaro_build.zip", gloves = GLOVES.SIMPLE, colours = { base_glove = 0x312926ff }, ... }` (with a commented-out `no_hand_swap = true`) [C-lua].
  So hands are likely swapped in from a shared glove set and tinted through a `base_glove` channel. Our builds must either follow that hand-symbol convention or opt out [I].

## 4. Texture (paper grain)

* Every fill carries a fine mottled grain. Measured 5x5 local luminance standard deviation inside flat colour areas: **median 2.0, p75 2.8, p90 4.0** (8-bit levels) [M]. Glow fills have none (0.0) [M].
* Implementation: multiply fills by `1 + n`, where `n` = 0.6 × fine noise (σ ≈ 2.5/255, slightly blurred over 1–2 px) + 0.4 × low-frequency blotches (σ ≈ 2/255 over 30–80 px). Apply it under the line layer.
  Keep it **inside alpha only**: no grain on transparent pixels, and none on glow layers.
* The grain also dithers away the RGB565 banding of DXT5 (TEX.md §9), so it is not optional.

## 5. Body construction and cut-out parts

What is confirmed:
* A humanoid NPC is a **body build plus a separate head build**: `build = "male_clust_trademaster"`, `head = "head_male_shopkeep_002"` (head names like `head_female_kradeshi_13`, `head_luminari`). It has separate `anims` and `combat_anims` banks [C-lua].
* Dialog view shows a large half-figure (Sal, Wrux and Kel fill about 90 % of a 1080p screen height). Combat view shows full figures about **30 % of screen height** (about 230 px at 768p) [E]. In both views, the player is on the left facing right and NPCs are on the right facing left. One build is mirrored [E/I].
* Klei builds are authored at **1 build unit = 1 atlas px**, each part trimmed with about **4 px of transparent margin**, and packed edge to edge [M]. This was measured on the one Klei build we have, `boss_drusk_slide` (TEX.md §10), so re-check it on a humanoid bank.

Proportions [E]:
* Adults are about **7.5–8 heads tall**: broad shoulders, long legs, large hands and boots, wide stances with bent knees in combat.
* Views are three-quarter, never strict profile or front. Heads tilt a little and chins lead.
* Species variety is high (frog-like Fssh, furry Wrux, Kel's lion mane), so silhouettes are strong and distinct.

Recommended part list for our builds [I]. Verify the names and ordering against the user's banks before committing:

| group | parts (each a symbol; extra frames = alternate drawings) |
|---|---|
| head build | head base (skull plus face plane), hair_back, hair_front (and side locks if animated), ear(s), eyes (frames: open, half, closed, angry, surprised), brows (frames), mouth (frames: closed, talk A/E/O, grin, grit), optional nose/cheek marks, hat |
| body build | torso (chest), pelvis/hips, neck, upper_arm L/R, forearm L/R, hand L/R (frames: open, fist, grip, point; may come from the shared glove set, see §3), thigh L/R, shin L/R, foot L/R, cape/scarf/coat-tail pieces (separate for secondary motion), belt pouches |
| props | weapon(s) as separate symbols; FX in separate banks (the user's existing practice) |
| glow | glow-layer twin of any emissive part |

Joint rules (standard cut-out practice, consistent with how Klei layers parts) [I]:
* At each joint, the **child part extends past the pivot by about half its own width**, with a rounded overlap cap. The cap is hidden under the parent (or vice versa) at a ±60° rotation range.
* Put the pivot at the centre of the cap circle. Draw the cap edge with no outline where it meets the parent, so the joint reads as continuous. The outline stays on the outer silhouette only.
* Draw the far-side limbs about 5–8 % darker, or in their shadow tone, and layer them behind the torso. That helps the 3/4 read at combat scale.
* Keep part rects compact. Fill the rect, leave a 4 px margin, and give separate symbols to separate shapes (don't paint a whole arm into one rect if it bends).

Readability at combat scale: at about 230 px of figure height, any detail smaller than **about 1/100 of the figure height** disappears.
Faces read only as eye shapes, brows and hair silhouette, so design those to read at that size.

## 6. Faces in Klei style (what to match)

From the dialog close-ups of Sal and Nadan [E]:
* Eyes: **almond or blade shapes**. A heavy black upper-lid line extends past the eye into a short flick. The sclera is a small white wedge. The iris and pupil form one large black disc, or a dark disc with a tiny hard white glint. The lower lid line is thin or absent.
* Brows: thick angular black wedges that carry most of the expression.
* Nose: an angular wedge line with a nostril tick, lit-side line omitted.
* Mouth: a short line plus a small lower-lip shadow. Teeth are flat white blocks with line separators, and grimaces are big and graphic (Nadan).
* Planes: jaw and cheekbones are suggested by one shadow shape and a few lines. No blush gradients.

## 7. Blending in the anime look (our house style)

Goal: read as "anime-inspired character drawn by a Griftlands artist", not as a pasted gacha render.
Rule of thumb: **keep Griftlands' rendering (line, tone count, palette, grain) and take anime only in shapes (eyes, hair, face proportions).**

**Eyes** (the main anime signal):
* Up to about **2x the Klei eye size**: eye height ≈ 1/5–1/4 of face height (brow to chin), versus about 1/8 for Klei adults. Keep them almond or blade shaped, not round, so they match Sal-style faces.
* Upper lash line in black, **thickest stroke on the face** (k ≈ 0.025 × head height), with a small outer flick and an optional 1–2 lash spikes. The lower lash is a short thin stroke, or none.
* Iris: **two flat tones** (base, plus a hard-edged darker upper band that is the lid shadow), a black pupil, and **one hard white glint of at least 5 px at export** (DXT rule). An optional second smaller glint is allowed if at least 4 px. No iris gradients, no sparkle stacks.
* Iris colour may be saturated (an accent slot). This is the one place anime saturation fits naturally.

**Face shape:** a smaller nose (wedge line only) and mouth than Klei's, and a slightly softer jaw. Keep one angular cheek or jaw plane shadow so it stays in-world. Adults never go chibi or baby-faced.

**Hair:**
* Anime clumping: large locks with pointed tips, a few stray strands, and fringe in front of the brow line. Split it into `hair_back` and `hair_front` for parallax.
* One hard-edged shadow band under the fringe and on the occluded side. An optional anime "angel ring" highlight as **one flat lighter band** with zigzag edges, never a glossy gradient.
* Outline at silhouette weight, with interior strand lines at interior weight and open ends.
* Colour: natural or stylised but **desaturated to 25–50 % saturation**, unless the hair is the character's single accent.

**Proportions:** **7–7.5 heads** (a slightly larger head than Klei's 7.5–8) with slimmer limbs if desired. State head counts **both ways**: skull only (crown to chin) and with hair, since anime hair adds a lot of head mass on screen (Saela: 6.8 skull-only, about 5.4 with hair). Keep **Griftlands-sized hands and boots**, because small anime hands vanish at combat scale. Keep shoulders broad enough for the silhouette to read beside Klei bodies.

**Cel shading:** exactly as in section 3: one hard shadow tone per material, hue-shifted. Key light: **screen upper-left in the facing-right source drawing**, so shadows fall on the screen-right, lower side of each form; it mirrors with the fighter. For a character facing right that light comes from slightly *behind* her, which is also what Klei's Sal dialog art shows (shadows on the screen-right side of her jaw, scarf and torso) [E]. Keep it consistent across every part and pose. Shadow masses cover roughly a third to a half of each form as graphic wedges and drips, not thin rim crescents (Saela r5, `griftanim.ink` `mass`); faces keep only small plane shadows so expressions read. Anime-style ambient-occlusion lines under the chin and hair are fine as **shadow shapes**, not gradients.

**Costume:** anime silhouettes (asymmetric coats, long scarves or ribbons, detached sleeves) built from Havarian materials: worn cloth, leather straps, buckles, pouches, riveted plates with hatching, and cyan or yellow-green tech lights on the glow layer.
At most two saturated accents per character, with the rest muted.

**Do not use:** soft airbrush shading, glossy specular hair, coloured or sepia line art, screentone dots, bloom, sparkles, pastel full-saturation palettes, thin uniform vector lines, pure-white large fills, or anime "speed-line" FX baked into body parts. **FX go in separate banks** (AUTHORING 11); the one exception is a colour effect on a body part itself, such as an edge flare keyed as an `add` track on the weapon slot.

## 8. Automated style check (run on every preview we render)

**Implemented (r5) as `griftanim/qa.py`**, run by every `griftanim pack` as warnings and by `griftanim qa
characters/<id>`; the per-character tests (`tests/test_saela.py`) turn them into failures. Implemented:
line core colour, silhouette stroke width (needs `qa.head_height`), grain, saturation and accents,
margins, and shadow coverage per material (needs `qa.materials`); plus motion checks (planted-foot skate,
idle amplitude). Not implemented: "shadow tones per material" as a count, the smallest multicolour
feature, and the AA ring width. The table remains the target:

| check | target (Klei reference) |
|---|---|
| line core colour | max(RGB) ≤ 20 |
| silhouette stroke width (min of h/v run) | median ≈ 0.018 × head height (±40 %), never < 1 px |
| shadow tones per material | 1 (2 allowed for metal) |
| grain 5x5 luminance std in fills | median 1.5–3.5, p90 ≤ 5 |
| fill saturation | median ≤ 40 %, accents ≤ 2 hues above 60 % |
| part margin | ≥ 4 px fully transparent on all sides |
| smallest multicolour feature | ≥ 4 px at export (DXT) |
| alpha | RGB = 0 where alpha = 0; silhouette AA ring ~1 px |

Then composite one preview next to the Sal and Wrux reference crops at the same head height and compare them visually with Read. A Klei-crop side-by-side stays in the scratchpad and never goes in the repo.
