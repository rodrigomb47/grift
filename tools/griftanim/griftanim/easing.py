"""Easing curves for keyframe interpolation.

An easing maps the normalised time ``u`` in [0, 1] of one key segment to an
interpolation weight (0 at the start key, 1 at the end key).  Weights may leave
[0, 1] (``back_*`` overshoot, ``elastic_*``) - that is how overshoot and
anticipation are expressed.

The easing written on a key applies to the segment that STARTS at that key
(Flash / Spine convention).

Spec forms accepted by :func:`parse_easing`::

    "linear"                     straight interpolation (default for numbers)
    "step" | "hold"              keep the start value until the next key
    "in" | "out" | "inout"       cubic ease (aliases ease_in, ease_out, ease_in_out)
    "<family>_<in|out|inout>"    family: quad cubic quart quint sine expo circ back elastic bounce
    "smooth" | "smoothstep"      3u^2 - 2u^3
    "smoother"                   6u^5 - 15u^4 + 10u^3
    ["back_out", 2.5]            back overshoot amount (default 1.70158 ~ 10 % overshoot)
    ["elastic_out", 0.3]         elastic period (default 0.3)
    ["steps", 4]                 4 equal hold steps across the segment (limited animation)
    ["bezier", x1, y1, x2, y2]   CSS cubic-bezier(x1, y1, x2, y2)
"""
from __future__ import annotations

import difflib
import math
from dataclasses import dataclass, field
from typing import Callable

__all__ = ["Easing", "parse_easing", "EASING_NAMES", "LINEAR", "STEP", "EasingError"]


class EasingError(ValueError):
    pass


@dataclass(frozen=True)
class Easing:
    name: str
    fn: Callable[[float], float] = field(compare=False, repr=False)
    params: tuple = ()
    is_step: bool = False

    def __call__(self, u: float) -> float:
        if self.is_step:
            return 0.0
        if u <= 0.0:
            return 0.0
        if u >= 1.0:
            return 1.0
        return self.fn(u)

    def spec(self):
        """JSON-friendly spec that parses back to this easing."""
        return [self.name, *self.params] if self.params else self.name


# ---------------------------------------------------------------- families
def _pow_in(p):
    return lambda u: u ** p


def _sine_in(u):
    return 1.0 - math.cos(u * math.pi / 2)


def _expo_in(u):
    return 0.0 if u <= 0 else 2.0 ** (10 * u - 10)


def _circ_in(u):
    return 1.0 - math.sqrt(max(0.0, 1.0 - u * u))


def _back_in(s=1.70158):
    return lambda u: (s + 1) * u ** 3 - s * u ** 2


def _elastic_in(period=0.3):
    def f(u):
        if u <= 0 or u >= 1:
            return u
        return -(2.0 ** (10 * u - 10)) * math.sin((u * 10 - 10.75) * (2 * math.pi) / (period * 10))
    return f


def _bounce_out(u):
    n1, d1 = 7.5625, 2.75
    if u < 1 / d1:
        return n1 * u * u
    if u < 2 / d1:
        u -= 1.5 / d1
        return n1 * u * u + 0.75
    if u < 2.5 / d1:
        u -= 2.25 / d1
        return n1 * u * u + 0.9375
    u -= 2.625 / d1
    return n1 * u * u + 0.984375


def _bounce_in(u):
    return 1.0 - _bounce_out(1.0 - u)


def _out(f_in):
    return lambda u: 1.0 - f_in(1.0 - u)


def _inout(f_in):
    return lambda u: f_in(2 * u) / 2 if u < 0.5 else 1.0 - f_in(2 - 2 * u) / 2


_FAMILIES_IN: dict[str, Callable] = {
    "quad": lambda: _pow_in(2), "cubic": lambda: _pow_in(3), "quart": lambda: _pow_in(4),
    "quint": lambda: _pow_in(5), "sine": lambda: _sine_in, "expo": lambda: _expo_in,
    "circ": lambda: _circ_in, "back": _back_in, "elastic": _elastic_in,
    "bounce": lambda: _bounce_in,
}
_PARAMETRIC = {"back", "elastic"}


