"""/disco: three seconds of it. Her own move, with the lights behind her."""

import math

from klementine_buddy.moves import arc, ease, wave

LIGHTS = ((0.98, 0.35, 0.55), (0.25, 0.65, 0.98), (1, 0.8, 0.25))


def setup(her):
    until = [0.0]

    def disco(me, t):
        me.face = "laughing"
        me.shape = ("square", "flower", "triangle", "circle")[int(t * 4)]  # a shape for every bar
        beat = t * 8 % 1
        me.lift = 34 * arc(beat, 0.1, 0.9)
        me.lean = 15 * wave(t, 4)
        me.spin = 360 * ease(t, 0.74, 0.86)  # and once around at the end
        if me.passes(0.25) or me.passes(0.5):
            me.burst("note", 3)

    def lights(ctx):
        left = until[0] - her.time
        if left <= 0:
            return
        for i, colour in enumerate(LIGHTS):
            angle = her.time * 2.2 + i * math.tau / 3
            ctx.arc(200 + 96 * math.cos(angle), 190 + 60 * math.sin(angle), 46 * min(1, left * 3), 0, math.tau)
            ctx.set_source_rgba(*colour, 0.85)
            ctx.fill()

    def start(_text=""):
        until[0] = her.time + 3.2
        her.move("disco")

    her.add_move("disco", disco, seconds=3.2)
    her.draw(lights, where="behind")
    her.command("disco", start, help="three seconds of it")
