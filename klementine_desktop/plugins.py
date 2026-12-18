"""Plugins: one Python file each, live when saved. docs/plugins.md is the guide for writing one."""

from __future__ import annotations

import importlib.util
import re
import sys
import threading
import traceback
from pathlib import Path
from typing import Any, Callable

from . import face as faces
from .moves import MOVES, Move, Pose, rehearse
from .problem import Problem
from .web import fetch
from .worn import Worn

NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")  # of a command in words: NAME.md
EVENTS = ("called", "asked", "ran", "answered", "petted", "slept", "woke")


class Work:
    """Something slow, under way. A command that returns it keeps her waiting for what comes out."""

    def __init__(self, function: Callable[[], Any], then: Callable[[Any], Any] | None, report: Callable[[str], None]):
        self._function, self._then, self._report = function, then, report
        self.landed: Callable[[], None] = lambda: None  # called just before `then`
        self.done: Callable[[Any], None] | None = None  # whoever waits: gets the outcome, or the Problem
        self.dropped = False  # nobody wants it any more

    def run(self) -> tuple[Any, Exception | None]:
        """In a thread of its own."""
        try:
            return self._function(), None
        except Exception as exc:
            return None, exc

    def land(self, outcome: Any, trouble: Exception | None) -> None:
        """On the main thread again, with what `run` returned."""
        if self.dropped:
            return
        self.landed()
        if self._then and (trouble is None or self.done is None):
            try:
                outcome = self._then(outcome)
            except Exception as exc:
                trouble = exc
        if trouble is not None and not (self.done and isinstance(trouble, Problem)):
            self._report("".join(traceback.format_exception(trouble, limit=-3)))
            trouble = Problem("plugin_failed", "That went wrong in one of my plugins. `klementine plugins` says where.")
        if self.done:
            self.done(trouble or outcome)


