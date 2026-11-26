"""Authoring layer: easing, source format, rig evaluation (FK/IK), atlas, compile + verify."""
import json
import math
import re
import zipfile

import numpy as np
import pytest
from PIL import Image

from griftanim.atlas import build_atlas, make_build, pack_rects, rasterize_character
from griftanim.bake import Rig, apply, bake_anims, sample_track
from griftanim.character import CharacterError, Key, Track, load_character, parse_jsonc
from griftanim.compile import CompileOptions, build_bank, compile_character, lua_table
from griftanim.easing import EASING_NAMES, EasingError, parse_easing, LINEAR, STEP
from griftanim.animzip import AnimBank

from charfixture import RIGTEST, write_character

needs_rigtest = pytest.mark.skipif(not (RIGTEST / "character.json").exists(),
                                   reason="characters/_rigtest not found next to tools/")


# ---------------------------------------------------------------- easing
@pytest.mark.parametrize("name", [n for n in EASING_NAMES if n not in ("steps", "bezier", "step", "hold", "constant")])
def test_easing_endpoints(name):
    e = parse_easing(name)
    assert e(0.0) == 0.0 and e(1.0) == 1.0
    assert all(math.isfinite(e(u / 20)) for u in range(21))


def test_easing_shapes():
    assert parse_easing("back_out")(0.6) > 1.0                       # overshoot
    assert parse_easing("back_in")(0.2) < 0.0                        # anticipation
    assert parse_easing("step")(0.99) == 0.0 and parse_easing("hold").is_step
    assert parse_easing(["steps", 4])(0.3) == 0.25
    b = parse_easing(["bezier", 0.25, 0.1, 0.25, 1.0])
    vals = [b(u / 50) for u in range(51)]
    assert all(x <= y + 1e-9 for x, y in zip(vals, vals[1:]))
    assert parse_easing("inout")(0.5) == pytest.approx(0.5)
    assert parse_easing(["back_out", 3.0])(0.5) > parse_easing("back_out")(0.5)
    with pytest.raises(EasingError, match="did you mean back_out"):
        parse_easing("bak_out")
    with pytest.raises(EasingError):
        parse_easing(["bezier", 2, 0, 0, 1])


# ---------------------------------------------------------------- JSONC
def test_jsonc():
    assert parse_jsonc('// c\n{"a": [1, 2,], /* x */ "b": "//not a comment",}') == \
        {"a": [1, 2], "b": "//not a comment"}
    with pytest.raises(CharacterError, match="duplicate key"):
        parse_jsonc('{"a": 1, "a": 2}')
    with pytest.raises(CharacterError, match="line 3"):
        parse_jsonc('{\n"a": 1,\n"b": }')


# ---------------------------------------------------------------- source validation
def _char(tmp_path, **kw):
    return load_character(write_character(tmp_path / "c", **kw))


def test_load_fixture(tmp_path):
    c = _char(tmp_path)
    assert c.id == "testchar" and [b.name for b in c.bones] == ["root", "body", "arm"]
    assert c.parts["arm"].frame_index("red") == 1
    assert c.anims["swing"].events == [(6, "hit")]
    assert c.anims["idle"].loop and c.anims["swing"].frames == 10


@pytest.mark.parametrize("patch, msg", [
    ({"bones": [{"name": "root"}, {"name": "body", "parent": "rot"}, {"name": "arm", "parent": "body"}]},
     "unknown parent 'rot' (did you mean root?)"),
    ({"bones": [{"name": "a", "parent": "b"}, {"name": "b", "parent": "a"}]}, "cycle"),
    ({"bones": [{"name": "root", "rotation": 5}]}, "unknown key 'rotation'"),
    ({"slots": [{"name": "nope"}]}, "unknown bone 'nope'"),
    ({"slots": [{"name": "body", "frame": "closed"}]}, "has no frame 'closed'"),
    ({"parts": {"body": {"src": "parts/missing.svg"}}}, "file not found"),
    ({"id": "Bad Name"}, "character id"),
])
def test_source_errors(tmp_path, patch, msg):
    with pytest.raises(CharacterError, match=re.escape(msg)):
        _char(tmp_path, extra=patch)


