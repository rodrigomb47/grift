"""Scene resolution: anim frame -> ordered list of textured quads.

Shared by the preview renderer and by the writer (frame bounding boxes).
Implements the reference rendering model of docs/pipeline/FORMAT.md section 6:

* matrices are Flash order ``[[a, c, tx], [b, d, ty]]``, y-down, composed
  ``M_world = M_parent @ M_element``;
* a build frame is a rectangle centred on ``(x, y)`` of size ``(w, h)`` in
  symbol space; its corners are transformed by ``M_world``;
* element 0 of a frame is the front-most (INFERRED, ``element_order="front_first"``, the
  default), so items are emitted back-to-front by walking the element list in reverse;
  ``element_order="back_first"`` walks it forwards (the opposite convention, kept switchable
  until an in-game test or a proven humanoid bank settles it, FORMAT.md 5.2);
* an element whose symbol is not a build symbol but names an anim in the same
  file instances that anim (nested anims, CONFIRMED in the bog sample) at frame
  ``symbol_frame`` (clamped), composing matrix and colour (colour composition
  INFERRED: child first, then parent, Flash semantics).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np

from .binformat import AnimFile, Anim, Build, BuildFrame, BuildSymbol, Element
from .hashing import name_hash

__all__ = ["DrawItem", "Scene", "ColourXform", "element_matrix", "quad_corners",
           "frame_bounds", "compute_bboxes", "ELEMENT_ORDERS", "check_element_order",
           "frame_fingerprint"]

MAX_NESTING = 8

#: ``front_first``: element 0 is drawn last (in front) - our default, INFERRED (FORMAT.md 5.2).
#: ``back_first``: element 0 is drawn first (at the back).
ELEMENT_ORDERS = ("front_first", "back_first")


def check_element_order(order: str) -> str:
    if order not in ELEMENT_ORDERS:
        raise ValueError(f"element_order must be one of {ELEMENT_ORDERS}, got {order!r}")
    return order


def frame_fingerprint(frame) -> str:
    """Short content hash of an anim frame's element list (names, frames, matrices, colours as f32;
    NOT the bbox and NOT tz).  ``unpack`` stores it per frame so ``pack`` can tell which frames were
    edited and must get a fresh bbox and tz."""
    import hashlib
    import struct
    h = hashlib.sha1()
    for e in frame.elements:
        h.update(e.symbol.encode("utf-8") + b"\0" + e.layer.encode("utf-8") + b"\0")
        h.update(struct.pack("<I14f", e.symbol_frame & 0xFFFFFFFF, *e.matrix, *e.mult, *e.add))
    return h.hexdigest()[:16]


@dataclass(frozen=True)
class ColourXform:
    """Colour transform in RGBA order: ``out = in * mult + add`` (then clamp)."""
    mult: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    add: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    @property
    def is_identity(self) -> bool:
        return self.mult == (1.0, 1.0, 1.0, 1.0) and self.add == (0.0, 0.0, 0.0, 0.0)

    def then(self, outer: "ColourXform") -> "ColourXform":
        """Apply ``self`` first, then ``outer``."""
        m = tuple(a * b for a, b in zip(self.mult, outer.mult))
        ad = tuple(a * m2 + b for a, m2, b in zip(self.add, outer.mult, outer.add))
        return ColourXform(m, ad)

    @classmethod
    def of(cls, e: Element) -> "ColourXform":
        return cls(tuple(e.mult), tuple(e.add))


def element_matrix(e: Element) -> np.ndarray:
    a, b, c, d, tx, ty = e.matrix
    return np.array([[a, c, tx], [b, d, ty], [0.0, 0.0, 1.0]])


def quad_corners(bf: BuildFrame, M: np.ndarray) -> np.ndarray:
    """(4, 2) corners TL, TR, BR, BL of a build frame transformed by M."""
    x0, y0, x1, y1 = bf.rect
    pts = np.array([[x0, x1, x1, x0], [y0, y0, y1, y1], [1.0, 1.0, 1.0, 1.0]])
    return (M @ pts)[:2].T


@dataclass
class DrawItem:
    """One textured quad, in draw order (back to front)."""
    symbol: BuildSymbol
    frame: BuildFrame
    matrix: np.ndarray            # symbol space -> root space (3x3)
    colour: ColourXform
    path: tuple[str, ...]         # anim/element path, for debugging
    layer: str = ""
    #: optional straight-RGBA image covering ``frame.rect`` exactly; when set, renderers use it
    #: instead of the atlas region (used to render a character straight from its source rig)
    image: np.ndarray | None = None

    @property
    def corners(self) -> np.ndarray:
        return quad_corners(self.frame, self.matrix)


@dataclass
class Scene:
    """Resolves anim frames of an :class:`AnimFile` against a :class:`Build`."""
    anims: AnimFile
    build: Build | None
    warnings: list[str] = field(default_factory=list)
    element_order: str = "front_first"

    def __post_init__(self):
        check_element_order(self.element_order)
        self._symbols = self.build.symbol_map() if self.build else {}
        self._anims = self.anims.anim_by_hash()
        self._warned: set[str] = set()

    def _warn(self, msg: str) -> None:
        if msg not in self._warned:
            self._warned.add(msg)
            self.warnings.append(msg)

    def get_anim(self, name: str) -> Anim:
        a = self.anims.anim(name)
        if a is None:
            raise KeyError(f"no anim named {name!r}; have {self.anims.names}")
        return a

    def items(self, anim: Anim | str, k: int, root: np.ndarray | None = None,
              colour: ColourXform | None = None) -> list[DrawItem]:
        """Draw items for frame ``k`` of ``anim`` (back to front)."""
        if isinstance(anim, str):
            anim = self.get_anim(anim)
        out: list[DrawItem] = []
        self._collect(anim, k, np.eye(3) if root is None else root,
                      colour or ColourXform(), (anim.name,), 0, out)
        return out

    def _collect(self, anim: Anim, k: int, M: np.ndarray, C: ColourXform,
                 path: tuple[str, ...], depth: int, out: list[DrawItem]) -> None:
        if not anim.frames:
            return
        frame = anim.frame(k)
        # emit back to front: front_first -> element 0 is drawn last; back_first -> drawn first
        seq = reversed(frame.elements) if self.element_order == "front_first" else frame.elements
        for e in seq:
            Me = M @ element_matrix(e)
            Ce = ColourXform.of(e).then(C)
            h = name_hash(e.symbol)
            sym = self._symbols.get(h)
            if sym is not None:
                bf = sym.frame_at(e.symbol_frame)
                if bf is None:
                    self._warn(f"{'/'.join(path)}: symbol {e.symbol!r} has no frame {e.symbol_frame}")
                    continue
                if bf.is_blank or bf.w == 0 or bf.h == 0:
                    continue
                out.append(DrawItem(sym, bf, Me, Ce, path + (e.symbol,), e.layer))
                continue
            child = self._anims.get(h)
            if child is not None and child is not anim:
                if depth >= MAX_NESTING:
                    self._warn(f"{'/'.join(path)}: nesting deeper than {MAX_NESTING}, stopped")
                    continue
                self._collect(child, e.symbol_frame, Me, Ce, path + (child.name,), depth + 1, out)
                continue
            self._warn(f"{'/'.join(path)}: symbol {e.symbol!r} not in build and not an anim")

    def bounds(self, anim: Anim | str, frames: Iterable[int] | None = None,
               root: np.ndarray | None = None) -> tuple[float, float, float, float] | None:
        """Union (x0, y0, x1, y1) of all quads over the given frames (default all)."""
        if isinstance(anim, str):
            anim = self.get_anim(anim)
        ks = range(len(anim.frames)) if frames is None else frames
        lo = np.array([np.inf, np.inf])
        hi = -lo
        for k in ks:
            for it in self.items(anim, k, root):
                c = it.corners
                lo = np.minimum(lo, c.min(0))
                hi = np.maximum(hi, c.max(0))
        if not np.isfinite(lo).all():
            return None
        return (float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))


def frame_bounds(scene: Scene, anim: Anim, k: int, inset: float = 0.0
                 ) -> tuple[float, float, float, float]:
    """Frame bbox as stored in anim.bin: (centre x, centre y, w, h) of the union
    of the transformed quads, optionally shrunk by ``inset`` per side (Klei's
    boxes are about 4 units inside the padded quads, FORMAT.md 5.8).  Returns
    zeros for an empty frame."""
    b = scene.bounds(anim, [k])
    if b is None:
        return (0.0, 0.0, 0.0, 0.0)
    x0, y0, x1, y1 = b
    w = max(0.0, x1 - x0 - 2 * inset)
    h = max(0.0, y1 - y0 - 2 * inset)
    return ((x0 + x1) / 2, (y0 + y1) / 2, w, h)


def compute_bboxes(anims: AnimFile, build: Build | None, inset: float = 0.0,
                   overwrite: bool = False) -> int:
    """Fill ``AnimFrame.bbox`` for frames where it is ``None`` (or all frames if
    ``overwrite``).  Returns the number of frames updated.  The union of quads does not depend on
    the draw order, so there is no ``element_order`` argument."""
    scene = Scene(anims, build)
    n = 0
    for a in anims.anims:
        for k, fr in enumerate(a.frames):
            if fr.bbox is None or overwrite:
                fr.bbox = frame_bounds(scene, a, k, inset)
                n += 1
    return n
