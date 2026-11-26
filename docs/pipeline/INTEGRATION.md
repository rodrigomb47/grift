# Hooking custom art and animation into Griftlands characters and battles

How a mod points the game at its own animation zips, which `CharacterDef` and
`fight_data` fields control a character's art and combat presentation, and which
**animation names** a custom fighter's bank has to contain. Written 2026-11-26,
before we had the game's own scripts or the user's earlier native-animation mods.
The byte format of the zips is in [FORMAT.md](FORMAT.md), textures are in
[TEX.md](TEX.md), and drawing rules are in [ART_STYLE.md](ART_STYLE.md).

**Evidence labels** (the same ones FORMAT.md uses):

| Label | Meaning |
|---|---|
| **CONFIRMED** | Seen directly: a mod's Lua does exactly this, or the name or value is in a real sample bank. A pattern that works in a shipped mod is CONFIRMED to load. That doesn't prove what the engine does with it internally. |
| **INFERRED** | Our reading of the evidence. It's consistent with everything we've seen, but no code or test proves it. |
| **OPEN** | Unknown. Only the game's scripts, the user's earlier mods, or an in-game test can answer it. Section 6 lists these as a grep checklist. |

Paths like `DemocraticRace/content/builds.lua:10` are relative to the read-only clone
directory `scratchpad/ext/RageLeague_*` (or `Truinto_*`, `reulan_*`). Nothing from
those repos was executed, and no code or assets were copied out of them.

---

## 0. TL;DR

1. **A mod addresses its own files as `"ALIAS:relative/path"`.** `ALIAS` is either
   the `alias` field in the table `modinit.lua` returns (`"DEMOCRATICRACE"`), or the
   name passed to `MountModData("JuniorElderExpandedMod")`. Vanilla assets are
   addressed without a prefix (`"anim/med_portrait.zip"`). CONFIRMED.
2. **A custom creature-style character needs one line of build registration:**
   ```lua
   Content.AddCharacterBuilds{ my_build = CreateCreatureBuild{
       dialog_build = "ALIAS:anim/x.zip", dialog_anim = "ALIAS:anim/x.zip",
       combat_anims = { "ALIAS:anim/x.zip" }, portrait_anim = "anim/med_portrait.zip" } }
   ```
   and then `CharacterDef("ID", { build = "my_build", ... })`. One zip can be the
   build *and* the anim bank for both dialog and combat. CONFIRMED: DemocraticRace
   ships exactly this for "Hesh of the Dark". Note, though, that the shipped example
   is a negotiation-only character and its zip contains **no combat anims**.
   **No cloned mod proves a fully custom combat bank in battle.** The user's earlier
   mods are our best evidence for that, and they arrive tomorrow.
3. **Person builds are a different system.** They take a body build zip plus a
   separately registered `head`, glove type and colour slots (`skin_colour`,
   `hair_colour`, `base_glove`). Their animation comes from shared Klei banks such
   as `anim/med_combat_*.zip`, which move a shared humanoid rig by symbol name.
   INFERRED from four person-style defs. We don't yet know that rig's symbol list,
   so we can't target it today.
4. **Anim names are plain strings chosen in Lua.** Attack defs name their own anims
   (`anim`, `pre_anim`, `post_anim`). The engine also asks for a fixed set of
   reaction anims. The best evidence for that fixed set is the remap tables that
   mods pass to `anim_mapping` and `FIGHTER_REMAP_ANIMS`:
   `idle, hit_mid, hit_mid_pst_idle, hit_mid_pst_stunned, defend_pre, defend,
   defend_pst, stunned_pre, stunned, stunned_pst, step_forward, step_back`. Add to
   those `death`, `surrender`, `riposte` and `taunt` (section 5.3).
5. **Recommendation:** the tool should support both styles, but our first anime
   NPCs should be **creature-style builds with a complete custom bank**. Prove it in
   game with a placeholder "tier-1" bank and the anim-request logger from
   section 6.4 before we spend effort on final art (section 7).

---

## 1. What was read

