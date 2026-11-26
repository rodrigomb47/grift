"""Character source format: a directory of text files an AI (or a person) can author.

Layout (full manual: docs/pipeline/AUTHORING.md)::

    characters/<id>/
        character.json      rig: parts, bones, slots, poses, ik, settings (JSON; // comments
                            and trailing commas allowed - "JSONC")
        anims/*.json        optional: more anims (and poses), one anim per file or {"anims": {...}}
        parts/*.svg|png     art, one file per part frame or SVG sheets addressed as file.svg#id
        preview/            written by ``griftanim pack``: GIFs, contact sheets, checks

Coordinate conventions (identical to SVG and to the engine):

* rig units = SVG user units of the art files; ``scale`` converts rig units to build units;
* +x right, **+y down**; rotation in degrees, **positive = clockwise on screen** (SVG ``rotate``);
* the character faces screen-right, origin (0, 0) = on the ground between the feet;
* bone channels in anims are **deltas from the rest pose** (positions/rotations add,
  scales multiply).

This module only parses and validates; :mod:`griftanim.bake` evaluates the rig and
:mod:`griftanim.atlas` rasterises the parts.
"""
from __future__ import annotations

import difflib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .easing import LINEAR, STEP, Easing, EasingError, parse_easing

__all__ = ["CharacterError", "Character", "Part", "PartFrame", "Bone", "Slot", "IKConstraint",
           "Key", "Track", "AnimDef", "Segment", "load_character", "SOUND_CUES", "FIGHT_KEYS", "parse_jsonc", "find_character_file",
           "BONE_CHANNELS", "SLOT_CHANNELS", "CHARACTER_FILES", "NAME_RE"]

CHARACTER_FILES = ("character.json", "character.jsonc")
FORMAT_ID = "griftanim.character/1"

NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")          # exported names: lower snake_case
ID_RE = re.compile(r"^[a-z0-9_]+$")
FRAME_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")

#: bone channel -> value kind.  Deltas from rest: pos/x/y/rot/skew add, scale/sx/sy multiply.
BONE_CHANNELS = {"pos": "vec2", "x": "num", "y": "num", "rot": "num", "skew": "num",
                 "scale": "scale", "sx": "num", "sy": "num"}
#: slot channel -> value kind.  frame/visible/z are discrete (step); alpha/tint multiply, add adds.
SLOT_CHANNELS = {"frame": "frame", "visible": "bool", "z": "num", "alpha": "num",
                 "tint": "rgb", "add": "rgba"}
#: channels allowed on the "*" target (applied to every slot on top of its own value)
ALL_SLOTS_CHANNELS = {"alpha", "tint", "add"}
DISCRETE_CHANNELS = {"frame", "visible", "z"}
PIVOT_KEYWORDS = {"center": (0.5, 0.5), "centre": (0.5, 0.5), "top": (0.5, 0.0),
                  "bottom": (0.5, 1.0), "left": (0.0, 0.5), "right": (1.0, 0.5),
                  "top_left": (0.0, 0.0), "top_right": (1.0, 0.0),
                  "bottom_left": (0.0, 1.0), "bottom_right": (1.0, 1.0)}


class CharacterError(ValueError):
    """A problem in the character source; the message names the file and the JSON path."""


# --------------------------------------------------------------------------
# JSONC
# --------------------------------------------------------------------------
def _strip_comments(text: str) -> str:
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
        elif c == "/" and text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        elif c == "/" and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise ValueError("unterminated /* comment")
            out.append("\n" * text.count("\n", i, j))      # keep line numbers
            i = j + 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _strip_trailing_commas(text: str) -> str:
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
        elif c == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "]}":
                i += 1
                continue
        out.append(c)
        i += 1
    return "".join(out)


def _no_duplicates(pairs):
    d: dict = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f"duplicate key {k!r}")
        d[k] = v
    return d


def parse_jsonc(text: str, filename: str = "<string>") -> Any:
    """JSON plus ``//`` and ``/* */`` comments and trailing commas.  Duplicate keys are errors."""
    try:
        clean = _strip_trailing_commas(_strip_comments(text))
        return json.loads(clean, object_pairs_hook=_no_duplicates)
    except json.JSONDecodeError as exc:
        raise CharacterError(f"{filename}: line {exc.lineno} column {exc.colno}: {exc.msg}") from None
    except ValueError as exc:
        raise CharacterError(f"{filename}: {exc}") from None


# --------------------------------------------------------------------------
# validation helpers
# --------------------------------------------------------------------------
class _Ctx:
    """Error context: file + JSON path."""

    def __init__(self, file: str, path: str = ""):
        self.file, self.path = file, path

    def __truediv__(self, key) -> "_Ctx":
        if isinstance(key, int):
            return _Ctx(self.file, f"{self.path}[{key}]")
        return _Ctx(self.file, f"{self.path}.{key}" if self.path else str(key))

    def error(self, msg: str) -> CharacterError:
        where = f"{self.file}: {self.path}" if self.path else self.file
        return CharacterError(f"{where}: {msg}")


def _suggest(word: str, options) -> str:
    near = difflib.get_close_matches(str(word), [str(o) for o in options], n=3, cutoff=0.5)
    return f" (did you mean {', '.join(near)}?)" if near else ""


def _check_keys(d: dict, allowed: set[str], ctx: _Ctx) -> None:
    if not isinstance(d, dict):
        raise ctx.error(f"expected an object, got {type(d).__name__}")
    for k in d:
        if k not in allowed and not k.startswith("_") and k != "notes":
            raise ctx.error(f"unknown key {k!r}{_suggest(k, allowed)}; allowed: {', '.join(sorted(allowed))}")


def _num(v, ctx: _Ctx, lo: float | None = None, hi: float | None = None) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ctx.error(f"expected a number, got {v!r}")
    if lo is not None and v < lo:
        raise ctx.error(f"must be >= {lo}, got {v}")
    if hi is not None and v > hi:
        raise ctx.error(f"must be <= {hi}, got {v}")
    return float(v)


def _vec(v, n: int, ctx: _Ctx) -> tuple[float, ...]:
    if not isinstance(v, (list, tuple)) or len(v) != n:
        raise ctx.error(f"expected a list of {n} numbers, got {v!r}")
    return tuple(_num(x, ctx / i) for i, x in enumerate(v))


def _scale(v, ctx: _Ctx) -> tuple[float, float]:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = _num(v, ctx)
        return (s, s)
    return _vec(v, 2, ctx)


def _bool(v, ctx: _Ctx) -> bool:
    if not isinstance(v, bool):
        raise ctx.error(f"expected true or false, got {v!r}")
    return v


def _name(v, ctx: _Ctx, what: str, regex=NAME_RE) -> str:
    if not isinstance(v, str) or not regex.match(v):
        raise ctx.error(f"{what} {v!r} must match {regex.pattern} (lower-case snake_case)")
    return v


