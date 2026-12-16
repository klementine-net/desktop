"""Her two windows: her body, which never takes the keyboard, and the bubble, which does.

They are two because of the focus: closing the bubble gives the keyboard back to whatever you were
writing in. Both go through X11 (XWayland on a Wayland desktop), because GNOME lets no Wayland
window place itself or stay in front. GTK 3 and not 4 for the same reason: 4 has neither call.
"""

from __future__ import annotations

import html
import math
import re
import time
from typing import Callable

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkX11, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from .face import rgb  # noqa: E402
from .motion import Motion  # noqa: E402

WIDTH = 344
HEIGHT = 460  # the tallest the bubble gets; its card takes what it needs
MARGIN = 2  # for the hairline around the card
RADIUS = 18
TAIL = 10
BREATHS = 12  # frames a second while nothing but her breath moves
PADDING = 14
INSIDE = WIDTH - 2 * (MARGIN + PADDING)
TEXT_HEIGHT, COMMAND_HEIGHT = 280, 170  # before they scroll

# Flat: one hairline and no shadow. The accent is what you press, and where you type.
LIGHT = dict(card="#fffdf9", ink="#24231d", quiet="#6b675c", line="#d8cfbf", field="#f3ede2", accent="#ff8432")
DARK = dict(card="#26241f", ink="#f5f0e6", quiet="#b5ae9f", line="#4a453b", field="#35322b", accent="#ff8432")

CSS = """
window.klementine {{ background: transparent; }}
.klementine .card {{ background: transparent; color: {ink}; padding: {padding}px; }}
.klementine label {{ color: {ink}; }}
.klementine label.quiet {{ color: {quiet}; font-size: 90%; }}
.klementine label.command {{ background: {field}; border-radius: 10px; padding: 10px; font-family: monospace; font-size: 90%; }}
.klementine label link {{ color: {ink}; text-decoration-line: underline; }}
.klementine entry {{ background: {field}; color: {ink}; caret-color: {accent}; border: 1px solid transparent;
  border-radius: 12px; min-height: 38px; padding: 0 12px; box-shadow: none; outline: none; }}
.klementine entry:focus {{ border-color: {accent}; }}
.klementine entry selection {{ background: {accent}; color: #24231d; }}
.klementine button {{ background: {field}; color: {ink}; border: 1px solid transparent; border-radius: 12px; min-height: 36px;
  min-width: 36px; padding: 0 12px; box-shadow: none; text-shadow: none; outline: none; }}
.klementine button label {{ color: inherit; }}
.klementine button:hover {{ background: {line}; }}
.klementine button:focus {{ border-color: {ink}; }}
.klementine button:disabled {{ opacity: 0.5; }}
.klementine button.main {{ background: {accent}; color: #24231d; font-weight: bold; }}
.klementine button.main:hover {{ background: shade({accent}, 0.94); }}
.klementine button.entry {{ background: transparent; }}
.klementine button.entry:hover, .klementine button.entry:focus {{ background: {field}; border-color: transparent; }}
.klementine button.mic {{ padding: 0; min-width: 38px; }}
.klementine scrolledwindow, .klementine viewport {{ background: transparent; }}
.klementine undershoot, .klementine overshoot {{ background: none; border: none; }}
.klementine scrollbar, .klementine scrollbar * {{ min-height: 0; min-width: 0; background: transparent; border: none; }}
.klementine scrollbar slider {{ min-width: 4px; background: {line}; border-radius: 4px; }}
"""


