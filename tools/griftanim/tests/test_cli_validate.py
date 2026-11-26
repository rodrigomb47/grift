import json
import zipfile

from griftanim.binformat import Anim, AnimFrame, BuildFrame, BuildSymbol
from griftanim.cli import main
from griftanim.validate import has_errors, validate_bank

from synthbank import el, simple_bank


def test_cli_hash(capsys):
    assert main(["hash", "head", "Layer_2"]) == 0
    out = capsys.readouterr().out
    assert "0x18E203C0  head" in out and "0x6F58B924  Layer_2" in out


def test_cli_info_and_validate(bog_zip, capsys):
    assert main(["info", str(bog_zip)]) == 0
    out = capsys.readouterr().out
    assert "boss_drusk_slide" in out and "nested child" in out and "DXT5" in out
    assert main(["info", str(bog_zip), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data["anims"]) == 8
    assert main(["validate", str(bog_zip)]) == 0


def test_cli_render(hesh_zip, tmp_path, capsys):
    assert main(["render", str(hesh_zip), "--anim", "idle_neutral", "--out", str(tmp_path),
                 "--frames", "0:3", "--formats", "png,sheet,gif", "--max-size", "300", "--bbox"]) == 0
    assert len(list((tmp_path / "idle_neutral_frames").glob("*.png"))) == 3
    assert (tmp_path / "idle_neutral_sheet.png").exists() and (tmp_path / "idle_neutral.gif").exists()
    assert main(["render", str(hesh_zip), "--anim", "all", "--out", str(tmp_path / "all"),
                 "--formats", "sheet", "--max-size", "200", "--flip"]) == 0
    assert len(list((tmp_path / "all").glob("*_sheet.png"))) == 5


def test_cli_unpack_pack(hesh_zip, tmp_path):
    assert main(["unpack", str(hesh_zip), str(tmp_path / "u")]) == 0
    assert main(["pack", str(tmp_path / "u"), str(tmp_path / "out.zip")]) == 0
    with zipfile.ZipFile(hesh_zip) as a, zipfile.ZipFile(tmp_path / "out.zip") as b:
        for n in ("anim.bin", "build.bin", "atlas0.tex"):
            assert a.read(n) == b.read(n)


# ---------------------------------------------------------------- validator
def _levels(issues, level):
    return [i for i in issues if i.level == level]


def test_validate_clean_synthetic():
    assert not has_errors(validate_bank(simple_bank()))


def test_validate_catches_errors():
    bank = simple_bank()
    bank.anims.anims.append(Anim("bad", [AnimFrame([el("missing_symbol"), el("head", frame=7)])]))
    bank.anims.anims.append(Anim("idle", []))                      # duplicate name, empty
    bank.build.symbols.append(BuildSymbol("ziwxnswy", [BuildFrame(0, 0, 3, 0, 0, 1, 1, 0, 0, 1, 1)],
                                          colour_channel="retpbvpd"))
    msgs = " | ".join(str(i) for i in _levels(validate_bank(bank), "error"))
    assert "missing_symbol" in msgs
    assert "no frame covering 7" in msgs
    assert "duplicate anim names" in msgs
    assert "collision" in msgs
    assert "duration 0" in msgs
    assert "image_index 3" in msgs


def test_validate_missing_texture():
    bank = simple_bank()
    bank.textures.clear()
    assert any("missing from the bank" in i.message for i in validate_bank(bank))
