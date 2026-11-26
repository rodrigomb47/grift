"""characters/saela (the first real anime-style NPC) and its FX bank characters/saela_fx: rig sanity,
engine anim names, ground contact, planted feet, idle amplitude, sword handoff, FX spawns and smear
alignment."""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from griftanim.atlas import rasterize_character
from griftanim.bake import Rig, apply, bake_anims
from griftanim.character import load_character
from griftanim.compile import PROFILE_NAMES, profile_issues
from griftanim.preview import pose_report
from griftanim.qa import motion_metrics, run_qa

ROOT = Path(__file__).resolve().parents[3] / "characters"
SAELA = ROOT / "saela"
SAELA_FX = ROOT / "saela_fx"
needs_saela = pytest.mark.skipif(not (SAELA / "character.json").exists(), reason="characters/saela not present")


@pytest.fixture(scope="module")
def saela():
    c = load_character(SAELA)
    return c, rasterize_character(c), Rig(c)


@needs_saela
def test_saela_exports_every_tier1_combat_name(saela):
    c, _, _ = saela
    assert "combat" in c.profiles
    names = set(c.export_names())
    assert set(PROFILE_NAMES["combat"]["required"]) <= names
    assert {"attack1", "attack_pre", "attack", "attack_pst", "riposte", "surrender", "breakwater"} <= names
    assert not [i for i in profile_issues(c, sorted(names)) if i.level == "warning"]
    assert c.anims["idle"].loop and c.anims["idle"].frames == 48
    # the shared humanoid library is in use
    assert any("_lib/humanoid" in str(p) for p in c.files)


@needs_saela
def test_saela_segments_are_contiguous_and_rebased(saela):
    c, _, rig = saela
    anims = {a.name: a for a in bake_anims(c, rig).anims}
    hit = c.anims["hit"]
    assert [(g.name, g.start, g.end) for g in hit.segments] == [("hit_mid", 0, 8), ("hit_mid_pst_idle", 8, 24)]
    assert len(anims["hit_mid"].frames) + len(anims["hit_mid_pst_idle"].frames) == hit.frames
    assert len(anims["attack1"].frames) == c.anims["attack"].frames
    loop = next(g for g in c.anims["defend_action"].segments if g.name == "defend")
    assert loop.loop


@needs_saela
def test_saela_ground_contact_every_frame(saela):
    """Body ink never more than 5 units below y = 0 and never floating more than 3 above."""
    c, rasters, rig = saela
    for a in c.anims.values():
        for k in range(a.frames):
            rep = pose_report(c, rasters, rig, anim=a.name, t=k)
            body = [e for e in rep["slots"] if not e.get("blank")]
            low = max(e["bottom"] for e in body)
            assert -3.0 <= low <= 5.0, (a.name, k, low)


@needs_saela
def test_saela_planted_feet_do_not_skate(saela):
    """A foot whose ink is within 3 units of the ground on two consecutive frames moves <= 1 unit per
    frame sideways, except inside the anim's declared "allow_slide" ranges (art review: the attack's
    near foot used to slide 86 units)."""
    c, rasters, rig = saela
    m = motion_metrics(c, rasters, rig)
    for an, feet in m["skate"].items():
        for foot, v in feet.items():
            assert v["total"] <= 3.0, (an, foot, v)


@needs_saela
def test_saela_idle_moves_enough(saela):
    c, rasters, rig = saela
    m = motion_metrics(c, rasters, rig)
    H = m["figure_height"]
    idle = m["idle"]["idle"]
    assert max(idle["head"]) >= 0.015 * H
    assert idle["max_travel"] >= 0.03 * H


@needs_saela
def test_saela_style_qa_clean(saela):
    c, rasters, rig = saela
    issues, metrics = run_qa(c, rasters, rig)
    assert not issues, [str(i) for i in issues]
    assert metrics["style"]["shadow_coverage"] >= 0.3


@needs_saela
def test_saela_defeat_handoff_and_end_pose(saela):
    c, rasters, rig = saela
    held = next(e for e in pose_report(c, rasters, rig, anim="defeat", t=31.999)["slots"] if e["slot"] == "sword")
    free = next(e for e in pose_report(c, rasters, rig, anim="defeat", t=32)["slots"] if e["slot"] == "sword_free")
    assert [free[k] for k in ("x0", "x1", "top", "bottom")] == pytest.approx(
        [held[k] for k in ("x0", "x1", "top", "bottom")], abs=1.5)
    end = {e["slot"]: e for e in pose_report(c, rasters, rig, anim="defeat", t=63)["slots"]}
    assert "sword" not in end
    for s in ("torso", "hips", "sword_free", "hair_tail_2", "hair_back"):
        assert -8.0 <= end[s]["bottom"] <= 4.0, (s, end[s]["bottom"])
    assert -12.0 <= end["head"]["bottom"] <= 4.0          # the skull rests on its own hair


@needs_saela
def test_saela_body_has_no_fx_and_spawns_them(saela):
    c, _, _ = saela
    assert not [s for s in c.slot_names if s.startswith("fx")]
    assert ("slash" in {an for _, _, an, _ in c.anims["attack"].spawns})
    spawn = {an: (f, pl) for f, b, an, pl in c.anims["breakwater"].spawns}
    assert spawn["rise"][0] == 24 and spawn["tide_back"][1] == "back" and spawn["wave_travel"][1] == "target"
    fx = load_character(SAELA_FX)
    for _, b, an, _ in [s for a in c.anims.values() for s in a.spawns]:
        assert b == "saela_fx" and an in fx.anims, an


@needs_saela
def test_saela_slash_smear_ends_on_the_blade_tip(saela):
    """The smear art is traced from the blade path: on the contact frame its leading end (the point
    farthest along the swing) is within a few units of the blade tip (it used to run ~100 units ahead)."""
    c, rasters, rig = saela
    fx = load_character(SAELA_FX)
    fx_r = rasterize_character(fx)
    from griftanim.qa import ink_hull
    spawn = next(f for f, _, an, _ in c.anims["attack"].spawns if an == "slash")
    hit = next(f for f, n in c.anims["attack"].events if n == "hit")
    j = hit - spawn                                           # fx frame shown on the contact frame
    tip = apply(rig.evaluate(c.anims["attack"], float(hit)).bones["weapon"], 162.0, -21.0)
    pts = ink_hull(fx_r[("fx_slash", j)], fx)
    d = min(math.hypot(x - tip[0], y - tip[1]) for x, y in pts)
    assert d < 6.0, d
