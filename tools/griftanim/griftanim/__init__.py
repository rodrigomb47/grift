"""griftanim - read, write, validate and preview Griftlands animation banks.

A bank is a zip holding ``build.bin`` (BILD v10: symbols -> image rectangles in
an atlas), ``anim.bin`` (ANIM v7: named anims -> frames -> placed elements) and
``atlas0.tex`` (KTEX v2 + DDS, DXT5).  Specs: docs/pipeline/FORMAT.md, TEX.md.

Modules
-------
hashing    Klei name hash (sdbm, lower-case)
binformat  build.bin / anim.bin dataclasses, byte-exact read/write
dxt        numpy BC1/BC2/BC3 decoders, BC3 encoder
tex        .tex (KTEX) container, decode/encode
scene      anim frame -> ordered textured quads (matrices, nesting, colour)
animzip    AnimBank: zip/dir load + save, unpack/pack editable form
render     preview renderer: PNG frames, contact sheet, GIF, MP4
validate   consistency checks
cli        ``python -m griftanim`` command line
"""
__version__ = "0.1.0"

from .hashing import klei_hash  # noqa: F401
from .binformat import (Anim, AnimFile, AnimFrame, Build, BuildFrame, BuildSymbol,  # noqa: F401
                        Element, BLANK_IMAGE, FormatError)
from .tex import KTex, read_tex, write_tex  # noqa: F401
from .animzip import AnimBank, load_bank  # noqa: F401
