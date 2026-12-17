"""Where you write to her. The speech bubble itself is the paper: the text has no box of its own, grows
with what you write, and takes the words you say while you say them."""

from __future__ import annotations

import math
from collections import deque
from typing import Callable

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from .face import rgb  # noqa: E402

ENTER = (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter)
BAR, GAP = 3, 4  # pixels of the wave


class Draft(Gtk.ScrolledWindow):
    """The text. Enter sends it, Shift+Enter begins a new line."""

    def __init__(self, width: int, most: int):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.width, self.most = width, most
        self.hint, self.quiet = "", "#888888"
        self.on_enter: Callable[[], None] = lambda: None
        self.on_change: Callable[[], None] = lambda: None
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        self.view.get_accessible().set_name("Your message")
        self.view.connect("key-press-event", self._key)
        self.view.connect_after("draw", self._draw_hint)
        self.view.get_buffer().connect("changed", lambda _: self._changed())
        self.add(self.view)
        self.get_vadjustment().connect("value-changed", lambda _: self._all_in_sight())
        self.high = 0
        self._changed()

    @property
    def text(self) -> str:
        buffer = self.view.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

    @text.setter
    def text(self, text: str) -> None:
        self.view.get_buffer().set_text(text)

    def insert(self, words: str) -> None:
        """Puts words where you are writing, with the spaces that belong around them."""
        buffer = self.view.get_buffer()
        here = buffer.get_iter_at_mark(buffer.get_insert())
        after = here.get_char()
        before = here.copy()
        if before.backward_char() and not before.get_char().isspace():
            words = " " + words
        if after not in ("", "\0", "￼") and (after.isalnum() or after in "([“\"'"):
            words += " "
        buffer.insert_at_cursor(words)
        GLib.idle_add(lambda: self.view.scroll_mark_onscreen(buffer.get_insert()) and False)

    def fit(self) -> None:
        """As high as the text, up to `most`. Left to itself GTK measures it at the wrong width."""
        layout = self.view.create_pango_layout(self.text + "​")  # an empty last line counts as well
        layout.set_width(self.width * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        self.high = min(self.most, layout.get_pixel_size()[1])
        self.set_min_content_height(self.high)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC if self.high == self.most else Gtk.PolicyType.EXTERNAL)

    def _all_in_sight(self) -> None:
        """GTK scrolls to a new line before there is room for it, and stays there."""
        if self.high < self.most:
            self.get_vadjustment().set_value(0)

    def _changed(self) -> None:
        self.fit()
        self.on_change()

    def _key(self, view: Gtk.TextView, event: Gdk.EventKey) -> bool:
        if event.keyval not in ENTER or event.state & Gdk.ModifierType.SHIFT_MASK:
            return False
        if not view.im_context_filter_keypress(event):  # it may belong to a word somebody is composing
            self.on_enter()
        return True

    def _draw_hint(self, view: Gtk.TextView, ctx: cairo.Context) -> bool:
        if not view.get_buffer().get_char_count():
            ctx.set_source_rgb(*rgb(self.quiet))
            ctx.move_to(3, 0)  # clear of the caret
            PangoCairo.show_layout(ctx, view.create_pango_layout(self.hint))
        return False


class Wave(Gtk.DrawingArea):
    """What the microphone hears: the newest at the right, a dot for every moment of quiet."""

    def __init__(self) -> None:
        super().__init__()
        self.quiet, self.words = "#888888", ""
        self._levels: deque[float] = deque(maxlen=200)
        self._pair: list[float] = []
        self.set_size_request(-1, 16)
        self.connect("draw", self._draw)

    def begin(self) -> None:
        self._levels.clear()
        self._pair = []

    def hear(self, level: float) -> None:
        """From the thread that records, twenty times a second; two of them make a bar."""
        self._pair.append(level)
        if len(self._pair) == 2:
            self._levels.append(max(self._pair))
            self._pair = []
            GLib.idle_add(lambda: self.queue_draw() and False)

    def _draw(self, _widget: Gtk.Widget, ctx: cairo.Context) -> bool:
        wide, high = self.get_allocated_width(), self.get_allocated_height()
        ctx.set_source_rgb(*rgb(self.quiet))
        if self.words:
            layout = self.create_pango_layout(self.words)
            ctx.move_to(0, (high - layout.get_pixel_size()[1]) / 2)
            PangoCairo.show_layout(ctx, layout)
            return False
        count = (wide + GAP) // (BAR + GAP)
        levels = [0.0] * (count - len(self._levels)) + list(self._levels)[-count:]
        ctx.set_line_width(BAR)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        for i, level in enumerate(levels):
            x, long = i * (BAR + GAP) + BAR / 2, level * (min(high, 30) - BAR) / 2
            ctx.move_to(x, high / 2 - long)
            ctx.line_to(x, high / 2 + long + 0.01)
            ctx.stroke()
        return False


