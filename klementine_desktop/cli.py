"""`klementine ...`: for you in a terminal, for the shortcut, and for her in her own shell."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from . import __version__
from . import system
from .config import SOURCE, Config, data_dir
from .problem import Problem
from .remote import is_there, send
from .update import check_source, update

HELP = """Klementine. She'll figure it out.

  klementine                  start her, or call her if she is there
  klementine -p "TEXT"        one request right here in the terminal, without her body
  klementine new              put the conversation away and begin another
  klementine state            what she is doing, where she stands, what it has cost
  klementine hide | show      into the tray, where she goes on with what she does, and back
  klementine quit             send her away until you start her again

Her body:
  klementine say TEXT [FACE]  show a note in her bubble
  klementine face NAME [SECONDS]
                              {faces}
  klementine move NAME        one of her animations, also the ones in plugins; her own are
                              {moves}
  klementine hop | roll [X]   go somewhere near, or to this pixel of the screen's width
  klementine bounce [TIMES]
  klementine burst [KIND]     let some spark, heart, note or drop fly

What she runs on:
  klementine ask TEXT         give her a request, as if you had typed it in her bubble
  klementine look FILE        show her an image (she uses this in her own commands)
  klementine /NAME [TEXT]     a command, answered here; "/" alone lists the ones you have
  klementine /add [NAME]      what there is to add, or add it; /add NAME "WHAT YOU WANT" makes your own
  klementine /remove NAME     take one away
  klementine plugins          every plugin, whether it runs, and what is wrong with it
  klementine update           get her newest version and restart her into it; what you or she changed in her stays
  klementine reload           check her source and restart her into it
  klementine check            only the check
  klementine doctor [ears]    try out what she needs from this computer; with "ears" also the microphone
  klementine settings         the path of the settings file

On your desktop:
  klementine install          start with the desktop, an entry among the apps, the shortcut
  klementine uninstall        take that back
  klementine call | talk      what the shortcuts run: open her bubble to write, or to speak
  klementine run              stay in the foreground (what the autostart uses)
