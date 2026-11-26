import zipfile

import numpy as np

from griftanim.animzip import AnimBank, pack_dir, unpack_bank
from griftanim.validate import has_errors, validate_bank

from synthbank import simple_bank


def _entries(zpath):
    with zipfile.ZipFile(zpath) as z:
        return {i.filename: z.read(i) for i in z.infolist()}


def test_sample_zip_resave_byte_identical(any_sample_zip, tmp_path):
    bank = AnimBank.load(any_sample_zip)
    assert all(bank.unchanged_files().values())
    out = bank.save_zip(tmp_path / "re.zip", fill_bboxes=False)
    assert _entries(out) == _entries(any_sample_zip)
    # fill_bboxes leaves existing boxes alone, so the default save is identical too
    assert _entries(bank.save_zip(tmp_path / "re2.zip")) == _entries(any_sample_zip)


def test_load_from_directory(hesh_zip, tmp_path):
    d = tmp_path / "dir"
    d.mkdir()
    with zipfile.ZipFile(hesh_zip) as z:
        z.extractall(d)
    a, b = AnimBank.load(d), AnimBank.load(hesh_zip)
    assert a.build == b.build and a.anims == b.anims
    assert a.texture(0).to_bytes() == b.texture(0).to_bytes()


def test_unpack_pack_roundtrip_hesh(hesh_zip, tmp_path):
    bank = AnimBank.load(hesh_zip)
    unpack_bank(bank, tmp_path / "u", crops=True)
    assert (tmp_path / "u" / "atlas0.png").exists()
    assert (tmp_path / "u" / "symbols" / "chest" / "000.png").exists()
    packed = pack_dir(tmp_path / "u")
    out = packed.save_zip(tmp_path / "p.zip")
    assert _entries(out) == _entries(hesh_zip)


def test_unpack_pack_reencodes_edited_png(hesh_zip, tmp_path):
    bank = AnimBank.load(hesh_zip)
    unpack_bank(bank, tmp_path / "u")
    from PIL import Image
    p = tmp_path / "u" / "atlas0.png"
    im = np.array(Image.open(p))
    im[:8, :8] = (255, 0, 0, 255)
    Image.fromarray(im).save(p)
    packed = pack_dir(tmp_path / "u", encoder="numpy")
    t = packed.texture(0)
    assert t.ktex == (2, 926, 1388)                  # re-encoded with the true size header
    assert tuple(t.decode()[2, 2]) == (255, 0, 0, 255)
    # the bins are unchanged byte for byte (tz is no longer spelled out in anim.json when it equals the
    # element index, so compare serialised bytes rather than the in-memory model)
    assert packed.build.to_bytes() == bank.build.to_bytes()
    assert packed.anims.to_bytes() == bank.anims.to_bytes()
    assert not packed.notes


def test_synthetic_bank_write_read(tmp_path):
    bank = simple_bank()
    assert not has_errors(validate_bank(bank))
    out = bank.save_zip(tmp_path / "synthetic.zip")
    names = set(_entries(out))
    assert names == {"anim.bin", "build.bin", "atlas0.tex"}
    back = AnimBank.load(out)
    assert back.anim_names == ["idle", "spin", "tint"]
    # bboxes were computed on save: idle frame 0 = head (64x64 centred at y=-152) + body (96x128)
    bb = back.anims.anim("idle").frames[0].bbox
    assert bb == (0.0, -92.0, 96.0, 184.0)
    spin = back.anims.anim("spin").frames[0].bbox
    assert spin == (64.0, 0.0, 128.0, 96.0)          # rotated 90 degrees
    assert not has_errors(validate_bank(back))
    # deterministic output
    assert bank.to_zip_bytes() == back.to_zip_bytes()
