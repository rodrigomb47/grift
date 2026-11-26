"""Renderer tests: conventions on synthetic banks, coherence on the samples."""
import numpy as np
import pytest
from PIL import Image

from griftanim.binformat import Anim, AnimFile, AnimFrame
from griftanim.render import (RenderOptions, Renderer, contact_sheet, ffmpeg_available,
                              render_to_files, save_gif)
from griftanim.scene import ColourXform, Scene

from synthbank import el, simple_bank

BG = (128, 128, 128)      # far from both the black outlines and the fills


def _opts(**kw):
    base = dict(scale=1.0, margin=10, background=BG, ground=False, origin=False, label=False)
    base.update(kw)
    return RenderOptions(**base)


def _px(img, view, x, y):
    """Pixel colour at root-space point (x, y)."""
    cx, cy, _ = view.matrix @ np.array([x, y, 1.0])
    return tuple(int(v) for v in np.asarray(img)[int(cy), int(cx)][:3])


def _content_box(img, bg=BG):
    a = np.asarray(img)[..., :3].astype(int)
    ys, xs = np.nonzero(np.abs(a - np.array(bg)).sum(-1) > 30)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


# ---------------------------------------------------------------- conventions
def test_placement_and_draw_order():
    bank = simple_bank()
    r = Renderer(bank)
    res = r.render(["idle"], _opts())
    img, v = res.frames[0], res.view
    # body (blue) centred at (0, -64); head (red) centred at (0, -152), in front of body
    assert _px(img, v, 0, -64) == pytest.approx((40, 80, 200), abs=6)
    assert _px(img, v, 0, -152) == pytest.approx((210, 40, 40), abs=6)
    # frame 1: head moved +10 in x (fill spans x in [-26, 26] in frame 0, [-16, 36] in frame 1)
    img1 = res.frames[1]
    assert _px(img1, v, 31, -152) == pytest.approx((210, 40, 40), abs=6)
    assert _px(img, v, 31, -152) == BG              # transparent margin in frame 0
    assert _px(img, v, -40, -152) == BG             # nothing left of the head
    # content box = union of quads minus the 4 px transparent margin
    x0, y0, x1, y1 = _content_box(img)
    cx0, cy0, _ = v.matrix @ np.array([-48 + 4, -184 + 4, 1])
    cx1, cy1, _ = v.matrix @ np.array([48 - 4, 0 - 4, 1])
    assert abs(x0 - cx0) <= 1 and abs(y0 - cy0) <= 1 and abs(x1 - cx1) <= 1 and abs(y1 - cy1) <= 1


def test_element0_is_front():
    bank = simple_bank()
    # overlapping: head over body centre; element order decides which is visible
    bank.anims.anims.append(Anim("front_head", [AnimFrame([el("head", (1, 0, 0, 1, 0, -32)), el("body")])]))
    bank.anims.anims.append(Anim("front_body", [AnimFrame([el("body"), el("head", (1, 0, 0, 1, 0, -32))])]))
    r = Renderer(bank)
    a = r.render(["front_head"], _opts())
    b = r.render(["front_body"], _opts())
    assert _px(a.frames[0], a.view, 0, -64) == pytest.approx((210, 40, 40), abs=6)
    assert _px(b.frames[0], b.view, 0, -64) == pytest.approx((40, 80, 200), abs=6)


def test_rotation_orientation_no_mirroring():
    """Matrix (a,b,c,d) = (0,1,-1,0): x' = -y, y' = x, i.e. 90 deg clockwise on a
    y-down screen.  The white marker in the part's top-left must end up top-right."""
    bank = simple_bank()
    r = Renderer(bank)
    res = r.render(["spin"], _opts())
    img, v = res.frames[0], res.view
    # unrotated marker centre: x = -48 + 4 + 2 + 4 = -38, y = -128 + 10 = -118  ->  (118, -38)
    assert _px(img, v, 118, -38) == pytest.approx((255, 255, 255), abs=6)
    # the mirrored candidates must NOT hold the marker
    assert _px(img, v, 118, 38) != pytest.approx((255, 255, 255), abs=6)
    assert _px(img, v, 10, -38) != pytest.approx((255, 255, 255), abs=6)


def test_unrotated_marker_top_left():
    bank = simple_bank()
    res = Renderer(bank).render(["tint"], _opts(), frames=[0])
    res2 = Renderer(bank).render(["idle"], _opts(), frames=[0])
    assert _px(res2.frames[0], res2.view, -38, -118) == pytest.approx((255, 255, 255), abs=6)
    # tint: mult rgb 0 + add green -> pure green body, marker included (alpha kept)
    assert _px(res.frames[0], res.view, 0, -64) == pytest.approx((0, 255, 0), abs=6)
    assert _px(res.frames[0], res.view, -38, -118) == pytest.approx((0, 255, 0), abs=6)


def test_flip_mirrors_about_origin():
    bank = simple_bank()
    r = Renderer(bank)
    res = r.render(["idle"], _opts(flip=True), frames=[0])
    img, v = res.frames[0], res.view
    # view.matrix includes the flip: root point (-38, -118) (marker) lands at canvas x of +38
    cx, cy, _ = v.matrix @ np.array([-38, -118, 1.0])
    cx_unflipped = v.matrix[0, 2] + 38 * v.scale
    assert cx == pytest.approx(cx_unflipped)
    assert _px(img, v, -38, -118) == pytest.approx((255, 255, 255), abs=6)


