import json
import struct
import zipfile

import pytest

from griftanim.binformat import (BLANK_IMAGE, Anim, AnimFile, AnimFrame, Build, BuildFrame,
                                 BuildSymbol, Element, FormatError)
from griftanim.hashing import is_unknown_name, klei_hash, name_hash, unknown_name


# ---------------------------------------------------------------- hashing
@pytest.mark.parametrize("name,expected", [
    ("", 0x00000000), ("1", 0x00000031), ("chest", 0x5D5CC5A1), ("glow", 0xEDDBA30D),
    ("colour", 0xDEA4B38C), ("Layer_2", 0x6F58B924), ("layer_2", 0x6F58B924),
    ("drusk1", 0x6541C3D2), ("head", 0x18E203C0), ("torso", 0x2C259373),
    ("character", 0xDC6335E9), ("idle", 0x46F5C7B4),
])
def test_klei_hash_vectors(name, expected):
    # FORMAT.md section 3.1 test vectors
    assert klei_hash(name) == expected


def test_unknown_name_placeholder():
    n = unknown_name(0xDEADBEEF)
    assert n == "#DEADBEEF" and is_unknown_name(n)
    assert name_hash(n) == 0xDEADBEEF
    assert name_hash("head") == klei_hash("head")


def test_known_collision_pair_is_a_collision():
    assert klei_hash("ziwxnswy") == klei_hash("retpbvpd") == 0xEA7E0B77


# ---------------------------------------------------------------- samples: byte exact
def _bins(zpath):
    with zipfile.ZipFile(zpath) as z:
        return z.read("build.bin"), z.read("anim.bin")


def test_sample_build_roundtrip_byte_identical(any_sample_zip):
    b, _ = _bins(any_sample_zip)
    build = Build.from_bytes(b)
    assert build.to_bytes() == b


def test_sample_anim_roundtrip_byte_identical(any_sample_zip):
    _, a = _bins(any_sample_zip)
    anims = AnimFile.from_bytes(a)
    assert anims.to_bytes() == a


def test_sample_json_dict_roundtrip_byte_identical(any_sample_zip):
    b, a = _bins(any_sample_zip)
    build = Build.from_dict(json.loads(json.dumps(Build.from_bytes(b).to_dict())))
    anims = AnimFile.from_dict(json.loads(json.dumps(AnimFile.from_bytes(a).to_dict())))
    assert build.to_bytes() == b
    assert anims.to_bytes() == a


def test_sample_regenerated_string_table_parses_identically(any_sample_zip):
    b, a = _bins(any_sample_zip)
    build, anims = Build.from_bytes(b), AnimFile.from_bytes(a)
    build.string_table = None
    anims.string_table = None
    b2, a2 = build.to_bytes(), anims.to_bytes()
    assert len(b2) == len(b) and len(a2) == len(a)          # same set of names, other order at most
    assert Build.from_bytes(b2).symbols == Build.from_bytes(b).symbols
    assert AnimFile.from_bytes(a2).anims == AnimFile.from_bytes(a).anims


def test_bog_sample_facts(bog_zip):
    b, a = _bins(bog_zip)
    build, anims = Build.from_bytes(b), AnimFile.from_bytes(a)
    assert build.name == "boss_drusk_slide"
    assert [s.name for s in build.symbols] == ["1", "2", "drusk1_colour", "drusk1_glow",
                                               "drusk2_colour", "drusk2_glow", "fx17", "bolt_b"]
    assert [s.hash for s in build.symbols] == sorted(s.hash for s in build.symbols)
    assert build.symbol("drusk1_glow").colour_channel == "glow"
    assert build.total_frames == 35
    assert sum(f.is_blank for s in build.symbols for f in s.frames) == 11
    assert anims.names == ["pre", "idle", "pre_fx", "idle_fx", "fx", "fx copy", "drusk1", "drusk2"]
    assert anims.total_frames == 330 and anims.total_elements == 687
    # bolt_b frame 5 resolves inside a 2-frame span (FORMAT.md 4.2)
    bf = build.symbol("bolt_b").frame_at(5)
    assert (bf.frame_num, bf.duration) == (4, 2)
    # colour storage order A,B,G,R -> model RGBA: idle_fx tint RGB(195, 222, 46)
    tints = {tuple(round(v * 255) for v in e.add[:3]) for an in anims.anims for f in an.frames
             for e in f.elements if e.mult == (0.0, 0.0, 0.0, 1.0)}
    assert (195, 222, 46) in tints and (255, 167, 32) in tints
    # alpha-only fades in pre_fx touch only mult alpha
    fades = [e for f in anims.anim("pre_fx").frames for e in f.elements if e.mult[3] < 1.0]
    assert fades and all(e.mult[:3] == (1.0, 1.0, 1.0) for e in fades)
    # tz == index everywhere
    assert all(e.tz == i for an in anims.anims for f in an.frames for i, e in enumerate(f.elements))


def test_hesh_sample_facts(hesh_zip):
    b, a = _bins(hesh_zip)
    build, anims = Build.from_bytes(b), AnimFile.from_bytes(a)
    assert build.name == "beast_dial" and [s.name for s in build.symbols] == ["chest"]
    f = build.symbols[0].frames[0]
    assert (f.w, f.h) == (575.0, 852.0)
    assert anims.names == ["idle_neutral", "portrait_neutral", "idle_angry", "portrait_angry", "idle_side"]
    assert {e.layer for an in anims.anims for fr in an.frames for e in fr.elements} == {"Layer 37"}


