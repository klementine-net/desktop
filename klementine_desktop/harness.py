"""The loop: one model, one tool, a transcript the model may edit, and a meter.

After Microsoft's Freehand ("The Bitter Lesson Comes to Agent Harnesses", arXiv 2612.02442): give
the model a shell, its own memory and a meter, and leave every other decision to it. What is added
here is for a desktop and not for a benchmark: the person may be asked before a command runs.
"""

from __future__ import annotations

import base64
import fnmatch
import json
import os
import subprocess
import time
from pathlib import Path

from . import models, system
from .config import SOURCE, Config, config_dir, config_path, data_dir
from .models import Cancel, Cancelled
from .problem import Problem

IMAGES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif", b"RIFF": "image/webp"}
STOPPED = "[The person stopped this.]"
REFUSED = "[The person said no to this command. It was not run.]"


class Person:
    """Who she works for, as the harness sees them. The bubble and the command line each are one."""

    def approve(self, command: str, why: str) -> str:
        """"yes" runs this command, "all" also the rest of this request, "no" none of them."""
        return "yes"

    def thinking(self) -> None:
        """The model was asked; nothing has come back yet."""

    def running(self, command: str, why: str) -> None:
        """A command starts."""

    def ran(self, command: str, code: int | None) -> None:
        """A command ended; `code` is None when it was stopped."""

    def words(self, text: str) -> None:
        """A piece of what she says."""