@pytest.mark.parametrize("anims, msg", [
    ({"a": {"frames": 5, "tracks": {"root": {"frame": [[0, 0]]}}}}, "is a bone; channel 'frame' is a slot channel"),
    ({"a": {"frames": 5, "tracks": {"gem": {"rot": [[0, 0]]}}}}, "is a slot; channel 'rot' is a bone channel"),
    ({"a": {"frames": 5, "tracks": {"arm": {"rotate": [[0, 0]]}}}}, "unknown channel 'rotate'"),
    ({"a": {"loop": True, "tracks": {"arm": {"rot": [[0, 0], [4, 5]]}}}}, "explicit 'frames'"),
    ({"a": {"frames": 5, "tracks": {"arm": {"rot": [[3, 0], [2, 5]]}}}}, "key times must increase"),
    ({"a": {"frames": 5, "poses": [[0, "upp"]]}}, "unknown pose 'upp' (did you mean up?)"),
    ({"a": {"frames": 5, "tracks": {"arm": {"rot": [[0, 0, "springy"]]}}}}, "unknown easing"),
    ({"a": {"frames": 5, "events": {"hit": 9}}}, "must be <= 4"),
    ({"a": {"frames": 5}, "b": {"frames": 5, "aliases": ["a"]}}, "used twice"),
])
def test_anim_errors(tmp_path, anims, msg):
    with pytest.raises(CharacterError, match=re.escape(msg)):
        _char(tmp_path, anims=anims)


def test_anim_files_and_loop_seam_warning(tmp_path):
    root = write_character(tmp_path / "c")
    (root / "anims").mkdir()
    (root / "anims" / "wave.json").write_text(
        '{"frames": 4, "loop": true, "tracks": {"arm": {"rot": [[0, 0], [2, 30], [4, 10]]}},}')
    (root / "anims" / "lib.json").write_text('{"poses": {"down": {"arm": {"rot": 10}}}}')
    c = load_character(root)
    assert "wave" in c.anims and "down" in c.poses
    assert any("loop seam" in w for w in c.warnings)


# ---------------------------------------------------------------- sampling
def test_sample_track_modes():
    tr = Track([Key(0, 0.0, LINEAR), Key(10, 10.0, LINEAR)], "num")
    assert sample_track(tr, 5, 20, False) == pytest.approx(5)
    assert sample_track(tr, 15, 20, False) == 10.0                  # hold after the last key
    # loop: from 10 (value 10) back to 0+20 (value 0)
    assert sample_track(tr, 15, 20, True) == pytest.approx(5)
    st = Track([Key(0, 0.0, STEP), Key(10, 10.0, LINEAR)], "num")
    assert sample_track(st, 9.9, 20, False) == 0.0
    v = Track([Key(0, (0.0, 0.0), LINEAR), Key(4, (4.0, -8.0), LINEAR)], "vec2")
    assert sample_track(v, 1, 4, False) == pytest.approx((1.0, -2.0))


# ---------------------------------------------------------------- rig
def test_fk_conventions(tmp_path):
    c = _char(tmp_path)
    rig = Rig(c)
    rest = rig.evaluate(None)
    assert rest.bones["arm"][4:] == pytest.approx((20, -80))
    # pose 'up' = arm rot -90 (counter-clockwise on screen): the hanging arm (+y) now points +x
    up = rig.evaluate("swing", 6)
    a, b, cc, d, tx, ty = up.bones["arm"]
    assert apply(up.bones["arm"], 0, 10) == pytest.approx((30, -80), abs=1e-9)
    assert (a, b) == pytest.approx((0, -1), abs=1e-12)              # local +x maps to screen up
    # element order: front first; list order = back to front -> gem (last) is element 0
    assert [s.name for s in rest.slots] == ["gem", "arm", "body"]
    # symbol swap and global colour
    assert [s.frame for s in up.slots if s.name == "arm"] == [1]
    p9 = rig.evaluate("swing", 9)
    assert all(s.add == pytest.approx((0.5, 0, 0, 0)) for s in p9.slots)


