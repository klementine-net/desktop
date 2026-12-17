import os
import random
import re
import threading
import time
import unittest
import unittest.mock

import cairo

from klementine_desktop import face
from klementine_desktop.config import Config, data_dir
from klementine_desktop.motion import Motion
from klementine_desktop.moves import MOVES
from klementine_desktop.plugins import EVENTS, Her, Plugins

from .fake import OwnFolders


class App:
    """What plugins see of the app, without a window."""

    def __init__(self, over=None):
        self.config, self.data = Config(over), data_dir()
        self.motion = Motion(100, {"body": "#ff8432", "ink": "#24231d"}, random.Random(1))
        self.notes, self.timers, self.works, self.asked = [], [], [], []
        self.send = self.asked.append

    def note(self, text, face, stays=None):
        self.notes.append(text)

    def daily(self, time, function):
        return self.timer(time, function, again=True)

    def background(self, work):
        """Like the real one: the slow part in another thread, the rest on this one."""
        self.works.append(work)

    def land(self):
        """Lets everything that is under way finish."""
        while self.works:
            work, out = self.works.pop(0), []
            thread = threading.Thread(target=lambda: out.extend(work.run()))
            thread.start()
            thread.join()
            work.land(*out)

    def timer(self, seconds, function, again):
        entry = (seconds, function)
        self.timers.append(entry)
        return lambda: self.timers.remove(entry)


