"""A party hat that bobs a little."""

import math


def setup(her):
    def hat(ctx):
        top = 320 - her.outline.bottom + her.outline.top  # it sits on whatever shape she has
        ctx.translate(200, top + 14)
        ctx.rotate(0.12 + 0.05 * math.sin(her.time * 5))
        ctx.move_to(-38, 0)
        ctx.line_to(0, -84)
        ctx.line_to(38, 0)
        ctx.close_path()
        ctx.set_source_rgb(0.36, 0.42, 0.95)
        ctx.fill()
        ctx.arc(0, -84, 12, 0, math.tau)
        ctx.set_source_rgb(1, 0.83, 0.3)
        ctx.fill()

    her.draw(hat, above=82)  # so that her bubble makes room for it
    her.know("You are wearing a party hat.")