def test_pose_and_track_layering(tmp_path):
    anims = {"a": {"frames": 3, "poses": [[0, "up"]], "tracks": {"arm": {"rot": [[0, 10]]}, "body": {"x": [[0, 5]]}}}}
    rig = Rig(_char(tmp_path, anims=anims))
    p = rig.evaluate("a", 0)
    ang = math.degrees(math.atan2(p.bones["arm"][1], p.bones["arm"][0]))
    assert ang == pytest.approx(-80)                                 # pose -90 + track +10
    assert p.bones["body"][4] == pytest.approx(5)


def test_z_visibility_alpha(tmp_path):
    anims = {"a": {"frames": 4, "tracks": {"gem": {"z": [[0, 0], [2, -5]], "visible": [[0, True], [3, False]]},
                                           "arm": {"alpha": [[0, 1], [2, 0]]}}}}
    rig = Rig(_char(tmp_path, anims=anims))
    assert [s.name for s in rig.evaluate("a", 0).slots] == ["gem", "arm", "body"]
    assert [s.name for s in rig.evaluate("a", 1).slots] == ["gem", "arm", "body"]
    assert rig.evaluate("a", 1).slots[1].mult[3] == pytest.approx(0.5)
    assert [s.name for s in rig.evaluate("a", 2).slots] == ["body", "gem"]   # arm alpha 0 dropped
    assert [s.name for s in rig.evaluate("a", 3).slots] == ["body"]


@needs_rigtest
def test_ik_reaches_target_and_keeps_foot_level():
    c = load_character(RIGTEST)
    rig = Rig(c)
    for anim, t in (("idle", 10), ("attack", 17), ("defeat", 30), (None, 0)):
        p = rig.evaluate(anim, t)
        for side in "rl":
            foot, target = p.bones[f"foot_{side}"], p.bones[f"ik_foot_{side}"]
            assert foot[4:] == pytest.approx(target[4:], abs=1e-6)
            assert math.atan2(foot[1], foot[0]) == pytest.approx(math.atan2(target[1], target[0]), abs=1e-9)
            # knees bend forward (+x) while standing
            if anim in ("idle", None):
                knee = p.bones[f"shin_{side}"][4]
                hip = p.bones[f"thigh_{side}"][4]
                assert knee >= min(hip, foot[4]) - 1e-6


# ---------------------------------------------------------------- atlas
def test_pack_rects_valid():
    rng = np.random.default_rng(1)
    sizes = [tuple(int(v) for v in rng.integers(8, 140, 2)) for _ in range(60)]
    pages, pl = pack_rects(sizes, 1024)
    assert len(pages) == 1 and all(w & (w - 1) == 0 and h & (h - 1) == 0 for w, h in pages)
    W, H = pages[0]
    occ = np.zeros((H, W), np.int32)
    for p, (w, h) in zip(pl, sizes):
        assert (p.w, p.h) == (w, h) and p.x + w <= W and p.y + h <= H
        occ[p.y:p.y + h, p.x:p.x + w] += 1
    assert occ.max() == 1
    used = sum(w * h for w, h in sizes)
    assert used / (W * H) > 0.45
    pages2, pl2 = pack_rects(sizes, 256)                              # forced spill to several pages
    assert len(pages2) > 1 and all(max(p) <= 256 for p in pages2)
    assert {p.page for p in pl2} == set(range(len(pages2)))


