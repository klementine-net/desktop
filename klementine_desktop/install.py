"""Moving in: the `klementine` command, the start with the desktop, and where there is one, an entry
among the apps and the shortcut. Every step can run again without harm, and `uninstall` takes all of
it back.

`_places` says what there is on each system and `_contents` what is in it. The Mac and Windows ones
have never run on a real one, see system.py.
"""

from __future__ import annotations

import os
import plistlib
from pathlib import Path

from . import system
from .config import SOURCE, Config, config_dir, data_dir
from .problem import Problem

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
            "command": home / ".local/bin/klementine",
            "autostart": home / f"Library/LaunchAgents/{APP}.plist",
        }
    if system.NAME == "windows":
        roaming = Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
        return {"autostart": roaming / "Microsoft/Windows/Start Menu/Programs/Startup/Klementine.cmd"}
    share = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return {
        "command": home / ".local/bin/klementine",
        "app": share / f"applications/{APP}.desktop",
        "icon": share / f"icons/hicolor/scalable/apps/{APP}.svg",
        "autostart": config / f"autostart/{APP}.desktop",
    }


def is_installed() -> bool:
    places = _places()
    return places.get("app", places["autostart"]).exists()


def _contents(name: str) -> dict[str, bytes]:
    """What goes into the places that are files of ours."""
    if system.NAME == "mac":
        return {"autostart": plistlib.dumps({
            "Label": APP, "ProgramArguments": [*system.starter(LAUNCHER), "run"], "RunAtLoad": True,
            "LimitLoadToSessionType": "Aqua", "ProcessType": "Interactive"})}
    if system.NAME == "windows":
        start = " ".join(f'"{part}"' for part in system.starter(LAUNCHER)).replace("%", "%%")
        return {"autostart": f'@chcp 65001 >nul\r\n@start "" {start} run\r\n'.encode()}
    return {
        "icon": Path(__file__).with_name("icon.svg").read_bytes(),
        "app": _entry(name, "start").encode(),
        "autostart": _entry(name, "run").encode(),
    }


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
    said = ["I live here now, and I start with your desktop."]
    command, own = places.get("command"), system.own_command(LAUNCHER, data_dir())
    if command and command.exists() and command.resolve() != own.resolve() and not command.is_symlink():
        said.append(f"{command} is another program, so I left it alone.")
    elif command:
        command.unlink(missing_ok=True)
        command.symlink_to(own)
    for name, content in _contents(config["name"]).items():
        places[name].write_bytes(content)
    if "app" in places:
        for folder in (places["app"].parent, places["icon"].parents[2]):
            os.utime(folder)  # the desktop looks at the folder's time to notice a new app and its icon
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
        place.unlink(missing_ok=True)
    try:
        _write_shortcuts({})
    except Problem:
        pass
    return f"Moved out. Your settings and her memory are still in {config_dir()} and {data_dir()}."


# ---- shortcuts ---------------------------------------------------------------------------------


def readable(keys: str) -> str:
    """"<Control>space" as "Ctrl+Space"."""
    names = {"control": "Ctrl", "ctrl": "Ctrl", "primary": "Ctrl", "super": "Super", "alt": "Alt", "shift": "Shift"}
    parts = keys.replace(">", "<").split("<")
    return "+".join(names.get(p.lower(), p[:1].upper() + p[1:]) for p in parts if p)


def set_shortcuts(config: Config) -> str:
    """Makes the desktop's shortcuts what the settings say. Where the desktop itself uses the keys, that
    one stays as it was, the other is set, and `shortcut_taken` is raised."""
    wanted = {act: config["shortcut"][act].strip() for act in ("call", "talk")}
    wanted = {act: keys for act, keys in wanted.items() if keys}
    holders = {act: _who_has(keys) for act, keys in wanted.items()}
    if wanted.get("talk") and wanted["talk"] == wanted.get("call"):
        holders["talk"] = "they call me"
    taken, now = [], shortcuts()
    for act, holder in holders.items():
        if holder:
            taken.append(f"{readable(wanted[act])} is taken already ({holder}). Pick other keys for shortcut.{act} in the settings.")
            wanted[act] = now.get(act, "")
    wanted = {act: keys for act, keys in wanted.items() if keys}
    _write_shortcuts(wanted)
    said = [f"{readable(keys)} {'calls me' if act == 'call' else 'makes me listen'}." for act, keys in wanted.items()]
    if taken:
        raise Problem("shortcut_taken", " ".join(said + taken))
    return " ".join(said) or "No shortcut calls me."


def shortcuts() -> dict[str, str]:
    """The keys the desktop really calls her with: "call", "talk", both or none."""
    try:
        Gio, _ = _gio()
    except Problem:
        return {}
    paths = Gio.Settings.new(KEYS).get_strv("custom-keybindings")
    return {act: Gio.Settings.new_with_path(f"{KEYS}.custom-keybinding", f"{OWN}{act}/").get_string("binding")
            for act in ("call", "talk") if f"{OWN}{act}/" in paths}


def can_set_shortcuts() -> bool:
    try:
        _gio()
        return True
    except Problem:
        return False


def _gio():
    run = f"{system.own_command(LAUNCHER, data_dir())} call"
    if system.NAME != "linux":
        raise Problem("no_shortcut_here", f"I can't set a shortcut here myself. INSTALL.md says how to give one this command: {run}")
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
    """The name of the desktop's own setting that uses these keys, or ""."""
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
