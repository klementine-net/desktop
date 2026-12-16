"""How she moves: springs, hops, breath, blinks, what she does in each mood, and what she throws.

`Motion.step(dt)` advances her by a fraction of a second; `Motion.draw(ctx)` paints her where she is.
It knows nothing about windows, so the same code runs on the desktop, in the tests and in
tools/render.py, which renders it frame by frame.
"""

from __future__ import annotations

import math
import random
from typing import Callable

import cairo

from . import face as faces
from .face import CENTRE, GROUND, RADIUS, Shape, clamp, mix
from .moves import BODY, LAST, MOVES, Move, Pose
from .worn import Worn

STEP = 1 / 120
CROUCH = 0.12  # seconds she gathers herself before a hop
CROUCH_SQUASH = 0.88
HOP_FAR = 210  # pixels; a longer way is several hops
HOP_SPEED = 520
ROLL_SPEED = 230
KICK = 2.4  # how much a new shape shakes her
EXPRESSION = 0.22  # seconds from one face to the next
BLINK_SHUT, BLINK_OPEN = 0.07, 0.14

#: The shapes she goes through while she thinks, and how long each one lasts.
THOUGHTS = ("triangle", "square", "pentagon", "flower", "pebble")
THOUGHT_LASTS = 1.1

#: What she is doing, and the face that goes with it. Exactly one at a time.
MOODS = {
    "resting": "happy",
    "listening": "listening",
    "thinking": "thinking",
    "running": "busy",
    "talking": "happy",
    "asking": "curious",
    "asleep": "asleep",
}


class Spring:
    """A damped spring: it runs after `target` and may swing past it."""

    def __init__(self, value: float, stiffness: float, damping: float):
        self.value = self.target = value
        self.velocity = 0.0
        self.stiffness, self.damping = stiffness, damping

    def step(self, dt: float) -> None:
        self.velocity += (-self.stiffness * (self.value - self.target) - self.damping * self.velocity) * dt
        self.value += self.velocity * dt


def ease_out(t: float) -> float:
    return 1 - (1 - clamp(t, 0, 1)) ** 4