def test_raster_trim_pad_pivot(tmp_path):
    c = _char(tmp_path)
    r = rasterize_character(c)
    body = r[("body", 0)]
    w, h = body.size
    # 50x90 rect + 3 px stroke spans x 3.5..56.5 -> 54 partly covered pixel columns, +4 px pad each side
    assert (w, h) == (54 + 8, 94 + 8)
    a = body.rgba[..., 3]
    assert a[:4].max() == 0 and a[-4:].max() == 0 and a[:, :4].max() == 0 and a[:, -4:].max() == 0
    assert a[4:-4, 4:-4].max() == 255
    # SVG point (30, 95) -> trimmed at x0 = 3.5 -> 3 px, so pivot x = 30 - 3 + 4
    assert body.pivot == pytest.approx((31.0, 96.0))
    gem = r[("gem", 0)]                                   # sheet#b: circle r=20 only, pivot "center"
    assert gem.size == (40 + 8, 40 + 8) and gem.pivot == pytest.approx((24, 24))
    assert gem.rgba[..., 1].max() > 100 and gem.rgba[..., 0].max() < 50    # the red/yellow #a group is gone
    atlas = build_atlas(r)
    build = make_build(c, atlas)
    bf = build.symbol("body").frames[0]
    assert (bf.w, bf.h) == (62, 102) and (bf.x, bf.y) == pytest.approx((62 / 2 - 31, 102 / 2 - 96))
    AH, AW = atlas.pages[0].shape[:2]
    pl = atlas.placements[("body", 0)]
    assert (bf.u0, bf.v0, bf.u1, bf.v1) == pytest.approx((pl.x / AW, pl.y / AH, (pl.x + 62) / AW, (pl.y + 102) / AH))


def test_texture_scale_and_dedupe(tmp_path):
    root = write_character(tmp_path / "c", extra={"texture_scale": 0.5})
    (root / "parts" / "arm_red.svg").write_text((root / "parts" / "arm.svg").read_text())   # identical frames
    c = load_character(root)
    r = rasterize_character(c)
    atlas = build_atlas(r)
    assert atlas.placements[("arm", 0)] == atlas.placements[("arm", 1)]
    build = make_build(c, atlas)
    bf = build.symbol("arm").frames[0]
    assert bf.w == pytest.approx(r[("arm", 0)].size[0] / 0.5)        # display size stays in build units


# ---------------------------------------------------------------- compile + verify
@pytest.mark.parametrize("fmt", ["bgra", "dxt5"])
def test_compile_verify_synthetic(tmp_path, fmt):
    root = write_character(tmp_path / "c")
    res = compile_character(root, tmp_path / "out" / "t.zip",
                            CompileOptions(fmt=fmt, previews=False, verify_frames=None, encoder="numpy"))
    v = res.verify
    assert res.ok and v["ok"], v
    assert all(v["checks"].values())
    if fmt == "bgra":
        assert all(x["max_abs"] <= 2 for x in v["pixel_diff"].values())
    with zipfile.ZipFile(res.zip_path) as z:
        assert sorted(z.namelist()) == ["anim.bin", "atlas0.tex", "build.bin"]
    bank = AnimBank.load(res.zip_path)
    assert bank.anims.names == ["idle", "swing"]
    assert all(a.root_symbol == "character" and a.frame_rate == 30.0 and a.looping == 0 for a in bank.anims.anims)
    assert [s.name for s in bank.build.symbols] == sorted((s.name for s in bank.build.symbols),
                                                         key=lambda n: bank.build.symbol(n).hash)
    meta = json.loads((tmp_path / "out" / "t.anim_meta.json").read_text())
    assert meta["anims"]["swing"]["events"] == {"hit": [6]} and meta["anims"]["idle"]["loop"] is True
    lua = (tmp_path / "out" / "t_anim_meta.lua").read_text()
    assert '["swing"] = {' in lua and '["hit"] = { 6 }' in lua and lua.rstrip().endswith("}")


