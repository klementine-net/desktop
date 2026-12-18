"""Klementine on the desktop: puts her body, her bubble, the harness, the voice and the plugins
together. Everything here runs on GTK's main loop; only a turn, a recording and a plugin's
background work have threads of their own, and they come back through `on_main`."""

from __future__ import annotations

import datetime
import json
import os
import queue
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import changes, commands, install, system, update, voice  # noqa: E402
from .config import Config, config_dir, config_path, data_dir, write_first_config  # noqa: E402
from .face import FACES  # noqa: E402
from .moves import MOVES  # noqa: E402
from .harness import Harness, Person, explain  # noqa: E402
from .models import Cancelled  # noqa: E402
from .motion import Motion  # noqa: E402
from .plugins import Plugins, Work  # noqa: E402
from .problem import Problem  # noqa: E402
from .remote import Ears  # noqa: E402
from .tray import tray  # noqa: E402
from .window import Body, Bubble  # noqa: E402

RELOAD = 75  # the exit code that asks the launcher to start her again
NEWS = 6  # so many lines of what is new she says herself
REPAIR = ("These plugins of mine don't load: {names}. `klementine plugins` shows why. Repair them. If they broke with an update of "
          "yours, CHANGELOG.md in your source says what is different for plugins.")
SORT_OUT = ("`klementine update` stopped and left everything as it was: {why}\nGet your newest version in and keep what the changes of this "
            "copy were for, then `klementine reload`.")
NOTE_STAYS = 12  # seconds, or longer when there is more to read
READS = 15  # characters a second
YAWNS = 2.2  # seconds from the yawn to sleep

# The first thing she asks, what she makes of your answer, and what she does if you let her look herself.
WHERE = "Where do you keep your things? Tell me, or let me look around: only at the names of folders and files, not into them."
TOLD = "You had asked where I keep my things. If this is the answer, keep it in your notes.\n\n{text}"
LOOK = """Get to know this computer, so that you know where my things are. Look at names only: the folders in my home \
and a level or two below, and the programs I have. Don't open any file, and leave out hidden folders. Use few commands. \
Write what will help you later into your notes, in fifteen lines at most. Then tell me in a sentence where my things are, \
and two things you could do for me here, in words I would use."""


def on_main(function: Callable[..., Any], *args: Any) -> None:
    """Runs it on the main loop, from any thread."""
    GLib.idle_add(lambda: function(*args) and False)


def wait_for_main(function: Callable[[], Any]) -> Any:
    """Runs it on the main loop and returns its result; what it raises is raised here."""
    done: queue.Queue = queue.Queue()

    def run() -> bool:
        try:
            done.put((function(), None))
        except Exception as exc:  # handed over to the thread that asked
            done.put((None, exc))
        return False
    GLib.idle_add(run)
    result, trouble = done.get(timeout=30)
    if trouble:
        raise trouble
    return result


class Desk(Person):
    """The person at this desktop, as the harness sees them, from the thread of a turn."""

    def __init__(self, app: "App"):
        self.app = app
        self.answers: queue.Queue[str] = queue.Queue()
        self.commands = 0

    def approve(self, command: str, why: str) -> str:
        on_main(self.app.ask_first, command, why)
        return self.answers.get()

    def thinking(self) -> None:
        on_main(self.app.show_thinking)

    def running(self, command: str, why: str) -> None:
        self.commands += 1
        on_main(self.app.show_running, why or command.strip().split("\n")[0])

    def ran(self, command: str, code: int | None) -> None:
        on_main(self.app.plugins.emit, "ran", command, code)

    def words(self, text: str) -> None:
        on_main(self.app.show_words, text)


