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

__all__ = ["klei_hash", "name_hash", "unknown_name", "is_unknown_name", "SAFE_NAME_RE"]

_UNKNOWN_RE = re.compile(r"^#[0-9A-Fa-f]{8}$")

#: Characters we allow in names we author.  Klei data also contains spaces
#: ("Layer 37", "fx copy"), so spaces are allowed.  Non-ASCII hashing is OPEN.
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_ .\-]*$")


def klei_hash(name: str) -> int:
    """sdbm over the lower-cased name with 32-bit wrap.  ``klei_hash("") == 0``.

    CONFIRMED against all 33 hash-table entries in the two sample banks.
    For non-ASCII input this hashes per Unicode code point, which is OPEN.
    """
    h = 0
    for ch in name.lower():
        h = (ord(ch) + (h << 6) + (h << 16) - h) & 0xFFFFFFFF
    return h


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
