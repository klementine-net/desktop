"""Uses her the way a person does, on the real screen of this computer: starts her as README.md says, lets her move in,
calls her with the shortcut, writes, allows a command, stops one, speaks, and sends her away again. The keys and the
mouse are real, the other window belongs to a real editor. Only the model and the microphone play a script.

    KLEMENTINE_PERSON=1 python3 -m tests.person

It takes the keyboard for minutes and moves her into this account, so it wants a computer nobody is working on:
GitHub's, or the one tests/desktop.sh makes. A line for each promise, a picture after each in out/person, and 1 if one
was broken. `python3 -m tests.person starts moves_in` tries only these.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import traceback
from pathlib import Path

os.environ.pop("GSETTINGS_BACKEND", None)  # the real shortcuts of this desktop, see tests/__init__.py

from .fake import Server  # noqa: E402
from .hands import hands  # noqa: E402

SOURCE = Path(__file__).resolve().parent.parent
PICTURES = SOURCE / "out/person"
HOME = Path.home()
CONFIG, DATA = HOME / ".config/klementine-desktop", HOME / ".local/share/klementine-desktop"
PROGRAMS = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs"
START = [str(SOURCE / ("klementine.cmd" if sys.platform == "win32" else "klementine"))]
APP = "net.klementine.Desktop"
PLACES = {
    "darwin": [HOME / "Applications/Klementine.app", HOME / f"Library/LaunchAgents/{APP}.plist"],
    "win32": [PROGRAMS / "Klementine.lnk", PROGRAMS / "Startup/Klementine.lnk"],
}.get(sys.platform, [HOME / f".local/share/applications/{APP}.desktop", HOME / f".config/autostart/{APP}.desktop"])
SPEECH = "import sys, time\nfor n in range(400):\n    loud = 6000 if n < 24 else 0\n    sys.stdout.buffer.write(b''.join(" \
         "((loud if i // 20 % 2 else -loud)).to_bytes(2, 'little', signed=True) for i in range(800))); sys.stdout.flush(); time.sleep(.05)"


class Broken(Exception):
    pass


def until(true, seconds, otherwise):
    """Waits for it, and says `otherwise` when it does not come."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = true()
        if found:
            return found
        time.sleep(0.25)
    raise Broken(otherwise() if callable(otherwise) else otherwise)


def her(*words, **more):
    return subprocess.run([*START, *words], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, **more)


def state():
    return her("state").stdout


def where():
    """The point on the screen she stands on."""
    line = next(line for line in state().splitlines() if line.startswith("standing at"))
    return [float(number.strip(",")) for number in line.split()[2:4]]


def sign(name):
    """The middle of "menu" or "cross" at the corner of her bubble, which has to be on the screen."""
    lines = {line.split()[0]: line for line in state().splitlines()}
    if f"{name} at " not in lines["bubble:"]:
        raise Broken(f"There is no {name}. {lines['bubble:']}")
    x, y = (int(number) for number in lines["bubble:"].split(f"{name} at ")[1].split(", ")[:2])
    left, top, _of, width, _by, height = lines["standing"].split("from ")[1].replace(",", "").split()
    if not (0 <= x - int(left) < int(width) and 0 <= y - int(top) < int(height)):
        raise Broken(f"The {name} is off the screen. {lines['standing']}, {lines['bubble:']}")
    return x, y


def closed():
    return "bubble: closed" in state()


def resting():
    return "doing: nothing" in state()


