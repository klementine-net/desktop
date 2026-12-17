"""`klementine doctor`: tries out, on this computer, everything she needs from it.

One line for each thing: what came out, a code that never changes, and words. What came out is one of

    ok       it was tried and it works
    failed   it was tried and it does not; system.py is usually where to put it right
    look     only somebody who sees the screen can say: a question to answer

Nothing of the person's is touched: it has folders of its own and takes them away again. It shows her
for a few seconds and takes the keyboard for one of them.
"""

from __future__ import annotations

import os
import platform
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

from . import system
from .config import Config
from .problem import Problem

CODES = {
    "system": "which system and which Python this is",
    "toolkit": "GTK 3, cairo and their Python bindings are there",
    "shell": "her commands run in bash and find the `klementine` command",
    "stop": "Stop ends a command together with everything it started",
    "door": "`klementine ...` in a terminal reaches her, and only yours does",
    "ears": "a program for the microphone is there, and with `doctor ears` it hears something",
    "display": "there is a screen, and it can show what is behind her",
    "place": "she stands where she puts herself",
    "modest": "she comes without taking the keyboard",
    "keyboard": "her field gets the keyboard when you call her",
    "frames": "she is drawn often enough to look alive",
    "seen": "what only eyes can check",
}
QUESTIONS = (
    "Start her with `klementine`. Does she stand at the lower right of the screen, and does `klementine hop` move her?",
    "Is there nothing around her but your desktop: no box, no border, no shadow?",
    "Click right beside her. Does the click reach what is behind her?",
    "Put another window where she stands. Does she stay in front of it?",
    "Write something in another program, run `klementine call` from a shortcut, press Escape. Were you able "
    "to type in her field at once, and did the keyboard go back?",
)
Line = tuple[str, str, str]


def doctor(with_ears: bool = False) -> int:
    """Prints a line for each thing. Returns 1 when one failed."""
    failed = False
    for state, code, words in examine(with_ears):
        assert code in CODES, code
        failed = failed or state == "failed"
        print(f"{state:<8}{code:<10}{words}", flush=True)
    return int(failed)


def examine(with_ears: bool) -> Iterator[Line]:
    config = Config.load()
    yield "ok", "system", f"{system.described()}, {platform.machine()}, Python {platform.python_version()} at {sys.executable}"
    with _own_folders() as folder:
        for code, look in (("shell", lambda: _shell(folder)), ("stop", lambda: _stop(folder)), ("door", _door),
                           ("ears", lambda: _ears(config, folder, with_ears))):
            yield _tried(code, look)
        toolkit = _tried("toolkit", _toolkit)
        yield toolkit
        if toolkit[0] == "ok":
            yield from _on_screen()
    for question in QUESTIONS:
        yield "look", "seen", question


def _tried(code: str, look: Callable[[], str]) -> Line:
    try:
        return "ok", code, look()
    except Problem as problem:
        return "failed", code, f"{problem.detail} ({problem.code})"
    except Exception as exc:  # whatever it is on a system nobody has tried: say it and go on
        return "failed", code, f"{type(exc).__name__}: {exc}"


@contextmanager
def _own_folders() -> Iterator[Path]:
    names = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR")
    before = {name: os.environ.get(name) for name in names}
    # On Windows a file that is still in use cannot be deleted. That is for `_stop` to say, not for the end to fail on.
    with tempfile.TemporaryDirectory(prefix="klementine-", ignore_cleanup_errors=True) as folder:
        os.environ.update({name: folder for name in names})
        try:
            yield Path(folder)
        finally:
            for name, value in before.items():
                if value is None:
                    del os.environ[name]
                else:
                    os.environ[name] = value


# ---- without a window --------------------------------------------------------------------------


def _run(folder: Path, command: str, timeout: int) -> str:
    from .harness import Harness
    return Harness(Config({"terminal": {"folder": str(folder)}}), folder / "harness")._bash(command, timeout, [])[0]


def _shell(folder: Path) -> str:
    said = _run(folder, "pwd; klementine --version; uname -s", 60)
    if "[exit 0" not in said or "klementine 0" not in said or folder.name not in said:
        raise RuntimeError(f"A command answered: {said}")
    return f"{system.bash()} on {said.splitlines()[-2]}"


def _stop(folder: Path) -> str:
    late = folder / "late"
    said = _run(folder, f"(sleep 3; echo still here > '{late.as_posix()}') & sleep 30", 1)
    if "[stopped after 1 s]" not in said:
        raise RuntimeError(f"The command was not stopped: {said}")
    time.sleep(3)
    if late.exists():
        raise RuntimeError("What the command had started went on after the stop.")
    for output in (folder / "harness/outputs").iterdir():
        output.unlink()  # on Windows this fails while something the command had started still writes into it
    return "a command and its children are gone"


