"""Moving in: the `klementine` command, the start with the desktop, an entry among the apps and the
shortcuts. Every step can run again without harm, and `uninstall` takes all of it back.

`_places` says what there is on each system and `_write` what is in it.
"""

from __future__ import annotations

import os
import plistlib
import shlex
import shutil
import struct
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from . import __version__, system
from .config import SOURCE, Config, config_dir, data_dir
from .problem import Problem

if TYPE_CHECKING:
    from .keys import Keys

APP = "net.klementine.Desktop"  # with a capital: programs cut ".desktop" off an id
LAUNCHER = SOURCE / "klementine"
KEYS = "org.gnome.settings-daemon.plugins.media-keys"
OWN = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/klementine-desktop-"
SCHEMAS = (KEYS, "org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings",
           "org.gnome.mutter.wayland.keybindings")


def _places() -> dict[str, Path]:
    home = Path.home()
    if system.NAME == "mac":
        return {
            "command": system.command_folder() / "klementine",
            "app": home / "Applications/Klementine.app",
            "autostart": home / f"Library/LaunchAgents/{APP}.plist",
        }
    if system.NAME == "windows":
        programs = Path(os.environ.get("APPDATA") or home / "AppData/Roaming") / "Microsoft/Windows/Start Menu/Programs"
        return {
            "icon": data_dir() / "klementine.ico",
            "app": programs / "Klementine.lnk",
            "autostart": programs / "Startup/Klementine.lnk",
        }
    share = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return {
        "command": system.command_folder() / "klementine",
        "app": share / f"applications/{APP}.desktop",
        "icon": share / f"icons/hicolor/scalable/apps/{APP}.svg",
        "autostart": config / f"autostart/{APP}.desktop",
    }


def is_installed() -> bool:
    app = _places()["app"]
    return app.exists() and _is_hers(app)


def _is_hers(place: Path) -> bool:
    """Only a folder can be something else of that name: an app somebody else made."""
    if not place.is_dir():
        return True
    try:
        return plistlib.loads((place / "Contents/Info.plist").read_bytes()).get("CFBundleIdentifier") == APP
    except (OSError, plistlib.InvalidFileException):
        return False


def _write(kind: str, place: Path, name: str) -> None:
    """Writes what belongs into one of `_places`. `name` is what the person calls her."""
    picture = Path(__file__).with_name("icon.png").read_bytes()
    start, run = ([*system.starter(LAUNCHER), act] for act in ("start", "run"))
    if system.NAME == "windows":
        if kind == "icon":  # a picture with 22 bytes before it that say so
            place.write_bytes(struct.pack("<3H4B2H2I", 0, 1, 1, 0, 0, 0, 0, 1, 32, len(picture), 22) + picture)
        else:
            system.write_link(place, start if kind == "app" else run, _places()["icon"])
    elif system.NAME == "mac" and kind == "autostart":
        place.write_bytes(plistlib.dumps({
            "Label": APP, "ProgramArguments": run, "RunAtLoad": True, "LimitLoadToSessionType": "Aqua", "ProcessType": "Interactive"}))
    elif system.NAME == "mac":
        for folder in ("MacOS", "Resources"):
            (place / "Contents" / folder).mkdir(parents=True, exist_ok=True)
        (place / "Contents/Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": APP, "CFBundleName": name, "CFBundleExecutable": "klementine", "CFBundleIconFile": "klementine",
            "CFBundlePackageType": "APPL", "CFBundleShortVersionString": __version__, "LSUIElement": True,
            "LSArchitecturePriority": ["arm64", "x86_64"], "NSMicrophoneUsageDescription": "To hear what you say to her."}))
        (place / "Contents/Resources/klementine.icns").write_bytes(
            struct.pack(">4sI4sI", b"icns", len(picture) + 16, b"ic08", len(picture) + 8) + picture)
        program = place / "Contents/MacOS/klementine"
        program.write_text("#!/bin/sh\nexec " + " ".join(shlex.quote(part) for part in start) + "\n", "utf-8")
        program.chmod(0o755)
    else:
        place.write_bytes({"icon": lambda: Path(__file__).with_name("icon.svg").read_bytes(), "app": lambda: _entry(name, "start").encode(),
                           "autostart": lambda: _entry(name, "run").encode()}[kind]())


