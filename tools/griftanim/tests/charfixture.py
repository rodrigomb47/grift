"""A tiny synthetic character source (our own SVG shapes) for authoring tests."""
from __future__ import annotations

import json
from pathlib import Path

RIGTEST = Path(__file__).resolve().parents[3] / "characters" / "_rigtest"

BODY_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="60" height="100" viewBox="0 0 60 100">
<rect x="5" y="5" width="50" height="90" fill="#3060c0" stroke="#000" stroke-width="3"/>
<rect x="10" y="10" width="10" height="10" fill="#fff"/></svg>"""

ARM_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="70" viewBox="0 0 24 70">
<rect x="2" y="2" width="20" height="66" rx="10" fill="{fill}" stroke="#000" stroke-width="3"/></svg>"""

SHEET_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">
<defs><linearGradient id="g"><stop offset="0" stop-color="#f00"/><stop offset="1" stop-color="#ff0"/></linearGradient></defs>
<g id="a"><rect x="0" y="0" width="40" height="20" fill="url(#g)"/></g>
<g id="b"><circle cx="70" cy="25" r="20" fill="#0a0"/></g></svg>"""


def write_character(root: Path, extra: dict | None = None, anims: dict | None = None) -> Path:
    """Write a 3-bone character (root -> body -> arm, arm has frames 'open'/'red').

    Rest: body pivot (bottom centre) at the origin, arm hanging from (20, -80)."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "parts").mkdir(exist_ok=True)
    (root / "parts" / "body.svg").write_text(BODY_SVG)
    (root / "parts" / "arm.svg").write_text(ARM_SVG.format(fill="#e0b080"))
    (root / "parts" / "arm_red.svg").write_text(ARM_SVG.format(fill="#d02020"))
    (root / "parts" / "sheet.svg").write_text(SHEET_SVG)
    char = {
        "format": "griftanim.character/1",
        "id": "testchar",
        "parts": {
            "body": {"src": "parts/body.svg", "pivot": [30, 95]},
            "arm": {"pivot": [12, 12], "frames": [{"name": "open", "src": "parts/arm.svg"},
                                                    {"name": "red", "src": "parts/arm_red.svg"}]},
            "gem": {"src": "parts/sheet.svg#b", "pivot": "center"},
        },
        "bones": [{"name": "root"}, {"name": "body", "parent": "root"},
                  {"name": "arm", "parent": "body", "pos": [20, -80]}],
        "slots": [{"name": "body"}, {"name": "arm"}, {"name": "gem", "bone": "body", "pos": [0, -50]}],
        "poses": {"up": {"arm": {"rot": -90}}},
        "anims": anims if anims is not None else {
            "idle": {"frames": 8, "loop": True, "tracks": {"body": {"y": [[0, 0], [4, -4, "sine_inout"], [8, 0]]}}},
            "swing": {"frames": 10, "poses": [[0, "rest", "back_out"], [6, "up"]],
                      "tracks": {"arm": {"frame": [[0, "open"], [5, "red"]]},
                                 "*": {"add": [[8, [0, 0, 0, 0]], [9, [0.5, 0, 0, 0]]]}},
                      "events": {"hit": 6}},
        },
    }
    if extra:
        char.update(extra)
    (root / "character.json").write_text("// test character\n" + json.dumps(char, indent=1))
    return root