def _bezier(x1, y1, x2, y2):
    if not (0 <= x1 <= 1 and 0 <= x2 <= 1):
        raise EasingError("bezier x1 and x2 must be within [0, 1]")

    def coord(t, p1, p2):
        return 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3

    def f(u):
        lo, hi = 0.0, 1.0           # x(t) is monotonic for x1, x2 in [0, 1]: bisection
        for _ in range(40):
            mid = (lo + hi) / 2
            if coord(mid, x1, x2) < u:
                lo = mid
            else:
                hi = mid
        return coord((lo + hi) / 2, y1, y2)
    return f


def _steps(n):
    n = int(n)
    if n < 1:
        raise EasingError("steps needs a count >= 1")
    return lambda u: math.floor(u * n) / n


_SIMPLE: dict[str, Callable[[float], float]] = {
    "linear": lambda u: u,
    "smooth": lambda u: u * u * (3 - 2 * u),
    "smoother": lambda u: u ** 3 * (u * (u * 6 - 15) + 10),
}
_ALIASES = {
    "hold": "step", "constant": "step", "lin": "linear", "smoothstep": "smooth",
    "smootherstep": "smoother", "in": "cubic_in", "out": "cubic_out", "inout": "cubic_inout",
    "in_out": "cubic_inout", "ease_in": "cubic_in", "ease_out": "cubic_out",
    "ease_in_out": "cubic_inout", "ease": "cubic_inout", "overshoot": "back_out",
    "anticipate": "back_in",
}

EASING_NAMES: list[str] = sorted(
    ["linear", "step", "smooth", "smoother", "steps", "bezier"] + list(_ALIASES)
    + [f"{fam}_{k}" for fam in _FAMILIES_IN for k in ("in", "out", "inout")])

LINEAR = Easing("linear", _SIMPLE["linear"])
STEP = Easing("step", lambda u: 0.0, is_step=True)


def _unknown(name: str) -> EasingError:
    near = difflib.get_close_matches(name, EASING_NAMES, n=3)
    hint = f" (did you mean {', '.join(near)}?)" if near else ""
    return EasingError(f"unknown easing {name!r}{hint}; known: {', '.join(EASING_NAMES)}")


def parse_easing(spec, default: Easing = LINEAR) -> Easing:
    """Parse an easing spec (see module docstring).  ``None`` -> ``default``."""
    if spec is None:
        return default
    if isinstance(spec, Easing):
        return spec
    params: tuple = ()
    if isinstance(spec, (list, tuple)):
        if not spec or not isinstance(spec[0], str):
            raise EasingError(f"easing list must start with a name: {spec!r}")
        name, params = spec[0], tuple(spec[1:])
        if not all(isinstance(p, (int, float)) and not isinstance(p, bool) for p in params):
            raise EasingError(f"easing parameters must be numbers: {spec!r}")
    elif isinstance(spec, str):
        name = spec
    else:
        raise EasingError(f"easing must be a string or a list, got {spec!r}")
    key = name.strip().lower().replace("-", "_")
    key = _ALIASES.get(key, key)
    if key == "step":
        return STEP
    if key in _SIMPLE:
        if params:
            raise EasingError(f"easing {name!r} takes no parameters")
        return Easing(key, _SIMPLE[key])
    if key == "bezier":
        if len(params) != 4:
            raise EasingError("bezier needs 4 numbers: [\"bezier\", x1, y1, x2, y2]")
        return Easing("bezier", _bezier(*map(float, params)), tuple(float(p) for p in params))
    if key == "steps":
        if len(params) != 1:
            raise EasingError("steps needs a count: [\"steps\", 4]")
        return Easing("steps", _steps(params[0]), (int(params[0]),))
    fam, _, kind = key.rpartition("_")
    if fam in _FAMILIES_IN and kind in ("in", "out", "inout"):
        if params and fam not in _PARAMETRIC:
            raise EasingError(f"easing {name!r} takes no parameters")
        if len(params) > 1:
            raise EasingError(f"easing {name!r} takes at most one parameter")
        f_in = _FAMILIES_IN[fam](*[float(p) for p in params])
        fn = f_in if kind == "in" else _out(f_in) if kind == "out" else _inout(f_in)
        return Easing(f"{fam}_{kind}", fn, tuple(float(p) for p in params))
    raise _unknown(name)
