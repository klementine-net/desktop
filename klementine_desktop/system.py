"""Everything that is different from one system to the next. The rest of her is the same code everywhere.

On all three GitHub's computers use her like a person does, for every new version (tests/person.py), and
`klementine doctor` finds out what is true on yours. INSTALL.md says what to do about it. Corrections belong
here.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import socket
import signal
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .problem import Problem

if TYPE_CHECKING:
    from gi.repository import Gdk, Gtk

# Every system is one of three: whatever is neither a Mac nor Windows draws through X11, like Linux.
NAME = {"darwin": "mac", "win32": "windows"}.get(sys.platform, "linux")
ADDRESS = ctypes.c_void_p


def described() -> str:
    """The system in a person's words: "Ubuntu 24.04.1 LTS"."""
    if NAME == "mac":
        return f"macOS {platform.mac_ver()[0]}"
    if NAME == "windows":
        return f"Windows {platform.release()}, where bash is the one of MSYS2"
    try:
        return platform.freedesktop_os_release()["PRETTY_NAME"]
    except (OSError, KeyError):
        return platform.system()


# ---- windows -----------------------------------------------------------------------------------


def for_windows() -> dict[str, str]:
    """What has to be in the environment before GTK is imported."""
    return {"GDK_BACKEND": "x11"} if NAME == "linux" else {}  # the only way to place herself, see window.py


def choose_display() -> None:
    """Before GTK is imported: says which windows she uses. Raises Problem when there can be none."""
    os.environ.update(for_windows())
    if NAME == "linux" and not os.environ.get("DISPLAY"):
        raise Problem("no_display", "There is no X display. On a Wayland desktop she needs XWayland.")


def kind_of_window() -> Gdk.WindowTypeHint:
    """For both of her windows: in front, in no list of windows, and without a shadow."""
    from gi.repository import Gdk
    # macOS gives a UTILITY window a shadow and hides it whenever another program is in front. Of the
    # kinds without either, only TOOLBAR may have the keyboard (gdk/quartz/gdkwindow-quartz.c).
    return Gdk.WindowTypeHint.TOOLBAR if NAME == "mac" else Gdk.WindowTypeHint.UTILITY


def settle_in() -> None:
    """Once, before her first window: on a Mac she is no app with a menu and a place in the Dock."""
    if NAME == "mac":
        _ask_cocoa(_ask_cocoa(_cocoa_class("NSApplication"), "sharedApplication"), "setActivationPolicy:", 1, kind=ctypes.c_long)
        _hear_every_click()


def stay_in_front() -> None:
    """After a window of hers came up. On a Mac GTK knows neither "on every desktop" nor a level that other windows respect."""
    if NAME != "mac":
        return
    windows = _ask_cocoa(_ask_cocoa(_cocoa_class("NSApplication"), "sharedApplication"), "windows")
    for number in range(_ask_cocoa(windows, "count", gives=ctypes.c_ulong)):
        window = _ask_cocoa(windows, "objectAtIndex:", number, kind=ctypes.c_ulong)
        if _ask_cocoa(window, "level", gives=ctypes.c_long) < 3:  # a tooltip is higher already
            _ask_cocoa(window, "setLevel:", 3, kind=ctypes.c_long)  # NSFloatingWindowLevel
            _ask_cocoa(window, "setCollectionBehavior:", 1 | 1 << 8, kind=ctypes.c_ulong)  # on every Space, and beside a full screen
        # A click on a button of hers leaves the keyboard where it is. macOS has this for panels only, and GTK makes none.
        quietly = "_setPreventsActivation:"
        if _ask_cocoa(window, "respondsToSelector:", _cocoa().sel_registerName(quietly.encode()), gives=ctypes.c_bool):
            _ask_cocoa(window, quietly, True, kind=ctypes.c_bool)


_is_awake: Any = None  # asks macOS whether her app is the one in front
_tell_the_truth = False


