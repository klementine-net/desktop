"""The voice, the socket, the installation and the launcher."""

import os
import runpy
import subprocess
import sys
import textwrap
import unittest
import unittest.mock
from pathlib import Path

from klementine_desktop import install, remote, system, voice
from klementine_desktop.config import SOURCE, Config, data_dir
from klementine_desktop.problem import Problem

from .fake import OwnFolders

MICROPHONE = """
import math, sys
from array import array
def part(seconds, loud):
    sys.stdout.buffer.write(array("h", (int(loud * math.sin(i / 5)) for i in range(int(16000 * seconds)))).tobytes())
for seconds, loud in {parts}:
    part(seconds, loud)
"""


class Voice(OwnFolders):
    def hears(self, parts, *script, **more):
        """Records this and returns how long each part is that was handed over, in seconds."""
        self.server = self.serve(*script)
        self.config = Config({"voice": {"api_base": self.server.base, "api_key": "k",
                                        "recorder": [sys.executable, "-c", MICROPHONE.format(parts=parts)], **more}})
        self.recorder, self.files = voice.Recorder(self.config), []
        self.recorder.record(self.home, self.files.append)
        return [file.stat().st_size / 32000 for file in self.files]

    def test_hands_over_what_you_said_at_every_pause(self):
        lengths = self.hears([(3, 40), (1.5, 6000), (0.4, 40), (0.6, 6000), (1, 40), (2, 6000), (0.1, 40)])
        # A short breath does not cut, a pause does; the long quiet before the first word is left out.
        self.assertEqual(len(lengths), 2)
        self.assertAlmostEqual(lengths[0], 0.4 + 1.5 + 0.4 + 0.6 + 0.8, delta=0.15)
        self.assertAlmostEqual(lengths[1], 0.2 + 2 + 0.1, delta=0.15)

    def test_cuts_a_long_speech_at_a_shorter_breath(self):
        self.assertEqual(len(self.hears([(0.5, 40), (13, 6000), (0.5, 40), (2, 6000)])), 2)

    def test_goes_on_listening_until_you_have_been_quiet_for_long(self):
        self.hears([(0.5, 40), (1, 6000), (15, 40), (1, 6000), (60, 40)])
        self.assertEqual(len(self.files), 2)

    def test_sends_by_itself_after_a_pause_when_the_settings_say_so(self):
        self.hears([(0.5, 40), (1, 6000), (2, 40), (1, 6000), (9, 40)], send="pause", silence=1.5)
        self.assertEqual(len(self.files), 1)

    def test_stops_when_you_say_so(self):
        self.config = Config({"voice": {"recorder": [sys.executable, "-c", MICROPHONE.format(parts=[(90, 6000)])]}})
        recorder, files = voice.Recorder(self.config), []
        recorder.on_level = lambda level: recorder.stop()
        with self.assertRaises(Problem):  # nobody has said anything yet
            recorder.record(self.home, files.append)
        self.assertEqual(files, [])

    def test_the_words_go_on_where_they_stopped(self):
        self.hears([(0.5, 40), (1, 6000), (1, 40)], " Hello  there. ", "and then")
        self.assertEqual(voice.write_down(self.config, self.files[0]), "Hello there.")
        self.assertEqual(voice.write_down(self.config, self.files[0], "Hello there."), "and then")
        self.assertIn(b"gpt-4o-mini-transcribe", self.server.requests[0])
        self.assertIn(b"RIFF", self.server.requests[0])
        self.assertNotIn(b'name="prompt"', self.server.requests[0])
        self.assertIn(b'name="prompt"\r\n\r\nHello there.\r\n', self.server.requests[1])
        self.assertEqual(self.server.headers[0]["Authorization"], "Bearer k")

    def test_says_when_nobody_spoke(self):
        with self.assertRaises(Problem) as caught:
            self.hears([(30, 40)])
        self.assertEqual(caught.exception.code, "voice_silent")

    def test_says_when_there_is_no_microphone(self):
        for recorder in (["no-such-program"], ["false"]):
            with self.assertRaises(Problem) as caught:
                self.hears([], recorder=recorder)
            self.assertEqual(caught.exception.code, "voice_microphone")

    def test_a_program_can_write_it_down(self):
        config = Config({"voice": {"engine": "command", "command": ["echo", "you said", "{file}"]}})
        self.assertEqual(voice.write_down(config, Path("/a.wav")), f"you said {Path('/a.wav')}")

    def test_a_refused_key_has_its_own_code(self):
        self.hears([(1, 6000), (2, 0)], (401, {"error": "no"}))
        with self.assertRaises(Problem) as caught:
            voice.write_down(self.config, self.files[0])
        self.assertEqual(caught.exception.code, "voice_key")

    def test_knows_before_it_listens_what_is_missing(self):
        for over, code in (({}, "voice_key"), ({"engine": "off"}, "voice_off"), ({"engine": "magic"}, "bad_config"),
                           ({"send": "soon"}, "bad_config")):
            with self.assertRaises(Problem) as caught:
                voice.ready(Config({"voice": over}))
            self.assertEqual(caught.exception.code, code)


