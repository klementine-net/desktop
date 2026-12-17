"""Reads her answers aloud in the voice your computer has (on Linux that needs spd-say, which Ubuntu brings along).
"/hush" stops her."""

import os
import re
import subprocess
import sys

WINDOWS = ("Add-Type -AssemblyName System.Speech; "
           "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($env:HER_WORDS)")


def setup(her):
    speaking = []

    def speak(answer):
        hush("")
        plain = re.sub(r"[`*#]", "", answer)[:600]
        if sys.platform == "darwin":
            speaking.append(subprocess.Popen(["say", "--", plain]))
        elif sys.platform == "win32":
            speaking.append(subprocess.Popen(["powershell.exe", "-NoProfile", "-Command", WINDOWS],
                                             env={**os.environ, "HER_WORDS": plain}, creationflags=0x08000000))  # no console
        else:
            subprocess.Popen(["spd-say", "--language", her.settings.get("language", "en"), plain])

    def hush(_text):
        while speaking:
            speaking.pop().terminate()
        if sys.platform not in ("darwin", "win32"):
            subprocess.Popen(["spd-say", "--cancel"])
        return "Quiet now."

    her.on("answered", speak)
    her.command("hush", hush, "stops reading aloud")
    her.know("Your answers are read aloud, so write them to be heard.")
