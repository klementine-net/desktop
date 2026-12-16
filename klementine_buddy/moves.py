"""Her moves: short animations, each a function of time. docs/plugins.md is the guide for writing one.

A move is called in every frame with a `Pose` and `t`, which runs from 0 to just under 1. It sets what it wants
moved; the rest of her goes on as usual, and at the end she finds back by herself. Nothing here keeps
state, so a move looks the same on the desktop, in a test and in a picture.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable

from . import face as faces
from .face import clamp

LAST = 1 - 1e-6  # `t` in the last frame, which always comes; below 1, so that [int(t * 4)] picks one of four

GROUND = 0.17  # how much of a hop she spends pushing off, and again landing

#: What a move can do with her body: the value at rest, and how far it can go.
BODY: dict[str, tuple[float, float, float]] = {
    "x": (0, -140, 140),  # to the side; she is 236 wide
    "lift": (0, 0, 200),  # off the ground
    "lean": (0, -70, 70),  # degrees, around her feet
    "spin": (0, -3600, 3600),  # degrees, all of her around her middle, as in a somersault
    "turn": (0, -3600, 3600),  # degrees, her outline only: the face stays upright
    "squash": (1, 0.5, 1.6),  # her height; her width makes up for it
    "size": (1, 0.2, 1.4),
}


class Pose:
    """What a move makes of her at one moment. Set the names of BODY, any channel of a face
    (face.REST: `mouth_open`, `look_x` ...), `face` and `shape`. What you leave alone stays as it is."""

    def __init__(self, face: dict[str, float], before: float, now: float, room: float = BODY["lift"][2]):
        self.__dict__.update(_face=face, _before=before, _now=now, bursts=[], values={}, room=room)

    def __getattr__(self, name: str) -> Any:
        values, channels = self.__dict__["values"], self.__dict__["_face"]
        if name in values:
            return values[name]
        if name in BODY:
            return BODY[name][0]
        if name in channels:
            return channels[name]
        if name in ("face", "shape"):
            return ""
        raise AttributeError(_unknown(name))

    def __setattr__(self, name: str, value: Any) -> None:
        if name in ("face", "shape"):
            table = faces.FACES if name == "face" else faces.SHAPES
            if value and value not in table:
                raise ValueError(f"there is no {name} {value!r}, only {', '.join(table)}")
        elif name in BODY:
            value = clamp(_number(name, value), *BODY[name][1:])
        elif name in faces.REST:
            value = _number(name, value)
        else:
            raise AttributeError(_unknown(name))
        self.values[name] = value

    def passes(self, when: float) -> bool:
        """True in the one frame in which `t` gets there: for what should happen once."""
        return self._before < min(when, LAST) <= self._now

    def hop(self, t: float, height: float) -> None:
        """Sets `lift` and `squash` for one hop. At 0 and at 1 she is on the ground and at her flattest, so that
        hops follow one another: `me.hop(t * 4 % 1, 30)`. Before 0 she sinks down to it, after 1 she comes to rest."""
        height = min(height, self.room)
        low, long = 1 - 0.028 * math.sqrt(height), 1 + 0.0095 * math.sqrt(height)
        if t < 0:
            self.squash = 1 + (low - 1) * ease(t, -0.35, 0)
        elif t > 1:
            self.squash = 1 + (low - 1) * math.cos((t - 1) * 8.4) * math.exp(-5 * (t - 1))
        elif GROUND < t < 1 - GROUND:
            t = (t - GROUND) / (1 - 2 * GROUND)
            self.lift, self.squash = height * arc(t), 1 + (long - 1) * abs(1 - 2 * t)
        else:  # her head has the same speed on the ground as in the air, and loses it or gains it evenly
            self.squash = low + (long - low) * (min(t, 1 - t) / GROUND) ** 2

    def burst(self, kind: str = "spark", count: int = 6) -> None:
        """Lets some "spark", "heart", "note" or "drop" fly. Use it with `passes`."""
        self.bursts.append((kind, count))


def _unknown(name: str) -> str:
    return f"nothing about her is called {name!r}. There are face, shape, {', '.join([*BODY, *faces.REST])}"


def _number(name: str, value: Any) -> float:
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} is a number, not {value!r}")
    return float(value)


# ---- time, shaped ------------------------------------------------------------------------------


def ease(t: float, start: float = 0, end: float = 1) -> float:
    """0 before `start`, 1 after `end`, and softly from one to the other."""
    t = clamp((t - start) / (end - start), 0, 1)
    return t * t * (3 - 2 * t)


def arc(t: float, start: float = 0, end: float = 1) -> float:
    """The way of something thrown: 0 at `start`, 1 half way, 0 at `end`."""
    t = (t - start) / (end - start)
    return 4 * t * (1 - t) if 0 < t < 1 else 0.0


def wave(t: float, times: float = 1) -> float:
    """So many times to 1, to -1 and back. It begins and ends softly."""
    return math.sin(t * math.tau * times) * min(1, 6 * t, 6 * (1 - t))


# ---- her own -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Move:
    function: Callable[[Pose, float], None]
    seconds: float
    idle: bool = False  # she does it by herself now and then


def nod(me: Pose, t: float) -> None:
    down = max(0, wave(t, 2))
    me.look_y = 1.1 * down
    me.squash = 1 - 0.09 * down


def shake(me: Pose, t: float) -> None:
    me.look_x = 1.2 * wave(t, 2.5)
    me.lean = 6 * wave(t, 2.5)
    me.smile = -0.3


def cheer(me: Pose, t: float) -> None:
    """Turns over once in the air. With something right over her head she twirls on the spot."""
    me.face = "proud"
    if me.room < 60:
        me.squash = 1 - 0.14 * arc(t, 0, 0.3) + 0.07 * arc(t, 0.2, 0.66) - 0.11 * arc(t, 0.58, 0.84) + 0.03 * arc(t, 0.8, 1)
        me.spin = 360 * ease(t, 0.14, 0.62)
    else:
        me.hop((t - 0.19) / 0.55, 120)
        me.spin = 360 * ease(t, 0.27, 0.66)
    if me.passes(0.65):
        me.burst("spark", 8)


def dance(me: Pose, t: float) -> None:
    """From one side to the other, with a little hop on every beat."""
    me.face = "laughing"
    side = wave(t, 2)
    me.x, me.lean = 46 * side, 13 * side
    me.hop(t * 8 % 1, 22)
    if me.passes(0.2) or me.passes(0.5) or me.passes(0.8):
        me.burst("note", 2)


def wiggle(me: Pose, t: float) -> None:
    me.lean = 11 * math.sin(t * math.tau * 4) * (1 - t)
    me.squash = 1 + 0.05 * arc(t)


def stretch(me: Pose, t: float) -> None:
    """Long and thin with her eyes shut, and loose again."""
    up = ease(t, 0.05, 0.4) - ease(t, 0.62, 0.74)
    me.squash = 1 + 0.26 * up - 0.14 * arc(t, 0.7, 0.9)
    me.lean = 7 * up * math.sin(t * 9) + 5 * math.sin(t * 50) * arc(t, 0.74, 1)
    if 0.1 < t < 0.7:
        me.eye_open, me.look_y = 0.1, -0.7


def yawn(me: Pose, t: float) -> None:
    wide = ease(t, 0.12, 0.4) - ease(t, 0.62, 0.85)
    me.shape = "pebble"
    me.squash = 1 + 0.15 * wide - 0.06 * arc(t, 0.8, 1)
    me.eye_open = 1 - 0.9 * ease(t, 0.05, 0.3)
    me.smile, me.mouth_open, me.mouth_width = 0.2, wide, 0.8 + 1.1 * wide
    me.look_y, me.lean = -0.5 * wide, -5 * wide


def heartbeat(me: Pose, t: float) -> None:
    """Lub-dub, three times."""
    me.face = "love"
    beat = t * 3 % 1
    me.size = 1 + 0.11 * arc(beat, 0, 0.3) + 0.07 * arc(beat, 0.32, 0.6)


def droop(me: Pose, t: float) -> None:
    """Sinks, sighs, and one drop falls."""
    down = ease(t, 0, 0.35) - ease(t, 0.8, 1)
    me.face = "sad"
    me.squash, me.lean = 1 - 0.15 * down, -7 * down
    if me.passes(0.45):
        me.burst("drop", 1)


def rock(me: Pose, t: float) -> None:
    """To and fro like a ball that has been nudged."""
    away = math.sin(t * math.tau * 2) * (1 - t) ** 0.7
    me.x = 62 * away
    me.spin = math.degrees(me.x / faces.RADIUS)


def peek(me: Pose, t: float) -> None:
    """Leans out to one side, then to the other, as if something stood in front of you."""
    right, left = ease(t, 0.02, 0.14) - ease(t, 0.4, 0.5), ease(t, 0.5, 0.62) - ease(t, 0.88, 1)
    me.x, me.lean, me.look_x = 34 * (right - left), 17 * (right - left), right - left
    me.brow = right - left
    me.eye_open = 1 + 0.12 * (right + left)


def dress_up(me: Pose, t: float) -> None:
    """Tries on two other shapes, looks down at herself, and prefers her own."""
    me.shape = "square" if 0.04 < t < 0.4 else "flower" if 0.4 <= t < 0.78 else "circle"
    me.look_y = 1 if 0.14 < t < 0.36 or 0.5 < t < 0.7 else 0
    me.look_x = -0.5 if t < 0.4 else 0.5
    if t > 0.5:
        me.smile, me.mouth_width = 1, 1.2


#: By name. Plugins may add more, or put their own in the place of one of these (`her.add_move`).
MOVES: dict[str, Move] = {
    "nod": Move(nod, 0.8),
    "shake": Move(shake, 0.9),
    "cheer": Move(cheer, 1.4),
    "dance": Move(dance, 3.2),
    "wiggle": Move(wiggle, 0.9, idle=True),
    "stretch": Move(stretch, 1.9, idle=True),
    "yawn": Move(yawn, 1.9),
    "heartbeat": Move(heartbeat, 2.2),
    "droop": Move(droop, 2.2),
    "rock": Move(rock, 2.4, idle=True),
    "peek": Move(peek, 2.6, idle=True),
    "dress_up": Move(dress_up, 2.8, idle=True),
}


def rehearse(function: Callable[[Pose, float], None]) -> None:
    """Goes through a move once without her, so that a mistake shows when it is saved."""
    before = -1.0
    for i in range(21):
        t = min(i / 20, LAST)
        function(Pose(dict(faces.REST), before, t), t)
        before = t