# ---------------------------------------------------------------- writer from scratch
def _appendix_a():
    head = BuildSymbol("head", [BuildFrame(0, 1, 0, 0, 0, 128, 128, 0, 0, 0.5, 0.5)])
    torso = BuildSymbol("torso", [BuildFrame(0, 1, 0, 0, 0, 128, 128, 0.5, 0, 1.0, 0.5)])
    build = Build("demo_build", [torso, head])            # unsorted on purpose
    anims = AnimFile([Anim("idle", [AnimFrame(
        [Element("head", 0, "head", (1, 0, 0, 1, 0, -128)), Element("torso", 0, "torso")],
        (0.0, -64.0, 128.0, 256.0))])])
    return build, anims


def test_appendix_a_layout():
    """Our writer reproduces the annotated synthetic bank of FORMAT.md Appendix A."""
    build, anims = _appendix_a()
    b = build.to_bytes()
    assert len(b) == 209
    assert b[:16] == b"BILD" + struct.pack("<3I", 10, 2, 2)
    assert b[0x34:0x38] == struct.pack("<I", 0x18E203C0)      # head first: sorted by hash
    assert b[0x70:0x74] == struct.pack("<I", 0x2C259373)
    assert struct.unpack_from("<I", b, 0xAC)[0] == 3            # '', head, torso
    a = anims.to_bytes()
    assert len(a) == 246
    assert a[:20] == b"ANIM" + struct.pack("<4I", 7, 2, 1, 1)
    assert struct.unpack_from("<f", a, 0x29)[0] == 30.0         # unaligned frame rate
    assert struct.unpack_from("<4f", a, 0x35) == (0.0, -64.0, 128.0, 256.0)
    # element 0 matrix + tz
    assert struct.unpack_from("<7f", a, 0x75) == (1, 0, 0, 1, 0, -128, 0)
    assert struct.unpack_from("<f", a, 0x91 + 68)[0] == 1.0     # el[1].tz = index 1
    # parse back
    b2, a2 = Build.from_bytes(b), AnimFile.from_bytes(a)
    assert [s.name for s in b2.symbols] == ["head", "torso"]
    assert a2.anims[0].frames[0].elements[0].symbol == "head"
    assert b2.to_bytes() == b and a2.to_bytes() == a


def test_colour_written_abgr():
    e = Element("x", 0, "x", mult=(0.1, 0.2, 0.3, 0.4), add=(0.5, 0.6, 0.7, 0.8))
    a = AnimFile([Anim("a", [AnimFrame([e], (0, 0, 0, 0))])]).to_bytes()
    off = 4 + 16 + (4 + 1) + (4 + 9) + 4 + 4 + 4 + 16 + 4 + 12     # start of the 8 colour floats
    vals = struct.unpack_from("<8f", a, off)
    expect = (0.4, 0.3, 0.2, 0.1, 0.8, 0.7, 0.6, 0.5)            # A,B,G,R  A,B,G,R
    assert vals == pytest.approx(expect)
    back = AnimFile.from_bytes(a).anims[0].frames[0].elements[0]
    assert back.mult == pytest.approx((0.1, 0.2, 0.3, 0.4)) and back.add == pytest.approx((0.5, 0.6, 0.7, 0.8))


def test_blank_frame_and_timeline():
    s = BuildSymbol("blinky", [BuildFrame(0, 2, 0, 0, 0, 10, 10, 0, 0, 1, 1), BuildFrame.blank(2, 3)])
    assert s.timeline_length == 5
    assert s.frame_at(1).frame_num == 0 and s.frame_at(4).is_blank and s.frame_at(5) is None
    b = Build("t", [s]).to_bytes()
    back = Build.from_bytes(b).symbols[0]
    assert back.frames[1].image_index == BLANK_IMAGE


def test_hash_collision_rejected():
    build = Build("t", [BuildSymbol("ziwxnswy", [BuildFrame()]), BuildSymbol("other", [BuildFrame()],
                                                                            colour_channel="retpbvpd")])
    with pytest.raises(FormatError, match="collision"):
        build.to_bytes()
    anims = AnimFile([Anim("a", [AnimFrame([Element("ziwxnswy", 0, "retpbvpd")])])])
    with pytest.raises(FormatError, match="collision"):
        anims.to_bytes()


def test_duplicate_symbol_rejected():
    with pytest.raises(FormatError):
        Build("t", [BuildSymbol("a"), BuildSymbol("A")]).to_bytes()


def test_unknown_hash_roundtrips():
    # an element symbol hash with no string in the table survives a round trip
    e = Element("#12345678", 0, "lay")
    a = AnimFile([Anim("a", [AnimFrame([e], (0, 0, 0, 0))])]).to_bytes()
    back = AnimFile.from_bytes(a)
    assert back.anims[0].frames[0].elements[0].symbol == "#12345678"
    assert back.to_bytes() == a
    assert all(h != 0x12345678 for h, _ in back.string_table)


def test_strict_reader_errors():
    build, anims = _appendix_a()
    b, a = build.to_bytes(), anims.to_bytes()
    with pytest.raises(FormatError, match="trailing"):
        Build.from_bytes(b + b"\0")
    with pytest.raises(FormatError, match="end of file"):
        AnimFile.from_bytes(a[:-3])
    bad = bytearray(a)
    struct.pack_into("<I", bad, 8, 99)                           # wrong total_element_refs
    with pytest.raises(FormatError, match="totals"):
        AnimFile.from_bytes(bytes(bad))
    AnimFile.from_bytes(bytes(bad), strict=False)               # lenient mode accepts it
    with pytest.raises(FormatError, match="magic"):
        Build.from_bytes(b"XXXX" + b[4:])
    bad = bytearray(b)
    struct.pack_into("<I", bad, 4, 9)
    with pytest.raises(FormatError, match="version"):
        Build.from_bytes(bytes(bad))
