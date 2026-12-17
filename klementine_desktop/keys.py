"""Her shortcuts on macOS and Windows. GNOME keeps them for her and starts `klementine call`; these two
have no such place, so she holds the keys herself while she is running, and lets go when she leaves.

Both ask the system for exactly these keys (Carbon's RegisterEventHotKey, Windows' RegisterHotKey). She
never sees any other key you press, and needs no permission to watch the keyboard.
"""

from __future__ import annotations

import ctypes
import queue
import threading
from typing import Any, Callable

from . import system
from .problem import Problem

Wanted = dict[str, str]  # "call" or "talk", and its keys in GNOME's notation


class Keys:
    """`pressed("call")` runs when you press them, in whatever thread the system likes. `now` is what she holds."""

    def __init__(self, pressed: Callable[[str], None]):
        self.now: Wanted = {}
        self._hands: Mac | Windows = Mac(pressed) if system.NAME == "mac" else Windows(pressed)

    def who_has(self, accelerator: str) -> str:
        """Who uses these keys already, or ""."""
        code = understood(accelerator)
        if code in [understood(keys) for keys in self.now.values()]:
            return ""
        return self._hands.who_has(*code)

    def hold(self, wanted: Wanted) -> list[str]:
        """Holds these and no others. Returns the acts whose keys she did not get after all."""
        self._hands.let_go()
        refused = self._hands.hold({act: understood(keys) for act, keys in wanted.items()}) if wanted else []
        self.now = {act: keys for act, keys in wanted.items() if act not in refused}
        return refused


def understood(accelerator: str) -> tuple[int, frozenset[str]]:
    """The key as this keyboard numbers it, and what is held down with it: "alt", "control", "shift", "super"."""
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, Gtk
    key, held = Gtk.accelerator_parse(accelerator)
    there, places = Gdk.Keymap.get_for_display(Gdk.Display.get_default()).get_entries_for_keyval(key) if key else (False, [])
    if not there or not places:
        raise Problem("bad_config", f'"{accelerator}" is no shortcut. Write it like "<Control>space" or "<Super>k".')
    kinds = {"alt": Gdk.ModifierType.MOD1_MASK, "control": Gdk.ModifierType.CONTROL_MASK, "shift": Gdk.ModifierType.SHIFT_MASK,
             "super": Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK}
    return (min(places, key=lambda place: (place.group, place.level)).keycode,
            frozenset(name for name, mask in kinds.items() if held & mask))


class Windows:
    """The keys belong to a thread, and only that thread hears of them."""

    HELD = {"alt": 1, "control": 2, "shift": 4, "super": 8}
    ONCE = 0x4000  # not again and again while they are held down
    PRESSED, LEAVE = 0x0312, 0x0012

    def __init__(self, pressed: Callable[[str], None]):
        self.pressed = pressed
        self.thread: threading.Thread | None = None
        self.number = 0

    def who_has(self, key: int, held: frozenset[str]) -> str:
        user = ctypes.WinDLL("user32")  # type: ignore[attr-defined]
        if not user.RegisterHotKey(None, 99, self._mask(held), key):
            return "Windows or another program uses them"
        user.UnregisterHotKey(None, 99)
        return ""

    def _mask(self, held: frozenset[str]) -> int:
        return sum(self.HELD[name] for name in held) | self.ONCE

    def hold(self, wanted: dict[str, tuple[int, frozenset[str]]]) -> list[str]:
        refused: queue.Queue[list[str]] = queue.Queue()
        self.thread = threading.Thread(target=self._listen, args=(wanted, refused), daemon=True)
        self.thread.start()
        return refused.get(timeout=5)

    def _listen(self, wanted: dict[str, tuple[int, frozenset[str]]], refused: queue.Queue) -> None:
        from ctypes import wintypes
        user, message, acts = ctypes.WinDLL("user32"), wintypes.MSG(), list(wanted)  # type: ignore[attr-defined]
        user.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # from here on others can leave it a message
        self.number = ctypes.WinDLL("kernel32").GetCurrentThreadId()  # type: ignore[attr-defined]
        got = [act for act in acts if user.RegisterHotKey(None, acts.index(act) + 1, self._mask(wanted[act][1]), wanted[act][0])]
        refused.put([act for act in acts if act not in got])
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == self.PRESSED:
                self.pressed(acts[message.wParam - 1])
        for act in got:
            user.UnregisterHotKey(None, acts.index(act) + 1)

    def let_go(self) -> None:
        if self.thread:
            ctypes.WinDLL("user32").PostThreadMessageW(self.number, self.LEAVE, 0, 0)  # type: ignore[attr-defined]
            self.thread.join(5)
            self.thread = None


class _Kind(ctypes.Structure):
    _fields_ = [("group", ctypes.c_uint32), ("kind", ctypes.c_uint32)]


