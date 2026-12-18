"""She comes without commands: each one is added. `/add` shows what there is and takes it in, a sentence
of your own becomes one too, `/remove` takes one away, and "/" alone shows what you have."""

from __future__ import annotations

import ast
import re
import shutil
from pathlib import Path
from typing import Callable, NamedTuple

from .config import SOURCE, data_dir
from .plugins import NAME, Plugin, Plugins
from .problem import Problem
from .update import Copy, content

HERS = ("new", "add", "remove")  # words she keeps for herself
TRY = "`/add standup Sum up what I committed since yesterday.`"


class Example(NamedTuple):
    path: Path
    name: str  # what you type to add it: its command, or the file's name if it has none
    about: str


def examples() -> list[Example]:
    """What comes along with her, to be added. Nothing of it runs for this."""
    found = []
    for path in sorted((SOURCE / "examples/plugins").glob("*.py")):
        about = (ast.get_docstring(ast.parse(path.read_text("utf-8"))) or "").split("\n")[0]
        command = re.match(r"/([\w-]+)", about)
        found.append(Example(path, command[1] if command else path.stem, about))
    return found


def hers(plugins: Plugins, name: str) -> Callable[[str], str] | None:
    """What she does herself when you type /name, for when no plugin has such a command."""
    if name in ("", "add", "remove"):
        do = {"": lambda _plugins, _rest: yours(plugins), "add": add, "remove": remove}[name]
        return lambda rest: do(plugins, rest)
    if any(name == example.name and example.path.stem not in plugins.all for example in examples()):
        return lambda _rest: f"I don't have `/{name}` yet. `/add {name}` adds it."
    return None


def yours(plugins: Plugins) -> str:
    """The commands she has."""
    lines = []
    for plugin in plugins.all.values():
        if plugin.her and plugin.her.commands:
            first = next(iter(plugin.her.commands))
            lines.append("- " + _short(plugin.about if plugin.about.startswith("/") else f"/{first}: {plugin.about}"))
    if not lines:
        return "No commands yet. `/add` shows what you can add."
    return "\n".join(["**You have**", *sorted(lines), "`/add` shows what else there is, `/remove` and a name takes one away."])


def add(plugins: Plugins, rest: str) -> str:
    """"weather" takes in the example of that name; "standup What you want" makes a command of your words."""
    name, _, words = rest.strip().partition(" ")
    name, words = name.lstrip("/").lower(), words.strip()
    if not name:
        return _offer(plugins)
    example = next((e for e in examples() if name in (e.name, e.path.stem)), None)
    folder = plugins.app.config.plugins_dir()
    if example and words:
        raise Problem("command_exists", f"`/add {name}` alone adds the one that comes with me. For your own, take another name.")
    if example:
        if example.path.stem in plugins.all:
            raise Problem("command_exists", f"You have {name} already.")
        target, said = folder / example.path.name, f"Added. {example.about}"
        content = example.path.read_text("utf-8")
    else:
        if name in HERS:
            raise Problem("command_name", f"I keep `/{name}` for myself. Take another name.")
        if not NAME.fullmatch(name):
            raise Problem("command_name", f"A command can't be called “{name}”. Take one word of letters and digits.")
        if not words:
            raise Problem("command_missing", f"What should `/{name}` do? Say it in a sentence, like this: {TRY}")
        target = folder / f"{name}.md"
        holder = plugins.holder(name)
        if holder and holder.path != target:
            raise Problem("command_exists", f"The plugin {holder.name} has a `/{name}` already. Take another name.")
        said = f"{'Changed' if target.exists() else 'Added'}. `/{name}` asks me that from now on."
        content = words + "\n"
    folder.mkdir(parents=True, exist_ok=True)
    target.write_text(content, "utf-8", newline="\n")
    plugins.sync()
    made = plugins.all.get(target.stem)
    if not made:
        return f"It is in {folder}, but switched off in my settings, under `[plugins]`."
    if made.trouble:
        raise Problem("plugin_failed", f"It is in {folder}, but it doesn't load. `klementine plugins` says why.")
    return said


def remove(plugins: Plugins, rest: str) -> str:
    """Takes it away. What is nowhere else is kept, in the folder `removed` of her data."""
    name = rest.strip().lstrip("/").lower()
    plugin = plugins.all.get(name) or plugins.holder(name)
    if not plugin:
        raise Problem("command_missing", (f"You have no {name}. " if name else "Which one? ") + "`/` shows what you have.")
    example = next((e for e in examples() if e.path.name == plugin.path.name), None)
    if example and example.path.read_bytes() == plugin.path.read_bytes():
        plugin.path.unlink()
        said = f"Removed. `/add {example.name}` brings it back."
    else:
        kept = data_dir() / "removed" / plugin.path.name
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(plugin.path, kept)
        said = f"Removed. The file is still in {str(kept.parent).replace(str(Path.home()), '~', 1)}."
    plugins.sync()
    return said


def refresh(plugins: Plugins, seen: dict[str, str]) -> list[str]:
    """For when her source may have changed: brings the examples you added up to date, and returns what to tell. One you
    never touched becomes its newer version. One you changed stays, and is named when its example changes. `seen` keeps,
    for each, the example it was last compared with."""
    folder, said, history = plugins.app.config.plugins_dir(), [], {}
    for example in examples():
        mine, stem = folder / example.path.name, example.path.stem
        if not mine.is_file():
            seen.pop(stem, None)
            continue
        newest, have, before = content(example.path), content(mine), seen.get(stem)
        seen[stem] = newest
        if have == newest or before == newest:
            continue  # it is the newest, or nothing is newer than last time
        if "earlier" not in history:
            try:
                history["earlier"] = Copy(SOURCE).earlier
            except Problem:  # without git, or in a folder that is no copy
                history["earlier"] = lambda path: None
        earlier = history["earlier"](example.path)
        if have == before or have in (earlier or ()):
            mine.write_text(example.path.read_text("utf-8"), "utf-8", newline="\n")
            said.append(f"Your {example.name} is the newer one now.")
        elif before is not None and earlier is not None:
            said.append(f"There is a newer {example.name} than yours. Yours has changes of your own, so it stays as it is.")
        elif before is not None:
            said.append(f"There is a newer {example.name} than yours. `/remove {example.name}` and then `/add {example.name}` gets it.")
    return said


def _offer(plugins: Plugins) -> str:
    lines = ["- " + _short(e.about if e.about.startswith("/") else f"{e.name}: {e.about}")
             for e in examples() if e.path.stem not in plugins.all]
    return "\n".join([f"**Your own:** {TRY}", *(["**Mine**, like `/add weather`:", *lines] if lines else [])])


def _short(about: str) -> str:
    """Its first sentence."""
    return re.split(r"(?<=\w)\. ", about)[0].rstrip(".")