class Harness:
    """One conversation at a time, kept in a file. Call `turn` from a thread of its own."""

    def __init__(self, config: Config, folder: Path | None = None):
        self.config = config
        self.folder = folder or data_dir()
        self.transcript = self.folder / "transcript.json"
        self.notes = config_dir() / "notes.md"
        self.knows: list[str] = []  # what plugins want her to know
        self.cancel = Cancel()
        self.system = ""
        self.messages: list[dict] = []
        self._written = b""
        self.cost: float | None = 0.0
        self.context = 0
        self.folder.mkdir(parents=True, exist_ok=True)
        self._load()

    # ---- the conversation ----------------------------------------------------------------------

    def _load(self) -> None:
        try:
            raw = self.transcript.read_bytes()
            kept = json.loads(raw)
            self.system, self.messages = kept["system"], kept["messages"]
            _answer_open_calls(self.messages)
            _check(self.messages)
            self._written = raw
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError):  # unreadable: keep it for her to look at, start anew
            self._archive()
            self.system, self.messages = "", []

    def _save(self) -> None:
        self._written = json.dumps({"system": self.system, "messages": self.messages}, ensure_ascii=False, indent=1).encode()
        part = self.transcript.with_suffix(".part")
        with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as file:
            file.write(self._written)
        part.replace(self.transcript)

    def _archive(self) -> None:
        if self.transcript.exists():
            (self.folder / "conversations").mkdir(exist_ok=True)
            self.transcript.replace(self.folder / "conversations" / time.strftime("%Y-%m-%d-%H%M%S.json"))

    def new(self) -> None:
        """Puts the conversation away and starts another."""
        self._archive()
        self.system, self.messages, self.context, self.cost = "", [], 0, 0.0

    def _stale(self) -> bool:
        minutes = self.config["conversation"]["new_after"]
        try:
            return minutes > 0 and time.time() - self.transcript.stat().st_mtime > minutes * 60
        except FileNotFoundError:
            return False

    def prompt(self) -> str:
        """The system prompt. It is fixed when a conversation starts, which keeps it cached."""
        text = (Path(__file__).with_name("prompt.md")).read_text("utf-8").strip().format(
            name=self.config["name"],
            approval="They read what you say a command does, can open the command itself, and allow it or not." if self.config["terminal"]["ask"]
            else "Commands run at once; nobody is asked first.",
            system=system.described(), **{name: Path(path).as_posix() for name, path in dict(
                transcript=self.transcript, notes=self.notes, config=config_path(),
                plugins=self.config.plugins_dir(), source=SOURCE).items()})
        if self.knows:
            text += "\n\nFrom your plugins:\n" + "\n".join(f"- {line}" for line in self.knows)
        if self.notes.exists():
            text += "\n\nYour notes:\n" + self.notes.read_text("utf-8").strip()
        return text

    # ---- a turn --------------------------------------------------------------------------------

    def turn(self, text: str, person: Person) -> str:
        """Takes what the person said and works until she has an answer. Raises Problem or Cancelled;
        the conversation stays valid either way."""
        self.cancel = Cancel()
        if self._stale():
            self.new()
        if not self.messages:
            self.system = self.prompt()
        self.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})
        self._save()
        started, spent, allowed = time.monotonic(), 0.0, not self.config["terminal"]["ask"]
        while True:
            person.thinking()
            try:
                reply = models.ask(self.config, self.system, self.messages, self.cancel, person.words)
            except Cancelled:
                self.messages.append({"role": "assistant", "content": [{"type": "text", "text": STOPPED}]})
                self._save()
                raise
            spent = self._count(reply, spent)
            said = [block for block in reply.content if block["type"] != "text" or block["text"]]
            self.messages.append({"role": "assistant", "content": said or [{"type": "text", "text": "(no words)"}]})
            self._save()
            calls = [block for block in reply.content if block["type"] == "tool_use"]
            if not calls:
                return "".join(block["text"] for block in reply.content if block["type"] == "text").strip()
            results, pictures = [], []
            for call in calls:
                if self.cancel.thrown:
                    output = STOPPED
                else:
                    output, allowed = self._call(call, person, allowed, pictures)
                results.append({"type": "tool_result", "tool_use_id": call["id"], "content": output})
            extra = self._take_edit()
            meter = self._meter(started, spent)
            self.messages.append({"role": "user", "content": [
                *results, *pictures, {"type": "text", "text": "\n".join(filter(None, [extra, meter]))}]})
            self._save()
            if self.cancel.thrown:
                raise Cancelled

    def _call(self, call: dict, person: Person, allowed: bool, pictures: list[dict]) -> tuple[str, bool]:
        command, why = call["input"].get("command"), str(call["input"].get("why") or "")
        if call["name"] != "bash" or not isinstance(command, str) or not command.strip():
            return "[Not run: the only tool is bash, and it needs a command.]", allowed
        if not allowed:
            answer = person.approve(command, why)
            if self.cancel.thrown:
                return STOPPED, allowed
            if answer == "no":
                return REFUSED, allowed
            allowed = answer == "all"
        person.running(command, why)
        try:
            timeout = max(1, min(86400, int(call["input"].get("timeout") or self.config["terminal"]["timeout"])))
        except (TypeError, ValueError):
            timeout = self.config["terminal"]["timeout"]
        output, code = self._bash(command, timeout, pictures)
        person.ran(command, code)
        return output, allowed

    def _bash(self, command: str, timeout: int, pictures: list[dict]) -> tuple[str, int | None]:
        outputs = self.folder / "outputs"
        outputs.mkdir(exist_ok=True)
        file = outputs / f"{time.time_ns()}.txt"
        look = file.with_suffix(".look")  # `klementine look` writes into it which images she wants to see
        hidden = (*self.config["terminal"]["hide"], *self.config.key_names("model"), *self.config.key_names("voice"))
        env = {name: value for name, value in os.environ.items()
               if not any(fnmatch.fnmatchcase(name.upper(), pattern.upper()) for pattern in hidden)}
        env = system.around_bash(env, system.own_command(SOURCE / "klementine", data_dir()).parent)
        env["KLEMENTINE_LOOK"] = str(look)
        started = time.monotonic()
        with open(os.open(file, os.O_WRONLY | os.O_CREAT, 0o600), "wb") as sink:
            process = subprocess.Popen(
                [system.bash(), "-lc", command], cwd=Path(self.config["terminal"]["folder"]).expanduser(), env=env,
                stdin=subprocess.DEVNULL, stdout=sink, stderr=subprocess.STDOUT, **system.apart())
            system.keep_together(process)
            self.cancel.while_running(lambda: system.end(process))
            try:
                code: int | None = process.wait(timeout)
                ending = f"[exit {code}, {time.monotonic() - started:.1f} s]"
            except subprocess.TimeoutExpired:
                system.end(process)
                process.wait()
                code, ending = None, f"[stopped after {timeout} s]"
            finally:
                self.cancel.while_running(None)
        if self.cancel.thrown:
            code, ending = None, STOPPED
        if look.exists():
            for line in look.read_text("utf-8").splitlines():
                pictures.append(_picture(Path(line)))
            look.unlink()
        text = file.read_text("utf-8", "replace").rstrip()
        limit = self.config["terminal"]["output_limit"]
        if len(text) > limit:
            gone = len(text) - limit
            text = f"{text[:limit // 2]}\n[... {gone} characters left out, all of it is in {file} ...]\n{text[-limit // 2:]}"
        return f"{text}\n{ending}".strip(), code

    # ---- her own memory ------------------------------------------------------------------------

    def _take_edit(self) -> str:
        """If a command changed the transcript, her version counts from here on. Returns what to tell her."""
        try:
            raw = self.transcript.read_bytes()
        except FileNotFoundError:
            raw = b""
        if raw == self._written:
            return ""
        try:
            edited = json.loads(raw)["messages"]
            _check(edited, open_calls=self.messages[-1])
        except (ValueError, KeyError, TypeError) as exc:
            return f"[Your change to the transcript was not taken over: {exc}. The conversation is as it was.]"
        before = len(self.messages)
        self.messages = edited
        models.drop_thinking(self.messages)  # it belongs to the conversation as it was
        return f"[Your version of the transcript counts now: {before} messages became {len(edited)}.]"

    # ---- the meter -----------------------------------------------------------------------------

    def _count(self, reply: models.Reply, spent: float) -> float:
        used, price = reply.usage, self.config["model"]["price"]
        self.context = used["input"] + used["output"]
        try:
            fresh = used["input"] - used["cached"]
            cost = (fresh * price["input"] + used["cached"] * price["cached"] + used["output"] * price["output"]) / 1e6
        except KeyError:
            self.cost = None
            return spent
        self.cost = (self.cost or 0.0) + cost
        return spent + cost

    def _meter(self, started: float, spent: float) -> str:
        cost = f", ${spent:.3f}" if self.cost is not None else ""
        return f"[The conversation is {self.context:,} tokens long. This request so far: {time.monotonic() - started:.0f} s{cost}.]"