class Her:
    """What a plugin gets: everything it may do with her. All of it is undone when the plugin goes."""

    def __init__(self, app: Any, name: str, report: Callable[[str], None]):
        self._app, self._report = app, report
        self.name = name
        self._undo: list[Callable[[], None]] = []
        self.commands: dict[str, tuple[Callable, str]] = {}
        self.menu_items: list[tuple[str, Callable]] = []
        self.listeners: dict[str, list[Callable]] = {}
        self.knowledge: list[str] = []
        self.drawings: list[tuple[str, Callable]] = []

    # What it adds

    def command(self, name: str, function: Callable[[str], str | Work | None], help: str = "") -> None:
        """"/name some text" in her bubble calls function("some text"); what it returns she says. With
        `help` she knows the command too, and runs it as `klementine /name some text`."""
        self.commands[name.lstrip("/")] = (self._guard(function), help)

    def menu(self, label: str, function: Callable[[], None]) -> None:
        """An entry in the menu on a right-click."""
        self.menu_items.append((label, self._guard(function)))

    def on(self, event: str, function: Callable) -> None:
        """Calls the function when something happens: see EVENTS."""
        if event not in EVENTS:
            raise ValueError(f"there is no event {event!r}, only {', '.join(EVENTS)}")
        self.listeners.setdefault(event, []).append(self._guard(function))

    def every(self, seconds: float, function: Callable[[], None]) -> None:
        """Calls the function again and again."""
        self._undo.append(self._app.timer(seconds, self._guard(function), again=True))

    def after(self, seconds: float, function: Callable[[], None]) -> None:
        """Calls the function once, later."""
        self._undo.append(self._app.timer(seconds, self._guard(function), again=False))

    def at(self, time: str, function: Callable[[], None]) -> None:
        """Calls the function every day at "HH:MM", or as soon after it as you two are done."""
        self._undo.append(self._app.daily(time, self._guard(function)))

    def add_face(self, name: str, shape: str = "circle", **channels: float) -> None:
        """A new face, or another version of an old one; the channels are the keys of face.REST."""
        unknown = set(channels) - set(faces.REST)
        if unknown:
            raise ValueError(f"no such channel: {', '.join(sorted(unknown))}. There are {', '.join(faces.REST)}")
        if shape not in faces.SHAPES:
            raise ValueError(f"no such shape: {shape}. There are {', '.join(faces.SHAPES)}")
        self._put(faces.FACES, name, {"shape": shape, **channels})

    def add_shape(self, name: str, *parts: list[tuple[float, float, float]], soft: float = 0, eyes: float = -25) -> None:
        """A new shape for her faces, from discs (x, y, radius); see face.build."""
        self._put(faces.SHAPES, name, faces.build(*parts, soft=soft, eyes=eyes))

    def add_move(self, name: str, function: Callable[[Pose, float], None], seconds: float = 1.5, idle: bool = False) -> None:
        """A new animation, or another version of an old one: function(me, t) is called in every frame
        with t from 0 to just under 1 and sets what moves (see docs/plugins.md). `idle`: she does it by herself now
        and then."""
        if seconds <= 0:
            raise ValueError("seconds is how long it takes, more than 0")
        rehearse(function)

        def perform(me: Pose, t: float) -> None:
            try:
                function(me, t)
            except Exception:  # it would fail in every frame: report it once, stop it
                self._app.motion.stop()
                self._report(traceback.format_exc(limit=-3))
        self._put(MOVES, name, Move(perform, seconds, idle))

    def _put(self, table: dict, name: str, value: Any) -> None:
        before = table.get(name)
        table[name] = value

        def undo() -> None:
            if before is None:
                table.pop(name, None)
            else:
                table[name] = before
        self._undo.append(undo)

    def draw(self, function: Callable, where: str = "over") -> None:
        """Paints something on her ("over") or at her back ("behind"), in every frame: function(ctx)
        gets a cairo context in her coordinates, a box of 400 by 400 (see docs/plugins.md)."""
        if where not in ("over", "behind"):
            raise ValueError('where is "over" or "behind"')
        self._paint(function, self._app.motion.extras, lambda paint: (where, paint))

    def wear(self, function: Callable, width: float, height: float, tilt: float = 0, reach: float = 0) -> Callable[[], None]:
        """Puts something on her head: function(ctx) paints it standing on (0, 0), `width` wide and `height`
        high (so up is negative). It finds its place on every shape, leaning `tilt` degrees, and follows
        her a little late. `reach` is how far it sticks out to the sides, if that is more than its `width`.
        Returns what takes it off again."""
        return self._paint(function, self._app.motion.worn, lambda paint: Worn(paint, width, height, tilt, reach))

    def _paint(self, function: Callable, where: list, entry: Callable[[Callable], Any]) -> Callable[[], None]:
        def paint(ctx: Any) -> None:
            try:
                function(ctx)
            except Exception:  # a broken drawing would fail in every frame: report it once, stop it
                where.remove(made)
                self._report(traceback.format_exc(limit=-3))
        made = entry(paint)
        where.append(made)

        def undo() -> None:
            if made in where:
                where.remove(made)
        self._undo.append(undo)
        return undo

    def know(self, text: str) -> None:
        """A line for her prompt, from the next conversation on."""
        self.knowledge.append(text)

    # What it does

    def say(self, text: str, face: str = "", stays: float | None = None) -> None:
        """Shows a note in her bubble. If she is busy with the person, it waits. It stays as long as it
        takes to read, or `stays` seconds; with 0 until it is closed."""
        self._app.note(text, face, stays=stays)

    def ask(self, text: str) -> None:
        """Gives her a task, as if the person had typed it."""
        self._app.send(text)

    def face(self, name: str, seconds: float = 2.5) -> None:
        self._app.motion.show(name, seconds)

    def move(self, name: str) -> None:
        """Does one of her moves, or one a plugin added."""
        if name not in MOVES:
            raise ValueError(f"there is no move {name!r}, only {', '.join(MOVES)}")
        self._app.motion.move(name)

    def hop(self, x: float | None = None) -> None:
        """Hops somewhere near, or to this pixel of the screen's width."""
        self._app.hop(x)

    def roll(self, x: float | None = None) -> None:
        """Rolls there instead. A short way is a hop."""
        self._app.hop(x, rolling=True)

    def bounce(self, times: int = 1) -> None:
        self._app.motion.bounce(times)

    def burst(self, kind: str = "spark", count: int = 6) -> None:
        """Lets some "heart", "spark", "note" or "drop" fly."""
        self._app.motion.burst(kind, count)

    @property
    def outline(self) -> faces.Shape:
        """Her shape right now, for drawings: `.top`, `.bottom` and the points `.outline`."""
        return self._app.motion.shape

    def background(self, function: Callable[[], Any], then: Callable[[Any], Any] | None = None) -> Work:
        """Runs something slow without freezing her, then gives its result to `then` (None if it failed).
        A command that returns this keeps her waiting: she says what comes out, or what went wrong."""
        work = Work(function, then, self._report)
        self._app.background(work)
        return work

    def fetch(self, address: str) -> str:
        """The text at a web address. It waits for the network, so only inside `background`."""
        if threading.current_thread() is threading.main_thread():
            raise RuntimeError("her.fetch waits for the network: use it in a function for her.background")
        return fetch(address)

    @property
    def time(self) -> float:
        """Seconds she has been up, for animations."""
        return self._app.motion.time

    @property
    def settings(self) -> dict:
        """The table [plugin.<name>] of config.toml."""
        return self._app.config.values.get("plugin", {}).get(self.name, {})

    @property
    def folder(self) -> Path:
        """A folder of the plugin's own for what it wants to keep."""
        folder = self._app.data / "plugins" / self.name
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _guard(self, function: Callable) -> Callable:
        def guarded(*args: Any) -> Any:
            try:
                return function(*args)
            except Exception:
                self._report(traceback.format_exc(limit=-3))
                return None
        return guarded

    def tells(self) -> list[str]:
        """What she should know about this plugin, for her prompt."""
        return self.knowledge + [f"`klementine /{name}` {help}" for name, (_, help) in self.commands.items() if help]

    def leave(self) -> None:
        for undo in reversed(self._undo):
            undo()