def _entry(name: str, command: str) -> str:
    launcher = str(LAUNCHER).replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("%", "%%")
    return (f"[Desktop Entry]\nType=Application\nName={name}\nComment=A companion you can talk to\n"
            f'Exec="{launcher}" {command}\nIcon={APP}\nTerminal=false\nCategories=Utility;\n'
            f"StartupNotify=false\nStartupWMClass={APP}\n")


def install(config: Config) -> str:
    """Does all of it and says what it did."""
    places = _places()
    for place in places.values():
        place.parent.mkdir(parents=True, exist_ok=True)
    app = places["app"]
    said = ["I live here now, and I start with your desktop."]
    command, own = places.get("command"), system.own_command(LAUNCHER, data_dir())
    if command and command.exists() and command.resolve() != own.resolve() and not command.is_symlink():
        said.append(f"{command} is another program, so I left it alone.")
    elif command:
        command.unlink(missing_ok=True)
        command.symlink_to(own)
        if str(command.parent) not in os.environ.get("PATH", "").split(os.pathsep):
            said.append("Terminals know `klementine` from your next login on.")
    if app.exists() and not _is_hers(app):
        raise Problem("not_moved_in", f"{app} is another app, so I left it alone and did not move in.")
    for kind, place in places.items():
        if kind != "command":
            _write(kind, place, config["name"])
    if system.NAME == "linux":
        for folder in (app.parent, places["icon"].parents[2]):
            os.utime(folder)  # the desktop looks at the folder's time to notice a new app and its icon
    if system.NAME == "windows":
        system.find_commands_in(own.parent, True)
    try:
        said.append(set_shortcuts(config))
    except Problem as problem:
        said.append(problem.detail)
    return " ".join(said)


def uninstall() -> str:
    """Takes back what `install` did. What she knows and your settings stay."""
    places = _places()
    command, own = places.pop("command", None), system.own_command(LAUNCHER, data_dir())
    if command and command.is_symlink() and command.resolve() == own.resolve():
        command.unlink()
    for place in places.values():
        if not place.is_dir():
            place.unlink(missing_ok=True)
        elif _is_hers(place):
            shutil.rmtree(place)
    if system.NAME == "windows":
        system.find_commands_in(own.parent, False)
    try:
        _write_shortcuts({}) if system.NAME == "linux" else _tell_her()
    except Problem:
        pass
    return f"Moved out. Your settings and her memory are still in {config_dir()} and {data_dir()}."


# ---- shortcuts ---------------------------------------------------------------------------------


_keys: Keys | None = None  # where she holds them herself, in the program that is her


def hold_keys(pressed: Callable[[str], None]) -> None:
    """For her, once, when she starts: on macOS and Windows a shortcut is there as long as she is."""
    global _keys
    if system.NAME != "linux":
        from .keys import Keys
        _keys = Keys(pressed)


def readable(keys: str) -> str:
    """"<Control>space" as "Ctrl+Space"."""
    names = system.key_names()
    parts = keys.replace(">", "<").split("<")
    return "+".join(names.get(p.lower(), p[:1].upper() + p[1:]) for p in parts if p)


def hold_again(config: Config) -> None:
    """When she starts: GNOME has kept the shortcuts, elsewhere she takes them again. Raises Problem like `set_shortcuts`."""
    if _keys and is_installed():
        set_shortcuts(config)


def free_shortcuts(config: Config) -> tuple[dict[str, str], dict[str, str]]:
    """For "call" and "talk" the first of the keys in the settings that nobody uses, or words about who does."""
    free: dict[str, str] = {}
    taken: dict[str, str] = {}
    for act in ("call", "talk"):
        told = []
        for keys in filter(None, (keys.strip() for keys in config["shortcut"][act].split(","))):
            holder = "they call me" if keys == free.get("call") else _who_has(keys)
            if not holder:
                free[act] = keys
                break
            told.append(f"{readable(keys)} is taken already ({holder}).")
        else:
            if told:
                taken[act] = " ".join([*told, f"Pick other keys for shortcut.{act} in the settings."])
    return free, taken