def test_bake_matches_rig(tmp_path):
    c = _char(tmp_path)
    rig = Rig(c)
    af = bake_anims(c, rig)
    swing = af.anim("swing")
    pose = rig.evaluate("swing", 6)
    els = swing.frames[6].elements
    assert [e.layer for e in els] == [s.name for s in pose.slots]
    assert els[1].matrix == pytest.approx(pose.slots[1].matrix)
    assert els[1].symbol == "arm" and els[1].symbol_frame == 1


def test_write_loop_flag_and_aliases(tmp_path):
    anims = {"idle": {"frames": 4, "loop": True, "aliases": ["idle_neutral"], "tracks": {"arm": {"rot": [[0, 0], [4, 0]]}}}}
    c = _char(tmp_path, anims=anims, extra={"export": {"write_loop_flag": True}})
    bank, *_ = build_bank(c, encoder="numpy")
    assert bank.anims.names == ["idle", "idle_neutral"]
    assert [a.looping for a in bank.anims.anims] == [1, 1]


def test_lua_table_escaping():
    src = lua_table({"a": {"x": 'q"\\', "n": [1, 2.5], "b": False, "e": {}}})
    assert 'q\\"\\\\' in src and "{ 1, 2.5 }" in src and "false" in src and "{}" in src


# ---------------------------------------------------------------- the real test character
@needs_rigtest
def test_rigtest_end_to_end(tmp_path):
    """_rigtest compiles, re-opens, renders from the zip like the source rig, previews stay small."""
    pdir = tmp_path / "preview"
    res = compile_character(RIGTEST, tmp_path / "_rigtest.zip",
                            CompileOptions(previews=True, preview_dir=str(pdir), verify_frames=8))
    assert res.ok, (res.verify, [str(i) for i in res.issues])
    assert {"idle", "attack", "hit", "defeat", "attack1", "hit_mid", "death"} <= set(res.bank.anims.names)
    for name in ("idle", "attack", "hit", "defeat"):
        gif = Image.open(pdir / f"{name}.gif")
        assert gif.height <= 600 and (pdir / f"{name}.gif").stat().st_size < 2_000_000
        assert gif.n_frames == res.char.anims[name].frames
        assert Image.open(pdir / f"{name}_sheet.png").height <= 600
    for f in ("rest_pose.png", "parts.png", "atlas0.png", "report.json"):
        assert (pdir / f).exists()
    assert all(Image.open(pdir / f).height <= 600 for f in ("rest_pose.png", "parts.png", "atlas0.png"))
    report = json.loads((pdir / "report.json").read_text())
    assert report["verify"]["ok"] and report["atlas_pages"] == [[512, 512]]


# ---------------------------------------------------------------- CLI
def test_cli_pack_character_and_preview(tmp_path, capsys):
    from griftanim.cli import main
    root = write_character(tmp_path / "c")
    out = tmp_path / "o" / "t.zip"
    assert main(["pack", str(root), "-o", str(out), "--encoder", "numpy"]) == 0
    text = capsys.readouterr().out
    assert "render_zip_matches_source=ok" in text and out.exists()
    assert (root / "preview" / "swing.gif").exists() and (root / "preview" / "report.json").exists()
    assert main(["preview", str(root), "--anim", "swing", "--frames", "6,99", "--out", str(tmp_path / "pv")]) == 0
    assert (tmp_path / "pv" / "swing_f006.png").exists() and not (tmp_path / "pv" / "swing_f099.png").exists()
    assert main(["preview", str(root), "--anim", "nope"]) == 1
    (root / "character.json").write_text("{")
    assert main(["pack", str(root), "-o", str(out)]) == 1
    assert "error:" in capsys.readouterr().out