class Signs(Gtk.Box):
    """Round buttons with a sign on each, drawn here, because not every computer has a set of icons."""

    def __init__(self, kind: str, signs: dict[str, Callable[[cairo.Context], None]]) -> None:
        super().__init__(spacing=6)
        self.buttons, self.signs = {}, dict(signs)
        for name in signs:
            sign = Gtk.DrawingArea()
            sign.set_size_request(16, 16)
            sign.connect("draw", self._draw, name)
            button = self.buttons[name] = Gtk.Button()
            button.add(sign)
            button.get_style_context().add_class(kind)
            button.get_style_context().add_class(name)
            button.set_focus_on_click(False)  # you go on writing after a click
            self.pack_start(button, False, False, 0)

    @staticmethod
    def name(button: Gtk.Button, name: str) -> None:
        button.set_tooltip_text(name)
        button.get_accessible().set_name(name)

    def _draw(self, area: Gtk.DrawingArea, ctx: cairo.Context, name: str) -> bool:
        colour = area.get_style_context().get_color(area.get_state_flags())
        ctx.set_source_rgba(colour.red, colour.green, colour.blue, colour.alpha)
        ctx.translate(area.get_allocated_width() / 2 - 8, area.get_allocated_height() / 2 - 8)
        ctx.set_line_width(2)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        self.signs[name](ctx)
        ctx.stroke()
        return False


class Corner(Signs):
    """What every bubble has at its upper corner: her menu, and the way to close it."""

    def __init__(self) -> None:
        super().__init__("sign", {"more": self._dots, "close": self._cross})
        self.more, self.close = self.buttons["more"], self.buttons["close"]
        self.leads_back(False)
        self.name(self.close, "Close (Esc)")
        self.show_all()

    def leads_back(self, on: bool) -> None:
        """While the menu is open, its sign is the way back to the bubble below."""
        self.signs["more"] = self._bubble if on else self._dots
        self.name(self.more, "Back" if on else "Menu")
        self.more.queue_draw()

    @staticmethod
    def _dots(ctx: cairo.Context) -> None:
        for x in (3.5, 8, 12.5):
            ctx.move_to(x, 8)
            ctx.line_to(x, 8)

    @staticmethod
    def _bubble(ctx: cairo.Context) -> None:
        ctx.set_line_width(1.6)
        for x, y, turn in ((11.5, 5, -0.5), (11.5, 8.5, 0)):
            ctx.arc(x, y, 2.5, turn * math.pi, (turn + 0.5) * math.pi)
        for x, y in ((9.9, 11), (8, 13.4), (6.1, 11)):  # its tail, where hers is
            ctx.line_to(x, y)
        for x, y, turn in ((4.5, 8.5, 0.5), (4.5, 5, 1)):
            ctx.arc(x, y, 2.5, turn * math.pi, (turn + 0.5) * math.pi)
        ctx.close_path()

    @staticmethod
    def _cross(ctx: cairo.Context) -> None:
        ctx.set_line_width(1.6)
        ctx.move_to(4.5, 4.5)
        ctx.line_to(11.5, 11.5)
        ctx.move_to(11.5, 4.5)
        ctx.line_to(4.5, 11.5)


class Hands(Signs):
    """The two things to press: talk, and send."""

    def __init__(self) -> None:
        super().__init__("hand", {"mic": self._microphone, "go": self._arrow})
        self.mic, self.go = self.buttons["mic"], self.buttons["go"]
        self.name(self.go, "Send")
        self.listening(False)
        self.show_all()

    def listening(self, on: bool) -> None:
        self.name(self.mic, "Stop listening" if on else "Speak")
        style = self.mic.get_style_context()
        (style.add_class if on else style.remove_class)("on")

    @staticmethod
    def _arrow(ctx: cairo.Context) -> None:
        """The sign on the Enter key."""
        ctx.move_to(14, 3)
        ctx.line_to(14, 8)
        ctx.arc(12, 8, 2, 0, math.pi / 2)
        ctx.line_to(2, 10)
        ctx.move_to(6, 6)
        ctx.line_to(2, 10)
        ctx.line_to(6, 14)

    @staticmethod
    def _microphone(ctx: cairo.Context) -> None:
        ctx.arc(8, 3, 2.75, math.pi, 0)
        ctx.arc(8, 7.5, 2.75, 0, math.pi)
        ctx.close_path()
        ctx.fill()
        ctx.set_line_width(1.6)
        ctx.arc_negative(8, 7.5, 5.2, math.pi, 0)
        ctx.move_to(8, 12.7)
        ctx.line_to(8, 15.2)
