"""Her ears: record what you say, and let a server or a program write it down, pause by pause."""

from __future__ import annotations

import json
import math
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from array import array
from pathlib import Path
from typing import Callable

from . import system
from .config import Config
from .problem import Problem

RATE = 16000
CHUNK = RATE // 20  # 50 ms
PAUSE = 0.8  # seconds of quiet after which the words so far are written down
BREATHLESS = 12  # seconds of talking after which half of that is enough
PATIENCE = 20  # seconds of quiet after which she stops listening: no microphone stays on by itself
LEAD = RATE * 2 // 5  # what she keeps from before the first sound, so that no word loses its beginning
QUIETEST = 250  # below this level (of 32768) nothing counts as speech


def ready(config: Config) -> None:
    """Raises the Problem that keeps her from hearing, before the microphone opens."""
    voice = config["voice"]
    if voice["engine"] == "off":
        raise Problem("voice_off", "The voice is switched off in [voice].")
    if voice["engine"] not in ("openai", "command"):
        raise Problem("bad_config", f'voice.engine is "openai", "command" or "off", not "{voice["engine"]}".')
    if voice["send"] not in ("enter", "pause"):
        raise Problem("bad_config", f'voice.send is "enter" or "pause", not "{voice["send"]}".')
    if voice["engine"] == "openai" and not config.key("voice") and "://localhost" not in voice["api_base"] \
            and "://127.0.0.1" not in voice["api_base"]:
        raise Problem("voice_key", "There is no key for turning speech into text.")