def markup(text: str) -> str:
    """The little Markdown a model writes, for a Gtk.Label."""
    out, code = [], False
    for line in text.strip().split("\n"):
        if line.lstrip().startswith("```"):
            code = not code
            continue
        safe = html.escape(line, quote=False)
        if code:
            out.append(f"<tt>{safe}</tt>")
            continue
        safe = re.sub(r"^#{1,6} +(.*)$", r"<b>\1</b>", safe)
        safe = re.sub(r"^(\s*)[-*] +", r"\1• ", safe)
        pieces = re.split(r"(`[^`]+`)", safe)
        for i, piece in enumerate(pieces):
            if i % 2:
                pieces[i] = f"<tt>{piece[1:-1]}</tt>"
                continue
            piece = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", piece)
            piece = re.sub(r"\[([^\]]+)\]\((https?://[^)\s\"]+)\)", r'<a href="\2">\1</a>', piece)
            pieces[i] = piece
        out.append("".join(pieces))
    return "\n".join(out)


def _fit(scroll: Gtk.ScrolledWindow, label: Gtk.Label, most: int) -> None:
    """As high as the text, up to a limit. Left to itself GTK measures it at the wrong width."""
    label.show()
    scroll.set_min_content_height(min(most, label.get_preferred_height_for_width(INSIDE)[1]))


def _transparent(window: Gtk.Window) -> None:
    window.set_decorated(False)
    window.set_resizable(False)
    window.set_app_paintable(True)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    window.set_keep_above(True)
    window.stick()
    visual = window.get_screen().get_rgba_visual()
    if visual:
        window.set_visual(visual)
    window.get_style_context().add_class("klementine")


