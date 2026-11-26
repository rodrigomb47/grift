"""Regression tests for the review round (r5): switchable element order, stale bbox/tz after editing an
unpacked bank, validator gaps, UTF-8 hashing, anim segments, track groups, sound cues, FX spawns,
fight/sounds/qa blocks, the portrait command and optional mip chains."""
from __future__ import annotations

import json

import numpy as np
import pytest

from charfixture import RIGTEST, write_character
from synthbank import el, simple_bank
from griftanim.animzip import AnimBank, pack_dir, reorder_elements, unpack_bank
from griftanim.bake import Rig, anim_metadata, bake_anims
from griftanim.binformat import Anim, AnimFile, AnimFrame
from griftanim.character import CharacterError, load_character
from griftanim.cli import main, order_evidence
from griftanim.compile import CompileOptions, compile_character, lua_table
from griftanim.hashing import klei_hash
from griftanim.render import RenderOptions, Renderer
from griftanim.tex import KTex
from griftanim.validate import validate_bank


def _levels(issues, text):
    return [i.level for i in issues if text in i.message]


# ---------------------------------------------------------------- element order
def test_back_first_bake_renders_identically_under_its_own_convention(tmp_path):
    a = compile_character(RIGTEST, tmp_path / "f.zip", CompileOptions(previews=False, verify=False))
    b = compile_character(RIGTEST, tmp_path / "b.zip", CompileOptions(previews=False, verify=False,
                                                                      element_order="back_first"))
    fa, fb = a.bank.anims.anim("idle").frames[0], b.bank.anims.anim("idle").frames[0]
    assert [e.layer for e in fa.elements] == [e.layer for e in reversed(fb.elements)]
    opts = RenderOptions(scale=0.5, label=False)
    ra = Renderer(AnimBank.load(tmp_path / "f.zip"), element_order="front_first").render(["idle"], opts, [0])
    rb = Renderer(AnimBank.load(tmp_path / "b.zip"), element_order="back_first").render(["idle"], opts, [0])
    assert np.array_equal(np.asarray(ra.frames[0]), np.asarray(rb.frames[0]))
    wrong = Renderer(AnimBank.load(tmp_path / "b.zip"), element_order="front_first").render(["idle"], opts, [0])
    assert not np.array_equal(np.asarray(ra.frames[0]), np.asarray(wrong.frames[0]))
    # tz is always the element index, in both orders
    raw = AnimFile.from_bytes(AnimBank.load(tmp_path / "b.zip").raw["anim.bin"])
    assert all(e.tz == i for an in raw.anims for f in an.frames for i, e in enumerate(f.elements))


def test_reorder_and_order_probe(tmp_path):
    res = compile_character(RIGTEST, tmp_path / "r.zip", CompileOptions(previews=False, verify=False))
    bank = AnimBank.load(res.zip_path)
    ev = order_evidence(bank, r"eye|mouth", r"^head$")
    assert ev["frames"] > 0 and ev["back_first"] == 0
    reorder_elements(bank)
    bank.save_zip(tmp_path / "rev.zip")
    ev2 = order_evidence(AnimBank.load(tmp_path / "rev.zip"), r"eye|mouth", r"^head$")
    assert ev2["front_first"] == 0 and ev2["back_first"] == ev["front_first"]
    assert main(["reorder", str(res.zip_path), str(tmp_path / "rev2.zip")]) == 0


# ---------------------------------------------------------------- unpack -> edit -> pack
def test_pack_recomputes_bbox_and_tz_of_edited_frames_only(tmp_path):
    bank = simple_bank()
    z = bank.save_zip(tmp_path / "s.zip")
    unpack_bank(AnimBank.load(z), tmp_path / "u")
    untouched = pack_dir(tmp_path / "u")
    assert not untouched.notes
    assert untouched.to_zip_bytes() == AnimBank.load(z).to_zip_bytes()
    d = json.loads((tmp_path / "u" / "anim.json").read_text())
    fr = d["anims"][0]["frames"][0]
    assert all("tz" not in e for e in fr["elements"])          # tz == index is not spelled out
    fr["elements"][0], fr["elements"][1] = fr["elements"][1], fr["elements"][0]
    for e in fr["elements"]:
        e["matrix"][4] += 1000.0
    old_bbox = list(fr["bbox"])
    (tmp_path / "u" / "anim.json").write_text(json.dumps(d))
    packed = pack_dir(tmp_path / "u")
    assert packed.notes and "edited since unpack" in packed.notes[0]
    f0 = packed.anims.anims[0].frames[0]
    assert f0.bbox[0] == pytest.approx(old_bbox[0] + 1000.0)
    raw = AnimFile.from_bytes(packed.files()["anim.bin"])
    assert [e.tz for e in raw.anims[0].frames[0].elements] == [0.0, 1.0]
    assert not _levels(validate_bank(packed), "stored bbox")
    # keep mode: the old behaviour, and the validator now flags the stale box
    kept = pack_dir(tmp_path / "u", bbox_mode="keep")
    assert _levels(validate_bank(kept), "stored bbox") == ["warning"]


