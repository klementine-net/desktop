"""A party hat."""

import math


def setup(her):
    def hat(ctx):
        # It stands on (0, 0) and is 96 wide. The brim bends down, around her head.
        ctx.move_to(-48, 0)
        ctx.line_to(0, -116)
        ctx.line_to(48, 0)
        ctx.curve_to(26, 17, -26, 17, -48, 0)
        ctx.close_path()
        ctx.set_source_rgb(0.25, 0.38, 0.9)
        ctx.fill_preserve()
        ctx.save()
        ctx.clip()
        ctx.set_source_rgb(0.6, 0.74, 1)
        ctx.set_line_width(19)
        for y in (-58, -8):
            ctx.move_to(-60, y + 12)
            ctx.line_to(60, y - 20)
            ctx.stroke()
        ctx.restore()
        ctx.arc(0, -114, 17, 0, math.tau)
        ctx.set_source_rgb(1, 0.79, 0.27)
        ctx.fill()

    her.wear(hat, width=96, height=131, tilt=12)
    her.know("You are wearing a party hat.")