| Source | What it contributed |
|---|---|
| `DemocraticRace/content/builds.lua` (whole file) | `CreatePersonBuild`, `CreateCreatureBuild`, `Content.AddCharacterBuilds`, mod-zip paths |
| `DemocraticRace/content/characters/*.lua` (all six files) | `COGNITIVE_HESH` (custom creature build), `DEM_MUTANT_BOG_MONSTER` (`battle_preview_anim`, `anim_mapping`), advisors (person builds + heads + colours) |
| `DemocraticRace/content/battle/*.lua` (all four files) | card `anim`/`anims` fields |
| `DemocraticRace/modinit.lua`, `patches/general/{character_offset,custom_agent_portrait,dialog_broadcasts,dual_purpose_cards}.lua`, `ui/screen/SupportScreen.lua` | load order, `paperdoll_util.SetCharacterData`, `Widget.AgentPortrait`, `Encounter:Emote`, `Widget.AnimatedCharacter`, `Fighter.CreateFromAgent` signature |
| `ReplaceHesh` (whole repo) | **Text only.** It wraps `Content.LookupString` to replace the word "Hesh" and touches no art or animation. CONFIRMED. |
| `GriftlandsExpanded/mod_content/sal_boss_{1,2,3}_mod.lua` | the richest `fight_data` examples: attacks with `anim`/`pre_anim`/`post_anim`, the condition-driven `FIGHTER_REMAP_ANIMS`, `idle_anims`, `shadow_symbol`, `Present` |
| `EscapeTheBog/content/characters/{bonus_burrs,the_bog,bogger_boss_illusion}.lua`, `patches/general/set_temp_fighter_behaviour.lua` | `OnJoinBattle`/`StartMoving`/`UpdateMoving`, `AnimFighter:PlayAnim`/`WaitAnim`, `SetXFlip`, formations. Also a commented-out `fight_data` block that looks copied from the vanilla `BOG_BURR_BOSS` (INFERRED). |
| `CharacterRandomizer/script/patches/{comprehensive_attack_fallbacks,disguise_paperdoll_util,create_dummy_agent,replace_agent_init_fn}.lua` | `AnimFighter.DoAttack`, `GetPresentation`, `AnimController:GetAnimInfo`, the modder's survey of attack anim names, agent→def field fallthrough |
| `ChallengeFight`, `CrossCharacterCampaign`, `GriftlandsExtraCardMod`, `Truinto_Griftlands`, `reulan_gl_esper`, `EscapeTheBog/modinit.lua` | aliases and `MountModData`, player card anims, summoning (`Fighter.CreateFromAgent`, `ActivateNewFighters`) |
| `samples/{hesh.png,boss_bog_monster_slide}/anim.bin` | anim names actually present. Scanned by our own `probe/integ_anim_names.py` (`python3 -I`), which matches FORMAT.md §9. |
| `How_I_Built_the_Griftlands_Mods.txt` (the user's write-up) | requirements for our pipeline (section 2.4) |

Also grepped across every cloned `.lua` file: `CreatePersonBuild, CreateCreatureBuild,
AddCharacterBuilds, combat_anims, dialog_build, dialog_anim, portrait_anim,
battle_preview_anim, anim_mapping, PlayAnim, anim =, pre_anim, post_anim, build =,
head =, fight_data, behaviour, MakePicker, CharacterDef, AddCharacterDef, base_def,
status_widget_*, engine.asset, MountModData, alias, ".zip"`, plus every
`!emote` token in the conversation scripts.

---

## 2. Mod paths and asset loading

### 2.1 The `ALIAS:` prefix

| Form | Example | Evidence |
|---|---|---|
| `alias` field in the table `modinit.lua` returns | `alias = "DEMOCRATICRACE"` → `"DEMOCRATICRACE:assets/anim/hesh.png.zip"` | `DemocraticRace/modinit.lua:381`, `content/builds.lua:12-14`. CONFIRMED. |
| `MountModData("NAME")` at the top of `modinit.lua` | `MountModData("JuniorElderExpandedMod")` → `"JuniorElderExpandedMod:mod_content/icons/phase1.png"` | `GriftlandsExpanded/modinit.lua:1`, `sal_boss_3_mod.lua:46`. CONFIRMED. |
| Both forms work for `require` | `require "DEMOCRATICRACE:content/builds"`, `require(self_dir .. "sal_boss_1_mod")` | CONFIRMED |
| Vanilla assets take no prefix | `"anim/med_portrait.zip"`, `"anim/med_combat_drusk_01.zip"`, `"battle/conditions/acidic_slime.tex"` | CONFIRMED |

Several mods (DemocraticRace, ChallengeFight, CrossCharacterCampaign) have a
commented-out `MountModData` line and use `alias` instead. **Use the `alias`
form**, and give it a unique upper-case prefix. INFERRED: `alias` is the newer API.
Whether the prefix is case-sensitive is OPEN, so always spell it exactly as declared.

The folder layout inside a mod is free-form. DemocraticRace keeps its zips in
`assets/anim/`. CONFIRMED.

### 2.2 What can be loaded from a mod

| Asset | How | Evidence |
|---|---|---|
| Animation zip (`anim.bin` + `build.bin` + `atlas0.tex`) | a path string in a build def or `battle_preview_anim` | CONFIRMED (two shipped zips) |
| Loose PNG as a texture | `engine.asset.Texture("ALIAS:path.png")`, a card or condition `icon = "ALIAS:...png"`, DemocraticRace's `custom_portrait` | CONFIRMED. The engine loads PNGs at runtime for UI textures. |
| PNG as an atlas *inside* an anim zip | not seen. Both sample zips use KTEX `atlas0.tex`. | OPEN. The name `hesh.png.zip` hints at a PNG→zip tool, but that's not evidence. Write KTEX (TEX.md). |

### 2.3 One zip, three roles

`hesh.png.zip` holds `build.bin` (build `beast_dial`, one symbol `chest`) **and**
`anim.bin` (five anims). The same path is passed as `dialog_build`, `dialog_anim`
and the only `combat_anims` entry. CONFIRMED. So the engine is happy to take the
build and the anims from the same file. Splitting into several zips is also allowed,
because `combat_anims` is a list (section 3.5).

### 2.4 Requirements from the user's write-up

The user's earlier mods compiled art into "native animation banks and atlases with
defined scale, facing, and anchor points." In their words, "the body needs the entire
chain, not just a good attack frame: idle, wind-up, contact, recovery, travel, hit,
guard, stagger, and defeat." Stance characters need recoveries that land in the right
stance idle, effects are separate assets (trails, projectiles, auras, area layers),
and actions follow an explicit timeline: pose → sound → effect launch → impact → return.

They also note a sizing trap: "mixing animation-bank dimensions with world units made
size estimates wrong". There's also a death edge case: "native death can detach the
Fighter before the collapsed animation is requested."

These describe how their earlier mods behave (their claims, not tested by us).
They match what the Lua below shows: the engine asks for a fixed set of named
reaction anims, plus attack anims that your attack defs name.

---

## 3. Build defs (task a)

### 3.1 Registration API

```lua
-- DemocraticRace/content/builds.lua (whole file, CONFIRMED)
local new_builds = {
    female_benni_build = CreatePersonBuild{
        gender = GENDER.FEMALE,
        file = "anim/med_female_tei_utaro_build.zip",   -- vanilla body build zip
        gloves = GLOVES.SIMPLE,
        colours={base_glove = 0x312926ff},
        -- no_hand_swap = true,
        glow = { colour = 0x11FFFEFF, bloom = 0.15, threshold = 0.02 }
    },
    cognitive_hesh_build = CreateCreatureBuild({
        dialog_build = "DEMOCRATICRACE:assets/anim/hesh.png.zip",
        dialog_anim = "DEMOCRATICRACE:assets/anim/hesh.png.zip",
        combat_anims = { "DEMOCRATICRACE:assets/anim/hesh.png.zip", },
        portrait_anim = "anim/med_portrait.zip",
    })
}
Content.AddCharacterBuilds(new_builds)
```

* The table key (`cognitive_hesh_build`) is the **build key** that a `CharacterDef`
  references through `build = "..."`. CONFIRMED (`cognitive_hesh.lua:20`, `advisors.lua:109`).
* Vanilla build keys are referenced the same way, e.g. `build = "drusk_01"`,
  `"grout_eyes"`, `"male_phicket"` and `"male_clust_trademaster"`. CONFIRMED. So mod and
  vanilla builds share one namespace. **Prefix our keys** (e.g. `mymod_kestrel_build`).
  INFERRED: a key that collides with a vanilla one would replace it.
* DemocraticRace requires `content/builds` (modinit line 126) before it loads
  `content/characters/` (line 199), all inside `OnLoad`. CONFIRMED order. That it
  *must* be done in this order is INFERRED.
* Per-gender builds: `base_builds = { [GENDER.UNDISCLOSED] = "automech_spark_baron_01" }`
  (`sal_boss_1_mod.lua:63-65`). Quest code reads them as
  `Content.GetCharacterDef(id).base_builds[agent.gender]` and swaps them in at runtime
  with `agent:SetBuildOverride(key)` / `agent:SetBuildOverride()` to reset
  (`democratic_race_main.lua:341-346`, `util.lua:303`). CONFIRMED.
* Skins: named characters are often *skins* (`Content.GetCharacterSkin(uuid)`) over a
  generic def. Skin properties are pushed onto the def (`create_dummy_agent.lua`).
  CONFIRMED that skins exist. We don't need skins for original NPCs.

### 3.2 Creature builds

`CreateCreatureBuild{ dialog_build, dialog_anim, combat_anims = {...}, portrait_anim }`

| Field | Meaning | Label |
|---|---|---|
| `dialog_build` | the zip whose `build.bin` supplies symbols in dialog (conversation) scenes | CONFIRMED field. Meaning INFERRED from the name. |
| `dialog_anim` | the zip whose `anim.bin` supplies dialog anims (`idle_<mood>` …) | same |
| `combat_anims` | a list of zips searched for combat anims. INFERRED: the build symbols also come from here, or from `dialog_build`, in combat. | same |
| `portrait_anim` | the anim bank the portrait widget plays. Hesh points it at the **vanilla** `anim/med_portrait.zip`. | CONFIRMED field |

What the Hesh example tells us:

* `COGNITIVE_HESH` has `base_def = "MONSTER"`, `negotiation_data`, and **no
  `fight_data`**. It only appears in a `BasicNegotiation`
  (`request_ctenophorian_mystery.lua:1051-1064`). Its zip has only
  `idle_neutral, idle_angry, portrait_neutral, portrait_angry, idle_side`. So it
  proves that a custom zip works for dialog and negotiation. It **doesn't** prove
  that a custom zip works in combat. CONFIRMED.
* The author left `-- Can't figure this out.` above `build = "cognitive_hesh_build"`,
  and `-- head = "head_luminari"` commented out. CONFIRMED text. INFERRED: a creature
  build doesn't use `head`.
* The author also installed two patches of their own:
  * `custom_portrait = "DEMOCRATICRACE:assets/portraits/hesh_portrait.png"`, applied
    by wrapping `Widget.AgentPortrait:SetAgent`. It shows a PNG and **hides
    `portrait_anim`** (`patches/general/custom_agent_portrait.lua`).
  * `character_offset = {40, 240}`, applied by wrapping `paperdoll_util.SetCharacterData`
    and calling `anim_model:SetPos(...)` (`patches/general/character_offset.lua`).

  Both fields are **mod-defined, not vanilla**. CONFIRMED.
  INFERRED: the vanilla `med_portrait.zip` anims don't reference the custom build's
  symbol (`chest`), so the portrait came out wrong or empty and was replaced by a PNG.
  The hesh element sits at about y = −25 (centre of an 844-px image, y-down), so the
  art hangs about 396 px below the bank origin. The +240 offset then lifts it.
  INFERRED from that: the **dialog origin is expected near the feet**, which is OPEN
  until checked against a Klei dialog bank.
* `scale_adjust = 1.5` and `compendium_offset = {-200, 0}` are set, but no cloned
  patch reads them. INFERRED: they're vanilla fields for dialog and compendium scale
  and placement. OPEN.

### 3.3 Person builds

`CreatePersonBuild{ gender, file = "anim/<body>_build.zip", gloves = GLOVES.X, colours = { base_glove = 0xRRGGBBAA }, no_hand_swap, glow = { colour, bloom, threshold } }`

Each def using one also sets `head = "head_<...>"`, `skin_colour = 0x...`, and often
`hair_colour`. Four examples. The field values are CONFIRMED. Where a row says "inherited", that's INFERRED, because the def sets no `combat_anims` of its own:

| Def | `build` | `head` | Combat bank | Extra `anims` |
|---|---|---|---|---|
| `ADVISOR_MANIPULATE` (Benni) | `female_benni_build` (mod person build over the vanilla Tei body) | `head_female_kradeshi_13` | inherited from `base_def = "PRIEST"` | none |
| `ADVISOR_DIPLOMACY` | `male_clust_trademaster` (vanilla) | `head_male_shopkeep_002` | inherited (`SPARK_BARON_TASKMASTER`) | none |
| `JAKES_GHOST` | `male_phicket` (vanilla) | `head_female_grifter` | `combat_anims = { "anim/med_combat_sword_phicket_assassin.zip" }` | `anims = { "anim/weapon_sword_phicket_assassin.zip" }` |
| `GUARDIAN_AUTOMECH` | `base_builds` → `automech_spark_baron_01` | `head_automech_spark_baron_01` | `combat_anims = { "anim/med_combat_automech_sparkbaron.zip" }` | `anims = { "anim/weapon_blaster_automech_spark_baron.zip" }` |

INFERRED from this:

* A person is assembled at runtime from a **body build**, a **head build**, a
  **glove** variant, an optional **weapon/prop build** (`anims`), and **colour
  slots**. Combat motion comes from a **shared anim bank** (`med_combat_<archetype>`)
  that drives the shared humanoid rig's symbols by name. Two examples support this.
  Jakes Ghost puts a female head (`head_female_grifter`) on a male body build
  (`male_phicket`). Benni combines Tei Utaro's female body, a Kradeshi head and
  `PRIEST`'s inherited combat anims. Mixing like that only works if every piece
  targets one shared rig.
* `med_` is probably a rig size ("medium"): `med_portrait`, `med_combat_*`,
  `med_female_*_build`. INFERRED from naming alone.
* Cards can carry `anims = { "anim/weapon_*.zip" }` too (`quest_cards.lua:16`,
  `quest_items.lua:15`, `items_mod.lua:108`). INFERRED: these are prop or weapon
  symbol overrides, loaded while the card's anim (e.g. `melee_item`, `throw`) plays.
* `glow` and `colours` probably map onto build symbol **channels**. Klei's slide build
  has symbols on channels `colour` and `glow` (FORMAT.md §9.2). INFERRED.
* Custom heads: how a mod would register a new `head_*` key is **OPEN**. No cloned mod
  does it.

### 3.4 Person vs creature at a glance

This table summarises §3.2 and §3.3. The person-build column is mostly INFERRED.

| | Creature build (`CreateCreatureBuild`) | Person build (`CreatePersonBuild` + `head`) |
|---|---|---|
| Art | the whole character in our build(s): any symbols, any proportions | body + head + gloves + weapon, which must match the Klei rig's symbol names, frame indices and pivots |
| Combat anims | **ours**, from `combat_anims` | Klei's shared bank (`med_combat_*`), optionally plus our own extra zips |
| Dialog anims | **ours** (`dialog_anim`) | Klei's dialog bank. All of the roughly 80 conversation emotes work for free. |
| Portrait | ours, or a PNG via a patch | Klei's `med_portrait` on our head |
| Recolours | bake them into the art, or use multiple builds | `skin_colour`, `hair_colour`, `colours{}`, `glow` |
| Blocker today | none for authoring. The in-game combat proof is OPEN. | the rig's symbol list, frame layout and pivots are unknown. We need Klei's `med_*` zips or the user's banks. |

### 3.5 Where the zips get loaded

* `paperdoll_util.SetCharacterData(anim_model, char, combat, scale, ...)` builds the
  visual from an agent. CONFIRMED signature (wrapped by two mods). `char.combat_anims`
  and `char.anims` are read off the agent (`disguise_paperdoll_util.lua:14-15`).
  CONFIRMED.
* Fields fall through from agent to def. `Agent.CreateDummyAgent` reproduces an
  `__index` that looks up `Agent`, then `aspects`, then `def`
  (`create_dummy_agent.lua`). INFERRED: the real `Agent` behaves the same way, so
  `CharacterDef.combat_anims` acts as the agent's value.
* `combat_anims` can sit on the build (Hesh) **or** directly on the `CharacterDef`
  (Drusk Ancient, Jakes Ghost, Automech). CONFIRMED. Precedence and merge order are
  OPEN.
* `combat_anims` is a **list**. INFERRED: the engine looks names up across every
  listed bank. That would let us put **core reactions in one zip and signature moves
  in another**, or add our own anims to a vanilla rig bank. The search order and how
  duplicate names resolve are OPEN.
* Whether a build is identified by its zip path or by the `build_name` stored inside
  `build.bin` (hesh's is `beast_dial`, which may be a reused vanilla name) is OPEN.
  Use unique, mod-prefixed `build_name`s anyway (FORMAT.md §11 item 6).

---

## 4. `CharacterDef`, `fight_data`, behaviour (task b)

### 4.1 Registering a def

```lua
Content.AddCharacterDef( CharacterDef("ID", { base_def = "NPC_BASE" | "MONSTER" | "<vanilla id>", ... }) )
Content.GetCharacterDef("ID"):InheritBaseDef()   -- DemocraticRace and EscapeTheBog always call this
```

CONFIRMED. GriftlandsExpanded skips `InheritBaseDef()` for its `NPC_BASE` bosses.
INFERRED: you need the call when you want to inherit from a concrete base such as
`DRUSK_1` or `PRIEST`. **Inheritance also brings in the base's attacks.** The Bog
Mutant's picker uses `drusk_01_splort` and `drusk_02_attack1`, which it doesn't
define itself (`mutant_bog_monster.lua:40-43`). Those inherited attacks request
**their own anim names**, which our bank must contain or remap (section 4.5).

### 4.2 `CharacterDef` fields seen (art and presentation related)

| Field | Example | Meaning | Label |
|---|---|---|---|
| `build` | `"cognitive_hesh_build"`, `"drusk_01"` | build key (§3.1) | CONFIRMED |
| `base_builds` | `{ [GENDER.UNDISCLOSED] = "automech_spark_baron_01" }` | build per gender | CONFIRMED |
| `head` | `"head_female_kradeshi_13"` | head build key (person builds) | CONFIRMED |
| `skin_colour`, `hair_colour` | `0xF0B8A0FF` | RGBA tints (person builds) | CONFIRMED field, INFERRED effect |
| `combat_anims` | `{ "anim/med_combat_drusk_01.zip" }` | combat anim banks | CONFIRMED |
| `anims` | `{ "anim/weapon_sword_phicket_assassin.zip" }` | extra (weapon) builds/anims | CONFIRMED field, INFERRED meaning |
| `idle_anims` | `{ guarding = "idle_neutral_guarding_ranged" }` | dialog idle override per state | CONFIRMED field (`sal_boss_1_mod.lua:253-256`), state names OPEN |
| `battle_preview_anim` | `"DEMOCRATICRACE:assets/anim/boss_bog_monster_slide.zip"` | boss intro slide bank (anims `pre`, `idle`, `pre_fx`, `idle_fx`) | CONFIRMED |
| `battle_preview_offset` | `{ x = 100, y = 0 }` | slide placement | CONFIRMED |
| `battle_preview_glow` | `{ colour = 0xF2FE79FF, bloom = 0.12, threshold = 0.02 }` | slide glow | CONFIRMED |
| `battle_preview_audio` | `"event:/ui/prebattle_overlay/..."` | slide sound | CONFIRMED |
| `boss` | `true` | boss flag (slide and preview) | CONFIRMED |
| `scale_adjust`, `compendium_offset` | `1.5`, `{-200, 0}` | dialog scale and compendium placement | field CONFIRMED, meaning OPEN |
| `voice_actor` / `voice_actors` | `"robot1"`, `{ [GENDER.MALE] = {...} }` | barks | CONFIRMED |
| `species`, `gender`, `unique`, `alias`, `faction_id`, `tags`, `renown`, `combat_strength`, `death_item`, `death_money`, `hide_in_compendium`, `title`, `shorttitle`, `loc_strings` | | non-art metadata | CONFIRMED |
| `custom_portrait`, `character_offset` | | **DemocraticRace patches, not vanilla** (§3.2) | CONFIRMED |

### 4.3 `fight_data` fields seen

| Field | Example | Meaning | Label |
|---|---|---|---|
| `MAX_HEALTH` | `150`, `MAX_HEALTH_LOOKUP.LOW` | HP | CONFIRMED |
| `MAX_MORALE` | `MAX_MORALE_LOOKUP.IMMUNE / HIGH / MEDIUM` | surrender threshold. `IMMUNE` means the fighter never surrenders. | CONFIRMED field, meaning INFERRED |
| `battle_scale` | `1.0`–`1.25` | combat draw scale | CONFIRMED field, units OPEN |
| `status_widget_dx`, `status_widget_dy` | `0.5`, `-0.95` | offset of the HP bar and condition row. Screenshots show it under the feet. | CONFIRMED field, meaning INFERRED |
| `status_widget_head_dx`, `status_widget_head_dy` | `0.0, 4.5`; `1.0, 2.5` | offset of the head widget (intent icons above the head) | same |
| `shadow_symbol` | `"hips"` | build symbol the ground shadow follows (so the person rig has a `hips` symbol) | CONFIRMED field, INFERRED meaning |
| `shadow_scale` | `8.5`; `0.0` = "Doesn't add a shadow prefab if 0" (mod comment) | shadow size | CONFIRMED |
| `death_fade_delay`, `death_fade_time` | `1.85`, `0`; `-1` on the burr boss | how the body fades after `death` | CONFIRMED field, INFERRED meaning |
| `no_despawn`, `stationary`, `approach_distance`, `ranged_riposte`, `formation` | burr boss: `true, true, 6, true, FIGHTER_FORMATION.FRONT_X` | movement and placement | field names CONFIRMED, but only in a commented-out block (`the_bog.lua:129-279`) that looks copied from vanilla (INFERRED). Meanings INFERRED from the names. |
| `OnJoinBattle(fighter, anim_fighter, fight_screen)` | plays `emerge` | custom entrance | CONFIRMED |
| `StartMoving(anim_fighter, x, z, move_type, fx_tags, force_run)`, `UpdateMoving(anim_fighter, dt)` | grout "burrows": `surrender` (remapped to `death`), teleport, `emerge` | override travel | CONFIRMED |
| `fx` | `{ flead_dust = { auto = true } }` | attached FX | CONFIRMED field |
| `anim_mapping` | `{ splat = "splort" }` | logical → actual anim name (§4.5) | CONFIRMED |
| `cards` | `{ "graceful_swing", ... }` | the fighter's cards | CONFIRMED |
| `attacks` | `{ id = table.extend(NPC_MELEE){...} }` | the fighter's own attack cards (§4.4) | CONFIRMED |
| `conditions` | `{ id = {...} }` | fighter-local conditions | CONFIRMED |
| `behaviour` | `{ OnActivate = fn, <Pattern> = fn, ... }` | AI (§4.6) | CONFIRMED |

Status widget, scale and shadow numbers have to be **tuned per character** once
our art's size is known. Record them in our character source next to the art.

### 4.4 Attack defs: where anim names enter

```lua
-- sal_boss_1_mod.lua:104-120 (CONFIRMED)
Precision_shot = table.extend(NPC_ATTACK) {
    name = "Precision Shot",
    anim = "shoot", pre_anim = "shoot_pre", post_anim = "shoot_pst",
    hit_tags = { "spark" },
    flags = battle_defs.CARD_FLAGS.RANGED | battle_defs.CARD_FLAGS.SPECIAL,
    base_damage = 14, hit_count = 1, ...
    OnPostResolve = function( self, battle, attack ) ... end },
```

* The templates are `NPC_MELEE`, `NPC_RANGED`, `NPC_BUFF` and `NPC_ATTACK`
  (`require "content/characters/base_types"`). CONFIRMED names. **Their default
  `anim` values are OPEN.** An attack with no `anim` falls back to the template's,
  and our bank must have it.
* `anim` is the main action, played via `AnimFighter:DoAttack(attack, screen)`.
  `pre_anim` and `post_anim` are optional lead-in and recovery anims. Klei names
  them `X_pre` / `X` / `X_pst`. A `post_anim` can also *transition into a different
  idle* (`post_anim = "idle_ground_pre"`). CONFIRMED.
* One mod spells it `pre_anim = "idle_ground_post"` while the same file uses
  `"idle_ground_pst"` elsewhere (`sal_boss_1_mod.lua:146` vs `:191`). One of the two
  probably doesn't exist in the bank. Nothing obvious broke, so a **missing
  pre/post anim may be tolerated**. INFERRED and weak. Don't rely on it.
* `hit_count = 3` with a single `anim`: how damage ticks line up with the anim's
  frames is **OPEN**. `anim.bin` has no event track (FORMAT.md §0), so timing must
  live in Lua or in fixed rules. `AnimFighter:GetPresentation(anim_id)` returns
  `anim, presentation` (`comprehensive_attack_fallbacks.lua:53`). INFERRED: the
  `presentation` holds that timing. **Top priority for tomorrow.**
* Player cards use the same fields (`anim = "stab"`, `"hemorrhage"`, `"run_forward"`,
  …). They matter only if one of our characters is ever the player-controlled fighter.

### 4.5 Remapping: `anim_mapping` and `FIGHTER_REMAP_ANIMS`

* `fight_data.anim_mapping = { requested = "actual" }`. CONFIRMED examples:
  `splat → splort` (Bog Mutant reusing Drusk attacks), `riposte → debilitate` (Jakes
  Ghost on the phicket-assassin bank), `surrender → death` (grout eye), and, in the
  commented-out, apparently vanilla burr-boss block, `idle → idle2, hit_mid_pst_idle → hit_mid_pst_idle2, defend_pst →
  defend_pst2, stunned_pst → stunned_pst2`. There's also `eye_closed_anim_mapping`,
  a second state-specific table on the burr boss.
* A **condition** can also carry `anim_mapping` and swap a whole anim set at runtime.
  It broadcasts `BATTLE_EVENT.FIGHTER_REMAP_ANIMS` with the table on apply, and
  without one on remove (`sal_boss_1_mod.lua:160-207`). The condition's
  `pre_anim`/`post_anim` (`stunned_ground_pre` / `stunned_ground_pst`) play around it.
  CONFIRMED.
* INFERRED: the engine asks for **logical names**, and remaps turn them into names
  the bank actually has. The keys of these tables are therefore our best list of
  engine-requested names (§5.3). For our tool:
  * **Stances** (the user's Narmaya, or any anime "mode change") map naturally onto
    a condition with a `FIGHTER_REMAP_ANIMS` table such as
    `{ idle = "idle_stance2", hit_mid = "hit_mid_stance2", ... }`.
  * Borrowed or inherited attacks can be pointed at anims we have.

### 4.6 Behaviour and picker patterns

```lua
behaviour = {
    OnActivate = function( self, fighter )
        self.attacks = self:MakePicker()
            :AddID( "graceful_swing", 1 )      -- id, weight
            :AddID( "slash_open", 1 )
        self.buff = self:MakePicker():AddID( "regain_composure", 1 )
        self.summon = self:AddCard( "etb_bogger_boss_kalandra_summon" )   -- a single card handle
        self.fighter:AddCondition( "combo_factor" )
        self:SetPattern( self.Cycle )
        self:Present( function( screen, ent )          -- presentation-only callback
            screen:DelayForFighter( fighter )
            ent.cmp.AnimFighter:PlayAnim( "taunt" )
        end )
    end,
    Cycle = function( self )                            -- called each turn to queue intents
        if self.battle:GetTurns() % 3 == 0 then self.buff:ChooseCard( 1 )
        else self.attacks:ChooseCard( 1 ) end           -- or :ChooseCards(n)
    end,
}
```

All CONFIRMED (`sal_boss_2_mod.lua:260-290`, `sal_boss_3_mod.lua:186-220`,
`bogger_boss_illusion.lua:393-409`). More from the same files:

* `self:ChooseCard(handle)`, `self:RunBehaviour(battle)`, and a phase switch via
  `self:SetPattern(self.LowHealth)` keyed off `self.fighter:GetHealthPercent()`.
* `self.fighter:GetTeam():SetCustomFormation(table)`.
* Summoning: `Fighter.CreateFromAgent(Agent("ID"), scale)`, `team:AddFighter(f)`,
  `team:ActivateNewFighters()`.
* `Fighter.CreateFromAgent(agent, scale, player_controlled, ...)`. CONFIRMED
  signature (`dual_purpose_cards.lua:130`). `fighter.behaviour =
  FighterBehaviour(fighter, data)` builds a behaviour from a table
  (`set_temp_fighter_behaviour.lua:23`).

Negotiation uses a parallel `negotiation_data.behaviour` with `MakePicker():AddArgument`,
`ChooseGrowingNumbers`, `ChooseComposure`, `AddArgument` and `AddCard`. It needs only
dialog anims. CONFIRMED.

### 4.7 Presentation API visible from Lua

| Call | Seen in | Label |
|---|---|---|
| `ent.cmp.AnimFighter:PlayAnim(name)`, `anim_fighter:PlayAnim(name)`, `anim_fighter:WaitAnim()` | sal_boss_2, bonus_burrs | CONFIRMED |
| `anim_fighter.entity.cmp.AnimController:SetXFlip(fighter:GetTeamID() == TEAM.RED)` | bonus_burrs:7 | CONFIRMED. INFERRED: banks face **screen-right** unflipped, and the enemy (RED, right side) team is flipped. **Author all combat anims facing right.** |
| `anim_fighter:GetHomePosition()`, `entity:SetLocalPosition(x,0,z)`, `Transform:SetPosRot`, `anim_fighter.height`, `destx/destz`, `StopMoving()`, `IsMoving()` | bonus_burrs | CONFIRMED |
| `anim_fighter:CoroDelay(t)`, `fight_screen:ScreenShake(params)` | the_bog (commented-out code only) | names seen. That they work is INFERRED. |
| `AnimFighter.DoAttack(self, attack, screen)`, `self:GetPresentation(id)`, `self.entity.cmp.AnimController:GetAnimInfo(anim)` (nil when missing) | comprehensive_attack_fallbacks | CONFIRMED |
| `screen:DelayForFighter(fighter)` | sal_boss_2 | CONFIRMED |
| Dialog: `Widget.AnimatedCharacter():Refresh(agent)`, `:Emote(name, bool)`, `:SetAutoLoopEnabled(false)`, `.anim:SetAnimDoneFn(fn)`, `Encounter:Emote(agent, emote)`, `enc:PresentAgent(agent, SIDE.LEFT)` | SupportScreen, dialog_broadcasts, etb_final_encounter | CONFIRMED |

### 4.8 Minimal custom fighter, creature style (our template, UNTESTED)

```lua
-- modinit.lua returns { alias = "MYMOD", OnLoad = OnLoad, ... }; this file is required from OnLoad
local battle_defs = require "battle/battle_defs"
Content.AddCharacterBuilds{
    mymod_kestrel_build = CreateCreatureBuild{
        dialog_build  = "MYMOD:anim/mymod_kestrel.zip",
        dialog_anim   = "MYMOD:anim/mymod_kestrel.zip",
        combat_anims  = { "MYMOD:anim/mymod_kestrel.zip" },   -- may add "MYMOD:anim/mymod_kestrel_moves.zip"
        portrait_anim = "MYMOD:anim/mymod_kestrel.zip",        -- OPEN: or med_portrait.zip plus a PNG portrait patch
    },
}
Content.AddCharacterDef( CharacterDef("MYMOD_KESTREL", {
    base_def = "NPC_BASE", name = "Kestrel", unique = true, alias = "MYMOD_KESTREL",
    species = SPECIES.HUMAN, gender = GENDER.FEMALE, build = "mymod_kestrel_build",
    fight_data = {
        MAX_HEALTH = 60, MAX_MORALE = MAX_MORALE_LOOKUP.IMMUNE, battle_scale = 1.0,
        status_widget_dx = 0, status_widget_dy = 0, status_widget_head_dx = 0, status_widget_head_dy = 4,
        anim_mapping = { riposte = "attack1" },                 -- until we author a riposte
        attacks = {
            mymod_kestrel_slash = table.extend(NPC_MELEE){ name = "Slash", anim = "attack1", base_damage = 6,
                                                           flags = battle_defs.CARD_FLAGS.MELEE },
            mymod_kestrel_focus = table.extend(NPC_BUFF){ name = "Focus", anim = "taunt",
                                                          flags = battle_defs.CARD_FLAGS.SKILL | battle_defs.CARD_FLAGS.BUFF,
                                                          target_type = TARGET_TYPE.SELF },
        },
        behaviour = {
            OnActivate = function(self) self.moves = self:MakePicker():AddID("mymod_kestrel_slash", 2):AddID("mymod_kestrel_focus", 1)
                                        self:SetPattern(self.Cycle) end,
            Cycle = function(self) self.moves:ChooseCard(1) end,
        },
    },
}))
Content.GetCharacterDef("MYMOD_KESTREL"):InheritBaseDef()
```

---

## 5. Animation names (task c)

### 5.1 Names actually present in the sample banks (CONFIRMED by our scan)

| Bank | Anims (all `root_symbol = "character"` at the top level, 30 fps, `looping = 0`) |
|---|---|
| `hesh.png.zip` (modder-made, **dialog**) | `idle_neutral` (8 frames), `idle_angry` (8), `portrait_neutral` (2), `portrait_angry` (2), `idle_side` (1) |
| `boss_bog_monster_slide.zip` (Klei bank `boss_drusk_slide`, **boss preview slide**) | `pre` (35), `idle` (100), `pre_fx` (35), `idle_fx` (100). Plus nested sub-anims `fx`, `fx copy`, `drusk1`, `drusk2` whose roots are themselves. |

The portrait anims place the art differently from the idles (element at (-152, 56)
vs (13, -25)). INFERRED: `portrait_*` frames compose the art for the portrait window.
Neither sample is a combat bank. **We have no combat bank to read names from.**

### 5.2 Every anim name referenced in cloned Lua, by context

| Context | Names | Source |
|---|---|---|
| Keys of `anim_mapping` / `FIGHTER_REMAP_ANIMS` (requested names) | `idle, hit_mid, hit_mid_pst_idle, hit_mid_pst_stunned, defend, defend_pre, defend_pst, stunned, stunned_pre, stunned_pst, step_forward, step_back, splat, surrender, riposte` | sal_boss_1:172-205, the_bog:268-273, mutant_bog_monster:31, bonus_burrs:55, sal_boss_2:105 |
| Values (bank names) | `idle_ground, hit_mid_ground, hit_mid_ground_pst_idle, hit_mid_ground_pst_stunned, idle_ground_pst, idle_ground_pre, step_back_ground, step_forward_ground, stunned_ground(_pre/_pst), idle2, hit_mid_pst_idle2, defend_pst2, stunned_pst2, splort, death, debilitate` | same |
| NPC attack `anim` | `stab, taunt, taunt_defend, splort, blast, shoot, bloodbind, attack1, attack2, attack3, slash` | sal_boss_1/2/3, bogger_boss_illusion |
| NPC attack `pre_anim` / `post_anim` | `blast_pre`, `shoot_pre`, `shoot_pst`, `taunt` (as pre), `idle_ground_post` (sic), `idle_ground_pre`, `idle_ground_pst` | sal_boss_1/3 |
| Condition `pre_anim` / `post_anim` | `stunned_ground_pre`, `stunned_ground_pst` | sal_boss_1:168-169 |
| Direct `PlayAnim` | `taunt` (intro via `Present`), `emerge`, `surrender` | sal_boss_2:276, bonus_burrs |
| Player and item card `anim` | `taunt, taunt2, stab, hemorrhage, wildlunge, lacerate, run_forward, strike, kick, whip, stomp, call_in, hero_taunt, hero_taunt2, silentshiv, defend, fightdirty, attack2, melee_item, throw, blast_pre/blast/blast_pst` | GriftlandsExpanded, ExtraCardMod, esper, Truinto, DemocraticRace cards |
| A modder's survey of attack names across vanilla banks (fallback lists) | melee: `slice, swing, slash, smash, crush, stab, punch, bite, whip, poke, cut, claw, attack3, attack2`. Ranged: `throw, blast, shoot, pierce, projectile, spark_canister, grenade, master_blaster`. Generic: `attack1, riposte` ("Everyone has a counter, maybe?"). Universal: `taunt` ("Everyone has a taunt."). | comprehensive_attack_fallbacks:11-48 |
| Dialog: `idle_anims` | `idle_neutral_guarding_ranged` | sal_boss_1:255 |
| Dialog: `AnimatedCharacter:Emote` | `neutral_notepad` | SupportScreen:100 |
| Dialog: `Encounter:Emote` names (the `!token` lines in convo scripts, most used first) | `crossed, dubious, angry, shrug, angry_accuse, fight, point, thought, happy, hips, sigh, injured, placate, scared, bashful, handwave, permit, surprised, give, angry_shrug, take, agree, cruel, salute, question, chuckle, hesh_greeting, spit, eureka, thumb, palm, throatcut, interest, overthere, cagey, neutral, clap, handwring, wince, intrigue, wink, wave, taken_aback, notepad, injured_palm, angry_point, think, greeting, drunk, scared_shrug, humoring, flinch, disappoint, cheers, angry_permit, tired, threaten, reach_weapon, suspicious, over_there, nudge_nudge, neutral_notepad, coin_toss, angry_threaten, wait, sign, sad, nod, laugh, injured_shrug, humouring, happy_call_pet, forgetful, flourish, facepalm, dust_off, disgust` (`!left`, `!right` and `!exit` are staging commands, not emotes) | grep over all convos |
| Not character anims | `jellyfish, ooze, fish_loop, character, shorewaves*, boats_loop_*, rings_1, flickering_glow, …` belong to **plax** (location background) `ANIMATION` nodes with an `animfile` | DemocraticRace/content/plax |

### 5.3 What a custom combat fighter probably needs, ranked

The ranks reflect how sure we are that **the engine itself** will ask for the name.
Anims that only our own attack defs request are free to name as we like.

**Tier 1: provide these. The evidence is strong that the engine requests them.**

| Name | Evidence | Meaning (INFERRED from name and placement) |
|---|---|---|
| `idle` | remap key in 3 places, remapped per stance | combat idle loop |
| `hit_mid` | `FIGHTER_REMAP_ANIMS` key | flinch when hit |
| `hit_mid_pst_idle` | remap key (twice) | recover from the hit back to idle |
| `hit_mid_pst_stunned` | remap key | recover from the hit into stunned |
| `defend_pre`, `defend`, `defend_pst` | remap keys. `defend` is also a card anim. | guard up / hold / down. This is either the block reaction or the gain-DEFEND pose (OPEN). |
| `stunned_pre`, `stunned`, `stunned_pst` | remap keys. A condition plays `_pre`/`_pst` around its own set. | stun enter / loop / exit |
| `step_forward`, `step_back` | remap keys | short moves: formation shifts, or approach and return around melee (OPEN) |
| `death` | a vanilla bank has it (the target of `surrender → death`). The write-up mentions a "collapsed animation" requested at native death. | defeat. `death_fade_delay`/`_time` then fade the body. |
| `taunt` | used by nearly every NPC buff. `Present` intros play it. A modder states "Everyone has a taunt." | generic buff / skill / intro |

**Tier 2: provide these or remap them. They're needed only in some situations.**

| Name | When | Evidence |
|---|---|---|
| `surrender` | when morale can break (`MAX_MORALE` not `IMMUNE`). The tournament's rules may disable surrender, so check the user's `rules.lua`. | `anim_mapping` key on the grout eye |
| `riposte` | counter mechanics (e.g. `PERFECT_PARRY`, which Jakes Ghost uses and remaps) | `anim_mapping` key and the survey's "everyone has a counter" |
| `attack1` (`attack2`, `attack3`) | as the default fallback name for generic attacks. Template defaults are OPEN. | very common, and the survey's generic fallback |
| `run_forward` (and whatever the return trip uses) | travel to a melee target, if NPCs travel at all | only seen as a player card anim. The travel anim names are OPEN. |

**Tier 3: our own and optional.**

* Each attack's `anim` plus optional `<name>_pre` / `<name>_pst`, e.g. `slash_pre`,
  `slash`, `slash_pst`. A multi-hit signature move is one anim. Damage timing is OPEN
  (§4.4).
* Stance sets for `FIGHTER_REMAP_ANIMS`: a suffixed copy of every Tier-1 name
  (`idle_<stance>`, `hit_mid_<stance>`, …) plus transitions
  (`idle_<stance>_pre`/`_pst`).
* `emerge` (or any entrance) for a custom `OnJoinBattle`. Idle variants
  (`idle2`, …) via `anim_mapping`.
* Boss slide (separate zip, `battle_preview_anim`): `pre`, `idle`, and optionally
  `pre_fx`, `idle_fx`.

**Dialog bank (needed for any character that talks).**

| Name | Evidence | Label |
|---|---|---|
| `idle_neutral` | in hesh's shipped bank | CONFIRMED present. That the engine requests it is INFERRED. |
| `idle_angry` (and probably `idle_<mood>` for other moods) | hesh's bank | same. The mood list is OPEN. |
| `portrait_neutral`, `portrait_angry` | hesh's bank. Whether they're used depends on `portrait_anim`. | OPEN |
| `idle_side` | hesh's bank, 1 frame | purpose OPEN |
| Emotes (the roughly 80 names in §5.2) | `Encounter:Emote(agent, "angry")` | which anim each plays (e.g. `emote_<x>`, `<x>`, `idle_<x>`) is **OPEN**. Hesh ships with only two moods and its lines use almost no emotes, so missing emotes are probably tolerated or fall back. INFERRED. |

### 5.4 Naming rules for our tool

* **Lower-case `snake_case`**, `X_pre` / `X` / `X_pst` for three-part actions (Klei's
  convention, CONFIRMED in names). Don't use `_post`.
* **No facing suffixes.** Facing is `SetXFlip`, so author facing screen-right.
* Top-level anims use `root_symbol = "character"` (every sample top-level anim does).
* Anim names are stored as strings, not hashes, in `anim.bin` (FORMAT.md §5). Whether
  lookup is case-sensitive is OPEN, so stay lower-case.
* **Static check:** the compiler should scan our character Lua for every
  `anim`/`pre_anim`/`post_anim`/`PlayAnim("...")` and every `anim_mapping` value, and
  **fail the build if a name is missing from the bank(s)** listed in `combat_anims`.
  It should warn for Tier-1/2 names that are neither present nor remapped.

### 5.5 Machine-readable manifest (for the validator; update after tomorrow)

```yaml
# tiers per section 5.3; evidence for each name is in sections 5.2 and 5.3
combat_required:      [idle, hit_mid, hit_mid_pst_idle, hit_mid_pst_stunned,
                       defend_pre, defend, defend_pst, stunned_pre, stunned, stunned_pst,
                       step_forward, step_back, death, taunt]
combat_conditional:   [surrender, riposte, attack1, run_forward]
dialog_required:      [idle_neutral]
dialog_recommended:   [idle_angry, portrait_neutral, portrait_angry, idle_side]
boss_slide:           [pre, idle]
boss_slide_optional:  [pre_fx, idle_fx]
three_part_suffixes:  [_pre, _pst]
root_symbol:          character
facing:               right   # unflipped; RED team is x-flipped at runtime
```

---

## 6. Checklist for tomorrow (task d)

### 6.1 In the game's scripts (the `data_scripts` zip)

Grep for each item and paste the hits into this doc.

1. `function CreateCreatureBuild` and `function CreatePersonBuild`: every accepted
   field and its default. Does a creature build accept `anims`, `head`,
   `build`/`file`, `colours` or `glow`? What happens to `portrait_anim`?
2. `AddCharacterBuilds`, `GetBuild`, `SetBuildOverride`, `GetBaseBuild`,
   `base_builds`: is a build keyed by table key, zip path, or the internal
   `build_name`?
3. `paperdoll_util` → `SetCharacterData`: the exact load order of `dialog_build`,
   `dialog_anim`, `combat_anims`, `anims`, head, gloves, colours (`SetSymbolColour`?
   `AddOverrideBuild`? `OverrideSymbol`?), plus `scale`, `scale_adjust` and
   `battle_scale`.
4. `components/animfighter.lua`, the most important file:
   * every string literal passed to `PlayAnim`, `PushAnim`, `QueueAnim` or
     `GetPresentation`, and every `.. "_pre"` / `.. "_pst"` concatenation;
   * how `anim_mapping` and `FIGHTER_REMAP_ANIMS` are applied;
   * `GetPresentation`: what a "presentation" contains (hit frames? delays? fx?);
   * `DoAttack`: when damage, `hit_count` ticks and hit reactions fire relative to
     the attack anim;
   * movement: `StartMoving`, `UpdateMoving`, `approach_distance`, run, walk or step
     names, `force_run`;
   * death: `death`, `death_fade_delay`, `death_fade_time`, `no_despawn`;
   * `surrender`, `riposte`, `defend*`, `stunned*`, `hit_*`. Is there `hit_low` or
     `hit_high`?
   * `shadow_symbol`, `shadow_scale`, `SetXFlip`, `height`.
5. `AnimController:GetAnimInfo` and what `PlayAnim` does with a **missing** name
   (silent? hang in `WaitAnim`? assert?).
6. `content/characters/base_types.lua`: `NPC_MELEE`, `NPC_RANGED`, `NPC_BUFF`,
   `NPC_ATTACK` defaults (especially the default `anim`), and generic cards such as
   `ai_defend_med` and their anims.
7. A Klei creature def with a full custom bank (e.g. `DRUSK_1`, `BOG_BURR_BOSS`,
   `GROUT_EYE`, `AUTODOG`): its `build`, `combat_anims`, `anim_mapping`, and every
   anim its attacks name. This is the best template for our creature-style fighters.
8. Dialog: `Widget.AnimatedCharacter` (`Emote`, `Refresh`, auto-loop),
   `Encounter:Emote`, `idle_anims`, the mood list, and how an emote name turns into
   an anim name; `Widget.AgentPortrait` and `portrait_anim`.
9. `battle_preview_anim` consumers: which anim names they play, and how
   `battle_preview_glow` and `battle_preview_offset` apply.
10. `status_widget_*` consumers: units (world? build px / 100?) and anchor.
11. `CharacterDef` field list: `scale_adjust`, `compendium_offset`, `idle_anims`,
    `head`, `skin_colour`, `hair_colour`, `anims`.
12. Mod loader: `MountModData` vs `alias`, case sensitivity, and whether
    `"ALIAS:x.png"` can stand in for a `.tex` inside an anim zip.
13. If the scripts zip includes or names Klei's `anim/*.zip` list: the symbol list of
    `med_combat_*` (and the matching body/head builds), which person-style needs.

### 6.2 In the user's earlier native-animation mods (Hyacine, Narmaya, Vira, Evanescia, tournament)

1. Each `modinit.lua`: `alias`, load order, and where the builds are registered.
2. `CreateCreatureBuild` / `CreatePersonBuild` / `AddCharacterBuilds` calls and the
   **zip paths**. Then run our parser over every zip and list the anims, symbols,
   `build_name`, atlas size and frame counts.
3. `anim =`, `pre_anim =`, `post_anim =`, `PlayAnim(`, `anim_mapping`,
   `FIGHTER_REMAP_ANIMS`: the "presentation pose contract" from the Narmaya archive.
4. How damage cues are timed: `Present(`, `DelayForFighter`, coroutine delays, custom
   timeline tables.
5. FX: how separate effect zips are spawned and positioned (`fx =`, `hud_fx`,
   `apply_fx`, any `SpawnFX`/`CreateFX` helper), and the "animation import scale"
   value.
6. `fight_data` sizing numbers: `battle_scale`, `status_widget_*`, `shadow_*`.
7. Dialog and portrait approach: custom dialog anims, emote list, portrait PNG or
   anim.
8. Tournament side: `match_factory.lua` / `runtime.lua` (how Agents and Fighters are
   created; `Fighter.CreateFromAgent` args); `rules.lua` (does morale or surrender
   apply?); `lifecycle.lua` (cleanup of anim/fx state); and the "native death"
   adapter that requests the collapse anim.

### 6.3 In-game tests (the user runs them; we can't)

1. Load a mod with a placeholder creature bank holding only the Tier-1 names, spawn
   it in a forced fight, and play one turn on each team.
2. Remove one Tier-1 anim at a time to see what breaks (this answers "missing name"
   behaviour).
3. Check facing on both teams, the origin and feet placement, status widget
   placement, shadow, and the death fade.
4. Dialog: `TalkTo` the character, cycle a few emotes, and check the portrait.

### 6.4 Anim-request logger (UNTESTED; field names to be checked against `animfighter.lua`)

```lua
-- debug-only patch, same wrapping pattern as CharacterRandomizer's DoAttack patch
require "components/animfighter"
local old_play = AnimFighter.PlayAnim
function AnimFighter:PlayAnim( anim, ... )
    local ok, info = pcall( function()
        return self.entity.cmp.AnimController:GetAnimInfo( anim ) ~= nil end )
    print( string.format( "[MYMOD_ANIMLOG] %s anim=%s %s", tostring(self), tostring(anim),
        ok and (info and "ok" or "MISSING") or "?" ) )
    return old_play( self, anim, ... )
end
```

One fight with this patch would list every anim name the engine asks our fighter
for. That turns §5.3 from inference into fact.

---

## 7. Recommendation: creature style or person style? (task e)

**Support both in the tool. Build our anime NPCs creature-style first, with their own
complete combat and dialog banks.**

Why creature style first:

* **We can do it today.** FORMAT.md and TEX.md cover everything needed to write a
  self-contained zip, and our renderer can preview it. Person style needs Klei's
  rig, meaning its symbol names, per-symbol frame layout (hand shapes, head turns)
  and pivots, and we can't see any of that yet.
* **Anime proportions and signature moves.** Big heads and eyes, long hair, flowing
  skirts, a different head-to-body ratio and stance-specific motion don't fit a rig
  animated by Klei's `med_combat_*` banks. The user's earlier characters (multi-slash
  sequences, guard → reception → counter → return, transformations) needed custom
  motion anyway.
* **It's a proven loading path.** A shipped mod loads a custom `CreateCreatureBuild`
  zip for dialog and negotiation, and a re-encoded slide bank for a boss preview.
* **Full control of naming, timing and effects.** Our compiler can then statically
  guarantee that every anim name our Lua requests exists (§5.4).

Costs and risks of creature style, and how we handle them:

| Cost or risk | Mitigation |
|---|---|
| We have to author every engine-requested anim (§5.3 Tier 1: about 14 anims) plus attacks | The tool generates them from a pose library: idle loop, hit and recover, guard trio, stun trio, steps, death, taunt. Attacks are authored per character. |
| No cloned mod proves a custom **combat** bank (Hesh is dialog-only) | Phase 0: the user runs the placeholder Tier-1 bank and the §6.4 logger in game before we do final art. This mirrors the user's own "prove the NPC before the final art". |
| About 80 dialog emotes we won't all draw | Author idles for a few moods plus 5–10 key emotes. Remap the rest with an `Encounter:Emote` wrapper (DemocraticRace already wraps it), which turns unknown emote names into ones we have. |
| Portrait | Either author `portrait_<mood>` anims in our bank and point `portrait_anim` at it (OPEN), or use DemocraticRace's PNG-portrait patch pattern, which is proven. |
| No free recolours | Bake palette variants as separate builds, or use the build `colour`/`glow` channel approach once it's understood. |
| Tuning `battle_scale`, status widgets and shadow | Stored per character next to the art: `"fight"` in character.json (`battle_scale`, `status_widget_dx/dy`, `status_widget_head_dx/dy`, `shadow_scale`, `shadow_symbol`, …), copied into the anim_meta sidecar as `fight_data`. **Not done:** a renderer overlay of widget and shadow positions, because their units (world units? fractions of the bbox?) are unknown until the game's `fight_data` code is read (§6.1). |

Where person style still makes sense later: cheap background or extra NPCs, and
"human-looking" contestants that should use every vanilla emote and animation
for free. The tool can support it with no new format work. Person style is just a
build-only zip whose symbol names match the Klei rig. It also allows a **hybrid**:
a person build on the vanilla bank, plus our own extra zip in `combat_anims` with a
few signature anims that drive the same rig symbols. Revisit once item 13 in §6.1,
or the user's files, shows us the rig.

---

## 8. Credits

Format knowledge comes from RageLeague's *GriftlandsAnimConversion* (MIT; it credits
a Klei developer's description of the format) and Instant-Noodles' *gltools* (MIT).
Lua patterns were read from RageLeague's DemocraticRace, GriftlandsExpanded,
EscapeTheBog, CharacterRandomizer, ChallengeFight, ExtraCardMod and ReplaceHesh;
Truinto's Griftlands mod; and reulan's gl_esper. All were read, not executed, and no
code or assets were copied into this repository. Snippets quoted above are short
excerpts for citation. Griftlands is © Klei Entertainment.
