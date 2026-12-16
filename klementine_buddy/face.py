"""How she looks: one flat shape, two eyes and a mouth, as numbers, and the function that paints them.

Everything is drawn in a box of 400 by 400, standing on the ground at y = 320, around x = 200. A
face is a set of channels and a shape is a ring of points, so any two of either blend. Nothing here
keeps time or state: `draw` paints exactly what it is handed, on any cairo context.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import cairo

BOX, GROUND, CENTRE = 400, 320, 200
POINTS = 180  # in an outline, at even angles
RADIUS = 118  # of the circle; every other shape covers the same area


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def mix(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


# ---- shapes ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Shape:
    """An outline around (0, 0), and how far above (negative) or below that point her eyes are."""

    outline: tuple[tuple[float, float], ...]
    eyes: float = -6.0

    @property
    def bottom(self) -> float:
        return max(y for _, y in self.outline)

    @property
    def top(self) -> float:
        return min(y for _, y in self.outline)


def build(*parts: list[tuple[float, float, float]], soft: float = 0, eyes: float = -6.0) -> Shape:
    """A shape from discs (x, y, radius): every part is what a rubber band around its discs encloses,
    and the shape is all parts together. `soft` rounds the dents between the parts, in degrees. The
    origin has to lie inside every part. The size does not matter: all shapes get the same area."""
    radii = [0.0] * POINTS
    for discs in parts:
        ring = []
        for i in range(360):
            c, s = math.cos(i * math.tau / 360), math.sin(i * math.tau / 360)
            x, y, r = max(discs, key=lambda d: d[0] * c + d[1] * s + d[2])
            ring.append((x + r * c, y + r * s))
        for i in range(POINTS):
            radii[i] = max(radii[i], _reach(ring, i * math.tau / POINTS))
    if soft:
        weights = [(k, math.exp(-((k * 360 / POINTS / soft) ** 2))) for k in range(-12, 13)]
        total = sum(w for _, w in weights)
        radii = [sum(radii[(i + k) % POINTS] * w for k, w in weights) / total for i in range(POINTS)]
    return polar(lambda a: radii[round(a / math.tau * POINTS) % POINTS], eyes)


def _reach(ring: list[tuple[float, float]], angle: float) -> float:
    """How far it is from the origin to the ring in this direction."""
    c, s = math.cos(angle), math.sin(angle)
    far = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        side0, side1 = y0 * c - x0 * s, y1 * c - x1 * s
        if side0 * side1 <= 0 and side0 != side1:
            t = side0 / (side0 - side1)
            far = max(far, mix(x0, x1, t) * c + mix(y0, y1, t) * s)
    return far


def polar(radius: Callable[[float], float], eyes: float = -6.0) -> Shape:
    """A shape from a distance for every angle (0 is right, a quarter turn is down), sized like the
    others."""
    angles = [i * math.tau / POINTS for i in range(POINTS)]
    ring = [(math.cos(a) * radius(a), math.sin(a) * radius(a)) for a in angles]
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1])) / 2
    size = RADIUS * math.sqrt(math.pi / area)
    return Shape(tuple((x * size, y * size) for x, y in ring), eyes)


def corners(count: int, far: float, radius: float) -> list[tuple[float, float, float]]:
    """Discs at the corners of a regular polygon standing on a side."""
    first = math.pi / 2 - math.pi / count
    return [(far * math.cos(first + i * math.tau / count), far * math.sin(first + i * math.tau / count), radius)
            for i in range(count)]


#: The shapes she can take. Plugins may add more (`her.add_shape`).
SHAPES: dict[str, Shape] = {
    "circle": build([(0, 0, 1)]),
    "pebble": build([(-25, -14, 92), (28, -10, 88), (-30, 14, 80), (30, 16, 78)]),
    "square": build(corners(4, 70, 48), eyes=-8),
    "triangle": build(corners(3, 92, 56), eyes=8),
    "pentagon": build(corners(5, 76, 44)),
    "flower": build(*([(0, 0, 60), (x, y, r)] for x, y, r in corners(8, 80, 42)), soft=7),
    "burst": build(*([(0, 0, 88), (x, y, r)] for x, y, r in corners(12, 112, 12)), soft=4),
    "heart": build([(-50, -42, 62), (0, 88, 18)], [(50, -42, 62), (0, 88, 18)], soft=4, eyes=-30),
    "drop": build([(0, 20, 100), (0, -128, 14)], eyes=16),
    "pill": build([(0, -44, 92), (0, 44, 92)], eyes=-30),
    "puddle": build([(112 * math.cos(i * math.pi / 60), 40 - 74 * math.sin(i * math.pi / 60), 30) for i in range(61)], eyes=-2),
}


def blend_shapes(a: Shape, b: Shape, t: float) -> Shape:
    """The shape between two; t may overshoot, which is how she wobbles into a new one."""
    return Shape(tuple((mix(p[0], q[0], t), mix(p[1], q[1], t)) for p, q in zip(a.outline, b.outline)), mix(a.eyes, b.eyes, t))


def turned(shape: Shape, degrees: float) -> Shape:
    """The outline turned; her eyes stay where they are."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return Shape(tuple((x * c - y * s, x * s + y * c) for x, y in shape.outline), shape.eyes)