def _door() -> str:
    from . import remote
    ears = remote.Ears(lambda request: f"{request['do']} {threading.current_thread() is threading.main_thread()}")
    try:
        if remote.send("hello", wait=5) != "hello False":
            raise RuntimeError("The answer is not the one she gave.")
    finally:
        ears.close()
    if remote.is_there():
        raise RuntimeError("The door still answers after it was closed.")
    return f"a {type(ears.door).__name__.lower()}"


def _ears(config: Config, folder: Path, listen: bool) -> str:
    program = (config["voice"]["recorder"] or system.microphone())[0]
    if not system.found(program):
        raise RuntimeError(f"There is no {program}. She works without it, but she can't listen.")
    if not listen:
        return f"{system.found(program)} is there. `klementine doctor ears` opens the microphone for two seconds."
    from .voice import Recorder
    recorder = Recorder(config)
    threading.Timer(2, recorder.stop).start()
    try:
        recorder.record(folder, lambda _part: None)
    except Problem as problem:
        if problem.code != "voice_silent":  # nobody has to speak for this
            raise
    if not recorder.loudest:
        raise RuntimeError("The microphone gave perfect silence. Usually that means it is not allowed.")
    return f"the microphone hears something (loudest {recorder.loudest} of 32768)"


# ---- on the screen -----------------------------------------------------------------------------


def _toolkit() -> str:
    system.choose_display()
    import cairo
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    from . import app  # noqa: F401  everything she imports
    if not Gtk.init_check([])[0]:
        raise Problem("no_display", "GTK finds no screen.")
    return f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}, cairo {cairo.cairo_version_string()}"


def _on_screen() -> Iterator[Line]:
    """Puts her on the screen for a few seconds and watches."""
    from gi.repository import Gdk, GLib, Gtk

    from .motion import Motion
    from .window import Body, Bubble
    system.settle_in()
    config = Config()
    look = config["look"]
    motion = Motion(look["size"], {"body": look["body"], "ink": look["ink"]})
    body, bubble = Body(motion, "Klementine"), Bubble("Klementine", "auto")
    area = body.get_display().get_monitor_at_point(0, 0).get_workarea()

    def wait(seconds: float) -> None:
        loop = GLib.MainLoop()
        GLib.timeout_add(round(seconds * 1000), loop.quit)
        loop.run()

    def display() -> str:
        screen = body.get_screen()
        if not screen.get_rgba_visual() or not screen.is_composited():
            raise RuntimeError("This screen cannot show what is behind a window: she would stand in a box.")
        return f"{body.get_display().get_n_monitors()} screen(s), {area.width} by {area.height} from {area.x}, {area.y}"

    def place() -> str:
        off = []
        for share in (0.5, 0.3):
            motion.x, motion.y = area.x + area.width * share, area.y + area.height * 0.6
            body.wake_up()
            wait(0.5)
            _, x, y = body.get_window().get_origin()
            off.append(max(abs(x - body._at[0]), abs(y - body._at[1])))
        if max(off) > 2:
            raise RuntimeError(f"She is {max(off)} pixels away from where she put herself.")
        return "to the pixel"

    def modest() -> str:
        if body.is_active():
            raise RuntimeError("She took the keyboard when she came.")
        return "she came without it"

    def keyboard() -> str:
        bubble.show_view("field")
        bubble.stand_by(motion, area)
        bubble.open(with_keyboard=True)
        wait(1)
        if not bubble.is_active():
            raise RuntimeError("Her field is open, but the keyboard is somewhere else.")
        return "her field has it"

    def frames() -> str:
        seen, draw = [], motion.draw
        motion.draw = lambda ctx: (seen.append(1), draw(ctx))  # type: ignore[method-assign]
        motion.bounce(3)
        body.wake_up()
        wait(1)
        if len(seen) < 20:
            raise RuntimeError(f"Only {len(seen)} pictures in a second.")
        return f"{len(seen)} pictures in a second"

    motion.x, motion.y = area.x + area.width / 2, area.y + area.height * 0.6
    motion.appear()
    body.show()
    wait(0.8)
    for code, check in (("display", display), ("place", place), ("modest", modest), ("frames", frames), ("keyboard", keyboard)):
        yield _tried(code, check)
    for window in (bubble, body):
        window.hide()
    while Gtk.events_pending():
        Gtk.main_iteration()
    Gdk.flush()
