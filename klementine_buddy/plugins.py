"""Plugins: one Python file each, live when saved. docs/plugins.md is the guide for writing one."""

from __future__ import annotations

import importlib.util
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

from . import face as faces

EVENTS = ("called", "asked", "ran", "answered", "petted", "slept", "woke")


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

    def command(self, name: str, function: Callable[[str], str | None], help: str = "") -> None:
        """"/name some text" in her field calls function("some text"); what it returns she says."""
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
        """Calls the function every day at "HH:MM"."""
        self._undo.append(self._app.daily(time, self._guard(function)))

    def add_face(self, name: str, shape: str = "circle", **channels: float) -> None:
        """A new face, or another version of an old one; the channels are the keys of face.REST."""
        unknown = set(channels) - set(faces.REST)
        if unknown:
            raise ValueError(f"no such channel: {', '.join(sorted(unknown))}. There are {', '.join(faces.REST)}")
        if shape not in faces.SHAPES:
            raise ValueError(f"no such shape: {shape}. There are {', '.join(faces.SHAPES)}")
        self._put(faces.FACES, name, {"shape": shape, **channels})

    def add_shape(self, name: str, *parts: list[tuple[float, float, float]], soft: float = 0, eyes: float = -6) -> None:
        """A new shape for her faces, from discs (x, y, radius); see face.build."""
        self._put(faces.SHAPES, name, faces.build(*parts, soft=soft, eyes=eyes))

    def _put(self, table: dict, name: str, value: Any) -> None:
        before = table.get(name)
        table[name] = value

        def undo() -> None:
            if before is None:
                table.pop(name, None)
            else:
                table[name] = before
        self._undo.append(undo)

    def draw(self, function: Callable, where: str = "over", above: float = 0) -> None:
        """Paints something on her ("over") or at her back ("behind"), in every frame: function(ctx)
        gets a cairo context in her coordinates, a box of 400 by 400 (see docs/plugins.md). `above` is
        how far it sticks out over her head, so that her bubble makes room."""
        if where not in ("over", "behind"):
            raise ValueError('where is "over" or "behind"')
        entry: tuple[str, Callable] = (where, lambda ctx: None)

        def paint(ctx: Any) -> None:
            try:
                function(ctx)
            except Exception:  # a broken drawing would fail in every frame: report it once, stop it
                self._app.motion.extras.remove(entry)
                self._report(traceback.format_exc(limit=-3))
        entry = (where, paint)
        self._app.motion.extras.append(entry)
        if above:
            self._app.motion.hats.append(above)
            self._undo.append(lambda: self._app.motion.hats.remove(above))
        self._undo.append(lambda: entry in self._app.motion.extras and self._app.motion.extras.remove(entry))

    def know(self, text: str) -> None:
        """A line for her prompt, from the next conversation on."""
        self.knowledge.append(text)

    # What it does

    def say(self, text: str, face: str = "") -> None:
        """Shows a note in her bubble. If she is busy with the person, it waits."""
        self._app.note(text, face)

    def ask(self, text: str) -> None:
        """Gives her a task, as if the person had typed it."""
        self._app.send(text)

    def face(self, name: str, seconds: float = 2.5) -> None:
        self._app.motion.show(name, seconds)

    def hop(self, x: float | None = None) -> None:
        """Hops somewhere near, or to this pixel of the screen's width."""
        self._app.hop(x)

    def bounce(self, times: int = 1) -> None:
        self._app.motion.bounce(times)

    def burst(self, kind: str = "spark", count: int = 6) -> None:
        """Lets some "heart", "spark", "note" or "drop" fly."""
        self._app.motion.burst(kind, count)

    @property
    def outline(self) -> faces.Shape:
        """Her shape right now, for drawings: `.top`, `.bottom` and the points `.outline`."""
        return self._app.motion.shape

    def background(self, function: Callable[[], Any], then: Callable[[Any], None] | None = None) -> None:
        """Runs something slow without freezing her, then gives its result to `then`."""
        self._app.background(self._guard(function), self._guard(then) if then else None)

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

    def leave(self) -> None:
        for undo in reversed(self._undo):
            undo()


class Plugin:
    """One file: either `her` is there and it runs, or `trouble` says why not."""

    def __init__(self, path: Path):
        self.path, self.name = path, path.stem
        self.saved = path.stat().st_mtime_ns
        self.about = ""
        self.trouble = ""
        self.her: Her | None = None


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
        files = {p.stem: p for p in sorted(folder.glob("*.py")) if not p.name.startswith((".", "_")) and p.stem not in off}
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
                loaded.append(self._load(path))
        return loaded

    def reload(self) -> None:
        """Loads everything again, for example because the settings changed."""
        for name in list(self.all):
            self._drop(name)
        self.sync()

    def _load(self, path: Path) -> Plugin:
        plugin = self.all[path.stem] = Plugin(path)

        def report(trouble: str) -> None:
            plugin.trouble = trouble
            print(f"plugin {plugin.name}: {trouble}", file=sys.stderr)
        her = Her(self.app, plugin.name, report)
        try:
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