def _hear_every_click() -> None:
    """While somebody else has the keyboard her app is asleep, and GTK would spend the first click on waking it: you would
    have to press every button of hers twice. So GTK is told that she is awake whenever a mouse button goes down."""
    global _is_awake
    cocoa, kind = _cocoa(), ctypes.CFUNCTYPE(ctypes.c_bool, ADDRESS, ADDRESS)
    cocoa.class_replaceMethod.restype = ADDRESS
    cocoa.class_replaceMethod.argtypes = [ADDRESS, ADDRESS, kind, ctypes.c_char_p]

    def is_active(app: int, question: int) -> bool:
        if was(app, question):
            return True
        event = None if _tell_the_truth else _ask_cocoa(app, "currentEvent")
        return bool(event) and _ask_cocoa(event, "type", gives=ctypes.c_ulong) in (1, 3, 25)  # left, right, another button
    question = cocoa.sel_registerName(b"isActive")
    answer = kind(is_active)
    was = kind(cocoa.class_replaceMethod(_cocoa_class("NSApplication"), question, answer, b"B@:"))
    _is_awake = lambda: was(_ask_cocoa(_cocoa_class("NSApplication"), "sharedApplication"), question)
    _is_awake.keep = answer  # for as long as macOS may call it


def has_keyboard(window: Gtk.Window) -> bool:
    return window.is_active() and (NAME != "mac" or _is_awake())


_before = 0  # who had the keyboard before her: a window on Windows, a process on a Mac


def take_keyboard(window: Gtk.Window) -> None:
    """Gives the keyboard to this window, because the person asked for it."""
    global _before, _tell_the_truth
    _before = _who_has_the_keyboard() or _before
    if NAME == "linux":
        import gi
        gi.require_version("GdkX11", "3.0")
        from gi.repository import GdkX11
        # The server's own time, so that GNOME does not take this for a window pushing in.
        window.present_with_time(GdkX11.x11_get_server_time(window.get_window()))
        window.get_window().focus(GdkX11.x11_get_server_time(window.get_window()))
    else:
        from gi.repository import Gdk
        if NAME == "mac":
            # There the keyboard belongs to an app, then to one of its windows, and GTK only sees to the window.
            _tell_the_truth = True  # or it would think it has nothing to do
            _ask_cocoa(_ask_cocoa(_cocoa_class("NSApplication"), "sharedApplication"),
                       "activateIgnoringOtherApps:", True, kind=ctypes.c_bool)
            _tell_the_truth = False
        window.present()
        window.get_window().raise_()  # on Windows this is what asks for the foreground
        window.get_window().focus(Gdk.CURRENT_TIME)


def give_keyboard_back() -> None:
    """Right before her window goes. Linux gives it back by itself; the other two would leave it with nobody."""
    if not _before:
        return
    if NAME == "windows":
        ctypes.WinDLL("user32").SetForegroundWindow(ADDRESS(_before))  # type: ignore[attr-defined]
    elif NAME == "mac":
        app = _ask_cocoa(_cocoa_class("NSRunningApplication"), "runningApplicationWithProcessIdentifier:", _before, kind=ctypes.c_int)
        if app:
            _ask_cocoa(app, "activateWithOptions:", 2, kind=ctypes.c_ulong)


def _who_has_the_keyboard() -> int:
    """Somebody else's window or process, or 0 when it is hers already."""
    if NAME == "windows":
        user, process = ctypes.WinDLL("user32"), ctypes.c_ulong()  # type: ignore[attr-defined]
        user.GetForegroundWindow.restype = ADDRESS
        window = user.GetForegroundWindow() or 0
        user.GetWindowThreadProcessId(ADDRESS(window), ctypes.byref(process))
        return 0 if process.value == os.getpid() else window
    if NAME == "mac":
        app = _ask_cocoa(_ask_cocoa(_cocoa_class("NSWorkspace"), "sharedWorkspace"), "frontmostApplication")
        number = _ask_cocoa(app, "processIdentifier", gives=ctypes.c_int) if app else 0
        return 0 if number == os.getpid() else number
    return 0


def _cocoa() -> Any:
    import ctypes.util
    cocoa = ctypes.CDLL(ctypes.util.find_library("objc"))
    cocoa.objc_getClass.restype = cocoa.sel_registerName.restype = ADDRESS
    cocoa.objc_getClass.argtypes = cocoa.sel_registerName.argtypes = [ctypes.c_char_p]
    return cocoa


def _cocoa_class(name: str) -> int:
    return _cocoa().objc_getClass(name.encode())


def _ask_cocoa(whom: int, message: str, *words: Any, kind: Any = ADDRESS, gives: Any = ADDRESS) -> Any:
    """One message to one object of macOS. They all go through one function, so each call says what it takes and gives."""
    cocoa = _cocoa()
    return ctypes.CFUNCTYPE(gives, ADDRESS, ADDRESS, *[kind] * len(words))(("objc_msgSend", cocoa))(
        whom, cocoa.sel_registerName(message.encode()), *words)


