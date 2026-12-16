"""The voice, the socket, the installation and the launcher."""

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

from klementine_buddy import install, remote, voice
from klementine_buddy.config import SOURCE, Config, data_dir
from klementine_buddy.problem import Problem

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
        self.server = self.serve(*script)
        config = Config({"voice": {"api_base": self.server.base, "api_key": "k", "silence": 1.0,
                                   "recorder": [sys.executable, "-c", MICROPHONE.format(parts=parts)], **more}})
        file = self.home / "voice.wav"
        self.recorder = voice.Recorder(config)
        self.recorder.record(file)
        return file, config

    def test_stops_after_you_do_and_returns_the_words(self):
        file, config = self.hears([(0.5, 40), (1.5, 6000), (0.4, 40), (0.6, 6000), (9, 40)], " Hello  there. ")
        self.assertAlmostEqual(file.stat().st_size / 32000, 4.0, delta=0.15)  # all of it, and one second of quiet
        self.assertEqual(voice.write_down(config, file), "Hello there.")
        self.assertIn(b"gpt-4o-mini-transcribe", self.server.requests[0])
        self.assertIn(b"RIFF", self.server.requests[0])
        self.assertEqual(self.server.headers[0]["Authorization"], "Bearer k")

    def test_says_when_nobody_spoke(self):
        with self.assertRaises(Problem) as caught:
            self.hears([(20, 40)])
        self.assertEqual(caught.exception.code, "voice_silent")

    def test_says_when_there_is_no_microphone(self):
        for recorder in (["no-such-program"], ["false"]):
            with self.assertRaises(Problem) as caught:
                self.hears([], recorder=recorder)
            self.assertEqual(caught.exception.code, "voice_microphone")

    def test_a_program_can_write_it_down(self):
        config = Config({"voice": {"engine": "command", "command": ["echo", "you said", "{file}"]}})
        self.assertEqual(voice.write_down(config, Path("/a.wav")), "you said /a.wav")

    def test_a_refused_key_has_its_own_code(self):
        file, config = self.hears([(1, 6000), (2, 0)], (401, {"error": "no"}))
        with self.assertRaises(Problem) as caught:
            voice.write_down(config, file)
        self.assertEqual(caught.exception.code, "voice_key")

    def test_knows_before_it_listens_what_is_missing(self):
        for over, code in (({}, "voice_key"), ({"engine": "off"}, "voice_off"), ({"engine": "magic"}, "bad_config")):
            with self.assertRaises(Problem) as caught:
                voice.ready(Config({"voice": over}))
            self.assertEqual(caught.exception.code, code)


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
        self.assertEqual(os.stat(remote.socket_path()).st_mode & 0o777, 0o600)


class Installation(OwnFolders):
    def setUp(self):
        super().setUp()
        os.environ["GSETTINGS_BACKEND"] = "memory"  # never the person's own shortcuts

    def files(self):
        return {name: place.exists() or place.is_symlink() for name, place in install._places().items()}

    def test_moves_in_twice_and_out_again(self):
        self.assertFalse(install.is_installed())
        for _ in range(2):
            install.install(Config())
            self.assertEqual(set(self.files().values()), {True})
        self.assertEqual(install._places()["command"].resolve(), SOURCE / "klementine")
        self.assertIn(f'Exec="{SOURCE}/klementine" run', install._places()["autostart"].read_text())
        install.uninstall()
        self.assertEqual(set(self.files().values()), {False})

    def test_leaves_another_program_of_that_name_alone(self):
        command = install._places()["command"]
        command.parent.mkdir(parents=True)
        command.write_text("something else")
        self.assertIn("another program", install.install(Config()))
        install.uninstall()
        self.assertEqual(command.read_text(), "something else")

    def test_names_keys_the_way_people_do(self):
        self.assertEqual(install.readable("<Control>space"), "Ctrl+Space")
        self.assertEqual(install.readable("<Super><Shift>k"), "Super+Shift+K")


class Launcher(OwnFolders):
    """The launcher with small stand-ins for her: it must not need anything of hers."""

    def source(self, body):
        folder = self.home / "source"
        folder.mkdir(exist_ok=True)
        text = (SOURCE / "klementine").read_text().replace("SETTLED = 8", "SETTLED = 0.4").replace("time.sleep(1)", "pass")
        (folder / "klementine").write_text(text)
        package = folder / "klementine_buddy"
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
        launcher = self.source("time.sleep(0.8)\nprint(os.environ.get('KLEMENTINE_FALLBACK'), flush=True)\nreturn 0")
        self.assertEqual(self.run_it(launcher), 0)
        self.assertEqual((data_dir() / "log.txt").read_text(), "None\n")
        self.source("raise RuntimeError('broken')")
        self.assertEqual(self.run_it(launcher), 0)
        log = (data_dir() / "log.txt").read_text()
        self.assertIn("RuntimeError: broken", log)
        self.assertIn(str(data_dir() / "log.txt") + "\n", log)

    def test_gives_up_when_nothing_works(self):
        self.assertEqual(self.run_it(self.source("return 3")), 1)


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
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.write_text("name = 'K'")
        self.run_it("settings")
        self.assertEqual(path.read_text(), "name = 'K'")


if __name__ == "__main__":
    unittest.main()