class Recorder:
    """One recording. `on_level` gets the loudness, 0..1, twenty times a second; `stop()` ends it and
    keeps what was said, `cancel()` throws it away."""

    def __init__(self, config: Config, on_level: Callable[[float], None] = lambda level: None):
        self.config, self.on_level = config, on_level
        self._stop = threading.Event()
        self.cancelled = False
        self.loudest = 0  # the loudest sample, of 32768

    def stop(self) -> None:
        self._stop.set()

    def cancel(self) -> None:
        self.cancelled = True
        self._stop.set()

    def record(self, folder: Path, on_part: Callable[[Path], None]) -> None:
        """Blocks until it is over. Each time you pause, what you said since the last pause goes to
        `on_part` as a WAV in this folder, so that your words can appear while you go on talking.
        Raises Problem when there was nothing to hear."""
        voice = self.config["voice"]
        program, *options = voice["recorder"] or system.microphone()
        try:
            source = subprocess.Popen([system.found(program) or program, *options], stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, **system.quietly())
        except OSError as exc:
            raise Problem("voice_microphone", f"I can't start {program}: {exc.strerror}.") from exc
        patience = voice["silence"] if voice["send"] == "pause" else PATIENCE
        samples, total, parts, ear = array("h"), 0, 0, Ear()

        def hand_over() -> None:
            nonlocal samples, parts
            parts += 1
            on_part(_wav(folder / f"{parts}.wav", samples))
            samples = array("h")
            ear.spoke = False
        try:
            while not self._stop.is_set() and total < voice["longest"] * RATE:
                chunk = source.stdout.read(CHUNK * 2)
                if len(chunk) < 2:
                    break
                piece = array("h", chunk[:len(chunk) // 2 * 2])
                samples.extend(piece)
                total += len(piece)
                self.loudest = max(self.loudest, max(piece), -min(piece))
                ear.hear(piece)
                self.on_level(ear.level)
                if ear.spoke:
                    # Somebody who talks on and on gets cut at a shorter breath.
                    if ear.quiet >= (PAUSE if len(samples) < BREATHLESS * RATE else PAUSE / 2):
                        hand_over()
                else:
                    del samples[:-LEAD]
                if ear.quiet >= (patience if parts else PATIENCE):
                    break
        finally:
            source.terminate()
            with source:  # closes its pipes and waits for it
                complaint = source.stderr.read().decode("utf-8", "replace").strip()
        if self.cancelled:
            return
        if not total:
            raise Problem("voice_microphone", f"The microphone gave me nothing. {complaint}".strip())
        if ear.spoke:
            hand_over()
        if not parts:
            raise Problem("voice_silent", "Nothing was said.")


def _wav(file: Path, samples: array) -> Path:
    with wave.open(str(file), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(samples.tobytes())
    return file


class Ear:
    """Notices when somebody talks and when they pause, from loudness alone."""

    def __init__(self) -> None:
        self.noise = 0.0  # what the room sounds like
        self.spoke = False  # since somebody last set it back
        self.level = 0.0
        self.quiet = 0.0  # seconds since the last sound
        self._heard = 0.0  # seconds so far
        self._loud = 0.0  # seconds of speech in a row

    def hear(self, piece: array) -> None:
        seconds = len(piece) / RATE
        rms = math.sqrt(sum(s * s for s in piece) / max(1, len(piece)))
        if self._heard < 0.2:
            self.noise = max(self.noise, min(rms, 1200))
        elif rms < self.noise:
            self.noise += (rms - self.noise) * 0.2
        self._heard += seconds
        threshold = max(QUIETEST, self.noise * 2.4)
        self.level = min(1.0, max(0.0, (rms - threshold * 0.6) / 5000)) ** 0.5
        if rms > threshold:
            self._loud += seconds
            self.quiet = 0.0
            if self._loud >= 0.15:
                self.spoke = True
        else:
            self._loud = 0.0
            self.quiet += seconds


def write_down(config: Config, file: Path, before: str = "") -> str:
    """The words in a WAV file, "" when there are none. `before` is what was said just before it."""
    ready(config)
    text = _by_command(config, file) if config["voice"]["engine"] == "command" else _by_server(config, file, before)
    return " ".join(text.split())


def _by_command(config: Config, file: Path) -> str:
    command = [str(Path(part).expanduser()) if part.startswith("~") else part.replace("{file}", str(file))
               for part in config["voice"]["command"]]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=180, **system.quietly())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Problem("voice_failed", f"{command[0]} did not work: {exc}") from exc
    if done.returncode:
        raise Problem("voice_failed", f"{command[0]} ended with {done.returncode}: {done.stderr.strip()[-300:]}")
    return done.stdout


def _by_server(config: Config, file: Path, before: str) -> str:
    voice = config["voice"]
    edge = uuid.uuid4().hex
    fields = {"model": voice["model"], "response_format": "json", "language": voice["language"],
              "prompt": before[-400:]}  # so that a sentence goes on after a pause instead of beginning again
    body = b"".join(
        f'--{edge}\r\ncontent-disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode() for name, value in fields.items() if value)
    body += (f'--{edge}\r\ncontent-disposition: form-data; name="file"; filename="voice.wav"\r\n'
             "content-type: audio/wav\r\n\r\n").encode() + file.read_bytes() + f"\r\n--{edge}--\r\n".encode()
    key = config.key("voice")
    request = urllib.request.Request(voice["api_base"].rstrip("/") + "/audio/transcriptions", body, {
        "content-type": f"multipart/form-data; boundary={edge}", "user-agent": "klementine-desktop",
        **({"authorization": f"Bearer {key}"} if key else {})})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return str(json.loads(response.read())["text"])
        except urllib.error.HTTPError as exc:
            with exc:
                detail = exc.read().decode("utf-8", "replace")[:300]
            if exc.code in (401, 403):
                raise Problem("voice_key", f"The key for speech is not accepted: {detail}") from exc
            if attempt == 2 or (exc.code != 429 and exc.code < 500):
                raise Problem("voice_failed", f"The server could not write that down ({exc.code}): {detail}") from exc
        except (OSError, ValueError, KeyError) as exc:
            if attempt == 2:
                raise Problem("voice_failed", f"I can't reach {voice['api_base']}: {exc}") from exc
        time.sleep(2 ** attempt)
    raise AssertionError("unreachable")
