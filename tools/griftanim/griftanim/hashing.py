"""Klei name hash used by Griftlands ``build.bin`` / ``anim.bin``.

Names (symbols, layers/folders, colour channels) are stored as a 32-bit sdbm
hash of the *lower-cased* string; each file ends with a ``(hash, string)``
table holding the original spelling.  See docs/pipeline/FORMAT.md section 3.1.

A name we cannot resolve (hash present, string missing from the table) is
represented in our data model by the placeholder ``"#XXXXXXXX"`` (8 upper-case
hex digits).  ``name_hash`` understands that placeholder, so such files still
round-trip.  Real names are restricted to ASCII ``[A-Za-z0-9_ -.]`` by our
validator, so a leading ``#`` can never clash with a real name.
"""
from __future__ import annotations

import re
from functools import lru_cache

__all__ = ["klei_hash", "name_hash", "unknown_name", "is_unknown_name", "is_ascii", "SAFE_NAME_RE"]

_UNKNOWN_RE = re.compile(r"^#[0-9A-Fa-f]{8}$")

#: Characters we allow in names we author.  Klei data also contains spaces
#: ("Layer 37", "fx copy"), so spaces are allowed.  Non-ASCII hashing is OPEN.
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_ .\-]*$")


@lru_cache(maxsize=65536)
def klei_hash(name: str) -> int:
    """sdbm over the lower-cased name with 32-bit wrap.  ``klei_hash("") == 0``.

    CONFIRMED for ASCII names against all 33 hash-table entries in the two sample banks.
    The hash runs over the **UTF-8 bytes** of the name with **ASCII-only** lower-casing (what a C/C++
    engine doing ``tolower`` per byte in the "C" locale computes).  For non-ASCII names that choice is
    INFERRED, which is why the validator rejects non-ASCII names (FORMAT.md 3.1).
    """
    h = 0
    for b in name.encode("utf-8"):
        if 65 <= b <= 90:                 # A-Z only
            b += 32
        h = (b + (h << 6) + (h << 16) - h) & 0xFFFFFFFF
    return h


def is_ascii(name: str) -> bool:
    return all(ord(c) < 128 for c in name)


def unknown_name(h: int) -> str:
    """Placeholder name for a hash whose string is not known."""
    return "#%08X" % (h & 0xFFFFFFFF)


def is_unknown_name(name: str) -> bool:
    return bool(_UNKNOWN_RE.match(name))


def name_hash(name: str) -> int:
    """Hash of a model-level name; understands the ``#XXXXXXXX`` placeholder."""
    if _UNKNOWN_RE.match(name):
        return int(name[1:], 16)
    return klei_hash(name)
