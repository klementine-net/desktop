"""Everything she does in half a minute: she pops up, hops, listens, thinks, works, is proud, is
petted and falls asleep."""

import math

SIZE, SECONDS, HER = (1920, 1080), 28, 300


def start(her):
    her.place(500, 760)
    her.appear()


def proud(her):
    her.set_mood("resting")
    her.show("proud", 2)
    her.bounce(2, 40)
    her.burst("spark", 8)


def petted(her):
    her.show("love", 2.4)
    her.burst("heart", 7)
    her.bounce(1, 20)


CUES = [
    (1.0, lambda her: her.hop(960)),
    (2.6, lambda her: her.look(-1, -0.3, 0.6)),
    (3.3, lambda her: her.look(1, -0.3, 0.6)),
    (4.2, lambda her: her.set_mood("listening")),
    (7.0, lambda her: her.set_mood("thinking")),
    (12.6, lambda her: her.set_mood("running")),
    (14.6, proud),
    (17.2, petted),
    (20.2, lambda her: her.show("surprised", 1.2)),
    (21.6, lambda her: her.show("curious", 1.2)),
    (23.0, lambda her: her.show("wink", 1.2)),
    (24.4, lambda her: her.set_mood("asleep")),
]


def every(her, t):
    her.level = max(0, math.sin(t * 9) * math.sin(t * 2.3))