def key_names() -> dict[str, str]:
    """What the keys are called that one holds down."""
    command = {"mac": "Cmd", "windows": "Win"}.get(NAME, "Super")
    return {"control": "Ctrl", "ctrl": "Ctrl", "primary": "Cmd" if NAME == "mac" else "Ctrl", "super": command, "meta": command,
            "alt": "Option" if NAME == "mac" else "Alt", "shift": "Shift"}


def prefers_dark() -> bool:
    """Whether the person has chosen a dark desktop."""
    if NAME == "mac":
        return subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True).stdout.strip() == b"Dark"
    if NAME == "windows":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except OSError:
            return False
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()  # asking for a schema that is missing ends the program
    schema = source and source.lookup("org.gnome.desktop.interface", True)
    return bool(schema and schema.has_key("color-scheme")
                and Gio.Settings.new("org.gnome.desktop.interface").get_string("color-scheme") == "prefer-dark")


def open_text(file: Path) -> None:
    """Opens a file in the person's editor."""
    if NAME == "mac":
        subprocess.Popen(["open", "-t", str(file)])
    elif NAME == "windows":
        subprocess.Popen(["notepad.exe", str(file)])
    else:
        from gi.repository import Gio
        Gio.AppInfo.launch_default_for_uri(file.as_uri(), None)


# ---- programs ----------------------------------------------------------------------------------

_NO_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def apart() -> dict[str, Any]:
    """For Popen: a program that outlives this one, or that can be ended together with its children."""
    if NAME == "windows":
        return {"creationflags": _NO_CONSOLE | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    return {"start_new_session": True}


def quietly() -> dict[str, Any]:
    """For Popen: a small helper that must not open a console."""
    return {"creationflags": _NO_CONSOLE} if NAME == "windows" else {}


def keep_together(process: subprocess.Popen) -> None:
    """Right after a program was started with `apart()`: whatever it starts stays with it, so that `end` finds it."""
    if NAME != "windows":
        return  # there the new session does it
    # Bash starts a program through a helper that is gone at once, and then nobody is its parent any more.
    # A job keeps them all. It has no limits, so what is left running after a command goes on.
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if job:
        process.job = subprocess.Handle(job)  # type: ignore[attr-defined]  closes itself with the process object
        if not kernel.AssignProcessToJobObject(job, int(process._handle)):  # type: ignore[attr-defined]
            del process.job  # type: ignore[attr-defined]


def end(process: subprocess.Popen) -> None:
    """Ends a program that was started with `apart()`, and everything it started."""
    if NAME == "windows" and hasattr(process, "job"):
        import ctypes
        from ctypes import wintypes
        ctypes.WinDLL("kernel32").TerminateJobObject(wintypes.HANDLE(int(process.job)), 1)  # type: ignore[attr-defined]
        return
    if NAME == "windows":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, **quietly())
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def last_words() -> list[int]:
    """The signals that ask her to leave."""
    return [getattr(signal, name) for name in ("SIGTERM", "SIGINT", "SIGHUP") if hasattr(signal, name)]


def bash() -> str:
    """The bash her commands run in."""
    if NAME != "windows":
        return "bash"
    # By its bare name, Windows would find the one of WSL first, which is another computer. Hers
    # belongs to the MSYS2 her Python comes from: C:/msys64/ucrt64/bin/python.exe.
    found = Path(sys.executable).resolve().parents[2] / "usr/bin/bash.exe"
    if not found.exists():
        raise Problem("no_shell", f"There is no {found}. She needs the Python and the bash of MSYS2, see INSTALL.md.")
    return str(found)


def hang_up(line: socket.socket) -> None:
    """Ends a connection another thread is waiting at."""
    try:
        socket.socket.shutdown(line, socket.SHUT_RDWR)  # of the line itself: encryption would want to say goodbye first
        if NAME == "windows":  # there, the other thread waits on until the line is gone
            socket.close(line.detach())
    except OSError:
        pass  # already over


def _paths(environment: dict[str, str]) -> list[str]:
    """Where programs are."""
    # A Mac does not tell a program that starts with the desktop about Homebrew, and Windows nobody about MSYS2.
    more = {"mac": ["/opt/homebrew/bin", "/usr/local/bin"], "windows": [str(Path(sys.executable).parent)]}
    return [environment.get("PATH", ""), *more.get(NAME, [])]