class Motion:
    """Her body. `x` and `y` are the point on the ground she stands on, in pixels; `size` is how wide
    she is as a circle."""

    def __init__(self, size: float, colours: dict[str, str], rng: random.Random | None = None):
        self.size, self.colours = size, colours
        self.random = rng or random.Random()
        self.calm = False
        self.x = self.y = 0.0
        self.time = 0.0
        self.mood = "resting"
        self.level = 0.0  # how loud it is while she listens, 0..1
        self.extras: list[tuple[str, Callable]] = []  # plugins' drawings: ("over" or "behind", function)
        self.worn: list[Worn] = []
        self.ceiling = False  # something is right over her head: no high jumps
        self.squash = Spring(1, 320, 16)
        self.lean = Spring(0, 260, 26)
        self.turn = Spring(0, 90, 13)  # of her shape, not of her face
        self.morph = Spring(1, 210, 17)  # from the last shape (0) to this one (1), and a little past it
        self.size_spring = Spring(1, 260, 17)
        self._gaze = [0.0, 0.0]
        self._gaze_goal = (0.0, 0.0)
        self._gaze_until = 0.0
        self._next_glance = 4.0
        self._from = self._to = faces.face("happy")
        self._progress = 1.0
        self._from_shape = self._to_shape = faces.SHAPES["circle"]
        self._thought = 0
        self._next_thought = 0.0
        self._held: tuple[str, float] | None = None  # a face for a while, and until when
        self._blink_at, self._next_blink = -1.0, 2.0
        self._talk_until, self._talk = 0.0, 0.0
        self._hops: list[tuple[float, float, float]] = []  # still to go: x, y, height
        self._hop: dict | None = None
        self._roll: dict | None = None
        self._lift = 0.0  # pixels
        self._move: tuple[Move, float] | None = None  # and when it began
        self._move_seen = -1.0  # how far into it she was in the last frame
        self._body = {name: rest for name, (rest, _, _) in BODY.items()}  # what moves do to her, right now
        self._channels: dict[str, list[float]] = {}  # to her face: the value, and how much it counts (0..1)
        self._move_face = self._move_shape = ""
        self._rocking = 0.0  # 0..1: she is at work
        self._drift = [Spring(0, 240, 15), Spring(0, 240, 15)]  # her face comes a little late
        self._before = (0.0, 0.0)  # where she was: to the side and up, in her own units
        self._next_bounce = 5.0
        self._dragged: tuple[float, float] | None = None
        self._vx = 0.0
        self._particles: list[dict] = []
        self._next_z = 0.0
        self._level = 0.0

    # ---- what others ask of her ----------------------------------------------------------------

    @property
    def scale(self) -> float:
        return self.size / (2 * faces.RADIUS)

    @property
    def hopping(self) -> bool:
        return self._hop is not None or self._roll is not None or bool(self._hops)

    @property
    def head(self) -> float:
        """Where her head ends on the screen, whatever shape she takes and whatever she wears."""
        return self.y - self.size * 1.14 - max((worn.height - 14 for worn in self.worn), default=0) * self.scale

    @property
    def performing(self) -> bool:
        """Whether she is in one of her moves."""
        return self._move is not None

    @property
    def lift(self) -> float:
        """How far above the ground she is, in pixels."""
        return self._lift + self._raise * self.scale

    @property
    def aside(self) -> float:
        """How far to the side of her place a move has taken her, in pixels."""
        return self._body["x"] * self.scale

    @property
    def lively(self) -> bool:
        """Whether something moves that needs every frame; only breathing does not."""
        return bool(self._dragged or self._particles or self._progress < 1 or self._blink_at >= 0 or self._talking
                    or self._move or self._unsettled or any(worn.moving for worn in self.worn)
                    or any(abs(drift.velocity) > 0.1 for drift in self._drift)
                    or self.mood in ("listening", "thinking", "running") and not self.calm
                    or abs(self.squash.velocity) > 0.02 or abs(self.lean.velocity) > 1 or abs(self.turn.velocity) > 1
                    or abs(self.morph.velocity) > 0.01 or abs(self.size_spring.velocity) > 0.01
                    or any(abs(goal - now) > 0.01 for goal, now in zip(self._looking_at, self._gaze)))

    @property
    def _looking_at(self) -> tuple[float, float]:
        return self._gaze_goal if self.time < self._gaze_until else (0.0, 0.0)

    def set_mood(self, mood: str) -> None:
        if mood != self.mood:
            self.mood = mood
            self._held = None
            self.stop()
            self._gaze_until = 0.0
            if mood == "asleep":
                self._next_z = self.time + 1.2
            if mood == "thinking":
                self._thought, self._next_thought = 0, self.time + THOUGHT_LASTS
            elif self.turn.target:  # all the way round to where she was, whichever is nearer
                self.turn.value -= 360 * round(self.turn.value / 360)
                self.turn.target = 0

    def appear(self) -> None:
        """Pops up out of nothing."""
        if not self.calm:
            self.size_spring.value, self.size_spring.velocity = 0.0, 0.0

    def move(self, name: str) -> None:
        """Does one of her moves (moves.MOVES). It goes on top of whatever else she does."""
        if not self.calm:
            self._move, self._move_seen = (MOVES[name], self.time), -1.0

    def stop(self) -> None:
        """Ends the move she is in; she finds back from wherever it left her."""
        self._move, self._move_face, self._move_shape = None, "", ""
        for name in ("spin", "turn"):  # not all the way back
            self._body[name] -= 360 * round(self._body[name] / 360)

    def show(self, name: str, seconds: float = 2.5) -> None:
        """Makes a face for a while, whatever she is doing."""
        self._held = (name, self.time + seconds)

    def look(self, x: float, y: float, seconds: float = 0.4) -> None:
        """Looks that way (-1..1) for a while."""
        self._gaze_goal, self._gaze_until = (clamp(x, -1, 1), clamp(y, -1, 1)), self.time + seconds

    def talk(self, seconds: float = 0.18) -> None:
        """Her mouth moves for this long; call it for every piece of speech."""
        self._talk_until = max(self._talk_until, self.time) + seconds
        self._talk_until = min(self._talk_until, self.time + 1.2)

    def place(self, x: float, y: float) -> None:
        self.x, self.y = x, y
        self._hops, self._hop, self._roll, self._lift = [], None, None, 0.0

    def hop(self, x: float, y: float | None = None) -> None:
        """Hops to a place, in as many hops as it takes."""
        y = self.y if y is None else y
        if self.calm:
            self.place(x, y)
            return
        far = math.hypot(x - self.x, y - self.y)
        if far < 3:
            return
        self.look((x > self.x) - (x < self.x), 0, 0.5)
        steps = max(1, math.ceil(far / HOP_FAR))
        self._hops = [(mix(self.x, x, i / steps), mix(self.y, y, i / steps), clamp(far / steps * 0.32, 18, 70))
                      for i in range(1, steps + 1)]

    def roll(self, x: float) -> None:
        """Rolls to a place. A short way is a hop: she wants to end up on her feet."""
        round_once = math.pi * self.size
        times = round(abs(x - self.x) / round_once)
        if self.calm or times < 1 or abs(x - self.x) < 0.7 * round_once:
            self.hop(x)
            return
        self._hops, self._hop = [], None
        self._roll = dict(x0=self.x, x1=x, turns=math.copysign(times, x - self.x), at=0.0,
                          takes=max(0.9, abs(x - self.x) / ROLL_SPEED))

    def bounce(self, times: int = 1, height: float = 14) -> None:
        """Hops on the spot."""
        if not self.calm and not self.hopping:
            self._hops = [(self.x, self.y, height * 0.6 ** i) for i in range(times)]

    def grab(self) -> None:
        self._hops, self._hop, self._roll = [], None, None
        self.stop()
        self._dragged = (self.x, self.y)
        self._held = ("surprised", self.time + 0.7)

    def drag(self, x: float, y: float) -> None:
        self._dragged = (x, y)

    def drop(self) -> None:
        if self._dragged:
            self._dragged = None
            self.squash.velocity -= 5
            self.show("laughing" if not self.calm else "happy", 0.9)

    def burst(self, kind: str, count: int = 6) -> None:
        """Lets some "heart", "spark", "note" or "drop" fly."""
        if self.calm:
            return
        for i in range(count):
            if kind == "drop":  # off her sides, and down
                side = 1 if i % 2 == 0 else -1
                self._emit(kind, CENTRE + side * 96, 190, side * mix(70, 130, self.random.random()), -170, life=0.75,
                           size=mix(18, 24, self.random.random()), wait=i * 0.09)
                continue
            angle = mix(-2.6, -0.54, (i + 0.5 + self.random.uniform(-0.2, 0.2)) / count)
            speed = mix(110, 220, self.random.random())
            self._emit(kind, CENTRE + math.cos(angle) * 120, 190 + math.sin(angle) * 90,
                       math.cos(angle) * speed, math.sin(angle) * speed, life=mix(0.8, 1.3, self.random.random()),
                       size=mix(14, 24, self.random.random()), wait=i * 0.04)

    def _emit(self, kind: str, x: float, y: float, vx: float, vy: float, life: float, size: float, wait: float = 0) -> None:
        self._particles.append(dict(kind=kind, x=x, y=y, vx=vx, vy=vy, age=-wait, life=life, size=size,
                                    turn=self.random.uniform(-0.4, 0.4)))

    # ---- time ----------------------------------------------------------------------------------

    def step(self, dt: float) -> None:
        """Advances her. Long gaps (a suspended laptop) are cut short."""
        left = min(dt, 0.1)
        while left > 1e-6:
            self._tick(min(STEP, left))
            left -= STEP
        self._perform(min(dt, 0.1))

    def _tick(self, dt: float) -> None:
        self.time += dt
        before = self.x
        self._travel(dt)
        self._vx = mix(self._vx, (self.x - before) / dt, clamp(dt * 14, 0, 1))
        self._sway()
        for spring in (self.squash, self.lean, self.turn, self.morph, self.size_spring):
            spring.step(dt)
        self._express(dt)
        self._idle()
        self._level = mix(self._level, self.level if self.mood == "listening" else 0, clamp(dt * 16, 0, 1))
        for p in self._particles:
            p["age"] += dt
            if p["age"] > 0:
                p["x"] += p["vx"] * dt
                p["y"] += p["vy"] * dt
                if p["kind"] != "z":  # a snore drifts on, everything else is thrown and slows down
                    p["vx"] *= 1 - 1.4 * dt
                    p["vy"] *= 1 - 1.4 * dt
                    p["vy"] += (1100 if p["kind"] == "drop" else 0) * dt
        self._particles = [p for p in self._particles if p["age"] < p["life"]]

    def _perform(self, dt: float) -> None:
        """What her move wants of her in this frame, and everything that follows her a little late."""
        if dt <= 0:
            return
        goal: dict[str, float] = {}
        if self._move:
            move, began = self._move
            t = min((self.time - began) / move.seconds, LAST)
            if self._move_seen == LAST or self._dragged:
                self.stop()
            else:
                pose = Pose(self._plain_face(), self._move_seen, t)
                self._move_seen = t
                move.function(pose, t)
                goal = pose.values
                self._move_face, self._move_shape = pose.face, pose.shape
                for kind, count in pose.bursts:
                    self.burst(kind, count)
        near = 1 - math.exp(-dt * (45 if self._move else 14))  # softens the beginning, the end and every jump
        for name, (rest, _, _) in BODY.items():
            self._body[name] += (float(goal.get(name, rest)) - self._body[name]) * near
            if not self._move and abs(self._body[name] - rest) < 0.002:
                self._body[name] = rest
        for name in [n for n in goal if n in faces.REST]:
            held = self._channels.setdefault(name, [float(goal[name]), 0.0])
            held[0] += (float(goal[name]) - held[0]) * (near if held[1] else 1)
        for name, held in list(self._channels.items()):
            held[1] = clamp(held[1] + (dt if name in goal else -dt) / 0.12, 0, 1)
            if not held[1]:
                del self._channels[name]

        side, up = self.x / self.scale + self._body["x"], (self._lift - self.y) / self.scale + self._raise
        sideways, upwards = (side - self._before[0]) / dt, (up - self._before[1]) / dt
        self._before = (side, up)
        if abs(sideways) > 9000 or abs(upwards) > 9000:  # she was put somewhere else
            sideways = upwards = 0.0
        for drift, speed in zip(self._drift, (-sideways, upwards)):
            drift.target = clamp(speed * 0.0007, -0.9, 0.9) if not self.calm else 0
            for _ in range(4):
                drift.step(dt / 4)
        if self.worn:
            shape = self.shape
            for worn in self.worn:
                worn.step(dt, shape, -upwards if not self.calm else 0, sideways if not self.calm else 0)

    @property
    def _raise(self) -> float:
        """How far a move lifts her, in her own units."""
        return min(self._body["lift"], 10) if self.ceiling else self._body["lift"]

    @property
    def _unsettled(self) -> bool:
        return bool(self._channels) or any(self._body[name] != rest for name, (rest, _, _) in BODY.items())

    def _travel(self, dt: float) -> None:
        if self._dragged:
            goal_x, goal_y = self._dragged
            self.x += (goal_x - self.x) * clamp(dt * 40, 0, 1)
            self.y += (goal_y - self.y) * clamp(dt * 40, 0, 1)
            self._lift = 0
            self.squash.target = 1.09  # she hangs from where you hold her
            if abs(self._vx) > 900:
                self._held = ("scared", self.time + 0.5)
            return
        if self._roll:
            roll = self._roll
            roll["at"] = min(1, roll["at"] + dt / roll["takes"])
            self.x = mix(roll["x0"], roll["x1"], roll["at"] ** 2 * (3 - 2 * roll["at"]))
            if roll["at"] >= 1:
                self._roll = None
            return
        if self._hop is None:
            self._lift = 0
            self.squash.target = 1
            if not self._hops:
                return
            x, y, height = self._hops.pop(0)
            far = math.hypot(x - self.x, y - self.y)
            self._hop = dict(x0=self.x, y0=self.y, x1=x, y1=y, height=height, at=0.0,
                             takes=clamp(far / HOP_SPEED, 0.34, 0.5) if far > 1 else 0.2 + math.sqrt(height) * 0.026)
        hop = self._hop
        hop["at"] += dt
        if hop["at"] < CROUCH:
            self.squash.target = CROUCH_SQUASH
            return
        t = (hop["at"] - CROUCH) / hop["takes"]
        if t < 1:
            self.x, self.y = mix(hop["x0"], hop["x1"], t), mix(hop["y0"], hop["y1"], t)
            self._lift = 4 * hop["height"] * t * (1 - t)
            speed = abs(4 * hop["height"] * (1 - 2 * t) / hop["takes"])
            self.squash.target = min(1.2, 1 + speed * 0.00032)
            return
        self.x, self.y, self._lift = hop["x1"], hop["y1"], 0
        landing = 4 * hop["height"] / hop["takes"]
        self.squash.value = max(0.78, 1 - landing * 0.00042)  # she lands: flat, and wobbles back
        self.squash.velocity = 0
        self._hop = None

    def _sway(self) -> None:
        lean = clamp(self._vx * (0.05 if self._dragged else 0.024), -24, 24)
        if not self.calm:
            if self.mood == "thinking":
                lean += 2.5 * math.sin(self.time * 2.6)
            elif self.mood == "running" and not self.hopping:
                self.squash.target = 1.02 - 0.05 * abs(math.cos(self.time * 8))  # flat whenever she comes down on a side
            elif self.mood == "listening":
                self.squash.target = 1 + 0.08 * self._level
            elif self._talking:
                lean += 1.4 * math.sin(self.time * 7)
        self._rocking = clamp(self._rocking + (0.02 if self.mood == "running" and not self.calm else -0.04), 0, 1)
        self.lean.target = lean if not self._roll else 0

    @property
    def _talking(self) -> bool:
        return self.time < self._talk_until

    def _express(self, dt: float) -> None:
        if self._held and self.time > self._held[1]:
            self._held = None
        name = self._move_face or (self._held[0] if self._held else MOODS[self.mood])
        goal = faces.face(name if name in faces.FACES else "happy")
        if goal != self._to:
            self._from, self._to, self._progress = self._face(), goal, 0.0
        self._progress = min(1, self._progress + dt / EXPRESSION)

        shape = faces.shape_of(name if name in faces.FACES else "happy")
        if self.mood == "thinking" and not self._held and not self.calm:
            if self.time > self._next_thought:
                self._thought = (self._thought + 1) % len(THOUGHTS)
                self._next_thought = self.time + THOUGHT_LASTS
                self.turn.target += 72
            shape = faces.SHAPES[THOUGHTS[self._thought]]
        shape = faces.SHAPES.get(self._move_shape, shape)
        if shape is not self._to_shape:
            self.squash.velocity += 0 if self.calm else KICK
            self._from_shape, self._to_shape = self._morphing(), shape
            self.morph.value, self.morph.velocity = (1.0, 0.0) if self.calm else (0.0, 0.0)

        syllable = abs(math.sin(self.time * 13)) * (0.55 + 0.45 * math.sin(self.time * 4.1))
        self._talk = mix(self._talk, syllable if self._talking else 0, clamp(dt * 30, 0, 1))

        if self._blink_at < 0 and self.time > self._next_blink:
            self._blink_at = self.time
        elif self._blink_at >= 0 and self.time - self._blink_at > BLINK_SHUT + BLINK_OPEN:
            self._blink_at = -1.0
            again = self.random.random() < 0.2
            self._next_blink = self.time + (0.06 if again else self.random.uniform(2.6, 6))

        goal_x, goal_y = self._looking_at
        self._gaze[0] += (goal_x - self._gaze[0]) * clamp(dt / 0.05, 0, 1)
        self._gaze[1] += (goal_y - self._gaze[1]) * clamp(dt / 0.05, 0, 1)

    def _idle(self) -> None:
        if self.mood == "asleep":
            if self.time > self._next_z and not self.calm:
                self._emit("z", 300, 178, 24, -42, life=2.6, size=20)
                self._next_z = self.time + 1.7
            return
        if self.mood != "resting" or self._dragged or self._held or self._move or self.hopping:
            self._next_bounce = max(self._next_bounce, self.time + 3)
            return
        if self.time > self._next_glance:
            self.look(self.random.uniform(-1, 1), self.random.uniform(-0.7, 0.4), self.random.uniform(0.5, 1.4))
            self._next_glance = self.time + self.random.uniform(3, 8)
        if self.time > self._next_bounce:
            alone = [name for name, move in MOVES.items() if move.idle]
            if alone and self.random.random() < 0.6:
                self.move(self.random.choice(alone))
            else:
                self.bounce(2 if self.random.random() < 0.3 else 1, 9)
            self._next_bounce = self.time + self.random.uniform(9, 18)

    # ---- what can be seen ----------------------------------------------------------------------

    def _morphing(self) -> Shape:
        if self._from_shape is self._to_shape or abs(self.morph.value - 1) < 0.002 and abs(self.morph.velocity) < 0.02:
            return self._to_shape
        return faces.blend_shapes(self._from_shape, self._to_shape, self.morph.value)

    @property
    def shape(self) -> Shape:
        """Her outline right now."""
        shape = self._morphing()
        if abs(turn := self.turn.value + self._body["turn"]) > 0.05:
            shape = faces.turned(shape, turn)
        if self.mood == "listening" and not self.calm:
            shape = faces.rippled(shape, 0.012 + 0.075 * self._level, self.time)
        return shape

    def _plain_face(self) -> dict[str, float]:
        return faces.blend(self._from, self._to, ease_out(self._progress))

    def _face(self) -> dict[str, float]:
        face = self._plain_face()
        for name, (value, counts) in self._channels.items():
            face[name] = mix(face[name], value, counts)
        return face

    @property
    def _spin(self) -> float:
        """How far all of her is turned around her middle, in degrees."""
        spin = self._body["spin"] + 5 * self._rocking * math.sin(self.time * 8)
        if self._roll:
            t = self._roll["at"]
            spin += 360 * self._roll["turns"] * t * t * (3 - 2 * t)
        return spin

    def _low(self, shape: Shape, spin: float) -> float:
        """How far under her middle she touches the ground when she is turned like this."""
        if abs(spin) < 0.05:
            return shape.bottom
        c, s = math.cos(math.radians(spin)), math.sin(math.radians(spin))
        points = [*shape.outline, *(corner for worn in self.worn for corner in worn.corners())]
        return max(x * s + y * c for x, y in points)

    @property
    def _blink(self) -> float:
        if self._blink_at < 0:
            return 0.0
        t = self.time - self._blink_at
        return ease_out(t / BLINK_SHUT) if t < BLINK_SHUT else 1 - ease_out((t - BLINK_SHUT) / BLINK_OPEN)

    def draw(self, ctx: cairo.Context) -> None:
        """Paints her with her ground point at the context's origin, in pixels."""
        ctx.save()
        ctx.scale(self.scale, self.scale)
        ctx.translate(-CENTRE, -GROUND)
        period = 5.6 if self.mood == "asleep" else 3.2
        breath = (0.03 if self.mood == "asleep" else 0.013) * math.sin(self.time * math.tau / period)
        extras = {where: [f for w, f in self.extras if w == where] for where in ("over", "behind")}

        def all_of(functions: list[Callable]) -> Callable | None:
            def paint(c: cairo.Context) -> None:
                for function in functions:
                    c.save()
                    function(c)
                    c.restore()
                    c.new_path()
            return paint if functions else None

        for p in self._particles:  # they come out from behind her
            if p["age"] > 0:
                self._draw_particle(ctx, p)
        shape, spin, body = self.shape, self._spin, self._body
        extras["over"] += [lambda c, worn=worn: worn.draw(c, shape) for worn in self.worn]
        ctx.translate(body["x"], 0)
        faces.draw(ctx, self.colours, self._face(), shape, lift=self._lift / self.scale + self._raise,
                   squash=(self.squash.value + breath) * body["squash"], lean=self.lean.value + body["lean"],
                   look=(self._gaze[0] + self._drift[0].value, self._gaze[1] + self._drift[1].value),
                   blink=self._blink, talk=self._talk, size=max(0.0, self.size_spring.value * body["size"]),
                   spin=spin, low=self._low(shape, spin), behind=all_of(extras["behind"]), over=all_of(extras["over"]))
        ctx.restore()

    def _draw_particle(self, ctx: cairo.Context, p: dict) -> None:
        """All of them in her own colour and flat: what she throws is a piece of her."""
        s = p["size"] * ease_out(min(1, p["age"] / 0.25)) * (1 - clamp((p["age"] / p["life"] - 0.7) / 0.3, 0, 1))
        if s <= 0.2:
            return
        ctx.save()
        ctx.new_path()
        ctx.translate(p["x"], p["y"])
        ctx.rotate(p["turn"])
        ctx.set_source_rgb(*faces.rgb(self.colours["body"]))
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        if p["kind"] == "z":
            ctx.set_line_width(s * 0.36)
            for x, y in ((-0.5, -0.6), (0.5, -0.6), (-0.5, 0.6), (0.5, 0.6)):
                ctx.line_to(x * s, y * s)
            ctx.stroke()
        elif p["kind"] == "note":
            ctx.set_line_width(s * 0.28)
            for x, y in ((0.25, 0.6), (0.25, -0.9), (0.75, -0.5)):
                ctx.line_to(x * s, y * s)
            ctx.stroke()
            ctx.arc(0, 0.65 * s, s * 0.34, 0, math.tau)
            ctx.fill()
        else:
            shape = faces.SHAPES[{"heart": "heart", "drop": "drop"}.get(p["kind"], "circle")]
            size = s / faces.RADIUS * (0.62 if p["kind"] == "spark" else 1)
            for x, y in shape.outline[::4]:
                ctx.line_to(x * size, y * size)
            ctx.close_path()
            ctx.fill()
        ctx.restore()

    @property
    def settled(self) -> Shape:
        """The shape she has, or is about to have."""
        return self._to_shape

    def slices(self, count: int = 16) -> list[tuple[float, float, float, float]]:
        """Her body as flat rectangles (left, top, width, height) around her ground point, in pixels."""
        shape, unit = self._to_shape, self.scale
        high = (shape.bottom - shape.top) / count
        out = []
        for i in range(count):
            top = shape.top + i * high
            row = [x for x, y in shape.outline if top - 3 <= y <= top + high + 3]
            if row:
                out.append((min(row) * unit + self.aside, (top - shape.bottom) * unit - self.lift, (max(row) - min(row)) * unit, high * unit))
        return out