@unittest.skipIf(os.name == "nt", "Python has none on Windows; tests/test_system.py has the pipe")
class Socket(OwnFolders):
    def test_carries_a_request_and_its_answer(self):
        self.assertFalse(remote.is_there())

        def handle(request):
            if request["do"] == "fail":
                raise Problem("bad_command", "No.")
            return f"{request['do']} {request.get('x')}"
        ears = remote.Ears(handle)
        self.addCleanup(ears.close)
        self.assertEqual(remote.send("hop", x=5), "hop 5")
        with self.assertRaises(Problem) as caught:
            remote.send("fail")
        self.assertEqual((caught.exception.code, caught.exception.detail), ("bad_command", "No."))
        self.assertOnlyForYou(remote.socket_path())


class Installation(OwnFolders):
    def setUp(self):
        super().setUp()
        if sys.platform == "linux":
            from gi.repository import Gio
            used = type(Gio.SettingsBackend.get_default()).__name__
            self.assertIn("Memory", used, "These tests would clear the person's own shortcuts")

    def files(self):
        return {name: place.exists() or place.is_symlink() for name, place in install._places().items()}

    @unittest.skipUnless(sys.platform == "linux", "tests/test_system.py has the others")
    def test_moves_in_twice_and_out_again(self):
        self.assertFalse(install.is_installed())
        for _ in range(2):
            install.install(Config())
            self.assertEqual(set(self.files().values()), {True})
        self.assertEqual(install._places()["command"].resolve(), SOURCE / "klementine")
        self.assertIn(f'Exec="{SOURCE}/klementine" run', install._places()["autostart"].read_text())
        install.uninstall()
        self.assertEqual(set(self.files().values()), {False})

    @unittest.skipUnless(sys.platform == "linux", "tests/test_system.py has the others")
    def test_leaves_another_program_of_that_name_alone(self):
        command = install._places()["command"]
        command.parent.mkdir(parents=True)
        command.write_text("something else")
        self.assertIn("another program", install.install(Config()))
        install.uninstall()
        self.assertEqual(command.read_text(), "something else")

    def test_names_keys_the_way_people_do(self):
        for name, words in (("linux", "Super+Shift+K"), ("windows", "Win+Shift+K")):
            with unittest.mock.patch.object(system, "NAME", name):
                self.assertEqual(install.readable("<Control>space"), "Ctrl+Space")
                self.assertEqual(install.readable("<Super><Shift>k"), words)