def test_nested_anim_and_colour_composition():
    bank = simple_bank()
    child = Anim("child", [AnimFrame([el("body", mult=(1, 1, 1, 1), add=(0, 0, 0, 0))])], root_symbol="child")
    parent = Anim("parent", [AnimFrame([el("child", (1, 0, 0, 1, 200, 0), layer="child",
                                           mult=(0.5, 0.5, 0.5, 1.0))])])
    bank.anims.anims += [child, parent]
    res = Renderer(bank).render(["parent"], _opts())
    img, v = res.frames[0], res.view
    assert _px(img, v, 200, -64) == pytest.approx((20, 40, 100), abs=6)   # moved + halved
    assert not res.warnings


def test_colour_xform_composition():
    child = ColourXform((0.5, 1, 1, 1), (0.1, 0, 0, 0))
    parent = ColourXform((0.5, 1, 1, 0.5), (0.2, 0, 0, 0))
    c = child.then(parent)
    # x -> (x*0.5 + 0.1)*0.5 + 0.2
    assert c.mult[0] == pytest.approx(0.25) and c.add[0] == pytest.approx(0.25)
    assert c.mult[3] == pytest.approx(0.5)


def test_missing_symbol_warns():
    bank = simple_bank()
    bank.anims.anims.append(Anim("broken", [AnimFrame([el("nope")])]))
    r = Renderer(bank)
    res = r.render(["broken"], _opts())
    assert any("nope" in w for w in res.warnings)


# ---------------------------------------------------------------- outputs
def test_outputs_written(tmp_path):
    bank = simple_bank()
    formats = ["png", "sheet", "gif"] + (["mp4"] if ffmpeg_available() else [])
    out = render_to_files(Renderer(bank), ["idle"], tmp_path, _opts(label=True, ground=True, origin=True),
                          formats=formats)
    assert len(out["png"]) == 2
    assert Image.open(out["sheet"]).size[0] > 0
    gif = Image.open(out["gif"])
    assert gif.n_frames == 2
    if "mp4" in formats:
        assert (tmp_path / "idle.mp4").stat().st_size > 0


# ---------------------------------------------------------------- samples
def test_bog_idle_coherent(bog_bank):
    """Rendered content of bog `idle` frame 0 must sit inside the stored frame bbox
    (Klei computed it from content, so it is a tight independent reference)."""
    r = Renderer(bog_bank)
    res = r.render(["idle"], RenderOptions(scale=0.25, margin=10, background=BG, ground=False,
                                           origin=False, label=False), frames=[0])
    img, v = res.frames[0], res.view
    x0, y0, x1, y1 = _content_box(img)
    bx, by, bw, bh = bog_bank.anims.anim("idle").frames[0].bbox
    p0 = v.matrix @ np.array([bx - bw / 2, by - bh / 2, 1])
    p1 = v.matrix @ np.array([bx + bw / 2, by + bh / 2, 1])
    tol = 3
    assert abs(x0 - p0[0]) <= tol and abs(y0 - p0[1]) <= tol
    assert abs(x1 - p1[0]) <= tol and abs(y1 - p1[1]) <= tol
    assert not res.warnings


def test_bog_stored_bboxes_match_quads(bog_bank):
    """For the two-layer body anims the stored bbox equals the union of quads
    shrunk by Klei's pad (same centre, size about 8 units smaller)."""
    sc = Scene(bog_bank.anims, bog_bank.build)
    for name in ("pre", "idle"):
        a = bog_bank.anims.anim(name)
        for k, fr in enumerate(a.frames):
            x0, y0, x1, y1 = sc.bounds(a, [k])
            # FORMAT.md 1.3: median centre error 0.04 units, max about 0.2
            assert (x0 + x1) / 2 == pytest.approx(fr.bbox[0], abs=0.25)
            assert (y0 + y1) / 2 == pytest.approx(fr.bbox[1], abs=0.25)
            assert 7 < (x1 - x0) - fr.bbox[2] < 10 and 7 < (y1 - y0) - fr.bbox[3] < 10


def test_hesh_render_position(hesh_bank):
    """hesh's atlas was replaced by a modder, so Klei's stored bbox does not describe
    the new art; check the drawn content against the transformed quad instead:
    inside it and filling most of it (the new art has its own transparent border)."""
    r = Renderer(hesh_bank)
    opts = RenderOptions(scale=0.5, margin=10, background=BG, ground=False, origin=False, label=False)
    sc = Scene(hesh_bank.anims, hesh_bank.build)
    for name in ("idle_neutral", "idle_side", "portrait_angry"):
        res = r.render([name], opts, frames=[0])
        img, v = res.frames[0], res.view
        x0, y0, x1, y1 = _content_box(img)
        q0, q1 = sc.bounds(name, [0])[:2], sc.bounds(name, [0])[2:]
        p0 = v.matrix @ np.array([q0[0], q0[1], 1])
        p1 = v.matrix @ np.array([q1[0], q1[1], 1])
        assert x0 >= p0[0] - 1 and y0 >= p0[1] - 1 and x1 <= p1[0] + 1 and y1 <= p1[1] + 1
        assert (x1 - x0) > 0.85 * (p1[0] - p0[0]) and (y1 - y0) > 0.85 * (p1[1] - p0[1])


def test_contact_sheet_and_gif(hesh_bank, tmp_path):
    res = Renderer(hesh_bank).render(["idle_angry"], RenderOptions(max_size=200))
    sheet = contact_sheet(res.frames, title="t")
    assert sheet.size[0] > 200
    p = save_gif(res.frames, tmp_path / "a.gif", res.fps)
    assert Image.open(p).n_frames == len(res.frames)