class Body(Gtk.Window):
    """The window she is drawn in. It moves with her; only her body catches the mouse."""

    def __init__(self, motion: Motion, name: str):
        super().__init__(title=name, type_hint=Gdk.WindowTypeHint.UTILITY)
        _transparent(self)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.motion = motion
        self.on_click: Callable[[], None] = lambda: None
        self.on_menu: Callable[[], None] = lambda: None
        self.on_pet: Callable[[], None] = lambda: None
        self.on_near: Callable[[], None] = lambda: None  # the pointer is over her
        self.on_moved: Callable[[], None] = lambda: None  # she stands somewhere else
        self._press: tuple[float, float, float, float] | None = None
        self._dragging = False
        self._stroked, self._last_stroke = 0.0, (0.0, 0.0, 0.0)
        self._at: tuple[int, int] | None = None
        self._here: tuple[int, int] | None = None
        self._shape = None
        self._drawn = time.monotonic()
        self._breathing = 0
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._pressed)
        self.connect("button-release-event", self._released)
        self.connect("motion-notify-event", self._moved)
        self.resize_to_her()
        self.add_tick_callback(self._frame)

    def resize_to_her(self) -> None:
        size = self.motion.size
        self.box = (round(size * 3), round(size * 2.1) + 84)  # room for the highest hop and what she throws
        self.rest = (self.box[0] / 2, self.box[1] - size * 0.25)  # where in the window her ground point is
        self.foot = self.rest
        self.set_size_request(*self.box)
        self.resize(*self.box)
        self._shape = self._at = None

    # Every frame while something moves; a few a second while she only breathes, so that a
    # companion who stands around all day costs next to nothing.

    def _frame(self, _widget: Gtk.Widget, _clock: Gdk.FrameClock) -> bool:
        if time.monotonic() - self._drawn < 1 / 75:  # fast screens, and displays without a limit
            return True
        self._advance()
        if self.motion.lively or self.motion.hopping:
            return True
        self._breathing = GLib.timeout_add(round(1000 / BREATHS), self._breathe)
        return False

    def _breathe(self) -> bool:
        self._advance()
        if not (self.motion.lively or self.motion.hopping):
            return True
        self._breathing = 0
        self.add_tick_callback(self._frame)
        return False

    def wake_up(self) -> None:
        """Something is about to move: do not wait for the next breath."""
        if self._breathing:
            GLib.source_remove(self._breathing)
            self._breathing = 0
            self.add_tick_callback(self._frame)

    def _advance(self) -> None:
        now = time.monotonic()
        gone, self._drawn = now - self._drawn, now
        self.motion.step(min(gone, 0.15))
        self._follow()
        self.queue_draw()

    def _follow(self) -> None:
        # GNOME keeps the window on the screen, so near an edge she moves within it instead.
        motion = self.motion
        area = self.get_display().get_monitor_at_point(round(motion.x), round(motion.y - 10)).get_workarea()
        at = (max(area.x, min(area.x + area.width - self.box[0], round(motion.x - self.rest[0]))),
              max(area.y, min(area.y + area.height - self.box[1], round(motion.y - self.rest[1]))))
        self.foot = (motion.x - at[0], motion.y - at[1])
        if at != self._at:
            self._at = at
            self.move(*at)
        here = (round(motion.x), round(motion.y))
        if here != self._here:
            self._here = here
            self.on_moved()
        shape = (motion.settled, round(motion.lift), round(motion.aside), round(self.foot[0]), round(self.foot[1]))
        if shape != self._shape and self.get_window():
            self._shape = shape
            region = cairo.Region()
            for left, top, wide, high in self.motion.slices():
                region.union(cairo.RectangleInt(math.floor(self.foot[0] + left), math.floor(self.foot[1] + top),
                                                math.ceil(wide), math.ceil(high) + 1))
            self.get_window().input_shape_combine_region(region, 0, 0)

    def _draw(self, _widget: Gtk.Widget, ctx: cairo.Context) -> bool:
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.set_source_rgba(0, 0, 0, 0)
        ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)
        ctx.translate(*self.foot)
        self.motion.draw(ctx)
        return True

    # ---- the mouse -----------------------------------------------------------------------------

    def _pressed(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        self.wake_up()
        if event.button == 3:
            self.on_menu()
        elif event.button == 1:
            self._press = (event.x_root, event.y_root, self.motion.x, self.motion.y)
        return True

    def _moved(self, _widget: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        dx, dy = event.x - self.foot[0], event.y - self.foot[1]
        size = self.motion.size
        self.wake_up()
        self.motion.look(dx / size * 2, (dy + size * 0.5) / size * 2, 0.6)
        self.on_near()
        if self._press:
            x0, y0, x, y = self._press
            if not self._dragging and math.hypot(event.x_root - x0, event.y_root - y0) > 6:
                self._dragging = True
                self.motion.grab()
            if self._dragging:
                self.motion.drag(x + event.x_root - x0, y + event.y_root - y0)
            return True
        px, py, when = self._last_stroke
        if event.time - when < 250:  # stroking her: back and forth without a click
            self._stroked += math.hypot(event.x - px, event.y - py)
        else:
            self._stroked = 0
        self._last_stroke = (event.x, event.y, event.time)
        if self._stroked > size * 5:
            self._stroked = 0
            self.on_pet()
        return True

    def _released(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button != 1 or not self._press:
            return True
        self._press = None
        if self._dragging:
            self._dragging = False
            self.motion.drop()
        else:
            self.on_click()
        return True


class Bubble(Gtk.Window):
    """Her speech bubble. `show_view` says what it holds; exactly one view at a time:

    field      you may type or speak
    listening  she records you
    working    she thinks or runs a command
    asking     she wants to run a command and waits for you
    answer     what she said, and a field to write back
    help       she needs something from you, with the one button for it
    note       a word from her that wants no answer; it never takes the keyboard
    menu       what a right-click on her offers
    """

    def __init__(self, name: str, theme: str):
        super().__init__(title=name, type_hint=Gdk.WindowTypeHint.UTILITY)
        _transparent(self)
        self.view = ""
        self._beside: tuple[Motion, Gdk.Rectangle] | None = None
        self.below = False  # whether it hangs under her, when there is no room above
        self.tail_x = WIDTH / 2
        self.on_send: Callable[[str], None] = lambda text: None
        self.on_listen: Callable[[], None] = lambda: None
        self.on_escape: Callable[[], None] = lambda: None
        self.on_stop: Callable[[], None] = lambda: None
        self.on_left: Callable[[], None] = lambda: None  # the keyboard went to another window
        self.on_answer: Callable[[str], None] = lambda answer: None
        self.on_action: Callable[[], None] = lambda: None
        self.set_size_request(WIDTH, HEIGHT)
        self._provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), self._provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.set_theme(theme)
        self._build()
        self.connect("draw", self._draw)
        self.connect("key-press-event", self._key)
        self.connect("notify::is-active", lambda *_: None if self.is_active() else self.on_left())
        self.read = False  # whether the pointer is over it
        self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("enter-notify-event", lambda _w, event: self._hover(True, event))
        self.connect("leave-notify-event", lambda _w, event: self._hover(False, event))
        self.connect("delete-event", lambda *_: self.on_escape() or True)

    def set_theme(self, theme: str) -> None:
        if theme == "auto":
            try:
                dark = Gio.Settings.new("org.gnome.desktop.interface").get_string("color-scheme") == "prefer-dark"
            except GLib.Error:
                dark = False
        else:
            dark = theme == "dark"
        self.colours = DARK if dark else LIGHT
        self._provider.load_from_data(CSS.format(**self.colours, padding=PADDING).encode())

    def _build(self) -> None:
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.card.get_style_context().add_class("card")
        self.text = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True, width_request=INSIDE)
        self.text.set_can_focus(False)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroll.add(self.text)
        self.status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.status.get_style_context().add_class("quiet")
        self.stop = self._button("Stop", lambda: self.on_stop())
        self.progress = Gtk.Box(spacing=8)
        self.progress.pack_start(self.status, True, True, 0)
        self.progress.pack_end(self.stop, False, False, 0)
        self.command = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.CHAR, xalign=0, selectable=True, width_request=INSIDE)
        self.command.set_can_focus(False)
        self.command.get_style_context().add_class("command")
        whole = Pango.AttrList()  # no hyphen where a line wraps: you allow exactly what you read
        whole.insert(Pango.attr_insert_hyphens_new(False))
        self.command.set_attributes(whole)
        self.command_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.command_scroll.add(self.command)
        self.run = self._button("Run", lambda: self.on_answer("yes"), main=True)
        self.run_all = self._button("Run all", lambda: self.on_answer("all"))
        self.run_all.set_tooltip_text("Run this and everything else this request needs")
        self.no = self._button("No", lambda: self.on_answer("no"))
        self.answers = Gtk.Box(spacing=8)
        for button in (self.run, self.run_all, self.no):
            self.answers.pack_start(button, True, True, 0)
        self.action = self._button("", lambda: self.on_action(), main=True)
        self.entry = Gtk.Entry()
        self.hint = "What can I do?"
        self.entry.connect("activate", self._send)
        self.entry.connect_after("draw", self._draw_hint)
        self.mic = Gtk.Button.new_from_icon_name("audio-input-microphone-symbolic", Gtk.IconSize.BUTTON)
        self.mic.set_tooltip_text("Speak")
        self.mic.get_style_context().add_class("mic")
        self.mic.get_accessible().set_name("Speak")
        self.mic.connect("clicked", lambda _: self.on_listen())
        self.field = Gtk.Box(spacing=8)
        self.field.pack_start(self.entry, True, True, 0)
        self.field.pack_end(self.mic, False, False, 0)
        self.menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for part in (self.scroll, self.command_scroll, self.progress, self.answers, self.action, self.field, self.menu):
            part.set_no_show_all(True)
            for child in (part.get_children() if isinstance(part, Gtk.Container) else []):
                child.show_all()
            self.card.pack_start(part, False, False, 0)
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.holder.pack_end(self.card, False, False, 0)
        self.card.set_margin_start(MARGIN)
        self.card.set_margin_end(MARGIN)
        self.add(self.holder)
        self.card.connect("size-allocate", lambda *_: self._reshape())
        self.card.show()
        self.holder.show()

    def _button(self, label: str, pressed: Callable[[], None], main: bool = False) -> Gtk.Button:
        button = Gtk.Button(label=label)
        button.connect("clicked", lambda _: pressed())
        if main:
            button.get_style_context().add_class("main")
        return button

    # ---- what it holds -------------------------------------------------------------------------

    PARTS = {
        "field": ("field",),
        "listening": ("progress",),
        "working": ("scroll", "progress"),
        "asking": ("scroll", "command_scroll", "answers"),
        "answer": ("scroll", "field"),
        "help": ("scroll", "action"),
        "note": ("scroll",),
        "menu": ("menu",),
    }

    def show_view(self, view: str, text: str = "", status: str = "", command: str = "", action: str = "") -> None:
        self.view = view
        self.say(text)
        self.status.set_text(status)
        self.command.set_text(command)
        _fit(self.command_scroll, self.command, COMMAND_HEIGHT)
        self.action.set_label(action)
        self.stop.set_label("Done" if view == "listening" else "Stop")
        self.stop.show()
        for name in ("scroll", "command_scroll", "progress", "answers", "action", "field", "menu"):
            wanted = name in self.PARTS[view] and not (name == "scroll" and not text) and not (name == "action" and not action)
            getattr(self, name).set_visible(wanted)
        if view == "asking":
            # A key meant for something else must not run a command that just came up.
            self.run.set_sensitive(False)
            self.run_all.set_sensitive(False)
            GLib.timeout_add(600, self._let_run)
        elif view in ("field", "answer"):
            self.entry.grab_focus()
        elif view == "help":
            self.action.grab_focus()
        elif view == "listening":
            self.stop.grab_focus()
        self._refit()

    def show_menu(self, entries: list[tuple[str, Callable[[], None]]]) -> None:
        for old in self.menu.get_children():
            self.menu.remove(old)
        for label, function in entries:
            button = self._button(label, function)
            button.get_child().set_xalign(0)
            button.get_style_context().add_class("entry")
            self.menu.pack_start(button, False, False, 0)
            button.show_all()
        self.show_view("menu")
        self.menu.get_children()[0].grab_focus()

    def _let_run(self) -> bool:
        self.run.set_sensitive(True)
        self.run_all.set_sensitive(True)
        if self.view == "asking":
            self.run.grab_focus()
        return False

    def say(self, text: str) -> None:
        try:
            Pango.parse_markup(markup(text), -1, "\0")
            self.text.set_markup(markup(text))
        except GLib.Error:
            self.text.set_text(text)
        _fit(self.scroll, self.text, TEXT_HEIGHT)
        if self.view in ("working", "answer", "note", "help", "asking"):
            self.scroll.set_visible(bool(text))
        self._refit()
        if self.view == "working":
            GLib.idle_add(self._to_the_end)

    def _to_the_end(self) -> bool:
        bar = self.scroll.get_vadjustment()
        bar.set_value(bar.get_upper())
        return False

    def _draw_hint(self, entry: Gtk.Entry, ctx: cairo.Context) -> bool:
        """GTK's own placeholder goes away as soon as the field has the keyboard, which is always."""
        if not entry.get_text():
            layout = entry.create_pango_layout(self.hint)
            _, size = layout.get_pixel_extents()
            ctx.set_source_rgb(*rgb(self.colours["quiet"]))
            ctx.move_to(13, (entry.get_allocated_height() - size.height) / 2)
            PangoCairo.show_layout(ctx, layout)
        return False

    def _send(self, _entry: Gtk.Entry) -> None:
        text = self.entry.get_text().strip()
        if text:
            self.entry.set_text("")
            self.on_send(text)

    def _hover(self, inside: bool, event: Gdk.EventCrossing) -> bool:
        if event.detail != Gdk.NotifyType.INFERIOR:
            self.read = inside
        return False

    def _key(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.on_escape()
            return True
        return False

    # ---- where it is ---------------------------------------------------------------------------

    def open(self, with_keyboard: bool) -> None:
        self.set_accept_focus(with_keyboard)
        self.set_focus_on_map(with_keyboard)
        self.show()
        if with_keyboard:
            # The server's own time, so that GNOME does not take this for a window pushing in.
            self.present_with_time(GdkX11.x11_get_server_time(self.get_window()))
            self.get_window().focus(GdkX11.x11_get_server_time(self.get_window()))
        self._reshape()

    def stand_by(self, motion: Motion, area: Gdk.Rectangle) -> None:
        """Puts the bubble over her head, or under her feet where there is no room above. The window
        keeps its height and the card moves inside it, so nothing jumps while a text grows."""
        self._beside = (motion, area)
        head, feet = round(motion.head), round(motion.y + 4)
        self.card.set_margin_top(0)
        self.card.set_margin_bottom(0)
        high = self.card.get_preferred_height_for_width(WIDTH - 2 * MARGIN)[1] + TAIL + 2 * MARGIN
        above, under = head - area.y, area.y + area.height - feet
        below = high > above and under > above
        motion.ceiling = not below
        if below != self.below:
            self.below = below
            self.holder.set_child_packing(self.card, False, False, 0, Gtk.PackType.START if below else Gtk.PackType.END)
        x = round(max(area.x, min(area.x + area.width - WIDTH, motion.x - WIDTH / 2)))
        if below:
            y = min(feet, area.y + area.height - HEIGHT)
            self.card.set_margin_top(max(0, min(feet - y, HEIGHT - high)) + TAIL + MARGIN)
            self.card.set_margin_bottom(MARGIN)
        else:
            y = max(area.y, head - HEIGHT)
            self.card.set_margin_bottom(max(0, min(y + HEIGHT - head, HEIGHT - high)) + TAIL + MARGIN)
            self.card.set_margin_top(MARGIN)
        self.tail_x = max(MARGIN + RADIUS + 12, min(WIDTH - MARGIN - RADIUS - 12, motion.x - x))
        self.move(x, y)
        self.queue_draw()

    def _refit(self) -> None:
        """Another height may need another side."""
        if self._beside and self.get_visible():
            self.stand_by(*self._beside)
        self._reshape()

    def _reshape(self) -> None:
        if self.get_window():
            a = self.card.get_allocation()
            self.get_window().input_shape_combine_region(cairo.Region(cairo.RectangleInt(a.x, a.y, a.width, a.height)), 0, 0)
            self.queue_draw()

    def _draw(self, _widget: Gtk.Widget, ctx: cairo.Context) -> bool:
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.set_source_rgba(0, 0, 0, 0)
        ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)
        a = self.card.get_allocation()
        x, y, w, h, r = a.x + 0.5, a.y + 0.5, a.width - 1, a.height - 1, RADIUS
        ctx.new_sub_path()  # the card and its tail as one outline
        ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        if self.below:
            self._tail(ctx, y, -1)
        ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        if not self.below:
            self._tail(ctx, y + h, 1)
        ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        ctx.close_path()
        ctx.set_source_rgb(*rgb(self.colours["card"]))
        ctx.fill_preserve()
        ctx.set_source_rgb(*rgb(self.colours["line"]))
        ctx.set_line_width(1)
        ctx.stroke()
        return False

    def _tail(self, ctx: cairo.Context, edge: float, down: int) -> None:
        at, side = self.tail_x, down  # the outline runs clockwise: to the right above, to the left below
        tip = edge + down * (TAIL - 1)
        ctx.line_to(at + side * 11, edge)
        ctx.curve_to(at + side * 5, edge, at + side * 4, tip, at, tip)
        ctx.curve_to(at - side * 4, tip, at - side * 5, edge, at - side * 11, edge)