"""
LAUNCHER = SOURCE / "klementine"


def main(arguments: list[str]) -> int:
    try:
        return _act(arguments)
    except Problem as problem:
        print(problem.detail, file=sys.stderr)
        print(f"({problem.code})", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _act(arguments: list[str]) -> int:
    do, rest = (arguments[0], arguments[1:]) if arguments else ("start", [])
    text = " ".join(rest)
    if do in ("-h", "--help", "help"):
        from .face import FACES
        from .moves import MOVES
        print(HELP.format(faces=_wrapped(", ".join(FACES), 30), moves=_wrapped(", ".join(MOVES), 30)), end="")
    elif do == "--version":
        print(f"klementine {__version__}")
    elif do == "inside":  # only the launcher calls this: she, without anyone who would start her again
        return _inside()
    elif do in ("start", "call", "talk"):
        if not is_there():
            _start()
            if do != "talk":
                send("show")  # she may have been hidden the last time
                return 0
        send("talk" if do == "talk" else "call")
    elif do.startswith("/"):
        print(send("command", wait=60, text=" ".join(arguments)))
    elif do in ("-p", "--print"):
        return _in_the_terminal(text or sys.stdin.read())
    elif do == "say" and rest:
        from .face import FACES
        face = rest.pop() if len(rest) > 1 and rest[-1] in FACES else ""
        send("say", text=" ".join(rest), face=face)
    elif do == "face" and rest:
        send("face", name=rest[0], seconds=_number(rest[1]) if len(rest) > 1 else 3)
    elif do == "move" and rest:
        send("move", name=rest[0])
    elif do in ("hop", "roll"):
        send(do, x=_number(rest[0]) if rest else None)
    elif do == "bounce":
        send("bounce", times=int(_number(rest[0])) if rest else 2)
    elif do == "burst":
        send("burst", kind=rest[0] if rest else "spark")
    elif do == "ask" and text:
        send("ask", text=text)
    elif do in ("new", "hide", "show", "quit"):
        send(do)
    elif do in ("state", "plugins"):
        print(send(do))
    elif do == "look" and rest:
        return _look(rest)
    elif do in ("check", "reload"):
        check_source()
        print(send("reload") if do == "reload" else "The source is fine.")
    elif do == "update":
        return _update()
    elif do == "doctor":
        from .doctor import doctor
        return doctor(with_ears=rest[:1] == ["ears"])
    elif do == "settings":
        from .config import write_first_config
        print(write_first_config())
    elif do == "install":
        from .install import install
        print(install(Config.load()))
    elif do == "uninstall":
        from .install import uninstall
        print(uninstall())
    else:
        raise Problem("bad_command", f"I don't know `klementine {' '.join(arguments)}`. `klementine --help` lists what there is.")
    return 0


def _wrapped(text: str, indent: int) -> str:
    import textwrap
    return f"\n{' ' * indent}".join(textwrap.wrap(text, 100 - indent))


def _number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise Problem("bad_command", f"{text!r} is not a number.") from None


def _start() -> None:
    """Starts her apart from this terminal and waits until she is there."""
    data_dir().mkdir(parents=True, exist_ok=True)
    she = subprocess.Popen([*system.starter(LAUNCHER), "run"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, **system.apart())
    began, told = time.monotonic(), False
    while time.monotonic() - began < 90 and she.poll() is None:  # on a new Windows the first start takes a while
        time.sleep(0.1)
        if is_there():
            return
        if not told and time.monotonic() - began > 5:
            told = True
            print("The first start takes a moment.", flush=True)
    raise Problem("not_running", f"She did not come up. {data_dir() / 'log.txt'} says why.")


def _inside() -> int:
    system.choose_display()
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib

    from .install import APP
    GLib.set_prgname(APP)  # the window's class, so the desktop knows which app she is
    from .app import App
    return App().run()


def _update() -> int:
    """Her newest version. The running her restarts into it and says what is new; without her, this does."""
    done = update(check=check_source)
    if not done.changed:
        print(f"This is my newest version, {__version__}.")
        return 0
    print("\n".join(["Updated. New in me:" if done.new else "Updated.", *(f"- {line}" for line in done.new)]))
    if is_there():
        print(send("reload"))
    return 0


def _look(files: list[str]) -> int:
    """Hands the images to the harness, through the file it named in the environment of her command."""
    target = os.environ.get("KLEMENTINE_LOOK")
    if not target:
        raise Problem("bad_command", "`klementine look` shows an image to the model, so it only works in her own commands.")
    with open(target, "a", encoding="utf-8") as file:
        for name in files:
            path = Path(name).resolve()
            if not path.is_file():
                raise Problem("bad_command", f"There is no file {path}.")
            file.write(f"{path}\n")
    print("You see it with the result of this command.")
    return 0


def _in_the_terminal(text: str) -> int:
    from .harness import Harness, Person, explain

    class Terminal(Person):
        def approve(self, command: str, why: str) -> str:
            print(f"\n{why}\n  {command}" if why else f"\n  {command}", file=sys.stderr)
            if not sys.stdin.isatty():
                print("Nobody is here to allow it: not run. (terminal.ask in the settings)", file=sys.stderr)
                return "no"
            return {"y": "yes", "a": "all"}.get(input("Run it? [y]es, [a]ll, [N]o ").strip().lower()[:1], "no")

        def running(self, command: str, why: str) -> None:
            if not config["terminal"]["ask"]:
                print(f"\n$ {command}", file=sys.stderr)

        def words(self, text: str) -> None:
            print(text, end="", flush=True)

    config = Config.load()
    for note in config.notes:
        print(note, file=sys.stderr)
    # Its own conversation, so it does not mix with the one on the desktop.
    harness = Harness(config, data_dir() / "terminal")
    harness.new()
    try:
        harness.turn(text, Terminal())
    except Problem as problem:
        raise Problem(problem.code, explain(problem)) from problem
    print()
    return 0
