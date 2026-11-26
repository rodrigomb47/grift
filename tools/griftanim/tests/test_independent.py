"""Cross-check griftanim's writer with an independent parser (tests/independent_parse.py, no shared code):
every bank we build parses cleanly there, header counts and hash tables agree, and the element data
(symbol hash, frame, matrix, colour) is identical to what griftanim reads back."""
from __future__ import annotations

from pathlib import Path

import pytest

import independent_parse as ip
from griftanim.animzip import AnimBank
from griftanim.compile import CompileOptions, compile_character
from griftanim.hashing import name_hash

REPO = Path(__file__).resolve().parents[3]


def _check(path: Path) -> None:
    out, B, A = ip.analyse(path)
    assert not out["problems"], out["problems"]
    assert out["tz_kinds"] == ["index"]
    assert not out["unresolved_symbols"] and not out["n_missing_symbol_frames"]
    bank = AnimBank.load(path)
    assert [a["name"] for a in A["anims"]] == bank.anims.names
    for ia, ga in zip(A["anims"], bank.anims.anims):
        for fi, gf in zip(ia["frames"], ga.frames):
            assert len(fi["els"]) == len(gf.elements)
            for ie, ge in zip(fi["els"], gf.elements):
                assert ie["sh"] == name_hash(ge.symbol) and ie["sf"] == ge.symbol_frame
                assert ie["m"] == pytest.approx(ge.matrix, abs=0) and ie["mul"] == pytest.approx(ge.mult, abs=0)


def test_independent_parser_agrees_on_rigtest(tmp_path):
    zp = tmp_path / "rig.zip"
    res = compile_character(REPO / "characters" / "_rigtest", zp, CompileOptions(previews=False, verify=False))
    assert res.zip_path
    _check(zp)


@pytest.mark.parametrize("name", ["saela.zip", "saela_fx.zip", "saela_dialog.zip", "_rigtest.zip", "_rigtest_front0.zip", "_rigtest_back0.zip"])
def test_independent_parser_agrees_on_shipped_zips(name):
    p = REPO / "out" / name
    if not p.exists():
        pytest.skip(f"{p} not built (run griftanim pack)")
    _check(p)