class App:
    """`doing` is what she is busy with, exactly one of: "nothing", "listening" (the microphone is
    on), "hearing" (it is off, and the last words become text), "turn" (she works on a request),
    "fetching" (a plugin's command looks something up for you)."""

    def __init__(self) -> None:
        system.settle_in()
        self.data = data_dir()
        self.data.mkdir(parents=True, exist_ok=True)
        write_first_config()
        trouble = None
        try:
            self.config = Config.load()
        except Problem as problem:
            self.config, trouble = Config(), problem
        look = self.config["look"]
        self.motion = Motion(look["size"], {"body": look["body"], "ink": look["ink"]})
        self.body = Body(self.motion, self.config["name"])
        self.bubble = Bubble(self.config["name"], look["theme"], self.config["window"]["buttons"])
        self.harness = Harness(self.config)
        self.plugins = Plugins(self)
        self.doing = "nothing"
        self.person: Desk | None = None
        self.recorder: voice.Recorder | None = None
        self._work: Work | None = None  # what a command is fetching
        self.code = 0
        self._words, self._fresh, self._showing = "", True, 0
        self._meeting = False  # whether this request is about where your things are
        self._waiting: list[str] = []  # requests that came while she was busy
        self._send_next = False  # you pressed Enter while she was still listening
        self._notes: list[tuple[str, str, str, float]] = []  # about what, the text, the face, how long
        self._noted = ""  # what the note in the bubble is about
        self._action: Callable[[], None] = lambda: None
        self._hide_at = 0.0
        self._touched = time.monotonic()  # when you last had to do with her
        self._slept_at = 0.0
        self.hidden = False  # she is in the tray, and everything else goes on
        self._hidden_for_good = False
        self._only_to_say = False  # she came out by herself, and goes back when you have read it
        self._yawned = False  # she does it once, and then she sleeps
        self._wander_at = 0.0
        self._reload_wanted = False
        self._updating, self._broke = False, {}
        self._watched: list[Gio.FileMonitor] = []
        self._settling: dict[str, int] = {}

        body, bubble = self.body, self.bubble
        body.on_click, body.on_menu, body.on_pet, body.on_near = self.clicked, self.open_menu, self.petted, self.wake
        body.on_moved = self._bubble_follows
        bubble.on_send, bubble.on_listen, bubble.on_escape = self.written, self.listen_or_stop, self.escape
        bubble.on_stop, bubble.on_left, bubble.on_answer = self.stop, self._left, self.answer
        bubble.on_action, bubble.on_menu = lambda: self._action(), self.open_menu
        self._be_calm_or_not()
        Gtk.Settings.get_default().connect("notify::gtk-enable-animations", lambda *_: self._be_calm_or_not())
        body.get_screen().connect("monitors-changed", lambda *_: self._stay_on_screen())
        body.get_screen().connect("size-changed", lambda *_: self._stay_on_screen())

        self.state = self._read_state()
        self._take_place()
        self._plan_wandering()
        self.tray = tray(self.config["name"], self.motion.colours, self._tray_menu)
        if self.state.get("hidden"):
            self.hidden = True
        else:
            self.motion.appear()
            body.show()
        install.hold_keys(lambda act: on_main(self.call, act == "talk"))
        self._no_keys = ""  # why a shortcut is missing
        try:
            install.hold_again(self.config)
        except Problem as problem:
            self._no_keys = problem.detail
        self.ears = Ears(self._remote)
        self.plugins.sync()
        self._watch(config_dir(), "config.toml", self._settings_saved)
        self._watch(self.config.plugins_dir(), "", self._plugins_saved)
        GLib.timeout_add(500, self._every_half_second)
        for number in system.last_words():
            if hasattr(GLib, "unix_signal_add"):
                GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, lambda: self.quit() or False)
            else:  # looked at between two turns of the main loop, and she has one every half second
                signal.signal(number, lambda *_: self.quit())
        GLib.timeout_add(700, lambda: self._greet(trouble) and False)

    def run(self) -> int:
        Gtk.main()
        return self.code

    def quit(self, code: int = 0) -> None:
        self.code = code
        install.let_go_of_shortcuts()
        self._write_state(x=self.motion.x, y=self.motion.y)
        self.tray.close()
        self.ears.close()
        if self.recorder:
            self.recorder.cancel()
        if self.person:
            self.stop()
        Gtk.main_quit()

    # ---- what she keeps between two starts -----------------------------------------------------

    def _read_state(self) -> dict:
        try:
            state = json.loads((self.data / "state.json").read_text())
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_state(self, **changes: Any) -> None:
        self.state.update(changes)
        (self.data / "state.json").write_text(json.dumps(self.state))

    # ---- where she is --------------------------------------------------------------------------

    def _area(self) -> Gdk.Rectangle:
        """The usable part of the screen she stands on."""
        display = self.body.get_display()
        return display.get_monitor_at_point(round(self.motion.x), round(self.motion.y - 10)).get_workarea()

    def _take_place(self) -> None:
        display = self.body.get_display()
        area = (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()
        room = self.motion.size * 1.2
        start = {"left": area.x + room, "center": area.x + area.width / 2}.get(
            self.config["window"]["start"], area.x + area.width - room)
        self.motion.place(self.state.get("x", start), self.state.get("y", area.y + area.height - 8))
        self._stay_on_screen()

    def _within(self, x: float, y: float) -> tuple[float, float]:
        area, half = self._area(), self.motion.size * 0.8
        return (max(area.x + half, min(area.x + area.width - half, x)),
                max(area.y + self.motion.size * 1.3, min(area.y + area.height - 2, y)))

    def _stay_on_screen(self) -> None:
        self.motion.place(*self._within(self.motion.x, self.motion.y))

    def _bubble_follows(self) -> None:
        if self.bubble.get_visible():
            self.bubble.stand_by(self.motion, self._area())

    def hop(self, x: float | None = None, rolling: bool = False) -> None:
        """To a spot near by, or to this one; far enough, she can also roll there."""
        if x is None:
            far = self.config["behaviour"]["wander_far"]
            x = self.motion.x + self.motion.random.choice((-1, 1)) * self.motion.random.uniform(far * 0.3, far)
        goal, y = self._within(x, self.motion.y)
        if abs(goal - self.motion.x) < self.motion.size * 0.5:  # at the edge: the other way
            goal, y = self._within(2 * self.motion.x - x, self.motion.y)
        self.motion.look(1 if goal > self.motion.x else -1, 0, 0.8)
        if rolling:
            self.motion.roll(goal)
        else:
            self.motion.hop(goal, y)

    def _plan_wandering(self) -> None:
        least, most = self.config["behaviour"]["wander_every"]
        self._wander_at = time.monotonic() + self.motion.random.uniform(least, most)

    # ---- time ----------------------------------------------------------------------------------

    def _every_half_second(self) -> bool:
        now, behaviour = time.monotonic(), self.config["behaviour"]
        if self._hide_at and now > self._hide_at:
            if self.bubble.read or self.bubble.draft.text:
                self._hide_at = now + 5
            else:
                self.close_bubble()
        if self.doing != "nothing" or self.bubble.get_visible():
            self._touched, self._yawned = now, False
            return True
        self._say_next_note()
        if self.hidden:
            return True
        if self.motion.mood == "asleep" and 0 < behaviour["disappear_after"] * 60 < now - self._slept_at:
            self.hide(for_good=False)
        elif self.motion.mood == "resting":
            tired = now - self._touched - behaviour["sleep_after"] * 60 if behaviour["sleep_after"] else -1
            if tired > YAWNS:
                self.motion.set_mood("asleep")
                self._slept_at = now
                self.plugins.emit("slept")
            elif tired > 0:
                if not self._yawned:
                    self.motion.move("yawn")
                    self._yawned = True
            elif now > self._wander_at:
                self._plan_wandering()
                if behaviour["wander"] and not self.motion.calm and not self.motion.hopping:
                    self.hop(rolling=self.motion.random.random() < 0.35)
        return True

    def timer(self, seconds: float, function: Callable[[], None], again: bool) -> Callable[[], None]:
        """Calls it later, once or again and again; returns what stops it."""
        source = [0]

        def fire() -> bool:
            function()
            if not again:
                source[0] = 0
            return again
        source[0] = GLib.timeout_add(max(16, round(seconds * 1000)), fire)

        def undo() -> None:
            if source[0]:
                GLib.source_remove(source[0])
                source[0] = 0
        return undo

    def daily(self, at: str, function: Callable[[], None]) -> Callable[[], None]:
        """Calls it every day at "HH:MM", also after the computer slept through a timer. While you two
        are busy it waits, but not longer than ten minutes."""
        hour, minute = (int(part) for part in at.split(":"))

        def following(now: datetime.datetime) -> datetime.datetime:
            today = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            return today if today > now else today + datetime.timedelta(days=1)
        goal, polite = following(datetime.datetime.now()), False

        def look() -> None:
            nonlocal goal, polite
            now = datetime.datetime.now()
            if now < goal:
                return
            in_time = now - goal < datetime.timedelta(minutes=10)
            if in_time and (self.doing != "nothing" or self.bubble.get_visible()):
                polite = True
                return
            goal, waited, polite = following(now), polite, False
            if in_time or waited:
                function()
        return self.timer(5, look, again=True)

    def background(self, work: Work) -> None:
        threading.Thread(target=lambda: on_main(work.land, *work.run()), daemon=True).start()

    # ---- you and her ---------------------------------------------------------------------------

    def wake(self) -> None:
        self._touched, self._yawned = time.monotonic(), False
        if self.motion.mood == "asleep":
            self.motion.set_mood("resting")
            self.motion.show("sleepy", 0.9)
            self.motion.move("stretch")
            self.plugins.emit("woke")

    def petted(self) -> None:
        self.wake()
        if self.doing == "nothing":
            self.motion.show("love", 2.2)
            self.motion.burst("heart", 6)
            self.motion.move("heartbeat")
            self.plugins.emit("petted")

    def clicked(self) -> None:
        if self.bubble.get_visible() and self.bubble.buttons == "none" and self.bubble.view in ("field", "answer"):
            self._open(with_keyboard=True)
            self.listen_or_stop()
        elif self.bubble.get_visible():
            self.escape()
        else:
            self.call()

    def call(self, talk: bool = False) -> None:
        """The two shortcuts. One opens her bubble to write, and closes it again. The other (`talk`) opens
        it to speak, and stops the microphone again. Where there is only the first, it lets her listen too."""
        bubble = self.bubble
        writing = (self.doing == "nothing" and bubble.get_visible() and bubble.is_active()
                   and bubble.view in ("field", "answer"))
        bubble.leave_menu()
        if writing and not talk and "talk" in install.shortcuts():
            self.close_bubble()
            return
        self.wake()
        self.plugins.emit("called")
        if self.doing == "listening":
            self.stop()
        elif self.doing != "nothing":
            self._open(with_keyboard=True)
        elif talk or writing:
            self.listen()
        else:
            if not (bubble.get_visible() and bubble.view == "answer"):
                bubble.show_view("field")
            bubble.draft.hint = self._hint()
            self._hide_at = 0
            self._open(with_keyboard=True)
            self.motion.bounce()

    def _hint(self) -> str:
        try:
            voice.ready(self.config)
        except Problem:
            return "What can I do?"
        if self.bubble.buttons == "none":
            return "Type, or click me to talk"
        there = install.shortcuts()
        keys = there.get("talk") or there.get("call")
        return f"Type, or {install.readable(keys)} to talk" if keys else "What can I do?"

    def _open(self, with_keyboard: bool) -> None:
        """With the keyboard: you want something from her. Without it, she has something to say."""
        if self.hidden:
            self.show()
            self._only_to_say = not with_keyboard
        elif with_keyboard:
            self._only_to_say = False
        self.body.wake_up()
        self.bubble.stand_by(self.motion, self._area())
        self.bubble.open(with_keyboard)

    def close_bubble(self) -> None:
        self._hide_at = 0
        self.bubble.read = False
        self.bubble.leave_menu()
        self.motion.ceiling = False
        if self.bubble.is_active():
            system.give_keyboard_back()
        self.bubble.hide()
        if self._only_to_say:
            self.hide(self._hidden_for_good)

    def hide(self, for_good: bool = True) -> None:
        """Into the tray. She goes on with what she does there, and comes out when she has something to say.
        `for_good`: you wanted it, so she is there after the next start too."""
        self._only_to_say = False
        if self.bubble.get_visible():
            self.escape()
        if not self.hidden:
            self.hidden = True
            self.body.go()
            self._write_state(hidden=for_good)
            self.tray.changed()

    def show(self) -> None:
        if self.hidden:
            self.hidden, self._hidden_for_good = False, bool(self.state.get("hidden"))
            self.wake()
            self.motion.appear()
            self.body.come()
            self._write_state(hidden=False)
            self.tray.changed()

    def _tray_menu(self) -> list[tuple[str, Callable[[], None]]]:
        return [("Show", self.show) if self.hidden else ("Hide", self.hide), ("Settings", self.open_settings), ("Quit", self.quit)]

    def escape(self) -> None:
        """Escape closes the bubble; what you wrote is still there next time. A microphone never stays on
        behind a closed one."""
        if self.recorder:
            self.recorder.cancel()
        self.close_bubble()

    def stop(self) -> None:
        """The button next to what she does: ends a recording, or the request she works on."""
        if self.recorder:
            self.recorder.stop()
        elif self.person:
            self.harness.cancel.throw()
            self.person.answers.put("no")
        elif self._work:
            self._work.dropped = True
            self._fetched()
            self._answered("Stopped.", quietly=True)
            self._go_on()

    def _left(self) -> None:
        """You went on in another window: an empty field and the menu go away by themselves."""
        self.bubble.leave_menu()
        if self.bubble.view == "field" and not self.bubble.draft.text and self.doing == "nothing":
            self.close_bubble()

    def open_menu(self) -> None:
        """A right-click on her, or the sign on her bubble. While she works it has what is possible then."""
        self.wake()
        free = self.doing == "nothing"
        entries: list[tuple[str, Callable[[], None]]] = []
        if free:
            if not self.bubble.get_visible():
                self.bubble.show_view("field")  # an old answer is not what you come back to
            entries.append(("New conversation", self.new_conversation))
            entries += [item for her in self.plugins.running for item in her.menu_items]
        entries.append(("Settings", self.open_settings))
        if free:
            entries.append(("Update", self.update))
        if free and not install.is_installed():
            entries.append(("Move in", self.move_in))
        entries += [("Hide", self.hide), ("Quit", self.quit)]

        def chosen(function: Callable[[], None]) -> Callable[[], None]:
            return lambda: (self.close_bubble(), function()) and None
        self._hide_at = 0
        self.bubble.show_menu([(label, chosen(function)) for label, function in entries], self._way_back())
        self._open(with_keyboard=True)

    def _way_back(self) -> str:
        """What brings her back, from the tray and after Quit."""
        keys = install.readable(install.shortcuts().get("call", ""))
        if keys and install.keys_outlive_her():
            return f"{keys} brings me back."
        start = f"{self.config['name']} among your apps" if install.is_installed() else f"{system.start_file()} in my folder"
        return f"After Hide, {keys or (self.tray.there and 'my face in the tray') or start} brings me back. After Quit, {start}."

    # ---- a request -----------------------------------------------------------------------------

    def written(self) -> None:
        """You pressed Enter, or the button that does the same."""
        if self.doing in ("listening", "hearing"):  # it goes off when the last words are there
            self._send_next = True
            self.stop()
            return
        text = self.bubble.draft.text.strip()
        if text and self.doing == "nothing":
            self.bubble.draft.text = ""
            if self.bubble.offers and not text.startswith("/"):  # the one question she asks by herself
                self._meeting = True
                self.send(TOLD.format(text=text), back=text)
            else:
                self.send(text)
            if self.doing == "turn":
                self._words = f"“{text}”"  # what you asked stays in sight until she answers
                self.bubble.say(self._words)

    def send(self, text: str, back: str | None = None) -> None:
        """What you wrote, or what a plugin or `klementine ask` asked for. If it goes wrong, the text is
        in your field again, or `back` if that is something else."""
        if self.doing != "nothing":
            self._waiting.append(text)
            return
        self.wake()
        if text.startswith("/"):
            name, _, rest = text[1:].partition(" ")
            if name == "new":
                return self.new_conversation()
            command = self.plugins.command(name) or commands.hers(self.plugins, name)
            if command:
                try:
                    answer = command(rest.strip())
                except Problem as problem:
                    return self._trouble(problem, text)
                if isinstance(answer, Work):
                    self._wait_for(answer, text)
                elif answer:
                    self._answered(str(answer))
                elif self.doing == "nothing":  # it may have asked her something
                    self.close_bubble()
                return
        self.plugins.emit("asked", text)
        self.harness.knows = [line for her in self.plugins.running for line in her.tells()]
        self.doing, self.person, self._hide_at = "turn", Desk(self), 0
        self.bubble.show_view("working", status="Thinking")
        self.motion.set_mood("thinking")
        threading.Thread(target=self._turn, args=(text, self.person, text if back is None else back), daemon=True).start()

    def _wait_for(self, work: Work, text: str) -> None:
        """A command fetches something, and you see that she is at it."""
        self.doing, self._work, self._hide_at = "fetching", work, 0
        self.bubble.show_view("working", status="Looking it up")
        self.motion.set_mood("running")

        def done(outcome: Any) -> None:
            if isinstance(outcome, Problem):
                self._trouble(outcome, text)
            elif outcome:
                self._answered(str(outcome))
            elif self.doing == "nothing":
                self.close_bubble()
            self._go_on()
        work.landed, work.done = self._fetched, done

    def _fetched(self) -> None:
        self.doing, self._work = "nothing", None
        self.motion.set_mood("resting")

    def _go_on(self) -> None:
        """With what came in while she was busy."""
        if self._waiting and self.doing == "nothing":
            self.send(self._waiting.pop(0))

    def _turn(self, text: str, person: Desk, back: str) -> None:
        try:
            answer = self.harness.turn(text, person)
        except Cancelled:
            on_main(self._done, None, back)
        except Problem as problem:
            on_main(self._done, problem, back)
        except Exception as exc:
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
            on_main(self._done, Problem("model_rejected", f"Something went wrong in me: {exc}"), back)
        else:
            on_main(self._done, answer, back)

    def ask_first(self, command: str, why: str) -> None:
        """Without words for it there is only the command to decide by."""
        self.motion.set_mood("asking")
        self._fresh = True
        self.bubble.show_view("asking", text=why.strip() or "I didn't put this one into words:", command=command,
                              folded=bool(why.strip()) and self.config["terminal"]["show"] != "command")
        self._open(with_keyboard=False)

    def answer(self, answer: str) -> None:
        if self.person and self.bubble.view == "asking":
            self.bubble.show_view("working", status="Thinking")
            self.person.answers.put(answer)

    def show_thinking(self) -> None:
        self.motion.set_mood("thinking")
        self._fresh = True  # her next words are a new answer
        self.bubble.show_view("working", text=self._words, status="Thinking")

    def show_running(self, what: str) -> None:
        self.motion.set_mood("running")
        self.bubble.show_view("working", text=self._words, status=what)

    def show_words(self, text: str) -> None:
        if self._fresh:
            self._words, self._fresh = "", False
            self.motion.set_mood("talking")
        self._words += text
        self.motion.talk()
        if not self._showing:  # a few times a second is enough for a label
            self._showing = GLib.timeout_add(60, self._show_words_now)

    def _show_words_now(self) -> bool:
        self._showing = 0
        if self.doing == "turn" and self.bubble.view in ("working", "menu"):
            self.bubble.say(self._words)
        return False

    def _done(self, outcome: str | Problem | None, text: str) -> None:
        worked = self.person is not None and self.person.commands > 0
        self.doing, self.person, self._words, self._fresh = "nothing", None, "", True
        self.motion.set_mood("resting")
        meeting, self._meeting = self._meeting, False
        if isinstance(outcome, Problem):
            if meeting:  # often the first use of a key: she asks again once it works
                self._write_state(met=False)
            self._trouble(outcome, text)
        elif outcome is None:
            self._answered("Stopped.", quietly=True)
        else:
            if worked:
                self.motion.show("proud", 1.8)
                self.motion.move("cheer")
            self._answered(outcome or "Done.")
            self.plugins.emit("answered", outcome)
        if self._reload_wanted:
            self._reload_wanted = False
            GLib.timeout_add(1500, lambda: self.reload() and False)
        else:
            self._go_on()

    def _answered(self, text: str, quietly: bool = False, offer: str = "") -> None:
        if quietly and not self.bubble.get_visible():
            return
        self.bubble.show_view("answer", text=text, action=offer)
        self.bubble.draft.hint = "Write back"
        if not self.bubble.get_visible():
            self._open(with_keyboard=False)
        stays = self.config["window"]["answer_stays"]
        self._hide_at = time.monotonic() + stays if stays else 0

    def _trouble(self, problem: Problem, text: str = "") -> None:
        """Says what went wrong, and offers the one thing that helps."""
        self.motion.show("sad", 2.5)
        self.motion.move("droop")
        if problem.code in ("no_key", "model_key", "voice_key", "voice_off", "bad_config"):
            self._help(explain(problem), "Open settings", self.open_settings)
        else:
            self._answered(explain(problem))
        if text and not self.bubble.draft.text:
            self.bubble.draft.text = text  # so that nothing you wrote is lost

    def _help(self, text: str, label: str, action: Callable[[], None]) -> None:
        self._action, self._hide_at = action, 0
        self.bubble.show_view("help", text=text, action=label)
        if not self.bubble.get_visible():
            self._open(with_keyboard=False)

    def new_conversation(self) -> None:
        if self.doing != "nothing":
            self.note("I'm still busy with the last one.")
            return
        self.harness.new()
        self.motion.show("wink", 1.4)
        self._answered("A fresh start.")

    # ---- the voice -----------------------------------------------------------------------------

    def listen_or_stop(self) -> None:
        self.stop() if self.doing == "listening" else self.listen()

    def listen(self) -> None:
        """Your words go into the bubble, where you are writing, until you stop her."""
        if self.doing != "nothing":
            return
        try:
            voice.ready(self.config)
        except Problem as problem:
            self._trouble(problem)
            return
        self.wake()
        self.doing, self._hide_at, self._send_next = "listening", 0, self.config["voice"]["send"] == "pause"
        self.recorder = voice.Recorder(self.config, self._hears)
        self.motion.set_mood("listening")
        if self.bubble.view not in ("field", "answer") or not self.bubble.get_visible():
            self.bubble.show_view("field")
        self.bubble.draft.hint = "I'm listening"
        self.bubble.hear("listening")
        self._open(with_keyboard=True)
        threading.Thread(target=self._record, args=(self.recorder,), daemon=True).start()

    def _hears(self, level: float) -> None:
        self.motion.level = level
        self.bubble.wave.hear(level)

    def _record(self, recorder: voice.Recorder) -> None:
        """Records in this thread and writes down in another: she goes on hearing meanwhile."""
        parts: queue.Queue[Path | None] = queue.Queue()
        troubles: list[Problem] = []

        def write() -> None:
            before = ""
            while file := parts.get():
                if recorder.cancelled or troubles:
                    continue
                try:
                    words = voice.write_down(self.config, file, before)
                except Problem as problem:
                    troubles.append(problem)
                    recorder.stop()
                    continue
                if words:
                    before = f"{before} {words}".strip()
                    on_main(self._add_words, recorder, words)
        writer = threading.Thread(target=write, daemon=True)
        writer.start()
        with tempfile.TemporaryDirectory(prefix="klementine-voice-") as folder:
            try:
                recorder.record(Path(folder), parts.put)
            except Problem as problem:
                troubles.append(problem)
            on_main(self._recorded, recorder)
            parts.put(None)
            writer.join()
        on_main(self._heard, recorder, troubles[0] if troubles else None)

    def _add_words(self, recorder: voice.Recorder, words: str) -> None:
        if recorder is self.recorder and not recorder.cancelled:
            self.bubble.draft.insert(words)

    def _recorded(self, recorder: voice.Recorder) -> None:
        if recorder is self.recorder:
            self.doing = "hearing"
            self.motion.set_mood("thinking")
            self.bubble.hear("writing")

    def _heard(self, recorder: voice.Recorder, problem: Problem | None) -> None:
        if recorder is not self.recorder:
            return
        self.doing, self.recorder = "nothing", None
        self.motion.set_mood("resting")
        self.bubble.hear("")
        self.bubble.draft.hint = "Write back" if self.bubble.view == "answer" else self._hint()
        if recorder.cancelled:
            return
        if problem and not (problem.code == "voice_silent" and self.bubble.draft.text.strip()):
            self._trouble(problem)
        elif self._send_next:
            self.written()

    # ---- what she says by herself --------------------------------------------------------------

    def note(self, text: str, face: str = "", about: str = "", stays: float | None = None) -> None:
        """A word from her that wants no answer. It waits until you two are done. A newer one about
        the same thing takes the place of an older one. With `stays` 0 it is there until you close it."""
        if about:
            self.forget(about)
        self._notes.append((about, text, face, max(NOTE_STAYS, len(text) / READS) if stays is None else stays))
        if self.doing == "nothing" and not self.bubble.get_visible():
            self._say_next_note()

    def forget(self, about: str) -> None:
        """Takes back what she noted about this: it is settled."""
        self._notes = [note for note in self._notes if note[0] != about]
        if self._noted == about and self.bubble.get_visible() and self.bubble.view == "note":
            self.close_bubble()

    def _say_next_note(self) -> None:
        if not self._notes:
            return
        self._noted, text, face, stays = self._notes.pop(0)
        self.wake()
        if face in FACES:
            self.motion.show(face, 3)
        self.motion.talk(0.8)
        self.motion.bounce()
        self.bubble.show_view("note", text=text)
        self._open(with_keyboard=False)
        self._hide_at = time.monotonic() + stays if stays else 0

    def _greet(self, trouble: Problem | None) -> None:
        fallback = os.environ.get("KLEMENTINE_FALLBACK")
        if fallback:
            self.note(f"My newest version didn't start, so this is the last one that did. Why is in {fallback}.", "sad")
        elif trouble:
            self._trouble(trouble)
        elif not install.is_installed() and not self.state.get("offered"):
            self._write_state(offered=True)
            self.motion.show("laughing", 1.5)
            try:
                keys, _ = install.free_shortcuts(self.config)
            except Problem:  # this desktop has none she could set, or the settings name no keys
                keys = {}
            ways = [f"{install.readable(keys[act])} to {what} to me" for act, what in (("call", "write"), ("talk", "talk")) if act in keys]
            called = f", with {' and '.join(ways)}" if ways else ""
            self._help(f"Hi, I'm {self.config['name']}. Shall I move in? I'd start with your desktop{called}. "
                       "You can undo it with `klementine uninstall`.", "Move in", self.move_in)
        else:
            self._get_to_know()
            self._say_what_changed()
            self._mention_unknown_settings()
            if self._no_keys:
                self.note(self._no_keys, "sad", "shortcut")

    def _can_think(self) -> bool:
        return bool(self.config.key("model")) or "://localhost" in self.config["model"]["api_base"]

    def _get_to_know(self, before: str = "") -> bool:
        """Asks where your things are: once, as soon as she can think, and not if she has notes already."""
        if self.state.get("met") or self.harness.notes.exists() or not self._can_think():
            return False
        self._write_state(met=True)
        self.motion.show("curious", 3)
        away = "" if "://localhost" in self.config["model"]["api_base"] else " The names go to the AI whose key you gave me."
        self._action = self._look_around
        self._answered(before + WHERE + away, offer="Look around")
        self.bubble.draft.hint = "My documents are in …"
        self._hide_at = 0
        return True

    def _look_around(self) -> None:
        self._meeting = True
        self.send(LOOK, back="")

    def _say_what_changed(self) -> None:
        """After a start, which may be the first one after an update: what is new in her, what became of the examples you
        added, and which plugins do not load. Each thing once."""
        examples = dict(self.state.get("examples") or {})
        said = commands.refresh(self.plugins, examples)
        self.plugins.sync()
        now, told = changes.read(), self.data / "told.md"
        new = changes.new(told.read_text("utf-8"), now) if told.exists() else []
        if now and (new or not told.exists()):
            told.write_text(now, "utf-8", newline="\n")
        if new:
            more = f"\n\nCHANGELOG.md in my folder has {len(new) - NEWS} more." if len(new) > NEWS else ""
            said.insert(0, "**New in me**\n" + "\n".join(f"- {line}" for line in new[:NEWS]) + more)
        elif self.state.get("updated"):  # her menu's Update restarted her, and CHANGELOG.md names nothing new
            said.insert(0, "This is my newest version now.")
        if self.state.get("updated"):
            self._write_state(updated=False)
        broken = {plugin.name: update.content(plugin.path) for plugin in self.plugins.all.values() if plugin.trouble and plugin.path.exists()}
        fresh = [name for name, stamp in broken.items() if (self.state.get("broken") or {}).get(name) != stamp]
        if examples != (self.state.get("examples") or {}) or broken != (self.state.get("broken") or {}):
            self._write_state(examples=examples, broken=broken)
        if fresh:
            why = self.plugins.all[fresh[0]].trouble.strip().splitlines()[-1]
            text = (f"The plugin {fresh[0]} doesn't load: {why}." if len(fresh) == 1
                    else f"These plugins don't load: {', '.join(fresh)}.")
            if self._can_think() and self.doing == "nothing" and not self.bubble.get_visible():
                self._help(f"{text} Shall I repair {'it' if len(fresh) == 1 else 'them'}?", "Repair",
                           lambda: self.send(REPAIR.format(names=", ".join(fresh)), back=""))
            else:
                self.note(f"{text} `klementine plugins` shows all of it.", "sad", "plugins", stays=0)
        if said:
            self.note("\n\n".join(said), "happy", "update", stays=0)

    def plugin_broke(self, plugin: Any) -> None:
        """A plugin that loaded fine failed at its work. She says so once for each version of its file."""
        stamp = update.content(plugin.path) if plugin.path.exists() else ""
        if self._broke.get(plugin.name) == stamp:
            return
        self._broke[plugin.name] = stamp
        why = plugin.trouble.strip().splitlines()[-1]
        self.note(f"The plugin {plugin.name} ran into trouble: {why}. Say “repair {plugin.name}” and I look into it.", "sad",
                  f"plugin {plugin.name}", stays=0)

    def update(self) -> None:
        """Her menu's Update: gets her newest version, with what this copy changed on top, and restarts into it. If a change
        no longer fits, everything is as before, and she offers to sort it out."""
        if self._updating:
            return
        self._updating = True
        self.note("I'm getting my newest version.", "busy", "update")

        def get() -> Any:
            try:
                return update.update(check=update.check_source)
            except Problem as problem:
                return problem

        def got(outcome: Any) -> None:
            self._updating = False
            self.forget("update")
            if isinstance(outcome, Problem) and outcome.code in ("update_does_not_fit", "update_broken") and self._can_think():
                lines = outcome.detail.strip().splitlines()  # of a check that did not pass: what happened, and the traceback's last line
                self.motion.show("sad", 2.5)
                self._help(" ".join(dict.fromkeys([lines[0], lines[-1]])), "Sort it out", lambda: self.send(SORT_OUT.format(why=outcome.detail), back=""))
            elif isinstance(outcome, Problem):
                self._trouble(outcome)
            elif outcome.changed:
                self._write_state(updated=True)  # after the restart she says what is new, or that this is her newest version
                self._reload_from_outside()
            else:
                self.note("This is my newest version.", "happy", "update")

        self.background(Work(get, got, lambda trouble: print(trouble, file=sys.stderr)))

    def _mention_unknown_settings(self) -> None:
        if self.config.notes:
            self.note(" ".join(self.config.notes), "curious", "settings")

    def move_in(self) -> None:
        try:
            said = install.install(self.config)
        except Problem as problem:
            self._trouble(problem)
            return
        self.motion.show("love", 2)
        self.motion.burst("heart", 6)
        if self._can_think():
            if not self._get_to_know(said + "\n\n"):
                self._answered(said)
        else:
            self._help(said + "\n\nOne thing left: I need a key to think with.", "Open settings", self.open_settings)

    # ---- settings, plugins, source -------------------------------------------------------------

    def open_settings(self) -> None:
        self.close_bubble()
        system.open_text(write_first_config())

    def _be_calm_or_not(self) -> None:
        self.motion.calm = self.config["behaviour"]["calm"] or not Gtk.Settings.get_default().props.gtk_enable_animations

    def _watch(self, folder: Path, name: str, function: Callable[[], None]) -> None:
        """Calls it a moment after a file in the folder was saved: editors write in several steps."""
        folder.mkdir(parents=True, exist_ok=True)
        try:
            monitor = Gio.File.new_for_path(str(folder)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error as exc:  # other programs can use up all the watchers a system has
            print(f"No watcher for {folder}, so I look every two seconds: {exc.message}", file=sys.stderr)
            self._look_again(folder, name, function)
            return

        def changed(_monitor: Gio.FileMonitor, file: Gio.File, other: Gio.File | None, _event: Gio.FileMonitorEvent) -> None:
            names = {f.get_basename() for f in (file, other) if f}
            if name and name not in names:
                return
            key = f"{folder}/{name}"
            if self._settling.get(key):
                GLib.source_remove(self._settling[key])

            def settled() -> bool:
                self._settling[key] = 0
                function()
                return False
            self._settling[key] = GLib.timeout_add(250, settled)
        monitor.connect("changed", changed)
        self._watched.append(monitor)

    def _look_again(self, folder: Path, name: str, function: Callable[[], None]) -> None:
        """What `_watch` does, where the system has no watcher left."""
        def state() -> dict[str, int]:
            try:
                return {p.name: p.stat().st_mtime_ns for p in folder.glob(name or "*") if p.is_file()}
            except OSError:  # gone between two looks
                return {}
        seen = state()

        def look() -> None:
            nonlocal seen
            now = state()
            if now != seen:
                seen = now
                function()
        self.timer(2, look, again=True)

    def _settings_saved(self) -> None:
        try:
            config = Config.load()
        except Problem as problem:
            self.note(problem.detail, "sad", "settings")
            return
        self.forget("settings")
        before, self.config, self.harness.config = self.config, config, config
        if before.values == config.values:
            return
        look = config["look"]
        self.motion.colours = {"body": look["body"], "ink": look["ink"]}
        self.tray.recolour(config["name"], self.motion.colours)
        if look["size"] != self.motion.size:
            self.motion.size = look["size"]
            self.body.resize_to_her()
        self.bubble.set_theme(look["theme"])
        self.bubble.arrange(config["window"]["buttons"])
        self._be_calm_or_not()
        self._plan_wandering()
        self._stay_on_screen()
        if config["plugins"] != before["plugins"] or config.values.get("plugin") != before.values.get("plugin"):
            self.plugins.reload()
        if config["shortcut"] != before["shortcut"] and install.is_installed():
            try:
                self.note(install.set_shortcuts(config), "happy", "shortcut")
            except Problem as problem:
                self.note(problem.detail, "sad", "shortcut")
        self.motion.move("nod")
        if self.doing == "nothing" and not self.bubble.get_visible():
            self._get_to_know()
        self._mention_unknown_settings()

    def _plugins_saved(self) -> None:
        for plugin in self.plugins.sync():
            self.forget(f"plugin {plugin.name}")
            if plugin.her is None:
                self.motion.show("sad", 2)
                if self.doing == "nothing":
                    self.note(f"The plugin {plugin.name} doesn't load: {plugin.trouble.strip().splitlines()[-1]}", "sad",
                              f"plugin {plugin.name}")
            else:
                self.motion.burst("spark", 5)

    def reload(self) -> None:
        """Starts again from her source. The launcher does it; the conversation is in its file."""
        if self.doing != "nothing":
            self._reload_wanted = True
        else:
            self.quit(RELOAD)

    # ---- `klementine ...` from a terminal -------------------------------------------------------

    def _remote(self, request: dict) -> str:
        do = request.get("do")
        if do == "command":
            return self._command_from_outside(str(request["text"]))
        acts: dict[str, Callable[[], Any]] = {
            "hello": lambda: "",
            "call": self.call,
            "talk": lambda: self.call(talk=True),
            "say": lambda: self.note(str(request["text"]), request.get("face") or ""),
            "ask": lambda: self._asked_from_outside(str(request["text"])),
            "face": lambda: self._make_face(str(request["name"]), float(request.get("seconds") or 3)),
            "hop": lambda: self.hop(request.get("x")),
            "roll": lambda: self.hop(request.get("x"), rolling=True),
            "move": lambda: self._do_move(str(request["name"])),
            "bounce": lambda: self.motion.bounce(int(request.get("times") or 2)),
            "burst": lambda: self.motion.burst(str(request.get("kind") or "spark")),
            "plugins": self.plugins.report,
            "state": self._state,
            "shortcuts": self._shortcuts_from_outside,
            "new": self.new_conversation,
            "reload": self._reload_from_outside,
            "hide": self.hide,
            "show": self.show,
            "quit": lambda: GLib.timeout_add(100, lambda: self.quit() or False) and "",
        }
        if do not in acts:
            raise Problem("bad_command", f"I don't know {do!r}. There are {', '.join(acts)}, command.")
        return str(wait_for_main(acts[do]) or "")

    def _command_from_outside(self, text: str) -> str:
        """A plugin's command for a terminal, hers or yours: the answer goes there, not into the bubble."""
        done: queue.Queue = queue.Queue()

        def start() -> None:
            name, _, rest = text.lstrip("/").partition(" ")
            command = self.plugins.command(name) or commands.hers(self.plugins, name)
            if not command:
                there = ", ".join(f"/{name}" for her in self.plugins.running for name in her.commands)
                raise Problem("bad_command", f"No plugin has a command /{name}. There are {there or 'none yet'}.")
            answer = command(rest.strip())
            if isinstance(answer, Work):
                answer.done = done.put
            else:
                done.put(answer)
        wait_for_main(start)
        try:
            outcome = done.get(timeout=55)
        except queue.Empty:
            raise Problem("plugin_slow", f"{text.split()[0]} takes too long. I stopped waiting for it.") from None
        if isinstance(outcome, Problem):
            raise outcome
        return str(outcome or "")

    def _shortcuts_from_outside(self) -> str:
        """`klementine install` and `uninstall` in a terminal change what she holds."""
        if install.is_installed():
            return install.set_shortcuts(self.config)
        install.let_go_of_shortcuts()
        return ""

    def _asked_from_outside(self, text: str) -> None:
        if self.doing == "nothing" and not self.bubble.get_visible():
            self.bubble.show_view("field")
            self._open(with_keyboard=False)
        self.send(text)

    def _make_face(self, name: str, seconds: float) -> None:
        if name not in FACES:
            raise Problem("bad_command", f"I have no face called {name}. There are {', '.join(FACES)}.")
        self.wake()
        self.motion.show(name, seconds)

    def _do_move(self, name: str) -> None:
        if name not in MOVES:
            raise Problem("bad_command", f"I have no move called {name}. There are {', '.join(MOVES)}.")
        self.wake()
        self.motion.move(name)

    def _reload_from_outside(self) -> str:
        if self.doing != "nothing":
            self._reload_wanted = True
            return "The source is fine. You restart into it when this turn ends."
        GLib.timeout_add(100, lambda: self.quit(RELOAD) or False)
        return "Restarting."

    def _state(self) -> str:
        cost = "unknown" if self.harness.cost is None else f"${self.harness.cost:.3f}"
        area, bubble = self._area(), self.bubble
        signs = [", ".join(map(str, bubble.sign_at(sign))) for sign in (bubble.corner.more, bubble.corner.close)] if bubble.get_visible() else []
        return "\n".join([
            f"doing: {self.doing}", f"mood: {self.motion.mood}", "looking: {:.1f}, {:.1f}".format(*self.motion.looking_at),
            f"standing at: {self.motion.x:.0f}, {self.motion.y:.0f} on a screen from {area.x}, {area.y} of {area.width} by {area.height}",
            f"bubble: {bubble.view}, its menu at {signs[0]}, its cross at {signs[1]}" if signs else "bubble: closed",
            f"hidden: {'yes' if self.hidden else 'no'}, {'with' if self.tray.there else 'without'} a face in the tray",
            f"conversation: {self.harness.context} tokens, {cost}",
            f"model: {self.config['model']['name']}", f"settings: {config_path()}",
            f"installed: {'yes' if install.is_installed() else 'no'}", *self.config.notes])
