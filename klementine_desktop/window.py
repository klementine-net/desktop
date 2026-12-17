"""Her two windows: her body, which never takes the keyboard, and the bubble, which does.

They are two because of the focus: closing the bubble gives the keyboard back to whatever you were
writing in. On Linux both go through X11 (XWayland on a Wayland desktop), because GNOME lets no
Wayland window place itself or stay in front. GTK 3 and not 4 for the same reason: 4 has neither call.
What another system wants differently is in system.py.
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
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from . import system  # noqa: E402
from .face import rgb  # noqa: E402
from .field import Corner, Draft, Hands, Wave  # noqa: E402
from .motion import Motion  # noqa: E402

MARGIN = 2  # for the hairline around the card
RADIUS = 18
TAIL = 10
BREATHS = 12  # frames a second while nothing but her breath moves
PADDING = 14
OVER = 12  # how far the buttons hang over the bubble's edge, below and above


def _room(text: float = 1.0, screen: float = math.inf) -> None:
    """Gives the bubble its size: as much larger as the person's `text` is, and not higher than the `screen` allows."""
    global WIDTH, HEIGHT, INSIDE, TEXT_HEIGHT, WHY_HEIGHT, COMMAND_HEIGHT, DRAFT_HEIGHT
    wide = max(1.0, min(text, 2.0))
    high = max(1.0, min(wide, (screen - 160) / 460))
    WIDTH = round(344 * wide)
    HEIGHT = round(470 * high)  # the tallest the bubble gets; its card takes what it needs
    INSIDE = WIDTH - 2 * (MARGIN + PADDING)
    TEXT_HEIGHT, WHY_HEIGHT, COMMAND_HEIGHT, DRAFT_HEIGHT = (round(h * high) for h in (280, 130, 170, 190))  # before they scroll


