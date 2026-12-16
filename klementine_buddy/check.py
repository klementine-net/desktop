"""What has to work before she restarts into a changed source. Run by `klementine reload`, in a
process of its own; a traceback is what the model gets to see."""

from __future__ import annotations

import compileall
import importlib
import random
from pathlib import Path


def check() -> None:
    here = Path(__file__).parent
    if not compileall.compile_dir(here, quiet=1, force=True):
        raise SystemExit("The source does not compile.")
    import cairo

    from . import face, motion, moves
    from .config import Config
    for module in sorted(p.stem for p in here.glob("*.py") if not p.stem.startswith("_")):
        importlib.import_module(f".{module}", __package__)
    for mood in motion.MOODS:
        her = motion.Motion(84, {"body": "#ff8432", "ink": "#24231d"}, random.Random(1))
        her.set_mood(mood)
        her.hop(100)
        for kind in ("heart", "spark", "note", "drop"):
            her.burst(kind, 1)
        for _ in range(40):
            her.step(1 / 30)
            her.draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 300, 300)))
    for name in face.FACES:
        face.draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 400, 400)), her.colours, face.face(name), face.shape_of(name))
    for name, move in moves.MOVES.items():
        moves.rehearse(move.function)
        her.move(name)
        for _ in range(10):
            her.step(1 / 30)
            her.draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 300, 300)))
    Config()  # the defaults themselves
    _one_turn()


def _one_turn() -> None:
    """The loop with a model that asks for one command and then answers."""
    import tempfile

    from . import harness, models
    from .config import Config
    replies = [([{"type": "tool_use", "id": "1", "name": "bash", "input": {"command": "echo hi", "why": ""}}], "tool_use"),
               ([{"type": "text", "text": "done"}], "end_turn")]
    real = models.ask

    def scripted(*_args: object) -> models.Reply:
        reply = models.Reply()
        reply.content, _stop = replies.pop(0)
        return reply
    models.ask = scripted  # type: ignore[assignment]
    try:
        with tempfile.TemporaryDirectory() as folder:
            her = harness.Harness(Config({"terminal": {"folder": folder}}), Path(folder))
            if her.turn("hello", harness.Person()) != "done" or "hi\n[exit 0" not in str(her.messages[2]["content"][0]["content"]):
                raise SystemExit("A turn with one command does not work any more.")
    finally:
        models.ask = real
