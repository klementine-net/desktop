"""What differs between systems. The Mac and Windows ones cannot run here: these tests pretend the name
of the system and check what can be checked without it, the files, the command lines and the pipe."""

import os
import plistlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from klementine_desktop import doctor, install, remote, system, voice
from klementine_desktop.config import SOURCE, Config, data_dir, socket_path
from klementine_desktop.problem import Problem

from .fake import OwnFolders


class Elsewhere(OwnFolders):
    def on(self, name):
        patch = mock.patch.object(system, "NAME", name)
        patch.start()
        self.addCleanup(patch.stop)

    def test_on_a_mac_she_moves_in_and_out(self):
        self.on("mac")
        self.assertFalse(install.is_installed())
        for _ in range(2):
            said = install.install(Config())
        self.assertIn("call", said)  # the command to give to a shortcut
        self.assertTrue(install.is_installed())
        agent = plistlib.loads((Path.home() / "Library/LaunchAgents/net.klementine.Desktop.plist").read_bytes())
        self.assertEqual(agent["ProgramArguments"], [sys.executable, str(SOURCE / "klementine"), "run"])
        command = Path.home() / ".local/bin/klementine"
        done = subprocess.run([command, "--version"], capture_output=True, text=True)
        self.assertEqual(done.stdout, "klementine 0.1.0\n", done.stderr)
        install.uninstall()
        self.assertFalse(install.is_installed() or command.is_symlink())

    def test_on_windows_she_moves_in_and_out(self):
        self.on("windows")
        os.environ["APPDATA"] = str(self.home / "roaming")
        install.install(Config())
        start = self.home / "roaming/Microsoft/Windows/Start Menu/Programs/Startup/Klementine.cmd"
        self.assertEqual(start.read_bytes().decode().split("\r\n")[1], f'@start "" "{sys.executable}" "{SOURCE}/klementine" run')
        self.assertIn(f'"{SOURCE}/klementine" %*', (data_dir() / "bin/klementine.cmd").read_text())
        install.uninstall()
        self.assertFalse(start.exists())

    def test_she_promises_no_shortcut_she_cannot_set(self):
        for name in ("mac", "windows"):
            self.on(name)
            self.assertFalse(install.can_set_shortcuts())
            with self.assertRaises(Problem) as caught:
                install.set_shortcuts(Config())
            self.assertEqual(caught.exception.code, "no_shortcut_here")

    @unittest.skipUnless(system.NAME == "linux" and install.can_set_shortcuts(), "only GNOME lets her set them")
    def test_one_shortcut_to_write_and_one_to_speak(self):
        tried = """if True:
            from klementine_desktop import install
            from klementine_desktop.config import Config
            from klementine_desktop.problem import Problem
            config = Config()
            def put(**keys):
                config["shortcut"].update(keys)
                try:
                    said = install.set_shortcuts(config)
                except Problem as problem:
                    said = problem.code
                print(said, install.shortcuts())
            put()
            put(talk="<Control>space")  # her own other one
            put(call="<Super>space", talk="<Super>k")  # the desktop's, and a free one
            put(call="", talk="")
            """
        environment = {**os.environ, "GSETTINGS_BACKEND": "memory"}  # never the person's own shortcuts
        done = subprocess.run([sys.executable, "-c", tried], capture_output=True, text=True, env=environment, cwd=SOURCE)
        self.assertEqual(done.stdout.splitlines(), [
            "Ctrl+Space calls me. Ctrl+Shift+Space makes me listen. {'call': '<Control>space', 'talk': '<Control><Shift>space'}",
            "shortcut_taken {'call': '<Control>space', 'talk': '<Control><Shift>space'}",
            "shortcut_taken {'call': '<Control>space', 'talk': '<Super>k'}",
            "No shortcut calls me. {}"], done.stderr)

    def test_windows_needs_the_bash_that_belongs_to_her_python(self):
        self.on("windows")
        root = self.home / "msys64"
        (root / "ucrt64/bin").mkdir(parents=True)
        python = root / "ucrt64/bin/python.exe"
        python.touch()
        with mock.patch.object(sys, "executable", str(python)):
            with self.assertRaises(Problem) as caught:
                system.bash()
            self.assertEqual(caught.exception.code, "no_shell")
            (root / "usr/bin").mkdir(parents=True)
            (root / "usr/bin/bash.exe").touch()
            self.assertEqual(system.bash(), str((root / "usr/bin/bash.exe").resolve()))

    def test_a_mac_finds_homebrew_and_windows_its_home(self):
        self.on("mac")
        self.assertEqual(system.around_bash({"PATH": "/bin"}, Path("/her"))["PATH"], "/bin:/opt/homebrew/bin:/usr/local/bin:/her")
        self.on("windows")
        self.assertEqual(system.around_bash({"PATH": "x"}, Path("/her"))["HOME"], str(Path.home()))

    def test_windows_gives_bash_her_path_also_when_a_shell_of_msys2_started_her(self):
        self.on("windows")
        self.assertNotIn("ORIGINAL_PATH", system.around_bash({"PATH": "x", "ORIGINAL_PATH": "y"}, Path("/her")))

    def test_windows_stops_a_whole_job_and_without_one_goes_by_the_parents(self):
        self.on("windows")
        process, kernel = mock.Mock(spec=["pid", "_handle"], pid=7, _handle=8), mock.Mock()
        with mock.patch("ctypes.WinDLL", lambda _name: kernel, create=True), \
                mock.patch.object(subprocess, "Handle", int, create=True), mock.patch.object(subprocess, "run") as run:
            kernel.CreateJobObjectW.return_value = 5
            kernel.AssignProcessToJobObject.return_value = 0  # Windows says no
            system.keep_together(process)
            system.end(process)
            self.assertEqual(run.call_args.args[0][0], "taskkill")
            kernel.AssignProcessToJobObject.return_value = 1
            system.keep_together(process)
            system.end(process)
        kernel.AssignProcessToJobObject.assert_called_with(5, 8)
        self.assertEqual(kernel.TerminateJobObject.call_args.args[0].value, 5)
        self.assertEqual(run.call_count, 1)

    def test_the_door_lies_among_her_own_files_where_there_is_no_run_folder(self):
        del os.environ["XDG_RUNTIME_DIR"]
        self.on("mac")
        self.assertEqual(socket_path().parent, data_dir())

    def test_finds_no_program_in_the_folder_it_stands_in(self):
        (self.home / "rec-here").write_text("#!/bin/sh\n")
        (self.home / "rec-here").chmod(0o755)
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.home)
        for name in ("linux", "mac"):
            self.on(name)
            self.assertIsNone(system.found("rec-here"))
            self.assertTrue(system.found("sh"))

    def test_every_system_has_a_microphone(self):
        for name in ("linux", "mac", "windows"):
            self.on(name)
            self.assertIn("16000", system.microphone())


