#!/usr/bin/python3
"""Pictures and film clips of her, frame by frame, without a window.

    tools/render.py faces docs/faces.png
    tools/render.py move dance out/dance.png                      one move, in twelve pictures
    tools/render.py move jelly out/jelly.png my_plugin.py ...     with these plugins loaded
    tools/render.py film tools/scenes/day.py out/day.mov          transparent (ProRes 4444)
    tools/render.py film tools/scenes/day.py out/day.mp4 '#f7f2ec'  on a colour

A scene is a Python file with SIZE (width, height), SECONDS, `start(her)` and CUES, a list of
(second, function(her)); `every(her, t)` is called before each frame if it is there. `her` is a
klementine_desktop.motion.Motion. Film needs ffmpeg.
"""

import math
import random
import runpy
import subprocess
import sys
from pathlib import Path

import cairo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from klementine_desktop import face  # noqa: E402
from klementine_desktop.config import Config, data_dir  # noqa: E402
from klementine_desktop.motion import Motion  # noqa: E402
from klementine_desktop.moves import MOVES  # noqa: E402
from klementine_desktop.plugins import Her, load  # noqa: E402

COLOURS = {"body": "#ff8432", "ink": "#24231d"}
FPS = 60


def faces(target: str, columns: int = 7, cell: int = 220) -> None:
    rows = math.ceil(len(face.FACES) / columns)
    sheet = cairo.ImageSurface(cairo.FORMAT_ARGB32, columns * cell, rows * cell)
    ctx = cairo.Context(sheet)
    ctx.set_source_rgb(*face.rgb("#f7f2ec"))
    ctx.paint()
    ctx.select_font_face("sans-serif")
    ctx.set_font_size(15)
    for i, name in enumerate(face.FACES):
        ctx.save()
        ctx.translate(i % columns * cell, i // columns * cell)
        ctx.save()
        ctx.translate(cell * 0.11, cell * -0.02)
        ctx.scale(cell / 400 * 0.78, cell / 400 * 0.78)
        face.draw(ctx, COLOURS, face.face(name), face.shape_of(name), lift=-45)
        ctx.restore()
        ctx.set_source_rgb(*face.rgb(COLOURS["ink"]))
        ctx.move_to((cell - ctx.text_extents(name).x_advance) / 2, cell - 16)
        ctx.show_text(name)
        ctx.restore()
    sheet.write_to_png(target)


class Stage:
    """What a plugin gets in the place of the app: her, the settings, and nothing that could happen later."""

    def __init__(self, her: Motion):
        self.motion, self.config, self.data = her, Config.load(), data_dir()

    def __getattr__(self, _name: str) -> object:
        return lambda *_args, **_more: lambda: None


def dress(her: Motion, plugins: list[str]) -> list[Her]:
    """Loads these plugins for her."""
    loaded = [load(Stage(her), Path(path)) for path in plugins]
    for plugin in loaded:
        if plugin.trouble:
            raise SystemExit(plugin.trouble)
    return [plugin.her for plugin in loaded]


def move(name: str, target: str, *plugins: str, columns: int = 6, rows: int = 2, cell: int = 250) -> None:
    her = Motion(96, COLOURS, random.Random(2))
    her._next_bounce = her._next_glance = her._next_blink = 1e9
    dress(her, list(plugins))
    if name not in MOVES:
        raise SystemExit(f"There is no move {name!r}, only {', '.join(MOVES)}")
    for _ in range(FPS):
        her.step(1 / FPS)
    sheet = cairo.ImageSurface(cairo.FORMAT_ARGB32, columns * cell, rows * cell)
    ctx = cairo.Context(sheet)
    ctx.set_source_rgb(*face.rgb("#f7f2ec"))
    ctx.paint()
    ctx.set_font_size(13)
    her.move(name)
    frames, pictures = round(MOVES[name].seconds * FPS), columns * rows
    due = [round((i + 0.5) / pictures * frames) for i in range(pictures)]
    for frame in range(frames):
        her.step(1 / FPS)
        for i in [i for i, at in enumerate(due) if at == frame]:
            ctx.save()
            ctx.rectangle(i % columns * cell, i // columns * cell, cell, cell)
            ctx.clip()
            ctx.translate(i % columns * cell, i // columns * cell)
            ctx.set_source_rgb(*face.rgb("#d8cfbf"))
            ctx.rectangle(0, cell - 34, cell, 2)  # the ground
            ctx.fill()
            ctx.set_source_rgb(*face.rgb(COLOURS["ink"]))
            ctx.move_to(10, cell - 12)
            ctx.show_text(f"{frame / frames:.2f}")
            ctx.translate(cell / 2, cell - 34)
            her.draw(ctx)
            ctx.restore()
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    sheet.write_to_png(target)


def film(scene_file: str, target: str, background: str = "") -> None:
    scene = runpy.run_path(scene_file)
    width, height = scene["SIZE"]
    her = Motion(scene.get("HER", 240), COLOURS, random.Random(scene.get("SEED", 5)))
    her._next_bounce = her._next_glance = 1e9  # in a film she does only what the scene says
    scene["start"](her)
    cues = sorted(scene["CUES"], key=lambda cue: cue[0])
    codec = (["-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", "-movflags", "+faststart"] if background
             # Cairo multiplies colours with their alpha, films do not.
             else ["-vf", "format=gbrap,unpremultiply=inplace=1", "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le"])
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    out = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{width}x{height}",
                            "-r", str(FPS), "-i", "-", *codec, target], stdin=subprocess.PIPE)
    for frame in range(round(scene["SECONDS"] * FPS)):
        t = frame / FPS
        while cues and cues[0][0] <= t:
            cues.pop(0)[1](her)
        if "every" in scene:
            scene["every"](her, t)
        her.step(1 / FPS)
        picture = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        ctx = cairo.Context(picture)
        if background:
            ctx.set_source_rgb(*face.rgb(background))
            ctx.paint()
        ctx.translate(her.x, her.y)
        her.draw(ctx)
        picture.flush()
        out.stdin.write(bytes(picture.get_data()))
    out.stdin.close()
    if out.wait():
        raise SystemExit("ffmpeg did not finish")


if __name__ == "__main__":
    acts = {"faces": faces, "move": move, "film": film}
    if len(sys.argv) < 3 or sys.argv[1] not in acts:
        raise SystemExit(__doc__)
    acts[sys.argv[1]](*sys.argv[2:])