class PluginFiles(OwnFolders):
    def setUp(self):
        super().setUp()
        self.app = App({"plugin": {"water": {"every": 45}}})
        self.plugins = Plugins(self.app)
        self.folder = self.app.config.plugins_dir()
        self.folder.mkdir(parents=True)
        self.saved = 0

    def save(self, name, text):
        path = self.folder / f"{name}.py"
        path.write_text(text, "utf-8")
        self.saved += 1
        os.utime(path, (time.time(), time.time() + self.saved))
        return self.plugins.sync()

    def test_lives_from_save_to_delete_and_leaves_nothing_behind(self):
        loaded = self.save("water", '"""Reminds you to drink."""\n'
                           "def setup(her):\n"
                           "    her.every(her.settings['every'], lambda: her.say('Drink'))\n"
                           "    her.command('drink', lambda text: 'cheers ' + text)\n"
                           "    her.add_shape('glass', [(0, 0, 60), (0, 80, 40)])\n"
                           "    her.add_face('thirsty', shape='glass', smile=-1)\n"
                           "    her.draw(lambda ctx: ctx.paint())\n"
                           "    her.wear(lambda ctx: ctx.paint(), 40, 40)\n"
                           "    her.add_move('sip', lambda me, t: None)\n"
                           "    her.know('You remind them to drink.')\n")
        self.assertEqual([p.name for p in loaded], ["water"])
        self.assertEqual(self.app.timers[0][0], 45)
        self.app.timers[0][1]()
        self.assertEqual(self.app.notes, ["Drink"])
        self.assertEqual(self.plugins.command("drink")("you"), "cheers you")
        self.assertEqual(self.plugins.report(), "water: runs. Reminds you to drink.")
        self.assertIn("thirsty", face.FACES)
        self.assertEqual(self.plugins.sync(), [])
        (self.folder / "water.py").unlink()
        self.plugins.sync()
        self.assertEqual((self.app.timers, self.app.motion.extras, self.app.motion.worn, self.plugins.all), ([], [], [], {}))
        self.assertNotIn("sip", MOVES)
        self.assertNotIn("thirsty", face.FACES)
        self.assertNotIn("glass", face.SHAPES)

    def test_a_saved_change_replaces_the_old_version(self):
        self.save("a", "def setup(her):\n    her.command('x', lambda t: 'one')\n    her.every(1, print)\n")
        self.save("a", "def setup(her):\n    her.command('x', lambda t: 'two')\n")
        self.assertEqual(self.plugins.command("x")(""), "two")
        self.assertEqual(self.app.timers, [])

    def test_a_broken_one_says_why_and_the_rest_goes_on(self):
        self.save("good", "def setup(her):\n    her.command('x', lambda t: 'fine')\n")
        with open(os.devnull, "w") as quiet, unittest.mock.patch("sys.stderr", quiet):
            self.save("bad", "def setup(her):\n    her.every(5, print)\n    her.danse()\n")
            self.save("worse", "def setup(her:\n")
            self.save("empty", "")
        report = self.plugins.report()
        self.assertIn("good: runs", report)
        self.assertIn("bad: does not load", report)
        self.assertIn("has no attribute 'danse'", report)
        self.assertIn("SyntaxError", report)
        self.assertIn("it has no setup(her)", report)
        self.assertEqual(self.app.timers, [])  # what it had begun is undone

    def test_trouble_later_is_kept_for_the_report_and_never_raised(self):
        with open(os.devnull, "w") as quiet, unittest.mock.patch("sys.stderr", quiet):
            self.save("a", "def setup(her):\n    her.command('x', lambda t: 1 / 0)\n    her.draw(lambda ctx: 1 / 0)\n")
            self.assertIsNone(self.plugins.command("x")(""))
            self.app.motion.draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 100, 100)))
        self.assertEqual(self.app.motion.extras, [])
        self.assertIn("a: runs, but had trouble", self.plugins.report())
        self.assertIn("ZeroDivisionError", self.plugins.report())

    def test_a_mistake_in_a_move_shows_when_it_is_saved(self):
        with open(os.devnull, "w") as quiet, unittest.mock.patch("sys.stderr", quiet):
            self.save("a", "def setup(her):\n    def m(me, t):\n        me.leen = 3\n    her.add_move('m', m)\n")
            self.save("b", "def setup(her):\n    def m(me, t):\n        me.shape = 'blob'\n    her.add_move('m', m)\n")
        self.assertIn("There are face, shape, x, lift, lean", self.plugins.report())
        self.assertIn("there is no shape 'blob', only circle", self.plugins.report())
        self.assertNotIn("m", MOVES)

    def test_a_move_that_breaks_later_ends_and_says_why(self):
        with open(os.devnull, "w") as quiet, unittest.mock.patch("sys.stderr", quiet):
            self.save("a", "def setup(her):\n    def m(me, t):\n        me.lean = 9\n        if her.time > 1: 1 / 0\n"
                           "    her.add_move('m', m, seconds=5)\n    her.command('m', lambda text: her.move('m'))\n")
            self.plugins.command("m")("")
            for _ in range(90):
                self.app.motion.step(1 / 60)
        self.assertFalse(self.app.motion.performing)
        self.assertIn("ZeroDivisionError", self.plugins.report())

    def test_one_can_be_switched_off(self):
        self.app.config["plugins"]["off"] = ["a"]
        self.assertEqual(self.save("a", "def setup(her):\n    pass\n"), [])

    def test_the_examples_load(self):
        from klementine_desktop.config import SOURCE
        for path in sorted((SOURCE / "examples/plugins").glob("*.py")):
            with self.subTest(path.name):
                plugin = self.save(path.stem, path.read_text("utf-8"))[0]
                self.assertEqual(plugin.trouble, "")
                self.assertTrue(plugin.about)
                self.app.motion.draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 100, 100)))
                self.assertEqual(plugin.trouble, "")

    def test_the_guide_is_right(self):
        from klementine_desktop.config import SOURCE
        guide = (SOURCE / "docs/plugins.md").read_text()
        for number, code in enumerate(re.findall(r"```python\n(.*?)```", guide, re.S)):
            with self.subTest(code.split("\n")[0]):
                plugin = self.save(f"guide{number}", code)[0]
                self.app.motion.draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 100, 100)))
                self.assertEqual(plugin.trouble, "")
        told = set(re.findall(r"`her\.(\w+)", guide))
        there = {name for name in dir(Her) if not name.startswith("_")} - {"leave", "tells"} | {"name"}
        self.assertLessEqual(told, there)
        self.assertLessEqual(there - told - {"name"}, set(), "not in the guide")
        self.assertEqual(set(re.findall(r"^\| `(\w+)`(?:, `\w+`)? \|", guide, re.M)) | {"woke"}, set(EVENTS))


if __name__ == "__main__":
    unittest.main()
