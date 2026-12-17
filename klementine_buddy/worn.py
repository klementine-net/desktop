"""What she wears. It sits on her head, whatever shape that has, and follows her a little late."""

from __future__ import annotations

import math
from typing import Callable

import cairo

from .face import CENTRE, GROUND, Shape, clamp, mix

AIR = 34  # how far it flies off her head at most


def hull(shape: Shape) -> list[tuple[float, float]]:
    """The upper side of a cloth over her, from left to right: it lies over dents."""
    top: list[tuple[float, float]] = []
    for x, y in sorted(shape.outline):
        while len(top) > 1 and (top[-1][0] - top[-2][0]) * (y - top[-2][1]) <= (top[-1][1] - top[-2][1]) * (x - top[-2][0]):
            top.pop()
        top.append((x, y))
    return top


def _height(top: list[tuple[float, float]], x: float) -> float:
    for (x0, y0), (x1, y1) in zip(top, top[1:]):
        if x0 <= x <= x1:
            return mix(y0, y1, (x - x0) / (x1 - x0)) if x1 > x0 else y0
    return top[0][1] if x < top[0][0] else top[-1][1]


def seat(shape: Shape, width: float, tilt: float) -> tuple[float, float, float]:
    """Where something this wide rests on her at this angle: the middle of it, and the angle it gets.
    Her head only gets steeper from left to right, so there is one such place."""
    top, half = hull(shape), width / 2
    low, high = top[0][0] + half, top[-1][0] - half
    if low >= high:  # wider than she is
        return 0.0, shape.top, 0.0

    def slope(x: float) -> float:
        return math.degrees(math.atan2(_height(top, x + half) - _height(top, x - half), width))
    for _ in range(12):
        x = (low + high) / 2
        if slope(x) < tilt:
            low = x
        else:
            high = x
    return x, (_height(top, x - half) + _height(top, x + half)) / 2, clamp(slope(x), -35, 35)


class Worn:
    """One thing she wears: `function(ctx)` paints it standing on (0, 0), `width` wide on her head and
    `height` high. Further up it may stick out `reach` to either side."""

    def __init__(self, function: Callable[[cairo.Context], None], width: float, height: float, tilt: float, reach: float = 0):
        self.function, self.width, self.height, self.tilt, self.reach = function, width, height, tilt, reach
        self.place: list[float] | None = None  # x, y and angle on her, around her middle
        self.air = self.air_speed = self.swing = self.swing_speed = 0.0

    @property
    def moving(self) -> bool:
        return self.air > 0.3 or abs(self.swing_speed) > 2

    def step(self, dt: float, shape: Shape, falling: float, pushed: float) -> None:
        """`falling` is how fast she comes down, `pushed` how fast she goes to the side, both in her units
        a second."""
        goal = seat(shape, self.width, self.tilt)
        if self.place is None:
            self.place = list(goal)
        for i in range(3):
            self.place[i] += (goal[i] - self.place[i]) * clamp(dt * 22, 0, 1)
        for _ in range(4):
            part = dt / 4
            self.air_speed += (900 * (clamp(falling * 0.035, 0, AIR) - self.air) - 26 * self.air_speed) * part
            self.air += self.air_speed * part
            if self.air < 0:  # back on her head, with a little bounce
                self.air, self.air_speed = 0.0, -0.35 * self.air_speed
            self.swing_speed += (-260 * (self.swing + clamp(pushed * 0.016, -16, 16)) - 9 * self.swing_speed) * part
            self.swing += self.swing_speed * part

    def corners(self) -> list[tuple[float, float]]:
        """Its outer points around her middle, so that she does not roll it into the ground."""
        if self.place is None:
            return []
        x, y, angle = self.place
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        return [(x + px * c - py * s, y + px * s + py * c)
                for px, py in ((0, -self.height), (-self.width / 2, 0), (self.width / 2, 0),
                               (-self.reach, -self.height / 2), (self.reach, -self.height / 2))]

    def draw(self, ctx: cairo.Context, shape: Shape) -> None:
        x, y, angle = self.place or seat(shape, self.width, self.tilt)
        ctx.translate(CENTRE + x, GROUND - shape.bottom + y)
        ctx.rotate(math.radians(angle))
        ctx.translate(0, -self.air)
        ctx.rotate(math.radians(self.swing))
        self.function(ctx)