class _Name(ctypes.Structure):
    _fields_ = [("who", ctypes.c_uint32), ("number", ctypes.c_uint32)]


class Mac:
    """The keys come through Carbon, on the main loop."""

    HELD = {"super": 0x100, "shift": 0x200, "alt": 0x800, "control": 0x1000}
    KEYBOARD, PRESSED = int.from_bytes(b"keyb", "big"), 5
    DIRECT, NAME, HERS = (int.from_bytes(name, "big") for name in (b"----", b"hkid", b"Klem"))

    def __init__(self, pressed: Callable[[str], None]):
        self.pressed = pressed
        self.acts: list[str] = []
        self.held: list[ctypes.c_void_p] = []
        self.carbon = carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        address, number = ctypes.c_void_p, ctypes.c_uint32
        carbon.GetEventDispatcherTarget.restype = address
        carbon.GetEventParameter.argtypes = [address, number, number, address, ctypes.c_ulong, address, address]
        carbon.RegisterEventHotKey.argtypes = [number, number, _Name, address, number, address]
        carbon.UnregisterEventHotKey.argtypes = [address]
        handler = ctypes.CFUNCTYPE(ctypes.c_int32, address, address, address)
        carbon.InstallEventHandler.argtypes = [address, handler, ctypes.c_ulong, address, address, address]
        self._handler = handler(self._heard)  # has to stay alive as long as she does
        kind = _Kind(self.KEYBOARD, self.PRESSED)
        carbon.InstallEventHandler(carbon.GetEventDispatcherTarget(), self._handler, 1, ctypes.byref(kind), None, None)

    def _heard(self, _next: int, event: int, _data: int) -> int:
        name = _Name()
        self.carbon.GetEventParameter(event, self.DIRECT, self.NAME, None, ctypes.sizeof(name), None, ctypes.byref(name))
        if name.who != self.HERS or name.number >= len(self.acts):
            return -9874  # eventNotHandledErr: it is somebody else's
        self.pressed(self.acts[name.number])
        return 0

    def who_has(self, key: int, held: frozenset[str]) -> str:
        """macOS never says no: it keeps what it uses itself and lets her wait for keys that don't come. So ask it first."""
        return "macOS uses them, see Keyboard Shortcuts in its settings" if (key, self._mask(held)) in self._of_the_system() else ""

    def _mask(self, held: frozenset[str]) -> int:
        return sum(self.HELD[name] for name in held)

    def _of_the_system(self) -> set[tuple[int, int]]:
        core = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        address = ctypes.c_void_p
        for name, gives, takes in (("CFArrayGetCount", ctypes.c_long, [address]), ("CFArrayGetValueAtIndex", address, [address, ctypes.c_long]),
                                   ("CFDictionaryGetValue", address, [address, address]), ("CFBooleanGetValue", ctypes.c_ubyte, [address]),
                                   ("CFNumberGetValue", ctypes.c_ubyte, [address, ctypes.c_long, address]), ("CFRelease", None, [address]),
                                   ("CFStringCreateWithCString", address, [address, ctypes.c_char_p, ctypes.c_uint32])):
            getattr(core, name).restype, getattr(core, name).argtypes = gives, takes
        words: dict[str, Any] = {name: core.CFStringCreateWithCString(None, f"kHISymbolicHotKey{name}".encode(), 0x08000100)
                                 for name in ("Code", "Modifiers", "Enabled")}

        def number(entry: int, name: str) -> int:
            value, there = ctypes.c_int64(), core.CFDictionaryGetValue(entry, words[name])
            return value.value if there and core.CFNumberGetValue(there, 4, ctypes.byref(value)) else -1
        every, found = address(), set()
        if self.carbon.CopySymbolicHotKeys(ctypes.byref(every)) == 0 and every:
            for index in range(core.CFArrayGetCount(every)):
                entry = core.CFArrayGetValueAtIndex(every, index)
                enabled = core.CFDictionaryGetValue(entry, words["Enabled"])
                if enabled and core.CFBooleanGetValue(enabled):
                    found.add((number(entry, "Code"), number(entry, "Modifiers") & 0x1F00))
            core.CFRelease(every)
        for word in words.values():
            core.CFRelease(word)
        return found

    def hold(self, wanted: dict[str, tuple[int, frozenset[str]]]) -> list[str]:
        refused = []
        self.acts = list(wanted)
        for act, (key, held) in wanted.items():
            place, name = ctypes.c_void_p(), _Name(self.HERS, self.acts.index(act))
            if self.carbon.RegisterEventHotKey(key, self._mask(held), name, self.carbon.GetEventDispatcherTarget(), 0, ctypes.byref(place)):
                refused.append(act)
            else:
                self.held.append(place)
        return refused

    def let_go(self) -> None:
        while self.held:
            self.carbon.UnregisterEventHotKey(self.held.pop())
        self.acts = []