_room()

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
.klementine textview, .klementine textview text {{ background: transparent; color: {ink}; caret-color: {accent}; }}
.klementine textview text selection {{ background: {accent}; color: #24231d; }}
.klementine separator {{ background: {line}; min-height: 1px; }}
.klementine button {{ background: {field}; color: {ink}; border: 1px solid transparent; border-radius: 12px; min-height: 36px;
  min-width: 36px; padding: 0 12px; box-shadow: none; text-shadow: none; outline: none; }}
.klementine button label {{ color: inherit; }}
.klementine button:hover {{ background: {line}; }}
.klementine button:focus {{ border-color: {ink}; }}
.klementine button:disabled {{ opacity: 0.5; }}
.klementine button.main {{ background: {accent}; color: #24231d; font-weight: bold; }}
.klementine button.main:hover {{ background: shade({accent}, 0.94); }}
.klementine button.quiet {{ background: transparent; color: {quiet}; font-size: 90%; padding: 0; min-height: 22px; }}
.klementine button.quiet:hover, .klementine button.quiet:focus {{ background: transparent; border-color: transparent; color: {ink}; }}
.klementine button.quiet:hover label, .klementine button.quiet:focus label {{ text-decoration-line: underline; }}
.klementine button.entry {{ background: transparent; }}
.klementine button.entry:hover, .klementine button.entry:focus {{ background: {field}; border-color: transparent; }}
.klementine button.hand {{ padding: 0; min-width: 34px; min-height: 34px; }}
.klementine button.mic {{ background: transparent; color: {quiet}; }}
.klementine button.mic:hover {{ background: {field}; }}
.klementine button.mic.on {{ background: {ink}; color: {card}; }}
.klementine button.go {{ background: {accent}; color: #24231d; }}
.klementine button.go:hover {{ background: shade({accent}, 0.94); }}
.klementine button.go:disabled {{ background: {field}; color: {quiet}; opacity: 1; }}
.klementine .edge button.hand {{ border-radius: 18px; border-color: {line}; }}
.klementine .edge button.mic, .klementine .edge button.go:disabled {{ background: {card}; }}
.klementine .edge button.mic.on {{ background: {ink}; border-color: {ink}; }}
.klementine .edge button.go {{ border-color: {accent}; }}
.klementine .edge button.go:disabled {{ border-color: {line}; }}
.klementine .edge button.hand:focus {{ border-color: {ink}; }}
.klementine button.sign {{ padding: 0; min-width: 22px; min-height: 22px; border-radius: 12px; background: {card}; color: {quiet};
  border-color: {line}; }}
.klementine button.sign:hover {{ background: {field}; color: {ink}; }}
.klementine button.sign:focus {{ border-color: {ink}; }}
.klementine scrolledwindow, .klementine viewport {{ background: transparent; }}
.klementine scrolledwindow undershoot, .klementine scrolledwindow overshoot,
.klementine scrolledwindow undershoot.top, .klementine scrolledwindow undershoot.bottom {{
  background: none; border: none; box-shadow: none; }}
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


def is_markup(made: str) -> bool:
    """Whether a Gtk.Label can show it. Links are the label's own, Pango knows nothing of them."""
    try:
        Pango.parse_markup(re.sub(r"</?a\b[^>]*>", "", made), -1, "\0")
        return True
    except GLib.Error:
        return False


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
    window.connect("map", lambda _: system.stay_in_front())
    visual = window.get_screen().get_rgba_visual()
    if visual:
        window.set_visual(visual)
    window.get_style_context().add_class("klementine")


class Body(Gtk.Window):
    """The window she is drawn in. It moves with her; only her body catches the mouse."""

    def __init__(self, motion: Motion, name: str):
        super().__init__(title=name, type_hint=system.kind_of_window())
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
        self._pointer, self._pointer_moved, self._asked = (0, 0), 0.0, 0.0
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

    def go(self) -> None:
        """Leaves the screen. Nothing moves until she comes back."""
        self.wake_up()
        self.hide()

    def come(self) -> None:
        self._drawn = time.monotonic()
        self._at = self._shape = None  # a window that was away is placed anew
        self.show()

    def _advance(self) -> None:
        now = time.monotonic()
        gone, self._drawn = now - self._drawn, now
        self._see_the_pointer(now)
        self.motion.step(min(gone, 0.15))
        self._follow()
        self.queue_draw()

    def _see_the_pointer(self, now: float) -> None:
        """Over her own body it tells her itself. Elsewhere the screen is asked, and one that rests gets boring. GNOME on
        Wayland says nothing while it is over a Wayland window: there it seems to rest."""
        if now - self._asked < 1 / 15:
            return
        self._asked = now
        at = tuple(self.get_display().get_default_seat().get_pointer().get_position()[1:])
        if at != self._pointer:
            self._pointer, self._pointer_moved = at, now
        if now - self._pointer_moved < 2:
            self.motion.notice(*at)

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
    working    she thinks or runs a command
    asking     she wants to run a command and waits for you
    answer     what she said, and room to write back; with a button too, if she offers something
    help       she needs something from you, with the one button for it
    note       a word from her that wants no answer; it never takes the keyboard
    menu       what she offers besides; it lies over one of the others, and `leave_menu` goes back to that

    At the upper corner are always the two signs for the menu and for closing it.
    `buttons` says where the two for talking and sending are: "inside" the bubble under your text, on
    its "edge", or "none": then a click on her makes her listen, and Enter sends.
    """

    def __init__(self, name: str, theme: str, buttons: str = "inside"):
        super().__init__(title=name, type_hint=system.kind_of_window())
        _transparent(self)
        dpi, monitor = Gtk.Settings.get_default().props.gtk_xft_dpi, self.get_display().get_monitor(0)
        _room(dpi / 1024 / 96 if dpi > 0 else 1.0, monitor.get_workarea().height if monitor else math.inf)
        self.view = ""
        self._under = "field"  # what the menu lies over
        self._beside: tuple[Motion, Gdk.Rectangle] | None = None
        self.below = False  # whether it hangs under her, when there is no room above
        self.tail_x = WIDTH / 2
        self.on_the_left = False  # the buttons, when they are on the edge
        self.corner_on_the_left = False  # only where she stands before the right one
        self.on_send: Callable[[], None] = lambda: None
        self.on_listen: Callable[[], None] = lambda: None
        self.on_escape: Callable[[], None] = lambda: None
        self.on_stop: Callable[[], None] = lambda: None
        self.on_left: Callable[[], None] = lambda: None  # the keyboard went to another window
        self.on_answer: Callable[[str], None] = lambda answer: None
        self.on_action: Callable[[], None] = lambda: None
        self.on_menu: Callable[[], None] = lambda: None
        self.set_size_request(WIDTH, HEIGHT)
        self._provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), self._provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.set_theme(theme)
        self._build()
        self.arrange(buttons)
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
            dark = system.prefers_dark()
        else:
            dark = theme == "dark"
        self.colours = DARK if dark else LIGHT
        if hasattr(self, "draft"):
            self.draft.quiet = self.wave.quiet = self.colours["quiet"]
        self._provider.load_from_data(CSS.format(**self.colours, padding=PADDING).encode())

    def _build(self) -> None:
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.card.get_style_context().add_class("card")
        self.text = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True, width_request=INSIDE)
        self.text.set_can_focus(False)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroll.add(self.text)
        self.status = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=2,
                                max_width_chars=24, ellipsize=Pango.EllipsizeMode.END)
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
        self.folds = self.folded = False  # whether the command can be folded away, and whether it is
        self.fold = self._button("", self._fold)
        self.fold.get_style_context().add_class("quiet")
        self.fold.set_focus_on_click(False)  # so that Enter still answers her
        self.fold.set_halign(Gtk.Align.START)
        self.run = self._button("Yes", lambda: self.on_answer("yes"), main=True)
        self.run_all = self._button("Yes to all", lambda: self.on_answer("all"))
        self.run_all.set_tooltip_text("This, and everything else your request needs")
        self.no = self._button("No", lambda: self.on_answer("no"))
        self.answers = Gtk.Box(spacing=8)
        for button in (self.run, self.run_all, self.no):
            self.answers.pack_start(button, True, True, 0)
        self.action = self._button("", lambda: self.on_action(), main=True)
        self.rule = Gtk.Separator()
        self.draft = Draft(INSIDE, DRAFT_HEIGHT)
        self.draft.on_enter, self.draft.on_change = lambda: self.on_send(), self._drafted
        self.draft.view.connect("button-press-event", lambda *_: self._clicked_to_write())
        self.wave = Wave()
        self.draft.quiet = self.wave.quiet = self.colours["quiet"]
        self.hands = Hands()
        self.hands.mic.connect("clicked", lambda _: self.on_listen())
        self.hands.go.connect("clicked", lambda _: self.on_send())
        self.row = Gtk.Box(spacing=8)
        self.row.pack_start(self.wave, True, True, 0)
        self.hearing = ""
        self.hands.go.set_sensitive(False)
        self.menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for part in (self.scroll, self.fold, self.command_scroll, self.progress, self.answers, self.action, self.rule, self.draft, self.row, self.menu):
            part.set_no_show_all(True)
            for child in (part.get_children() if isinstance(part, Gtk.Container) else []):
                child.show_all()
            self.card.pack_start(part, False, False, 0)
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.holder.pack_end(self.card, False, False, 0)
        self.card.set_margin_start(MARGIN)
        self.card.set_margin_end(MARGIN)
        self.over = Gtk.Overlay()  # for what hangs over the edge of the card
        self.over.add(self.holder)
        self.corner = Corner()
        self.corner.more.connect("clicked", lambda _: self.leave_menu() or self.on_menu())
        self.corner.close.connect("clicked", lambda _: self.on_escape())
        self.over.add_overlay(self.corner)
        self.add(self.over)
        self.over.show()
        self.card.connect("size-allocate", lambda *_: self._reshape())
        self.over.connect("get-child-position", self._on_the_edge)
        self.card.show()
        self.holder.show()

    def _button(self, label: str, pressed: Callable[[], None], main: bool = False) -> Gtk.Button:
        button = Gtk.Button(label=label)
        button.connect("clicked", lambda _: pressed())
        if main:
            button.get_style_context().add_class("main")
        return button

    def arrange(self, buttons: str) -> None:
        """Puts the buttons where the settings want them."""
        self.buttons = buttons if buttons in ("edge", "none") else "inside"
        if self.hands.get_parent():
            self.hands.get_parent().remove(self.hands)
        style = self.hands.get_style_context()
        (style.add_class if self.buttons == "edge" else style.remove_class)("edge")
        if self.buttons == "inside":
            self.row.pack_end(self.hands, False, False, 0)
        elif self.buttons == "edge":
            self.over.add_overlay(self.hands)
        self.over.set_focus_chain([self.holder, *[self.hands] * (self.buttons == "edge"), self.corner])  # Tab finds the corner last
        self.wave.set_size_request(-1, 34 if self.buttons == "inside" else 16)
        if self.view:
            self._choose_the_edge()
            self._show_parts()

    def _on_the_edge(self, _over: Gtk.Overlay, buttons: Gtk.Widget, place: Gdk.Rectangle) -> bool:
        place.x, place.y, place.width, place.height = self._edge(buttons)
        return True

    def _edge(self, buttons: Gtk.Widget) -> tuple[int, int, int, int]:
        """Where these belong: what is on the corner hangs over the card's upper edge, the others over the lower one."""
        a, size, corner = self.card.get_allocation(), buttons.get_preferred_size()[1], buttons is self.corner
        left = self.corner_on_the_left if corner else self.on_the_left
        return (a.x + PADDING if left else a.x + a.width - PADDING - size.width,
                a.y - OVER if corner else a.y + a.height - size.height + OVER, size.width, size.height)

    def _choose_the_edge(self) -> None:
        """The buttons hang where the tail is not, and the wave ends before them."""
        taken = self.hands.get_preferred_width()[1] + 12 if self.buttons == "edge" else 0
        before = self.on_the_left, self.corner_on_the_left
        self.on_the_left = not self.below and self.tail_x > WIDTH - MARGIN - PADDING - taken
        self.corner_on_the_left = self.below and self.tail_x > WIDTH / 2 + 12
        if before != (self.on_the_left, self.corner_on_the_left):
            self._reshape()
        self.row.set_margin_start(taken if self.on_the_left else 0)
        self.row.set_margin_end(0 if self.on_the_left else taken)
        self.over.queue_resize()

    # ---- what it holds -------------------------------------------------------------------------

    PARTS = {
        "field": ("draft", "row"),
        "working": ("scroll", "progress"),
        "asking": ("scroll", "fold", "command_scroll", "answers"),
        "answer": ("scroll", "action", "rule", "draft", "row"),
        "help": ("scroll", "action"),
        "note": ("scroll",),
        "menu": ("menu",),
    }

    def show_view(self, view: str, text: str = "", status: str = "", command: str = "", action: str = "", folded: bool = False) -> None:
        """`folded` keeps the command behind a click; `text` says what it does."""
        if self.view == "menu" and view == "working":  # what she does goes on under the menu
            self._under = view
        else:
            self.view = view
        self.folds = self.folded = folded
        self.say(text)
        self.status.set_text(status)
        self.command.set_text(command)
        _fit(self.command_scroll, self.command, COMMAND_HEIGHT)
        self.action.set_label(action)
        self.stop.show()
        self._show_parts()
        if view == "asking":
            # A key meant for something else must not run a command that just came up.
            self.run.set_sensitive(False)
            self.run_all.set_sensitive(False)
            GLib.timeout_add(600, self._let_run)
        elif view in ("field", "answer"):
            self.draft.view.grab_focus()
        elif view == "help":
            self.action.grab_focus()
        self.scroll.set_can_focus(view != "working")  # so that the first Tab there finds Stop
        if self.get_focus() and not self.get_focus().is_visible():
            self.set_focus(None)
        self._refit()

    @property
    def offers(self) -> bool:
        """Whether what she said ends in something she offers to do."""
        return self.view == "answer" and bool(self.action.get_label())

    def _show_parts(self) -> None:
        there = {"scroll": self.text.get_text(), "action": self.action.get_label(),
                 "fold": self.folds, "command_scroll": not self.folded,
                 "row": self.buttons != "none" or self.hearing}
        self.fold.set_label("Show the command" if self.folded else "Hide the command")
        for name in ("scroll", "fold", "command_scroll", "progress", "answers", "action", "rule", "draft", "row", "menu"):
            getattr(self, name).set_visible(name in self.PARTS[self.view] and bool(there.get(name, True)))
        self.hands.set_visible("draft" in self.PARTS[self.view])
        self.corner.leads_back(self.view == "menu")
        self.wave.set_opacity(1 if self.hearing else 0)

    def _fold(self) -> None:
        self.folded = not self.folded
        self._show_parts()
        self._refit()

    def hear(self, state: str) -> None:
        """"listening" while the microphone is on, "writing" until the last words are there, else ""."""
        if state == "listening" and self.hearing != state:
            self.wave.begin()
        self.hearing = state
        self.hands.listening(state == "listening")
        self.hands.mic.set_sensitive(state != "writing")
        self.wave.words = "Writing it down" if state == "writing" else ""
        self.wave.queue_draw()
        self._drafted()
        self._show_parts()
        self._refit()

    def _drafted(self) -> None:
        """What you wrote has changed."""
        self.hands.go.set_sensitive(bool(self.draft.text.strip()) or bool(self.hearing))
        if self.view == "answer":
            self._fit_text()
        self._refit()

    def _fit_text(self) -> None:
        """Her answer gives way to a long one of yours."""
        yours = max(0, self.draft.high - 22) if self.view == "answer" else 0
        _fit(self.scroll, self.text, WHY_HEIGHT if self.view == "asking" else TEXT_HEIGHT - yours)

    def show_menu(self, entries: list[tuple[str, Callable[[], None]]], last_words: str = "") -> None:
        """Lays the menu over what is there. `last_words` stand under its last entry. However long the words are, the bubble
        stays as wide as it is: `max_width_chars` keeps GTK from making room for them."""
        for old in self.menu.get_children():
            self.menu.remove(old)
        for label, function in entries:
            button = self._button(label, function)
            button.get_child().set_properties(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
            button.get_style_context().add_class("entry")
            self.menu.pack_start(button, False, False, 0)
            button.show_all()
        if last_words:
            words = Gtk.Label(label=last_words, xalign=0, wrap=True, max_width_chars=1, margin_start=13, margin_bottom=4)
            words.get_style_context().add_class("quiet")
            self.menu.pack_start(words, False, False, 0)
            words.show()
        if self.view != "menu":
            self._under = self.view
        self.view = "menu"
        self._show_parts()
        self._refit()
        self.menu.get_children()[0].grab_focus()

    def leave_menu(self) -> bool:
        """Takes the menu off what it lies over. Returns whether there was one."""
        if self.view != "menu":
            return False
        self.view = self._under
        self._show_parts()
        if self.view in ("field", "answer"):
            self.draft.view.grab_focus()
        elif self.view == "asking":
            self.run.grab_focus()
        else:
            self.set_focus(None)
        self._refit()
        return True

    def _let_run(self) -> bool:
        self.run.set_sensitive(True)
        self.run_all.set_sensitive(True)
        if self.view == "asking":
            self.run.grab_focus()
        return False

    def say(self, text: str) -> None:
        made = markup(text)
        if is_markup(made):
            self.text.set_markup(made)
        else:
            self.text.set_text(text)
        self._fit_text()
        if self.view in ("working", "answer", "note", "help", "asking"):
            self.scroll.set_visible(bool(text))
        self._refit()
        if self.view == "working":
            GLib.idle_add(self._to_the_end)

    def _to_the_end(self) -> bool:
        bar = self.scroll.get_vadjustment()
        bar.set_value(bar.get_upper())
        return False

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
        if self.view in ("field", "answer"):  # a hidden window does not keep what had the focus
            self.draft.view.grab_focus()
        if with_keyboard:
            system.take_keyboard(self)
        self._reshape()

    def sign_at(self, sign: Gtk.Widget) -> tuple[int, int]:
        """The middle of one of the signs at its corner, on the screen."""
        _, left, top = self.get_window().get_origin()
        x, y = sign.translate_coordinates(self, sign.get_allocated_width() // 2, sign.get_allocated_height() // 2)
        return left + x, top + y

    def _clicked_to_write(self) -> bool:
        """She came up by herself and left the keyboard where it was. A click into the field asks for it."""
        if not system.has_keyboard(self):
            self.open(with_keyboard=True)
        return False

    def stand_by(self, motion: Motion, area: Gdk.Rectangle) -> None:
        """Puts the bubble over her head, or under her feet where there is no room above. The window
        keeps its height and the card moves inside it, so nothing jumps while a text grows."""
        self._beside = (motion, area)
        head, feet = round(motion.head), round(motion.y + 4)
        self.card.set_margin_top(0)
        self.card.set_margin_bottom(0)
        high = self.card.get_preferred_height_for_width(WIDTH - 2 * MARGIN)[1] + TAIL + MARGIN + OVER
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
            self.card.set_margin_top(OVER)
        self.tail_x = max(MARGIN + RADIUS + 12, min(WIDTH - MARGIN - RADIUS - 12, motion.x - x))
        self._choose_the_edge()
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
            region = cairo.Region(cairo.RectangleInt(a.x, a.y, a.width, a.height))
            for over in [self.corner] + [self.hands] * (self.buttons == "edge" and self.hands.get_visible()):
                region.union(cairo.RectangleInt(*self._edge(over)))  # GTK moves it only after this
            self.get_window().input_shape_combine_region(region, 0, 0)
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