# ---------------------------------------------------------------- validator gaps
def test_validator_rejects_zero_frames_name_clashes_and_non_ascii():
    bank = simple_bank()
    bank.anims.anims.append(Anim("empty", []))
    assert _levels(validate_bank(bank), "no frames") == ["error"]
    bank = simple_bank()
    bank.anims.anims.append(Anim("head", [AnimFrame([el("body")])]))
    assert "error" in _levels(validate_bank(bank), "equals build symbol")
    bank = simple_bank()
    bank.anims.anims.append(Anim("héad", [AnimFrame([el("body")])]))
    assert "error" in _levels(validate_bank(bank), "not ASCII")
    bank = simple_bank()
    bank.build.name = "büild"
    assert "error" in _levels(validate_bank(bank), "not ASCII")
    bank = simple_bank()
    bank.anims.anims[0].frames[0].elements[0].tz = 5.0
    assert "warning" in _levels(validate_bank(bank), "tz 5.0")


def test_hash_is_bytewise_with_ascii_lowercase():
    assert klei_hash("Layer 37") == klei_hash("layer 37")
    h = 0
    for b in "héad".encode("utf-8"):
        h = (b + (h << 6) + (h << 16) - h) & 0xFFFFFFFF
    assert klei_hash("héad") == h                       # sdbm over the UTF-8 bytes
    assert klei_hash("É") != klei_hash("é")         # no Unicode case folding


# ---------------------------------------------------------------- segments, groups, sounds, spawns
SEG_ANIMS = {
    "act": {"frames": 20, "poses": [[0, "rest"], [10, "up"], [19, "rest"]],
            "tracks": {"*": {"add": [[0, [0.5, 0, 0, 0]], [3, [0, 0, 0, 0]]]}},
            "track_groups": {"flash": ["*.add"]},
            "events": {"hit": 12, "sfx_whoosh": 9, "fx": 4},
            "spawn": [[4, "testfx", "spark"], [11, "testfx", "ring", "back"]],
            "segments": {"act_pre": [0, 8], "act": {"range": [8, 14], "aliases": ["act1"]},
                         "act_pst": [14, 20], "act_all": [0, 20]}},
    "idle": {"frames": 8, "loop": True, "tracks": {"body": {"y": [[0, 0], [4, -4]]}}},
}


def test_segments_export_rebased_events_sounds_and_spawns(tmp_path):
    c = load_character(write_character(tmp_path / "c", anims=SEG_ANIMS))
    assert c.export_names() == ["act_pre", "act_all", "act", "act1", "act_pst", "idle"]   # by start frame
    assert not [w for w in c.warnings if "overlap" in w]
    af = bake_anims(c)
    assert [a.name for a in af.anims] == c.export_names()
    assert [len(af.anim(n).frames) for n in ("act_pre", "act", "act_pst", "act_all")] == [8, 6, 6, 20]
    meta = anim_metadata(c)
    act = meta["anims"]["act"]
    assert act["events"] == {"hit": [4]} and act["sounds"] == {"sfx_whoosh": [1]}
    assert act["spawn"] == [{"frame": 3, "bank": "testfx", "anim": "ring", "place": "back"}]
    assert meta["anims"]["act1"]["alias_of"] == "act" and meta["anims"]["act_pre"]["spawn"][0]["frame"] == 4
    assert '["act_pst"]' in lua_table(meta)