def around_bash(environment: dict[str, str], own: Path) -> dict[str, str]:
    """What the shell has to find in its environment; `own` is the folder with her own command."""
    changed = {**environment, "PATH": os.pathsep.join([*_paths(environment), str(own)])}
    if NAME == "mac":  # with the desktop she starts without a language, and then no program can write an ü
        changed.setdefault("LANG", "en_US.UTF-8")
    if NAME == "windows":  # without these, MSYS2 forgets the PATH, the folder and where home is
        changed.pop("ORIGINAL_PATH", None)  # from a shell of MSYS2 she was started in: it would count instead of this PATH
        changed.update(MSYSTEM="UCRT64", MSYS2_PATH_TYPE="inherit", CHERE_INVOKING="1", HOME=str(Path.home()))
        changed.setdefault("PYTHONUTF8", "1")  # or Python there reads and writes in the code page of the country
    return changed


def microphone() -> list[str]:
    """Writes raw 16-bit, 16 kHz, mono samples to its output until it is stopped."""
    raw = ["-t", "raw", "-e", "signed-integer", "-b", "16", "-r", "16000", "-c", "1", "-"]
    return {
        "linux": ["arecord", "--quiet", "--file-type", "raw", "--format", "S16_LE", "--rate", "16000", "--channels", "1"],
        "mac": ["rec", "-q", *raw],
        "windows": ["sox", "-q", "-t", "waveaudio", "default", *raw],
    }[NAME]


# ---- herself -----------------------------------------------------------------------------------


def start_file() -> str:
    """What a person starts in her folder, as README.md says it."""
    return "klementine.cmd" if NAME == "windows" else "./klementine"


def starter(launcher: Path) -> list[str]:
    """The beginning of a command line that runs her launcher."""
    if NAME == "linux":
        return [str(launcher)]  # its first line names the Python that has GTK
    silent = Path(sys.executable).with_name("pythonw.exe")  # on Windows: the one without a console
    return [str(silent) if NAME == "windows" and silent.exists() else sys.executable, str(launcher)]


def own_command(launcher: Path, data: Path) -> Path:
    """The file to run as `klementine`. Where the launcher cannot be it, small ones are written that call it."""
    if NAME == "linux":
        return launcher
    folder, python = data / "bin", Path(sys.executable)
    if python.name == "pythonw.exe":  # she runs without a console, but what she says here has to be seen
        python = python.with_name("python.exe")
    files = {folder / "klementine": f'#!/bin/sh\nexec "{python.as_posix()}" "{launcher.as_posix()}" "$@"\n'}
    if NAME == "windows":
        files[folder / "klementine.cmd"] = f'@chcp 65001 >nul\r\n@"{python}" "{launcher}" %*\r\n'
    folder.mkdir(parents=True, exist_ok=True)
    for file, text in files.items():
        if not file.exists() or file.read_bytes() != text.encode():
            file.write_bytes(text.encode())
            file.chmod(0o755)
    return folder / "klementine"


def found(program: str) -> str | None:
    """Where a program is, looked up where her own commands would find it."""
    return shutil.which(program, path=os.pathsep.join(_paths(dict(os.environ))))


def command_folder() -> Path:
    """Where a terminal finds her command after she moved in."""
    if NAME == "mac":  # ~/.local/bin is nowhere there, and Homebrew's folder belongs to the person
        for folder in (Path("/opt/homebrew/bin"), Path("/usr/local/bin")):
            if (folder / "brew").exists():
                return folder
    return Path.home() / ".local/bin"


def find_commands_in(folder: Path, wanted: bool) -> None:
    """Puts a folder on the person's PATH on Windows, or takes it off again. New terminals know about it."""
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            before, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            before, kind = "", winreg.REG_EXPAND_SZ
        after = ";".join([part for part in before.split(";") if part and part != str(folder)] + [str(folder)] * wanted)
        if after == before:
            return
        winreg.SetValueEx(key, "Path", 0, kind, after)
    ctypes.WinDLL("user32").SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 1000, None)  # type: ignore[attr-defined]


def write_link(place: Path, command: list[str], icon: Path) -> None:
    """A link in Windows' start menu. It opens no console, as a .cmd would."""
    make = ("$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:HER_PLACE); $link.TargetPath = $env:HER_PROGRAM; "
            "$link.Arguments = $env:HER_WORDS; $link.IconLocation = $env:HER_ICON; $link.Save()")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", make], capture_output=True, **quietly(), env={
        **os.environ, "HER_PLACE": str(place), "HER_PROGRAM": command[0], "HER_ICON": str(icon),
        "HER_WORDS": subprocess.list2cmdline(command[1:])})
    if done.returncode or not place.exists():
        raise Problem("not_moved_in", f"Windows did not let me write {place}. {done.stderr.decode(errors='replace').strip()}".strip())