class Plugin:
    """One file, Python or a command in words: either `her` is there and it runs, or `trouble` says why not."""

    def __init__(self, path: Path):
        self.path, self.name = path, path.stem
        self.saved = path.stat().st_mtime_ns
        self.about = ""
        self.trouble = ""
        self.her: Her | None = None


def load(app: Any, path: Path) -> Plugin:
    """Runs one file."""
    plugin = Plugin(path)

    def report(trouble: str) -> None:
        plugin.trouble = trouble
        print(f"plugin {plugin.name}: {trouble}", file=sys.stderr)
        if plugin.her and hasattr(app, "plugin_broke"):  # it loaded, and broke at work: nobody is looking at it now
            app.plugin_broke(plugin)
    her = Her(app, plugin.name, report)
    try:
        if path.suffix == ".md":
            _in_words(plugin, her, path.read_text("utf-8").strip())
            return plugin
        spec = importlib.util.spec_from_file_location(f"klementine_plugin_{plugin.name}", path)
        module = importlib.util.module_from_spec(spec)
        # Not through the import cache: two saves within a second would be taken for one.
        exec(compile(path.read_text("utf-8"), str(path), "exec"), module.__dict__)
        plugin.about = (module.__doc__ or "").strip().split("\n")[0]
        if not hasattr(module, "setup"):
            raise AttributeError("it has no setup(her)")
        module.setup(her)
        plugin.her = her
    except Exception:
        her.leave()
        report(traceback.format_exc(limit=-3))
    return plugin


def _in_words(plugin: Plugin, her: Her, words: str) -> None:
    """NAME.md holds what you want from her: /NAME asks for it, with what you type behind it."""
    if not words:
        raise ValueError("it is empty")
    plugin.about = words.split("\n")[0]
    her.command(plugin.name, lambda rest: her.ask(f"{words}\n\n{rest}" if rest else words))
    plugin.her = her


class Plugins:
    """Keeps what runs in step with the files in the folder."""

    def __init__(self, app: Any):
        self.app = app
        self.all: dict[str, Plugin] = {}

    def sync(self) -> list[Plugin]:
        """Loads what is new or changed, drops what is gone. Returns what was loaded now."""
        folder = self.app.config.plugins_dir()
        folder.mkdir(parents=True, exist_ok=True)
        off = self.app.config["plugins"]["off"]
        found = [p for p in sorted(folder.glob("*.md")) if NAME.fullmatch(p.stem)]
        found += [p for p in sorted(folder.glob("*.py")) if not p.name.startswith((".", "_"))]
        files = {p.stem: p for p in found if p.stem not in off}
        for name in [n for n in self.all if n not in files or self.all[n].path != files[n]]:
            self._drop(name)
        loaded = []
        for name, path in files.items():
            try:
                fresh = name not in self.all or self.all[name].saved != path.stat().st_mtime_ns
            except FileNotFoundError:
                continue
            if fresh:
                self._drop(name)
                self.all[name] = load(self.app, path)
                loaded.append(self.all[name])
        return loaded

    def reload(self) -> None:
        """Loads everything again, for example because the settings changed."""
        for name in list(self.all):
            self._drop(name)
        self.sync()

    def _drop(self, name: str) -> None:
        plugin = self.all.pop(name, None)
        if plugin and plugin.her:
            plugin.her.leave()

    @property
    def running(self) -> list[Her]:
        return [p.her for p in self.all.values() if p.her]

    def emit(self, event: str, *args: Any) -> None:
        for her in self.running:
            for listener in her.listeners.get(event, []):
                listener(*args)

    def command(self, name: str) -> Callable[[str], str | None] | None:
        return next((her.commands[name][0] for her in self.running if name in her.commands), None)

    def holder(self, name: str) -> Plugin | None:
        """The plugin that has the command /name."""
        return next((p for p in self.all.values() if p.her and name in p.her.commands), None)

    def report(self) -> str:
        """Every plugin and whether it runs, for her and for the person."""
        if not self.all:
            return f"No plugins yet. They go into {self.app.config.plugins_dir()}"
        lines = []
        for p in self.all.values():
            state = "runs" if p.her and not p.trouble else "runs, but had trouble" if p.her else "does not load"
            lines.append(f"{p.name}: {state}{'. ' + p.about if p.about else ''}")
            if p.trouble:
                lines.append("    " + p.trouble.strip().replace("\n", "\n    "))
        return "\n".join(lines)