def _hex_colour(s: str, ctx: _Ctx) -> tuple[float, ...]:
    m = re.fullmatch(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})", s.strip())
    if not m:
        raise ctx.error(f"colour {s!r} must be #rrggbb or #rrggbbaa")
    h = m.group(1)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in range(0, len(h), 2))


def _rgb(v, ctx: _Ctx) -> tuple[float, float, float]:
    if isinstance(v, str):
        c = _hex_colour(v, ctx)
        if len(c) != 3:
            raise ctx.error("tint takes #rrggbb (use alpha for transparency)")
        return c
    return _vec(v, 3, ctx)


def _rgba(v, ctx: _Ctx) -> tuple[float, float, float, float]:
    if isinstance(v, str):
        c = _hex_colour(v, ctx)
        return c if len(c) == 4 else c + (0.0,)
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return _vec(v, 3, ctx) + (0.0,)
    return _vec(v, 4, ctx)


# --------------------------------------------------------------------------
# model
# --------------------------------------------------------------------------
@dataclass
class PartFrame:
    """One drawing of a part (a frame of the build symbol)."""
    name: str
    src: Path | None = None                 # None = blank frame
    element_id: str | None = None           # "file.svg#id": render only that element
    pivot: tuple[float, float] | str = "center"   # file units, or a keyword (content bounds)
    units: float = 1.0                      # rig units per file unit
    texture_scale: float | None = None      # atlas texels per build unit (None = character default)
    blank: bool = False

    @property
    def src_label(self) -> str:
        if self.blank:
            return "(blank)"
        return f"{self.src.name}#{self.element_id}" if self.element_id else self.src.name


@dataclass
class Part:
    """A build symbol: named art with one or more frames (variants / flipbook frames)."""
    name: str
    frames: list[PartFrame]
    channel: str = ""                       # build colour channel (e.g. "glow"; INFERRED meaning)
    grain: float | None = None              # paper-grain override (None = atlas "grain"; 0 = off)
    #: art drawn in fighter space with the pivot at the fighter's origin (FX smears): the pivot is
    #: legitimately far from the drawing, so the far-pivot warning is skipped
    fighter_space: bool = False

    def frame_index(self, ref, ctx: _Ctx | None = None) -> int:
        if isinstance(ref, bool):
            ref = None
        if isinstance(ref, int):
            if 0 <= ref < len(self.frames):
                return ref
        elif isinstance(ref, float) and ref.is_integer() and 0 <= ref < len(self.frames):
            return int(ref)
        elif isinstance(ref, str):
            for i, f in enumerate(self.frames):
                if f.name == ref:
                    return i
        names = [f.name for f in self.frames]
        msg = f"part {self.name!r} has no frame {ref!r}{_suggest(ref, names)}; frames: {names}"
        raise (ctx.error(msg) if ctx else CharacterError(msg))


@dataclass
class Bone:
    name: str
    parent: str | None = None
    pos: tuple[float, float] = (0.0, 0.0)
    rot: float = 0.0
    scale: tuple[float, float] = (1.0, 1.0)
    skew: float = 0.0
    index: int = 0


@dataclass
class Slot:
    """A drawn instance of a part attached to a bone.  ``name`` is the exported layer."""
    name: str
    bone: str
    part: str
    frame: int = 0
    z: float = 0.0
    pos: tuple[float, float] = (0.0, 0.0)   # part pivot position in bone space (rig units)
    rot: float = 0.0
    scale: tuple[float, float] = (1.0, 1.0)
    visible: bool = True
    alpha: float = 1.0
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0)
    add: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    index: int = 0


@dataclass
class IKConstraint:
    """Two-bone IK: rotates ``bones[0]`` and ``bones[1]`` so ``end``'s origin reaches ``target``'s."""
    name: str
    bones: tuple[str, str]
    end: str
    target: str
    bend: int | None = None                 # +1 clockwise, -1 counter-clockwise, None = from rest pose
    #: "target": the end bone's world rotation = target's world rotation + the end bone's own local
    #: rotation (planted feet stay level with their target); "chain": the end bone simply follows
    #: the solved lower bone (a hand following the forearm)
    end_rot: str = "target"


@dataclass
class Key:
    t: float
    value: Any
    ease: Easing = LINEAR


@dataclass
class Track:
    keys: list[Key]
    kind: str


@dataclass
class Segment:
    """A frame range ``[start, end)`` of an authored anim exported as its own anim (``X_pre`` /
    ``X`` / ``X_pst`` from one continuous action)."""
    name: str
    start: int
    end: int
    loop: bool = False
    aliases: list[str] = field(default_factory=list)

    @property
    def frames(self) -> int:
        return self.end - self.start


@dataclass
class AnimDef:
    name: str
    frames: int
    fps: float = 30.0
    loop: bool = False
    pose_keys: list[Key] = field(default_factory=list)                 # value = pose name
    tracks: dict[tuple[str, str, str], Track] = field(default_factory=dict)  # (kind, target, channel)
    events: list[tuple[int, str]] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    ik_enabled: dict[str, bool] = field(default_factory=dict)
    source: str = ""
    #: exported sub-ranges; when non-empty the anim itself is NOT exported under its own name
    #: (unless a segment carries that name)
    segments: list[Segment] = field(default_factory=list)
    #: named groups of tracks (e.g. "flash": the baked damage flash) that export settings can drop
    track_groups: dict[str, list[tuple[str, str, str]]] = field(default_factory=dict)
    #: frame ranges [start, end] where a planted foot may slide on purpose (QA skate check)
    allow_slide: list[tuple[int, int]] = field(default_factory=list)
    #: FX-bank anims to spawn: (frame, bank id, anim name, placement) - sidecar + composite previews.
    #: placement: "front" (over the fighter), "back" (behind it) or "target" (Lua puts it on the target)
    spawns: list[tuple[int, str, str, str]] = field(default_factory=list)

    def exported(self) -> list[tuple[str, int, int, "Segment | None"]]:
        """[(name, start, end, segment)] of every anim written for this definition (aliases not
        included)."""
        if not self.segments:
            return [(self.name, 0, self.frames, None)]
        return [(g.name, g.start, g.end, g) for g in self.segments]


