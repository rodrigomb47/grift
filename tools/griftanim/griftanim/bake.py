"""Rig evaluation (keyframes -> pose -> forward kinematics) and baking to ``anim.bin`` data.

Conventions (same as :mod:`griftanim.scene` / FORMAT.md 5.4, validated on the real samples):

* affine matrices are Flash-order 6-tuples ``(a, b, c, d, tx, ty)``:
  ``x' = a*x + c*y + tx``, ``y' = b*x + d*y + ty``; space is y-down;
* a bone's local matrix is ``T(pos) . R(rot) . K(skew) . S(sx, sy)``, with ``rot`` in degrees,
  positive = clockwise on screen, ``K`` = SVG ``skewX``;
* ``world(bone) = world(parent) . local(bone)``;
* a slot's matrix is ``world(bone) . T(slot.pos) . R(slot.rot) . S(slot.scale)`` and the part's
  pivot sits at the slot origin, so the slot matrix *is* the element matrix (after converting the
  translation from rig units to build units with ``character.scale``);
* elements are emitted front to back (element 0 = front-most, FORMAT.md 5.2 INFERRED) with the
  default ``export.element_order = "front_first"``; ``"back_first"`` writes each frame's list
  reversed (tz is always the element index), for the in-game draw-order test;
* an anim with ``segments`` is baked once and exported as one anim per segment (frame ranges),
  so ``X_pre`` / ``X`` / ``X_pst`` come from one continuous action;
* anim frame ``k`` samples the keyframes at time ``k`` (in frames).

Track layering: an anim's pose keys (``"poses": [[t, "pose"], ...]``) generate one track per channel
the poses mention (unmentioned channels of a pose are at rest), and explicit ``tracks`` are layered
on top: positions/rotations/skew add, scales/alpha/tint multiply, ``add`` adds; for the discrete
slot channels (frame, visible, z) an explicit track replaces the pose track.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .binformat import Anim, AnimFile, AnimFrame, Element
from .character import AnimDef, Character, IKConstraint, Key, Track
from .easing import STEP

__all__ = ["Affine", "IDENTITY", "mul", "apply", "invert", "Rig", "SlotState", "RigPose", "bake_anims",
           "anim_metadata", "sample_track", "pose_anim", "solve_local_delta"]

Affine = tuple  # (a, b, c, d, tx, ty)
IDENTITY: Affine = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mul(m: Affine, n: Affine) -> Affine:
    """``m . n`` (apply n first)."""
    a1, b1, c1, d1, x1, y1 = m
    a2, b2, c2, d2, x2, y2 = n
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2, a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * x2 + c1 * y2 + x1, b1 * x2 + d1 * y2 + y1)


def apply(m: Affine, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, tx, ty = m
    return (a * x + c * y + tx, b * x + d * y + ty)


def det(m: Affine) -> float:
    return m[0] * m[3] - m[1] * m[2]


def local_matrix(pos, rot_deg: float, skew_deg: float, scale) -> Affine:
    r = math.radians(rot_deg)
    cs, sn = math.cos(r), math.sin(r)
    k = math.tan(math.radians(skew_deg))
    sx, sy = scale
    # R . K . S with R = (cs, sn, -sn, cs), K = (1, 0, k, 1), S = (sx, 0, 0, sy)
    a, b = cs * sx, sn * sx
    c, d = (cs * k - sn) * sy, (sn * k + cs) * sy
    return (a, b, c, d, float(pos[0]), float(pos[1]))


# --------------------------------------------------------------------------
# track sampling
# --------------------------------------------------------------------------
def _lerp(a, b, w):
    if isinstance(a, tuple):
        return tuple(x + (y - x) * w for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(a, str):
        return a
    return a + (b - a) * w


def sample_track(track: Track | list[Key], t: float, length: float, loop: bool):
    """Value of a keyed channel at time ``t`` (frames).  Looping anims wrap from the last key to
    the first key one period later; non-looping anims hold the first/last value outside the keys."""
    keys = track.keys if isinstance(track, Track) else track
    if len(keys) == 1:
        return keys[0].value
    first, last = keys[0], keys[-1]
    if loop:
        if t < first.t:
            a, ta, b, tb = last, last.t - length, first, first.t
        elif t >= last.t:
            a, ta, b, tb = last, last.t, first, first.t + length
        else:
            a = b = None
    else:
        if t <= first.t:
            return first.value
        if t >= last.t:
            return last.value
        a = b = None
    if a is None:
        lo, hi = 0, len(keys) - 1                  # last key with k.t <= t
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if keys[mid].t <= t:
                lo = mid
            else:
                hi = mid
        a, b = keys[lo], keys[lo + 1]
        ta, tb = a.t, b.t
    if tb <= ta or a.ease.is_step:
        return a.value
    u = (t - ta) / (tb - ta)
    return _lerp(a.value, b.value, a.ease(u))


# --------------------------------------------------------------------------
# rig
# --------------------------------------------------------------------------
_REST = {"pos": (0.0, 0.0), "rot": 0.0, "skew": 0.0, "scale": (1.0, 1.0), "sx": 1.0, "sy": 1.0,
         "x": 0.0, "y": 0.0, "alpha": 1.0, "tint": (1.0, 1.0, 1.0), "add": (0.0, 0.0, 0.0, 0.0)}


@dataclass
class SlotState:
    name: str
    part: str
    frame: int
    z: float
    index: int
    matrix: Affine                       # symbol (rig units) -> root (rig units)
    mult: tuple[float, float, float, float]
    add: tuple[float, float, float, float]


@dataclass
class RigPose:
    bones: dict[str, Affine]              # world matrices (rig units)
    slots: list[SlotState]                # visible slots, FRONT to back (element order)
    t: float = 0.0


@dataclass
class _Prepared:
    anim: AnimDef
    pose_tracks: dict[tuple[str, str, str], list[Key]] = field(default_factory=dict)


class Rig:
    """Evaluates a :class:`Character` at any time of any anim."""

    def __init__(self, char: Character):
        self.char = char
        self.bones = char.bones
        self._bidx = {b.name: b.index for b in char.bones}
        self._slots = {s.name: s for s in char.slots}
        self._prepared: dict[str, _Prepared] = {}
        self.warnings: list[str] = []
        # IK bend directions from the rest pose
        self._bend: dict[str, int] = {}
        rest_world = self._fk(self._rest_locals())
        for ik in char.ik:
            if ik.bend is not None:
                self._bend[ik.name] = ik.bend
                continue
            pa, pb, pe = (rest_world[self._bidx[n]][4:] for n in (ik.bones[0], ik.bones[1], ik.end))
            v1 = (pb[0] - pa[0], pb[1] - pa[1])
            v2 = (pe[0] - pb[0], pe[1] - pb[1])
            cross = v1[0] * v2[1] - v1[1] * v2[0]
            n = math.hypot(*v1) * math.hypot(*v2)
            if n == 0 or abs(cross) < 1e-3 * n:
                self.warnings.append(f"ik {ik.name!r}: chain is straight in the rest pose; set \"bend\" "
                                     "(1 = clockwise, -1 = counter-clockwise); using 1")
                self._bend[ik.name] = 1
            else:
                self._bend[ik.name] = 1 if cross > 0 else -1

    # ---- pose tracks
    def _prepare(self, anim: AnimDef) -> _Prepared:
        p = self._prepared.get(anim.name)
        if p is not None:
            return p
        p = _Prepared(anim)
        if anim.pose_keys:
            poses = self.char.poses
            channels: set[tuple[str, str, str]] = set()
            for k in anim.pose_keys:
                if k.value != "rest":
                    channels.update(poses[k.value])
            for ch in channels:
                keys = []
                for k in anim.pose_keys:
                    vals = {} if k.value == "rest" else poses[k.value]
                    v = vals.get(ch, self._rest_value(ch))
                    keys.append(Key(k.t, v, STEP if ch[2] in ("frame", "visible", "z") else k.ease))
                p.pose_tracks[ch] = keys
        self._prepared[anim.name] = p
        return p

    def _rest_value(self, ch: tuple[str, str, str]):
        kind, target, c = ch
        if kind == "slot" and c in ("frame", "visible", "z"):
            s = self._slots[target]
            return {"frame": float(s.frame), "visible": s.visible, "z": s.z}[c]
        return _REST[c]

    def _rest_locals(self) -> list[list]:
        return [[b.pos, b.rot, b.skew, b.scale] for b in self.bones]

    def _fk(self, locals_: list[list], start: int = 0, world: list | None = None) -> list[Affine]:
        world = list(world) if world is not None else [IDENTITY] * len(self.bones)
        for i in range(start, len(self.bones)):
            b = self.bones[i]
            pos, rot, skew, scale = locals_[i]
            m = local_matrix(pos, rot, skew, scale)
            world[i] = m if b.parent is None else mul(world[self._bidx[b.parent]], m)
        return world

    def _solve_ik(self, ik: IKConstraint, locals_: list[list], world: list[Affine]) -> list[Affine]:
        ia, ib = self._bidx[ik.bones[0]], self._bidx[ik.bones[1]]
        ie, it = self._bidx[ik.end], self._bidx[ik.target]
        pa, pb, pe, pt = world[ia][4:], world[ib][4:], world[ie][4:], world[it][4:]
        l1 = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
        l2 = math.hypot(pe[0] - pb[0], pe[1] - pb[1])
        if l1 < 1e-9 or l2 < 1e-9:
            return world
        end_local_rot = locals_[ie][1]
        dx, dy = pt[0] - pa[0], pt[1] - pa[1]
        d = math.hypot(dx, dy)
        d = min(max(d, abs(l1 - l2) + 1e-6), (l1 + l2) * (1 - 1e-9))
        cos_a = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d)
        alpha = math.acos(max(-1.0, min(1.0, cos_a)))
        theta = math.atan2(dy, dx)
        want1 = theta - self._bend[ik.name] * alpha
        cur1 = math.atan2(pb[1] - pa[1], pb[0] - pa[0])
        pa_parent = self.bones[ia].parent
        sgn = 1.0 if pa_parent is None or det(world[self._bidx[pa_parent]]) >= 0 else -1.0
        locals_[ia][1] += math.degrees(_wrap(want1 - cur1)) * sgn
        world = self._fk(locals_, ia, world)
        pb, pe = world[ib][4:], world[ie][4:]
        want2 = math.atan2(pt[1] - pb[1], pt[0] - pb[0])
        cur2 = math.atan2(pe[1] - pb[1], pe[0] - pb[0])
        sgn = 1.0 if det(world[ia]) >= 0 else -1.0
        locals_[ib][1] += math.degrees(_wrap(want2 - cur2)) * sgn
        world = self._fk(locals_, ib, world)
        if ik.end_rot == "target":
            tw = world[it]
            sgn_t = 1.0 if det(tw) >= 0 else -1.0
            want = math.atan2(tw[1], tw[0]) + math.radians(end_local_rot) * sgn_t
            cur = math.atan2(world[ie][1], world[ie][0])
            sgn = 1.0 if det(world[ib]) >= 0 else -1.0
            locals_[ie][1] += math.degrees(_wrap(want - cur)) * sgn
            world = self._fk(locals_, ie, world)
        return world

    # ---- evaluation
    def evaluate(self, anim: AnimDef | str | None, t: float = 0.0) -> RigPose:
        """Pose at time ``t`` (frames) of ``anim`` (``None`` = rest pose)."""
        if isinstance(anim, str):
            anim = self.char.anims[anim]
        values: dict[tuple[str, str, str], list] = {}
        if anim is not None:
            prep = self._prepare(anim)
            L, loop = anim.frames, anim.loop
            for ch, keys in prep.pose_tracks.items():
                values.setdefault(ch, []).append(("pose", sample_track(keys, t, L, loop)))
            for ch, tr in anim.tracks.items():
                values.setdefault(ch, []).append(("track", sample_track(tr, t, L, loop)))
        # bones
        locals_ = []
        for b in self.bones:
            px, py = b.pos
            rot, skew = b.rot, b.skew
            sx, sy = b.scale
            for c in ("pos", "x", "y", "rot", "skew", "scale", "sx", "sy"):
                for _, v in values.get(("bone", b.name, c), ()):
                    if c == "pos":
                        px, py = px + v[0], py + v[1]
                    elif c == "x":
                        px += v
                    elif c == "y":
                        py += v
                    elif c == "rot":
                        rot += v
                    elif c == "skew":
                        skew += v
                    elif c == "scale":
                        sx, sy = sx * v[0], sy * v[1]
                    elif c == "sx":
                        sx *= v
                    else:
                        sy *= v
            locals_.append([(px, py), rot, skew, (sx, sy)])
        world = self._fk(locals_)
        if anim is None:
            enabled = {ik.name: True for ik in self.char.ik}
        else:
            enabled = anim.ik_enabled
        for ik in self.char.ik:
            if enabled.get(ik.name, True):
                world = self._solve_ik(ik, locals_, world)
        bone_world = {b.name: world[b.index] for b in self.bones}
        # global colour (target "*")
        g_mult = [1.0, 1.0, 1.0, 1.0]
        g_add = [0.0, 0.0, 0.0, 0.0]
        for c in ("alpha", "tint", "add"):
            for _, v in values.get(("slot", "*", c), ()):
                _colour_apply(c, v, g_mult, g_add)
        # slots
        states = []
        for s in self.char.slots:
            frame, visible, z = float(s.frame), s.visible, s.z
            for c in ("frame", "visible", "z"):
                layers = values.get(("slot", s.name, c))
                if layers:
                    v = next((v for src, v in layers if src == "track"), layers[0][1])
                    if c == "frame":
                        frame = v
                    elif c == "visible":
                        visible = v
                    else:
                        z = v
            if not visible:
                continue
            mult = [s.tint[0], s.tint[1], s.tint[2], s.alpha]
            add = list(s.add)
            for c in ("alpha", "tint", "add"):
                for _, v in values.get(("slot", s.name, c), ()):
                    _colour_apply(c, v, mult, add)
            # compose slot colour then global colour (Flash: out = (in*m1+a1)*m2+a2)
            m = tuple(m1 * m2 for m1, m2 in zip(mult, g_mult))
            a = tuple(a1 * m2 + a2 for a1, m2, a2 in zip(add, g_mult, g_add))
            if m[3] <= 0 and a[3] <= 0:
                continue
            nframes = len(self.char.parts[s.part].frames)
            fi = int(min(max(math.floor(frame + 1e-9), 0), nframes - 1))
            M = mul(bone_world[s.bone], local_matrix(s.pos, s.rot, 0.0, s.scale))
            states.append(SlotState(s.name, s.part, fi, z, s.index, M, m, a))
        states.sort(key=lambda st: (st.z, st.index))          # back to front
        states.reverse()                                       # element 0 = front
        return RigPose(bone_world, states, t)


def _wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def invert(m: Affine) -> Affine:
    a, b, c, d, tx, ty = m
    det_ = a * d - b * c
    if abs(det_) < 1e-12:
        raise ValueError("matrix is not invertible (zero scale)")
    ia, ib, ic, id_ = d / det_, -b / det_, -c / det_, a / det_
    return (ia, ib, ic, id_, -(ia * tx + ic * ty), -(ib * tx + id_ * ty))


def pose_anim(char: Character, pose: str) -> AnimDef:
    """A one-frame anim that keys ``pose`` (``"rest"`` or a pose name): evaluate a pose on its own."""
    if pose != "rest" and pose not in char.poses:
        raise KeyError(f"no pose {pose!r}; have {['rest'] + list(char.poses)}")
    a = AnimDef(f"__pose__{pose}", 1, pose_keys=[Key(0.0, pose)])
    a.ik_enabled = {ik.name: True for ik in char.ik}
    return a


def solve_local_delta(char: Character, pose: RigPose, bone: str, x: float, y: float,
                      rot: float | None = None) -> dict:
    """Pose/track values that put ``bone``'s origin at world ``(x, y)`` (rig units) and, if given,
    its local +x axis at world angle ``rot`` (degrees, + = clockwise), given the parent's placement in
    ``pose``.  Returns ``{"pos": [dx, dy], "rot": drot}``: DELTAS from the bone's rest values, i.e.
    exactly what to write in a pose.  Typical use: a prop that leaves the hand (the weapon helper
    bone), a hand or foot that must touch something.  Caveats: other keyed values on the same bone
    add on top; bones driven by IK are overridden; ``drot`` +-360 changes the swing direction (9.3)."""
    b = char.bone(bone)
    parent = IDENTITY if b.parent is None else pose.bones[b.parent]
    inv = invert(parent)
    lx, ly = apply(inv, x, y)
    out = {"pos": [lx - b.pos[0], ly - b.pos[1]]}
    if rot is not None:
        r = math.radians(rot)
        dx, dy = inv[0] * math.cos(r) + inv[2] * math.sin(r), inv[1] * math.cos(r) + inv[3] * math.sin(r)
        out["rot"] = math.degrees(_wrap(math.atan2(dy, dx) - math.radians(b.rot)))
    return out


def _colour_apply(channel: str, v, mult: list, add: list) -> None:
    if channel == "alpha":
        mult[3] *= v
    elif channel == "tint":
        for i in range(3):
            mult[i] *= v[i]
    else:
        for i in range(4):
            add[i] += v[i]


# --------------------------------------------------------------------------
# baking
# --------------------------------------------------------------------------
def element_matrix(char: Character, m: Affine) -> tuple[float, ...]:
    s = char.scale
    return (m[0], m[1], m[2], m[3], m[4] * s, m[5] * s)


def bake_anim(rig: Rig, anim: AnimDef, blank: set[tuple[str, int]] | None = None) -> Anim:
    """All frames of ``anim`` as one :class:`Anim` (segments are sliced by :func:`bake_anims`)."""
    char = rig.char
    back_first = char.export.get("element_order", "front_first") == "back_first"
    frames = []
    for k in range(anim.frames):
        pose = rig.evaluate(anim, float(k))
        els = []
        for st in pose.slots:                     # front to back
            if blank and (st.part, st.frame) in blank:
                continue
            els.append(Element(st.part, st.frame, st.name, element_matrix(char, st.matrix),
                               tuple(st.mult), tuple(st.add)))
        if back_first:
            els.reverse()                         # tz stays None -> written as the new index
        frames.append(AnimFrame(els))
    looping = 1 if (anim.loop and char.export.get("write_loop_flag")) else 0
    return Anim(anim.name, frames, char.export.get("root_symbol", "character"), float(anim.fps), looping)


def bake_anims(char: Character, rig: Rig | None = None,
               blank: set[tuple[str, int]] | None = None) -> AnimFile:
    """Bake every anim (segments and aliases included) of ``char`` into an :class:`AnimFile`.
    ``blank`` = (part, frame) keys whose build frame is blank; their elements are omitted."""
    rig = rig or Rig(char)
    out = []
    for a in char.anims.values():
        baked = bake_anim(rig, a, blank)
        for name, start, end, seg in a.exported():
            loop = seg.loop if seg is not None else a.loop
            looping = 1 if (loop and char.export.get("write_loop_flag")) else 0
            frames = baked.frames[start:end]
            out.append(Anim(name, frames, baked.root_symbol, baked.frame_rate, looping))
            for alias in (seg.aliases if seg is not None else a.aliases):
                out.append(Anim(alias, [AnimFrame(list(f.elements)) for f in frames],
                                baked.root_symbol, baked.frame_rate, looping))
    return AnimFile(out)


def anim_metadata(char: Character) -> dict[str, Any]:
    """Data the format cannot carry (events, sound cues, FX spawns, loop intent, segments), for the
    mod's Lua.  Event frames are 0-based frames of the EXPORTED anim (rebased for segments).
    See AUTHORING.md 9.4 and 14."""
    anims = {}
    for a in char.anims.values():
        for name, start, end, seg in a.exported():
            ev: dict[str, list[int]] = {}
            sfx: dict[str, list[int]] = {}
            for f, n in a.events:
                if start <= f < end:
                    (sfx if n.startswith("sfx_") else ev).setdefault(n, []).append(f - start)
            spawn = [{"frame": f - start, "bank": b, "anim": an, "place": pl}
                     for f, b, an, pl in a.spawns if start <= f < end]
            n_frames = end - start
            loop = seg.loop if seg is not None else a.loop
            info = {"frames": n_frames, "fps": a.fps, "seconds": round(n_frames / a.fps, 4),
                    "loop": loop, "events": ev}
            if sfx:
                info["sounds"] = sfx
            if spawn:
                info["spawn"] = spawn
            if seg is not None:
                info["segment_of"] = a.name
                info["source_frames"] = [start, end]
            anims[name] = info
            for al in (seg.aliases if seg is not None else a.aliases):
                anims[al] = {**info, "alias_of": name}
    meta = {"format": "griftanim.anim_meta/1", "character": char.id, "build_name": char.build_name,
            "element_order": char.export.get("element_order", "front_first"), "anims": anims}
    if char.sounds:
        meta["sound_events"] = dict(char.sounds)
    if char.fight:
        meta["fight_data"] = dict(char.fight)
    return meta