class Visit:
    def __init__(self):
        self.server, self.hands = Server(), hands()
        self.page = HOME / "letter.txt"
        self.page.write_text("", encoding="utf-8")

    def prepare(self):
        CONFIG.mkdir(parents=True, exist_ok=True)
        (CONFIG / "notes.md").write_text("Everything is in the home folder.\n", encoding="utf-8")  # so she does not ask where things are
        text = json.dumps  # a JSON string is a TOML string
        (CONFIG / "config.toml").write_text(
            f"[model]\napi_base = {text(self.server.base)}\napi_key = \"test\"\n"
            f"[voice]\nengine = \"command\"\ncommand = {text([sys.executable, '-c', 'print(chr(112) + chr(117) + chr(116) + str(3 * 14))'])}\n"
            f"recorder = {text([sys.executable, '-c', SPEECH])}\n"
            "[behaviour]\nwander = false\nsleep_after = 0\n[window]\nanswer_stays = 0\n", encoding="utf-8")

    # ---- what a person does again and again ----

    def wrote(self, word):
        """Types into the editor, saves, and looks into the file."""
        self.hands.type(word)
        time.sleep(0.3)
        self.hands.press(*self.hands.SAVE)
        until(lambda: word in self.page.read_text("utf-8", "replace"), 6,
              lambda: f"{word!r} did not reach the editor, which holds {self.page.read_text('utf-8', 'replace')!r}")

    def ask(self, words, *answer):
        """Calls her with the shortcut, types, and returns what the model got."""
        before = len(self.server.requests)
        self.server.script.extend(answer)
        self.hands.press("ctrl", "space")
        time.sleep(1.2)
        self.hands.type(words)
        time.sleep(0.4)
        self.hands.press("enter")
        until(lambda: len(self.server.requests) > before, 8, f"{words!r} never reached the model")
        got = json.dumps(self.server.requests[before]["messages"][-1], ensure_ascii=False)
        if words not in got:
            raise Broken(f"The model got {got[-300:]} and not {words!r}")

    def allow(self):
        time.sleep(1.5)  # the buttons wait a moment
        self.hands.press("enter")

    # ---- the promises, in the order of a first day ----

    def starts(self):
        """One command from the README starts her"""
        done = subprocess.run(START, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1500,
                              text=True, encoding="utf-8", errors="replace")
        print(done.stdout[-3000:], flush=True)
        if done.returncode:
            raise Broken(f"It ended with {done.returncode}")
        until(resting, 10, "She is not there")
        time.sleep(2)

    def comes_quietly(self):
        """She comes without taking the keyboard from the editor"""
        self.hands.neighbour(self.page)
        self.wrote("one")

    def moves_in(self):
        """A click on "Move in" lets her stay, and the keyboard is still in the editor"""
        x, y = where()
        self.hands.click(x, y - 140)
        until(lambda: "installed: yes" in state(), 20, lambda: f"She did not move in. {state()}")
        missing = [str(place) for place in PLACES if not place.exists()]
        if missing:
            raise Broken(f"There is no {', '.join(missing)}")
        time.sleep(1.5)
        self.wrote("still")

    def hears_the_shortcut(self):
        """Ctrl+Space calls her from anywhere, and what is typed reaches her"""
        self.file = HOME / "from-her.txt"
        self.ask("write a file", ["I'll do that.", ("bash", "echo hello > ~/from-her.txt; klementine --version", {"why": "Writes a small file"})],
                 "There it is.")

    def asks_first(self):
        """Nothing runs before the yes"""
        time.sleep(2)
        self.hands.picture(PICTURES / "asks.png")
        if "mood: asking" not in state():
            raise Broken("She did not ask")
        if self.file.exists():
            raise Broken("The command ran without a yes")

    def does_it(self):
        """After the yes the command runs, in bash, and finds `klementine`"""
        self.allow()
        until(self.file.exists, 20, "The file never came")
        until(lambda: len(self.server.requests) >= 2, 10, "The model never heard what came out")
        said = json.dumps(self.server.requests[1]["messages"][-1])
        if "klementine 0." not in said or "[exit 0" not in said:
            raise Broken(f"The command answered {said[-400:]}")
        until(resting, 10, "She did not come to an end")
        time.sleep(1)

    def gives_back(self):
        """Escape closes her bubble, and the keyboard is back in the editor"""
        self.hands.press("escape")
        time.sleep(1)
        self.wrote("two")

    def closes(self):
        """The × on her bubble closes it with her answer in it, and the keyboard is back in the editor"""
        self.ask("thank you", "Any time.")
        until(resting, 10, "She did not come to an end")
        time.sleep(1)
        self.hands.picture(PICTURES / "answer.png")
        x, y = sign("cross")
        self.hands.click(x, y - 6)  # its upper half hangs over the edge of the bubble
        until(closed, 5, lambda: f"It is still there. {state()}")
        time.sleep(1)
        self.wrote("closed")

    def lets_clicks_through(self):
        """A click right beside her reaches the window behind her"""
        x, y = where()
        self.hands.press("ctrl", "space")
        time.sleep(1.2)
        self.hands.click(x - 80, y - 60)
        time.sleep(1)
        self.wrote("three")

    def looks(self):
        """She looks at the pointer when it comes near, over other windows too"""
        x, y = where()
        self.hands.point(x - 600, y - 400)
        time.sleep(1.5)
        def looking():
            return next(line for line in state().splitlines() if line.startswith("looking"))
        self.hands.point(x - 200, y - 42)
        there = looking()
        self.hands.picture(PICTURES / "looks.png")
        if sys.platform != "linux":
            def follows():  # a pointer that rests gets boring, so it keeps moving a little
                self.hands.point(x - 201, y - 42)
                self.hands.point(x - 200, y - 42)
                return looking() == "looking: -1.0, 0.0"
            if there != "looking: -1.0, 0.0":
                until(follows, 6, looking)
            return
        # GNOME on Wayland says where the pointer is only over a window of X11, so there her own bubble has to do.
        self.hands.press("ctrl", "space")
        time.sleep(1.2)
        self.hands.point(*sign("cross"))
        there = looking()
        self.hands.press("escape")
        time.sleep(0.8)
        if there == "looking: 0.0, 0.0":
            raise Broken("She does not even look at a pointer over her own bubble")
        return "only over windows of X11, the others GNOME on Wayland keeps to itself"

    def stops(self):
        """Stop ends a command and everything it started"""
        late = HOME / "late.txt"
        self.ask("wait for me", [("bash", "(sleep 6; echo late > ~/late.txt) & sleep 60", {"why": "Waits a minute"})])
        self.allow()
        until(lambda: "mood: running" in state(), 10, lambda: f"It never ran. {state()}")
        self.hands.press("tab")
        self.hands.press("enter")
        until(resting, 8, lambda: f"She went on. {state()}")
        time.sleep(7)
        if late.exists():
            raise Broken("What the command had started went on")
        self.hands.press("escape")
        time.sleep(0.8)

    def listens(self):
        """Ctrl+Shift+Space makes her listen, and the words come into her field"""
        before = len(self.server.requests)
        self.server.script.append("I heard you.")
        self.hands.press("ctrl", "shift", "space")
        until(lambda: "doing: listening" in state(), 8, lambda: f"She did not listen. {state()}")
        self.hands.picture(PICTURES / "listening.png")
        time.sleep(2)
        self.hands.press("ctrl", "shift", "space")
        until(resting, 15, lambda: f"She did not stop listening. {state()}")
        time.sleep(0.5)
        self.hands.press("enter")
        until(lambda: len(self.server.requests) > before, 8, "What she heard never reached the model")
        if "put42" not in json.dumps(self.server.requests[before]["messages"][-1]):
            raise Broken("The model got something else than the words")
        until(resting, 8, "She did not come to an end")
        self.hands.press("escape")

    def obeys_a_terminal(self):
        """`klementine` works in a new terminal, a command can be added, and she starts again from her source"""
        def told(words):
            done = subprocess.run(self.hands.shell(f"klementine {words}"), cwd=HOME, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
            if done.returncode:
                raise Broken(f"klementine {words}: {done.stdout[-500:]} {done.stderr[-500:]}")
            return done.stdout
        told("move dance")
        told("/add party_hat")
        until(lambda: "party_hat" in told("plugins"), 10, "The plugin is not there")
        told("reload")
        time.sleep(4)
        until(resting, 15, "She did not come back")

    def updates(self):
        """She offers to repair a plugin that does not load; `klementine update` and Update in her menu keep what a copy changed, and she says what is new"""
        def git(where, *words):
            done = subprocess.run(["git", "-C", str(where), "-c", "user.name=A person", "-c", "user.email=person@example.invalid", *words],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            if done.returncode:
                raise Broken(f"git {' '.join(words)}: {done.stderr[-500:]}")
            return done.stdout.strip()

        def write(path, text):
            with open(path, "w", encoding="utf-8", newline="\n") as file:  # the Python of a Mac is 3.9, whose write_text knows no newline
                file.write(text)

        self.leave()
        # Her source as it is published, and a person's copy of it: this checkout stays as it is.
        hers, copy, added = HOME / "klementine-published", HOME / "klementine-copy", CONFIG / "plugins/party_hat.py"
        for folder in (hers, copy):
            shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(SOURCE, hers, ignore=shutil.ignore_patterns(".git", "out", "__pycache__", ".idea"))
        git(hers, "init", "--quiet", "--initial-branch", "main")
        git(hers, "add", "--all")
        git(hers, "commit", "--quiet", "--message", "first")
        if sys.platform == "win32" or os.environ.get("PERSON_DOWNLOADS"):  # the README: Windows downloads her folder, the others clone her
            packed = subprocess.run(["git", "-C", str(hers), "archive", "--format=tar", "HEAD"], capture_output=True, check=True).stdout
            with tarfile.open(fileobj=io.BytesIO(packed)) as files:
                files.extractall(copy, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
            os.environ["KLEMENTINE_PUBLISHED"] = str(hers)  # where the downloaded folder finds its history
        else:
            git(HOME, "clone", "--quiet", str(hers), str(copy))
        log = hers / "CHANGELOG.md"
        write(log, log.read_text("utf-8").replace("## ", "## 9.9.9\n\n- She can juggle.\n\n## ", 1))
        write(hers / "examples/plugins/party_hat.py", (hers / "examples/plugins/party_hat.py").read_text("utf-8") + "# a newer hat\n")
        git(hers, "commit", "--quiet", "--all", "--message", "second")
        write(copy / "README.md", (copy / "README.md").read_text("utf-8") + "\nA line of my own.\n")  # changed and never committed
        added.parent.mkdir(parents=True, exist_ok=True)
        added.unlink(missing_ok=True)  # the hat would lift her bubble
        broken = CONFIG / "plugins/broken.py"
        broken.write_text('"""Calls what she does not have."""\n\n\ndef setup(her):\n    her.nod_at_everybody()\n', encoding="utf-8")

        def told(*words):
            return subprocess.run([str(copy / START[0].rsplit(os.sep, 1)[-1]), *words], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=300)
        started = told()
        if started.returncode:
            raise Broken(f"The copy did not start: {started.stdout[-500:]} {started.stderr[-500:]}")
        until(resting, 30, "She did not come from the copy")
        until(lambda: "bubble: help" in state(), 15, lambda: f"She did not offer to repair the plugin that does not load. {state()}")
        time.sleep(1.5)
        self.hands.picture(PICTURES / "repair.png")
        before = len(self.server.requests)
        self.server.script.append("It runs again.")
        x, y = where()
        self.hands.click(x, y - 140)
        until(lambda: len(self.server.requests) > before, 10, "Repair did not reach the model")
        if "broken" not in json.dumps(self.server.requests[before]["messages"][-1]):
            raise Broken(f"The model was not told which plugin: {json.dumps(self.server.requests[before]['messages'][-1])[-300:]}")
        until(resting, 10, "She did not come to an end")
        broken.unlink()
        shutil.copyfile(SOURCE / "examples/plugins/party_hat.py", added)  # as `/add party_hat` left it
        time.sleep(2)
        done = told("update")
        if done.returncode or "She can juggle." not in done.stdout or "Restarting" not in done.stdout:
            raise Broken(f"klementine update said: {done.stdout[-600:]} {done.stderr[-600:]}")
        time.sleep(4)
        until(resting, 40, "She did not come back")
        until(lambda: "bubble: note" in state(), 15, lambda: f"She did not say what is new. {state()}")
        time.sleep(1)
        self.hands.picture(PICTURES / "updated.png")
        if git(copy, "log", "-1", "--format=%s") != "second" or "A line of my own." not in (copy / "README.md").read_text("utf-8"):
            raise Broken(f"The copy is on {git(copy, 'log', '-1', '--format=%s')!r}, and git says: {git(copy, 'status', '--short')!r}")
        if b"# a newer hat" not in added.read_bytes():
            raise Broken("The example that was added is still the old one")
        if "This is my newest version" not in told("update").stdout:
            raise Broken("A second update found something again")
        # And from her menu, with something new again.
        write(log, log.read_text("utf-8").replace("- She can juggle.", "- She can whistle.\n- She can juggle.", 1))
        git(hers, "commit", "--quiet", "--all", "--message", "third")
        her("call")
        time.sleep(1.5)
        self.hands.click(*sign("menu"))
        until(lambda: "bubble: menu" in state(), 5, lambda: f"There is no menu. {state()}")
        for _ in range(2):  # past a new conversation and the settings
            self.hands.press("tab")
        self.hands.press("enter")
        until(lambda: git(copy, "log", "-1", "--format=%s") == "third", 90,
              lambda: f"Update in her menu left the copy on {git(copy, 'log', '-1', '--format=%s')!r}. {state()}")
        time.sleep(4)
        until(resting, 40, "She did not come back from her menu's update")
        until(lambda: "bubble: note" in state(), 15, lambda: f"She did not say what is new after her menu's update. {state()}")
        time.sleep(1)
        self.hands.picture(PICTURES / "updated-from-her-menu.png")
        if "A line of my own." not in (copy / "README.md").read_text("utf-8"):
            raise Broken(f"Update in her menu lost what the copy had changed. git says: {git(copy, 'status', '--short')!r}")
        self.leave()
        os.environ.pop("KLEMENTINE_PUBLISHED", None)
        shutil.copyfile(SOURCE / "examples/plugins/party_hat.py", added)  # her own checkout knows no newer hat

    def comes_with_the_desktop(self):
        """What starts her with the desktop starts her, and the shortcut is there again"""
        self.leave()
        if sys.platform == "darwin":
            subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(PLACES[1])], check=True)
        elif sys.platform == "win32":
            os.startfile(PLACES[1])
        else:
            subprocess.Popen(["gio", "launch", str(PLACES[1])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until(resting, 25, "She did not come")
        time.sleep(2)
        self.ask("are you there", "I am.")
        until(resting, 8, "She did not come to an end")
        self.hands.picture(PICTURES / "again.png")
        self.hands.press("escape")

    def hides(self):
        """Hide in her menu takes her off the screen, and the shortcut or Show in the tray brings her back"""
        def hide():
            self.hands.press("ctrl", "space")
            time.sleep(1.2)
            self.hands.click(*sign("menu"))
            until(lambda: "bubble: menu" in state(), 5, lambda: f"There is no menu. {state()}")
            for _ in range(3):  # past a new conversation, the settings and Update
                self.hands.press("tab")
            self.hands.press("enter")
            until(lambda: "hidden: yes" in state(), 5, lambda: f"She did not hide. {state()}")
            time.sleep(0.8)
        x, y = where()
        hide()
        self.hands.picture(PICTURES / "hidden.png")
        self.hands.click(x, y - 30)  # where she stood is only the editor now
        time.sleep(0.5)
        self.wrote("gone")
        self.ask("are you back", "I am back.")
        until(resting, 10, "She did not come to an end")
        if "hidden: no" not in state():
            raise Broken(f"The shortcut did not bring her back. {state()}")
        self.hands.press("escape")
        time.sleep(0.8)
        print("a face in the tray:", "with a face" in state(), "at", self.hands.tray())
        if self.hands.tray():
            hide()
            self.hands.click(*self.hands.tray())
            time.sleep(1)
            self.hands.picture(PICTURES / "tray.png")
            self.hands.press("down")
            self.hands.press("enter")
            until(lambda: "hidden: no" in state(), 5, lambda: f"Show in the tray did not bring her back. {state()}")
            time.sleep(1)

    def goes_when_told(self):
        """Her menu is on the bubble also while she works, its sign leads back, and Quit in it ends her and what she was doing"""
        late = HOME / "late.txt"
        self.ask("wait for me", [("bash", "(sleep 8; echo late > ~/late.txt) & sleep 60", {"why": "Waits a minute"})])
        self.allow()
        until(lambda: "mood: running" in state(), 10, lambda: f"It never ran. {state()}")
        self.hands.click(*sign("menu"))
        until(lambda: "bubble: menu" in state(), 5, lambda: f"There is no menu. {state()}")
        self.hands.picture(PICTURES / "menu.png")
        self.hands.click(*sign("menu"))
        until(lambda: "bubble: working" in state(), 5, lambda: f"The sign did not lead back. {state()}")
        time.sleep(1)
        self.hands.picture(PICTURES / "back.png")
        self.hands.click(*sign("menu"))
        until(lambda: "bubble: menu" in state(), 5, lambda: f"The menu did not come again. {state()}")
        for _ in range(2):  # past the settings and Hide
            self.hands.press("tab")
        self.hands.press("enter")
        until(lambda: "not_running" in her("state").stderr, 15, "She did not leave")
        time.sleep(9)
        if late.exists():
            raise Broken("What she was doing went on without her")

    def is_an_app(self):
        """She starts from the list of apps"""
        self.leave()
        if sys.platform == "darwin":
            subprocess.run(["open", str(PLACES[0])], check=True)
        elif sys.platform == "win32":
            os.startfile(PLACES[0])
        else:
            subprocess.Popen(["gtk-launch", APP], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until(resting, 25, "She did not come")
        time.sleep(2)

    def leave(self):
        her("quit")
        until(lambda: "not_running" in her("state").stderr, 15, "She did not leave")
        time.sleep(1.5)

    def moves_out(self):
        """`klementine uninstall` takes everything back, and the shortcut is free again"""
        done = her("uninstall")
        left = [str(place) for place in PLACES if place.exists()]
        if done.returncode or left:
            raise Broken(f"Left behind: {left}. {done.stdout} {done.stderr}")
        if not subprocess.run(self.hands.shell("klementine --version"), cwd=HOME, capture_output=True, timeout=60).returncode:
            raise Broken("A new terminal still finds `klementine`")
        self.hands.neighbour(self.page) if sys.platform == "darwin" else self.hands.press("escape")
        before = len(self.server.requests)
        self.hands.press("ctrl", "space")
        time.sleep(1.2)
        self.wrote("four")
        if len(self.server.requests) != before:
            raise Broken("She still listens to the shortcut")
        self.leave()


PROMISES = ("starts", "comes_quietly", "moves_in", "hears_the_shortcut", "asks_first", "does_it", "gives_back", "closes", "lets_clicks_through", "looks", "stops",
            "listens", "obeys_a_terminal", "updates", "comes_with_the_desktop", "hides", "goes_when_told", "is_an_app", "moves_out")


def main():
    if not os.environ.get("KLEMENTINE_PERSON"):
        sys.exit("This takes the keyboard and moves her into this account. If nobody works here, set KLEMENTINE_PERSON=1.")
    PICTURES.mkdir(parents=True, exist_ok=True)
    visit, broken = Visit(), 0
    visit.prepare()
    for number, name in enumerate(sys.argv[1:] or PROMISES, 1):
        promise = getattr(visit, name)
        try:
            why_not = promise()
            result, words = ("not here", f": {why_not}") if why_not else ("ok", "")
        except Broken as exc:
            result, words = "failed", f": {exc}"
        except Exception:
            result, words = "failed", f": {traceback.format_exc()}"
        broken += result == "failed"
        try:
            visit.hands.picture(PICTURES / f"{number:02}-{name}.png")
        except Exception as exc:
            print(f"no picture: {exc}")
        print(f"{result:<10}{name:<24}{promise.__doc__}{words}", flush=True)
        if name == "starts" and broken:
            break  # nobody is there to keep the others
    log = DATA / "log.txt"
    if broken and log.exists():
        print("---- her log ----", log.read_text("utf-8", "replace")[-4000:], sep="\n")
    return int(broken > 0)


if __name__ == "__main__":
    sys.exit(main())