@dataclass
class Character:
    root: Path
    id: str
    build_name: str
    scale: float = 1.0
    texture_scale: float = 1.0
    fps: float = 30.0
    facing: str = "right"
    profile: str | list = "none"
    atlas: dict = field(default_factory=dict)
    export: dict = field(default_factory=dict)
    fight: dict = field(default_factory=dict)            # fight_data sizing hints (INTEGRATION 4.3)
    sounds: dict = field(default_factory=dict)           # sound cue -> FMOD event path (or None)
    qa: dict = field(default_factory=dict)               # QA settings (qa.py)
    parts: dict[str, Part] = field(default_factory=dict)
    bones: list[Bone] = field(default_factory=list)          # parents before children
    slots: list[Slot] = field(default_factory=list)
    ik: list[IKConstraint] = field(default_factory=list)
    poses: dict[str, dict[tuple[str, str, str], Any]] = field(default_factory=dict)
    anims: dict[str, AnimDef] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)

    def bone(self, name: str) -> Bone:
        for b in self.bones:
            if b.name == name:
                return b
        raise KeyError(name)

    def slot(self, name: str) -> Slot:
        for s in self.slots:
            if s.name == name:
                return s
        raise KeyError(name)

    @property
    def bone_names(self) -> list[str]:
        return [b.name for b in self.bones]

    @property
    def slot_names(self) -> list[str]:
        return [s.name for s in self.slots]

    def export_names(self) -> list[str]:
        """Every anim name written to anim.bin (segments and aliases included)."""
        out = []
        for a in self.anims.values():
            if a.segments:
                for g in a.segments:
                    out.append(g.name)
                    out.extend(g.aliases)
            else:
                out.append(a.name)
                out.extend(a.aliases)
        return out

    def resolve_export(self, name: str) -> tuple["AnimDef", int, int] | None:
        """Exported name (anim, segment or alias) -> (anim definition, start frame, frame count)."""
        for a in self.anims.values():
            if a.segments:
                for g in a.segments:
                    if name == g.name or name in g.aliases:
                        return a, g.start, g.frames
            elif name == a.name or name in a.aliases:
                return a, 0, a.frames
        return None

    @property
    def profiles(self) -> list[str]:
        return list(self.profile) if isinstance(self.profile, (list, tuple)) else [self.profile]

    @property
    def element_order(self) -> str:
        return self.export.get("element_order", "front_first")


ATLAS_DEFAULTS = {"max_size": 4096, "pot": True, "pad": 4, "spacing": 0, "bleed": 0,
                  "supersample": 1, "alpha_threshold": 0, "square": False, "grain": 0.0}
EXPORT_DEFAULTS = {"write_loop_flag": False, "root_symbol": "character", "bbox_inset": "pad",
                   "element_order": "front_first", "disable_track_groups": [], "mips": 1}
PROFILES = ("none", "combat", "dialog", "boss_slide")
#: fight_data fields seen in mod Lua (INTEGRATION.md 4.3); units are the game's, not build units
FIGHT_KEYS = {"battle_scale": "num", "status_widget_dx": "num", "status_widget_dy": "num",
              "status_widget_head_dx": "num", "status_widget_head_dy": "num", "shadow_scale": "num",
              "shadow_symbol": "str", "approach_distance": "num", "death_fade_delay": "num",
              "death_fade_time": "num", "scale_adjust": "num", "character_offset": "vec2"}
#: standard sound-cue event names (AUTHORING.md 9.4); any event starting with "sfx_" is a sound cue
SOUND_CUES = ("sfx_whoosh", "sfx_impact", "sfx_step", "sfx_cloth", "sfx_land", "sfx_draw", "sfx_sheathe",
              "sfx_vocal_effort", "sfx_vocal_hurt", "sfx_vocal_death", "sfx_magic")
QA_KEYS = {"disable", "figure_height", "head_slot", "feet", "head_height", "materials"}


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------
def find_character_file(path) -> Path | None:
    p = Path(path)
    if p.is_file() and p.name in CHARACTER_FILES:
        return p
    if p.is_dir():
        for n in CHARACTER_FILES:
            if (p / n).is_file():
                return p / n
    return None


