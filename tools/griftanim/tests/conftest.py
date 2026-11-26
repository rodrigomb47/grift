"""Shared fixtures.

Sample-based tests read real anim zips from ``$GRIFTANIM_SAMPLES`` (default:
the session scratchpad) and are skipped when the files are absent.  Expected
layout: ``<dir>/hesh.png.zip`` and ``<dir>/boss_bog_monster_slide.zip`` (the
two DemocraticRace banks used to validate the format; they are third-party
files and are NOT shipped in this repo).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_SAMPLES = "/tmp/claude-0/-home-user-grift/59374667-7eae-525c-9e43-14c861321c34/scratchpad/samples"
SAMPLES = Path(os.environ.get("GRIFTANIM_SAMPLES", DEFAULT_SAMPLES))

HESH = "hesh.png.zip"
BOG = "boss_bog_monster_slide.zip"


def sample(name: str) -> Path:
    p = SAMPLES / name
    if not p.exists():
        pytest.skip(f"sample {name} not found in {SAMPLES} (set GRIFTANIM_SAMPLES)")
    return p


@pytest.fixture
def hesh_zip() -> Path:
    return sample(HESH)


@pytest.fixture
def bog_zip() -> Path:
    return sample(BOG)


@pytest.fixture(params=[HESH, BOG])
def any_sample_zip(request) -> Path:
    return sample(request.param)


@pytest.fixture(scope="session")
def bog_bank():
    from griftanim.animzip import AnimBank
    return AnimBank.load(sample(BOG))


@pytest.fixture(scope="session")
def hesh_bank():
    from griftanim.animzip import AnimBank
    return AnimBank.load(sample(HESH))