def test_cli_pack_unpacked_dir_with_o(tmp_path):
    from griftanim.cli import main
    root = write_character(tmp_path / "c")
    res = compile_character(root, tmp_path / "a.zip", CompileOptions(previews=False, verify=False, encoder="numpy"))
    assert main(["unpack", str(res.zip_path), str(tmp_path / "u")]) == 0
    assert main(["pack", str(tmp_path / "u"), "-o", str(tmp_path / "b.zip")]) == 0
    with zipfile.ZipFile(tmp_path / "a.zip") as a, zipfile.ZipFile(tmp_path / "b.zip") as b:
        for n in ("anim.bin", "build.bin", "atlas0.tex"):
            assert a.read(n) == b.read(n)
    assert main(["pack", str(tmp_path / "u")]) == 2                  # unpacked dirs need an output path


# ---------------------------------------------------------------- channels the fixture anims do not use
def test_bone_scale_skew_and_slot_tint_channels(tmp_path):
    """bone scale/sx/skew (pose + track layering, inherited by children), slot + global tint/alpha,
    a mirrored slot (negative determinant) - baked exactly and rendered from the zip like the source."""
    from griftanim.bake import local_matrix, mul
    extra = {"poses": {"up": {"arm": {"rot": -90}}, "squash": {"body": {"scale": [1, 0.5]}}},
             "slots": [{"name": "body"}, {"name": "arm"},
                       {"name": "gem", "bone": "body", "pos": [0, -50], "scale": [-1, 1]}]}
    anims = {"a": {"frames": 3, "poses": [[0, "rest"], [2, "squash"]],
                   "tracks": {"body": {"sx": [[0, 2]], "skew": [[0, 10], [2, 30]]},
                              "arm": {"tint": [[0, "#ff8000"]]},
                              "*": {"tint": [[0, [0.5, 1, 1]]], "alpha": [[0, 0.5]]}}}}
    root = write_character(tmp_path / "c", extra=extra, anims=anims)
    c = load_character(root)
    rig = Rig(c)
    for t, scale, skew in ((2, (2.0, 0.5), 30.0), (1, (2.0, 0.75), 20.0)):
        p = rig.evaluate("a", t)
        want = local_matrix((0, 0), 0.0, skew, scale)                 # pose multiplies, track multiplies/adds
        assert p.bones["body"] == pytest.approx(want)
        assert p.bones["arm"] == pytest.approx(mul(want, local_matrix((20, -80), 0.0, 0.0, (1, 1))))
    p = rig.evaluate("a", 2)
    by = {s.name: s for s in p.slots}
    assert by["arm"].mult == pytest.approx((0.5, 0x80 / 255, 0.0, 0.5))   # slot tint x global tint, alpha
    assert by["body"].mult == pytest.approx((0.5, 1.0, 1.0, 0.5))
    g = by["gem"].matrix
    assert g[0] * g[3] - g[1] * g[2] < 0                                 # mirrored
    anim = bake_anims(c, rig).anim("a")
    el = {e.layer: e for e in anim.frames[2].elements}
    assert el["gem"].matrix[0] * el["gem"].matrix[3] - el["gem"].matrix[1] * el["gem"].matrix[2] < 0
    assert el["arm"].mult == pytest.approx(by["arm"].mult)
    res = compile_character(root, tmp_path / "s.zip", CompileOptions(fmt="bgra", previews=False, verify_frames=None,
                                                                    encoder="numpy"))
    assert res.ok and res.verify["checks"]["render_zip_matches_source"], res.verify


