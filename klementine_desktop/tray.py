"""Her face in the tray, with a small menu behind it: the place she is in when she is hidden.

On Linux she speaks to the tray herself, in the words KDE gave it (StatusNotifierItem) and Ubuntu's for the menu
(com.canonical.dbusmenu), because the library for that is on no Ubuntu by default. macOS and Windows know GTK's.
A desktop without a tray is fine: then there is no face, and the shortcut brings her back.
"""

from __future__ import annotations

import sys
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import face, system  # noqa: E402

Entries = list[tuple[str, Callable[[], None]]]

WATCHER = "org.kde.StatusNotifierWatcher"
ITEM = """<node><interface name="org.kde.StatusNotifierItem">
<property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
<property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
<property name="IconName" type="s" access="read"/><property name="IconPixmap" type="a(iiay)" access="read"/>
<property name="ItemIsMenu" type="b" access="read"/><property name="Menu" type="o" access="read"/>
<signal name="NewIcon"/><signal name="NewTitle"/>
</interface></node>"""
MENU = """<node><interface name="com.canonical.dbusmenu">
<property name="Version" type="u" access="read"/><property name="Status" type="s" access="read"/>
<property name="TextDirection" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
<arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
<method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{sv})" direction="out"/></method>
<method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/></method>
<method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/></method>
<signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
<signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
</interface></node>"""


def tray(name: str, colours: dict[str, str], entries: Callable[[], Entries]) -> Spoken | Drawn:
    """`entries` is asked for the menu each time, because what it offers changes with her."""
    return (Spoken if system.NAME == "linux" else Drawn)(name, colours, entries)