class ThePipe(OwnFolders):
    """The way through the door on Windows. Only its address is another one here."""

    def setUp(self):
        super().setUp()
        address = str(self.home / "run/pipe")
        for patch in (mock.patch.object(remote.Pipe, "address", lambda self: address),
                      mock.patch.object(remote, "_door", remote.Pipe)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_carries_a_request_and_its_answer(self):
        self.assertFalse(remote.is_there())
        ears = remote.Ears(lambda request: f"{request['do']} {request.get('x')}")
        self.assertEqual(remote.send("hop", x=5), "hop 5")
        self.assertEqual(remote.send("hop", x="é" * 70000), "hop " + "é" * 70000)
        ears.close()
        self.assertFalse(remote.is_there())

    def test_stays_shut_without_the_key(self):
        heard = []
        ears = remote.Ears(lambda request: heard.append(request) or "in")
        self.addCleanup(ears.close)
        key = data_dir() / "door.key"
        self.assertEqual(key.stat().st_mode & 0o777, 0o600)
        right = key.read_bytes()
        key.write_bytes(b"x" * 32)
        with self.assertRaises(Problem) as caught:
            remote.send("ask", text="let me in")
        self.assertEqual((caught.exception.code, heard), ("not_running", []))
        key.write_bytes(right)
        self.assertEqual(remote.send("ask"), "in")  # and whoever knocked wrongly does not keep others out


class TheDoctor(OwnFolders):
    def test_passes_what_works(self):
        for line in (doctor._tried("shell", lambda: doctor._shell(self.home)), doctor._tried("door", doctor._door)):
            self.assertEqual(line[0], "ok", line)

    def test_notices_a_stop_that_leaves_something_running(self):
        self.assertEqual(doctor._tried("stop", lambda: doctor._stop(self.home))[0], "ok")
        with mock.patch.object(system, "end", lambda process: process.kill()):
            state, _, words = doctor._tried("stop", lambda: doctor._stop(self.home))
        self.assertEqual(state, "failed")
        self.assertIn("went on", words)

    def test_notices_a_microphone_that_is_not_allowed(self):
        def ears(sample):
            script = f"import sys, time\nsys.stdout.buffer.write({sample!r} * 16000); sys.stdout.flush(); time.sleep(5)"
            config = Config({"voice": {"recorder": [sys.executable, "-c", script]}})
            return doctor._tried("ears", lambda: doctor._ears(config, self.home, True))
        self.assertEqual(ears(b"\0\0")[0], "failed")
        self.assertEqual(ears(b"\5\0")[0], "ok")