def test_pose_report_and_solver(tmp_path):
    from griftanim.bake import pose_anim, solve_local_delta
    from griftanim.preview import format_pose_report, pose_report
    c = _char(tmp_path)
    rasters = rasterize_character(c)
    rig = Rig(c)
    rep = pose_report(c, rasters, rig)                                   # rest pose
    body = next(e for e in rep["slots"] if e["slot"] == "body")
    # body.svg: rect y 5..95 with a 3-unit stroke, pivot (30, 95): ink from y -91.5 to about +1.5
    assert body["top"] == pytest.approx(-91.5, abs=1.0) and body["bottom"] == pytest.approx(1.5, abs=1.0)
    assert body["x0"] == pytest.approx(-26.5, abs=1.0) and body["x1"] == pytest.approx(26.5, abs=1.0)
    assert rep["lowest"]["slot"] == "body" and "lowest ink: body" in format_pose_report(rep)
    # solver round trip: put the arm's origin at (50, -30) with its +x axis at 45 deg
    d = solve_local_delta(c, rig.evaluate(None), "arm", 50, -30, 45)
    c.poses["probe"] = {("bone", "arm", "pos"): tuple(d["pos"]), ("bone", "arm", "rot"): d["rot"]}
    m = Rig(c).evaluate(pose_anim(c, "probe"), 0).bones["arm"]
    assert m[4:] == pytest.approx((50, -30), abs=1e-9)
    assert math.degrees(math.atan2(m[1], m[0])) == pytest.approx(45)
    with pytest.raises(KeyError):
        pose_anim(c, "nope")


@needs_rigtest
def test_rigtest_ground_contact():
    """No ink more than 4 units below the ground line in ANY frame of any anim, and the defeat end
    pose lies ON the ground (body, sword and ponytail bottoms within -6..+4 of y = 0)."""
    from griftanim.preview import pose_report
    c = load_character(RIGTEST)
    rasters = rasterize_character(c)
    rig = Rig(c)
    for a in c.anims.values():
        for k in range(a.frames):
            lo = pose_report(c, rasters, rig, anim=a.name, t=k)["lowest"]
            assert lo["y"] <= 4.0, (a.name, k, lo)
    by = {e["slot"]: e for e in pose_report(c, rasters, rig, anim="defeat", t=63)["slots"]}
    assert "sword" not in by                                             # handed off to sword_free
    for s in ("head", "torso", "hips", "sword_free", "hair_tail_1", "hair_tail_2", "hand_r", "hand_l"):
        assert -6.0 <= by[s]["bottom"] <= 4.0, (s, by[s]["bottom"])
    # the handoff is seamless: the free copy appears exactly where the held sword was
    held = next(e for e in pose_report(c, rasters, rig, anim="defeat", t=24.999)["slots"] if e["slot"] == "sword")
    free = next(e for e in pose_report(c, rasters, rig, anim="defeat", t=25)["slots"] if e["slot"] == "sword_free")
    assert [free[k] for k in ("x0", "x1", "top", "bottom")] == pytest.approx(
        [held[k] for k in ("x0", "x1", "top", "bottom")], abs=1.5)


def test_cli_inspect(tmp_path, capsys):
    from griftanim.cli import main
    root = write_character(tmp_path / "c")
    assert main(["inspect", str(root), "--anim", "swing", "--frame", "6", "--want", "arm=10,-20,90"]) == 0
    out = capsys.readouterr().out
    assert "slots, front to back" in out and "want arm at [10.0, -20.0, 90.0]" in out and '"rot"' in out
    assert main(["inspect", str(root), "--pose", "up", "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["what"] == "pose 'up'" and "arm" in rep["bones"] and rep["want"] == []
    assert main(["inspect", str(root), "--pose", "nope"]) == 1
    assert main(["inspect", str(root), "--want", "nobone=1,2"]) == 1


def test_render_to_files_names_frames_by_anim_frame(tmp_path):
    from pathlib import Path
    from griftanim.render import Renderer, RenderOptions, render_to_files
    root = write_character(tmp_path / "c")
    res = compile_character(root, tmp_path / "a.zip", CompileOptions(previews=False, verify=False, encoder="numpy"))
    w = render_to_files(Renderer(AnimBank.load(res.zip_path)), ["swing"], tmp_path / "r",
                        RenderOptions(max_size=200), formats=("png", "sheet"), frames=[7, 99, 2])
    assert [Path(p).name for p in w["png"]] == ["swing_0007.png", "swing_0002.png"]   # 99 is out of range