def _check(messages: list, open_calls: dict | None = None) -> None:
    """Raises ValueError unless every call has its result right after it. `open_calls` is the newest
    message, whose calls are being answered: it has to stay the last one."""
    if not isinstance(messages, list) or not messages or not all(
            isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), (str, list))
            for m in messages):
        raise ValueError("messages has to be a list of {role, content}")
    if messages[0]["role"] != "user":
        raise ValueError("the first message has to be the person's")

    def ids(message: dict, kind: str, field: str) -> set:
        blocks = message["content"] if isinstance(message["content"], list) else []
        return {b.get(field) for b in blocks if isinstance(b, dict) and b.get("type") == kind}

    if open_calls is not None:
        if ids(messages[-1], "tool_use", "id") != ids(open_calls, "tool_use", "id"):
            raise ValueError("its last message has to stay the one with the command that is running")
    for index, message in enumerate(messages):
        called = ids(message, "tool_use", "id")
        following = messages[index + 1] if index + 1 < len(messages) else None
        if following is None and open_calls is not None:
            continue
        answered = ids(following, "tool_result", "tool_use_id") if following else set()
        if called != answered:
            raise ValueError(f"message {index} and the one after it do not have the same commands and results")


def _answer_open_calls(messages: list[dict]) -> None:
    """Gives the commands of the last message a result, when she was restarted while they ran."""
    last = messages[-1]
    if last["role"] == "assistant" and isinstance(last["content"], list):
        open_ids = [block["id"] for block in last["content"] if block["type"] == "tool_use"]
        if open_ids:
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": i, "content": "[You were restarted before this ended.]"}
                for i in open_ids]})


def _picture(path: Path) -> dict:
    try:
        data = path.read_bytes()
        kind = next((mime for magic, mime in IMAGES.items() if data.startswith(magic)), None)
        if not kind:
            raise ValueError("not a PNG, JPEG, GIF or WebP")
        if len(data) > 5_000_000:
            raise ValueError("larger than 5 MB")
    except (OSError, ValueError) as exc:
        return {"type": "text", "text": f"[{path} cannot be shown: {exc}]"}
    return {"type": "image", "source": {"type": "base64", "media_type": kind, "data": base64.b64encode(data).decode()}}


def explain(problem: Problem) -> str:
    """What she says about a problem. Branches on its code, never on its words."""
    return {
        "no_key": "I need a key to think with. Put yours in my settings.",
        "model_key": "My key isn't accepted. Have a look at it in my settings.",
        "model_busy": "Everyone wants to talk to my model right now. Try again in a moment.",
        "model_unreachable": "I can't reach my model. Are we online?",
        "model_declined": "My model won't answer that one.",
        "voice_key": "I need a key to understand speech. Put it under [voice] in my settings.",
        "voice_silent": "I didn't hear anything.",
        "voice_off": "My ears are switched off in my settings.",
    }.get(problem.code, problem.detail)