def _read(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CharacterError(f"{path}: cannot read: {exc}") from None
    return parse_jsonc(text, str(path))


def _parse_src(v, root: Path, ctx: _Ctx) -> tuple[Path, str | None]:
    if not isinstance(v, str) or not v:
        raise ctx.error(f"src must be a file path string, got {v!r}")
    file, _, eid = v.partition("#")
    p = (root / file).resolve()
    if not p.is_file():
        raise ctx.error(f"file not found: {file} (relative to {root})")
    ext = p.suffix.lower()
    if ext not in (".svg", ".png"):
        raise ctx.error(f"unsupported art file type {ext!r} (use .svg or .png)")
    if eid and ext != ".svg":
        raise ctx.error("'#id' selection only works for SVG files")
    return p, (eid or None)


def _parse_pivot(v, ctx: _Ctx):
    if isinstance(v, str):
        if v not in PIVOT_KEYWORDS:
            raise ctx.error(f"pivot keyword {v!r}{_suggest(v, PIVOT_KEYWORDS)}; "
                            f"use [x, y] in file units or one of {', '.join(PIVOT_KEYWORDS)}")
        return v
    return _vec(v, 2, ctx)


_FRAME_KEYS = {"name", "src", "pivot", "units", "texture_scale", "blank"}
_PART_KEYS = {"src", "pivot", "units", "texture_scale", "frames", "channel", "grain", "fighter_space"}


def _parse_part(name: str, d, root: Path, ctx: _Ctx) -> Part:
    if isinstance(d, str):
        d = {"src": d}
    _check_keys(d, _PART_KEYS, ctx)
    defaults = {k: d[k] for k in ("src", "pivot", "units", "texture_scale") if k in d}
    raw_frames = d.get("frames")
    if raw_frames is None:
        if "src" not in d:
            raise ctx.error("part needs 'src' or 'frames'")
        raw_frames = [{}]
    items: list[tuple[str | None, Any, _Ctx]] = []
    if isinstance(raw_frames, dict):
        items = [(k, v, ctx / "frames" / k) for k, v in raw_frames.items()]
    elif isinstance(raw_frames, list):
        items = [(None, v, ctx / "frames" / i) for i, v in enumerate(raw_frames)]
    else:
        raise (ctx / "frames").error("frames must be a list or an object")
    if not items:
        raise (ctx / "frames").error("needs at least one frame")
    frames: list[PartFrame] = []
    for i, (fname, fd, fctx) in enumerate(items):
        if isinstance(fd, str):
            fd = {"src": fd}
        if fd is None:
            fd = {"blank": True}
        _check_keys(fd, _FRAME_KEYS, fctx)
        nm = fd.get("name", fname if fname is not None else str(i))
        if fname is not None and "name" in fd and fd["name"] != fname:
            raise fctx.error("frame 'name' differs from its key")
        nm = _name(str(nm), fctx / "name", "frame name", FRAME_NAME_RE)
        if any(f.name == nm for f in frames):
            raise fctx.error(f"duplicate frame name {nm!r}")
        merged = {**defaults, **fd}
        blank = _bool(fd.get("blank", False), fctx / "blank")
        if blank:
            frames.append(PartFrame(nm, blank=True))
            continue
        if "src" not in merged:
            raise fctx.error("frame needs 'src' (or 'blank': true)")
        src, eid = _parse_src(merged["src"], root, fctx / "src")
        frames.append(PartFrame(
            nm, src, eid, _parse_pivot(merged.get("pivot", "center"), fctx / "pivot"),
            _num(merged.get("units", 1.0), fctx / "units", lo=1e-6),
            None if merged.get("texture_scale") is None else
            _num(merged["texture_scale"], fctx / "texture_scale", lo=1e-3, hi=16)))
    channel = d.get("channel", "")
    if channel:
        channel = _name(channel, ctx / "channel", "colour channel")
    grain = None if d.get("grain") is None else _num(d["grain"], ctx / "grain", lo=0, hi=32)
    fs = _bool(d.get("fighter_space", False), ctx / "fighter_space")
    return Part(name, frames, channel, grain, fs)


_BONE_KEYS = {"name", "parent", "pos", "rot", "scale", "skew"}
_SLOT_KEYS = {"name", "bone", "part", "frame", "z", "pos", "rot", "scale", "visible", "alpha",
              "tint", "add"}
_IK_KEYS = {"name", "bones", "end", "target", "bend", "end_rot"}


def _named_list(v, ctx: _Ctx, what: str) -> list[tuple[dict, _Ctx]]:
    """Accept a list of {"name": ...} objects or an object {name: {...}}."""
    out = []
    if isinstance(v, dict):
        for k, d in v.items():
            if d is None:
                d = {}
            if not isinstance(d, dict):
                raise (ctx / k).error(f"{what} must be an object")
            if "name" in d and d["name"] != k:
                raise (ctx / k).error(f"{what} 'name' differs from its key")
            out.append(({**d, "name": k}, ctx / k))
    elif isinstance(v, list):
        for i, d in enumerate(v):
            if isinstance(d, str):
                d = {"name": d}
            if not isinstance(d, dict) or "name" not in d:
                raise (ctx / i).error(f"{what} must be an object with a 'name'")
            out.append((d, ctx / i))
    else:
        raise ctx.error(f"{what}s must be a list or an object")
    return out


def _parse_bones(v, ctx: _Ctx) -> list[Bone]:
    bones: dict[str, Bone] = {}
    for d, bctx in _named_list(v, ctx, "bone"):
        _check_keys(d, _BONE_KEYS, bctx)
        nm = _name(d["name"], bctx / "name", "bone name")
        if nm in bones:
            raise bctx.error(f"duplicate bone {nm!r}")
        parent = d.get("parent")
        if parent is not None and not isinstance(parent, str):
            raise (bctx / "parent").error("parent must be a bone name or null")
        bones[nm] = Bone(nm, parent, _vec(d.get("pos", (0, 0)), 2, bctx / "pos"),
                         _num(d.get("rot", 0), bctx / "rot"), _scale(d.get("scale", 1), bctx / "scale"),
                         _num(d.get("skew", 0), bctx / "skew", -89, 89))
    if not bones:
        raise ctx.error("at least one bone is required (e.g. {\"name\": \"root\"})")
    for b in bones.values():
        if b.parent is not None and b.parent not in bones:
            raise (ctx / b.name).error(f"unknown parent {b.parent!r}{_suggest(b.parent, bones)}")
    # topological order (parents first), stable w.r.t. declaration order
    order: list[Bone] = []
    state: dict[str, int] = {}

    def visit(b: Bone, chain: list[str]):
        st = state.get(b.name)
        if st == 2:
            return
        if st == 1:
            raise ctx.error(f"bone hierarchy has a cycle: {' -> '.join(chain + [b.name])}")
        state[b.name] = 1
        if b.parent is not None:
            visit(bones[b.parent], chain + [b.name])
        state[b.name] = 2
        order.append(b)

    for b in bones.values():
        visit(b, [])
    for i, b in enumerate(order):
        b.index = i
    return order


def _parse_slots(v, char: Character, ctx: _Ctx) -> list[Slot]:
    slots: list[Slot] = []
    bones = set(char.bone_names)
    for i, (d, sctx) in enumerate(_named_list(v, ctx, "slot")):
        _check_keys(d, _SLOT_KEYS, sctx)
        nm = _name(d["name"], sctx / "name", "slot name")
        if any(s.name == nm for s in slots):
            raise sctx.error(f"duplicate slot {nm!r}")
        bone = d.get("bone", nm)
        if bone not in bones:
            raise (sctx / "bone").error(f"unknown bone {bone!r}{_suggest(bone, bones)}"
                                        + ("" if "bone" in d else " (defaults to the slot name)"))
        part = d.get("part", nm)
        if part not in char.parts:
            raise (sctx / "part").error(f"unknown part {part!r}{_suggest(part, char.parts)}"
                                        + ("" if "part" in d else " (defaults to the slot name)"))
        p = char.parts[part]
        slots.append(Slot(
            nm, bone, part, p.frame_index(d.get("frame", 0), sctx / "frame"),
            _num(d.get("z", 0), sctx / "z"), _vec(d.get("pos", (0, 0)), 2, sctx / "pos"),
            _num(d.get("rot", 0), sctx / "rot"), _scale(d.get("scale", 1), sctx / "scale"),
            _bool(d.get("visible", True), sctx / "visible"),
            _num(d.get("alpha", 1), sctx / "alpha", 0, 1), _rgb(d.get("tint", (1, 1, 1)), sctx / "tint"),
            _rgba(d.get("add", (0, 0, 0, 0)), sctx / "add"), i))
    if not slots:
        raise ctx.error("at least one slot is required")
    return slots


def _descendants(char: Character, name: str) -> set[str]:
    out = {name}
    for b in char.bones:                    # parents come first
        if b.parent in out:
            out.add(b.name)
    return out


def _parse_ik(v, char: Character, ctx: _Ctx) -> list[IKConstraint]:
    out: list[IKConstraint] = []
    bones = {b.name: b for b in char.bones}
    for d, ictx in _named_list(v, ctx, "ik constraint"):
        _check_keys(d, _IK_KEYS, ictx)
        nm = _name(d["name"], ictx / "name", "ik name")
        if any(c.name == nm for c in out):
            raise ictx.error(f"duplicate ik constraint {nm!r}")
        chain = d.get("bones")
        if not isinstance(chain, list) or len(chain) != 2 or not all(isinstance(x, str) for x in chain):
            raise (ictx / "bones").error("bones must be [upper, lower], e.g. [\"thigh_r\", \"shin_r\"]")
        for j, b in enumerate(chain + [d.get("end"), d.get("target")]):
            if b not in bones:
                key = ["bones", "bones", "end", "target"][j]
                raise (ictx / key).error(f"unknown bone {b!r}{_suggest(b, bones)}")
        a, b = chain
        end, target = d["end"], d["target"]
        if bones[b].parent != a:
            raise (ictx / "bones").error(f"{b!r} must be a child of {a!r}")
        if bones[end].parent != b:
            raise (ictx / "end").error(f"{end!r} must be a child of {b!r}")
        if target in _descendants(char, a):
            raise (ictx / "target").error(f"target {target!r} must not be inside the chain it drives")
        bend = d.get("bend", "auto")
        if bend == "auto":
            bend_v = None
        elif bend in (1, -1):
            bend_v = int(bend)
        else:
            raise (ictx / "bend").error("bend must be \"auto\", 1 (clockwise) or -1 (counter-clockwise)")
        end_rot = d.get("end_rot", "target")
        if end_rot not in ("target", "chain"):
            raise (ictx / "end_rot").error("end_rot must be \"target\" or \"chain\"")
        out.append(IKConstraint(nm, (a, b), end, target, bend_v, end_rot))
    return out


def _resolve_channel(char: Character, target: str, channel: str, ctx: _Ctx) -> tuple[str, str]:
    """-> (kind, value-kind) where kind is 'bone' or 'slot'."""
    if target == "*":
        if channel not in ALL_SLOTS_CHANNELS:
            raise ctx.error(f"target '*' (all slots) only takes {sorted(ALL_SLOTS_CHANNELS)}")
        return "slot", SLOT_CHANNELS[channel]
    is_bone, is_slot = target in char.bone_names, target in char.slot_names
    if not (is_bone or is_slot):
        raise ctx.error(f"unknown bone or slot {target!r}"
                        f"{_suggest(target, char.bone_names + char.slot_names)}")
    if channel in BONE_CHANNELS:
        if not is_bone:
            raise ctx.error(f"{target!r} is a slot; channel {channel!r} is a bone channel "
                            f"(slot channels: {', '.join(SLOT_CHANNELS)})")
        return "bone", BONE_CHANNELS[channel]
    if channel in SLOT_CHANNELS:
        if not is_slot:
            raise ctx.error(f"{target!r} is a bone; channel {channel!r} is a slot channel "
                            f"(bone channels: {', '.join(BONE_CHANNELS)})")
        return "slot", SLOT_CHANNELS[channel]
    raise ctx.error(f"unknown channel {channel!r}"
                    f"{_suggest(channel, list(BONE_CHANNELS) + list(SLOT_CHANNELS))}; bone channels: "
                    f"{', '.join(BONE_CHANNELS)}; slot channels: {', '.join(SLOT_CHANNELS)}")


def _parse_value(char: Character, kind: str, target: str, channel: str, vk: str, v, ctx: _Ctx):
    if vk == "num":
        return _num(v, ctx)
    if vk == "vec2":
        return _vec(v, 2, ctx)
    if vk == "scale":
        return _scale(v, ctx)
    if vk == "bool":
        return _bool(v, ctx)
    if vk == "rgb":
        return _rgb(v, ctx)
    if vk == "rgba":
        return _rgba(v, ctx)
    if vk == "frame":
        part = char.parts[char.slot(target).part]
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(part.frame_index(int(v), ctx)) if float(v).is_integer() else \
                _num(v, ctx, 0, len(part.frames) - 1)
        return float(part.frame_index(v, ctx))
    raise AssertionError(vk)


def _parse_channels(char: Character, d, ctx: _Ctx) -> dict[tuple[str, str, str], dict]:
    """{target: {channel: X}} -> {(kind, target, channel): (X, value-kind, ctx)}."""
    if not isinstance(d, dict):
        raise ctx.error("expected an object {bone_or_slot: {channel: ...}}")
    out = {}
    for target, chans in d.items():
        tctx = ctx / target
        if not isinstance(chans, dict):
            raise tctx.error("expected an object {channel: ...}")
        has_pos = "pos" in chans
        for ch, x in chans.items():
            cctx = tctx / ch
            if has_pos and ch in ("x", "y"):
                raise cctx.error("use either 'pos' or 'x'/'y' on one bone, not both")
            kind, vk = _resolve_channel(char, target, ch, cctx)
            out[(kind, target, ch)] = (x, vk, cctx)
    return out


def _parse_key(raw, ctx: _Ctx, default_ease: Easing, vfn, discrete: bool) -> Key:
    if isinstance(raw, dict):
        _check_keys(raw, {"t", "v", "ease"}, ctx)
        if "t" not in raw or "v" not in raw:
            raise ctx.error("key object needs 't' and 'v'")
        t, v, e = raw["t"], raw["v"], raw.get("ease")
    elif isinstance(raw, list) and len(raw) in (2, 3):
        t, v = raw[0], raw[1]
        e = raw[2] if len(raw) == 3 else None
    else:
        raise ctx.error(f"key must be [frame, value], [frame, value, ease] or "
                        f"{{\"t\", \"v\", \"ease\"}}; got {raw!r}")
    t = _num(t, ctx / 0, lo=0)
    try:
        ease = parse_easing(e, STEP if discrete else default_ease)
    except EasingError as exc:
        raise (ctx / 2).error(str(exc)) from None
    return Key(t, vfn(v, ctx / 1), ease)


def _parse_track(raw, ctx: _Ctx, vk: str, default_ease: Easing, vfn) -> Track:
    if not isinstance(raw, list) or not raw or not all(isinstance(k, (list, dict)) for k in raw):
        raise ctx.error("a track is a non-empty list of keys, e.g. [[0, 0], [10, 25, \"inout\"]]")
    discrete = vk in ("bool",)
    keys = [_parse_key(k, ctx / i, default_ease, vfn, discrete) for i, k in enumerate(raw)]
    for i in range(1, len(keys)):
        if keys[i].t <= keys[i - 1].t:
            raise (ctx / i).error(f"key times must increase (frame {keys[i].t} after {keys[i - 1].t})")
    return Track(keys, vk)


_ANIM_KEYS = {"frames", "fps", "loop", "ease", "poses", "tracks", "events", "aliases", "ik",
              "segments", "track_groups", "allow_slide", "spawn"}


def _parse_segments(char: Character, a: AnimDef, raw, ctx: _Ctx) -> list[Segment]:
    if not isinstance(raw, dict) or not raw:
        raise ctx.error("segments must be an object {name: [start, end]} (end exclusive), e.g. "
                        "{\"attack_pre\": [0, 11], \"attack\": [11, 20], \"attack_pst\": [20, 36]}")
    out: list[Segment] = []
    for nm, v in raw.items():
        sctx = ctx / nm
        _name(nm, sctx, "segment name")
        loop, aliases = False, []
        if isinstance(v, dict):
            _check_keys(v, {"range", "loop", "aliases"}, sctx)
            if "range" not in v:
                raise sctx.error("segment object needs 'range': [start, end]")
            loop = _bool(v.get("loop", False), sctx / "loop")
            al = v.get("aliases", [])
            if not isinstance(al, list):
                raise (sctx / "aliases").error("aliases must be a list of anim names")
            aliases = [_name(x, sctx / "aliases" / i, "alias") for i, x in enumerate(al)]
            v = v["range"]
        s0, s1 = _vec(v, 2, sctx)
        if not (float(s0).is_integer() and float(s1).is_integer()):
            raise sctx.error("segment frames must be whole numbers")
        s0, s1 = int(s0), int(s1)
        if not (0 <= s0 < s1 <= a.frames):
            raise sctx.error(f"segment range [{s0}, {s1}) must satisfy 0 <= start < end <= frames ({a.frames})")
        out.append(Segment(nm, s0, s1, loop, aliases))
    out.sort(key=lambda g: g.start)
    parts = [g for g in out if not (g.start == 0 and g.end == a.frames)]   # a whole-anim segment may overlap
    for g0, g1 in zip(parts, parts[1:]):
        if g1.start < g0.end:
            char.warnings.append(f"{a.source}: anim {a.name!r}: segments {g0.name!r} and {g1.name!r} overlap")
    return out


def _parse_anim(char: Character, name: str, d, ctx: _Ctx, source: str) -> AnimDef:
    _check_keys(d, _ANIM_KEYS, ctx)
    try:
        default_ease = parse_easing(d.get("ease"), LINEAR)
    except EasingError as exc:
        raise (ctx / "ease").error(str(exc)) from None
    loop = _bool(d.get("loop", False), ctx / "loop")
    fps = _num(d.get("fps", char.fps), ctx / "fps", lo=1, hi=240)
    a = AnimDef(name, 0, fps, loop, source=source)
    # pose keys
    pk = d.get("poses", [])
    if not isinstance(pk, list):
        raise (ctx / "poses").error("anim 'poses' is a list of [frame, pose_name, ease?] keys")

    def pose_name(v, c):
        if not isinstance(v, str) or (v not in char.poses and v != "rest"):
            raise c.error(f"unknown pose {v!r}{_suggest(v, list(char.poses) + ['rest'])}")
        return v
    a.pose_keys = _parse_track(pk, ctx / "poses", "pose", default_ease, pose_name).keys if pk else []
    # explicit tracks
    for (kind, target, ch), (raw, vk, cctx) in _parse_channels(char, d.get("tracks", {}), ctx / "tracks").items():
        def vfn(v, c, kind=kind, target=target, ch=ch, vk=vk):
            return _parse_value(char, kind, target, ch, vk, v, c)
        tr = _parse_track(raw, cctx, vk, default_ease, vfn)
        if ch in DISCRETE_CHANNELS and ch != "frame":
            for k in tr.keys:
                k.ease = STEP
        if ch == "frame":
            for k, rk in zip(tr.keys, raw):
                has_ease = (isinstance(rk, list) and len(rk) == 3) or (isinstance(rk, dict) and "ease" in rk)
                if not has_ease:
                    k.ease = STEP
        a.tracks[(kind, target, ch)] = tr
    # length
    max_t = max([k.t for k in a.pose_keys] + [k.t for tr in a.tracks.values() for k in tr.keys], default=0)
    if "frames" in d:
        a.frames = int(_num(d["frames"], ctx / "frames", lo=1, hi=100000))
        if d["frames"] != a.frames:
            raise (ctx / "frames").error("frames must be a whole number")
    elif loop:
        raise (ctx / "frames").error("looping anims need an explicit 'frames' count (the loop period)")
    else:
        a.frames = int(math.floor(max_t)) + 1
    if max_t > a.frames:
        char.warnings.append(f"{source}: anim {name!r}: keys after the last frame ({max_t} > {a.frames}) are never shown")
    # events
    ev = d.get("events", [])
    ectx = ctx / "events"
    items: list[tuple[Any, Any, _Ctx]] = []
    if isinstance(ev, dict):
        for en, fr in ev.items():
            for j, f in enumerate(fr if isinstance(fr, list) else [fr]):
                items.append((f, en, ectx / en / j))
    elif isinstance(ev, list):
        for j, e in enumerate(ev):
            if not (isinstance(e, list) and len(e) == 2):
                raise (ectx / j).error("event must be [frame, \"name\"]")
            items.append((e[0], e[1], ectx / j))
    else:
        raise ectx.error("events must be {name: frame | [frames]} or [[frame, name], ...]")
    for f, en, c in items:
        if not isinstance(en, str) or not en:
            raise c.error("event name must be a non-empty string")
        fv = _num(f, c, 0, a.frames - 1)
        if not float(fv).is_integer():
            raise c.error("event frames must be whole numbers")
        a.events.append((int(fv), en))
    a.events.sort()
    # aliases
    al = d.get("aliases", [])
    if not isinstance(al, list):
        raise (ctx / "aliases").error("aliases must be a list of anim names")
    a.aliases = [_name(x, ctx / "aliases" / i, "alias") for i, x in enumerate(al)]
    # ik switches
    ik = d.get("ik", True)
    names = [c.name for c in char.ik]
    if isinstance(ik, bool):
        a.ik_enabled = {n: ik for n in names}
    elif isinstance(ik, dict):
        a.ik_enabled = {n: True for n in names}
        for k, v in ik.items():
            if k not in names:
                raise (ctx / "ik" / k).error(f"unknown ik constraint{_suggest(k, names)}")
            a.ik_enabled[k] = _bool(v, ctx / "ik" / k)
    else:
        raise (ctx / "ik").error("ik must be true/false or {constraint: true/false}")
    # track groups (and dropping the groups the export settings disable)
    tg = d.get("track_groups", {})
    if not isinstance(tg, dict):
        raise (ctx / "track_groups").error("track_groups must be {group: [\"target.channel\", ...]}")
    for gname, members in tg.items():
        gctx = ctx / "track_groups" / gname
        _name(gname, gctx, "track group name")
        if not isinstance(members, list):
            raise gctx.error("a track group is a list of \"target.channel\" strings")
        keys = []
        for i, m in enumerate(members):
            if not isinstance(m, str) or "." not in m:
                raise (gctx / i).error("expected \"target.channel\", e.g. \"*.add\" or \"sword.add\"")
            target, ch = m.rsplit(".", 1)
            key = next((k for k in a.tracks if k[1] == target and k[2] == ch), None)
            if key is None:
                raise (gctx / i).error(f"no track {m!r} in this anim")
            keys.append(key)
        a.track_groups[gname] = keys
    for gname in char.export.get("disable_track_groups", []):
        for key in a.track_groups.get(gname, []):
            a.tracks.pop(key, None)
    # QA: deliberate foot slides
    sl = d.get("allow_slide", [])
    if not isinstance(sl, list):
        raise (ctx / "allow_slide").error("allow_slide must be a list of [start, end] frame ranges")
    for i, r in enumerate(sl):
        x0, x1 = _vec(r, 2, ctx / "allow_slide" / i)
        a.allow_slide.append((int(x0), int(x1)))
    # FX spawns
    sp = d.get("spawn", [])
    if not isinstance(sp, list):
        raise (ctx / "spawn").error("spawn must be a list of [frame, \"fx_bank_id\", \"anim\"]")
    for i, r in enumerate(sp):
        c = ctx / "spawn" / i
        if not (isinstance(r, list) and len(r) in (3, 4) and isinstance(r[1], str) and isinstance(r[2], str)):
            raise c.error("spawn entry must be [frame, \"fx_bank_id\", \"anim\"] or [..., \"front\"|\"back\"|\"target\"]")
        place = r[3] if len(r) == 4 else "front"
        if place not in ("front", "back", "target"):
            raise (c / 3).error("placement must be \"front\", \"back\" or \"target\"")
        f = _num(r[0], c / 0, 0, a.frames - 1)
        a.spawns.append((int(f), _name(r[1], c / 1, "bank id", ID_RE), _name(r[2], c / 2, "fx anim name"), place))
    # segments
    if "segments" in d:
        if a.aliases:
            raise (ctx / "aliases").error("an anim with 'segments' is not exported under its own name: put "
                                          "aliases on the segments ({\"range\": [s, e], \"aliases\": [...]})")
        a.segments = _parse_segments(char, a, d["segments"], ctx / "segments")
    # loop seam check
    if loop:
        for (kind, target, ch), tr in a.tracks.items():
            k0 = next((k for k in tr.keys if k.t == 0), None)
            kn = next((k for k in tr.keys if k.t == a.frames), None)
            if k0 is not None and kn is not None and k0.value != kn.value:
                char.warnings.append(f"{source}: anim {name!r} track {target}.{ch}: key at frame 0 "
                                     f"({k0.value}) != key at the loop seam {a.frames} ({kn.value}): visible pop")
        if a.pose_keys:
            k0 = next((k for k in a.pose_keys if k.t == 0), None)
            kn = next((k for k in a.pose_keys if k.t == a.frames), None)
            if k0 is not None and kn is not None and k0.value != kn.value:
                char.warnings.append(f"{source}: anim {name!r}: pose at frame 0 ({k0.value}) != pose at "
                                     f"the loop seam {a.frames} ({kn.value}): visible pop")
    return a


def _parse_poses(char: Character, d, ctx: _Ctx, out: dict) -> None:
    if not isinstance(d, dict):
        raise ctx.error("poses must be an object {pose_name: {bone_or_slot: {channel: value}}}")
    raw = {}
    for pname, pd in d.items():
        pctx = ctx / pname
        _name(pname, pctx, "pose name")
        if pname == "rest":
            raise pctx.error("'rest' is the built-in rest pose and cannot be redefined")
        if pname in out or pname in raw:
            raise pctx.error(f"duplicate pose {pname!r}")
        if not isinstance(pd, dict):
            raise pctx.error("pose must be an object")
        raw[pname] = (pd, pctx)

    def resolve(pname, chain):
        if pname in out:
            return out[pname]
        if pname in chain:
            raise ctx.error(f"pose 'extends' cycle: {' -> '.join(chain + [pname])}")
        pd, pctx = raw[pname]
        vals: dict = {}
        base = pd.get("extends")
        if base is not None:
            if base not in raw and base not in out:
                raise (pctx / "extends").error(f"unknown pose {base!r}{_suggest(base, list(raw) + list(out))}")
            vals.update(resolve(base, chain + [pname]))
        body = {k: v for k, v in pd.items() if k != "extends" and not k.startswith("_") and k != "notes"}
        for (kind, target, ch), (x, vk, cctx) in _parse_channels(char, body, pctx).items():
            if kind == "slot" and target == "*":
                raise cctx.error("poses cannot use the '*' target; use an anim track")
            if ch in ("x", "y"):                        # normalise to pos
                cur = list(vals.get(("bone", target, "pos"), (0.0, 0.0)))
                cur[0 if ch == "x" else 1] = _num(x, cctx)
                vals[("bone", target, "pos")] = tuple(cur)
                continue
            vals[(kind, target, ch)] = _parse_value(char, kind, target, ch, vk, x, cctx)
        out[pname] = vals
        return vals

    for pname in raw:
        resolve(pname, [])


_CHAR_KEYS = {"format", "id", "build_name", "scale", "texture_scale", "fps", "facing",
              "profile", "atlas", "export", "parts", "bones", "slots", "ik", "poses", "anims",
              "anim_files", "description", "fight", "sounds", "qa"}


def load_character(path) -> Character:
    """Load and validate ``<dir>/character.json`` plus ``<dir>/anims/*.json``."""
    f = find_character_file(path)
    if f is None:
        raise CharacterError(f"{path}: no {' or '.join(CHARACTER_FILES)} found")
    root = f.parent
    d = _read(f)
    ctx = _Ctx(f.name)
    _check_keys(d, _CHAR_KEYS, ctx)
    fmt = d.get("format", FORMAT_ID)
    if fmt != FORMAT_ID:
        raise (ctx / "format").error(f"unsupported format {fmt!r} (expected {FORMAT_ID!r})")
    cid = d.get("id", root.name)
    cid = _name(cid, ctx / "id", "character id", ID_RE)
    build_name = d.get("build_name", cid)
    if not isinstance(build_name, str) or not build_name:
        raise (ctx / "build_name").error("build_name must be a non-empty string")
    char = Character(root, cid, build_name,
                     _num(d.get("scale", 1.0), ctx / "scale", lo=1e-4),
                     _num(d.get("texture_scale", 1.0), ctx / "texture_scale", lo=1e-3, hi=16),
                     _num(d.get("fps", 30), ctx / "fps", lo=1, hi=240),
                     files=[f])
    facing = d.get("facing", "right")
    if facing not in ("right", "left"):
        raise (ctx / "facing").error("facing must be \"right\" or \"left\"")
    char.facing = facing
    if facing != "right":
        char.warnings.append("facing 'left': Griftlands art is expected to face right (the game x-flips "
                             "enemies at runtime); see AUTHORING.md")
    prof = d.get("profile", "none")
    for i, pv in enumerate(prof if isinstance(prof, list) else [prof]):
        if pv not in PROFILES:
            raise (ctx / "profile").error(f"profile must be one of {PROFILES} (or a list of them), got {pv!r}")
    char.profile = list(prof) if isinstance(prof, list) else prof
    atlas = d.get("atlas", {})
    _check_keys(atlas, set(ATLAS_DEFAULTS), ctx / "atlas")
    char.atlas = {**ATLAS_DEFAULTS, **atlas}
    a = char.atlas
    actx = ctx / "atlas"
    for k in ("max_size", "pad", "spacing", "bleed", "supersample", "alpha_threshold"):
        v = _num(a[k], actx / k, lo=0)
        if not float(v).is_integer():
            raise (actx / k).error("must be a whole number")
        a[k] = int(v)
    if not 64 <= a["max_size"] <= 8192:
        raise (actx / "max_size").error("max_size must be within 64..8192 (TEX.md caps at 4096)")
    if a["supersample"] < 1 or a["supersample"] > 8:
        raise (actx / "supersample").error("supersample must be 1..8")
    if a["alpha_threshold"] > 254:
        raise (actx / "alpha_threshold").error("alpha_threshold must be < 255")
    a["grain"] = float(_num(a["grain"], actx / "grain", lo=0, hi=32))
    a["pot"] = _bool(a["pot"], actx / "pot")
    a["square"] = _bool(a["square"], actx / "square")
    if a["max_size"] > 4096:
        char.warnings.append(f"atlas.max_size {a['max_size']} > 4096 is untested in game (TEX.md 8)")
    exp = d.get("export", {})
    _check_keys(exp, set(EXPORT_DEFAULTS), ctx / "export")
    char.export = {**EXPORT_DEFAULTS, **exp}
    char.export["write_loop_flag"] = _bool(char.export["write_loop_flag"], ctx / "export" / "write_loop_flag")
    bi = char.export["bbox_inset"]
    if bi != "pad":
        char.export["bbox_inset"] = _num(bi, ctx / "export" / "bbox_inset", lo=0)
    if not isinstance(char.export["root_symbol"], str):
        raise (ctx / "export" / "root_symbol").error("must be a string")
    if char.export["element_order"] not in ("front_first", "back_first"):
        raise (ctx / "export" / "element_order").error("must be \"front_first\" (element 0 drawn in front, "
                                                       "the default) or \"back_first\"")
    mv = _num(char.export["mips"], ctx / "export" / "mips", lo=0, hi=16)
    if not float(mv).is_integer():
        raise (ctx / "export" / "mips").error("mips must be a whole number (1 = one level, 0 = full chain)")
    char.export["mips"] = int(mv)
    if char.export["mips"] != 1:
        char.warnings.append(f"export.mips = {char.export['mips']}: mip chains are UNTESTED in game (TEX.md T0/T5)")
    dtg = char.export["disable_track_groups"]
    if not isinstance(dtg, list) or not all(isinstance(x, str) for x in dtg):
        raise (ctx / "export" / "disable_track_groups").error("must be a list of track group names")
    # fight_data sizing hints, sound map, QA settings
    fight = d.get("fight", {})
    _check_keys(fight, set(FIGHT_KEYS), ctx / "fight")
    for k, v in fight.items():
        if k.startswith("_") or k == "notes":
            continue
        kind = FIGHT_KEYS[k]
        if kind == "num":
            char.fight[k] = _num(v, ctx / "fight" / k)
        elif kind == "vec2":
            char.fight[k] = list(_vec(v, 2, ctx / "fight" / k))
        elif not isinstance(v, str):
            raise (ctx / "fight" / k).error("must be a string")
        else:
            char.fight[k] = v
    snd = d.get("sounds", {})
    if not isinstance(snd, dict):
        raise (ctx / "sounds").error("sounds must be {\"sfx_cue\": \"event:/...\" or null}")
    for k, v in snd.items():
        if k.startswith("_") or k == "notes":
            continue
        if not k.startswith("sfx_"):
            raise (ctx / "sounds" / k).error("sound cue names start with 'sfx_' (AUTHORING.md 9.4)")
        if v is not None and not isinstance(v, str):
            raise (ctx / "sounds" / k).error("must be an FMOD event path string or null")
        char.sounds[k] = v
    qa = d.get("qa", {})
    _check_keys(qa, QA_KEYS, ctx / "qa")
    char.qa = dict(qa)
    # parts
    parts = d.get("parts")
    if not isinstance(parts, dict) or not parts:
        raise (ctx / "parts").error("parts must be a non-empty object {part_name: {...}}")
    for pn, pd in parts.items():
        _name(pn, ctx / "parts" / pn, "part name")
        char.parts[pn] = _parse_part(pn, pd, root, ctx / "parts" / pn)
    char.bones = _parse_bones(d.get("bones"), ctx / "bones")
    char.slots = _parse_slots(d.get("slots"), char, ctx / "slots")
    char.ik = _parse_ik(d.get("ik", []), char, ctx / "ik")
    # poses + anims (main file, then anim files)
    sources: list[tuple[Any, _Ctx, str, bool]] = [(d, ctx, f.name, False)]
    anim_globs = d.get("anim_files", ["anims/*.json", "anims/*.jsonc"])
    if not isinstance(anim_globs, list):
        raise (ctx / "anim_files").error("anim_files must be a list of glob patterns")
    extra_files: list[Path] = []
    for g in anim_globs:
        for p in sorted(root.glob(g)):
            if p.is_file() and p not in extra_files:
                extra_files.append(p)
    for p in extra_files:
        char.files.append(p)
        rel = str(p.relative_to(root))
        fd = _read(p)
        fctx = _Ctx(rel)
        if not isinstance(fd, dict):
            raise fctx.error("expected an object")
        # container file = {"anims": {...}} and/or a pose library {"poses": {name: {...}}};
        # otherwise the file is ONE anim (whose own "poses" is a list of pose keys)
        if "anims" in fd or isinstance(fd.get("poses"), dict):
            _check_keys(fd, {"anims", "poses"}, fctx)
            sources.append((fd, fctx, rel, False))
        else:                                           # one anim, named after the file
            sources.append(({"anims": {p.stem: fd}}, fctx, rel, True))
    for sd, sctx, _, _ in sources:
        if "poses" in sd:
            _parse_poses(char, sd["poses"], sctx / "poses", char.poses)
    for sd, sctx, src, single in sources:
        an = sd.get("anims", {})
        if not isinstance(an, dict):
            raise (sctx / "anims").error("anims must be an object {anim_name: {...}}")
        for name, ad in an.items():
            actx = sctx if single else sctx / "anims" / name
            _name(name, actx, "anim name (single-anim files are named after the file)" if single
                  else "anim name")
            if name in char.anims:
                raise actx.error(f"duplicate anim {name!r} (also in {char.anims[name].source})")
            char.anims[name] = _parse_anim(char, name, ad, actx, src)
    if not char.anims:
        raise ctx.error("no anims defined (add \"anims\" to character.json or files to anims/)")
    seen: dict[str, str] = {}
    for a in char.anims.values():
        names = ([n for g in a.segments for n in [g.name] + g.aliases] if a.segments
                 else [a.name] + a.aliases)
        for n in names:
            if n in seen:
                raise CharacterError(f"anim name {n!r} is used twice (anim {seen[n]!r} and {a.name!r})")
            seen[n] = a.name
        for f, n in a.events:
            if n.startswith("sfx_") and n not in SOUND_CUES and n not in char.sounds:
                char.warnings.append(f"{a.source}: anim {a.name!r}: sound cue {n!r} is not a standard cue "
                                     f"({', '.join(SOUND_CUES)}) and not in character \"sounds\"")
    part_names = set(char.parts)
    for n in seen:
        if n in part_names:
            raise CharacterError(f"anim name {n!r} equals a part (build symbol) name: an element naming it "
                                 "would be ambiguous; rename one of them")
    used_parts = {s.part for s in char.slots}
    for pn in char.parts:
        if pn not in used_parts:
            char.warnings.append(f"part {pn!r} is not used by any slot (still exported to the build)")
    return char
