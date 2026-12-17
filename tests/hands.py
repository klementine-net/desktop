"""Hands and eyes for tests/person.py: real keys, a real mouse and pictures of the screen, on each system in its own way.
Only the standard library, so that the test can begin on a computer that has nothing she needs."""

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

PAUSE = 0.04


class Hands:
    """`press("ctrl", "space")`, `type("words")`, `click(x, y)`, `picture(file)`, and a window of somebody else's."""

    def press(self, *names):
        for name in names:
            self.key(name, True)
            time.sleep(PAUSE)
        for name in reversed(names):
            self.key(name, False)
            time.sleep(PAUSE)

    def type(self, text):
        for letter in text:
            self.press("space" if letter == " " else letter)


class Linux(Hands):
    """Through GNOME's own door for remote control, so it works in a session without a screen."""

    SAVE = ("ctrl", "s")
    NAMES = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "enter": "Return", "escape": "Escape", "tab": "Tab"}

    def __init__(self):
        import gi
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gio, GLib
        self.Gdk, self.Variant = Gdk, GLib.Variant
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.path = self._ask("/org/gnome/Mutter/RemoteDesktop", "", "CreateSession")[0]
        self._ask(self.path, ".Session", "Start")
        time.sleep(0.5)
        self.press("shift")  # the first key of a new keyboard is lost
        time.sleep(0.3)

    def _ask(self, path, part, what, words=None):
        name = "org.gnome.Mutter.RemoteDesktop"
        return self.bus.call_sync(name, path, name + part, what, words, None, 0, -1, None)

    def key(self, name, down):
        self._ask(self.path, ".Session", "NotifyKeyboardKeysym",
                  self.Variant("(ub)", (self.Gdk.keyval_from_name(self.NAMES.get(name, name)), down)))

    def gnome(self, script):
        """What GNOME's shell answers to a line of JavaScript."""
        name = "org.gnome.Shell"
        return self.bus.call_sync(name, "/org/gnome/Shell", name, "Eval", self.Variant("(s)", (script,)), None, 0, -1, None)[1]

    def click(self, x, y):
        for step in ((-9000, -9000), (x, y)):
            self._ask(self.path, ".Session", "NotifyPointerMotionRelative", self.Variant("(dd)", step))
            time.sleep(0.2)
        print("under the pointer:", self.gnome("""(() => { const [x, y] = global.get_pointer(); const a = global.stage.get_actor_at_pos(1, x, y);
            let w = a; while (w && !w.meta_window) w = w.get_parent(); const all = global.get_window_actors().map(m => [m.meta_window.get_title(),
            m.meta_window.is_client_decorated(), m.x, m.y, m.width, m.height, m.visible].join(" "));
            return [x, y, String(a), w ? w.meta_window.get_title() : "none", ...all].join(" | "); })()"""), flush=True)
        for down in (True, False):
            self._ask(self.path, ".Session", "NotifyPointerButton", self.Variant("(ib)", (0x110, down)))
            time.sleep(0.08)

    def picture(self, file):
        name = "org.gnome.Shell.Screenshot"
        self.bus.call_sync(name, "/org/gnome/Shell/Screenshot", name, "Screenshot", self.Variant("(bbs)", (True, False, str(file))), None, 0, -1, None)

    def neighbour(self, file):
        subprocess.Popen(["gnome-text-editor", "--standalone", "--ignore-session", str(file)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until = time.monotonic() + 40
        while "letter" not in self.gnome("global.display.focus_window?.get_title() ?? ''") and time.monotonic() < until:
            time.sleep(0.5)
        time.sleep(1)
        self.press("Super_L", "Up")
        time.sleep(1)

    def shell(self, command):
        return ["bash", "-lc", command]


class Mac(Hands):
    SAVE = ("cmd", "s")
    CODES = dict(zip("asdfhgzxcv", range(10)), b=11, q=12, w=13, e=14, r=15, y=16, t=17, o=31, u=32, i=34, p=35, l=37, j=38, k=40, n=45, m=46,
                 enter=36, tab=48, space=49, escape=53, cmd=55, shift=56, alt=58, ctrl=59)
    HELD = {"shift": 0x20000, "ctrl": 0x40000, "alt": 0x80000, "cmd": 0x100000}

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

    def __init__(self):
        self.lib = lib = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        address = ctypes.c_void_p
        lib.CGEventCreateKeyboardEvent.restype = lib.CGEventCreateMouseEvent.restype = address
        lib.CGEventCreateKeyboardEvent.argtypes = [address, ctypes.c_uint16, ctypes.c_bool]
        lib.CGEventCreateMouseEvent.argtypes = [address, ctypes.c_uint32, self.Point, ctypes.c_uint32]
        lib.CGEventSetFlags.argtypes = [address, ctypes.c_uint64]
        lib.CGEventPost.argtypes = [ctypes.c_uint32, address]
        lib.CFRelease.argtypes = [address]
        self.held = 0
        print("may press keys:", bool(lib.CGPreflightPostEventAccess()), flush=True)

    def _post(self, event):
        self.lib.CGEventPost(0, event)
        self.lib.CFRelease(event)

    def key(self, name, down):
        flag = self.HELD.get(name, 0)
        self.held = self.held | flag if down else self.held & ~flag
        event = self.lib.CGEventCreateKeyboardEvent(None, self.CODES[name], down)
        self.lib.CGEventSetFlags(event, self.held)
        self._post(event)

    def click(self, x, y):
        for kind in (5, 1, 2):  # there, down, up
            self._post(self.lib.CGEventCreateMouseEvent(None, kind, self.Point(x, y), 0))
            time.sleep(0.1)

    def picture(self, file):
        subprocess.run(["screencapture", "-x", str(file)], check=True)

    def neighbour(self, file):
        subprocess.run(["open", "-e", str(file)], check=True)
        time.sleep(5)
        self.script('tell application "Finder" to set all to bounds of window of desktop\n'
                    'tell application "TextEdit" to set bounds of window 1 to {0, 30, item 3 of all, (item 4 of all) - 80}\n'
                    'tell application "TextEdit" to activate')

    def script(self, text):
        done = subprocess.run(["osascript", "-e", text], capture_output=True, text=True, timeout=60)
        if done.returncode:
            print("osascript:", done.stderr.strip(), flush=True)
        return done.stdout.strip()

    def shell(self, command):
        return ["env", "-i", f"HOME={Path.home()}", f"USER={os.environ['USER']}", "TERM=xterm", "zsh", "-lic", command]  # as Terminal does


class Windows(Hands):
    SAVE = ("ctrl", "s")
    CODES = {"enter": 0x0D, "tab": 0x09, "space": 0x20, "escape": 0x1B, "ctrl": 0x11, "shift": 0x10, "alt": 0x12}

    def __init__(self):
        self.user = ctypes.WinDLL("user32")
        self.user.SetProcessDPIAware()
        self.user.GetForegroundWindow.restype = ctypes.c_void_p

    def key(self, name, down):
        code = self.CODES.get(name) or ord(name.upper())
        self.user.keybd_event(code, self.user.MapVirtualKeyW(code, 0), 0 if down else 2, None)

    def click(self, x, y):
        self.user.SetCursorPos(round(x), round(y))
        for what in (2, 4):
            time.sleep(0.1)
            self.user.mouse_event(what, 0, 0, 0, None)

    def picture(self, file):
        take = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing; $b = [System.Windows.Forms.SystemInformation]::VirtualScreen; "
                "$p = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
                "[System.Drawing.Graphics]::FromImage($p).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size); "
                f"$p.Save('{file}')")
        subprocess.run(["powershell.exe", "-NoProfile", "-Command", take], check=True, creationflags=0x08000000)

    def neighbour(self, file):
        subprocess.Popen(["notepad.exe", str(file)])
        time.sleep(4)
        self.user.ShowWindow(ctypes.c_void_p(self.user.GetForegroundWindow()), 3)  # as large as the screen

    def shell(self, command):
        import winreg
        paths = []
        for root, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"), (winreg.HKEY_CURRENT_USER, "Environment")):
            with winreg.OpenKey(root, key) as opened:
                try:
                    paths.append(winreg.ExpandEnvironmentStrings(winreg.QueryValueEx(opened, "Path")[0]))
                except FileNotFoundError:
                    pass
        os.environ["HER_TEST_PATH"] = ";".join(paths)  # what a new terminal gets
        return ["cmd.exe", "/d", "/c", f"set PATH=%HER_TEST_PATH%&& {command}"]


def hands():
    return {"darwin": Mac, "win32": Windows}.get(sys.platform, Linux)()