def portrait(size: int, colours: dict[str, str]) -> cairo.ImageSurface:
    """Her face as she rests, filling a square."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surface)
    ctx.scale(size / (2 * face.RADIUS + 8), size / (2 * face.RADIUS + 8))
    ctx.translate(face.RADIUS + 4 - 200, 2 * face.RADIUS + 4 - face.GROUND)
    face.draw(ctx, colours, face.face("happy"), face.shape_of("happy"))
    surface.flush()
    return surface


class Spoken:
    """The tray of a Linux desktop, through the session's bus."""

    def __init__(self, name: str, colours: dict[str, str], entries: Callable[[], Entries]):
        self.name, self.colours, self.entries = name, colours, entries
        self.there = False
        self.revision = 1
        self._registered: list[int] = []
        self._watch = 0
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            for path, words, asked in (("/StatusNotifierItem", ITEM, None), ("/MenuBar", MENU, self._asked)):
                about = Gio.DBusNodeInfo.new_for_xml(words).interfaces[0]
                self._registered.append(self.bus.register_object(path, about, asked, self._property, None))
        except GLib.Error:
            return  # a desktop without a bus has no tray either
        # It may come later than she does, and again after the desktop's shell has started anew.
        self._watch = Gio.bus_watch_name(Gio.BusType.SESSION, WATCHER, Gio.BusNameWatcherFlags.NONE, self._came, self._went)

    def _came(self, bus: Gio.DBusConnection, _name: str, _owner: str) -> None:
        def answered(_bus: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
            try:
                bus.call_finish(result)
                self.there = True
            except GLib.Error:
                self.there = False
        bus.call(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                 GLib.Variant("(s)", (bus.get_unique_name(),)), None, Gio.DBusCallFlags.NONE, 5000, None, answered)

    def _went(self, *_: Any) -> None:
        self.there = False

    def changed(self) -> None:
        """The menu offers something else now."""
        self.revision += 1
        self._tell("/MenuBar", "com.canonical.dbusmenu", "LayoutUpdated", GLib.Variant("(ui)", (self.revision, 0)))

    def recolour(self, name: str, colours: dict[str, str]) -> None:
        self.name, self.colours = name, colours
        for signal in ("NewIcon", "NewTitle"):
            self._tell("/StatusNotifierItem", "org.kde.StatusNotifierItem", signal, None)

    def _tell(self, path: str, interface: str, signal: str, words: GLib.Variant | None) -> None:
        if self._registered:
            self.bus.emit_signal(None, path, interface, signal, words)

    def close(self) -> None:
        if self._watch:
            Gio.bus_unwatch_name(self._watch)
        for number in self._registered:
            self.bus.unregister_object(number)
        self._registered, self._watch, self.there = [], 0, False

    # ---- what the tray asks ----

    def _property(self, _bus: Any, _sender: str, _path: str, _interface: str, name: str) -> GLib.Variant:
        if name == "IconPixmap":
            return GLib.Variant("a(iiay)", [(size, size, _for_the_bus(portrait(size, self.colours))) for size in (22, 24, 32, 44, 48, 64)])
        return {"Category": GLib.Variant("s", "ApplicationStatus"), "Id": GLib.Variant("s", "klementine"),
                "Title": GLib.Variant("s", self.name), "IconName": GLib.Variant("s", ""), "ItemIsMenu": GLib.Variant("b", True),
                "Menu": GLib.Variant("o", "/MenuBar"), "Version": GLib.Variant("u", 3), "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "Active" if _interface.endswith("Item") else "normal"),
                "IconThemePath": GLib.Variant("as", [])}[name]

    def _entry(self, number: int) -> dict[str, GLib.Variant]:
        if number == 0:
            return {"children-display": GLib.Variant("s", "submenu")}
        entries = self.entries()
        label = entries[number - 1][0].replace("_", "__") if number <= len(entries) else ""  # one _ would mark a key
        return {"label": GLib.Variant("s", label), "visible": GLib.Variant("b", bool(label)), "enabled": GLib.Variant("b", True)}

    def _asked(self, _bus: Any, _sender: str, _path: str, _interface: str, what: str, words: GLib.Variant, answer: Gio.DBusMethodInvocation) -> None:
        said = words.unpack()
        if what == "GetLayout":
            below = [GLib.Variant("(ia{sv}av)", (number, self._entry(number), [])) for number in range(1, len(self.entries()) + 1)]
            top = said[0]
            answer.return_value(GLib.Variant("(u(ia{sv}av))", (self.revision, (top, self._entry(top), below if top == 0 and said[1] else []))))
        elif what == "GetGroupProperties":
            numbers = said[0] or range(len(self.entries()) + 1)
            answer.return_value(GLib.Variant("(a(ia{sv}))", ([(number, self._entry(number)) for number in numbers],)))
        elif what == "GetProperty":
            answer.return_value(GLib.Variant("(v)", (self._entry(said[0]).get(said[1], GLib.Variant("s", "")),)))
        elif what == "AboutToShow":
            answer.return_value(GLib.Variant("(b)", (False,)))
        elif what == "AboutToShowGroup":
            answer.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            events = said[0] if what == "EventGroup" else [said]
            answer.return_value(GLib.Variant("(ai)", ([],)) if what == "EventGroup" else None)
            for number, happened, *_ in events:
                entries = self.entries()
                if happened == "clicked" and 0 < number <= len(entries):
                    GLib.idle_add(lambda chosen=entries[number - 1][1]: chosen() and False)


def _for_the_bus(surface: cairo.ImageSurface) -> bytes:
    """Alpha, red, green, blue, as the tray wants them; cairo has them as one number per pixel."""
    data = bytes(surface.get_data())
    if sys.byteorder == "big":
        return data
    turned = bytearray(len(data))
    for place in range(4):
        turned[place::4] = data[3 - place::4]
    return bytes(turned)


class Drawn:
    """The tray of macOS and Windows, as GTK has it."""

    def __init__(self, name: str, colours: dict[str, str], entries: Callable[[], Entries]):
        self.entries = entries
        self.icon = Gtk.StatusIcon()
        self.recolour(name, colours)
        self.icon.connect("activate", lambda icon: self._open(0, Gtk.get_current_event_time()))
        self.icon.connect("popup-menu", lambda icon, button, when: self._open(button, when))
        self.icon.set_visible(True)
        self.menu: Gtk.Menu | None = None

    @property
    def there(self) -> bool:
        return self.icon.is_embedded()

    def recolour(self, name: str, colours: dict[str, str]) -> None:
        self.icon.set_from_pixbuf(Gdk.pixbuf_get_from_surface(portrait(44, colours), 0, 0, 44, 44))
        self.icon.set_tooltip_text(name)
        self.icon.set_title(name)

    def _open(self, button: int, when: int) -> None:
        self.menu = Gtk.Menu()
        for label, function in self.entries():
            entry = Gtk.MenuItem(label=label)
            entry.connect("activate", lambda _, chosen=function: GLib.idle_add(lambda: chosen() and False))
            self.menu.append(entry)
        self.menu.show_all()
        self.menu.popup(None, None, Gtk.StatusIcon.position_menu, self.icon, button, when)

    def changed(self) -> None:
        """The menu is made anew each time it opens."""

    def close(self) -> None:
        self.icon.set_visible(False)
