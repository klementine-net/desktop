"""Reads her answers aloud. It needs spd-say, which Ubuntu brings along. "/hush" stops her."""

import re
import subprocess


def setup(her):
    def speak(answer):
        plain = re.sub(r"[`*#]", "", answer)
        subprocess.Popen(["spd-say", "--language", her.settings.get("language", "en"), plain[:600]])

    def hush(_text):
        subprocess.Popen(["spd-say", "--cancel"])
        return "Quiet now."

    her.on("answered", speak)
    her.command("hush", hush, "stops reading aloud")
    her.know("Your answers are read aloud, so write them to be heard.")