def set_shortcuts(config: Config) -> str:
    """Makes the shortcuts what the settings say. Where all keys for one are in use already, that one stays
    as it was, the other is set, and `shortcut_taken` is raised."""
    if system.NAME != "linux" and not _keys:
        return _tell_her() or "My shortcuts are there as soon as I am."
    free, taken = free_shortcuts(config)
    now = shortcuts()
    wanted = {act: free.get(act) or now[act] for act in ("call", "talk") if act in free or act in taken and act in now}
    if _keys:
        for act in _keys.hold(wanted):
            taken[act] = f"I did not get {readable(wanted.pop(act))}. Pick other keys for shortcut.{act} in the settings."
    else:
        _write_shortcuts(wanted)
    said = [f"{readable(keys)} {'calls me' if act == 'call' else 'makes me listen'}." for act, keys in wanted.items()]
    if taken:
        raise Problem("shortcut_taken", " ".join([*said, *taken.values()]))
    return " ".join(said) or "No shortcut calls me."


def let_go_of_shortcuts() -> None:
    """She moved out, or leaves."""
    if _keys:
        _keys.hold({})


def keys_outlive_her() -> bool:
    """Whether the shortcut also starts her. GNOME keeps it, elsewhere it goes with her."""
    return _keys is None and bool(shortcuts().get("call"))


def _tell_her() -> str:
    """From a terminal: she holds the keys, so she has to do it. Returns "" when she is not there."""
    from .remote import is_there, send
    return send("shortcuts") if is_there() else ""


def shortcuts() -> dict[str, str]:
    """The keys that really call her: "call", "talk", both or none."""
    if _keys:
        return dict(_keys.now)
    try:
        Gio, _ = _gio()
    except Problem:
        return {}
    paths = Gio.Settings.new(KEYS).get_strv("custom-keybindings")
    return {act: Gio.Settings.new_with_path(f"{KEYS}.custom-keybinding", f"{OWN}{act}/").get_string("binding")
            for act in ("call", "talk") if f"{OWN}{act}/" in paths}


def _gio():
    run = f"{system.own_command(LAUNCHER, data_dir())} call"
    if system.NAME != "linux":
        raise Problem("no_shortcut_here", "Here I hold my shortcuts myself, and I am not running.")
    import gi
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    if not source or not source.lookup(KEYS, True) or "custom-keybindings" not in source.lookup(KEYS, True).list_keys():
        raise Problem("no_shortcut_here", f"Shortcuts I can set myself need GNOME. In your desktop's settings, let a shortcut run: {run}")
    return Gio, source


def _write_shortcuts(wanted: dict[str, str]) -> None:
    Gio, _ = _gio()
    keys = Gio.Settings.new(KEYS)
    paths = [p for p in keys.get_strv("custom-keybindings") if not p.startswith(OWN)]
    for act, accelerator in wanted.items():
        path = f"{OWN}{act}/"
        own = Gio.Settings.new_with_path(f"{KEYS}.custom-keybinding", path)
        own.set_string("name", "Klementine" if act == "call" else "Klementine listens")
        own.set_string("command", f"'{LAUNCHER}' {act}")
        own.set_string("binding", accelerator)
        paths.append(path)
    if paths != keys.get_strv("custom-keybindings"):
        keys.set_strv("custom-keybindings", paths)
    for act in {"call", "talk"} - set(wanted):
        own = Gio.Settings.new_with_path(f"{KEYS}.custom-keybinding", f"{OWN}{act}/")
        for name in ("name", "command", "binding"):
            own.reset(name)
    Gio.Settings.sync()


def _who_has(accelerator: str) -> str:
    """Who uses these keys already, in words, or ""."""
    if _keys:
        return _keys.who_has(accelerator)
    Gio, source = _gio()
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    def parsed(text: str) -> tuple:
        key, modifiers = Gtk.accelerator_parse(text)
        return key, int(modifiers)
    ours = parsed(accelerator)
    if not ours[0]:
        raise Problem("bad_config", f'"{accelerator}" is no shortcut. Write it like "<Control>space" or "<Super>k".')
    for name in SCHEMAS:
        schema = source.lookup(name, True)
        if not schema:
            continue
        settings = Gio.Settings.new(name)
        for key in schema.list_keys():
            if schema.get_key(key).get_value_type().dup_string() == "as" and key != "custom-keybindings":
                if any(parsed(text) == ours for text in settings.get_strv(key)):
                    return schema.get_key(key).get_summary() or key
    for path in Gio.Settings.new(KEYS).get_strv("custom-keybindings"):
        if not path.startswith(OWN):
            other = Gio.Settings.new_with_path(f"{KEYS}.custom-keybinding", path)
            if parsed(other.get_string("binding")) == ours:
                return other.get_string("name") or "a shortcut of yours"
    return ""