def rippled(shape: Shape, strength: float, time: float) -> Shape:
    """The edge moving like water: how she shows that she hears you."""
    def wave(i: int) -> float:
        a = i * math.tau / POINTS
        return 1 + strength * (0.65 * math.sin(5 * a + time * 3.4) + 0.35 * math.sin(3 * a - time * 4.6))
    return Shape(tuple((x * wave(i), y * wave(i)) for i, (x, y) in enumerate(shape.outline)), shape.eyes)


# ---- faces -------------------------------------------------------------------------------------

#: Every channel at rest. A face names only what differs.
REST = {
    "eye_open": 1.0,  # how tall the eyes are: 0.1 shut, 1 open, 1.3 wide open
    "eye_size": 1.0,
    "eye_gap": 1.0,  # how far apart they are
    "slant": 0.0,  # -1..1: worried (the inner ends up) to cross
    "brow": 0.0,  # -1..1: one eye bigger than the other
    "arch": 0.0,  # 1: both eyes are laughing arches; -1: they hang shut, asleep
    "wink": 0.0,  # 0..1: her right eye shuts into an arch
    "smile": 1.0,  # 1 a smile, -1 a frown
    "mouth_open": 0.0,  # 0 a line, 1 a round "o"
    "mouth_width": 1.0,  # of the line, and of the "o"
    "grin": 0.0,  # 0..1: the mouth opens into a laugh
    "tilt": 0.0,  # the whole of her, in degrees, to the right
    "look_x": 0.0,  # where she looks by herself, -1..1
    "look_y": 0.0,
}

#: Her faces: a shape, and the channels that differ from REST. Plugins may add more (`her.add_face`).
FACES: dict[str, dict] = {
    "happy": {"shape": "circle"},
    "curious": {"shape": "pebble", "brow": 1, "smile": 0.5, "mouth_width": 0.7, "tilt": 9, "look_x": 0.3, "look_y": -0.2},
    "surprised": {"shape": "burst", "eye_open": 1.2, "eye_size": 1.12, "eye_gap": 1.12, "smile": 0, "mouth_open": 1},
    "scared": {"shape": "pill", "eye_open": 1.1, "eye_size": 1.1, "slant": -1, "smile": -0.7, "mouth_width": 0.9},
    "sad": {"shape": "drop", "eye_open": 0.75, "slant": -0.9, "smile": -0.9, "mouth_width": 0.85, "tilt": -5, "look_y": 0.5},
    "sleepy": {"shape": "pebble", "eye_open": 0.28, "smile": 0.4, "mouth_width": 0.7, "look_y": 0.3},
    "asleep": {"shape": "puddle", "arch": -1, "smile": 0.4, "mouth_width": 0.6, "look_y": 0.2},
    "listening": {"shape": "circle", "eye_open": 1.1, "eye_size": 1.06, "smile": 0.6, "mouth_width": 0.7, "tilt": 7},
    "thinking": {"shape": "triangle", "eye_open": 0.9, "brow": 0.5, "smile": 0.1, "mouth_width": 0.5, "look_x": 0.6, "look_y": -0.9},
    "busy": {"shape": "square", "eye_open": 0.62, "smile": 0.3, "mouth_width": 0.6, "look_y": 1},
    "proud": {"shape": "flower", "arch": 1, "grin": 0.7},
    "laughing": {"shape": "circle", "arch": 1, "grin": 1},
    "love": {"shape": "heart", "arch": 1, "mouth_width": 1.1},
    "wink": {"shape": "circle", "wink": 1, "grin": 0.6, "tilt": 6},
}

EYE_X, EYE_W, EYE_H = 43, 29, 49
MOUTH_DROP, MOUTH_W, STROKE = 37, 32, 10


def face(name: str) -> dict[str, float]:
    """A face by name, with every channel."""
    return {**REST, **{key: value for key, value in FACES[name].items() if key != "shape"}}


def shape_of(name: str) -> Shape:
    return SHAPES.get(FACES[name].get("shape", "circle"), SHAPES["circle"])


def blend(a: dict[str, float], b: dict[str, float], t: float) -> dict[str, float]:
    return {key: mix(a[key], b[key], t) for key in REST}