class Launcher(OwnFolders):
    """The launcher with small stand-ins for her: it must not need anything of hers."""

    def source(self, body, settled=0.4):
        folder = self.home / "source"
        folder.mkdir(exist_ok=True)
        text = (SOURCE / "klementine").read_text().replace("SETTLED = 8", f"SETTLED = {settled}").replace("time.sleep(1)", "pass")
        (folder / "klementine").write_text(text)
        package = folder / "klementine_desktop"
        package.mkdir(exist_ok=True)
        (package / "__init__.py").write_text("")
        (package / "cli.py").write_text("import os, sys, time\ndef main(arguments):\n" + textwrap.indent(textwrap.dedent(body), "    "))
        return folder / "klementine"

    def run_it(self, launcher):
        return subprocess.run([sys.executable, str(launcher), "run"], timeout=20, capture_output=True, text=True).returncode

    def test_starts_her_again_when_she_asks(self):
        launcher = self.source("""
            count = os.path.join(os.environ["XDG_DATA_HOME"], "count")
            open(count, "a").write("x")
            return 75 if len(open(count).read()) < 3 else 0
            """)
        self.assertEqual(self.run_it(launcher), 0)
        self.assertEqual((self.home / "data/count").read_text(), "xxx")

    def test_goes_back_to_the_last_version_that_worked(self):
        # A start counts as one that worked after two seconds: a slow computer needs most of a second to fail.
        launcher = self.source("""
            if not os.environ.get("KLEMENTINE_FALLBACK"):
                time.sleep(2.5)
            print(os.environ.get("KLEMENTINE_FALLBACK"), flush=True)
            return 0
            """, settled=2)
        self.assertEqual(self.run_it(launcher), 0)
        self.assertEqual((data_dir() / "log.txt").read_text(), "None\n")
        self.source("raise RuntimeError('broken')", settled=2)
        self.assertEqual(self.run_it(launcher), 0)
        log = (data_dir() / "log.txt").read_text()
        self.assertIn("RuntimeError: broken", log)
        self.assertIn(str(data_dir() / "log.txt") + "\n", log)

    def test_gives_up_when_nothing_works(self):
        self.assertEqual(self.run_it(self.source("return 3")), 1)

    @unittest.skipIf(os.name == "nt", "klementine.cmd sees to that there")
    def test_finds_the_python_of_homebrew_that_can_open_windows(self):
        brew = self.home / "brew"
        brew.mkdir()
        (brew / "python3.16t-intel64").symlink_to(brew / "gone")
        (brew / "python3.15").symlink_to(brew / "gone")
        for name, code in (("brew", 0), ("python3.14", 0), ("python3.13", 1), ("python3.14-config", 0)):
            (brew / name).write_text(f"#!/bin/sh\nexit {code}\n")
            (brew / name).chmod(0o755)
        launcher = runpy.run_path(str(SOURCE / "klementine"), run_name="launcher")
        with unittest.mock.patch("importlib.util.find_spec", return_value=None), unittest.mock.patch("sys.argv", ["klementine", "hop"]), \
                unittest.mock.patch("shutil.which", return_value=str(brew / "brew")), \
                unittest.mock.patch("os.execv", side_effect=InterruptedError) as goes_on:  # the real one never returns
            with self.assertRaises(InterruptedError):
                launcher["find_her_python"]()
        goes_on.assert_called_once_with(str(brew / "python3.14"), [str(brew / "python3.14"), "klementine", "hop"])


class Commands(OwnFolders):
    def run_it(self, *arguments):
        return subprocess.run([sys.executable, str(SOURCE / "klementine"), *arguments], capture_output=True, text=True, timeout=60)

    def test_every_failure_has_a_code_and_an_exit_status(self):
        for arguments, code in ((["dance"], "bad_command"), (["hop"], "not_running"), (["look", "/x"], "bad_command"), (["-p", "hi"], "no_key")):
            done = self.run_it(*arguments)
            self.assertEqual(done.returncode, 1, arguments)
            self.assertIn(f"({code})", done.stderr)

    def test_the_source_passes_its_own_check(self):
        done = self.run_it("check")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "The source is fine.\n", ""))

    def test_settings_are_written_once_and_only_for_you(self):
        path = Path(self.run_it("settings").stdout.strip())
        self.assertOnlyForYou(path)
        path.write_text("name = 'K'")
        self.run_it("settings")
        self.assertEqual(path.read_text(), "name = 'K'")


if __name__ == "__main__":
    unittest.main()