def test_segment_errors(tmp_path):
    bad = json.loads(json.dumps(SEG_ANIMS))
    bad["act"]["segments"]["act_pst"] = [14, 30]
    with pytest.raises(CharacterError, match="segment range"):
        load_character(write_character(tmp_path / "a", anims=bad))
    bad = json.loads(json.dumps(SEG_ANIMS))
    bad["act"]["aliases"] = ["x"]
    with pytest.raises(CharacterError, match="aliases on the segments"):
        load_character(write_character(tmp_path / "b", anims=bad))
    bad = json.loads(json.dumps(SEG_ANIMS))
    bad["arm"] = bad.pop("idle")                                # anim named like a part
    with pytest.raises(CharacterError, match="equals a part"):
        load_character(write_character(tmp_path / "c", anims=bad))


def test_disabled_track_group_drops_the_flash(tmp_path):
    on = load_character(write_character(tmp_path / "on", anims=SEG_ANIMS))
    off = load_character(write_character(tmp_path / "off", anims=SEG_ANIMS,
                                         extra={"export": {"disable_track_groups": ["flash"]}}))
    add_on = bake_anims(on).anim("act_all").frames[0].elements[0].add
    add_off = bake_anims(off).anim("act_all").frames[0].elements[0].add
    assert add_on[0] == pytest.approx(0.5) and add_off[0] == 0.0


def test_fight_sounds_qa_blocks_reach_the_sidecar(tmp_path):
    extra = {"fight": {"battle_scale": 1.2, "shadow_symbol": "body"}, "sounds": {"sfx_whoosh": None},
             "qa": {"head_height": 30}, "profile": ["combat", "dialog"]}
    c = load_character(write_character(tmp_path / "c", anims=SEG_ANIMS, extra=extra))
    meta = anim_metadata(c)
    assert meta["fight_data"] == {"battle_scale": 1.2, "shadow_symbol": "body"}
    assert meta["sound_events"] == {"sfx_whoosh": None} and "= nil" in lua_table(meta)
    assert c.profiles == ["combat", "dialog"]
    with pytest.raises(CharacterError, match="sfx_"):
        load_character(write_character(tmp_path / "d", anims=SEG_ANIMS, extra={"sounds": {"whoosh": None}}))


def test_compile_with_segments_verifies_and_previews(tmp_path):
    root = write_character(tmp_path / "c", anims=SEG_ANIMS)
    res = compile_character(root, tmp_path / "c.zip", CompileOptions(preview_dir=str(tmp_path / "pv")))
    assert res.ok, res.verify
    assert (tmp_path / "pv" / "act_whole_sheet.png").exists() and (tmp_path / "pv" / "act_pst.gif").exists()
    assert res.previews["fx"]["act"]["skipped"].startswith("fx bank zip(s) not built")


# ---------------------------------------------------------------- portrait, mips
def test_portrait_png(tmp_path):
    root = write_character(tmp_path / "c", extra={"qa": {"head_slot": "gem"}})
    assert main(["portrait", str(root), "--size", "128", "--crop", "head", "-o", str(tmp_path / "p.png")]) == 0
    from PIL import Image
    im = Image.open(tmp_path / "p.png")
    assert im.size == (128, 128) and im.mode == "RGBA"
    a = np.asarray(im)[..., 3]
    assert (a > 0).mean() > 0.1 and a[0, 0] == 0


def test_optional_mip_chain_round_trips():
    rgba = (np.random.default_rng(3).random((32, 64, 4)) * 255).astype(np.uint8)
    t = KTex.from_image(rgba, encoder="numpy", mips=0)
    assert t.dds.mipmap_count == 4 and len(t.payload) == 2048 + 512 + 128 + 32
    back = KTex.from_bytes(t.to_bytes())
    assert back.to_bytes() == t.to_bytes() and back.decode().shape == (32, 64, 4)
    assert KTex.from_image(rgba, encoder="numpy").dds.mipmap_count == 1      # default unchanged


def test_unpack_pack_bog_stays_byte_identical_despite_klei_stale_frames(tmp_path):
    """Klei's own bog idle_fx frames 75-76 carry a lagging bbox; they are unedited, so pack keeps them."""
    from conftest import BOG, sample
    src = sample(BOG)
    unpack_bank(AnimBank.load(src), tmp_path / "u")
    packed = pack_dir(tmp_path / "u")
    assert not packed.notes
    orig = AnimBank.load(src).raw
    new = packed.files(fill_bboxes=False)
    assert all(new[k] == v for k, v in orig.items())