def rgb(colour: str) -> tuple[float, float, float]:
    """"#ff8432" as three numbers."""
    digits = colour.lstrip("#")
    if len(digits) == 3:
        digits = "".join(d * 2 for d in digits)
    return tuple(int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


# ---- painting ----------------------------------------------------------------------------------


def _bow(ctx: cairo.Context, half: float, y: float, bend: float) -> None:
    """A line from -half to half whose middle hangs `bend` lower than its ends."""
    ctx.move_to(-half, y)
    ctx.curve_to(-half * 0.6, y + bend * 4 / 3, half * 0.6, y + bend * 4 / 3, half, y)


def _eye(ctx: cairo.Context, f: dict[str, float], side: int, blink: float) -> None:
    """A pill. It shuts to a line, and the line bends: up for a laugh, down for sleep."""
    arch = f["wink"] if side > 0 and f["wink"] > abs(f["arch"]) else f["arch"]
    shut, bend = clamp(abs(arch) * 2, 0, 1), clamp(abs(arch) * 2 - 1, 0, 1)
    uneven = f["brow"] * side
    size = f["eye_size"] * (1 + uneven * 0.13)
    wide = EYE_W * size
    tall = mix(max(STROKE, EYE_H * size * f["eye_open"]), STROKE, max(clamp(blink, 0, 1), shut))
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    if bend > 0:
        ctx.set_line_width(STROKE)
        up = math.copysign(1, arch)
        _bow(ctx, mix(wide / 2 - STROKE / 2, 16, bend), 6 * up * bend, -14 * up * bend)
        ctx.stroke()
        return
    ctx.rotate(math.radians(f["slant"] * side * -13 if tall > STROKE * 1.5 else 0))
    if tall >= wide:
        ctx.set_line_width(wide)
        ctx.move_to(0, -(tall - wide) / 2)
        ctx.line_to(0, (tall - wide) / 2 + 0.01)
    else:
        ctx.set_line_width(tall)
        ctx.move_to(-(wide - tall) / 2, 0)
        ctx.line_to((wide - tall) / 2, 0)
    ctx.stroke()


def _mouth(ctx: cairo.Context, f: dict[str, float], talk: float) -> None:
    smile = f["smile"]
    grin = clamp(max(f["grin"], talk * 0.7 if smile > 0.2 else 0), 0, 1)
    opened = clamp(max(f["mouth_open"], talk * 0.7 if smile <= 0.2 else 0), 0, 1)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    if grin > 0.05:
        half, drop = mix(11, 18, grin) * f["mouth_width"], mix(5, 20, grin)
        ctx.move_to(-half, -3 * grin)
        ctx.line_to(half, -3 * grin)
        ctx.curve_to(half, drop * 1.25, -half, drop * 1.25, -half, -3 * grin)
        ctx.close_path()
        ctx.set_line_width(STROKE)
        ctx.fill_preserve()
        ctx.stroke()
        return
    half = MOUTH_W / 2 * f["mouth_width"] * (1 - opened * 0.96)
    ctx.set_line_width(mix(STROKE, 21 * f["mouth_width"], opened))
    _bow(ctx, half, -3 * smile, 8 * smile * f["mouth_width"])
    ctx.stroke()


def draw(ctx: cairo.Context, colours: dict[str, str], f: dict[str, float], shape: Shape, *, lift: float = 0,
         squash: float = 1, lean: float = 0, look: tuple[float, float] = (0, 0), blink: float = 0, talk: float = 0,
         size: float = 1, spin: float = 0, low: float | None = None,
         pull: tuple[float, float, float] | None = None, behind: Callable | None = None,
         over: Callable | None = None) -> None:
    """Paints her into the 400 by 400 box the context is scaled to.

    `lift` raises her off the ground, `squash` is her height (her width makes up for it), `lean` is
    degrees around her feet, `spin` degrees around her middle, `size` shrinks all of her. `low` is how far
    under her middle the ground is, for when it is not her own lowest point. `pull` stretches her in any
    direction, as a symmetric matrix (xx, xy, yy). `behind(ctx)` and `over(ctx)` draw with her, in her own
    coordinates: what they paint moves as she moves.
    """
    if size < 0.01:
        return
    ctx.save()
    tall = max(0.5, squash)
    ctx.translate(CENTRE, GROUND - lift)
    ctx.rotate(math.radians(f["tilt"] + lean))
    ctx.scale(size / tall, size * tall)
    middle = GROUND - shape.bottom
    ctx.translate(0, -(shape.bottom if low is None else low))
    if pull:
        xx, xy, yy = pull
        ctx.transform(cairo.Matrix(xx, xy, xy, yy, 0, 0))
    ctx.rotate(math.radians(spin))
    ctx.translate(-CENTRE, -middle)
    if behind:
        behind(ctx)
    ctx.save()
    ctx.translate(CENTRE, middle)
    ctx.new_path()
    for x, y in shape.outline:
        ctx.line_to(x, y)
    ctx.close_path()
    ctx.set_source_rgb(*rgb(colours["body"]))
    ctx.fill()

    ctx.set_source_rgb(*rgb(colours["ink"]))
    gaze_x, gaze_y = clamp(look[0] + f["look_x"], -1, 1), clamp(look[1] + f["look_y"], -1, 1)
    ctx.translate(gaze_x * 12, shape.eyes + gaze_y * 9)  # the whole face goes where she looks
    for side in (-1, 1):
        ctx.save()
        ctx.translate(side * EYE_X * f["eye_gap"] * (1 - 0.06 * gaze_x * side), 0)
        _eye(ctx, f, side, blink)
        ctx.restore()
    ctx.save()
    ctx.translate(gaze_x * 2, MOUTH_DROP)
    _mouth(ctx, f, talk)
    ctx.restore()
    ctx.restore()
    if over:
        over(ctx)
    ctx.restore()
